"""rsplotlib.backend_bases - 渲染基类（matplotlib.backend_bases 兼容子集）。

rs_test 实证需求（windmap.py）：
- ``GraphicsContextBase`` 可子类化（GC 自定义 ``_capstyle`` 属性，
  ``super().__init__()`` 无参调用）；
- ``RendererBase`` 必须为普通 Python 类——windmap.py 经
  ``types.MethodType`` 猴子替换 ``RendererBase.new_gc``（类级 setattr
  可行性前提）。

绘制原语全部 no-op（实际渲染由 Rust plotters 管线完成——本子集仅提供
API 表面避免 AttributeError）。
"""


class GraphicsContextBase:
    """图形上下文基类（子集）：常用样式属性存储 + getter/setter。"""

    def __init__(self, conf=None):
        # conf: mpl 传 rcParams 配置字典——子集吸收（仅消费 capstyle）
        self._capstyle = "butt"
        self._joinstyle = "miter"
        self._linestyle = "solid"
        self._linewidth = 1.0
        self._foreground = (0.0, 0.0, 0.0, 1.0)
        self._facecolor = None
        self._edgecolor = None
        self._antialiased = True
        self._visible = True
        self._hatch = None
        self._dash_offset = 0.0
        self._dashes = ()
        self._clip_on = True
        self._clip_path = None
        self._path_effects = None
        self._skew = None
        self._gid = None
        if conf:
            try:
                cs = conf.get("capstyle")
                if cs:
                    self.set_capstyle(cs)
            except Exception:
                pass

    # ---- 常用 setter/getter（mpl GraphicsContext API 子集）----
    def set_capstyle(self, s):
        self._capstyle = s

    def get_capstyle(self):
        return self._capstyle

    def set_joinstyle(self, s):
        self._joinstyle = s

    def get_joinstyle(self):
        return self._joinstyle

    def set_linewidth(self, w):
        self._linewidth = float(w)

    def get_linewidth(self):
        return self._linewidth

    def set_linestyle(self, ls):
        self._linestyle = ls

    def get_linestyle(self):
        return self._linestyle

    def set_color(self, c, fc=None, ec=None):
        self.set_foreground(c)
        if fc is not None:
            self.set_facecolor(fc)
        if ec is not None:
            self.set_edgecolor(ec)

    def set_foreground(self, c):
        self._foreground = c

    def get_foreground(self):
        return self._foreground

    def set_facecolor(self, c):
        self._facecolor = c

    def get_facecolor(self):
        return self._facecolor

    def set_edgecolor(self, c):
        self._edgecolor = c

    def get_edgecolor(self):
        return self._edgecolor

    def set_antialiased(self, aa):
        self._antialiased = bool(aa)

    def get_antialiased(self):
        return self._antialiased

    def set_visible(self, v):
        self._visible = bool(v)

    def get_visible(self):
        return self._visible

    def set_hatch(self, h):
        self._hatch = h

    def get_hatch(self):
        return self._hatch

    def set_dashes(self, offset, dashes):
        self._dash_offset = offset
        self._dashes = dashes

    def get_dashes(self):
        return (self._dash_offset, self._dashes)

    def set_clip_on(self, v):
        self._clip_on = bool(v)

    def get_clip_on(self):
        return self._clip_on

    def set_clip_path(self, path, clip_box=None):
        self._clip_path = (path, clip_box)

    def get_clip_path(self):
        return self._clip_path

    def set_path_effects(self, effects):
        self._path_effects = effects

    def get_path_effects(self):
        return self._path_effects

    def set_skew(self, skews):
        self._skew = skews

    def get_skew(self):
        return self._skew

    def set_gid(self, gid):
        self._gid = gid

    def get_gid(self):
        return self._gid

    def force_styling(self):
        return None

    def restore_defaults(self):
        return None

    def __repr__(self):
        return f"{type(self).__name__}()"


class RendererBase:
    """渲染器基类（子集）：new_gc 默认实现 + 绘制原语 no-op。

    必须为普通 Python 类——windmap.py 经 types.MethodType 猴子替换
    RendererBase.new_gc（类级 setattr 可行性前提）。
    """

    def __init__(self, mouse_handler=None):
        self._mouse_handler = mouse_handler

    def new_gc(self):
        return GraphicsContextBase()

    # ---- 绘制原语：子集 no-op（实际渲染由 Rust 管线完成）----
    def _noop_draw(self, *args, **kwargs):
        return None

    draw_line = _noop_draw
    draw_points = _noop_draw
    draw_rectangle = _noop_draw
    draw_lrect = _noop_draw
    draw_arc = _noop_draw
    draw_polygon = _noop_draw
    draw_mesh = _noop_draw
    draw_circle = _noop_draw
    draw_text = _noop_draw
    draw_glyph = _noop_draw
    draw_glyphs = _noop_draw
    draw_image = _noop_draw
    draw_page_number = _noop_draw
    draw_dashed_line = _noop_draw
    draw_tex = _noop_draw
    update_from_steps = _noop_draw
    switch_back_mode = _noop_draw

    def __repr__(self):
        return f"{type(self).__name__}()"