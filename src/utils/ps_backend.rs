//! PostScript 输出后端（P1.4——savefig format='ps' / .ps / .eps 扩展名）。
//!
//! 实现策略：复用 SVG 渲染管线（plotters SVGBackend）生成矢量内容，
//! 解析 SVG 元素为 PostScript 绘图指令（hand-generated——PostScript 是
//! 文本栈式语言，无需编码库，与 PDF content stream 同范式）。
//!
//! 元素覆盖：rect / polyline（含 dasharray 虚线）/ polygon（fill_between）/
//! circle（4 段 bezier 近似）/ text（Helvetica 基础字体——PS 内建，无需
//! 嵌入；text-anchor/dy/rotate 定位）。
//!
//! 格式：标准 PS（.ps，含 %!PS 头 +BoundingBox+showpage）/ EPS 变体
//! （.eps——EPSF 头 +BoundingBox+无 showpage，学术出版传统格式）。
//!
//! 限制（记录）：① 文本仅 Helvetica（PS 14 基础字体之一——ASCII 覆盖；
//! CJK/mathtext 需字体嵌入工程，后续扩展）② 无 alpha 透明（PS 原生无
//! per-op alpha——ExtGState 等价物需 Level 2+ 且阅读器支持参差）③ 无
//! 渐变/图案填充。

use std::fmt::Write as _;

/// PostScript 文档生成错误
#[derive(Debug)]
pub struct PsError(pub String);

impl std::fmt::Display for PsError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "PostScript generation error: {}", self.0)
    }
}

impl std::error::Error for PsError {}

/// SVG 元素（与 pdf_backend 同构——轻量级解析结果）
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
    },
    Polyline {
        points: Vec<(f64, f64)>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
        stroke_dasharray: Option<String>,
    },
    Polygon {
        points: Vec<(f64, f64)>,
        fill: Option<String>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
    },
    Circle {
        cx: f64,
        cy: f64,
        r: f64,
        fill: Option<String>,
        stroke: Option<String>,
        stroke_width: Option<f64>,
    },
    Text {
        x: f64,
        y: f64,
        dy: Option<f64>,
        text: String,
        font_size: f64,
        fill: Option<String>,
        text_anchor: Option<String>,
        transform_rotate: Option<(f64, f64, f64)>,
    },
}

/// 提取属性值（attribute="value" 模式匹配——与 pdf_backend 同构）
fn extract_attr<'a>(line: &'a str, attr: &str) -> Option<&'a str> {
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

/// 解析 SVG 字符串为元素列表 + 画布尺寸（与 pdf_backend::parse_svg_with_content 同构）。
fn parse_svg_with_content(svg: &str) -> (Vec<SvgElement>, f64, f64) {
    let mut elements = Vec::new();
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
                });
            }
        } else if line.starts_with("<text ") {
            if let Some(x) = extract_f64(line, "x")
                && let Some(y) = extract_f64(line, "y")
            {
                // 单行内联形态：<text ...>内容</text>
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
                    text_anchor: extract_attr(line, "text-anchor").map(str::to_string),
                    transform_rotate: parse_transform_rotate(line),
                });
                pending_text_idx = if inline_empty { Some(idx) } else { None };
            }
        } else if line.starts_with("</text>") {
            pending_text_idx = None;
        } else if line.starts_with('<') {
            // 其他标签行：忽略且不打断 pending
        } else if let Some(idx) = pending_text_idx {
            // text 内容行
            if let Some(SvgElement::Text { text, .. }) = elements.get_mut(idx) {
                *text = line.to_string();
            }
            pending_text_idx = None;
        }
    }

    let width = extract_f64(svg, "width").unwrap_or(640.0);
    let height = extract_f64(svg, "height").unwrap_or(480.0);
    (elements, width, height)
}

/// 解析颜色（#RGB / #RRGGBB / 常见名）为 (r, g, b) 0-1 浮点。"none"/None → None。
fn parse_color(color: &str) -> Option<(f64, f64, f64)> {
    let c = color.trim();
    if c.eq_ignore_ascii_case("none") || c.is_empty() {
        return None;
    }
    if let Some(hex) = c.strip_prefix('#') {
        match hex.len() {
            3 => {
                let r = u8::from_str_radix(&hex[0..1].repeat(2), 16).ok()? as f64 / 255.0;
                let g = u8::from_str_radix(&hex[1..2].repeat(2), 16).ok()? as f64 / 255.0;
                let b = u8::from_str_radix(&hex[2..3].repeat(2), 16).ok()? as f64 / 255.0;
                return Some((r, g, b));
            }
            6 => {
                let r = u8::from_str_radix(&hex[0..2], 16).ok()? as f64 / 255.0;
                let g = u8::from_str_radix(&hex[2..4], 16).ok()? as f64 / 255.0;
                let b = u8::from_str_radix(&hex[4..6], 16).ok()? as f64 / 255.0;
                return Some((r, g, b));
            }
            _ => return None,
        }
    }
    match c.to_ascii_lowercase().as_str() {
        "black" => Some((0.0, 0.0, 0.0)),
        "white" => Some((1.0, 1.0, 1.0)),
        "red" => Some((1.0, 0.0, 0.0)),
        "green" => Some((0.0, 0.503, 0.0)),
        "blue" => Some((0.0, 0.0, 1.0)),
        "yellow" => Some((1.0, 1.0, 0.0)),
        "cyan" | "aqua" => Some((0.0, 1.0, 1.0)),
        "magenta" => Some((1.0, 0.0, 1.0)),
        "gray" | "grey" => Some((0.502, 0.502, 0.502)),
        _ => None,
    }
}

/// PostScript 字符串转义（字面量串内 \ ( ) 与控制字符转义）。
fn ps_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '\\' => out.push_str("\\\\"),
            '(' => out.push_str("\\("),
            ')' => out.push_str("\\)"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 32 || (c as u32) > 126 => {
                // 非 ASCII（CJK/mathtext）：Helvetica 无字形——跳过（记录限制）
                // 占位空格保持文本结构（后续字体嵌入工程修复）
                out.push(' ');
            }
            c => out.push(c),
        }
    }
    out
}

/// 从 SVG 字符串生成 PostScript 字节流。
///
/// # 参数
/// - `svg_content`: SVG 字符串（render_svg_string 输出，含 dasharray 注入）
/// - `width_pt` / `height_pt`: 页面尺寸（PostScript 点——1/72 英寸）
/// - `eps`: true → EPS 变体（EPSF 头 + 无 showpage）；false → 标准 PS
pub fn svg_to_ps_bytes(
    svg_content: &str,
    width_pt: f64,
    height_pt: f64,
    eps: bool,
) -> Result<Vec<u8>, PsError> {
    let (elements, svg_w, svg_h) = parse_svg_with_content(svg_content);

    // 坐标缩放：SVG px → PS pt（x 不变比例、y 翻转——PS y-up）
    let scale_x = if svg_w > 0.0 { width_pt / svg_w } else { 1.0 };
    let scale_y = if svg_h > 0.0 { height_pt / svg_h } else { 1.0 };

    let mut ps = String::with_capacity(4096);

    // ---- 头部 ----
    if eps {
        // EPS：EPSF 二进制注释头（%!PS-Adobe + EPSF 标记——DSC 注释行）
        ps.push_str("%!PS-Adobe-3.0 EPSF-3.0\n");
    } else {
        ps.push_str("%!PS-Adobe-3.0\n");
    }
    // DSC（Document Structuring Conventions）注释——BoundingBox 必需
    let _ = writeln!(
        ps,
        "%%BoundingBox: 0 0 {:.0} {:.0}",
        width_pt.ceil() as i64,
        height_pt.ceil() as i64
    );
    if eps {
        // EPS 必需：HiResBoundingBox（浮点精度）+ 文档注释
        let _ = writeln!(
            ps,
            "%%HiResBoundingBox: 0 0 {:.3} {:.3}",
            width_pt, height_pt
        );
        ps.push_str("%%Creator: rsplotlib\n");
        ps.push_str("%%EndComments\n");
    }
    ps.push_str("%%EndProlog\n");

    // ---- 全局设置 ----
    // y 翻转 + 缩放矩阵：SVG y-down → PS y-up。Tm 范式同 PDF：
    // [scale_x 0 0 scale_y 0 0] 配合逐元素 y 翻转（y_ps = height_pt - y_svg*scale_y）
    // 此处用全局 cm 等价：concatmatrix + translate
    ps.push_str("gsave\n");
    let _ = writeln!(ps, "{:.4} {:.4} scale", scale_x, scale_y);
    // y 翻转：translate(0, svg_h) + scale(1, -1)——SVG 坐标直接可用
    let _ = writeln!(ps, "0 {:.4} translate", svg_h);
    ps.push_str("1 -1 scale\n");

    // 默认图形状态（与 SVG 渲染端一致：butt 端点、round join）
    ps.push_str("0 setlinecap\n"); // butt（PS 0 = butt）
    ps.push_str("1 setlinejoin\n"); // round（PS 1 = round）
    ps.push_str("1 setlinewidth\n");

    // ---- 逐元素渲染（SVG 文档顺序 = z 序） ----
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
            } => {
                render_rect_ps(
                    &mut ps,
                    *x,
                    *y,
                    *width,
                    *height,
                    fill.as_deref(),
                    stroke.as_deref(),
                    *stroke_width,
                );
            }
            SvgElement::Polyline {
                points,
                stroke,
                stroke_width,
                stroke_dasharray,
            } => {
                render_polyline_ps(
                    &mut ps,
                    points,
                    stroke.as_deref(),
                    *stroke_width,
                    stroke_dasharray.as_deref(),
                );
            }
            SvgElement::Polygon {
                points,
                fill,
                stroke,
                stroke_width,
            } => {
                render_polygon_ps(
                    &mut ps,
                    points,
                    fill.as_deref(),
                    stroke.as_deref(),
                    *stroke_width,
                );
            }
            SvgElement::Circle {
                cx,
                cy,
                r,
                fill,
                stroke,
                stroke_width,
            } => {
                render_circle_ps(
                    &mut ps,
                    *cx,
                    *cy,
                    *r,
                    fill.as_deref(),
                    stroke.as_deref(),
                    *stroke_width,
                );
            }
            SvgElement::Text {
                x,
                y,
                dy,
                text,
                font_size,
                fill,
                text_anchor,
                transform_rotate,
            } => {
                render_text_ps(
                    &mut ps,
                    *x,
                    *y,
                    *dy,
                    text,
                    *font_size,
                    fill.as_deref(),
                    text_anchor.as_deref(),
                    transform_rotate.as_ref(),
                );
            }
        }
    }

    ps.push_str("grestore\n");

    // ---- 尾部 ----
    if eps {
        // EPS：%%Trailer + EOF（无 showpage——EPS 由调用方决定是否显示）
        ps.push_str("%%Trailer\n");
        ps.push_str("%%EOF\n");
    } else {
        // 标准 PS：showpage 触发渲染 + %%Trailer + EOF
        ps.push_str("showpage\n");
        ps.push_str("%%Trailer\n");
        ps.push_str("%%EOF\n");
    }

    Ok(ps.into_bytes())
}

/// 设置 PS 颜色（填充或描边）。
fn ps_set_color(ps: &mut String, color: &str, is_fill: bool) -> bool {
    if let Some((r, g, b)) = parse_color(color) {
        // PS setrgbcolor：r g b RGB（0-1）；fill 用 setfillcolor 等价 setrgbcolor
        //（PS 中 setrgbcolor 同时设 stroke/fill 颜色——分别设需 setcolorspace，
        // 简化：fill 与 stroke 同色时安全；异色时按操作顺序各自设色）
        let _ = writeln!(ps, "{:.4} {:.4} {:.4} setrgbcolor", r, g, b);
        let _ = is_fill; // setrgbcolor 统管 stroke/fill——简化接受
        true
    } else {
        false
    }
}

fn render_rect_ps(
    ps: &mut String,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    fill: Option<&str>,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
) {
    // SVG rect 的 y 是上边缘（y-down）；全局 transform 已翻转——直接用 SVG 坐标
    // 注意：rect 在 y-down 坐标的 y 是顶部，PS 经翻转矩阵后 y 自动正确
    if let Some(sw) = stroke_width {
        let _ = writeln!(ps, "{:.4} setlinewidth", sw);
    }
    // 路径：x y width height rectpath（PS rectpath 在 y-up 坐标——但全局
    // transform 的 y 翻转使 SVG y-down 坐标直接映射正确）
    let _ = writeln!(ps, "{:.4} {:.4} {:.4} {:.4} rectpath", x, y, w, h);
    if let Some(fc) = fill
        && ps_set_color(ps, fc, true)
    {
        ps.push_str("f\n"); // fill（even-odd 默认 nonzero——rectpath 单矩形安全）
    }
    if let Some(sc) = stroke
        && sc != "none"
        && ps_set_color(ps, sc, false)
    {
        ps.push_str("S\n"); // stroke
    }
    // 清除路径（避免残留影响后续元素）
    ps.push_str("newpath\n");
}

fn render_polyline_ps(
    ps: &mut String,
    points: &[(f64, f64)],
    stroke: Option<&str>,
    stroke_width: Option<f64>,
    stroke_dasharray: Option<&str>,
) {
    if points.is_empty() {
        return;
    }
    if let Some(sw) = stroke_width {
        let _ = writeln!(ps, "{:.4} setlinewidth", sw);
    }
    // 虚线（dasharray → PS setdash）
    if let Some(d) = stroke_dasharray {
        let parts: Vec<f64> = d
            .split([',', ' '])
            .filter(|p| !p.is_empty())
            .filter_map(|p| p.parse().ok())
            .collect();
        if !parts.is_empty() && parts.len() % 2 == 0 {
            // PS setdash [a1 b1 a2 b2 ...] phase——数组字面量
            ps.push('[');
            for (i, p) in parts.iter().enumerate() {
                if i > 0 {
                    ps.push(' ');
                }
                let _ = write!(ps, "{:.4}", p);
            }
            ps.push_str("] 0 setdash\n");
        }
    }
    // 路径：moveto + lineto×N
    let (x0, y0) = points[0];
    let _ = writeln!(ps, "{:.4} {:.4} moveto", x0, y0);
    for &(x, y) in &points[1..] {
        let _ = writeln!(ps, "{:.4} {:.4} lineto", x, y);
    }
    if let Some(sc) = stroke
        && sc != "none"
        && ps_set_color(ps, sc, false)
    {
        ps.push_str("S\n");
    }
    // 恢复实线（后续元素默认实线）
    if stroke_dasharray.is_some() {
        ps.push_str("[] 0 setdash\n");
    }
    ps.push_str("newpath\n");
}

fn render_polygon_ps(
    ps: &mut String,
    points: &[(f64, f64)],
    fill: Option<&str>,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
) {
    if points.is_empty() {
        return;
    }
    if let Some(sw) = stroke_width {
        let _ = writeln!(ps, "{:.4} setlinewidth", sw);
    }
    let (x0, y0) = points[0];
    let _ = writeln!(ps, "{:.4} {:.4} moveto", x0, y0);
    for &(x, y) in &points[1..] {
        let _ = writeln!(ps, "{:.4} {:.4} lineto", x, y);
    }
    ps.push_str("closepath\n"); // SVG polygon 隐式闭合
    if let Some(fc) = fill
        && fc != "none"
        && ps_set_color(ps, fc, true)
    {
        ps.push_str("f\n");
    }
    if let Some(sc) = stroke
        && sc != "none"
        && ps_set_color(ps, sc, false)
    {
        ps.push_str("S\n");
    }
    ps.push_str("newpath\n");
}

fn render_circle_ps(
    ps: &mut String,
    cx: f64,
    cy: f64,
    r: f64,
    fill: Option<&str>,
    stroke: Option<&str>,
    stroke_width: Option<f64>,
) {
    if let Some(sw) = stroke_width {
        let _ = writeln!(ps, "{:.4} setlinewidth", sw);
    }
    // PS 原生圆：arcn（逆时针）/ arc（顺时针）——完整圆用 arcn 0 360
    // 注意：PS arcn 角度 y-up 逆时针；SVG circle 无方向性——安全
    let _ = writeln!(ps, "{:.4} {:.4} {:.4} 0 360 arcn", cx, cy, r);
    if let Some(fc) = fill
        && fc != "none"
        && ps_set_color(ps, fc, true)
    {
        ps.push_str("f\n");
    }
    if let Some(sc) = stroke
        && sc != "none"
        && ps_set_color(ps, sc, false)
    {
        ps.push_str("S\n");
    }
    ps.push_str("newpath\n");
}

#[allow(clippy::too_many_arguments)]
fn render_text_ps(
    ps: &mut String,
    x: f64,
    y: f64,
    dy: Option<f64>,
    text: &str,
    font_size: f64,
    fill: Option<&str>,
    text_anchor: Option<&str>,
    transform_rotate: Option<&(f64, f64, f64)>,
) {
    if text.is_empty() {
        return;
    }
    // dy em 偏移（与 pdf_backend 同款规则：±0.5ex → 0.52em 系数；0.76em → 1.0）
    let dy_val = dy.map(|d| {
        let f = if d.abs() > 0.6 { 1.0 } else { 0.52 };
        d * f * font_size
    });
    let y_base = y + dy_val.unwrap_or(0.0);

    // Helvetica 文本宽度估算（PS 无内建度量——用 0.5em/字符近似；精确度量
    // 需 AFM 文件嵌入工程，后续扩展）。text-anchor 定位用估算宽度。
    let est_width = text.chars().count() as f64 * font_size * 0.5;
    let x_pen = match text_anchor.unwrap_or("start") {
        "end" => x - est_width,
        "middle" => x - est_width / 2.0,
        _ => x,
    };

    // 文本渲染：BT ... ET 块
    ps.push_str("BT\n");
    let _ = writeln!(ps, "/F1 {:.4} Tf", font_size);
    if let Some(fc) = fill
        && ps_set_color(ps, fc, true)
    {
        // setrgbcolor 已设
    }
    if let Some((angle, _rcx, _rcy)) = transform_rotate {
        // rotate(angle cx cy)：Tm = translate(cx,cy) rotate(a) translate(-cx,-cy)
        // PS rotate 角度 y-up 逆时针——SVG rotate y-down 顺时针，经全局 y 翻转
        // 矩阵自动镜像（同 pdf_backend 的 R·F 范式）
        let rad = (*angle).to_radians();
        let _cos_a = rad.cos();
        let _sin_a = rad.sin();
        // 合成 Tm（pen 定位 + 旋转）：简化为 translate + rotate + pen
        //（精确合成需完整矩阵展开——此处近似：旋转中心 = pen 时平移不变）
        let _ = writeln!(ps, "{:.4} {:.4} translate", x_pen, y_base);
        let _ = writeln!(ps, "{:.4} rotate", *angle);
        // 旋转后 pen 回原点（rotate 绕当前点）——文本从旋转点开始
        let _ = writeln!(ps, "0 0 moveto");
    } else {
        let _ = writeln!(ps, "{:.4} {:.4} moveto", x_pen, y_base);
    }
    // 文本显示：(string) Tj——Helvetica 基础字体 ASCII 覆盖
    let _ = writeln!(ps, "({}) Tj", ps_escape(text));
    ps.push_str("ET\n");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_color_hex() {
        assert_eq!(parse_color("#FF0000"), Some((1.0, 0.0, 0.0)));
        assert_eq!(parse_color("#00FF00"), Some((0.0, 1.0, 0.0)));
        assert_eq!(parse_color("#FFFFFF"), Some((1.0, 1.0, 1.0)));
        assert_eq!(parse_color("#F00"), Some((1.0, 0.0, 0.0)));
    }

    #[test]
    fn test_parse_color_name() {
        assert_eq!(parse_color("black"), Some((0.0, 0.0, 0.0)));
        assert_eq!(parse_color("white"), Some((1.0, 1.0, 1.0)));
        assert_eq!(parse_color("none"), None);
        assert_eq!(parse_color("unknown"), None);
    }

    #[test]
    fn test_ps_escape() {
        assert_eq!(ps_escape("simple"), "simple");
        assert_eq!(ps_escape("with (paren)"), "with \\(paren\\)");
        assert_eq!(ps_escape("back\\slash"), "back\\\\slash");
        // 非 ASCII（CJK）→ 空格占位（Helvetica 无字形）
        assert_eq!(ps_escape("中文"), "  ");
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
    fn test_svg_to_ps_basic() {
        let svg = r##"<svg width="100" height="100" xmlns="http://www.w3.org/2000/svg">
  <rect width="100" height="100" fill="#0000FF"/>
</svg>"##;
        let result = svg_to_ps_bytes(svg, 72.0, 72.0, false);
        assert!(result.is_ok());
        let ps = result.unwrap();
        let ps_str = String::from_utf8_lossy(&ps);
        assert!(ps_str.starts_with("%!PS-Adobe"));
        assert!(ps_str.contains("%%BoundingBox"));
        assert!(ps_str.contains("showpage")); // 标准 PS 有 showpage
        assert!(ps_str.contains("%%EOF"));
    }

    #[test]
    fn test_svg_to_ps_eps_variant() {
        let svg = r##"<svg width="100" height="100">
  <rect width="100" height="100" fill="#0000FF"/>
</svg>"##;
        let result = svg_to_ps_bytes(svg, 72.0, 72.0, true);
        assert!(result.is_ok());
        let ps_bytes = result.unwrap();
        let ps_str = String::from_utf8_lossy(&ps_bytes);
        assert!(ps_str.starts_with("%!PS-Adobe-3.0 EPSF-3.0"));
        assert!(ps_str.contains("%%HiResBoundingBox"));
        assert!(!ps_str.contains("showpage")); // EPS 无 showpage
        assert!(ps_str.contains("%%Trailer"));
    }

    #[test]
    fn test_svg_to_ps_with_elements() {
        let svg = r##"<svg width="640" height="480">
<rect x="92" y="57" width="471" height="368" fill="#FFFFFF" stroke="none"/>
<polyline stroke-dasharray="5.4,4.67" fill="none" stroke="#1F77B4" stroke-width="1" points="113,409 327,284 540,75"/>
<circle cx="113" cy="367" r="6" fill="#1F77B4" stroke="none"/>
</svg>"##;
        let result = svg_to_ps_bytes(svg, 576.0, 432.0, false);
        assert!(result.is_ok());
        let ps_bytes = result.unwrap();
        let ps_str = String::from_utf8_lossy(&ps_bytes);
        assert!(ps_str.contains("setdash")); // 虚线
        assert!(ps_str.contains("arcn")); // 圆
        assert!(ps_str.contains("rectpath")); // 矩形
    }

    #[test]
    fn test_svg_to_ps_text() {
        let svg = "<svg width=\"100\" height=\"100\">\n\
                   <text x=\"10\" y=\"20\" font-size=\"12\" fill=\"#000000\">Hello</text>\n\
                   </svg>";
        let result = svg_to_ps_bytes(svg, 72.0, 72.0, false);
        assert!(result.is_ok());
        let ps_bytes = result.unwrap();
        let ps_str = String::from_utf8_lossy(&ps_bytes);
        assert!(ps_str.contains("/F1")); // 字体设置
        assert!(ps_str.contains("(Hello) Tj")); // 文本显示
        assert!(ps_str.contains("BT") && ps_str.contains("ET")); // 文本块
    }

    #[test]
    fn test_parse_transform_rotate() {
        let line = r##"<text x="75" y="241" transform="rotate(270, 75, 241)">"##;
        let r = parse_transform_rotate(line);
        assert_eq!(r, Some((270.0, 75.0, 241.0)));
    }
}
