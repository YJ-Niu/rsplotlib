"""cla/clear() mpl 语义 + get_xlabel/get_ylabel 回归（第二批 2026-12-05）。

旧行为：clear() 别名缺失（仅 cla）；get_xlabel/get_ylabel 缺失
（set_xlabel/set_ylabel 存在但无法读回——docs/API_GAP_ANALYSIS.md 2.2）。
附带发现 cla 重置范围窄于 mpl：mpl __clear（_base.py:1341）重置
children/title/轴标签/scale（回 linear）/ticks/grid/spine/margins/显式
limits 全部回默认，stash 保留 patch 与轴可见性；旧 cla 仅清 elements +
legend 字段（title/xlabel/xlim/scale 跨 clear 残留——意外行为）。
现在：cla 按 mpl __clear 范围重置（镜像 Axes::new 默认值——单一事实
来源；保留结构性链接：self_py / twin_axes / axis_off / facecolor /
projection）；clear() 为其别名（mpl 主名）；get_xlabel/get_ylabel 返回
标签字符串（mpl 返回 Text 对象——子集：直接返回字符串，记录）。
"""

import rsplotlib.pyplot as plt


# ==================== get_xlabel / get_ylabel ====================


def test_get_xlabel_ylabel_roundtrip():
    fig, ax = plt.subplots()
    assert ax.get_xlabel() == ""  # mpl 默认空字符串
    assert ax.get_ylabel() == ""
    ax.set_xlabel("x axis")
    ax.set_ylabel("y axis")
    assert ax.get_xlabel() == "x axis"
    assert ax.get_ylabel() == "y axis"


def test_xlabel_cleared_by_clear():
    # mpl：clear 重置轴标签（axis.clear()）
    fig, ax = plt.subplots()
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    ax.clear()
    assert ax.get_xlabel() == ""
    assert ax.get_ylabel() == ""


# ==================== clear() 别名 + 重置范围（mpl __clear 对齐） ==========


def test_clear_resets_mpl_scope():
    # mpl __clear：children/title/scale（回 linear）/显式 limits 全部重置
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2], label="L")
    ax.set_title("T")
    ax.set_xlabel("X")
    ax.set_xlim(-5, 5)
    ax.set_xscale("log")
    ax.clear()
    assert ax.get_lines() == []
    assert ax.get_title() == ""
    assert ax.get_xlabel() == ""
    assert ax.get_xscale() == "linear"
    lo, hi = ax.get_xlim()
    assert (lo, hi) != (-5.0, 5.0)  # 显式 limits 已重置（回自动）


def test_cla_same_scope_as_clear():
    # cla/clear 互为别名（mpl _subclass_uses_cla 分发——同一操作）
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2])
    ax.set_title("T")
    ax.set_yscale("symlog")
    ax.cla()
    assert ax.get_lines() == []
    assert ax.get_title() == ""
    assert ax.get_yscale() == "linear"


def test_clear_preserves_axis_off(tmp_path):
    # mpl stash 语义：轴可见性（axis_off）跨 clear 保留
    plt.figure()
    ax = plt.gca()
    ax.axis("off")
    ax.plot([1, 2], [1, 2])
    ax.clear()
    ax.plot([1, 2], [1, 2])  # clear 后仍可正常绘图
    p_off = tmp_path / "off.png"
    plt.savefig(str(p_off), dpi=60)

    plt.figure()
    ax2 = plt.gca()
    ax2.plot([1, 2], [1, 2])
    p_on = tmp_path / "on.png"
    plt.savefig(str(p_on), dpi=60)
    # axis_off 跨 clear 仍生效（若被重置则两图相同）
    assert p_off.read_bytes() != p_on.read_bytes()


def test_clear_then_plot_renders(tmp_path):
    # clear 后绘图正常（空轴回退范围 + margin）
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2])
    ax.clear()
    ax.plot([0.5, 1.5], [0.5, 1.5])
    out = tmp_path / "cleared.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_module_cla_still_works():
    # 模块级 plt.cla 回归（清空当前 Axes）
    plt.figure()
    plt.plot([1, 2], [1, 2])
    plt.cla()
    assert plt.gca().get_lines() == []