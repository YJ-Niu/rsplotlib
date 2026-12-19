"""快速收益包 #3 回归（第十八批，2026-12-06）—— stem/step mpl 忠实偏差合集。

对照 mpl _axes.py stem 体（3484-3539）：
- linefmt 默认 "C0-"（循环色 0 固定）+ _process_plot_format 复合解析；
  markerfmt None→'o'/''→' '（3489-3493——显式无标记）；markercolor None→
  linecolor（3500）。
- **stemlines = vlines(locs, bottom, heads, colors=linecolor, ...)**（3510-
  3513——linewidth = vlines 默认 = rcParams lines.linewidth 1.5）；
  **baseline = plot(min(locs)..max(locs) at bottom, color=basecolor)**（3530-
  3532——basefmt 默认 "C3-" 循环色 3——水平基线）。
- rsplotlib 修复：① stem 色硬编码纯蓝 (0,0,200)→default_color(0)（legend
  default_color(idx) cycle 不一致记录）；② linewidth 1.0→lines.linewidth
  消费（fallback 1.5——渲染/legend 不一致既有修复）；③ baseline 水平线
  补全（C3 循环色 3——x 有限跨度——log ty(0)=-inf 守卫）；④ markerfmt ''/
  ' '→无标记（pyplot 条件透传 + 渲染守卫）；⑤ step linewidth 三层同步
  （pyplot None + pyfuncs/axes Option + fn 级解析——Step 元素+legend 双消费
  ——渲染零改动）。
- 顺延（记录）：SVG alpha（探针实证 gap——injection 机制）、stem/step
  linestyle dash、stem 容器返回（StemContainer）、stem orientation、step
  color_idx。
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


X = [1.0, 2.0, 3.0, 4.0]
Y = [1.0, 4.0, 2.0, 3.0]


class TestStemFixes:
    def test_markerfmt_empty_no_marker(self, tmp_path):
        # markerfmt='' → 无标记（mpl 3492-3493 ''→' ' 语义）——与 'o' 字节差异
        fig, ax = plt.subplots()
        ax.stem(X, Y, markerfmt='')
        p1 = _bytes(fig, tmp_path / "nomark.png")
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y, markerfmt='o')
        p2 = _bytes(fig2, tmp_path / "mark.png")
        assert p1 != p2

    def test_markerfmt_none_default_marker(self, tmp_path):
        # markerfmt=None → 'o' 默认（mpl 3489-3491——pyplot 条件透传）——
        # ≡ 显式 'o' 字节一致（plt 层——pyplot 归一确定）
        fig, ax = plt.subplots()
        plt.stem(X, Y)
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        plt.stem(X, Y, markerfmt='o')
        p2 = _bytes(fig2, tmp_path / "o.png")
        assert p1 == p2

    def test_linewidth_style_effect_stem(self, tmp_path):
        # lines.linewidth style override → stem 线宽跟随（解析消费——
        # markerfmt='' 隔离线宽效果）
        style_mod.use({"lines.linewidth": 4.0})
        fig, ax = plt.subplots()
        ax.stem(X, Y, markerfmt='')
        p1 = _bytes(fig, tmp_path / "thick.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.stem(X, Y, markerfmt='')
        p2 = _bytes(fig2, tmp_path / "thin.png")
        assert p1 != p2

    def test_baseline_rendered_smoke(self, tmp_path):
        # baseline 水平线补全（视觉新增元素——字节级需旧版对照不可行——
        # smoke + 代码审查——记录）
        fig, ax = plt.subplots()
        ax.stem(X, Y, markerfmt='')
        p = tmp_path / "bl.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_stem_smoke_default(self, tmp_path):
        # stem 默认渲染（color/linewidth 解析 + baseline 补全——不崩溃）
        fig, ax = plt.subplots()
        ax.stem(X, Y)
        p = tmp_path / "smoke.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_stem_legend_smoke(self, tmp_path):
        # stem with label → legend 正常（linewidth 解析同步——不崩溃）
        fig, ax = plt.subplots()
        ax.stem(X, Y, label="s")
        ax.legend()
        p = tmp_path / "legend.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0


class TestStepLinewidth:
    def test_step_linewidth_style_effect(self, tmp_path):
        # lines.linewidth style override → step 线宽跟随（三层同步解析）
        style_mod.use({"lines.linewidth": 4.0})
        fig, ax = plt.subplots()
        ax.step(X, Y)
        p1 = _bytes(fig, tmp_path / "thick.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y)
        p2 = _bytes(fig2, tmp_path / "thin.png")
        assert p1 != p2

    def test_step_explicit_overrides_style(self, tmp_path):
        # 显式 linewidth 优先于 style override（显式 > override）
        style_mod.use({"lines.linewidth": 4.0})
        fig, ax = plt.subplots()
        ax.step(X, Y, linewidth=1.0)
        p1 = _bytes(fig, tmp_path / "ex.png")
        style_mod.use('default')
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y, linewidth=1.0)
        p2 = _bytes(fig2, tmp_path / "ex2.png")
        assert p1 == p2

    def test_step_default_lines_width(self, tmp_path):
        # 默认（无 linewidth）→ lines.linewidth 消费（fallback 1.5）——
        # ≠ 显式 1.0（字节差异证明默认 1.5）
        fig, ax = plt.subplots()
        ax.step(X, Y)
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.step(X, Y, linewidth=1.0)
        p2 = _bytes(fig2, tmp_path / "lw1.png")
        assert p1 != p2

    def test_plt_step_passthrough(self, tmp_path):
        # plt.step 模块级直通（linewidth=None → Rust 解析）
        fig, ax = plt.subplots()
        plt.step(X, Y)
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0