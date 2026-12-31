"""clip_path 自定义路径裁剪回归测试（2026-12-31）。

对应路线图 clip_path：mpl Artist.set_clip_path 语义子集——Line/Patch/Text
元素的自定义裁剪路径（数据坐标闭合多边形）。核心不变量：
- Line/Patch/Text 句柄 set_clip_path/get_clip_path 往返
- None 清除裁剪路径
- 创建期 clip_path= 透传（plot/text）
- 像素级裁剪真实生效（越界部分剔除——右边界收缩）
- Text point-in-polygon 门控（路径外文本不绘制）
- 非法输入 ValueError（顶点不足 3 / 非序列）
- 渲染不崩（含 clip_path 元素）
"""

import os
import tempfile

import pytest
from PIL import Image

import rsplotlib.pyplot as plt

# 跨平台临时目录（Windows 无 /tmp——CI 曾因硬编码 /tmp 全部 savefig 失败）
_TMP_DIR = tempfile.gettempdir()


def _line_x_extent(clip=None):
    """渲染水平线 y=5（x 0→10）带/不带 clip_path，返回黑色像素 x 范围。"""
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.plot([0, 10], [5, 5], color="black", linewidth=2, clip_path=clip)
    fig.savefig(os.path.join(_TMP_DIR, "_clip_path_extent.png"), dpi=50)
    plt.close("all")
    img = Image.open(os.path.join(_TMP_DIR, "_clip_path_extent.png")).convert("L")
    w, h = img.size
    px = img.load()
    mid_y = h // 2
    xs = [x for x in range(w) if any(px[x, y] < 100 for y in range(mid_y - 6, mid_y + 6))]
    return (min(xs), max(xs)) if xs else (None, None)


class TestClipPathLineHandle:
    """Line2D 句柄 clip_path（set/get/None 清除 + 创建期透传）。"""

    def test_line_set_get_clip_path_roundtrip(self):
        fig, ax = plt.subplots()
        line = ax.plot([0, 10], [0, 10])[0]
        clip = [(0, 0), (5, 0), (0, 5)]
        line.set_clip_path(clip)
        got = line.get_clip_path()
        assert got == [(0.0, 0.0), (5.0, 0.0), (0.0, 5.0)], f"往返错误: {got}"
        plt.close("all")

    def test_line_clip_path_none_clears(self):
        fig, ax = plt.subplots()
        line = ax.plot([0, 10], [0, 10])[0]
        line.set_clip_path([(0, 0), (5, 0), (0, 5)])
        assert line.get_clip_path() is not None
        line.set_clip_path(None)
        assert line.get_clip_path() is None, "None 清除失败"
        plt.close("all")

    def test_line_creation_clip_path_passthrough(self):
        fig, ax = plt.subplots()
        line = ax.plot([0, 10], [5, 5], clip_path=[(0, 0), (10, 0), (10, 3)])[0]
        assert line.get_clip_path() is not None, "创建期 clip_path 透传失败"
        plt.close("all")

    def test_line_clip_path_insufficient_vertices_raises(self):
        """顶点不足 3 → ValueError。"""
        fig, ax = plt.subplots()
        line = ax.plot([0, 10], [0, 10])[0]
        with pytest.raises(ValueError):
            line.set_clip_path([(0, 0), (1, 1)])  # 2 顶点
        plt.close("all")

    def test_line_clip_path_invalid_type_raises(self):
        """非序列输入 → ValueError/TypeError。"""
        fig, ax = plt.subplots()
        line = ax.plot([0, 10], [0, 10])[0]
        with pytest.raises((ValueError, TypeError)):
            line.set_clip_path("not a path")
        plt.close("all")


class TestClipPathPixelClipping:
    """像素级裁剪真实生效（越界部分剔除）。"""

    def test_clip_path_trims_line_right(self):
        """clip 左半 x∈[0,5]：线右边界应显著收缩（越界右半剔除）。"""
        no_clip = _line_x_extent()
        with_clip = _line_x_extent([(0, 0), (5, 0), (5, 10), (0, 10)])
        assert no_clip[1] is not None and with_clip[1] is not None
        right_shrink = no_clip[1] - with_clip[1]
        assert right_shrink > 20, f"clip_path 未真实裁剪: shrink={right_shrink}"

    def test_clip_path_fully_outside_hides_line(self):
        """clip 完全在线外：线应不可见（全剔除）。"""
        # 线 y=5 x∈[0,10]；clip 在 y∈[20,30]（轴外上方）→ 线全剔除
        fig, ax = plt.subplots(figsize=(5, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.plot([0, 10], [5, 5], color="black", linewidth=2,
                clip_path=[(0, 20), (10, 20), (10, 30), (0, 30)])
        fig.savefig(os.path.join(_TMP_DIR, "_clip_fully_out.png"), dpi=50)
        plt.close("all")
        img = Image.open(os.path.join(_TMP_DIR, "_clip_fully_out.png")).convert("L")
        w, h = img.size
        px = img.load()
        # 线在数据 y=5（轴中部）——扫描线实际 y 位置带，不应有黑色像素
        # 数据 y=5 → 像素 y ≈ h*0.5（y-up 翻转后轴中部）
        line_y = h // 2
        black_near_line = sum(1 for x in range(w) for y in range(line_y - 5, line_y + 5) if px[x, y] < 100)
        # 对照：无 clip 时同位置应有线（基线验证扫描位置正确）
        fig, ax = plt.subplots(figsize=(5, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.plot([0, 10], [5, 5], color="black", linewidth=2)  # 无 clip
        fig.savefig(os.path.join(_TMP_DIR, "_clip_baseline.png"), dpi=50)
        plt.close("all")
        img_b = Image.open(os.path.join(_TMP_DIR, "_clip_baseline.png")).convert("L")
        px_b = img_b.load()
        black_baseline = sum(1 for x in range(w)
                             for y in range(line_y - 5, line_y + 5) if px_b[x, y] < 100)
        # clip 后线位置黑像素应远少于基线（全剔除 → 接近 0；容差抗锯齿残留）
        assert black_near_line < black_baseline // 4, (
            f"完全在外线未剔除: clipped={black_near_line} baseline={black_baseline}"
        )

    def test_no_clip_renders_full_line(self):
        """无 clip_path：线贯穿全幅（基线对照）。"""
        extent = _line_x_extent()
        assert extent[0] is not None and extent[1] is not None
        # 线应跨越大部分绘图宽度（>50%）
        assert extent[1] - extent[0] > 50, f"无裁剪线过短: {extent}"


class TestClipPathText:
    """Text 句柄 clip_path（point-in-polygon 门控）。"""

    def test_text_clip_path_set_get(self):
        fig, ax = plt.subplots()
        t = ax.text(2, 2, "inside", clip_path=[(0, 0), (5, 0), (5, 5), (0, 5)])
        assert t.get_clip_path() is not None
        plt.close("all")

    def test_text_inside_path_renders(self, tmp_path):
        """文本位置在 clip 路径内 → 渲染可见。"""
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        # 文本 (2,2) 在方形 [0,5]×[0,5] 内 → 应渲染
        ax.text(2, 2, "IN", fontsize=14, clip_path=[(0, 0), (5, 0), (5, 5), (0, 5)])
        out = tmp_path / "text_in.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.read_bytes()[:4] == b"\x89PNG"

    def test_text_outside_path_hidden(self):
        """文本位置在 clip 路径外 → 不绘制（像素无文本）。"""
        # 文本 (8,8) 在方形 [0,5]×[0,5] 外 → point-in-polygon 剔除
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.text(8, 8, "OUT", fontsize=14, clip_path=[(0, 0), (5, 0), (5, 5), (0, 5)])
        fig.savefig(os.path.join(_TMP_DIR, "_text_out.png"), dpi=50)
        plt.close("all")
        img = Image.open(os.path.join(_TMP_DIR, "_text_out.png")).convert("L")
        w, h = img.size
        px = img.load()
        # 右上区域（文本 8,8 映射处）不应有黑像素
        # 数据 (8,8) → 像素约 (w*0.8, h*0.2)（y-up 翻转）
        rx, ry = int(w * 0.78), int(h * 0.22)
        black_region = sum(1 for x in range(rx - 10, rx + 10)
                           for y in range(ry - 10, ry + 10) if px[x, y] < 100)
        assert black_region < 30, f"路径外文本未隐藏: {black_region} 黑像素"

    def test_text_clip_path_none_clears(self):
        fig, ax = plt.subplots()
        t = ax.text(2, 2, "t", clip_path=[(0, 0), (5, 0), (5, 5)])
        assert t.get_clip_path() is not None
        t.set_clip_path(None)
        assert t.get_clip_path() is None
        plt.close("all")


class TestClipPathRenderIntegrity:
    """渲染完整性（含 clip_path 元素不崩 + 多元素并存）。"""

    def test_mixed_clip_elements_render(self, tmp_path):
        """clip_path 元素与普通元素并存渲染不崩。"""
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        # 普通线（无 clip）
        ax.plot([0, 10], [1, 1], color="gray")
        # clip 线
        ax.plot([0, 10], [5, 5], color="blue", clip_path=[(0, 0), (5, 0), (5, 10), (0, 10)])
        # clip 文本
        ax.text(2, 8, "clipped", clip_path=[(0, 0), (5, 0), (5, 5), (0, 5)])
        out = tmp_path / "mixed_clip.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.stat().st_size > 500

    def test_clip_path_does_not_affect_other_formats(self, tmp_path):
        """clip_path 元素 SVG/PDF 输出不崩（格式回归）。"""
        fig, ax = plt.subplots()
        ax.plot([0, 10], [0, 10], clip_path=[(0, 0), (5, 0), (0, 5)])
        out_svg = tmp_path / "clip.svg"
        out_pdf = tmp_path / "clip.pdf"
        fig.savefig(str(out_svg), format="svg")
        fig.savefig(str(out_pdf), format="pdf")
        plt.close("all")
        assert out_svg.exists()
        assert out_pdf.exists()
        assert out_pdf.read_bytes()[:5] == b"%PDF-"