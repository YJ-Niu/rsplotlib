use owned_ttf_parser::{AsFaceRef, OwnedFace};
use pyo3::prelude::*;
use std::sync::OnceLock;
/// 全局字体栈，支持多字体的 glyph 回退（fallback）。
///
/// # 原理
///
/// plotters 的 `register_font` 对同一 (family, style) 使用 HashMap insert，
/// 因此只能保存**一个**字体。为了支持 `font.sans-serif = ["Helvetica", "Arial Unicode MS"]`
/// 这样的配置，我们维护一个额外的字体栈。
///
/// 渲染时，对给定的文本，按注册顺序依次检查栈中的每个字体是否能覆盖该文本
/// 中的**所有**字符（通过 `ttf_parser` 查询 cmap 表），选择第一个能全覆盖的字体。
///
/// 这样：
/// - 纯拉丁文本（"ABC 123"）→ 使用第一个字体（Helvetica），尺寸正确。
/// - 含 CJK 的文本（"中文测试"、"中文 ABC"）→ 使用第二个字体（Arial Unicode MS），
///   该字体同时覆盖拉丁和 CJK 字符。
use std::sync::RwLock;
use std::sync::atomic::{AtomicUsize, Ordering};

/// 字体栈中的一条记录
struct FontEntry {
    family: String,
    face: OwnedFace,
}

static FONT_STACK: OnceLock<RwLock<Vec<FontEntry>>> = OnceLock::new();
/// 字体栈当前大小（用于快速判断是否非空，避免获取读锁）
static FONT_STACK_LEN: AtomicUsize = AtomicUsize::new(0);

/// 全局 bold 字体二进制（2026-12-19——fontweight='bold' 显式加粗链路）。
///
/// 根因修复：bold 字体此前仅注册到 ("sans-serif", Bold) 槽，但渲染端
/// `select_family` 返回字体栈**第一个 family**（如 "Helvetica"）——family
/// 失配致 `lookup("Helvetica","bold")` miss 回退 Normal，bold 不生效。
/// 现记录 bold 字体二进制，`push_font` 推入新 family 时同步注册其 Bold 槽，
/// 启动期 `set_bold_font` 注册 sans-serif 后同步全部已有 family。
static BOLD_FONT: OnceLock<Option<Vec<u8>>> = OnceLock::new();

/// 默认 "sans-serif" 字体的解析后 face（由 lib.rs 在启动时注册）。
/// 供 glyph 覆盖查询使用：降级为单行 Unicode 时，若默认字体缺失某上/下标字形，
/// 则退回普通字符，避免渲染出「豆腐块」缺字形方框。
static DEFAULT_FACE: OnceLock<Option<OwnedFace>> = OnceLock::new();

/// 数学字母回退字体（family 名 + 解析后 face），由 lib.rs 在启动时注册。
///
/// 默认 sans（macOS 上为 Arial Unicode MS）只覆盖 BMP，缺 SMP 的
/// 「Mathematical Alphanumeric Symbols」块（U+1D400–1D7FF），因此
/// `\mathcal{A}`(𝒜)、`\mathbb{Z}`(ℤ) 等花体/黑板体字母无字形。这里额外挂一个
/// STIX 类字体作为**最后回退**：仅当字体栈与默认字体都无法覆盖文本时才选它，
/// 从而让这些数学字母真正渲染出来，且不影响普通文本的字体选择。
static MATH_FACE: OnceLock<Option<(String, OwnedFace)>> = OnceLock::new();

/// 通用字体族（如 "monospace"/"serif"）注册表，由 lib.rs 在启动时按平台注册。
///
/// matplotlib 的 `family="monospace"` / `"serif"` 是**通用族关键字**，需映射到
/// 实际字体。plotters 只有把某 family 名 `register_font` 后才能绘制它，否则
/// 抛 `FontUnavailable`。这里记录每个通用族对应的解析后 face：
/// - 供 `resolve_font_family` 判断显式 family 是否可绘制（未注册则回退默认 sans）；
/// - 供覆盖查询：若该族字体无法覆盖文本（如等宽字体缺 CJK），回退默认 sans 避免缺字形。
static NAMED_FACES: OnceLock<RwLock<Vec<FontEntry>>> = OnceLock::new();

fn stack() -> &'static RwLock<Vec<FontEntry>> {
    FONT_STACK.get_or_init(|| RwLock::new(Vec::new()))
}

fn named_faces() -> &'static RwLock<Vec<FontEntry>> {
    NAMED_FACES.get_or_init(|| RwLock::new(Vec::new()))
}

/// 注册一个通用字体族名（如 "monospace"/"serif"）及其字体二进制。
///
/// 调用方（lib.rs）须保证该 `family` 已用相同名称 `register_font` 到 plotters，
/// 方能被实际绘制。解析出的 face 供 `resolve_font_family` 判断可用性与覆盖查询。
pub fn register_named_family(family: &str, data: Vec<u8>) {
    if let Ok(face) = OwnedFace::from_vec(data, 0) {
        let mut v = named_faces().write().unwrap();
        if v.iter().all(|e| e.family != family) {
            v.push(FontEntry {
                family: family.to_string(),
                face,
            });
        }
    }
}

/// 记录默认 "sans-serif" 字体二进制，解析为 face 供 glyph 覆盖查询。
/// 幂等：仅首次调用生效（`OnceLock`）。
pub fn set_default_face(data: Vec<u8>) {
    // PDF 嵌入（P1.4）需原始 TTF 字节——与 face 解析并行存储（clone 一次，
    // 启动期一次性开销，量小）。
    DEFAULT_FONT_BYTES.get_or_init(|| Some(data.clone()));
    DEFAULT_FACE.get_or_init(|| OwnedFace::from_vec(data, 0).ok());
}

/// 默认 sans-serif 字体的原始 TTF 二进制（PDF FontFile2 嵌入 + 度量共用）。
/// None = 启动期未注册任何默认字体。
static DEFAULT_FONT_BYTES: OnceLock<Option<Vec<u8>>> = OnceLock::new();

/// 读取默认 sans-serif 字体二进制（None = 未注册）。
pub fn default_font_bytes() -> Option<Vec<u8>> {
    DEFAULT_FONT_BYTES.get().and_then(|o| o.as_ref()).cloned()
}

/// 记录全局 bold 字体二进制（2026-12-19——fontweight='bold' 显式加粗链路）。
/// 幂等：仅首次调用生效（`OnceLock`）。调用方（lib.rs）须保证该字体已用
/// `register_font(family, FontStyle::Bold, ...)` 注册到至少一个 family。
pub fn set_bold_font(data: Vec<u8>) {
    BOLD_FONT.get_or_init(|| Some(data));
}

/// 读取全局 bold 字体二进制（None = 未注册）。
pub fn bold_font() -> Option<Vec<u8>> {
    BOLD_FONT.get().and_then(|o| o.as_ref()).cloned()
}

/// 为指定 family 注册 bold 槽（2026-12-19——family 失配根因修复）。
///
/// 双注册：① plotters `register_font(family, Bold, ...)`（内置渲染路径——
/// mesh desc 等经 fontdb 按 family+style 查表）；② glyph 镜像表 (family, Bold)
/// 槽（GlyphCacheBackend 快路径）。`select_family` 返回的实际 family（如
/// "Helvetica"）两路都能命中真实 bold 字形。
///
/// 前提：`set_bold_font` 已记录全局 bold 二进制。
pub fn set_bold_font_for_family(family: &str) {
    let Some(bold_bytes) = bold_font() else {
        return;
    };
    {
        let mut bf = bold_families().write().unwrap();
        if !bf.contains(&family.to_string()) {
            bf.push(family.to_string());
        }
    }
    // ① plotters 注册（fontdb family+style 查表——内置渲染路径）
    register_plotters_bold_slot(family, &bold_bytes);
    // ② glyph 镜像表注册（GlyphCacheBackend 快路径）
    register_bold_slot(family, &bold_bytes);
}

/// plotters `register_font(family, Bold, ...)`（2026-12-19——bold family
/// 同步：内置渲染路径经 fontdb 按 family+style 查表）。
fn register_plotters_bold_slot(family: &str, bold_bytes: &[u8]) {
    let leaked: &'static [u8] = Box::leak(bold_bytes.to_vec().into_boxed_slice());
    let _ = plotters::style::register_font(family, plotters::style::FontStyle::Bold, leaked);
}

/// 启动期同步：把全局 bold 字体注册到字体栈**全部已有 family** 的 Bold 槽
/// （2026-12-19——family 失配根因修复）。
///
/// lib.rs 启动顺序：`install_default_bold`（sans-serif Bold 槽 + set_bold_font）
/// → Python 侧 `_font_resolver` 经 push_font 推入实际 family（如 "Helvetica"，
/// 此时 BOLD_FONT 已设 → push_font 内部同步注册其 Bold 槽）→ 本函数兜底同步
/// 所有已在栈 family（覆盖 push_font 早于 set_bold_font 的时序边界）。
pub fn sync_existing_families() {
    if bold_font().is_none() {
        return;
    }
    let families: Vec<String> = {
        let s = stack().read().unwrap();
        s.iter().map(|e| e.family.clone()).collect()
    };
    for family in families {
        set_bold_font_for_family(&family);
    }
}

/// 返回字体栈全部 family 名（2026-12-19——lib.rs 启动期 bold 同步用：
/// 对每个 family 注册 plotters Bold 槽 + glyph 镜像表 Bold 槽）。
pub fn stack_families() -> Vec<String> {
    let s = stack().read().unwrap();
    s.iter().map(|e| e.family.clone()).collect()
}

/// 记录数学字母回退字体（family 名 + 二进制），解析为 face 供覆盖查询与选择。
/// 调用方须保证该 family 已用相同名称 `register_font` 到 plotters，方能被绘制。
/// 幂等：仅首次调用生效（`OnceLock`）。
pub fn set_math_face(family: String, data: Vec<u8>) {
    MATH_FACE.get_or_init(|| OwnedFace::from_vec(data, 0).ok().map(|f| (family, f)));
}

fn math_face() -> Option<&'static (String, OwnedFace)> {
    MATH_FACE.get().and_then(|o| o.as_ref())
}

/// 判断字符能否被实际渲染字体绘制（用于降级路径避免缺字形方框）。
///
/// ASCII 一律视为可渲染。否则依次检查用户注册的字体栈与默认 sans-serif face；
/// 任一覆盖即可。若默认 face 尚未注册（未知），保守假设可渲染，以保留 Unicode
/// 上/下标外观（宁可偶发缺字形，也不过度降级）。
pub fn char_supported(c: char) -> bool {
    if c.is_ascii() {
        return true;
    }
    {
        let s = stack().read().unwrap();
        if s.iter()
            .any(|e| e.face.as_face_ref().glyph_index(c).is_some())
        {
            return true;
        }
    }
    // 数学字母回退字体（STIX 类）覆盖 SMP 数学字母块，让 \mathcal/\mathbb 等
    // 字母不被降级为普通 ASCII。
    if let Some((_, face)) = math_face()
        && face.as_face_ref().glyph_index(c).is_some()
    {
        return true;
    }
    match DEFAULT_FACE.get() {
        Some(Some(face)) => face.as_face_ref().glyph_index(c).is_some(),
        _ => true,
    }
}

/// Python 侧查询：给定单个字符，判断实际渲染字体能否绘制其字形。
/// 供 `_convert_math` 的数学字体命令（\mathcal/\mathbb/…）映射到 Unicode
/// 数学字母符号时做回退决策，缺字形则退回普通字符，避免「豆腐块」。
#[pyfunction]
pub fn glyph_supported(c: char) -> bool {
    char_supported(c)
}

/// 判断文本是否全为 ASCII 字符。
/// 纯 ASCII 文本可以走快速路径——直接使用第一个字体（西文字体肯定能覆盖 ASCII）。
#[inline]
fn is_ascii_text(text: &str) -> bool {
    text.is_ascii()
}

/// 从 TrueType/OpenType 字体二进制数据中提取字体家族名称。
///
/// 优先使用 Name ID 16（Typographic Family Name），
/// 回退到 Name ID 1（Font Family Name）。
/// 对于 TTC 字体集合，尝试每个子字体，返回第一个有名称的。
pub fn extract_family_name(data: &[u8]) -> Option<String> {
    for i in 0..6 {
        let face = match owned_ttf_parser::Face::parse(data, i) {
            Ok(f) => f,
            Err(_) => break,
        };
        for name in face.names() {
            if name.name_id == owned_ttf_parser::name_id::TYPOGRAPHIC_FAMILY
                && let Some(s) = name.to_string()
                && !s.is_empty()
            {
                return Some(s);
            }
        }
        for name in face.names() {
            if name.name_id == owned_ttf_parser::name_id::FAMILY
                && let Some(s) = name.to_string()
                && !s.is_empty()
            {
                return Some(s);
            }
        }
    }
    None
}

/// 检查某个字体是否包含指定文本中的**所有**字符。
/// 使用预解析的 OwnedFace，避免重复解析字体文件。
fn can_render_text(face: &OwnedFace, text: &str) -> bool {
    text.chars()
        .all(|c| face.as_face_ref().glyph_index(c).is_some())
}

/// 将一个字体添加到全局字体栈。
///
/// 实际调用方（`pyfuncs::register_sans_serif_font`）应保证：
/// 1. 同一个字体已通过 `plotters::style::register_font(family, ...)` 注册到 plotters。
///
/// 2026-12-19：family 失配根因修复——若全局 BOLD_FONT 已设（set_bold_font），
/// 同步把该 family 加入 BOLD_FAMILIES 并在 glyph 镜像表注册其 (family, Bold)
/// 槽（select_family 返回的 family 如 "Helvetica" 才能命中 bold 字形）。
pub fn push_font(family: String, data: Vec<u8>) {
    if let Ok(face) = OwnedFace::from_vec(data, 0) {
        // bold 同步：BOLD_FONT 已设 → 记录 family 并双注册 Bold 槽
        // （plotters fontdb + glyph 镜像表——select_family 返回的实际 family
        // 如 "Helvetica" 两路都能命中真实 bold 字形）
        if bold_font().is_some() {
            set_bold_font_for_family(&family);
        }
        let mut s = stack().write().unwrap();
        s.push(FontEntry { family, face });
        FONT_STACK_LEN.store(s.len(), Ordering::Relaxed);
    }
}

/// 已注册 Bold 槽的 family 列表（2026-12-19——bold family 同步注册表）。
/// `set_bold_font` 启动后由 lib.rs 遍历字体栈 + 后续 push_font 增量维护。
static BOLD_FAMILIES: OnceLock<RwLock<Vec<String>>> = OnceLock::new();

fn bold_families() -> &'static RwLock<Vec<String>> {
    BOLD_FAMILIES.get_or_init(|| RwLock::new(Vec::new()))
}

/// 把 bold 字体二进制注册到指定 family 的 glyph 镜像表 Bold 槽
/// （2026-12-19——family 失配根因修复：select_family 返回的实际 family
/// 如 "Helvetica" 需命中 (family, "bold") 才渲染真实 bold 字形）。
fn register_bold_slot(family: &str, bold_bytes: &[u8]) {
    use plotters_backend::FontStyle;
    // FontRef<'static> 要求数据 'static——leak 副本（启动期一次性，量小）
    let leaked: &'static [u8] = Box::leak(bold_bytes.to_vec().into_boxed_slice());
    let Ok(font) = ab_glyph::FontRef::try_from_slice(leaked) else {
        return;
    };
    crate::utils::glyph_cache::register_ab_glyph_raw(family, FontStyle::Bold, font);
}

/// 清空字体栈（主要用于测试 / 重置）。
#[pyfunction]
pub fn clear_font_stack() {
    let mut s = stack().write().unwrap();
    s.clear();
    FONT_STACK_LEN.store(0, Ordering::Relaxed);
}

/// 从字体栈中选择最适合渲染指定文本的字体家族名称。
///
/// 遍历栈中所有字体，返回**第一个**能覆盖文本中所有字符的字体家族名。
/// 如果没有任何字体能完全覆盖，返回 `"sans-serif"` 作为降级。
pub fn select_family(text: &str) -> String {
    let len = FONT_STACK_LEN.load(Ordering::Relaxed);

    // 快速路径：纯 ASCII 文本直接使用第一个字体
    // （第一个字体通常是西文字体，必然能覆盖所有 ASCII 字符）
    if is_ascii_text(text) {
        if len > 0 {
            let s = stack().read().unwrap();
            if let Some(first) = s.first() {
                return first.family.clone();
            }
        }
        return "sans-serif".to_string();
    }

    // 慢路径：遍历所有字体，找第一个能覆盖全部字符的
    if len > 0 {
        let s = stack().read().unwrap();
        for entry in s.iter() {
            if can_render_text(&entry.face, text) {
                return entry.family.clone();
            }
        }
    }

    // 数学字母回退：栈内无字体能覆盖（通常因文本含 SMP 数学字母，如 \mathcal/
    // \mathbb），若 STIX 类数学字体能覆盖全部字符则用它，让花体/黑板体字母真正显示。
    if let Some((fam, face)) = math_face()
        && can_render_text(face, text)
    {
        return fam.clone();
    }

    "sans-serif".to_string()
}

/// 根据文本选择最合适的字体家族名称。
///
/// 如果 `explicit_family` 有值且非空，直接返回它（用户显式指定的优先级最高）。
/// 否则调用 `select_family` 从字体栈中按 glyph 覆盖选择最佳匹配的字体。
///
/// 这是渲染端统一的"字体选择入口"，所有硬编码 "sans-serif" 的地方都应替换为
/// 此函数调用。
pub fn resolve_font_family(text: &str, explicit_family: Option<&str>) -> String {
    if let Some(family) = explicit_family {
        let f = family.trim();
        if !f.is_empty() && f != "sans-serif" {
            // 通用族（monospace/serif）：仅当已注册且能覆盖文本时采用；否则回退默认 sans，
            // 避免 plotters `FontUnavailable`（未注册）或缺字形方框（字体不覆盖该文本）。
            {
                let nf = named_faces().read().unwrap();
                if let Some(entry) = nf.iter().find(|e| e.family == f) {
                    return if can_render_text(&entry.face, text) {
                        f.to_string()
                    } else {
                        // 命中通用族但无法覆盖文本（如等宽字体缺 CJK）→ 回退默认选择。
                        select_family(text)
                    };
                }
            }
            // 用户经 rcParams/register 注册的具体字体族：直接采用（其已在 plotters 注册）。
            if stack().read().unwrap().iter().any(|e| e.family == f) {
                return f.to_string();
            }
            // 其余未知族名：回退默认选择，避免 FontUnavailable。
        }
    }
    select_family(text)
}

/// Python 可调用：返回当前字体栈中所有字体的家族名称列表（调试用）。
#[pyfunction]
pub fn debug_font_stack() -> Vec<String> {
    let s = stack().read().unwrap();
    s.iter().map(|e| e.family.clone()).collect()
}

/// Python 可调用：返回默认 sans-serif 字体二进制（调试/诊断用）。
/// PDF 子集化诊断：确认 default_font_bytes 与渲染实际字体是否一致。
#[pyfunction]
pub fn debug_default_font_bytes() -> Option<Vec<u8>> {
    default_font_bytes()
}

/// Python 可调用：测试某段文本会选择哪个字体（调试用）。
#[pyfunction]
pub fn debug_select_family(text: String) -> String {
    select_family(&text)
}
