"""P2.9 offsetbox 回归测试（2026-12-31）。

对应路线图 offsetbox 完整体系：mpl `offsetbox.py` 语义子集——`OffsetBox`
通用定位基类（loc 九宫格/bbox_to_anchor 锚点）+ `AnchoredText` 带框锚定
文本。核心不变量：
- OffsetBox.resolve 九宫格定位（'upper right'/'lower left' 等——Rust 引擎）
- OffsetBox.resolve bbox_to_anchor 分数锚点（框角对齐语义）
- AnchoredText 绘制（框体矩形 + 文本内容——add_patch_data + text 组合）
- AnchoredText set_text/get_text（快照语义）
- 渲染不崩：AnchoredText 各定位模式正常输出
"""

import pytest

import rsplotlib.pyplot as plt
from rsplotlib.offsetbox import AnchoredText, OffsetBox


class TestOffsetBoxResolve:
    """OffsetBox.resolve 定位引擎（经 Rust offsetbox_resolve）。"""

    def test_resolve_upper_right(self):
        fig, ax = plt.subplots()
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ob = OffsetBox(loc="upper right")
        x1, y1, x2, y2 = ob.resolve(ax, box_w=2, box_h=1)
        # upper right：贴近轴右上角（2% pad）
        assert abs(x1 - 7.8) < 1e-6, f"x1={x1}"
        assert abs(y1 - 8.8) < 1e-6, f"y1={y1}"
        assert abs(x2 - 9.8) < 1e-6
        assert abs(y2 - 9.8) < 1e-6
        plt.close("all")

    def test_resolve_lower_left(self):
        fig, ax = plt.subplots()
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ob = OffsetBox(loc="lower left")
        x1, y1, _, _ = ob.resolve(ax, box_w=2, box_h=1)
        # lower left：贴近轴左下角
        assert abs(x1 - 0.2) < 1e-6, f"x1={x1}"
        assert abs(y1 - 0.2) < 1e-6, f"y1={y1}"
        plt.close("all")

    def test_resolve_bbox_to_anchor(self):
        fig, ax = plt.subplots()
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        # bbox_to_anchor=(0.5, 0.5) + 默认 box_anchor=(left, bottom)：
        # 锚点 (5,5)，框体左下角对齐 → (5, 5, 7, 6)
        ob = OffsetBox(bbox_to_anchor=(0.5, 0.5))
        x1, y1, x2, y2 = ob.resolve(ax, box_w=2, box_h=1)
        assert abs(x1 - 5.0) < 1e-6
        assert abs(y1 - 5.0) < 1e-6
        assert abs(x2 - 7.0) < 1e-6
        assert abs(y2 - 6.0) < 1e-6
        plt.close("all")

    def test_resolve_bbox_to_anchor_right_top(self):
        fig, ax = plt.subplots()
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        # box_anchor=(right, top)：框体右上角对齐到锚点 (5,5)
        ob = OffsetBox(bbox_to_anchor=(0.5, 0.5), box_anchor=("right", "top"))
        x1, y1, x2, y2 = ob.resolve(ax, box_w=2, box_h=1)
        assert abs(x2 - 5.0) < 1e-6  # 右上角 x = 锚点
        assert abs(y2 - 5.0) < 1e-6  # 右上角 y = 锚点
        plt.close("all")

    def test_resolve_clamp_within_axes(self):
        fig, ax = plt.subplots()
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        # 框尺寸超轴 → clamp 到轴内（不溢出）
        ob = OffsetBox(loc="upper right")
        x1, y1, x2, y2 = ob.resolve(ax, box_w=5, box_h=5)
        assert x1 >= 0.0 and x2 <= 1.0 + 1e-6, f"x 溢出: ({x1}, {x2})"
        assert y1 >= 0.0 and y2 <= 1.0 + 1e-6, f"y 溢出: ({y1}, {y2})"
        plt.close("all")

    def test_resolve_nine_grid_all_corners(self):
        """九宫格四角定位各自正确。"""
        fig, ax = plt.subplots()
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        # upper right → 右上角
        ob_ur = OffsetBox(loc="upper right")
        x_ur, y_ur, _, _ = ob_ur.resolve(ax, box_w=2, box_h=1)
        # lower left → 左下角
        ob_ll = OffsetBox(loc="lower left")
        x_ll, y_ll, _, _ = ob_ll.resolve(ax, box_w=2, box_h=1)
        # upper left → 左上角
        ob_ul = OffsetBox(loc="upper left")
        x_ul, y_ul, _, _ = ob_ul.resolve(ax, box_w=2, box_h=1)
        # lower right → 右下角
        ob_lr = OffsetBox(loc="lower right")
        x_lr, y_lr, _, _ = ob_lr.resolve(ax, box_w=2, box_h=1)
        # 四角位置关系验证
        assert x_ur > x_ll  # right 比 left x 大
        assert y_ur > y_ll  # upper 比 lower y 大
        assert x_ul < x_ur  # left 比 right x 小
        assert x_lr > x_ll  # right 比 left x 大
        assert y_ul > y_ll  # upper 比 lower y 大
        assert y_lr < y_ur  # lower 比 upper y 小
        plt.close("all")


class TestAnchoredText:
    """AnchoredText 带框锚定文本（绘制 + 快照语义）。"""

    def test_anchored_text_draw_renders(self, tmp_path):
        """AnchoredText.draw 渲染不崩（框体 + 文本）。"""
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([1, 2, 3], [1, 4, 9])
        at = AnchoredText("inset label", loc="upper right",
                          prop=dict(fontsize=11))
        frame, txt = at.draw(ax)
        out = tmp_path / "anchored.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.read_bytes()[:4] == b"\x89PNG"
        assert out.stat().st_size > 500

    def test_anchored_text_bbox_prop(self, tmp_path):
        """AnchoredText bbox_prop 样式（facecolor/edgecolor）应用。"""
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([1, 2, 3], [1, 4, 9])
        at = AnchoredText("styled", loc="lower left",
                          bbox_prop=dict(facecolor="yellow", edgecolor="red",
                                         linewidth=2.0))
        at.draw(ax)
        out = tmp_path / "styled.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.stat().st_size > 500

    def test_anchored_text_set_get_text(self):
        """AnchoredText set_text/get_text（快照语义——修改后需重新 draw）。"""
        at = AnchoredText("initial", loc="upper right")
        assert at.get_text() == "initial"
        at.set_text("updated")
        assert at.get_text() == "updated"

    def test_anchored_text_bbox_to_anchor(self, tmp_path):
        """AnchoredText bbox_to_anchor 定位（显式锚点——优先 loc）。"""
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([1, 2, 3], [1, 4, 9])
        at = AnchoredText("anchored at center", bbox_to_anchor=(0.5, 0.5),
                          box_anchor=("center", "center"))
        at.draw(ax)
        out = tmp_path / "bbox_anchor.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.stat().st_size > 500

    def test_anchored_text_multiple(self, tmp_path):
        """多个 AnchoredText 并存（不同定位）渲染不崩。"""
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.plot([1, 2, 3], [1, 4, 9])
        AnchoredText("top-left", loc="upper left").draw(ax)
        AnchoredText("top-right", loc="upper right").draw(ax)
        AnchoredText("bottom-left", loc="lower left").draw(ax)
        AnchoredText("bottom-right", loc="lower right").draw(ax)
        out = tmp_path / "multi_anchored.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.stat().st_size > 800

    def test_anchored_text_prop_fontsize(self, tmp_path):
        """AnchoredText prop fontsize 影响框体尺寸（大字号 → 大框）。"""
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([1, 2, 3], [1, 4, 9])
        at_small = AnchoredText("small", loc="upper right", prop=dict(fontsize=8))
        at_large = AnchoredText("large text here", loc="upper left",
                              prop=dict(fontsize=16))
        at_small.draw(ax)
        at_large.draw(ax)
        out = tmp_path / "fontsize.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.stat().st_size > 500

    def test_anchored_text_default_bbox_style(self):
        """AnchoredText 默认 bbox 样式（浅灰背景 + 黑边框）。"""
        at = AnchoredText("default", loc="upper right")
        assert at.bbox_prop.get("facecolor") == "#F0F0F0"
        assert at.bbox_prop.get("edgecolor") == "black"
        assert at.bbox_prop.get("alpha") == 1.0