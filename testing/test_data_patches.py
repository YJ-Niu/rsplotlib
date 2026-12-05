"""P0-12 回归：数据 Patch 渲染通道（Rectangle/Circle/Ellipse/Polygon 真实渲染）。

旧行为：add_patch 对数据补丁恒 NotImplementedError（仅 FancyArrowPatch）。
现在 Python 侧预计算顶点 → Rust PlotElement::Patch（plotters Polygon 填充 +
逐边描边）。覆盖 mpl 语义：color 同设填充与描边、'auto' 默认循环色填充、
'none' 显式不填充、fill=False、闭合/开放描边、顶点参与 autoscale、对数轴
顶点变换、未知类型仍显式报错。
"""

import pytest

import rsplotlib.pyplot as plt
from rsplotlib.patches import Circle, Ellipse, Polygon, Rectangle


def test_rectangle_renders(tmp_path):
    fig, ax = plt.subplots()
    ax.add_patch(Rectangle((0.0, 0.0), 2.0, 1.0, facecolor="red", edgecolor="black"))
    ax.set_xlim(-1, 4)
    ax.set_ylim(-1, 3)
    out = tmp_path / "rect.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_circle_ellipse_polygon_render(tmp_path):
    fig, ax = plt.subplots()
    ax.add_patch(Circle((1.0, 1.0), 0.6, facecolor="blue"))
    ax.add_patch(Ellipse((3.0, 1.0), 1.2, 0.6, facecolor="green", edgecolor="black"))
    ax.add_patch(Polygon([(5.0, 0.5), (6.0, 1.5), (5.5, 2.0)], facecolor="#ffcc00"))
    ax.set_xlim(0, 7)
    ax.set_ylim(0, 3)
    out = tmp_path / "shapes.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_patch_default_auto_cycle_fill(tmp_path):
    # mpl 'auto'：facecolor 未指定且 fill=True → 默认循环色填充（渲染不崩即通道通）
    fig, ax = plt.subplots()
    ax.add_patch(Rectangle((0.0, 0.0), 1.0, 1.0))
    ax.add_patch(Circle((2.0, 1.0), 0.5))
    out = tmp_path / "auto.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_patch_none_and_fill_false(tmp_path):
    # 'none' 显式不填充 / fill=False 不填充（描边保留）
    fig, ax = plt.subplots()
    ax.add_patch(Rectangle((0.0, 0.0), 1.0, 1.0, facecolor="none", edgecolor="red"))
    ax.add_patch(Rectangle((2.0, 0.0), 1.0, 1.0, fill=False, edgecolor="blue", linewidth=2.0))
    out = tmp_path / "nofill.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_patch_color_sets_both(tmp_path):
    # mpl color= 语义：同时设置填充与描边
    p = Rectangle((0.0, 0.0), 1.0, 1.0, color="red")
    assert p.facecolor == "red" and p.edgecolor == "red"
    fig, ax = plt.subplots()
    ax.add_patch(p)
    out = tmp_path / "color.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_patch_participates_in_autoscale():
    # 顶点参与自动范围：仅一个 0..10 的 Patch → xlim 约 (-0.5, 10.5)（5% 边距）
    fig, ax = plt.subplots()
    ax.add_patch(Rectangle((0.0, 0.0), 10.0, 2.0, facecolor="gray"))
    x0, x1 = ax.get_xlim()
    assert x0 < 0.0 and x1 > 10.0


def test_patch_style_setters(tmp_path):
    p = Rectangle((0.0, 0.0), 1.0, 1.0)
    p.set_facecolor("green")
    p.set_edgecolor("black")
    p.set_linewidth(3.0)
    p.set_alpha(0.5)
    assert p.get_facecolor() == "green"
    assert p.get_edgecolor() == "black"
    assert p.get_linewidth() == 3.0
    assert p.get_alpha() == 0.5
    fig, ax = plt.subplots()
    ax.add_patch(p)
    out = tmp_path / "styled.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_open_polygon_stroke(tmp_path):
    # closed=False：开放多边形只描边不闭合
    fig, ax = plt.subplots()
    ax.add_patch(Polygon([(0.0, 0.0), (1.0, 1.0), (2.0, 0.0)],
                         closed=False, facecolor="none", edgecolor="red", linewidth=2.0))
    out = tmp_path / "open.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_patch_on_log_axis(tmp_path):
    # 对数轴：顶点 log 变换渲染不崩
    fig, ax = plt.subplots()
    ax.set_xscale("log")
    ax.add_patch(Rectangle((1.0, 1.0), 10.0, 10.0, facecolor="blue"))
    out = tmp_path / "log.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_rotated_rectangle_renders(tmp_path):
    fig, ax = plt.subplots()
    ax.add_patch(Rectangle((0.0, 0.0), 2.0, 1.0, angle=30.0, facecolor="purple"))
    ax.set_xlim(-1, 3)
    ax.set_ylim(-1, 3)
    out = tmp_path / "rot.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_unknown_patch_still_raises():
    fig, ax = plt.subplots()
    with pytest.raises(NotImplementedError):
        ax.add_patch(object())