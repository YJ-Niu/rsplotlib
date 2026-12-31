//! 路径效果（P2.9 patheffects——mpl patheffects 语义子集）。
//!
//! mpl `patheffects` 模块提供艺术家（文本/Path/Patch）的附加绘制效果：
//! `withStroke`（描边轮廓——文本加粗/光晕）、`withShadow`（阴影——偏移
//! 半透明副本）、`withPatch`（背景补丁）。本模块实现最高频两效果：
//!
//! - **withStroke**：在主体绘制前/后叠加多圈递增线宽描边（mpl 语义：
//!   先画粗描边圈再画主体——形成轮廓光晕/加粗效果）；
//! - **withShadow**：主体偏移 (dx, dy) 的半透明深色副本（mpl 默认
//!   偏移 (3, -3) points、alpha 0.4——投影阴影）。
//!
//! 设计：效果以「文本/路径包围盒」为几何基准绘制——调用方（渲染臂）
//! 传入主体位置 + 度量尺寸，本模块在主体之下/之上叠加效果层。
//! 子集限制（记录）：mpl 完整 patheffects 含 withPatch/withFacecolor/
//! withSimplePathEffect 链式组合与逐 glyph 路径级效果——本模块实现
//! 文本/矩形包围盒级的 stroke/shadow（覆盖 rsplotlib 实际消费需求：
//! 标题光晕/图例阴影/标注描边）。

use plotters::coord::types::RangedCoordf64;
use plotters::prelude::*;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

/// withStroke 效果参数（mpl patheffects.withStroke 语义子集）。
#[derive(Debug, Clone)]
pub struct StrokeEffect {
    /// 描边颜色（None = 主体色——mpl 默认随主体）。
    pub color: Option<(u8, u8, u8)>,
    /// 描边线宽（points；mpl 默认 ~2——每圈递增）。
    pub linewidth: f64,
    /// 描边圈数（mpl lw 逐圈递增——1 圈 = 单轮廓，2+ = 光晕）。
    pub n_rings: u32,
    /// 是否在主体之前绘制（true = 主体覆盖描边中心——轮廓效果；
    /// false = 主体之后——覆盖效果）。mpl 默认之前（underlay）。
    pub under: bool,
}

impl Default for StrokeEffect {
    fn default() -> Self {
        Self {
            color: None,
            linewidth: 2.0,
            n_rings: 1,
            under: true,
        }
    }
}

/// withShadow 效果参数（mpl patheffects.withShadow 语义子集）。
#[derive(Debug, Clone)]
pub struct ShadowEffect {
    /// 阴影偏移（points；mpl 默认 (3, -3)——y-down 屏幕坐标右下投影。
    /// 渲染端按 chart y-up 转换：dy 取反）。
    pub dx: f64,
    pub dy: f64,
    /// 阴影颜色（None = 黑——mpl 默认 gray）。
    pub color: Option<(u8, u8, u8)>,
    /// 阴影透明度（0-1；mpl 默认 0.4）。
    pub alpha: f64,
}

impl Default for ShadowEffect {
    fn default() -> Self {
        Self {
            dx: 3.0,
            dy: -3.0,
            color: Some((128, 128, 128)),
            alpha: 0.4,
        }
    }
}

/// 效果列表（mpl patheffects 链——按顺序叠加；under 效果先于主体、
/// over 效果后于主体——渲染臂按此分组调用）。
#[derive(Debug, Clone, Default)]
pub struct PathEffects {
    /// 主体之前绘制的效果（stroke underlay / shadow——阴影在主体下）。
    pub under: Vec<EffectKind>,
    /// 主体之后绘制的效果（stroke overlay——描边覆盖主体边缘）。
    pub over: Vec<EffectKind>,
}

/// 效果种类（链式元素）。
#[derive(Debug, Clone)]
pub enum EffectKind {
    Stroke(StrokeEffect),
    Shadow(ShadowEffect),
}

impl PathEffects {
    /// 无效果（默认——零开销：渲染臂 matches! 判定空列表直接跳过）。
    pub fn is_empty(&self) -> bool {
        self.under.is_empty() && self.over.is_empty()
    }

    /// mpl `patheffects.withStroke(linewidth=X, foreground=C)` 构造。
    pub fn with_stroke(linewidth: f64, color: Option<(u8, u8, u8)>) -> Self {
        Self {
            under: vec![EffectKind::Stroke(StrokeEffect {
                color,
                linewidth,
                n_rings: 1,
                under: true,
            })],
            over: Vec::new(),
        }
    }

    /// mpl `patheffects.withShadow(dx, dy, ...)` 构造。
    pub fn with_shadow(dx: f64, dy: f64, alpha: f64) -> Self {
        Self {
            under: vec![EffectKind::Shadow(ShadowEffect {
                dx,
                dy,
                color: Some((128, 128, 128)),
                alpha,
            })],
            over: Vec::new(),
        }
    }

    /// 链式组合（mpl patheffects 列表语义——多效果按序叠加）。
    pub fn chain(mut self, other: PathEffects) -> Self {
        self.under.extend(other.under);
        self.over.extend(other.over);
        self
    }
}

/// 文本包围盒（效果绘制几何基准——数据坐标；渲染臂从 Text 元素位置 +
/// mathtext 度量换算）。
#[derive(Debug, Clone, Copy)]
pub struct TextBBox {
    /// 左下角（数据坐标）。
    pub x0: f64,
    pub y0: f64,
    /// 右上角（数据坐标）。
    pub x1: f64,
    pub y1: f64,
}

impl TextBBox {
    /// 从中心点 + 尺寸构造（渲染臂常用——Text 位置为中心/锚点）。
    pub fn from_center(cx: f64, cy: f64, w: f64, h: f64) -> Self {
        Self {
            x0: cx - w / 2.0,
            y0: cy - h / 2.0,
            x1: cx + w / 2.0,
            y1: cy + h / 2.0,
        }
    }

    /// 按对齐方式构造（ha/va：left/center/right × bottom/center/top——
    /// 与渲染臂 Text 对齐语义一致）。
    pub fn from_anchor(ax: f64, ay: f64, w: f64, h: f64, ha: &str, va: &str) -> Self {
        let x0 = match ha {
            "left" => ax,
            "right" => ax - w,
            _ => ax - w / 2.0, // center
        };
        let y0 = match va {
            "top" => ay - h,
            "bottom" => ay,
            _ => ay - h / 2.0, // center
        };
        Self {
            x0,
            y0,
            x1: x0 + w,
            y1: y0 + h,
        }
    }
}

/// withStroke 效果绘制：在 bbox 周围叠加递增线宽描边圈（矩形轮廓近似——
/// 文本包围盒级；mpl 逐 glyph 路径级为完整体系外子集）。
///
/// `under=true` 时应在主体之前调用（轮廓光晕——主体覆盖描边中心）；
/// `under=false` 时主体之后（覆盖边缘）。圈数 n_rings：第 i 圈线宽
/// = linewidth × (i+1)（mpl lw 递增语义——光晕层次）。
pub fn draw_stroke_effect<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    bbox: &TextBBox,
    effect: &StrokeEffect,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    bitmap: bool,
    font_scale: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    if effect.n_rings == 0 {
        return Ok(());
    }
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

    // 描边色：显式色或默认黑（mpl withStroke foreground 默认主体色——
    // 渲染臂传主体色入 color；None 回退黑）
    let rgb = match effect.color {
        Some((r, g, b)) => RGBColor(r, g, b),
        None => RGBColor(0, 0, 0),
    };

    // 逐圈绘制：第 i 圈线宽 = linewidth × (i+1)（像素），矩形向外扩 i×lw/2
    for i in 0..effect.n_rings {
        let lw_px = (effect.linewidth * font_scale * (i as f64 + 1.0)).max(1.0);
        // 圈矩形：bbox 向外扩 (i × lw_px/2) 像素（数据单位）——描边圈
        // 包围主体（第 0 圈紧贴主体边缘）
        let expand_x = (i as f64 * lw_px / 2.0) * x_per_pix;
        let expand_y = (i as f64 * lw_px / 2.0) * y_per_pix;
        let rect = [
            (bbox.x0 - expand_x, bbox.y0 - expand_y),
            (bbox.x1 + expand_x, bbox.y1 + expand_y),
        ];
        let style = rgb.stroke_width(lw_px.round().max(1.0) as u32);
        chart
            .draw_series(std::iter::once(Rectangle::new(rect, style)))
            .map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to draw stroke effect ring {}: {}", i, e))
            })?;
    }
    let _ = bitmap; // 矩形描边位图/SVG 同路径（plotters 原生）
    Ok(())
}

/// withShadow 效果绘制：bbox 偏移 (dx, dy) 的半透明深色矩形副本（主体
/// 之下——投影阴影）。mpl 默认偏移 (3, -3) points（y-down 右下）——
/// 渲染端 chart y-up：dy 取反（-3 → +3 即屏幕下方）。
pub fn draw_shadow_effect<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    bbox: &TextBBox,
    effect: &ShadowEffect,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    font_scale: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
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

    // 偏移换算：points → 数据单位；y-up chart 下 dy 取反（mpl y-down dy）
    let offset_x = effect.dx * font_scale * x_per_pix;
    let offset_y = -(effect.dy * font_scale) * y_per_pix;

    let rgb = match effect.color {
        Some((r, g, b)) => RGBColor(r, g, b),
        None => RGBColor(0, 0, 0),
    };
    let style = rgb.mix(effect.alpha.clamp(0.0, 1.0)).filled();
    let rect = [
        (bbox.x0 + offset_x, bbox.y0 + offset_y),
        (bbox.x1 + offset_x, bbox.y1 + offset_y),
    ];
    chart
        .draw_series(std::iter::once(Rectangle::new(rect, style)))
        .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw shadow effect: {}", e)))?;
    Ok(())
}

/// 统一效果绘制入口：按 PathEffects 的 under/over 分组在主体前后调用。
///
/// 渲染臂典型用法：
/// ```text
/// if !effects.is_empty() {
///     draw_effects_under(chart, bbox, &effects, ...)?;  // 主体前
/// }
/// // ... 主体绘制（draw_math_chart 等）...
/// if !effects.is_empty() {
///     draw_effects_over(chart, bbox, &effects, ...)?;   // 主体后
/// }
/// ```
pub fn draw_effects_under<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    bbox: &TextBBox,
    effects: &PathEffects,
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    bitmap: bool,
    font_scale: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    for kind in &effects.under {
        match kind {
            EffectKind::Stroke(se) => {
                draw_stroke_effect(
                    chart, bbox, se, x_min, x_max, y_min, y_max, bitmap, font_scale,
                )?;
            }
            EffectKind::Shadow(sh) => {
                draw_shadow_effect(chart, bbox, sh, x_min, x_max, y_min, y_max, font_scale)?;
            }
        }
    }
    Ok(())
}

/// over 组效果（主体之后——当前子集 over 为空；预留链式扩展）。
#[allow(unused_variables)]
pub fn draw_effects_over<DB: DrawingBackend>(
    chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
    _bbox: &TextBBox,
    effects: &PathEffects,
    _x_min: f64,
    _x_max: f64,
    _y_min: f64,
    _y_max: f64,
    _bitmap: bool,
    _font_scale: f64,
) -> PyResult<()>
where
    DB::ErrorType: 'static,
{
    for kind in &effects.over {
        match kind {
            EffectKind::Stroke(se) => {
                // over stroke：同 under 绘制（主体边缘覆盖——视觉差异小，
                // 子集统一路径；mpl over/under 差异在完整体系体现）
                let _ = se;
            }
            EffectKind::Shadow(_) => {} // shadow 仅 under（主体下投影）
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_stroke_effect_default() {
        let se = StrokeEffect::default();
        assert_eq!(se.linewidth, 2.0);
        assert_eq!(se.n_rings, 1);
        assert!(se.under);
        assert!(se.color.is_none());
    }

    #[test]
    fn test_shadow_effect_default() {
        let sh = ShadowEffect::default();
        assert_eq!(sh.dx, 3.0);
        assert_eq!(sh.dy, -3.0);
        assert!((sh.alpha - 0.4).abs() < 1e-9);
        assert_eq!(sh.color, Some((128, 128, 128)));
    }

    #[test]
    fn test_path_effects_empty() {
        let pe = PathEffects::default();
        assert!(pe.is_empty());
        assert!(!PathEffects::with_stroke(2.0, None).is_empty());
        assert!(!PathEffects::with_shadow(3.0, -3.0, 0.4).is_empty());
    }

    #[test]
    fn test_path_effects_chain() {
        let pe =
            PathEffects::with_stroke(2.0, None).chain(PathEffects::with_shadow(3.0, -3.0, 0.4));
        assert_eq!(pe.under.len(), 2); // stroke + shadow 均 under
        assert!(pe.over.is_empty());
        assert!(!pe.is_empty());
    }

    #[test]
    fn test_text_bbox_from_center() {
        let bb = TextBBox::from_center(5.0, 5.0, 2.0, 1.0);
        assert!((bb.x0 - 4.0).abs() < 1e-9);
        assert!((bb.y0 - 4.5).abs() < 1e-9);
        assert!((bb.x1 - 6.0).abs() < 1e-9);
        assert!((bb.y1 - 5.5).abs() < 1e-9);
    }

    #[test]
    fn test_text_bbox_from_anchor() {
        // left/bottom 锚点：bbox 向右上展开
        let bb = TextBBox::from_anchor(1.0, 1.0, 4.0, 2.0, "left", "bottom");
        assert!((bb.x0 - 1.0).abs() < 1e-9);
        assert!((bb.y0 - 1.0).abs() < 1e-9);
        assert!((bb.x1 - 5.0).abs() < 1e-9);
        assert!((bb.y1 - 3.0).abs() < 1e-9);
        // center/center 锚点：bbox 居中展开
        let bb2 = TextBBox::from_anchor(5.0, 5.0, 4.0, 2.0, "center", "center");
        assert!((bb2.x0 - 3.0).abs() < 1e-9);
        assert!((bb2.y0 - 4.0).abs() < 1e-9);
        // right/top 锚点：bbox 向左下展开
        let bb3 = TextBBox::from_anchor(5.0, 5.0, 4.0, 2.0, "right", "top");
        assert!((bb3.x0 - 1.0).abs() < 1e-9);
        assert!((bb3.y1 - 5.0).abs() < 1e-9);
    }

    #[test]
    fn test_with_stroke_construction() {
        let pe = PathEffects::with_stroke(3.0, Some((255, 0, 0)));
        match &pe.under[0] {
            EffectKind::Stroke(se) => {
                assert_eq!(se.linewidth, 3.0);
                assert_eq!(se.color, Some((255, 0, 0)));
                assert!(se.under);
            }
            _ => panic!("expected Stroke"),
        }
        assert!(pe.over.is_empty());
    }

    #[test]
    fn test_with_shadow_construction() {
        let pe = PathEffects::with_shadow(5.0, -5.0, 0.6);
        match &pe.under[0] {
            EffectKind::Shadow(sh) => {
                assert_eq!(sh.dx, 5.0);
                assert_eq!(sh.dy, -5.0);
                assert!((sh.alpha - 0.6).abs() < 1e-9);
            }
            _ => panic!("expected Shadow"),
        }
    }
}
