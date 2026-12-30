//! PDF 输出后端（P1.4 — savefig format='pdf'）
//!
//! 实现策略：复用 SVG 渲染管线（plotters SVGBackend），将 SVG 字符串
//! 转换为 PDF 字节流。采用 pdf-writer crate（Typst 团队维护，无 unsafe）。
//!
//! v0.3：完整 SVG→PDF 转换 + 字体子集化：
//! - 元素：rect / polyline（含 dasharray/opacity 注入）/ circle / text（含 rotate）
//! - 字体：Type0 (Identity-H) + CIDFontType2 + FontFile2 **子集化**嵌入
//!   （默认 sans 为 Arial Unicode MS 23MB 级 CJK 全集字体，整份嵌入致 PDF
//!   14MB+；子集化只保留图表实际用到的字形——CID 1:1 映射，glyf/loca/hmtx/
//!   head/maxp/hhea 重写 + 表序保持 sfnt 校验和）
//! - 文本：Tj（CID 大端字节），advance 用 TTF hmtx 度量（text-anchor 定位），
//!   dy em 偏移，rotate 文本用 Tm 矩阵；ToUnicode 直接由 used chars 构建
//!   （无需反向查询）
//! - 透明度：stroke-opacity/opacity → ExtGState（ca/CA）

use owned_ttf_parser::{Face, GlyphId, RawFace, Tag, head, hhea, loca, maxp};
use pdf_writer::types::{CidFontType, FontFlags, SystemInfo, UnicodeCmap};
use pdf_writer::{Content, Filter, Finish, Name, Pdf, Rect, Ref, Str};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// PDF 文档生成错误
#[derive(Debug)]
pub struct PdfError(pub String);

impl std::fmt::Display for PdfError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "PDF generation error: {}", self.0)
    }
}

impl std::error::Error for PdfError {}

// ==================== SVG 解析 ====================

/// SVG 元素（轻量级解析结果；仅覆盖 plotters SVGBackend 输出形态）
#[derive(Debug, Clone)]
enum SvgElement {
    Rect {
        x: f64,
        y: f64,
        width: f64,
        height: f64,
        fill: Option<String>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
        opacity: Option<f64>,
    },
    Polyline {
        points: Vec<(f64, f64)>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
        stroke_dasharray: Option<String>,
        stroke_opacity: Option<f64>,
        opacity: Option<f64>,
    },
    /// 填充多边形（fill_between 等输出 `<polygon .../>`——闭合路径填充，
    /// 与 Polyline 的区别：隐式 close_path + 默认 fill 而非 stroke）。
    Polygon {
        points: Vec<(f64, f64)>,
        fill: Option<String>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
        opacity: Option<f64>,
    },
    Circle {
        cx: f64,
        cy: f64,
        r: f64,
        fill: Option<String>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
        opacity: Option<f64>,
    },
    Text {
        x: f64,
        y: f64,
        dy: Option<f64>,
        text: String,
        font_size: f64,
        fill: Option<String>,
        opacity: Option<f64>,
        text_anchor: Option<String>,
        transform_rotate: Option<(f64, f64, f64)>, // (angle_deg, cx, cy)
    },
}

/// 提取属性值（attribute="value" 模式匹配；plotters 输出属性均为双引号）
fn extract_attr<'a>(line: &'a str, attr: &str) -> Option<&'a str> {
    // 前面必须是空白或 '<'（避免 font-size 误匹配 x-size 等后缀；
    // get() 返回 Option<&u8>——matches! 模式需 &u8 字面量）
    let bytes = line.as_bytes();
    let mut search_from = 0usize;
    loop {
        let rel = line[search_from..].find(attr)?;
        let start = search_from + rel;
        let before_ok =
            start == 0 || matches!(bytes.get(start - 1), Some(b' ' | b'\t' | b'\n' | b'<'));
        if !before_ok {
            search_from = start + attr.len();
            continue;
        }
        let after = &line[start + attr.len()..];
        if !after.starts_with("=\"") {
            search_from = start + attr.len();
            continue;
        }
        let value_start = start + attr.len() + 2;
        let end = line[value_start..].find('"')?;
        return Some(&line[value_start..value_start + end]);
    }
}

fn extract_f64(line: &str, attr: &str) -> Option<f64> {
    extract_attr(line, attr)?.parse().ok()
}

fn parse_dasharray(s: &str) -> Option<Vec<f32>> {
    let parts: Vec<f32> = s
        .split([',', ' '])
        .filter(|p| !p.is_empty())
        .filter_map(|p| p.parse::<f32>().ok())
        .collect();
    if parts.is_empty() || parts.len() % 2 != 0 {
        None
    } else {
        Some(parts)
    }
}

/// 解析 transform="rotate(angle, cx, cy)"（plotters 唯一用到的变换形态）
fn parse_transform_rotate(line: &str) -> Option<(f64, f64, f64)> {
    let t = extract_attr(line, "transform")?;
    let t = t.trim();
    if !t.starts_with("rotate(") || !t.ends_with(')') {
        return None;
    }
    let args = &t["rotate(".len()..t.len() - 1];
    let parts: Vec<&str> = args.split(',').map(|p| p.trim()).collect();
    if parts.len() != 3 {
        return None;
    }
    let angle = parts[0].parse().ok()?;
    let cx = parts[1].parse().ok()?;
    let cy = parts[2].parse().ok()?;
    Some((angle, cx, cy))
}

/// 解析 SVG 字符串为元素列表 + 画布尺寸。
///
/// plotters SVGBackend 输出每元素一行的扁平结构（无嵌套 group），逐行匹配
/// 标签即可。`<text>内容</text>`：内容行是紧跟开标签后的非空非标签行
/// （plotters 实际形态 `<text ...>\n\n内容\n</text>` 或单行内联）。
fn parse_svg_with_content(svg: &str) -> (Vec<SvgElement>, f64, f64) {
    let mut elements = Vec::new();
    // 最近一个内容待填充的 text 元素下标（None = 无进行中 text）
    let mut pending_text_idx: Option<usize> = None;

    for line in svg.lines() {
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        if line.starts_with("<rect ") && line.ends_with("/>") {
            pending_text_idx = None;
            if let Some(x) = extract_f64(line, "x")
                && let Some(y) = extract_f64(line, "y")
                && let Some(width) = extract_f64(line, "width")
                && let Some(height) = extract_f64(line, "height")
            {
                elements.push(SvgElement::Rect {
                    x,
                    y,
                    width,
                    height,
                    fill: extract_attr(line, "fill").map(str::to_string),
                    stroke: extract_attr(line, "stroke").map(str::to_string),
                    stroke_width: extract_f64(line, "stroke-width"),
                    opacity: extract_f64(line, "opacity"),
                });
            }
        } else if line.starts_with("<polyline ") && line.ends_with("/>") {
            pending_text_idx = None;
            if let Some(points_str) = extract_attr(line, "points") {
                let points: Vec<(f64, f64)> = points_str
                    .split_whitespace()
                    .filter_map(|p| {
                        let mut parts = p.split(',');
                        let x = parts.next()?.parse().ok()?;
                        let y = parts.next()?.parse().ok()?;
                        Some((x, y))
                    })
                    .collect();
                if !points.is_empty() {
                    elements.push(SvgElement::Polyline {
                        points,
                        stroke: extract_attr(line, "stroke").map(str::to_string),
                        stroke_width: extract_f64(line, "stroke-width"),
                        stroke_dasharray: extract_attr(line, "stroke-dasharray")
                            .map(str::to_string),
                        stroke_opacity: extract_f64(line, "stroke-opacity"),
                        opacity: extract_f64(line, "opacity"),
                    });
                }
            }
        } else if line.starts_with("<polygon ") && line.ends_with("/>") {
            pending_text_idx = None;
            if let Some(points_str) = extract_attr(line, "points") {
                let points: Vec<(f64, f64)> = points_str
                    .split_whitespace()
                    .filter_map(|p| {
                        let mut parts = p.split(',');
                        let x = parts.next()?.parse().ok()?;
                        let y = parts.next()?.parse().ok()?;
                        Some((x, y))
                    })
                    .collect();
                if !points.is_empty() {
                    elements.push(SvgElement::Polygon {
                        points,
                        fill: extract_attr(line, "fill").map(str::to_string),
                        stroke: extract_attr(line, "stroke").map(str::to_string),
                        stroke_width: extract_f64(line, "stroke-width"),
                        opacity: extract_f64(line, "opacity"),
                    });
                }
            }
        } else if line.starts_with("<circle ") && line.ends_with("/>") {
            pending_text_idx = None;
            if let Some(cx) = extract_f64(line, "cx")
                && let Some(cy) = extract_f64(line, "cy")
                && let Some(r) = extract_f64(line, "r")
            {
                elements.push(SvgElement::Circle {
                    cx,
                    cy,
                    r,
                    fill: extract_attr(line, "fill").map(str::to_string),
                    stroke: extract_attr(line, "stroke").map(str::to_string),
                    stroke_width: extract_f64(line, "stroke-width"),
                    opacity: extract_f64(line, "opacity"),
                });
            }
        } else if line.starts_with("<text ") {
            if let Some(x) = extract_f64(line, "x")
                && let Some(y) = extract_f64(line, "y")
            {
                // 单行内联形态：<text ...>内容</text>。内容 = 第一个 '>'
                // （属性区结束）与 '</text>' 之间——rsplit_once('>') 会切在
                // 标签自身的 '>' 上（内容无 '>' 时），必须用 find('>')。
                let after_gt = line.find('>').map(|p| &line[p + 1..]).unwrap_or("");
                let inline_text = after_gt
                    .strip_suffix("</text>")
                    .map(|s| s.trim().to_string())
                    .unwrap_or_default();
                let idx = elements.len();
                let inline_empty = inline_text.is_empty();
                elements.push(SvgElement::Text {
                    x,
                    y,
                    dy: extract_f64(line, "dy"),
                    text: inline_text,
                    font_size: extract_f64(line, "font-size").unwrap_or(12.0),
                    fill: extract_attr(line, "fill").map(str::to_string),
                    opacity: extract_f64(line, "opacity"),
                    text_anchor: extract_attr(line, "text-anchor").map(str::to_string),
                    transform_rotate: parse_transform_rotate(line),
                });
                // 内联已有内容 → 无待填；否则等后续内容行
                pending_text_idx = if inline_empty { Some(idx) } else { None };
            }
        } else if line.starts_with("</text>") {
            // 闭合标签：清空 pending（内容行应已在上方填充）
            pending_text_idx = None;
        } else if line.starts_with('<') {
            // 其他标签行（</svg> 等）：非内容行，忽略且不打断 pending
            // （plotters 空标签形态 "<text ...>\n\n</text>" 中间无内容行，
            // pending 由 </text> 闭合时清空）
        } else if let Some(idx) = pending_text_idx {
            // text 内容行（非空、非标签开头）
            if let Some(SvgElement::Text { text, .. }) = elements.get_mut(idx) {
                *text = line.to_string();
            }
            pending_text_idx = None;
        }
        // 其他行（<svg>/XML 声明等）：忽略
    }

    // 画布尺寸
    let width = extract_f64(svg, "width").unwrap_or(640.0);
    let height = extract_f64(svg, "height").unwrap_or(480.0);
    (elements, width, height)
}

// ==================== 颜色解析 ====================

/// 解析颜色（#RGB / #RRGGBB / 常见名）为 (r, g, b) 0-1 浮点。"none"/None → None。
fn parse_color(color: &str) -> Option<(f32, f32, f32)> {
    let c = color.trim();
    if c.eq_ignore_ascii_case("none") || c.is_empty() {
        return None;
    }
    if let Some(hex) = c.strip_prefix('#') {
        match hex.len() {
            3 => {
                let r = u8::from_str_radix(&hex[0..1].repeat(2), 16).ok()? as f32 / 255.0;
                let g = u8::from_str_radix(&hex[1..2].repeat(2), 16).ok()? as f32 / 255.0;
                let b = u8::from_str_radix(&hex[2..3].repeat(2), 16).ok()? as f32 / 255.0;
                return Some((r, g, b));
            }
            6 => {
                let r = u8::from_str_radix(&hex[0..2], 16).ok()? as f32 / 255.0;
                let g = u8::from_str_radix(&hex[2..4], 16).ok()? as f32 / 255.0;
                let b = u8::from_str_radix(&hex[4..6], 16).ok()? as f32 / 255.0;
                return Some((r, g, b));
            }
            _ => return None,
        }
    }
    match c.to_ascii_lowercase().as_str() {
        "black" => Some((0.0, 0.0, 0.0)),
        "white" => Some((1.0, 1.0, 1.0)),
        "red" => Some((1.0, 0.0, 0.0)),
        "green" => Some((0.0, 0.503, 0.0)), // CSS web green（plotters 不用，兜底）
        "blue" => Some((0.0, 0.0, 1.0)),
        "yellow" => Some((1.0, 1.0, 0.0)),
        "cyan" | "aqua" => Some((0.0, 1.0, 1.0)),
        "magenta" => Some((1.0, 0.0, 1.0)),
        "gray" | "grey" => Some((0.502, 0.502, 0.502)),
        _ => None, // 未知颜色名：跳过（不绘制），不崩
    }
}

// ==================== 字体（TTF 度量 + PDF 嵌入对象） ====================

/// PDF 嵌入字体描述符（从 TTF 二进制提取的度量）
struct EmbeddedFont {
    /// TTF 原始二进制（FontFile2 stream 数据）
    ttf_bytes: Vec<u8>,
    /// units_per_em
    upem: f64,
    /// ascender（font units，正）
    ascent: f64,
    /// descender（font units，负）
    descent: f64,
    /// x_height（font units；无则取 ascent*0.5）
    x_height: f64,
    /// cap_height（font units；无则取 ascent*0.7）
    cap_height: f64,
    /// FontBBox（font units）
    bbox: (f64, f64, f64, f64), // (llx, lly, urx, ury)
    /// char → glyph id（cmap format 4/12 查询）
    face: Face<'static>,
}

impl EmbeddedFont {
    /// 从 TTF 二进制构造（OwnedFace 转 FaceRef 需 'static——leak 一份）
    fn from_ttf(bytes: Vec<u8>) -> Option<Self> {
        let leaked: &'static [u8] = Box::leak(bytes.clone().into_boxed_slice());
        let face = Face::parse(leaked, 0).ok()?;
        let upem = face.units_per_em() as f64;
        if upem <= 0.0 {
            return None;
        }
        let ascent = face.ascender() as f64;
        let descent = face.descender() as f64;
        let x_height = face.x_height().map(|v| v as f64).unwrap_or(ascent * 0.5);
        let cap_height = (ascent * 0.72).min(upem * 0.75); // DejaVu capHeight ~0.72em
        // FontBBox：head 表 (xMin, yMin, xMax, yMax) — 用 face.bbox()（若 API 提供）
        // owned_ttf_parser Face 无直接 bbox 访问时退回 (0, descent, upem, ascent)
        let bbox = (0.0, descent, upem, ascent);
        Some(Self {
            ttf_bytes: bytes,
            upem,
            ascent,
            descent,
            x_height,
            cap_height,
            bbox,
            face,
        })
    }

    /// char → glyph id（None → 0/.notdef）。ttf_parser::GlyphId 是 tuple struct
    /// （`GlyphId(pub u16)`，无 From<u16>）——直接解构。
    fn gid_of(&self, c: char) -> u16 {
        self.face.glyph_index(c).map(|g| g.0).unwrap_or(0)
    }

    /// char 的 advance（PDF 单位 = font units / upem * font_size_pt）
    fn advance_pt(&self, c: char, font_size_pt: f64) -> f64 {
        let gid = GlyphId(self.gid_of(c));
        let adv = self.face.glyph_hor_advance(gid).unwrap_or(0) as f64;
        adv / self.upem * font_size_pt
    }

    /// 文本总 advance（pt）
    fn text_width_pt(&self, text: &str, font_size_pt: f64) -> f64 {
        text.chars().map(|c| self.advance_pt(c, font_size_pt)).sum()
    }

    /// 从子集 TTF 提取每 CID 字形宽度（PDF /W 数组单位 = 1/1000 em）。
    /// 子集重建的 hmtx 中 numberOfHMetrics = num_glyphs（全字形独立度量），
    /// 逐条读取即可。解析失败返回 None——调用方回退 /DW 均一宽度。
    fn subset_widths_1000(subset: &[u8]) -> Option<Vec<f32>> {
        let raw = RawFace::parse(subset, 0).ok()?;
        let head_raw = raw.table(Tag::from_bytes(b"head"))?;
        let hhea_raw = raw.table(Tag::from_bytes(b"hhea"))?;
        let hmtx_raw = raw.table(Tag::from_bytes(b"hmtx"))?;
        let head_t = head::Table::parse(head_raw)?;
        let hhea_t = hhea::Table::parse(hhea_raw)?;
        let upem = f32::from(head_t.units_per_em);
        if upem <= 0.0 {
            return None;
        }
        let mut widths = Vec::with_capacity(hhea_t.number_of_metrics as usize);
        for i in 0..hhea_t.number_of_metrics {
            let base = i as usize * 4;
            if base + 2 <= hmtx_raw.len() {
                let adv = u16::from_be_bytes([hmtx_raw[base], hmtx_raw[base + 1]]);
                widths.push(adv as f32 * 1000.0 / upem);
            } else {
                widths.push(0.0);
            }
        }
        Some(widths)
    }

    /// 字体子集化：只保留 `used_chars` 映射到的字形（+ gid 0 .notdef），
    /// 重建最小合法 sfnt/TTF。
    ///
    /// 动机：默认 sans 在 macOS 是 Arial Unicode MS（23MB CJK 全集），整份
    /// 嵌入使 PDF 达 14MB+；图表实际用字通常 <100 个——子集化后嵌入数据
    /// 通常 <10KB。
    ///
    /// 策略：子集内**新 gid = 源 gid 原值**（稀疏保留——Identity CID→GID
    /// 直通无需重排，glyph 数据字节级原样拷贝）。调用方 cid_of 的字符→CID
    /// 映射必须经本子集返回的 `char_cid_map` 构建（保证 Tj CID 与子集
    /// GID 一致）。
    ///
    /// 重写表：head（indexToLocFormat 强制 long）/ maxp（numGlyphs）/
    /// hhea（numberOfHMetrics = 保留集最大 gid+1，hmtx 尾项复制规则）/
    /// loca（long 格式）/ glyf（保留字形原样拷贝 + composite 组件引用剔除
    /// 重映射）；cmap/os2/post/name 等其余表整份保留（嵌入字体 CID 解析走
    /// Identity-H + ToUnicode，不依赖 cmap 表正确性）。
    ///
    /// 失败（表缺失/结构异常/复合组件越界）返回 None——调用方回退整份嵌入。
    fn subset_ttf(
        &self,
        used_chars: &[char],
    ) -> Option<(Vec<u8>, std::collections::HashMap<char, u16>)> {
        // 1) 收集保留字形集 + old_gid → new_gid 紧凑映射。
        //    关键：子集内字形**重新编号为连续 0..N-1**（N = 保留集大小），
        //    而非稀疏保留源 gid——源字体（如 Arial Unicode MS 5 万+ 字形）
        //    稀疏保留会令 loca/hmtx 需覆盖 max_gid+1 个槽位，glyf 提取在
        //    小 gid 处即越界失败（2026-12-30 实证）。紧凑重排后子集结构与
        //    字体规模解耦，任何源字体都能子集化。
        let mut keep_set: std::collections::BTreeSet<u16> = std::collections::BTreeSet::new();
        keep_set.insert(0); // .notdef 恒在
        let mut char_old_gid: std::collections::HashMap<char, u16> =
            std::collections::HashMap::new();
        for &c in used_chars {
            if c == '\0' {
                continue;
            }
            let gid = self.gid_of(c);
            keep_set.insert(gid);
            char_old_gid.insert(c, gid);
        }
        let num_glyphs = keep_set.len() as u16;
        if num_glyphs == 0 {
            return None; // 恒不触发（keep_set 初始含 0）——防御性保留
        }

        // 2) 读源表（RawFace 表记录 + 解析）
        let raw = RawFace::parse(&self.ttf_bytes, 0).ok()?;
        let head_raw = raw.table(Tag::from_bytes(b"head"));
        let hhea_raw = raw.table(Tag::from_bytes(b"hhea"));
        let maxp_raw = raw.table(Tag::from_bytes(b"maxp"));
        let hmtx_raw = raw.table(Tag::from_bytes(b"hmtx"));
        let loca_raw = raw.table(Tag::from_bytes(b"loca"));
        let glyf_raw = raw.table(Tag::from_bytes(b"glyf"));
        let (head_raw, hhea_raw, maxp_raw, hmtx_raw, loca_raw, glyf_raw) =
            match (head_raw, hhea_raw, maxp_raw, hmtx_raw, loca_raw, glyf_raw) {
                (Some(a), Some(b), Some(c), Some(d), Some(e), Some(f)) => (a, b, c, d, e, f),
                _ => return None, // 六表任一缺失：非标准 TTF，回退整份嵌入
            };

        let head_t = head::Table::parse(head_raw)?;
        let maxp_t = maxp::Table::parse(maxp_raw)?;
        let loca_t = loca::Table::parse(
            maxp_t.number_of_glyphs,
            head_t.index_to_location_format,
            loca_raw,
        )?;
        let hhea_t = hhea::Table::parse(hhea_raw)?;

        // 2.5) composite 组件闭包收集（BFS 工作队列）——修复 é/ñ/ü/中文等
        // 复合字形（如 é = 'e' + ◌́ 组合字形，组件引用基础字形）子集化回退
        // 23MB 整份嵌入的缺陷（2026-12-30 实测：含复合字形文本全部回退）。
        //
        // 策略：从字符直接映射的 gid 出发，逐字形解析 glyf——composite
        // （首 i16 number_of_contours < 0）的组件 gid 递归加入 keep_set，
        // 直至闭包不动点。组件自身若也是 composite（嵌套组合）同样被展开
        // 收集——闭包保证提取循环的组件查表不可能失败。
        //
        // loca 读取辅助（闭包内外共用——ttf-parser glyph_range 对空字形判
        // None 但空字形是合法 TTF 形态；真越界 = idx+1 >= loca 项数）。
        let loca_count = loca_t.len() as usize;
        let read_loca_offset = |idx: usize| -> Option<u32> {
            match loca_t {
                loca::Table::Short(ref arr) => {
                    if idx < arr.len() as usize {
                        Some(u32::from(arr.get(idx as u16)?))
                    } else {
                        None
                    }
                }
                loca::Table::Long(ref arr) => {
                    if idx < arr.len() as usize {
                        arr.get(idx as u16)
                    } else {
                        None
                    }
                }
            }
        };
        // glyf 原始字节切片（loca 偏移 → 字节区间；Short 格式偏移 ×2）。
        // 越界/空字形返回 None（调用方按场景处理）。
        let glyf_scale = if loca_raw.len() >= 4 * loca_count {
            1u32
        } else {
            2u32
        };
        let glyf_slice_of = |gid: u16| -> Option<&[u8]> {
            let off_start = read_loca_offset(gid as usize)?;
            let off_end = read_loca_offset((gid + 1) as usize).unwrap_or(glyf_raw.len() as u32);
            let g_start = (off_start * glyf_scale) as usize;
            let g_end = (off_end * glyf_scale) as usize;
            if g_end > g_start && g_end <= glyf_raw.len() {
                glyf_raw.get(g_start..g_end)
            } else {
                None // 空字形或越界
            }
        };
        // BFS 收集组件闭包：work_queue 初始为字符直接映射的 gid 集。
        let mut work_queue: Vec<u16> = keep_set.iter().copied().collect();
        let mut visited: std::collections::BTreeSet<u16> = keep_set.clone();
        while let Some(gid) = work_queue.pop() {
            // 仅 composite 字形有组件（simple/empty 跳过）；解析失败（畸形
            // glyf）静默跳过——闭包尽力而为，失败字形在提取循环按原逻辑处理。
            let Some(bytes) = glyf_slice_of(gid) else {
                continue;
            };
            if bytes.is_empty() || (bytes[0] as i8) >= 0 {
                continue; // simple glyph / 空字形
            }
            // composite：逐组件解析。每组件占 flags(2)+glyph_id(2) 固定 4 字节
            // 加变长参数；flags 在本组件全部参数读完后才能丢弃。
            let mut off = 10usize; // contours i16(2) + bbox(8)
            while off + 4 <= bytes.len() {
                let flags = u16::from_be_bytes([bytes[off], bytes[off + 1]]);
                let comp_gid = u16::from_be_bytes([bytes[off + 2], bytes[off + 3]]);
                if visited.insert(comp_gid) {
                    work_queue.push(comp_gid);
                    keep_set.insert(comp_gid);
                }
                // 变长参数跳过：先跨过本组件的 flags+gid 固定 4 字节，再跨参数
                off += 4;
                if flags & 0x0001 != 0 {
                    off += 4; // ARG_1_AND_2_ARE_WORDS：e/f 各 i16
                } else {
                    off += 2; // i8 e/f
                }
                if flags & 0x0080 != 0 {
                    off += 8; // TWO_BY_TWO：4×F2DOT14
                } else if flags & 0x0040 != 0 {
                    off += 4; // X_AND_Y_SCALE：2×F2DOT14
                } else if flags & 0x0008 != 0 {
                    off += 2; // SCALE：1×F2DOT14
                }
                if flags & 0x0020 == 0 {
                    break; // MORE_COMPONENTS 清零 → 末组件
                }
            }
        }
        // 闭包收集后重算紧凑映射与 num_glyphs（keep_set 已含组件字形）
        let old_to_new: std::collections::HashMap<u16, u16> = keep_set
            .iter()
            .enumerate()
            .map(|(new, &old)| (old, new as u16))
            .collect();
        let num_glyphs = keep_set.len() as u16;

        // 3) 逐保留字形（old_gid 升序 = new_gid 升序）提取 glyf 数据，
        //    composite 组件引用重映射 old_gid → new_gid。
        //    组件闭包已在 2.5 收集——查表不可能失败（闭包不动点保证）。
        let mut glyf_out: Vec<u8> = Vec::new();
        let mut loca_out: Vec<u32> = Vec::with_capacity(num_glyphs as usize + 1);
        loca_out.push(0);
        for &old_gid in keep_set.iter() {
            // 空字形（glyf_slice_of None：loca 相邻偏移相等或越界兜底）：
            // 合法 TTF 形态——保留空 glyph，跳过 glyf 数据拷贝。
            // 非空但切片越界（畸形 glyf 表长）：回退整份嵌入。
            let mut glyph_bytes: Vec<u8> = match glyf_slice_of(old_gid) {
                Some(s) => s.to_vec(),
                None => {
                    // 区分空字形与越界：loca 偏移可读但区间空 = 空字形；
                    // 偏移本身不可读 = 越界（畸形）。
                    let off可读 = read_loca_offset(old_gid as usize).is_some();
                    if !off可读 {
                        return None; // loca 越界：畸形字体，回退整份嵌入
                    }
                    Vec::new() // 空字形
                }
            };
            let src_empty = glyph_bytes.is_empty();
            // composite（首 i16 number_of_contours < 0）：头 10 字节后逐组件；
            // 组件 glyph_id 重映射为 new_gid（紧凑编号——Identity CID→GID 直通）。
            if !src_empty && (glyph_bytes[0] as i8) < 0 {
                let mut off = 10usize; // contours i16(2) + bbox(8)
                while off + 4 <= glyph_bytes.len() {
                    let flags = u16::from_be_bytes([glyph_bytes[off], glyph_bytes[off + 1]]);
                    let comp_old = u16::from_be_bytes([glyph_bytes[off + 2], glyph_bytes[off + 3]]);
                    // 闭包保证命中（2.5 收集）——None 仅理论可能（防御回退）
                    let &comp_new = old_to_new.get(&comp_old)?;
                    glyph_bytes[off + 2] = (comp_new >> 8) as u8;
                    glyph_bytes[off + 3] = (comp_new & 0xFF) as u8;
                    // 变长参数跳过：先跨过本组件 flags+gid 固定 4 字节，再跨参数。
                    // 重映射写回只覆盖 gid 字段（off+2..off+4），flags 字段保持
                    // 原值——前进逻辑依赖原始 flags。
                    off += 4;
                    if flags & 0x0001 != 0 {
                        off += 4; // ARG_1_AND_2_ARE_WORDS：e/f 各 i16
                    } else {
                        off += 2; // i8 e/f
                    }
                    if flags & 0x0080 != 0 {
                        off += 8; // TWO_BY_TWO：4×F2DOT14
                    } else if flags & 0x0040 != 0 {
                        off += 4; // X_AND_Y_SCALE：2×F2DOT14
                    } else if flags & 0x0008 != 0 {
                        off += 2; // SCALE：1×F2DOT14
                    }
                    if flags & 0x0020 == 0 {
                        break; // MORE_COMPONENTS 清零 → 末组件
                    }
                }
            }
            glyf_out.extend_from_slice(&glyph_bytes);
            // 4 字节对齐填充（loca long 偏移约定）
            while glyf_out.len() % 4 != 0 {
                glyf_out.push(0);
            }
            loca_out.push(glyf_out.len() as u32);
        }

        // 4) 重建 hmtx（紧凑 num_glyphs 条；numberOfHMetrics = num_glyphs——
        //    全部字形都有独立 metrics，尾项复制规则不触发）
        let mut hmtx_out: Vec<u8> = Vec::with_capacity(num_glyphs as usize * 4);
        for &old_gid in keep_set.iter() {
            let (adv, lsb) = if old_gid < hhea_t.number_of_metrics {
                (
                    self.face.glyph_hor_advance(GlyphId(old_gid)).unwrap_or(0),
                    self.face
                        .glyph_hor_side_bearing(GlyphId(old_gid))
                        .unwrap_or(0),
                )
            } else {
                // gid >= numberOfHMetrics：lsb 存 bearings 区（源 hmtx 偏移
                // numberOfMetrics*4 起每 gid 一条 i16），advance 复制尾项。
                let lsb = {
                    let base = hhea_t.number_of_metrics as usize * 4;
                    let idx = (old_gid as usize - hhea_t.number_of_metrics as usize) * 2;
                    if base + idx + 2 <= hmtx_raw.len() {
                        i16::from_be_bytes([hmtx_raw[base + idx], hmtx_raw[base + idx + 1]])
                    } else {
                        0
                    }
                };
                let last_adv = self
                    .face
                    .glyph_hor_advance(GlyphId(hhea_t.number_of_metrics.saturating_sub(1)))
                    .unwrap_or(0);
                (last_adv, lsb)
            };
            hmtx_out.extend_from_slice(&adv.to_be_bytes());
            hmtx_out.extend_from_slice(&lsb.to_be_bytes());
        }

        // 5) 重建 head（indexToLocFormat 强制 long=1——loca_out 按 long 写）。
        //    偏移 50：version4+revision4+checkSum4+magic4+flags2+upem2+created8
        //    +modified8+bbox8+macStyle2+lowestPPEM2+fontDirectionHint2 = 50。
        let mut head_out = head_raw.to_vec();
        if head_out.len() < 52 {
            return None; // 表过短：畸形字体，回退整份嵌入
        }
        head_out[50..52].copy_from_slice(&1u16.to_be_bytes());

        // 6) 重建 maxp（numGlyphs @ offset 4）与 hhea（numberOfHMetrics @ 34）
        let mut maxp_out = maxp_raw.to_vec();
        if maxp_out.len() < 6 {
            return None; // 表过短：畸形字体，回退整份嵌入
        }
        maxp_out[4..6].copy_from_slice(&num_glyphs.to_be_bytes());
        let mut hhea_out = hhea_raw.to_vec();
        if hhea_out.len() < 36 {
            return None; // 表过短：畸形字体，回退整份嵌入
        }
        hhea_out[34..36].copy_from_slice(&num_glyphs.to_be_bytes());

        // 7) 组装 sfnt。表集 = 源表全保留（cmap/os2/post/name 等整份拷贝——
        //    体积代价小且保兼容性）+ 重写 6 表。表记录按 tag 升序（sfnt 规范
        //    binary search 前提）；checkSum 全 0（PDF 阅读器不校验）。
        let mut tables: Vec<([u8; 4], Vec<u8>)> = Vec::new();
        const REWRITTEN: [&[u8; 4]; 6] = [b"head", b"hhea", b"maxp", b"hmtx", b"loca", b"glyf"];
        for i in 0..raw.table_records.len() {
            if let Some(rec) = raw.table_records.get(i) {
                let tag_arr: [u8; 4] = rec.tag.to_bytes();
                if REWRITTEN.contains(&&tag_arr) {
                    continue;
                }
                if let Some(data) = raw.table(rec.tag) {
                    tables.push((tag_arr, data.to_vec()));
                }
            }
        }
        tables.push((*b"glyf", glyf_out));
        tables.push((*b"head", head_out));
        tables.push((*b"hhea", hhea_out));
        tables.push((*b"hmtx", hmtx_out));
        tables.push((
            *b"loca",
            loca_out.iter().flat_map(|&o| o.to_be_bytes()).collect(),
        ));
        tables.push((*b"maxp", maxp_out));
        tables.sort_by_key(|(tag, _)| *tag);

        let num_tables = tables.len() as u16;
        let mut search_range = 16u32;
        let mut entry_selector = 0u16;
        while search_range * 2 <= num_tables as u32 * 16 {
            search_range *= 2;
            entry_selector += 1;
        }
        let range_shift = num_tables as u32 * 16 - search_range;

        let header_len = 12 + 16 * tables.len();
        let mut sfnt: Vec<u8> = Vec::with_capacity(header_len + 4096);
        sfnt.extend_from_slice(&0x00010000u32.to_be_bytes()); // TrueType magic
        sfnt.extend_from_slice(&num_tables.to_be_bytes());
        // sfnt 头固定 12 字节：searchRange/entrySelector/rangeShift 均为 u16，
        // 按 u32 写会令头部超长 4 字节、全部表数据偏移错位（渲染成点阵）。
        sfnt.extend_from_slice(&(search_range as u16).to_be_bytes());
        sfnt.extend_from_slice(&entry_selector.to_be_bytes());
        sfnt.extend_from_slice(&(range_shift as u16).to_be_bytes());

        // 表数据区：header_len 起，逐表 4 字节对齐（sfnt 规范要求）
        let mut offset = header_len as u32;
        let mut records_area: Vec<u8> = Vec::with_capacity(16 * tables.len());
        let mut data_area: Vec<u8> = Vec::new();
        for (tag, data) in &tables {
            let mut rec = [0u8; 16];
            rec[0..4].copy_from_slice(tag);
            // checkSum = 0（占位——PDF 阅读器不校验）
            rec[8..12].copy_from_slice(&offset.to_be_bytes());
            rec[12..16].copy_from_slice(&(data.len() as u32).to_be_bytes());
            records_area.extend_from_slice(&rec);
            data_area.extend_from_slice(data);
            // 填充字节必须真实写入——否则其后所有表的实际位置与
            // 记录的 offset 脱节（如 54 字节的 head 之后的表整体错 2 字节）
            let pad = (4 - data.len() % 4) % 4;
            if pad > 0 {
                data_area.extend(std::iter::repeat_n(0u8, pad));
            }
            offset += data.len() as u32 + pad as u32;
        }
        sfnt.extend_from_slice(&records_area);
        sfnt.extend_from_slice(&data_area);

        // 8) char → CID 映射（= new_gid 紧凑编号；Identity-H 下 CID 直通子集 GID）
        let mut char_cid_map: std::collections::HashMap<char, u16> =
            std::collections::HashMap::with_capacity(char_old_gid.len());
        for (&c, &old_gid) in &char_old_gid {
            if let Some(&new_gid) = old_to_new.get(&old_gid) {
                char_cid_map.insert(c, new_gid);
            }
        }
        Some((sfnt, char_cid_map))
    }
}

// ==================== PDF 生成 ====================

/// 从 SVG 字符串生成 PDF 字节流。
///
/// # 参数
/// - `svg_content`: SVG 字符串（render_svg_string 输出，含 dasharray/alpha 注入）
/// - `width_in` / `height_in`: 页面物理尺寸（英寸）
/// - `font_ttf`: 默认 sans-serif 字体 TTF 二进制（None → 文本跳过，PDF 仍有效）
pub fn svg_to_pdf_bytes(
    svg_content: &str,
    width_in: f64,
    height_in: f64,
    font_ttf: Option<Vec<u8>>,
) -> Result<Vec<u8>, PdfError> {
    let (elements, svg_w, svg_h) = parse_svg_with_content(svg_content);

    // 图表实际用到的字符（子集化 + ToUnicode 共用）
    let mut used_chars: Vec<char> = Vec::new();
    {
        let mut seen = std::collections::HashSet::new();
        for el in &elements {
            if let SvgElement::Text { text, .. } = el {
                for c in text.chars() {
                    if seen.insert(c) {
                        used_chars.push(c);
                    }
                }
            }
        }
    }

    // 字体子集化：subset_ttf 返回 (子集 TTF, char→CID 映射)。CID = 子集内
    // 紧凑重排后的 new_gid（Identity-H 下 CID 直通子集 GID）。失败回退
    // 整份嵌入（char→CID 同步回退为 gid 直通——与整份 TTF 语义一致）。
    let font = font_ttf
        .as_ref()
        .and_then(|b| EmbeddedFont::from_ttf(b.clone()))
        .map(|f| {
            let (subset_bytes, cid_map) = f
                .subset_ttf(&used_chars)
                .unwrap_or_else(|| (f.ttf_bytes.clone(), default_cid_map(&f, &used_chars)));
            (f, subset_bytes, cid_map)
        });

    // ---- PDF 对象 ID 规划 ----
    // 1 catalog | 2 page-tree | 3 page | 4 resources(dict inline via page writer)
    // 5 content-stream | 10 Type0 | 11 CIDFontType2 | 12 FontDescriptor
    // 13 FontFile2(子集 TTF) | 14 identity-H CMap(编码) | 15 ToUnicode CMap
    // 16+ ExtGState 动态池（预扫描收集的去重 alpha 档，每档一个 Ref）
    let catalog_id = Ref::new(1);
    let page_tree_id = Ref::new(2);
    let page_id = Ref::new(3);
    let content_id = Ref::new(5);
    let type0_id = Ref::new(10);
    let cid_font_id = Ref::new(11);
    let font_desc_id = Ref::new(12);
    let font_file_id = Ref::new(13);
    let encoding_cmap_id = Ref::new(14);
    let to_unicode_id = Ref::new(15);

    // ---- ExtGState 多档 alpha 预扫描 ----
    // 收集全部元素的精确 alpha（0 < a < 1）→ 升序去重 → 每档分配 GS 名
    // （GS1/GS2/...）与 Ref ID（16 起连续）。apply_alpha 按元素 alpha 查表
    // 输出对应 /GSn——精确透明度（修复此前全量映射 0.5 档的色差：
    // fill_between 默认 alpha=0.3 会被渲染成 0.5）。
    //
    // 取值规则（与 SVG 渲染端注入语义一致）：
    // - Polyline：stroke-opacity 注入属性优先于 opacity（plotters SVG 的
    //   opacity 恒为 1——线 alpha 只经 stroke-opacity 通道；`opacity.or(...)`
    //   会被 opacity="1" 短路漏掉全部折线 alpha 档——2026-12-30 实证）。
    // - 其余元素：opacity 单通道。
    let mut alpha_values: Vec<f64> = Vec::new();
    {
        let mut seen = std::collections::HashSet::new();
        for el in &elements {
            let a = match el {
                SvgElement::Rect { opacity, .. } => *opacity,
                SvgElement::Polyline {
                    opacity,
                    stroke_opacity,
                    ..
                } => stroke_opacity.or(*opacity),
                SvgElement::Polygon { opacity, .. } => *opacity,
                SvgElement::Circle { opacity, .. } => *opacity,
                SvgElement::Text { opacity, .. } => *opacity,
            };
            if let Some(a) = a
                && a > 0.0
                && a < 1.0
                && seen.insert(a.to_bits())
            {
                alpha_values.push(a);
            }
        }
        alpha_values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    }
    // alpha 值 → GS 名（"GS1"/"GS2"/...）；Ref ID = 16 + 索引（升序去重后
    // 每档唯一，渲染时按值查名即可——无需 Ref 反查）
    let gs_name_of: std::collections::HashMap<u64, String> = alpha_values
        .iter()
        .enumerate()
        .map(|(i, &a)| (a.to_bits(), format!("GS{}", i + 1)))
        .collect();

    let mut pdf = Pdf::new();
    pdf.catalog(catalog_id).pages(page_tree_id);
    pdf.pages(page_tree_id).kids([page_id]).count(1);

    // 页面：尺寸 = 英寸 × 72（pt）；SVG 像素 → pt 缩放 = 72*dpi/svg_px，
    // 但 render 端已按 used_dpi 输出像素（svg_w = out_w），物理尺寸固定 →
    // scale_pt_per_px = width_in*72 / svg_w。
    let width_pt = (width_in * 72.0) as f32;
    let height_pt = (height_in * 72.0) as f32;
    let scale = if svg_w > 0.0 {
        width_pt / svg_w as f32
    } else {
        1.0
    };

    let font_name = Name(b"F1");

    let mut page = pdf.page(page_id);
    page.media_box(Rect::new(0.0, 0.0, width_pt, height_pt));
    page.parent(page_tree_id);
    page.contents(content_id);
    {
        let mut res = page.resources();
        res.fonts().pair(font_name, type0_id);
        // ExtGState 动态池注册（预扫描的每档 alpha 一个 GS 名/Ref）
        let mut sgs_res = res.ext_g_states();
        for (i, _) in alpha_values.iter().enumerate() {
            sgs_res.pair(
                Name(format!("GS{}", i + 1).as_bytes()),
                Ref::new(16 + i as i32),
            );
        }
    }
    page.finish();

    // ---- 子集 CID 映射（char → CID = 源 gid；subset_ttf 返回） ----
    // font 为 None 时为空表——render_text_pdf 不会被调用。
    let cid_of: std::collections::HashMap<char, u16> = match font.as_ref() {
        Some((_, _, map)) => map.clone(),
        None => std::collections::HashMap::new(),
    };

    // ---- 字体对象链（仅有字体时写；文本元素依赖它） ----
    if let Some((f, subset_bytes, _)) = font.as_ref() {
        // Identity-H 编码 CMap（2 字节 CID → 同值 GID；显式 CMap 比
        // predefined 稳——部分阅读器对 Identity-H + 无 CMap 挑剔）
        let identity_bytes = build_identity_h_cmap();
        pdf.cmap(encoding_cmap_id, &identity_bytes);

        // ToUnicode CMap（CID → unicode，供复制/搜索）。CID = 源 gid——
        // 直接由 char_cid_map 反查（同 gid 多 char 取先者）。
        let sys_info = SystemInfo {
            registry: Str(b"Adobe"),
            ordering: Str(b"Identity"),
            supplement: 0,
        };
        let mut tounicode = UnicodeCmap::<u16>::new(Name(b"F1"), sys_info);
        let mut mapped_gids = std::collections::HashSet::new();
        for &c in &used_chars {
            if let Some(&gid) = cid_of.get(&c).filter(|_| mapped_gids.insert(cid_of[&c])) {
                tounicode.pair(gid, c);
            }
        }
        let tounicode_bytes = tounicode.finish();
        pdf.cmap(to_unicode_id, &tounicode_bytes);

        // Type0（复合字体；BaseFont 子集标签 6 字母 + '+' 前缀——PDF 规范）
        pdf.type0_font(type0_id)
            .base_font(Name(b"RSPLIB+DejaVuSans"))
            .encoding_cmap(encoding_cmap_id)
            .descendant_font(cid_font_id)
            .to_unicode(to_unicode_id);

        // CIDFontType2（TrueType 字形描述；CID→GID Identity——子集内 CID 即 GID）
        {
            let mut cid = pdf.cid_font(cid_font_id);
            cid.subtype(CidFontType::Type2)
                .base_font(Name(b"RSPLIB+DejaVuSans"))
                .font_descriptor(font_desc_id)
                .default_width(1000.0);
            // /W 逐 CID 宽度（子集 hmtx → 1/1000 em）——缺省时全部字形按 /DW
            // = 1000 均一宽度排版（字母间距失真）。
            if let Some(widths) = EmbeddedFont::subset_widths_1000(subset_bytes) {
                cid.widths().consecutive(0, widths);
            }
            cid.cid_to_gid_map_predefined(Name(b"Identity"));
        }

        // FontDescriptor（度量从源 TTF 提取；bbox 用源字体全局框——子集不越界）
        let bbox = Rect::new(
            f.bbox.0 as f32,
            f.bbox.1 as f32,
            f.bbox.2 as f32,
            f.bbox.3 as f32,
        );
        pdf.font_descriptor(font_desc_id)
            .name(Name(b"RSPLIB+DejaVuSans"))
            .flags(FontFlags::NON_SYMBOLIC)
            .bbox(bbox)
            .italic_angle(0.0)
            .ascent(f.ascent as f32)
            .descent(f.descent as f32)
            .cap_height(f.cap_height as f32)
            .x_height(f.x_height as f32)
            .stem_v(80.0)
            .font_file2(font_file_id);

        // FontFile2：子集化 TTF（FlateDecode 压缩）。/Length1 = 未压缩长度
        //（FontFile2 stream 字典规范必填项——缺失时部分阅读器拒绝加载嵌入字体）。
        let compressed = flate_compress(subset_bytes);
        let len1 = subset_bytes.len() as i32;
        pdf.stream(font_file_id, &compressed)
            .filter(Filter::FlateDecode)
            .pair(pdf_writer::Name(b"Length1"), len1);
    }

    // ---- ExtGState 动态池（预扫描的每档 alpha 一个字典，Ref 16 起连续） ----
    // CA = 描边 alpha（stroking）、ca = 填充 alpha（non-stroking）——PDF 规范
    // 键义（stroking_alpha→CA / non_stroking_alpha→ca）。每档独立字典——
    // 精确透明度（0.3 档不再被 0.5 档近似）。
    for (i, &a) in alpha_values.iter().enumerate() {
        let mut sgs = pdf.ext_graphics(Ref::new(16 + i as i32));
        sgs.pair(Name(b"Type"), Name(b"ExtGState"));
        sgs.pair(Name(b"CA"), a as f32); // 描边 alpha
        sgs.pair(Name(b"ca"), a as f32); // 填充 alpha
        sgs.pair(Name(b"BM"), Name(b"Normal"));
    }

    // ---- 内容流 ----
    let mut content = Content::new();
    content.save_state();
    // 全局缩放：SVG px → PDF pt（y 翻转在此统一处理：平移 + 缩放矩阵）
    // Tm 风格：[scale 0 0 -scale 0 height_pt]——x 不变、y 翻转
    content.transform([scale, 0.0, 0.0, -scale, 0.0, height_pt]);

    // 默认线宽/端点（与 SVG 渲染端一致：butt 端点、round join）
    content.set_line_width(1.0);
    content.set_line_join(pdf_writer::types::LineJoinStyle::RoundJoin);
    content.set_line_cap(pdf_writer::types::LineCapStyle::ButtCap);

    // 按 SVG 文档顺序渲染（z 序天然正确：后画者在上）
    for el in &elements {
        match el {
            SvgElement::Rect {
                x,
                y,
                width,
                height,
                fill,
                stroke,
                stroke_width,
                opacity,
            } => {
                render_rect_pdf(
                    &mut content,
                    &gs_name_of,
                    *x,
                    *y,
                    *width,
                    *height,
                    &svg_h,
                    fill.as_deref(),
                    stroke.as_deref(),
                    *stroke_width,
                    *opacity,
                );
            }
            SvgElement::Polyline {
                points,
                stroke,
                stroke_width,
                stroke_dasharray,
                stroke_opacity,
                opacity,
            } => {
                render_polyline_pdf(
                    &mut content,
                    &gs_name_of,
                    points,
                    &svg_h,
                    stroke.as_deref(),
                    *stroke_width,
                    stroke_dasharray.as_deref(),
                    // stroke-opacity 注入属性优先于 opacity（与预扫描同规则：
                    // plotters SVG 的 opacity 恒为 1，线 alpha 只经
                    // stroke-opacity 通道——or 反序会漏掉全部折线 alpha 档）
                    stroke_opacity.or(*opacity),
                );
            }
            SvgElement::Polygon {
                points,
                fill,
                stroke,
                stroke_width,
                opacity,
            } => {
                render_polygon_pdf(
                    &mut content,
                    &gs_name_of,
                    points,
                    &svg_h,
                    fill.as_deref(),
                    stroke.as_deref(),
                    *stroke_width,
                    *opacity,
                );
            }
            SvgElement::Circle {
                cx,
                cy,
                r,
                fill,
                stroke,
                stroke_width,
                opacity,
            } => {
                render_circle_pdf(
                    &mut content,
                    &gs_name_of,
                    *cx,
                    *cy,
                    *r,
                    &svg_h,
                    fill.as_deref(),
                    stroke.as_deref(),
                    *stroke_width,
                    *opacity,
                );
            }
            SvgElement::Text {
                x,
                y,
                dy,
                text,
                font_size,
                fill,
                opacity,
                text_anchor,
                transform_rotate,
            } => {
                if let Some((f, _, _)) = font.as_ref() {
                    render_text_pdf(
                        &mut content,
                        &gs_name_of,
                        f,
                        &cid_of,
                        *x,
                        *y,
                        *dy,
                        text,
                        *font_size,
                        fill.as_deref(),
                        *opacity,
                        text_anchor.as_deref(),
                        transform_rotate.as_ref().map(|(a, cx, cy)| (*a, *cx, *cy)),
                        &svg_h,
                        scale,
                        height_pt,
                    );
                }
                // 无字体：文本跳过（PDF 仍有效）
            }
        }
    }

    content.restore_state();
    let content_buf = content.finish();
    pdf.stream(content_id, &content_buf);

    let buf: Vec<u8> = pdf.finish();
    Ok(buf)
}

/// Identity-H CMap 字节（CIDSpaceRange 全 16-bit + 无映射——编码直通 GID）
fn build_identity_h_cmap() -> Vec<u8> {
    // 最小可用 Identity-H：仅声明 codespace，映射表为空（Tj 的 2 字节值即 CID=GID）
    let mut out = Vec::new();
    out.extend_from_slice(b"/CIDInit /ProcSet findresource begin\n");
    out.extend_from_slice(b"12 dict begin\n");
    out.extend_from_slice(b"begincmap\n");
    out.extend_from_slice(
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> def\n",
    );
    out.extend_from_slice(b"/CMapName /Identity-H def\n");
    out.extend_from_slice(b"/CMapType 2 def\n");
    out.extend_from_slice(b"1 begincodespacerange\n");
    out.extend_from_slice(b"<0000> <FFFF>\n");
    out.extend_from_slice(b"endcodespacerange\n");
    out.extend_from_slice(b"0 beginbfchar\n");
    out.extend_from_slice(b"endbfchar\n");
    out.extend_from_slice(b"endcmap\n");
    out.extend_from_slice(b"CMapName currentdict /CMap defineresource pop\n");
    out.extend_from_slice(b"end\n");
    out
}

/// 子集化失败时的回退 char→CID 映射：CID = 源 gid 直通（与整份 TTF 嵌入
/// 语义一致——整份字体下所有 gid 都可用，Identity-H CID=GID）。
fn default_cid_map(
    font: &EmbeddedFont,
    used_chars: &[char],
) -> std::collections::HashMap<char, u16> {
    let mut map = std::collections::HashMap::with_capacity(used_chars.len());
    for &c in used_chars {
        map.insert(c, font.gid_of(c));
    }
    map
}

/// Python 可调用：对任意 TTF 二进制执行子集化（诊断用）。
/// 返回 (子集大小, 映射大小)；失败 Err（表缺失/结构异常/组件越界）。
#[pyfunction]
pub fn debug_subset_ttf(ttf_bytes: Vec<u8>, text: &str) -> PyResult<(usize, usize)> {
    let f = EmbeddedFont::from_ttf(ttf_bytes)
        .ok_or_else(|| PyValueError::new_err("EmbeddedFont::from_ttf failed"))?;
    let used: Vec<char> = text.chars().collect();
    match f.subset_ttf(&used) {
        Some((subset, map)) => Ok((subset.len(), map.len())),
        None => Err(PyValueError::new_err(
            "subset_ttf returned None（表缺失/结构异常/组件越界）",
        )),
    }
}

// ==================== 元素渲染 ====================

/// 应用 alpha：按元素 alpha 值查预扫描表输出对应 `/GSn`（精确透明度档）。
///
/// alpha ≥ 1 / None：默认图形状态即全不透明，无需 `gs` 操作（PDF 默认
/// ca/CA = 1.0）；alpha ∈ (0,1)：查 `gs_name_of` 得 GS 名（预扫描保证命中——
/// 收集与渲染同一元素集、同一取值规则）。
fn apply_alpha(
    content: &mut Content,
    alpha: Option<f64>,
    gs_name_of: &std::collections::HashMap<u64, String>,
) {
    if let Some(a) = alpha
        && a > 0.0
        && a < 1.0
        && let Some(gs_name) = gs_name_of.get(&a.to_bits())
    {
        content
            .op("gs")
            .operand(pdf_writer::Name(gs_name.as_bytes()));
    }
}

fn render_rect_pdf(
    content: &mut Content,
    gs_name_of: &std::collections::HashMap<u64, String>,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    _svg_h: &f64, // y 翻转已在全局 transform 处理
    fill: Option<&str>,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
    opacity: Option<f64>,
) {
    apply_alpha(content, opacity, gs_name_of);
    content.rect(x as f32, y as f32, w as f32, h as f32);
    if let Some(fc) = fill
        && let Some((r, g, b)) = parse_color(fc)
    {
        content.set_fill_rgb(r, g, b);
        content.fill_nonzero();
    }
    if let Some(sc) = stroke
        && let Some((r, g, b)) = parse_color(sc)
    {
        content.set_stroke_rgb(r, g, b);
        if let Some(sw) = stroke_width {
            content.set_line_width(sw as f32);
        }
        content.stroke();
    }
}

fn render_polyline_pdf(
    content: &mut Content,
    gs_name_of: &std::collections::HashMap<u64, String>,
    points: &[(f64, f64)],
    _svg_h: &f64,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
    stroke_dasharray: Option<&str>,
    opacity: Option<f64>,
) {
    if points.is_empty() {
        return;
    }
    // alpha 取值（stroke-opacity 优先）已在调用点合并——此处直接用
    apply_alpha(content, opacity, gs_name_of);
    let (x0, y0) = points[0];
    content.move_to(x0 as f32, y0 as f32);
    for &(x, y) in &points[1..] {
        content.line_to(x as f32, y as f32);
    }
    // 虚线
    if let Some(d) = stroke_dasharray
        && let Some(pattern) = parse_dasharray(d)
    {
        content.set_dash_pattern(pattern, 0.0);
    }
    if let Some(sc) = stroke
        && let Some((r, g, b)) = parse_color(sc)
    {
        content.set_stroke_rgb(r, g, b);
        if let Some(sw) = stroke_width {
            content.set_line_width(sw as f32);
        }
        content.stroke();
    }
    // 恢复实线（后续元素默认实线）
    if stroke_dasharray.is_some() {
        content.set_dash_pattern(vec![], 0.0);
    }
}

/// 渲染 polygon 元素（fill_between 等输出——闭合路径，默认填充而非描边）。
///
/// 与 polyline 的区别：隐式 close_path（SVG polygon 规范：末点自动连回首点）
/// + 默认 fill（stroke="none" 时仅填充）。alpha 经 gs_name_of 查表精确档。
fn render_polygon_pdf(
    content: &mut Content,
    gs_name_of: &std::collections::HashMap<u64, String>,
    points: &[(f64, f64)],
    _svg_h: &f64,
    fill: Option<&str>,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
    opacity: Option<f64>,
) {
    if points.is_empty() {
        return;
    }
    apply_alpha(content, opacity, gs_name_of);
    let (x0, y0) = points[0];
    content.move_to(x0 as f32, y0 as f32);
    for &(x, y) in &points[1..] {
        content.line_to(x as f32, y as f32);
    }
    // SVG polygon 规范：隐式闭合（末点连回首点）——close_path 后填充/描边
    content.close_path();
    if let Some(fc) = fill
        && let Some((r, g, b)) = parse_color(fc)
    {
        content.set_fill_rgb(r, g, b);
        content.fill_nonzero();
    }
    if let Some(sc) = stroke
        && sc != "none"
        && let Some((r, g, b)) = parse_color(sc)
    {
        content.set_stroke_rgb(r, g, b);
        if let Some(sw) = stroke_width {
            content.set_line_width(sw as f32);
        }
        content.stroke();
    }
}

fn render_circle_pdf(
    content: &mut Content,
    gs_name_of: &std::collections::HashMap<u64, String>,
    cx: f64,
    cy: f64,
    r: f64,
    _svg_h: &f64,
    fill: Option<&str>,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
    opacity: Option<f64>,
) {
    apply_alpha(content, opacity, gs_name_of);
    // 4 段 bezier 近似圆（kappa = 4*(√2-1)/3 ≈ 0.55228）
    let k = 0.55228 * r;
    content.move_to((cx + r) as f32, cy as f32);
    content.cubic_to(
        (cx + r) as f32,
        (cy + k) as f32,
        (cx + k) as f32,
        (cy + r) as f32,
        cx as f32,
        (cy + r) as f32,
    );
    content.cubic_to(
        (cx - k) as f32,
        (cy + r) as f32,
        (cx - r) as f32,
        (cy + k) as f32,
        (cx - r) as f32,
        cy as f32,
    );
    content.cubic_to(
        (cx - r) as f32,
        (cy - k) as f32,
        (cx - k) as f32,
        (cy - r) as f32,
        cx as f32,
        (cy - r) as f32,
    );
    content.cubic_to(
        (cx + k) as f32,
        (cy - r) as f32,
        (cx + r) as f32,
        (cy - k) as f32,
        (cx + r) as f32,
        cy as f32,
    );
    content.close_path();
    if let Some(fc) = fill
        && let Some((r2, g, b)) = parse_color(fc)
    {
        content.set_fill_rgb(r2, g, b);
        content.fill_nonzero();
    }
    if let Some(sc) = stroke
        && let Some((r2, g, b)) = parse_color(sc)
    {
        content.set_stroke_rgb(r2, g, b);
        if let Some(sw) = stroke_width {
            content.set_line_width(sw as f32);
        }
        content.stroke();
    }
}

#[allow(clippy::too_many_arguments)]
fn render_text_pdf(
    content: &mut Content,
    gs_name_of: &std::collections::HashMap<u64, String>,
    font: &EmbeddedFont,
    cid_of: &std::collections::HashMap<char, u16>,
    x: f64,
    y: f64,
    dy: Option<f64>,
    text: &str,
    font_size: f64,
    fill: Option<&str>,
    opacity: Option<f64>,
    text_anchor: Option<&str>,
    transform_rotate: Option<(f64, f64, f64)>,
    _svg_h: &f64,
    _scale: f32,
    _height_pt: f32,
) {
    if text.is_empty() {
        return;
    }
    apply_alpha(content, opacity, gs_name_of);

    let size_pt = font_size as f32; // SVG font-size 即 px；全局 transform 已缩放
    // dy em 偏移（plotters 输出 dy="0.5ex"/"-0.5ex"/"0.76em"——em 相对字号）
    let dy_pt = dy.map(|d| {
        // ex ≈ 0.5em（DejaVu x_height/upem ≈ 0.52）；em = 1.0
        let _factor = if d.is_sign_negative() || d.abs() > 1.0 {
            1.0
        } else {
            0.52
        };
        // plotters dy 值域：±0.5ex（±0.26em）与 0.76em——按绝对值区分
        let f = if d.abs() > 0.6 { 1.0 } else { 0.52 };
        d * f * font_size
    });
    let y_base = y + dy_pt.unwrap_or(0.0);

    // text-anchor 定位（start/end/middle——默认 start）
    let width_pt = font.text_width_pt(text, font_size);
    let x_pen = match text_anchor.unwrap_or("start") {
        "end" => x - width_pt,
        "middle" => x - width_pt / 2.0,
        _ => x, // start
    };

    // Tj 字符串 = 子集 CID 大端 2 字节序列（Identity-H 编码下 CID 直通子集
    // GID）。Str 对 ASCII 字节走字面量（括号/反斜杠/控制字符自动转义——可逆，
    // 解析器还原原字节）、含 >=0x80 字节走 hex——两条路径字节序列均正确。
    content.begin_text();
    content.set_font(Name(b"F1"), size_pt);
    if let Some(fc) = fill
        && let Some((r, g, b)) = parse_color(fc)
    {
        content.set_fill_rgb(r, g, b);
    } else {
        content.set_fill_rgb(0.0, 0.0, 0.0);
    }

    if let Some((angle, rcx, rcy)) = transform_rotate {
        // SVG <text transform="rotate(a cx cy)">（plotters 形态：旋转中心 =
        // 文本锚点自身）。字形局部坐标 y-up，经文本矩阵 F=[1,0,0,-1] 翻成
        // SVG y-down、再绕 (cx,cy) 旋转——合成线性部分 = R·F：
        // [cos, sin, sin, -cos]（若不含 F，全局 cm 的 y 翻转会令文本镜像）。
        // 平移取 SVG 语义：原点 = 旋转中心 + R·(pen − 中心)；中心 = 锚点时
        // 原点即 pen 不动。
        let rad = angle.to_radians();
        let (cos_a, sin_a) = (rad.cos() as f32, rad.sin() as f32);
        // 平移（SVG 语义）：原点 = 中心 + R·(pen − 中心)，R 为 SVG y-down
        // 顺时针旋转 R·(dx,dy) = (cos·dx − sin·dy, sin·dx + cos·dy)；
        // 旋转中心 = 文本锚点（plotters 形态）时原点即 pen 不动。
        let (dx, dy_p) = ((x_pen - rcx) as f32, (y_base - rcy) as f32);
        let e = (rcx as f32) + cos_a * dx - sin_a * dy_p;
        let f = (rcy as f32) + sin_a * dx + cos_a * dy_p;
        content.set_text_matrix([cos_a, sin_a, sin_a, -cos_a, e, f]);
    } else {
        // Tm = T(pen) 纯平移——y 翻转由全局 cm（[scale,0,0,-scale,0,height_pt]）
        // 统一提供：cm∘Tm 把 pen 从 SVG y-down 映到 PDF y-up（y_pdf =
        // height_pt − scale·y_pen），字形轮廓经 cm 的 -scale 自然翻转为
        // y-up（不再镜像——此前 Tm 再叠 [1,0,0,-1] 与 cm 双重翻转致文本
        // 垂直位置错乱，2026-12-30 实证：mathtext ∑/n/i=1 全部错位）。
        // 注意：Tm 在 cm 之后应用，平移量 (x_pen, y_base) 是 SVG 坐标——
        // 经 cm 换算为 PDF 坐标，无需手工 height_pt 补偿。
        content.set_text_matrix([1.0, 0.0, 0.0, 1.0, x_pen as f32, y_base as f32]);
    }

    {
        // Tj 操作数 = 子集 CID 大端 2 字节。未映射字符（源字体缺字形）
        // 落 .notdef CID 0。
        let mut cid_bytes: Vec<u8> = Vec::with_capacity(text.len() * 2);
        for c in text.chars() {
            let cid = cid_of.get(&c).copied().unwrap_or(0);
            cid_bytes.push((cid >> 8) as u8);
            cid_bytes.push((cid & 0xFF) as u8);
        }
        content.show(pdf_writer::Str(&cid_bytes));
    }
    content.end_text();
}

/// flate 压缩（zlib 格式——PDF FlateDecode 要求 zlib 头/校验和）。
///
/// TTF 二进制 ~700KB，未压缩嵌入使 PDF 达 20MB+（Arial Unicode MS 更大）；
/// zlib 压缩后通常减至 ~40%。压缩失败（理论不发生）回退原始字节保正确性。
fn flate_compress(data: &[u8]) -> Vec<u8> {
    use miniz_oxide::deflate::{CompressionLevel, compress_to_vec_zlib};
    let compressed = compress_to_vec_zlib(data, CompressionLevel::DefaultLevel as u8);
    if compressed.len() < data.len() {
        compressed
    } else {
        data.to_vec()
    }
}

// ==================== 测试 ====================

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_color_hex() {
        assert_eq!(parse_color("#FF0000"), Some((1.0, 0.0, 0.0)));
        assert_eq!(parse_color("#00FF00"), Some((0.0, 1.0, 0.0)));
        assert_eq!(parse_color("#0000FF"), Some((0.0, 0.0, 1.0)));
        assert_eq!(parse_color("#FFFFFF"), Some((1.0, 1.0, 1.0)));
        assert_eq!(parse_color("#F00"), Some((1.0, 0.0, 0.0)));
    }

    #[test]
    fn test_parse_color_name() {
        assert_eq!(parse_color("black"), Some((0.0, 0.0, 0.0)));
        assert_eq!(parse_color("white"), Some((1.0, 1.0, 1.0)));
        assert_eq!(parse_color("none"), None);
        assert_eq!(parse_color("unknown-color"), None);
    }

    #[test]
    fn test_parse_dasharray() {
        assert_eq!(parse_dasharray("5.4,4.67"), Some(vec![5.4, 4.67]));
        assert_eq!(
            parse_dasharray("13.33,3.33,2.08,3.33"),
            Some(vec![13.33, 3.33, 2.08, 3.33])
        );
        assert_eq!(parse_dasharray("odd"), None); // 奇数长度无效
    }

    #[test]
    fn test_parse_transform_rotate() {
        let line = r##"<text x="75" y="241" transform="rotate(270, 75, 241)">"##;
        let r = parse_transform_rotate(line);
        assert_eq!(r, Some((270.0, 75.0, 241.0)));
    }

    #[test]
    fn test_extract_attr_boundary() {
        // font-size 不应被 x-size 等后缀误匹配；属性前必须是空白/'<''
        let line = r##"<text font-size="10.5" x="82">"##;
        assert_eq!(extract_attr(line, "font-size"), Some("10.5"));
        assert_eq!(extract_attr(line, "x"), Some("82"));
        // "size" 不应匹配 "font-size" 的值（前缀非边界）
        assert_eq!(extract_attr(line, "size"), None);
    }

    #[test]
    fn test_parse_svg_elements() {
        let svg = r##"<svg width="100" height="100">
<rect x="10" y="20" width="30" height="40" fill="#FF0000"/>
<polyline points="50,50 60,60 70,50" stroke="#000000" stroke-width="2"/>
<circle cx="80" cy="80" r="10" fill="#00FF00"/>
</svg>"##;
        let (elements, w, h) = parse_svg_with_content(svg);
        assert_eq!(elements.len(), 3);
        assert!((w - 100.0).abs() < 1e-9);
        assert!((h - 100.0).abs() < 1e-9);
    }

    #[test]
    fn test_parse_svg_text_content() {
        let svg = "<svg width=\"100\" height=\"100\">\n\
                   <text x=\"10\" y=\"20\" font-size=\"12\">Hello</text>\n\
                   </svg>";
        let (elements, _, _) = parse_svg_with_content(svg);
        assert_eq!(elements.len(), 1);
        match &elements[0] {
            SvgElement::Text {
                text, font_size, ..
            } => {
                assert_eq!(text, "Hello");
                assert!((font_size - 12.0).abs() < 1e-9);
            }
            _ => panic!("expected Text"),
        }
    }

    #[test]
    fn test_svg_to_pdf_structure() {
        let svg = r##"<svg width="100" height="100" xmlns="http://www.w3.org/2000/svg">
  <rect width="100" height="100" fill="#0000FF"/>
</svg>"##;
        let result = svg_to_pdf_bytes(svg, 1.0, 1.0, None);
        assert!(result.is_ok());
        let pdf_bytes = result.unwrap();
        assert!(pdf_bytes.starts_with(b"%PDF"));
        // 结构完整性：trailer + EOF
        let tail = String::from_utf8_lossy(&pdf_bytes[pdf_bytes.len().saturating_sub(64)..]);
        assert!(tail.contains("trailer") || tail.contains("EOF"));
    }

    #[test]
    fn test_svg_to_pdf_with_elements() {
        let svg = r##"<svg width="640" height="480">
<rect x="92" y="57" width="471" height="368" fill="#FFFFFF" stroke="none"/>
<polyline stroke-dasharray="5.4,4.67" fill="none" stroke="#1F77B4" stroke-width="1" points="113,409 327,284 540,75"/>
<circle cx="113" cy="367" r="6" fill="#1F77B4" stroke="none"/>
</svg>"##;
        let result = svg_to_pdf_bytes(svg, 8.0, 6.0, None);
        assert!(result.is_ok());
        let pdf_bytes = result.unwrap();
        assert!(pdf_bytes.starts_with(b"%PDF"));
        // 有内容：> 1KB
        assert!(pdf_bytes.len() > 512);
    }

    #[test]
    fn test_fallback_no_font() {
        // 无字体时文本跳过，PDF 仍有效
        let svg = r##"<svg width="100" height="100">
<text x="10" y="20" font-size="12">Test</text>
</svg>"##;
        let result = svg_to_pdf_bytes(svg, 1.0, 1.0, None);
        assert!(result.is_ok());
        assert!(result.unwrap().starts_with(b"%PDF"));
    }

    #[test]
    fn test_subset_ttf_debug() {
        // 用项目自带 DejaVuSans.ttf 诊断子集化（失败点逐表打印）
        let ttf_path = concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/python/rsplotlib/fonts/ttf/DejaVuSans.ttf"
        );
        let bytes = std::fs::read(ttf_path).expect("DejaVuSans.ttf not found");
        let f = EmbeddedFont::from_ttf(bytes.clone()).expect("parse fail");
        let used: Vec<char> = "Hello世界123".chars().collect();
        match f.subset_ttf(&used) {
            Some((subset, map)) => {
                println!("subset ok: {} bytes, map len {}", subset.len(), map.len());
                assert!(subset.starts_with(&0x00010000u32.to_be_bytes()));
                assert!(!map.is_empty());
                // 子集应显著小于源（DejaVu ~756KB → 十几字用字应 <50KB）
                assert!(subset.len() < bytes.len() / 2, "subset not smaller");
            }
            None => {
                // 逐表诊断哪个 ? 提前返回
                let raw = owned_ttf_parser::RawFace::parse(&bytes, 0);
                println!("RawFace::parse: {:?}", raw.is_ok());
                if let Ok(raw) = raw {
                    for tag in [
                        &b"head"[..],
                        &b"hhea"[..],
                        &b"maxp"[..],
                        &b"hmtx"[..],
                        &b"loca"[..],
                        &b"glyf"[..],
                    ] {
                        let t =
                            raw.table(owned_ttf_parser::Tag::from_bytes(tag.try_into().unwrap()));
                        println!(
                            "table {}: {:?}",
                            std::str::from_utf8(tag).unwrap(),
                            t.is_some()
                        );
                    }
                    let head_raw = raw
                        .table(owned_ttf_parser::Tag::from_bytes(b"head"))
                        .unwrap();
                    let head_t = owned_ttf_parser::head::Table::parse(head_raw);
                    println!("head::Table::parse: {:?}", head_t.is_some());
                    let maxp_raw = raw
                        .table(owned_ttf_parser::Tag::from_bytes(b"maxp"))
                        .unwrap();
                    let maxp_t = owned_ttf_parser::maxp::Table::parse(maxp_raw);
                    println!("maxp::Table::parse: {:?}", maxp_t.is_some());
                    if let (Some(h), Some(m)) = (head_t, maxp_t) {
                        let loca_raw = raw
                            .table(owned_ttf_parser::Tag::from_bytes(b"loca"))
                            .unwrap();
                        let loca_t = owned_ttf_parser::loca::Table::parse(
                            m.number_of_glyphs,
                            h.index_to_location_format,
                            loca_raw,
                        );
                        println!("loca::Table::parse: {:?}", loca_t.is_some());
                        if let Some(lt) = loca_t {
                            let mut max_keep = 0u16;
                            for &c in &used {
                                let gid = f.gid_of(c);
                                println!("char {:?} gid {}", c, gid);
                                max_keep = max_keep.max(gid);
                                // composite 组件诊断
                                if let Some(range) = lt
                                    .glyph_range(owned_ttf_parser::GlyphId(gid))
                                    .and_then(|r| {
                                        raw.table(owned_ttf_parser::Tag::from_bytes(b"glyf"))
                                            .and_then(|g| {
                                                g.get(r.clone()).map(|s| (r.clone(), s.len()))
                                            })
                                    })
                                {
                                    println!("  glyph range {:?} len {}", range.0, range.1);
                                }
                            }
                            println!("max_keep gid {}", max_keep);
                        }
                    }
                }
                panic!("subset_ttf returned None");
            }
        }
    }
}
