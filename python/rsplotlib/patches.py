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
                 shrinkA=None, shrinkB=None, zorder=None):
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
            dc = _maybe_darken_gray(color)
            self.facecolor = dc
            self.edgecolor = dc
        else:
            self.facecolor = kwargs.get("facecolor", kwargs.get("fc"))
            self.edgecolor = kwargs.get("edgecolor", kwargs.get("ec"))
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