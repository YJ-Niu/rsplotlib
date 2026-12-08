use ab_glyph::{Font, FontRef, ScaleFont};
use plotters::style::FontStyle;
use plotters_backend::{
    BackendColor, BackendCoord, BackendStyle, BackendTextStyle, DrawingBackend, DrawingErrorKind,
    FontTransform,
    text_anchor::{HPos, VPos},
};
use std::cell::Cell;
use std::collections::HashMap;
use std::sync::{OnceLock, RwLock};

// 线程局部存储：当前正在绘制的文本旋转角度（度）。
// 由 `draw_math_chart` 在调用 `draw_series` 之前设置，
// `GlyphCacheBackend::draw_text` 读取并应用于像素级字形旋转。
thread_local! {
    static CURRENT_TEXT_ROTATION: Cell<f64> = const { Cell::new(0.0) };
}

/// 设置当前线程的文本旋转角度（度）。
pub fn set_current_rotation(angle: f64) {
    CURRENT_TEXT_ROTATION.set(angle);
}

/// 读取当前线程的文本旋转角度（度）。
fn get_current_rotation() -> f64 {
    CURRENT_TEXT_ROTATION.get()
}

/// 镜像 plotters 私有字体表：family -> (style_str -> (font_id, FontRef))。
/// 与 6 处 `register_font` 一一配对写入，保证同一 (family,style) 指向同一字体。
struct FontMirror {
    by_name: HashMap<String, HashMap<String, (u32, FontRef<'static>)>>,
    next_id: u32,
}

static MIRROR: OnceLock<RwLock<FontMirror>> = OnceLock::new();

fn mirror() -> &'static RwLock<FontMirror> {
    MIRROR.get_or_init(|| {
        RwLock::new(FontMirror {
            by_name: HashMap::new(),
            next_id: 0,
        })
    })
}

/// 与 `plotters::style::register_font` 配对调用：用同一 `&'static [u8]` 建 ab_glyph
/// FontRef 记入镜像表。解析失败则跳过（该 family 走 inner.draw_text 回退，仍正确）。
pub fn register_ab_glyph(name: &str, style: FontStyle, bytes: &'static [u8]) {
    let Ok(font) = FontRef::try_from_slice(bytes) else {
        return;
    };
    let mut m = mirror().write().unwrap();
    let id = m.next_id;
    m.next_id += 1;
    m.by_name
        .entry(name.to_string())
        .or_default()
        .insert(style.as_str().to_string(), (id, font));
}

/// 查 family+style，缺 style 时回退 Normal（与 plotters get_fallback 一致）。
fn lookup(family: &str, style_key: &str) -> Option<(u32, FontRef<'static>)> {
    let m = mirror().read().unwrap();
    let fam = m.by_name.get(family)?;
    fam.get(style_key)
        .or_else(|| fam.get(FontStyle::Normal.as_str()))
        .cloned()
}

/// 单个字形的缓存：覆盖率像素（局部坐标, cov）+ px_bounds().min.y。
struct CachedGlyph {
    px: Vec<(i32, i32, f32)>,
    rect_min_y: f32,
}

/// 包裹任意后端；仅 draw_text 自绘并缓存字形，其余全部转发内层后端。
pub struct GlyphCacheBackend<B: DrawingBackend> {
    inner: B,
    cache: HashMap<(u32, char, u32), Option<CachedGlyph>>,
}

impl<B: DrawingBackend> GlyphCacheBackend<B> {
    pub fn new(inner: B) -> Self {
        Self {
            inner,
            cache: HashMap::new(),
        }
    }
}

impl<B: DrawingBackend> DrawingBackend for GlyphCacheBackend<B> {
    type ErrorType = B::ErrorType;

    fn get_size(&self) -> (u32, u32) {
        self.inner.get_size()
    }
    fn ensure_prepared(&mut self) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.ensure_prepared()
    }
    fn present(&mut self) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.present()
    }
    fn draw_pixel(
        &mut self,
        point: BackendCoord,
        color: BackendColor,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.draw_pixel(point, color)
    }
    fn draw_line<S: BackendStyle>(
        &mut self,
        from: BackendCoord,
        to: BackendCoord,
        style: &S,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.draw_line(from, to, style)
    }
    fn draw_rect<S: BackendStyle>(
        &mut self,
        upper_left: BackendCoord,
        bottom_right: BackendCoord,
        style: &S,
        fill: bool,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.draw_rect(upper_left, bottom_right, style, fill)
    }
    fn draw_path<S: BackendStyle, I: IntoIterator<Item = BackendCoord>>(
        &mut self,
        path: I,
        style: &S,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.draw_path(path, style)
    }
    fn draw_circle<S: BackendStyle>(
        &mut self,
        center: BackendCoord,
        radius: u32,
        style: &S,
        fill: bool,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.draw_circle(center, radius, style, fill)
    }
    fn fill_polygon<S: BackendStyle, I: IntoIterator<Item = BackendCoord>>(
        &mut self,
        vert: I,
        style: &S,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.fill_polygon(vert, style)
    }
    fn blit_bitmap(
        &mut self,
        pos: BackendCoord,
        dim: (u32, u32),
        src: &[u8],
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        self.inner.blit_bitmap(pos, dim, src)
    }
    fn estimate_text_size<TStyle: BackendTextStyle>(
        &self,
        text: &str,
        style: &TStyle,
    ) -> Result<(u32, u32), DrawingErrorKind<Self::ErrorType>> {
        self.inner.estimate_text_size(text, style)
    }

    fn draw_text<TStyle: BackendTextStyle>(
        &mut self,
        text: &str,
        style: &TStyle,
        pos: BackendCoord,
    ) -> Result<(), DrawingErrorKind<Self::ErrorType>> {
        // TEMP 验证开关——bypass glyph cache（plotters 字节对比——验证后移除）。
        if std::env::var_os("RSPLOT_NO_GLYPH_CACHE").is_some() {
            return self.inner.draw_text(text, style, pos);
        }
        let color = style.color();
        if color.alpha == 0.0 {
            return Ok(());
        }
        // 仅处理无旋转文本；有旋转/其它变换交回默认实现，保证正确。
        if !matches!(style.transform(), FontTransform::None) {
            return self.inner.draw_text(text, style, pos);
        }
        // 镜像表缺该 family/style → 回退默认实现。
        let Some((font_id, font_ref)) = lookup(style.family().as_str(), style.style().as_str())
        else {
            return self.inner.draw_text(text, style, pos);
        };
        // layout_box 出错 → 回退默认实现（与默认对错误的处理一致地退让）。
        let Ok(layout) = style.layout_box(text) else {
            return self.inner.draw_text(text, style, pos);
        };
        let ((min_x, min_y), (max_x, max_y)) = layout;
        let width = max_x - min_x;
        let height = max_y - min_y;
        let dx = match style.anchor().h_pos {
            HPos::Left => 0,
            HPos::Right => -width,
            HPos::Center => -width / 2,
        };
        let dy = match style.anchor().v_pos {
            VPos::Top => 0,
            VPos::Center => -height / 2,
            VPos::Bottom => -height,
        };

        let size = style.size();
        let sbits = (size as f32).to_bits();
        let scaled = font_ref.as_scaled(size as f32);
        let (w, h) = self.inner.get_size();

        let mut x_shift = 0f32;
        let mut prev: Option<char> = None;
        for c in text.chars() {
            let gid = scaled.glyph_id(c);
            if let Some(pc) = prev {
                x_shift += scaled.kern(scaled.glyph_id(pc), gid);
            }
            prev = Some(c);

            let key = (font_id, c, sbits);
            let cached = self.cache.entry(key).or_insert_with(|| {
                let glyph = scaled.scaled_glyph(c);
                scaled.outline_glyph(glyph).map(|q| {
                    let rect = q.px_bounds();
                    let mut px = Vec::new();
                    q.draw(|x, y, cov| px.push((x as i32, y as i32, cov)));
                    CachedGlyph {
                        px,
                        rect_min_y: rect.min.y,
                    }
                })
            });

            if let Some(cg) = cached.as_ref() {
                let y_shift = ((size as f32) / 2.0 + cg.rect_min_y) as i32;
                let x_shift_i = x_shift as i32;
                // TEMP DIAG — 字形放置分析（诊断后移除）。
                if std::env::var_os("RSPLOT_GLYPH_DIAG").is_some() {
                    let gx_min = cg.px.iter().map(|p| p.0).min().unwrap_or(0);
                    let gx_max = cg.px.iter().map(|p| p.0).max().unwrap_or(0);
                    let adv = scaled.h_advance(gid);
                    let ink_w = (gx_max - gx_min) as f32;
                    eprintln!(
                        "DIAG c={:?} pen={:.2} adv={:.2} gx=[{},{}] ink_w={} sbear={:.2}",
                        c,
                        x_shift,
                        adv,
                        gx_min,
                        gx_max,
                        ink_w,
                        adv - ink_w
                    );
                }
                let angle = get_current_rotation();
                if angle.abs() > 0.5 {
                    // 应用任意角度旋转
                    let radians = angle.to_radians();
                    let cos_a = radians.cos();
                    let sin_a = radians.sin();
                    let anchor_x = pos.0 + dx;
                    let anchor_y = pos.1 + dy;
                    for &(gx, gy, cov) in &cg.px {
                        let rel_x = (gx + x_shift_i - min_x) as f64;
                        let rel_y = (gy + y_shift - min_y) as f64;
                        let rot_x = rel_x * cos_a - rel_y * sin_a;
                        let rot_y = rel_x * sin_a + rel_y * cos_a;
                        let fx = (anchor_x as f64 + rot_x).round() as i32;
                        let fy = (anchor_y as f64 + rot_y).round() as i32;
                        if fx >= 0 && fx < w as i32 && fy >= 0 && fy < h as i32 {
                            self.inner.draw_pixel((fx, fy), color.mix(cov as f64))?;
                        }
                    }
                } else {
                    for &(gx, gy, cov) in &cg.px {
                        let fx = pos.0 + gx + x_shift_i + dx - min_x;
                        let fy = pos.1 + gy + y_shift + dy - min_y;
                        if fx >= 0 && fx < w as i32 && fy >= 0 && fy < h as i32 {
                            self.inner.draw_pixel((fx, fy), color.mix(cov as f64))?;
                        }
                    }
                }
            }
            // 字体真实 advance（mpl/plotters 同款——旧 ' ' ×1.2 hack 系间距
            // 不均根因：空格比字体度量宽 20%——词隙与字隙节奏不一致——移除；
            // 诊断验证：无空格文本 cache 与 plotters 字节一致——hack 为唯一差异）。
            let advance = scaled.h_advance(gid);
            x_shift += advance;
        }
        Ok(())
    }
}
