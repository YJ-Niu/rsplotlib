//! 数据范围计算模块
//!
//! 计算 axes 的 X/Y 数据范围（min/max），考虑：
//! - 所有 PlotElement 的数据范围
//! - 用户通过 `set_xlim`/`set_ylim` 设置的显式范围
//! - log 刻度下的 log10 变换
//! - 自动添加 5% 边距
//!
//! 主要 API：
//! - `compute_bounds()`: 计算 X/Y 数据范围

use crate::core::elements::PlotElement;
use crate::figure::scale::AxisScale;

/// 计算 axes 的 X/Y 数据范围
///
/// # 参数
/// - `elements`: 所有 plot 调用收集的元素
/// - `xlim`: 用户显式设置的 X 范围（None 表示自动计算）
/// - `ylim`: 用户显式设置的 Y 范围（None 表示自动计算）
/// - `xscale`/`yscale`: 轴尺度（P0-14 AxisScale——linear/log/symlog；
///   仅 log 禁用 0 基线粘附——symlog 可表示 0）
/// - `x_margin`/`y_margin`: 自动缩放边距（数据范围占比；P0-13，2026-12-05——
///   原硬编码 0.05/0.10，现由 Axes.margins 注入；负值向内收缩）
///
/// # 返回
/// `((x_min, x_max), (y_min, y_max))`
pub fn compute_bounds(
    elements: &[PlotElement],
    xlim: Option<(f64, f64)>,
    ylim: Option<(f64, f64)>,
    xscale: AxisScale,
    yscale: AxisScale,
    x_broken: Option<&crate::figure::broken_axis::BrokenAxis>,
    y_broken: Option<&crate::figure::broken_axis::BrokenAxis>,
    x_margin: f64,
    y_margin: f64,
) -> ((f64, f64), (f64, f64)) {
    let mut x_min = f64::INFINITY;
    let mut x_max = f64::NEG_INFINITY;
    let mut y_min = f64::INFINITY;
    let mut y_max = f64::NEG_INFINITY;
    // 柱状图基线粘附 0（matplotlib sticky edges）：柱子全为正值时，对应轴的起点固定到
    // 0，且该侧不再追加 5% 留白，使柱子从坐标轴上"长出来"而非悬空。
    let mut y_sticky_min = false;
    let mut x_sticky_min = false;
    // imshow：图像应紧贴坐标轴，四周不留 5% 空白（与 matplotlib 一致）。
    let mut tight_image = false;
    // 延迟回退标志（第二批 2026-12-05）：HLine/VLine/HSpan/VSpan 只约束
    // 单轴；另一轴若无任何元素给出范围则回退 [-1,1]——原逐元素即时回退
    // 有顺序依赖（参考线先行设 [-1,1] 后，后续线段端点只能单侧扩展），
    // 改为循环后统一判定。
    let mut x_fb_requested = false;
    let mut y_fb_requested = false;

    // P0-14：统一尺度变换（linear 恒等/log10/symlog 分段连续——AxisScale::forward）
    // P2.9 brokenaxes（2026-12-31）：断裂轴组合——与渲染管线同款顺序
    //（BrokenAxis::forward 先、AxisScale::forward 后）。None/空 = 恒等。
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

    for el in elements {
        match el {
            PlotElement::Line { x, y, .. } => {
                for v in x.iter() {
                    let tv = tx(*v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                for v in y.iter() {
                    let tv = ty(*v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
            }
            PlotElement::Scatter { x, y, .. } => {
                for &v in x {
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                for &v in y {
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
            }
            PlotElement::Bar {
                x,
                height,
                widths,
                bottoms,
                bottom_explicit,
                ..
            } => {
                // 柱子居中于 x（align='center'），左右各延伸 widths[i]/2；用其真实
                // 边缘参与自动缩放，使首/末柱不被裁切，x 轴范围也对称贴合定义的
                // x 位置。
                for (i, &v) in x.iter().enumerate() {
                    let hw = widths.get(i).copied().unwrap_or(0.8) / 2.0;
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv - hw < x_min {
                        x_min = tv - hw;
                    }
                    if tv + hw > x_max {
                        x_max = tv + hw;
                    }
                }
                // 第四批：显式 bottom → 基线参与 + 顶 = bottom + height；默认
                //（隐含 0）→ height 贡献保持现状（sticky 基线零视觉变化）。
                for (i, &v) in height.iter().enumerate() {
                    let b = if *bottom_explicit {
                        bottoms.get(i).copied().unwrap_or(0.0)
                    } else {
                        0.0
                    };
                    if *bottom_explicit {
                        let tv_b = ty(b);
                        if tv_b > f64::NEG_INFINITY && tv_b < y_min {
                            y_min = tv_b;
                        }
                        if tv_b > y_max {
                            y_max = tv_b;
                        }
                    }
                    let tv_top = ty(b + v);
                    if tv_top > f64::NEG_INFINITY && tv_top < y_min {
                        y_min = tv_top;
                    }
                    if tv_top > y_max {
                        y_max = tv_top;
                    }
                }
                // sticky 基线仅隐含 bottom 时（显式 bottom 从 mpl datalim，不 clamp 0）。
                if !*bottom_explicit && !matches!(yscale, AxisScale::Log { .. }) && y_min > 0.0 {
                    y_min = 0.0;
                    y_sticky_min = true;
                }
            }
            PlotElement::BarH {
                y,
                width,
                heights,
                lefts,
                left_explicit,
                ..
            } => {
                for (i, &v) in y.iter().enumerate() {
                    let hh = heights.get(i).copied().unwrap_or(0.8) / 2.0;
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv - hh < y_min {
                        y_min = tv - hh;
                    }
                    if tv + hh > y_max {
                        y_max = tv + hh;
                    }
                }
                // 第四批：显式 left → 起点参与；默认 → width 贡献保持现状（原
                // last_w 冗余块并入循环——tx(width) 已覆盖，行为零变化）。
                for (i, &v) in width.iter().enumerate() {
                    let start = if *left_explicit {
                        lefts.get(i).copied().unwrap_or(0.0)
                    } else {
                        0.0
                    };
                    if *left_explicit {
                        let tv_s = tx(start);
                        if tv_s > f64::NEG_INFINITY && tv_s < x_min {
                            x_min = tv_s;
                        }
                        if tv_s > x_max {
                            x_max = tv_s;
                        }
                    }
                    let tv_r = tx(start + v);
                    if tv_r > f64::NEG_INFINITY && tv_r < x_min {
                        x_min = tv_r;
                    }
                    if tv_r > x_max {
                        x_max = tv_r;
                    }
                }
                // sticky 基线仅隐含 left 时（默认路径视觉零变化）。
                if !*left_explicit && !matches!(xscale, AxisScale::Log { .. }) && x_min > 0.0 {
                    x_min = 0.0;
                    x_sticky_min = true;
                }
            }
            PlotElement::Hist {
                bars,
                outlines,
                orientation,
                ..
            } => {
                let is_horizontal = orientation == "horizontal";
                // 收集所有 (pos, val) 顶点：柱子四角 + 轮廓折线点
                let mut pos_vals: Vec<(f64, f64)> = Vec::new();
                for ds in bars {
                    for &(pl, pr, vb, vt) in ds {
                        pos_vals.push((pl, vb));
                        pos_vals.push((pr, vt));
                    }
                }
                for ds in outlines {
                    for &(p, v) in ds {
                        pos_vals.push((p, v));
                    }
                }
                if pos_vals.is_empty() {
                    continue;
                }
                // 竖直: pos->x, val->y；水平: pos->y, val->x
                for &(pos, val) in &pos_vals {
                    let (dx, dy) = if is_horizontal {
                        (val, pos)
                    } else {
                        (pos, val)
                    };
                    let tvx = tx(dx);
                    let tvy = ty(dy);
                    if tvx > f64::NEG_INFINITY && tvx < x_min {
                        x_min = tvx;
                    }
                    if tvx > x_max {
                        x_max = tvx;
                    }
                    if tvy > f64::NEG_INFINITY && tvy < y_min {
                        y_min = tvy;
                    }
                    if tvy > y_max {
                        y_max = tvy;
                    }
                }
                // 计数轴基线粘附 0（数值全为正时，计数轴从 0 起始、下方不留白）：
                // 竖直方向作用于 y 轴，水平方向作用于 x 轴。
                if is_horizontal {
                    if !matches!(xscale, AxisScale::Log { .. }) && x_min >= 0.0 {
                        x_min = 0.0;
                        x_sticky_min = true;
                    }
                } else if !matches!(yscale, AxisScale::Log { .. }) && y_min >= 0.0 {
                    y_min = 0.0;
                    y_sticky_min = true;
                }
            }
            PlotElement::Violin {
                data,
                positions,
                widths,
                vert,
                ..
            } => {
                let is_vertical = *vert;
                for (di, dataset) in data.iter().enumerate() {
                    if dataset.is_empty() {
                        continue;
                    }
                    let pos = *positions.get(di).unwrap_or(&(di as f64));
                    let width = *widths.get(di).unwrap_or(&0.5);

                    let min_val = *dataset
                        .iter()
                        .min_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal))
                        .unwrap();
                    let max_val = *dataset
                        .iter()
                        .max_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal))
                        .unwrap();

                    let (dx_min, dx_max, dy_min, dy_max) = if is_vertical {
                        (pos - width, pos + width, min_val, max_val)
                    } else {
                        (min_val, max_val, pos - width, pos + width)
                    };

                    let tvx_min = tx(dx_min);
                    let tvx_max = tx(dx_max);
                    let tvy_min = ty(dy_min);
                    let tvy_max = ty(dy_max);

                    if tvx_min > f64::NEG_INFINITY && tvx_min < x_min {
                        x_min = tvx_min;
                    }
                    if tvx_max > x_max {
                        x_max = tvx_max;
                    }
                    if tvy_min > f64::NEG_INFINITY && tvy_min < y_min {
                        y_min = tvy_min;
                    }
                    if tvy_max > y_max {
                        y_max = tvy_max;
                    }
                }
            }
            PlotElement::Image {
                img_w,
                img_h,
                extent,
                ..
            } => {
                if *img_w == 0 || *img_h == 0 {
                    continue;
                }
                // mpl imshow extent：数据坐标范围覆盖（2026-12-13——此前 extent
                // 接受但忽略，bounds 恒像素索引）。显式 xlim/ylim（imshow 创建期
                // 已写入/用户 set_xlim）在尾部覆盖优先——此处 extent 仅为无显式
                // limits 场景（imsave/tight_layout 直渲染）提供正确范围。
                match extent {
                    Some((ex0, ex1, ey0, ey1)) => {
                        x_min = ex0.min(*ex1);
                        x_max = ex0.max(*ex1);
                        y_min = ey0.min(*ey1);
                        y_max = ey0.max(*ey1);
                    }
                    None => {
                        x_min = 0.0;
                        x_max = *img_w as f64;
                        y_min = 0.0;
                        y_max = *img_h as f64;
                    }
                }
                tight_image = true;
            }
            PlotElement::Text { x, y, .. } => {
                let tvx = tx(*x);
                let tvy = ty(*y);
                if tvx > f64::NEG_INFINITY && tvx < x_min {
                    x_min = tvx;
                }
                if tvx > x_max {
                    x_max = tvx;
                }
                if tvy > f64::NEG_INFINITY && tvy < y_min {
                    y_min = tvy;
                }
                if tvy > y_max {
                    y_max = tvy;
                }
            }
            PlotElement::HLine {
                y,
                x_min: seg_x0,
                x_max: seg_x1,
                ..
            } => {
                let tvy = ty(*y);
                if tvy > f64::NEG_INFINITY && tvy < y_min {
                    y_min = tvy;
                }
                if tvy > y_max {
                    y_max = tvy;
                }
                // mpl：线段端点参与 autoscale（LineCollection datalim 更新）；
                // axhline（无端点）不参与 x 范围
                let mut seg_touched = false;
                if let Some(x0) = seg_x0 {
                    let tvx = tx(*x0);
                    if tvx.is_finite() {
                        seg_touched = true;
                        if tvx < x_min {
                            x_min = tvx;
                        }
                        if tvx > x_max {
                            x_max = tvx;
                        }
                    }
                }
                if let Some(x1) = seg_x1 {
                    let tvx = tx(*x1);
                    if tvx.is_finite() {
                        seg_touched = true;
                        if tvx < x_min {
                            x_min = tvx;
                        }
                        if tvx > x_max {
                            x_max = tvx;
                        }
                    }
                }
                // axhline（无端点）/log 掩码端点：x 无信息 → 延迟回退标志
                //（循环后统一判定，避免顺序依赖污染）
                if !seg_touched {
                    x_fb_requested = true;
                }
            }
            PlotElement::VLine {
                x,
                y_min: seg_y0,
                y_max: seg_y1,
                ..
            } => {
                let tvx = tx(*x);
                if tvx > f64::NEG_INFINITY && tvx < x_min {
                    x_min = tvx;
                }
                if tvx > x_max {
                    x_max = tvx;
                }
                // mpl：线段端点参与 autoscale（对称 HLine）；axvline（无端点）
                // 不参与 y 范围
                let mut seg_touched = false;
                if let Some(y0) = seg_y0 {
                    let tvy = ty(*y0);
                    if tvy.is_finite() {
                        seg_touched = true;
                        if tvy < y_min {
                            y_min = tvy;
                        }
                        if tvy > y_max {
                            y_max = tvy;
                        }
                    }
                }
                if let Some(y1) = seg_y1 {
                    let tvy = ty(*y1);
                    if tvy.is_finite() {
                        seg_touched = true;
                        if tvy < y_min {
                            y_min = tvy;
                        }
                        if tvy > y_max {
                            y_max = tvy;
                        }
                    }
                }
                // axvline（无端点）/log 掩码端点：y 无信息 → 延迟回退标志
                if !seg_touched {
                    y_fb_requested = true;
                }
            }
            PlotElement::Pie {
                radius,
                center,
                explode,
                labeldistance,
                ..
            } => {
                // 第五批：pie bounds = center ± extent——extent 覆盖
                // radius × (1 + max_explode, labeldistance) + 边距；默认
                //（radius=1、无 explode、labeldistance=1.3）→ max(1.0, 1.3)
                // + 0.2 = 1.5 精确保持现状；显式 center/radius/explode 参与
                //（此前恒 ±1.5——center=(2,0) 会令饼图落在视口外）。
                let max_exp = explode.iter().cloned().fold(0.0f64, f64::max).max(0.0);
                let extent = radius * (1.0 + max_exp).max(*labeldistance) + 0.2;
                let (cx, cy) = *center;
                // min 侧 = 最小化语义（x_min 初始化 +inf——候选更低才更新；
                // max 侧 = 最大化（x_max 初始化 -inf）——方向勿反）。
                if cx - extent < x_min {
                    x_min = cx - extent;
                }
                if cx + extent > x_max {
                    x_max = cx + extent;
                }
                if cy - extent < y_min {
                    y_min = cy - extent;
                }
                if cy + extent > y_max {
                    y_max = cy + extent;
                }
            }
            PlotElement::FillBetween {
                x,
                y1,
                y2,
                horizontal,
                ..
            } => {
                if *horizontal {
                    for &v in y1 {
                        let tv = tx(v);
                        if tv > f64::NEG_INFINITY && tv < x_min {
                            x_min = tv;
                        }
                        if tv > x_max {
                            x_max = tv;
                        }
                    }
                    for &v in y2 {
                        let tv = tx(v);
                        if tv > f64::NEG_INFINITY && tv < x_min {
                            x_min = tv;
                        }
                        if tv > x_max {
                            x_max = tv;
                        }
                    }
                    for &v in x {
                        let tv = ty(v);
                        if tv > f64::NEG_INFINITY && tv < y_min {
                            y_min = tv;
                        }
                        if tv > y_max {
                            y_max = tv;
                        }
                    }
                } else {
                    for &v in x {
                        let tv = tx(v);
                        if tv > f64::NEG_INFINITY && tv < x_min {
                            x_min = tv;
                        }
                        if tv > x_max {
                            x_max = tv;
                        }
                    }
                    for &v in y1 {
                        let tv = ty(v);
                        if tv > f64::NEG_INFINITY && tv < y_min {
                            y_min = tv;
                        }
                        if tv > y_max {
                            y_max = tv;
                        }
                    }
                    for &v in y2 {
                        let tv = ty(v);
                        if tv > f64::NEG_INFINITY && tv < y_min {
                            y_min = tv;
                        }
                        if tv > y_max {
                            y_max = tv;
                        }
                    }
                }
            }
            PlotElement::Stack { x, y_series, .. } => {
                for &v in x {
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                // 累加 y 以考虑堆叠后的最大值
                let n = x.len();
                let mut cumulative = vec![0.0; n];
                for series in y_series {
                    for (i, &v) in series.iter().enumerate() {
                        if i < n {
                            cumulative[i] += v;
                        }
                    }
                }
                for &v in &cumulative {
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
            }
            PlotElement::ErrorBar {
                x,
                y,
                yerr,
                yerr_lo,
                yerr_hi,
                ..
            } => {
                for &v in x {
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                for &v in y {
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
                // (n,2) 形态优先（逐点 lo/hi 两臂——与渲染同源）；否则对称 ±err
                if let (Some(lo_v), Some(hi_v)) = (yerr_lo.as_ref(), yerr_hi.as_ref()) {
                    for (i, &yv) in y.iter().enumerate() {
                        if let (Some(&lo_e), Some(&hi_e)) = (lo_v.get(i), hi_v.get(i)) {
                            let tv_lo = ty(yv - lo_e);
                            let tv_hi = ty(yv + hi_e);
                            if tv_lo > f64::NEG_INFINITY && tv_lo < y_min {
                                y_min = tv_lo;
                            }
                            if tv_hi > y_max {
                                y_max = tv_hi;
                            }
                        }
                    }
                } else if let Some(ye_vec) = yerr.as_ref() {
                    for (i, &yv) in y.iter().enumerate() {
                        let ye = if i < ye_vec.len() { ye_vec[i] } else { 0.0_f64 };
                        let tv_lo = ty(yv - ye);
                        let tv_hi = ty(yv + ye);
                        if tv_lo > f64::NEG_INFINITY && tv_lo < y_min {
                            y_min = tv_lo;
                        }
                        if tv_hi > y_max {
                            y_max = tv_hi;
                        }
                    }
                }
            }
            PlotElement::Stem { x, y, .. } => {
                for &v in x {
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                for &v in y {
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
                if !matches!(yscale, AxisScale::Log { .. }) && y_min > 0.0 {
                    y_min = 0.0;
                }
            }
            PlotElement::Step { x, y, .. } => {
                for &v in x {
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                for &v in y {
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
            }
            PlotElement::BoxPlot {
                data,
                vert,
                positions,
                widths,
                ..
            } => {
                // 第六批：horizontal（vert=false）——值轴→x、位置轴→y（此前
                // vert 被 `..` 吞掉恒竖直）；positions/widths 覆盖参与（默认
                // 1..n/0.6 → 并集与现状一致——零视觉变化）。
                let is_vert = *vert;
                for series in data {
                    for &v in series {
                        if is_vert {
                            let tv = ty(v);
                            if tv > f64::NEG_INFINITY && tv < y_min {
                                y_min = tv;
                            }
                            if tv > y_max {
                                y_max = tv;
                            }
                        } else {
                            let tv = tx(v);
                            if tv > f64::NEG_INFINITY && tv < x_min {
                                x_min = tv;
                            }
                            if tv > x_max {
                                x_max = tv;
                            }
                        }
                    }
                }
                if !matches!(yscale, AxisScale::Log { .. }) && y_min > 0.0 {
                    y_min = 0.0;
                }
                if !matches!(xscale, AxisScale::Log { .. }) && x_min > 0.0 {
                    x_min = 0.0;
                }
                let n = data.len() as f64;
                if is_vert {
                    // 竖直：位置轴 = x——现状 [0, n+1] 并集保持 + positions
                    // 覆盖（min 侧 `<` / max 侧 `>`——第五批方向教训）。
                    if n > x_max {
                        x_max = n + 1.0;
                    }
                    for i in 0..data.len() {
                        let pos = positions.get(i).copied().unwrap_or(1.0);
                        let half_w = widths.get(i).copied().unwrap_or(0.6) / 2.0;
                        if pos + half_w > x_max {
                            x_max = pos + half_w;
                        }
                        if pos - half_w < x_min {
                            x_min = pos - half_w;
                        }
                    }
                } else {
                    // 水平：位置轴 = y——与竖直同构，轴互换。
                    if n > y_max {
                        y_max = n + 1.0;
                    }
                    for i in 0..data.len() {
                        let pos = positions.get(i).copied().unwrap_or(1.0);
                        let half_w = widths.get(i).copied().unwrap_or(0.6) / 2.0;
                        if pos + half_w > y_max {
                            y_max = pos + half_w;
                        }
                        if pos - half_w < y_min {
                            y_min = pos - half_w;
                        }
                    }
                }
            }
            PlotElement::Annotate {
                xy,
                xytext,
                xycoords,
                textcoords,
                ..
            } => {
                // 仅当某分量确为 data 坐标时才用于自动缩放；axes 分数 / offset
                // points 等非数据坐标不应撑开数据范围。
                let (x_is_data, y_is_data) = match xycoords.as_str() {
                    "data" => (true, true),
                    "yaxis_transform" => (false, true),
                    "xaxis_transform" => (true, false),
                    _ => (false, false),
                };
                let (xv, yv) = *xy;
                if x_is_data {
                    let tvx = tx(xv);
                    if tvx > f64::NEG_INFINITY && tvx < x_min {
                        x_min = tvx;
                    }
                    if tvx > x_max {
                        x_max = tvx;
                    }
                }
                if y_is_data {
                    let tvy = ty(yv);
                    if tvy > f64::NEG_INFINITY && tvy < y_min {
                        y_min = tvy;
                    }
                    if tvy > y_max {
                        y_max = tvy;
                    }
                }
                // xytext 仅在其坐标系为 data 时参与自动缩放（offset points/axes 分数不计）。
                let (xt_is_data, yt_is_data) = match textcoords.as_str() {
                    "data" => (true, true),
                    "yaxis_transform" => (false, true),
                    "xaxis_transform" => (true, false),
                    _ => (false, false),
                };
                if let Some((xt, yt)) = xytext {
                    if xt_is_data {
                        let tvxt = tx(*xt);
                        if tvxt > f64::NEG_INFINITY && tvxt < x_min {
                            x_min = tvxt;
                        }
                        if tvxt > x_max {
                            x_max = tvxt;
                        }
                    }
                    if yt_is_data {
                        let tvyt = ty(*yt);
                        if tvyt > f64::NEG_INFINITY && tvyt < y_min {
                            y_min = tvyt;
                        }
                        if tvyt > y_max {
                            y_max = tvyt;
                        }
                    }
                }
            }
            PlotElement::HSpan { y1, y2, .. } => {
                let tv1 = ty(*y1);
                let tv2 = ty(*y2);
                if tv1.min(tv2) > f64::NEG_INFINITY && tv1.min(tv2) < y_min {
                    y_min = tv1.min(tv2);
                }
                if tv1.max(tv2) > y_max {
                    y_max = tv1.max(tv2);
                }
                // HSpan 不约束 x → 延迟回退标志（同 HLine/VLine 机制）
                x_fb_requested = true;
            }
            PlotElement::VSpan { x1, x2, .. } => {
                let tv1 = tx(*x1);
                let tv2 = tx(*x2);
                if tv1.min(tv2) > f64::NEG_INFINITY && tv1.min(tv2) < x_min {
                    x_min = tv1.min(tv2);
                }
                if tv1.max(tv2) > x_max {
                    x_max = tv1.max(tv2);
                }
                // VSpan 不约束 y → 延迟回退标志（同 HLine/VLine 机制）
                y_fb_requested = true;
            }
            PlotElement::AxLine { xy1, xy2, .. } => {
                // mpl：datalim 仅贡献用户给定点——slope 形式只贡献 xy1
                // （`datalim = [xy1] if xy2 is None else [xy1, xy2]`，
                // _axes.py axline 原文）；合成方向点不参与
                let (xv1, yv1) = *xy1;
                let tvx = tx(xv1);
                if tvx > f64::NEG_INFINITY && tvx < x_min {
                    x_min = tvx;
                }
                if tvx > x_max {
                    x_max = tvx;
                }
                let tvy = ty(yv1);
                if tvy > f64::NEG_INFINITY && tvy < y_min {
                    y_min = tvy;
                }
                if tvy > y_max {
                    y_max = tvy;
                }
                if let Some((xv2, yv2)) = *xy2 {
                    let tvx2 = tx(xv2);
                    if tvx2 > f64::NEG_INFINITY && tvx2 < x_min {
                        x_min = tvx2;
                    }
                    if tvx2 > x_max {
                        x_max = tvx2;
                    }
                    let tvy2 = ty(yv2);
                    if tvy2 > f64::NEG_INFINITY && tvy2 < y_min {
                        y_min = tvy2;
                    }
                    if tvy2 > y_max {
                        y_max = tvy2;
                    }
                }
            }
            PlotElement::Patch { vertices, .. } => {
                // 数据 Patch 顶点参与自动范围（mpl：data 坐标补丁撑开 limits）
                for &(vx, vy) in vertices {
                    let tvx = tx(vx);
                    let tvy = ty(vy);
                    if tvx > f64::NEG_INFINITY && tvx < x_min {
                        x_min = tvx;
                    }
                    if tvx > x_max {
                        x_max = tvx;
                    }
                    if tvy > f64::NEG_INFINITY && tvy < y_min {
                        y_min = tvy;
                    }
                    if tvy > y_max {
                        y_max = tvy;
                    }
                }
            }
            PlotElement::ScatterMulti { x, y, .. } => {
                for &v in x {
                    let tv = tx(v);
                    if tv > f64::NEG_INFINITY && tv < x_min {
                        x_min = tv;
                    }
                    if tv > x_max {
                        x_max = tv;
                    }
                }
                for &v in y {
                    let tv = ty(v);
                    if tv > f64::NEG_INFINITY && tv < y_min {
                        y_min = tv;
                    }
                    if tv > y_max {
                        y_max = tv;
                    }
                }
            }
        }
    }

    // 延迟回退一级：参考线/参考带元素（axhline/axvline/HSpan/VSpan）不
    // 约束的轴，若无任何元素给出范围则回退 [-1,1]（数值与原逐元素即时
    // 回退一致；时序改到循环后，消除顺序依赖——axhline + hlines(5,8)
    // 原会错得 [-1,8]，现为 [5,8]）。
    if x_min == f64::INFINITY && x_fb_requested {
        x_min = -1.0;
        x_max = 1.0;
    }
    if y_min == f64::INFINITY && y_fb_requested {
        y_min = -1.0;
        y_max = 1.0;
    }
    // 延迟回退二级：空 axes → [-2,2]（既有行为）
    if x_min == f64::INFINITY {
        x_min = -2.0;
        x_max = 2.0;
    }
    if y_min == f64::INFINITY {
        y_min = -2.0;
        y_max = 2.0;
    }

    let x_range = x_max - x_min;
    let y_range = y_max - y_min;
    let x_pad = if x_range.abs() < 1e-10 {
        1.0
    } else {
        x_range * x_margin
    };
    let y_pad = if y_range.abs() < 1e-10 {
        1.0
    } else {
        y_range * y_margin
    };

    // P2.9 brokenaxes（2026-12-31）：显式 xlim/ylim 也经断裂映射——数据空间
    // 的用户范围 → 断裂显示空间（与 tx/ty 同款顺序：BrokenAxis::forward 先）。
    // 此前显式 xlim 直接赋值——断裂时数据经 tx() 压缩到显示空间但范围仍是
    // 数据空间 → 数据点错位出界。修复：显式范围同样过 forward。
    if let Some((l, r)) = xlim {
        x_min = match x_broken {
            Some(ba) if !ba.is_empty() => ba.forward(l),
            _ => l,
        };
        x_max = match x_broken {
            Some(ba) if !ba.is_empty() => ba.forward(r),
            _ => r,
        };
    } else if !tight_image {
        if !x_sticky_min {
            x_min -= x_pad;
        }
        x_max += x_pad;
    }
    if let Some((b, t)) = ylim {
        y_min = match y_broken {
            Some(ba) if !ba.is_empty() => ba.forward(b),
            _ => b,
        };
        y_max = match y_broken {
            Some(ba) if !ba.is_empty() => ba.forward(t),
            _ => t,
        };
    } else if !tight_image {
        if !y_sticky_min {
            y_min -= y_pad;
        }
        y_max += y_pad;
    }

    // 安全防护：确保 min <= max，避免 plotters 因反转范围而卡死
    if x_min > x_max {
        std::mem::swap(&mut x_min, &mut x_max);
    }
    if y_min > y_max {
        std::mem::swap(&mut y_min, &mut y_max);
    }

    ((x_min, x_max), (y_min, y_max))
}
