"""rsplotlib.patches - Patch 对象（matplotlib.patches 兼容子集）。

FancyArrowPatch: 箭头补丁（近似渲染：连线 + annotate 箭头 + Bezier 连接样式采样）。
ConnectionStyle/_Path: 箭头连接样式。

数据 Patch（P0-12，2026-12-05）：Rectangle/Circle/Ellipse/Polygon 由 add_patch
渲染为真实填充/描边多边形（Rust PlotElement::Patch，plotters Polygon 原语）。
几何由 Python 侧预计算（Circle/Ellipse 为 100 段正多边形逼近——栅格尺寸下
视觉平滑）。

样式语义（对齐 mpl Patch）：
- color= 同时设置填充与描边（mpl set_color 语义，优先于 facecolor/edgecolor）；
- facecolor 未指定且 fill=True → mpl 'auto' 默认循环色填充；'none' = 显式不填充；
- edgecolor 未指定/'none' → 不描边（mpl Patch._edge_default = False）；
- linewidth 未指定 → 1.0（mpl lines.linewidth）；alpha 未指定 → 1.0；
- fill=False → 不填充（描边按 edgecolor）。

子集限制：
- add_patch 的元素为快照——add_patch 之后修改样式不会传播到渲染元素
  （mpl 的 patch 是活对象）；add_patch 之前的 set_*/get_* 正常生效；
- Circle/Ellipse 为 N 边形逼近（N=100），非真圆；
- 填充 hatch、PathPatch（贝塞尔曲线 codes）、zorder 渲染排序未实现。
"""

import math


def _to_color_value(c):
    """颜色值归一为 Rust 可消费形式（2027-01-01——alpha-compositing.py:132
    实证 patch(ax, B, facecolor=cB) 中 cB 为 np.array([0.0,0.0,0.9,0.4])
    RGBA ndarray——Rust facecolor 形参 &str 致 "'ndarray' object is not an
    instance of 'str' while processing 'facecolor'"）。

    归一通道：
    - str → 直通（既有消费语义）
    - None → 直通（默认通道）
    - ndarray/list/tuple（数值 RGB(A)）→ 'rgba(r,g,b,a)' 字符串（0-1 浮点
      ×255 取整；3 元素补 a=1.0）
    - 其他 → str(c) 兜底（记录告警语义由消费端处理）
    """
    if c is None or isinstance(c, str):
        return c
    if hasattr(c, 'tolist'):
        c = c.tolist()
    if isinstance(c, (list, tuple)):
        try:
            vals = [float(v) for v in c]
            if len(vals) >= 3:
                r = int(max(0.0, min(1.0, vals[0]) * 255))
                g = int(max(0.0, min(1.0, vals[1]) * 255))
                b = int(max(0.0, min(1.0, vals[2]) * 255))
                a = vals[3] if len(vals) >= 4 else 1.0
                return f'rgba({r},{g},{b},{float(a)})'
        except (TypeError, ValueError):
            pass
    return str(c)


def _maybe_darken_gray(c):
    """仅 gray/grey 加深 30%（2026-12-19——用户「先把颜色还原为原设定
    就是不加 20%，仅 gray 加深 30%」）。

    其他颜色（含 hex/red 等具名色）一律原样返回——还原此前「所有颜色
    加深 20%」行为。gray/grey = (128,128,128) → ×0.7 = (90,90,90) = #5a5a5a。
    """
    if not isinstance(c, str):
        return c
    if c.strip().lower() in ("gray", "grey"):
        return "#5a5a5a"
    return c


class FancyArrowPatch:
    def __init__(self, posA, posB, arrowstyle=None, connectionstyle=None,
                 color=None, linestyle=None, linewidth=None, mutation_scale=None,
                 shrinkA=None, shrinkB=None, zorder=None, **kwargs):
        # mpl 别名/扩展 kwargs 吸收（projection-3d-frame.py:105 实证
        # FancyArrowPatch.__init__(self, ..., lw=1.5, mutation_scale=10,
        # arrowstyle=..., color=...)——Arrow3D 子类直通 **kwargs 含 lw/ec/
        # fc/alpha 等简写；Rust/Python 签名仅收 linewidth/color 全称致
        # "unexpected keyword argument 'lw'"）。lw→linewidth、ec/ecolor→color、
        # fc/facecolor→color（FancyArrowPatch 单色通道）、mutation_aspect/
        # capstyle/joinstyle/antialiased/rasterized/units/picker/clip_on/
        # clip_path/figure/axes/animation_frame 记录不接线（子集）。
        _lw_m = kwargs.pop('lw', None)
        if _lw_m is not None and linewidth is None:
            linewidth = _lw_m
        _ec_m = kwargs.pop('ec', kwargs.pop('ecolor', None))
        if _ec_m is not None and color is None:
            color = _ec_m
        _fc_m = kwargs.pop('fc', kwargs.pop('facecolor', None))
        if _fc_m is not None and color is None:
            color = _fc_m
        for _k in ('mutation_aspect', 'capstyle', 'joinstyle',
                   'antialiased', 'rasterized', 'units', 'picker',
                   'clip_on', 'clip_path', 'figure', 'axes',
                   'animation_frame', 'alpha', 'fill', 'mutation_scale'):
            kwargs.pop(_k, None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"FancyArrowPatch: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotytest 子集)", stacklevel=2)
        self.posA = posA
        self.posB = posB
        self.arrowstyle = arrowstyle
        self.connectionstyle = connectionstyle
        self.color = color
        self.linestyle = linestyle
        self.linewidth = linewidth
        self.mutation_scale = mutation_scale
        self.shrinkA = shrinkA if shrinkA is not None else 0.0
        self.shrinkB = shrinkB if shrinkB is not None else 0.0
        self.zorder = zorder
        self._dpi_cor = 1.0
        self._posA_posB = (posA, posB)
        self.patchA = None
        self.patchB = None

    def _convert_xy_units(self, xy):
        return xy

    def get_connectionstyle(self):
        return self.connectionstyle


class _Path:
    def __init__(self, vertices, codes=None):
        self.vertices = vertices
        self.codes = codes


class _ConnectionStyleType:
    pass


class ConnectionStyle(_ConnectionStyleType):
    def __init__(self, style):
        self.style = style

    def __call__(self, posA, posB, *args, **kwargs):
        x1, y1 = posA
        x2, y2 = posB
        cx = (x1 + x2) / 2
        cy = (y1 + y2) / 2
        return _Path([posA, (cx, cy), posB], [1, 2, 2])


ConnectionStyle.Angle3 = _ConnectionStyleType
ConnectionStyle.Arc3 = _ConnectionStyleType
ConnectionStyle.Angle = _ConnectionStyleType
ConnectionStyle.Arc = _ConnectionStyleType
ConnectionStyle.Bar = _ConnectionStyleType


class _PatchStyleMixin:
    """数据 Patch 公共样式（P0-12）：mpl 别名提取（fc/ec/lw）+ setter 子集 + 载荷协议。

    _patch_payload() 返回 (vertices, closed)——pyplot._add_patch 以鸭型协议
    消费：任何带该方法的对象都可走数据 Patch 通道。
    """

    def _init_style(self, kwargs):
        color = kwargs.get("color")
        if color is not None:
            # mpl：color 同时设置填充与描边（优先于 facecolor/edgecolor）
            # 2026-12-19：仅 gray 加深 30%（用户「颜色还原为原设定，仅
            # gray 加深 30%」——其他颜色原样；facecolor/edgecolor 显式
            # 指定不经此函数）
            dc = _maybe_darken_gray(_to_color_value(color))
            self.facecolor = dc
            self.edgecolor = dc
        else:
            # facecolor/edgecolor ndarray/list 归一（alpha-compositing.py:132
            # 实证 cB 为 RGBA ndarray——Rust &str 形参致 TypeError；_to_color_value
            # 归一 rgba 字符串）。color= 通道（上方分支）同款归一。
            self.facecolor = _to_color_value(kwargs.get("facecolor", kwargs.get("fc")))
            self.edgecolor = _to_color_value(kwargs.get("edgecolor", kwargs.get("ec")))
        self.linewidth = kwargs.get("linewidth", kwargs.get("lw"))
        self.alpha = kwargs.get("alpha")
        self.fill = kwargs.get("fill", True)
        # 2026-12-19 item 5：linestyle 接线（此前 _add_patch 不传——描边恒实线，
        # Circle(linestyle='--') 被忽略画实线）。ls 为 mpl 别名。
        self.linestyle = kwargs.get("linestyle", kwargs.get("ls"))
        # 2026-12-30 P2.9：hatch 填充图案接线（mpl Patch hatch——'/'/'\'/'|'/'-'/
        # '+'/'x'/'*'/'.'/'o'/'O' 及组合；None = 无 hatch）。
        self.hatch = kwargs.get("hatch")

    def set_facecolor(self, c):
        self.facecolor = c

    def set_edgecolor(self, c):
        self.edgecolor = c

    def set_color(self, c):
        self.facecolor = c
        self.edgecolor = c

    def set_linewidth(self, lw):
        self.linewidth = lw

    def set_alpha(self, a):
        self.alpha = a

    def get_facecolor(self):
        return self.facecolor

    def get_edgecolor(self):
        return self.edgecolor

    def get_linewidth(self):
        return self.linewidth

    def get_alpha(self):
        return self.alpha

    def get_linestyle(self):
        return self.linestyle

    def set_linestyle(self, ls):
        self.linestyle = ls

    def get_hatch(self):
        return self.hatch

    def set_hatch(self, h):
        self.hatch = h

    # ---- Artist clip 方法（polygon-clipping.py:61 实证
    # patch.set_clip_path(clip_patch)——Rust/Python Patch 类无 clip 通道；
    # 记录到实例属性，渲染端不消费（子集：执行不崩即目标）。
    # matplotlib Artist.set_clip_path(path, transform=None) / set_clip_on。
    def set_clip_path(self, path, transform=None):
        self._clip_path = (path, transform)
        return None

    def get_clip_path(self):
        return getattr(self, '_clip_path', None)

    def set_clip_on(self, clip_on):
        self._clip_on = bool(clip_on)
        return None

    def get_clip_on(self):
        return getattr(self, '_clip_on', True)

    # ---- zorder（mpl Artist.set_zorder——setp 批量消费面）----
    def set_zorder(self, z):
        self._zorder = z
        return None

    def get_zorder(self):
        return getattr(self, '_zorder', 1)

    def set_visible(self, v):
        self._visible = bool(v)
        return None

    def get_visible(self):
        return getattr(self, '_visible', True)

    # ---- get_path（projection-3d-frame.py:52 实证 art3d.pathpatch_2d_to_3d
    # 消费 pathpatch.get_path()——Rectangle/Circle/Polygon 等基类此前无
    # get_path（仅 PathPatch 有 self.path 属性版）致 AttributeError。
    # 通用实现：_patch_payload() 返回 (vertices, closed) → Path 构造
    # （closed=True 补 CLOSEPOLY 码；PathPatch 子类覆盖返回 self.path）。
    def get_path(self):
        from .path import Path as _Path
        verts, closed = self._patch_payload()
        verts = list(verts)
        if closed and len(verts) > 1:
            # mpl 闭合路径语义：CLOSEPOLY 码需重复首顶点（vertices/codes
            # 等长校验——projection-3d-frame.py:52 实证
            # art3d.pathpatch_2d_to_3d → trans.transform_path(path) 消费
            # mpl Path 的等长校验："vertices have shape (4, 2) but your
            # codes have shape (5,)"）。补首顶点副本后 5 顶点/5 码匹配。
            verts = verts + [verts[0]]
            codes = ([_Path.MOVETO] + [_Path.LINETO] * (len(verts) - 2)
                     + [_Path.CLOSEPOLY])
        else:
            codes = ([_Path.MOVETO] + [_Path.LINETO] * (len(verts) - 1)
                     if len(verts) > 1 else [_Path.MOVETO])
        return _Path(verts, codes)

    # ---- mpl Patch/Artist transform 与 3D 接线方法（基类通用——此前仅
    # PathPatch 有，projection-3d-frame.py:52 实证 art3d.pathpatch_2d_to_3d
    # 消费 Rectangle.get_patch_transform() 致 AttributeError。子类覆盖保留
    # （PathPatch 同款实现）。
    def get_patch_transform(self):
        """mpl Patch.get_patch_transform：返回 patch 变换（子集：恒等）。"""
        from .transforms import Affine2D
        return Affine2D()

    def get_transform(self):
        """mpl Patch.get_transform：同 get_patch_transform（默认一致）。"""
        return self.get_patch_transform()

    def set_transform(self, trans):
        """mpl Patch.set_transform：记录变换（子集：渲染端不消费）。"""
        self._transform = trans
        return None

    def set_3d_properties(self, path, z=0, zdir='z', axlim_clip=False):
        """mpl Patch3D.set_3d_properties：记录 3D 属性（子集：记录不投影）。"""
        self._path3d = path
        self._z3d = z
        self._zdir3d = zdir
        return None

    def _patch_payload(self):
        raise NotImplementedError


class Rectangle(_PatchStyleMixin):
    """mpl Rectangle 兼容：xy（左下角）、width、height、angle（度，绕左下角逆时针旋转）。"""

    def __init__(self, xy, width, height, angle=0.0, **kwargs):
        self.x, self.y = float(xy[0]), float(xy[1])
        self.width = float(width)
        self.height = float(height)
        self.angle = float(angle)
        self._init_style(kwargs)

    def _vertices(self):
        a = math.radians(self.angle)
        ca, sa = math.cos(a), math.sin(a)
        pts = [(0.0, 0.0), (self.width, 0.0),
               (self.width, self.height), (0.0, self.height)]
        return [(self.x + px * ca - py * sa, self.y + px * sa + py * ca)
                for px, py in pts]

    def _patch_payload(self):
        return self._vertices(), True


class Circle(_PatchStyleMixin):
    """mpl Circle 兼容：center、radius（按 N_SEGMENTS 段正多边形逼近渲染）。"""

    N_SEGMENTS = 240

    def __init__(self, center, radius, **kwargs):
        self.center = (float(center[0]), float(center[1]))
        self.radius = float(radius)
        self._init_style(kwargs)

    def _vertices(self):
        cx, cy = self.center
        r = self.radius
        n = self.N_SEGMENTS
        return [(cx + r * math.cos(2 * math.pi * i / n),
                 cy + r * math.sin(2 * math.pi * i / n))
                for i in range(n)]

    def _patch_payload(self):
        return self._vertices(), True


class Ellipse(_PatchStyleMixin):
    """mpl Ellipse 兼容：center、width、height（width/height 为全轴长）。"""

    N_SEGMENTS = 240

    def __init__(self, center, width, height, **kwargs):
        self.center = (float(center[0]), float(center[1]))
        self.rx = float(width) / 2.0
        self.ry = float(height) / 2.0
        self._init_style(kwargs)

    def _vertices(self):
        cx, cy = self.center
        n = self.N_SEGMENTS
        return [(cx + self.rx * math.cos(2 * math.pi * i / n),
                 cy + self.ry * math.sin(2 * math.pi * i / n))
                for i in range(n)]

    def _patch_payload(self):
        return self._vertices(), True


class Polygon(_PatchStyleMixin):
    """mpl Polygon 兼容：xy（顶点序列）、closed（是否闭合）。"""

    def __init__(self, xy, closed=True, **kwargs):
        self._xy = [(float(p[0]), float(p[1])) for p in xy]
        self.closed = bool(closed)
        self._init_style(kwargs)

    def _vertices(self):
        return list(self._xy)

    def _patch_payload(self):
        return self._vertices(), self.closed


class PathPatch(_PatchStyleMixin):
    """mpl PathPatch 兼容：将 Path 对象转换为 Patch。

    参数：
        path: Path 对象（含 vertices 和 codes）
        **kwargs: 样式参数（color, facecolor, edgecolor, linewidth 等）

    用法：
        from rsplotlib.path import Path
        p = Path([(0,0), (1,0), (1,1)], [1, 2, 2])
        patch = PathPatch(p, facecolor='red')
        ax.add_patch(patch)
    """

    def __init__(self, path, **kwargs):
        self.path = path
        self._init_style(kwargs)

    def _vertices(self):
        """从 Path 提取顶点（简化：仅处理 vertices）。"""
        if hasattr(self.path, 'vertices'):
            return list(self.path.vertices)
        return []

    def _patch_payload(self):
        return self._vertices(), True

    def set_path(self, path):
        """设置路径。"""
        self.path = path

    def get_path(self):
        """获取路径。"""
        return self.path

    # ---- mpl Patch/Artist transform 与 3D 接线方法（projection-3d-gaussian.py:28
    # 实证 art3d.pathpatch_2d_to_3d 消费链：get_path() → get_patch_transform()
    # → trans.transform_path(path) → set_3d_properties(mpath, z, zdir)。
    # 子集：transform 恒等（mpl Patch.get_transform 默认 self.get_patch_transform
    # 同值）；set_3d_properties 记录 3D 属性（渲染端 Axes3D 占位——z/zdir 投影
    # 未接线，执行不崩即目标）。
    def get_patch_transform(self):
        """ mpl Patch.get_patch_transform：返回 patch 变换（子集：恒等）。"""
        from .transforms import Affine2D
        return Affine2D()

    def get_transform(self):
        """mpl Patch.get_transform：同 get_patch_transform（默认一致）。"""
        return self.get_patch_transform()

    def set_transform(self, trans):
        """mpl Patch.set_transform：记录变换（子集：渲染端不消费）。"""
        self._transform = trans
        return None

    def set_3d_properties(self, path, z=0, zdir='z', axlim_clip=False):
        """mpl Patch3D.set_3d_properties：记录 3D 属性（子集：记录不投影）。"""
        self._path3d = path
        self._z3d = z
        self._zdir3d = zdir
        return None


class FancyBboxPatch(_PatchStyleMixin):
    """mpl FancyBboxPatch 兼容：带圆角的矩形 Patch。

    参数：
        xy: 左下角坐标 (x, y)
        width: 宽度
        height: 高度
        boxstyle: 圆角样式字符串（如 "round", "square", "fancy"）
        rounding_size: 圆角半径（当 boxstyle 含具体数值时使用）
        **kwargs: 样式参数

    用法：
        patch = FancyBboxPatch((0.1, 0.1), 0.8, 0.8,
                              boxstyle="round,pad=0.02", facecolor='lightblue')
        ax.add_patch(patch)
    """

    def __init__(self, xy, width, height, boxstyle="round",
                 rounding_size=None, pad=0.0, mutation_aspect=1.0,
                 mutation_scale=1.0, **kwargs):
        self.x, self.y = float(xy[0]), float(xy[1])
        self.width = float(width)
        self.height = float(height)
        self.boxstyle = boxstyle
        self.rounding_size = rounding_size if rounding_size is not None else 0.1
        self.pad = pad
        self.mutation_aspect = mutation_aspect
        self.mutation_scale = mutation_scale
        self._init_style(kwargs)

    def _parse_boxstyle(self):
        """解析 boxstyle 字符串，提取圆角半径和 padding。"""
        if not isinstance(self.boxstyle, str):
            return self.rounding_size, self.pad

        parts = self.boxstyle.split(",")
        style_name = parts[0].strip()

        rounding = self.rounding_size
        pad = self.pad

        for part in parts[1:]:
            part = part.strip()
            if part.startswith("pad="):
                pad = float(part[4:])
            elif part.startswith("rounding_size="):
                rounding = float(part[13:])

        # 根据 style_name 调整默认值
        if style_name == "square":
            rounding = 0.0
        elif style_name == "round":
            if rounding == 0.1:  # 使用默认
                rounding = min(self.width, self.height) * 0.1

        return rounding, pad

    def _vertices(self):
        """生成带圆角的矩形顶点（简化：使用多边形逼近）。"""
        rounding, pad = self._parse_boxstyle()

        x0, y0 = self.x - pad, self.y - pad
        x1, y1 = self.x + self.width + pad, self.y + self.height + pad

        # 如果圆角为 0，返回简单矩形
        if rounding <= 0:
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

        # 圆角矩形：用 4 段圆弧连接
        # 简化：使用 8 点多边形逼近（每角 2 点）
        r = min(rounding, self.width / 2, self.height / 2)
        vertices = []

        # 左下角圆弧
        for i in range(3):
            angle = math.pi + (math.pi / 2) * i / 2
            vertices.append((x0 + r + r * math.cos(angle),
                            y0 + r + r * math.sin(angle)))

        # 右下角圆弧
        for i in range(3):
            angle = 1.5 * math.pi + (math.pi / 2) * i / 2
            vertices.append((x1 - r + r * math.cos(angle),
                            y0 + r + r * math.sin(angle)))

        # 右上角圆弧
        for i in range(3):
            angle = (math.pi / 2) * i / 2
            vertices.append((x1 - r + r * math.cos(angle),
                            y1 - r + r * math.sin(angle)))

        # 左上角圆弧
        for i in range(3):
            angle = 0.5 * math.pi + (math.pi / 2) * i / 2
            vertices.append((x0 + r + r * math.cos(angle),
                            y1 - r + r * math.sin(angle)))

        return vertices

    def _patch_payload(self):
        return self._vertices(), True

    def set_boxstyle(self, boxstyle):
        """设置圆角样式。"""
        self.boxstyle = boxstyle

    def get_boxstyle(self):
        """获取圆角样式。"""
        return self.boxstyle


class ConnectionPatch(_PatchStyleMixin):
    """mpl ConnectionPatch 兼容：连接两个点或两个 axes 的 Patch。

    参数：
        xyA: 起点坐标或 (axes, point) 元组
        xyB: 终点坐标或 (axes, point) 元组
        coordsA: 坐标系（"data", "axes", "figure"）
        coordsB: 坐标系
        connectionstyle: 连接样式（"arc3", "angle", "bar" 等）
        arrowstyle: 箭头样式
        **kwargs: 样式参数

    用法：
        patch = ConnectionPatch(xyA=(0, 0), xyB=(1, 1),
                              coordsA="data", coordsB="data",
                              arrowstyle="<->", color="blue")
        ax.add_patch(patch)
    """

    def __init__(self, xyA, xyB, coordsA="data", coordsB="data",
                 connectionstyle="arc3", arrowstyle="-",
                 shrinkA=0.0, shrinkB=0.0, **kwargs):
        self.xyA = xyA
        self.xyB = xyB
        self.coordsA = coordsA
        self.coordsB = coordsB
        self.connectionstyle = connectionstyle
        self.arrowstyle = arrowstyle
        self.shrinkA = shrinkA
        self.shrinkB = shrinkB
        self._init_style(kwargs)

    def _vertices(self):
        """返回连接线顶点（简化：直线）。"""
        # 处理 (axes, point) 形式
        if isinstance(self.xyA, tuple) and len(self.xyA) == 2 and hasattr(self.xyA[0], 'transData'):
            ptA = self.xyA[1]
        else:
            ptA = self.xyA

        if isinstance(self.xyB, tuple) and len(self.xyB) == 2 and hasattr(self.xyB[0], 'transData'):
            ptB = self.xyB[1]
        else:
            ptB = self.xyB

        return [tuple(ptA), tuple(ptB)]

    def _patch_payload(self):
        return self._vertices(), False  # 不闭合

    def set_coords(self, xyA=None, xyB=None, coordsA=None, coordsB=None):
        """设置连接坐标。"""
        if xyA is not None:
            self.xyA = xyA
        if xyB is not None:
            self.xyB = xyB
        if coordsA is not None:
            self.coordsA = coordsA
        if coordsB is not None:
            self.coordsB = coordsB

    def get_coords(self):
        """获取连接坐标。"""
        return (self.xyA, self.xyB, self.coordsA, self.coordsB)

# ==================== Patch 基类与 BoxStyle（mpl patches 兼容，2026-12-31） ====================
# colored-hist.py 实证：mpatches.Patch(color=..., label=...)——图例句柄；
# axes-adjustment.py 实证：mpatches.BoxStyle("Round", pad=0, rounding_size=2)
# —— FancyBboxPatch 样式字符串的等价对象形态。


class Patch(_PatchStyleMixin):
    """mpl Patch 兼容基类：通用 Patch（无几何——仅样式载体，图例用）。

    用法：
        mpatches.Patch(color="#468499", label="2018")
        mpatches.Patch(fc="red", ec="black", lw=2, label="A")

    子集：无 _patch_payload 几何（add_patch 时按空多边形处理）；label
    直通（图例消费）。
    """

    def __init__(self, **kwargs):
        self._init_style(kwargs)
        self.label = kwargs.get('label')

    def _patch_payload(self):
        # 空几何（图例句柄语义——渲染无形状；add_patch 消费方跳过空顶点）
        return [], True

    def get_label(self):
        return getattr(self, 'label', None)

    def set_label(self, label):
        self.label = label


class BoxStyle:
    """mpl patches.BoxStyle 兼容（FancyBboxPatch 样式对象形态）。

    用法：
        mpatches.BoxStyle("Round", pad=0, rounding_size=2)
        mpatches.BoxStyle("Round", pad=0.3, rounding_size=None,
                          mutation_aspect=1, mutation_scale=1)

    样式名：Round/Square/Fancy（子集：记录——FancyBboxPatch._parse_boxstyle
    消费字符串形态，此对象形态直通存储）。
    """

    STYLES = ('round', 'square', 'fancy', 'Round', 'Square', 'Fancy')

    def __init__(self, style='round', pad=0.0, rounding_size=None,
                 gap=0.0, mutation_aspect=1.0, mutation_scale=1.0,
                 start=0.0, connectionstyle='angle3,angleA=0,angleB=90'):
        self.style = str(style)
        self.pad = float(pad)
        self.rounding_size = (float(rounding_size) if rounding_size is not None else None)
        self.gap = float(gap)
        self.mutation_aspect = float(mutation_aspect)
        self.mutation_scale = float(mutation_scale)
        self.start = float(start)
        self.connectionstyle = connectionstyle

    def __repr__(self):
        return (f"BoxStyle({self.style!r}, pad={self.pad}, "
                f"rounding_size={self.rounding_size})")

    def _as_string(self):
        """转 FancyBboxPatch boxstyle 字符串（供 _parse_boxstyle 消费）。"""
        s = self.style.lower() if self.style else 'round'
        parts = [s, f'pad={self.pad}']
        if self.rounding_size is not None:
            parts.append(f'rounding_size={self.rounding_size}')
        if self.gap:
            parts.append(f'gap={self.gap}')
        return ','.join(parts)

    def __call__(self, posA, posB):
        """mpl BoxStyle 可调用语义（连接路径生成——子集：直线）。"""
        from .path import Path as _Path
        return _Path([tuple(posA), tuple(posB)], None)
