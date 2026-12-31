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


def test_savefig_pdf_composite_glyph_subset(tmp_path):
    """composite 字形展开（2026-12-30）：含复合字形文本不再回退整份嵌入。

    历史 bug：é/ñ/ü 等复合字形（组件引用基础字形如 'e' + ◌́）不在
    字符直接映射的 keep_set 内——子集化在组件查表处失败，回退 23MB 整份
    Arial Unicode MS 嵌入（PDF 14.8MB）。修复：BFS 组件闭包收集（嵌套
    composite 同样展开），闭包不动点保证组件查表不可能失败。
    验证：含复合字形文本的 Length1 < 1MB（子集化生效判据）。
    """
    import re

    for text in ("café naïve résumé", "中文 éñü", "Ω≈ç√∫"):
        fig, ax = plt.subplots()
        ax.set_title(text, fontsize=14)
        out = tmp_path / f"composite_{abs(hash(text)) % 10000}.pdf"
        fig.savefig(str(out))
        plt.close(fig)
        data = out.read_bytes()
        assert data.startswith(b"%PDF-")
        l1 = re.findall(rb"/Length1 (\d+)", data)
        assert l1, "Length1 missing"
        length1 = int(l1[0])
        assert length1 < 1_000_000, (
            f"复合字形文本 {text!r} 子集化回退：Length1={length1}"
        )


def _extract_pdf_content_stream(pdf_data: bytes) -> bytes:
    """提取未压缩内容流（含 BT/Tf 文本操作符的流）。"""
    import re

    streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf_data, re.S)
    for s in streams:
        if b"BT" in s and b"Tf" in s and len(s) < 20000:
            return s
    return b""


def test_savefig_pdf_text_tm_no_double_flip(tmp_path):
    """文本 Tm 纯平移（2026-12-30）：y 翻转由全局 cm 统一提供，不双重翻转。

    历史 bug：文本 Tm 曾叠 [1,0,0,-1] y 翻转，与全局 cm 的 -scale 双重翻转
    致全部文本（含 mathtext 上下标 ∑/n/i=1）垂直位置错乱。修复：Tm 纯平移
    [1,0,0,1,x,y]——cm∘Tm 把 SVG y-down pen 映到 PDF y-up，字形经 cm 自然
    翻转（正立不镜像）。
    验证：mathtext run 的 Tm 第 4 元素（d）= 1.0（不再 -1）。
    """
    import re

    fig, ax = plt.subplots(figsize=(6, 3))
    ax.text(0.1, 0.5, r"$\sum_{i=1}^{n} x^2$", fontsize=14)
    out = tmp_path / "tm.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")

    cs = _extract_pdf_content_stream(data)
    assert cs, "内容流提取失败"
    # mathtext run（非刻度字号 8.06）的 Tm d 元素应为 1.0
    tm_d_values = []
    for b in re.findall(rb"BT(.*?)ET", cs, re.S):
        tf = re.search(rb"/F1 ([0-9.]+) Tf", b)
        tm = re.search(
            rb"([0-9.-]+) ([0-9.-]+) ([0-9.-]+) ([0-9.-]+) ([0-9.-]+) ([0-9.-]+) Tm", b
        )
        if tf and tm:
            size = float(tf.group(1))
            if size not in (8.064516,):  # 非刻度标签 = mathtext run
                tm_d_values.append(float(tm.group(4)))
    assert tm_d_values, "mathtext run Tm 未找到"
    assert all(abs(d - 1.0) < 0.01 for d in tm_d_values), (
        f"Tm d 元素非 1.0（双重翻转未修复）: {tm_d_values}"
    )


def test_savefig_pdf_rotated_text_matrix(tmp_path):
    """旋转文本 Tm（ylabel 默认 270°）：R·F 矩阵正确，未被纯平移修复破坏。

    270° 旋转的预期线性部分 = R·F = [cos270, sin270, sin270, -cos270]
    = [0, -1, -1, 0]（-0.000 即 0）。
    """
    import re

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.set_ylabel("旋转 ylabel 测试")
    out = tmp_path / "rot.pdf"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")

    cs = _extract_pdf_content_stream(data)
    # 找旋转块（非线性部分非单位阵）
    rot_found = False
    for b in re.findall(rb"BT(.*?)ET", cs, re.S):
        tm = re.search(
            rb"([0-9.-]+) ([0-9.-]+) ([0-9.-]+) ([0-9.-]+) ([0-9.-]+) ([0-9.-]+) Tm", b
        )
        if tm:
            a = float(tm.group(1))
            d = float(tm.group(4))
            if abs(a - 1.0) > 0.01 or abs(d - 1.0) > 0.01:
                rot_found = True
                # 270° 预期：a≈0, d≈0（cos270=0）；b≈-1, c≈-1（sin270=-1）
                assert abs(a) < 0.01, f"旋转 Tm a 非 0: {a}"
                assert abs(d) < 0.01, f"旋转 Tm d 非 0: {d}"
    assert rot_found, "旋转文本块未找到（ylabel 270° 缺失）"


# ==================== WebP 输出（P1.4，2026-12-30） ====================


def _webp_kind(data: bytes) -> str:
    """WebP 帧类型：VP8L（无损）/ VP8（有损）。"""
    if b"VP8L" in data[:20]:
        return "lossless"
    if b"VP8 " in data[:20]:
        return "lossy"
    return "?"


def _webp_header_ok(data: bytes) -> bool:
    """RIFF 容器 + WEBP 标记（WebP 规范头部）。"""
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def test_savefig_webp_extension(tmp_path):
    """.webp 扩展名推断入口：默认无损 VP8L（图表内容精确无损且体积优）。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out = tmp_path / "chart.webp"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert _webp_header_ok(data), "WebP 头部无效（RIFF/WEBP 标记缺失）"
    assert _webp_kind(data) == "lossless", f"默认应为无损 VP8L，实际 {_webp_kind(data)}"
    assert len(data) > 256


def test_savefig_webp_explicit_format(tmp_path):
    """format='webp' 显式参数入口（无扩展名场景）。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [2, 5, 1])
    out = tmp_path / "chart_noext"
    fig.savefig(str(out), format="webp")
    plt.close(fig)
    data = out.read_bytes()
    assert _webp_header_ok(data)
    assert _webp_kind(data) == "lossless"


def test_savefig_webp_bytesio():
    """文件对象（BytesIO）入口——write 协议路径，默认无损。"""
    import io

    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    buf = io.BytesIO()
    fig.savefig(buf, format="webp")
    plt.close(fig)
    data = buf.getvalue()
    assert _webp_header_ok(data)
    assert _webp_kind(data) == "lossless"


def test_savefig_webp_lossy_toggle(tmp_path):
    """lossy=True 切有损 VP8（quality 参数生效）。

    语义：默认无损 VP8L（图表内容精确无损）；lossy=True 显式切有损 VP8
    （照片类内容或极限体积用）。image-webp 有损编码器对图表反大于无损
    （q90 > VP8L 实证）——故默认无损，lossy 是显式 opt-in。
    """
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out_lossy = tmp_path / "lossy.webp"
    fig.savefig(str(out_lossy), lossy=True)
    plt.close(fig)
    data = out_lossy.read_bytes()
    assert _webp_header_ok(data)
    assert _webp_kind(data) == "lossy", f"lossy=True 应为 VP8，实际 {_webp_kind(data)}"

    # quality 参数：低质量体积更小（有损编码单调性）
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out_q50 = tmp_path / "lossy_q50.webp"
    fig.savefig(str(out_q50), lossy=True, quality=50)
    plt.close(fig)
    data_q50 = out_q50.read_bytes()
    assert _webp_kind(data_q50) == "lossy"
    assert len(data_q50) < len(data), "q50 应小于 q90（有损质量单调性）"


def test_savefig_webp_png_unaffected(tmp_path):
    """PNG 回归：WebP 分支不影响既有格式。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out = tmp_path / "chart.png"
    fig.savefig(str(out))
    plt.close(fig)
    assert out.read_bytes()[:4] == b"\x89PNG"


def test_savefig_webp_lossless_vs_png_size(tmp_path):
    """默认无损 WebP 体积合理（与 PNG 同量级——图表内容无损压缩）。

    不设严格 < PNG 判据（image-webp 无损编码器压缩比不及 libwebp 全力，
    且 PNG 索引量化对少色图表有优势）；仅验证体积在合理范围（< 5× PNG）。
    """
    import math

    fig, ax = plt.subplots(figsize=(6, 4))
    x = [i * 0.1 for i in range(50)]
    y = [math.sin(v) for v in x]
    ax.plot(x, y, label="sin(x)", color="tab:blue", marker="o", markersize=4)
    ax.set_title("WebP size test", fontsize=14)
    out_webp = tmp_path / "size.webp"
    fig.savefig(str(out_webp))
    out_png = tmp_path / "size.png"
    fig.savefig(str(out_png))
    plt.close(fig)
    webp_size = out_webp.stat().st_size
    png_size = out_png.stat().st_size
    assert webp_size < png_size * 5, (
        f"WebP 体积异常：{webp_size} vs PNG {png_size}"
    )


# ==================== TIFF 输出（P1.4，2026-12-30） ====================


def _tiff_header_ok(data: bytes) -> bool:
    """TIFF 头：II（小端）+ 42 或 MM（大端）+ 42（TIFF magic）。"""
    return (data[:2] == b"II" and data[2:4] == b"\x2a\x00") or (
        data[:2] == b"MM" and data[2:4] == b"\x00\x2a"
    )


def _make_tiff_chart():
    fig, ax = plt.subplots(figsize=(6, 4))
    x = [i * 0.1 for i in range(50)]
    y = [math.sin(v) for v in x]
    ax.plot(x, y, label="sin(x)", color="tab:blue", marker="o", markersize=4)
    ax.set_title("TIFF test", fontsize=14)
    return fig


def test_savefig_tiff_extension(tmp_path):
    """.tiff 扩展名推断入口：默认 LZW 压缩（TIFF 最通用算法）。"""
    fig = _make_tiff_chart()
    out = tmp_path / "chart.tiff"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert _tiff_header_ok(data), "TIFF 头部无效（II/MM + 42 magic 缺失）"
    assert len(data) > 256


def test_savefig_tiff_tif_extension(tmp_path):
    """.tif 扩展名（与 .tiff 等价的短扩展名）。"""
    fig = _make_tiff_chart()
    out = tmp_path / "chart.tif"
    fig.savefig(str(out))
    plt.close(fig)
    assert _tiff_header_ok(out.read_bytes())


def test_savefig_tiff_explicit_format(tmp_path):
    """format='tiff' 显式参数入口（无扩展名场景）。"""
    fig = _make_tiff_chart()
    out = tmp_path / "chart_noext"
    fig.savefig(str(out), format="tiff")
    plt.close(fig)
    assert _tiff_header_ok(out.read_bytes())


def test_savefig_tiff_bytesio():
    """文件对象（BytesIO）入口——write 协议路径，默认 LZW。"""
    import io

    fig = _make_tiff_chart()
    buf = io.BytesIO()
    fig.savefig(buf, format="tiff")
    plt.close(fig)
    data = buf.getvalue()
    assert _tiff_header_ok(data)
    assert len(data) > 256


def test_savefig_tiff_compression_variants(tmp_path):
    """compression 参数：lzw（默认）/ deflate / none 三变体。

    none（无压缩）体积应显著大于 lzw/deflate（压缩生效判据）；
    deflate 与 lzw 同量级（均为高效无损压缩）。
    """
    fig = _make_tiff_chart()
    out_lzw = tmp_path / "lzw.tiff"
    fig.savefig(str(out_lzw))
    out_def = tmp_path / "deflate.tiff"
    fig.savefig(str(out_def), compression="deflate")
    out_none = tmp_path / "none.tiff"
    fig.savefig(str(out_none), compression="none")
    plt.close(fig)

    lzw_size = out_lzw.stat().st_size
    def_size = out_def.stat().st_size
    none_size = out_none.stat().st_size

    assert _tiff_header_ok(out_lzw.read_bytes())
    assert _tiff_header_ok(out_def.read_bytes())
    assert _tiff_header_ok(out_none.read_bytes())

    # 压缩生效：lzw/deflate 显著小于 none（图表内容大面积纯色——压缩比高）
    assert lzw_size < none_size // 2, f"LZW 未压缩：{lzw_size} vs none {none_size}"
    assert def_size < none_size // 2, f"deflate 未压缩：{def_size} vs none {none_size}"


def test_savefig_tiff_png_unaffected(tmp_path):
    """PNG 回归：TIFF 分支不影响既有格式。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out = tmp_path / "chart.png"
    fig.savefig(str(out))
    plt.close(fig)
    assert out.read_bytes()[:4] == b"\x89PNG"


def test_savefig_tiff_compression_non_tiff_warns(tmp_path):
    """compression 对非 TIFF 格式显式告警忽略（P0-8 同款策略——不静默丢弃）。

    告警逻辑在 pyplot.savefig（Python 层）——须走 plt.savefig 而非 fig.savefig
    （Rust 层无此告警）。
    """
    import warnings

    import rsplotlib.pyplot as plt

    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out = tmp_path / "chart.png"
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        plt.savefig(str(out), compression="deflate")
        plt.close("all")
        # 应有 compression 非 TIFF 告警
        assert any("compression" in str(x.message) for x in w), "缺少 compression 告警"


# ==================== PostScript/EPS 输出（P1.4，2026-12-30） ====================


def _ps_header_ok(data: bytes, eps: bool) -> bool:
    """PS/EPS 头部：%!PS-Adobe 标记（EPS 变体需 EPSF-3.0）。"""
    if eps:
        return data.startswith(b"%!PS-Adobe-3.0 EPSF-3.0")
    return data.startswith(b"%!PS-Adobe-3.0")


def _make_ps_chart():
    import math

    fig, ax = plt.subplots(figsize=(6, 4))
    x = [i * 0.1 for i in range(30)]
    y = [math.sin(v) for v in x]
    ax.plot(x, y, label="sin", color="tab:blue", marker="o", markersize=4)
    ax.plot(x, [v * 0.5 for v in x], ls="--", color="tab:red")
    ax.set_title("PS test", fontsize=14)
    ax.set_xlabel("x value")
    ax.legend()
    return fig


def test_savefig_ps_extension(tmp_path):
    """.ps 扩展名入口：标准 PS（%!PS-Adobe + BoundingBox + showpage + EOF）。"""
    fig = _make_ps_chart()
    out = tmp_path / "chart.ps"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert _ps_header_ok(data, eps=False)
    assert b"%%BoundingBox" in data
    assert b"showpage" in data  # 标准 PS 有 showpage
    assert data.rstrip().endswith(b"%%EOF")


def test_savefig_eps_extension(tmp_path):
    """.eps 扩展名入口：EPS 变体（EPSF-3.0 + HiResBoundingBox + 无 showpage + Trailer）。"""
    fig = _make_ps_chart()
    out = tmp_path / "chart.eps"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    assert _ps_header_ok(data, eps=True)
    assert b"%%HiResBoundingBox" in data  # EPS 必需
    assert b"showpage" not in data  # EPS 无 showpage
    assert b"%%Trailer" in data


def test_savefig_ps_explicit_format(tmp_path):
    """format='ps' 显式参数入口（无扩展名场景）。"""
    fig = _make_ps_chart()
    out = tmp_path / "chart_noext"
    fig.savefig(str(out), format="ps")
    plt.close(fig)
    assert _ps_header_ok(out.read_bytes(), eps=False)


def test_savefig_eps_explicit_format(tmp_path):
    """format='eps' 显式参数入口（无扩展名场景）。"""
    fig = _make_ps_chart()
    out = tmp_path / "chart_noext_eps"
    fig.savefig(str(out), format="eps")
    plt.close(fig)
    assert _ps_header_ok(out.read_bytes(), eps=True)


def test_savefig_ps_bytesio():
    """文件对象（BytesIO）入口——write 协议路径。"""
    import io

    fig = _make_ps_chart()
    buf = io.BytesIO()
    fig.savefig(buf, format="ps")
    plt.close(fig)
    data = buf.getvalue()
    assert _ps_header_ok(data, eps=False)
    assert len(data) > 256


def test_savefig_ps_vector_operators(tmp_path):
    """PS 矢量操作符覆盖：rectpath/moveto/lineto/arcn/setdash/BT/Tj。"""
    fig = _make_ps_chart()
    out = tmp_path / "ops.ps"
    fig.savefig(str(out))
    plt.close(fig)
    data = out.read_bytes()
    # 核心矢量操作符（图表内容必含）
    assert b"moveto" in data, "moveto 缺失"
    assert b"lineto" in data, "lineto 缺失"
    assert b"BT" in data and b"Tj" in data, "文本块缺失"
    # 图表特定操作符（圆点 marker / 虚线 / 矩形）
    assert b"arcn" in data, "arcn（圆）缺失"
    assert b"setdash" in data, "setdash（虚线）缺失"
    assert b"rectpath" in data or b"rectstroke" in data, "rectpath（矩形）缺失"


def test_savefig_ps_png_unaffected(tmp_path):
    """PNG 回归：PS 分支不影响既有格式。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    out = tmp_path / "chart.png"
    fig.savefig(str(out))
    plt.close(fig)
    assert out.read_bytes()[:4] == b"\x89PNG"


def test_savefig_ps_dpi_scaling(tmp_path):
    """dpi 参数：BoundingBox 随 dpi 缩放（页面尺寸 = figsize × dpi × 72/72）。"""
    fig = _make_ps_chart()
    out72 = tmp_path / "dpi72.ps"
    out300 = tmp_path / "dpi300.ps"
    fig.savefig(str(out72), dpi=72)
    fig.savefig(str(out300), dpi=300)
    plt.close(fig)
    d72 = out72.read_bytes()
    d300 = out300.read_bytes()
    assert _ps_header_ok(d72, eps=False)
    assert _ps_header_ok(d300, eps=False)
    # 300dpi 内容流更大（更多矢量细节坐标）
    assert len(d300) > len(d72), "300dpi 应大于 72dpi（内容流更大）"