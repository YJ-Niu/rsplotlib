"""快速收益包 #2 回归（第十五批，2026-12-06）—— mpl 忠实小偏差合集。

对照 mpl：
- errorbar fmt 默认 ''（_axes.py:3982 fmt=''）——rsplotlib 旧默认 'o'
  （多画标记）——三层同步修复（Axes/pyfuncs/pyplot）。
- errorbar elinewidth/capthick None → lines.linewidth 回退（mpl
  _axes.py:5480/5483 同款——rsplotlib 旧 1.0 硬编码为偏差——plot 2793
  约定同款）——视觉变化=偏差修正（1.0→1.5）。
- axline linestyle 渲染接线——旧 `let _ = linestyle` 显式丢弃（字段已存
  但渲染恒实线）——named 图案与 Line 臂完全一致（同串同外观）+ dashes=
  编码；"-"/未知 → 实线照旧（字节级守卫）。
- axline linewidth → lines.linewidth 消费（零默认变化 + style 响应）。
- annotate fontsize/color → font.size/text.color 消费（text P0-7/D3
  先例同款——_DEFAULT_ANNOTATE_FONTSIZE=24.0 为离群（text=10、
  mpl=font.size——patch 恒传显式值故 Rust 默认死代码）——patch fontsize
  转换移除 + color None 透传；视觉变化=离群修正（24→10）。
"""
import pytest

import rsplotlib.pyplot as plt
from rsplotlib.utils import style as style_mod


@pytest.fixture(autouse=True)
def _style_reset():
    """测试后恢复默认样式（style.use 修改全局状态——防污染）。"""
    yield
    style_mod.use('default')


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestErrorbarFmt:
    def test_default_no_marker(self, tmp_path):
        # 默认（无 fmt）→ 无标记——与显式 'o' 字节差异
        fig, ax = plt.subplots()
        ax.errorbar([1, 2], [1, 2], yerr=0.2)
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar([1, 2], [1, 2], yerr=0.2, fmt="o")
        p2 = _bytes(fig2, tmp_path / "o.png")
        assert p1 != p2

    def test_explicit_empty_straight_guard(self, tmp_path):
        # fmt='' 显式 ≡ 默认（字节一致）
        fig, ax = plt.subplots()
        ax.errorbar([1, 2], [1, 2], yerr=0.2, fmt="")
        p1 = _bytes(fig, tmp_path / "e.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar([1, 2], [1, 2], yerr=0.2)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_marker_style_in_fmt(self, tmp_path):
        # fmt='s' 标记形状工作（fmt 串路径不变）
        fig, ax = plt.subplots()
        ax.errorbar([1, 2], [1, 2], yerr=0.2, fmt="s")
        p = tmp_path / "s.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0


class TestErrorbarLinewidth:
    def test_default_lines_linewidth(self, tmp_path):
        # 默认 elinewidth → lines.linewidth 消费（fallback 1.5）——与显式
        # 1.0 字节差异（证明默认 ≠ 1.0）
        fig, ax = plt.subplots()
        ax.errorbar([1, 2], [1, 2], yerr=0.2)
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar([1, 2], [1, 2], yerr=0.2, elinewidth=1.0)
        p2 = _bytes(fig2, tmp_path / "lw1.png")
        assert p1 != p2

    def test_style_override_effect(self, tmp_path):
        # lines.linewidth style override → errorbar 跟随（注册表消费）
        style_mod.use({"lines.linewidth": 4.0})
        fig, ax = plt.subplots()
        ax.errorbar([1, 2], [1, 2], yerr=0.2)
        p1 = _bytes(fig, tmp_path / "styled.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.errorbar([1, 2], [1, 2], yerr=0.2)
        p2 = _bytes(fig2, tmp_path / "plain.png")
        assert p1 != p2

    def test_explicit_overrides_style(self, tmp_path):
        # 显式 elinewidth 优先于 style override
        style_mod.use({"lines.linewidth": 4.0})
        fig, ax = plt.subplots()
        ax.errorbar([1, 2], [1, 2], yerr=0.2, elinewidth=1.0)
        p1 = _bytes(fig, tmp_path / "ex.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar([1, 2], [1, 2], yerr=0.2)
        p2 = _bytes(fig2, tmp_path / "st.png")
        assert p1 != p2


class TestAxlineLinestyle:
    def test_dashed_differs_from_solid(self, tmp_path):
        fig, ax = plt.subplots()
        ax.plot([0, 2], [0, 2])
        ax.axline((0, 0), slope=1, linestyle="--")
        p1 = _bytes(fig, tmp_path / "dash.png")
        fig2, ax2 = plt.subplots()
        ax2.plot([0, 2], [0, 2])
        ax2.axline((0, 0), slope=1, linestyle="-")
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_default_solid_guard(self, tmp_path):
        # 默认（无 linestyle）≡ "-"（字节一致——零变化守卫）
        fig, ax = plt.subplots()
        ax.plot([0, 2], [0, 2])
        ax.axline((0, 0), slope=1)
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.plot([0, 2], [0, 2])
        ax2.axline((0, 0), slope=1, linestyle="-")
        p2 = _bytes(fig2, tmp_path / "s.png")
        assert p1 == p2

    def test_dotted_dashdot(self, tmp_path):
        fig, ax = plt.subplots()
        ax.plot([0, 2], [0, 2])
        ax.axline((0, 0), slope=1, linestyle=":")
        p1 = _bytes(fig, tmp_path / "dot.png")
        fig2, ax2 = plt.subplots()
        ax2.plot([0, 2], [0, 2])
        ax2.axline((0, 0), slope=1, linestyle="-.")
        p2 = _bytes(fig2, tmp_path / "dd.png")
        fig3, ax3 = plt.subplots()
        ax3.plot([0, 2], [0, 2])
        ax3.axline((0, 0), slope=1)
        p3 = _bytes(fig3, tmp_path / "solid.png")
        assert p1 != p3 and p2 != p3

    def test_dashes_encoding(self, tmp_path):
        # dashes= 元组编码（Line 臂同款解析）
        fig, ax = plt.subplots()
        ax.plot([0, 2], [0, 2])
        ax.axline((0, 0), slope=1, linestyle="dashes=0.0;3.0,2.0")
        p1 = _bytes(fig, tmp_path / "enc.png")
        fig2, ax2 = plt.subplots()
        ax2.plot([0, 2], [0, 2])
        ax2.axline((0, 0), slope=1)
        p2 = _bytes(fig2, tmp_path / "solid.png")
        assert p1 != p2

    def test_axline_linewidth_style_effect(self, tmp_path):
        # lines.linewidth style override → axline 跟随（零默认变化）
        style_mod.use({"lines.linewidth": 5.0})
        fig, ax = plt.subplots()
        ax.plot([0, 2], [0, 2])
        ax.axline((0, 0), slope=1)
        p1 = _bytes(fig, tmp_path / "styled.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.plot([0, 2], [0, 2])
        ax2.axline((0, 0), slope=1)
        p2 = _bytes(fig2, tmp_path / "plain.png")
        assert p1 != p2


class TestAnnotateDefaults:
    def test_default_fontsize_10_not_24(self, tmp_path):
        # 默认 fontsize → 10（离群修正——与显式 24 字节差异）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0.5, 0.5), fontsize=24)
        p2 = _bytes(fig2, tmp_path / "f24.png")
        assert p1 != p2

    def test_default_equals_explicit_10(self, tmp_path):
        # 默认 ≡ 显式 10（字节一致——决定性守卫）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0.5, 0.5), fontsize=10)
        p2 = _bytes(fig2, tmp_path / "f10.png")
        assert p1 == p2

    def test_default_color_equals_black(self, tmp_path):
        # 默认 color ≡ 'black' 显式（零默认变化守卫）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0.5, 0.5), color="black")
        p2 = _bytes(fig2, tmp_path / "b.png")
        assert p1 == p2

    def test_fontsize_style_effect(self, tmp_path):
        # font.size style override → annotate 跟随（注册表消费）
        style_mod.use({"font.size": 16.0})
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p1 = _bytes(fig, tmp_path / "s16.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_textcolor_style_effect(self, tmp_path):
        # text.color style override → annotate 文本色跟随
        style_mod.use({"text.color": "#ff0000"})
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p1 = _bytes(fig, tmp_path / "red.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        p2 = _bytes(fig2, tmp_path / "blk.png")
        assert p1 != p2

    def test_explicit_fontsize_overrides_style(self, tmp_path):
        # 显式 fontsize 优先于 style override（显式 > override）
        style_mod.use({"font.size": 18.0})
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0.5, 0.5), fontsize=10)
        p1 = _bytes(fig, tmp_path / "ex.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0.5, 0.5), fontsize=10)
        p2 = _bytes(fig2, tmp_path / "ex2.png")
        assert p1 == p2

    def test_plt_annotate_passthrough(self):
        # plt.annotate 默认路径（fontsize/color None 透传——返句柄）
        fig, ax = plt.subplots()
        h = plt.annotate("t", xy=(1, 1), xytext=(0.5, 0.5))
        assert h is not None
        assert h.get_text() == "t"