class PathCollection:
    def __init__(self, paths):
        self.paths = paths
        self.zorder = None

    def set_zorder(self, zorder):
        self.zorder = zorder


class LineCollection:
    def __init__(self, segments, colors=None, linewidths=None, linestyle=None,
                 alpha=None, antialiaseds=None, zorder=None):
        self.segments = segments
        self.colors = colors
        self.linewidths = linewidths
        self.linestyle = linestyle
        self.alpha = alpha
        self.antialiaseds = antialiaseds
        self.zorder = zorder
        self.cmap = None
        self.vmin = None
        self.vmax = None
        # 第十六批：数组数据源（mpl set_array@2362——标量序列 → cmap 查色；
        # add-time 解析——见 pyplot _add_collection 钩子）。
        self.array = None
        # 第二十七批：活更新 plumbing——owner（Axes 引用——_add_collection
        # 赋值）+ start（首 push 元素索引）+ n（push 数——set_colors/
        # set_linewidths 的 n-or-1 broadcast 校验——mpl live 语义）。
        self._owner = None
        self._start = None
        self._n = None

    def set_array(self, A):
        """设置数据值（mpl LineCollection.set_array 契约——标量序列；长度
        校验在 add 时（既有 colors 通道 n-or-1 严格——ValueError）；
        (N,3)/(N,4) 三元组直接色 = colors 通道已覆盖（子集记录））。"""
        self.array = A

    def set_cmap(self, cmap):
        self.cmap = cmap

    def set_clim(self, vmin, vmax):
        self.vmin = vmin
        self.vmax = vmax

    def set_zorder(self, zorder):
        self.zorder = zorder

    def set_label(self, label):
        self.label = label

    def set_colors(self, colors):
        """mpl LineCollection.set_colors（live——第二十七批）——色串序列或
        单色串；add 后 → _owner.set_line_colors 实时更新 N 个 Line 元素
        （mpl live 语义——collections 为 live artist）；add 前 → 存
        self.colors（_add_collection 消费——既有路径）。长度校验 n-or-1
        rsarray 语义——第九批先例）；array+cmap 数值色
        路径顺延（set_array 复杂——记录）。"""
        self.colors = colors
        if self._owner is None:
            return
        n = self._n
        if isinstance(colors, str):
            seq = [colors] * n
        else:
            seq = [str(c) for c in colors]
            if len(seq) not in (n, 1):
                raise ValueError(
                    f"colors has wrong length — expected {n} or 1, got {len(seq)}")
            if len(seq) == 1:
                seq = seq * n
        self._owner.set_line_colors(self._start, seq)

    def set_linewidths(self, lw):
        """mpl LineCollection.set_linewidths（live——第二十七批）——标量或
        序列；add 后 → _owner.set_line_linewidths 实时更新；add 前 → 存。
        长度校验 n-or-1 严格（ValueError）。"""
        self.linewidths = lw
        if self._owner is None:
            return
        n = self._n
        if isinstance(lw, (int, float)):
            seq = [float(lw)] * n
        else:
            seq = [float(v) for v in lw]
            if len(seq) not in (n, 1):
                raise ValueError(
                    f"linewidths has wrong length — expected {n} or 1, got {len(seq)}")
            if len(seq) == 1:
                seq = seq * n
        self._owner.set_line_linewidths(self._start, seq)


class PolyCollection:
    """mpl PolyCollection 兼容：多边形集合。

    参数：
        verts: 多边形顶点列表（每个元素是一个顶点列表）
        closed: 是否闭合（默认 True）
        array: 颜色映射数组（可选）
        cmap: 颜色映射（可选）
        **kwargs: 样式参数（facecolors, edgecolors, linewidths, alpha 等）

    用法：
        verts = [
            [(0, 0), (1, 0), (1, 1)],  # 三角形 1
            [(2, 2), (3, 2), (3, 3)],  # 三角形 2
        ]
        coll = PolyCollection(verts, facecolors='red', edgecolors='black')
        ax.add_collection(coll)
    """

    def __init__(self, verts, closed=True, array=None, cmap=None,
                 facecolors=None, edgecolors=None, linewidths=None,
                 alpha=None, antialiased=True, zorder=None, **kwargs):
        self.verts = verts
        self.closed = closed
        self.array = array
        self.cmap = cmap
        self.facecolors = facecolors or kwargs.get("fc")
        self.edgecolors = edgecolors or kwargs.get("ec")
        self.linewidths = linewidths or kwargs.get("lw")
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_offsets(self, offsets):
        """设置多边形位置偏移。"""
        self.offsets = offsets

    def get_offsets(self):
        """获取多边形位置偏移。"""
        return getattr(self, 'offsets', None)

    def set_array(self, A):
        """设置颜色映射数组。"""
        self.array = A

    def set_cmap(self, cmap):
        """设置颜色映射。"""
        self.cmap = cmap

    def set_facecolors(self, colors):
        """设置填充颜色。"""
        self.facecolors = colors

    def set_edgecolors(self, colors):
        """设置边缘颜色。"""
        self.edgecolors = colors

    def set_linewidths(self, lw):
        """设置线宽。"""
        self.linewidths = lw

    def set_alpha(self, alpha):
        """设置透明度。"""
        self.alpha = alpha

    def set_zorder(self, zorder):
        """设置 z-order。"""
        self.zorder = zorder

    def get_deltas(self):
        """返回 None（PolyCollection 不支持 deltas）。"""
        return None

    def get_path(self):
        """返回 Path 对象（简化：仅第一个多边形）。"""
        if self.verts:
            from .path import Path
            return Path(self.verts[0], None)
        return None

    def _patch_payload(self):
        """鸭型协议：返回第一个多边形（供 add_patch 兼容）。"""
        if self.verts:
            return list(self.verts[0]), self.closed
        return [], self.closed


class QuadMesh:
    """mpl QuadMesh 兼容：四边形网格集合（pcolormesh 底层容器）。

    参数：
        X, Y: 网格节点坐标（(m+1, n+1) 或广播形状；X 可为标量/一维）
        C: 着色的标量数组（(m, n)——经 cmap 映射）
        cmap: 颜色映射名或 Colormap 对象
        norm: Normalize 实例（vmin/vmax 归一——colors.Normalize 兼容）
        shading: 'flat'（默认——节点网格）/'gouraud'（子集：同 flat）
        **kwargs: alpha/zorder 等

    用法（color-wheel.py 实证）：
        coll = QuadMesh(X, Y, C, cmap='viridis')
        ax.add_collection(coll)
    """

    def __init__(self, X, Y, C=None, cmap=None, norm=None, shading='flat',
                 alpha=None, zorder=None, array=None, **kwargs):
        self.X = X
        self.Y = Y
        self.C = C if C is not None else array
        self.cmap = cmap
        self.norm = norm
        self.shading = shading
        self.alpha = alpha
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_array(self, A):
        self.C = A

    def get_array(self):
        return self.C

    def set_cmap(self, cmap):
        self.cmap = cmap

    def get_cmap(self):
        return self.cmap

    def set_norm(self, norm):
        self.norm = norm

    def get_norm(self):
        return self.norm

    def set_offsets(self, offsets):
        self.offsets = offsets

    def get_offset(self):
        return getattr(self, 'offsets', None)

    def set_alpha(self, alpha):
        self.alpha = alpha

    def set_zorder(self, zorder):
        self.zorder = zorder


class EllipseCollection:
    """mpl EllipseCollection 兼容：椭圆集合（CircleCollection 姊妹类）。

    参数：
        X, Y: 中心坐标序列
        widths, heights: 椭圆轴长序列（或标量广播）
        angles: 旋转角度序列（度；默认 0）
        units: 'xy'/'data'/'pixels'（子集：仅记录）
        **kwargs: 样式参数（facecolors/edgecolors/linewidths/alpha/cmap...）

    用法（reference/collection.py 实证）：
        coll = EllipseCollection(widths, heights, angles,
                               units='x', offsets=offsets, transOffset=trans)
    """

    def __init__(self, widths, heights, angles=None, X=None, Y=None,
                 units='x', offsets=None, transOffset=None, array=None,
                 cmap=None, facecolors=None, edgecolors=None,
                 linewidths=None, alpha=None, antialiased=True,
                 zorder=None, **kwargs):
        self.widths = widths
        self.heights = heights
        self.angles = angles if angles is not None else 0.0
        self.X = X
        self.Y = Y
        self.units = units
        self.offsets = offsets
        self.transOffset = transOffset
        self.array = array
        self.cmap = cmap
        self.facecolors = facecolors or kwargs.get('fc')
        self.edgecolors = edgecolors or kwargs.get('ec')
        self.linewidths = linewidths or kwargs.get('lw')
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_offsets(self, offsets, transOffset=None):
        self.offsets = offsets
        if transOffset is not None:
            self.transOffset = transOffset

    def get_offsets(self):
        return self.offsets

    def set_array(self, A):
        self.array = A

    def set_cmap(self, cmap):
        self.cmap = cmap

    def set_facecolors(self, colors):
        self.facecolors = colors

    def set_edgecolors(self, colors):
        self.edgecolors = colors

    def set_linewidths(self, lw):
        self.linewidths = lw

    def set_alpha(self, alpha):
        self.alpha = alpha

    def set_zorder(self, zorder):
        self.zorder = zorder


class CircleCollection:
    """mpl CircleCollection 兼容：圆形集合（PathCollection 子类）。

    参数：
        X, Y: 圆心坐标数组
        radii: 半径数组（可选，默认 1）
        array: 颜色映射数组（可选）
        cmap: 颜色映射（可选）
        **kwargs: 样式参数

    用法：
        coll = CircleCollection([0, 1, 2], [0, 1, 0], radii=0.3)
        coll.set_array(values)
        coll.set_cmap('viridis')
        ax.add_collection(coll)
    """

    N_SEGMENTS = 100  # 用正多边形逼近圆

    def __init__(self, X, Y, radii=None, array=None, cmap=None,
                 facecolors=None, edgecolors=None, linewidths=None,
                 alpha=None, antialiased=True, zorder=None, **kwargs):
        self.X = X
        self.Y = Y
        self.radii = radii if radii is not None else 1.0
        self.array = array
        self.cmap = cmap
        self.facecolors = facecolors or kwargs.get("fc")
        self.edgecolors = edgecolors or kwargs.get("ec")
        self.linewidths = linewidths or kwargs.get("lw")
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def _generate_circle(self, cx, cy, r):
        """生成圆形的顶点列表（N 边形逼近）。"""
        import math
        n = self.N_SEGMENTS
        return [(cx + r * math.cos(2 * math.pi * i / n),
                 cy + r * math.sin(2 * math.pi * i / n))
                for i in range(n)]

    def get_paths(self):
        """返回所有圆形 Path 列表。"""
        from .path import Path
        paths = []
        radii = self.radii if hasattr(self.radii, '__iter__') else [self.radii] * len(self.X)
        for (cx, cy, r) in zip(self.X, self.Y, radii):
            verts = self._generate_circle(cx, cy, r)
            paths.append(Path(verts, None))
        return paths

    def set_offsets(self, offsets):
        """设置位置偏移（更新 X, Y）。"""
        # 简化：偏移应用于所有圆
        self.X = [x + offsets[0] for x in self.X]
        self.Y = [y + offsets[1] for y in self.Y]

    def get_offsets(self):
        """获取位置偏移。"""
        return getattr(self, 'offsets', (0, 0))

    def set_array(self, A):
        """设置颜色映射数组。"""
        self.array = A

    def set_cmap(self, cmap):
        """设置颜色映射。"""
        self.cmap = cmap

    def set_facecolors(self, colors):
        """设置填充颜色。"""
        self.facecolors = colors

    def set_edgecolors(self, colors):
        """设置边缘颜色。"""
        self.edgecolors = colors

    def set_linewidths(self, lw):
        """设置线宽。"""
        self.linewidths = lw

    def set_alpha(self, alpha):
        """设置透明度。"""
        self.alpha = alpha

    def set_zorder(self, zorder):
        """设置 z-order。"""
        self.zorder = zorder
