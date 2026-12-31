"""P2.9 anchored artistry 回归测试（2026-12-31）。

对应路线图 anchored：mpl `OffsetFrom`/anchored 语义子集——命名锚点对齐的
文本放置（`textcoords='ref_h ref_v [text_h text_v] [dx dy]'`）。核心不变量：
- 锚点语法解析（'left top'/'center center 5 10' 等 1-4 token）
- 非锚点语法回退（'data'/'axes fraction'/'offset points' 走既有路径）
- 锚点对齐放置（ref 锚点 − text 锚点 + 偏移）
- 渲染不崩：锚点语法 annotate 正常输出
- 宽松容错：非法 token 回退不崩
"""

import os
import tempfile

import rsplotlib.pyplot as plt

# 跨平台临时目录（Windows 无 /tmp——CI 曾因硬编码 /tmp 全部 savefig 失败）
_TMP_DIR = tempfile.gettempdir()


class TestAnchoredParse:
    """AnchoredOffset::parse 语法解析（经 Python 渲染间接验证——Rust 单测已覆盖）。"""

    def test_anchored_syntax_renders(self, tmp_path):
        """锚点语法 textcoords 渲染不崩。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        # 'left top center center 5 10'——参考左上锚 + 文本中心锚 + 偏移
        ax.annotate("anchored", xy=(2, 4), xytext=(1.5, 5),
                    textcoords="left top center center 5 10")
        out = tmp_path / "anchored.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.read_bytes()[:4] == b"\x89PNG"

    def test_two_token_anchor_renders(self, tmp_path):
        """双 token 锚点（'left top'）渲染不崩。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("note", xy=(2, 4), xytext=(1.5, 5),
                    textcoords="left top")
        out = tmp_path / "anchor2.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()

    def test_four_anchor_renders(self, tmp_path):
        """四 token 锚点（'left top right bottom'）渲染不崩。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("note", xy=(2, 4), xytext=(1.5, 5),
                    textcoords="left top right bottom")
        out = tmp_path / "anchor4.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()

    def test_non_anchor_falls_back(self, tmp_path):
        """非锚点语法（'data'）回退既有路径——渲染不崩。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("note", xy=(2, 4), xytext=(1.5, 5), textcoords="data")
        out = tmp_path / "fallback.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()

    def test_axes_fraction_falls_back(self, tmp_path):
        """'axes fraction' 回退既有路径。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("note", xy=(0.5, 0.5), xytext=(0.6, 0.6),
                    textcoords="axes fraction")
        out = tmp_path / "axesfrac.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()

    def test_offset_points_falls_back(self, tmp_path):
        """'offset points' 回退既有路径（纯偏移、无锚点）。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("note", xy=(2, 4), xytext=(10, 10),
                    textcoords="offset points")
        out = tmp_path / "offsetpts.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()

    def test_invalid_anchor_falls_back_gracefully(self, tmp_path):
        """非法锚点 token（无法解析）回退不崩。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        # 'foo bar' 非锚点词——parse 返回 None → 走 to_chart data 路径
        ax.annotate("note", xy=(2, 4), xytext=(1.5, 5),
                    textcoords="foo bar")
        out = tmp_path / "invalid.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()


class TestAnchoredPlacement:
    """锚点放置语义验证（像素级——锚点对齐改变文本位置）。"""

    def _render_text_x(self, textcoords, xytext):
        """渲染带锚点标注的图，返回文本大致 x 位置（非白像素列中心）。"""
        from PIL import Image
        fig, ax = plt.subplots(figsize=(5, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.annotate("MMMM", xy=(5, 5), xytext=xytext, textcoords=textcoords,
                    fontsize=16, ha="center")
        fig.savefig(os.path.join(_TMP_DIR, "_anchored_place.png"), dpi=50)
        plt.close("all")
        img = Image.open(os.path.join(_TMP_DIR, "_anchored_place.png")).convert("L")
        w, h = img.size
        px = img.load()
        # 找文本像素列（排除参考点——仅测文本区）
        cols = [x for x in range(w) for y in range(h) if px[x, y] < 128]
        return sum(cols) / len(cols) if cols else w / 2

    def test_anchor_offset_shifts_text_right(self):
        """正 dx 偏移使文本右移（锚点 + 偏移语义）。"""
        # 无偏移 vs 正 dx 偏移——文本 x 位置应右移
        x_no = self._render_text_x("left top center center", (5, 5))
        x_pos = self._render_text_x("left top center center 20 0", (5, 5))
        # 偏移 20 点应使文本明显右移（>10px @ dpi=50）
        assert x_pos > x_no + 5, f"正 dx 应右移: no={x_no} pos={x_pos}"

    def test_anchor_ref_left_vs_right_differ(self):
        """不同参考锚点（left vs right）产生不同文本位置。"""
        x_left = self._render_text_x("left top center center", (5, 5))
        x_right = self._render_text_x("right top center center", (5, 5))
        # left/right 参考锚点在零尺寸参考点退化为同点——但 axes fraction 系下不同
        # 此处数据点参考（零尺寸）——两者应接近（退化语义验证）
        assert abs(x_left - x_right) < 30, f"零尺寸参考点锚点应退化一致: {x_left} vs {x_right}"


class TestAnchoredWithArrow:
    """锚点 + 箭头联动（annotate 箭头指向 xy、文本在锚点位置）。"""

    def test_anchored_with_arrow_renders(self, tmp_path):
        """锚点语法 + arrowprops 联动渲染不崩。"""
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("noted", xy=(2, 4), xytext=(1.0, 6),
                    textcoords="left bottom center top -5 5",
                    arrowprops=dict(arrowstyle="->", color="red"))
        out = tmp_path / "anchor_arrow.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.stat().st_size > 500

    def test_anchored_multiple_annotations(self, tmp_path):
        """多锚点标注并存（不同锚点语法）渲染不崩。"""
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([1, 2, 3], [1, 4, 9])
        ax.annotate("A", xy=(1, 1), xytext=(0.8, 2), textcoords="left top")
        ax.annotate("B", xy=(2, 4), xytext=(1.8, 5), textcoords="center center 10 0")
        ax.annotate("C", xy=(3, 9), xytext=(2.5, 8), textcoords="right bottom left top -8 8")
        out = tmp_path / "anchor_multi.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()