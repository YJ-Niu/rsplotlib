"""P0-13/#18 回归：margins mpl 完整兼容语义（默认 0.05 / getter / 位置双轴 / 校验）。

#18（2026-12-05，用户决策：与 matplotlib 源码一致）：
- y 轴默认边距 0.10 → 0.05（mpl rcParams axes.xmargin/ymargin 均 0.05）
- getter 模式：margins() 无参返回 (xmargin, ymargin)
- 单个位置参数同时设置双轴；两个位置参数依次 x/y
- 位置+关键字混用 TypeError；margin <= -0.5 ValueError（mpl 校验一致）
- 显式 set_xlim/set_ylim 优先；负值向内收缩（zoom in）
"""

import pytest

import rsplotlib.pyplot as plt


def test_default_margins_match_mpl():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 1])
    # mpl 一致：双轴默认边距 0.05（rcParams axes.xmargin/ymargin）
    assert ax.get_xlim() == pytest.approx((-0.5, 10.5))
    assert ax.get_ylim() == pytest.approx((-0.05, 1.05))


def test_margins_get_mode():
    fig, ax = plt.subplots()
    assert ax.margins() == (0.05, 0.05)
    ax.margins(x=0.3)
    assert ax.margins() == pytest.approx((0.3, 0.05))
    # 模块级同样支持 getter（mpl 的 plt.margins 即 Axes.margins 的自动生成转发）
    assert plt.margins() == pytest.approx((0.3, 0.05))


def test_margins_positional_sets_both_axes():
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    ax.margins(0.1)  # 单位置参数：双轴（mpl 语义）
    assert ax.get_xlim() == pytest.approx((-0.1, 1.1))
    assert ax.get_ylim() == pytest.approx((-0.1, 1.1))
    ax.margins(0.2, 0.4)  # 两个位置参数：依次 x/y
    assert ax.get_xlim() == pytest.approx((-0.2, 1.2))
    assert ax.get_ylim() == pytest.approx((-0.4, 1.4))


def test_module_margins_changes_autoscale():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 1])
    plt.margins(0.2, 0.1)
    assert ax.get_xlim() == pytest.approx((-2.0, 12.0))  # 10 × 0.2 = 2
    assert ax.get_ylim() == pytest.approx((-0.1, 1.1))


def test_margins_validation():
    fig, ax = plt.subplots()
    with pytest.raises(ValueError):
        ax.margins(x=-0.5)  # mpl: margin must be greater than -0.5
    with pytest.raises(ValueError):
        ax.margins(-0.6)
    with pytest.raises(TypeError):
        ax.margins(0.1, x=0.2)  # 位置+关键字混用（mpl TypeError）
    with pytest.raises(TypeError):
        ax.margins(0.1, 0.2, 0.3)  # 超过两个位置参数


def test_ax_margins_method():
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    ax.margins(x=0.5)
    assert ax.get_xlim() == pytest.approx((-0.5, 1.5))
    assert ax.get_ylim() == pytest.approx((-0.05, 1.05))  # y 未传，默认 0.05


def test_explicit_xlim_wins_over_margins():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 1])
    ax.set_xlim(1, 2)
    ax.margins(x=0.5)
    assert ax.get_xlim() == (1.0, 2.0)


def test_negative_margin_zooms_in():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 1])
    ax.margins(x=-0.1)
    assert ax.get_xlim() == pytest.approx((1.0, 9.0))  # 两侧各收缩 10%