//! 轴网格（mesh）辅助模块
//!
//! 提供主刻度/副刻度位置计算、坐标轴标签/刻度文本格式化等辅助函数。
//! 注意：mesh builder 的具体配置（label style、formatter 等）和 spine 绘制
//! 与 plotters ChartContext/MeshStyle 的借用密切相关，仍在 axes.rs::render
//! 中内联完成。本模块只提供纯计算/格式化辅助函数。
//!
//! 主要 API：
//! - `nice_ticks()`: matplotlib 兼容的"漂亮"主刻度算法
//! - `compute_ticks()`: 计算 X/Y 主刻度与副刻度（考虑用户自定义 locator、密度回退）
//! - `compute_grid_style()`: 解析主/副网格线颜色/线宽/样式
//! - `format_linear_tick()`: 线性刻度文本格式化（整数去 .0，小数最多 2 位）

use plotters::style::IntoFont;
use pyo3::prelude::*;

use crate::core::colors::{RgbColor, parse_color};

/// matplotlib 兼容的"漂亮"主刻度算法（默认 nbins=9——mpl AutoLocator 默认）
///
/// 2026-12-19 对齐 mpl AutoLocator：目标区间 7→9、步长候选补 2.5×10^k 档
/// （此前缺 2.5 致 [-1.1,1.1] 取 0.5 而 mpl 取 0.25）。越界刻度保留（mpl
/// 行为——渲染/布局消费点已有界内过滤）。
pub fn nice_ticks(min: f64, max: f64) -> Vec<f64> {
    nice_ticks_with_intervals(min, max, 9.0)
}

/// 按目标区间数生成"漂亮"主刻度。`target_intervals` 越小步长越大、刻度越少。
/// 供 X 轴按可用像素宽度稀释刻度使用（见 `thin_x_ticks`）。
fn nice_ticks_with_intervals(min: f64, max: f64, target_intervals: f64) -> Vec<f64> {
    if min >= max || !min.is_finite() || !max.is_finite() {
        return vec![min, max];
    }
    let range = max - min;
    if range <= 0.0 {
        return vec![min];
    }
    // 选择合适的步长（mpl AutoLocator steps=[1,2,2.5,5,10] × 10^k）
    let rough = range / target_intervals.max(1.0);
    let mag = 10f64.powf(rough.log10().floor());
    let norm = rough / mag;
    let step = if norm < 1.5 {
        mag
    } else if norm < 2.25 {
        2.0 * mag
    } else if norm < 3.75 {
        2.5 * mag
    } else if norm < 7.5 {
        5.0 * mag
    } else {
        10.0 * mag
    };
    let start = (min / step).ceil() * step;
    let end = (max / step).floor() * step;
    // n 钳制（0..1e6）：浮点边界 end-start 微小负值/异常巨大值防 as usize
    // 回绕巨数 → raw_vec capacity overflow（ticker.rs 同款防护——
    // scales-log-log 链同型风险点）。
    let n = (((end + step * 0.001 - start) / step).ceil()).clamp(0.0, 1.0e6) as usize + 1;
    let mut ticks = Vec::with_capacity(n);
    let mut t = start;
    while t <= end + step * 0.001 {
        ticks.push(t);
        t += step;
    }
    if ticks.is_empty() {
        ticks.push(min);
    }
    ticks
}

/// 刻度步长（从刻度值序列推导：首两差绝对值）。单刻度/空序列 → None。
/// 标签格式化按步长定小数位（mpl TickLib 语义——`format_linear_tick_step`）。
pub fn tick_step(ticks: &[f64]) -> Option<f64> {
    if ticks.len() >= 2 {
        let d = (ticks[1] - ticks[0]).abs();
        if d.is_finite() && d > 0.0 {
            return Some(d);
        }
    }
    None
}

/// 步长 → 显示小数位（mpl TickLib 小数语义）：
/// - 步长 ≥ 1：整数位 0（"2"/"20"/"2400"——mpl 0/10 刻度标签无小数）；
/// - 10^-6 < 步长 < 1：`-floor(log10(step))`（0.5→1、0.2→1、0.25→2、0.1→1、
///   0.02→2）；
/// - 步长 ≤ 10^-6：3（科学计数阈值边界——防"0.00"退化标签）。
pub fn decimals_of_step(step: f64) -> usize {
    if !step.is_finite() || step <= 0.0 {
        return 2;
    }
    if step >= 1.0 {
        return 0;
    }
    if step > 1e-6 {
        (-step.log10().floor()) as usize
    } else {
        3
    }
}

/// 生成"漂亮"主刻度并保证刻度数量不超过 `max_ticks`：逐步减少目标区间数（增大步长）
/// 直到刻度数达标，用于在子图较窄、刻度值较长时稀释 X 轴刻度以避免标签水平重叠。
fn nice_ticks_capped(min: f64, max: f64, max_ticks: usize) -> Vec<f64> {
    let mut intervals = max_ticks.saturating_sub(1).max(1);
    loop {
        let ticks = nice_ticks_with_intervals(min, max, intervals as f64);
        if ticks.len() <= max_ticks || intervals <= 1 {
            return ticks;
        }
        intervals -= 1;
    }
}

/// 用与刻度值渲染一致的字体（"sans-serif" + 指定字号）测量单个标签的像素宽度。
/// 度量失败时按字符数粗略估算。字号 ≤ 0 或空串返回 0。
fn measure_label_px(label: &str, font_size: f64) -> f64 {
    if font_size <= 0.0 || label.is_empty() {
        return 0.0;
    }
    let plain = crate::utils::mathtext::to_plain(label);
    ("sans-serif", font_size)
        .into_font()
        .box_size(&plain)
        .map(|(w, _)| w as f64)
        .unwrap_or_else(|_| plain.chars().count() as f64 * font_size * 0.6)
}

/// 当 X 轴自动刻度的标签较长而绘图区较窄时，按「绘图区像素宽 / 单个标签所需间距」上限
/// 减少刻度数量（增大间距），避免刻度值水平重叠。
///
/// `plot_px_w` 为绘图区像素宽，`font_size` 为刻度值渲染像素字号，
/// `xscale` 决定标签格式（P0-14 format_tick_value：linear/log/symlog）。返回稀释后的刻度；无需稀释时原样返回。
fn thin_x_ticks(
    ticks: Vec<f64>,
    x_min: f64,
    x_max: f64,
    plot_px_w: f64,
    font_size: f64,
    xscale: crate::figure::scale::AxisScale,
) -> Vec<f64> {
    if ticks.len() <= 2 || plot_px_w < 1.0 || font_size <= 0.0 {
        return ticks;
    }
    // P0-14：统一尺度标签格式化（linear 步长自适应/log 幂/symlog）
    let x_step = tick_step(&ticks);
    let fmt = |v: f64| -> String { crate::figure::scale::format_tick_value(&xscale, v, x_step) };
    let max_w = ticks
        .iter()
        .map(|&v| measure_label_px(&fmt(v), font_size))
        .fold(0.0_f64, f64::max);
    if max_w <= 0.0 {
        return ticks;
    }
    // 相邻刻度值中心间距至少为「标签宽 + 约一个字符空隙」，保证水平不重叠。
    let min_center = max_w + font_size * 0.6;
    let max_labels = ((plot_px_w / min_center).floor() as usize).max(2);
    if ticks.len() <= max_labels {
        return ticks;
    }
    nice_ticks_capped(x_min, x_max, max_labels)
}

const MAX_MAJOR_TICKS_FOR_MINOR: usize = 30;
const MAX_MINOR_TICKS: usize = 2000;
/// 副刻度的最小像素间距：小于这个值说明副刻度太密，应该用回退策略
const MIN_MINOR_TICK_PX_SPACING: f64 = 3.0;

/// 主/副刻度计算结果
pub struct TicksInfo {
    pub xticks: Vec<f64>,
    pub yticks: Vec<f64>,
    pub xminor: Option<Vec<f64>>,
    pub yminor: Option<Vec<f64>>,
}

/// 计算 X/Y 主刻度与副刻度
///
/// 优先级（与 matplotlib 保持一致）：
/// 1. 用户通过 `set_xaxis_major_locator`/`set_yaxis_major_locator` 设置的 Python locator
/// 2. 用户通过 `xticks`/`yticks` 设置的位置
/// 3. `nice_ticks` 自动计算的"漂亮"刻度
///
/// 副刻度：
/// 1. 用户通过 `set_xaxis_minor_locator`/`set_yaxis_minor_locator` 设置的 Python locator
/// 2. 自动按主刻度等分（4 等分）
#[allow(clippy::too_many_arguments)]
pub fn compute_ticks(
    py: Python<'_>,
    xticks_val: &Option<Vec<f64>>,
    yticks_val: &Option<Vec<f64>>,
    xaxis_major_locator: &Option<Py<PyAny>>,
    yaxis_major_locator: &Option<Py<PyAny>>,
    xaxis_minor_locator: &Option<Py<PyAny>>,
    yaxis_minor_locator: &Option<Py<PyAny>>,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    plot_pixel_width: u32,
    plot_pixel_height: u32,
    minor_grid_x_visible: bool,
    minor_grid_y_visible: bool,
    minor_grid_visible: bool,
    x_tick_font_size: f64,
    xscale: crate::figure::scale::AxisScale,
) -> TicksInfo {
    // locator 优先于 xticks_val（与 matplotlib 行为一致）：
    // locator 是动态的（基于数据范围），xticks_val 是固定的。
    // 如果用户同时设置了二者，locator 应当生效。
    // 自动刻度（无 locator 也无显式 xticks）在标签较长、子图较窄时按像素宽度稀释，
    // 避免刻度值水平重叠；用户显式指定的刻度 / locator 保持原样。
    let x_auto = xaxis_major_locator.is_none() && xticks_val.is_none();
    let xticks: Vec<f64> = xaxis_major_locator
        .as_ref()
        .and_then(|locator| {
            locator
                .bind(py)
                .call_method1("tick_values", (x_min, x_max))
                .ok()
                .and_then(|r| r.extract::<Vec<f64>>().ok())
        })
        .or_else(|| xticks_val.clone())
        .unwrap_or_else(|| nice_ticks(x_min, x_max));
    let xticks = if x_auto {
        thin_x_ticks(
            xticks,
            x_min,
            x_max,
            plot_pixel_width as f64,
            x_tick_font_size,
            xscale,
        )
    } else {
        xticks
    };

    let yticks: Vec<f64> = yaxis_major_locator
        .as_ref()
        .and_then(|locator| {
            locator
                .bind(py)
                .call_method1("tick_values", (y_min, y_max))
                .ok()
                .and_then(|r| r.extract::<Vec<f64>>().ok())
        })
        .or_else(|| yticks_val.clone())
        .unwrap_or_else(|| nice_ticks(y_min, y_max));

    let x_pw_approx = (plot_pixel_width as f64).max(1.0);
    let y_ph_approx = (plot_pixel_height as f64).max(1.0);

    let should_compute_x_minor =
        minor_grid_x_visible || !minor_grid_y_visible && minor_grid_visible;
    let xminor = compute_minor_ticks(
        py,
        xaxis_minor_locator,
        &xticks,
        x_min,
        x_max,
        x_pw_approx,
        (x_max - x_min) / x_pw_approx,
        should_compute_x_minor,
    );
    let should_compute_y_minor =
        minor_grid_y_visible || !minor_grid_x_visible && minor_grid_visible;
    let yminor = compute_minor_ticks(
        py,
        yaxis_minor_locator,
        &yticks,
        y_min,
        y_max,
        y_ph_approx,
        (y_max - y_min) / y_ph_approx,
        should_compute_y_minor,
    );

    TicksInfo {
        xticks,
        yticks,
        xminor,
        yminor,
    }
}

fn compute_minor_ticks(
    py: Python<'_>,
    locator: &Option<Py<PyAny>>,
    major_ticks: &[f64],
    axis_min: f64,
    axis_max: f64,
    _plot_pixels: f64,
    units_per_pix: f64,
    should_compute: bool,
) -> Option<Vec<f64>> {
    // 优先使用用户设置的 Python locator
    let ticks_opt = locator.as_ref().and_then(|loc| {
        loc.bind(py)
            .call_method1("tick_values", (axis_min, axis_max))
            .ok()
            .and_then(|r| r.extract::<Vec<f64>>().ok())
    });

    if let Some(ticks) = ticks_opt {
        if ticks.len() > MAX_MINOR_TICKS {
            return None;
        }
        if ticks.len() < 2 {
            return Some(ticks);
        }
        // 检查副刻度密度：若像素间距 < MIN_MINOR_TICK_PX_SPACING 则回退
        let min_spacing = ticks
            .windows(2)
            .map(|w| (w[1] - w[0]).abs())
            .fold(f64::INFINITY, f64::min);
        let min_spacing_px = if units_per_pix > 0.0 {
            min_spacing / units_per_pix
        } else {
            0.0
        };
        if min_spacing_px < MIN_MINOR_TICK_PX_SPACING {
            None
        } else {
            Some(ticks)
        }
    } else if should_compute {
        if major_ticks.len() < 2 || major_ticks.len() > MAX_MAJOR_TICKS_FOR_MINOR {
            return None;
        }
        let mut minor = Vec::with_capacity(major_ticks.len().saturating_sub(1) * 4);
        for i in 0..major_ticks.len().saturating_sub(1) {
            let spacing = major_ticks[i + 1] - major_ticks[i];
            if spacing <= 0.0 {
                continue;
            }
            let step = spacing / 4.0;
            let mut v = major_ticks[i] + step;
            while v < major_ticks[i + 1] - step * 0.5 {
                if v > axis_min && v < axis_max {
                    minor.push(v);
                }
                v += step;
            }
        }
        if minor.is_empty() || minor.len() > MAX_MINOR_TICKS {
            None
        } else {
            Some(minor)
        }
    } else {
        None
    }
}

/// 网格/刻度绘制所需的网格颜色与线宽配置
pub struct GridStyle {
    pub major_color: RgbColor,
    pub major_lw: f64,
    pub major_ls: Option<String>,
    /// 2026-12-18：mpl grid alpha= 透明度（None=1.0——draw_grid_lines mix 消费）
    pub major_alpha: Option<f64>,
    pub minor_color: RgbColor,
    pub minor_lw: f64,
    pub minor_ls: Option<String>,
    /// 同 major_alpha（主/副网格共用单一 grid_alpha 字段——per-which 子集记录）
    pub minor_alpha: Option<f64>,
}

/// 计算主/副网格线的颜色与线宽
pub fn compute_grid_style(
    grid_color: &Option<String>,
    grid_linewidth: Option<f64>,
    grid_linestyle: &Option<String>,
    grid_alpha: Option<f64>,
    minor_grid_color: &Option<String>,
    minor_grid_linewidth: Option<f64>,
    minor_grid_linestyle: &Option<String>,
) -> GridStyle {
    // matplotlib 默认主网格颜色（约 0.6 alpha 后的 153,153,153）
    let major_color = if let Some(c) = grid_color {
        parse_color(c, 0).unwrap_or(RgbColor(153, 153, 153))
    } else {
        RgbColor(153, 153, 153)
    };
    let major_lw = grid_linewidth.unwrap_or(0.8);

    // matplotlib minor grid 默认使用比主网格更浅的灰色（约 200,200,200）
    let minor_color = if let Some(c) = minor_grid_color {
        parse_color(c, 0).unwrap_or(RgbColor(200, 200, 200))
    } else {
        RgbColor(200, 200, 200)
    };
    let minor_lw = minor_grid_linewidth.unwrap_or(0.4);

    GridStyle {
        major_color,
        major_lw,
        major_ls: grid_linestyle.clone(),
        major_alpha: grid_alpha,
        minor_color,
        minor_lw,
        minor_ls: minor_grid_linestyle.clone(),
        // 主/副网格共用单一 grid_alpha（mpl per-which alpha 区分子集——记录）
        minor_alpha: grid_alpha,
    }
}

/// 格式化线性刻度标签（无步长上下文——回退默认 2 位去尾零）。
///
/// 2026-12-19：主路径已迁移 `format_linear_tick_step`（mpl 步长自适应小数位）；
/// 本函数保留为无步长场景回退（显式 ticks/locator 无步长推导等）。
/// 大数字 (>= 1e5) 和极小数字 (< 1e-3) 使用科学计数法，避免标签过长挤压网格线。
pub fn format_linear_tick(val: f64) -> String {
    let abs_val = val.abs();
    // 浮点累积噪声（如 0.2 步进定位器算出的 0 刻度 = -5.6e-17）：近零直接显示
    // "0"，否则 <1e-3 落进科学计数分支显示成 -5.6e-17 噪声值。
    if abs_val < 1e-12 {
        return "0".to_string();
    }
    if abs_val >= 1e5 || (abs_val < 1e-3 && abs_val > 0.0) {
        format!("{:.1e}", val)
    } else if (val - val.round()).abs() < 1e-9 {
        format!("{}", val.round() as i64)
    } else {
        let s = format!("{:.2}", val);
        // 去掉末尾的 0 和可能的 .
        let trimmed = s.trim_end_matches('0').trim_end_matches('.');
        trimmed.to_owned()
    }
}

/// 格式化线性刻度标签（步长自适应小数位——mpl TickLib 对齐，2026-12-19）：
///
/// - |v| ≥ 1e5 或 (0 < |v| < 1e-3)：科学计数 `{:.1e}`（沿用既有防长标签策略）；
/// - 其余：固定 `decimals_of_step(step)` 位小数（**不去尾零**——mpl 同款：
///   0.25 步 → "-1.00"/"-0.75"/"0.00"；2 步 → "0"/"2"；0.5 步 → "0.0"/"0.5"）。
///
/// `step` 为 None（单刻度/无法推导）时回退 `format_linear_tick`。
pub fn format_linear_tick_step(val: f64, step: Option<f64>) -> String {
    let Some(step) = step else {
        return format_linear_tick(val);
    };
    let abs_val = val.abs();
    if abs_val >= 1e5 || (abs_val < 1e-3 && abs_val > 0.0) {
        return format!("{:.1e}", val);
    }
    // 浮点累积噪声归整（0.30000000000000004 按 step 位舍入后显示正确）
    let d = decimals_of_step(step);
    format!("{:.*}", d, val)
}

/// 对数轴刻度标签（10 的整数幂 → 上标 Unicode 幂——"10⁻³"/"10³"；非整幂回退
/// 线性格式）。mpl log 轴用 mathtext 幂标签（`\mathdefault{10^{-3}}`），rsplotlib
/// 渲染链无 mathtext 幂上标通道——Unicode 上标为视觉等价子集（记录）。
pub fn format_log_tick(val: f64) -> String {
    if !(val.is_finite()) || val <= 0.0 {
        return format_linear_tick(val);
    }
    let e = val.log10().round() as i32;
    if (10f64.powi(e) - val).abs() > val.abs() * 1e-9 {
        return format_linear_tick(val);
    }
    if e == 0 {
        return "1".to_string();
    }
    // Unicode 上标数字/符号（⁰¹²³⁴⁵⁶⁷⁸⁹⁻）
    const SUP: [char; 11] = ['⁰', '¹', '²', '³', '⁴', '⁵', '⁶', '⁷', '⁸', '⁹', '⁻'];
    let mut s = String::from("10");
    let mut ev = e.unsigned_abs();
    // 逆序收集上标数字再反转为正序（含负号前缀）
    let mut digits: Vec<char> = Vec::new();
    while ev > 0 {
        digits.push(SUP[(ev % 10) as usize]);
        ev /= 10;
    }
    if e < 0 {
        s.push('⁻');
    }
    for c in digits.iter().rev() {
        s.push(*c);
    }
    s
}
