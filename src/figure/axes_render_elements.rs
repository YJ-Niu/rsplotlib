//! 数据元素渲染模块
//!
//! 处理所有 PlotElement 的绘制逻辑：线、散点、柱状图、填充、误差棒、饼图等。
//!
//! 主要 API：
//! - `render_elements()`: 遍历并渲染所有元素
//! - `draw_single_line()`: 绘制单条线段（用于 axhline/axvline/stem 等）

use plotters::coord::types::RangedCoordf64;
use plotters::prelude::*;
use plotters::style::ShapeStyle;
use plotters::style::text_anchor::{HPos, Pos, VPos};
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

use std::cell::RefCell;

use crate::core::colors::{RgbColor, default_color, median, parse_color, to_plotters_color};
use crate::core::elements::{ArrowSpec, PlotElement};
use crate::core::marker::draw_marker;
use crate::figure::axes::{DEFAULT_FONT_SCALE, scale_font};
use crate::utils::font_stack;
use crate::utils::mathtext::{self, HAlign, VAlign};

thread_local! {
    /// SVG 后端虚线注入表。位图后端无原生 dash，需把折线切成一段段独立描边；
    /// 但 SVG/光栅化路径下这样做会让每段 dash 的亚像素相位、跨顶点点数各异，
    /// 光栅化后形状"随机不一致"。改为：SVG 分支把虚线画成**整条连续 polyline**，
    /// 再由 `render_svg_string` 给它注入原生 `stroke-dasharray`——连续描边使各段
    /// dash 相位连续、端点统一，像素形状规律一致（与 matplotlib SVG 输出一致）。
    ///
    /// 每条记录为 (stroke 颜色 hex, 首点像素坐标 x, y, dasharray 字符串)，用于在
    /// plotters 生成的 `<polyline .../>` 中精确定位对应虚线并注入属性。
    static SVG_DASH_INJECTS: RefCell<Vec<(String, i32, i32, String)>> = const { RefCell::new(Vec::new()) };
}

/// 清空 SVG 虚线注入表（每次 SVG 渲染前调用，避免跨次渲染残留）。
pub fn clear_svg_dash_injects() {
    SVG_DASH_INJECTS.with(|c| c.borrow_mut().clear());
}

/// 解析 scatter 的 edgecolors / linewidths 到 (描边色, 描边宽度像素)。
///
/// - `edgecolor` 为 None / "" / "face" / "none"：返回 `(face, 0.0)`，即不额外描边——沿用填充色，
///   `draw_marker` 中 face==edge 时不画轮廓（'x' / '+' 纯描线 marker 则用历史 2px）。
/// - 其他颜色：解析该颜色为描边色，宽度 = `(linewidth 或 1.5 points) * marker_scale`
///   （matplotlib linewidths 单位为 points，此处换算为像素）。
fn resolve_marker_edge(
    edgecolor: &Option<String>,
    linewidth: Option<f64>,
    face: RGBColor,
    marker_scale: f64,
    color_idx: usize,
) -> (RGBColor, f64) {
    match edgecolor.as_deref() {
        None => (face, 0.0),
        Some(s) => {
            let key = s.trim().to_ascii_lowercase();
            if key.is_empty() || key == "face" || key == "none" {
                (face, 0.0)
            } else {
                let e = parse_color(s, color_idx)
                    .map(to_plotters_color)
                    .unwrap_or(face);
                let lw_pt = linewidth.unwrap_or(1.5);
                (e, (lw_pt * marker_scale).max(1.0))
            }
        }
    }
}

/// 取出并清空 SVG 虚线注入表（SVG 渲染完成后调用）。
pub fn take_svg_dash_injects() -> Vec<(String, i32, i32, String)> {
    SVG_DASH_INJECTS.with(|c| std::mem::take(&mut *c.borrow_mut()))
}

fn push_svg_dash_inject(color_hex: String, x0: i32, y0: i32, dasharray: String) {
    SVG_DASH_INJECTS.with(|c| c.borrow_mut().push((color_hex, x0, y0, dasharray)));
}

thread_local! {
    /// 第十九批：SVG Line alpha 注入表——镜像 SVG_DASH_INJECTS——每条记录
    /// (stroke 颜色 hex, 首点像素坐标 x, y, alpha)，用于在 plotters 生成的
    /// `<polyline .../>` 中精确定位对应折线并注入 stroke-opacity 属性
    /// （P0-10 gap 修复——render_polyline SVG 分支记录）。
    static SVG_ALPHA_INJECTS: RefCell<Vec<(String, i32, i32, f64)>> = const { RefCell::new(Vec::new()) };
}

/// 清空 SVG Line alpha 注入表（第十九批——每次 SVG 渲染前调用——镜像
/// clear_svg_dash_injects）。
pub fn clear_svg_alpha_injects() {
    SVG_ALPHA_INJECTS.with(|c| c.borrow_mut().clear());
}

/// 取出并清空 SVG Line alpha 注入表（第十九批——SVG 渲染完成后调用——
/// 镜像 take_svg_dash_injects）。
pub fn take_svg_alpha_injects() -> Vec<(String, i32, i32, f64)> {
    SVG_ALPHA_INJECTS.with(|c| std::mem::take(&mut *c.borrow_mut()))
}

fn push_svg_alpha_inject(color_hex: String, x0: i32, y0: i32, alpha: f64) {
    SVG_ALPHA_INJECTS.with(|c| c.borrow_mut().push((color_hex, x0, y0, alpha)));
}

/// 无限长直线（方向 P1→P2）裁剪到图表矩形 [rx0,rx1]×[ry0,ry1]
/// （Liang-Barsky 参数裁剪，t ∈ (-∞,+∞)；mpl axline "infinitely long
/// straight line" 渲染原语）。返回裁剪后的两端点；平行边界且完全在外、
/// 或退化点（无方向）→ None（不绘制）。
fn clip_infinite_line_to_rect(
    p1: (f64, f64),
    p2: (f64, f64),
    rect: (f64, f64, f64, f64),
) -> Option<((f64, f64), (f64, f64))> {
    let (x1, y1) = p1;
    let (dx, dy) = (p2.0 - x1, p2.1 - y1);
    if dx == 0.0 && dy == 0.0 {
        return None; // 退化点：无方向，不绘制
    }
    let (rx0, rx1, ry0, ry1) = rect;
    let mut t0 = f64::NEG_INFINITY;
    let mut t1 = f64::INFINITY;
    // 四条边界约束 p*t <= q：x>=rx0 / x<=rx1 / y>=ry0 / y<=ry1
    let constraints = [
        (-dx, x1 - rx0),
        (dx, rx1 - x1),
        (-dy, y1 - ry0),
        (dy, ry1 - y1),
    ];
    for (p, q) in constraints {
        if p == 0.0 {
            if q < 0.0 {
                return None; // 平行于边界且完全在外 → 与矩形无交
            }
        } else {
            let t = q / p;
            if p < 0.0 {
                if t > t0 {
                    t0 = t;
                }
            } else if t < t1 {
                t1 = t;
            }
            if t0 > t1 {
                return None;
            }
        }
    }
    Some(((x1 + t0 * dx, y1 + t0 * dy), (x1 + t1 * dx, y1 + t1 * dy)))
}

/// 绘制单条线段（用于 axhline/axvline/stem 等）
pub fn draw_single_line<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    color: RgbColor,
    lw: f64,
    font_scale: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let rgb = to_plotters_color(color);
    // lw 是 points，转换为像素：lw * font_scale
    // plotters stroke_width(n) 实际渲染为 2n-1 像素，使用 stroke = max(1, width_px - 1) 接近 mpl
    let lw_px = (lw * font_scale).max(1.0).round() as u32;
    let stroke_w = (lw_px as i32 - 1).max(1) as u32;
    let style = rgb.stroke_width(stroke_w);
    chart
        .draw_series(std::iter::once(PathElement::new(
            vec![(x1, y1), (x2, y2)],
            style,
        )))
        .map_err(|e| PyRuntimeError::new_err(format!("Line: {}", e)))?;
    Ok(())
}

/// draw_single_line 的透明度变体（2026-12-18——axhline/axvline alpha= 接线：
/// mpl **kwargs→Line2D alpha 子集）。alpha>=1.0 委托原路径（零变化）；否则
/// `mix(alpha).stroke_width`——plotters BitMapBackend/RgbBufferBackend 原生
/// 混合（marker.rs 描边同款模式）。独立函数而非扩参：既有 ~15 调用方零改动。
/// SVG 分支 MixedColor 行为与 marker 一致（plotters SVGBackend 处理——记录）。
pub fn draw_single_line_alpha<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    color: RgbColor,
    lw: f64,
    font_scale: f64,
    alpha: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if alpha >= 1.0 {
        return draw_single_line(chart, x1, y1, x2, y2, color, lw, font_scale);
    }
    let rgb = to_plotters_color(color);
    // 线宽换算同 draw_single_line（points → stroke 像素）
    let lw_px = (lw * font_scale).max(1.0).round() as u32;
    let stroke_w = (lw_px as i32 - 1).max(1) as u32;
    let style = rgb.mix(alpha).stroke_width(stroke_w);
    chart
        .draw_series(std::iter::once(PathElement::new(
            vec![(x1, y1), (x2, y2)],
            style,
        )))
        .map_err(|e| PyRuntimeError::new_err(format!("Line (alpha): {}", e)))?;
    Ok(())
}

/// 绘制单个箭头头部（花式箭头端点）。
///
/// `tip`/`dir`/`perp` 为像素坐标：`tip` 为尖端，`dir` 为指向尖端的单位向量，
/// `perp` 为其垂直单位向量。`fill=true` 画实心三角（"-|>" 类），否则画空心 V
/// （"->" 类，两条描边线段）。顶点经 `to_data` 转回数据坐标后绘制。
#[allow(clippy::too_many_arguments)]
fn draw_arrow_head<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    tip: (f64, f64),
    dir: (f64, f64),
    perp: (f64, f64),
    head_len: f64,
    head_half: f64,
    fill: bool,
    fill_rgb: RgbColor,
    alpha: f64,
    stroke_rgb: RgbColor,
    linewidth: f64,
    font_scale: f64,
    to_data: &dyn Fn(f64, f64) -> (f64, f64),
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let base = (tip.0 - dir.0 * head_len, tip.1 - dir.1 * head_len);
    let l = (base.0 + perp.0 * head_half, base.1 + perp.1 * head_half);
    let r = (base.0 - perp.0 * head_half, base.1 - perp.1 * head_half);
    if fill {
        let tri: Vec<(f64, f64)> = [tip, l, r].iter().map(|&(x, y)| to_data(x, y)).collect();
        let style = to_plotters_color(fill_rgb).mix(alpha).filled();
        chart
            .draw_series(std::iter::once(Polygon::new(tri, style)))
            .map_err(|e| PyRuntimeError::new_err(format!("annotate head: {}", e)))?;
    } else {
        let (tdx, tdy) = to_data(tip.0, tip.1);
        let (ldx, ldy) = to_data(l.0, l.1);
        let (rdx, rdy) = to_data(r.0, r.1);
        draw_single_line(chart, tdx, tdy, ldx, ldy, stroke_rgb, linewidth, font_scale)?;
        draw_single_line(chart, tdx, tdy, rdx, rdy, stroke_rgb, linewidth, font_scale)?;
    }
    Ok(())
}

/// 绘制 annotate 的箭头（matplotlib 风格），箭头从文本框边缘指向被标注点 `xy`。
///
/// 在像素空间计算方向、文本框边缘起点与两端收缩，再转回数据坐标绘制：
/// - 「简单」箭头（`style` 为空 / "simple" / "fancy" / "wedge"）：实心多边形箭头，
///   杆宽 `width`、头底宽 `head_width`、头长 `head_length`（均为 points）；
/// - 「花式」箭头：直杆 + 端点头，`"-"` 仅直线，`"->"/"<-"/"<->"` 空心 V，
///   `"-|>"/"<|-"/"<|-|>"` 实心三角。头部尺寸取 `mutation_scale`。
///
/// `text_x/text_y`、`target_x/target_y` 为（经 log 变换后的）数据坐标。
#[allow(clippy::too_many_arguments)]
fn draw_annotation_arrow<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    spec: &ArrowSpec,
    text: &str,
    text_size_px: f64,
    text_x: f64,
    text_y: f64,
    target_x: f64,
    target_y: f64,
    font_scale: f64,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    text_color: RgbColor,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let (pw, ph) = {
        let d = chart.plotting_area().dim_in_pixel();
        (d.0 as f64, d.1 as f64)
    };
    if pw < 1.0 || ph < 1.0 {
        return Ok(());
    }
    let x_per_pix = (x_max - x_min) / pw;
    let y_per_pix = (y_max - y_min) / ph;
    if x_per_pix == 0.0 || y_per_pix == 0.0 {
        return Ok(());
    }
    // 数据 <-> 绘图区局部像素（y 轴翻转：y_max 对应 py=0）。
    let to_px =
        |x: f64, y: f64| -> (f64, f64) { ((x - x_min) / x_per_pix, (y_max - y) / y_per_pix) };
    let to_data =
        |px: f64, py: f64| -> (f64, f64) { (x_min + px * x_per_pix, y_max - py * y_per_pix) };

    let (tpx, tpy) = to_px(text_x, text_y);
    let (qpx, qpy) = to_px(target_x, target_y);
    let dx = qpx - tpx;
    let dy = qpy - tpy;
    let dist = (dx * dx + dy * dy).sqrt();
    if dist < 1e-6 {
        return Ok(());
    }
    let (ux, uy) = (dx / dist, dy / dist);
    let (perp_x, perp_y) = (-uy, ux);

    // 文本框半宽高（像素）；文本居中放置于 (tpx, tpy)，箭尾从框边缘出发。
    let (tw, th) = mathtext::measure_plain(text, None, text_size_px);
    let hw = tw / 2.0 + 2.0;
    let hh = th / 2.0 + 2.0;
    let mut t_edge = f64::INFINITY;
    if ux.abs() > 1e-9 {
        t_edge = t_edge.min(hw / ux.abs());
    }
    if uy.abs() > 1e-9 {
        t_edge = t_edge.min(hh / uy.abs());
    }
    if !t_edge.is_finite() {
        t_edge = 0.0;
    }
    let mut ax = tpx + ux * t_edge;
    let mut ay = tpy + uy * t_edge;
    let mut bx = qpx;
    let mut by = qpy;

    // 「简单」箭头的 shrink：从两端各按总长比例收缩。
    if spec.shrink_frac > 0.0 {
        let s = spec.shrink_frac * dist;
        ax += ux * s;
        ay += uy * s;
        bx -= ux * s;
        by -= uy * s;
    }
    // 端点收缩（points -> px）。
    ax += ux * spec.shrink_a * font_scale;
    ay += uy * spec.shrink_a * font_scale;
    bx -= ux * spec.shrink_b * font_scale;
    by -= uy * spec.shrink_b * font_scale;

    let rem = ((bx - ax).powi(2) + (by - ay).powi(2)).sqrt();
    if rem < 1e-6 {
        return Ok(());
    }

    // 第十四批：arc3 曲线采样（mpl Arc3@patches.py:3010——二次 Bézier；
    // 控制点 C = 中点 + rad×剩余长×垂直——mpl 公式 + 像素 y 翻转补偿推导
    // （perp = (-uy,ux) 既有约定——与 mpl 视觉曲线方向一致）。rad None/|rad|
    // ≤1e-9 → None（现有直线路径字节一致）。N=24 采样端点精确。
    let curve_samples: Option<Vec<(f64, f64)>> = spec.arc_rad.filter(|r| r.abs() > 1e-9).map(|r| {
        let mid_x = (ax + bx) / 2.0;
        let mid_y = (ay + by) / 2.0;
        let c_x = mid_x + r * rem * perp_x;
        let c_y = mid_y + r * rem * perp_y;
        let n = 24usize;
        (0..n)
            .map(|i| {
                let t = i as f64 / (n - 1) as f64;
                let u = 1.0 - t;
                (
                    u * u * ax + 2.0 * u * t * c_x + t * t * bx,
                    u * u * ay + 2.0 * u * t * c_y + t * t * by,
                )
            })
            .collect()
    });

    let stroke_rgb = parse_color(&spec.color, 0).unwrap_or(text_color);
    let fill_rgb = match &spec.face_color {
        Some(fc) => parse_color(fc, 0).unwrap_or(stroke_rgb),
        None => stroke_rgb,
    };

    let style = spec.style.as_str();
    let is_simple = style.is_empty() || matches!(style, "simple" | "fancy" | "wedge");

    if is_simple {
        // 实心多边形箭头：矩形杆 + 三角头，尖端在 B。
        // 第十四批：arc3 曲线 = 曲线偏移带多边形 + 切线头三角（双多边形
        // 叠加——同填充色接缝不可见）；rad None/0 = 现有直线多边形
        // （字节一致守卫）。
        let w = (spec.width * font_scale).max(1.0);
        let hwid = (spec.head_width * font_scale).max(w);
        // clamp 上限保底 >= 下限（短箭头 rem < 1.02/font_scale 时
        // rem*0.98 < 1.0——此前 .max(1.0).min(rem*0.98) 收 min>max 触发
        // half-crate "min > max, or either was NaN" panic abort 整进程；
        // rule-1/axes-adjustment annotate 短箭头实证）。max(下限) 置于
        // 末位保证结果恒 >= 下限（短箭头头部退化至最小可见尺寸）。
        let hlen = (spec.head_length * font_scale)
            .min((rem * 0.98).max(1.0))
            .max(1.0);
        let (hw2, hh2) = (w / 2.0, hwid / 2.0);
        let fill_style = to_plotters_color(fill_rgb).mix(spec.alpha).filled();
        if let Some(samples) = &curve_samples {
            let n = samples.len();
            // 曲线带：逐采样数值切线 → 垂直偏移 ±w/2（上行正 + 下行反
            // 闭合带）。
            let mut upper: Vec<(f64, f64)> = Vec::with_capacity(n);
            let mut lower: Vec<(f64, f64)> = Vec::with_capacity(n);
            for i in 0..n {
                let (t_dx, t_dy) = if i == 0 {
                    (samples[1].0 - samples[0].0, samples[1].1 - samples[0].1)
                } else if i == n - 1 {
                    (
                        samples[n - 1].0 - samples[n - 2].0,
                        samples[n - 1].1 - samples[n - 2].1,
                    )
                } else {
                    (
                        samples[i + 1].0 - samples[i - 1].0,
                        samples[i + 1].1 - samples[i - 1].1,
                    )
                };
                let tl = (t_dx * t_dx + t_dy * t_dy).sqrt().max(1e-9);
                let (nx, ny) = (-t_dy / tl, t_dx / tl);
                upper.push((samples[i].0 + nx * hw2, samples[i].1 + ny * hw2));
                lower.push((samples[i].0 - nx * hw2, samples[i].1 - ny * hw2));
            }
            let mut band: Vec<(f64, f64)> = upper;
            band.extend(lower.into_iter().rev());
            let band_data: Vec<(f64, f64)> = band.iter().map(|&(x, y)| to_data(x, y)).collect();
            chart
                .draw_series(std::iter::once(Polygon::new(band_data, fill_style)))
                .map_err(|e| {
                    PyRuntimeError::new_err(format!("annotate arrow curve band: {}", e))
                })?;
            // 切线头三角：neck = B - tangent_B×hlen（尖端 B——与直线款同款）。
            let (ex, ey) = (
                samples[n - 1].0 - samples[n - 2].0,
                samples[n - 1].1 - samples[n - 2].1,
            );
            let el = (ex * ex + ey * ey).sqrt().max(1e-9);
            let (tbx, tby) = (ex / el, ey / el);
            let (pbx, pby) = (-tby, tbx);
            let neck_c = (bx - tbx * hlen, by - tby * hlen);
            let head_px = [
                (neck_c.0 + pbx * hh2, neck_c.1 + pby * hh2),
                (bx, by),
                (neck_c.0 - pbx * hh2, neck_c.1 - pby * hh2),
            ];
            let head_data: Vec<(f64, f64)> = head_px.iter().map(|&(x, y)| to_data(x, y)).collect();
            chart
                .draw_series(std::iter::once(Polygon::new(head_data, fill_style)))
                .map_err(|e| {
                    PyRuntimeError::new_err(format!("annotate arrow curve head: {}", e))
                })?;
            return Ok(());
        }
        let neck = (bx - ux * hlen, by - uy * hlen); // 杆与头的分界
        let poly_px = [
            (ax + perp_x * hw2, ay + perp_y * hw2),
            (neck.0 + perp_x * hw2, neck.1 + perp_y * hw2),
            (neck.0 + perp_x * hh2, neck.1 + perp_y * hh2),
            (bx, by),
            (neck.0 - perp_x * hh2, neck.1 - perp_y * hh2),
            (neck.0 - perp_x * hw2, neck.1 - perp_y * hw2),
            (ax - perp_x * hw2, ay - perp_y * hw2),
        ];
        let poly: Vec<(f64, f64)> = poly_px.iter().map(|&(x, y)| to_data(x, y)).collect();
        chart
            .draw_series(std::iter::once(Polygon::new(poly, fill_style)))
            .map_err(|e| PyRuntimeError::new_err(format!("annotate arrow: {}", e)))?;
        return Ok(());
    }

    // 「花式」箭头：杆（直线/arc3 曲线采样）+ 端点头（切线）。
    // clamp 上限保底 >= 下限（短箭头 rem < 6.67/font_scale 时 rem*0.6 < 4.0
    // ——此前 .clamp(4.0, rem*0.6) 收 min>max 触发 half-crate "min > max,
    // or either was NaN" panic abort 整进程；rule-1/axes-adjustment annotate
    // 短箭头实证 min=4.0）。上限先 max(4.0) 保底再 clamp 保证 min<=max。
    let head_len = (spec.mutation_scale * font_scale * 0.5).clamp(4.0, (rem * 0.6).max(4.0));
    let head_half = head_len * 0.5;
    let start_open = style == "<-" || style == "<->";
    let end_open = style == "->" || style == "<->";
    let start_fill = style == "<|-" || style == "<|-|>";
    let end_fill = style == "-|>" || style == "<|-|>";

    if let Some(samples) = &curve_samples {
        // 第十四批：曲线杆——Bézier 采样折线（PathElement 与
        // draw_single_line 同原语——stroke 宽公式一致——数据坐标换算）。
        let pts: Vec<(f64, f64)> = samples.iter().map(|&(px, py)| to_data(px, py)).collect();
        let lw_px = (spec.linewidth * font_scale).max(1.0).round() as u32;
        let stroke_w = (lw_px as i32 - 1).max(1) as u32;
        let shaft_style = to_plotters_color(stroke_rgb).stroke_width(stroke_w);
        chart
            .draw_series(std::iter::once(PathElement::new(pts, shaft_style)))
            .map_err(|e| PyRuntimeError::new_err(format!("annotate arrow curve shaft: {}", e)))?;
    } else {
        let (adx, ady) = to_data(ax, ay);
        let (bdx, bdy) = to_data(bx, by);
        draw_single_line(
            chart,
            adx,
            ady,
            bdx,
            bdy,
            stroke_rgb,
            spec.linewidth,
            font_scale,
        )?;
    }

    // 第十四批：头部方向——曲线端点切线（数值差分）；直线退化为既有
    // (ux,uy)/(-ux,-uy)/(-uy,ux) 同款公式（字节一致守卫——perp 符号对
    // 对称三角头无影响）。
    let tangent_end: (f64, f64) = match &curve_samples {
        Some(s) if s.len() >= 2 => {
            let (dx, dy) = (
                s[s.len() - 1].0 - s[s.len() - 2].0,
                s[s.len() - 1].1 - s[s.len() - 2].1,
            );
            let len = (dx * dx + dy * dy).sqrt().max(1e-9);
            (dx / len, dy / len)
        }
        _ => (ux, uy),
    };
    let tangent_start: (f64, f64) = match &curve_samples {
        Some(s) if s.len() >= 2 => {
            let (dx, dy) = (s[1].0 - s[0].0, s[1].1 - s[0].1);
            let len = (dx * dx + dy * dy).sqrt().max(1e-9);
            (dx / len, dy / len)
        }
        _ => (ux, uy),
    };
    let dir = tangent_end;
    let rdir = (-tangent_start.0, -tangent_start.1);
    let perp = (-dir.1, dir.0);
    if end_open {
        draw_arrow_head(
            chart,
            (bx, by),
            dir,
            perp,
            head_len,
            head_half,
            false,
            fill_rgb,
            spec.alpha,
            stroke_rgb,
            spec.linewidth,
            font_scale,
            &to_data,
        )?;
    }
    if end_fill {
        draw_arrow_head(
            chart,
            (bx, by),
            dir,
            perp,
            head_len,
            head_half,
            true,
            fill_rgb,
            spec.alpha,
            stroke_rgb,
            spec.linewidth,
            font_scale,
            &to_data,
        )?;
    }
    if start_open {
        draw_arrow_head(
            chart,
            (ax, ay),
            rdir,
            perp,
            head_len,
            head_half,
            false,
            fill_rgb,
            spec.alpha,
            stroke_rgb,
            spec.linewidth,
            font_scale,
            &to_data,
        )?;
    }
    if start_fill {
        draw_arrow_head(
            chart,
            (ax, ay),
            rdir,
            perp,
            head_len,
            head_half,
            true,
            fill_rgb,
            spec.alpha,
            stroke_rgb,
            spec.linewidth,
            font_scale,
            &to_data,
        )?;
    }
    Ok(())
}

/// 绘制等宽折线（实线）。
///
/// 逐段绘制四边形 + 顶点处圆填充，保证任意斜率下线宽一致。
/// 每个线段在数据坐标中构造精确法线方向的四边形，顶点处用圆形成 round join，
/// 避免 plotters 原生粗线对法线偏移取整导致的粗细不均问题。
#[allow(dead_code)]
fn draw_thick_polyline<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    points: &[(f64, f64)],
    rgb: &plotters::style::RGBColor,
    width_px: f64,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if points.len() < 2 {
        return Ok(());
    }
    let (pw, ph) = {
        let dim = chart.plotting_area().dim_in_pixel();
        (dim.0 as f64, dim.1 as f64)
    };
    let x_per_pix = if pw > 0.0 { (x_max - x_min) / pw } else { 1.0 };
    let y_per_pix = if ph > 0.0 { (y_max - y_min) / ph } else { 1.0 };
    let half = width_px / 2.0;
    let style: ShapeStyle = rgb.filled();

    let n = points.len();

    // 计算每个线段的单位方向（屏幕空间）和法线
    let mut seg_dirs: Vec<(f64, f64)> = Vec::with_capacity(n - 1);
    for i in 0..n - 1 {
        let dx_data = points[i + 1].0 - points[i].0;
        let dy_data = points[i + 1].1 - points[i].1;
        let dx_px = if x_per_pix != 0.0 {
            dx_data / x_per_pix
        } else {
            0.0
        };
        let dy_px = if y_per_pix != 0.0 {
            dy_data / y_per_pix
        } else {
            0.0
        };
        let len = (dx_px * dx_px + dy_px * dy_px).sqrt();
        if len < 1e-9 {
            seg_dirs.push((1.0, 0.0));
        } else {
            seg_dirs.push((dx_px / len, dy_px / len));
        }
    }

    // 计算每个线段的四个顶点（四边形），在数据坐标中构造
    // 法线方向：(-ty, tx)，即左侧法线
    let mut quads: Vec<Vec<(f64, f64)>> = Vec::with_capacity(n - 1);
    for i in 0..n - 1 {
        let (tx, ty) = seg_dirs[i];
        let nx = -ty;
        let ny = tx;
        let (x0, y0) = points[i];
        let (x1, y1) = points[i + 1];

        let dx_n = nx * half * x_per_pix;
        let dy_n = ny * half * y_per_pix;

        quads.push(vec![
            (x0 + dx_n, y0 + dy_n),
            (x1 + dx_n, y1 + dy_n),
            (x1 - dx_n, y1 - dy_n),
            (x0 - dx_n, y0 - dy_n),
        ]);
    }

    // 绘制所有线段四边形
    chart
        .draw_series(quads.iter().map(|v| Polygon::new(v.clone(), style)))
        .map_err(|e| PyRuntimeError::new_err(format!("Thick polyline segs: {}", e)))?;

    // 在每个顶点处绘制填充圆，形成 round join 并填补相邻四边形之间的缝隙。
    // plotters 的 Circle 半径以「像素」为单位（与 marker 一致），因此直接用 half，
    // 半径正好等于线的半宽，圆不会超出 ribbon 宽度，保证线宽处处一致。
    chart
        .draw_series(
            points
                .iter()
                .map(|&(x, y)| Circle::new((x, y), half, style)),
        )
        .map_err(|e| PyRuntimeError::new_err(format!("Thick polyline joins: {}", e)))?;

    Ok(())
}

thread_local! {
    /// 复用的 AA "到折线笔画最小距离" 缓冲 + 本次写入过的像素下标列表。
    ///
    /// dist 缓冲长度覆盖整块绘图区、且始终保持全 +∞（哨兵，表示"未被触及"）；
    /// 每条折线只写入被覆盖的像素，并把这些像素下标记录到 touched，绘制后逐一
    /// 复位为 +∞。这样避免了「每个折线元素都重新分配并清零整块绘图区」的巨大
    /// 开销——单张主图有数百条折线时，这正是渲染的主要瓶颈。
    static AA_SCRATCH: std::cell::RefCell<(Vec<f32>, Vec<usize>, Vec<(f64, f64)>)> =
        const { std::cell::RefCell::new((Vec::new(), Vec::new(), Vec::new())) };
}

/// 抗锯齿等宽折线渲染（仅位图后端）。
///
/// 对折线包围盒内的每个像素，计算像素中心到线段的距离，用覆盖率（coverage）
/// 做 alpha 混合。这样任意斜率下线宽都严格一致、边缘平滑，从根本上消除
/// 无抗锯齿多边形填充导致的"阶梯状粗细不均"。相邻线段用 clamped 距离自然
/// 形成圆角连接（round join）；两端按 capstyle 处理 butt/round/projecting。
#[allow(clippy::too_many_arguments)]
fn draw_thick_polyline_aa<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    points: &[(f64, f64)],
    rgb: &plotters::style::RGBColor,
    width_px: f64,
    capstyle: &str,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    alpha: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if points.len() < 2 {
        return Ok(());
    }
    let (pw, ph) = {
        let dim = chart.plotting_area().dim_in_pixel();
        (dim.0 as f64, dim.1 as f64)
    };
    if pw < 1.0 || ph < 1.0 {
        return Ok(());
    }
    let x_per_pix = (x_max - x_min) / pw;
    let y_per_pix = (y_max - y_min) / ph;
    if x_per_pix == 0.0 || y_per_pix == 0.0 {
        return Ok(());
    }
    // 数据坐标 -> 绘图区局部连续像素坐标（y 轴翻转：y_max 对应 v=0）
    let to_px =
        |p: (f64, f64)| -> (f64, f64) { ((p.0 - x_min) / x_per_pix, (y_max - p.1) / y_per_pix) };

    let half = width_px / 2.0;
    // 覆盖率 = 到折线笔画的距离经过 1px 线性斜坡：cov = clamp(half + 0.5 - dist, 0, 1)。
    // 对直线段而言，这与"每像素 8×8 子采样求面积占比"在数学上等价（面积覆盖对直边
    // 就是该线性斜坡），但每像素只需一次距离计算，省去 64× 子采样开销。
    // 为消除折线顶点处"一侧 50% + 另一侧 50% 被错误合成为 50%"的掐细拐折，
    // 逐段写入的是「像素中心到该段的距离」，并对所有段取 **最小距离**（= 到整条
    // 折线笔画的真实距离），拐点自然形成 round join、线宽处处一致。
    let reach = half + 1.0;
    let cov_reach = half + 0.5; // 距离 >= 此值覆盖率为 0

    let pw_u = pw as usize;
    let ph_u = ph as usize;
    // dist_buf / touched / pts 均从线程本地 scratch 借出复用（见 AA_SCRATCH）：
    // dist_buf 语义为"到折线笔画的最小距离"，哨兵值 +∞ 表示未被本条折线触及；
    // pts 为折线的像素坐标缓存。避免每个折线元素都重新分配整块绘图区 / 坐标数组。
    let (mut dist_buf, mut touched, mut pts) = AA_SCRATCH.with(|c| {
        let mut g = c.borrow_mut();
        (
            std::mem::take(&mut g.0),
            std::mem::take(&mut g.1),
            std::mem::take(&mut g.2),
        )
    });
    pts.clear();
    pts.extend(points.iter().map(|&p| to_px(p)));
    if dist_buf.len() < pw_u * ph_u {
        dist_buf.resize(pw_u * ph_u, f32::INFINITY);
    }
    touched.clear();

    let cap_round = capstyle.eq_ignore_ascii_case("round");
    let cap_proj = capstyle.eq_ignore_ascii_case("projecting");

    let n = pts.len();
    for i in 0..n - 1 {
        let (ax, ay) = pts[i];
        let (bx, by) = pts[i + 1];
        let dx = bx - ax;
        let dy = by - ay;
        let len = (dx * dx + dy * dy).sqrt();
        if len < 1e-9 {
            continue;
        }
        let ux = dx / len;
        let uy = dy / len;
        let start_cap = i == 0;
        let end_cap = i == n - 2;

        let min_x = (ax.min(bx) - reach).floor().max(0.0) as usize;
        let max_x = (ax.max(bx) + reach).ceil().min(pw - 1.0) as usize;
        let min_y = (ay.min(by) - reach).floor().max(0.0) as usize;
        let max_y = (ay.max(by) + reach).ceil().min(ph - 1.0) as usize;

        // 像素中心到本段的距离（含端点 cap / 内部 round join 处理）
        let dist_at = |px: f64, py: f64| -> f64 {
            let s = (px - ax) * ux + (py - ay) * uy;
            let perp = ((px - ax) * (-uy) + (py - ay) * ux).abs();
            if s < 0.0 {
                if start_cap {
                    if cap_round {
                        (s * s + perp * perp).sqrt()
                    } else if cap_proj {
                        if s >= -half { perp } else { f64::INFINITY }
                    } else {
                        f64::INFINITY // butt：垂直切断
                    }
                } else {
                    (s * s + perp * perp).sqrt() // 内部连接：round join
                }
            } else if s > len {
                let over = s - len;
                if end_cap {
                    if cap_round {
                        (over * over + perp * perp).sqrt()
                    } else if cap_proj {
                        if over <= half { perp } else { f64::INFINITY }
                    } else {
                        f64::INFINITY
                    }
                } else {
                    (over * over + perp * perp).sqrt()
                }
            } else {
                perp
            }
        };

        for yy in min_y..=max_y {
            let cy = yy as f64 + 0.5;
            let row = yy * pw_u;
            for xx in min_x..=max_x {
                let cx = xx as f64 + 0.5;
                let d = dist_at(cx, cy);
                if d >= cov_reach {
                    continue;
                }
                let idx = row + xx;
                let df = d as f32;
                let cur = dist_buf[idx];
                if cur.is_infinite() {
                    touched.push(idx);
                    dist_buf[idx] = df;
                } else if df < cur {
                    dist_buf[idx] = df;
                }
            }
        }
    }

    // 直接以「后端整数像素」坐标绘制，绕过 plotters 的数据->像素映射
    // （其 floor(actual*logic+1e-3) 会偶发把两个相邻局部像素映射到同一图像
    // 列、留空相邻列，造成"偶尔 1 像素错位"）。strip_coord_spec 给出的
    // Shift 坐标是「加上绘图区左上角原点」的纯平移，局部像素 (xx,yy) 精确
    // 对应后端像素，与覆盖率所用的局部网格一一对应。
    //
    // 仅遍历本次写入过的像素（touched），既完成绘制又顺便把 dist_buf 复位为 +∞，
    // 开销与被覆盖像素数成正比，而非与整块绘图区成正比。复位对每个 touched 下标
    // 都执行（即使绘制中途出错），以保证 dist_buf 归还 scratch 时仍为全 +∞。
    let area = chart.plotting_area().strip_coord_spec();
    let base = area.get_base_pixel();
    let mut draw_res: PyResult<()> = Ok(());
    let cov_reach_f = cov_reach as f32;
    let (cr, cg, cb) = (rgb.0, rgb.1, rgb.2);
    // 位图渲染时线程本地 canvas 已就绪：借出共享缓冲一次，热循环内直接 blit（绕过逐像素
    // 坐标变换与 RefCell 借用）。show() 等无 canvas 场景回退经 area.draw_pixel，结果一致。
    let cvs = crate::utils::rgb_backend::canvas();
    let cwh = cvs.as_ref().map(|t| (t.1, t.2));
    let mut buf_guard = cvs.as_ref().map(|t| t.0.borrow_mut());
    for &idx in touched.iter() {
        let d = dist_buf[idx];
        dist_buf[idx] = f32::INFINITY;
        if draw_res.is_err() {
            continue;
        }
        // P0-10：coverage × 线 alpha——AA 边缘与线透明度同一次乘法合成（alpha=1 即原行为）
        let cov = (cov_reach_f - d).clamp(0.0, 1.0) * (alpha as f32);
        if cov > 0.0 {
            let xx = (idx % pw_u) as i32;
            let yy = (idx / pw_u) as i32;
            if let (Some(buf), Some((cw, ch))) = (buf_guard.as_deref_mut(), cwh) {
                crate::utils::rgb_backend::put_rgb_pixel(
                    buf,
                    cw,
                    ch,
                    xx + base.0,
                    yy + base.1,
                    cr,
                    cg,
                    cb,
                    cov as f64,
                );
            } else {
                let color = rgb.mix(cov as f64);
                if let Err(e) = area.draw_pixel((xx, yy), &color) {
                    draw_res = Err(PyRuntimeError::new_err(format!("AA polyline: {}", e)));
                }
            }
        }
    }
    drop(buf_guard);
    touched.clear();
    AA_SCRATCH.with(|c| {
        let mut g = c.borrow_mut();
        g.0 = std::mem::take(&mut dist_buf);
        g.1 = std::mem::take(&mut touched);
        g.2 = std::mem::take(&mut pts);
    });
    draw_res
}

/// 解析元组 linestyle 的编码串 `"dashes=<offset>;<v0>,<v1>,..."` 为
/// `(相位偏移像素, 图案 Vec<(段长像素, 是否绘制)>)`。
///
/// - `ds` = 名义线宽 × font_scale，即「1 图案单位(point) → 像素」的换算因子
///   （与 matplotlib `scale_dashes` 把 on/off 值按线宽缩放后再转像素一致）。
/// - 序列自 draw=true 起交替（on, off, on, off, ...）。
/// - 序列为空 / 全 0 / 解析失败时返回 None（当作实线处理）。
fn parse_dash_encoding(rest: &str, ds: f64) -> Option<(f64, Vec<(f64, bool)>)> {
    let (off_s, seq_s) = rest.split_once(';')?;
    let offset: f64 = off_s.trim().parse().ok()?;
    let mut pattern: Vec<(f64, bool)> = Vec::new();
    for (i, tok) in seq_s.split(',').enumerate() {
        let tok = tok.trim();
        if tok.is_empty() {
            continue;
        }
        let v: f64 = tok.parse().ok()?;
        pattern.push((v * ds, i % 2 == 0));
    }
    if pattern.is_empty() || pattern.iter().all(|(l, _)| *l <= 0.0) {
        return None;
    }
    Some((offset * ds, pattern))
}

/// 沿折线按「显示像素」度量的图案切分出各段 dash 折线（纯几何，不做绘制）。
///
/// `pattern` 是 (段长像素, 是否绘制) 的循环序列，例如 dashed = [(dash,true),(gap,false)]。
/// 关键点：段长以**像素**度量（用 `x_per_pix` / `y_per_pix` 把数据坐标增量换算为像素），
/// 因此划线长度与坐标轴量程无关，和 matplotlib 一致。返回的每个 `Vec` 是一段 dash 的
/// 折点（数据坐标），一段 dash 可跨越多段折线：在顶点处继续累积当前 dash 的折点。
///
/// 切分与渲染解耦后，每段 dash 都能走与实线相同的高质量渲染路径（位图 AA / SVG 原生描边），
/// 从而线宽处处一致、沿线方向绘制——消除此前把每段 dash 交给 plotters 原生粗线渲染时，
/// 短斜线出现的 Z 形 / 星形 / 粗细不均。
fn compute_dash_segments(
    points: &[(f64, f64)],
    pattern: &[(f64, bool)],
    x_per_pix: f64,
    y_per_pix: f64,
    offset_px: f64,
) -> Vec<Vec<(f64, f64)>> {
    let mut out: Vec<Vec<(f64, f64)>> = Vec::new();
    if points.len() < 2 || pattern.is_empty() {
        return out;
    }

    // 按 dash 相位偏移(offset_px)确定起始 pattern 段：在总图案长度内取模后，
    // 找到偏移落入的段, 并算出该段剩余长度。matplotlib 元组 linestyle 的第一个
    // 元素即此相位偏移。
    let (mut pat_idx, mut pat_remain, mut drawing) = {
        let total: f64 = pattern.iter().map(|(l, _)| *l).sum();
        if total <= 1e-9 {
            (0usize, pattern[0].0.max(1e-6), pattern[0].1)
        } else {
            let mut off = offset_px % total;
            if off < 0.0 {
                off += total;
            }
            let mut idx = 0usize;
            loop {
                let seg = pattern[idx].0;
                if off < seg || idx + 1 == pattern.len() {
                    break (idx, (seg - off).max(1e-6), pattern[idx].1);
                }
                off -= seg;
                idx += 1;
            }
        }
    };
    // 当前正在累积的一段 dash 折点（数据坐标），可跨多段折线累积
    let mut cur: Vec<(f64, f64)> = Vec::new();

    for i in 0..points.len() - 1 {
        let (ax, ay) = points[i];
        let (bx, by) = points[i + 1];
        let ddx = bx - ax;
        let ddy = by - ay;
        let seg_px = {
            let px = ddx / x_per_pix;
            let py = ddy / y_per_pix;
            (px * px + py * py).sqrt()
        };
        if seg_px < 1e-12 {
            continue;
        }
        let mut consumed = 0.0f64; // 本段已消耗像素
        while seg_px - consumed > 1e-9 {
            let step = (seg_px - consumed).min(pat_remain);
            if drawing {
                if cur.is_empty() {
                    let t0 = consumed / seg_px;
                    cur.push((ax + ddx * t0, ay + ddy * t0));
                }
                let t1 = (consumed + step) / seg_px;
                cur.push((ax + ddx * t1, ay + ddy * t1));
            }
            consumed += step;
            pat_remain -= step;
            if pat_remain <= 1e-9 {
                if drawing && cur.len() >= 2 {
                    out.push(std::mem::take(&mut cur));
                }
                cur.clear();
                pat_idx = (pat_idx + 1) % pattern.len();
                pat_remain = pattern[pat_idx].0.max(1e-6);
                drawing = pattern[pat_idx].1;
            }
        }
    }
    if drawing && cur.len() >= 2 {
        out.push(cur);
    }
    out
}

/// 折线线段简化（每像素列 min/max 聚合，即 M4 抽稀）。
///
/// 当折线点数远多于绘图区横向像素数时，同一像素列内往往堆叠成百上千个点，逐点画
/// 抗锯齿线段是大数据折线渲染的主要开销（且不可见）。此函数按屏幕像素列分桶，每列
/// 保留 first / last / min-y / max-y 至多四个**真实数据点**，把绘制线段数从 O(N)
/// 降到 O(像素宽)，同时完整保留竖直包络与逐列真实峰谷——输出与全量渲染像素级几乎
/// 一致（对比朴素隔点抽稀会丢失噪声带并产生走样）。
///
/// 仅在以下条件下抽稀，否则返回 `None`（调用方保持原折线）：
/// - 点数至少为像素列数的 2 倍（否则无收益）；
/// - x 单调（递增或递减）——保证按列分桶不破坏折线连通性；参数曲线（如 Lissajous）
///   x 非单调，跳过以免错连。
///
/// 列映射用图表的 `[x_min, x_max]` 与像素宽（而非线段自身范围），使仅占少数屏幕像素
/// 的线段只落入对应少数列，不会被过度细分。位图后端此时为超采样尺寸（宽度已 ×SSAA），
/// 故抽稀保真到超采样分辨率，缩回后画质不损。
fn decimate_min_max(
    points: &[(f64, f64)],
    x_min: f64,
    x_max: f64,
    plot_w_px: f64,
) -> Option<Vec<(f64, f64)>> {
    let n = points.len();
    let cols = plot_w_px.floor().max(1.0) as usize;
    if plot_w_px <= 0.0 || n < cols.saturating_mul(2).max(64) {
        return None;
    }
    let inc = points[n - 1].0 >= points[0].0;
    let monotonic = points.windows(2).all(|w| {
        if inc {
            w[1].0 >= w[0].0
        } else {
            w[1].0 <= w[0].0
        }
    });
    if !monotonic {
        return None;
    }
    let span = x_max - x_min;
    if !span.is_finite() || span == 0.0 {
        return None;
    }
    let col_of = |x: f64| -> i64 {
        ((x - x_min) / span * plot_w_px)
            .floor()
            .clamp(-1.0, plot_w_px) as i64
    };
    // 输出某一像素列聚合出的 1~4 个代表点，按行进方向（x 序）排列并跳过相邻重复点。
    let emit = |out: &mut Vec<(f64, f64)>,
                first: (f64, f64),
                last: (f64, f64),
                lo: (f64, f64),
                hi: (f64, f64)| {
        let mut pts = [first, lo, hi, last];
        if inc {
            pts.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
        } else {
            pts.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
        }
        for p in pts {
            if out.last().is_none_or(|l| l.0 != p.0 || l.1 != p.1) {
                out.push(p);
            }
        }
    };
    let mut out: Vec<(f64, f64)> = Vec::with_capacity(cols * 4 + 8);
    let mut col = col_of(points[0].0);
    let (mut first, mut last, mut lo, mut hi) = (points[0], points[0], points[0], points[0]);
    for &p in &points[1..] {
        let c = col_of(p.0);
        if c != col {
            emit(&mut out, first, last, lo, hi);
            col = c;
            first = p;
            last = p;
            lo = p;
            hi = p;
        } else {
            last = p;
            if p.1 < lo.1 {
                lo = p;
            }
            if p.1 > hi.1 {
                hi = p;
            }
        }
    }
    emit(&mut out, first, last, lo, hi);
    if out.len() >= 2 { Some(out) } else { None }
}

/// 融合版大数据折线抽稀：直接读取原始 `x`/`y` 并施加 `tx`/`ty` 变换，边扫描边按像素列
/// min/max 分桶。相比「先构建整段 `Vec<(f64,f64)>`（1M 点约 16MB）再 `decimate_min_max`」
/// 省掉中间段的物化与额外的单调性、分桶两趟扫描，大数据单调折线的 savefig 渲染显著更快。
///
/// 仅当「点数 ≥ 阈值、x 单调、全部有限（无 NaN 断点）」时返回 `Some`，其输出与
/// 「构建整段 + `decimate_min_max`」逐点（乃至逐字节）完全一致；任一条件不满足即返回
/// `None`，调用方回退到原始「构建段 + 逐段 decimate」路径，行为与像素输出均不变。
fn decimate_min_max_fused<FX: Fn(f64) -> f64, FY: Fn(f64) -> f64>(
    x: &[f64],
    y: &[f64],
    tx: &FX,
    ty: &FY,
    y_half_px: f64,
    x_min: f64,
    x_max: f64,
    plot_w_px: f64,
) -> Option<Vec<(f64, f64)>> {
    let n = x.len();
    if n != y.len() {
        return None;
    }
    let cols = plot_w_px.floor().max(1.0) as usize;
    if plot_w_px <= 0.0 || n < cols.saturating_mul(2).max(64) {
        return None;
    }
    let span = x_max - x_min;
    if !span.is_finite() || span == 0.0 {
        return None;
    }
    // 第 0 点必须有限（否则原路径会把它当断点并分段，此处交由回退路径处理）。
    let px0 = tx(x[0]);
    let py0 = ty(y[0]);
    if !px0.is_finite() || !py0.is_finite() {
        return None;
    }
    // inc 由首末（变换后）x 决定，与原路径「段内首末点」判定一致；末点亦须有限。
    let fxn = tx(x[n - 1]);
    if !fxn.is_finite() {
        return None;
    }
    let inc = fxn >= px0;
    let col_of = |xx: f64| -> i64 {
        ((xx - x_min) / span * plot_w_px)
            .floor()
            .clamp(-1.0, plot_w_px) as i64
    };
    let emit = |out: &mut Vec<(f64, f64)>,
                first: (f64, f64),
                last: (f64, f64),
                lo: (f64, f64),
                hi: (f64, f64)| {
        let mut pts = [first, lo, hi, last];
        if inc {
            pts.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
        } else {
            pts.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
        }
        for p in pts {
            if out.last().is_none_or(|l| l.0 != p.0 || l.1 != p.1) {
                out.push(p);
            }
        }
    };
    let p0 = (px0, py0 - y_half_px);
    let mut out: Vec<(f64, f64)> = Vec::with_capacity(cols * 4 + 8);
    let mut col = col_of(p0.0);
    let (mut first, mut last, mut lo, mut hi) = (p0, p0, p0, p0);
    let mut prev_x = p0.0;
    for i in 1..n {
        let txv = tx(x[i]);
        let tyv = ty(y[i]);
        if !txv.is_finite() || !tyv.is_finite() {
            return None; // 含断点：回退到分段路径以保持一致
        }
        // 单调性校验，与原 decimate 的 windows(2).all(...) 等价。
        let violated = if inc { txv < prev_x } else { txv > prev_x };
        if violated {
            return None;
        }
        prev_x = txv;
        let p = (txv, tyv - y_half_px);
        let c = col_of(p.0);
        if c != col {
            emit(&mut out, first, last, lo, hi);
            col = c;
            first = p;
            last = p;
            lo = p;
            hi = p;
        } else {
            last = p;
            if p.1 < lo.1 {
                lo = p;
            }
            if p.1 > hi.1 {
                hi = p;
            }
        }
    }
    emit(&mut out, first, last, lo, hi);
    if out.len() >= 2 { Some(out) } else { None }
}

/// 统一的折线渲染入口：实线与每一段 dash 都经此绘制，保证任意斜率线宽一致、沿线方向。
///
/// - 位图后端：走逐像素覆盖率抗锯齿 `draw_thick_polyline_aa`（内部含 round join 与端点处理）；
/// - SVG 后端：走原生连续描边 `PathElement`（描边端点 / 连接在导出时统一注入为 round）。
///
/// 相比直接用 plotters 原生 `stroke_width` 渲染短斜线（法线偏移取整导致 Z 形 / 星形 /
/// 粗细不均），此入口对短 dash 同样保持均匀线宽。
#[allow(clippy::too_many_arguments)]
fn render_polyline<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    points: &[(f64, f64)],
    rgb: &plotters::style::RGBColor,
    width_px: f64,
    capstyle: &str,
    bitmap: bool,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    alpha: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if points.len() < 2 {
        return Ok(());
    }
    if bitmap {
        draw_thick_polyline_aa(
            chart,
            points,
            rgb,
            width_px.max(1.0),
            capstyle,
            x_min,
            x_max,
            y_min,
            y_max,
            alpha,
        )
    } else {
        // 第十九批：SVG Line alpha injection（P0-10 gap 修复——旧注释
        // "SVG 分支忽略线 alpha"——plotters SVG 无 stroke-opacity 通道 →
        // 后处理注入镜像 dash injection：alpha<1 时记录 (stroke_hex, x0,
        // y0, alpha)——render_svg_string 注入 stroke-opacity 属性）。
        if alpha < 1.0 {
            let (x0, y0) = chart.backend_coord(&points[0]);
            let color_hex = format!("#{:02X}{:02X}{:02X}", rgb.0, rgb.1, rgb.2);
            push_svg_alpha_inject(color_hex, x0, y0, alpha);
        }
        let sw = width_px.round().max(1.0) as u32;
        let style_native: ShapeStyle = rgb.stroke_width(sw);
        chart
            .draw_series(std::iter::once(PathElement::new(
                points.to_vec(),
                style_native,
            )))
            .map_err(|e| PyRuntimeError::new_err(format!("Native line: {}", e)))?;
        Ok(())
    }
}

// ==================== P2.9 hatch 填充图案（2026-12-30） ====================

/// mpl Patch hatch 图案字符 → 平行线角度（度）与是否圆点族。
///
/// mpl 14 基础图案子集（`patheffects`/`hatch` 扩展集外）：
/// - '/' = 45°（/ 向右上）、'\\' = -45°（\ 向右下）
/// - '|' = 90°（竖线）、'-' = 0°（横线）
/// - '+' = 0°+90°（网格）、'x' = 45°+-45°（交叉）
/// - '*' = 45°+-45°+0°+90°（米字——x 与 + 的并集）
/// - '.' = 点阵（45° 方向的点——渲染为短划线近似）
/// - 'o'/'O' = 圆圈族（渲染为 45° 短划线近似——真圆需逐点工程，子集记录）
///
/// 组合串（如 'xx//'）= 各字符图案并集。未知字符忽略（mpl 同款宽松）。
fn parse_hatch_pattern(hatch: &str) -> Vec<(f64, bool)> {
    // (角度, 是否点族)——点族 '.'/'o'/'O' 渲染为短划线（dash 近似）
    let mut angles: Vec<(f64, bool)> = Vec::new();
    for ch in hatch.chars() {
        match ch {
            '/' => angles.push((45.0, false)),
            '\\' => angles.push((-45.0, false)),
            '|' => angles.push((90.0, false)),
            '-' => angles.push((0.0, false)),
            '+' => {
                angles.push((0.0, false));
                angles.push((90.0, false));
            }
            'x' | 'X' => {
                angles.push((45.0, false));
                angles.push((-45.0, false));
            }
            '*' => {
                angles.push((45.0, false));
                angles.push((-45.0, false));
                angles.push((0.0, false));
                angles.push((90.0, false));
            }
            '.' => angles.push((45.0, true)),
            'o' | 'O' => angles.push((45.0, true)),
            _ => {} // 未知字符忽略（mpl 宽松语义）
        }
    }
    // 去重（组合串重复字符不重复画）——f64 不可 Hash/Eq，用 bits 去重
    let mut seen = std::collections::HashSet::new();
    angles.retain(|a| seen.insert((a.0.to_bits(), a.1)));
    angles
}

/// 直线裁剪到多边形：返回直线（由角度 + 偏移定义）与多边形的交线段集。
///
/// hatch 平行线族核心：对每个偏移 t，直线 L_t 与多边形 P 求交——
/// 交线段 = L_t 被 P 边界截出的部分（可能多段——凹多边形）。
///
/// 算法：直线参数化 P(t) = O + t·D（O = 方向法向锚点，D = 平行线方向单位向量）；
/// 逐多边形边求交（边参数化 Q(s) = V0 + s·(V1-V0)，s∈[0,1]）——解 2×2 线性
/// 方程组得 (t, s)，s∈[0,1] 且 t 有限 → 交点。交点按 t 排序后相邻配对 =
/// 交线段（奇偶规则——偶数交点围成的内部段）。
fn clip_line_to_polygon(
    polygon: &[(f64, f64)],
    dir: (f64, f64),
    offset: f64,
    normal: (f64, f64),
) -> Vec<[(f64, f64); 2]> {
    // 直线：{ P | P·normal = offset }，方向 dir ⊥ normal。
    // 逐边求交：边 V0→V1 参数化 Q(s) = V0 + s·(V1-V0)。
    // Q(s)·normal = offset → s = (offset - V0·normal) / ((V1-V0)·normal)。
    // 分母 ≈ 0（边平行于直线）→ 跳过（共线边不计——hatch 视觉无影响）。
    let mut inters: Vec<f64> = Vec::new(); // t 值（沿 dir 的参数）
    let n = polygon.len();
    for i in 0..n {
        let v0 = polygon[i];
        let v1 = polygon[(i + 1) % n];
        let edge = (v1.0 - v0.0, v1.1 - v0.1);
        let denom = edge.0 * normal.0 + edge.1 * normal.1;
        if denom.abs() < 1e-12 {
            continue; // 边平行于 hatch 线——无交点
        }
        let v0n = v0.0 * normal.0 + v0.1 * normal.1;
        let s = (offset - v0n) / denom;
        if (0.0..=1.0).contains(&s) {
            // 交点 = v0 + s·edge；t = 交点·dir（沿 dir 的参数——排序用）
            let px = v0.0 + s * edge.0;
            let py = v0.1 + s * edge.1;
            let t = px * dir.0 + py * dir.1;
            inters.push(t);
        }
    }
    if inters.len() < 2 {
        return Vec::new(); // 无交点/单交点（切线——忽略）
    }
    inters.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    // 相邻配对（奇偶规则：[t0,t1], [t2,t3], ... = 内部交线段）
    let mut segments = Vec::new();
    let mut wi = 0;
    while wi + 1 < inters.len() {
        let t0 = inters[wi];
        let t1 = inters[wi + 1];
        if (t1 - t0).abs() > 1e-9 {
            // t → 2D 点：P = t·dir + offset·normal（dir⊥normal 单位正交基）
            let p0 = (
                t0 * dir.0 + offset * normal.0,
                t0 * dir.1 + offset * normal.1,
            );
            let p1 = (
                t1 * dir.0 + offset * normal.0,
                t1 * dir.1 + offset * normal.1,
            );
            segments.push([p0, p1]);
        }
        wi += 2;
    }
    segments
}

// ==================== clip_path 自定义路径裁剪（2026-12-31） ====================

/// Sutherland-Hodgman 多边形裁剪：把 `subject` 多边形裁剪到 `clip` 凸多边形
/// 内，返回裁剪后的多边形顶点序列（空 = subject 完全在 clip 外）。
///
/// 算法：逐 clip 边（半平面）裁剪 subject——保留内侧顶点、跨界边求交点。
/// clip 为凸多边形时正确（mpl clip_path 常见矩形/圆形逼近）；凹 clip 为
/// 近似（子集记录——完整凹裁剪需路径布尔运算，后续工程）。
///
/// 数据坐标空间应用（渲染臂在 tx/ty 尺度映射前调用——与 mpl clip_path
/// 数据坐标语义一致）。顶点序：subject/clip 均按顺时针或逆时针一致即可
/// （S-H 对方向不敏感——内侧判定用叉积符号自适应）。
fn sutherland_hodgman_clip(subject: &[(f64, f64)], clip: &[(f64, f64)]) -> Vec<(f64, f64)> {
    if subject.len() < 3 || clip.len() < 3 {
        // 退化：顶点不足——不裁剪（返回原 subject 副本，渲染臂自行处理）
        return subject.to_vec();
    }
    // clip 边方向（自适应内侧：计算 clip 有向面积确定逆/顺时针）
    let mut area2 = 0.0;
    let n = clip.len();
    for i in 0..n {
        let (x1, y1) = clip[i];
        let (x2, y2) = clip[(i + 1) % n];
        area2 += x1 * y2 - x2 * y1;
    }
    let positive = area2 >= 0.0; // clip 逆时针（面积正）→ 内侧 = 叉积 ≥ 0

    let mut output: Vec<(f64, f64)> = subject.to_vec();
    let m = clip.len();
    for i in 0..m {
        if output.is_empty() {
            break;
        }
        let (cx1, cy1) = clip[i];
        let (cx2, cy2) = clip[(i + 1) % m];
        let dx = cx2 - cx1;
        let dy = cy2 - cy1;
        // 内侧判定叉积：cross = dx·(py-cy1) - dy·(px-cx1)
        // positive clip：内侧 cross ≥ 0；negative clip：内侧 cross ≤ 0
        let input = std::mem::take(&mut output);
        output.clear();
        let inp_len = input.len();
        for j in 0..inp_len {
            let (px, py) = input[j];
            let (qx, qy) = input[(j + 1) % inp_len];
            let cross_p = dx * (py - cy1) - dy * (px - cx1);
            let cross_q = dx * (qy - cy1) - dy * (qx - cx1);
            let p_inside = if positive {
                cross_p >= -1e-12
            } else {
                cross_p <= 1e-12
            };
            let q_inside = if positive {
                cross_q >= -1e-12
            } else {
                cross_q <= 1e-12
            };
            if p_inside {
                output.push((px, py)); // P 在内侧——保留 P
            }
            if p_inside != q_inside {
                // P/Q 一内一外——求交点（线段 PQ 与 clip 边所在直线）
                // 参数 t：P + t·(Q-P) 在直线上 → cross = 0
                // dx·(py + t·(qy-py) - cy1) - dy·(px + t·(qx-px) - cx1) = 0
                let dpy = qy - py;
                let dpx = qx - px;
                let denom = dx * dpy - dy * dpx;
                if denom.abs() > 1e-12 {
                    let t = (dx * (cy1 - py) - dy * (cx1 - px)) / denom;
                    let t = t.clamp(0.0, 1.0); // clamp 防数值溢出（切线情形）
                    output.push((px + t * dpx, py + t * dpy));
                }
            }
        }
    }
    output
}

/// 点-in-多边形判定（ray casting 奇偶规则）：点是否在多边形内。
/// Text clip_path 门控用——文本位置在路径外 → 不绘制。
fn point_in_polygon(pt: (f64, f64), polygon: &[(f64, f64)]) -> bool {
    if polygon.len() < 3 {
        return true; // 退化多边形——不裁剪（保守：视为在内）
    }
    let (px, py) = pt;
    let n = polygon.len();
    let mut inside = false;
    for i in 0..n {
        let (x1, y1) = polygon[i];
        let (x2, y2) = polygon[(i + 1) % n];
        // 射线从 P 向右水平延伸——计数与边的交点
        if ((y1 > py) != (y2 > py)) && (px < (x2 - x1) * (py - y1) / (y2 - y1) + x1) {
            inside = !inside;
        }
    }
    inside
}

/// 线段裁剪到凸多边形（Cyrus-Beck 算法）：返回线段在多边形内的部分
/// （参数区间 [t_enter, t_exit] ⊆ [0, 1]）；None = 线段完全在外。
///
/// clip_path 对 Line/polyline 的正确裁剪原语——逐段应用（折线是开放
/// 路径，非闭合多边形——Sutherland-Hodgman 不适用，会引入假闭合边）。
/// 每条线段 P(t) = A + t·(B-A)，t∈[0,1]，对凸多边形每边（外法向 N、
/// 边上点 C）解约束 N·(P(t) - C) ≤ 0 的 t 区间，取交集。
fn clip_segment_to_convex_polygon(
    a: (f64, f64),
    b: (f64, f64),
    polygon: &[(f64, f64)],
) -> Option<((f64, f64), (f64, f64))> {
    if polygon.len() < 3 {
        return Some((a, b)); // 退化多边形——不裁剪
    }
    // 凸多边形定向（有向面积符号）——确定外法向方向
    let mut area2 = 0.0;
    let n = polygon.len();
    for i in 0..n {
        let (x1, y1) = polygon[i];
        let (x2, y2) = polygon[(i + 1) % n];
        area2 += x1 * y2 - x2 * y1;
    }
    let positive = area2 >= 0.0; // CCW → 外法向 = 边方向右旋 (ey, -ex)

    let (ax, ay) = a;
    let (bx, by) = b;
    let dx = bx - ax;
    let dy = by - ay;

    let mut t_enter = 0.0f64;
    let mut t_exit = 1.0f64;

    for i in 0..n {
        let (cx, cy) = polygon[i];
        let (nx2, ny2) = polygon[(i + 1) % n];
        // 边方向 (ex, ey) = C_{i+1} - C_i；外法向 N = (ey, -ex)（CCW）或反向（CW）
        let ex = nx2 - cx;
        let ey = ny2 - cy;
        let (nox, noy) = if positive { (ey, -ex) } else { (-ey, ex) };
        // 约束：N·(P(t) - C) ≤ 0 → N·(A - C) + t·N·D ≤ 0
        let f = nox * (ax - cx) + noy * (ay - cy);
        let g = nox * dx + noy * dy;
        if g.abs() < 1e-12 {
            // 线段平行于边——若 f > 0 则完全在外（无解）
            if f > 1e-12 {
                return None;
            }
            continue; // f ≤ 0：整段在边内侧，无约束
        }
        let t = -f / g;
        if g < 0.0 {
            t_enter = t_enter.max(t); // 进入内侧
        } else {
            t_exit = t_exit.min(t); // 离开内侧
        }
        if t_enter > t_exit {
            return None; // 区间空——线段完全在外
        }
    }
    if t_enter > t_exit || t_exit < 0.0 || t_enter > 1.0 {
        return None;
    }
    let t0 = t_enter.max(0.0);
    let t1 = t_exit.min(1.0);
    Some(((ax + t0 * dx, ay + t0 * dy), (ax + t1 * dx, ay + t1 * dy)))
}

/// 折线（polyline）裁剪到凸多边形：逐段 Cyrus-Beck 裁剪，保留在 polygon
/// 内的线段段（连续 in-bounds 段合并为 polyline——gap 处断开）。
///
/// clip_path 对 Line 元素的正确裁剪：折线是开放路径，逐段裁剪后仅保留
/// 多边形内部分（越界段剔除——与 mpl clip_path 数据裁剪语义一致）。
/// 返回裁剪后的线段集（每段 = 连续顶点序列；空 = 折线完全在外）。
fn clip_polyline_to_polygon(
    polyline: &[(f64, f64)],
    polygon: &[(f64, f64)],
) -> Vec<Vec<(f64, f64)>> {
    if polyline.len() < 2 {
        return Vec::new();
    }
    if polygon.len() < 3 {
        // 退化——原样返回单段（不裁剪）
        return vec![polyline.to_vec()];
    }
    let mut result: Vec<Vec<(f64, f64)>> = Vec::new();
    let mut current: Vec<(f64, f64)> = Vec::new();
    for i in 0..polyline.len() - 1 {
        let (a, b) = (polyline[i], polyline[i + 1]);
        match clip_segment_to_convex_polygon(a, b, polygon) {
            Some((ca, cb)) => {
                // 段在内侧——追加到当前连续段（首点衔接前段终点）
                if current.is_empty() {
                    current.push(ca);
                } else {
                    let last = *current.last().unwrap();
                    if (last.0 - ca.0).abs() > 1e-9 || (last.1 - ca.1).abs() > 1e-9 {
                        current.push(ca); // gap 后重新进入——插入衔接点
                    }
                }
                current.push(cb);
            }
            None => {
                // 段完全在外——flush 当前连续段（gap 断开）
                if current.len() >= 2 {
                    result.push(std::mem::take(&mut current));
                } else {
                    current.clear();
                }
            }
        }
    }
    if current.len() >= 2 {
        result.push(current);
    }
    result
}

/// hatch 填充图案渲染：平行线族按角度铺满多边形（clip_line_to_polygon 裁剪）。
///
/// 线间距 = 6px（mpl hatch 默认 ~6px @ dpi——子集固定值）；点族（'.'/'o'）
/// 渲染为短划线（dash 2px + gap 4px 近似——真圆/点需逐点工程）。
/// 线色 = hatch_color（调用方传入——edge 色或 face 加深色）。
#[allow(clippy::too_many_arguments)]
fn draw_hatch_lines<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    polygon: &[(f64, f64)],
    closed: bool,
    hatch: &str,
    hatch_color: &plotters::style::RGBColor,
    alpha: f64,
    bitmap: bool,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    font_scale: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if polygon.len() < 3 || hatch.is_empty() {
        return Ok(());
    }
    let pattern = parse_hatch_pattern(hatch);
    if pattern.is_empty() {
        return Ok(());
    }

    // 像素↔数据换算（与 Patch 臂描边段同款——绘图区像素尺寸反解每像素数据量）
    let (pw, ph) = chart.plotting_area().dim_in_pixel();
    let x_per_pix = if pw > 0 {
        (x_max - x_min) / pw as f64
    } else {
        1.0
    };
    let y_per_pix = if ph > 0 {
        (y_max - y_min) / ph as f64
    } else {
        1.0
    };
    // hatch 线间距：6px（mpl 默认子集）——数据单位
    let spacing = 6.0 * ((x_per_pix + y_per_pix) / 2.0).max(1e-9);
    // 点族短划线长度：2px（数据单位）
    let dot_len = 2.0 * ((x_per_pix + y_per_pix) / 2.0).max(1e-9);

    // 多边形质心（平行线族偏移基准——绕质心对称铺线保证覆盖）
    let cx = polygon.iter().map(|p| p.0).sum::<f64>() / polygon.len() as f64;
    let cy = polygon.iter().map(|p| p.1).sum::<f64>() / polygon.len() as f64;
    // 多边形包围盒对角线半长（偏移范围——保证铺满）
    let (mut min_x, mut max_x) = (f64::INFINITY, f64::NEG_INFINITY);
    let (mut min_y, mut max_y) = (f64::INFINITY, f64::NEG_INFINITY);
    for &(px, py) in polygon {
        min_x = min_x.min(px);
        max_x = max_x.max(px);
        min_y = min_y.min(py);
        max_y = max_y.max(py);
    }
    let diag = ((max_x - min_x).powi(2) + (max_y - min_y).powi(2)).sqrt();
    let half_span = (diag / 2.0 + spacing).ceil();

    // 线宽：1px（hatch 线细——mpl hatch linewidth 默认 1）
    let lw_px = (1.0 * font_scale).max(1.0);

    for &(angle_deg, is_dots) in &pattern {
        let rad = angle_deg.to_radians();
        // 平行线方向（沿 angle）与法向（⊥ angle——偏移轴）
        let dir = (rad.cos(), rad.sin());
        let normal = (-rad.sin(), rad.cos()); // ⊥ dir（单位正交）

        // 偏移序列：绕质心对称（-half_span..+half_span 步长 spacing）
        let centroid_offset = cx * normal.0 + cy * normal.1;
        let mut offset = centroid_offset - half_span;
        while offset <= centroid_offset + half_span {
            let segments = clip_line_to_polygon(polygon, dir, offset, normal);
            for seg in &segments {
                if is_dots {
                    // 点族：线段中点附近短划线（dash 近似——真圆逐点工程外）
                    let mx = (seg[0].0 + seg[1].0) / 2.0;
                    let my = (seg[0].1 + seg[1].1) / 2.0;
                    let h = dot_len / 2.0;
                    let dash = [
                        (mx - dir.0 * h, my - dir.1 * h),
                        (mx + dir.0 * h, my + dir.1 * h),
                    ];
                    render_polyline(
                        chart,
                        &dash,
                        hatch_color,
                        lw_px,
                        "butt",
                        bitmap,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        alpha,
                    )?;
                } else {
                    render_polyline(
                        chart,
                        &[seg[0], seg[1]],
                        hatch_color,
                        lw_px,
                        "butt",
                        bitmap,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        alpha,
                    )?;
                }
            }
            // 点族：沿每段再按 dot_len 间距撒点（真点阵近似）——子集简化为
            // 单短划线/段（视觉密度足够；精确点阵需逐点工程）
            offset += spacing;
        }
    }
    let _ = closed; // 闭合性由 polygon 顶点序保证（clip 按环处理）
    Ok(())
}

/// 网格分层。
///
/// matplotlib 默认 `axes.axisbelow = 'line'`：网格线（zorder≈1.5）绘制在填充
/// patch/collection（zorder≈1，如 bar/hist 柱、fill_between、stackplot、scatter、
/// axhspan/axvspan）之上，但在折线（Line2D，zorder=2，如 plot、hist 的 step 轮廓）之下。
/// 因此渲染分两趟：先画 `BelowGrid` 元素 → 画网格 → 再画 `AboveGrid` 元素。
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum GridLayer {
    BelowGrid,
    AboveGrid,
}

/// 判断某元素（Hist 除外）应绘制在网格下方（true）还是上方（false）。
///
/// 与 matplotlib 各 artist 默认 zorder 对齐：填充 patch/collection（zorder=1）在网格下，
/// 其余（Line2D、Text 等，zorder≥2）在网格上。Hist 需跨两趟（柱在下、step 轮廓在上），
/// 由其分支内部按 layer 分别处理，不经过此函数。
fn element_below_grid(el: &PlotElement) -> bool {
    matches!(
        el,
        PlotElement::Bar { .. }
            | PlotElement::BarH { .. }
            | PlotElement::FillBetween { .. }
            | PlotElement::Stack { .. }
            | PlotElement::Scatter { .. }
            | PlotElement::ScatterMulti { .. }
    )
}

/// 三次卷积核（Keys, a = -0.5），bicubic 插值用。对任意小数位置，四个权重之和为 1。
fn cubic_kernel(t: f64) -> f64 {
    const A: f64 = -0.5;
    let t = t.abs();
    if t <= 1.0 {
        ((A + 2.0) * t - (A + 3.0)) * t * t + 1.0
    } else if t < 2.0 {
        (((t - 5.0) * t + 8.0) * t - 4.0) * A
    } else {
        0.0
    }
}

/// 在源 RGB 网格上采样连续坐标 (sr 行, sc 列)：`bicubic=false` 双线性，`true` 双三次。
/// 越界索引 clamp 到网格边缘，避免出现黑边。返回未取整的 f64 RGB。
fn sample_image(
    pixels: &[(u8, u8, u8)],
    w: usize,
    h: usize,
    sr: f64,
    sc: f64,
    bicubic: bool,
) -> (f64, f64, f64) {
    let nrows = h as isize;
    let ncols = w as isize;
    let get = |r: isize, c: isize| -> (f64, f64, f64) {
        let r = r.clamp(0, nrows - 1) as usize;
        let c = c.clamp(0, ncols - 1) as usize;
        let (pr, pg, pb) = pixels[r * w + c];
        (pr as f64, pg as f64, pb as f64)
    };
    if bicubic {
        let ir = sr.floor() as isize;
        let ic = sc.floor() as isize;
        let (mut ar, mut ag, mut ab) = (0.0, 0.0, 0.0);
        for m in -1..=2isize {
            let wy = cubic_kernel(sr - (ir + m) as f64);
            if wy == 0.0 {
                continue;
            }
            for n in -1..=2isize {
                let wx = cubic_kernel(sc - (ic + n) as f64);
                if wx == 0.0 {
                    continue;
                }
                let w = wy * wx;
                let (pr, pg, pb) = get(ir + m, ic + n);
                ar += w * pr;
                ag += w * pg;
                ab += w * pb;
            }
        }
        (ar, ag, ab)
    } else {
        let r0 = sr.floor();
        let c0 = sc.floor();
        let dr = sr - r0;
        let dc = sc - c0;
        let (r0i, c0i) = (r0 as isize, c0 as isize);
        let lerp = |a: f64, b: f64, t: f64| a + (b - a) * t;
        let mix = |pa: (f64, f64, f64), pb: (f64, f64, f64), t: f64| {
            (
                lerp(pa.0, pb.0, t),
                lerp(pa.1, pb.1, t),
                lerp(pa.2, pb.2, t),
            )
        };
        let top = mix(get(r0i, c0i), get(r0i, c0i + 1), dc);
        let bot = mix(get(r0i + 1, c0i), get(r0i + 1, c0i + 1), dc);
        mix(top, bot, dr)
    }
}

/// 平滑插值渲染图像（bilinear / bicubic），颜色渐变、无硬分界线。
///
/// - 位图后端：逐绘图区像素中心反映射到数据坐标 → 源网格连续坐标 → 采样 → `draw_pixel`，
///   分辨率等于绘图区像素分辨率，最平滑；
/// - SVG 后端：无法逐像素绘制（会产生海量 `<rect>`），改为上采样到有上限的目标网格，
///   每个目标 cell 画一个覆盖对应数据子区间的矩形。
#[allow(clippy::too_many_arguments)]
fn render_image_smooth<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    pixels: &[(u8, u8, u8)],
    n_cols: usize,
    n_rows: usize,
    alpha: f64,
    bicubic: bool,
    bitmap: bool,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    extent: Option<(f64, f64, f64, f64)>,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let (pw, ph) = {
        let dim = chart.plotting_area().dim_in_pixel();
        (dim.0 as f64, dim.1 as f64)
    };
    if pw < 1.0 || ph < 1.0 {
        return Ok(());
    }
    let to_u8 = |v: f64| v.round().clamp(0.0, 255.0) as u8;
    // extent 坐标映射（同 render_image_nearest_bitmap——None 单位映射零变化）：
    // 像素 data_x/data_y（数据坐标）→ 像素索引空间 [0,n_cols]/[0,n_rows]
    let (ex0, ex_span, ey0, ey_span) = match extent {
        Some((a, b, c, d)) => (a, (b - a), c, (d - c)),
        None => (0.0, n_cols as f64, 0.0, n_rows as f64),
    };
    let to_col = |v: f64| (v - ex0) / ex_span * n_cols as f64;
    let to_row = |v: f64| (v - ey0) / ey_span * n_rows as f64;

    if bitmap {
        let x_per_pix = (x_max - x_min) / pw;
        let y_per_pix = (y_max - y_min) / ph;
        if x_per_pix == 0.0 || y_per_pix == 0.0 {
            return Ok(());
        }
        let area = chart.plotting_area().strip_coord_spec();
        let base = area.get_base_pixel();
        let (pw_i, ph_i) = (pw as i32, ph as i32);
        let (max_r, max_c) = ((n_rows - 1) as f64, (n_cols - 1) as f64);
        // 位图渲染时借出线程本地 canvas 共享缓冲；各输出行写入互不重叠的 canvas 行，故按行
        // 切分给多线程并行填充（每像素独立采样、无跨像素依赖，结果与串行逐字节一致）。无
        // canvas 时回退经 area.draw_pixel（同样逐字节一致）。
        let cvs = crate::utils::rgb_backend::canvas();
        if let Some((buf_rc, cw, ch)) = cvs {
            let mut buf = buf_rc.borrow_mut();
            // 输出行 yy 落在 canvas 行 yy+base.1；仅处理落在缓冲内的行（yy+base.1 < ch），
            // 与逐像素 y>=ch 越界跳过等价。
            let base_y = base.1.max(0) as usize;
            let rows = (ch as usize)
                .saturating_sub(base_y)
                .min(ph_i.max(0) as usize);
            let render = |chunk: &mut [u8], yy0: usize, chunk_rows: usize| {
                for local in 0..chunk_rows {
                    let yy = (yy0 + local) as i32;
                    let data_y = y_max - (yy as f64 + 0.5) * y_per_pix;
                    let row_f = to_row(data_y);
                    if row_f < 0.0 || row_f > n_rows as f64 {
                        continue;
                    }
                    let sr = (row_f - 0.5).clamp(0.0, max_r);
                    for xx in 0..pw_i {
                        let data_x = x_min + (xx as f64 + 0.5) * x_per_pix;
                        let col_f = to_col(data_x);
                        if col_f < 0.0 || col_f > n_cols as f64 {
                            continue;
                        }
                        let sc = (col_f - 0.5).clamp(0.0, max_c);
                        let (r, g, b) = sample_image(pixels, n_cols, n_rows, sr, sc, bicubic);
                        crate::utils::rgb_backend::put_rgb_pixel(
                            chunk,
                            cw,
                            chunk_rows as u32,
                            xx + base.0,
                            local as i32,
                            to_u8(r),
                            to_u8(g),
                            to_u8(b),
                            alpha,
                        );
                    }
                }
            };
            crate::utils::rgb_backend::par_render_rows(
                buf.as_mut_slice(),
                cw,
                base_y,
                rows,
                render,
            );
        } else {
            for yy in 0..ph_i {
                // 像素中心数据 y（y 翻转：像素行 0 对应 y_max 顶部）
                let data_y = y_max - (yy as f64 + 0.5) * y_per_pix;
                let row_f = to_row(data_y);
                if row_f < 0.0 || row_f > n_rows as f64 {
                    continue;
                }
                let sr = (row_f - 0.5).clamp(0.0, max_r);
                for xx in 0..pw_i {
                    let data_x = x_min + (xx as f64 + 0.5) * x_per_pix;
                    let col_f = to_col(data_x);
                    if col_f < 0.0 || col_f > n_cols as f64 {
                        continue;
                    }
                    let sc = (col_f - 0.5).clamp(0.0, max_c);
                    let (r, g, b) = sample_image(pixels, n_cols, n_rows, sr, sc, bicubic);
                    let color = plotters::style::RGBAColor(to_u8(r), to_u8(g), to_u8(b), alpha);
                    area.draw_pixel((xx, yy), &color).map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to draw image: {}", e))
                    })?;
                }
            }
        }
    } else {
        // SVG：上采样到目标网格（每维不超过 CAP），逐 cell 画矩形。
        // extent 映射：目标网格在像素索引空间均分采样，矩形坐标逆映射回数据空间
        //（None → 索引=数据恒等，零变化）。
        const CAP: usize = 200;
        // clamp 上限保底 >= 下限（domain-coloring 实证：2048×2048 图像经
        // PDF/SVG 管线时 n_cols=2048 > CAP=200 → clamp(2048, 200) 收
        // min>max 触发 "min > max. min = 2048, max = 200" panic abort 整
        // 进程）。pw（目标像素宽）通常 <= CAP；> CAP 时取 CAP（下采样
        // 语义不变），< n_cols 时保底 n_cols（不升采样超出源分辨率）。
        let cap_cols = CAP.max(n_cols);
        let cap_rows = CAP.max(n_rows);
        let target_cols = (pw as usize).clamp(n_cols, cap_cols);
        let target_rows = (ph as usize).clamp(n_rows, cap_rows);
        let (max_r, max_c) = ((n_rows - 1) as f64, (n_cols - 1) as f64);
        let inv_col = |v: f64| ex0 + v / n_cols as f64 * ex_span;
        let inv_row = |v: f64| ey0 + v / n_rows as f64 * ey_span;
        for tj in 0..target_rows {
            let y0i = tj as f64 / target_rows as f64 * n_rows as f64;
            let y1i = (tj + 1) as f64 / target_rows as f64 * n_rows as f64;
            let sr = ((y0i + y1i) * 0.5 - 0.5).clamp(0.0, max_r);
            let y0 = inv_row(y0i);
            let y1 = inv_row(y1i);
            for ti in 0..target_cols {
                let x0i = ti as f64 / target_cols as f64 * n_cols as f64;
                let x1i = (ti + 1) as f64 / target_cols as f64 * n_cols as f64;
                let sc = ((x0i + x1i) * 0.5 - 0.5).clamp(0.0, max_c);
                let x0 = inv_col(x0i);
                let x1 = inv_col(x1i);
                let (r, g, b) = sample_image(pixels, n_cols, n_rows, sr, sc, bicubic);
                let style =
                    plotters::style::RGBAColor(to_u8(r), to_u8(g), to_u8(b), alpha).filled();
                chart
                    .draw_series(std::iter::once(Rectangle::new([(x0, y0), (x1, y1)], style)))
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw image: {}", e)))?;
            }
        }
    }
    Ok(())
}

/// 最近邻插值渲染图像（位图后端专用）。
///
/// 按绘图区像素分辨率逐输出像素反映射到数据坐标，取所在源 cell（floor 取整，
/// cell c 覆盖数据区间 [c, c+1)）的颜色直接写入位图。开销正比于输出面积而非
/// 源像素数——大图（数十万像素）由「每源像素一次 draw_series」的 O(源像素)
/// 降为 O(绘图区面积)，且视觉上与逐 cell 画矩形等价（块状、硬分界线）。
#[allow(clippy::too_many_arguments)]
fn render_image_nearest_bitmap<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    pixels: &[(u8, u8, u8)],
    n_cols: usize,
    n_rows: usize,
    alpha: f64,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    extent: Option<(f64, f64, f64, f64)>,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let (pw, ph) = {
        let dim = chart.plotting_area().dim_in_pixel();
        (dim.0 as f64, dim.1 as f64)
    };
    if pw < 1.0 || ph < 1.0 {
        return Ok(());
    }
    let x_per_pix = (x_max - x_min) / pw;
    let y_per_pix = (y_max - y_min) / ph;
    if x_per_pix == 0.0 || y_per_pix == 0.0 {
        return Ok(());
    }
    // extent 坐标映射（mpl imshow extent——2026-12-13）：data_x/data_y 是数据坐标
    //（chart 范围 = extent 时为 [ex0,ex1]），须归一化到像素索引空间 [0,n_cols]/
    // [0,n_rows] 再 floor 取 cell。None → 单位映射 [0,n_cols]（默认像素索引坐标，
    // 零变化）；Some → (data-ex0)/(ex1-ex0)×n_cols。此前直接 floor(data_x) 当索引
    // → extent 场景图像挤角落（视觉验证捕获）。
    let (ex0, ex_span, ey0, ey_span) = match extent {
        Some((a, b, c, d)) => (a, (b - a), c, (d - c)),
        None => (0.0, n_cols as f64, 0.0, n_rows as f64),
    };
    let to_col = |v: f64| (v - ex0) / ex_span * n_cols as f64;
    let to_row = |v: f64| (v - ey0) / ey_span * n_rows as f64;
    let area = chart.plotting_area().strip_coord_spec();
    let base = area.get_base_pixel();
    let (pw_i, ph_i) = (pw as i32, ph as i32);
    let (max_r, max_c) = (n_rows as isize - 1, n_cols as isize - 1);
    // 位图渲染时借出线程本地 canvas 共享缓冲；各输出行写入互不重叠的 canvas 行，故按行切分
    // 给多线程并行填充（每像素独立取样、无跨像素依赖，结果与串行逐字节一致）。无 canvas 时
    // 回退经 area.draw_pixel（同样逐字节一致）。
    let cvs = crate::utils::rgb_backend::canvas();
    if let Some((buf_rc, cw, ch)) = cvs {
        let mut buf = buf_rc.borrow_mut();
        let base_y = base.1.max(0) as usize;
        let rows = (ch as usize)
            .saturating_sub(base_y)
            .min(ph_i.max(0) as usize);
        let render = |chunk: &mut [u8], yy0: usize, chunk_rows: usize| {
            for local in 0..chunk_rows {
                let yy = (yy0 + local) as i32;
                let data_y = y_max - (yy as f64 + 0.5) * y_per_pix;
                let row_f = to_row(data_y);
                if row_f < 0.0 || row_f > n_rows as f64 {
                    continue;
                }
                let r = (row_f.floor() as isize).clamp(0, max_r) as usize;
                let row_base = r * n_cols;
                for xx in 0..pw_i {
                    let data_x = x_min + (xx as f64 + 0.5) * x_per_pix;
                    let col_f = to_col(data_x);
                    if col_f < 0.0 || col_f > n_cols as f64 {
                        continue;
                    }
                    let c = (col_f.floor() as isize).clamp(0, max_c) as usize;
                    let (pr, pg, pb) = pixels[row_base + c];
                    crate::utils::rgb_backend::put_rgb_pixel(
                        chunk,
                        cw,
                        chunk_rows as u32,
                        xx + base.0,
                        local as i32,
                        pr,
                        pg,
                        pb,
                        alpha,
                    );
                }
            }
        };
        crate::utils::rgb_backend::par_render_rows(buf.as_mut_slice(), cw, base_y, rows, render);
    } else {
        for yy in 0..ph_i {
            // 像素中心数据 y（y 翻转：像素行 0 对应 y_max 顶部）
            let data_y = y_max - (yy as f64 + 0.5) * y_per_pix;
            let row_f = to_row(data_y);
            if row_f < 0.0 || row_f > n_rows as f64 {
                continue;
            }
            let r = (row_f.floor() as isize).clamp(0, max_r) as usize;
            let row_base = r * n_cols;
            for xx in 0..pw_i {
                let data_x = x_min + (xx as f64 + 0.5) * x_per_pix;
                let col_f = to_col(data_x);
                if col_f < 0.0 || col_f > n_cols as f64 {
                    continue;
                }
                let c = (col_f.floor() as isize).clamp(0, max_c) as usize;
                let (pr, pg, pb) = pixels[row_base + c];
                let color = plotters::style::RGBAColor(pr, pg, pb, alpha);
                area.draw_pixel((xx, yy), &color)
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw image: {}", e)))?;
            }
        }
    }
    Ok(())
}

/// 渲染所有 PlotElement（按网格分层 `layer` 只绘制归属该层的元素）
///
/// # 参数
/// - `chart`: plotters 的 chart 上下文
/// - `elements`: 所有 plot 调用收集的元素
/// - `layer`: 当前绘制的网格分层（BelowGrid/AboveGrid）
/// - `font_scale`: 字体缩放系数
/// - `xscale`, `yscale`: 轴尺度（P0-14 AxisScale——linear/log/symlog）
/// - `x_min`, `x_max`, `y_min`, `y_max`: 数据范围
#[allow(clippy::too_many_arguments)]
pub fn render_elements<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    elements: &[PlotElement],
    z_orders: &[i32],
    layer: GridLayer,
    font_scale: f64,
    marker_scale: f64,
    xscale: crate::figure::scale::AxisScale,
    yscale: crate::figure::scale::AxisScale,
    x_broken: Option<&crate::figure::broken_axis::BrokenAxis>,
    y_broken: Option<&crate::figure::broken_axis::BrokenAxis>,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    bitmap: bool,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    // P1.3 zorder（2026-12-30）：渲染前按 (zorder, 原序) 稳定排序——同 z
    // 保持插入序（mpl 语义），跨 z 低→高（后绘制者在上）。z_orders 为空/
    // 短于 elements 时回退原序（防御：旧调用路径零行为变化）。
    let order: Vec<usize> = if z_orders.len() >= elements.len() && !z_orders.is_empty() {
        let mut idx: Vec<usize> = (0..elements.len()).collect();
        idx.sort_by(|&a, &b| {
            z_orders[a].cmp(&z_orders[b]).then(a.cmp(&b)) // 稳定：同 z 保持原序
        });
        idx
    } else {
        (0..elements.len()).collect()
    };

    // P0-14：统一尺度变换（linear 恒等/log10/symlog 分段连续——AxisScale::forward；
    // symlog 天然处理 0/负值，log 仍对非正值给 -inf 由下游跳过）
    // P2.9 brokenaxes（2026-12-31）：断裂轴组合——数据坐标先经 BrokenAxis::forward
    // （区间压缩/移除）再经 AxisScale::forward（log/linear）。None/空 = 恒等
    // （零开销——既有路径行为不变）。
    let tx = |v: f64| {
        let v = match x_broken {
            Some(ba) if !ba.is_empty() => ba.forward(v),
            _ => v,
        };
        xscale.forward(v)
    };
    let ty = |v: f64| {
        let v = match y_broken {
            Some(ba) if !ba.is_empty() => ba.forward(v),
            _ => v,
        };
        yscale.forward(v)
    };

    // 相邻 fill-only Patch 的填充聚合缓冲：一次 draw_series 绘制全部
    // （hexbin/quiver 场景——消除逐多边形的 draw_series per-call 开销）。
    // flush 时机：非 Patch 元素前（保持 z 序）；带 edge 的 Patch 走原路径。
    let mut pending: Vec<Polygon<(f64, f64)>> = Vec::new();
    for &ei in &order {
        let el = &elements[ei];
        if !pending.is_empty() && !matches!(el, PlotElement::Patch { .. }) {
            chart
                .draw_series(pending.drain(..))
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw patches: {}", e)))?;
        }
        if matches!(el, PlotElement::Text { .. }) {
            continue;
        }
        // P0-3 子集：不可见 Line 不绘制（mpl Artist.set_visible；Text 在下方
        // AboveGrid 独立 pass 渲染）
        if matches!(el, PlotElement::Line { visible: false, .. }) {
            continue;
        }
        // matplotlib 默认 axisbelow='line'：按元素归属的网格分层跳过不属于本趟的元素。
        // Hist 例外——柱在网格下、step 轮廓在网格上，其分支内部各自按 layer 判断。
        if !matches!(el, PlotElement::Hist { .. })
            && element_below_grid(el) != (layer == GridLayer::BelowGrid)
        {
            continue;
        }
        match el {
            PlotElement::Line {
                x,
                y,
                color,
                linestyle,
                marker,
                linewidth,
                alpha,
                color_idx,
                solid_capstyle,
                markersize,
                markerfacecolor,
                markeredgecolor,
                markevery,
                label: _,
                visible: _, // 循环顶部预检已跳过不可见 Line，臂内无需消费
                clip_on: _, // Line 臂 clip_on 门控预留（plotters 天然裁剪——子集记录）
                clip_path,
            } => {
                let col = parse_color(color, *color_idx).unwrap_or(default_color(*color_idx));
                let rgb = to_plotters_color(col);
                // 2026-12-31：clip_path 自定义路径裁剪（mpl Artist.set_clip_path
                // 语义子集）——数据坐标空间逐段 Cyrus-Beck 裁剪到 clip 凸多边形
                // 内（越界段剔除）。折线是开放路径——clip_polyline_to_polygon 逐段
                // 裁剪（非 Sutherland-Hodgman 多边形裁剪——后者会引入假闭合边）。
                // None = 无裁剪（既有路径零变化）。数据空间应用（tx/ty 前——与
                // mpl clip_path 数据坐标语义一致）。
                // 裁剪结果 = 多段 polyline（in-bounds 连续段）；无裁剪 = 单段原折线。
                let clipped_segments: Option<Vec<Vec<(f64, f64)>>> =
                    clip_path.as_ref().filter(|cp| cp.len() >= 3).map(|cp| {
                        let pts: Vec<(f64, f64)> = x
                            .iter()
                            .zip(y.iter())
                            .map(|(&xv, &yv)| (xv, yv))
                            .filter(|&(px, py)| px.is_finite() && py.is_finite())
                            .collect();
                        clip_polyline_to_polygon(&pts, cp)
                    });
                // 无裁剪：保留原 x/y 引用路径（既有快/慢路径零变化）。
                // 有裁剪：走下方专用分段渲染分支（clipped_segments 多段）。
                let use_clip = clipped_segments.is_some();
                let (x_data, y_data) = if use_clip {
                    // 占位——裁剪分支不消费 x/y_data（走 clipped_segments）
                    (x.clone(), y.clone())
                } else {
                    (x.clone(), y.clone())
                };
                let x = &x_data;
                let y = &y_data;
                // plotters 的坐标映射对屏幕像素取 floor，会让点整体偏高约 0.5 像素。
                // 向下偏移半个像素，等效为四舍五入，使线/marker 的中心落在坐标点上。
                let y_half_px = {
                    let dim = chart.plotting_area().dim_in_pixel();
                    let ph = dim.1 as f64;
                    if ph > 0.0 {
                        (y_max - y_min) / ph * 0.5
                    } else {
                        0.0
                    }
                };
                // 2026-12-31：clip_path 专用分支——裁剪结果为多段 in-bounds polyline，
                // 直接逐段渲染（tx/ty 映射 + render_polyline），绕过 decimation（其假设
                // 单连续折线）。无裁剪（use_clip=false）走既有快/慢路径（零变化）。
                if use_clip {
                    if let Some(segs) = clipped_segments.as_ref() {
                        let lw_px = ((*linewidth) * font_scale).max(1.0).round() as u32;
                        let width_px = (lw_px as i32 - 1).max(1) as f64;
                        for seg in segs {
                            if seg.len() < 2 {
                                continue;
                            }
                            // tx/ty 映射 + y 半像素偏移（与慢路径同款——中心落坐标点）
                            let mapped: Vec<(f64, f64)> = seg
                                .iter()
                                .map(|&(sx, sy)| (tx(sx), ty(sy) - y_half_px))
                                .filter(|&(mx, my)| mx.is_finite() && my.is_finite())
                                .collect();
                            if mapped.len() >= 2 && linestyle != " " {
                                render_polyline(
                                    chart, &mapped, &rgb, width_px, "round", bitmap, x_min, x_max,
                                    y_min, y_max, *alpha,
                                )?;
                            }
                        }
                    }
                    continue; // clip 分支完成——跳过既有路径与 marker（marker 裁剪子集外）
                }
                if !x.is_empty() && x.len() == y.len() {
                    let plot_w_px = chart.plotting_area().dim_in_pixel().0 as f64;
                    // 大数据折线线段简化：点数远多于横向像素列时，按像素列 min/max 抽稀，
                    // 把绘制线段数从 O(N) 降到 O(像素宽)（保留竖直包络，输出像素级几乎一致）。
                    // marker 分支用原始 x/y 全量绘制，不受此影响。
                    let mut segments: Vec<Vec<(f64, f64)>> = Vec::new();
                    // 快路径：大数据单调、无断点时直接从原始 x/y 抽稀，跳过物化整段中间
                    // Vec（1M 点约 16MB）与额外的单调/分桶两趟扫描；输出逐点等同慢路径。
                    if let Some(reduced) =
                        decimate_min_max_fused(x, y, &tx, &ty, y_half_px, x_min, x_max, plot_w_px)
                    {
                        segments.push(reduced);
                    } else {
                        // 慢路径：构建连续有效数据段（被 None 分隔），再逐段抽稀。含 NaN
                        // 断点、非单调、点数不足等情形走此路径，行为与像素输出保持不变。
                        // 首段预分配到点数上界，消除大数据折线逐点 push 时的反复扩容（0→N
                        // 约 20 次翻倍 realloc，累计拷贝 ~2N 元素）。断点后的后续段罕见，任其
                        // 自然增长，避免多段场景下每段都按 N 过量预留。
                        let mut current: Vec<(f64, f64)> = Vec::with_capacity(x.len());
                        for (xv, yv) in x.iter().zip(y.iter()) {
                            let txv = tx(*xv);
                            let tyv = ty(*yv);
                            if txv.is_finite() && tyv.is_finite() {
                                current.push((txv, tyv - y_half_px));
                                continue;
                            }
                            // 遇到 NaN 哨兵（断点）或不合法值，结束当前段
                            if current.len() >= 2 {
                                segments.push(std::mem::take(&mut current));
                            } else {
                                current.clear();
                            }
                        }
                        if current.len() >= 2 {
                            segments.push(current);
                        }
                        for seg in segments.iter_mut() {
                            if let Some(reduced) = decimate_min_max(seg, x_min, x_max, plot_w_px) {
                                *seg = reduced;
                            }
                        }
                    }
                    if linestyle != " " {
                        // 循环不变量外提：线宽像素、每像素数据跨度、dash 图案对所有分段
                        // 相同（只依赖 linestyle/linewidth/绘图区尺寸），循环外算一次。
                        let lw_px = ((*linewidth) * font_scale).max(1.0).round() as u32;
                        let (pw_dash, ph_dash) = {
                            let dim = chart.plotting_area().dim_in_pixel();
                            (dim.0 as f64, dim.1 as f64)
                        };
                        let x_per_pix = if pw_dash > 0.0 {
                            (x_max - x_min) / pw_dash
                        } else {
                            1.0
                        };
                        let y_per_pix = if ph_dash > 0.0 {
                            (y_max - y_min) / ph_dash
                        } else {
                            1.0
                        };
                        // dash 图案按 matplotlib 名义线宽缩放；font_scale = dpi/72
                        let lw_nominal = (*linewidth).max(0.1);
                        let ds = lw_nominal * font_scale; // 1 图案单位(point) -> 像素
                        let width_px = (lw_px as i32 - 1).max(1) as f64;
                        // matplotlib 默认 dash 图案 (rcParams)，None 表示实线。
                        // "dashes=<offset>;<seq>" 是元组 linestyle 的编码：解析出图案与相位偏移。
                        let (dash_pattern, dash_offset_px): (Option<Vec<(f64, bool)>>, f64) =
                            if let Some(rest) = linestyle.strip_prefix("dashes=") {
                                match parse_dash_encoding(rest, ds) {
                                    Some((off, pat)) => (Some(pat), off),
                                    None => (None, 0.0),
                                }
                            } else {
                                let p = match linestyle.as_str() {
                                    // dashed (lines.dashed_pattern): 划 3.7, 隙 1.6
                                    // 2026-12-19：dash/gap 各短 30%（用户「linestyle='--' 线短 30%，空白也短 30%」——
                                    // 3.7/3.2 → 2.59/2.24；四处同表定义统一，Line/Patch/step 臂外观一致）
                                    "--" => Some(vec![(2.59 * ds, true), (2.24 * ds, false)]),
                                    // dotted (lines.dotted_pattern): 点 1, 隙 1.65
                                    ":" => Some(vec![(1.0 * ds, true), (1.65 * ds, false)]),
                                    // dashdot (lines.dashdot_pattern): 划 6.4, 隙 1.6, 点 1, 隙 1.6
                                    "-." => Some(vec![
                                        (6.4 * ds, true),
                                        (1.6 * ds, false),
                                        (1.0 * ds, true),
                                        (1.6 * ds, false),
                                    ]),
                                    _ => None,
                                };
                                (p, 0.0)
                            };
                        for points in &segments {
                            if let Some(pattern) = &dash_pattern {
                                if bitmap {
                                    // 位图后端无原生 dash：按像素图案把折线切成一段段 dash（沿线方向），
                                    // 每段走与实线相同的 AA 渲染入口，线宽处处一致、无 Z 形 / 星形。
                                    // dash 端点用 "butt"（matplotlib 默认 dash_capstyle）。
                                    let dashes = compute_dash_segments(
                                        points,
                                        pattern,
                                        x_per_pix,
                                        y_per_pix,
                                        dash_offset_px,
                                    );
                                    for dash in &dashes {
                                        render_polyline(
                                            chart, dash, &rgb, width_px, "butt", bitmap, x_min,
                                            x_max, y_min, y_max, *alpha,
                                        )?;
                                    }
                                } else {
                                    // SVG 后端：画**整条连续** polyline（butt 端点），再由
                                    // render_svg_string 注入原生 stroke-dasharray。连续描边让每段
                                    // dash 相位连续、端点统一，像素形状规律一致（不再"随机"）。
                                    render_polyline(
                                        chart, points, &rgb, width_px, "butt", bitmap, x_min,
                                        x_max, y_min, y_max, *alpha,
                                    )?;
                                    // 记录注入信息：首点像素坐标（= plotters 写入 polyline 的整数坐标）
                                    // + stroke 颜色 hex + dasharray（图案长度序列，单位为显示像素）。
                                    let (x0, y0) = chart.backend_coord(&points[0]);
                                    let color_hex =
                                        format!("#{:02X}{:02X}{:02X}", rgb.0, rgb.1, rgb.2);
                                    let dasharray = pattern
                                        .iter()
                                        .map(|(len, _)| format!("{:.2}", len))
                                        .collect::<Vec<_>>()
                                        .join(",");
                                    push_svg_dash_inject(color_hex, x0, y0, dasharray);
                                }
                            } else {
                                // 实线：中心已对齐坐标点（见 y_half_px）。
                                render_polyline(
                                    chart,
                                    points,
                                    &rgb,
                                    width_px,
                                    solid_capstyle,
                                    bitmap,
                                    x_min,
                                    x_max,
                                    y_min,
                                    y_max,
                                    *alpha,
                                )?;
                            }
                        }
                    }
                }
                if let Some(marker_name) = marker
                    && !marker_name.is_empty()
                    && x.len() == y.len()
                {
                    let col2 = parse_color(color, *color_idx).unwrap_or(default_color(*color_idx));
                    let line_rgb = to_plotters_color(col2);
                    // markerfacecolor / markeredgecolor 缺省时都跟随线条颜色 (matplotlib 'auto')
                    let face_rgb = markerfacecolor
                        .as_deref()
                        .filter(|s| !s.is_empty())
                        .and_then(|s| parse_color(s, *color_idx).ok())
                        .map(to_plotters_color)
                        .unwrap_or(line_rgb);
                    let edge_rgb = markeredgecolor
                        .as_deref()
                        .filter(|s| !s.is_empty())
                        .and_then(|s| parse_color(s, *color_idx).ok())
                        .map(to_plotters_color)
                        .unwrap_or(line_rgb);
                    // matplotlib markersize 单位是 points；marker 包围盒边长(像素) = markersize * dpi/72。
                    // 使用 marker_scale (= 真实 dpi/72) 计算，与字体/线宽的 font_scale 解耦，
                    // 保证 markersize 只影响 marker 大小。
                    // draw_marker 收到的 `size` 是「半边长 / 半径」= 包围盒边长 / 2。
                    let marker_size = if marker_name == "," {
                        // matplotlib 像素点 marker：约 1 设备像素
                        1.0
                    } else if marker_name == "." {
                        // matplotlib 点 marker：直径 = 0.5 * markersize（point_size_reduction=0.5），
                        // 故半径 = 0.25 * markersize_px
                        let ms = markersize.unwrap_or(6.0_f64).max(0.01);
                        0.25 * ms * marker_scale
                    } else {
                        // markersize: None => matplotlib 默认 6
                        let ms = markersize.unwrap_or(6.0_f64).max(0.01);
                        let diameter_px = ms * marker_scale;
                        diameter_px / 2.0
                    };
                    let step = markevery
                        .as_deref()
                        .and_then(|s| s.parse::<usize>().ok())
                        .unwrap_or(1);
                    for (i, (xv, yv)) in x.iter().zip(y.iter()).enumerate() {
                        if i % step != 0 {
                            continue;
                        }
                        let txv = tx(*xv);
                        let tyv = ty(*yv) - y_half_px;
                        if txv.is_finite() && tyv.is_finite() {
                            draw_marker(
                                chart,
                                marker_name,
                                txv,
                                tyv,
                                marker_size,
                                face_rgb,
                                edge_rgb,
                                // P0-10：marker alpha 跟随线条（mpl：Line2D alpha 覆盖整线含标记）
                                *alpha,
                                0.0,
                            )
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("Failed to draw marker: {}", e))
                            })?;
                        }
                    }
                }
            }
            PlotElement::Scatter {
                x,
                y,
                s,
                c,
                marker,
                alpha,
                color_idx,
                edgecolor,
                linewidth,
                ..
            } => {
                let col = parse_color(c, *color_idx).unwrap_or(default_color(*color_idx));
                let rgb = to_plotters_color(col);
                let (edge_rgb, edge_w) =
                    resolve_marker_edge(edgecolor, *linewidth, rgb, marker_scale, *color_idx);
                // matplotlib: s 是 marker 面积 (points²)，故直径 = sqrt(s) points，
                // 像素直径 = sqrt(s) * marker_scale；draw_marker 的 size 是半径。
                // 2026-12-19：直径减 30% 后用户复测「原直径加 5%」——0.7→0.75
                // （注意非面积 s 换算——直径乘子直接 ×0.75）
                let size = (s.sqrt() * marker_scale / 2.0 * 0.75).max(1.0);
                for (&xv, &yv) in x.iter().zip(y.iter()) {
                    let txv = tx(xv);
                    let tyv = ty(yv);
                    if txv.is_finite() && tyv.is_finite() {
                        draw_marker(chart, marker, txv, tyv, size, rgb, edge_rgb, *alpha, edge_w)
                            .map_err(|e| {
                            PyRuntimeError::new_err(format!("Failed to draw scatter: {}", e))
                        })?;
                    }
                }
            }
            PlotElement::ScatterMulti {
                x,
                y,
                s_list,
                colors,
                marker,
                alpha,
                color_idx,
                edgecolor,
                linewidth,
                ..
            } => {
                if x.is_empty() || y.is_empty() {
                    continue;
                }
                // 逐点边缘解析的循环不变量外提：edgecolor 为具体颜色时对所有点相同，
                // 只算一次（省去逐点 to_ascii_lowercase 分配 + parse_color）。
                // edge_override=Some 表示固定描边色；None 表示描边色跟随各点填充色。
                let (edge_override, edge_w): (Option<RGBColor>, f64) = match edgecolor.as_deref() {
                    None => (None, 0.0),
                    Some(es) => {
                        let key = es.trim().to_ascii_lowercase();
                        if key.is_empty() || key == "face" || key == "none" {
                            (None, 0.0)
                        } else {
                            let lw_pt = (*linewidth).unwrap_or(1.5);
                            let w = (lw_pt * marker_scale).max(1.0);
                            match parse_color(es, *color_idx) {
                                Ok(cc) => (Some(to_plotters_color(cc)), w),
                                Err(_) => (None, w),
                            }
                        }
                    }
                };
                for (i, (&xv, &yv)) in x.iter().zip(y.iter()).enumerate() {
                    let txv = tx(xv);
                    let tyv = ty(yv);
                    if !txv.is_finite() || !tyv.is_finite() {
                        continue;
                    }
                    // 颜色已在构建时预解析：直接索引；无颜色或越界回退 default_color(color_idx)。
                    let col = colors
                        .as_ref()
                        .and_then(|cs| cs.get(i).copied())
                        .unwrap_or_else(|| default_color(*color_idx));
                    let rgb = to_plotters_color(col);
                    let edge_rgb = edge_override.unwrap_or(rgb);
                    let size = (s_list
                        .as_ref()
                        .and_then(|s| s.get(i).cloned())
                        // matplotlib 兼容默认：未指定 s → lines.markersize ** 2 = 36.0（D2，2026-12-05）
                        .unwrap_or(36.0)
                        .sqrt()
                        * marker_scale
                        / 2.0
                        // 2026-12-19：直径减 30% 后用户复测「原直径加 5%」——
                        // 0.7→0.75，与 Scatter 臂同款
                        * 0.75)
                        .max(1.0);
                    draw_marker(chart, marker, txv, tyv, size, rgb, edge_rgb, *alpha, edge_w)
                        .map_err(|e| {
                            PyRuntimeError::new_err(format!("Failed to draw scatter_multi: {}", e))
                        })?;
                }
            }
            PlotElement::Bar {
                x,
                height,
                widths,
                bottoms,
                bottom_explicit,
                edgecolors,
                linewidths,
                visible,
                colors,
                color_idx,
                ..
            } => {
                if *visible {
                    for (i, (&xv, &h)) in x.iter().zip(height.iter()).enumerate() {
                        let col = match colors.get(i) {
                            Some(s) if !s.is_empty() => parse_color(s, *color_idx + i)
                                .unwrap_or(default_color(*color_idx + i)),
                            _ => default_color(*color_idx),
                        };
                        let fill_style: ShapeStyle = to_plotters_color(col).filled();
                        // 第四批：逐柱描边（edgecolor 非空 = 显式描边——填充层上
                        // 叠加轮廓；默认空串 = 不描边，视觉零变化）
                        let stroke_style: Option<ShapeStyle> = edgecolors.get(i).and_then(|s| {
                            if s.is_empty() {
                                None
                            } else {
                                let ec = parse_color(s, *color_idx + i)
                                    .unwrap_or_else(|_| default_color(*color_idx + i));
                                Some(to_plotters_color(ec).stroke_width(
                                    (linewidths.get(i).copied().unwrap_or(1.0).round().max(1.0))
                                        as u32,
                                ))
                            }
                        });
                        let txv = tx(xv);
                        // 第四批：bottom 基线——显式 = bottoms[i]（无 sticky）；
                        // 默认 = P0-14 sticky 逻辑（零视觉变化）
                        let base = if *bottom_explicit {
                            bottoms.get(i).copied().unwrap_or(0.0)
                        } else {
                            0.0
                        };
                        let y0 = if *bottom_explicit {
                            ty(base)
                        } else if matches!(yscale, crate::figure::scale::AxisScale::Log { .. }) {
                            f64::NEG_INFINITY
                        } else {
                            0.0f64.max(y_min)
                        };
                        let th = ty(base + h); // 顶 = 基线 + 高度（默认 base=0 → ty(h) 兼容）
                        if txv.is_finite() && th.is_finite() {
                            let w = widths.get(i).copied().unwrap_or(0.8);
                            let corners = [(txv - w / 2.0, y0), (txv + w / 2.0, th)];
                            chart
                                .draw_series(std::iter::once(Rectangle::new(corners, fill_style)))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!("Failed to draw bar: {}", e))
                                })?;
                            if let Some(st) = &stroke_style {
                                chart
                                    .draw_series(std::iter::once(Rectangle::new(corners, *st)))
                                    .map_err(|e| {
                                        PyRuntimeError::new_err(format!(
                                            "Failed to draw bar edge: {}",
                                            e
                                        ))
                                    })?;
                            }
                        }
                    }
                }
            }
            PlotElement::BarH {
                y,
                width,
                heights,
                lefts,
                left_explicit,
                edgecolors,
                linewidths,
                visible,
                colors,
                color_idx,
                ..
            } => {
                if *visible {
                    for (i, (&yv, &wv)) in y.iter().zip(width.iter()).enumerate() {
                        let col = match colors.get(i) {
                            Some(s) if !s.is_empty() => parse_color(s, *color_idx + i)
                                .unwrap_or(default_color(*color_idx + i)),
                            _ => default_color(*color_idx),
                        };
                        let fill_style: ShapeStyle = to_plotters_color(col).filled();
                        // 第四批：逐柱描边（与 Bar 对称）
                        let stroke_style: Option<ShapeStyle> = edgecolors.get(i).and_then(|s| {
                            if s.is_empty() {
                                None
                            } else {
                                let ec = parse_color(s, *color_idx + i)
                                    .unwrap_or_else(|_| default_color(*color_idx + i));
                                Some(to_plotters_color(ec).stroke_width(
                                    (linewidths.get(i).copied().unwrap_or(1.0).round().max(1.0))
                                        as u32,
                                ))
                            }
                        });
                        // 第四批：起点——显式 = lefts[i]；默认 = 0（sticky 基线
                        // x——视觉零变化）
                        let x0_data = if *left_explicit {
                            lefts.get(i).copied().unwrap_or(0.0)
                        } else {
                            0.0
                        };
                        let h = heights.get(i).copied().unwrap_or(0.8);
                        let tyv = ty(yv);
                        // mpl：left..left+width（默认 x0=0 → tx(wv) 兼容）
                        let tx0 = tx(x0_data);
                        let tx1 = tx(x0_data + wv);
                        let bar_y0 = tyv - h / 2.0;
                        let bar_y1 = tyv + h / 2.0;
                        let corners = [(tx0, bar_y0), (tx1, bar_y1)];
                        chart
                            .draw_series(std::iter::once(Rectangle::new(corners, fill_style)))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("Failed to draw barh: {}", e))
                            })?;
                        if let Some(st) = &stroke_style {
                            chart
                                .draw_series(std::iter::once(Rectangle::new(corners, *st)))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!(
                                        "Failed to draw barh edge: {}",
                                        e
                                    ))
                                })?;
                        }
                    }
                }
            }
            PlotElement::Hist {
                bars,
                outlines,
                histtype,
                orientation,
                alpha,
                colors,
                color_idx,
                label: _,
            } => {
                let is_horizontal = orientation == "horizontal";
                // 将 (分箱位置轴, 计数轴) 映射到数据坐标 (x, y)，竖直时 pos->x,val->y，
                // 水平时交换；并套用各轴的 log 变换。
                let to_xy = |pos: f64, val: f64| -> (f64, f64) {
                    if is_horizontal {
                        (tx(val), ty(pos))
                    } else {
                        (tx(pos), ty(val))
                    }
                };
                let is_step = histtype == "step" || histtype == "stepfilled";
                let draw_fill = histtype != "step";
                let n_datasets = bars.len().max(outlines.len());
                for di in 0..n_datasets {
                    let col_str = colors.get(di).map(|s| s.as_str()).unwrap_or("");
                    let col = parse_color(col_str, *color_idx + di)
                        .unwrap_or(default_color(*color_idx + di));
                    let rgb = to_plotters_color(col);
                    let fill_style: ShapeStyle = rgb.mix(*alpha).filled();

                    // 柱（填充 patch，zorder=1）→ 网格下方
                    if layer == GridLayer::BelowGrid
                        && draw_fill
                        && let Some(ds_bars) = bars.get(di)
                    {
                        for &(pl, pr, vb, vt) in ds_bars {
                            if (vt - vb).abs() < 1e-12 {
                                continue;
                            }
                            let c1 = to_xy(pl, vb);
                            let c2 = to_xy(pr, vt);
                            chart
                                .draw_series(std::iter::once(Rectangle::new([c1, c2], fill_style)))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!("Failed to draw hist: {}", e))
                                })?;
                        }
                    }

                    // step 轮廓（Line2D，zorder=2）→ 网格上方
                    if layer == GridLayer::AboveGrid
                        && is_step
                        && let Some(pts) = outlines.get(di)
                    {
                        let mapped: Vec<(f64, f64)> =
                            pts.iter().map(|&(p, v)| to_xy(p, v)).collect();
                        let lw_px = (1.5 * font_scale).max(1.0).round() as u32;
                        let stroke_w = (lw_px as i32 - 1).max(1) as u32;
                        let outline_style = rgb.stroke_width(stroke_w);
                        chart
                            .draw_series(std::iter::once(PathElement::new(mapped, outline_style)))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!(
                                    "Failed to draw hist outline: {}",
                                    e
                                ))
                            })?;
                    }
                }
            }
            PlotElement::Violin {
                data,
                positions,
                widths,
                showmeans,
                showmedians,
                showextrema,
                quantiles,
                bw_method,
                vert,
                colors,
                alpha: _,
                color_idx,
                label: _,
                points,
            } => {
                let _n_datasets = data.len();
                let is_vertical = *vert;

                let to_xy = |pos: f64, val: f64| -> (f64, f64) {
                    if is_vertical {
                        (tx(pos), ty(val))
                    } else {
                        (tx(val), ty(pos))
                    }
                };

                let col_str = colors.first().map(|s| s.as_str()).unwrap_or("");
                let col = parse_color(col_str, *color_idx).unwrap_or(default_color(*color_idx));
                let rgb = to_plotters_color(col);
                let fill_style: ShapeStyle = rgb.mix(0.6).filled();
                let stroke_style = rgb.stroke_width(1);

                for (di, dataset) in data.iter().enumerate() {
                    if dataset.is_empty() {
                        continue;
                    }

                    let pos = *positions.get(di).unwrap_or(&(di as f64));
                    let width = *widths.get(di).unwrap_or(&0.5) * 0.5;

                    let mean_val: f64 = dataset.iter().sum::<f64>() / dataset.len() as f64;
                    // bw_method 因子参与高斯核带宽（std×factor——mpl bw_method
                    // 标量语义；1.0 = 默认现状零变化）
                    let std_val = {
                        let variance: f64 =
                            dataset.iter().map(|&x| (x - mean_val).powi(2)).sum::<f64>()
                                / dataset.len() as f64;
                        variance.sqrt() * bw_method
                    };

                    let min_val = *dataset
                        .iter()
                        .min_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal))
                        .unwrap();
                    let max_val = *dataset
                        .iter()
                        .max_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal))
                        .unwrap();

                    let median_val = {
                        let mut sorted = dataset.clone();
                        sorted
                            .sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
                        let n = sorted.len();
                        if n % 2 == 0 {
                            (sorted[n / 2 - 1] + sorted[n / 2]) / 2.0
                        } else {
                            sorted[n / 2]
                        }
                    };

                    let num_points = *points;
                    let y_min_plot = min_val;
                    let y_max_plot = max_val;
                    let y_range = y_max_plot - y_min_plot;
                    let dy = y_range / (num_points - 1) as f64;

                    // 预计算所有 KDE 值，避免 O(N²) 的重复计算
                    let norm_factor =
                        dataset.len() as f64 * std_val * (2.0 * std::f64::consts::PI).sqrt();
                    let mut kde_vals: Vec<f64> = Vec::with_capacity(num_points);
                    let mut max_kde_raw = 0.0_f64;
                    for i in 0..num_points {
                        let y_val = y_min_plot + i as f64 * dy;
                        let raw = dataset
                            .iter()
                            .map(|&x| (-0.5 * ((x - y_val) / std_val).powi(2)).exp())
                            .sum::<f64>();
                        kde_vals.push(raw);
                        if raw > max_kde_raw {
                            max_kde_raw = raw;
                        }
                    }
                    let max_kde = if max_kde_raw > 0.0 {
                        max_kde_raw / norm_factor
                    } else {
                        1.0
                    };

                    let mut left_pts: Vec<(f64, f64)> = Vec::with_capacity(num_points);
                    let mut right_pts: Vec<(f64, f64)> = Vec::with_capacity(num_points);

                    for (i, &raw) in kde_vals.iter().enumerate() {
                        let y_val = y_min_plot + i as f64 * dy;
                        let kde_val = raw / norm_factor;
                        let scaled_width = if max_kde > 0.0 {
                            (kde_val / max_kde) * width
                        } else {
                            0.0
                        };

                        let (x_left, x_right) = (pos - scaled_width, pos + scaled_width);

                        left_pts.push(to_xy(x_left, y_val));
                        right_pts.push(to_xy(x_right, y_val));
                    }

                    let mut fill_pts = left_pts.clone();
                    fill_pts.extend(right_pts.iter().rev());

                    if layer == GridLayer::AboveGrid {
                        chart
                            .draw_series(std::iter::once(Polygon::new(fill_pts, fill_style)))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!(
                                    "Failed to draw violin fill: {}",
                                    e
                                ))
                            })?;

                        if *showextrema {
                            let line_pts = vec![to_xy(pos, min_val), to_xy(pos, max_val)];
                            chart
                                .draw_series(std::iter::once(PathElement::new(
                                    line_pts,
                                    stroke_style,
                                )))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!(
                                        "Failed to draw violin extrema: {}",
                                        e
                                    ))
                                })?;
                        }

                        if *showmedians {
                            let half_width = width * 0.2;
                            let (x1, x2) = (pos - half_width, pos + half_width);
                            let median_line = vec![to_xy(x1, median_val), to_xy(x2, median_val)];
                            let median_style = rgb.stroke_width(2);
                            chart
                                .draw_series(std::iter::once(PathElement::new(
                                    median_line,
                                    median_style,
                                )))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!(
                                        "Failed to draw violin median: {}",
                                        e
                                    ))
                                })?;
                        }

                        if *showmeans {
                            let half_width = width * 0.3;
                            let (x1, x2) = (pos - half_width, pos + half_width);
                            let mean_line = vec![to_xy(x1, mean_val), to_xy(x2, mean_val)];
                            let mean_style = rgb.stroke_width(2);
                            chart
                                .draw_series(std::iter::once(PathElement::new(
                                    mean_line, mean_style,
                                )))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!(
                                        "Failed to draw violin mean: {}",
                                        e
                                    ))
                                })?;
                        }

                        // quantiles 分位线（ mpl violinplot quantiles=[...] 语义：
                        // 每个分位数一条横线——排序后线性插值（np.percentile 默认
                        // 'linear' 同款）；线宽 1.5、颜色随箱体（mpl Quantiles 子集）
                        if !quantiles.is_empty() {
                            let mut sorted = dataset.clone();
                            sorted.sort_by(|a, b| {
                                a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal)
                            });
                            let n = sorted.len();
                            let q_style = rgb.stroke_width(1);
                            for &q in quantiles.iter() {
                                // linear 插值：h = q×(n-1)；lo=floor(h)、frac=h-lo
                                let h = q * (n.saturating_sub(1)) as f64;
                                let lo = (h.floor() as usize).min(n - 1);
                                let hi = (lo + 1).min(n - 1);
                                let frac = h - h.floor();
                                let q_val = sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
                                let half_width = width * 0.5;
                                let (x1, x2) = (pos - half_width, pos + half_width);
                                let q_line = vec![to_xy(x1, q_val), to_xy(x2, q_val)];
                                chart
                                    .draw_series(std::iter::once(PathElement::new(q_line, q_style)))
                                    .map_err(|e| {
                                        PyRuntimeError::new_err(format!(
                                            "Failed to draw violin quantile: {}",
                                            e
                                        ))
                                    })?;
                            }
                        }
                    }
                }
            }
            PlotElement::Image {
                pixels,
                img_w,
                img_h,
                alpha,
                interpolation,
                raw: _,
                extent,
            } => {
                let (img_w, img_h) = (*img_w, *img_h);
                if img_w == 0 || img_h == 0 {
                    continue;
                }
                if interpolation == "nearest" {
                    if bitmap {
                        // 位图后端：按绘图区分辨率逐输出像素取最近源 cell，
                        // 开销与输出面积成正比（而非源像素数），大图快很多。
                        render_image_nearest_bitmap(
                            chart, pixels, img_w, img_h, *alpha, x_min, x_max, y_min, y_max,
                            *extent,
                        )?;
                    } else {
                        // SVG 后端：每个源 cell 画一个矩形，块状、有明显分界线。
                        // extent 映射：cell (c,r) 的索引空间角点逆映射回数据空间
                        //（None → 恒等，零变化）——与 render_image_smooth SVG 分支同构。
                        let (ex0, ex_span, ey0, ey_span) = match *extent {
                            Some((a, b, c, d)) => (a, (b - a), c, (d - c)),
                            None => (0.0, img_w as f64, 0.0, img_h as f64),
                        };
                        for r in 0..img_h {
                            let row_base = r * img_w;
                            for c in 0..img_w {
                                let (pr, pg, pb) = pixels[row_base + c];
                                let style = plotters::style::RGBAColor(pr, pg, pb, *alpha).filled();
                                let x0 = ex0 + c as f64 / img_w as f64 * ex_span;
                                let x1 = ex0 + (c + 1) as f64 / img_w as f64 * ex_span;
                                let y0 = ey0 + r as f64 / img_h as f64 * ey_span;
                                let y1 = ey0 + (r + 1) as f64 / img_h as f64 * ey_span;
                                chart
                                    .draw_series(std::iter::once(Rectangle::new(
                                        [(x0, y0), (x1, y1)],
                                        style,
                                    )))
                                    .map_err(|e| {
                                        PyRuntimeError::new_err(format!(
                                            "Failed to draw image: {}",
                                            e
                                        ))
                                    })?;
                            }
                        }
                    }
                } else {
                    // 平滑插值：bilinear 仅双线性，其余（bicubic/lanczos 等）用双三次。
                    let bicubic = interpolation != "bilinear";
                    render_image_smooth(
                        chart, pixels, img_w, img_h, *alpha, bicubic, bitmap, x_min, x_max, y_min,
                        y_max, *extent,
                    )?;
                }
            }
            PlotElement::HLine {
                y,
                x_min: seg_x0,
                x_max: seg_x1,
                x_frac,
                color,
                linewidth,
                color_idx,
                alpha,
                ..
            } => {
                let tyv = ty(*y);
                if !tyv.is_finite() {
                    continue;
                }
                let col = parse_color(color, *color_idx).unwrap_or(RgbColor(0, 0, 0));
                // 端点：x_frac（第十批——mpl axhline xmin/xmax axes
                // fraction——渲染期 against bounds 解析——draw-time 语义）
                // 优先；数据端点（Some）→ tx 变换；None = 全幅（axhline
                // 现状）；log 轴非正端点 → mask 跳过（与 rsplotlib log 语义
                // 一致；mpl 默认 nonpositive='clip' 为 clip 到轴底）
                let (cx0, cx1) = match (x_frac, seg_x0, seg_x1) {
                    (Some((f0, f1)), _, _) => {
                        (x_min + f0 * (x_max - x_min), x_min + f1 * (x_max - x_min))
                    }
                    (_, Some(x0), Some(x1)) => {
                        let (tx0, tx1) = (tx(*x0), tx(*x1));
                        if !tx0.is_finite() || !tx1.is_finite() {
                            continue;
                        }
                        (tx0, tx1)
                    }
                    _ => (x_min, x_max),
                };
                draw_single_line_alpha(
                    chart, cx0, tyv, cx1, tyv, col, *linewidth, font_scale, *alpha,
                )?;
            }
            PlotElement::VLine {
                x,
                y_min: seg_y0,
                y_max: seg_y1,
                y_frac,
                color,
                linewidth,
                color_idx,
                alpha,
                ..
            } => {
                let txv = tx(*x);
                if !txv.is_finite() {
                    continue;
                }
                let col = parse_color(color, *color_idx).unwrap_or(RgbColor(0, 0, 0));
                // 端点语义同 HLine（y_frac（第十批）优先；数据端点 ty 变换；
                // None = 全幅 axvline 现状）
                let (cy0, cy1) = match (y_frac, seg_y0, seg_y1) {
                    (Some((f0, f1)), _, _) => {
                        (y_min + f0 * (y_max - y_min), y_min + f1 * (y_max - y_min))
                    }
                    (_, Some(y0), Some(y1)) => {
                        let (ty0, ty1) = (ty(*y0), ty(*y1));
                        if !ty0.is_finite() || !ty1.is_finite() {
                            continue;
                        }
                        (ty0, ty1)
                    }
                    _ => (y_min, y_max),
                };
                draw_single_line_alpha(
                    chart, txv, cy0, txv, cy1, col, *linewidth, font_scale, *alpha,
                )?;
            }
            PlotElement::HSpan {
                y1,
                y2,
                color,
                alpha,
                label: _,
            } => {
                let ty1 = ty(*y1);
                let ty2 = ty(*y2);
                if !ty1.is_finite() || !ty2.is_finite() {
                    continue;
                }
                let col = parse_color(color, 0).unwrap_or(RgbColor(128, 128, 128));
                let rgb = to_plotters_color(col);
                let top = ty1.max(ty2);
                let bottom = ty1.min(ty2);
                chart
                    .draw_series(std::iter::once(Rectangle::new(
                        [(x_min, bottom), (x_max, top)],
                        rgb.mix(*alpha).filled(),
                    )))
                    .map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to draw axhspan: {}", e))
                    })?;
            }
            PlotElement::VSpan {
                x1,
                x2,
                color,
                alpha,
                label: _,
            } => {
                let tx1 = tx(*x1);
                let tx2 = tx(*x2);
                if !tx1.is_finite() || !tx2.is_finite() {
                    continue;
                }
                let col = parse_color(color, 0).unwrap_or(RgbColor(128, 128, 128));
                let rgb = to_plotters_color(col);
                let left = tx1.min(tx2);
                let right = tx1.max(tx2);
                chart
                    .draw_series(std::iter::once(Rectangle::new(
                        [(left, y_min), (right, y_max)],
                        rgb.mix(*alpha).filled(),
                    )))
                    .map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to draw axvspan: {}", e))
                    })?;
            }
            PlotElement::AxLine {
                xy1,
                xy2,
                slope,
                color,
                linestyle,
                linewidth,
            } => {
                let col = parse_color(color, 0).unwrap_or(RgbColor(0, 0, 0));
                let tx1 = tx(xy1.0);
                let ty1 = ty(xy1.1);
                // 方向第二点：两点形式用给定点；slope 形式合成 (x1+1,
                // y1+slope)——无限线几何下线上任意第二点等价（slope 入口
                // 已校验仅线性尺度，tx/ty 为恒等，数据空间斜率=图表空间斜率）
                let (tx2, ty2) = match (*xy2, *slope) {
                    (Some((x, y)), _) => (tx(x), ty(y)),
                    (None, Some(s)) => {
                        let (px, py) = (xy1.0 + 1.0, xy1.1 + s);
                        (tx(px), ty(py))
                    }
                    // 入口校验保证「恰一其一」，此臂不可达
                    (None, None) => continue,
                };
                if !(tx1.is_finite() && ty1.is_finite() && tx2.is_finite() && ty2.is_finite()) {
                    continue;
                }
                // mpl axline 语义：无限长直线——图表空间延伸后裁剪到绘图区
                //（原两点有限段在数据范围宽于定义点时是偏差；"on the
                // screen" = 变换后图表空间延伸，两点形式在非线性尺度下
                // 与 mpl "regardless of the x and y scales" 一致）
                let rx0 = x_min.min(x_max);
                let rx1 = x_min.max(x_max);
                let ry0 = y_min.min(y_max);
                let ry1 = y_min.max(y_max);
                if let Some(((cx0, cy0), (cx1, cy1))) =
                    clip_infinite_line_to_rect((tx1, ty1), (tx2, ty2), (rx0, rx1, ry0, ry1))
                {
                    // 第十五批：linestyle dash 接线（旧 `let _ = linestyle`
                    // 显式丢弃——字段已存但渲染恒实线）——named 图案值与
                    // Line 臂完全一致（同串同外观）+ "dashes=" 编码
                    // （parse_dash_encoding 同文件）；直线单段切分
                    // （compute_dash_segments 与 Line 同款）+ 逐段
                    // draw_single_line——round 端帽微渗可接受（dash_capstyle
                    // butt 语义——记录）；SVG 亦切分（直线单段相位一致——
                    // 无需注入机制——记录）；"-"/未知 → 实线照旧（字节级
                    // 守卫）。
                    let (pw_d, ph_d) = {
                        let dim = chart.plotting_area().dim_in_pixel();
                        (dim.0 as f64, dim.1 as f64)
                    };
                    let xpp = if pw_d > 0.0 {
                        (x_max - x_min) / pw_d
                    } else {
                        1.0
                    };
                    let ypp = if ph_d > 0.0 {
                        (y_max - y_min) / ph_d
                    } else {
                        1.0
                    };
                    let ds = linewidth.max(0.1) * font_scale;
                    let (dash_pat, dash_off): (Option<Vec<(f64, bool)>>, f64) =
                        if let Some(rest) = linestyle.strip_prefix("dashes=") {
                            match parse_dash_encoding(rest, ds) {
                                Some((off, pat)) => (Some(pat), off),
                                None => (None, 0.0),
                            }
                        } else {
                            let p = match linestyle.as_str() {
                                // 2026-12-19：dash/gap 各短 30%（用户「linestyle='--' 线短 30%，空白也短 30%」——
                                // 3.7/3.2 → 2.59/2.24；四处同表定义统一，Line/Patch/step 臂外观一致）
                                "--" => Some(vec![(2.59 * ds, true), (2.24 * ds, false)]),
                                ":" => Some(vec![(1.0 * ds, true), (1.65 * ds, false)]),
                                "-." => Some(vec![
                                    (6.4 * ds, true),
                                    (1.6 * ds, false),
                                    (1.0 * ds, true),
                                    (1.6 * ds, false),
                                ]),
                                _ => None,
                            };
                            (p, 0.0)
                        };
                    if let Some(pat) = &dash_pat {
                        let dashes = compute_dash_segments(
                            &[(cx0, cy0), (cx1, cy1)],
                            pat,
                            xpp,
                            ypp,
                            dash_off,
                        );
                        for d in &dashes {
                            if d.len() >= 2 {
                                draw_single_line(
                                    chart, d[0].0, d[0].1, d[1].0, d[1].1, col, *linewidth,
                                    font_scale,
                                )?;
                            }
                        }
                    } else {
                        draw_single_line(chart, cx0, cy0, cx1, cy1, col, *linewidth, font_scale)?;
                    }
                }
            }
            PlotElement::Patch {
                vertices,
                closed,
                face,
                edge,
                linewidth,
                alpha,
                linestyle,
                hatch,
                clip_on: _, // Patch 臂 clip_on 门控预留（plotters 天然裁剪——子集记录）
                clip_path,
            } => {
                if vertices.len() < 2 {
                    continue;
                }
                // 2026-12-31：clip_path 自定义路径裁剪（mpl Artist.set_clip_path
                // 语义子集）——数据坐标空间 Sutherland-Hodgman 裁剪到 clip 多边形
                // 内（越界部分剔除）。None = 无裁剪（既有路径零变化）。数据空间
                // 应用（tx/ty 前——与 mpl clip_path 数据坐标语义一致）。
                let clipped_vertices: Vec<(f64, f64)> = match clip_path.as_ref() {
                    Some(cp) if cp.len() >= 3 => sutherland_hodgman_clip(vertices, cp),
                    _ => vertices.clone(),
                };
                // 对数轴变换与其他元素一致；非有限顶点（如负数取 log）跳过
                let pts: Vec<(f64, f64)> = clipped_vertices
                    .iter()
                    .map(|(vx, vy)| (tx(*vx), ty(*vy)))
                    .filter(|(px, py)| px.is_finite() && py.is_finite())
                    .collect();
                if pts.len() < 2 {
                    continue;
                }
                // 填充：plotters Polygon（与 pie 扇区填充同原语）；alpha 混合。
                // fill-only（无 edge）时聚合到批量缓冲，一次 draw_series 绘制；
                // 带 edge 时先 flush 缓冲再走原路径（保持填充/描边的绘制顺序）。
                // P2.9 hatch：hatch 存在时填充走逐元素路径（聚合缓冲不兼容
                // hatch 线——填充色 + hatch 线需同一元素连续绘制）。
                let has_hatch = !hatch.is_empty();
                if let Some(f) = face {
                    let rgb = to_plotters_color(*f);
                    if edge.is_none() && !has_hatch {
                        pending.push(Polygon::new(pts.clone(), rgb.mix(*alpha).filled()));
                        continue;
                    }
                    chart
                        .draw_series(std::iter::once(Polygon::new(
                            pts.clone(),
                            rgb.mix(*alpha).filled(),
                        )))
                        .map_err(|e| {
                            PyRuntimeError::new_err(format!("Failed to draw patch fill: {}", e))
                        })?;
                }
                // P2.9 hatch 填充图案（2026-12-30）：mpl Patch hatch 语义子集——
                // 平行线族按角度铺满多边形（Sutherland-Hodgman 裁剪）。填充色
                // 之下/之上绘制 hatch 线（mpl 默认 hatch 色随 facecolor 加深——
                // 子集：hatch 线色 = edge 色，无 edge 时 face 色加深 30%）。
                // mpl 语义：hatch 属填充图案——fill=False（face=None）时不绘制
                //（此前 has_hatch 未查 face——fill=False 仍画 hatch 覆盖未填充区）。
                if has_hatch && face.is_some() {
                    let hatch_color = if let Some(e) = edge {
                        to_plotters_color(*e)
                    } else if let Some(f) = face {
                        // mpl 默认：hatch 色 = facecolor 加深（_hatch_color 语义子集）
                        let rgb = to_plotters_color(*f);
                        plotters::style::RGBColor(
                            (rgb.0 as f32 * 0.7) as u8,
                            (rgb.1 as f32 * 0.7) as u8,
                            (rgb.2 as f32 * 0.7) as u8,
                        )
                    } else {
                        plotters::style::RGBColor(0, 0, 0)
                    };
                    draw_hatch_lines(
                        chart,
                        &pts,
                        *closed,
                        hatch,
                        &hatch_color,
                        *alpha,
                        bitmap,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        font_scale,
                    )?;
                }
                // 描边：2026-12-19 item 4+5 重写——此前逐边 draw_single_line
                // （plotters 原生粗线，短边 Z 形/星形/粗细不均——Circle 100 段
                // 多边形每段短斜线尤甚）+ linestyle 字段被忽略恒实线。现统一
                // 走 Line 臂同款高质量路径：闭合多边形拼成单条 closed polyline
                // → render_polyline（位图 AA 等宽 / SVG 原生描边）；linestyle
                // '--'/':'/'-.'/'dashes=' → compute_dash_segments 逐段切分
                // （图案与 Line 臂完全一致——同串同外观）。
                if let Some(e) = edge {
                    let rgb_e = to_plotters_color(*e);
                    let lw_px = ((*linewidth) * font_scale).max(1.0).round() as u32;
                    let width_px = (lw_px as i32 - 1).max(1) as f64;
                    // 闭合 → 首尾拼接成单条 polyline（render_polyline 不自动闭合）
                    let outline: Vec<(f64, f64)> = if *closed && pts.len() >= 3 {
                        let mut v = pts.clone();
                        v.push(pts[0]);
                        v
                    } else {
                        pts.clone()
                    };
                    // dash 图案解析（Line 臂 1821-1843 同款——named + dashes= 编码）
                    let (pw_d, ph_d) = {
                        let dim = chart.plotting_area().dim_in_pixel();
                        (dim.0 as f64, dim.1 as f64)
                    };
                    let x_per_pix = if pw_d > 0.0 {
                        (x_max - x_min) / pw_d
                    } else {
                        1.0
                    };
                    let y_per_pix = if ph_d > 0.0 {
                        (y_max - y_min) / ph_d
                    } else {
                        1.0
                    };
                    let lw_nominal = (*linewidth).max(0.1);
                    let ds = lw_nominal * font_scale;
                    let (dash_pattern, dash_offset_px): (Option<Vec<(f64, bool)>>, f64) =
                        if let Some(rest) = linestyle.strip_prefix("dashes=") {
                            match parse_dash_encoding(rest, ds) {
                                Some((off, pat)) => (Some(pat), off),
                                None => (None, 0.0),
                            }
                        } else {
                            let p = match linestyle.as_str() {
                                // 2026-12-19：dash/gap 各短 30%（用户「linestyle='--' 线短 30%，空白也短 30%」——
                                // 3.7/3.2 → 2.59/2.24；四处同表定义统一，Line/Patch/step 臂外观一致）
                                "--" => Some(vec![(2.59 * ds, true), (2.24 * ds, false)]),
                                ":" => Some(vec![(1.0 * ds, true), (1.65 * ds, false)]),
                                "-." => Some(vec![
                                    (6.4 * ds, true),
                                    (1.6 * ds, false),
                                    (1.0 * ds, true),
                                    (1.6 * ds, false),
                                ]),
                                _ => None,
                            };
                            (p, 0.0)
                        };
                    if let Some(pattern) = &dash_pattern {
                        if bitmap {
                            // 位图：按像素图案切分逐段 AA 渲染（butt 端帽——
                            // matplotlib 默认 dash_capstyle）
                            let dashes = compute_dash_segments(
                                &outline,
                                pattern,
                                x_per_pix,
                                y_per_pix,
                                dash_offset_px,
                            );
                            for dash in &dashes {
                                render_polyline(
                                    chart, dash, &rgb_e, width_px, "butt", bitmap, x_min, x_max,
                                    y_min, y_max, *alpha,
                                )?;
                            }
                        } else {
                            // SVG：整条连续 polyline + stroke-dasharray 注入
                            // （Line 臂 1863-1885 同款机制）
                            render_polyline(
                                chart, &outline, &rgb_e, width_px, "butt", bitmap, x_min, x_max,
                                y_min, y_max, *alpha,
                            )?;
                            let (x0, y0) = chart.backend_coord(&outline[0]);
                            let color_hex =
                                format!("#{:02X}{:02X}{:02X}", rgb_e.0, rgb_e.1, rgb_e.2);
                            let dasharray = pattern
                                .iter()
                                .map(|(len, _)| format!("{:.2}", len))
                                .collect::<Vec<_>>()
                                .join(",");
                            push_svg_dash_inject(color_hex, x0, y0, dasharray);
                        }
                    } else {
                        // 实线：AA 等宽 polyline（item 4——消逐边短斜线粗细不均）
                        render_polyline(
                            chart, &outline, &rgb_e, width_px, "round", bitmap, x_min, x_max,
                            y_min, y_max, *alpha,
                        )?;
                    }
                }
            }
            PlotElement::Pie {
                x,
                labels,
                colors,
                autopct_labels,
                startangle,
                explode,
                radius,
                center,
                counterclock,
                pctdistance,
                labeldistance,
                wedge_visible,
            } => {
                let total: f64 = x.iter().sum();
                if total <= 0.0 {
                    continue;
                }
                // 使饼图呈正圆：按绘图区像素宽高比压缩 x/y 数据半径，
                // 让单位圆在两个方向上映射到相同的像素半径（等效 matplotlib 的 aspect='equal'）。
                let (pw, ph) = chart.plotting_area().dim_in_pixel();
                let px_per_x = if x_max > x_min {
                    pw as f64 / (x_max - x_min)
                } else {
                    1.0
                };
                let px_per_y = if y_max > y_min {
                    ph as f64 / (y_max - y_min)
                } else {
                    1.0
                };
                let s = px_per_x.min(px_per_y);
                let sx = if px_per_x > 0.0 { s / px_per_x } else { 1.0 };
                let sy = if px_per_y > 0.0 { s / px_per_y } else { 1.0 };
                // 第五批：counterclock（mpl counterclock——false = 顺时针）；
                // center 数据坐标平移；radius 整体比例。
                let dir = if *counterclock { 1.0 } else { -1.0 };
                let (cx, cy) = *center;
                let mut current_angle = startangle.to_radians();
                for (i, &val) in x.iter().enumerate() {
                    if val <= 0.0 {
                        continue;
                    }
                    let angle = (val / total) * 360.0_f64;
                    let angle_rad = angle.to_radians();
                    let end_angle = current_angle + dir * angle_rad;
                    let mid_angle = current_angle + dir * angle_rad / 2.0;
                    // explode：沿扇形中线方向向外偏移 explode[i] 倍半径（mpl
                    // explode = radius 的分数——第五批随 radius 比例）；center
                    // 数据坐标平移。
                    let exp = explode.get(i).copied().unwrap_or(0.0);
                    let eox = mid_angle.cos() * exp * radius * sx;
                    let eoy = mid_angle.sin() * exp * radius * sy;
                    let wx = cx + eox; // wedge 中心（含 explode 偏移）
                    let wy = cy + eoy;
                    // colors 恒满长度 vec：空串 = 未设置——parse_color("") 宽松
                    // 回退 default_color(i)，与原 None 分支视觉相同。
                    let col = to_plotters_color(
                        parse_color(colors.get(i).map(|s| s.as_str()).unwrap_or(""), i)
                            .unwrap_or(default_color(i)),
                    );
                    // 逐 wedge 可见（第五批）：false 跳过多边形——label/autopct
                    // 为独立艺术家（mpl 语义）仍绘制。
                    if wedge_visible.get(i).copied().unwrap_or(true) {
                        let steps = ((angle_rad / 0.05).ceil() as usize).max(3);
                        let mut vertices = vec![(wx, wy)];
                        for j in 0..=steps {
                            let a = current_angle + dir * (j as f64 / steps as f64) * angle_rad;
                            vertices.push((wx + a.cos() * radius * sx, wy + a.sin() * radius * sy));
                        }
                        chart
                            .draw_series(std::iter::once(Polygon::new(
                                vertices,
                                col.mix(0.85).filled(),
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("Failed to draw pie: {}", e))
                            })?;
                    }
                    if let Some(lbls) = labels
                        && let Some(l) = lbls.get(i)
                    {
                        // 第五批：labeldistance × radius（默认 1.3×1 与现状
                        // 相同）；锚点 = wedge 中心（含 explode + center）。
                        let label_r = labeldistance * radius;
                        let lx = mid_angle.cos() * label_r * sx + wx;
                        let ly = mid_angle.sin() * label_r * sy + wy;
                        // 使用 BLACK 让 font.color() 返回 TextStyle，再 .pos() 调整锚点
                        let pie_family = font_stack::select_family(l);
                        let pie_label_style: TextStyle = FontDesc::from((
                            pie_family.as_str(),
                            scale_font(12.0 * DEFAULT_FONT_SCALE, font_scale),
                        ))
                        .color(&BLACK)
                        .pos(Pos::new(HPos::Center, VPos::Center));
                        chart
                            .draw_series(std::iter::once(plotters::element::Text::new(
                                l.to_string(),
                                (lx, ly),
                                pie_label_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("Failed to draw pie label: {}", e))
                            })?;
                    }
                    // 第五批：autopct 预计算字符串（格式串启发式 / callable(pct)
                    // ——创建期计算，PieTextHandle set_text 可写）；pctdistance ×
                    // radius 径向位置（默认 0.7×1 与现状相同）。
                    if let Some(al) = autopct_labels
                        && let Some(text) = al.get(i)
                    {
                        let text_r = pctdistance * radius;
                        let tx = mid_angle.cos() * text_r * sx + wx;
                        let ty = mid_angle.sin() * text_r * sy + wy;
                        let autopct_family = font_stack::select_family(text);
                        let autopct_style: TextStyle = FontDesc::from((
                            autopct_family.as_str(),
                            scale_font(11.0 * DEFAULT_FONT_SCALE, font_scale),
                        ))
                        .color(&BLACK)
                        .pos(Pos::new(HPos::Center, VPos::Center));
                        chart
                            .draw_series(std::iter::once(plotters::element::Text::new(
                                text.clone(),
                                (tx, ty),
                                autopct_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("Failed to draw autopct: {}", e))
                            })?;
                    }
                    current_angle = end_angle;
                }
            }
            PlotElement::FillBetween {
                x,
                y1,
                y2,
                color,
                alpha,
                horizontal,
                ..
            } => {
                let col = parse_color(color, 0).unwrap_or(RgbColor(0, 128, 0));
                let rgb = to_plotters_color(col);
                if x.len() != y1.len() || x.is_empty() {
                    continue;
                }
                let mut points: Vec<(f64, f64)> = Vec::with_capacity(x.len() * 2);
                if *horizontal {
                    for (&yv, &xv) in x.iter().zip(y1.iter()) {
                        let txv = tx(xv);
                        let tyv = ty(yv);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                    for i in (0..x.len()).rev() {
                        let yv = x[i];
                        let xv = if i < y2.len() { y2[i] } else { 0.0 };
                        let txv = tx(xv);
                        let tyv = ty(yv);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                } else {
                    for (&xv, &yv) in x.iter().zip(y1.iter()) {
                        let txv = tx(xv);
                        let tyv = ty(yv);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                    for i in (0..x.len()).rev() {
                        let y2v = if i < y2.len() { y2[i] } else { 0.0 };
                        let txv = tx(x[i]);
                        let tyv = ty(y2v);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                }
                if points.len() < 3 {
                    continue;
                }
                chart
                    .draw_series(std::iter::once(Polygon::new(
                        points,
                        rgb.mix(*alpha).filled(),
                    )))
                    .map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to draw fill_between: {}", e))
                    })?;
            }
            PlotElement::Stack {
                x,
                y_series,
                colors,
                alpha,
                ..
            } => {
                if x.is_empty() || y_series.is_empty() {
                    continue;
                }
                // 计算累加值：从最底层开始绘制
                let mut cumulative: Vec<f64> = vec![0.0; x.len()];
                for (si, series) in y_series.iter().enumerate() {
                    let color_str = colors
                        .as_ref()
                        .and_then(|c| c.get(si).cloned())
                        .unwrap_or_default();
                    let col = parse_color(&color_str, 0).unwrap_or(default_color(si));
                    let rgb = to_plotters_color(col);
                    // 构造当前层的上下边界点
                    let mut points: Vec<(f64, f64)> = Vec::with_capacity(x.len() * 2);
                    for (i, &xv) in x.iter().enumerate() {
                        let upper = if i < series.len() {
                            cumulative[i] + series[i]
                        } else {
                            cumulative[i]
                        };
                        let txv = tx(xv);
                        let tyv = ty(upper);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                    for i in (0..x.len()).rev() {
                        let txv = tx(x[i]);
                        let tyv = ty(cumulative[i]);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                    // 累加
                    for (i, v) in series.iter().enumerate() {
                        if i < cumulative.len() {
                            cumulative[i] += v;
                        }
                    }
                    if points.len() < 3 {
                        continue;
                    }
                    chart
                        .draw_series(std::iter::once(Polygon::new(
                            points,
                            rgb.mix(*alpha).filled(),
                        )))
                        .map_err(|e| {
                            PyRuntimeError::new_err(format!("Failed to draw stack: {}", e))
                        })?;
                }
            }
            PlotElement::ErrorBar {
                x,
                y,
                yerr,
                xerr,
                fmt,
                color,
                ecolor,
                elinewidth,
                capthick,
                capsize,
                lolims,
                uplims,
                xlolims,
                xuplims,
                yerr_lo,
                yerr_hi,
                xerr_lo,
                xerr_hi,
                ..
            } => {
                let idx = 0;
                let col = parse_color(color, idx).unwrap_or(default_color(idx));
                let rgb = to_plotters_color(col);
                // 第四批：误差棒色/线宽/端帽线宽（mpl ecolor/elinelinewidth/
                // capthick；默认随原外观——color/1.0/1.0）。line_style 现为
                // 误差线样式；marker 仍用主线色 rgb。
                let err_rgb = match ecolor.as_ref() {
                    Some(s) => to_plotters_color(
                        parse_color(s, idx).unwrap_or_else(|_| default_color(idx)),
                    ),
                    None => to_plotters_color(col),
                };
                // 第十五批：elinewidth/capthick 回退 mpl 忠实——None →
                // lines.linewidth 消费（fallback 1.5 = mpl rcParams 基础值
                // ——plot 约定 2793 同款；旧 1.0 硬编码为偏差——视觉变化=
                // 偏差修正）；capthick 级联（unwrap_or(elw)）。
                let elw = elinewidth.unwrap_or_else(|| {
                    crate::utils::style::style_override_f64("lines.linewidth").unwrap_or(1.5)
                });
                let line_style: ShapeStyle = err_rgb.stroke_width((elw.round().max(1.0)) as u32);
                let cap_style: ShapeStyle =
                    err_rgb.stroke_width((capthick.unwrap_or(elw).round().max(1.0)) as u32);
                let cap_half = capsize / 2.0;
                for (i, (&xv, &yv)) in x.iter().zip(y.iter()).enumerate() {
                    let txv = tx(xv);
                    let tyv = ty(yv);
                    if !txv.is_finite() || !tyv.is_finite() {
                        continue;
                    }
                    // 端点解析：(n,2) 形态（yerr_lo/hi[i] 逐点两臂——mpl
                    // yerr=[[lo..],[hi..]]/[[lo,hi]逐点] 语义）优先；None 回退
                    // 旧对称 ±err（ty(yv∓ye)——零变化）。单侧极限（lolims/
                    // uplims）在对称形态下照旧；(n,2) 形态下两臂已是显式端点
                    // （极限标志与之组合属边缘——子集：极限仅在对称形态生效）。
                    let pick = |v: Option<&Vec<f64>>| -> Option<f64> {
                        v.and_then(|vec| vec.get(i).copied())
                    };
                    let (ty_lo, ty_hi) = match (pick(yerr_lo.as_ref()), pick(yerr_hi.as_ref())) {
                        (Some(lo_e), Some(hi_e)) => (ty(yv - lo_e), ty(yv + hi_e)),
                        _ => {
                            let ye = yerr
                                .as_ref()
                                .and_then(|vec| vec.get(i).copied())
                                .unwrap_or(0.0);
                            let lo_i = lolims.get(i).copied().unwrap_or(false);
                            let hi_i = uplims.get(i).copied().unwrap_or(false);
                            (
                                if lo_i { ty(yv) } else { ty(yv - ye) },
                                if hi_i { ty(yv) } else { ty(yv + ye) },
                            )
                        }
                    };
                    let (tx_lo, tx_hi) = match (pick(xerr_lo.as_ref()), pick(xerr_hi.as_ref())) {
                        (Some(lo_e), Some(hi_e)) => (tx(xv - lo_e), tx(xv + hi_e)),
                        _ => {
                            let xe = xerr
                                .as_ref()
                                .and_then(|vec| vec.get(i).copied())
                                .unwrap_or(0.0);
                            let xlo_i = xlolims.get(i).copied().unwrap_or(false);
                            let xhi_i = xuplims.get(i).copied().unwrap_or(false);
                            (
                                if xlo_i { tx(xv) } else { tx(xv - xe) },
                                if xhi_i { tx(xv) } else { tx(xv + xe) },
                            )
                        }
                    };
                    // y 误差棒（ty_lo≠ty_hi 即有延伸——对称 ye=0 与 (n,2) 两臂相等均跳过）
                    if (ty_lo - ty_hi).abs() > f64::EPSILON
                        && ty_lo.is_finite()
                        && ty_hi.is_finite()
                    {
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(txv, ty_lo), (txv, ty_hi)],
                                line_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("ErrorBar line: {}", e))
                            })?;
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(txv - cap_half, ty_lo), (txv + cap_half, ty_lo)],
                                cap_style,
                            )))
                            .map_err(|e| PyRuntimeError::new_err(format!("ErrorBar cap: {}", e)))?;
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(txv - cap_half, ty_hi), (txv + cap_half, ty_hi)],
                                cap_style,
                            )))
                            .map_err(|e| PyRuntimeError::new_err(format!("ErrorBar cap: {}", e)))?;
                    }
                    // x 误差棒（同型）
                    if (tx_lo - tx_hi).abs() > f64::EPSILON
                        && tx_lo.is_finite()
                        && tx_hi.is_finite()
                    {
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(tx_lo, tyv), (tx_hi, tyv)],
                                line_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("ErrorBar xline: {}", e))
                            })?;
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(tx_lo, tyv - cap_half), (tx_lo, tyv + cap_half)],
                                cap_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("ErrorBar xcap: {}", e))
                            })?;
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(tx_hi, tyv - cap_half), (tx_hi, tyv + cap_half)],
                                cap_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("ErrorBar xcap: {}", e))
                            })?;
                    }
                    if !fmt.is_empty() {
                        let marker_name = fmt;
                        draw_marker(chart, marker_name, txv, tyv, 3.0, rgb, rgb, 1.0, 0.0)
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("ErrorBar marker: {}", e))
                            })?;
                    }
                }
            }
            PlotElement::Stem {
                x,
                y,
                linefmt,
                markerfmt,
                ..
            } => {
                // 第十八批：mpl stem 忠实（_axes.py:3484-3532）——色硬编码
                // 纯蓝 → default_color(0)（mpl linefmt 默认 "C0-"——循环色 0
                // 固定——legend default_color(idx) cycle 不一致记录）+ linewidth
                // 1.0 → lines.linewidth 消费（fallback 1.5——mpl vlines/plot
                // 默认 rcParams 同款——渲染/legend 不一致既有修复）。
                // 第二十二批：linefmt 复合解析（parse_fmt_string——axes.rs——
                // plot fmt 同款解析器——mpl _process_plot_format 语义——'r--'→
                // (None,"--","r")/'C0-'→(None,"-","C0")）——色覆盖（mpl linefmt
                // color——默认 C0——'C0-' ≡ default_color(0) 决定性守卫）+
                // linestyle dash（旧 else 分支 draw_single_line 恒实线——第十八
                // 批顺延——本批接线）。marker 忽略（markers 经 markerfmt——mpl
                // stem 语义——记录）。
                let (_fmt_marker, fmt_ls, fmt_color) =
                    crate::figure::axes::parse_fmt_string(linefmt).unwrap_or((None, None, None));
                let col = match &fmt_color {
                    Some(c) => parse_color(c, 0).unwrap_or(default_color(0)),
                    None => default_color(0),
                };
                let rgb = to_plotters_color(col);
                let lw_pt =
                    crate::utils::style::style_override_f64("lines.linewidth").unwrap_or(1.5);
                let baseline = ty(0.0);
                // mpl 3530-3532 baseline 水平线补全（plot(min..max at bottom
                // ——C3 循环色 3——rsplotlib 此前完全缺失——x 有限范围跨度；
                // log 尺度 ty(0)=-inf 守卫跳过）。
                let mut bx0 = f64::INFINITY;
                let mut bx1 = f64::NEG_INFINITY;
                let mut has_x = false;
                for &xv in x.iter() {
                    let txv = tx(xv);
                    if txv.is_finite() {
                        bx0 = bx0.min(txv);
                        bx1 = bx1.max(txv);
                        has_x = true;
                    }
                }
                if has_x && baseline.is_finite() {
                    let base_col = default_color(3);
                    draw_single_line(
                        chart, bx0, baseline, bx1, baseline, base_col, lw_pt, font_scale,
                    )?;
                }
                // 第二十二批：linefmt linestyle dash——named pattern 与 Line
                // 臂代码值同表（'--' 3.7/3.2——':' 1.0/1.65——'-.' 6.4/1.6/1.0/
                // 1.6——注释「隙 1.6」与代码不符既有——同串同外观原则）——
                // compute_dash_segments 逐茎线切分 + per-run 子段 draw_single_line
                // （axline 第十五批同款先例——bitmap/SVG 双 works 无注入）；无
                // pattern（'-'/未知/空）→ 既有 solid 双分支（字节级守卫）。
                let ds_stem = lw_pt * font_scale;
                let dash_pattern_stem: Option<Vec<(f64, bool)>> = match fmt_ls.as_deref() {
                    Some("--") => Some(vec![(3.7 * ds_stem, true), (3.2 * ds_stem, false)]),
                    Some(":") => Some(vec![(1.0 * ds_stem, true), (1.65 * ds_stem, false)]),
                    Some("-.") => Some(vec![
                        (6.4 * ds_stem, true),
                        (1.6 * ds_stem, false),
                        (1.0 * ds_stem, true),
                        (1.6 * ds_stem, false),
                    ]),
                    _ => None,
                };
                // 第二十二批：per_pix 局部计算（Line 臂 1723 同款——chart.
                // plotting_area().dim_in_pixel——x_min/x_max 函数参作用域）。
                let (pw_dash, ph_dash) = {
                    let dim = chart.plotting_area().dim_in_pixel();
                    (dim.0 as f64, dim.1 as f64)
                };
                let x_per_pix = if pw_dash > 0.0 {
                    (x_max - x_min) / pw_dash
                } else {
                    1.0
                };
                let y_per_pix = if ph_dash > 0.0 {
                    (y_max - y_min) / ph_dash
                } else {
                    1.0
                };
                let lw_px = (lw_pt * font_scale).round().max(1.0) as u32;
                let line_style: ShapeStyle = rgb.stroke_width(lw_px);
                for (&xv, &yv) in x.iter().zip(y.iter()) {
                    let txv = tx(xv);
                    let tyv = ty(yv);
                    if !txv.is_finite() || !tyv.is_finite() || !baseline.is_finite() {
                        continue;
                    }
                    if let Some(pattern) = &dash_pattern_stem {
                        // dash：竖直 2 点茎线 → compute_dash_segments 切分 →
                        // per-run 子段 draw_single_line（windows(2) 处理多点
                        // run）。
                        let stem_pts = [(txv, baseline), (txv, tyv)];
                        let dashes =
                            compute_dash_segments(&stem_pts, pattern, x_per_pix, y_per_pix, 0.0);
                        for dash in &dashes {
                            for w in dash.windows(2) {
                                draw_single_line(
                                    chart, w[0].0, w[0].1, w[1].0, w[1].1, col, lw_pt, font_scale,
                                )?;
                            }
                        }
                    } else if linefmt == "-" || linefmt.is_empty() {
                        // solid（既有 PathElement 批量路径——'-'/''——字节守卫）。
                        chart
                            .draw_series(std::iter::once(PathElement::new(
                                vec![(txv, baseline), (txv, tyv)],
                                line_style,
                            )))
                            .map_err(|e| PyRuntimeError::new_err(format!("Stem line: {}", e)))?;
                    } else {
                        // solid（既有 draw_single_line 路径——'-'/未知/'C0-'
                        // 等——字节守卫）。
                        draw_single_line(chart, txv, baseline, txv, tyv, col, lw_pt, font_scale)?;
                    }
                }
                // 第十八批：mpl 3492-3493 markerfmt ''→' '→无标记（rsplotlib
                // 旧 or-collapse ''→'o' 偏差——修复：pyplot 条件透传 + 渲染
                // 守卫 ""/" " 跳过）。
                if !markerfmt.is_empty() && markerfmt.as_str() != " " {
                    for (&xv, &yv) in x.iter().zip(y.iter()) {
                        let txv = tx(xv);
                        let tyv = ty(yv);
                        if !txv.is_finite() || !tyv.is_finite() {
                            continue;
                        }
                        draw_marker(chart, markerfmt, txv, tyv, 5.0, rgb, rgb, 1.0, 0.0)
                            .map_err(|e| PyRuntimeError::new_err(format!("Stem marker: {}", e)))?;
                    }
                }
            }
            PlotElement::Step {
                x,
                y,
                where_,
                color,
                linestyle,
                linewidth,
                ..
            } => {
                let idx = 0;
                let col = parse_color(color, idx).unwrap_or(default_color(idx));
                if x.len() < 2 || x.len() != y.len() {
                    continue;
                }
                let mut points = Vec::new();
                match where_.as_str() {
                    "pre" => {
                        let txv = tx(x[0]);
                        let tyv = ty(y[0]);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                        for i in 1..x.len() {
                            let txv = tx(x[i]);
                            let tyv_prev = ty(y[i - 1]);
                            let tyv = ty(y[i]);
                            if txv.is_finite() && tyv_prev.is_finite() {
                                points.push((txv, tyv_prev));
                            }
                            if txv.is_finite() && tyv.is_finite() {
                                points.push((txv, tyv));
                            }
                        }
                    }
                    "post" => {
                        for i in 0..x.len() - 1 {
                            let txv = tx(x[i]);
                            let tyv = ty(y[i]);
                            let tyv_next = ty(y[i + 1]);
                            if txv.is_finite() && tyv.is_finite() {
                                points.push((txv, tyv));
                            }
                            if txv.is_finite() && tyv_next.is_finite() {
                                points.push((txv, tyv_next));
                            }
                        }
                        let txv = tx(x[x.len() - 1]);
                        let tyv = ty(y[y.len() - 1]);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                    _ => {
                        let txv = tx(x[0]);
                        let tyv = ty(y[0]);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                        for i in 1..x.len() {
                            let mid = (x[i - 1] + x[i]) / 2.0;
                            let tmid = tx(mid);
                            let tyv_prev = ty(y[i - 1]);
                            let tyv = ty(y[i]);
                            if tmid.is_finite() && tyv_prev.is_finite() {
                                points.push((tmid, tyv_prev));
                            }
                            if tmid.is_finite() && tyv.is_finite() {
                                points.push((tmid, tyv));
                            }
                        }
                        let txv = tx(x[x.len() - 1]);
                        let tyv = ty(y[y.len() - 1]);
                        if txv.is_finite() && tyv.is_finite() {
                            points.push((txv, tyv));
                        }
                    }
                }
                if points.len() < 2 {
                    continue;
                }
                // 第二十二批：step linestyle dash 接线（旧 linestyle: _ 忽略
                // ——named pattern 与 Line 臂代码值同表——compute_dash_segments
                // 阶梯折线切分 + per-run 子段 draw_single_line——axline 同款先例
                // ——bitmap/SVG 双 works）；无 pattern（'-'/未知）→ 既有 LineSeries
                // 实线（字节级守卫）。
                let ds_step = (*linewidth) * font_scale;
                let dash_pattern_step: Option<Vec<(f64, bool)>> = match linestyle.as_str() {
                    // 2026-12-19：dash/gap 各短 30%（同三处 ds 定义——统一外观）
                    "--" => Some(vec![(2.59 * ds_step, true), (2.24 * ds_step, false)]),
                    ":" => Some(vec![(1.0 * ds_step, true), (1.65 * ds_step, false)]),
                    "-." => Some(vec![
                        (6.4 * ds_step, true),
                        (1.6 * ds_step, false),
                        (1.0 * ds_step, true),
                        (1.6 * ds_step, false),
                    ]),
                    _ => None,
                };
                // 第二十二批：per_pix 局部计算（Line 臂 1723 同款）。
                let (pw_dash, ph_dash) = {
                    let dim = chart.plotting_area().dim_in_pixel();
                    (dim.0 as f64, dim.1 as f64)
                };
                let x_per_pix = if pw_dash > 0.0 {
                    (x_max - x_min) / pw_dash
                } else {
                    1.0
                };
                let y_per_pix = if ph_dash > 0.0 {
                    (y_max - y_min) / ph_dash
                } else {
                    1.0
                };
                let lw_px = ((*linewidth) * font_scale).round().max(1.0) as u32;
                let style: ShapeStyle = to_plotters_color(col).stroke_width(lw_px);
                if let Some(pattern) = &dash_pattern_step {
                    let dashes = compute_dash_segments(&points, pattern, x_per_pix, y_per_pix, 0.0);
                    for dash in &dashes {
                        for w in dash.windows(2) {
                            draw_single_line(
                                chart, w[0].0, w[0].1, w[1].0, w[1].1, col, *linewidth, font_scale,
                            )?;
                        }
                    }
                } else {
                    chart
                        .draw_series(LineSeries::new(points, style))
                        .map_err(|e| PyRuntimeError::new_err(format!("Step draw: {}", e)))?;
                }
            }
            PlotElement::BoxPlot {
                data,
                labels,
                vert,
                positions,
                widths,
                whis,
                show_fliers,
                box_colors,
                box_linewidths,
                box_visible,
                median_colors,
                sym,
                show_means,
                mean_line,
                notch,
                patch_artist,
            } => {
                for (i, series) in data.iter().enumerate() {
                    if series.is_empty() {
                        continue;
                    }
                    // Batch 6: box group visibility (mpl showbox semantics —
                    // whiskers/caps/median/fliers are independent artists and
                    // are still drawn).
                    let box_vis = box_visible.get(i).copied().unwrap_or(true);
                    let mut sorted = series.clone();
                    sorted.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
                    let n = sorted.len();
                    let q1 = if n % 2 == 0 {
                        let mid = n / 2;
                        median(&sorted[0..mid])
                    } else {
                        median(&sorted[0..n / 2])
                    };
                    let q3 = if n % 2 == 0 {
                        let mid = n / 2;
                        median(&sorted[mid..])
                    } else {
                        median(&sorted[n / 2 + 1..])
                    };
                    let med = median(&sorted);
                    let iqr = q3 - q1;
                    // 第二十三批：均值（mpl mean = np.mean(x——showmeans
                    // 渲染消费——默认 False 不渲染）。
                    let mean_val: f64 = sorted.iter().sum::<f64>() / n as f64;
                    // Batch 6 whisker semantics fix: farthest data point within
                    // fence (mpl — previously clamped min/max could place the
                    // whisker at a position with no data); fence = Q ± whis×IQR.
                    let fence_lo = q1 - whis * iqr;
                    let fence_hi = q3 + whis * iqr;
                    let lower_whisker = sorted
                        .iter()
                        .copied()
                        .find(|&v| v >= fence_lo)
                        .unwrap_or(fence_lo);
                    let upper_whisker = sorted
                        .iter()
                        .rev()
                        .copied()
                        .find(|&v| v <= fence_hi)
                        .unwrap_or(fence_hi);
                    // fliers: data points outside the fence (mpl showfliers —
                    // default true; previously completely missing).
                    let fliers: Vec<f64> = if *show_fliers {
                        sorted
                            .iter()
                            .copied()
                            .filter(|&v| v < fence_lo || v > fence_hi)
                            .collect()
                    } else {
                        Vec::new()
                    };
                    // Batch 6: positions/widths + horizontal (vert=false —
                    // hist swap precedent: value axis→x, position axis→y;
                    // previously vert was swallowed by `..` and always vertical
                    // (silent deviation fix)).
                    let pos = positions.get(i).copied().unwrap_or(1.0);
                    let bw = widths.get(i).copied().unwrap_or(0.6);
                    let is_vert = *vert;
                    let va1 = if is_vert { ty(q1) } else { tx(q1) };
                    let va3 = if is_vert { ty(q3) } else { tx(q3) };
                    let vamed = if is_vert { ty(med) } else { tx(med) };
                    let valow = if is_vert {
                        ty(lower_whisker)
                    } else {
                        tx(lower_whisker)
                    };
                    let vahi = if is_vert {
                        ty(upper_whisker)
                    } else {
                        tx(upper_whisker)
                    };
                    if !va1.is_finite()
                        || !va3.is_finite()
                        || !vamed.is_finite()
                        || !valow.is_finite()
                        || !vahi.is_finite()
                    {
                        continue;
                    }
                    // Point construction: vertical = (position raw, value ty);
                    // horizontal = (value tx, position raw) — position raw is
                    // consistent with the status quo.
                    let pt =
                        |vt: f64, p: f64| -> (f64, f64) { if is_vert { (p, vt) } else { (vt, p) } };
                    // Per-box color (empty string = default_color(i) cycle —
                    // consistent with the status quo).
                    let col = match box_colors.get(i) {
                        Some(s) if !s.is_empty() => parse_color(s, i).unwrap_or(default_color(i)),
                        _ => default_color(i),
                    };
                    let rgb = to_plotters_color(col);
                    let fill_style: ShapeStyle = rgb.mix(0.3).filled();
                    // u32 cast (batch 4 lesson — stroke_width takes u32).
                    let lw_px = (box_linewidths.get(i).copied().unwrap_or(2.0))
                        .round()
                        .max(1.0) as u32;
                    let line_style: ShapeStyle = rgb.stroke_width(lw_px);
                    // Median color——第二十四批对齐：空 → default_color(1)
                    // （mpl medianprops.color C1——rcsetup 3407——旧 _ => col
                    // box 色偏差修正——视觉变化记录；set_color 仍有效（非空
                    // 走 parse））。
                    let med_col = match median_colors.get(i) {
                        Some(s) if !s.is_empty() => parse_color(s, i).unwrap_or(default_color(i)),
                        _ => default_color(1),
                    };
                    let med_rgb = to_plotters_color(med_col);
                    chart
                        .draw_series(std::iter::once(PathElement::new(
                            vec![pt(valow, pos), pt(vahi, pos)],
                            line_style,
                        )))
                        .map_err(|e| PyRuntimeError::new_err(format!("BoxPlot whisker: {}", e)))?;
                    if box_vis {
                        if *notch {
                            // 第二十四批：notch 多边形——11 顶点（mpl 4988-
                            // 4994 镜像——notch_left/right = pos±0.25×bw 内凹
                            // （box 边 ±0.5）——CI = med±1.57×iqr/√n（cbook
                            // 1253-1254 Gaussian 渐近）——pt 闭包映射——fill+
                            // edge 双 PathElement（Rectangle 对同款——fill_style/
                            // line_style 复用）——iqr=0 退化（ci_half=0——notch
                            // med 处零宽——渲染不崩溃——mpl 同款）。
                            let ci_half = 1.57 * iqr / (n as f64).sqrt();
                            let v_cilo = if is_vert {
                                ty(med - ci_half)
                            } else {
                                tx(med - ci_half)
                            };
                            let v_cihi = if is_vert {
                                ty(med + ci_half)
                            } else {
                                tx(med + ci_half)
                            };
                            let notch_pts: Vec<(f64, f64)> = vec![
                                pt(va1, pos - bw / 2.0),
                                pt(va1, pos + bw / 2.0),
                                pt(v_cilo, pos + bw / 2.0),
                                pt(vamed, pos + bw * 0.25),
                                pt(v_cihi, pos + bw / 2.0),
                                pt(va3, pos + bw / 2.0),
                                pt(va3, pos - bw / 2.0),
                                pt(v_cihi, pos - bw / 2.0),
                                pt(vamed, pos - bw * 0.25),
                                pt(v_cilo, pos - bw / 2.0),
                                pt(va1, pos - bw / 2.0),
                            ];
                            // 第二十八批：patch_artist gate——填充仅 True（mpl
                            // do_patch）；False 默认→仅轮廓（do_plot 不填充——
                            // 偏差修正）。
                            if *patch_artist {
                                chart
                                    .draw_series(std::iter::once(PathElement::new(
                                        notch_pts.clone(),
                                        fill_style,
                                    )))
                                    .map_err(|e| {
                                        PyRuntimeError::new_err(format!("BoxPlot notch: {}", e))
                                    })?;
                            }
                            chart
                                .draw_series(std::iter::once(PathElement::new(
                                    notch_pts, line_style,
                                )))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!("BoxPlot notch border: {}", e))
                                })?;
                        } else {
                            // notch=False → 既有 Rectangle 对（字节级守卫——
                            // 零变化）。
                            // 第二十八批：patch_artist gate——填充仅 True；False
                            // 默认→仅轮廓 Rectangle 线（不填充——偏差修正）。
                            if *patch_artist {
                                chart
                                    .draw_series(std::iter::once(Rectangle::new(
                                        [pt(va1, pos - bw / 2.0), pt(va3, pos + bw / 2.0)],
                                        fill_style,
                                    )))
                                    .map_err(|e| {
                                        PyRuntimeError::new_err(format!("BoxPlot box: {}", e))
                                    })?;
                            }
                            chart
                                .draw_series(std::iter::once(Rectangle::new(
                                    [pt(va1, pos - bw / 2.0), pt(va3, pos + bw / 2.0)],
                                    line_style,
                                )))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!("BoxPlot border: {}", e))
                                })?;
                        }
                    }
                    // 第二十四批：median 线 notch 宽度跨度（mpl 4995/5001——
                    // notched = notch_left..notch_right（±0.25 宽）/ plain =
                    // box_left..box_right（±0.5 宽）——med_span 条件）+ median
                    // 宽对齐 1.0（rcsetup medianprops.linewidth 3409——旧 2
                    // 偏差修正——raw 单位既有——视觉变化记录）。
                    let med_span = if *notch { bw * 0.25 } else { bw / 2.0 };
                    chart
                        .draw_series(std::iter::once(PathElement::new(
                            vec![pt(vamed, pos - med_span), pt(vamed, pos + med_span)],
                            med_rgb.stroke_width(1).filled(),
                        )))
                        .map_err(|e| PyRuntimeError::new_err(format!("BoxPlot median: {}", e)))?;
                    // 第二十三批：mpl showmeans/meanline（4797-4801/4895-4898
                    // ——showmeans=True → mean 点（'^'——meanprops.marker）或
                    // 线段（meanline——'--' 虚线——meanprops.linestyle——C2 色
                    // ——meanprops.color/markerfacecolor）；默认 False——rcParams
                    // 消费顺延——记录）。mean 色 default_color(2)（mpl C2）；
                    // size 5.0（rsplotlib marker 约定——mpl markersize 6.0 差异
                    // 记录）；meanline 宽 1.0（mpl meanprops.linewidth）。
                    if *show_means {
                        let vamean = if is_vert { ty(mean_val) } else { tx(mean_val) };
                        if vamean.is_finite() {
                            let mean_col = default_color(2);
                            if *mean_line {
                                // meanline：'--' 虚线线段（median 线同位调用
                                // ——compute_dash_segments 切分 + 逐段
                                // draw_single_line——axline 同款先例——per_pix
                                // 局部（Line 臂 1723 同款——BoxPlot 臂无此名））。
                                let (pw_box, ph_box) = {
                                    let dim = chart.plotting_area().dim_in_pixel();
                                    (dim.0 as f64, dim.1 as f64)
                                };
                                let x_per_pix = if pw_box > 0.0 {
                                    (x_max - x_min) / pw_box
                                } else {
                                    1.0
                                };
                                let y_per_pix = if ph_box > 0.0 {
                                    (y_max - y_min) / ph_box
                                } else {
                                    1.0
                                };
                                let ds_mean = 1.0 * font_scale;
                                let pattern_mean: Vec<(f64, bool)> =
                                    vec![(3.7 * ds_mean, true), (3.2 * ds_mean, false)];
                                let mline_pts =
                                    [pt(vamean, pos - bw / 2.0), pt(vamean, pos + bw / 2.0)];
                                let dashes = compute_dash_segments(
                                    &mline_pts,
                                    &pattern_mean,
                                    x_per_pix,
                                    y_per_pix,
                                    0.0,
                                );
                                for dash in &dashes {
                                    for w in dash.windows(2) {
                                        draw_single_line(
                                            chart, w[0].0, w[0].1, w[1].0, w[1].1, mean_col, 1.0,
                                            font_scale,
                                        )?;
                                    }
                                }
                            } else {
                                // mean 点：'^' marker（meanprops.marker——C2 色）。
                                let mean_rgb = to_plotters_color(mean_col);
                                let (fx, fy) = pt(vamean, pos);
                                draw_marker(chart, "^", fx, fy, 5.0, mean_rgb, mean_rgb, 1.0, 0.0)
                                    .map_err(|e| {
                                        PyRuntimeError::new_err(format!("BoxPlot mean: {}", e))
                                    })?;
                            }
                        }
                    }
                    chart
                        .draw_series(std::iter::once(PathElement::new(
                            vec![pt(valow, pos - bw / 4.0), pt(valow, pos + bw / 4.0)],
                            line_style,
                        )))
                        .map_err(|e| PyRuntimeError::new_err(format!("BoxPlot cap: {}", e)))?;
                    chart
                        .draw_series(std::iter::once(PathElement::new(
                            vec![pt(vahi, pos - bw / 4.0), pt(vahi, pos + bw / 4.0)],
                            line_style,
                        )))
                        .map_err(|e| PyRuntimeError::new_err(format!("BoxPlot cap: {}", e)))?;
                    // 第二十三批：mpl sym 语义（4638-4662——sym=''→隐藏 fliers
                    // （4642-4646）；sym 串→parse_fmt_string marker/color 独立
                    // 覆盖（4651-4662——None 分量保持默认——marker 默认 'o'/
                    // color 默认 box 循环色）；sym=None→现状 'o'+box 循环色
                    // （第六批选择——rcsetup 默认 'o'/'black' 未填充环差异
                    // 记录——零视觉变化）；size 3.0 保持（mpl markersize 6.0
                    // 差异记录）。
                    let sym_hide = sym.as_deref() == Some("");
                    let (sym_marker_str, sym_color_opt): (String, Option<String>) =
                        match sym.as_deref() {
                            Some(s) if !s.is_empty() => {
                                // 返回序 (marker, linestyle, color)——axes.rs
                                // 2563（注意与 mpl _process_plot_format 的
                                // (linestyle, marker, color) 序不同）。
                                match crate::figure::axes::parse_fmt_string(s) {
                                    Some((m, _ls, c)) => (m.unwrap_or_else(|| "o".to_string()), c),
                                    None => ("o".to_string(), None),
                                }
                            }
                            _ => ("o".to_string(), None),
                        };
                    if !sym_hide {
                        // sym 默认色 = rgb（box 循环色——col 已被 med_col
                        // `_ => col` 移动（3429）——rgb plotters Copy 可用）。
                        let sym_rgb = match &sym_color_opt {
                            Some(cs) => {
                                let parsed = parse_color(cs, i).unwrap_or(default_color(i));
                                to_plotters_color(parsed)
                            }
                            None => rgb,
                        };
                        for &fv in &fliers {
                            let ft = if is_vert { ty(fv) } else { tx(fv) };
                            let (fx, fy) = pt(ft, pos);
                            draw_marker(
                                chart,
                                sym_marker_str.as_str(),
                                fx,
                                fy,
                                3.0,
                                sym_rgb,
                                sym_rgb,
                                1.0,
                                0.0,
                            )
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("BoxPlot flier: {}", e))
                            })?;
                        }
                    }
                    if let Some(lbls) = labels
                        && let Some(l) = lbls.get(i)
                    {
                        let box_family = font_stack::select_family(l);
                        let box_label_style: TextStyle = FontDesc::from((
                            box_family.as_str(),
                            scale_font(11.0 * DEFAULT_FONT_SCALE, font_scale),
                        ))
                        .color(&BLACK)
                        .pos(Pos::new(HPos::Center, VPos::Center));
                        let (lx, ly) = if is_vert { (pos, -0.3) } else { (-0.3, pos) };
                        chart
                            .draw_series(std::iter::once(plotters::element::Text::new(
                                l.to_string(),
                                (lx, ly),
                                box_label_style,
                            )))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("BoxPlot label: {}", e))
                            })?;
                    }
                }
            }
            PlotElement::Annotate {
                text,
                xy,
                xytext,
                fontsize,
                color,
                arrow,
                xycoords,
                textcoords,
                ha,
                family,
                visible,
            } => {
                // 第八批：visible=false = 渲染跳过文本+箭头（bounds/legend
                // 不受影响——Text P0-3 同款子集）。
                if !*visible {
                    continue;
                }
                let col = parse_color(color, 0).unwrap_or(RgbColor(0, 0, 0));
                let rgb = to_plotters_color(col);

                // 绘图区像素尺寸 → 每像素跨越的数据(可能是 log 空间)跨度，
                // 供 "offset points/pixels" 把像素偏移换算成数据坐标增量。
                let (pw, ph) = {
                    let dim = chart.plotting_area().dim_in_pixel();
                    (dim.0 as f64, dim.1 as f64)
                };
                let x_per_pix = if pw > 0.0 { (x_max - x_min) / pw } else { 0.0 };
                let y_per_pix = if ph > 0.0 { (y_max - y_min) / ph } else { 0.0 };

                // 把某坐标系下的 (x, y) 解析为 chart 坐标(data 值经 tx/ty；axes 分数
                // 在 [min,max] 间线性插值——log 轴下 min/max 已是 log 空间，仍线性正确)。
                let to_chart = |val: (f64, f64), coords: &str| -> (f64, f64) {
                    match coords {
                        "axes fraction" | "axes" => (
                            x_min + val.0 * (x_max - x_min),
                            y_min + val.1 * (y_max - y_min),
                        ),
                        // y 轴变换：x 取 axes 分数, y 取 data。
                        "yaxis_transform" => (x_min + val.0 * (x_max - x_min), ty(val.1)),
                        // x 轴变换：x 取 data, y 取 axes 分数。
                        "xaxis_transform" => (tx(val.0), y_min + val.1 * (y_max - y_min)),
                        // "data" 及未知值按数据坐标处理。
                        _ => (tx(val.0), ty(val.1)),
                    }
                };

                // 被标注点(箭头指向处) chart 坐标。
                let (anchor_x, anchor_y) = to_chart(*xy, xycoords);

                // 文本放置点：无 xytext 时与 anchor 重合；offset points/pixels 按像素偏移
                // (+x 右, +y 上) 换算成数据增量；锚点语法（mpl OffsetFrom——'left top
                // center center 5 10'）按命名锚点对齐；其余坐标系直接解析 xytext。
                let (text_x, text_y) = match xytext {
                    None => (anchor_x, anchor_y),
                    Some(off) => {
                        // P2.9 anchored artistry：锚点语法优先解析（'ref_h ref_v
                        // [text_h text_v] [dx dy]'——命名锚点对齐 + 点偏移）。
                        if let Some(ao) = crate::utils::anchored::AnchoredOffset::parse(textcoords)
                        {
                            // 文本框尺寸（mathtext 度量——chart 数据单位）。
                            let fs_ann = scale_font(*fontsize, font_scale);
                            let (tw, th) = mathtext::measure_plain(text, family.as_deref(), fs_ann);
                            // 点 → chart 数据单位换算（font_scale × 每像素数据跨度）。
                            let pts_x = font_scale * x_per_pix;
                            let pts_y = font_scale * y_per_pix;
                            // 参考点包围盒：xycoords 为 axes 分数系时用轴范围，
                            // 数据点参考时零尺寸（锚点退化为点本身）。
                            let (ref_w, ref_h) = match xycoords.as_str() {
                                "axes fraction" | "axes" | "yaxis_transform"
                                | "xaxis_transform" => (x_max - x_min, y_max - y_min),
                                _ => (0.0, 0.0),
                            };
                            ao.place((anchor_x, anchor_y), ref_w, ref_h, tw, th, pts_x, pts_y)
                        } else if textcoords == "offset points" || textcoords == "offset pixels" {
                            // points → pixels 换算因子恰为 font_scale(=dpi/72)。
                            let scale = if textcoords == "offset points" {
                                font_scale
                            } else {
                                1.0
                            };
                            (
                                anchor_x + off.0 * scale * x_per_pix,
                                anchor_y + off.1 * scale * y_per_pix,
                            )
                        } else {
                            to_chart(*off, textcoords)
                        }
                    }
                };
                if !text_x.is_finite() || !text_y.is_finite() {
                    continue;
                }

                let halign = match ha.to_ascii_lowercase().as_str() {
                    "left" => HAlign::Left,
                    "right" => HAlign::Right,
                    _ => HAlign::Center,
                };
                let fam = family.as_deref();

                // 先画箭头（置于文本下层，使文本压住箭尾）。仅当提供 xytext 且
                // arrowprops 非 None 时绘制。
                if let Some(spec) = arrow
                    && xytext.is_some()
                    && anchor_x.is_finite()
                    && anchor_y.is_finite()
                {
                    draw_annotation_arrow(
                        chart,
                        spec,
                        text,
                        scale_font(*fontsize, font_scale),
                        text_x,
                        text_y,
                        anchor_x,
                        anchor_y,
                        font_scale,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        col,
                    )?;
                }
                mathtext::draw_math_chart(
                    chart,
                    text_x,
                    text_y,
                    text,
                    scale_font(*fontsize, font_scale),
                    rgb,
                    fam,
                    halign,
                    VAlign::Center,
                    0.0,
                    0.0,
                    0.0,
                    None,
                    x_min,
                    x_max,
                    y_min,
                    y_max,
                    false,
                )?;
            }
            PlotElement::Text { .. } => {}
        }
    }

    if layer == GridLayer::AboveGrid {
        // P1.3 zorder：Text pass 同样按 (zorder, 原序) 稳定排序——文本默认
        // z=3（最高层），用户显式 zorder= 可调整文本相对其他元素的层级。
        let mut text_order: Vec<usize> = (0..elements.len())
            .filter(|&i| matches!(elements[i], PlotElement::Text { .. }))
            .collect();
        if z_orders.len() >= elements.len() && !z_orders.is_empty() {
            text_order.sort_by(|&a, &b| z_orders[a].cmp(&z_orders[b]).then(a.cmp(&b)));
        }
        for &ei in &text_order {
            let el = &elements[ei];
            if !matches!(el, PlotElement::Text { .. }) {
                continue;
            }
            if let PlotElement::Text {
                x,
                y,
                text,
                fontsize,
                color,
                font_family,
                font_weight,
                ha,
                va,
                rotation,
                dx,
                dy,
                bbox,
                visible,
                effects,
                transform,
                clip_on,
                clip_path,
            } = el
            {
                // P0-3 子集：不可见文本不绘制（mpl Artist.set_visible）
                if !*visible {
                    continue;
                }
                // P1.3 transform（2026-12-31）：通用变换应用——文本数据坐标
                // 先经 TransformNode 变换（mpl Artist.set_transform 语义），
                // 再经 tx/ty 尺度映射。None = 恒等（零开销——既有路径不变）。
                let (x_t, y_t) = match transform {
                    Some(tn) => tn.transform_point(*x, *y),
                    None => (*x, *y),
                };
                let txv = tx(x_t);
                let tyv = ty(y_t);
                // 2026-12-31：clip_on 门控实际生效——clip_on=true（默认）时
                // 非有限坐标（log 轴负值等）culled；clip_on=false 时跳过此
                // cull（让越界/非有限文本进入下游绘制—— mpl set_clip_on(False)
                // 语义子集：不主动剔除艺术家）。注：plotters build_cartesian_2d
                // 仍裁剪到 chart 范围——完整越界绘制需绕过 chart 范围（后续）。
                if *clip_on && (!txv.is_finite() || !tyv.is_finite()) {
                    continue;
                }
                // 2026-12-31：clip_path 自定义路径裁剪（mpl Artist.set_clip_path
                // 语义子集）——文本位置经 point-in-polygon（ray casting）判定，
                // 在 clip 路径外 → 不绘制。数据坐标空间应用（x_t/y_t——tx/ty 前）。
                // None = 无裁剪（既有路径零变化）。
                if let Some(cp) = clip_path.as_ref()
                    && cp.len() >= 3
                    && !point_in_polygon((x_t, y_t), cp)
                {
                    continue;
                }
                let fs = scale_font(*fontsize, font_scale);
                let h_align = match ha.as_str() {
                    "left" => HAlign::Left,
                    "right" => HAlign::Right,
                    _ => HAlign::Center,
                };
                let v_align = match va.as_str() {
                    "top" => VAlign::Top,
                    "bottom" => VAlign::Bottom,
                    _ => VAlign::Center,
                };

                let bbox_tuple = bbox.as_ref().map(|b| {
                    let fc = b.face_color.as_deref().unwrap_or("");
                    let ec = b.edge_color.as_deref().unwrap_or("");
                    (fc, ec, b.pad, b.alpha)
                });

                // 2026-12-30 P2.9 patheffects：文本效果层（withStroke 描边光晕/
                // withShadow 投影阴影——mpl patheffects 语义子集）。空 effects
                // 零开销跳过；非空时按 (ha, va) 锚点构造包围盒，under 效果在
                // 主体前、over 效果在主体后绘制。包围盒用 measure_plain 度量
                // （像素→数据单位经 x_per_pix/y_per_pix 换算——与渲染臂同款）。
                let effect_bbox = effects.as_ref().map(|_e| {
                    let (w_px, h_px) = mathtext::measure_plain(text, font_family.as_deref(), fs);
                    let (pw_e, ph_e) = chart.plotting_area().dim_in_pixel();
                    let xpp = if pw_e > 0 {
                        (x_max - x_min) / pw_e as f64
                    } else {
                        1.0
                    };
                    let ypp = if ph_e > 0 {
                        (y_max - y_min) / ph_e as f64
                    } else {
                        1.0
                    };
                    let w_data = w_px * xpp;
                    let h_data = h_px * ypp;
                    // ha/va 锚点 → 包围盒（chart 坐标 y-up：va 'top' = 锚点在上）
                    crate::utils::patheffects::TextBBox::from_anchor(
                        txv,
                        tyv,
                        w_data,
                        h_data,
                        ha.as_str(),
                        va.as_str(),
                    )
                });
                if let (Some(eff), Some(bb)) = (effects.as_ref(), effect_bbox.as_ref()) {
                    crate::utils::patheffects::draw_effects_under(
                        chart, bb, eff, x_min, x_max, y_min, y_max, bitmap, font_scale,
                    )?;
                }

                mathtext::draw_math_chart(
                    chart,
                    txv,
                    tyv,
                    text,
                    fs,
                    to_plotters_color(*color),
                    font_family.as_deref(),
                    h_align,
                    v_align,
                    *rotation,
                    *dx,
                    *dy,
                    bbox_tuple,
                    x_min,
                    x_max,
                    y_min,
                    y_max,
                    mathtext::is_bold_weight(font_weight.as_deref()),
                )?;

                if let (Some(eff), Some(bb)) = (effects.as_ref(), effect_bbox.as_ref()) {
                    crate::utils::patheffects::draw_effects_over(
                        chart, bb, eff, x_min, x_max, y_min, y_max, bitmap, font_scale,
                    )?;
                }
            }
        }
    }
    // 循环结束：flush 尾部聚合的 fill-only Patch
    if !pending.is_empty() {
        chart
            .draw_series(pending.drain(..))
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw patches: {}", e)))?;
    }
    Ok(())
}

/// 在 Line 段的首末两端按 `solid_capstyle` 绘制端点装饰。
///
/// plotters 0.3.7 原生不支持 `stroke-linecap`，因此手动模拟：
///
/// - `butt` (matplotlib 默认)：不绘制任何装饰，线条在端点处被垂直切断。
/// - `round`：在两端各画一个**半圆**（沿切线方向凸出），用 SVG 路径精确构造，
///   几何上严格等于"直径 = 线宽的半圆"，与 matplotlib 的
///   `stroke-linecap="round"` 视觉一致。比直接画一个填充圆更精确：
///   1) 圆心位于线段端点（已应用 y_shift），与线段几何完全重合
///   2) 直径严格等于 `cap_lw_px`（= 实际线宽），不会出现"比线粗 1 像素"
///   3) 圆弧是真正的 Bezier 曲线，光滑无折线
/// - `projecting`：在两端各画一个**填充矩形**，沿线的切线方向延伸出
///   `cap_lw_px/2` 像素的方形凸出部分。
///
/// 关键几何参数：
/// - `cap_lw_px`：实际线宽（像素），由调用方传入以保证与线段 stroke_w 一致
/// - `cap_y_shift`：线段 y 中心对齐偏移，cap 应用同样的偏移以保持端点对齐
///
/// 仅在实线 (`-`) 且无 marker 时调用；虚线/点线场景下端点不连续，跳过。
#[allow(dead_code)]
fn draw_solid_caps<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    points: &[(f64, f64)],
    rgb: &plotters::style::RGBColor,
    capstyle: &str,
    _linewidth: f64,
    _font_scale: f64,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    cap_lw_px: f64,
    cap_y_shift: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if capstyle.eq_ignore_ascii_case("butt") || capstyle.is_empty() {
        // 默认：plotters 自身行为已是 butt（端点垂直切断），不需要额外绘制
        return Ok(());
    }
    if points.len() < 2 {
        return Ok(());
    }
    // 应用 y_shift 后的端点（与已绘制的线段严格对齐）
    let p0 = (points[0].0, points[0].1 - cap_y_shift);
    let p1 = (
        points[points.len() - 1].0,
        points[points.len() - 1].1 - cap_y_shift,
    );
    // 内点（用于计算切线方向）也要应用相同 y_shift，否则 cap 的切线方向会偏
    let next1 = (points[1].0, points[1].1 - cap_y_shift);
    let prev_n = (
        points[points.len() - 2].0,
        points[points.len() - 2].1 - cap_y_shift,
    );
    if capstyle.eq_ignore_ascii_case("round") {
        // 圆头：直径 = cap_lw_px（与线段 stroke_w 严格相等），构造 SVG 路径半圆。
        // 为保证光滑，使用 64 段直线逼近整个半圆，肉眼完全无折线感。
        draw_round_cap(
            chart, p0, next1, cap_lw_px, x_min, x_max, y_min, y_max, rgb, true,
        )?;
        draw_round_cap(
            chart, p1, prev_n, cap_lw_px, x_min, x_max, y_min, y_max, rgb, false,
        )?;
        return Ok(());
    }
    if capstyle.eq_ignore_ascii_case("projecting") {
        // 方头：在每个端点沿切线方向延伸 cap_lw_px/2 像素。
        // 端点方向（首段/末段）—— 内点也应用 y_shift
        let (start_pt, start_next) = (p0, next1);
        let (end_pt, end_prev) = (p1, prev_n);
        // 单位方向向量
        let sdx = start_next.0 - start_pt.0;
        let sdy = start_next.1 - start_pt.1;
        let slen = (sdx * sdx + sdy * sdy).sqrt().max(1e-9);
        let sux = sdx / slen;
        let suy = sdy / slen;
        let edx = end_pt.0 - end_prev.0;
        let edy = end_pt.1 - end_prev.1;
        let elen = (edx * edx + edy * edy).sqrt().max(1e-9);
        let eux = edx / elen;
        let euy = edy / elen;
        // 像素/数据单位换算
        let area = chart.plotting_area();
        let dim = area.dim_in_pixel();
        let pw = dim.0 as f64;
        let ph = dim.1 as f64;
        let x_per_pix = if pw > 0.0 { (x_max - x_min) / pw } else { 1.0 };
        let y_per_pix = if ph > 0.0 { (y_max - y_min) / ph } else { 1.0 };
        let cap_px = cap_lw_px / 2.0;
        // 沿切线方向的像素偏移（数据空间）
        // screen_tangent = cap_px * (sux, suy)（在屏幕坐标中）
        // data_tangent = (cap_px * sux * x_per_pix, cap_px * suy * y_per_pix)
        // 法线方向同理
        let s_tan_x = cap_px * sux * x_per_pix;
        let s_tan_y = cap_px * suy * y_per_pix;
        let s_nor_x = cap_px * (-suy) * x_per_pix;
        let s_nor_y = cap_px * (sux) * y_per_pix;
        // 起始端矩形：4 个角点
        //  a: 端点外侧 + 法线 -cap/2
        //  b: 端点外侧 + 法线 +cap/2
        //  c: 端点 + 法线 +cap/2
        //  d: 端点 + 法线 -cap/2
        let sa = (
            start_pt.0 + s_tan_x - s_nor_x,
            start_pt.1 + s_tan_y - s_nor_y,
        );
        let sb = (
            start_pt.0 + s_tan_x + s_nor_x,
            start_pt.1 + s_tan_y + s_nor_y,
        );
        let sc = (start_pt.0 + s_nor_x, start_pt.1 + s_nor_y);
        let sd = (start_pt.0 - s_nor_x, start_pt.1 - s_nor_y);
        chart
            .draw_series(std::iter::once(Polygon::new(
                vec![sa, sb, sc, sd],
                rgb.filled(),
            )))
            .map_err(|e| PyRuntimeError::new_err(format!("Cap square (start): {}", e)))?;
        // 结束端矩形（沿切线反方向延伸）
        let e_tan_x = cap_px * eux * x_per_pix;
        let e_tan_y = cap_px * euy * y_per_pix;
        let e_nor_x = cap_px * (-euy) * x_per_pix;
        let e_nor_y = cap_px * (eux) * y_per_pix;
        let ea = (end_pt.0 + e_tan_x - e_nor_x, end_pt.1 + e_tan_y - e_nor_y);
        let eb = (end_pt.0 + e_tan_x + e_nor_x, end_pt.1 + e_tan_y + e_nor_y);
        let ec = (end_pt.0 + e_nor_x, end_pt.1 + e_nor_y);
        let ed = (end_pt.0 - e_nor_x, end_pt.1 - e_nor_y);
        chart
            .draw_series(std::iter::once(Polygon::new(
                vec![ea, eb, ec, ed],
                rgb.filled(),
            )))
            .map_err(|e| PyRuntimeError::new_err(format!("Cap square (end): {}", e)))?;
        return Ok(());
    }
    // 未知 capstyle：静默忽略
    Ok(())
}

/// 在端点处画一个**实心圆**（full disc）作为端点装饰。
///
/// 圆心位于线段端点，圆盘直径 = `cap_lw_px`（与线段实际线宽一致）。
/// 圆盘的后半（在切线方向指向线段内部）会被线段本身覆盖，
/// 前半（在切线方向指向线段外部）则作为端点凸出。
/// 这种实现确保圆盘与线段**完全契合**，无空隙、无错位。
///
/// **关键：为什么不用 Polygon 逼近？**
/// plotters BitMapBackend 的 `fill_polygon` 是**无 AA 的硬边光栅化**
/// （扫描线算法按"像素中心点是否在多边形内"判断），再多段数也改变不了锯齿本质。
/// 而 `plotters::element::Circle` 走的是 **`draw_circle` + 自带 AA 的边缘像素混合**
/// （`style.color().mix(v)` 做 alpha 渐变），无论多少段多边形都不如这一个调用光滑。
///
/// `endpoint`：线段端点（已应用 y_shift）
/// `cap_lw_px`：直径 = 实际线宽（像素）
/// `_next_point` / `_is_start`：保留参数以维持调用接口一致；圆盘中心对称不再需要切线方向
fn draw_round_cap<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    endpoint: (f64, f64),
    _next_point: (f64, f64),
    cap_lw_px: f64,
    _x_min: f64,
    _x_max: f64,
    _y_min: f64,
    _y_max: f64,
    rgb: &plotters::style::RGBColor,
    _is_start: bool,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    // plotters::element::Circle 接受 (中心坐标, 半径像素, 样式)
    // 内部调用 backend.draw_circle，自带 AA 边缘像素混合（rasterizer::draw_circle）
    // → 圆盘边缘完全光滑，无需任何多边形段数堆叠
    let cx = endpoint.0;
    let cy = endpoint.1;
    // 注意：Circle::new 的 size 是**半径**（像素），不是直径
    let radius_px = (cap_lw_px / 2.0).max(0.5);
    let style: ShapeStyle = rgb.filled();
    let circle_elem = Circle::new((cx, cy), radius_px, style);
    chart
        .draw_series(std::iter::once(circle_elem))
        .map_err(|e| PyRuntimeError::new_err(format!("Cap round circle: {}", e)))?;
    Ok(())
}

#[cfg(test)]
mod hatch_tests {
    use super::*;

    #[test]
    fn test_clip_line_to_polygon_square() {
        // 单位正方形 [0,1]×[0,1]，水平线 y=0.5（dir=(1,0), normal=(0,1), offset=0.5）
        // 预期：1 条交线段 (0,0.5)→(1,0.5)
        let poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
        let segs = clip_line_to_polygon(&poly, (1.0, 0.0), 0.5, (0.0, 1.0));
        assert_eq!(segs.len(), 1, "水平线应交正方形 1 段，got {}", segs.len());
        // 线段两端点 y 应均为 0.5
        assert!((segs[0][0].1 - 0.5).abs() < 1e-9);
        assert!((segs[0][1].1 - 0.5).abs() < 1e-9);
    }

    #[test]
    fn test_clip_line_to_polygon_outside() {
        // 水平线 y=2.0 在正方形外——无交点
        let poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
        let segs = clip_line_to_polygon(&poly, (1.0, 0.0), 2.0, (0.0, 1.0));
        assert_eq!(segs.len(), 0, "外部线应无交点，got {}", segs.len());
    }

    #[test]
    fn test_clip_line_to_polygon_diagonal() {
        // 45° 线（dir=(cos45,sin45), normal=(-sin45,cos45)）偏移 0.5——
        // 穿过正方形上半（非对角退化：过原点的 45° 线沿边共线 denom≈0 跳过，
        // 仅余两顶点 t 相等被 >1e-9 过滤——退化几何）。偏移 0.5 交上两邻边 1 段。
        let r = std::f64::consts::FRAC_1_SQRT_2;
        let poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
        let segs = clip_line_to_polygon(&poly, (r, r), 0.5, (-r, r));
        assert!(!segs.is_empty(), "45° 偏移线应有交点");
        // 交线段应位于正方形内（端点坐标 ∈ [0,1]）
        for seg in &segs {
            for &(px, py) in seg.iter() {
                assert!((-1e-9..=1.0 + 1e-9).contains(&px), "交点 x 越界: {}", px);
                assert!((-1e-9..=1.0 + 1e-9).contains(&py), "交点 y 越界: {}", py);
            }
        }
    }

    #[test]
    fn test_parse_hatch_pattern() {
        assert_eq!(parse_hatch_pattern("/"), vec![(45.0, false)]);
        assert_eq!(parse_hatch_pattern("\\"), vec![(-45.0, false)]);
        assert_eq!(parse_hatch_pattern("|"), vec![(90.0, false)]);
        assert_eq!(parse_hatch_pattern("-"), vec![(0.0, false)]);
        // '+' = 0°+90° 两角度
        let plus = parse_hatch_pattern("+");
        assert_eq!(plus.len(), 2);
        // 'x' = 45°+-45°
        let x = parse_hatch_pattern("x");
        assert_eq!(x.len(), 2);
        // '.' = 点族（is_dots=true）
        let dots = parse_hatch_pattern(".");
        assert_eq!(dots.len(), 1);
        assert!(dots[0].1);
        // 组合去重 'xx' → 2 角度（x 的两个）
        let xx = parse_hatch_pattern("xx");
        assert_eq!(xx.len(), 2, "'xx' 应去重为 x 的 2 角度");
        // 空串 → 空
        assert!(parse_hatch_pattern("").is_empty());
        // 未知字符忽略
        assert!(parse_hatch_pattern("z").is_empty());
    }

    // ==================== clip_path 原语测试（2026-12-31） ====================

    #[test]
    fn test_sutherland_hodgman_fully_inside() {
        // subject 完全在 clip 内 → 原样返回
        let subject = [(2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0)];
        let clip = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let out = sutherland_hodgman_clip(&subject, &clip);
        assert_eq!(out.len(), 4);
        assert!((out[0].0 - 2.0).abs() < 1e-9);
        assert!((out[0].1 - 2.0).abs() < 1e-9);
    }

    #[test]
    fn test_sutherland_hodgman_fully_outside() {
        // subject 完全在 clip 外 → 空
        let subject = [(20.0, 20.0), (30.0, 20.0), (30.0, 30.0), (20.0, 30.0)];
        let clip = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let out = sutherland_hodgman_clip(&subject, &clip);
        assert!(out.is_empty(), "完全在外应裁剪为空: {:?}", out);
    }

    #[test]
    fn test_sutherland_hodgman_partial_overlap() {
        // subject 部分在 clip 内（左半 x<5 在 clip [0,10] 内，右半 x>10 在外）
        // subject: [(5,0),(15,0),(15,10),(5,10)]，clip: [0,10]×[0,10]
        // 裁剪结果应为 [0,10]×[0,10] 的左半：x∈[5,10]
        let subject = [(5.0, 0.0), (15.0, 0.0), (15.0, 10.0), (5.0, 10.0)];
        let clip = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let out = sutherland_hodgman_clip(&subject, &clip);
        assert!(!out.is_empty(), "部分重叠应有裁剪结果");
        // 所有输出顶点 x ≤ 10（clip 右界）
        for &(px, _) in &out {
            assert!(px <= 10.0 + 1e-9, "裁剪后 x 越界: {}", px);
            assert!(px >= -1e-9, "裁剪后 x 负越界: {}", px);
        }
    }

    #[test]
    fn test_sutherland_hodgman_triangle_clip() {
        // 三角形 clip 裁剪方形 subject
        let subject = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let clip = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0)]; // 左下三角形
        let out = sutherland_hodgman_clip(&subject, &clip);
        assert!(!out.is_empty());
        // 裁剪结果应在三角形内（x + y ≤ 10 近似）
        for &(px, py) in &out {
            assert!(
                px + py <= 10.0 + 1e-6,
                "裁剪顶点在三角形外: ({}, {})",
                px,
                py
            );
        }
    }

    #[test]
    fn test_sutherland_hodgman_degenerate() {
        // 顶点不足 → 原样返回（不裁剪）
        let subject = [(0.0, 0.0), (1.0, 1.0)]; // < 3 顶点
        let clip = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let out = sutherland_hodgman_clip(&subject, &clip);
        assert_eq!(out.len(), 2, "退化 subject 应原样返回");
    }

    #[test]
    fn test_point_in_polygon_inside() {
        // 点在方形内
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        assert!(point_in_polygon((5.0, 5.0), &poly));
        assert!(point_in_polygon((0.1, 0.1), &poly)); // 近角内侧
    }

    #[test]
    fn test_point_in_polygon_outside() {
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        assert!(!point_in_polygon((15.0, 5.0), &poly)); // 右外
        assert!(!point_in_polygon((5.0, 15.0), &poly)); // 上外
        assert!(!point_in_polygon((-1.0, -1.0), &poly)); // 左下外
    }

    #[test]
    fn test_point_in_polygon_triangle() {
        // 三角形内/外判定
        let poly = [(0.0, 0.0), (10.0, 0.0), (5.0, 10.0)];
        assert!(point_in_polygon((5.0, 3.0), &poly)); // 内
        assert!(!point_in_polygon((5.0, 12.0), &poly)); // 上外
        assert!(!point_in_polygon((9.0, 9.0), &poly)); // 右上外（斜边外）
    }

    #[test]
    fn test_point_in_polygon_degenerate() {
        // 顶点不足 → 保守视为在内（不裁剪）
        let poly = [(0.0, 0.0), (1.0, 1.0)];
        assert!(point_in_polygon((100.0, 100.0), &poly));
    }

    // ==================== Cyrus-Beck / polyline clipper 测试（2026-12-31） ====================

    #[test]
    fn test_clip_segment_fully_inside() {
        // 线段完全在方形内 → 原样返回
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let out = clip_segment_to_convex_polygon((2.0, 2.0), (4.0, 4.0), &poly);
        assert!(out.is_some());
        let (a, b) = out.unwrap();
        assert!((a.0 - 2.0).abs() < 1e-9 && (a.1 - 2.0).abs() < 1e-9);
        assert!((b.0 - 4.0).abs() < 1e-9 && (b.1 - 4.0).abs() < 1e-9);
    }

    #[test]
    fn test_clip_segment_fully_outside() {
        // 线段完全在方形外 → None
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        assert!(clip_segment_to_convex_polygon((20.0, 20.0), (30.0, 30.0), &poly).is_none());
    }

    #[test]
    fn test_clip_segment_partial_crossing() {
        // 线段跨越方形右边界（x=10）：A=(5,5) 内，B=(15,5) 外 → 裁剪到 (10,5)
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        let out = clip_segment_to_convex_polygon((5.0, 5.0), (15.0, 5.0), &poly);
        assert!(out.is_some());
        let (a, b) = out.unwrap();
        assert!((a.0 - 5.0).abs() < 1e-9, "起点应在内: {:?}", a);
        assert!((b.0 - 10.0).abs() < 1e-9, "终点应裁到边界 x=10: {:?}", b);
        assert!((b.1 - 5.0).abs() < 1e-9);
    }

    #[test]
    fn test_clip_segment_triangle() {
        // 三角形 clip：线段从内穿到斜边外
        let poly = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0)]; // 左下三角形（x+y≤10）
        // A=(2,2) 内（2+2=4≤10），B=(8,8) 外（8+8=16>10）→ 裁到斜边 x+y=10
        let out = clip_segment_to_convex_polygon((2.0, 2.0), (8.0, 8.0), &poly);
        assert!(out.is_some());
        let (_, b) = out.unwrap();
        assert!(
            (b.0 + b.1 - 10.0).abs() < 1e-6,
            "终点应在斜边 x+y=10: {:?}",
            b
        );
    }

    #[test]
    fn test_clip_polyline_partial() {
        // 折线部分在 clip 内：水平线 y=5 从 x=0 到 x=10，clip 左半 x∈[0,5]
        // → 仅 [0,5] 段保留
        let poly = [(0.0, 0.0), (5.0, 0.0), (5.0, 10.0), (0.0, 10.0)];
        let polyline = [(0.0, 5.0), (10.0, 5.0)];
        let segs = clip_polyline_to_polygon(&polyline, &poly);
        assert_eq!(segs.len(), 1, "应保留 1 段: {:?}", segs);
        let seg = &segs[0];
        assert!((seg[0].0 - 0.0).abs() < 1e-9);
        assert!(
            (seg.last().unwrap().0 - 5.0).abs() < 1e-9,
            "右端应裁到 x=5: {:?}",
            seg
        );
    }

    #[test]
    fn test_clip_polyline_fully_outside() {
        // 折线完全在 clip 外 → 空结果
        let poly = [(0.0, 0.0), (5.0, 0.0), (5.0, 10.0), (0.0, 10.0)];
        let polyline = [(20.0, 5.0), (30.0, 5.0)];
        let segs = clip_polyline_to_polygon(&polyline, &poly);
        assert!(segs.is_empty(), "完全在外应空: {:?}", segs);
    }

    #[test]
    fn test_clip_polyline_gap_segmentation() {
        // 折线穿越 clip 两次（进-出-进）→ 2 段（gap 断开）
        // clip 方形 [0,10]×[0,10]；折线 y=5：x 从 -5 → 15（穿入-穿出-再穿入不可能，
        // 用 V 形：(-5,5)→(5,5)→(15,5) 实际是单段穿入穿出=1 段。改用 U 形测试 gap）
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        // 折线：(-5,5)→(5,5)→(5,15)→(15,15)：第一段穿入方形（保留 [0,5]），
        // 第二段 (5,5)→(5,15) 穿过上边界（保留 [5,10]），第三段 (5,15)→(15,15) 全外
        let polyline = [(-5.0, 5.0), (5.0, 5.0), (5.0, 15.0), (15.0, 15.0)];
        let segs = clip_polyline_to_polygon(&polyline, &poly);
        // 连续 in-bounds：(-5,5)→(5,5) 裁为 (0,5)→(5,5)；(5,5)→(5,15) 裁为 (5,5)→(5,10)
        // 这两段连续（(5,5) 衔接）→ 合并 1 段；(5,15)→(15,15) 全外 → 断开
        assert!(!segs.is_empty());
        // 所有保留顶点在方形内（含边界容差）
        for seg in &segs {
            for &(px, py) in seg {
                assert!((-1e-9..=10.0 + 1e-9).contains(&px), "x 越界: {}", px);
                assert!((-1e-9..=10.0 + 1e-9).contains(&py), "y 越界: {}", py);
            }
        }
    }

    #[test]
    fn test_clip_polyline_degenerate() {
        // 顶点不足 / clip 退化 → 原样返回
        let poly = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
        // 单点折线 → 空
        assert!(clip_polyline_to_polygon(&[(5.0, 5.0)], &poly).is_empty());
        // clip 退化（2 顶点）→ 原样返回单段
        let segs = clip_polyline_to_polygon(
            &[(0.0, 0.0), (1.0, 1.0), (2.0, 0.0)],
            &[(0.0, 0.0), (1.0, 1.0)],
        );
        assert_eq!(segs.len(), 1);
        assert_eq!(segs[0].len(), 3);
    }
}
