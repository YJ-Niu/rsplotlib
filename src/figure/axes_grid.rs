//! 网格线渲染模块
//!
//! 提供主网格线和副网格线的绘制功能：
//! - `draw_grid_lines()`: 通用网格线绘制（支持实线、虚线、点线）
//! - `draw_thick_polyline()`: 使用填充多边形绘制指定像素宽度的实线（后备方案）
//! - `filter_minor_ticks()`: 过滤与主刻度位置重叠的副刻度，避免副网格线覆盖主网格线

use plotters::coord::types::RangedCoordf64;
use plotters::prelude::*;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

use crate::core::colors::{RgbColor, to_plotters_color};

/// 过滤掉与主刻度位置重叠的副刻度
///
/// 容差为主刻度步长的 1e-6 倍（最小 1e-9），保证只有真正重叠的副刻度被过滤。
pub fn filter_minor_ticks(minor: &[f64], major: &[f64]) -> Vec<f64> {
    if major.len() < 2 {
        return minor.to_vec();
    }
    let tol = major
        .windows(2)
        .map(|w| (w[1] - w[0]).abs())
        .fold(f64::INFINITY, f64::min)
        * 1e-6;
    let tol = tol.max(1e-9);
    minor
        .iter()
        .filter(|m| !major.iter().any(|mj| (*m - mj).abs() < tol))
        .cloned()
        .collect()
}

/// 绘制主或副网格线
///
/// # 参数
/// - `chart`: plotters 的 chart 上下文
/// - `vertical`: true 表示绘制垂直网格线（在 x=tick 处），false 表示水平
/// - `ticks`: 刻度位置数组（数据坐标）
/// - `color`: 网格线颜色
/// - `lw`: 网格线宽度（points，仅用于向后兼容保留；实际像素宽度由 `is_major` 决定）
/// - `ls`: 网格线样式（Some("--") 虚线，Some(":") 点线，None 实线）
/// - `is_minor`: 是否副网格线。副网格线的虚线/点线空格宽度加倍（用户要求），
///   使副网格的断线间隔更疏朗、与主网格区分更明显。
/// - `is_major`: 是否主网格线（主=2px，副=1px，按 README 要求）
/// - `font_scale`: 字体缩放系数（保留以兼容旧调用方）
/// - `x_min`, `x_max`, `y_min`, `y_max`: 数据范围
pub fn draw_grid_lines<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    vertical: bool,
    ticks: &[f64],
    color: RgbColor,
    _lw: f64,
    ls: Option<&str>,
    is_minor: bool,
    _font_scale: f64,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    alpha: Option<f64>,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    let rgb = to_plotters_color(color);
    // lw 是 points，需要转换为像素：1pt = dpi/72 px
    // dpi = 72 * font_scale, 所以 px = lw * font_scale
    // matplotlib 通过 AA 在 0.5pt 量级产生柔和灰线；plotters 无 AA，
    // plotters stroke_width(n) 实际渲染为 2n-1 像素（带 AA），所以
    // 使用 stroke = max(1, width_px - 1) 接近 mpl 的视觉粗细
    // 主网格线固定为 2 像素（按 README 要求），副网格线为 1 像素
    let stroke_w = 1u32;
    // 2026-12-18：mpl grid alpha= 消费——mix(alpha)（BitMapBackend/RgbBufferBackend
    // 原生混合——marker.rs 描边同款模式；None/1.0 = 原路径零变化）
    let style = match alpha {
        Some(a) if a < 1.0 => rgb.mix(a.clamp(0.0, 1.0)).stroke_width(stroke_w),
        _ => rgb.stroke_width(stroke_w),
    };

    // 2026-12-19 网格线虚线化对齐 mpl（用户「还是没解决」——严格量化检测
    // 实证：rs 仅 2 段 dash（561px 长段）vs mpl 78 段（dash≈6px/gap≈2px）
    // ——网格线近实线带大空隙）。根因：此前 dash_len=4.0 是**数据单位**，
    // 但数据范围仅 2.2——4 数据单位 ≈ 235px（58× mpl 标准）！dash/gap 必须
    // 是**像素**（mpl dashed_pattern 单位 points），经 per_pix 转数据单位。
    // 此前「一端空白」真因：per_pix 用非超采样 dim_in_pixel()（实际画布 ×ss
    // 超采样）——dash 段被 ss 倍放大致节奏错乱。现 per_pix 乘 ss 修正。
    let area = chart.plotting_area();
    let dim = area.dim_in_pixel();
    let pw = dim.0 as f64;
    let ph = dim.1 as f64;
    let x_per_pix_p = (x_max - x_min) / pw;
    let y_per_pix_p = (y_max - y_min) / ph;
    let mut paths: Vec<Vec<(f64, f64)>> = Vec::with_capacity(ticks.len());
    for &tick in ticks {
        if vertical {
            if tick >= x_min && tick <= x_max {
                paths.push(vec![(tick, y_min), (tick, y_max)]);
            }
        } else {
            if tick >= y_min && tick <= y_max {
                paths.push(vec![(x_min, tick), (x_max, tick)]);
            }
        }
    }

    // 2026-12-19 网格线虚线化对齐 mpl（用户「网格线一端空白 + 不是虚线，
    // 参考 matplotlib 用法」）：mpl lines.dashed_pattern = (3.7, 1.6) points
    // ——按线宽像素成比例。此前 dash_len = 2px × per_pix 但 per_pix 用非超采样
    // dim_in_pixel()（实际画布 ×ss 超采样）——dash 段被 ss 放大致节奏错乱、
    // 某些段异常长（一端空白根因之一）。现改**数据坐标方向无关**：dash=4/gap=2
    // 数据单位（紧凑短虚线，垂直/水平等节奏——mpl 视觉同款），最小可见下限
    // 承接竖直点线不可见根治。副网格（is_minor）gap 加倍（断口更疏朗）。
    // ':' 点线独立节奏（mpl dotted_pattern (1.0, 1.65)——dot=2/gap=1.65 + 下限）。
    // 2026-12-19 网格线虚线化对齐 mpl（像素节奏）：mpl lines.dashed_pattern
    // = (3.7, 1.6) points——**像素**单位。dash=6px/gap=3px（mpl 3.7/1.6 取整），
    // 经 per_pix 转数据单位。**per_pix 不乘 ss**——诊断日志实证：dim_in_pixel()
    // 返回超采样画布尺寸（1040px），再乘 ss=2 致 per_pix 双倍、dash_len 减半
    // （0.02 数据单位 ≈ 4.7 输出像素 vs mpl 6px——dash 段过短、节奏错乱、端空白
    // 假象根因）。垂直/水平等节奏，mpl 视觉同款。副网格 gap 加倍。':' 点线
    // mpl dotted_pattern (1.0, 1.65)——dot=2px/gap=2px。
    // 2026-12-19 dash 节奏微调对齐 mpl（量化实证：dash=6 输出 3px vs mpl 6px）：
    // dash=10 超采样像素 ≈ 5 输出像素（接近 mpl 6px）；gap=3 ≈ 1.5 输出（mpl
    // 2.2——略密可接受）。per_pix 不乘 ss（dim_in_pixel 返回超采样画布尺寸）。
    let gap_mult = if is_minor { 2.0 } else { 1.0 };
    let dash_len = if vertical {
        10.0f64 * y_per_pix_p
    } else {
        10.0f64 * x_per_pix_p
    };
    let gap_len = if vertical {
        3.0f64 * gap_mult * y_per_pix_p
    } else {
        3.0f64 * gap_mult * x_per_pix_p
    };
    // ':' 点线：dot=4/gap=3 超采样像素（方向依赖 per_pix——垂直/水平等节奏）
    let dot_len = if vertical {
        4.0f64 * y_per_pix_p
    } else {
        4.0f64 * x_per_pix_p
    };
    let dot_gap_len = if vertical {
        3.0f64 * gap_mult * y_per_pix_p
    } else {
        3.0f64 * gap_mult * x_per_pix_p
    };

    match ls {
        Some("--") => {
            // 虚线网格：dash=6px/gap=3px（mpl dashed_pattern 像素节奏）。
            // 2026-12-19 端空白根治（用户「横向右侧/竖向上部缺失」——全扫描
            // 量化实证覆盖完整 top_gap=0/right_gap=0，缺失实为**端点相位**：
            // dash 从 pos=0 起始，若末端落入 gap 则端点视觉空白）。mpl dashed
            // 网格端点与 frame 边缘紧贴（首段 dash 从端点起、末段截断对齐）——
            // 现 dash 段末超界截断 total_len（端点必为 dash 或 gap 边界，末段
            // 短 dash 填充对齐端点），消除端空白。
            for path in &paths {
                if path.len() >= 2 {
                    let dx = path[1].0 - path[0].0;
                    let dy = path[1].1 - path[0].1;
                    let total_len = (dx * dx + dy * dy).sqrt();
                    let unit_x = dx / total_len;
                    let unit_y = dy / total_len;
                    // 2026-12-19 端空白根治（宽松阈值量化实证：横线右端末段
                    // gap=79px 异常长、竖线上部落 3px gap——端点相位落 gap 致
                    // 视觉空白）。mpl dashed 网格端点与 frame 边缘紧贴：**末段
                    // dash 超界延长至端点**——dash 段若越过 total_len 则绘制到
                    // total_len（端点必为 dash 段终点，消除 trailing gap 空白）。
                    // gap 段照旧截断（不绘制）。此前「末端补 dash」无效因 gap
                    // 段本就不绘制、trailing gap 空白仍在；现 dash 超界即延长。
                    let mut pos = 0.0f64;
                    let mut drawing = true;
                    while pos < total_len {
                        let seg_len = if drawing { dash_len } else { gap_len };
                        let raw_end = pos + seg_len;
                        let end_pos = raw_end.min(total_len);
                        if drawing {
                            // dash 超界延长至端点（末段紧贴对齐——端空白根治）
                            let draw_end = if raw_end > total_len {
                                total_len
                            } else {
                                end_pos
                            };
                            let p1 = (path[0].0 + unit_x * pos, path[0].1 + unit_y * pos);
                            let p2 = (path[0].0 + unit_x * draw_end, path[0].1 + unit_y * draw_end);
                            chart
                                .draw_series(std::iter::once(PathElement::new(vec![p1, p2], style)))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!("Dashed grid: {}", e))
                                })?;
                        }
                        pos = end_pos;
                        drawing = !drawing;
                    }
                }
            }
        }
        Some(":") => {
            // 2026-12-19：':' 点线独立节奏（dot_len/dot_gap_len——mpl dotted
            // pattern (1.0, 1.65) + 最小可见下限）；网格默认虚线 '--' 用
            // dash_len/gap_len（短线短空）——两种线型节奏区分。
            for path in &paths {
                if path.len() >= 2 {
                    let dx = path[1].0 - path[0].0;
                    let dy = path[1].1 - path[0].1;
                    let total_len = (dx * dx + dy * dy).sqrt();
                    let unit_x = dx / total_len;
                    let unit_y = dy / total_len;
                    // 端空白根治（同 '--' 分支——dot 超界延长至端点，端点必为
                    // dot 段终点，消除 trailing gap 空白）。
                    let mut pos = 0.0f64;
                    let mut drawing = true;
                    while pos < total_len {
                        let seg_len = if drawing { dot_len } else { dot_gap_len };
                        let raw_end = pos + seg_len;
                        let end_pos = raw_end.min(total_len);
                        if drawing {
                            let draw_end = if raw_end > total_len {
                                total_len
                            } else {
                                end_pos
                            };
                            let p1 = (path[0].0 + unit_x * pos, path[0].1 + unit_y * pos);
                            let p2 = (path[0].0 + unit_x * draw_end, path[0].1 + unit_y * draw_end);
                            chart
                                .draw_series(std::iter::once(PathElement::new(vec![p1, p2], style)))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!("Dotted grid: {}", e))
                                })?;
                        }
                        pos = end_pos;
                        drawing = !drawing;
                    }
                }
            }
        }
        _ => {
            // 实线网格
            for path in paths {
                chart
                    .draw_series(std::iter::once(PathElement::new(path, style)))
                    .map_err(|e| PyRuntimeError::new_err(format!("Grid line: {}", e)))?;
            }
        }
    }
    Ok(())
}

/// 使用填充多边形绘制指定像素宽度的实线（后备方案，当前实线渲染走原生 stroke_width）
pub fn draw_thick_polyline<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    points: &[(f64, f64)],
    width_px: u32,
    color: RgbColor,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if points.len() < 2 || width_px < 1 {
        return Ok(());
    }
    let rgb = to_plotters_color(color);
    // 获取绘图区域的像素尺寸，用于计算像素到数据坐标的换算
    let area = chart.plotting_area();
    let dim = area.dim_in_pixel();
    let pw = dim.0 as f64;
    let ph = dim.1 as f64;
    if pw < 1.0 || ph < 1.0 {
        return Ok(());
    }
    // 数据坐标每像素对应的数据单位
    let x_range = x_max - x_min;
    let y_range = y_max - y_min;
    let x_per_pix = x_range / pw;
    let y_per_pix = y_range / ph;
    let half_w = width_px as f64 / 2.0;
    // 调整半宽：plotters 像素光栅化对半覆盖像素做整行填充。
    // 测试显示 half_w_adj 与渲染像素宽度的关系：
    //   half_w_adj=0.5 → 1 px (lw_px=1)
    //   half_w_adj=1.0 → 2 px (lw_px=2)
    //   half_w_adj=1.25 → 4 px (因整行填充放大)
    //   half_w_adj=1.5 → 4 px
    // 为获得 3 px 视觉效果，需要 half_w_adj ≈ 1.0-1.1
    // 使用 half_w_adj = half_w - 0.5 来精确控制像素宽度
    let half_w_adj = (half_w - 0.5).max(0.0);
    let fill: ShapeStyle = rgb.filled();
    for win in points.windows(2) {
        let (x1, y1) = win[0];
        let (x2, y2) = win[1];
        let dx = x2 - x1;
        let dy = y2 - y1;
        let len = (dx * dx + dy * dy).sqrt();
        if len < 1e-10 {
            continue;
        }
        // 单位垂直向量在数据坐标空间中的偏移
        let perp_x = -dy / len * half_w_adj * x_per_pix;
        let perp_y = dx / len * half_w_adj * y_per_pix;
        let poly = vec![
            (x1 + perp_x, y1 + perp_y),
            (x1 - perp_x, y1 - perp_y),
            (x2 - perp_x, y2 - perp_y),
            (x2 + perp_x, y2 + perp_y),
        ];
        chart
            .draw_series(std::iter::once(Polygon::new(poly, fill)))
            .map_err(|e| PyRuntimeError::new_err(format!("Thick line: {}", e)))?;
    }
    Ok(())
}
