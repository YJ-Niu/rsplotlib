"""rsplotlib.artist - Artist 基类（matplotlib.artist.Artist 兼容子集）。

rs_test 实证需求（less-is-more.py）：``FilteredArtistList(Artist)`` 子类化 +
``Artist.__init__()`` 无参调用 + ``set_zorder`` 消费；``ax.add_artist(实例)``
直通（Rust Axes.add_artist 已存在——探针实证）。

状态容器子集：可见性/z 序/透明度/裁剪/容器引用；draw 默认抛
NotImplementedError（mpl 同款——子类按需覆写，如 FilteredArtistList）。
"""


class Artist:
    """所有可绘制对象的基类（子集）：状态容器 + 通用访问器。"""

    def __init__(self):
        self._visible = True
        self._pickable = True
        self._zorder = 0.0
        self._alpha = None
        self._clip_on = True
        self._clip_path = None
        self._figure = None
        self._axes = None
        self._picker = None

    # ---- 可见性 / 选取 ----
    def set_visible(self, visible):
        self._visible = bool(visible)

    def get_visible(self):
        return self._visible

    def set_pickable(self, pickable):
        self._pickable = bool(pickable)

    def get_pickable(self):
        return self._pickable

    def set_picker(self, picker):
        self._picker = picker

    def get_picker(self):
        return self._picker

    # ---- Z 序 / 透明度 ----
    @property
    def zorder(self):
        return self._zorder

    @zorder.setter
    def zorder(self, z):
        self._zorder = float(z)

    def set_zorder(self, z):
        self._zorder = float(z)

    def get_zorder(self):
        return self._zorder

    def set_alpha(self, alpha):
        self._alpha = alpha

    def get_alpha(self):
        return self._alpha

    # ---- 裁剪 ----
    def set_clip_on(self, clip_on):
        self._clip_on = bool(clip_on)

    def get_clip_on(self):
        return self._clip_on

    def set_clip_path(self, path, transform=None):
        self._clip_path = (path, transform)

    def get_clip_path(self):
        return self._clip_path

    # ---- 容器引用 ----
    def set_figure(self, fig):
        self._figure = fig

    def get_figure(self):
        return self._figure

    def set_axes(self, axes):
        self._axes = axes

    def get_axes(self):
        return self._axes

    # ---- 绘制 / 移除 ----
    def draw(self, renderer):
        raise NotImplementedError(
            "Artist.draw: rsplotlib 子集未实现直接绘制"
            "（渲染由 Rust 管线完成；子类可覆写组合逻辑）")

    def remove(self):
        self._visible = False
        return None

    def get_tightbbox(self, renderer):
        return None

    def contains(self, mouseevent):
        return (False, {})

    def __repr__(self):
        return f"<{type(self).__name__} object at 0x{id(self):x}>"