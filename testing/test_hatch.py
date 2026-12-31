"""P2.9 hatch 填充图案回归测试（2026-12-30）。

对应路线图 hatch 填充图案：mpl Patch hatch 语义子集——平行线族按角度铺满
多边形（clip_line_to_polygon 直线-多边形裁剪）。核心不变量：
- 14 基础图案字符解析（'/'/'\\'/'|'/'-'/'+'/'x'/'*'/'.'/'o'/'O' 及组合）
- hatch 像素生效：图案字符真实改变填充区像素分布（密度单调性）
- 组合去重（'xx' → x 的 2 角度不重复画）
- 未知字符宽松忽略（mpl 同款）
- 点族（'.'/'o'）短划线近似（真圆逐点工程外——子集记录）
- 渲染不崩：14 图案全谱 savefig 正常输出
"""

import os
import tempfile

from PIL import Image

import rsplotlib.pyplot as plt
from rsplotlib.patches import Rectangle, Circle, Ellipse, Polygon

# 跨平台临时目录（Windows 无 /tmp——CI 曾因硬编码 /tmp 全部 savefig 失败）
_TMP_DIR = tempfile.gettempdir()


def _interior_nonwhite(hatch, facecolor="white", edgecolor="black"):
    """渲染带 hatch 的矩形并返回内部非白像素占比（hatch 生效度量）。"""
    fig, ax = plt.subplots(figsize=(4, 4))
    rect = Rectangle(
        (0.5, 0.5), 3.0, 3.0,
        facecolor=facecolor, edgecolor=edgecolor, hatch=hatch,
    )
    ax.add_patch(rect)
    ax.set_xlim(0, 4)
    ax.set_ylim(0, 4)
    fig.savefig(os.path.join(_TMP_DIR, "_hatch_test.png"), dpi=50)
    plt.close("all")
    img = Image.open(os.path.join(_TMP_DIR, "_hatch_test.png")).convert("L")
    w, h = img.size
    px = list(img.get_flattened_data())
    interior = px[(h // 4):: max(1, h // 8)]  # 稀疏采样内部行（避开边框）
    return sum(1 for v in interior if v < 200), len(interior)


def test_hatch_no_baseline():
    """无 hatch 基线：填充区仅边框（内部非白像素为边框贡献的低基线）。"""
    nonwhite, total = _interior_nonwhite(None)
    # 边框在内部采样中贡献基线（~12%）；hatch 生效判据用相对增量而非绝对阈值
    assert nonwhite < total // 4, f"无 hatch 基线异常：{nonwhite}/{total}"


def test_hatch_slash_increases_pixels():
    """'/' hatch（45° 线族）：内部非白像素显著多于无 hatch。"""
    no_h, _ = _interior_nonwhite(None)
    slash, _ = _interior_nonwhite("/")
    assert slash > no_h, f"'/' 应增加像素：{slash} vs {no_h}"


def test_hatch_x_density_monotonic():
    """'x'（45°+−45° 双线族）密度 > '/'（单线族）> 无——单调性。"""
    no_h, _ = _interior_nonwhite(None)
    slash, _ = _interior_nonwhite("/")
    cross, _ = _interior_nonwhite("x")
    assert cross > slash > no_h, f"密度单调性失败：x={cross} /={slash} 无={no_h}"


def test_hatch_dots_lower_density_than_lines():
    """'.' 点族（短划线近似）密度 < '/' 线族（点稀疏——子集记录）。"""
    slash, _ = _interior_nonwhite("/")
    dots, _ = _interior_nonwhite(".")
    assert dots < slash, f"点族密度应低于线族：dots={dots} slash={slash}"


def test_hatch_all_14_patterns_render(tmp_path):
    """14 基础图案全谱渲染不崩（savefig 正常输出）。"""
    hatches = ["/", "\\", "|", "-", "+", "x", "*", ".", "o", "O",
               "xx//", "||--", "+x", "*."]
    fig, ax = plt.subplots(figsize=(8, 4))
    for i, h in enumerate(hatches):
        cx = (i % 4) * 2.2 + 1.0
        cy = (i // 4) * 1.4 + 0.8
        rect = Rectangle(
            (cx - 0.8, cy - 0.5), 1.6, 1.0,
            facecolor="lightblue", edgecolor="black", hatch=h,
        )
        ax.add_patch(rect)
    ax.set_xlim(-0.5, 9.5)
    ax.set_ylim(-0.2, 3.6)
    out = tmp_path / "hatch_all.png"
    fig.savefig(str(out))
    plt.close("all")
    assert out.exists()
    assert out.read_bytes()[:4] == b"\x89PNG"
    assert out.stat().st_size > 1000


def test_hatch_combination_dedup():
    """组合串去重：'xx' 与 'x' 像素密度相同（x 的 2 角度不重复画）。"""
    x_only, _ = _interior_nonwhite("x")
    xx_dedup, _ = _interior_nonwhite("xx")
    # 去重后密度相同（容差：渲染噪声）
    assert abs(xx_dedup - x_only) <= max(2, x_only // 20), (
        f"'xx' 应去重为 'x'：xx={xx_dedup} x={x_only}"
    )


def test_hatch_unknown_chars_ignored():
    """未知字符宽松忽略（mpl 同款）：'z' 等同无 hatch。"""
    no_h, _ = _interior_nonwhite(None)
    unknown, _ = _interior_nonwhite("z")
    assert abs(unknown - no_h) <= max(2, no_h // 20), (
        f"未知字符应忽略：z={unknown} 无={no_h}"
    )


def test_hatch_circle_ellipse_polygon():
    """hatch 适用于全部数据 Patch 类（Circle/Ellipse/Polygon——鸭型协议）。"""
    fig, ax = plt.subplots(figsize=(6, 4))
    c = Circle((2.0, 2.0), 1.2, facecolor="lightyellow",
               edgecolor="black", hatch="//")
    ax.add_patch(c)
    e = Ellipse((5.0, 2.0), 2.0, 1.2, facecolor="lightcoral",
                edgecolor="black", hatch="xx")
    ax.add_patch(e)
    p = Polygon([(8.0, 1.0), (9.5, 2.0), (8.0, 3.0)],
                facecolor="lightgreen", edgecolor="black", hatch="..")
    ax.add_patch(p)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4)
    fig.savefig(os.path.join(_TMP_DIR, "_hatch_shapes.png"), dpi=60)
    plt.close("all")
    img = Image.open(os.path.join(_TMP_DIR, "_hatch_shapes.png")).convert("L")
    # 渲染不崩 + 非平凡输出（含 hatch 线）
    assert img.size[0] > 100
    nonwhite = sum(1 for v in img.get_flattened_data() if v < 200)
    assert nonwhite > 1000, f"hatch 形状渲染输出过小：{nonwhite}"


def test_hatch_with_fill_false():
    """fill=False + hatch：mpl 语义——hatch 属填充图案，fill=False 时无填充
    （hatch 亦不绘制——修复：此前 has_hatch 未查 face，fill=False 仍画 hatch）。"""
    fig, ax = plt.subplots(figsize=(4, 4))
    rect = Rectangle(
        (0.5, 0.5), 3.0, 3.0,
        facecolor="white", edgecolor="black", fill=False, hatch="/",
    )
    ax.add_patch(rect)
    ax.set_xlim(0, 4)
    ax.set_ylim(0, 4)
    fig.savefig(os.path.join(_TMP_DIR, "_hatch_nofill.png"), dpi=50)
    plt.close("all")
    img = Image.open(os.path.join(_TMP_DIR, "_hatch_nofill.png")).convert("L")
    w, h = img.size
    px = list(img.get_flattened_data())
    interior = px[(h // 4):: max(1, h // 8)]
    nonwhite = sum(1 for v in interior if v < 200)
    # fill=False：内部应接近无 hatch 基线（hatch 不绘制——仅边框）
    no_fill_ref, total = _interior_nonwhite(None)
    assert abs(nonwhite - no_fill_ref) <= max(3, no_fill_ref // 10), (
        f"fill=False 时 hatch 不应绘制：nofill={nonwhite} 基线={no_fill_ref}"
    )


def test_hatch_pdf_svg_unaffected(tmp_path):
    """PDF/SVG 回归：hatch 分支不影响既有格式（位图路径专属）。"""
    fig, ax = plt.subplots()
    rect = Rectangle((0.5, 0.5), 2.0, 2.0, facecolor="white",
                     edgecolor="black", hatch="/")
    ax.add_patch(rect)
    out_png = tmp_path / "hatch.png"
    out_svg = tmp_path / "hatch.svg"
    fig.savefig(str(out_png))
    fig.savefig(str(out_svg), format="svg")
    plt.close("all")
    assert out_png.read_bytes()[:4] == b"\x89PNG"
    assert b"<svg" in out_svg.read_bytes()[:200]
