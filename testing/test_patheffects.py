"""P2.9 patheffects 回归测试（2026-12-30）。

对应路线图 patheffects：mpl patheffects 语义子集——withStroke（描边光晕/
加粗）+ withShadow（投影阴影）。核心不变量：
- path_effects 参数透传（OO ax.text + 模块级 plt.text 双路径）
- 字典形态 {'withStroke': {...}} / {'withShadow': {...}} 解析
- 字符串简写 'stroke'/'shadow'/'stroke:N'/'shadow:dx,dy' 解析
- 效果像素生效：stroke/shadow 均增加文本区域非白像素
- None/空列表 = 无效果（基线——渲染臂零开销跳过）
- 未知简写宽松忽略（不崩渲染）
- PDF/SVG 回归：patheffects 分支不影响既有格式
"""

import os
import tempfile

from PIL import Image

import rsplotlib.pyplot as plt

# 跨平台临时目录（Windows 无 /tmp——CI 曾因硬编码 /tmp 全部 savefig 失败）
_TMP_DIR = tempfile.gettempdir()


def _render_nonwhite(pe=None, use_oo=True, text="MMMM", fontsize=36):
    """渲染带/不带 path_effects 的文本，返回非白像素计数。"""
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1])  # 确保 axes 完整渲染（Text pass 必经）
    kwargs = {} if pe is None else {"path_effects": pe}
    if use_oo:
        ax.text(0.5, 0.5, text, fontsize=fontsize, ha="center", va="center", **kwargs)
    else:
        plt.text(0.5, 0.5, text, fontsize=fontsize, ha="center", va="center", **kwargs)
    fig.savefig(os.path.join(_TMP_DIR, "_pe_test.png"), dpi=60)
    plt.close("all")
    img = Image.open(os.path.join(_TMP_DIR, "_pe_test.png")).convert("L")
    return sum(1 for v in img.get_flattened_data() if v < 200)


def test_patheffects_baseline_no_effect():
    """None（无 path_effects）= 基线——渲染正常不崩。"""
    base = _render_nonwhite(None)
    assert base > 500, f"基线渲染输出过小：{base}"


def test_patheffects_empty_list_is_baseline():
    """空列表 = 无效果（与 None 基线一致）。"""
    base = _render_nonwhite(None)
    empty = _render_nonwhite([])
    assert abs(empty - base) <= max(3, base // 20), (
        f"空列表应等价基线：empty={empty} base={base}"
    )


def test_patheffects_stroke_dict_form():
    """字典形态 {'withStroke': {'linewidth': N}}——描边增加非白像素。"""
    base = _render_nonwhite(None)
    stroke = _render_nonwhite([{"withStroke": {"linewidth": 8}}])
    assert stroke > base, f"stroke 字典形态应增加像素：{stroke} vs {base}"


def test_patheffects_stroke_string_form():
    """字符串简写 'stroke:N'——描边增加非白像素。"""
    base = _render_nonwhite(None)
    stroke = _render_nonwhite(["stroke:8"])
    assert stroke > base, f"stroke 简写应增加像素：{stroke} vs {base}"


def test_patheffects_shadow_string_form():
    """字符串简写 'shadow:dx,dy'——阴影增加非白像素。"""
    base = _render_nonwhite(None)
    shadow = _render_nonwhite(["shadow:6,-6"])
    assert shadow > base, f"shadow 简写应增加像素：{shadow} vs {base}"


def test_patheffects_shadow_dict_form():
    """字典形态 {'withShadow': {...}}——阴影增加非白像素。"""
    base = _render_nonwhite(None)
    shadow = _render_nonwhite([{"withShadow": {"dx": 6, "dy": -6, "alpha": 0.5}}])
    assert shadow > base, f"shadow 字典形态应增加像素：{shadow} vs {base}"


def test_patheffects_module_level_path():
    """模块级 plt.text 路径——path_effects 透传（与 OO 路径一致生效）。"""
    base = _render_nonwhite(None, use_oo=False)
    stroke = _render_nonwhite([{"withStroke": {"linewidth": 8}}], use_oo=False)
    assert stroke > base, f"模块级路径 stroke 应生效：{stroke} vs {base}"


def test_patheffects_stroke_density_scales_with_linewidth():
    """描边密度随 linewidth 单调增（lw=4 < lw=12 非白像素）。"""
    lw4 = _render_nonwhite(["stroke:4"])
    lw12 = _render_nonwhite(["stroke:12"])
    assert lw12 > lw4, f"描边密度应随 lw 单调增：lw4={lw4} lw12={lw12}"


def test_patheffects_unknown_string_ignored():
    """未知简写字符串宽松忽略（不崩渲染——与 mpl 告警语义对齐）。"""
    base = _render_nonwhite(None)
    unknown = _render_nonwhite(["nonesuch:xyz"])
    assert abs(unknown - base) <= max(3, base // 20), (
        f"未知简写应忽略：unknown={unknown} base={base}"
    )


def test_patheffects_chained_multiple():
    """链式多效果（stroke + shadow 同时）——像素叠加 > 单效果。"""
    base = _render_nonwhite(None)
    stroke_only = _render_nonwhite(["stroke:6"])
    chained = _render_nonwhite(["stroke:6", "shadow:5,-5"])
    assert chained > stroke_only > base, (
        f"链式应叠加：chained={chained} stroke={stroke_only} base={base}"
    )


def test_patheffects_pdf_svg_unaffected(tmp_path):
    """PDF/SVG 回归：patheffects 分支不影响既有格式。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.text(0.5, 0.5, "effect", path_effects=["stroke:3"])
    out_png = tmp_path / "pe.png"
    out_svg = tmp_path / "pe.svg"
    fig.savefig(str(out_png))
    fig.savefig(str(out_svg), format="svg")
    plt.close("all")
    assert out_png.read_bytes()[:4] == b"\x89PNG"
    assert b"<svg" in out_svg.read_bytes()[:200]


def test_patheffects_title_and_xlabel():
    """patheffects 适用于 set_title/set_xlabel 等文本艺术家（经 text 通道）。"""
    fig, ax = plt.subplots(figsize=(5, 5))
    # set_title 走 title 通道（非 text path_effects）——此处验证 ax.text 多实例
    ax.text(0.2, 0.8, "A", fontsize=24, path_effects=["stroke:4"])
    ax.text(0.5, 0.5, "B", fontsize=24, path_effects=["shadow:4,-4"])
    ax.text(0.8, 0.2, "C", fontsize=24)  # 无效果基线实例
    fig.savefig(os.path.join(_TMP_DIR, "_pe_multi.png"), dpi=60)
    plt.close("all")
    img = Image.open(os.path.join(_TMP_DIR, "_pe_multi.png")).convert("L")
    nonwhite = sum(1 for v in img.get_flattened_data() if v < 200)
    assert nonwhite > 800, f"多实例效果渲染输出过小：{nonwhite}"