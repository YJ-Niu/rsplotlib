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
        严格（ValueError——numpy 语义——第九批先例）；array+cmap 数值色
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
