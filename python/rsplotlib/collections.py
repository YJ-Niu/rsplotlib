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
