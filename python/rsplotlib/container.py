"""rsplotlib.container - mpl container.py 兼容子集（第二十一批，2026-12-06）。

mpl Container = tuple 子类（container.py:5——__new__(cls, *args, **kwargs)
→ tuple.__new__(cls, args[0]——容器即 artists 元组本身）+ __init__(kl, label)
→ _label 存储（container.py:19-22）+ get_label/set_label = Artist 契约
（container.py:35-36）+ __repr__ "<{type} object of {n} artists>"；_callbacks/
remove/get_children 系 Artist 回调基础设施——rsplotlib 子集跳过（记录）。
ErrorbarContainer（139-168）：lines=(data_line, caplines, barlinecols) 元组
本身 + has_xerr/has_yerr + label；StemContainer（254-286）：(markerline,
stemlines, baseline) namedtuple 样 + label。
rsplotlib errorbar/stem 为单元素渲染（ErrorBar/Stem 元素——无独立艺术家——
全忠实 = 元素分解——重——子集：parts 空/None + has_xerr/has_yerr 原生检测
（Rust yerr/xerr is_some）+ label——BoxPlotHandle 空列表先例——记录）。
PieContainer（mpl 3.11 provisional——rsplotlib pie 返回 (wedges, texts,
autotexts) 三元组 = mpl 旧契约兼容（第五批）——不移植——记录）。
- Rust 侧工厂：_make_errorbar_container/_make_stem_container（axes.rs
  errorbar/stem 构造容器——Rust 避 py.None()/元组组装——Python 侧构造——
  pyo3 call1 tuple 转换天然兼容）。
"""


class Container(tuple):
    """mpl Container 兼容子集——tuple 子类 + label（get_label/set_label——
    _label 存储——legend 同步顺延——记录）。"""

    def __new__(cls, *args, **kwargs):
        return tuple.__new__(cls, args[0])

    def __init__(self, kl, label=None):
        self._label = str(label) if label is not None else None

    def get_label(self):
        """容器 label（mpl Artist.get_label 契约）。"""
        return self._label

    def set_label(self, label):
        """设置 label（字段存储——legend 同步顺延——记录）。"""
        self._label = str(label) if label is not None else None

    def __repr__(self):
        return f"<{type(self).__name__} object of {len(self)} artists>"


class ErrorbarContainer(Container):
    """mpl ErrorbarContainer 兼容子集——容器即 lines 元组 (data_line,
    caplines, barlinecols) + has_xerr/has_yerr + label。rsplotlib errorbar
    单元素（无独立艺术家——data_line=None/caplines=()/barlinecols=() 子集
    ——记录）。"""

    def __init__(self, lines, has_xerr=False, has_yerr=False, label=None):
        super().__init__(lines, label=label)
        self.lines = lines
        self.has_xerr = has_xerr
        self.has_yerr = has_yerr


class StemContainer(Container):
    """mpl StemContainer 兼容子集——(markerline, stemlines, baseline)
    namedtuple 样 + label。rsplotlib stem 单元素（无独立艺术家——三者 None
    子集——stemlines LineCollection 合成顺延——记录）。"""

    def __init__(self, markerline_stemlines_baseline, **kwargs):
        markerline, stemlines, baseline = markerline_stemlines_baseline
        super().__init__(markerline_stemlines_baseline, **kwargs)
        self.markerline = markerline
        self.stemlines = stemlines
        self.baseline = baseline


def _make_errorbar_container(has_xerr, has_yerr, label=None):
    """Rust errorbar 容器构造入口——lines=(None, (), ()) 子集（rsplotlib
    单元素无独立艺术家——记录）。"""
    return ErrorbarContainer((None, (), ()), has_xerr=has_xerr,
                             has_yerr=has_yerr, label=label)


def _make_stem_container(label=None):
    """Rust stem 容器构造入口——markerline/stemlines/baseline = None 子集
    （无独立艺术家——stemlines LineCollection 合成顺延——记录）。"""
    return StemContainer((None, None, None), label=label)