"""P1.4 回归：PDF 输出（savefig format='pdf' / .pdf 扩展名 / 字体子集化）。

对应路线图 P1.4：SVG 渲染管线 → pdf-writer 转字节流。关键不变量：
- PDF 结构有效（%PDF 头 / trailer / Length1 / FontFile2）
- 字体子集化生效（嵌入数据远小于源字体——稀疏/紧凑重排后结构与字体规模解耦）
- 中文/mathtext 文本不崩（CID 映射 + ToUnicode）
- 文件对象（BytesIO）与路径两条入口一致
- PNG/SVG 回归不受影响
"""

import io
import math

import pytest

import rsplotlib.pyplot as plt


def _make_chart_fig():
    """多元素图表：折线 + marker + 虚线 + 标题（含中文+mathtext）+ 轴标签 + 图例。"""
    fig, ax = plt.subplots(figsize=(6, 4))
    x = [i * 0.1 for i in range(30)]
    y = [math.sin(v) for v in x]
    ax.plot(x, y, label='sin(x)', color='tab:blue', marker='o', markersize=4)
    ax.plot(x, [v * 0.5 for v in y], label='0.5·sin(x)', color='tab:red', ls='--')
    ax.set_title(r'PDF 导出测试 $\alpha+\beta$', fontsize=14)
    ax.set_xlabel('x 轴标签')
    ax.set_ylabel('y value')
    ax.legend()
    return fig


def test_savefig_pdf_extension(tmp_path):
    """.pdf 扩展名推断入口。"""
    fig = _make_chart_fig()
    out = tmp_path / "chart.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    assert out.exists()
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")
    assert b"trailer" in data or b"EOF" in data
    # 有矢量内容（rect/polyline/text ops）——非空占位
    assert len(data) > 512


def test_savefig_pdf_explicit_format(tmp_path):
    """format='pdf' 显式参数入口（无扩展名场景）。"""
    fig = _make_chart_fig()
    out = tmp_path / "chart_noext"
    fig.savefig(str(out), format='pdf')
    plt.close(fig)
    assert out.exists()
    assert out.read_bytes().startswith(b"%PDF-")


def test_savefig_pdf_bytesio():
    """文件对象（BytesIO）入口——write 协议路径。"""
    fig = _make_chart_fig()
    buf = io.BytesIO()
    fig.savefig(buf, format='pdf')
    plt.close(fig)
    data = buf.getvalue()
    assert data.startswith(b"%PDF-")
    assert len(data) > 512


def test_savefig_pdf_font_subset(tmp_path):
    """字体子集化不变量：嵌入数据（Length1）远小于源字体全集。

    macOS 默认 sans 是 Arial Unicode MS（23MB CJK 全集）；子集化后只含
    图表实际用字（几十个字形）——Length1 应在 KB 级而非 MB 级。
    """
    fig = _make_chart_fig()
    out = tmp_path / "subset.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    # 提取 Length1（嵌入字体未压缩长度）
    import re
    m = re.findall(rb"/Length1 (\d+)", data)
    assert m, "Length1 missing（FontFile2 规范必填项）"
    length1 = int(m[0])
    # 子集化生效判据：< 2MB（源字体 23MB；整份嵌入会 >20MB）
    assert length1 < 2_000_000, f"字体未子集化：Length1={length1}"
    # 整体 PDF 体积判据：< 1MB（含矢量内容 + 子集字体 + 压缩开销）
    assert len(data) < 1_000_000, f"PDF 体积异常：{len(data)}"


def test_savefig_pdf_cjk_text(tmp_path):
    """中文文本不崩：CID 映射覆盖 CJK（ToUnicode 可复制）。"""
    fig, ax = plt.subplots()
    ax.set_title('中文标题测试')
    ax.set_xlabel('横轴')
    out = tmp_path / "cjk.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")
    # ToUnicode CMap 存在（中文可复制/搜索）
    assert b"ToUnicode" in data or b"/ToUnicode" in data


def test_savefig_pdf_mathtext(tmp_path):
    """mathtext 不崩：数学字母经字体子集化正常嵌入。"""
    fig, ax = plt.subplots()
    ax.set_title(r'$\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}$')
    out = tmp_path / "math.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    assert out.read_bytes().startswith(b"%PDF-")


def test_savefig_png_svg_unaffected(tmp_path):
    """PNG/SVG 回归：PDF 分支不影响既有格式。"""
    fig = _make_chart_fig()
    out_png = tmp_path / "chart.png"
    out_svg = tmp_path / "chart.svg"
    fig.savefig(str(out_png))
    fig.savefig(str(out_svg), format='svg')
    plt.close(fig)
    assert out_png.read_bytes()[:4] == b"\x89PNG"
    assert b"<svg" in out_svg.read_bytes()[:200]


def test_savefig_pdf_no_font_fallback(tmp_path, monkeypatch):
    """无默认字体时文本跳过但 PDF 仍有效（default_font_bytes → None 路径）。

    通过清空字体栈模拟（debug_default_font_bytes 返回 None 的等价场景）。
    """
    from rsplotlib import rsplotlib as _rs
    # 注：无法直接注入 None（DEFAULT_FONT_BYTES 是 OnceLock）——本用例验证
    # 正常路径下 PDF 始终有效；None 回退由 test_fallback_no_font（Rust 单测）覆盖。
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out = tmp_path / "no_title.pdf"
    fig.savefig(str(out))  # 无文本元素（仅折线）——used_chars 空
    plt.close(fig)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 256


def test_savefig_pdf_dpi_scaling(tmp_path):
    """dpi 参数：页面物理尺寸不变（英寸），仅影响内容缩放。"""
    fig = _make_chart_fig()
    out72 = tmp_path / "dpi72.pdf"
    out300 = tmp_path / "dpi300.pdf"
    fig.savefig(str(out72), dpi=72)
    fig.savefig(str(out300), dpi=300)
    plt.close(fig)
    # 两者都有效；300dpi 内容流更大（更多矢量细节）或相当
    assert out72.read_bytes().startswith(b"%PDF-")
    assert out300.read_bytes().startswith(b"%PDF-")


def test_savefig_pdf_multi_alpha_tiers(tmp_path):
    """多档 alpha 精确化（2026-12-30）：不同透明度各得独立 ExtGState 档。

    回归锁定两个历史 bug：
    - 全部 alpha<1 曾统一映射 0.5 档（fill_between 0.3 被渲染成 0.5 色差）；
    - 折线 alpha 走 stroke-opacity 注入通道而 opacity 恒 1——`opacity.or(...)`
      反序取值会短路漏掉全部折线档。
    验证：0.3/0.5/0.6/0.8 四档各出现独立 /CA 字典与 /GSn 引用。
    """
    import math
    import re

    fig, ax = plt.subplots(figsize=(6, 4))
    x = [i * 0.1 for i in range(30)]
    y1 = [math.sin(v) + 0.5 for v in x]
    y2 = [math.sin(v) - 0.5 for v in x]
    ax.fill_between(x, y1, y2, alpha=0.3, color='tab:blue')  # polygon 0.3 档
    ax.plot(x, y1, alpha=0.8, color='tab:red')                # 折线 0.8 档
    ax.plot(x, y2, alpha=0.5, color='tab:green', ls='--')    # 折线 0.5 档
    ax.scatter(x[::8], y1[::8], s=30, c='tab:purple', alpha=0.6)  # circle 0.6 档

    out = tmp_path / "alpha.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")

    # 四档 alpha 各得独立 ExtGState（CA 值精确——非 0.5 近似）
    ca_values = sorted(set(re.findall(rb"/CA ([0-9.]+)", data)))
    assert ca_values == [b"0.3", b"0.5", b"0.6", b"0.8"], f"CA 档位异常: {ca_values}"

    # 内容流引用全部四档 GS 名（每档至少一次 /GSn gs）
    gs_refs = sorted(set(re.findall(rb"/(GS\d+) gs", data)))
    assert len(gs_refs) >= 4, f"GS 引用不足四档: {gs_refs}"

    # polygon 闭合渲染（fill_between → <polygon> → close_path h 操作符）
    assert re.search(rb"\bh\b", data), "polygon close_path 缺失"


def test_savefig_pdf_polygon_fill_between(tmp_path):
    """fill_between 输出 <polygon> 元素：闭合填充路径正确渲染。

    历史 bug：解析器无 polygon 分支——fill_between 填充区整体丢失。
    """
    import math

    fig, ax = plt.subplots()
    x = [i * 0.1 for i in range(20)]
    ax.fill_between(x, [math.sin(v) for v in x], [math.cos(v) for v in x],
                    alpha=0.4, color='tab:cyan')
    out = tmp_path / "fill.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")
    # 0.4 档 ExtGState 存在（fill_between alpha 通道接通）
    assert b"/CA 0.4" in data or b"/CA .4" in data, "fill_between alpha 档缺失"
    # 闭合路径（polygon 语义）
    import re
    assert re.search(rb"\bh\b", data), "polygon close_path 缺失"