"""stem/step linestyle dash compound 解析回归（第二十二批，2026-12-06）。

对照 mpl _process_plot_format@_base.py:122——MATLAB 风格格式串三分
（linestyle/marker/color 任意顺序——None=absent——docstring 示例 'ko'/'.b'/
'r--'/'C2--'）——rsplotlib 既有 parse_fmt_string（axes.rs 2493——plot fmt
同款解析器生产验证 @2770——两字符线型 '--'/'-.' 优先/C+多位循环色/单字符色
rgbcmykw/marker 表 22 字符/重复分量 None/至少一分量）——第二十二批接线：
① stem linefmt 色覆盖（parse_color——'r--'→red——'C0-'→cycle 0）+ linestyle
dash（named pattern 与 Line 臂代码值同表 '--' 3.7/3.2 / ':' 1.0/1.65 / '-.'
6.4/1.6/1.0/1.6——compute_dash_segments 逐茎线切分 + per-run 子段
draw_single_line——axline 第十五批同款先例——bitmap/SVG 双 works）；② step
linestyle 接线（旧 _ 忽略——阶梯折线切分——同款先例）；③ markerfmt 独立
（linefmt marker 忽略——markers 经 markerfmt——mpl stem 语义）。
- solid 守卫：'-'→PathElement（与默认同原语字节一致）；'C0-'/'z?' 等→else
draw_single_line（旧既有原语分歧——'-' PathElement vs 其他 draw_single_line
——从未等价——故 C0/z? 守卫用异路径差异证明而非 ≡ 默认）。
- per_pix 局部计算（Line 臂 1723 同款——chart.plotting_area().dim_in_pixel
——x_min/x_max 函数参作用域——render_elements 顶段）。
"""
import pytest

import rsplotlib.pyplot as plt


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


X = [1.0, 2.0, 3.0, 4.0]
Y = [1.0, 4.0, 2.0, 3.0]


class TestStemDash:
    def test_linefmt_dash_ne_solid(self, tmp_path):
        # linefmt '--' → dash（≠ 默认 solid 字节）
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="--")
        p1 = _bytes(fig, tmp_path / "dash.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_linefmt_dotted_ne_solid(self, tmp_path):
        # ':' dotted ≠ solid
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt=":")
        p1 = _bytes(fig, tmp_path / "dot.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_linefmt_dashdot_ne_solid(self, tmp_path):
        # '-.' dashdot ≠ solid
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="-."
                )
        p1 = _bytes(fig, tmp_path / "dd.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_linefmt_color_plus_dash(self, tmp_path):
        # 'r--' = red + dash（≠ '--' 默认色——色覆盖证据）
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="r--")
        p1 = _bytes(fig, tmp_path / "red.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y, linefmt="--")
        p2 = _bytes(fig2, tmp_path / "dash.png")
        assert p1 != p2

    def test_linefmt_color_c0_vs_red(self, tmp_path):
        # 'C0-'（cycle 0）vs 'r-'（red）——同 else solid 路径——字节差异
        # （色覆盖证据——C0≡default 不可字节证：旧既有原语分歧 PathElement
        # vs draw_single_line——从未等价）
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="C0-")
        p1 = _bytes(fig, tmp_path / "c0.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y, linefmt="r-")
        p2 = _bytes(fig2, tmp_path / "r.png")
        assert p1 != p2

    def test_linefmt_solid_guard(self, tmp_path):
        # '-' ≡ 默认（PathElement 同原语——字节一致守卫——零变化）
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="-")
        p1 = _bytes(fig, tmp_path / "s.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_linefmt_unknown_ne_dash_guard(self, tmp_path):
        # 未知（'z?'）→ parse None → solid 路径（≠ dash——守卫）
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="z?")
        p1 = _bytes(fig, tmp_path / "u.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y, linefmt="--")
        p2 = _bytes(fig2, tmp_path / "dash.png")
        assert p1 != p2

    def test_linefmt_marker_independent(self, tmp_path):
        # '--o' ≡ '--'（linefmt marker 忽略——markers 经 markerfmt——mpl
        # stem 语义——markerfmt 默认 'o' 两者同绘）
        fig, ax = plt.subplots()
        ax.stem(X, Y, linefmt="--o")
        p1 = _bytes(fig, tmp_path / "o.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y, linefmt="--")
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2


class TestStepDash:
    def test_step_dash_ne_solid(self, tmp_path):
        # step linestyle '--' → dash（≠ solid）
        fig, ax = plt.subplots()
        ax.step(X, Y, linestyle="--")
        p1 = _bytes(fig, tmp_path / "dash.png")
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_step_dotted_ne_solid(self, tmp_path):
        # ':' ≠ solid
        fig, ax = plt.subplots()
        ax.step(X, Y, linestyle=":")
        p1 = _bytes(fig, tmp_path / "dot.png")
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_step_dashdot_ne_solid(self, tmp_path):
        # '-.' ≠ solid
        fig, ax = plt.subplots()
        ax.step(X, Y, linestyle="-."
                )
        p1 = _bytes(fig, tmp_path / "dd.png")
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_step_solid_guard(self, tmp_path):
        # '-' ≡ 默认（LineSeries solid 守卫——零变化）
        fig, ax = plt.subplots()
        ax.step(X, Y, linestyle="-")
        p1 = _bytes(fig, tmp_path / "s.png")
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_step_dash_color_combined(self, tmp_path):
        # '--' + color='red' 组合（≠ '--' 默认色）
        fig, ax = plt.subplots()
        ax.step(X, Y, linestyle="--", color="red")
        p1 = _bytes(fig, tmp_path / "c.png")
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y, linestyle="--")
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2