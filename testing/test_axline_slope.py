"""axline mpl 签名补齐回归（第二批 2026-12-05）。

旧行为：仅两点形式（xy2 必传位置参数）；slope= 关键字不支持
（docs/API_GAP_ANALYSIS.md 2.2「axline 不支持 slope= 关键字」）；且渲染为
两点间有限段——mpl axline 是无限长直线（_axes.py axline 原文 "Add an
infinitely long straight line"，裁剪在绘图区内）。
现在：mpl Axes.axline 原文语义——axline(xy1, xy2=None, *, slope=None)，
xy2/slope 恰一其一（TypeError "Exactly one of 'xy2' and 'slope' must be
given"，lines.py:1540-1543）；slope 仅线性尺度（非线性 → TypeError
"'slope' cannot be used with non-linear scales"，mpl 一致）；datalim 仅
贡献用户给定点（slope 形式只贡献 xy1）；渲染图表空间无限延伸后裁剪。

无限延伸断言用「同几何 → 同输出」：同一条无限直线的两种定义方式（两点
形式不同定义点 / slope 形式合成方向点）在相同显式范围下裁剪后字节相同
——旧有限段行为下两者必不同（段长不同）。方向点比例取 2 的幂倍数且坐标
取整/半整格，保证裁剪端点浮点运算位级一致（对称显式范围下全部中间值
可精确表示）。
"""

import pytest

import rsplotlib.pyplot as plt


# ==================== 签名与校验（mpl 一致） ====================


def test_axline_two_point_form_still_works(tmp_path):
    # 两点形式回归：既有调用方式不受影响
    fig, ax = plt.subplots()
    ax.axline((0, 0), (1, 1), color='red')
    out = tmp_path / 'two.png'
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_axline_exactly_one_of_xy2_slope():
    # mpl AxLine.__init__（lines.py:1540-1543）：都缺 / 都传 → TypeError
    fig, ax = plt.subplots()
    with pytest.raises(TypeError, match="Exactly one of 'xy2' and 'slope'"):
        ax.axline((0, 0))                    # 都缺
    with pytest.raises(TypeError, match="Exactly one of 'xy2' and 'slope'"):
        ax.axline((0, 0), (1, 1), slope=1)   # 都传
    with pytest.raises(TypeError, match="Exactly one of 'xy2' and 'slope'"):
        plt.axline((0, 0))                   # 模块级同校验


def test_axline_slope_requires_linear_scale(tmp_path):
    # mpl _axes.py axline：slope + 非线性尺度 → TypeError（校验先于恰一其一）
    fig, ax = plt.subplots()
    ax.set_xscale('log')
    with pytest.raises(TypeError, match='non-linear scales'):
        ax.axline((1, 1), slope=1)
    ax.set_xscale('linear')
    ax.set_yscale('symlog')
    with pytest.raises(TypeError, match='non-linear scales'):
        ax.axline((1, 1), slope=1)
    ax.set_yscale('linear')
    ax.axline((1, 1), slope=1)  # 回到线性 → 可用
    out = tmp_path / 'lin.png'
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_axline_slope_kwonly_in_pyplot():
    # mpl pyplot 签名 slope 为仅关键字（*）；位置传入 → 当 xy2 处理报错
    plt.figure()
    with pytest.raises(TypeError):
        plt.axline((0, 0), 1.0)


# ==================== bounds 语义（mpl datalim） ====================


def test_axline_slope_form_datalim_xy1_only():
    # mpl：slope 形式 datalim 只贡献 xy1 → 单点退化范围 pad 1.0
    plt.figure()
    ax = plt.gca()
    ax.axline((2, 3), slope=1)
    lo, hi = ax.get_xlim()
    assert (lo, hi) == pytest.approx((1.0, 3.0), abs=0.01)  # x 退化 {2} → pad 1.0
    lo, hi = ax.get_ylim()
    assert (lo, hi) == pytest.approx((2.0, 4.0), abs=0.01)  # y {3} → pad 1.0


def test_axline_two_point_form_datalim_both_points():
    # 两点形式：两点都贡献（x ∈ [0,5] → 5% margin → (-0.25, 5.25)）
    plt.figure()
    ax = plt.gca()
    ax.axline((0, 0), (5, 5))
    lo, hi = ax.get_xlim()
    assert lo == pytest.approx(-0.25, abs=0.01)
    assert hi == pytest.approx(5.25, abs=0.01)


# ==================== 无限延伸（同几何 → 同输出） ====================


def test_axline_same_line_two_point_vs_slope_same_bytes(tmp_path):
    # 同一条无限直线 y=0.5x：两点形式 (0,0)→(2,1) vs slope 形式
    # (0,0)+slope=0.5（合成方向点 (1,0.5)，比例 2×）——同显式范围下
    # 裁剪等价 → 字节相同。旧有限段行为：段长不同 → 必不同。
    plt.figure()
    ax = plt.gca()
    ax.set_xlim(-10, 10)
    ax.set_ylim(-10, 10)
    ax.axline((0, 0), (2, 1), color='red', linewidth=2)
    p1 = tmp_path / 'two_point.png'
    plt.savefig(str(p1), dpi=80)

    plt.figure()
    ax2 = plt.gca()
    ax2.set_xlim(-10, 10)
    ax2.set_ylim(-10, 10)
    ax2.axline((0, 0), slope=0.5, color='red', linewidth=2)
    p2 = tmp_path / 'slope_form.png'
    plt.savefig(str(p2), dpi=80)
    assert p1.read_bytes() == p2.read_bytes()


def test_axline_extension_defining_points_irrelevant(tmp_path):
    # 同一条无限直线 y=x 不同定义点：(0,0)→(1,1) vs (-8,-8)→(8,8)
    # （方向比例 16×，对称显式范围下裁剪端点全部可精确表示）→ 字节相同。
    # 旧行为：有限段段长不同 → 必不同。
    plt.figure()
    ax = plt.gca()
    ax.set_xlim(-10, 10)
    ax.set_ylim(-10, 10)
    ax.axline((0, 0), (1, 1), color='red', linewidth=2)
    p1 = tmp_path / 'a.png'
    plt.savefig(str(p1), dpi=80)

    plt.figure()
    ax2 = plt.gca()
    ax2.set_xlim(-10, 10)
    ax2.set_ylim(-10, 10)
    ax2.axline((-8, -8), (8, 8), color='red', linewidth=2)
    p2 = tmp_path / 'b.png'
    plt.savefig(str(p2), dpi=80)
    assert p1.read_bytes() == p2.read_bytes()