"""API 面回归守卫。

断言 2026-12-05 审计（docs/API_GAP_ANALYSIS.md，审计对象 dev@f7651c9）+
运行时实证确认已存在的符号持续存在且可调用——补齐差距或重构时，误删/
误改会立刻在这里失败。只断言有实证证据的能力；实证缺失的符号在各测试
注释中列明（详见审计报告 2.x 节），不作为断言目标。
"""

import importlib

import rsplotlib
import rsplotlib.pyplot as plt


def test_version():
    assert isinstance(rsplotlib.__version__, str) and rsplotlib.__version__


def test_top_level_exports():
    # 审计：__init__.py 顶层 __all__ = core/api 49 项 + 10 项附加导出
    for name in (
        "pyplot",
        "style",
        "gridspec",
        "ticker",
        "text",
        "GridSpec",
        "MaxNLocator",
        "MultipleLocator",
        "AutoMinorLocator",
        "register_sans_serif_font",
    ):
        assert hasattr(rsplotlib, name), f"rsplotlib.{name} 缺失"


def test_submodules_importable():
    for m in (
        "pyplot",
        "pylab",
        "cm",
        "colors",
        "collections",
        "path",
        "patches",
        "dates",
        "gridspec",
        "ticker",
        "text",
        "core",
        "core.api",
        "figure",
        "layout",
        "layout.gridspec",
        "ticks",
        "ticks.ticker",
        "utils",
        "utils._rcparams",
        "utils._font_resolver",
        "utils.style",
    ):
        importlib.import_module(f"rsplotlib.{m}")


def test_pyplot_key_functions():
    # 审计 + 2026-12-05 实证：pyplot 级确认在位的符号。
    # 实证缺失、勿加入断言（见审计报告 2.1）：violinplot/hexbin/contour/
    # contourf/pcolormesh/pcolor/use（pyplot 级；顶层 rsplotlib.* 亦无
    # violinplot/hexbin/contour/contourf——core/api 定义了但未进 __all__）
    for name in (
        "plot",
        "scatter",
        "bar",
        "barh",
        "hist",
        "imshow",
        "figure",
        "subplots",
        "subplot",
        "savefig",
        "legend",
        "colorbar",
        "tight_layout",
        "subplots_adjust",
        "suptitle",
        "xticks",
        "yticks",
        "xlim",
        "ylim",
        "gcf",
        "gca",
        "clf",
        "close",
        "show",
        "draw",
        "cla",
        "axis",
        "axhline",
        "axvline",
        "annotate",
        "text",
        "fill_between",
        "fill_betweenx",
        "step",
        "stem",
        "pie",
        "boxplot",
        "errorbar",
        "stackplot",
        "axline",
        "imsave",
        "imread",
        "get_cmap",
        "get_fignums",
        "rc",
    ):
        assert callable(getattr(plt, name, None)), f"plt.{name} 缺失或不可调用"


def test_axes_key_methods():
    # 审计 + 实证：Axes 级确认在位的方法。
    # 实证缺失、勿加入断言：get_patch/get_spines/get_facecolor/add_line/
    # get_position/get_children/get_xlabel/get_ylabel/set_zorder/
    # margins(Axes 级)/savefig(Axes 级)/get_xaxis/get_yaxis
    # （后两者是方法不存在——xaxis/yaxis 只有属性形式，见 test_axis_object_api）
    _, ax = plt.subplots()
    for name in (
        "plot",
        "scatter",
        "bar",
        "hist",
        "imshow",
        "text",
        "annotate",
        "legend",
        "grid",
        "cla",
        "set_xlim",
        "set_ylim",
        "set_title",
        "set_xlabel",
        "set_ylabel",
        "tick_params",
        "xticks",
        "yticks",
        "set_xticks",
        "axhline",
        "axvline",
        "twinx",
        "twiny",
        "errorbar",
        "fill_between",
        "fill_betweenx",
        "stackplot",
        "step",
        "stem",
        "pie",
        "boxplot",
        "violinplot",
        "hlines",
        "vlines",
        "set_facecolor",
        "add_patch",
        "add_collection",
        "get_title",
        "get_xlim",
        "get_ylim",
        "margins",
        "set_aspect",
        "pcolormesh",
        "contourf",
        # 第二十批：semilogx 族 OO 方法（plt 级已存在——OO patch 三方法——
        # mpl _axes.py:1804/1858/1905——第十九批测试发现 gap）。
        "semilogx",
        "semilogy",
        "loglog",
    ):
        assert callable(getattr(ax, name, None)), f"Axes.{name} 缺失或不可调用"


def test_axis_object_api():
    # 实证 2026-12-05：ax.xaxis/ax.yaxis 属性存在（Rust Axis pyclass），
    # 修正审计报告 P0-4"属性缺失"的误判。真实差距是 Axis 方法覆盖度
    # （缺 set_minor_formatter/set_ticklabels/set_tick_params 等，见报告 2.3）
    _, ax = plt.subplots()
    for axis in (ax.xaxis, ax.yaxis):
        for name in (
            "set_major_locator",
            "get_major_locator",
            "set_major_formatter",
            "get_major_formatter",
            "set_minor_locator",
            "get_minor_locator",
            "grid",
        ):
            assert callable(getattr(axis, name, None)), (
                f"Axis.{name} 缺失或不可调用"
            )


def test_figure_key_methods():
    # 审计：Rust Figure pymethods（src/figure/figure.rs:85-455）——pytest 实证通过
    fig = plt.figure()
    for name in (
        "subplots_adjust",
        "set_size",
        "set_dpi",
        "suptitle",
        "tight_layout",
        "set_constrained_layout",
        "set_facecolor",
        "clear",
        "axes",
        "remove_axes",
        "clf",
        "add_subplot",
        "add_axes",
        "get_axes",
        "savefig",
        "show",
    ):
        assert callable(getattr(fig, name, None)), f"Figure.{name} 缺失或不可调用"


def test_ticker_classes():
    # 审计：ticks/ticker.py 19 个符号（Tick + 9 Locator + 8 Formatter），
    # 渲染链路（format_ticks 反射）真实可用——pytest 实证通过
    from rsplotlib import ticker

    for name in (
        "MaxNLocator",
        "MultipleLocator",
        "AutoLocator",
        "AutoMinorLocator",
        "FixedLocator",
        "LinearLocator",
        "LogLocator",
        "NullLocator",
        "NullFormatter",
        "FixedFormatter",
        "FormatStrFormatter",
        "ScalarFormatter",
        "LogFormatterSciNotation",
        "FuncFormatter",
        "StrMethodFormatter",
    ):
        assert hasattr(ticker, name), f"rsplotlib.ticker.{name} 缺失"