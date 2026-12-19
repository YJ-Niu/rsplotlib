//! 颜色条 (colorbar) 渲染模块
//!
//! 颜色条从父子图数据区「窃取」一条空间后，紧贴数据区绘制渐变色带 + 边框 +
//! 刻度 + 刻度值（+ 可选轴标签 + 越界三角端）。竖直（location right/left）色带
//! 沿 y 方向，水平（location top/bottom）沿 x 方向。直接在 figure 根绘图区
//! (`root`) 上以绝对像素坐标绘制。颜色取自统一入口 `colormap_color`，与
//! scatter / imshow 的取色完全一致。

use plotters::coord::Shift;
use plotters::prelude::*;
use plotters::style::text_anchor::{HPos, Pos, VPos};
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

use crate::core::colormap::colormap_color;
use crate::core::colors::{RgbColor, to_plotters_color};
use crate::figure::axes::{AXIS_LABEL_FONT_SCALE, ColorbarSpec, DEFAULT_FONT_SCALE, scale_font};
use crate::figure::axes_mesh::nice_ticks;
use crate::utils::font_stack;
use crate::utils::mathtext;

/// 颜色条刻度短线长度（超采样像素），与图形层预算计算保持一致。
pub fn colorbar_tick_len(ss: f64) -> f64 {
    (8.0 * ss).max(4.0)
}

/// 将刻度数值格式化为简洁字符串（步长自适应小数位——mpl 对齐，委托
/// axes_mesh::format_linear_tick_step；`step` 由调用方从刻度序列推导）。
fn fmt_tick(v: f64, step: Option<f64>) -> String {
    crate::figure::axes_mesh::format_linear_tick_step(v, step)
}

/// 对数刻度值：[vmin, vmax] 内的 10 的整数幂（如 [0.01,100] -> 0.01,0.1,1,10,100）。
/// 值域非正或无整幂落入时退回线性 `nice_ticks`。
fn log_decade_ticks(vmin: f64, vmax: f64) -> Vec<f64> {
    let (lo, hi) = (vmin.min(vmax), vmin.max(vmax));
    if lo <= 0.0 || hi <= 0.0 {
        return nice_ticks(vmin, vmax);
    }
    let e_lo = lo.log10().floor() as i32;
    let e_hi = hi.log10().ceil() as i32;
    let mut out = Vec::new();
    for e in e_lo..=e_hi {
        let v = 10f64.powi(e);
        if v >= lo * (1.0 - 1e-9) && v <= hi * (1.0 + 1e-9) {
            out.push(v);
        }
    }
    if out.is_empty() {
        nice_ticks(vmin, vmax)
    } else {
        out
    }
}

/// 对数刻度标签：10 的整数幂用简洁十进制（0.01 / 0.1 / 1 / 10 / 100），
/// |指数| 过大时用科学计数；非整幂退回通用简洁格式。
fn fmt_log_tick(v: f64) -> String {
    if v <= 0.0 {
        return crate::figure::axes_mesh::format_linear_tick(v);
    }
    let e = v.log10().round() as i32;
    if (10f64.powi(e) - v).abs() > v.abs() * 1e-6 {
        return crate::figure::axes_mesh::format_linear_tick(v);
    }
    if (-4..=6).contains(&e) {
        if e >= 0 {
            format!("{}", 10f64.powi(e) as i64)
        } else {
            format!("{:.*}", (-e) as usize, v)
        }
    } else if e >= 0 {
        format!("1e+{:02}", e)
    } else {
        format!("1e-{:02}", -e)
    }
}

/// 值 v 在色带上的归一化位置 [0,1]。线性: (v-vmin)/span；对数: 按 ln 插值。
fn bar_frac(v: f64, vmin: f64, vmax: f64, is_log: bool) -> f64 {
    if is_log && vmin > 0.0 && vmax > 0.0 {
        let d = vmax.ln() - vmin.ln();
        if d.abs() < 1e-12 {
            0.0
        } else {
            (v.ln() - vmin.ln()) / d
        }
    } else {
        let span = vmax - vmin;
        if span.abs() < 1e-12 {
            0.0
        } else {
            (v - vmin) / span
        }
    }
}

/// 颜色条刻度值序列（第十二批提取为 pub——enable_colorbar_ex format
/// callable 预计算共用确定性序列）：显式 ticks 优先；自动 = log decade /
/// linear nice_ticks。
pub fn colorbar_tick_values(spec: &ColorbarSpec) -> Vec<f64> {
    let is_log = spec.is_log();
    spec.ticks.clone().unwrap_or_else(|| {
        if is_log {
            log_decade_ticks(spec.vmin, spec.vmax)
        } else {
            nice_ticks(spec.vmin, spec.vmax)
        }
    })
}

/// 颜色条刻度值与其显示标签：对数模式取 10 的幂并用对数标签，否则线性 nice_ticks。
/// 用户显式 ticks / format 优先；第十二批：tick_labels 预计算优先（format
/// callable/Formatter——enable 期计算——渲染零 py 依赖）。
fn colorbar_ticks_labels(spec: &ColorbarSpec) -> Vec<(f64, String)> {
    let is_log = spec.is_log();
    let ticks = colorbar_tick_values(spec);
    // 步长自适应小数位（mpl 对齐——从刻度序列推导步长）
    let step = crate::figure::axes_mesh::tick_step(&ticks);
    ticks
        .into_iter()
        .enumerate()
        .map(|(i, v)| {
            let label = if let Some(lbls) = &spec.tick_labels
                && let Some(l) = lbls.get(i)
            {
                l.clone()
            } else if is_log && spec.format.is_none() {
                fmt_log_tick(v)
            } else {
                fmt_colorbar_tick(v, spec.format.as_deref(), step)
            };
            (v, label)
        })
        .collect()
}

/// 按 matplotlib `format` 参数格式化刻度值。
///
/// 支持 None（缺省简洁格式）、C 风格 `%[.prec][efgEFG]`（如 `%4.2e`、`%.3f`）与
/// 新式 `{x:.2e}` / `{:.2f}`。无法识别的格式回退到缺省简洁格式。
pub fn fmt_colorbar_tick(v: f64, format: Option<&str>, step: Option<f64>) -> String {
    match format {
        None => fmt_tick(v, step),
        Some(spec) => format_with_spec(v, spec).unwrap_or_else(|| fmt_tick(v, step)),
    }
}

fn format_with_spec(v: f64, spec: &str) -> Option<String> {
    let ty = spec
        .chars()
        .rev()
        .find(|c| matches!(c, 'e' | 'E' | 'f' | 'F' | 'g' | 'G'))?;
    let prec = spec.find('.').and_then(|dot| {
        let digits: String = spec[dot + 1..]
            .chars()
            .take_while(|c| c.is_ascii_digit())
            .collect();
        digits.parse::<usize>().ok()
    });
    let p = prec.unwrap_or(6);
    let s = match ty {
        'f' | 'F' => format!("{:.*}", p, v),
        'e' => format!("{:.*e}", p, v),
        'E' => format!("{:.*E}", p, v),
        'g' | 'G' => {
            let t = format!("{:.*}", p, v);
            t.trim_end_matches('0').trim_end_matches('.').to_string()
        }
        _ => return None,
    };
    Some(s)
}

/// 绘制颜色条：在数据区某侧（location）外侧绘制渐变色带 + 刻度 + 标签。
///
/// 外部放置（2026-12-19 数据区偏小根因修复）：色带条带在数据区缘**外侧**
/// （cell 缘内缩 budget 预留），数据区尺寸不被压缩——与 mpl axes 外置几何一致。
///
/// # 参数
///
/// - `root`: figure 根绘图区（绝对像素坐标）
/// - `spec`: 颜色条完整配置（cmap / 值域 / location / shrink / extend / ticks / label 等）
/// - `thickness`: 色带短边厚度（超采样像素，由图形层依 fraction 预算得出）
/// - `pad_px`: 色带与数据区之间的间隙（超采样像素）
/// - `cb_offset`: 数据区缘到色带条带起点的额外偏移（= 布局预算 budget——cell
///   缘内缩预留的色带条带宽度）；0 等价旧内部放置行为
/// - `data_left/right/top/bottom`: 父数据区四边的绝对像素坐标
/// - `font_scale`: 字体缩放系数
/// - `ss`: 超采样系数
#[allow(clippy::too_many_arguments)]
pub fn draw_colorbar_ex<DB: DrawingBackend>(
    root: &DrawingArea<DB, Shift>,
    spec: &ColorbarSpec,
    thickness: f64,
    pad_px: f64,
    cb_offset: f64,
    data_left: f64,
    data_right: f64,
    data_top: f64,
    data_bottom: f64,
    font_scale: f64,
    ss: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if spec.is_horizontal() {
        draw_horizontal(
            root,
            spec,
            thickness,
            pad_px,
            cb_offset,
            data_left,
            data_right,
            data_top,
            data_bottom,
            font_scale,
            ss,
        )
    } else {
        draw_vertical(
            root,
            spec,
            thickness,
            pad_px,
            cb_offset,
            data_left,
            data_right,
            data_top,
            data_bottom,
            font_scale,
            ss,
        )
    }
}

/// 竖直色带（location right/left）：长轴沿 y，顶端=vmax，底端=vmin。
/// `cb_offset`：数据区缘到色带条带起点的额外偏移（外部放置——cell 缘内缩
/// 预留；0 = 内部放置旧行为）。
#[allow(clippy::too_many_arguments)]
fn draw_vertical<DB: DrawingBackend>(
    root: &DrawingArea<DB, Shift>,
    spec: &ColorbarSpec,
    thickness: f64,
    pad_px: f64,
    cb_offset: f64,
    data_left: f64,
    data_right: f64,
    data_top: f64,
    data_bottom: f64,
    font_scale: f64,
    ss: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let border = RGBColor(60, 60, 60);
    let text_color = RGBColor(0, 0, 0);
    let font_size = scale_font(10.0 * DEFAULT_FONT_SCALE, font_scale);
    // 2026-12-19：刻度值字号减 10%（用户「colorbar 刻度值文字大小减 10%」——
    // 10.0→9.0；font_size 保持原值供标签默认字号（406）——仅刻度值缩小）
    let tick_font_size = scale_font(9.0 * DEFAULT_FONT_SCALE, font_scale);
    let tick_len = colorbar_tick_len(ss);
    let cmap = spec.cmap.as_str();
    let (vmin, vmax) = (spec.vmin, spec.vmax);
    let extend_min = matches!(spec.extend.as_str(), "both" | "min");
    let extend_max = matches!(spec.extend.as_str(), "both" | "max");
    let on_left = spec.location == "left";

    let full_len = (data_bottom - data_top).max(1.0);
    let bar_len = (full_len * spec.shrink).max(1.0);
    let cy = (data_top + data_bottom) / 2.0;
    let bar_top = cy - bar_len / 2.0;
    let bar_bottom = cy + bar_len / 2.0;
    // 2026-12-19 外部放置：bar 定位 = 数据区缘 ± (pad_px + cb_offset)——
    // 色带条带落在 cell 缘内缩预留带内（数据区不压缩）。
    let (bar_left, bar_right) = if on_left {
        let r = data_left - pad_px - cb_offset;
        (r - thickness, r)
    } else {
        let l = data_right + pad_px + cb_offset;
        (l, l + thickness)
    };
    let ext = bar_len * 0.05;

    // 渐变：逐像素行；顶=vmax(t=1)，底=vmin(t=0)。
    let steps = bar_len.ceil().max(1.0) as i32;
    for k in 0..steps {
        let y_a = bar_top + bar_len * (k as f64) / (steps as f64);
        let y_b = bar_top + bar_len * ((k + 1) as f64) / (steps as f64);
        let t = 1.0 - (k as f64 + 0.5) / (steps as f64);
        let c = colormap_color(cmap, t);
        root.draw(&Rectangle::new(
            [
                (bar_left.round() as i32, y_a.round() as i32),
                (bar_right.round() as i32, y_b.round() as i32),
            ],
            spec.alpha.map_or_else(
                || RGBColor(c.0, c.1, c.2).filled(),
                |a| RGBColor(c.0, c.1, c.2).mix(a).filled(),
            ),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar bar: {}", e)))?;
    }

    // 越界三角端：max 端在顶（向上），min 端在底（向下）。
    let cx = (bar_left + bar_right) / 2.0;
    if extend_max {
        let c = colormap_color(cmap, 1.0);
        root.draw(&Polygon::new(
            vec![
                (bar_left.round() as i32, bar_top.round() as i32),
                (bar_right.round() as i32, bar_top.round() as i32),
                (cx.round() as i32, (bar_top - ext).round() as i32),
            ],
            spec.alpha.map_or_else(
                || RGBColor(c.0, c.1, c.2).filled(),
                |a| RGBColor(c.0, c.1, c.2).mix(a).filled(),
            ),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar extend: {}", e)))?;
    }
    if extend_min {
        let c = colormap_color(cmap, 0.0);
        root.draw(&Polygon::new(
            vec![
                (bar_left.round() as i32, bar_bottom.round() as i32),
                (bar_right.round() as i32, bar_bottom.round() as i32),
                (cx.round() as i32, (bar_bottom + ext).round() as i32),
            ],
            spec.alpha.map_or_else(
                || RGBColor(c.0, c.1, c.2).filled(),
                |a| RGBColor(c.0, c.1, c.2).mix(a).filled(),
            ),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar extend: {}", e)))?;
    }

    // 刻度 + 刻度值（色带外侧）
    let ticks = colorbar_ticks_labels(spec);
    let is_log = spec.is_log();
    let (lo, hi) = (vmin.min(vmax), vmin.max(vmax));
    let mut tick_label_w = 0.0f64;
    for (v, label) in &ticks {
        let v = *v;
        if v < lo - 1e-9 || v > hi + 1e-9 {
            continue;
        }
        let frac = bar_frac(v, vmin, vmax, is_log);
        let y = bar_bottom - bar_len * frac;
        let (tick_x0, tick_x1, label_x, hpos) = if on_left {
            (
                bar_left,
                bar_left - tick_len,
                // 2026-12-19：3ss→1ss（mpl tight 下 colorbar→frame gap=0；
                // 与 figure.rs tick_gap 预算同步）
                bar_left - tick_len - 1.0 * ss,
                HPos::Right,
            )
        } else {
            (
                bar_right,
                bar_right + tick_len,
                bar_right + tick_len + 1.0 * ss,
                HPos::Left,
            )
        };
        root.draw(&PathElement::new(
            vec![
                (tick_x0.round() as i32, y.round() as i32),
                (tick_x1.round() as i32, y.round() as i32),
            ],
            border.stroke_width(1),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar tick: {}", e)))?;

        let fam = font_stack::select_family(label);
        // 2026-12-19：刻度值字号减 10%（tick_font_size——测量与绘制同源，
        // 与 figure.rs cb_font 预算同步防重叠）
        if let Ok((w, _)) = (fam.as_str(), tick_font_size).into_font().box_size(label) {
            tick_label_w = tick_label_w.max(w as f64);
        }
        let style: TextStyle = (fam.as_str(), tick_font_size)
            .into_font()
            .color(&text_color)
            .pos(Pos::new(hpos, VPos::Center));
        root.draw_text(label, &style, (label_x.round() as i32, y.round() as i32))
            .map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to draw colorbar tick label: {}", e))
            })?;
    }

    // 轴标签（竖排，在刻度值外侧）——set_label 扩参消费（2026-12-18）：
    // labelpad 额外间距/fontsize/color/rotation。统一走 draw_math_area
    // （rotation 经 glyph_cache 逐像素旋转）。
    //
    // 2026-12-19 方向对齐 mpl：竖直色带标签默认 **90°（顺时针，自上而下
    // 阅读）**——此前 270°（自下而上）与 ylabel 同向，与 mpl 竖直 colorbar
    // 默认（顺时针）相反。显式 rotation=270 同样映射为顺时针 90°（用户脚本
    // vswr_analyze.py 语义——「和 ylabel 一样竖着排列，不过方向相反，顺时针
    // 旋转 90°」）；其余角度直通（rsplotlib CCW 角）。水平色带
    // （draw_horizontal）rotation=0 默认不受影响。
    if !spec.label.is_empty() {
        // 2026-12-19：默认回退乘 AXIS_LABEL_FONT_SCALE（用户「set_label 字体
        // 大小减小 15%」）；显式 label_fontsize 原值。
        let label_fs = spec
            .label_fontsize
            .map(|s| scale_font(s * DEFAULT_FONT_SCALE, font_scale))
            .unwrap_or((font_size * AXIS_LABEL_FONT_SCALE).round());
        let label_col = spec.label_color.unwrap_or(RgbColor(0, 0, 0));
        let extra_pad = spec.label_pad.unwrap_or(0.0) * font_scale;
        // 默认 90°（顺时针自上而下——mpl 竖直 colorbar 默认）；显式
        // rotation=270 映射为顺时针 90°（与默认同向——用户脚本
        // vswr_analyze.py 语义）；其余角度直通（rsplotlib CCW 角）。
        let rot = match spec.label_rotation {
            Some(270.0) | None => 90.0,
            Some(r) => r,
        };
        // 2026-12-19：90°/270°（竖直排布）改走 plotters 原生 FontTransform
        // 旋转（HPos/VPos 锚点语义完整——与 ylabel/secondary 同款机制）。
        // 此前 draw_math_area + glyph_cache 路径的旋转锚点是「逐字形包围盒
        // 左上角、pos 仅平移」——HAlign/VAlign 对旋转后文本不生效，标签
        // 恒绘于锚点右侧 → 与刻度值重叠（多轮预算修正无效的根因）。
        // 非 90° 倍数角保持 glyph_cache 路径（FontTransform 仅支持 90°
        // 倍数——既有子集记录）。
        if (rot - 90.0).abs() < 0.5 || (rot - 270.0).abs() < 0.5 || (rot + 90.0).abs() < 0.5 {
            // Rotate90（plotters：文字顺时针竖排、自上而下阅读——与 mpl
            // 竖直 colorbar 默认一致）；HPos::Left = 文字块左缘在锚点 x，
            // 向右（朝刻度值反方向？否——朝色带方向）延伸一个块高。
            // 锚点 = 刻度值外缘 + 3ss + extra_pad（2026-12-19 item 3：间距
            // 6ss→3ss 减半——用户「label 和 colorbar 刻度值之前的间距减小
            // 50%」；预算 label_col 同公式：块高 = rotated_label_extent 实测）。
            let label_x = if on_left {
                // 2026-12-19：3ss→1ss（与 figure.rs label_col 预算同步）
                bar_left - tick_len - 1.0 * ss - tick_label_w - 1.0 * ss - extra_pad
            } else {
                bar_right + tick_len + 1.0 * ss + tick_label_w + 1.0 * ss + extra_pad
            };
            let fam = font_stack::select_family(&spec.label);
            // 2026-12-19 偏下根治（像素扫描实测：原生偏下 +59px；+dy_off 补偿
            // 后偏下 +111px——方向反了，正确为**向上** -(block_h - text_h)/2）。
            // plotters VPos::Center 的 dy 只补偿未旋转字高的一半，Rotate90 后
            // 文本块沿竖直展开 block_h——重心落在锚点下方，需锚点上移。
            let (dy_off, _block_h) =
                mathtext::rotated_label_dy_offset(&spec.label, label_fs, Some(fam.as_str()));
            // 2026-12-19：fontweight='bold' 显式加粗（FontDesc.style 在 .color()
            // 前应用——TextStyle 无 style 方法）
            let font = (fam.as_str(), label_fs).into_font();
            let font = if mathtext::is_bold_weight(spec.label_font_weight.as_deref()) {
                font.style(plotters::style::FontStyle::Bold)
            } else {
                font
            };
            let style: TextStyle = font
                .color(&to_plotters_color(label_col))
                .transform(FontTransform::Rotate90)
                .pos(Pos::new(HPos::Left, VPos::Center));
            root.draw_text(
                &spec.label,
                &style,
                (label_x.round() as i32, (cy - dy_off).round() as i32),
            )
            .map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to draw colorbar label: {}", e))
            })?;
        } else {
            mathtext::draw_math_area(
                root,
                if on_left {
                    bar_left - tick_len - 3.0 * ss - tick_label_w - 3.0 * ss - extra_pad
                } else {
                    bar_right + tick_len + 3.0 * ss + tick_label_w + 3.0 * ss + extra_pad
                },
                cy,
                &spec.label,
                label_fs,
                to_plotters_color(label_col),
                Some(font_stack::select_family(&spec.label).as_str()),
                mathtext::HAlign::Center,
                mathtext::VAlign::Center,
                rot,
                mathtext::is_bold_weight(spec.label_font_weight.as_deref()),
            )?;
        }
    }

    Ok(())
}

/// 水平色带（location top/bottom）：长轴沿 x，左端=vmin，右端=vmax。
/// `cb_offset`：数据区缘到色带条带起点的额外偏移（外部放置；0 = 旧行为）。
#[allow(clippy::too_many_arguments)]
fn draw_horizontal<DB: DrawingBackend>(
    root: &DrawingArea<DB, Shift>,
    spec: &ColorbarSpec,
    thickness: f64,
    pad_px: f64,
    cb_offset: f64,
    data_left: f64,
    data_right: f64,
    data_top: f64,
    data_bottom: f64,
    font_scale: f64,
    ss: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let border = RGBColor(60, 60, 60);
    let text_color = RGBColor(0, 0, 0);
    let font_size = scale_font(10.0 * DEFAULT_FONT_SCALE, font_scale);
    // 2026-12-19：刻度值字号减 10%（同竖直臂——仅刻度值，标签默认字号不变）
    let tick_font_size = scale_font(9.0 * DEFAULT_FONT_SCALE, font_scale);
    let tick_len = colorbar_tick_len(ss);
    let cmap = spec.cmap.as_str();
    let (vmin, vmax) = (spec.vmin, spec.vmax);
    let extend_min = matches!(spec.extend.as_str(), "both" | "min");
    let extend_max = matches!(spec.extend.as_str(), "both" | "max");
    let on_top = spec.location == "top";

    let full_len = (data_right - data_left).max(1.0);
    let bar_len = (full_len * spec.shrink).max(1.0);
    let cx = (data_left + data_right) / 2.0;
    let bar_left = cx - bar_len / 2.0;
    let bar_right = cx + bar_len / 2.0;
    // 2026-12-19 外部放置：bar 定位 = 数据区缘 ± (pad_px + cb_offset)。
    let (bar_top, bar_bottom) = if on_top {
        let b = data_top - pad_px - cb_offset;
        (b - thickness, b)
    } else {
        let t = data_bottom + pad_px + cb_offset;
        (t, t + thickness)
    };
    let ext = bar_len * 0.05;

    // 渐变：逐像素列；左=vmin(t=0)，右=vmax(t=1)。
    let steps = bar_len.ceil().max(1.0) as i32;
    for k in 0..steps {
        let x_a = bar_left + bar_len * (k as f64) / (steps as f64);
        let x_b = bar_left + bar_len * ((k + 1) as f64) / (steps as f64);
        let t = (k as f64 + 0.5) / (steps as f64);
        let c = colormap_color(cmap, t);
        root.draw(&Rectangle::new(
            [
                (x_a.round() as i32, bar_top.round() as i32),
                (x_b.round() as i32, bar_bottom.round() as i32),
            ],
            spec.alpha.map_or_else(
                || RGBColor(c.0, c.1, c.2).filled(),
                |a| RGBColor(c.0, c.1, c.2).mix(a).filled(),
            ),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar bar: {}", e)))?;
    }

    // 越界三角端：min 端在左（向左），max 端在右（向右）。
    let cyy = (bar_top + bar_bottom) / 2.0;
    if extend_min {
        let c = colormap_color(cmap, 0.0);
        root.draw(&Polygon::new(
            vec![
                (bar_left.round() as i32, bar_top.round() as i32),
                (bar_left.round() as i32, bar_bottom.round() as i32),
                ((bar_left - ext).round() as i32, cyy.round() as i32),
            ],
            spec.alpha.map_or_else(
                || RGBColor(c.0, c.1, c.2).filled(),
                |a| RGBColor(c.0, c.1, c.2).mix(a).filled(),
            ),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar extend: {}", e)))?;
    }
    if extend_max {
        let c = colormap_color(cmap, 1.0);
        root.draw(&Polygon::new(
            vec![
                (bar_right.round() as i32, bar_top.round() as i32),
                (bar_right.round() as i32, bar_bottom.round() as i32),
                ((bar_right + ext).round() as i32, cyy.round() as i32),
            ],
            spec.alpha.map_or_else(
                || RGBColor(c.0, c.1, c.2).filled(),
                |a| RGBColor(c.0, c.1, c.2).mix(a).filled(),
            ),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar extend: {}", e)))?;
    }

    // 刻度 + 刻度值（色带外侧）
    let ticks = colorbar_ticks_labels(spec);
    let is_log = spec.is_log();
    let (lo, hi) = (vmin.min(vmax), vmin.max(vmax));
    for (v, label) in &ticks {
        let v = *v;
        if v < lo - 1e-9 || v > hi + 1e-9 {
            continue;
        }
        let frac = bar_frac(v, vmin, vmax, is_log);
        let x = bar_left + bar_len * frac;
        let (ty0, ty1, label_y, vpos) = if on_top {
            (
                bar_top,
                bar_top - tick_len,
                // 2026-12-19：3ss→1ss（mpl tight 下 colorbar→frame gap=0；
                // 与 figure.rs tick_gap 预算同步）
                bar_top - tick_len - 1.0 * ss,
                VPos::Bottom,
            )
        } else {
            (
                bar_bottom,
                bar_bottom + tick_len,
                // 2026-12-19：3ss→1ss（与 figure.rs tick_gap 预算同步）
                bar_bottom + tick_len + 1.0 * ss,
                VPos::Top,
            )
        };
        root.draw(&PathElement::new(
            vec![
                (x.round() as i32, ty0.round() as i32),
                (x.round() as i32, ty1.round() as i32),
            ],
            border.stroke_width(1),
        ))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw colorbar tick: {}", e)))?;

        let fam = font_stack::select_family(label);
        // 2026-12-19：刻度值字号减 10%（tick_font_size——同竖直臂）
        let style: TextStyle = (fam.as_str(), tick_font_size)
            .into_font()
            .color(&text_color)
            .pos(Pos::new(HPos::Center, vpos));
        root.draw_text(label, &style, (x.round() as i32, label_y.round() as i32))
            .map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to draw colorbar tick label: {}", e))
            })?;
    }

    // 轴标签（水平，在刻度值外侧）——set_label 扩参消费（同竖直分支：
    // labelpad/fontsize/color/rotation——默认 0° 水平，显式 rotation 直通）
    if !spec.label.is_empty() {
        // 默认回退乘 AXIS_LABEL_FONT_SCALE（同竖直分支——item 1）
        let label_fs = spec
            .label_fontsize
            .map(|s| scale_font(s * DEFAULT_FONT_SCALE, font_scale))
            .unwrap_or((font_size * AXIS_LABEL_FONT_SCALE).round());
        let label_col = spec.label_color.unwrap_or(RgbColor(0, 0, 0));
        let extra_pad = spec.label_pad.unwrap_or(0.0) * font_scale;
        // 2026-12-19：标签-刻度值间距 3ss/2ss→1ss（与 figure.rs label_col 预算
        // 及竖直分支同步——mpl tight 下 colorbar 装饰 gap≈0）
        let label_y = if on_top {
            bar_top - tick_len - 1.0 * ss - label_fs - 1.0 * ss - extra_pad
        } else {
            bar_bottom + tick_len + 1.0 * ss + label_fs + 1.0 * ss + extra_pad
        };
        let rot = spec.label_rotation.unwrap_or(0.0);
        // 2026-12-19：90°/270° 竖直排布同竖直分支改 FontTransform 原生路径
        // （glyph_cache 旋转锚点缺陷——见竖直分支注释）。水平默认 0° 与
        // 其余角度保持 draw_math_area 路径。
        if (rot - 90.0).abs() < 0.5 || (rot - 270.0).abs() < 0.5 || (rot + 90.0).abs() < 0.5 {
            let fam = font_stack::select_family(&spec.label);
            // 2026-12-19 偏下根治（同竖直分支——实测 +dy 方向反了，正确向上）：
            // Rotate90 → 锚点上移 (block_h - text_h)/2；Rotate270（镜像）→ 下移。
            let is_270 = (rot - 270.0).abs() < 0.5 || (rot + 90.0).abs() < 0.5;
            let (dy_off, _block_h) =
                mathtext::rotated_label_dy_offset(&spec.label, label_fs, Some(fam.as_str()));
            let dy_signed = if is_270 { dy_off } else { -dy_off };
            // 2026-12-19：fontweight='bold' 显式加粗（FontDesc.style 在 .color()
            // 前应用——TextStyle 无 style 方法）
            let font = (fam.as_str(), label_fs).into_font();
            let font = if mathtext::is_bold_weight(spec.label_font_weight.as_deref()) {
                font.style(plotters::style::FontStyle::Bold)
            } else {
                font
            };
            let style: TextStyle = font
                .color(&to_plotters_color(label_col))
                .transform(if is_270 {
                    FontTransform::Rotate270
                } else {
                    FontTransform::Rotate90
                })
                .pos(Pos::new(HPos::Center, VPos::Center));
            root.draw_text(
                &spec.label,
                &style,
                (cx.round() as i32, (label_y + dy_signed).round() as i32),
            )
            .map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to draw colorbar label: {}", e))
            })?;
        } else {
            mathtext::draw_math_area(
                root,
                cx,
                label_y,
                &spec.label,
                label_fs,
                to_plotters_color(label_col),
                Some(font_stack::select_family(&spec.label).as_str()),
                mathtext::HAlign::Center,
                mathtext::VAlign::Center,
                rot,
                mathtext::is_bold_weight(spec.label_font_weight.as_deref()),
            )?;
        }
    }

    Ok(())
}
