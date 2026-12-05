"""P0-13 回归：margins 落地（plt.margins / ax.margins，原为 no-op 空壳）。

默认边距保持既有行为（x=5%、y=10%，视觉零变化）；落地后：
- plt.margins(x, y) / ax.margins(x=, y=) 写入当前 Axes 的边距字段
- 自动计算的范围即时生效；显式 set_xlim/set_ylim 优先
- 负值向内收缩（zoom in），与 mpl 一致
"""

import pytest

import rsplotlib.pyplot as plt


def test_default_margins_unchanged():
    # 锁定既有默认外观：x 边距 5%、y 边距 10%
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 1])
    assert ax.get_xlim() == pytest.approx((-0.5, 10.5))
    assert ax.get_ylim() == pytest.approx((-0.1, 1.1))


def test_module_margins_changes_autoscale():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 1])
    plt.margins(0.2, 0.1)
    assert ax.get_xlim() == pytest.approx((-2.0, 12.0))  # 10 × 0.2 = 2
    assert ax.get_ylim() == pytest.approx((-0.1, 1.1))   # y 未变（默认 0.1）


def test_ax_margins_method():
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    ax.margins(x=0.5)
    assert ax.get_xlim() == pytest.approx((-0.5, 1.5))
    assert ax.get_ylim() == pytest.approx((-0.1, 1.1))  # y 参数未传，保持默认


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