"""annotate connectionstyle arc3 曲线箭头回归（第十四批，2026-12-06）。

对照 mpl patches.py Arc3@2992-3027：'arc3,rad=X' 二次 Bézier（控制点
C = 中点 + rad×弦长×垂直——connect(posA, posB) 返回 MOVETO/CURVE3/
CURVE3 路径）——箭尾文本框边缘、箭头尖端标注点（shrink 端点调整）。
- rsplotlib 实现：ArrowSpec + arc_rad（parse_arrowprops 解析 'arc3,rad=X'
  ——裸 arc3 = 0 直线；其他样式忽略——子集）+ draw_annotation_arrow
  曲线采样（N=24 Bézier——双分支：fancy = 采样折线杆 + 端点切线头；
  is_simple（默认样式）= 曲线偏移带多边形 + 切线头三角——双多边形叠加
  接缝不可见）；控制点像素 y 翻转补偿与 mpl 视觉方向一致（推导——
  无 mpl runtime 对照——记录）。
- 字节级守卫：rad=None/0 ≡ 直线（现有路径零变化）。
"""
import pytest

import rsplotlib.pyplot as plt


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestArc3Parse:
    def test_arc3_rad_renders_curve(self, tmp_path):
        # arc3,rad=0.3 → 曲线（与直线字节差异）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"arrowstyle": "->",
                               "connectionstyle": "arc3,rad=0.3"})
        p1 = _bytes(fig, tmp_path / "curve.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0),
                     arrowprops={"arrowstyle": "->"})
        p2 = _bytes(fig2, tmp_path / "straight.png")
        assert p1 != p2

    def test_arc3_bare_straight_guard(self, tmp_path):
        # 裸 'arc3' = rad 0 → 直线（与无 connectionstyle 字节一致）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"arrowstyle": "->", "connectionstyle": "arc3"})
        p1 = _bytes(fig, tmp_path / "bare.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0),
                     arrowprops={"arrowstyle": "->"})
        p2 = _bytes(fig2, tmp_path / "plain.png")
        assert p1 == p2

    def test_arc3_rad_zero_straight_guard(self, tmp_path):
        # rad=0 → 直线——对照 = arrowprops={}（空 dict → Some(默认 ArrowSpec)
        # → 箭头在——隔离 connectionstyle 效果；注意 rsplotlib annotate
        # arrowprops None = 不画箭头（与 mpl 默认 '-|>' 不同——既有子集），
        # 故对照组必须显式空 dict 而非省略。
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=0"})
        p1 = _bytes(fig, tmp_path / "zero.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0), arrowprops={})
        p2 = _bytes(fig2, tmp_path / "empty_props.png")
        assert p1 == p2

    def test_other_style_ignored_guard(self, tmp_path):
        # 其他 connectionstyle（angle 等）忽略（子集——记录）——与空
        # arrowprops 默认箭头渲染一致（对照同 rad=0 守卫——箭头存在恒定）。
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "angle,angleA=0,angleB=90"})
        p1 = _bytes(fig, tmp_path / "angle.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0), arrowprops={})
        p2 = _bytes(fig2, tmp_path / "empty_props.png")
        assert p1 == p2

    def test_rad_sign_opposite_curves(self, tmp_path):
        # rad 正负 → 两侧弯曲（字节差异）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=0.3"})
        p1 = _bytes(fig, tmp_path / "pos.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=-0.3"})
        p2 = _bytes(fig2, tmp_path / "neg.png")
        assert p1 != p2


class TestBothBranches:
    def test_is_simple_default_style_curve(self, tmp_path):
        # 默认样式（is_simple 实心箭头）+ arc3 → 曲线（最常见形态）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=0.4"})
        p1 = _bytes(fig, tmp_path / "simple_curve.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0))
        p2 = _bytes(fig2, tmp_path / "simple_straight.png")
        assert p1 != p2

    def test_fancy_styles_all_render(self, tmp_path):
        # fancy 族全样式 × arc3 渲染（头部 4 变体 × 曲线切线——不崩溃）
        fig, ax = plt.subplots()
        for i, sty in enumerate(["->", "<-", "<->", "-|>", "<|-",
                               "<|-|>", "-", "simple", "wedge"]):
            ax.annotate(f"s{i}", xy=(1 + i * 0.5, 1),
                        xytext=(0, 0 - i * 0.05),
                        arrowprops={"arrowstyle": sty,
                                   "connectionstyle": "arc3,rad=0.2"})
        p = tmp_path / "fancy_all.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_is_simple_vs_fancy_curve_differ(self, tmp_path):
        # 同 rad 两分支曲线字节不同（渲染路径独立）
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=0.3"})
        p1 = _bytes(fig, tmp_path / "simple.png")
        fig2, ax2 = plt.subplots()
        ax2.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"arrowstyle": "->",
                               "connectionstyle": "arc3,rad=0.3"})
        p2 = _bytes(fig2, tmp_path / "fancy.png")
        assert p1 != p2


class TestInteraction:
    def test_shrink_with_curve_renders(self, tmp_path):
        # shrinkA/B + arc3（shrink 端点上的曲线——不崩溃）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        ax.annotate("t", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=0.3",
                               "shrinkA": 5, "shrinkB": 5})
        p = tmp_path / "shrink.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_offset_points_textcoords_curve(self, tmp_path):
        # textcoords='offset points' + arc3 → 曲线
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(1, 1), xytext=(10, 10),
                    textcoords="offset points",
                    arrowprops={"connectionstyle": "arc3,rad=0.3"})
        p = tmp_path / "offset.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_yaxis_transform_curve(self, tmp_path):
        # xycoords='yaxis_transform' + arc3 → 曲线
        fig, ax = plt.subplots()
        ax.annotate("t", xy=(0.5, 0.5), xycoords="yaxis_transform",
                    xytext=(0.2, 0.8), textcoords="axes fraction",
                    arrowprops={"connectionstyle": "arc3,rad=-0.25"})
        p = tmp_path / "ytrans.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_plt_annotate_passthrough(self):
        # plt.annotate 直通 + connectionstyle（返句柄——第八批方向）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        h = plt.annotate("t", xy=(1, 1), xytext=(0, 0),
                        arrowprops={"connectionstyle": "arc3,rad=0.3"})
        assert h is not None
        assert h.get_text() == "t"

    def test_multiple_annotations_mixed_rad(self, tmp_path):
        # 多 annotate 混合 rad（正/负/零——同图渲染）
        fig, ax = plt.subplots()
        ax.annotate("a", xy=(1, 1), xytext=(0, 0),
                    arrowprops={"connectionstyle": "arc3,rad=0.2"})
        ax.annotate("b", xy=(2, 1), xytext=(1, 0),
                    arrowprops={"connectionstyle": "arc3,rad=-0.4"})
        ax.annotate("c", xy=(1.5, 2), xytext=(0.5, 1),
                    arrowprops={"connectionstyle": "arc3"})
        p = tmp_path / "multi.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0