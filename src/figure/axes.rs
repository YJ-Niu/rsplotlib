use plotters::coord::ranged1d::{BoldPoints, Ranged};
use plotters::coord::types::RangedCoordf64;
use plotters::prelude::*;
use plotters::style::ShapeStyle;
use plotters::style::text_anchor::{HPos, Pos, VPos};
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::{PyNotImplementedError, PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyAny, PyBytes, PyDict, PyList, PyTuple};

use crate::core::colors::{
    RgbColor, default_color, default_color_str, parse_color, to_plotters_color,
};
use crate::core::elements::{ArrowSpec, ImageRaw, PlotElement};
use crate::figure::scale::{AxisScale, format_tick_value, parse_axis_scale};
use crate::utils::font_stack;
use crate::utils::mathtext::{HAlign, VAlign};

/// 将 Python 对象（list、numpy 数组等）转换为 Vec<f64>
fn py_to_vec_f64(obj: &Bound<'_, PyAny>) -> PyResult<Vec<f64>> {
    // 2026-12-20 修复（zero_copy.py 百万点只渲染 1 点根因）：rsarray/numpy ndarray
    // 暴露 __float__（返回首元素）——此前 extract::<f64>() 在序列分支之前误成功，
    // 把 100 万元素数组当标量返回 vec![f]（单元素），scatter 只画 1 个点。
    // 现数组缓冲提取（PEP 688 buffer / __array_interface__）优先于标量提取：
    // 一维数组走 buffer 零拷贝快路径，标量（纯 f64）仍走下方 extract。
    if let Some((shape, flat)) = array_interface_flat(obj) {
        if shape.is_empty() {
            return Ok(flat);
        }
        if shape.len() == 1 {
            return Ok(flat);
        }
    }
    if let Ok(f) = obj.extract::<f64>() {
        return Ok(vec![f]);
    }
    if let Ok(v) = obj.extract::<Vec<f64>>() {
        return Ok(v);
    }
    if obj.hasattr("tolist")? {
        let list = obj.call_method0("tolist")?;
        if let Ok(f) = list.extract::<f64>() {
            return Ok(vec![f]);
        }
        if let Ok(v) = list.extract::<Vec<f64>>() {
            return Ok(v);
        }
    }
    let items: Vec<Bound<'_, PyAny>> = obj.try_iter()?.collect::<PyResult<Vec<_>>>()?;
    let list = PyList::new(obj.py(), items)?;
    list.extract::<Vec<f64>>()
}

/// 将 Python 对象（list、numpy 数组等）转换为 `Vec<f64>`，缺失值以 `NaN` 哨兵表示。
/// 支持 None 值和空字符串 ""（均视为无值 → NaN），供 `PlotElement::Line` 的断点语义使用。
fn py_to_vec_f64_gaps(obj: &Bound<'_, PyAny>) -> PyResult<Vec<f64>> {
    // 快路径：一维 numpy 风格数组直接读原始缓冲区。NaN 保留为 NaN（既是缺失也是断点），
    // 与旧 .tolist() 路径行为一致（缺失值语义由上层 None/"" 负责，不在此处理）。
    if let Some((shape, flat)) = array_interface_flat(obj)
        && shape.len() == 1
    {
        return Ok(flat);
    }
    // 先尝试直接 extract 为可空序列，再映射 None → NaN
    if let Ok(v) = obj.extract::<Vec<Option<f64>>>() {
        return Ok(v.into_iter().map(|o| o.unwrap_or(f64::NAN)).collect());
    }
    // 尝试调用 .tolist()（numpy 数组）
    if obj.hasattr("tolist")? {
        let list = obj.call_method0("tolist")?;
        if let Ok(v) = list.extract::<Vec<Option<f64>>>() {
            return Ok(v.into_iter().map(|o| o.unwrap_or(f64::NAN)).collect());
        }
    }
    // 尝试逐元素转换
    let mut result = Vec::new();
    for item in obj.try_iter()? {
        let item = item?;
        if item.is_none() {
            result.push(f64::NAN);
        } else if let Ok(v) = item.extract::<f64>() {
            result.push(v);
        } else if let Ok(s) = item.extract::<String>() {
            // 空字符串 "" 视为无值；否则尝试解析为浮点数，失败也视为无值
            if s.is_empty() {
                result.push(f64::NAN);
            } else {
                result.push(s.parse::<f64>().unwrap_or(f64::NAN));
            }
        } else {
            return Err(PyValueError::new_err("Cannot convert element to f64"));
        }
    }
    Ok(result)
}

/// 将 numpy 风格 typestr（如 `<f8`、`|u1`、`<i8`）描述的原始字节解码为 `Vec<f64>`。
///
/// 支持浮点 / 有 (无) 符号整数 / 布尔的常见位宽。字节序：`>` 为大端，其余
/// （`<` `|` `=`）按小端处理（本平台原生小端）。无法识别的 dtype 返回 None，
/// 由调用方回退到 `.tolist()` 路径。
fn bytes_to_f64_vec(typestr: &str, data: &[u8]) -> Option<Vec<f64>> {
    let tb = typestr.as_bytes();
    if tb.len() < 3 {
        return None;
    }
    let kind = tb[1];
    let size: usize = typestr.get(2..)?.parse().ok()?;
    if size == 0 || !data.len().is_multiple_of(size) {
        return None;
    }
    let be = tb[0] == b'>';
    let n = data.len() / size;

    // 快路径：本机小端 f64（plot/scatter 最常见的 `<f8`）字节布局与 `Vec<f64>` 完全一致，
    // 用单次 memcpy 取代 N 次 from_le_bytes 逐元素重建（1M 点提取约 5ms → 1ms）。
    // NaN 等特殊位型按位复制，语义与逐元素路径一致。
    if !be && kind == b'f' && size == 8 && cfg!(target_endian = "little") {
        let mut out = vec![0f64; n];
        // SAFETY: out 有 n*8 字节可写空间，data 恰为 n*8 字节，两者皆按 u8 视图且长度相等。
        let dst = unsafe { std::slice::from_raw_parts_mut(out.as_mut_ptr().cast::<u8>(), n * 8) };
        dst.copy_from_slice(data);
        return Some(out);
    }

    let mut out = Vec::with_capacity(n);
    macro_rules! decode {
        ($t:ty, $sz:literal) => {{
            // chunks_exact 保证每块恰为 $sz 字节，try_into 不会失败，便于自动向量化。
            for chunk in data.chunks_exact($sz) {
                let arr: [u8; $sz] = chunk.try_into().ok()?;
                let v = if be {
                    <$t>::from_be_bytes(arr)
                } else {
                    <$t>::from_le_bytes(arr)
                };
                out.push(v as f64);
            }
        }};
    }
    match (kind, size) {
        (b'f', 4) => decode!(f32, 4),
        (b'f', 8) => decode!(f64, 8),
        (b'i', 1) => decode!(i8, 1),
        (b'i', 2) => decode!(i16, 2),
        (b'i', 4) => decode!(i32, 4),
        (b'i', 8) => decode!(i64, 8),
        (b'u', 1) | (b'b', 1) => decode!(u8, 1),
        (b'u', 2) => decode!(u16, 2),
        (b'u', 4) => decode!(u32, 4),
        (b'u', 8) => decode!(u64, 8),
        _ => return None,
    }
    Some(out)
}

/// 通过 PEP 3118 缓冲协议零拷贝读取 float64 数组（C 序连续），避免
/// `__array_interface__` 触发整块缓冲区序列化成 bytes 的开销。
///
/// 仅当对象暴露与 f64 兼容的缓冲区（rsarray 的 float64 数组经 PEP 688 `__buffer__`、
/// 真 numpy 的 float64 数组、Python 3.12+ 识别）且为 C 序连续时返回
/// `Some((shape, flat_c_order))`。int/bool/datetime 数组（rsarray 只对 float64 暴露
/// 缓冲）、Python list、非连续缓冲、Python ≤ 3.11 下 `get` 均失败，返回 None，由调用方
/// 回退到 `__array_interface__` bytes 路径（其 `bytes_to_f64_vec` 覆盖 int/bool 等 dtype）。
fn buffer_flat_f64(obj: &Bound<'_, PyAny>) -> Option<(Vec<usize>, Vec<f64>)> {
    let buf = PyBuffer::<f64>::get(obj).ok()?;
    if !buf.is_c_contiguous() {
        return None;
    }
    let shape: Vec<usize> = buf.shape().to_vec();
    // to_vec 走单次 PyBuffer_ToContiguous memcpy，不产生 Python 中间对象。
    let flat = buf.to_vec(obj.py()).ok()?;
    Some((shape, flat))
}

/// 直接读取数组的原始缓冲区（C 序连续），避免 `.tolist()` 生成数百万 Python
/// 浮点对象的开销。
///
/// 优先走 PEP 3118 缓冲协议（[`buffer_flat_f64`]，float64 零拷贝）；不支持缓冲的
/// dtype（int/bool/datetime）回退到 `__array_interface__`：当 `data` 为 `bytes`、
/// dtype 可识别、且元素数与 shape 吻合时返回 `Some((shape, flat_c_order))`，否则
/// 返回 None，调用方再回退到 `.tolist()`。
/// 注意：`__array_interface__` 回退分支会复制整个缓冲区，故每次转换只应调用一次。
fn array_interface_flat(obj: &Bound<'_, PyAny>) -> Option<(Vec<usize>, Vec<f64>)> {
    if let Some(res) = buffer_flat_f64(obj) {
        return Some(res);
    }
    let ai = obj.getattr("__array_interface__").ok()?;
    let dict = ai.cast::<PyDict>().ok()?;
    let shape: Vec<usize> = dict.get_item("shape").ok()??.extract().ok()?;
    let typestr: String = dict.get_item("typestr").ok()??.extract().ok()?;
    let data_item = dict.get_item("data").ok()??;
    let bytes = data_item.cast::<PyBytes>().ok()?;
    let flat = bytes_to_f64_vec(&typestr, bytes.as_bytes())?;
    let expected: usize = shape.iter().product();
    if expected != flat.len() {
        return None;
    }
    Some((shape, flat))
}

/// 从 `__array_interface__` 的扁平缓冲区直接构造三维 RGB(A) 图像的逐像素颜色，
/// 跳过 `Vec<Vec<Vec<f64>>>` 的百万级小分配（大图 imshow 的主要开销）。
///
/// 仅处理通道数 >= 3 的三维数组；其余情形返回 None，调用方回退到通用路径
/// （`py_to_vec_vec_vec_f64` + `rgb_pixels_from_3d`，可处理缺失通道）。
/// 颜色约定同 `rgb_pixels_from_3d`：全局最大值 <= 1.0 视为 [0,1] 浮点（乘 255），
/// 否则视为已是 0..255。
fn rgb_rows_from_array_interface(
    obj: &Bound<'_, PyAny>,
) -> Option<(Vec<(u8, u8, u8)>, usize, usize)> {
    let (shape, flat) = array_interface_flat(obj)?;
    let &[rows, cols, ch] = shape.as_slice() else {
        return None;
    };
    if ch < 3 {
        return None;
    }
    let mut max_v = 0.0f64;
    for &v in &flat {
        if v.is_finite() && v > max_v {
            max_v = v;
        }
    }
    let scale = if max_v <= 1.0 { 255.0 } else { 1.0 };
    let to_u8 = |v: f64| -> u8 { (v * scale).round().clamp(0.0, 255.0) as u8 };
    let mut out = Vec::with_capacity(rows * cols);
    for r in 0..rows {
        let base_r = r * cols * ch;
        for c in 0..cols {
            let base = base_r + c * ch;
            out.push((
                to_u8(flat[base]),
                to_u8(flat[base + 1]),
                to_u8(flat[base + 2]),
            ));
        }
    }
    Some((out, cols, rows))
}

/// 将 Python 对象转换为 Vec<Vec<f64>>（用于 boxplot、hist 等）
fn py_to_vec_vec_f64(obj: &Bound<'_, PyAny>) -> PyResult<Vec<Vec<f64>>> {
    // 快路径：numpy 风格数组直接读原始缓冲区，避免 .tolist() 开销。
    if let Some((shape, flat)) = array_interface_flat(obj) {
        match shape.as_slice() {
            [rows, cols] => {
                let mut out = Vec::with_capacity(*rows);
                for r in 0..*rows {
                    out.push(flat[r * cols..(r + 1) * cols].to_vec());
                }
                return Ok(out);
            }
            [_] => return Ok(vec![flat]),
            _ => {}
        }
    }
    if let Ok(v) = obj.extract::<Vec<Vec<f64>>>() {
        return Ok(v);
    }
    if obj.hasattr("tolist")? {
        let list = obj.call_method0("tolist")?;
        if let Ok(v) = list.extract::<Vec<Vec<f64>>>() {
            return Ok(v);
        }
        // 可能是 1D 数组
        if let Ok(v) = list.extract::<Vec<f64>>() {
            return Ok(vec![v]);
        }
    }
    // 尝试作为 1D 数组
    if let Ok(v) = obj.extract::<Vec<f64>>() {
        return Ok(vec![v]);
    }
    Err(PyValueError::new_err("Cannot convert to Vec<Vec<f64>>"))
}

/// 将 Python 对象转换为 Vec<Vec<Vec<f64>>>（用于 imshow 的 RGB(A) 三维图像）。
/// 失败（例如输入是二维标量图）时返回 Err，调用方据此回退到二维处理路径。
fn py_to_vec_vec_vec_f64(obj: &Bound<'_, PyAny>) -> PyResult<Vec<Vec<Vec<f64>>>> {
    // 快路径：numpy 风格数组直接读原始缓冲区，避免 .tolist() 开销。
    if let Some((shape, flat)) = array_interface_flat(obj) {
        if let [d0, d1, d2] = shape.as_slice() {
            let mut out = Vec::with_capacity(*d0);
            for i in 0..*d0 {
                let mut plane = Vec::with_capacity(*d1);
                for j in 0..*d1 {
                    let start = (i * d1 + j) * d2;
                    plane.push(flat[start..start + d2].to_vec());
                }
                out.push(plane);
            }
            return Ok(out);
        }
        // 是数组但非三维（如二维标量图）：明确失败，让调用方回退到二维路径，
        // 不再调用 .tolist()（避免大数组转 Python 列表的巨额开销）。
        return Err(PyValueError::new_err("array is not a 3-D RGB(A) image"));
    }
    if let Ok(v) = obj.extract::<Vec<Vec<Vec<f64>>>>() {
        return Ok(v);
    }
    if obj.hasattr("tolist")? {
        let list = obj.call_method0("tolist")?;
        return list.extract::<Vec<Vec<Vec<f64>>>>();
    }
    obj.extract::<Vec<Vec<Vec<f64>>>>()
}

/// 将三维 RGB(A) 图像数据转换为逐像素 (u8, u8, u8)。
///
/// 遵循 matplotlib 约定：浮点 RGB 在 [0,1]，整数 RGB 在 [0,255]。以全局最大值判断：
/// 最大值 <= 1.0 视为 [0,1] 浮点（乘 255），否则视为已是 0..255。多于 3 个通道
/// （如 RGBA）时仅取前三个通道。
fn rgb_pixels_from_3d(data: &[Vec<Vec<f64>>]) -> (Vec<(u8, u8, u8)>, usize, usize) {
    let mut max_v = 0.0f64;
    for row in data {
        for px in row {
            for &c in px {
                if c.is_finite() && c > max_v {
                    max_v = c;
                }
            }
        }
    }
    let scale = if max_v <= 1.0 { 255.0 } else { 1.0 };
    let to_u8 = |v: f64| -> u8 { (v * scale).round().clamp(0.0, 255.0) as u8 };
    let rows = data.len();
    let cols = data.first().map(|r| r.len()).unwrap_or(0);
    let mut out = Vec::with_capacity(rows * cols);
    for row in data {
        for px in row {
            let r = px.first().copied().unwrap_or(0.0);
            let g = px.get(1).copied().unwrap_or(0.0);
            let b = px.get(2).copied().unwrap_or(0.0);
            out.push((to_u8(r), to_u8(g), to_u8(b)));
        }
    }
    (out, cols, rows)
}
use crate::figure::axis::{Axis, Patch, SpineDict};

/// 将 imshow / imsave 的图像数组转换为逐像素 RGB，按数组自然行序（第 0 行在最前）。
///
/// - 三维 MxNx3/4：取 RGB(A) 前三通道作为像素颜色（浮点 [0,1] 或整数 [0,255]）；
/// - 二维 MxN 标量：按 vmin/vmax（缺省取有限值 min/max）归一化后经 `cmap` 上色。
///
/// 不做 origin 翻转——调用方按 'upper'/'lower' 自行处理行序。
/// 返回 `(行主序扁平像素, 宽 w, 高 h)`，`pixels.len() == w * h`。
pub(crate) fn image_array_to_rgb_rows(
    x: &Bound<'_, PyAny>,
    cmap: &str,
    vmin: Option<f64>,
    vmax: Option<f64>,
) -> PyResult<(Vec<(u8, u8, u8)>, usize, usize)> {
    // 快路径：三维 RGB(A) 数组直接从扁平缓冲区取色，跳过嵌套 Vec 分配。
    if let Some(res) = rgb_rows_from_array_interface(x) {
        return Ok(res);
    }
    if let Ok(rgb3) = py_to_vec_vec_vec_f64(x) {
        return Ok(rgb_pixels_from_3d(&rgb3));
    }
    let data = py_to_vec_vec_f64(x)?;
    let (mut auto_lo, mut auto_hi) = (f64::INFINITY, f64::NEG_INFINITY);
    for row in &data {
        for &v in row {
            if v.is_finite() {
                auto_lo = auto_lo.min(v);
                auto_hi = auto_hi.max(v);
            }
        }
    }
    let lo = vmin.unwrap_or(auto_lo);
    let hi = vmax.unwrap_or(auto_hi);
    let range = if (hi - lo).abs() < 1e-12 {
        1.0
    } else {
        hi - lo
    };
    let rows = data.len();
    let cols = data.first().map(|r| r.len()).unwrap_or(0);
    let mut out = Vec::with_capacity(rows * cols);
    for row in &data {
        for &v in row {
            let t = ((v - lo) / range).clamp(0.0, 1.0);
            let c = crate::core::colormap::colormap_color(cmap, t);
            out.push((c.0, c.1, c.2));
        }
    }
    Ok((out, cols, rows))
}

/// 就地按行块上下翻转扁平（行主序）像素缓冲区，用于 origin='lower' 的行序翻转。
/// `w`/`h` 为图像宽/高，`pixels.len()` 须等于 `w * h`。
/// 二维标量数据按 [lo, hi] 归一化（线性或对数）后经 colormap 上色，
/// 行主序扁平 RGB。imshow 的 2D 路径与 set_clim 重上色共用。
fn colorize_2d(
    data: &[Vec<f64>],
    cmap: &str,
    lo: f64,
    hi: f64,
    use_log: bool,
) -> Vec<(u8, u8, u8)> {
    let range = if (hi - lo).abs() < 1e-12 {
        1.0
    } else {
        hi - lo
    };
    let log_lo = lo.ln();
    let log_range = hi.ln() - lo.ln();
    let n = data.first().map(|r| r.len()).unwrap_or(0) * data.len();
    let mut pixels: Vec<(u8, u8, u8)> = Vec::with_capacity(n);
    for row in data {
        for &v in row {
            let t = if use_log {
                if v > 0.0 {
                    ((v.ln() - log_lo) / log_range).clamp(0.0, 1.0)
                } else {
                    0.0
                }
            } else {
                ((v - lo) / range).clamp(0.0, 1.0)
            };
            let c = crate::core::colormap::colormap_color(cmap, t);
            pixels.push((c.0, c.1, c.2));
        }
    }
    pixels
}

pub(crate) fn flip_image_rows(pixels: &mut [(u8, u8, u8)], w: usize, h: usize) {
    if w == 0 || h == 0 {
        return;
    }
    let mut top = 0usize;
    let mut bot = h - 1;
    while top < bot {
        let (a, b) = (top * w, bot * w);
        for c in 0..w {
            pixels.swap(a + c, b + c);
        }
        top += 1;
        bot -= 1;
    }
}

/// 解析 matplotlib 风格的 aspect 值。
///
/// - `auto` / `none` / 空 → None（数据区填满子图框，不约束单位长度）；
/// - `equal` → Some(1.0)（X/Y 轴单位长度相同）；
/// - 数值字符串 → Some(该值)，为「y 单位显示长度 / x 单位显示长度」，须 > 0；
/// - 其余无法识别的值 → None。
fn parse_aspect(s: &str) -> Option<f64> {
    let key = s.trim().to_ascii_lowercase();
    match key.as_str() {
        "" | "auto" | "none" => None,
        "equal" => Some(1.0),
        _ => key
            .parse::<f64>()
            .ok()
            .filter(|v| v.is_finite() && *v > 0.0),
    }
}

thread_local! {
    /// 字体尺寸随 figsize 缩放的因子：以默认 figsize 为基准 1.0，小图 <1、大图 >1。
    /// 渲染开始前由 `Figure::render_to_backend` 依据当前 figsize 设置，仅经 `scale_font`
    /// 作用于字体（及由字体驱动的布局测量），不影响线宽/marker/dash（它们直接用 font_scale/
    /// marker_scale）。渲染在 GIL 下单线程顺序执行，且每次渲染入口都会重设此值，故无需复位。
    static FONT_SIZE_FACTOR: std::cell::Cell<f64> = const { std::cell::Cell::new(1.0) };
}

/// 设置字体随 figsize 缩放的因子（见 [`FONT_SIZE_FACTOR`]）。非正/非有限值回退为 1.0。
pub fn set_font_size_factor(factor: f64) {
    let f = if factor.is_finite() && factor > 0.0 {
        factor
    } else {
        1.0
    };
    FONT_SIZE_FACTOR.with(|c| c.set(f));
}

/// 默认字体尺寸的整体缩放系数：仅用于各处**未被用户显式指定**的默认字号
/// （刻度值、坐标轴标签、标题、图例、颜色条等），在传入 [`scale_font`] 之前先乘以
/// 此系数。用户显式设置的字号不经此系数，按原值渲染。
///
/// 2026-12-19：2.0 → 1.2（缩小 40%）→ 1.14（再减 5%）——用户反馈「所有字体
/// 再减小 5%，包括但不限于 title、label、刻度值」。1.14 = 1.2 × 0.95。
pub const DEFAULT_FONT_SCALE: f64 = 1.14;

/// 轴标签（xlabel/ylabel）与 Colorbar set_label 默认字号的额外缩小系数
/// （2026-12-19——用户「xlabel、ylabel、set_label 字体大小减小 15%」）。
/// 仅作用于**未显式指定 fontsize** 的默认回退路径；显式 fontsize 原值渲染。
/// 「不加粗」：rsplotlib 字体基础设施仅注册 FontStyle::Normal（无 bold 变体，
/// axes.rs validate_font_style_kwargs 注释先例）——fontweight 存储但渲染恒
/// normal，已天然满足，无需改动。
pub const AXIS_LABEL_FONT_SCALE: f64 = 0.85;

/// title 与数据区顶部间距（title_pad）的缩放系数（2026-12-19——用户
/// 「title 与图的间距减小 30%」曾加力至 0.08，但用户复测明确「title 和图
/// 之间要有间隙」——0.08 过小（pad=15 → 1.2 数据单位 ≈ 2px 视觉无间隙）。
/// 恢复 0.25（pad=15 → 3.75 数据单位 ≈ 6px + 字高基线，间隙明显且紧凑）。
/// 作用于 [`Axes::title_pad`] 的**默认值与显式 set_title(pad=) 值**（draw_title
/// 消费点统一乘）——此前仅改默认值，用户脚本显式 pad=15 覆盖默认致调整无效。
pub const TITLE_PAD_SCALE: f64 = 0.25;

/// 字体大小缩放并四舍五入到整数像素：`size × font_scale(dpi/72) × figsize 因子`。
/// 纯缩放，不含任何默认字号加成——默认字号的放大在调用点用 [`DEFAULT_FONT_SCALE`]
/// 完成，以免波及用户显式指定的字号。
pub fn scale_font(size: f64, font_scale: f64) -> f64 {
    let figsize_factor = FONT_SIZE_FACTOR.with(|c| c.get());
    (size * font_scale * figsize_factor * 0.8).round()
}

/// 解析 matplotlib `arrowprops` dict 为 [`ArrowSpec`]。
///
/// 传入的 `props` 应为 dict（非 dict 时按空 dict 处理，即简单箭头）。
/// - 含 `arrowstyle` 键 → 「花式」箭头，`style` 为归一化样式（逗号后的参数被忽略）；
/// - 否则 → 「简单」箭头，`style` 为空串，用 `width`/`headwidth`/`headlength`/`shrink`。
///
/// 颜色回退：描边色取 `color`/`ec`/`edgecolor`，缺省用标注文本色 `text_color`；
/// 填充色取 `facecolor`/`fc`，缺省用描边色。
fn parse_arrowprops(
    props: &Bound<'_, PyAny>,
    text_color: &str,
    fontsize: f64,
) -> Option<ArrowSpec> {
    let dict = props.cast::<PyDict>().ok();
    let get_f64 = |keys: &[&str]| -> Option<f64> {
        let d = dict.as_ref()?;
        for k in keys {
            if let Ok(Some(v)) = d.get_item(k)
                && let Ok(f) = v.extract::<f64>()
            {
                return Some(f);
            }
        }
        None
    };
    let get_str = |keys: &[&str]| -> Option<String> {
        let d = dict.as_ref()?;
        for k in keys {
            if let Ok(Some(v)) = d.get_item(k)
                && let Ok(s) = v.extract::<String>()
            {
                return Some(s);
            }
        }
        None
    };

    // arrowstyle：只取逗号前的样式记号（忽略 "->,head_width=0.4" 里的参数）。
    let style = get_str(&["arrowstyle"])
        .map(|s| s.split(',').next().unwrap_or("").trim().to_string())
        .unwrap_or_default();
    // 第十四批：connectionstyle arc3 解析（mpl patches.py Arc3@2992——
    // 'arc3,rad=0.3' 二次 Bézier 曲率；裸 'arc3' = rad 0（直线）；其他
    // 样式（angle/bar/…）→ None 忽略（子集——记录）。
    let arc_rad = get_str(&["connectionstyle"]).and_then(|cs| {
        let mut tokens = cs.split(',');
        let head = tokens.next().unwrap_or("").trim().to_ascii_lowercase();
        if head != "arc3" {
            return None;
        }
        let mut rad = 0.0f64;
        for tok in tokens {
            if let Some((k, v)) = tok.split_once('=')
                && k.trim().eq_ignore_ascii_case("rad")
                && let Ok(f) = v.trim().parse::<f64>()
            {
                rad = f;
                break;
            }
        }
        Some(rad)
    });
    let color = get_str(&["color", "ec", "edgecolor"]).unwrap_or_else(|| text_color.to_string());
    let face_color = get_str(&["facecolor", "fc"]);
    let linewidth = get_f64(&["linewidth", "lw"]).unwrap_or(1.0);
    let mutation_scale = get_f64(&["mutation_scale"]).unwrap_or(fontsize);
    let shrink_frac = get_f64(&["shrink"]).unwrap_or(0.0).clamp(0.0, 0.45);
    let shrink_a = get_f64(&["shrinkA"]).unwrap_or(2.0);
    let shrink_b = get_f64(&["shrinkB"]).unwrap_or(2.0);
    let alpha = get_f64(&["alpha"]).unwrap_or(1.0);
    // 简单箭头默认尺寸：杆宽 / 头宽 / 头长。相较常见默认值整体收窄、缩短 30%，
    // 使默认箭头更纤细（杆与头均窄 30%、头长短 30%）。用户显式传值时不受影响。
    let width = get_f64(&["width"]).unwrap_or(2.8);
    let head_width = get_f64(&["headwidth"]).unwrap_or(8.4);
    let head_length = get_f64(&["headlength"]).unwrap_or(10.5);

    Some(ArrowSpec {
        style,
        color,
        face_color,
        linewidth,
        mutation_scale,
        shrink_a,
        shrink_b,
        shrink_frac,
        alpha,
        width,
        head_width,
        head_length,
        arc_rad, // 第十四批：arc3 曲率（None = 直线——字节一致守卫）。
    })
}

/// 解析并注册用户显式指定的字体族名。
///
/// 通过 Python 的 `_font_resolver.resolve_font_path` 找到字体文件路径，读入后
/// 用 `Box::leak` 提升为 'static 并注册到 plotters（同 (family, style) 会覆盖）。
/// 成功时返回该字体族名（供渲染时作为 family 使用），失败或名字为空时返回 None。
fn resolve_and_register_family(py: Python<'_>, family: Option<String>) -> Option<String> {
    family.and_then(|family_name| {
        if family_name.is_empty() {
            return None;
        }
        if let Ok(resolver_mod) = py.import("rsplotlib.utils._font_resolver")
            && let Ok(path_obj) = resolver_mod.call_method1("resolve_font_path", (&family_name,))
            && let Ok(Some(path)) = path_obj.extract::<Option<String>>()
            && let Ok(font_data) = std::fs::read(&path)
        {
            let font_ref: &'static [u8] = Box::leak(font_data.into_boxed_slice());
            let _ = plotters::style::register_font(&family_name, FontStyle::Normal, font_ref);
            crate::utils::glyph_cache::register_ab_glyph(&family_name, FontStyle::Normal, font_ref);
            return Some(family_name);
        }
        None
    })
}

/// mpl 字体样式 kwargs 校验先例（_validate_text_props → Text._set_fontweight/
/// _set_fontstyle/... 的 ValueError 语义——fontweight 数字须在 [0,1000]）。
/// rsplotlib 字体基础设施仅注册 FontStyle::Normal（无 bold/italic 字体变体——
/// 既有子集）：校验通过即接受（渲染按 normal 槽——mpl 合成 bold 亦走 normal
/// 字体槽加粗，行为近似一致）；无效值 ValueError（硬断点消除 + mpl 文案）。
pub fn validate_font_style_kwargs(
    fontweight: Option<&str>,
    fontstyle: Option<&str>,
    variant: Option<&str>,
) -> PyResult<()> {
    if let Some(w) = fontweight {
        let ok = matches!(w, "normal" | "bold" | "bolder" | "lighter")
            || w.parse::<f64>()
                .map(|v| (0.0..=1000.0).contains(&v))
                .unwrap_or(false);
        if !ok {
            return Err(PyValueError::new_err(format!(
                "fontweight must be numeric or one of {{'normal', 'bold', 'bolder', 'lighter',}}, not {w:?}"
            )));
        }
    }
    if let Some(s) = fontstyle
        && !matches!(s, "normal" | "italic" | "oblique")
    {
        return Err(PyValueError::new_err(format!(
            "fontstyle must be one of {{'normal', 'italic', 'oblique'}}, not {s:?}"
        )));
    }
    if let Some(v) = variant
        && !matches!(v, "normal" | "small-caps")
    {
        return Err(PyValueError::new_err(format!(
            "variant must be one of {{'normal', 'small-caps'}}, not {v:?}"
        )));
    }
    Ok(())
}

/// matplotlib linestyle 归一化：空串 / 'None' / 'none' 表示不画线（统一为单空格）。
fn normalize_linestyle(ls: &str) -> String {
    if ls.is_empty() || ls.eq_ignore_ascii_case("none") || ls.eq_ignore_ascii_case("null") {
        " ".to_string()
    } else {
        ls.to_string()
    }
}

/// matplotlib Line2D 兼容句柄：引用父 Axes 中某条折线元素，支持事后修改样式
/// （如 `l.set_linestyle(':')`）。修改直接作用于父 Axes 存储的绘图元素。
#[pyclass]
pub struct Line2D {
    pub parent: Option<Py<PyAny>>,
    pub index: usize,
}

impl Line2D {
    fn with_line<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_line<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }
}

#[pymethods]
impl Line2D {
    fn set_linestyle(&self, py: Python<'_>, ls: &str) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { linestyle, .. } = elem {
                *linestyle = normalize_linestyle(ls);
            }
        });
    }

    fn set_color(&self, py: Python<'_>, color: &str) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { color: c, .. } = elem {
                *c = color.to_string();
            }
        });
    }

    fn set_linewidth(&self, py: Python<'_>, lw: f64) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { linewidth, .. } = elem {
                *linewidth = lw;
            }
        });
    }

    fn set_marker(&self, py: Python<'_>, marker: &str) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { marker: m, .. } = elem {
                *m = Some(marker.to_string());
            }
        });
    }

    fn set_markevery(&self, py: Python<'_>, markevery: &Bound<'_, PyAny>) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { markevery: m, .. } = elem {
                *m = Some(markevery.to_string());
            }
        });
    }

    fn set_label(&self, py: Python<'_>, label: &str) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { label: l, .. } = elem {
                *l = Some(label.to_string());
            }
        });
    }

    /// 返回已解析的线条颜色（'#rrggbb'）：与图例取色一致，空色回退到 color_idx 默认色。
    fn get_color(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line {
                color, color_idx, ..
            } = elem
            {
                let rgb =
                    parse_color(color, *color_idx).unwrap_or_else(|_| default_color(*color_idx));
                out = Some(format!("#{:02x}{:02x}{:02x}", rgb.0, rgb.1, rgb.2));
            }
        });
        out
    }

    fn get_linestyle(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { linestyle, .. } = elem {
                out = Some(linestyle.clone());
            }
        });
        out
    }

    fn get_linewidth(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { linewidth, .. } = elem {
                out = Some(*linewidth);
            }
        });
        out
    }

    fn get_marker(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { marker, .. } = elem {
                out = marker.clone();
            }
        });
        out
    }

    fn get_label(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { label, .. } = elem {
                out = label.clone();
            }
        });
        out
    }

    /// mpl Line2D.set_alpha：线/marker 透明度（0-1，越界 clamp；P0-10——修改
    /// 作用于父 Axes 元素，下次渲染生效）
    fn set_alpha(&self, py: Python<'_>, alpha: f64) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { alpha: a, .. } = elem {
                *a = alpha.clamp(0.0, 1.0);
            }
        });
    }

    fn get_alpha(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { alpha, .. } = elem {
                out = Some(*alpha);
            }
        });
        out
    }

    /// mpl Artist.set_visible（Line2D 继承——P0-3 子集补齐）：false = 渲染时
    /// 不绘制。仅影响渲染；数据范围/图例行为不变（子集语义）。
    fn set_visible(&self, py: Python<'_>, b: bool) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { visible, .. } = elem {
                *visible = b;
            }
        });
    }

    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { visible, .. } = elem {
                out = Some(*visible);
            }
        });
        out
    }

    /// mpl Artist.set_clip_on（2026-12-31——裁剪开关接线）：true（默认）=
    /// 数据裁剪到轴范围；false = 允许越界绘制（绕过轴裁剪）。句柄状态存储
    /// （Line 臂渲染门控预留——plotters 天然裁剪到 chart 范围，完整越界
    /// 绘制需绕过 chart 范围——架构级工程后续扩展）。
    fn set_clip_on(&self, py: Python<'_>, b: bool) {
        self.with_line(py, |elem| {
            if let PlotElement::Line { clip_on, .. } = elem {
                *clip_on = b;
            }
        });
    }

    fn get_clip_on(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { clip_on, .. } = elem {
                out = Some(*clip_on);
            }
        });
        out
    }

    /// mpl Artist.set_clip_path（2026-12-31——自定义路径裁剪接线）：设置线条
    /// 的自定义裁剪路径。接受顶点序列 `[(x, y), ...]`（数据坐标闭合多边形——
    /// Sutherland-Hodgman 裁剪）；None → 清除裁剪路径（恢复轴范围/clip_on）。
    ///
    /// 非法输入（非序列 / 顶点不足 3 / 非数值坐标）→ ValueError（显式——不
    /// 静默丢弃）。渲染臂在 tx/ty 尺度映射前应用（数据坐标空间裁剪）。
    #[pyo3(signature = (path=None))]
    fn set_clip_path(&self, py: Python<'_>, path: Option<Bound<'_, PyAny>>) -> PyResult<()> {
        // None → 清除裁剪路径
        let Some(path_obj) = path else {
            self.with_line(py, |elem| {
                if let PlotElement::Line { clip_path, .. } = elem {
                    *clip_path = None;
                }
            });
            return Ok(());
        };
        // 解析顶点序列 [(x, y), ...]
        let pts: Vec<(f64, f64)> = path_obj.extract().map_err(|_| {
            PyValueError::new_err("set_clip_path() expects [(x, y), ...] vertex sequence")
        })?;
        if pts.len() < 3 {
            return Err(PyValueError::new_err(format!(
                "set_clip_path() needs at least 3 vertices, got {}",
                pts.len()
            )));
        }
        self.with_line(py, |elem| {
            if let PlotElement::Line { clip_path, .. } = elem {
                *clip_path = Some(pts.clone());
            }
        });
        Ok(())
    }

    fn get_clip_path(&self, py: Python<'_>) -> Option<Vec<(f64, f64)>> {
        let mut out = None;
        self.read_line(py, |elem| {
            if let PlotElement::Line { clip_path, .. } = elem {
                out = clip_path.clone();
            }
        });
        out
    }
}

/// 解析线段端点参数（mpl hlines/vlines 的 xmin/xmax/ymin/ymax）：标量或
/// 序列；序列长度须为 1（广播到所有线段）或等于 n，否则 ValueError
/// （numpy 广播语义——mpl 经 _combine_masks/LineCollection 同理）。
/// None → 默认值。
fn parse_seg_endpoints(
    obj: Option<&Bound<'_, PyAny>>,
    n: usize,
    default: f64,
) -> PyResult<Vec<f64>> {
    let obj = match obj {
        Some(o) => o,
        None => return Ok(vec![default; n]),
    };
    if let Ok(v) = obj.extract::<f64>() {
        return Ok(vec![v; n]);
    }
    let vals = py_to_vec_f64(obj)?;
    match vals.len() {
        1 => Ok(vec![vals[0]; n]),
        k if k == n => Ok(vals),
        _ => Err(pyo3::exceptions::PyValueError::new_err(format!(
            "operands could not be broadcast together with shapes ({}, ) and ({}, )",
            vals.len(),
            n
        ))),
    }
}

/// 解析 bbox dict 型对象（facecolor/edgecolor/pad/alpha，dict.get 协议）→ BBox。
/// text() 创建路径与 Text.set_bbox 共用（P0-3 子集补齐）。
fn parse_bbox_props(bbox_obj: &Bound<'_, PyAny>) -> crate::core::elements::BBox {
    let face_color = bbox_obj
        .call_method1("get", ("facecolor",))
        .ok()
        .and_then(|fc| {
            if fc.is_none() {
                None
            } else {
                fc.extract::<String>().ok()
            }
        });

    let edge_color = bbox_obj
        .call_method1("get", ("edgecolor",))
        .ok()
        .and_then(|ec| {
            if ec.is_none() {
                None
            } else {
                ec.extract::<String>().ok()
            }
        });

    let pad = bbox_obj
        .call_method1("get", ("pad",))
        .ok()
        .and_then(|p| {
            if p.is_none() {
                None
            } else {
                p.extract::<f64>().ok()
            }
        })
        .unwrap_or(0.0);

    let alpha = bbox_obj
        .call_method1("get", ("alpha",))
        .ok()
        .and_then(|a| {
            if a.is_none() {
                None
            } else {
                a.extract::<f64>().ok()
            }
        })
        .unwrap_or(1.0);

    crate::core::elements::BBox {
        face_color,
        edge_color,
        pad,
        alpha,
    }
}

/// 2026-12-30 P2.9：path_effects Python 参数解析（mpl patheffects 语义子集）。
///
/// 接受形态：
/// - None / 空序列 → None（无效果——渲染臂零开销跳过）；
/// - 序列元素为字典 `{'withStroke': {'linewidth': X, 'foreground': 'C'}}` /
///   `{'withShadow': {'dx': X, 'dy': Y, 'alpha': A, 'color': 'C'}}`——按
///   mpl patheffects.withStroke/withShadow 工厂语义解析；
/// - 字符串简写：`'stroke'`（默认 linewidth=2）/ `'shadow'`（默认 (3,-3) α=0.4）
///   / `'stroke:3'` / `'shadow:3,-3'`——轻量快捷形态（mpl 完整工厂对象不识别，
///   显式 ValueError——不静默丢弃）。
///
/// foreground/color 解析：字符串经 parse_color（'red'/'#FF0000' 等）；None =
/// 默认（stroke 黑/shadow 灰）。解析失败（未知键/非法值）返回 None（宽松——
/// 与 mpl patheffects 未知效果告警忽略语义对齐；不崩渲染）。
fn parse_path_effects(pe_obj: &Bound<'_, PyAny>) -> Option<crate::utils::patheffects::PathEffects> {
    use crate::utils::patheffects::{EffectKind, PathEffects, ShadowEffect, StrokeEffect};

    // 空序列/None → 无效果
    if pe_obj.is_none() {
        return None;
    }
    let seq: Vec<Bound<'_, PyAny>> = match pe_obj.extract() {
        Ok(v) => v,
        Err(_) => return None, // 非序列：宽松忽略
    };
    if seq.is_empty() {
        return None;
    }

    let parse_color_opt = |s: &Bound<'_, PyAny>| -> Option<(u8, u8, u8)> {
        let cs: String = s.extract().ok()?;
        parse_color(&cs, 0).ok().map(|RgbColor(r, g, b)| (r, g, b))
    };
    // 字典取 f64 / 颜色（Bound<PyAny>::get_item 返回 PyResult<Bound>——
    // 键不存在Err、值None为正常Bound；extract失败/None回退默认）
    let dict_get_f64 = |d: &Bound<'_, PyAny>, key: &str, default: f64| -> f64 {
        match d.get_item(key) {
            Ok(v) => v.extract::<f64>().ok().unwrap_or(default),
            Err(_) => default,
        }
    };
    let dict_get_color = |d: &Bound<'_, PyAny>, key: &str| -> Option<(u8, u8, u8)> {
        d.get_item(key).ok().and_then(|v| parse_color_opt(&v))
    };

    let mut effects = PathEffects::default();
    for item in &seq {
        // 字符串简写形态
        if let Ok(s) = item.extract::<String>() {
            let (kind_name, arg) = match s.split_once(':') {
                Some((k, a)) => (k.trim(), Some(a.trim())),
                None => (s.trim(), None),
            };
            match kind_name {
                "stroke" => {
                    let lw = arg.and_then(|a| a.parse::<f64>().ok()).unwrap_or(2.0);
                    effects.under.push(EffectKind::Stroke(StrokeEffect {
                        color: None,
                        linewidth: lw,
                        n_rings: 1,
                        under: true,
                    }));
                }
                "shadow" => {
                    let (dx, dy) = match arg.and_then(|a| a.split_once(',')) {
                        Some((x, y)) => (
                            x.trim().parse::<f64>().ok().unwrap_or(3.0),
                            y.trim().parse::<f64>().ok().unwrap_or(-3.0),
                        ),
                        None => (3.0, -3.0),
                    };
                    effects.under.push(EffectKind::Shadow(ShadowEffect {
                        dx,
                        dy,
                        color: Some((128, 128, 128)),
                        alpha: 0.4,
                    }));
                }
                _ => {} // 未知简写：宽松忽略（mpl 告警语义子集）
            }
            continue;
        }
        // 字典形态：{'withStroke': {...}} / {'withShadow': {...}}
        if let Ok(d) = item.cast::<PyDict>() {
            if let Some(stroke_obj) = d.get_item("withStroke").ok().flatten() {
                let lw = dict_get_f64(&stroke_obj, "linewidth", 2.0);
                let color = dict_get_color(&stroke_obj, "foreground");
                effects.under.push(EffectKind::Stroke(StrokeEffect {
                    color,
                    linewidth: lw,
                    n_rings: 1,
                    under: true,
                }));
            }
            if let Some(shadow_obj) = d.get_item("withShadow").ok().flatten() {
                let dx = dict_get_f64(&shadow_obj, "dx", 3.0);
                let dy = dict_get_f64(&shadow_obj, "dy", -3.0);
                let alpha = dict_get_f64(&shadow_obj, "alpha", 0.4);
                let color = dict_get_color(&shadow_obj, "color").or(Some((128, 128, 128)));
                effects.under.push(EffectKind::Shadow(ShadowEffect {
                    dx,
                    dy,
                    color,
                    alpha,
                }));
            }
        }
        // 非字典非字符串：宽松忽略
    }

    if effects.is_empty() {
        None
    } else {
        Some(effects)
    }
}

/// autopct 格式串启发式（复刻历史渲染逻辑——'%1.1f%%'/contains('%%') →
/// {:.1}%；'%d%%' → 整数；其余 → {:.1}%）。第五批：移至创建期预计算
/// （渲染消费 autopct_labels，输出与历史逐字节一致）。
fn format_autopct_text(fmt: &str, pct: f64) -> String {
    if fmt == "%1.1f%%" || fmt.contains("%%") {
        format!("{:.1}%", pct)
    } else if fmt == "%d%%" {
        format!("{}%", pct as i32)
    } else {
        format!("{:.1}%", pct)
    }
}

/// mpl pie wedges 句柄（第五批，2026-12-06）：引用父 Axes 中的 Pie 元素 +
/// wedge 内位置——mpl 返回 (wedges, texts, autotexts)，wedges 为 Polygon
/// 艺术家；rsplotlib 子集：Polygon 无独立艺术家模型——WedgeHandle 提供
/// 常用 get/set（颜色/explode/visible）。与 BarHandle 同款 parent+index
/// +wedge_idx 模式。
///
/// 子集限制：set_edgecolor/set_linewidth/set_center 等未接线（wedge 渲染
/// 仅填充、无描边通道——mpl wedge 默认 edge≈fill 视觉等价）；get_center
/// 未接线。
#[pyclass]
pub struct WedgeHandle {
    pub parent: Option<Py<PyAny>>,
    /// elements 索引（所属 Pie 元素）。
    pub index: usize,
    /// wedge 内位置（0-based）。
    pub wedge_idx: usize,
}

impl WedgeHandle {
    fn with_pie<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_pie<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }
}

#[pymethods]
impl WedgeHandle {
    /// mpl Polygon.get_facecolor——有效色 hex（空串回退 default_color
    /// (wedge_idx)——渲染臂宽松 parse_color 语义一致）。
    fn get_facecolor(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_pie(py, |elem| {
            if let PlotElement::Pie { colors, .. } = elem {
                out = Some(bar_eff_hex(self.wedge_idx, colors.get(self.wedge_idx), 0));
            }
        });
        out
    }

    /// mpl Polygon.get_color——get_facecolor 别名（wedge 仅填充，无独立
    /// 描边通道）。
    fn get_color(&self, py: Python<'_>) -> Option<String> {
        self.get_facecolor(py)
    }

    /// mpl Polygon.set_facecolor（逐 wedge 可写——colors 恒满长度 vec，
    /// 写入必落）。
    fn set_facecolor(&self, py: Python<'_>, color: &str) {
        self.with_pie(py, |elem| {
            if let PlotElement::Pie { colors, .. } = elem
                && let Some(slot) = colors.get_mut(self.wedge_idx)
            {
                *slot = color.to_string();
            }
        });
    }

    /// mpl 语义 set_color = set_facecolor（wedge 仅填充——无需
    /// belt-and-suspenders）。
    fn set_color(&self, py: Python<'_>, color: &str) {
        self.set_facecolor(py, color);
    }

    /// mpl Artist.get_visible（false = 渲染跳过多边形——label/autopct 为
    /// 独立艺术家仍绘制）。
    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_pie(py, |elem| {
            if let PlotElement::Pie { wedge_visible, .. } = elem {
                out = wedge_visible.get(self.wedge_idx).copied();
            }
        });
        out
    }

    fn set_visible(&self, py: Python<'_>, visible: bool) {
        self.with_pie(py, |elem| {
            if let PlotElement::Pie { wedge_visible, .. } = elem
                && let Some(slot) = wedge_visible.get_mut(self.wedge_idx)
            {
                *slot = visible;
            }
        });
    }

    /// wedge explode 比例（半径的分数——rsplotlib 扩展便捷件：mpl 在
    /// pie(explode=) 创建期给定，Polygon 无独立 setter；此处支持事后
    /// 调整（记录为非 mpl API）。
    fn get_explode(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_pie(py, |elem| {
            if let PlotElement::Pie { explode, .. } = elem {
                out = explode.get(self.wedge_idx).copied();
            }
        });
        out
    }

    fn set_explode(&self, py: Python<'_>, explode: f64) {
        self.with_pie(py, |elem| {
            if let PlotElement::Pie { explode: ex, .. } = elem
                && let Some(slot) = ex.get_mut(self.wedge_idx)
            {
                *slot = explode;
            }
        });
    }
}

/// mpl Annotation 句柄（第八批，2026-12-06）：引用父 Axes 中的 Annotate
/// 元素——mpl ax.annotate 返回 Annotation 艺术家（Text 子类 + _AnnotationBase
/// ——text.py:1910）；rsplotlib 子集：Text 族读写（text/color/fontsize/ha/
/// family）+ 位置（xytext——mpl Text.set_position@1373）+ visible（新字段
/// ——Text P0-3 先例）+ remove（Artist 基类）。与 TextHandle 同款
/// parent+index 模式（索引漂移约束相同——移除中间元素后请重新获取句柄）。
///
/// 未接线（记录）：set_arrowprops（本 mpl 版本 Annotation API 面未见——
/// arrowprops 创建期固定）、va（patch 层已丢弃——无字段）、annotation_clip/
/// draggable（交互基础设施）；set_xy/get_xy 为 rsplotlib 扩展收录（经典 mpl
/// + 野生代码惯例——本版本 API 面未见——记录，WedgeHandle.set_explode 同
/// 处理）。
#[pyclass]
pub struct AnnotationHandle {
    pub parent: Option<Py<PyAny>>,
    pub index: usize,
}

impl AnnotationHandle {
    fn with_annot<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_annot<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }
}

#[pymethods]
impl AnnotationHandle {
    /// mpl Text.get_text（None = 句柄失效，如 cla/remove 后）。
    fn get_text(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { text, .. } = elem {
                out = Some(text.clone());
            }
        });
        out
    }

    /// mpl Text.set_text（Bound + str 回退——TextHandle 同款；绑定 `text: t`
    /// 改名避免参数遮蔽——第四批教训）。
    fn set_text(&self, py: Python<'_>, text: &Bound<'_, PyAny>) {
        let s = text
            .extract::<String>()
            .unwrap_or_else(|_| text.str().map(|s| s.to_string()).unwrap_or_default());
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { text: t, .. } = elem {
                *t = s;
            }
        });
    }

    /// mpl Text.get_color——有效 hex（宽松解析回退黑色——渲染臂
    /// parse_color(...).unwrap_or(RgbColor(0, 0, 0)) 语义一致；Annotate.
    /// color 存原始串——渲染逐帧解析）。
    fn get_color(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { color, .. } = elem {
                let rgb = parse_color(color, 0).unwrap_or(RgbColor(0, 0, 0));
                out = Some(format!("#{:02x}{:02x}{:02x}", rgb.0, rgb.1, rgb.2));
            }
        });
        out
    }

    /// mpl Text.set_color（原始串存储——渲染逐帧宽松解析——创建路径语义
    /// 一致）。
    fn set_color(&self, py: Python<'_>, color: &str) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { color: c, .. } = elem {
                *c = color.to_string();
            }
        });
    }

    /// mpl Text.get_fontsize。
    fn get_fontsize(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { fontsize, .. } = elem {
                out = Some(*fontsize);
            }
        });
        out
    }

    fn set_fontsize(&self, py: Python<'_>, size: f64) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { fontsize, .. } = elem {
                *fontsize = size;
            }
        });
    }

    /// mpl Text.get_ha（水平对齐——"left"/"center"/"right"）。
    fn get_ha(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { ha, .. } = elem {
                out = Some(ha.clone());
            }
        });
        out
    }

    fn set_ha(&self, py: Python<'_>, ha: &str) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { ha: h, .. } = elem {
                *h = ha.to_string();
            }
        });
    }

    /// mpl Text.get_family（None = 未设置字体族（或句柄失效——TextHandle
    /// 同款歧义，记录）。
    fn get_family(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { family, .. } = elem {
                out = family.clone();
            }
        });
        out
    }

    /// mpl Text.set_family（None = 清除字体族——回退渲染字体栈选择）。
    fn set_family(&self, py: Python<'_>, family: Option<String>) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { family: f, .. } = elem {
                *f = family;
            }
        });
    }

    /// mpl Text.get_position@1033——有效文本位置（xytext；None = 与 xy 同
    /// ——annotate 创建语义）。
    fn get_position(&self, py: Python<'_>) -> Option<(f64, f64)> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { xytext, xy, .. } = elem {
                out = Some(xytext.unwrap_or(*xy));
            }
        });
        out
    }

    /// mpl Text.set_position@1373——文本位置（= xytext 字段）。
    fn set_position(&self, py: Python<'_>, xy: (f64, f64)) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { xytext, .. } = elem {
                *xytext = Some(xy);
            }
        });
    }

    /// rsplotlib 扩展（经典 mpl Annotation.set_xy——本 mpl 版本 API 面未见
    /// ——记录，WedgeHandle.set_explode 同处理）：被标注点（= xy 字段——
    /// 箭头尖端）。
    fn get_xy(&self, py: Python<'_>) -> Option<(f64, f64)> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { xy, .. } = elem {
                out = Some(*xy);
            }
        });
        out
    }

    fn set_xy(&self, py: Python<'_>, xy: (f64, f64)) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { xy: xy_f, .. } = elem {
                *xy_f = xy;
            }
        });
    }

    /// mpl Artist.get_visible（false = 渲染跳过文本+箭头——bounds/legend
    /// 不受影响——Text P0-3 同款子集）。
    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_annot(py, |elem| {
            if let PlotElement::Annotate { visible, .. } = elem {
                out = Some(*visible);
            }
        });
        out
    }

    fn set_visible(&self, py: Python<'_>, visible: bool) {
        self.with_annot(py, |elem| {
            if let PlotElement::Annotate { visible: v, .. } = elem {
                *v = visible;
            }
        });
    }

    /// mpl Artist.remove——移除标注（elements.remove(index)——后续句柄索引
    /// 漂移——TextHandle 同约束记录；本句柄 remove 后失效（parent.take——
    /// 防陈旧索引误改他元素）。
    fn remove(&mut self, py: Python<'_>) {
        let parent = self.parent.take();
        if let Some(parent) = parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if self.index < ax.elements.len() {
                ax.elements.remove(self.index);
                // zorder 并行向量同步删除（保持与 elements 索引对齐）
                if self.index < ax.z_orders.len() {
                    ax.z_orders.remove(self.index);
                }
            }
        }
    }
}

/// mpl Colorbar 句柄（第七批，2026-12-06）：引用父 Axes 的颜色条配置
/// （ColorbarSpec——每 Axes 单一 colorbar 故无需索引，比 BarHandle 族
/// 更简）——mpl Figure.colorbar/plt.colorbar 返回 Colorbar 艺术家对象
/// （set_label/set_ticks/remove… 链式）；rsplotlib 子集：label/ticks
/// 读写 + remove——colorbar 为父轴窃取空间绘制（非独立轴——cb.ax 不适用，
/// 记录）。
///
/// 未接线（记录）：set_alpha/set_ticklabels（format 串覆盖常见需求）/
/// minorticks_on·off/locator·formatter property/几何 setter（本 mpl 版本
/// Colorbar 无 set_size·set_anchor·set_padding 方法——几何参数在创建期
/// enable_colorbar_ex kwargs）/label 的 loc 参数；cax 仍忽略（colorbar 无
/// 独立轴模型）；Figure.colorbar 入口未接线（pyplot.colorbar 覆盖常用）。
/// cla 后 colorbar 配置保持（现状行为——句柄仍可用，与 mpl 独立轴保持
/// 语义一致）。
#[pyclass]
pub struct ColorbarHandle {
    pub parent: Option<Py<PyAny>>,
}

impl ColorbarHandle {
    fn with_cb<F: FnOnce(&mut ColorbarSpec)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(spec) = ax.colorbar.as_mut() {
                f(spec);
            }
        }
    }

    fn read_cb<F: FnOnce(&ColorbarSpec)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(spec) = ax.colorbar.as_ref() {
                f(spec);
            }
        }
    }
}

#[pymethods]
impl ColorbarHandle {
    /// mpl Colorbar.set_label（colorbar.py:981——label/loc/**kwargs 中
    /// fontsize/color/labelpad/rotation 接线；loc 未接线记录）。
    /// rotation：None=方向默认（竖直 270° 自下而上/水平 0°）；Some=任意角
    /// （glyph_cache 逐像素旋转——FontTransform 90° 倍数限制绕过）。
    /// labelpad：标签与刻度外侧的额外间距（font_scale 像素）。
    #[pyo3(signature = (label, loc=None, fontsize=None, color=None, labelpad=None, rotation=None, fontweight=None))]
    fn set_label(
        &self,
        py: Python<'_>,
        label: &str,
        loc: Option<&str>,
        fontsize: Option<f64>,
        color: Option<String>,
        labelpad: Option<f64>,
        rotation: Option<f64>,
        fontweight: Option<String>,
    ) -> PyResult<()> {
        if loc.is_some() {
            // loc（'top'/'bottom'/'right'/'left'/None 自动）未接线——显式告警
            // 不静默（P0-10 先例）；标签仍按方向默认位置绘制
            let warnings = py.import("warnings")?;
            warnings.call_method1(
                "warn",
                ("Colorbar.set_label: loc 参数暂未支持（标签按色带方向默认位置绘制），已忽略",),
            )?;
        }
        // color 解析（Rust 侧——parse_color 未知色 ValueError，mpl 同款严格）
        let label_color = color.map(|c| parse_color(&c, 0).unwrap_or(RgbColor(0, 0, 0)));
        // 2026-12-19：fontweight='bold' 显式加粗链路（校验在闭包外——? 不可用）
        if let Some(w) = &fontweight {
            validate_font_style_kwargs(Some(w), None, None)?;
        }
        self.with_cb(py, |spec| {
            spec.label = label.to_string();
            spec.label_pad = labelpad;
            spec.label_fontsize = fontsize;
            spec.label_color = label_color;
            spec.label_rotation = rotation;
            spec.label_font_weight = fontweight;
        });
        Ok(())
    }

    /// rsplotlib 扩展便捷（mpl Colorbar 无 get_label——空串=未设置返回
    /// None，句柄族 Option 语义一致）。
    fn get_label(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_cb(py, |spec| {
            if !spec.label.is_empty() {
                out = Some(spec.label.clone());
            }
        });
        out
    }

    /// mpl Colorbar.set_ticks（labels/minor kwargs 未接线 → pyo3 签名
    /// TypeError 显式——P0-10 先例；format 串覆盖刻度标签样式需求）。
    fn set_ticks(&self, py: Python<'_>, ticks: Vec<f64>) {
        self.with_cb(py, |spec| {
            spec.ticks = Some(ticks);
        });
    }

    /// mpl Colorbar.get_ticks（子集：仅返回显式设置的 ticks——自动刻度
    /// 渲染期计算不存储 → None = 自动/未设置，记录）。
    fn get_ticks(&self, py: Python<'_>) -> Option<Vec<f64>> {
        let mut out = None;
        self.read_cb(py, |spec| {
            out = spec.ticks.clone();
        });
        out
    }

    /// mpl Colorbar.remove——移除颜色条（Axes.colorbar = None——渲染/布局
    /// 自动跳过（figure.rs cb_layout Some(spec) 守卫）；remove 后句柄读取
    /// None / 写入 no-op）。
    fn remove(&self, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            ax.colorbar = None;
        }
    }

    /// mpl Colorbar.set_ticklabels（934——**Discouraged**（依赖 tick 位置——
    /// mpl 推荐 set_ticks(positions, labels) 替代——但 rsplotlib set_ticks
    /// 拒 labels kwarg（第七批 TypeError 显式）→ set_ticklabels 成 labels
    /// 可用路径）——tick_labels 存储（第十二批字段——渲染消费在 axes_colorbar
    /// 125——tick 位置依赖子集记录）；minor=True → NotImplementedError 显式
    /// （无 minor 刻度基础设施——minorticks 顺延——P0-10 先例）。
    #[pyo3(signature = (ticklabels, minor=false))]
    fn set_ticklabels(&self, py: Python<'_>, ticklabels: Vec<String>, minor: bool) -> PyResult<()> {
        if minor {
            return Err(PyNotImplementedError::new_err(
                "colorbar minor ticklabels not supported (minor tick infra deferred)",
            ));
        }
        self.with_cb(py, |spec| {
            spec.tick_labels = Some(ticklabels);
        });
        Ok(())
    }

    /// 色带刻度标签读取（第七批 get_ticks 对称扩展——None = 未设置）。
    fn get_ticklabels(&self, py: Python<'_>) -> Option<Vec<String>> {
        let mut out = None;
        self.read_cb(py, |spec| {
            out = spec.tick_labels.clone();
        });
        out
    }

    /// mpl Colorbar.set_alpha（1008-1015——标量→存储；**array→None（用
    /// cmap 透明——rsplotlib cmap 无透明通道→None=不透明——mpl 语义记录）**）
    /// ——渲染消费 = bitmap 渐变/extends 填充 mix(alpha)（SVG 色带 alpha =
    /// plotters SVG 行为——另探针——记录）。
    fn set_alpha(&self, py: Python<'_>, alpha: Bound<'_, PyAny>) {
        let a = alpha.extract::<f64>().ok();
        self.with_cb(py, |spec| {
            spec.alpha = a;
        });
    }

    /// 色带 alpha 读取（mpl .alpha 属性——rsplotlib 句柄方法惯例——None =
    /// 未设置/不透明）。
    fn get_alpha(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_cb(py, |spec| {
            out = spec.alpha;
        });
        out
    }
}

/// mpl boxplot 返回 dict artist 句柄（第六批）：BoxPlot 元素 + 箱位置 +
/// role 分派（"boxes"/"medians"）——mpl 返回 bxp dict（boxes=Rectangle/
/// medians=Line2D 艺术家）。rsplotlib 子集：箱填充+描边单色通道（set_color
/// → box_colors——fill·border 同消费——记录）+ 描边线宽 + visible；medians
/// 仅颜色（线宽/visible 未接线 → set 显式 NotImplementedError）。whiskers/
/// caps/fliers/means = 空列表（无对应存储——记录）。
#[pyclass]
pub struct BoxPlotHandle {
    pub parent: Option<Py<PyAny>>,
    pub index: usize,
    /// 箱位置（0-based）。
    pub box_idx: usize,
    /// 角色："boxes" / "medians"。
    pub role: String,
}

impl BoxPlotHandle {
    fn with_box<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_box<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }

    /// 有效色 hex（role 分派 box_colors/median_colors——空串回退
    /// default_color(box_idx)——渲染臂循环回退一致）。
    fn box_color_hex(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_box(py, |elem| {
            let role_box = self.role == "boxes";
            if let PlotElement::BoxPlot {
                box_colors,
                median_colors,
                ..
            } = elem
            {
                let raw = if role_box {
                    box_colors.get(self.box_idx)
                } else {
                    median_colors.get(self.box_idx)
                };
                out = Some(bar_eff_hex(self.box_idx, raw, 0));
            }
        });
        out
    }
}

#[pymethods]
impl BoxPlotHandle {
    /// mpl Rectangle.get_facecolor——箱填充色（有效 hex；medians role =
    /// 中线色）。
    fn get_facecolor(&self, py: Python<'_>) -> Option<String> {
        self.box_color_hex(py)
    }

    /// mpl get_color 别名。
    fn get_color(&self, py: Python<'_>) -> Option<String> {
        self.box_color_hex(py)
    }

    /// mpl set_facecolor（role 分派：boxes → box_colors（填充+描边同消费）/
    /// medians → median_colors）。
    fn set_facecolor(&self, py: Python<'_>, color: &str) {
        self.with_box(py, |elem| {
            if let PlotElement::BoxPlot {
                box_colors,
                median_colors,
                ..
            } = elem
            {
                let target = if self.role == "boxes" {
                    box_colors
                } else {
                    median_colors
                };
                if let Some(slot) = target.get_mut(self.box_idx) {
                    *slot = color.to_string();
                }
            }
        });
    }

    /// mpl 语义 set_color = set_facecolor（箱单色通道——填充+描边）。
    fn set_color(&self, py: Python<'_>, color: &str) {
        self.set_facecolor(py, color);
    }

    /// mpl Line2D.get_linewidth（仅 boxes role——medians 未接线 → None）。
    fn get_linewidth(&self, py: Python<'_>) -> Option<f64> {
        if self.role != "boxes" {
            return None;
        }
        let mut out = None;
        self.read_box(py, |elem| {
            if let PlotElement::BoxPlot { box_linewidths, .. } = elem {
                out = box_linewidths.get(self.box_idx).copied();
            }
        });
        out
    }

    /// mpl Line2D.set_linewidth（仅 boxes role——medians → NotImplementedError
    /// 显式（无存储——P0-10 先例一致））。
    fn set_linewidth(&self, py: Python<'_>, lw: f64) -> PyResult<()> {
        if self.role != "boxes" {
            return Err(PyNotImplementedError::new_err(
                "rsplotlib 未接线 median 线宽（无存储字段）",
            ));
        }
        self.with_box(py, |elem| {
            if let PlotElement::BoxPlot { box_linewidths, .. } = elem
                && let Some(slot) = box_linewidths.get_mut(self.box_idx)
            {
                *slot = lw;
            }
        });
        Ok(())
    }

    /// mpl Artist.get_visible（仅 boxes role——medians 未接线 → None）。
    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        if self.role != "boxes" {
            return None;
        }
        let mut out = None;
        self.read_box(py, |elem| {
            if let PlotElement::BoxPlot { box_visible, .. } = elem {
                out = box_visible.get(self.box_idx).copied();
            }
        });
        out
    }

    /// mpl Artist.set_visible（仅 boxes role——false = 箱矩形+描边跳过；
    /// whiskers/caps/median/fliers 独立（mpl showbox 语义）——medians →
    /// NotImplementedError 显式）。
    fn set_visible(&self, py: Python<'_>, visible: bool) -> PyResult<()> {
        if self.role != "boxes" {
            return Err(PyNotImplementedError::new_err(
                "rsplotlib 未接线 median visible（无存储字段）",
            ));
        }
        self.with_box(py, |elem| {
            if let PlotElement::BoxPlot { box_visible, .. } = elem
                && let Some(slot) = box_visible.get_mut(self.box_idx)
            {
                *slot = visible;
            }
        });
        Ok(())
    }
}

/// mpl pie texts/autotexts 句柄（第五批）：Pie 元素 + 子位置 + role 分派
/// （"label"/"autotext"）——mpl 返回 Text 艺术家列表（常接 get_text/set_text/
/// set_fontsize…）；rsplotlib 子集：get_text/set_text（fontsize/color 等未接线
/// ——pie 标签样式为固定值（12×scale/BLACK）——记录）。与 BarHandle 同款
/// parent+index+sub_idx+role 模式。
#[pyclass]
pub struct PieTextHandle {
    pub parent: Option<Py<PyAny>>,
    pub index: usize,
    /// role 内子位置（label 索引 / autopct wedge 索引）。
    pub sub_idx: usize,
    /// 角色："label"（labels）/ "autotext"（autopct_labels）。
    pub role: String,
}

impl PieTextHandle {
    fn with_pie_text<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_pie_text<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }
}

#[pymethods]
impl PieTextHandle {
    /// mpl Text.get_text——返回标签/百分比字符串（None = 句柄失效，如 cla
    /// 后）。
    fn get_text(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_pie_text(py, |elem| {
            if let PlotElement::Pie {
                labels,
                autopct_labels,
                ..
            } = elem
            {
                let vec_opt = if self.role == "label" {
                    labels.as_ref()
                } else {
                    autopct_labels.as_ref()
                };
                out = vec_opt.and_then(|v| v.get(self.sub_idx).cloned());
            }
        });
        out
    }

    /// mpl Text.set_text（逐条可写——labels/autopct_labels 对应 role；
    /// None = 句柄失效 no-op（如 cla 后））。
    fn set_text(&self, py: Python<'_>, text: &str) {
        self.with_pie_text(py, |elem| {
            if let PlotElement::Pie {
                labels,
                autopct_labels,
                ..
            } = elem
            {
                if self.role == "label" {
                    if let Some(l) = labels.as_mut().and_then(|v| v.get_mut(self.sub_idx)) {
                        *l = text.to_string();
                    }
                } else if let Some(a) = autopct_labels
                    .as_mut()
                    .and_then(|v| v.get_mut(self.sub_idx))
                {
                    *a = text.to_string();
                }
            }
        });
    }
}

/// mpl BarContainer 逐柱句柄（第四批，2026-12-06）：引用父 Axes 中的柱元素
/// （Bar/BarH）+ 柱内位置，支持事后修改（`bars[0].set_color('r')` 等）——与
/// Text/Line2D 同款 parent+index 模式 + bar_idx（多句柄对应同一元素，逐柱）。
///
/// 子集限制：mpl 返回 BarContainer（list-like 容器对象，含容器级 set_*）；
/// rsplotlib 返回 Python list（len/index/迭代等价——容器级方法未接线记录）。
/// mpl Rectangle 几何语义从之：get_x/get_y = 左下角（非中心/基线）；
/// set_xy/set_bounds/hatch/zorder 未接线。句柄在父 Axes 元素被移除后失效
/// （set_*/get_* 均 no-op——Text 同款）。
#[pyclass]
pub struct BarHandle {
    pub parent: Option<Py<PyAny>>,
    /// elements 索引（所属 Bar/BarH 元素）。
    pub index: usize,
    /// 柱内位置（0-based）。
    pub bar_idx: usize,
}

/// 有效颜色 hex（'#rrggbb'——未解析/空回退 default_color，与渲染路径
/// 回退语义完全一致）。
fn bar_eff_hex(color_idx: usize, raw: Option<&String>, bar_idx: usize) -> String {
    let col = match raw {
        // 空串 = 未设置（colors 恒满长度 vec 后空串常见——回退
        // default_color(color_idx) 与渲染臂完全一致）。
        Some(s) if !s.is_empty() => parse_color(s, color_idx + bar_idx)
            .unwrap_or_else(|_| default_color(color_idx + bar_idx)),
        _ => default_color(color_idx),
    };
    format!("#{:02x}{:02x}{:02x}", col.0, col.1, col.2)
}

impl BarHandle {
    fn with_bar<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_bar<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }

    /// 有效填充色 hex（colors[bar_idx] 空/未解析 → default_color 回退）。
    fn facecolor_hex(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar {
                colors, color_idx, ..
            }
            | PlotElement::BarH {
                colors, color_idx, ..
            } => {
                out = Some(bar_eff_hex(
                    *color_idx,
                    colors.get(self.bar_idx),
                    self.bar_idx,
                ));
            }
            _ => {}
        });
        out
    }
}

#[pymethods]
impl BarHandle {
    /// mpl Rectangle.get_height（Bar = 高度，BarH = 厚度）。
    fn get_height(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar { height, .. } => out = height.get(self.bar_idx).copied(),
            PlotElement::BarH { heights, .. } => out = heights.get(self.bar_idx).copied(),
            _ => {}
        });
        out
    }

    fn set_height(&self, py: Python<'_>, height: f64) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { height: h, .. } => {
                if let Some(slot) = h.get_mut(self.bar_idx) {
                    *slot = height;
                }
            }
            PlotElement::BarH { heights, .. } => {
                if let Some(slot) = heights.get_mut(self.bar_idx) {
                    *slot = height;
                }
            }
            _ => {}
        });
    }

    /// mpl Rectangle.get_width（水平 extent——Bar/BarH 同语义）。
    fn get_width(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar { widths, .. } => out = widths.get(self.bar_idx).copied(),
            PlotElement::BarH { width, .. } => out = width.get(self.bar_idx).copied(),
            _ => {}
        });
        out
    }

    fn set_width(&self, py: Python<'_>, width: f64) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { widths, .. } => {
                if let Some(slot) = widths.get_mut(self.bar_idx) {
                    *slot = width;
                }
            }
            PlotElement::BarH { width: hw, .. } => {
                if let Some(slot) = hw.get_mut(self.bar_idx) {
                    *slot = width;
                }
            }
            _ => {}
        });
    }

    /// mpl Rectangle.get_x = 左下角 x（Bar = 中心 - 宽/2；BarH = left）。
    fn get_x(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar { x, widths, .. } => {
                out = match (x.get(self.bar_idx), widths.get(self.bar_idx)) {
                    (Some(xi), Some(w)) => Some(xi - w / 2.0),
                    _ => None,
                };
            }
            PlotElement::BarH { lefts, .. } => out = lefts.get(self.bar_idx).copied(),
            _ => {}
        });
        out
    }

    fn set_x(&self, py: Python<'_>, x: f64) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { x: xs, widths, .. } => {
                if let (Some(xi), Some(w)) = (xs.get_mut(self.bar_idx), widths.get(self.bar_idx)) {
                    *xi = x + w / 2.0; // mpl 语义：xy = 左下角 → 中心 = 左 + w/2
                }
            }
            PlotElement::BarH { lefts, .. } => {
                if let Some(l) = lefts.get_mut(self.bar_idx) {
                    *l = x;
                }
            }
            _ => {}
        });
    }

    /// mpl Rectangle.get_y = 左下角 y（Bar = 基线 bottom；BarH = 中心 - 厚/2）。
    fn get_y(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar { bottoms, .. } => out = bottoms.get(self.bar_idx).copied(),
            PlotElement::BarH { y, heights, .. } => {
                out = match (y.get(self.bar_idx), heights.get(self.bar_idx)) {
                    (Some(yi), Some(h)) => Some(yi - h / 2.0),
                    _ => None,
                };
            }
            _ => {}
        });
        out
    }

    fn set_y(&self, py: Python<'_>, y: f64) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar {
                bottoms,
                bottom_explicit,
                ..
            } => {
                // 物化显式：默认隐含 0 → bottom_explicit 置位（sticky 语义
                // 解除——与显式 bottom 参数一致）
                if !*bottom_explicit {
                    *bottom_explicit = true;
                }
                if let Some(b) = bottoms.get_mut(self.bar_idx) {
                    *b = y;
                }
            }
            PlotElement::BarH { y: ys, heights, .. } => {
                if let (Some(yi), Some(h)) = (ys.get_mut(self.bar_idx), heights.get(self.bar_idx)) {
                    *yi = y + h / 2.0;
                }
            }
            _ => {}
        });
    }

    /// mpl Rectangle.get_color —— get_facecolor 别名（超集兼容）。
    fn get_color(&self, py: Python<'_>) -> Option<String> {
        self.facecolor_hex(py)
    }

    /// mpl Rectangle.get_facecolor（有效色 hex——回退语义与渲染一致）。
    fn get_facecolor(&self, py: Python<'_>) -> Option<String> {
        self.facecolor_hex(py)
    }

    /// mpl Rectangle.set_facecolor（存原始色串——渲染路径解析；未解析回退
    /// default_color，与创建路径语义一致）。
    fn set_facecolor(&self, py: Python<'_>, color: &str) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { colors, .. } | PlotElement::BarH { colors, .. } => {
                if let Some(slot) = colors.get_mut(self.bar_idx) {
                    *slot = color.to_string();
                }
            }
            _ => {}
        });
    }

    /// mpl 语义 set_color = 同设填充与描边（belt-and-suspenders——两种
    /// 解读均覆盖；tick_params color 先例一致）。
    fn set_color(&self, py: Python<'_>, color: &str) {
        self.set_facecolor(py, color);
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { edgecolors, .. } | PlotElement::BarH { edgecolors, .. } => {
                if let Some(slot) = edgecolors.get_mut(self.bar_idx) {
                    *slot = color.to_string();
                }
            }
            _ => {}
        });
    }

    /// mpl Rectangle.set_edgecolor（空串 = 不描边——恢复默认外观）。
    fn set_edgecolor(&self, py: Python<'_>, color: &str) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { edgecolors, .. } | PlotElement::BarH { edgecolors, .. } => {
                if let Some(slot) = edgecolors.get_mut(self.bar_idx) {
                    *slot = color.to_string();
                }
            }
            _ => {}
        });
    }

    /// mpl Rectangle.get_edgecolor——未设置时回退填充色（mpl 默认
    /// edge≈fill 视觉等价）。
    fn get_edgecolor(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar {
                edgecolors,
                colors,
                color_idx,
                ..
            }
            | PlotElement::BarH {
                edgecolors,
                colors,
                color_idx,
                ..
            } => {
                let ec = edgecolors.get(self.bar_idx).filter(|s| !s.is_empty());
                out = Some(match ec {
                    Some(s) => bar_eff_hex(*color_idx, Some(s), self.bar_idx),
                    None => bar_eff_hex(*color_idx, colors.get(self.bar_idx), self.bar_idx),
                });
            }
            _ => {}
        });
        out
    }

    /// mpl Rectangle.set_linewidth。
    fn set_linewidth(&self, py: Python<'_>, lw: f64) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { linewidths, .. } | PlotElement::BarH { linewidths, .. } => {
                if let Some(slot) = linewidths.get_mut(self.bar_idx) {
                    *slot = lw;
                }
            }
            _ => {}
        });
    }

    fn get_linewidth(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar { linewidths, .. } | PlotElement::BarH { linewidths, .. } => {
                out = linewidths.get(self.bar_idx).copied();
            }
            _ => {}
        });
        out
    }

    /// mpl Artist.set_visible（Bar/BarH 渲染跳过——bounds/legend 不受影响，
    /// Text.set_visible 同款子集）。
    fn set_visible(&self, py: Python<'_>, visible: bool) {
        self.with_bar(py, |elem| match elem {
            PlotElement::Bar { visible: v, .. } | PlotElement::BarH { visible: v, .. } => {
                *v = visible;
            }
            _ => {}
        });
    }

    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_bar(py, |elem| match elem {
            PlotElement::Bar { visible, .. } | PlotElement::BarH { visible, .. } => {
                out = Some(*visible);
            }
            _ => {}
        });
        out
    }
}

/// matplotlib Text 兼容句柄（P0-3，2026-12-05）：引用父 Axes 中的文本元素，
/// 支持事后修改（如 `t.set_fontsize(14)`）——修改直接作用于父 Axes 存储的
/// 绘图元素并在下次渲染生效（与 Line2D 同款的 parent+index 模式）。
///
/// 子集限制：set_visible/set_bbox 已实现（P0-3 补齐）；set_fontweight/set_fontstyle
/// 未实现——字体基础设施限制（全链路仅注册 FontStyle::Normal，plotters 无合成
/// bold/italic，无多字重字体文件设施）。remove() 后句柄失效（后续 set_*/get_*
/// 均为 no-op，防止索引错位误改他元素）；多个文本句柄并存时移除中间元素会使其
/// 后句柄索引错位（与 mpl 的 artist 列表同约束，届时请重新获取句柄）。
#[pyclass]
pub struct Text {
    pub parent: Option<Py<PyAny>>,
    pub index: usize,
}

impl Text {
    fn with_text<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_text<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }
}

#[pymethods]
impl Text {
    fn get_text(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { text, .. } = elem {
                out = Some(text.clone());
            }
        });
        out
    }

    fn set_text(&self, py: Python<'_>, text: &Bound<'_, PyAny>) {
        let s = text
            .extract::<String>()
            .unwrap_or_else(|_| text.str().map(|s| s.to_string()).unwrap_or_default());
        self.with_text(py, |elem| {
            if let PlotElement::Text { text: t, .. } = elem {
                *t = s;
            }
        });
    }

    fn get_fontsize(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { fontsize, .. } = elem {
                out = Some(*fontsize);
            }
        });
        out
    }

    fn set_fontsize(&self, py: Python<'_>, size: f64) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { fontsize, .. } = elem {
                *fontsize = size;
            }
        });
    }

    fn get_color(&self, py: Python<'_>) -> Option<String> {
        // '#rrggbb'（与 Line2D.get_color 一致；元素存的是已解析 RgbColor）
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { color, .. } = elem {
                out = Some(format!("#{:02x}{:02x}{:02x}", color.0, color.1, color.2));
            }
        });
        out
    }

    fn set_color(&self, py: Python<'_>, color: &str) {
        // 与创建路径一致：不可解析的颜色回退黑色（text() 创建语义）
        let rgb = parse_color(color, 0).unwrap_or(RgbColor(0, 0, 0));
        self.with_text(py, |elem| {
            if let PlotElement::Text { color: c, .. } = elem {
                *c = rgb;
            }
        });
    }

    fn get_family(&self, py: Python<'_>) -> Option<String> {
        // None = 未设置字体族（或句柄已失效）
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { font_family, .. } = elem {
                out = font_family.clone();
            }
        });
        out
    }

    fn set_family(&self, py: Python<'_>, family: &str) {
        // 与创建路径一致：解析字体文件并注册到 plotters；不可解析 → 存原名（渲染回退）
        let stored = resolve_and_register_family(py, Some(family.to_string()))
            .unwrap_or_else(|| family.to_string());
        self.with_text(py, |elem| {
            if let PlotElement::Text { font_family, .. } = elem {
                *font_family = Some(stored);
            }
        });
    }

    fn get_ha(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { ha, .. } = elem {
                out = Some(ha.clone());
            }
        });
        out
    }

    fn set_ha(&self, py: Python<'_>, ha: &str) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { ha: h, .. } = elem {
                *h = ha.to_string();
            }
        });
    }

    fn get_va(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { va, .. } = elem {
                out = Some(va.clone());
            }
        });
        out
    }

    fn set_va(&self, py: Python<'_>, va: &str) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { va: v, .. } = elem {
                *v = va.to_string();
            }
        });
    }

    /// mpl 别名：set_horizontalalignment
    fn set_horizontalalignment(&self, py: Python<'_>, ha: &str) {
        self.set_ha(py, ha);
    }

    /// mpl 别名：set_verticalalignment
    fn set_verticalalignment(&self, py: Python<'_>, va: &str) {
        self.set_va(py, va);
    }

    fn get_position(&self, py: Python<'_>) -> Option<(f64, f64)> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { x, y, .. } = elem {
                out = Some((*x, *y));
            }
        });
        out
    }

    fn set_position(&self, py: Python<'_>, pos: (f64, f64)) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { x: nx, y: ny, .. } = elem {
                *nx = pos.0;
                *ny = pos.1;
            }
        });
    }

    fn get_rotation(&self, py: Python<'_>) -> Option<f64> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { rotation, .. } = elem {
                out = Some(*rotation);
            }
        });
        out
    }

    fn set_rotation(&self, py: Python<'_>, rotation: f64) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { rotation: r, .. } = elem {
                *r = rotation;
            }
        });
    }

    /// mpl Artist.set_transform（P1.3，2026-12-31——通用变换接线语义子集）：
    /// 设置文本的坐标变换。接受 2×3 仿射矩阵 `[[a, b, d], [c, e, f]]`
    /// （list/tuple 嵌套序列——x' = a·x + b·y + d, y' = c·x + e·y + f）。
    /// None 参数 = 清除变换（恢复恒等）。渲染臂在 tx/ty 尺度映射前应用
    /// transform_point（数据坐标 → 变换后坐标）。
    ///
    /// 非法矩阵（非 2×3 / 非数值）→ ValueError（显式——不静默丢弃）。
    #[pyo3(signature = (matrix))]
    fn set_transform(&self, py: Python<'_>, matrix: &Bound<'_, PyAny>) -> PyResult<()> {
        // None → 清除变换
        if matrix.is_none() {
            self.with_text(py, |elem| {
                if let PlotElement::Text { transform, .. } = elem {
                    *transform = None;
                }
            });
            return Ok(());
        }
        // 解析 2×3 矩阵：[[a,b,d],[c,e,f]]（嵌套序列）
        let rows: Vec<Bound<'_, PyAny>> = matrix.extract().map_err(|_| {
            PyValueError::new_err("set_transform() expects [[a,b,d],[c,e,f]] 2×3 matrix")
        })?;
        if rows.len() != 2 {
            return Err(PyValueError::new_err(format!(
                "set_transform() matrix must have 2 rows, got {}",
                rows.len()
            )));
        }
        let mut mat = [[0.0f64; 3]; 2];
        for (r, row) in rows.iter().enumerate() {
            let cols: Vec<f64> = row.extract().map_err(|_| {
                PyValueError::new_err("set_transform() matrix rows must be 3 numbers")
            })?;
            if cols.len() != 3 {
                return Err(PyValueError::new_err(format!(
                    "set_transform() matrix row {} must have 3 elements, got {}",
                    r,
                    cols.len()
                )));
            }
            mat[r] = [cols[0], cols[1], cols[2]];
        }
        let tn = crate::transforms::TransformNode::Affine { matrix: mat };
        self.with_text(py, |elem| {
            if let PlotElement::Text { transform, .. } = elem {
                *transform = Some(tn.clone());
            }
        });
        Ok(())
    }

    /// mpl Artist.get_transform（P1.3）：返回当前变换的 2×3 仿射矩阵
    /// `[[a,b,d],[c,e,f]]`；None（恒等/未设置/句柄失效）→ py None。
    fn get_transform(&self, py: Python<'_>) -> Option<((f64, f64, f64), (f64, f64, f64))> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { transform, .. } = elem
                && let Some(tn) = transform
                && let Some(mat) = tn.to_affine()
            {
                out = Some((
                    (mat[0][0], mat[0][1], mat[0][2]),
                    (mat[1][0], mat[1][1], mat[1][2]),
                ));
            }
        });
        out
    }

    /// mpl Text.set_fontweight（2026-12-19——fontweight='bold' 显式加粗链路）：
    /// 校验后存储（'normal'/'bold'/数值 [0,1000]——validate_font_style_kwargs
    /// 同款语义）；渲染消费 is_bold_weight 判定。
    #[pyo3(signature = (w))]
    fn set_fontweight(&self, py: Python<'_>, w: &str) -> PyResult<()> {
        validate_font_style_kwargs(Some(w), None, None)?;
        self.with_text(py, |elem| {
            if let PlotElement::Text { font_weight, .. } = elem {
                *font_weight = Some(w.to_string());
            }
        });
        Ok(())
    }

    fn get_fontweight(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { font_weight, .. } = elem {
                out = font_weight.clone();
            }
        });
        out
    }

    /// mpl Artist.set_visible（Text 继承——P0-3 子集补齐）：false = 渲染时
    /// 不绘制。仅影响渲染；数据范围/图例行为不变（子集语义）。
    fn set_visible(&self, py: Python<'_>, b: bool) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { visible, .. } = elem {
                *visible = b;
            }
        });
    }

    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { visible, .. } = elem {
                out = Some(*visible);
            }
        });
        out
    }

    /// mpl Artist.set_clip_on（2026-12-31——裁剪开关接线）：true（默认）=
    /// 数据裁剪到轴范围（plotters build_cartesian_2d 天然行为）；false =
    /// 允许越界绘制（文本/标记可超出轴外——绕过轴裁剪）。
    ///
    /// 注：plotters 对越界坐标天然裁剪到 chart 范围——clip_on=false 的
    /// 「越界绘制」在位图后端实际仍受 chart 范围约束（完整越界绘制需
    /// 绕过 chart 范围——架构级工程，后续扩展；当前子集：句柄状态存储 +
    /// 渲染臂门控预留）。
    fn set_clip_on(&self, py: Python<'_>, b: bool) {
        self.with_text(py, |elem| {
            if let PlotElement::Text { clip_on, .. } = elem {
                *clip_on = b;
            }
        });
    }

    fn get_clip_on(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { clip_on, .. } = elem {
                out = Some(*clip_on);
            }
        });
        out
    }

    /// mpl Artist.set_clip_path（2026-12-31——自定义路径裁剪接线）：设置文本
    /// 的自定义裁剪路径。接受顶点序列 `[(x, y), ...]`（数据坐标闭合多边形——
    /// point-in-polygon ray casting 门控：文本位置在路径外 → 不绘制）；
    /// None → 清除裁剪路径（恢复轴范围/clip_on）。
    ///
    /// 非法输入（非序列 / 顶点不足 3 / 非数值坐标）→ ValueError（显式——不
    /// 静默丢弃）。渲染臂在 tx/ty 尺度映射前应用（数据坐标空间裁剪）。
    #[pyo3(signature = (path=None))]
    fn set_clip_path(&self, py: Python<'_>, path: Option<Bound<'_, PyAny>>) -> PyResult<()> {
        // None → 清除裁剪路径
        let Some(path_obj) = path else {
            self.with_text(py, |elem| {
                if let PlotElement::Text { clip_path, .. } = elem {
                    *clip_path = None;
                }
            });
            return Ok(());
        };
        // 解析顶点序列 [(x, y), ...]
        let pts: Vec<(f64, f64)> = path_obj.extract().map_err(|_| {
            PyValueError::new_err("set_clip_path() expects [(x, y), ...] vertex sequence")
        })?;
        if pts.len() < 3 {
            return Err(PyValueError::new_err(format!(
                "set_clip_path() needs at least 3 vertices, got {}",
                pts.len()
            )));
        }
        self.with_text(py, |elem| {
            if let PlotElement::Text { clip_path, .. } = elem {
                *clip_path = Some(pts.clone());
            }
        });
        Ok(())
    }

    fn get_clip_path(&self, py: Python<'_>) -> Option<Vec<(f64, f64)>> {
        let mut out = None;
        self.read_text(py, |elem| {
            if let PlotElement::Text { clip_path, .. } = elem {
                out = clip_path.clone();
            }
        });
        out
    }

    /// mpl Text.set_bbox(rectprops)：设置/替换文本背景框（dict 型：
    /// facecolor/edgecolor/pad/alpha）。None → 移除背景框（比 mpl 更宽松：
    /// 允许显式清除）。
    #[pyo3(signature = (rectprops=None))]
    fn set_bbox(&self, py: Python<'_>, rectprops: Option<Bound<'_, PyAny>>) {
        let bbox_val = rectprops.map(|o| parse_bbox_props(&o));
        self.with_text(py, |elem| {
            if let PlotElement::Text { bbox, .. } = elem {
                *bbox = bbox_val;
            }
        });
    }

    /// 从父 Axes 移除文本元素并使本句柄失效（后续 set_*/get_* 均为 no-op——
    /// 防止索引错位后误改其他元素）。多个文本元素并存时移除中间元素会使其
    /// 后句柄索引错位（与 mpl 的 artist 列表同约束，届时请重新获取句柄）。
    fn remove(&mut self, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if self.index < ax.elements.len() {
                ax.elements.remove(self.index);
                // zorder 并行向量同步删除
                if self.index < ax.z_orders.len() {
                    ax.z_orders.remove(self.index);
                }
            }
        }
        self.parent = None;
    }
}

/// 二级坐标轴（secondary_xaxis / secondary_yaxis）的配置。
///
/// 不新建坐标系，只在主坐标轴对侧（x 顶部 / y 右侧）按 `forward` 变换后的刻度值
/// 画刻度线和刻度值。`forward` 把主轴数据坐标映射到二级刻度值，`inverse`（可选）
/// 把二级刻度值反解回主轴数据坐标以精确定位刻度（缺省时假设线性、按比例插值）。
pub struct SecondaryAxisSpec {
    pub forward: Py<PyAny>,
    pub inverse: Option<Py<PyAny>>,
    pub location: String,
    pub label: String,
}

/// 颜色条 (colorbar) 的完整配置，对应 matplotlib `Figure.colorbar` 的常用参数。
///
/// 颜色条渲染时从父子图数据区「窃取」一条空间：竖直（location right/left）占宽度，
/// 水平（location top/bottom）占高度。`shrink` 缩放色带长度，`aspect` 决定长短比，
/// `pad` 是色带与数据区的间隙（占父区比例），`extend` 控制越界三角端。
#[derive(Clone)]
pub struct ColorbarSpec {
    pub cmap: String,
    pub vmin: f64,
    pub vmax: f64,
    /// "vertical" | "horizontal"
    pub orientation: String,
    /// "right" | "left" | "top" | "bottom"
    pub location: String,
    pub shrink: f64,
    pub aspect: f64,
    pub pad: f64,
    pub fraction: f64,
    pub label: String,
    /// mpl Colorbar.set_label 扩参（2026-12-18——vswr_analyze.py 端到端断点）：
    /// labelpad（标签与刻度外侧的额外间距，像素×font_scale）/ fontsize（None=
    /// 默认 10pt 档）/ color（None=黑）/ rotation（None=方向默认——竖直 Rotate270
    /// 自下而上/水平 0°；Some=任意角，glyph_cache 逐像素旋转——plotters
    /// FontTransform 仅 90° 倍数限制绕过）。loc 未接线（记录）。
    pub label_pad: Option<f64>,
    pub label_fontsize: Option<f64>,
    pub label_color: Option<RgbColor>,
    pub label_rotation: Option<f64>,
    /// fontweight 存储（2026-12-19——fontweight='bold' 显式加粗链路；
    /// None/'normal' = 不加粗，渲染消费 is_bold_weight 判定）
    pub label_font_weight: Option<String>,
    /// "neither" | "both" | "min" | "max"
    pub extend: String,
    pub ticks: Option<Vec<f64>>,
    pub format: Option<String>,
    /// 第十一批 #6 之后第十二批：预计算刻度标签（format callable/Formatter
    /// ——enable 期 colorbar_tick_values 序列逐值调用预计算——渲染零 py
    /// 依赖（colorbar_ticks_labels + figure.rs 布局点优先消费）；None =
    /// 格式串/默认路径）。
    pub tick_labels: Option<Vec<String>>,
    /// "linear" | "log"：对数时刻度取 10 的幂、按对数位置排布。
    pub norm: String,
    /// 第二十五批：色带透明度（mpl Colorbar.alpha/set_alpha 1008——None =
    /// 未设置/不透明；array→None（mpl cmap 透明语义——rsplotlib cmap 无透明
    /// 通道——记录）；渲染消费 = bitmap 渐变/extends 填充 mix）。
    pub alpha: Option<f64>,
}

#[derive(Clone)]
pub struct TableSpec {
    pub cell_text: Vec<Vec<String>>,
    pub col_widths: Vec<f64>,
    pub row_labels: Vec<String>,
    pub col_labels: Vec<String>,
    pub row_colors: Vec<String>,
    pub loc: String,
    pub fontsize: f64,
}

impl ColorbarSpec {
    /// 由 (cmap, vmin, vmax, norm) 构造默认竖直右置颜色条（其余参数取 matplotlib 缺省）。
    pub fn from_mappable(cmap: String, vmin: f64, vmax: f64, norm: String) -> Self {
        ColorbarSpec {
            cmap,
            vmin,
            vmax,
            orientation: "vertical".to_string(),
            location: "right".to_string(),
            shrink: 1.0,
            aspect: 20.0,
            pad: 0.05,
            fraction: 0.15,
            label: String::new(),
            label_pad: None,
            label_fontsize: None,
            label_color: None,
            label_rotation: None,
            label_font_weight: None,
            extend: "neither".to_string(),
            ticks: None,
            format: None,
            tick_labels: None,
            alpha: None,
            norm,
        }
    }

    /// 是否对数刻度颜色条。
    pub fn is_log(&self) -> bool {
        self.norm.eq_ignore_ascii_case("log")
    }

    /// location 为 top/bottom 即水平方向，其余为竖直方向。
    pub fn is_horizontal(&self) -> bool {
        matches!(self.location.as_str(), "top" | "bottom")
            || self.orientation.eq_ignore_ascii_case("horizontal")
    }
}

#[pyclass]
pub struct Axes {
    pub elements: Vec<PlotElement>,
    /// zorder 并行向量（与 elements 同步——第 i 项 = 第 i 个元素的 z 序；
    /// 渲染前按 (zorder, 原序) 稳定排序）。默认值按 mpl 类别映射（见
    /// `default_zorder`）：patch/fill 类 1、line/marker 类 2、text 类 3。
    /// 用户可经 ax.set_zorder / 绘图 API zorder= 参数覆写（mpl Artist
    /// .set_zorder 语义子集）。
    pub z_orders: Vec<i32>,
    pub xlabel: String,
    pub ylabel: String,
    pub xlabel_fontsize: f64,
    pub xlabel_color: RgbColor,
    pub xlabel_family: Option<String>,
    pub xlabel_loc: String,
    /// 轴标签字体样式 kwargs 存储（2026-12-13——校验后存；渲染按 normal 槽，
    /// 无 bold/italic 变体——既有子集记录；与 title_font* 同款语义）
    pub xlabel_fontweight: Option<String>,
    pub xlabel_fontstyle: Option<String>,
    pub xlabel_variant: Option<String>,
    pub ylabel_fontsize: f64,
    pub ylabel_color: RgbColor,
    pub ylabel_family: Option<String>,
    pub ylabel_loc: String,
    pub ylabel_fontweight: Option<String>,
    pub ylabel_fontstyle: Option<String>,
    pub ylabel_variant: Option<String>,
    pub title: String,
    pub title_fontsize: f64,
    pub title_color: RgbColor,
    pub title_family: Option<String>,
    /// mpl 字体样式 kwargs（fontweight/fontstyle/variant——2026-12-13 接线：
    /// 校验后存储；渲染按 normal 字体槽（无 bold/italic 变体——既有子集，
    /// mpl 合成 bold 亦走 normal 槽加粗，行为近似）。fontdict 同键消费。
    pub title_fontweight: Option<String>,
    pub title_fontstyle: Option<String>,
    pub title_variant: Option<String>,
    pub title_loc: String,
    pub title_pad: f64,
    /// 第十批：标题 y 位置（mpl set_title y——axes fraction——默认 1.0 =
    /// 轴顶；None = y_max 现状）。
    pub title_y: Option<f64>,
    pub xlim: Option<(f64, f64)>,
    pub ylim: Option<(f64, f64)>,
    pub grid_visible: bool,
    pub legend_loc: Option<String>,
    pub element_count: usize,
    pub legend_labels: Vec<(String, RgbColor, String, Option<String>, f64, f64)>,
    pub legend_facecolor: Option<String>,
    pub legend_framealpha: Option<f64>,
    pub legend_edgecolor: Option<String>,
    pub legend_fontsize: Option<f64>,
    pub legend_ncol: Option<usize>,
    pub legend_frameon: Option<bool>,
    pub legend_shadow: Option<bool>,
    pub legend_title: Option<String>,
    pub legend_title_fontsize: Option<f64>,
    pub legend_labelcolor: Option<String>,
    pub legend_borderpad: Option<f64>,
    pub legend_labelspacing: Option<f64>,
    pub legend_handlelength: Option<f64>,
    pub legend_handletextpad: Option<f64>,
    pub legend_columnspacing: Option<f64>,
    /// mpl legend bbox_to_anchor（(x, y) axes-fraction——2026-12-13 gap 修复：
    /// 图例框锚定到指定分数坐标（框左下/右下/左上等随 loc 语义——子集：框体
    /// 以锚点为左下放置，loc 被覆盖）；None = 旧 loc 路径零变化。xerr 同款
    #[pyo3(get, set)]
    pub legend_bbox_to_anchor: Option<(f64, f64)>,
    pub xscale: AxisScale,
    pub yscale: AxisScale,
    /// 2026-12-30 P2.9：断裂轴配置（mpl brokenaxes 语义子集——数据跨度
    /// 不均轴的区间压缩/移除）。None/空 = 无断裂（恒等——零开销）。渲染管线
    /// 在 AxisScale::forward 之前组合 BrokenAxis::forward（数据 → 断裂显示
    /// 坐标 → log/linear 变换 → chart 坐标）。
    pub x_broken: Option<crate::figure::broken_axis::BrokenAxis>,
    pub y_broken: Option<crate::figure::broken_axis::BrokenAxis>,
    pub xticks_val: Option<Vec<f64>>,
    pub xtick_labels: Option<Vec<String>>,
    pub yticks_val: Option<Vec<f64>>,
    pub ytick_labels: Option<Vec<String>>,
    pub is_twin_x: bool,
    pub is_twin_y: bool,
    pub twin_axes: Vec<Py<Axes>>,
    pub facecolor: String,
    /// 自动缩放边距（数据范围占比；P0-13，2026-12-05——原为 compute_bounds 硬编码 0.05/0.10）
    pub xmargin: f64,
    pub ymargin: f64,
    pub spine_top: bool,
    pub spine_bottom: bool,
    pub spine_left: bool,
    pub spine_right: bool,
    pub spine_color: String,
    pub spine_linewidth: f64,
    pub grid_color: Option<String>,
    pub grid_linewidth: Option<f64>,
    pub grid_linestyle: Option<String>,
    /// mpl Axes.grid alpha=（2026-12-18）：网格线透明度（None=1.0 不透明——
    /// 渲染期 draw_grid_lines mix 消费；主/副网格共用——per-which 子集记录）
    pub grid_alpha: Option<f64>,
    pub grid_axis: String,
    pub minor_grid_visible: bool,
    pub minor_grid_x_visible: bool,
    pub minor_grid_y_visible: bool,
    pub minor_grid_color: Option<String>,
    pub minor_grid_linewidth: Option<f64>,
    pub minor_grid_linestyle: Option<String>,
    pub tick_bottom: bool,
    pub tick_top: bool,
    pub tick_left: bool,
    pub tick_right: bool,
    /// tick_params(labelbottom/labeltop/labelleft/labelright=...) 控制各侧刻度**标签**是否绘制
    /// （与 tick_bottom 等控制刻度**线**独立，对齐 matplotlib 语义）。默认全部显示。
    pub label_bottom: bool,
    pub label_top: bool,
    pub label_left: bool,
    pub label_right: bool,
    pub tick_labelsize: f64,
    /// tick_params(color=...) 设置的刻度线颜色（None = 默认黑）。x/y 分开存储，
    /// 由 axis='x'/'y'/'both' 决定写哪个；渲染时以手动刻度线覆盖 plotters 默认黑刻度。
    pub x_tick_color: Option<String>,
    pub y_tick_color: Option<String>,
    /// tick_params(labelcolor=...) 设置的刻度标签颜色（None = 默认黑）。
    pub x_tick_labelcolor: Option<String>,
    pub y_tick_labelcolor: Option<String>,
    /// xticks(rotation=...) 设置的 x 轴刻度标签旋转角度（None = 默认 0.0）。
    pub x_tick_rotation: Option<f64>,
    /// yticks(rotation=...) 设置的 y 轴刻度标签旋转角度（None = 默认 0.0）。
    pub y_tick_rotation: Option<f64>,
    /// xticks(labelpad=...) 设置的 x 轴刻度标签与轴的距离（None = 默认自动计算）。
    pub x_tick_labelpad: Option<f64>,
    /// yticks(labelpad=...) 设置的 y 轴刻度标签与轴的距离（None = 默认自动计算）。
    pub y_tick_labelpad: Option<f64>,
    pub axis_off: bool,
    pub self_py: Option<Py<PyAny>>,
    /// 第十三批：轴位置（mpl get_position/set_position）——(left, bottom,
    /// width, height) figure 分数——创建期注入（original 分配位置——
    /// get_position 读；渲染不消费——零变化——仅 get_position 兜底）。
    pub position: Option<(f64, f64, f64, f64)>,
    /// 第十三批：active 位置 override（set_position——渲染优先消费——
    /// mpl 'active' 语义；None = 网格/axes_positions 分支照旧）。
    pub position_override: Option<(f64, f64, f64, f64)>,
    pub xaxis_major_locator: Option<Py<PyAny>>,
    pub xaxis_minor_locator: Option<Py<PyAny>>,
    pub yaxis_major_locator: Option<Py<PyAny>>,
    pub yaxis_minor_locator: Option<Py<PyAny>>,
    /// set_major_formatter 传入的 Python formatter 对象（如 ConciseDateFormatter），
    /// 渲染 x/y 刻度标签时调用其 format_ticks 生成标签文本
    pub xaxis_major_formatter: Option<Py<PyAny>>,
    pub yaxis_major_formatter: Option<Py<PyAny>>,
    /// minor formatter（第三批 2026-12-05 Axis 方法补齐——set/get 往返可用；
    /// rsplotlib 不渲染 minor 刻度标签（mpl 默认亦隐藏）→ 无渲染效果，记录）。
    pub xaxis_minor_formatter: Option<Py<PyAny>>,
    pub yaxis_minor_formatter: Option<Py<PyAny>>,
    pub x_axis_inverted: bool,
    pub y_axis_inverted: bool,
    /// 最近一次可映射绘制 (scatter 数值 c / imshow) 的 (cmap, vmin, vmax, norm)，
    /// 供 colorbar 使用。norm 为 "linear" 或 "log"，决定颜色条刻度方式。
    pub mappable: Option<(String, f64, f64, String)>,
    /// 若为 Some，则渲染时在数据区某侧绘制颜色条（含方向/尺寸/端点等完整配置）。
    pub colorbar: Option<ColorbarSpec>,
    /// 纵横比：None = 'auto'（数据区填满子图框）；Some(a) = 固定比例，a 为
    /// 「一个 y 数据单位的显示长度 / 一个 x 数据单位的显示长度」，'equal' 即 Some(1.0)，
    /// 使 X/Y 轴单位长度相同（imshow 默认）。
    pub aspect: Option<f64>,
    /// 二级 x 轴（secondary_xaxis）：在主轴对侧画变换后的刻度，不影响数据坐标系。
    pub secondary_x: Option<SecondaryAxisSpec>,
    /// 二级 y 轴（secondary_yaxis）。
    pub secondary_y: Option<SecondaryAxisSpec>,
    pub table: Option<TableSpec>,
    /// 投影类型："rectilinear"（默认直角坐标）或 "polar"（极坐标）
    pub projection: String,
    /// 极坐标图的固定边界，一旦设置后不再重新计算
    pub polar_bounds: Option<((f64, f64), (f64, f64))>,
}

impl Clone for Axes {
    fn clone(&self) -> Self {
        Axes {
            elements: self.elements.clone(),
            z_orders: self.z_orders.clone(),
            xlabel: self.xlabel.clone(),
            ylabel: self.ylabel.clone(),
            xlabel_fontsize: self.xlabel_fontsize,
            xlabel_color: self.xlabel_color,
            xlabel_family: self.xlabel_family.clone(),
            xlabel_loc: self.xlabel_loc.clone(),
            xlabel_fontweight: self.xlabel_fontweight.clone(),
            xlabel_fontstyle: self.xlabel_fontstyle.clone(),
            xlabel_variant: self.xlabel_variant.clone(),
            ylabel_fontsize: self.ylabel_fontsize,
            ylabel_color: self.ylabel_color,
            ylabel_family: self.ylabel_family.clone(),
            ylabel_loc: self.ylabel_loc.clone(),
            ylabel_fontweight: self.ylabel_fontweight.clone(),
            ylabel_fontstyle: self.ylabel_fontstyle.clone(),
            ylabel_variant: self.ylabel_variant.clone(),
            title: self.title.clone(),
            title_fontsize: self.title_fontsize,
            title_color: self.title_color,
            title_family: self.title_family.clone(),
            title_fontweight: self.title_fontweight.clone(),
            title_fontstyle: self.title_fontstyle.clone(),
            title_variant: self.title_variant.clone(),
            title_loc: self.title_loc.clone(),
            title_pad: self.title_pad,
            title_y: self.title_y,
            xlim: self.xlim,
            ylim: self.ylim,
            grid_visible: self.grid_visible,
            legend_loc: self.legend_loc.clone(),
            element_count: self.element_count,
            legend_labels: self.legend_labels.clone(),
            legend_facecolor: self.legend_facecolor.clone(),
            legend_framealpha: self.legend_framealpha,
            legend_edgecolor: self.legend_edgecolor.clone(),
            legend_fontsize: self.legend_fontsize,
            legend_ncol: self.legend_ncol,
            legend_frameon: self.legend_frameon,
            legend_shadow: self.legend_shadow,
            legend_title: self.legend_title.clone(),
            legend_title_fontsize: self.legend_title_fontsize,
            legend_labelcolor: self.legend_labelcolor.clone(),
            legend_borderpad: self.legend_borderpad,
            legend_labelspacing: self.legend_labelspacing,
            legend_handlelength: self.legend_handlelength,
            legend_handletextpad: self.legend_handletextpad,
            legend_columnspacing: self.legend_columnspacing,
            legend_bbox_to_anchor: self.legend_bbox_to_anchor,
            xscale: self.xscale,
            yscale: self.yscale,
            x_broken: self.x_broken.clone(),
            y_broken: self.y_broken.clone(),
            xticks_val: self.xticks_val.clone(),
            xtick_labels: self.xtick_labels.clone(),
            yticks_val: self.yticks_val.clone(),
            ytick_labels: self.ytick_labels.clone(),
            is_twin_x: self.is_twin_x,
            is_twin_y: self.is_twin_y,
            twin_axes: Vec::new(),
            facecolor: self.facecolor.clone(),
            xmargin: self.xmargin,
            ymargin: self.ymargin,
            spine_top: self.spine_top,
            spine_bottom: self.spine_bottom,
            spine_left: self.spine_left,
            spine_right: self.spine_right,
            spine_color: self.spine_color.clone(),
            spine_linewidth: self.spine_linewidth,
            grid_color: self.grid_color.clone(),
            grid_linewidth: self.grid_linewidth,
            grid_linestyle: self.grid_linestyle.clone(),
            grid_alpha: self.grid_alpha,
            grid_axis: self.grid_axis.clone(),
            minor_grid_visible: self.minor_grid_visible,
            minor_grid_x_visible: self.minor_grid_x_visible,
            minor_grid_y_visible: self.minor_grid_y_visible,
            minor_grid_color: self.minor_grid_color.clone(),
            minor_grid_linewidth: self.minor_grid_linewidth,
            minor_grid_linestyle: self.minor_grid_linestyle.clone(),
            tick_bottom: self.tick_bottom,
            tick_top: self.tick_top,
            tick_left: self.tick_left,
            tick_right: self.tick_right,
            label_bottom: self.label_bottom,
            label_top: self.label_top,
            label_left: self.label_left,
            label_right: self.label_right,
            tick_labelsize: self.tick_labelsize,
            x_tick_color: self.x_tick_color.clone(),
            y_tick_color: self.y_tick_color.clone(),
            x_tick_labelcolor: self.x_tick_labelcolor.clone(),
            y_tick_labelcolor: self.y_tick_labelcolor.clone(),
            x_tick_rotation: self.x_tick_rotation,
            y_tick_rotation: self.y_tick_rotation,
            x_tick_labelpad: self.x_tick_labelpad,
            y_tick_labelpad: self.y_tick_labelpad,
            axis_off: self.axis_off,
            self_py: None,
            position: None,
            position_override: None,
            xaxis_major_locator: None,
            xaxis_minor_locator: None,
            yaxis_major_locator: None,
            yaxis_minor_locator: None,
            xaxis_major_formatter: None,
            yaxis_major_formatter: None,
            xaxis_minor_formatter: None,
            yaxis_minor_formatter: None,
            x_axis_inverted: self.x_axis_inverted,
            y_axis_inverted: self.y_axis_inverted,
            mappable: self.mappable.clone(),
            colorbar: self.colorbar.clone(),
            aspect: self.aspect,
            secondary_x: None,
            secondary_y: None,
            table: self.table.clone(),
            projection: self.projection.clone(),
            polar_bounds: self.polar_bounds,
        }
    }
}

/// 解析 matplotlib 格式字符串
/// 返回 (marker, linestyle, color) 三元组，如果字符串不是 fmt 格式则返回 None。
/// 三个组成部分（marker / linestyle / color）可按任意顺序出现，例如 'r--'、'--r'、'ro'、'-o' 均可。
pub(crate) fn parse_fmt_string(
    fmt: &str,
) -> Option<(Option<String>, Option<String>, Option<String>)> {
    // 已知 marker 字符
    const MARKERS: &[char] = &[
        'o', 's', '^', 'v', 'D', 'd', '*', '+', 'x', '.', ',', '|', '_', 'h', 'H', 'p', 'P', '<',
        '>', '1', '2', '3', '4',
    ];
    // 已知 color 单字符代码
    const COLORS: &[char] = &['b', 'g', 'r', 'c', 'm', 'y', 'k', 'w'];

    let mut found_marker: Option<String> = None;
    let mut found_ls: Option<String> = None;
    let mut found_color: Option<String> = None;

    let chars: Vec<char> = fmt.chars().collect();
    let n = chars.len();
    let mut i: usize = 0;
    while i < n {
        // 先尝试两字符线型（'--' / '-.'），避免被拆成 '-' + '.'
        if i + 1 < n {
            let two: String = chars[i..i + 2].iter().collect();
            if two == "--" || two == "-." {
                if found_ls.is_some() {
                    return None;
                }
                found_ls = Some(two);
                i += 2;
                continue;
            }
        }
        let ch = chars[i];
        // matplotlib 'CN' 颜色循环记号：大写 C 后跟一或多位数字，作为完整颜色出现。
        if ch == 'C' && i + 1 < n && chars[i + 1].is_ascii_digit() {
            if found_color.is_some() {
                return None;
            }
            let mut j = i + 1;
            while j < n && chars[j].is_ascii_digit() {
                j += 1;
            }
            found_color = Some(chars[i..j].iter().collect());
            i = j;
            continue;
        }
        if ch == '-' || ch == ':' {
            if found_ls.is_some() {
                return None;
            }
            found_ls = Some(ch.to_string());
        } else if COLORS.contains(&ch) {
            if found_color.is_some() {
                return None;
            }
            found_color = Some(ch.to_string());
        } else if MARKERS.contains(&ch) {
            if found_marker.is_some() {
                return None;
            }
            found_marker = Some(ch.to_string());
        } else {
            // 出现无法识别的字符，说明不是 fmt 字符串
            return None;
        }
        i += 1;
    }

    // 必须至少解析出一个组成部分才算 fmt 字符串
    if found_marker.is_none() && found_ls.is_none() && found_color.is_none() {
        return None;
    }

    Some((found_marker, found_ls, found_color))
}

impl Default for Axes {
    fn default() -> Self {
        Self::new()
    }
}

#[pymethods]
impl Axes {
    #[new]
    pub fn new() -> Self {
        // P0-7（2026-12-05）：样式 override 种子——style.use() 推入注册表
        //（Rust 静态表）；此处默认 = mpl 对齐当前值（零 override → 行为与
        // 改动前相同）。子集：刻度/标题/标签字号随 rsplotlib 自有缩放机制
        //（font.size 仅影响 text()——记录于 API_GAP_ANALYSIS）；axes 继承路径
        // 从已种子的 first_ax 拷贝（figure.rs），无需另行处理。
        let label_color_ov = crate::utils::style::style_override_str("axes.labelcolor");
        let label_color_rgb = label_color_ov
            .as_deref()
            .and_then(|s| parse_color(s, 0).ok())
            .unwrap_or(RgbColor(0, 0, 0));
        // mpl Text 默认色回退语义：标题色随 text.color
        let text_color_ov = crate::utils::style::style_override_str("text.color");
        let title_color_rgb = text_color_ov
            .as_deref()
            .and_then(|s| parse_color(s, 0).ok())
            .unwrap_or(RgbColor(0, 0, 0));
        // mpl xtick.color/ytick.color 单色（刻度线+标签共用）→ rsplotlib
        // 分字段（marks/labels）各施一份；tick_params 显式设置后覆盖（用户 > 样式）
        let x_tick_color_ov = crate::utils::style::style_override_str("xtick.color");
        let y_tick_color_ov = crate::utils::style::style_override_str("ytick.color");
        Axes {
            elements: Vec::new(),
            z_orders: Vec::new(),
            xlabel: String::new(),
            ylabel: String::new(),
            xlabel_fontsize: 0.0,
            xlabel_color: label_color_rgb, // P0-7：axes.labelcolor 种子
            xlabel_family: None,
            xlabel_loc: "center".to_string(),
            xlabel_fontweight: None,
            xlabel_fontstyle: None,
            xlabel_variant: None,
            ylabel_fontsize: 0.0,
            ylabel_color: label_color_rgb, // P0-7：axes.labelcolor 种子
            ylabel_family: None,
            ylabel_loc: "center".to_string(),
            ylabel_fontweight: None,
            ylabel_fontstyle: None,
            ylabel_variant: None,
            title: String::new(),
            // mpl 默认标题字号 12pt（此前 9.6 为 rsplotlib 特有缩小档）
            title_fontsize: 12.0 * DEFAULT_FONT_SCALE,
            title_color: title_color_rgb, // P0-7：text.color 种子（mpl Text 默认色回退）
            title_family: None,
            title_fontweight: None,
            title_fontstyle: None,
            title_variant: None,
            title_loc: "center".to_string(),
            // 2026-12-19 item 2：title 与图间距减 30%（5.0→3.5——用户显式要求；
            // mpl 默认 title pad 亦远小于此值）
            title_pad: 3.5,
            title_y: None,
            xlim: None,
            ylim: None,
            // P0-7：axes.grid 种子（默认 False）
            grid_visible: crate::utils::style::style_override_bool("axes.grid").unwrap_or(false),
            legend_loc: None,
            element_count: 0,
            legend_labels: Vec::new(),
            legend_facecolor: None,
            legend_framealpha: None,
            legend_edgecolor: None,
            legend_fontsize: None,
            legend_ncol: None,
            legend_frameon: None,
            legend_shadow: None,
            legend_title: None,
            legend_title_fontsize: None,
            legend_labelcolor: None,
            legend_borderpad: None,
            legend_labelspacing: None,
            legend_handlelength: None,
            legend_handletextpad: None,
            legend_columnspacing: None,
            legend_bbox_to_anchor: None,
            xscale: AxisScale::Linear,
            yscale: AxisScale::Linear,
            x_broken: None,
            y_broken: None,
            xticks_val: None,
            xtick_labels: None,
            yticks_val: None,
            ytick_labels: None,
            is_twin_x: false,
            is_twin_y: false,
            twin_axes: Vec::new(),
            // #20 实证修正（2026-12-05）：mpl rcParams axes.facecolor 默认 = "white"
            // （原 "#FEFEFE" 为 rsplotlib 特有偏差，视觉差异不可感知；按用户
            // “与 matplotlib 源码一致”指示对齐）。axes 区域背景填充本身已接线
            // （render 的 fill_bg 分支：主轴填充 / twin 不填充 / axis_off 透明）。
            // P0-7：axes.facecolor 种子（默认保持 mpl rcParams 值——#20 修正）
            facecolor: crate::utils::style::style_override_str("axes.facecolor")
                .unwrap_or_else(|| "white".to_string()),
            // #18（2026-12-05，用户决策：与 matplotlib 源码一致）：双轴默认
            // 均为 mpl rcParams axes.xmargin/ymargin 的 0.05（y 轴原 0.10 为
            // rsplotlib 特有不对称，已对齐）。
            // P0-7：axes.xmargin/ymargin 种子（默认保持 #18 mpl 对齐 0.05）
            xmargin: crate::utils::style::style_override_f64("axes.xmargin").unwrap_or(0.05),
            ymargin: crate::utils::style::style_override_f64("axes.ymargin").unwrap_or(0.05),
            spine_top: true,
            spine_bottom: true,
            spine_left: true,
            spine_right: true,
            // P0-7：axes.edgecolor/axes.linewidth 种子（spine 色/宽）
            spine_color: crate::utils::style::style_override_str("axes.edgecolor")
                .unwrap_or_else(|| "black".to_string()),
            spine_linewidth: crate::utils::style::style_override_f64("axes.linewidth")
                .unwrap_or(0.8),
            // P0-7：grid.color/linewidth/linestyle 种子（None → 渲染端默认
            // 153,153,153 / 0.8 / 实线）
            grid_color: crate::utils::style::style_override_str("grid.color"),
            grid_linewidth: crate::utils::style::style_override_f64("grid.linewidth"),
            grid_linestyle: crate::utils::style::style_override_str("grid.linestyle"),
            grid_alpha: crate::utils::style::style_override_f64("grid.alpha"),
            grid_axis: "both".to_string(),
            minor_grid_visible: false,
            minor_grid_x_visible: false,
            minor_grid_y_visible: false,
            minor_grid_color: None,
            minor_grid_linewidth: None,
            minor_grid_linestyle: None,
            tick_bottom: true,
            tick_top: true,
            tick_left: true,
            tick_right: true,
            label_bottom: true,
            label_top: true,
            label_left: true,
            label_right: true,
            // mpl 默认刻度字号 10pt（此前 12 为 rsplotlib 特有放大档）
            tick_labelsize: 10.0 * DEFAULT_FONT_SCALE,
            // P0-7：xtick.color/ytick.color 种子（mpl 单色 → marks/labels
            // 分字段各施一份）
            x_tick_color: x_tick_color_ov.clone(),
            y_tick_color: y_tick_color_ov.clone(),
            x_tick_labelcolor: x_tick_color_ov,
            y_tick_labelcolor: y_tick_color_ov,
            x_tick_rotation: None,
            y_tick_rotation: None,
            x_tick_labelpad: None,
            y_tick_labelpad: None,
            axis_off: false,
            self_py: None,
            position: None,
            position_override: None,
            xaxis_major_locator: None,
            xaxis_minor_locator: None,
            yaxis_major_locator: None,
            yaxis_minor_locator: None,
            xaxis_major_formatter: None,
            yaxis_major_formatter: None,
            xaxis_minor_formatter: None,
            yaxis_minor_formatter: None,
            x_axis_inverted: false,
            y_axis_inverted: false,
            mappable: None,
            colorbar: None,
            aspect: None,
            secondary_x: None,
            secondary_y: None,
            table: None,
            projection: "rectilinear".to_string(),
            polar_bounds: None,
        }
    }

    /// matplotlib 兼容：返回本坐标轴上所有折线（plot 生成的 Line2D）句柄列表。
    /// 与 matplotlib 语义一致，仅收集 Line 元素（不含 scatter/bar/fill 等）。
    fn get_lines(&self, py: Python<'_>) -> PyResult<Vec<Py<Line2D>>> {
        let mut out = Vec::new();
        for (index, elem) in self.elements.iter().enumerate() {
            if let PlotElement::Line { .. } = elem {
                let line = Line2D {
                    parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                    index,
                };
                out.push(Py::new(py, line)?);
            }
        }
        Ok(out)
    }

    /// mpl Axes.plot：绘制折线/标记图，返回 Line2D 句柄。
    ///
    /// 签名: plot(x, y, fmt=None, label=None, color=None, linestyle="-", marker=None,
    ///     linewidth=None, lw=None, c=None, ls=None, markersize=None,
    ///     markeredgewidth=None, markerfacecolor=None, markeredgecolor=None,
    ///     solid_capstyle=None, alpha=1.0)
    ///
    /// 参数:
    ///     x, y: 等长数据序列
    ///     fmt: 格式串（第 3 位置参数），如 "ro-"=红圆实线、"g^"=绿三角
    ///     label: 图例标签；color/c: 颜色；linestyle/ls: '-'、'--'、'-.'、':'
    ///     marker: 'o'、'^'、's' 等；linewidth/lw 线宽；markersize 标记大小
    ///     alpha: 透明度 [0, 1]
    ///
    /// 示例:
    ///     >>> ax.plot([0, 1, 2], [0, 1, 4], "ro-", label="平方")
    ///     >>> ax.plot([0, 1, 2], [1, 2, 3], linestyle="--", color="blue")
    ///     >>> ax.legend()
    #[pyo3(signature = (x, y, fmt=None, label=None, color=None, linestyle="-", marker=None, linewidth=None, lw=None, c=None, ls=None, markersize=None, markeredgewidth=None, markerfacecolor=None, markeredgecolor=None, solid_capstyle=None, alpha=1.0))]
    #[allow(clippy::too_many_arguments)]
    pub fn plot(
        &mut self,
        py: Python<'_>,
        x: Bound<'_, PyAny>,
        y: Bound<'_, PyAny>,
        fmt: Option<String>,
        label: Option<String>,
        color: Option<String>,
        linestyle: &str,
        marker: Option<String>,
        linewidth: Option<f64>,
        lw: Option<f64>,
        c: Option<String>,
        ls: Option<String>,
        markersize: Option<f64>,
        markeredgewidth: Option<f64>,
        markerfacecolor: Option<String>,
        markeredgecolor: Option<String>,
        solid_capstyle: Option<String>,
        alpha: f64,
    ) -> PyResult<Py<Line2D>> {
        // matplotlib 兼容：fmt 是独立的位置参数（第 3 位），从中提取 marker/linestyle/color。
        // label 始终作为图例标签，绝不会被当作格式字符串解析，因此 label="cos" 之类不再丢失。
        let actual_label = label;
        let mut actual_marker = marker;
        let mut actual_linestyle = linestyle.to_string();
        let mut actual_color = color;
        if let Some(ref f) = fmt
            && let Some((fmt_marker, fmt_ls, fmt_color)) = parse_fmt_string(f)
        {
            let has_marker = fmt_marker.is_some();
            if actual_marker.is_none() {
                actual_marker = fmt_marker;
            }
            if ls.is_none() && linestyle == "-" {
                if let Some(ls_val) = fmt_ls {
                    actual_linestyle = ls_val;
                } else if has_marker {
                    // 格式字符串只有 marker（如 'o'），无线条
                    actual_linestyle = " ".to_string();
                }
            }
            if actual_color.is_none() {
                actual_color = fmt_color;
            }
        }

        let x_vec = py_to_vec_f64_gaps(&x)?;
        let y_vec = py_to_vec_f64_gaps(&y)?;
        let color = c.or(actual_color);
        // P0-7：lines.linewidth override（显式 > override > mpl 默认 1.5）
        let linewidth = lw.or(linewidth).unwrap_or_else(|| {
            crate::utils::style::style_override_f64("lines.linewidth").unwrap_or(1.5)
        });
        let linestyle = ls.as_deref().unwrap_or(&actual_linestyle);
        let idx = self.element_count;
        self.element_count += 1;
        // consume optional params to avoid unused variable warnings while preserving Python API
        let _ = markeredgewidth;
        let color_val = color.clone().unwrap_or_default();
        let linestyle_val = linestyle.to_string();
        // matplotlib 兼容：linestyle='' 或 'None'/'none' 都表示无线条
        let linestyle_eff = if linestyle.is_empty()
            || linestyle.eq_ignore_ascii_case("none")
            || linestyle.eq_ignore_ascii_case("null")
        {
            " ".to_string()
        } else {
            linestyle_val.clone()
        };
        let elem_index = self.elements.len();
        // P0-10：alpha clamp 到 [0,1]（越界不崩、不产生异常合成）
        let alpha_eff = alpha.clamp(0.0, 1.0);
        self.z_orders.push(2); // zorder 默认（Line——mpl 类别映射）
        self.elements.push(PlotElement::Line {
            x: x_vec,
            y: y_vec,
            label: actual_label.clone(),
            color: color_val,
            linestyle: linestyle_eff.clone(),
            marker: actual_marker,
            linewidth,
            alpha: alpha_eff,
            color_idx: idx,
            solid_capstyle: solid_capstyle.unwrap_or_else(|| "butt".to_string()),
            markersize,
            markerfacecolor,
            markeredgecolor,
            markevery: None,
            visible: true,
            clip_on: true,
            clip_path: None, // 自定义裁剪路径默认 None（set_clip_path 后置设置）
        });
        if let Some(lbl) = actual_label {
            let c =
                parse_color(&color.unwrap_or_default(), idx).unwrap_or_else(|_| default_color(idx));
            // 图例色块 alpha 跟随线条（mpl：legend 采样 artist 样式；元组末位即 alpha 槽）
            self.legend_labels
                .push((lbl, c, linestyle_eff, None, linewidth, alpha_eff));
        }
        let line = Line2D {
            parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
            index: elem_index,
        };
        Py::new(py, line)
    }

    /// mpl Axes.scatter：散点图。
    ///
    /// 签名: scatter(x, y, s=None, c=None, marker="o", label=None, alpha=1.0,
    ///     edgecolor=None, linewidths=None)
    ///
    /// 参数:
    ///     x, y: 等长数据序列
    ///     s: 标记面积（mpl 语义 = markersize²，默认 36.0）
    ///     c: 颜色；marker: 标记样式（默认 'o'）；label: 图例标签
    ///     edgecolor/linewidths: 标记描边色与线宽；alpha: 透明度
    ///
    /// 示例:
    ///     >>> ax.scatter(x, y, s=50, c="red", marker="^", label="观测")
    ///     >>> ax.legend()
    #[pyo3(signature = (x, y, s=None, c=None, marker="o", label=None, alpha=1.0, edgecolor=None, linewidths=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn scatter(
        &mut self,
        _py: Python<'_>,
        x: Bound<'_, PyAny>,
        y: Bound<'_, PyAny>,
        s: Option<f64>,
        c: Option<String>,
        marker: &str,
        label: Option<String>,
        alpha: f64,
        edgecolor: Option<String>,
        linewidths: Option<f64>,
    ) -> PyResult<()> {
        let x_vec = py_to_vec_f64(&x)?;
        let y_vec = py_to_vec_f64(&y)?;
        // matplotlib 兼容：s=None → lines.markersize(6.0) ** 2 = 36.0
        // (matplotlib-main _axes.py:5396-5398；此前为 100.0，2026-12-05 依决策 D2 修正)
        let s = s.unwrap_or(36.0);
        let idx = self.element_count;
        self.element_count += 1;
        let c_val = c.clone().unwrap_or_default();
        let marker_val = marker.to_string();
        self.z_orders.push(1); // zorder 默认（Scatter——mpl 类别映射）
        self.elements.push(PlotElement::Scatter {
            x: x_vec,
            y: y_vec,
            s,
            c: c_val.clone(),
            marker: marker_val.clone(),
            label: label.clone(),
            alpha,
            color_idx: idx,
            edgecolor,
            linewidth: linewidths,
        });
        if let Some(lbl) = label {
            let col =
                parse_color(&c.unwrap_or_default(), idx).unwrap_or_else(|_| default_color(idx));
            self.legend_labels
                .push((lbl, col, "-".to_string(), Some(marker_val), 1.5, 1.0));
        }
        Ok(())
    }

    /// mpl Axes.bar（第四批扩参 2026-12-06）：bottom（标量或序列广播——
    /// 显式影响 sticky 基线/margin 语义）、edgecolor/linewidth（逐柱描边——
    /// mpl kwargs 子集）；返回 BarHandle 列表（mpl BarContainer 子集——
    /// list-like 逐柱 get/set，容器级方法未接线记录）。
    ///
    /// 签名: bar(x, height, width=0.8, color=None, label=None, bottom=None,
    ///     edgecolor=None, linewidth=None)
    ///
    /// 示例:
    ///     >>> ax.bar(["A", "B", "C"], [3, 7, 5], width=0.6,
    ///     ...        color="steelblue", label="销量")
    ///     >>> ax.bar(x2, h2, bottom=h1, label="堆叠段")  # 堆叠
    ///     >>> ax.legend()
    #[pyo3(signature = (x, height, width=0.8, color=None, label=None, bottom=None, edgecolor=None, linewidth=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn bar(
        &mut self,
        py: Python<'_>,
        x: Bound<'_, PyAny>,
        height: Bound<'_, PyAny>,
        width: f64,
        color: Option<Bound<'_, PyAny>>,
        label: Option<String>,
        bottom: Option<Bound<'_, PyAny>>,
        edgecolor: Option<Bound<'_, PyAny>>,
        linewidth: Option<Bound<'_, PyAny>>,
    ) -> PyResult<Vec<BarHandle>> {
        let x_vec = py_to_vec_f64(&x)?;
        let height_vec = py_to_vec_f64(&height)?;
        let n = x_vec.len();
        let idx = self.element_count;
        self.element_count += 1;
        // color 可为单色字符串或每柱一色的列表；None → 逐柱空串（恒满长度
        // vec——句柄 set_color/set_facecolor 逐柱可写；渲染空串 → 回退默认色
        // 不变——第四批回归实测：此前空 vec 致句柄写入静默落空）。
        let colors_vec = match &color {
            Some(c) => Self::parse_color_list(c, n)?,
            None => vec![String::new(); n],
        };
        // 第四批（2026-12-06）：mpl 扩参——bottom 广播（显式影响 sticky
        // 基线）、edgecolor 逐柱描边（空串=不描边——mpl 默认 edge≈fill 视觉
        // 等价）、linewidth 逐柱描边宽（默认 1.0）。
        let bottoms = Self::broadcast_f64(bottom.as_ref(), 0.0, n)?;
        let bottom_explicit = bottom.is_some();
        let widths = vec![width; n];
        let edgecolors = match &edgecolor {
            Some(ec) => Self::parse_color_list(ec, n)?,
            None => vec![String::new(); n],
        };
        let linewidths = Self::broadcast_f64(linewidth.as_ref(), 1.0, n)?;
        self.z_orders.push(1); // zorder 默认（Bar——mpl 类别映射）
        self.elements.push(PlotElement::Bar {
            x: x_vec,
            height: height_vec,
            widths,
            bottoms,
            bottom_explicit,
            edgecolors,
            linewidths,
            visible: true,
            colors: colors_vec.clone(),
            label: label.clone(),
            color_idx: idx,
        });
        if let Some(lbl) = label {
            let col = colors_vec
                .first()
                .map(|c| parse_color(c, idx).unwrap_or_else(|_| default_color(idx)))
                .unwrap_or_else(|| default_color(idx));
            self.legend_labels
                .push((lbl, col, "-".to_string(), None, 1.5, 1.0));
        }
        // BarHandle 列表（mpl BarContainer 子集：len/index/迭代 + 逐柱 get/set）。
        // index 用真实 vec 索引（elements.len()-1——Text/Line2D 先例——
        // element_count 不含 pie 等非增量元素，避免句柄索引漂移）。
        let handle_idx = self.elements.len() - 1;
        (0..n)
            .map(|i| {
                Ok(BarHandle {
                    parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                    index: handle_idx,
                    bar_idx: i,
                })
            })
            .collect()
    }

    /// mpl Axes.barh（第四批扩参——left 对应 bar 的 bottom，对称；返回
    /// BarHandle 列表）。
    ///
    /// 签名: barh(y, width, height=0.8, color=None, label=None, left=None,
    ///     edgecolor=None, linewidth=None)
    ///
    /// 示例:
    ///     >>> ax.barh(["任务1", "任务2"], [5, 8], color="orange", label="耗时")
    ///     >>> ax.legend()
    #[pyo3(signature = (y, width, height=0.8, color=None, label=None, left=None, edgecolor=None, linewidth=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn barh(
        &mut self,
        py: Python<'_>,
        y: Bound<'_, PyAny>,
        width: Bound<'_, PyAny>,
        height: f64,
        color: Option<Bound<'_, PyAny>>,
        label: Option<String>,
        left: Option<Bound<'_, PyAny>>,
        edgecolor: Option<Bound<'_, PyAny>>,
        linewidth: Option<Bound<'_, PyAny>>,
    ) -> PyResult<Vec<BarHandle>> {
        let y_vec = py_to_vec_f64(&y)?;
        let width_vec = py_to_vec_f64(&width)?;
        let n = y_vec.len();
        let idx = self.element_count;
        self.element_count += 1;
        // color 可为单色字符串或每柱一色的列表；None → 逐柱空串（恒满长度
        // vec——与 bar 对称，句柄逐柱可写）。
        let colors_vec = match &color {
            Some(c) => Self::parse_color_list(c, y_vec.len())?,
            None => vec![String::new(); n],
        };
        // 第四批（2026-12-06）：left 广播（显式影响 sticky 基线）、
        // edgecolor/linewidth 逐柱描边——与 bar 对称。
        let lefts = Self::broadcast_f64(left.as_ref(), 0.0, n)?;
        let left_explicit = left.is_some();
        let heights = vec![height; n];
        let edgecolors = match &edgecolor {
            Some(ec) => Self::parse_color_list(ec, n)?,
            None => vec![String::new(); n],
        };
        let linewidths = Self::broadcast_f64(linewidth.as_ref(), 1.0, n)?;
        self.z_orders.push(1); // zorder 默认（BarH——mpl 类别映射）
        self.elements.push(PlotElement::BarH {
            y: y_vec,
            width: width_vec,
            heights,
            lefts,
            left_explicit,
            edgecolors,
            linewidths,
            visible: true,
            colors: colors_vec.clone(),
            label: label.clone(),
            color_idx: idx,
        });
        if let Some(lbl) = label {
            let col = colors_vec
                .first()
                .map(|c| parse_color(c, idx).unwrap_or_else(|_| default_color(idx)))
                .unwrap_or_else(|| default_color(idx));
            self.legend_labels
                .push((lbl, col, "-".to_string(), None, 1.5, 1.0));
        }
        // BarHandle 列表（与 bar 对称）。index 用真实 vec 索引（Text/Line2D
        // 先例——element_count 不含 pie 等非增量元素，避免句柄索引漂移）。
        let handle_idx = self.elements.len() - 1;
        (0..n)
            .map(|i| {
                Ok(BarHandle {
                    parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                    index: handle_idx,
                    bar_idx: i,
                })
            })
            .collect()
    }

    /// mpl Axes.hist：直方图，返回 (n, bins, patches)。
    ///
    /// 签名: hist(x, bins=None, range=None, density=False, weights=None,
    ///     cumulative=0, bottom=None, histtype=None, align=None, orientation=None,
    ///     rwidth=None, log=False, color=None, facecolor=None, label=None,
    ///     stacked=False, alpha=1.0)
    ///
    /// 参数:
    ///     x: 数据（序列或多数据集嵌套序列）
    ///     bins: 柱数(int)或显式分箱边界序列；range: 统计范围 (min, max)
    ///     density: 归一化为概率密度；cumulative: 累积直方图
    ///     histtype: 'bar'、'step'；color/facecolor: 填充色
    ///     label: 图例标签；alpha: 透明度
    ///
    /// 示例:
    ///     >>> n, bins, patches = ax.hist(data, bins=20, density=True,
    ///     ...                             color="skyblue", label="分布")
    ///     >>> ax.legend()
    #[pyo3(signature = (x, bins=None, range=None, density=false, weights=None, cumulative=0, bottom=None, histtype=None, align=None, orientation=None, rwidth=None, log=false, color=None, facecolor=None, label=None, stacked=false, alpha=1.0))]
    #[allow(clippy::too_many_arguments)]
    pub fn hist(
        &mut self,
        py: Python<'_>,
        x: Bound<'_, PyAny>,
        bins: Option<Bound<'_, PyAny>>,
        range: Option<(f64, f64)>,
        density: bool,
        weights: Option<Bound<'_, PyAny>>,
        cumulative: i64,
        bottom: Option<f64>,
        histtype: Option<String>,
        align: Option<String>,
        orientation: Option<String>,
        rwidth: Option<f64>,
        log: bool,
        color: Option<Bound<'_, PyAny>>,
        facecolor: Option<Bound<'_, PyAny>>,
        label: Option<Bound<'_, PyAny>>,
        stacked: bool,
        alpha: f64,
    ) -> PyResult<(Py<PyAny>, Vec<f64>, Option<Vec<Vec<f64>>>)> {
        let x_parsed: Vec<Vec<f64>> = Self::parse_hist_data(&x)?;
        let n_datasets = x_parsed.len();
        if n_datasets == 0 {
            let empty: Vec<f64> = Vec::new();
            let n_obj = PyList::new(py, empty.as_slice())?.into_any().unbind();
            return Ok((n_obj, Vec::new(), None));
        }
        // weights 解析为与 x 平行的结构
        let weights_parsed: Option<Vec<Vec<f64>>> = match weights {
            Some(w) => Some(Self::parse_hist_data(&w)?),
            None => None,
        };

        // 解析 bins -> 箱数 或 自定义边界
        let bins = bins.unwrap_or_else(|| pyo3::types::PyInt::new(py, 10).as_any().clone());
        let (num_bins, custom_edges): (usize, Option<Vec<f64>>) =
            if let Ok(n) = bins.extract::<usize>() {
                (n.max(1), None)
            } else if let Ok(n) = bins.extract::<i64>() {
                if n <= 0 {
                    return Err(PyValueError::new_err("bins must be positive"));
                }
                (n as usize, None)
            } else if let Ok(edges) = py_to_vec_f64(&bins) {
                if edges.len() < 2 {
                    return Err(PyValueError::new_err(
                        "bin_edges must have at least 2 elements",
                    ));
                }
                (edges.len() - 1, Some(edges))
            } else {
                return Err(PyValueError::new_err(
                    "bins must be an integer or a list of bin edges",
                ));
            };

        // 值域范围
        let (auto_min, auto_max) = x_parsed
            .iter()
            .flatten()
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(mn, mx), &v| {
                (mn.min(v), mx.max(v))
            });
        let auto_min = if auto_min.is_finite() { auto_min } else { 0.0 };
        let auto_max = if auto_max.is_finite() { auto_max } else { 1.0 };
        let (range_min, range_max) = match (custom_edges.as_ref(), range) {
            (Some(edges), _) => (edges[0], edges[edges.len() - 1]),
            (None, Some((lo, hi))) => (lo, hi),
            (None, None) => (auto_min, auto_max),
        };

        // bin 边界
        let bin_edges: Vec<f64> = if let Some(ref edges) = custom_edges {
            edges.clone()
        } else {
            let span = range_max - range_min;
            let bw = if span < 1e-12 {
                1.0
            } else {
                span / num_bins as f64
            };
            (0..=num_bins).map(|i| range_min + i as f64 * bw).collect()
        };
        let effective_bins = bin_edges.len() - 1;

        // 逐 dataset 统计计数(支持 weights)
        let mut counts_all: Vec<Vec<f64>> = Vec::with_capacity(n_datasets);
        for (di, dataset) in x_parsed.iter().enumerate() {
            let mut c = vec![0.0f64; effective_bins];
            for (j, &val) in dataset.iter().enumerate() {
                if val < bin_edges[0] || val > bin_edges[effective_bins] {
                    continue;
                }
                let mut bin = bin_edges.partition_point(|&e| e <= val).saturating_sub(1);
                if bin >= effective_bins {
                    bin = effective_bins - 1;
                }
                let w = weights_parsed
                    .as_ref()
                    .and_then(|ws| ws.get(di))
                    .and_then(|wd| wd.get(j))
                    .copied()
                    .unwrap_or(1.0);
                c[bin] += w;
            }
            counts_all.push(c);
        }

        // density / cumulative 变换
        for c in counts_all.iter_mut() {
            let total: f64 = c.iter().sum();
            if cumulative != 0 {
                // 累积分布
                if cumulative > 0 {
                    let mut acc = 0.0;
                    for v in c.iter_mut() {
                        acc += *v;
                        *v = acc;
                    }
                } else {
                    let mut acc = 0.0;
                    for v in c.iter_mut().rev() {
                        acc += *v;
                        *v = acc;
                    }
                }
                if density && total > 0.0 {
                    for v in c.iter_mut() {
                        *v /= total;
                    }
                }
            } else if density && total > 0.0 {
                for i in 0..effective_bins {
                    let bw = bin_edges[i + 1] - bin_edges[i];
                    c[i] = if bw > 0.0 { c[i] / (total * bw) } else { 0.0 };
                }
            }
        }

        let idx = self.element_count;
        self.element_count += 1;

        // 颜色：未显式指定时，默认颜色跟随 axes 颜色循环（以 idx 为起点），
        // 使多次独立的 plt.hist 调用（各含单组数据）自动获得不同颜色。
        let colors: Vec<String> = if let Some(fc) = facecolor {
            Self::parse_color_list(&fc, n_datasets)?
        } else if let Some(c) = color {
            Self::parse_color_list(&c, n_datasets)?
        } else {
            (0..n_datasets)
                .map(|di| default_color_str(idx + di))
                .collect()
        };

        let histtype_val = histtype.unwrap_or_else(|| "bar".to_string());
        let orientation_val = orientation.unwrap_or_else(|| "vertical".to_string());
        let align_val = align.unwrap_or_else(|| "mid".to_string());
        let is_step = histtype_val == "step" || histtype_val == "stepfilled";
        let stacked = stacked || histtype_val == "barstacked";
        let base0 = bottom.unwrap_or(0.0);
        let rw = rwidth.unwrap_or(1.0).clamp(0.0, 1.0);

        // 构建柱子/轮廓几何
        let mut bars: Vec<Vec<(f64, f64, f64, f64)>> = vec![Vec::new(); n_datasets];
        let mut outlines: Vec<Vec<(f64, f64)>> = vec![Vec::new(); n_datasets];
        let mut running_base = vec![base0; effective_bins];
        for (di, c) in counts_all.iter().enumerate() {
            let mut base_arr = vec![0.0f64; effective_bins];
            let mut top_arr = vec![0.0f64; effective_bins];
            for i in 0..effective_bins {
                let base = if stacked { running_base[i] } else { base0 };
                let top = base + c[i];
                base_arr[i] = base;
                top_arr[i] = top;
                if stacked {
                    running_base[i] = top;
                }
            }
            if is_step {
                if histtype_val == "stepfilled" {
                    for i in 0..effective_bins {
                        if (top_arr[i] - base_arr[i]).abs() < 1e-12 {
                            continue;
                        }
                        bars[di].push((bin_edges[i], bin_edges[i + 1], base_arr[i], top_arr[i]));
                    }
                }
                let mut pts: Vec<(f64, f64)> = Vec::with_capacity(effective_bins * 2 + 2);
                let mut started = false;
                for i in 0..effective_bins {
                    let height = top_arr[i] - base_arr[i];
                    if height.abs() < 1e-12 {
                        if started {
                            pts.push((bin_edges[i], base_arr[i]));
                            started = false;
                        }
                        continue;
                    }
                    if !started {
                        pts.push((bin_edges[i], base_arr[i]));
                        started = true;
                    }
                    pts.push((bin_edges[i], top_arr[i]));
                    pts.push((bin_edges[i + 1], top_arr[i]));
                }
                if started {
                    pts.push((bin_edges[effective_bins], base_arr[effective_bins - 1]));
                }
                outlines[di] = pts;
            } else {
                // bar / barstacked
                for i in 0..effective_bins {
                    let height = top_arr[i] - base_arr[i];
                    if height.abs() < 1e-12 {
                        continue;
                    }
                    let l = bin_edges[i];
                    let r = bin_edges[i + 1];
                    let binw = r - l;
                    let ref_x = match align_val.as_str() {
                        "left" => l,
                        "right" => r,
                        _ => (l + r) / 2.0,
                    };
                    let totw = binw * rw;
                    let group_left = ref_x - totw / 2.0;
                    if stacked {
                        bars[di].push((group_left, group_left + totw, base_arr[i], top_arr[i]));
                    } else if n_datasets > 1 {
                        let sub = totw / n_datasets as f64;
                        let bl = group_left + di as f64 * sub;
                        bars[di].push((bl, bl + sub, base0, base0 + c[i]));
                    } else {
                        bars[di].push((group_left, group_left + totw, base0, base0 + c[i]));
                    }
                }
            }
        }

        // log 刻度作用于计数轴
        if log {
            if orientation_val == "horizontal" {
                self.xscale = AxisScale::Log { base: 10.0 };
            } else {
                self.yscale = AxisScale::Log { base: 10.0 };
            }
        }

        // label 可为单个字符串或每组一个的列表
        let labels_vec: Vec<String> = match &label {
            Some(l) => {
                if let Ok(s) = l.extract::<String>() {
                    vec![s]
                } else {
                    l.extract::<Vec<String>>().unwrap_or_default()
                }
            }
            None => Vec::new(),
        };

        self.z_orders.push(1); // zorder 默认（Hist——mpl 类别映射）
        self.elements.push(PlotElement::Hist {
            bars,
            outlines,
            histtype: histtype_val,
            orientation: orientation_val,
            label: labels_vec.first().cloned(),
            alpha,
            colors: colors.clone(),
            color_idx: idx,
        });
        for (di, lbl) in labels_vec.iter().enumerate() {
            if lbl.is_empty() {
                continue;
            }
            let col_str = colors.get(di).cloned().unwrap_or_default();
            let col = parse_color(&col_str, idx + di).unwrap_or_else(|_| default_color(idx + di));
            self.legend_labels
                .push((lbl.clone(), col, "-".to_string(), None, 1.5, 1.0));
        }

        // 返回值 n(计数) 与 bin_edges
        let n_obj: Py<PyAny> = if n_datasets <= 1 {
            let empty: Vec<f64> = Vec::new();
            let data = counts_all.first().unwrap_or(&empty);
            PyList::new(py, data.as_slice())?.into_any().unbind()
        } else {
            let lists: Vec<Bound<'_, PyList>> = counts_all
                .iter()
                .map(|inner| PyList::new(py, inner.as_slice()).unwrap())
                .collect();
            PyList::new(py, lists.as_slice())?.into_any().unbind()
        };
        Ok((n_obj, bin_edges, None))
    }

    #[pyo3(signature = (dataset, positions=None, widths=None, showmeans=false, showmedians=true, showextrema=true, vert=true, quantiles=None, points=100, bw_method=None))]
    /// mpl Axes.violinplot：小提琴图，返回含各部件的 dict。
    ///
    /// 参数:
    ///     dataset: 数据（序列或多数据集嵌套序列）
    ///     positions: 各小提琴中心位置；widths: 小提琴最大宽度
    ///     showmeans/showmedians/showextrema: 均值/中位数/极值线开关
    ///     quantiles: 分位数线（序列——每个分位数一条横线，[0,1]）；
    ///         vert: 竖向（False 为横向）
    ///     bw_method: KDE 带宽因子（标量——std×factor；'scott'/'silverman'
    ///         字符串子集数值化为 1.06/0.9——mpl Scott/Silverman 公式子集）
    ///
    /// 返回: dict（'bodies' = ViolinBodyHandle 列表——set_color/set_visible；
    ///     'cbars' 空列表——无 colorbar 模型——记录；mpl 'axes' 键未含——子集）
    ///
    /// 示例:
    ///     >>> ax.violinplot([data1, data2], positions=[0, 1], showmedians=True)
    pub fn violinplot<'py>(
        &mut self,
        py: Python<'py>,
        dataset: &Bound<'_, PyAny>,
        positions: Option<&Bound<'_, PyAny>>,
        widths: Option<&Bound<'_, PyAny>>,
        showmeans: bool,
        showmedians: bool,
        showextrema: bool,
        vert: bool,
        quantiles: Option<&Bound<'_, PyAny>>,
        points: usize,
        bw_method: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<Bound<'py, PyDict>> {
        // quantiles 解析（mpl 0-1 校验语义）：None → 空（不画分位线）；
        // 序列 → 逐项 f64 且 [0,1] 内否则 ValueError；标量 → 单分位数
        let quantiles_vec: Vec<f64> = match quantiles {
            None => Vec::new(),
            Some(q) => {
                let mut out = Vec::new();
                if let Ok(f) = q.extract::<f64>() {
                    out.push(f);
                } else {
                    for item in q.try_iter()? {
                        let f: f64 = item?.extract()?;
                        out.push(f);
                    }
                }
                for &v in &out {
                    if !(0.0..=1.0).contains(&v) {
                        return Err(PyValueError::new_err(format!(
                            "Quantiles must be in the range [0, 1]: {v}"
                        )));
                    }
                }
                out
            }
        };
        // bw_method 解析：标量因子直通；'scott'/'silverman' 数值化子集
        // （mpl Scott: n^(-1/5)、Silverman: min(std, IQR/1.34)·n^(-1/5) 的
        // 常量近似 1.06/0.9——数据相关公式子集——记录）；其他字符串 → ValueError
        let bw_factor: f64 = match bw_method {
            None => 1.0,
            Some(b) => {
                if let Ok(f) = b.extract::<f64>() {
                    if f <= 0.0 {
                        return Err(PyValueError::new_err("bw_method must be positive"));
                    }
                    f
                } else {
                    let s: String = b.extract()?;
                    match s.to_ascii_lowercase().as_str() {
                        "scott" => 1.06,
                        "silverman" => 0.9,
                        _ => {
                            return Err(PyValueError::new_err(format!(
                                "bw_method: unknown estimator '{s}' (subset: scalar / 'scott' / 'silverman')"
                            )));
                        }
                    }
                }
            }
        };
        // 数据加载：py_to_vec_vec_f64 原语义（1D → 单数据集；2D list/ndarray →
        // 按行展开）。取向转置（mpl _reshape_2D 列箱）为高风险改动——可能影响
        // 既有 violin 测试基线且 list/ndarray 语义分歧微妙——本批不接线（记录
        // 为已知子集：2D 输入按行当数据集，与 mpl 列箱语义存在偏差——待专项
        // 对齐 + 测试覆盖后再启用）。quantiles/bw_method/dict 返回为本批安全增量。
        let data: Vec<Vec<f64>> = py_to_vec_vec_f64(dataset)?;

        let n_networks = data.len();
        if n_networks == 0 {
            // 空数据：返回空 dict（契约一致——无 bodies）
            let dict = PyDict::new(py);
            dict.set_item("bodies", Vec::<ViolinBodyHandle>::new())?;
            dict.set_item("cbars", Vec::<ViolinBodyHandle>::new())?;
            return Ok(dict);
        }

        let n_freq = data[0].len();

        let mut transposed_data: Vec<Vec<f64>> = Vec::with_capacity(n_freq);
        for fi in 0..n_freq {
            let mut freq_data = Vec::with_capacity(n_networks);
            for network in &data {
                freq_data.push(network[fi]);
            }
            transposed_data.push(freq_data);
        }

        let positions_vec: Vec<f64> = match positions {
            Some(p) => py_to_vec_f64(p)?,
            None => (0..n_freq).map(|i| i as f64).collect(),
        };

        let widths_vec: Vec<f64> = match widths {
            Some(w) => {
                let w_vec = py_to_vec_f64(w)?;
                if w_vec.len() == 1 {
                    vec![w_vec[0]; n_freq]
                } else if w_vec.len() == n_freq {
                    w_vec
                } else if !w_vec.is_empty() {
                    vec![w_vec[0]; n_freq]
                } else {
                    vec![0.5; n_freq]
                }
            }
            None => vec![0.5; n_freq],
        };

        let idx = self.element_count;
        self.element_count += 1;

        let colors: Vec<String> = (0..n_freq).map(|di| default_color_str(idx + di)).collect();

        self.z_orders.push(1); // zorder 默认（Violin——mpl 类别映射）
        self.elements.push(PlotElement::Violin {
            data: transposed_data,
            positions: positions_vec,
            widths: widths_vec,
            showmeans,
            showmedians,
            showextrema,
            quantiles: quantiles_vec,
            bw_method: bw_factor,
            vert,
            colors,
            label: None,
            color_idx: idx,
            alpha: 0.3,
            points,
        });

        // mpl violinplot 返回契约：dict（'bodies' 句柄列表——PathCollection 子集
        // 用 ViolinBodyHandle：set_color/set_visible；'cbars' 空列表——无 colorbar
        // 模型——记录；BoxPlotHandle 同款 parent+index 模式）
        let dict = PyDict::new(py);
        let bodies: Vec<ViolinBodyHandle> = (0..n_freq)
            .map(|i| ViolinBodyHandle::new(self.self_py.as_ref().map(|p| p.clone_ref(py)), idx, i))
            .collect();
        dict.set_item("bodies", bodies)?;
        dict.set_item("cbars", Vec::<ViolinBodyHandle>::new())?;
        Ok(dict)
    }

    /// mpl Axes.imshow：显示二维图像/矩阵。
    ///
    /// 签名: imshow(x, cmap="viridis", aspect="equal", vmin=None, vmax=None,
    ///     alpha=None, origin=None, interpolation=None, norm=None)
    ///
    /// 参数:
    ///     x: 2D 数组（嵌套序列）或 RGB(A) 3D 数组
    ///     cmap: 色图名（"viridis"、"hot"、"coolwarm" 等）
    ///     vmin/vmax: 色值归一化上下限；alpha: 透明度
    ///     origin: 'upper'（默认）或 'lower'，行序方向
    ///
    /// 示例:
    ///     >>> ax.imshow([[0, 1], [2, 3]], cmap="hot", vmin=0, vmax=3)
    ///     >>> fig.colorbar()  # 附加色条
    #[pyo3(signature = (x, cmap="viridis", aspect="equal", vmin=None, vmax=None, alpha=None, origin=None, interpolation=None, norm=None, extent=None))]
    pub fn imshow(
        &mut self,
        x: &Bound<'_, PyAny>,
        cmap: &str,
        aspect: &str,
        vmin: Option<f64>,
        vmax: Option<f64>,
        alpha: Option<f64>,
        origin: Option<&str>,
        interpolation: Option<&str>,
        norm: Option<&str>,
        extent: Option<(f64, f64, f64, f64)>,
    ) -> PyResult<()> {
        // mpl imshow extent (x0, x1, y0, y1)：图像覆盖的数据坐标范围——None =
        // 像素索引坐标 [0,w]×[0,h]（默认零变化）；x0==x1/y0==y1 → mpl 同款
        // ValueError；生效后同步 set_xlim/set_ylim（mpl Image.set_extent 经
        // update_datalim 设置轴限——此处创建期等价）。
        if let Some((ex0, ex1, ey0, ey1)) = extent
            && (ex0 == ex1 || ey0 == ey1)
        {
            return Err(PyValueError::new_err("Extent cannot be an empty range"));
        }
        // imshow 默认 aspect='equal'：X/Y 轴单位长度相同（图像单元为正方形），与 matplotlib 一致。
        self.aspect = parse_aspect(aspect);
        let a = alpha.unwrap_or(1.0).clamp(0.0, 1.0);
        // 插值方法：None / "none" / "nearest" / "antialiased" 视为最近邻（块状、有分界线）；
        // 其余（bilinear/bicubic/lanczos 等平滑滤波）统一走平滑上采样。
        let interp = interpolation
            .map(|s| s.trim().to_ascii_lowercase())
            .filter(|s| !s.is_empty() && s != "none")
            .unwrap_or_else(|| "nearest".to_string());
        // origin 默认 "upper"：数组首行显示在图像顶部。渲染时第 0 行画在底部，
        // 因此 "upper" 需把行序反转，使原始首行落到顶部。
        let flip_rows = !matches!(origin, Some(o) if o.eq_ignore_ascii_case("lower"));

        // 三维 RGB(A) 图像：直接使用逐像素颜色，不经 colormap。
        // 快路径：从扁平缓冲区直接取色，跳过嵌套 Vec 分配（大图 imshow 主要开销）。
        if let Some((mut pixels, img_w, img_h)) = rgb_rows_from_array_interface(x) {
            if flip_rows {
                flip_image_rows(&mut pixels, img_w, img_h);
            }
            self.z_orders.push(1); // zorder 默认（Image——mpl 类别映射）
            self.elements.push(PlotElement::Image {
                pixels,
                img_w,
                img_h,
                alpha: a,
                interpolation: interp,
                raw: None,
                extent,
            });
            // mpl Image.set_extent→update_datalim 等价：显式轴限（写字段——
            // 避开 set_xlim 的 auto/xmin/xmax/emit 噪声参数语义）
            if let Some((ex0, ex1, ey0, ey1)) = extent {
                self.xlim = Some((ex0, ex1));
                self.ylim = Some((ey0, ey1));
            }
            return Ok(());
        }
        if let Ok(rgb3) = py_to_vec_vec_vec_f64(x) {
            let (mut pixels, img_w, img_h) = rgb_pixels_from_3d(&rgb3);
            if flip_rows {
                flip_image_rows(&mut pixels, img_w, img_h);
            }
            self.z_orders.push(1); // zorder 默认（Image——mpl 类别映射）
            self.elements.push(PlotElement::Image {
                pixels,
                img_w,
                img_h,
                alpha: a,
                interpolation: interp,
                raw: None,
                extent,
            });
            // mpl Image.set_extent→update_datalim 等价：显式轴限（写字段——
            // 避开 set_xlim 的 auto/xmin/xmax/emit 噪声参数语义）
            if let Some((ex0, ex1, ey0, ey1)) = extent {
                self.xlim = Some((ex0, ex1));
                self.ylim = Some((ey0, ey1));
            }
            return Ok(());
        }

        // 二维标量图像：按 vmin/vmax（缺省取数据范围）归一化后经 colormap 上色。
        let data = py_to_vec_vec_f64(x)?;
        let is_log = matches!(norm, Some(n) if n.eq_ignore_ascii_case("log"));
        let (mut auto_lo, mut auto_hi) = (f64::INFINITY, f64::NEG_INFINITY);
        // 对数刻度要求正值：自动缩放时取最小正值作为 vmin。
        let mut auto_lo_pos = f64::INFINITY;
        for row in &data {
            for &v in row {
                if v.is_finite() {
                    auto_lo = auto_lo.min(v);
                    auto_hi = auto_hi.max(v);
                    if v > 0.0 {
                        auto_lo_pos = auto_lo_pos.min(v);
                    }
                }
            }
        }
        let auto_lo = if is_log && auto_lo_pos.is_finite() {
            auto_lo_pos
        } else {
            auto_lo
        };
        let lo = vmin.unwrap_or(auto_lo);
        let hi = vmax.unwrap_or(auto_hi);
        if lo.is_finite() && hi.is_finite() {
            let norm_kind = if is_log { "log" } else { "linear" };
            self.mappable = Some((cmap.to_string(), lo, hi, norm_kind.to_string()));
        }
        // 归一化到 [0,1]：对数模式用 (ln v - ln lo)/(ln hi - ln lo)，非正值/无效值映射为 0。
        let use_log = is_log && lo > 0.0 && hi > 0.0 && (hi.ln() - lo.ln()).abs() > 1e-12;
        let img_h = data.len();
        let img_w = data.first().map(|r| r.len()).unwrap_or(0);
        let mut pixels: Vec<(u8, u8, u8)> = colorize_2d(&data, cmap, lo, hi, use_log);
        if flip_rows {
            flip_image_rows(&mut pixels, img_w, img_h);
        }
        self.z_orders.push(1); // zorder 默认（Image——mpl 类别映射）
        self.elements.push(PlotElement::Image {
            pixels,
            img_w,
            img_h,
            alpha: a,
            interpolation: interp,
            raw: Some(ImageRaw {
                data,
                cmap: cmap.to_string(),
                lo,
                hi,
                is_log,
                flip_rows,
                extent,
            }),
            extent,
        });
        // mpl Image.set_extent→update_datalim 等价：显式轴限（写字段）
        if let Some((ex0, ex1, ey0, ey1)) = extent {
            self.xlim = Some((ex0, ex1));
            self.ylim = Some((ey0, ey1));
        }
        Ok(())
    }

    /// mpl Axes.set_clim：更新最近图像元素的色值归一化范围。
    ///
    /// None 参数保持现值（mpl clim(vmin=None, vmax=None) 语义）；对原始二维
    /// 数据以新范围重上色（log/线性沿用构建时归一化类型）。RGB 路径图像与
    /// imshow 之外的元素不受影响。找不到可更新图像时抛 ValueError（mpl 文案）。
    ///
    /// 示例:
    ///     >>> ax.imshow(data, cmap="hot")
    ///     >>> ax.set_clim(0, 10)
    #[pyo3(signature = (vmin=None, vmax=None))]
    pub fn set_clim(&mut self, vmin: Option<f64>, vmax: Option<f64>) -> PyResult<()> {
        for e in self.elements.iter_mut().rev() {
            if let PlotElement::Image {
                pixels,
                raw: Some(r),
                ..
            } = e
            {
                let lo = vmin.unwrap_or(r.lo);
                let hi = vmax.unwrap_or(r.hi);
                let use_log = r.is_log && lo > 0.0 && hi > 0.0 && (hi.ln() - lo.ln()).abs() > 1e-12;
                let img_h = r.data.len();
                let img_w = r.data.first().map(|row| row.len()).unwrap_or(0);
                let mut px = colorize_2d(&r.data, &r.cmap, lo, hi, use_log);
                if r.flip_rows {
                    flip_image_rows(&mut px, img_w, img_h);
                }
                r.lo = lo;
                r.hi = hi;
                *pixels = px;
                let norm_kind = if r.is_log { "log" } else { "linear" };
                self.mappable = Some((r.cmap.clone(), lo, hi, norm_kind.to_string()));
                return Ok(());
            }
        }
        Err(PyValueError::new_err(
            "No mappable was found to update clim",
        ))
    }

    /// mpl Axes.get_clim：最近图像元素的 (vmin, vmax)（构建时含自动范围）。
    ///
    /// 示例:
    ///     >>> lo, hi = ax.get_clim()
    #[pyo3(signature = ())]
    pub fn get_clim(&self) -> PyResult<(f64, f64)> {
        for e in self.elements.iter().rev() {
            if let PlotElement::Image { raw: Some(r), .. } = e {
                return Ok((r.lo, r.hi));
            }
        }
        Err(PyValueError::new_err("No mappable was found to get clim"))
    }

    /// mpl Image.set_cmap：更新最近图像元素的色图（cmap）。
    ///
    /// 与 set_clim 同构：对原始二维数据以新色图重上色（norm 范围不变）。
    /// RGB 路径图像（无 raw 快照）不受影响。找不到可更新图像时抛 ValueError。
    ///
    /// 示例:
    ///     >>> ax.imshow(data)
    ///     >>> ax.set_cmap("cool")
    #[pyo3(signature = (cmap))]
    pub fn set_cmap(&mut self, cmap: &str) -> PyResult<()> {
        for e in self.elements.iter_mut().rev() {
            if let PlotElement::Image {
                pixels,
                raw: Some(r),
                ..
            } = e
            {
                let use_log =
                    r.is_log && r.lo > 0.0 && r.hi > 0.0 && (r.hi.ln() - r.lo.ln()).abs() > 1e-12;
                let img_h = r.data.len();
                let img_w = r.data.first().map(|row| row.len()).unwrap_or(0);
                let mut px = colorize_2d(&r.data, cmap, r.lo, r.hi, use_log);
                if r.flip_rows {
                    flip_image_rows(&mut px, img_w, img_h);
                }
                r.cmap = cmap.to_string();
                *pixels = px;
                if let Some((m_cmap, _, _, _)) = self.mappable.as_mut() {
                    *m_cmap = r.cmap.clone();
                }
                return Ok(());
            }
        }
        Err(PyValueError::new_err(
            "No mappable was found to update cmap",
        ))
    }

    /// mpl Image.get_cmap：最近图像元素的色图名。
    ///
    /// 示例:
    ///     >>> print(ax.get_cmap())
    #[pyo3(signature = ())]
    pub fn get_cmap(&self) -> PyResult<String> {
        for e in self.elements.iter().rev() {
            if let PlotElement::Image { raw: Some(r), .. } = e {
                return Ok(r.cmap.clone());
            }
        }
        Err(PyValueError::new_err("No mappable was found to get cmap"))
    }

    /// 记录最近一次可映射绘制的 (cmap, vmin, vmax[, norm])，供随后的 colorbar() 使用。
    /// norm 缺省为 "linear"（scatter 数值上色恒为线性）。
    #[pyo3(signature = (cmap, vmin, vmax, norm=None))]
    pub fn set_mappable(&mut self, cmap: String, vmin: f64, vmax: f64, norm: Option<String>) {
        let norm = norm.unwrap_or_else(|| "linear".to_string());
        self.mappable = Some((cmap, vmin, vmax, norm));
    }

    /// 基于当前记录的 mappable 启用颜色条；无 mappable 时按 viridis / [0,1] 兜底。
    /// 第七批：返回 ColorbarHandle（mpl Figure.colorbar 返回 Colorbar——
    /// set_label/set_ticks/remove 链式）。
    pub fn enable_colorbar(&mut self, py: Python<'_>) -> ColorbarHandle {
        let (cmap, vmin, vmax, norm) = self
            .mappable
            .clone()
            .unwrap_or_else(|| ("viridis".to_string(), 0.0, 1.0, "linear".to_string()));
        self.colorbar = Some(ColorbarSpec::from_mappable(cmap, vmin, vmax, norm));
        ColorbarHandle {
            parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
        }
    }

    /// 启用颜色条并应用 matplotlib `Figure.colorbar` 的完整参数。
    ///
    /// location 优先于 orientation（若给定 top/bottom 则强制水平）。未提供的参数
    /// 沿用 `from_mappable` 的 matplotlib 缺省值。第七批：返回 ColorbarHandle
    /// （mpl 方向——链式 set_label/set_ticks/remove）。
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (location=None, orientation=None, shrink=None, aspect=None,
        pad=None, fraction=None, label=None, extend=None, ticks=None, format=None))]
    pub fn enable_colorbar_ex(
        &mut self,
        py: Python<'_>,
        location: Option<String>,
        orientation: Option<String>,
        shrink: Option<f64>,
        aspect: Option<f64>,
        pad: Option<f64>,
        fraction: Option<f64>,
        label: Option<String>,
        extend: Option<String>,
        ticks: Option<Vec<f64>>,
        format: Option<Bound<'_, PyAny>>,
    ) -> PyResult<ColorbarHandle> {
        let (cmap, vmin, vmax, norm) = self
            .mappable
            .clone()
            .unwrap_or_else(|| ("viridis".to_string(), 0.0, 1.0, "linear".to_string()));
        let mut spec = ColorbarSpec::from_mappable(cmap, vmin, vmax, norm);

        // location 优先决定方向；仅给 orientation 时据其推导 location。
        match location.as_deref().map(|s| s.to_ascii_lowercase()) {
            Some(loc) if matches!(loc.as_str(), "left" | "right" | "top" | "bottom") => {
                spec.orientation = if matches!(loc.as_str(), "top" | "bottom") {
                    "horizontal".to_string()
                } else {
                    "vertical".to_string()
                };
                spec.location = loc;
            }
            _ => {
                if let Some(o) = orientation.as_deref().map(|s| s.to_ascii_lowercase())
                    && o == "horizontal"
                {
                    spec.orientation = "horizontal".to_string();
                    spec.location = "bottom".to_string();
                }
            }
        }
        if let Some(v) = shrink {
            spec.shrink = v.clamp(0.05, 1.0);
        }
        if let Some(v) = aspect
            && v > 0.0
        {
            spec.aspect = v;
        }
        if let Some(v) = pad
            && v >= 0.0
        {
            spec.pad = v;
        }
        if let Some(v) = fraction
            && v > 0.0
        {
            spec.fraction = v;
        }
        if let Some(l) = label {
            spec.label = l;
        }
        if let Some(e) = extend.map(|s| s.to_ascii_lowercase())
            && matches!(e.as_str(), "neither" | "both" | "min" | "max")
        {
            spec.extend = e;
        }
        spec.ticks = ticks.filter(|v| !v.is_empty());
        // 第十二批：format = 格式串或 callable/Formatter 实例（mpl format
        // ——Formatter.__call__(x) duck）——**enable 期预计算**：刻度序列 =
        // colorbar_tick_values（显式 ticks 优先；自动 = log decade/linear
        // nice_ticks——确定性）；callable(x) 逐刻度 → str → tick_labels
        // （渲染零 py 依赖——colorbar_ticks_labels + figure.rs 布局点优先
        // 消费）；非 str → pyo3 TypeError 传播（call1 不可调用——严格——
        // P0-10 先例）；Formatter pos 参不传（单参调用——子集记录）。
        if let Some(f) = &format {
            if let Ok(fmt_s) = f.extract::<String>() {
                spec.format = Some(fmt_s);
            } else {
                let tick_vals = crate::figure::axes_colorbar::colorbar_tick_values(&spec);
                let mut labels = Vec::with_capacity(tick_vals.len());
                for v in &tick_vals {
                    let r = f.call1((*v,))?;
                    labels
                        .push(r.extract::<String>().map_err(|_| {
                            PyTypeError::new_err("format callable must return str")
                        })?);
                }
                spec.tick_labels = Some(labels);
            }
        }
        self.colorbar = Some(spec);
        // 第七批：返回句柄（mpl Figure.colorbar 返回 Colorbar——parent =
        // Axes 引用；colorbar 每 Axes 单一故无需索引）。
        // 第十二批：PyResult（format callable call1/map_err ? —— 可失败性）。
        Ok(ColorbarHandle {
            parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
        })
    }

    /// mpl Axes.set_xlabel / set_ylabel：设置轴标签。
    ///
    /// 签名: set_xlabel(text, color=None, fontsize=None, family=None, loc=None)
    ///
    /// 参数:
    ///     text: 标签文本；fontsize: 字号；color: 颜色
    ///     family: 字体族（"sans-serif"、"monospace"、具体字体名）
    ///     loc: 对齐 'left'、'center'、'right'
    ///
    /// 示例:
    ///     >>> ax.set_xlabel("时间 (s)", fontsize=12, color="black")
    ///     >>> ax.set_ylabel("幅度 (dB)")
    #[pyo3(signature = (text, color=None, fontsize=None, family=None, loc=None, fontweight=None, fontstyle=None, variant=None))]
    pub fn set_xlabel(
        &mut self,
        py: Python<'_>,
        text: String,
        color: Option<String>,
        fontsize: Option<f64>,
        family: Option<String>,
        loc: Option<String>,
        fontweight: Option<String>,
        fontstyle: Option<String>,
        variant: Option<String>,
    ) -> PyResult<()> {
        // 字体样式 kwargs 校验（mpl ValueError 语义——无效值硬断点消除；
        // 渲染按 normal 字体槽——无 bold/italic 变体，既有子集记录）
        validate_font_style_kwargs(
            fontweight.as_deref(),
            fontstyle.as_deref(),
            variant.as_deref(),
        )?;
        self.xlabel = text;
        if let Some(fs) = fontsize {
            self.xlabel_fontsize = fs;
        }
        if let Some(c) = color {
            self.xlabel_color = parse_color(&c, 0).unwrap_or(RgbColor(0, 0, 0));
        }
        self.xlabel_family = resolve_and_register_family(py, family);
        if let Some(l) = loc {
            self.xlabel_loc = l;
        }
        // 存储（渲染消费待字体变体基础设施——子集记录）
        self.xlabel_fontweight = fontweight;
        self.xlabel_fontstyle = fontstyle;
        self.xlabel_variant = variant;
        Ok(())
    }

    /// mpl Axes.set_ylabel：设置 y 轴标签（与 set_xlabel 对称）。
    ///
    /// 示例:
    ///     >>> ax.set_ylabel("幅度 (dB)", fontsize=12)
    #[pyo3(signature = (text, color=None, fontsize=None, family=None, loc=None, fontweight=None, fontstyle=None, variant=None))]
    pub fn set_ylabel(
        &mut self,
        py: Python<'_>,
        text: String,
        color: Option<String>,
        fontsize: Option<f64>,
        family: Option<String>,
        loc: Option<String>,
        fontweight: Option<String>,
        fontstyle: Option<String>,
        variant: Option<String>,
    ) -> PyResult<()> {
        validate_font_style_kwargs(
            fontweight.as_deref(),
            fontstyle.as_deref(),
            variant.as_deref(),
        )?;
        self.ylabel = text;
        if let Some(fs) = fontsize {
            self.ylabel_fontsize = fs;
        }
        if let Some(c) = color {
            self.ylabel_color = parse_color(&c, 0).unwrap_or(RgbColor(0, 0, 0));
        }
        self.ylabel_family = resolve_and_register_family(py, family);
        if let Some(l) = loc {
            self.ylabel_loc = l;
        }
        self.ylabel_fontweight = fontweight;
        self.ylabel_fontstyle = fontstyle;
        self.ylabel_variant = variant;
        Ok(())
    }

    /// mpl Axes.set_title（第十批扩参 2026-12-06）：fontdict（dict 键提取
    /// fontsize/color/family——fontweight/fontstyle 忽略（字体基础设施限制
    /// ——P0-3 同记录）；update 次序从 mpl（default < fontdict < kwargs——
    /// 平铺参数 ≈ kwargs 优先级最高 → fontdict 块先、平铺块后）+ y（axes
    /// fraction——mpl 默认 1.0 = 轴顶；None = title_y None → draw_title
    /// 用 y_max 现状）。返回仍 ()——mpl 返回 Text——title 无元素模型不能
    /// 返 TextHandle（记录）。
    ///
    /// 签名: set_title(text, color=None, fontsize=None, family=None, loc=None,
    ///     pad=None, fontdict=None, y=None)
    ///
    /// 示例:
    ///     >>> ax.set_title("频响曲线", fontsize=14, loc="center")
    ///     >>> ax.set_title("局部放大", y=0.85)  # 标题下移（axes fraction）
    #[pyo3(signature = (text, color=None, fontsize=None, family=None, loc=None, pad=None, fontdict=None, y=None, fontweight=None, fontstyle=None, variant=None))]
    pub fn set_title(
        &mut self,
        py: Python<'_>,
        text: String,
        color: Option<String>,
        fontsize: Option<f64>,
        family: Option<String>,
        loc: Option<String>,
        pad: Option<f64>,
        fontdict: Option<Bound<'_, PyAny>>,
        y: Option<f64>,
        fontweight: Option<String>,
        fontstyle: Option<String>,
        variant: Option<String>,
    ) -> PyResult<()> {
        // 字体样式 kwargs 校验（mpl ValueError 语义——无效值硬断点消除；
        // 渲染按 normal 字体槽——无 bold/italic 变体，既有子集记录）
        validate_font_style_kwargs(
            fontweight.as_deref(),
            fontstyle.as_deref(),
            variant.as_deref(),
        )?;
        self.title = text;
        // 第十批：fontdict（先于平铺参数——mpl update 次序：fontdict <
        // kwargs——平铺 None 时 fontdict 值保留）。字体样式键同序消费。
        if let Some(fd) = &fontdict
            && let Ok(fd_dict) = fd.cast::<PyDict>()
        {
            if let Some(fs) = fd_dict
                .get_item("fontsize")
                .ok()
                .flatten()
                .and_then(|v| v.extract::<f64>().ok())
            {
                self.title_fontsize = fs;
            }
            if let Some(c) = fd_dict
                .get_item("color")
                .ok()
                .flatten()
                .and_then(|v| v.extract::<String>().ok())
            {
                self.title_color = parse_color(&c, 0).unwrap_or(RgbColor(0, 0, 0));
            }
            if let Some(f) = fd_dict
                .get_item("family")
                .ok()
                .flatten()
                .and_then(|v| v.extract::<String>().ok())
            {
                self.title_family = resolve_and_register_family(py, Some(f));
            }
            // fontdict 字体样式键（2026-12-13——fontweight/fontstyle/variant；
            // str 化提取——mpl fontdict 值可为 str 或数字）
            for (key, slot) in [
                ("fontweight", &mut self.title_fontweight),
                ("fontstyle", &mut self.title_fontstyle),
                ("variant", &mut self.title_variant),
            ] {
                if let Some(v) = fd_dict
                    .get_item(key)
                    .ok()
                    .flatten()
                    .and_then(|v| v.extract::<String>().ok())
                {
                    *slot = Some(v);
                }
            }
        }
        if let Some(fs) = fontsize {
            self.title_fontsize = fs;
        }
        if let Some(c) = color {
            self.title_color = parse_color(&c, 0).unwrap_or(RgbColor(0, 0, 0));
        }
        // 第十批修复：family 改 if-let（此前无条件赋值——family=None 会
        // 清除 fontdict/默认族——mpl 语义：未给定不触碰；平铺优先级与此
        // 一致）。
        if let Some(f) = family {
            self.title_family = resolve_and_register_family(py, Some(f));
        }
        if let Some(l) = loc {
            self.title_loc = l;
        }
        if let Some(p) = pad {
            self.title_pad = p;
        }
        // 第十批：y（axes fraction——mpl y 默认 1.0 = 轴顶；_autotitlepos
        // 抑制机制无对应——忽略记录）。
        if let Some(yv) = y {
            self.title_y = Some(yv);
        }
        // 平铺字体样式 kwargs（fontdict < kwargs 次序——平铺覆盖 fontdict）
        if let Some(w) = fontweight {
            self.title_fontweight = Some(w);
        }
        if let Some(s) = fontstyle {
            self.title_fontstyle = Some(s);
        }
        if let Some(v) = variant {
            self.title_variant = Some(v);
        }
        Ok(())
    }

    #[doc = "返回坐标轴标题"]
    fn get_title(&self) -> &str {
        &self.title
    }

    /// mpl Axes.get_xlabel（_base.py:3677）：mpl 返回 x 轴标签 Text 对象
    /// （常接 .get_text()）；子集：rsplotlib 标签为字符串字段——直接返回
    /// 字符串（Text 对象方法未接线，记录于 API_GAP_ANALYSIS）。
    pub fn get_xlabel(&self) -> &str {
        &self.xlabel
    }

    /// mpl Axes.get_ylabel（与 get_xlabel 对称；_base.py:3945）。
    pub fn get_ylabel(&self) -> &str {
        &self.ylabel
    }

    /// mpl Axes.legend：在轴上放置图例。
    ///
    /// 签名: legend(loc="best", facecolor=None, framealpha=None, edgecolor=None,
    ///     fontsize=None, ncol=None, frameon=None, shadow=None, title=None,
    ///     title_fontsize=None, labelcolor=None, borderpad=None, labelspacing=None,
    ///     handlelength=None, handletextpad=None, columnspacing=None)
    ///
    /// 参数:
    ///     loc: 位置 'best'、'upper right'、'lower left'、'center' 等
    ///     ncol: 图例列数；fontsize: 字号；title: 图例标题
    ///     frameon: 是否显示边框；facecolor/edgecolor/framealpha: 框样式
    ///     labelspacing/handlelength/handletextpad/columnspacing: 间距微调
    ///
    /// 示例:
    ///     >>> ax.plot(x, y, label="正弦")
    ///     >>> ax.legend(loc="upper right", ncol=2, frameon=False, title="图例")
    #[pyo3(signature = (loc="best", facecolor=None, framealpha=None, edgecolor=None, fontsize=None, ncol=None, frameon=None, shadow=None, title=None, title_fontsize=None, labelcolor=None, borderpad=None, labelspacing=None, handlelength=None, handletextpad=None, columnspacing=None, bbox_to_anchor=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn legend(
        &mut self,
        loc: &str,
        facecolor: Option<String>,
        framealpha: Option<f64>,
        edgecolor: Option<String>,
        fontsize: Option<f64>,
        ncol: Option<usize>,
        frameon: Option<bool>,
        shadow: Option<bool>,
        title: Option<String>,
        title_fontsize: Option<f64>,
        labelcolor: Option<String>,
        borderpad: Option<f64>,
        labelspacing: Option<f64>,
        handlelength: Option<f64>,
        handletextpad: Option<f64>,
        columnspacing: Option<f64>,
        bbox_to_anchor: Option<(f64, f64)>,
    ) {
        self.legend_loc = Some(loc.to_string());
        if facecolor.is_some() {
            self.legend_facecolor = facecolor;
        }
        if framealpha.is_some() {
            self.legend_framealpha = framealpha;
        }
        if edgecolor.is_some() {
            self.legend_edgecolor = edgecolor;
        }
        if fontsize.is_some() {
            self.legend_fontsize = fontsize;
        }
        if ncol.is_some() {
            self.legend_ncol = ncol;
        }
        if frameon.is_some() {
            self.legend_frameon = frameon;
        }
        if shadow.is_some() {
            self.legend_shadow = shadow;
        }
        if title.is_some() {
            self.legend_title = title;
        }
        if title_fontsize.is_some() {
            self.legend_title_fontsize = title_fontsize;
        }
        if labelcolor.is_some() {
            self.legend_labelcolor = labelcolor;
        }
        if borderpad.is_some() {
            self.legend_borderpad = borderpad;
        }
        if labelspacing.is_some() {
            self.legend_labelspacing = labelspacing;
        }
        if handlelength.is_some() {
            self.legend_handlelength = handlelength;
        }
        if handletextpad.is_some() {
            self.legend_handletextpad = handletextpad;
        }
        if columnspacing.is_some() {
            self.legend_columnspacing = columnspacing;
        }
        if bbox_to_anchor.is_some() {
            self.legend_bbox_to_anchor = bbox_to_anchor;
        }
    }

    #[pyo3(signature = (cell_text=None, col_widths=None, row_labels=None, col_labels=None, row_colors=None, loc="bottom"))]
    /// mpl Axes.table：在轴下方（或指定位置）绘制表格。
    ///
    /// 参数:
    ///     cell_text: 单元格文本（行×列嵌套序列）
    ///     col_widths: 各列相对宽度；row_labels/col_labels: 行/列表头
    ///     row_colors: 行底色序列；loc: 表格位置 'bottom' 等
    ///
    /// 示例:
    ///     >>> ax.table(cell_text=[["1.0", "2.0"], ["3.0", "4.0"]],
    ///     ...          row_labels=["行A", "行B"], col_labels=["列1", "列2"])
    pub fn table(
        &mut self,
        cell_text: Option<Vec<Vec<String>>>,
        col_widths: Option<Vec<f64>>,
        row_labels: Option<Vec<String>>,
        col_labels: Option<Vec<String>>,
        row_colors: Option<Vec<String>>,
        loc: &str,
    ) -> PyResult<()> {
        self.table = Some(TableSpec {
            cell_text: cell_text.unwrap_or_default(),
            col_widths: col_widths.unwrap_or_default(),
            row_labels: row_labels.unwrap_or_default(),
            col_labels: col_labels.unwrap_or_default(),
            row_colors: row_colors.unwrap_or_default(),
            loc: loc.to_string(),
            fontsize: 10.0,
        });
        Ok(())
    }

    /// 用显式的 (label, color, linestyle, marker, linewidth) 条目替换图例内容并显示。
    /// 供 Python 端 `ax.legend(handles, labels)` 使用：从 handles 取样式、labels 取文本。
    #[pyo3(signature = (entries, loc="best", facecolor=None, framealpha=None, edgecolor=None, fontsize=None, frameon=None, shadow=None, title=None, title_fontsize=None, labelcolor=None, borderpad=None, labelspacing=None, handlelength=None, handletextpad=None, columnspacing=None, ncol=None, bbox_to_anchor=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn set_legend_entries(
        &mut self,
        entries: Vec<(String, String, String, Option<String>, f64, f64)>,
        loc: &str,
        facecolor: Option<String>,
        framealpha: Option<f64>,
        edgecolor: Option<String>,
        fontsize: Option<f64>,
        frameon: Option<bool>,
        shadow: Option<bool>,
        title: Option<String>,
        title_fontsize: Option<f64>,
        labelcolor: Option<String>,
        borderpad: Option<f64>,
        labelspacing: Option<f64>,
        handlelength: Option<f64>,
        handletextpad: Option<f64>,
        columnspacing: Option<f64>,
        ncol: Option<usize>,
        bbox_to_anchor: Option<(f64, f64)>,
    ) {
        self.legend_labels = entries
            .into_iter()
            .map(|(label, color, linestyle, marker, linewidth, alpha)| {
                let rgb = parse_color(&color, 0).unwrap_or(RgbColor(0, 0, 0));
                (label, rgb, linestyle, marker, linewidth, alpha)
            })
            .collect();
        self.legend_loc = Some(loc.to_string());
        if facecolor.is_some() {
            self.legend_facecolor = facecolor;
        }
        if framealpha.is_some() {
            self.legend_framealpha = framealpha;
        }
        if edgecolor.is_some() {
            self.legend_edgecolor = edgecolor;
        }
        if fontsize.is_some() {
            self.legend_fontsize = fontsize;
        }
        if frameon.is_some() {
            self.legend_frameon = frameon;
        }
        if shadow.is_some() {
            self.legend_shadow = shadow;
        }
        if title.is_some() {
            self.legend_title = title;
        }
        if title_fontsize.is_some() {
            self.legend_title_fontsize = title_fontsize;
        }
        if labelcolor.is_some() {
            self.legend_labelcolor = labelcolor;
        }
        if borderpad.is_some() {
            self.legend_borderpad = borderpad;
        }
        if labelspacing.is_some() {
            self.legend_labelspacing = labelspacing;
        }
        if handlelength.is_some() {
            self.legend_handlelength = handlelength;
        }
        if handletextpad.is_some() {
            self.legend_handletextpad = handletextpad;
        }
        if columnspacing.is_some() {
            self.legend_columnspacing = columnspacing;
        }
        if ncol.is_some() {
            self.legend_ncol = ncol;
        }
        if bbox_to_anchor.is_some() {
            self.legend_bbox_to_anchor = bbox_to_anchor;
        }
    }

    /// 当前图例条目 (label, color_hex, linestyle, marker, linewidth, alpha) 列表
    /// ——get_legend_handles_labels 的数据源，与 set_legend_entries 输入形态一致。
    #[pyo3(signature = ())]
    pub fn get_legend_entries(&self) -> Vec<(String, String, String, Option<String>, f64, f64)> {
        self.legend_labels
            .iter()
            .map(|(label, color, ls, marker, lw, alpha)| {
                (
                    label.clone(),
                    format!("#{:02x}{:02x}{:02x}", color.0, color.1, color.2),
                    ls.clone(),
                    marker.clone(),
                    *lw,
                    *alpha,
                )
            })
            .collect()
    }

    #[pyo3(signature = (_v=None))]
    /// mpl Axes.axis：读取或设置轴显隐状态。
    ///
    /// 示例:
    ///     >>> ax.axis("off")     # 隐藏坐标轴（图片显示常用）
    ///     >>> ax.axis("on")
    ///     >>> print(ax.axis())   # 读取当前 (xmin, xmax, ymin, ymax)
    pub fn axis(&mut self, _v: Option<String>) {
        if let Some(v) = _v {
            match v.as_str() {
                "off" => self._axis_off(),
                "on" => {
                    self.spine_top = true;
                    self.spine_bottom = true;
                    self.spine_left = true;
                    self.spine_right = true;
                    self.tick_bottom = true;
                    self.tick_top = true;
                    self.tick_left = true;
                    self.tick_right = true;
                    self.label_bottom = true;
                    self.label_top = true;
                    self.label_left = true;
                    self.label_right = true;
                }
                _ => {}
            }
        }
    }

    /// mpl Axes.grid（第十批扩参 2026-12-06）：which（mpl grid@_base.py:
    /// 3405 默认 'major'——'minor'/'both' → 启用 minor 网格（镜像
    /// minorticks_on——mesh per-axis 派生 axes_mesh:213/225 双向开启）；
    /// None/'major' → 不触碰 minor 状态（零变化默认）；major 抑制/minor
    /// 样式字段（minor_grid_color 等独立）未接线——子集记录；无效值静默
    /// 忽略（宽松——记录）。
    ///
    /// 签名: grid(visible=None, c=None, ls=None, lw=None, axis=None, which=None,
    ///     linestyle=None, alpha=None)
    ///
    /// 2026-12-18 扩参（vswr_analyze.py grid(True, linestyle=':', alpha=0.6)
    /// 断点）：linestyle = mpl 名（优先于 rsplotlib 别名 ls——两者同语义）；
    /// alpha = 网格线透明度（0-1，渲染期 grid_alpha 消费——draw_grid_lines
    /// mix 路径；主/副网格共用单一字段——per-which alpha 区分子集记录）。
    ///
    /// 示例:
    ///     >>> ax.grid(True, ls="--", lw=0.5, axis="y")  # 仅 y 向网格
    ///     >>> ax.grid(True, which="both")               # 含 minor 网格
    ///     >>> ax.grid(True, linestyle=":", alpha=0.6)   # mpl 命名
    #[pyo3(signature = (visible=None, c=None, ls=None, lw=None, axis=None, which=None, linestyle=None, alpha=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn grid(
        &mut self,
        visible: Option<bool>,
        c: Option<String>,
        ls: Option<String>,
        lw: Option<f64>,
        axis: Option<String>,
        which: Option<String>,
        linestyle: Option<String>,
        alpha: Option<f64>,
    ) {
        self.grid_visible = visible.unwrap_or(true);
        if let Some(a) = axis {
            self.grid_axis = a;
        }
        if c.is_some() || lw.is_some() || ls.is_some() || linestyle.is_some() || alpha.is_some() {
            self.grid_color = c;
            self.grid_linewidth = lw;
            // mpl 名 linestyle 优先于 rsplotlib 别名 ls（同语义两命名）
            self.grid_linestyle = linestyle.or(ls);
            self.grid_alpha = alpha;
        }
        // 第十批：which——'minor'/'both' → minor 网格启用（镜像
        // minorticks_on 的 minor_grid_visible 设置——mesh 派生双向开启）。
        if let Some(w) = which {
            let wl = w.to_ascii_lowercase();
            if wl == "minor" || wl == "both" {
                self.minor_grid_visible = true;
            }
        }
    }

    /// mpl Axes.set_xlim：设置 x 轴显示范围（set_ylim 对称）。
    ///
    /// 签名: set_xlim(left=None, right=None) 或 set_xlim(l, r)；
    ///     get_xlim() 返回当前 (left, right)。
    ///
    /// 示例:
    ///     >>> ax.set_xlim(0, 10)          # 等价 set_xlim(left=0, right=10)
    ///     >>> lo, hi = ax.get_xlim()
    #[pyo3(signature = (left=None, right=None, _auto=None, xmin=None, xmax=None, emit=true, auto=None))]
    pub fn set_xlim(
        &mut self,
        left: Option<f64>,
        right: Option<f64>,
        _auto: Option<bool>,
        xmin: Option<f64>,
        xmax: Option<f64>,
        emit: bool,
        auto: Option<bool>,
    ) {
        let lo = left.or(xmin);
        let hi = right.or(xmax);
        if let (Some(lo), Some(hi)) = (lo, hi) {
            self.xlim = Some((lo, hi));
        }
        let _ = (emit, auto);
    }

    /// 反转 x 轴方向（matplotlib 兼容）
    pub fn invert_xaxis(&mut self) {
        self.x_axis_inverted = !self.x_axis_inverted;
    }

    /// 反转 y 轴方向（matplotlib 兼容）
    pub fn invert_yaxis(&mut self) {
        self.y_axis_inverted = !self.y_axis_inverted;
    }

    /// 获取 x 轴范围
    pub fn get_xlim(&self) -> PyResult<(f64, f64)> {
        match self.xlim {
            Some((lo, hi)) => Ok((lo, hi)),
            None => {
                let ((x_min, x_max), _) = self.compute_bounds();
                Ok((x_min, x_max))
            }
        }
    }

    /// 获取 y 轴范围
    pub fn get_ylim(&self) -> PyResult<(f64, f64)> {
        match self.ylim {
            Some((lo, hi)) => Ok((lo, hi)),
            None => {
                let (_, (y_min, y_max)) = self.compute_bounds();
                Ok((y_min, y_max))
            }
        }
    }

    /// mpl Axes.get_xscale：返回尺度名（'linear'/'log'/'symlog'，P0-14 补齐）
    pub fn get_xscale(&self) -> &'static str {
        self.xscale.name()
    }

    pub fn get_yscale(&self) -> &'static str {
        self.yscale.name()
    }

    /// 设置或查询自动缩放边距（mpl Axes.margins 完整兼容语义，#18——2026-12-05）。
    ///
    /// - 无参数：返回 (xmargin, ymargin)，不修改任何值（getter 模式）
    /// - 单个位置参数：同时设置 x/y 双轴；两个位置参数：依次设置 x/y
    /// - 关键字 x=/y=：设置单轴；位置与关键字混用抛 TypeError（mpl 一致）
    /// - margin 必须大于 -0.5，否则 ValueError（mpl set_xmargin/set_ymargin 校验一致）
    /// - tight 仅接受不生效（rsplotlib 自动缩放为边距占比惰性计算，无刻度对齐
    ///   padding 机制，tight=True 恒为实际语义）
    /// - 显式 set_xlim/set_ylim 优先；负值向内收缩（zoom in）
    #[pyo3(signature = (*margins, x=None, y=None, tight=None))]
    pub fn margins(
        &mut self,
        margins: Vec<f64>,
        x: Option<f64>,
        y: Option<f64>,
        tight: Option<bool>,
    ) -> PyResult<Option<(f64, f64)>> {
        let _ = tight; // 仅接受不生效（见 doc）
        let mut x = x;
        let mut y = y;
        if !margins.is_empty() && (x.is_some() || y.is_some()) {
            return Err(pyo3::exceptions::PyTypeError::new_err(
                "Cannot pass both positional and keyword arguments for x and/or y.",
            ));
        }
        match margins.len() {
            0 => {}
            1 => {
                x = Some(margins[0]);
                y = Some(margins[0]);
            }
            2 => {
                x = Some(margins[0]);
                y = Some(margins[1]);
            }
            _ => {
                return Err(pyo3::exceptions::PyTypeError::new_err(
                    "Must pass a single positional argument for all margins, or one for each margin (x, y).",
                ));
            }
        }
        if x.is_none() && y.is_none() {
            // 查询模式：返回当前边距（mpl 一致；setter 模式返回 None）
            return Ok(Some((self.xmargin, self.ymargin)));
        }
        if let Some(m) = x {
            if m <= -0.5 {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "margin must be greater than -0.5",
                ));
            }
            self.xmargin = m;
        }
        if let Some(m) = y {
            if m <= -0.5 {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "margin must be greater than -0.5",
                ));
            }
            self.ymargin = m;
        }
        Ok(None)
    }

    /// 获取投影类型（matplotlib 兼容）
    pub fn get_projection(&self) -> PyResult<String> {
        Ok(self.projection.clone())
    }

    /// mpl Axes.set_ylim：设置 y 轴显示范围（与 set_xlim 对称）。
    ///
    /// 示例:
    ///     >>> ax.set_ylim(-1, 1)          # 等价 set_ylim(bottom=-1, top=1)
    ///     >>> lo, hi = ax.get_ylim()
    #[pyo3(signature = (bottom=None, top=None, emit=true, auto=None))]
    pub fn set_ylim(
        &mut self,
        bottom: Option<f64>,
        top: Option<f64>,
        emit: bool,
        auto: Option<bool>,
    ) {
        if let (Some(lo), Some(hi)) = (bottom, top) {
            self.ylim = Some((lo, hi));
        }
        let _ = (emit, auto);
    }

    #[doc = "在指定位置绘制文本\n\n参数:\n    x: x 坐标\n    y: y 坐标\n    text: 文本内容\n    fontsize: 字体大小 (可选)\n    color/c: 颜色 (可选)\n    family: 字体族 (可选)\n    ha: 水平对齐方式 (可选)\n    va: 垂直对齐方式 (可选)\n    rotation: 旋转角度 (可选)\n    dx: 水平像素偏移 (可选)\n    dy: 垂直像素偏移 (可选)\n    bbox: 文本背景框参数 (可选)\n    path_effects: 路径效果列表 (2026-12-30 P2.9——mpl patheffects 语义子集；\n        [withStroke(linewidth, foreground), withShadow(dx, dy, alpha)] 形态的\n        字典列表；None = 无效果)"]
    #[pyo3(signature = (x, y, text, fontsize=None, color=None, c=None, family=None, ha=None, va=None, rotation=None, dx=None, dy=None, bbox=None, fontweight=None, fontstyle=None, variant=None, path_effects=None))]
    pub fn text(
        &mut self,
        py: Python<'_>,
        x: f64,
        y: f64,
        text: Bound<'_, PyAny>,
        fontsize: Option<f64>,
        color: Option<String>,
        c: Option<String>,
        family: Option<String>,
        ha: Option<String>,
        va: Option<String>,
        rotation: Option<f64>,
        dx: Option<f64>,
        dy: Option<f64>,
        bbox: Option<Bound<'_, PyAny>>,
        fontweight: Option<String>,
        fontstyle: Option<String>,
        variant: Option<String>,
        path_effects: Option<Bound<'_, PyAny>>,
    ) -> PyResult<Py<Text>> {
        // 字体样式 kwargs 校验（与 set_title 族同款语义——2026-12-13 统一：
        // 此前 text 路径 fontweight 被补丁层告警忽略，行为不一致——显式接受）
        validate_font_style_kwargs(
            fontweight.as_deref(),
            fontstyle.as_deref(),
            variant.as_deref(),
        )?;
        let color = c.or(color);
        let text_str: String = text
            .extract::<String>()
            .unwrap_or_else(|_| text.str().map(|s| s.to_string()).unwrap_or_default());
        // P0-7：text.color override（mpl Text 默认色回退语义）；
        // 优先级：显式 color > override > 'black'
        let col = parse_color(
            &color
                .or_else(|| crate::utils::style::style_override_str("text.color"))
                .unwrap_or_else(|| "black".to_string()),
            0,
        )
        .unwrap_or(RgbColor(0, 0, 0));

        // P0-3 子集补齐：解析提为 parse_bbox_props（与 Text.set_bbox 共用）
        let bbox_val = bbox.map(|bbox_obj| parse_bbox_props(&bbox_obj));

        let font_family = family.and_then(|family_name| {
            if let Ok(resolver_mod) = py.import("rsplotlib.utils._font_resolver")
                && let Ok(path_obj) =
                    resolver_mod.call_method1("resolve_font_path", (&family_name,))
                && let Ok(Some(path)) = path_obj.extract::<Option<String>>()
                && let Ok(font_data) = std::fs::read(&path)
            {
                let font_ref: &'static [u8] = Box::leak(font_data.into_boxed_slice());
                let _ = plotters::style::register_font(&family_name, FontStyle::Normal, font_ref);
                crate::utils::glyph_cache::register_ab_glyph(
                    &family_name,
                    FontStyle::Normal,
                    font_ref,
                );
                return Some(family_name);
            }
            None
        });
        // 2026-12-30 P2.9：path_effects 解析（mpl patheffects 语义子集——
        // Python 侧 [withStroke(...), withShadow(...)] 字典列表 → PathEffects）。
        // None/空列表 = 无效果（渲染臂零开销跳过）。
        let effects_val = path_effects.as_ref().and_then(|pe| parse_path_effects(pe));

        self.z_orders.push(3); // zorder 默认（Text——mpl 类别映射）
        self.elements.push(PlotElement::Text {
            x,
            y,
            text: text_str,
            // P0-7：font.size override（显式 > override > mpl 默认 10.0——
            // 此前 12×1.1=13.2，2026-12-05 依决策 D3 修正）
            fontsize: fontsize
                .or_else(|| crate::utils::style::style_override_f64("font.size"))
                .unwrap_or(10.0),
            color: col,
            font_family,
            // 2026-12-19：fontweight 显式加粗链路（None/'normal' = 不加粗）
            font_weight: fontweight,
            ha: ha.unwrap_or_else(|| "left".to_string()),
            va: va.unwrap_or_else(|| "center".to_string()),
            rotation: rotation.unwrap_or(0.0),
            dx: dx.unwrap_or(0.0),
            dy: dy.unwrap_or(0.0),
            bbox: bbox_val,
            visible: true,
            effects: effects_val,
            // P1.3：transform 默认 None（set_transform 后置设置——创建期无变换）
            transform: None,
            // 裁剪开关默认 true（mpl Artist.set_clip_on 默认——数据裁剪到轴范围）
            clip_on: true,
            clip_path: None, // 自定义裁剪路径默认 None（set_clip_path 后置设置）
        });
        // P0-3（2026-12-05）：返回 Text 句柄（mpl ax.text 兼容；parent+index 模式同 Line2D）
        let index = self.elements.len() - 1;
        let handle = Text {
            parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
            index,
        };
        Py::new(py, handle)
    }

    /// P0-12（2026-12-05）：添加数据 Patch——Python 侧 add_patch 消费
    /// （Rectangle/Circle/Ellipse/Polygon 预计算顶点；plotters Polygon 填充 + 逐边描边）。
    ///
    /// 参数:
    ///     vertices: 顶点序列 [(x, y), ...]（数据坐标）
    ///     closed: 是否闭合（填充自动闭合；描边按此闭合回起点）
    ///     face: 填充色（'none'/空白 = 不填充；fill=True 且未指定 = mpl 'auto' 默认循环色）
    ///     edge: 描边色（'none'/空白/未指定 = 不描边，mpl Patch._edge_default=False）
    ///     fill: 是否填充（mpl fill 参数，默认 True）
    ///     linewidth: 描边宽度（points，默认 1.0 = mpl lines.linewidth）
    ///     alpha: 透明度（0-1，自动 clamp）
    ///     linestyle: 描边线型（2026-12-19 item 5——mpl Patch linestyle；'--'/':'
    ///         /'-.' 虚线/点线，'-' / None = 实线）
    ///     hatch: 填充 hatch 图案（2026-12-30 P2.9——mpl Patch hatch；'/'/'\'/'|'/'-'/
    ///         '+'/'x'/'*'/'.'/'o'/'O' 及组合如 'xx//'；None/空 = 无 hatch。渲染臂
    ///         parse_hatch_pattern 解析为平行线索引集多边形裁剪后逐线绘制）
    #[pyo3(signature = (vertices, closed=true, face=None, edge=None, fill=true, linewidth=1.0, alpha=1.0, linestyle=None, hatch=None))]
    pub fn add_patch_data(
        &mut self,
        vertices: Vec<(f64, f64)>,
        closed: bool,
        face: Option<String>,
        edge: Option<String>,
        fill: bool,
        linewidth: f64,
        alpha: f64,
        linestyle: Option<String>,
        hatch: Option<String>,
    ) {
        let idx = self.element_count;
        self.element_count += 1;
        let is_blank = |c: &str| c.trim().is_empty() || c.trim().eq_ignore_ascii_case("none");
        // mpl Patch fill 语义（2026-12-19 修复——vswr_analyze.py Circle(fill=False)
        // 红盘遮罩断点）：fill=False → 一律不填充（face 显式色亦忽略，仅描边按
        // edge）；此前 face 显式给定即填充——fill 标志被 face.is_none() 分支吞掉。
        let face_rgb = if !fill {
            None
        } else {
            face.as_deref()
                .filter(|c| !is_blank(c))
                .map(|c| parse_color(c, idx).unwrap_or(RgbColor(0, 0, 0)))
                // mpl 'auto' 语义：fill=True 且未显式指定填充色 → 默认循环色
                .or_else(|| Some(crate::core::colors::default_color(idx)))
        };
        let edge_rgb = edge
            .as_deref()
            .filter(|c| !is_blank(c))
            .map(|c| parse_color(c, idx).unwrap_or(RgbColor(0, 0, 0)));
        self.z_orders.push(1); // zorder 默认（Patch——mpl 类别映射）
        self.elements.push(PlotElement::Patch {
            vertices,
            closed,
            face: face_rgb,
            edge: edge_rgb,
            linewidth,
            alpha: alpha.clamp(0.0, 1.0),
            linestyle: linestyle.unwrap_or_else(|| "-".to_string()),
            hatch: hatch.unwrap_or_default(),
            clip_on: true,
            clip_path: None, // 自定义裁剪路径默认 None（set_clip_path 后置设置）
        });
    }

    /// 批量多边形入口：一次跨边界调用 push N 个 Patch 元素（quiver/hexbin
    /// 性能——消除逐多边形 N 次 add_patch_data 的调用开销）。facecolors
    /// 逐多边形循环取色（n-or-1 广播）；None → add_patch_data 内部默认循环色。
    #[pyo3(signature = (polygons, closed=true, facecolors=None, edge=None, fill=true, linewidth=0.0, alpha=1.0, linestyle=None))]
    pub fn add_patch_batch(
        &mut self,
        polygons: Vec<Vec<(f64, f64)>>,
        closed: bool,
        facecolors: Option<Vec<String>>,
        edge: Option<String>,
        fill: bool,
        linewidth: f64,
        alpha: f64,
        linestyle: Option<String>,
    ) {
        for (i, vertices) in polygons.into_iter().enumerate() {
            let face = facecolors.as_ref().and_then(|fc| {
                if fc.is_empty() {
                    None
                } else {
                    fc.get(i % fc.len()).cloned()
                }
            });
            self.add_patch_data(
                vertices,
                closed,
                face,
                edge.clone(),
                fill,
                linewidth,
                alpha,
                linestyle.clone(),
                None, // hatch：批量入口（quiver/hexbin）无 hatch 需求——恒 None
            );
        }
    }

    /// hexbin 分箱入口（性能——分箱归属计算全部 Rust 内完成，Python 层仅
    /// cmap 映色与批量渲染）：返回非空六边形的 (中心 x, 中心 y, 计数) 列表。
    /// 错列网格最近中心 = 六边形归属（与 mpl hexbin 分箱语义一致）。
    #[pyo3(signature = (x, y, xmin, xmax, ymin, ymax, gridsize=20))]
    pub fn hexbin_bins(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        xmin: f64,
        xmax: f64,
        ymin: f64,
        ymax: f64,
        gridsize: usize,
    ) -> PyResult<Vec<(f64, f64, f64)>> {
        if x.len() != y.len() || x.is_empty() {
            return Err(PyValueError::new_err(
                "hexbin: x and y must be equal non-empty length",
            ));
        }
        let _ = ymax; // 分箱仅用 ymin/dy（六边形高由 dx·√3 决定）——保留参数对称
        let gs = gridsize.max(1) as f64;
        let dx = ((xmax - xmin).max(1e-12) / gs) + 1e-9;
        let dy = dx * 3.0f64.sqrt();
        let mut counts: std::collections::HashMap<(i64, i64), u64> =
            std::collections::HashMap::new();
        for (px, py) in x.iter().zip(y.iter()) {
            let fx = (px - xmin) / dx;
            let fy = (py - ymin) / dy;
            let i0 = fx.round();
            let j0 = fy.round();
            let d0 = (fx - i0) * (fx - i0) + (fy - j0) * (fy - j0);
            let i1 = (fx - 0.5).round() + 0.5;
            let j1 = (fy - 0.5).round() + 0.5;
            let d1 = (fx - i1) * (fx - i1) + (fy - j1) * (fy - j1);
            let key = if d0 <= d1 {
                (i0 as i64, j0 as i64)
            } else {
                (i1 as i64, j1 as i64)
            };
            *counts.entry(key).or_insert(0) += 1;
        }
        Ok(counts
            .into_iter()
            .map(|((ci, cj), cnt)| (xmin + ci as f64 * dx, ymin + cj as f64 * dy, cnt as f64))
            .collect())
    }

    /// mpl Axes.streamplot 的 Rust 积分入口：RK2 双向积分 + 单元占用掩码
    /// （密度控制）+ 线段经 add_line_collection 批量 push——积分与掩码全部
    /// 在 Rust 内完成（消除原纯 Python 积分的性能子集），单次跨边界调用。
    #[pyo3(signature = (x, y, u, v, density=1.0, color=None, linewidth=None))]
    pub fn streamplot_lines(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        u: Vec<Vec<f64>>,
        v: Vec<Vec<f64>>,
        density: f64,
        color: Option<String>,
        linewidth: Option<f64>,
    ) -> PyResult<usize> {
        let nx = x.len();
        let ny = y.len();
        if nx < 2 || ny < 2 {
            return Err(PyValueError::new_err(
                "streamplot: grid must be at least 2x2",
            ));
        }
        let x0 = x[0];
        let x1 = x[nx - 1];
        let y0 = y[0];
        let y1 = y[ny - 1];
        let span_x = (x1 - x0).abs().max(f64::MIN_POSITIVE);
        let span_y = (y1 - y0).abs().max(f64::MIN_POSITIVE);
        let mask_n = ((30.0 * density).ceil()).max(2.0) as usize;
        let mcell_x = span_x / mask_n as f64;
        let mcell_y = span_y / mask_n as f64;
        let mut occupied: std::collections::HashSet<(usize, usize)> =
            std::collections::HashSet::new();
        let ds = span_x / (nx - 1).max(1) as f64 / 10.0;
        let max_steps = mask_n * 4;
        let vel = |px: f64, py: f64| -> Option<(f64, f64)> {
            if !(x0..=x1).contains(&px) || !(y0..=y1).contains(&py) {
                return None;
            }
            let fx = (px - x0) / span_x * (nx - 1) as f64;
            let fy = (py - y0) / span_y * (ny - 1) as f64;
            let i = (fx as usize).min(nx - 2);
            let j = (fy as usize).min(ny - 2);
            let tx = fx - i as f64;
            let ty = fy - j as f64;
            let su = (u[j][i] * (1.0 - tx) + u[j][i + 1] * tx) * (1.0 - ty)
                + (u[j + 1][i] * (1.0 - tx) + u[j + 1][i + 1] * tx) * ty;
            let sv = (v[j][i] * (1.0 - tx) + v[j][i + 1] * tx) * (1.0 - ty)
                + (v[j + 1][i] * (1.0 - tx) + v[j + 1][i + 1] * tx) * ty;
            Some((su, sv))
        };
        let cell_of = |px: f64, py: f64| -> (usize, usize) {
            (
                ((px - x0) / mcell_x)
                    .floor()
                    .clamp(0.0, (mask_n - 1) as f64) as usize,
                ((py - y0) / mcell_y)
                    .floor()
                    .clamp(0.0, (mask_n - 1) as f64) as usize,
            )
        };
        let lw = linewidth.unwrap_or(1.0);
        let mut segments: Vec<Vec<Vec<f64>>> = Vec::new();
        for mj in 0..mask_n {
            for mi in 0..mask_n {
                if occupied.contains(&(mi, mj)) {
                    continue;
                }
                let sx = x0 + (mi as f64 + 0.5) * mcell_x;
                let sy = y0 + (mj as f64 + 0.5) * mcell_y;
                if vel(sx, sy).is_none() {
                    continue;
                }
                occupied.insert((mi, mj));
                let mut pts: Vec<Vec<f64>> = vec![vec![sx, sy]];
                for direction in [1.0, -1.0] {
                    let mut px = sx;
                    let mut py = sy;
                    for _ in 0..max_steps {
                        let v0 = match vel(px, py) {
                            Some(vv) => vv,
                            None => break,
                        };
                        let sp = (v0.0 * v0.0 + v0.1 * v0.1).sqrt();
                        if sp < 1e-12 {
                            break;
                        }
                        let mx = px + v0.0 / sp * ds * 0.5 * direction;
                        let my = py + v0.1 / sp * ds * 0.5 * direction;
                        let v1 = match vel(mx, my) {
                            Some(vv) => vv,
                            None => break,
                        };
                        let sp1 = (v1.0 * v1.0 + v1.1 * v1.1).sqrt();
                        if sp1 < 1e-12 {
                            break;
                        }
                        px += v1.0 / sp1 * ds * direction;
                        py += v1.1 / sp1 * ds * direction;
                        let c = cell_of(px, py);
                        if occupied.contains(&c) {
                            break;
                        }
                        occupied.insert(c);
                        pts.push(vec![px, py]);
                    }
                }
                if pts.len() >= 2 {
                    for k in 0..pts.len() - 1 {
                        segments.push(vec![
                            vec![pts[k][0], pts[k][1]],
                            vec![pts[k + 1][0], pts[k + 1][1]],
                        ]);
                    }
                }
            }
        }
        let n_pushed = segments.len();
        if !segments.is_empty() {
            self.add_line_collection(
                segments,
                color.map(|c| vec![c]),
                Some(vec![lw]),
                Some("-".to_string()),
                None,
            )?;
        }
        Ok(n_pushed)
    }

    /// mpl Axes.axhline（第十批扩参 2026-12-06）：xmin/xmax = axes fraction
    /// 跨距（mpl axhline@749——get_yaxis_transform(which='grid') 语义——
    /// x 取 axes 分数、y 取数据；任一给定 → x_frac（缺省补 0.0/1.0——mpl
    /// 默认），渲染期 against bounds 解析（draw-time——limits 未定亦正确）；
    /// 两 None → 全幅参考线（现状零变化）。bounds 不变（fraction 与全幅
    /// 同语义——不参与 x 范围）。
    #[pyo3(signature = (y=None, color=None, linestyle=None, linewidth=None, xmin=None, xmax=None, alpha=None))]
    /// mpl Axes.axhline：水平参考线（横贯 x 轴全宽）。
    ///
    /// 2026-12-18 扩参（vswr_analyze.py axhline(alpha=0.5) 断点）：alpha =
    /// 线透明度（mpl **kwargs→Line2D alpha 子集——HLine.alpha 字段，渲染期
    /// draw_single_line_alpha mix 消费；hlines/vlines 同字段暂恒 1.0——子集记录）。
    ///
    /// 示例:
    ///     >>> ax.axhline(0, color="red", linestyle="--", linewidth=1)
    ///     >>> ax.axhline(0.5, xmin=0.2, xmax=0.8)  # 轴分数范围
    pub fn axhline(
        &mut self,
        y: Option<f64>,
        color: Option<String>,
        linestyle: Option<String>,
        linewidth: Option<f64>,
        xmin: Option<f64>,
        xmax: Option<f64>,
        alpha: Option<f64>,
    ) {
        let idx = self.element_count;
        self.element_count += 1;
        // 第十批：xmin/xmax axes fraction（任一给定 → x_frac——mpl 默认
        // 0.0/1.0 补齐；两 None → None = 全幅）。
        let x_frac = if xmin.is_some() || xmax.is_some() {
            Some((xmin.unwrap_or(0.0), xmax.unwrap_or(1.0)))
        } else {
            None
        };
        self.z_orders.push(2); // zorder 默认（HLine——mpl 类别映射）
        self.elements.push(PlotElement::HLine {
            y: y.unwrap_or(0.0),
            color: color.unwrap_or_default(),
            linestyle: linestyle.unwrap_or_else(|| "-".to_string()),
            linewidth: linewidth.unwrap_or(1.0),
            color_idx: idx,
            x_min: None,
            x_max: None,
            x_frac,
            alpha: alpha.unwrap_or(1.0).clamp(0.0, 1.0),
        });
    }

    /// mpl Axes.axvline（第十批扩参 2026-12-06）：ymin/ymax = axes fraction
    /// 跨距（同 axhline 对称——get_xaxis_transform 语义——y 取 axes 分数、
    /// x 取数据）。
    #[pyo3(signature = (x=None, color=None, linestyle=None, linewidth=None, ymin=None, ymax=None, alpha=None))]
    /// mpl Axes.axvline：垂直参考线（纵贯 y 轴全高）。
    ///
    /// 2026-12-18 扩参：alpha 同 axhline 对称（线透明度——VLine.alpha 字段）。
    ///
    /// 示例:
    ///     >>> ax.axvline(0, color="gray", linestyle=":")
    ///     >>> ax.axvline(2.5, ymin=0.1, ymax=0.9)
    pub fn axvline(
        &mut self,
        x: Option<f64>,
        color: Option<String>,
        linestyle: Option<String>,
        linewidth: Option<f64>,
        ymin: Option<f64>,
        ymax: Option<f64>,
        alpha: Option<f64>,
    ) {
        let idx = self.element_count;
        self.element_count += 1;
        // 第十批：ymin/ymax axes fraction（同 axhline 对称）。
        let y_frac = if ymin.is_some() || ymax.is_some() {
            Some((ymin.unwrap_or(0.0), ymax.unwrap_or(1.0)))
        } else {
            None
        };
        self.z_orders.push(2); // zorder 默认（VLine——mpl 类别映射）
        self.elements.push(PlotElement::VLine {
            x: x.unwrap_or(0.0),
            color: color.unwrap_or_default(),
            linestyle: linestyle.unwrap_or_else(|| "-".to_string()),
            linewidth: linewidth.unwrap_or(1.0),
            color_idx: idx,
            y_min: None,
            y_max: None,
            y_frac,
            alpha: alpha.unwrap_or(1.0).clamp(0.0, 1.0),
        });
    }

    /// 在指定 y 位置绘制多条水平线段（mpl Axes.hlines 语义：每个 y 一条
    /// 从 xmin 到 xmax 的线段，数据坐标；标量或序列广播）。未提供端点 →
    /// mpl 经典默认 0.0/1.0。axhline 支持 axes-fraction xmin/xmax（第十批
    /// ——x_frac 字段；hlines 自身端点仍数据坐标）。
    ///
    /// 示例:
    ///     >>> ax.hlines([1, 2, 3], 0, 10, color="green", linestyle="-")
    #[pyo3(signature = (y, xmin=None, xmax=None, color=None, linestyle=None, linewidth=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn hlines(
        &mut self,
        py: Python<'_>,
        y: Bound<'_, PyAny>,
        xmin: Option<Bound<'_, PyAny>>,
        xmax: Option<Bound<'_, PyAny>>,
        color: Option<String>,
        linestyle: Option<String>,
        linewidth: Option<f64>,
    ) -> PyResult<()> {
        let ys = py_to_vec_f64(&y)?;
        let n = ys.len();
        let x0s = parse_seg_endpoints(xmin.as_ref(), n, 0.0)?;
        let x1s = parse_seg_endpoints(xmax.as_ref(), n, 1.0)?;
        let color_s = color.unwrap_or_default();
        let ls_s = linestyle.unwrap_or_else(|| "-".to_string());
        let lw = linewidth.unwrap_or(1.0);
        for (i, &yv) in ys.iter().enumerate() {
            let idx = self.element_count;
            self.element_count += 1;
            self.z_orders.push(2); // zorder 默认（HLine——mpl 类别映射）
            self.elements.push(PlotElement::HLine {
                y: yv,
                color: color_s.clone(),
                linestyle: ls_s.clone(),
                linewidth: lw,
                color_idx: idx,
                x_min: Some(x0s[i]),
                x_max: Some(x1s[i]),
                x_frac: None,
                // hlines alpha= 参数接线顺延（字段已就位——axhline 先例模式）
                alpha: 1.0,
            });
        }
        let _ = py;
        Ok(())
    }

    /// 在指定 x 位置绘制多条垂直线段（mpl Axes.vlines 语义：每个 x 一条
    /// 从 ymin 到 ymax 的线段，数据坐标；标量或序列广播）。未提供端点 →
    /// mpl 经典默认 0.0/1.0。axvline 支持 axes-fraction ymin/ymax（第十批
    /// ——y_frac 字段；vlines 自身端点仍数据坐标）。
    ///
    /// 示例:
    ///     >>> ax.vlines([1, 2, 3], 0, 5, color="purple", linewidth=2)
    #[pyo3(signature = (x, ymin=None, ymax=None, color=None, linestyle=None, linewidth=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn vlines(
        &mut self,
        py: Python<'_>,
        x: Bound<'_, PyAny>,
        ymin: Option<Bound<'_, PyAny>>,
        ymax: Option<Bound<'_, PyAny>>,
        color: Option<String>,
        linestyle: Option<String>,
        linewidth: Option<f64>,
    ) -> PyResult<()> {
        let xs = py_to_vec_f64(&x)?;
        let n = xs.len();
        let y0s = parse_seg_endpoints(ymin.as_ref(), n, 0.0)?;
        let y1s = parse_seg_endpoints(ymax.as_ref(), n, 1.0)?;
        let color_s = color.unwrap_or_default();
        let ls_s = linestyle.unwrap_or_else(|| "-".to_string());
        let lw = linewidth.unwrap_or(1.0);
        for (i, &xv) in xs.iter().enumerate() {
            let idx = self.element_count;
            self.element_count += 1;
            self.z_orders.push(2); // zorder 默认（VLine——mpl 类别映射）
            self.elements.push(PlotElement::VLine {
                x: xv,
                color: color_s.clone(),
                linestyle: ls_s.clone(),
                linewidth: lw,
                color_idx: idx,
                y_min: Some(y0s[i]),
                y_max: Some(y1s[i]),
                y_frac: None,
                // vlines alpha= 参数接线顺延（字段已就位——axvline 先例模式）
                alpha: 1.0,
            });
        }
        let _ = py;
        Ok(())
    }

    /// mpl Axes.pie（第五批扩参 2026-12-06）：radius/center/counterclock/
    /// pctdistance/labeldistance + autopct callable（创建期预计算——mpl
    /// autopct(100*frac) 语义）；返回 (wedges, texts, autotexts) 三元组句柄
    /// 列表（mpl 经典契约——现代版 mpl 返回 pc 容器对象；rsplotlib 子集用
    /// 元组，记录）。
    ///
    /// 子集未接线（mpl 签名无对应参数 → pyo3 TypeError 显式）：shadow/
    /// wedgeprops/textprops/frame/rotatelabels/normalize/hatch/wedge_labels/
    /// wedge_label_distance（mpl 3.12 新 API）。其余 mpl 偏差（记录）：
    /// autopct 格式串 = rsplotlib 启发式（覆盖常见 %%/%d%% 形式——mpl 为
    /// 真 Python % 格式化）；mpl pie 另设固定 xlim/ylim（center±1.25）+ 隐藏
    /// 刻度——rsplotlib 保持 bounds 贡献模型 + 刻度可见；labels 楔上放置
    /// mpl 3.12 起弃用（→ wedge_labels）——rsplotlib 保持既有行为；
    /// pctdistance/labeldistance 默认保持 rsplotlib 现值（0.7/1.3——mpl
    /// 0.6/≈1.1）。
    #[pyo3(signature = (x, labels=None, colors=None, autopct=None, startangle=0.0, explode=None, radius=1.0, center=None, counterclock=true, pctdistance=None, labeldistance=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn pie(
        &mut self,
        py: Python<'_>,
        x: Vec<f64>,
        labels: Option<Vec<String>>,
        colors: Option<Vec<String>>,
        autopct: Option<Bound<'_, PyAny>>,
        startangle: f64,
        explode: Option<Vec<f64>>,
        radius: f64,
        center: Option<(f64, f64)>,
        counterclock: bool,
        pctdistance: Option<f64>,
        labeldistance: Option<f64>,
    ) -> PyResult<(Vec<WedgeHandle>, Vec<PieTextHandle>, Vec<PieTextHandle>)> {
        let n = x.len();
        // 第五批：colors/explode 恒满长度（空串/零 = 未设置——WedgeHandle
        // 逐 wedge 写入必落；渲染 parse_color("") 宽松回退，与原 None 分支
        // 视觉相同）。
        let colors_vec: Vec<String> = match colors {
            Some(c) => {
                if c.len() >= n {
                    c[..n].to_vec()
                } else {
                    let mut v = c;
                    v.resize(n, String::new());
                    v
                }
            }
            None => vec![String::new(); n],
        };
        let explode_vec: Vec<f64> = match explode {
            Some(e) => {
                if e.len() >= n {
                    e[..n].to_vec()
                } else {
                    let mut v = e;
                    v.resize(n, 0.0);
                    v
                }
            }
            None => vec![0.0; n],
        };
        // autopct 预计算（第五批）：格式串 → 启发式（复刻历史渲染——输出
        // 逐字节一致）；callable → 逐 wedge 调用（mpl autopct(100*frac)；
        // 非 callable → pyo3 TypeError 原样传播；callable 自身异常不掩蔽）。
        let total: f64 = x.iter().sum();
        let pct_of = |v: f64| if total > 0.0 { v / total * 100.0 } else { 0.0 };
        let autopct_labels: Option<Vec<String>> = match &autopct {
            Some(a) => {
                if let Ok(fmt) = a.extract::<String>() {
                    Some(
                        x.iter()
                            .map(|&v| format_autopct_text(&fmt, pct_of(v)))
                            .collect(),
                    )
                } else {
                    let mut out = Vec::with_capacity(n);
                    for &v in &x {
                        let r = a.call1((pct_of(v),))?;
                        out.push(r.extract::<String>().map_err(|_| {
                            PyTypeError::new_err("autopct callable must return str")
                        })?);
                    }
                    Some(out)
                }
            }
            None => None,
        };
        let center_val = center.unwrap_or((0.0, 0.0));
        let wedge_visible = vec![true; n];
        // 句柄三元组——index 用真实 vec 索引（elements.len()——Text/Line2D
        // 先例同款：element_count 不含 pie 等非增量元素，历史语义保持，
        // 避免循环色槽错位）；handle 先于 push 构建（借用 labels/
        // autopct_labels）。
        let handle_idx = self.elements.len();
        let wedges: Vec<WedgeHandle> = (0..n)
            .map(|i| WedgeHandle {
                parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                index: handle_idx,
                wedge_idx: i,
            })
            .collect();
        let texts: Vec<PieTextHandle> = match &labels {
            Some(l) => (0..l.len())
                .map(|i| PieTextHandle {
                    parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                    index: handle_idx,
                    sub_idx: i,
                    role: "label".to_string(),
                })
                .collect(),
            None => Vec::new(),
        };
        let autotexts: Vec<PieTextHandle> = match &autopct_labels {
            Some(al) => (0..al.len())
                .map(|i| PieTextHandle {
                    parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                    index: handle_idx,
                    sub_idx: i,
                    role: "autotext".to_string(),
                })
                .collect(),
            None => Vec::new(),
        };
        self.z_orders.push(1); // zorder 默认（Pie——mpl 类别映射）
        self.elements.push(PlotElement::Pie {
            x,
            labels,
            colors: colors_vec,
            autopct_labels,
            startangle,
            explode: explode_vec,
            radius,
            center: center_val,
            counterclock,
            pctdistance: pctdistance.unwrap_or(0.7),
            labeldistance: labeldistance.unwrap_or(1.3),
            wedge_visible,
        });
        Ok((wedges, texts, autotexts))
    }

    #[pyo3(signature = (x, y1, y2=None, color=None, alpha=0.3, label=None))]
    /// mpl Axes.fill_between：填充两条水平曲线之间的区域。
    ///
    /// 参数:
    ///     x: 共享横坐标；y1/y2: 上下边界曲线（y2 缺省 = 0）
    ///     color: 填充色；alpha: 透明度（默认 0.3）；label: 图例标签
    ///
    /// 示例:
    ///     >>> ax.fill_between(x, y - err, y + err, color="blue", alpha=0.2)
    ///     >>> ax.fill_between(x, y, 0, label="面积")  # 曲线到 0 基线
    pub fn fill_between(
        &mut self,
        _py: Python<'_>,
        x: Bound<'_, PyAny>,
        y1: Bound<'_, PyAny>,
        y2: Option<Bound<'_, PyAny>>,
        color: Option<String>,
        alpha: f64,
        label: Option<String>,
    ) -> PyResult<()> {
        let x_vec = py_to_vec_f64(&x)?;
        let y1_vec = py_to_vec_f64(&y1)?;
        let idx = self.element_count;
        self.element_count += 1;
        // y2 可以是标量或向量，默认为 0.0
        let y2_vec: Vec<f64> = if let Some(y2_val) = y2 {
            if let Ok(scalar) = y2_val.extract::<f64>() {
                vec![scalar; x_vec.len()]
            } else if let Ok(vec) = py_to_vec_f64(&y2_val) {
                vec
            } else {
                vec![0.0; x_vec.len()]
            }
        } else {
            vec![0.0; x_vec.len()]
        };
        let color_val = color.clone().unwrap_or_default();
        self.z_orders.push(1); // zorder 默认（FillBetween——mpl 类别映射）
        self.elements.push(PlotElement::FillBetween {
            x: x_vec,
            y1: y1_vec,
            y2: y2_vec,
            color: color_val.clone(),
            alpha,
            label: label.clone(),
            horizontal: false,
        });
        if let Some(lbl) = label {
            let col =
                parse_color(&color.unwrap_or_default(), idx).unwrap_or_else(|_| default_color(idx));
            self.legend_labels
                .push((lbl, col, "-".to_string(), None, 1.5, 1.0));
        }
        Ok(())
    }

    #[pyo3(signature = (y, x1, x2=None, color=None, alpha=0.3, label=None))]
    /// mpl Axes.fill_betweenx：填充两条垂直曲线之间的区域（fill_between 横纵对称）。
    ///
    /// 示例:
    ///     >>> ax.fill_betweenx(y, x1, x2, color="teal", alpha=0.3)
    pub fn fill_betweenx(
        &mut self,
        _py: Python<'_>,
        y: Bound<'_, PyAny>,
        x1: Bound<'_, PyAny>,
        x2: Option<Bound<'_, PyAny>>,
        color: Option<String>,
        alpha: f64,
        label: Option<String>,
    ) -> PyResult<()> {
        let y_vec = py_to_vec_f64(&y)?;
        let x1_vec = py_to_vec_f64(&x1)?;
        let idx = self.element_count;
        self.element_count += 1;
        let x2_vec: Vec<f64> = if let Some(x2_val) = x2 {
            if let Ok(scalar) = x2_val.extract::<f64>() {
                vec![scalar; y_vec.len()]
            } else if let Ok(vec) = py_to_vec_f64(&x2_val) {
                vec
            } else {
                vec![0.0; y_vec.len()]
            }
        } else {
            vec![0.0; y_vec.len()]
        };
        let color_val = color.clone().unwrap_or_default();
        self.z_orders.push(1); // zorder 默认（FillBetween——mpl 类别映射）
        self.elements.push(PlotElement::FillBetween {
            x: y_vec,
            y1: x1_vec,
            y2: x2_vec,
            color: color_val.clone(),
            alpha,
            label: label.clone(),
            horizontal: true,
        });
        if let Some(lbl) = label {
            let col =
                parse_color(&color.unwrap_or_default(), idx).unwrap_or_else(|_| default_color(idx));
            self.legend_labels
                .push((lbl, col, "-".to_string(), None, 1.5, 1.0));
        }
        Ok(())
    }

    #[pyo3(signature = (x, *args, labels=None, colors=None, alpha=1.0))]
    /// mpl Axes.stackplot：堆叠面积图。
    ///
    /// 参数:
    ///     x: 共享横坐标；args: 多条数据序列（逐层堆叠）
    ///     labels: 各层图例标签；colors: 各层颜色序列
    ///
    /// 示例:
    ///     >>> ax.stackplot(x, a, b, c, labels=["甲", "乙", "丙"])
    ///     >>> ax.legend(loc="upper left")
    pub fn stackplot(
        &mut self,
        _py: Python<'_>,
        x: Bound<'_, PyAny>,
        args: &Bound<'_, PyTuple>,
        labels: Option<Vec<String>>,
        colors: Option<Vec<String>>,
        alpha: f64,
    ) -> PyResult<()> {
        let x_vec = py_to_vec_f64(&x)?;
        // 从 *args 收集 y 数据：每个 arg 可为一维序列（单条）或二维数组（多条）。
        // py_to_vec_vec_f64 走缓冲快路径：float64 数组零拷贝，避免 .tolist() 物化；
        // 1D 返回单条、2D 按行拆多条，Python list 亦回退支持。无法解析的 arg 静默跳过。
        let mut y_series: Vec<Vec<f64>> = Vec::new();
        for arg in args.iter() {
            if let Ok(series) = py_to_vec_vec_f64(&arg) {
                y_series.extend(series);
            }
        }

        let idx = self.element_count;
        self.element_count += 1;
        self.z_orders.push(1); // zorder 默认（Stack——mpl 类别映射）
        self.elements.push(PlotElement::Stack {
            x: x_vec,
            y_series,
            labels: labels.clone(),
            colors: colors.clone(),
            alpha,
        });
        if let Some(lbls) = labels {
            for (i, lbl) in lbls.into_iter().enumerate() {
                let col = parse_color(
                    colors
                        .as_ref()
                        .and_then(|c| c.get(i))
                        .map(|s| s.as_str())
                        .unwrap_or(""),
                    idx,
                )
                .unwrap_or_else(|_| default_color(idx + i));
                self.legend_labels
                    .push((lbl, col, "-".to_string(), None, 1.5, 1.0));
            }
        }
        Ok(())
    }

    /// mpl Axes.errorbar（第四批扩参——mpl 签名 (…, fmt, ecolor, elinewidth,
    /// capsize, …, capthick)；rsplotlib 顺序偏差系既有，新参 append 尾部）：
    /// ecolor（误差棒色——None 随 color）、elinewidth（误差棒线宽——None=1.0）、
    /// capthick（端帽线宽——None 随 elinewidth）。barsabove/lolims/errorevery/
    /// elinestyle 未接线（子集记录）。返回 None（mpl 返回 errorbar 容器——
    /// 子集记录）。
    ///
    /// 示例:
    ///     >>> ax.errorbar(x, y, yerr=err, fmt="o-", capsize=4,
    ///     ...             ecolor="gray", label="测量")
    ///     >>> ax.legend()
    #[pyo3(signature = (x, y, yerr=None, xerr=None, fmt="", color=None, label=None, capsize=3.0, ecolor=None, elinewidth=None, capthick=None, lolims=false, uplims=false, xlolims=false, xuplims=false))]
    #[allow(clippy::too_many_arguments)]
    pub fn errorbar(
        &mut self,
        py: Python<'_>,
        x: Bound<'_, PyAny>,
        y: Bound<'_, PyAny>,
        yerr: Option<Py<PyAny>>,
        xerr: Option<Py<PyAny>>,
        fmt: &str,
        color: Option<String>,
        label: Option<String>,
        capsize: f64,
        ecolor: Option<String>,
        elinewidth: Option<f64>,
        capthick: Option<f64>,
        // 第二十六批：mpl 单侧极限（3983 keyword-only——rsplotlib pyo3
        // positional-or-keyword——默认 false=双侧零变化；array-like 未接线
        // （标量子集——P0-10 先例）——记录）。
        lolims: bool,
        uplims: bool,
        xlolims: bool,
        xuplims: bool,
    ) -> PyResult<Py<PyAny>> {
        let x_vec = py_to_vec_f64(&x)?;
        let y_vec = py_to_vec_f64(&y)?;
        // Convert possible scalar or sequence yerr/xerr into Vec<f64>
        let make_vec = |maybe: Option<Py<PyAny>>, n: usize| -> Option<Vec<f64>> {
            if let Some(obj) = maybe {
                if let Ok(v) = obj.extract::<Vec<f64>>(py) {
                    return Some(v);
                }
                if let Ok(v) = obj.extract::<f64>(py) {
                    return Some(vec![v; n]);
                }
            }
            None
        };

        // 第二十一批：容器检测早捕获（yerr/xerr 被下方 make_vec 移动、label
        // 被 legend 块 if let 移动——提前 is_some/clone）。
        let has_xerr = xerr.is_some();
        let has_yerr = yerr.is_some();
        let label_c = label.clone();
        // (n,2) 误差形态检测（mpl errorbar yerr=[[lo..],[hi..]] 或 [[lo,hi]逐点]
        // ——2026-12-13）：外层序列 len==2 → 两臂 [lo臂, hi臂]；外层 len==n →
        // 逐点 [lo,hi] 对。引用入参 + 内部 clone（Py<T> clone 仅引用计数——
        // yerr/xerr 原值留给下方 make_vec 对称路径）。非该形态 → None（旧
        // 对称 ±err 路径零变化）。
        let parse_pair_err =
            |maybe: &Option<Py<PyAny>>, n: usize| -> Option<(Vec<f64>, Vec<f64>)> {
                // Py<T> 非 Clone——clone_ref(py) 取属主副本再 bind（owned 先落地
                // 避免临时值在语句末释放而 borrow 仍在使用）
                // clippy::question_mark 误报：闭包返回 Option，None 须 return None
                // 而非 ?（? 会尝试从 Option 转换错误类型，语义不符）
                #[allow(clippy::question_mark)]
                let owned = match maybe {
                    Some(p) => p.clone_ref(py),
                    None => return None,
                };
                let obj = owned.bind(py);
                // 外层可迭代且首元素为长度-2 序列？
                let items: Vec<Bound<'_, PyAny>> =
                    obj.try_iter().ok()?.collect::<PyResult<Vec<_>>>().ok()?;
                if items.is_empty() {
                    return None;
                }
                // 形态 A：len==2 且两元素均为长度 n（或 1）序列 → [lo臂, hi臂]
                if items.len() == 2 {
                    let a: Vec<f64> = items[0].extract().ok()?;
                    let b: Vec<f64> = items[1].extract().ok()?;
                    let ok_len = |v: &Vec<f64>| v.len() == n || (v.len() == 1 && n > 0);
                    if ok_len(&a) && ok_len(&b) {
                        let lo = if a.len() == 1 { vec![a[0]; n] } else { a };
                        let hi = if b.len() == 1 { vec![b[0]; n] } else { b };
                        return Some((lo, hi));
                    }
                    return None;
                }
                // 形态 B：len==n 且每元素为长度-2 序列 → 逐点 (lo, hi)
                if items.len() == n && n > 0 {
                    let mut lo = Vec::with_capacity(n);
                    let mut hi = Vec::with_capacity(n);
                    for it in &items {
                        let pair: Vec<f64> = it.extract().ok()?;
                        if pair.len() != 2 {
                            return None;
                        }
                        lo.push(pair[0]);
                        hi.push(pair[1]);
                    }
                    return Some((lo, hi));
                }
                None
            };
        let yerr_pair = parse_pair_err(&yerr, x_vec.len());
        let xerr_pair = parse_pair_err(&xerr, x_vec.len());
        // (n,2) 形态命中 → 对称臂 None；否则消费原 yerr/xerr（移动仅发生一次——
        // if 分支未消费、else 分支独占——Rust 移动分析合法）
        let yerr_vec = match yerr_pair {
            Some(_) => None,
            None => make_vec(yerr, x_vec.len()),
        };
        let xerr_vec = match xerr_pair {
            Some(_) => None,
            None => make_vec(xerr, x_vec.len()),
        };

        let idx = self.element_count;
        self.element_count += 1;
        let color_val = color.clone().unwrap_or_default();
        // 第二十六批：单侧极限 broadcast（标量→全部点——mpl 4276-4277
        // broadcast_to(len(dep)——x_vec.len() == y_vec.len() 同源）。
        let n_lim = x_vec.len();
        let lolims_vec = vec![lolims; n_lim];
        let uplims_vec = vec![uplims; n_lim];
        let xlolims_vec = vec![xlolims; n_lim];
        let xuplims_vec = vec![xuplims; n_lim];
        self.z_orders.push(2); // zorder 默认（ErrorBar——mpl 类别映射）
        self.elements.push(PlotElement::ErrorBar {
            x: x_vec,
            y: y_vec,
            yerr: yerr_vec,
            xerr: xerr_vec,
            fmt: fmt.to_string(),
            color: color_val.clone(),
            label: label.clone(),
            capsize,
            ecolor,
            elinewidth,
            capthick,
            lolims: lolims_vec,
            uplims: uplims_vec,
            xlolims: xlolims_vec,
            xuplims: xuplims_vec,
            yerr_lo: yerr_pair.as_ref().map(|(lo, _)| lo.clone()),
            yerr_hi: yerr_pair.as_ref().map(|(_, hi)| hi.clone()),
            xerr_lo: xerr_pair.as_ref().map(|(lo, _)| lo.clone()),
            xerr_hi: xerr_pair.as_ref().map(|(_, hi)| hi.clone()),
        });
        if let Some(lbl) = label {
            let col =
                parse_color(&color.unwrap_or_default(), idx).unwrap_or_else(|_| default_color(idx));
            self.legend_labels
                .push((lbl, col, "-".to_string(), Some(fmt.to_string()), 1.5, 1.0));
        }
        // 第二十一批：mpl ErrorbarContainer 契约（container.py:139——lines
        // 元组本身 (data_line, caplines, barlinecols) + has_xerr/has_yerr +
        // label——rsplotlib 单元素渲染无独立艺术家——lines=(None, (), ())
        // 子集（BoxPlotHandle 空列表先例——记录）——Python 侧工厂构造（避
        // py.None()/元组组装——pyo3 call1 tuple 转换天然）。
        let container_mod = py.import("rsplotlib.container")?;
        let factory = container_mod.getattr("_make_errorbar_container")?;
        let container = factory.call1((has_xerr, has_yerr, label_c))?;
        Ok(container.into())
    }

    #[pyo3(signature = (x, y, linefmt="-", markerfmt="o", label=None))]
    /// mpl Axes.stem：茎叶图（stem plot），返回 (markerline, stemlines, baseline)。
    ///
    /// 参数:
    ///     linefmt: 茎线格式串（如 "-r" 实线红）；markerfmt: 顶端标记（如 "o"）
    ///
    /// 示例:
    ///     >>> ml, sl, bl = ax.stem(x, y, linefmt="-b", markerfmt="o")
    ///     >>> ax.stem(x, y, label="采样")  # linefmt 支持 mpl 复合格式
    pub fn stem(
        &mut self,
        py: Python<'_>,
        x: Bound<'_, PyAny>,
        y: Bound<'_, PyAny>,
        linefmt: &str,
        markerfmt: &str,
        label: Option<String>,
    ) -> PyResult<Py<PyAny>> {
        let x_vec = py_to_vec_f64(&x)?;
        let y_vec = py_to_vec_f64(&y)?;
        let idx = self.element_count;
        self.element_count += 1;
        // 第二十一批：容器 label 早 clone（legend 块 if let 移动）。
        let label_c = label.clone();
        self.z_orders.push(2); // zorder 默认（Stem——mpl 类别映射）
        self.elements.push(PlotElement::Stem {
            x: x_vec,
            y: y_vec,
            linefmt: linefmt.to_string(),
            markerfmt: markerfmt.to_string(),
            label: label.clone(),
        });
        if let Some(lbl) = label {
            let col = default_color(idx);
            self.legend_labels.push((
                lbl,
                col,
                linefmt.to_string(),
                Some(markerfmt.to_string()),
                // 第十八批：legend linewidth 同步渲染解析（lines.linewidth
                // 消费——旧硬编码 1.5 vs 渲染 1.0 既有不一致——渲染侧本批
                // 已解析）。
                crate::utils::style::style_override_f64("lines.linewidth").unwrap_or(1.5),
                1.0,
            ));
        }
        // 第二十一批：mpl StemContainer 契约（container.py:254——(markerline,
        // stemlines, baseline) namedtuple 样 + label——rsplotlib stem 单元素
        // 无独立艺术家——三者 None 子集（stemlines LineCollection 合成顺延
        // ——记录）——Python 侧工厂构造）。
        let container_mod = py.import("rsplotlib.container")?;
        let factory = container_mod.getattr("_make_stem_container")?;
        let container = factory.call1((label_c,))?;
        Ok(container.into())
    }

    #[pyo3(signature = (x, y, where_="pre", label=None, color=None, linestyle="-", linewidth=None))]
    #[allow(clippy::too_many_arguments)]
    /// mpl Axes.step：阶梯折线图（数据点间以台阶方式连接）。
    ///
    /// 参数:
    ///     where_: 台阶位置 'pre'（默认）、'post'、'mid'
    ///
    /// 示例:
    ///     >>> ax.step(x, y, where="post", color="darkgreen", linewidth=1.5)
    pub fn step(
        &mut self,
        _py: Python<'_>,
        x: Bound<'_, PyAny>,
        y: Bound<'_, PyAny>,
        where_: &str,
        label: Option<String>,
        color: Option<String>,
        linestyle: &str,
        linewidth: Option<f64>,
    ) -> PyResult<()> {
        let x_vec = py_to_vec_f64(&x)?;
        let y_vec = py_to_vec_f64(&y)?;
        let idx = self.element_count;
        self.element_count += 1;
        let color_val = color.clone().unwrap_or_default();
        // 第十八批：linewidth 解析（lines.linewidth 消费——fallback 1.5——
        // mpl 一致；Step 元素 + legend 双消费）。
        let lw_val = linewidth.unwrap_or_else(|| {
            crate::utils::style::style_override_f64("lines.linewidth").unwrap_or(1.5)
        });
        self.z_orders.push(2); // zorder 默认（Step——mpl 类别映射）
        self.elements.push(PlotElement::Step {
            x: x_vec,
            y: y_vec,
            where_: where_.to_string(),
            label: label.clone(),
            color: color_val,
            linestyle: linestyle.to_string(),
            linewidth: lw_val,
        });
        if let Some(lbl) = label {
            let col =
                parse_color(&color.unwrap_or_default(), idx).unwrap_or_else(|_| default_color(idx));
            self.legend_labels
                .push((lbl, col, linestyle.to_string(), None, lw_val, 1.0));
        }
        Ok(())
    }

    /// mpl Axes.boxplot（第六批扩参 2026-12-06）：positions/widths（广播——
    /// 默认 1..n / 0.6）、whis（标量须栏因子——tuple 形式 TypeError）、
    /// showfliers；**vert=False 真实接线**（历史偏差：参数接受但渲染恒
    /// 竖直——本批修复）；whisker 语义 = fence 内最远数据点（mpl——此前
    /// clamp min/max 可致须线落在无数据位置）；fliers 渲染补全（mpl 默认
    /// 行为——此前缺失）。返回 dict（mpl bxp 契约：'boxes'/'medians' 句柄
    /// 列表；'fliers'/'whiskers'/'caps'/'means' 空列表——子集记录）。
    ///
    /// 未接线（记录）：notch/patch_artist/meanline/showmeans/bootstrap/
    /// usermedians/conf_intervals/capwidths/boxprops 族/orientation/tick_
    /// labels/manage_ticks/autorange/zorder/label；2D 输入取向偏差（rsplotlib
    /// 按行箱、mpl 按列箱）；median 线宽/visible（句柄 set → NotImplementedError
    /// 显式）。
    #[pyo3(signature = (x, labels=None, vert=true, positions=None, widths=None, whis=1.5, showfliers=true, sym=None, showmeans=None, meanline=None, notch=None, patch_artist=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn boxplot<'py>(
        &mut self,
        py: Python<'py>,
        x: Bound<'_, PyAny>,
        labels: Option<Vec<String>>,
        vert: bool,
        positions: Option<Bound<'_, PyAny>>,
        widths: Option<Bound<'_, PyAny>>,
        whis: f64,
        showfliers: bool,
        // 第二十三批：mpl sym/showmeans/meanline（sym=None→默认 'b+'；
        // showmeans/meanline=None→False——mpl rcParams 默认一致——rcParams
        // 消费顺延——记录）。
        sym: Option<String>,
        showmeans: Option<bool>,
        meanline: Option<bool>,
        // 第二十四批：mpl notch（None→False——rcParams boxplot.notch 默认
        // 一致 3349——消费顺延——记录）。
        notch: Option<bool>,
        // 第二十八批：mpl patch_artist（None→False——do_plot 不填充轮廓 /
        // do_patch 填充——恒填充偏差修正——默认视觉变化记录）。
        patch_artist: Option<bool>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let mut data = py_to_vec_vec_f64(&x)?;
        // 第十七批：mpl _reshape_2D@cbook.py:1426-1454——**类型判别**：
        // 2D ndarray → X.transpose() → 列箱（转置后行遍历 = 原列）；
        // Python list/sequence → 行箱（asanyarray 逐元素 = 1 箱——sequence
        // 语义——现状零变化）；1D → 单箱（py_to_vec_vec_f64 [_] 臂 ✓）。
        // 旧行箱对 2D ndarray 为偏差（type-based 转置修复——array_interface_flat
        // shape[2] 判别——py_to_vec_vec_f64 零改动）。
        if let Some((shape, _)) = array_interface_flat(&x)
            && shape.len() == 2
            && !data.is_empty()
        {
            let cols = data[0].len();
            if cols > 0 && data.iter().all(|r| r.len() == cols) {
                let mut t: Vec<Vec<f64>> = vec![Vec::with_capacity(data.len()); cols];
                for row in data.iter() {
                    for (j, &v) in row.iter().enumerate() {
                        t[j].push(v);
                    }
                }
                data = t;
            }
        }
        let n = data.len();
        // positions/widths 广播（默认 1..n / 0.6——零视觉变化）；恒满长度
        // vec 约定（第四批）：句柄写入必落。
        let positions_vec: Vec<f64> = match positions.as_ref() {
            Some(p) => Self::broadcast_f64(Some(p), 1.0, n)?,
            None => (1..=n).map(|v| v as f64).collect(),
        };
        let widths_vec = Self::broadcast_f64(widths.as_ref(), 0.6, n)?;
        let box_colors = vec![String::new(); n];
        let box_linewidths = vec![2.0; n];
        let box_visible = vec![true; n];
        let median_colors = vec![String::new(); n];
        let handle_idx = self.elements.len();
        // 句柄 dict（mpl bxp 契约——'boxes'/'medians' 句柄；余键空列表——
        // 子集记录）。handle_idx = push 后索引（真实 vec 索引——Text/Line2D
        // 先例；boxplot 不增 element_count）。
        let dict = PyDict::new(py);
        let boxes_handles: Vec<BoxPlotHandle> = (0..n)
            .map(|i| BoxPlotHandle {
                parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                index: handle_idx,
                box_idx: i,
                role: "boxes".to_string(),
            })
            .collect();
        dict.set_item("boxes", boxes_handles)?;
        let medians_handles: Vec<BoxPlotHandle> = (0..n)
            .map(|i| BoxPlotHandle {
                parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
                index: handle_idx,
                box_idx: i,
                role: "medians".to_string(),
            })
            .collect();
        dict.set_item("medians", medians_handles)?;
        dict.set_item("fliers", Vec::<BoxPlotHandle>::new())?;
        dict.set_item("whiskers", Vec::<BoxPlotHandle>::new())?;
        dict.set_item("caps", Vec::<BoxPlotHandle>::new())?;
        dict.set_item("means", Vec::<BoxPlotHandle>::new())?;
        // 第二十三批：showmeans/meanline 解析（None→False——mpl rcParams
        // boxplot.showmeans/meanline 默认一致——rcParams 消费顺延——记录）。
        let show_means = showmeans.unwrap_or(false);
        let mean_line = meanline.unwrap_or(false);
        // 第二十四批：notch 解析（None→False——rcParams boxplot.notch 默认
        // 一致——消费顺延——记录）。
        let notch_val = notch.unwrap_or(false);
        // 第二十八批：patch_artist 解析（None→False——mpl 默认——do_plot
        // 不填充轮廓）。
        let patch_artist_val = patch_artist.unwrap_or(false);
        self.z_orders.push(1); // zorder 默认（BoxPlot——mpl 类别映射）
        self.elements.push(PlotElement::BoxPlot {
            data,
            labels,
            vert,
            positions: positions_vec,
            widths: widths_vec,
            whis,
            show_fliers: showfliers,
            box_colors,
            box_linewidths,
            box_visible,
            median_colors,
            sym,
            show_means,
            mean_line,
            notch: notch_val,
            patch_artist: patch_artist_val,
        });
        Ok(dict)
    }

    #[doc = "添加带箭头的文本标注 (由 Rust 层实现)\n\n参数:\n    text: 标注文本\n    xy: 被标注点的坐标 (x, y)\n    xytext: 文本放置位置, 若提供且 arrowprops 非 None 则绘制箭头到 xy\n    fontsize: 字体大小 (默认 12.0)\n    color: 文本颜色\n    arrowprops: 箭头属性字典 (None 表示不画箭头; 空 dict 表示简单箭头)\n    xycoords: xy 的坐标系 ('data' / 'axes fraction' / 'yaxis_transform' / 'xaxis_transform')\n    textcoords: xytext 的坐标系 ('data' / 'offset points' / ...); None 时与 xycoords 一致\n    ha: 水平对齐 ('left' / 'center' / 'right')\n    family: 字体族"]
    #[pyo3(signature = (text, xy, xytext=None, fontsize=None, color=None, arrowprops=None, xycoords="data", textcoords=None, ha="center", family=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn annotate(
        &mut self,
        py: Python<'_>,
        text: &str,
        xy: (f64, f64),
        xytext: Option<(f64, f64)>,
        fontsize: Option<f64>,
        color: Option<String>,
        arrowprops: Option<Bound<'_, PyAny>>,
        xycoords: &str,
        textcoords: Option<&str>,
        ha: &str,
        family: Option<String>,
    ) -> AnnotationHandle {
        // 第十五批：fontsize/color 默认 mpl 忠实——font.size/text.color
        // 消费（text P0-7/D3 先例同款——显式 > override > mpl 默认）；旧
        // 硬编码 12.0（死代码——patch 层恒传显式值）/"black"——annotate
        // 默认字号（patch 放大 24.0）→ 10.0（离群修正——text 同款
        // ——mpl=font.size——视觉变化记录）。
        let fontsize = fontsize
            .or_else(|| crate::utils::style::style_override_f64("font.size"))
            .unwrap_or(10.0);
        let color = color.unwrap_or_else(|| {
            crate::utils::style::style_override_str("text.color")
                .unwrap_or_else(|| "black".to_string())
        });
        // 仅当 arrowprops 非 None 且提供了 xytext 时才绘制箭头（matplotlib 语义）。
        let arrow = match (&arrowprops, xytext) {
            (Some(props), Some(_)) => parse_arrowprops(props, &color, fontsize),
            _ => None,
        };
        // matplotlib：textcoords 缺省时取 xycoords 的坐标系。
        let textcoords = textcoords.unwrap_or(xycoords).to_string();
        self.z_orders.push(3); // zorder 默认（Annotate——mpl 类别映射）
        self.elements.push(PlotElement::Annotate {
            text: text.to_string(),
            xy,
            xytext,
            fontsize,
            color: color.to_string(),
            arrow,
            xycoords: xycoords.to_string(),
            textcoords,
            ha: ha.to_string(),
            family,
            visible: true,
        });
        // 第八批：返回 AnnotationHandle（mpl ax.annotate 返回 Annotation——
        // 句柄 cla/remove 后失效；index 用真实 vec 索引（elements.len()-1
        // ——Text 先例——annotate 不增 element_count）。
        AnnotationHandle {
            parent: self.self_py.as_ref().map(|p| p.clone_ref(py)),
            index: self.elements.len() - 1,
        }
    }

    /// mpl LineCollection Rust 批量入口（第九批，2026-12-06）：单次调用 →
    /// Rust 循环 → N 个 Line 元素（复用 Line 全链：AA 渲染/linestyle 解码/
    /// alpha 合成/bounds autoscale——外观与旧逐段 plot() 路径一致；性能：
    /// 单次 Python 调用替代 N 次调用开销）。colors/linewidths 广播（严格
    /// n-or-1——否则 ValueError——numpy 语义——bar 先例）。**旧偏差修复**：
    /// 逐段 Python plot() 循环 + except pass 静默吞（malformed → 异常传播）
    /// + colors 列表恒黑（_to_color_string n≠3/4 → 'black'）+ linewidths
    /// 列表静默不绘。
    ///
    /// 未接线（记录）：cmap/vmin/vmax（无数组数据源——set_cmap/set_clim
    /// 写字段仍不参与渲染）、antialiaseds/zorder（无 zorder 基础设施）、
    /// label（旧亦忽略——图例不含 collection）；PathCollection 仍丢弃
    /// （patch else 分支——旧行为）。
    #[pyo3(signature = (segments, colors=None, linewidths=None, linestyle=None, alpha=None))]
    pub fn add_line_collection(
        &mut self,
        segments: Vec<Vec<Vec<f64>>>,
        colors: Option<Vec<String>>,
        linewidths: Option<Vec<f64>>,
        linestyle: Option<String>,
        alpha: Option<f64>,
    ) -> PyResult<(usize, usize)> {
        let n = segments.len();
        // 广播（严格 n-or-1——numpy 语义）；默认 black/1.0/'-'（与旧逐段
        // plot() 一致——零外观变化）。
        let colors_vec: Vec<String> = match &colors {
            Some(c) if c.len() == n => c.clone(),
            Some(c) if c.len() == 1 => vec![c[0].clone(); n],
            Some(c) => {
                return Err(PyValueError::new_err(format!(
                    "colors has wrong length — expected {} or 1, got {}",
                    n,
                    c.len()
                )));
            }
            None => vec!["black".to_string(); n],
        };
        let linewidths_vec: Vec<f64> = match &linewidths {
            Some(w) if w.len() == n => w.clone(),
            Some(w) if w.len() == 1 => vec![w[0]; n],
            Some(w) => {
                return Err(PyValueError::new_err(format!(
                    "linewidths has wrong length — expected {} or 1, got {}",
                    n,
                    w.len()
                )));
            }
            None => vec![1.0; n],
        };
        let linestyle_s = linestyle.unwrap_or_else(|| "-".to_string());
        let alpha_v = alpha.unwrap_or(1.0);
        // 预校验（all-or-nothing——避免错误时已 push 部分元素的不一致态）：
        // len<2 段跳过（旧判定一致）；其余段点须 len=2 (x, y)——
        // Vec<f64> 提取对 list/tuple 序列约定均兼容。
        for seg in &segments {
            if seg.len() >= 2 && seg.iter().any(|pt| pt.len() != 2) {
                return Err(PyValueError::new_err(
                    "segment points must have 2 coordinates (x, y)",
                ));
            }
        }
        // 第二十七批：活更新索引暴露——start = 首 push 元素索引（循环前
        // elements.len() 真实 vec 索引——get_mut 正确——非 element_count
        // 第五批漂移教训），n_pushed = len>=2 段数（push 数——连续
        // start..start+n_pushed）。
        let start = self.elements.len();
        let n_pushed = segments.iter().filter(|s| s.len() >= 2).count();
        for (i, seg) in segments.iter().enumerate() {
            if seg.len() < 2 {
                // len<2 段 = 无线（旧 len(seg)>=2 判定一致）。
                continue;
            }
            let xs: Vec<f64> = seg.iter().map(|pt| pt[0]).collect();
            let ys: Vec<f64> = seg.iter().map(|pt| pt[1]).collect();
            // 镜像 plot()：color_idx = element_count + 递增（旧逐段 plot()
            // 语义一致——后续元素循环色槽不漂移）。
            let idx = self.element_count;
            self.element_count += 1;
            self.z_orders.push(2); // zorder 默认（Line——mpl 类别映射）
            self.elements.push(PlotElement::Line {
                x: xs,
                y: ys,
                label: None,
                color: colors_vec
                    .get(i)
                    .cloned()
                    .unwrap_or_else(|| "black".to_string()),
                linestyle: linestyle_s.clone(),
                marker: None,
                linewidth: linewidths_vec.get(i).copied().unwrap_or(1.0),
                alpha: alpha_v,
                color_idx: idx,
                solid_capstyle: "butt".to_string(),
                markersize: None,
                markerfacecolor: None,
                markeredgecolor: None,
                markevery: None,
                visible: true,
                clip_on: true,
                clip_path: None, // 自定义裁剪路径默认 None（set_clip_path 后置设置）
            });
        }
        Ok((start, n_pushed))
    }

    /// 第二十七批：LineCollection 活更新（mpl set_colors/set_linewidths
    /// live 语义——post-add 按 start 索引更新 N 个 Line 元素色/线宽）。
    /// colors = 逐元素色串（broadcast + 长度校验 Python 侧——n or 1）；
    /// 越界/非 Line 元素跳过（bounds 守卫）。len<2 段跳过边缘 = 退化
    /// （n_pushed < len(segments)——set_colors 按 n_pushed 校验——子集记录）。
    pub fn set_line_colors(&mut self, start: usize, colors: Vec<String>) -> PyResult<()> {
        for (i, c) in colors.iter().enumerate() {
            let idx = start + i;
            if idx >= self.elements.len() {
                break;
            }
            if let Some(PlotElement::Line { color, .. }) = self.elements.get_mut(idx) {
                *color = c.clone();
            }
        }
        Ok(())
    }

    /// 第二十七批：set_linewidths live（linewidths = 逐元素线宽——
    /// broadcast Python 侧）。
    pub fn set_line_linewidths(&mut self, start: usize, linewidths: Vec<f64>) -> PyResult<()> {
        for (i, lw) in linewidths.iter().enumerate() {
            let idx = start + i;
            if idx >= self.elements.len() {
                break;
            }
            if let Some(PlotElement::Line { linewidth, .. }) = self.elements.get_mut(idx) {
                *linewidth = *lw;
            }
        }
        Ok(())
    }

    #[doc = "散点图 (支持每个点独立颜色和大小, Rust 层批量实现)\n\n参数:\n    x: x 坐标列表\n    y: y 坐标列表\n    s: 每个点的大小 (列表), 或 None 用默认\n    c: 每个点的颜色 (颜色字符串列表), 或数值列表配合 cmap 经 colormap 上色, 或 None 用默认\n    marker: 标记形状 ('o', 's', '^', 'D', '*', 'x', '+', 'v', '<', '>')\n    label: 图例标签\n    alpha: 透明度 (0.0-1.0)\n    cmap/vmin/vmax: 当 c 为数值列表时, 用该 colormap 与归一化范围直接求逐点 RGB"]
    #[pyo3(signature = (x, y, s=None, c=None, marker="o", label=None, alpha=1.0, edgecolor=None, linewidths=None, cmap=None, vmin=None, vmax=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn scatter_multi(
        &mut self,
        _py: Python<'_>,
        x: Bound<'_, PyAny>,
        y: Bound<'_, PyAny>,
        s: Option<Bound<'_, PyAny>>,
        c: Option<Bound<'_, PyAny>>,
        marker: &str,
        label: Option<String>,
        alpha: f64,
        edgecolor: Option<String>,
        linewidths: Option<f64>,
        cmap: Option<String>,
        vmin: Option<f64>,
        vmax: Option<f64>,
    ) -> PyResult<()> {
        let x_vec = py_to_vec_f64(&x)?;
        let y_vec = py_to_vec_f64(&y)?;
        let idx = self.element_count;
        self.element_count += 1;

        let s_list: Option<Vec<f64>> = match s {
            Some(v) => Some(py_to_vec_f64(&v)?),
            None => None,
        };
        // 逐点颜色预解析：一次算好 RgbColor，渲染时直接索引，省去逐点 String clone + parse。
        // - cmap=Some（数值 c + colormap）：直接经 colormap_color 求 RGB，跳过 hex 字符串往返
        //   （与旧的 colormap_hex → parse_hex 往返按位相同）。
        // - cmap=None（颜色字符串列表）：逐点 parse_color，空串回退 default_color(idx)，
        //   其余保留 color_idx+i 循环语义（与旧渲染逐点解析等价）。
        let colors: Option<Vec<RgbColor>> = match c {
            None => None,
            Some(v) => match cmap.as_deref() {
                Some(cmap_name) => {
                    let vals = py_to_vec_f64(&v)?;
                    let lo = vmin.unwrap_or_else(|| {
                        vals.iter()
                            .cloned()
                            .filter(|x| x.is_finite())
                            .fold(f64::INFINITY, f64::min)
                    });
                    let hi = vmax.unwrap_or_else(|| {
                        vals.iter()
                            .cloned()
                            .filter(|x| x.is_finite())
                            .fold(f64::NEG_INFINITY, f64::max)
                    });
                    let range = if (hi - lo).abs() < 1e-12 {
                        1.0
                    } else {
                        hi - lo
                    };
                    Some(
                        vals.iter()
                            .map(|&val| {
                                let t = ((val - lo) / range).clamp(0.0, 1.0);
                                let col = crate::core::colormap::colormap_color(cmap_name, t);
                                RgbColor(col.0, col.1, col.2)
                            })
                            .collect(),
                    )
                }
                None => {
                    let strs: Vec<String> = if let Ok(list) = v.extract::<Vec<String>>() {
                        list
                    } else if let Ok(single) = v.extract::<String>() {
                        vec![single]
                    } else {
                        Vec::new()
                    };
                    if strs.is_empty() {
                        None
                    } else {
                        Some(
                            strs.iter()
                                .enumerate()
                                .map(|(i, s)| {
                                    if s.is_empty() {
                                        default_color(idx)
                                    } else {
                                        parse_color(s, idx + i).unwrap_or(default_color(idx + i))
                                    }
                                })
                                .collect(),
                        )
                    }
                }
            },
        };

        self.z_orders.push(1); // zorder 默认（ScatterMulti——mpl 类别映射）
        self.elements.push(PlotElement::ScatterMulti {
            x: x_vec,
            y: y_vec,
            s_list,
            colors,
            marker: marker.to_string(),
            label,
            alpha,
            color_idx: idx,
            edgecolor,
            linewidth: linewidths,
        });
        Ok(())
    }

    #[doc = "绘制水平区间填充 (在 y 方向高亮 ymin 到 ymax 的水平带)\n\n参数:\n    ymin: y 轴下限\n    ymax: y 轴上限\n    color: 填充颜色\n    alpha: 透明度 (0.0-1.0, 默认 0.3)\n    label: 图例标签"]
    #[pyo3(signature = (ymin, ymax, color=None, alpha=0.3, label=None))]
    /// mpl Axes.axhspan：横跨 y ∈ [ymin, ymax] 的水平色带。
    ///
    /// 示例:
    ///     >>> ax.axhspan(0.8, 1.0, color="green", alpha=0.2)
    pub fn axhspan(
        &mut self,
        ymin: f64,
        ymax: f64,
        color: Option<String>,
        alpha: f64,
        label: Option<String>,
    ) {
        let color_str = color.clone().unwrap_or_default();
        let label_clone = label.clone();
        self.z_orders.push(1); // zorder 默认（HSpan——mpl 类别映射）
        self.elements.push(PlotElement::HSpan {
            y1: ymin,
            y2: ymax,
            color: color_str.clone(),
            alpha,
            label,
        });
        if let Some(lbl) = label_clone {
            let col = parse_color(color_str.as_str(), 0).unwrap_or(RgbColor(128, 128, 128));
            self.legend_labels
                .push((lbl, col, "fill".to_string(), None, 1.0, alpha));
        }
    }

    #[doc = "绘制垂直区间填充 (在 x 方向高亮 xmin 到 xmax 的垂直带)\n\n参数:\n    xmin: x 轴下限\n    xmax: x 轴上限\n    color: 填充颜色\n    alpha: 透明度 (0.0-1.0, 默认 0.3)\n    label: 图例标签"]
    #[pyo3(signature = (xmin, xmax, color=None, alpha=0.3, label=None))]
    /// mpl Axes.axvspan：纵跨 x ∈ [xmin, xmax] 的垂直色带。
    ///
    /// 示例:
    ///     >>> ax.axvspan(2, 3.5, color="orange", alpha=0.2, label="异常区")
    pub fn axvspan(
        &mut self,
        xmin: f64,
        xmax: f64,
        color: Option<String>,
        alpha: f64,
        label: Option<String>,
    ) {
        let color_str = color.clone().unwrap_or_default();
        let label_clone = label.clone();
        self.z_orders.push(1); // zorder 默认（VSpan——mpl 类别映射）
        self.elements.push(PlotElement::VSpan {
            x1: xmin,
            x2: xmax,
            color: color_str.clone(),
            alpha,
            label,
        });
        if let Some(lbl) = label_clone {
            let col = parse_color(color_str.as_str(), 0).unwrap_or(RgbColor(128, 128, 128));
            self.legend_labels
                .push((lbl, col, "fill".to_string(), None, 1.0, alpha));
        }
    }

    /// 绘制无限长直线（mpl Axes.axline 语义：两点形式或一点 + 斜率形式，
    /// "Exactly one of 'xy2' and 'slope' must be given"——lines.py:1540-1543；
    /// 渲染图表空间无限延伸后裁剪到绘图区）。
    ///
    /// slope 仅线性尺度可用（mpl：非线性 → TypeError——slope 在非线性尺度
    /// 下无明确意义，_axes.py axline 原文）；datalim 仅贡献用户给定点
    /// （slope 形式只贡献 xy1，见 compute_bounds AxLine 臂）。
    #[pyo3(signature = (xy1, xy2=None, slope=None, color=None, linestyle=None, linewidth=None))]
    pub fn axline(
        &mut self,
        xy1: (f64, f64),
        xy2: Option<(f64, f64)>,
        slope: Option<f64>,
        color: Option<String>,
        linestyle: Option<String>,
        linewidth: Option<f64>,
    ) -> PyResult<()> {
        // mpl 校验顺序（_axes.py axline → lines.py AxLine.__init__）：
        // 先 slope+非线性尺度，再「恰一其一」
        if slope.is_some() && (!self.xscale.is_linear() || !self.yscale.is_linear()) {
            return Err(pyo3::exceptions::PyTypeError::new_err(
                "'slope' cannot be used with non-linear scales",
            ));
        }
        if (xy2.is_none() && slope.is_none()) || (xy2.is_some() && slope.is_some()) {
            return Err(pyo3::exceptions::PyTypeError::new_err(
                "Exactly one of 'xy2' and 'slope' must be given",
            ));
        }
        self.z_orders.push(2); // zorder 默认（AxLine——mpl 类别映射）
        self.elements.push(PlotElement::AxLine {
            xy1,
            xy2,
            slope,
            color: color.unwrap_or_default(),
            linestyle: linestyle.unwrap_or_else(|| "-".to_string()),
            // 第十五批：linewidth 回退 mpl 忠实——lines.linewidth 消费
            // （fallback 1.5 = mpl 基础——零默认变化 + style 响应）。
            linewidth: linewidth.unwrap_or_else(|| {
                crate::utils::style::style_override_f64("lines.linewidth").unwrap_or(1.5)
            }),
        });
        Ok(())
    }

    /// P0-14：symlog 落地——linthresh/base/linscale 参数（mpl 默认 2/10/1，scale.py:613）。
    /// 未知尺度或非法参数 → ValueError（mpl 行为；此前静默存字符串当 linear）。
    #[pyo3(signature = (scale, linthresh=None, base=None, linscale=None))]
    pub fn set_xscale(
        &mut self,
        scale: &str,
        linthresh: Option<f64>,
        base: Option<f64>,
        linscale: Option<f64>,
    ) -> PyResult<()> {
        self.xscale = parse_axis_scale(scale, linthresh, base, linscale)?;
        Ok(())
    }

    #[pyo3(signature = (scale, linthresh=None, base=None, linscale=None))]
    /// mpl Axes.set_yscale：设置 y 轴尺度（set_xscale 对称）。
    ///
    /// 参数:
    ///     scale: 'linear'、'log'、'symlog'
    ///     linthresh/base/linscale: symlog 专属参数（mpl scale.py 语义）
    ///
    /// 示例:
    ///     >>> ax.set_yscale("log")                    # 对数轴
    ///     >>> ax.set_yscale("symlog", linthresh=2.0)  # 0/负值可用的对称对数
    pub fn set_yscale(
        &mut self,
        scale: &str,
        linthresh: Option<f64>,
        base: Option<f64>,
        linscale: Option<f64>,
    ) -> PyResult<()> {
        self.yscale = parse_axis_scale(scale, linthresh, base, linscale)?;
        Ok(())
    }

    /// 2026-12-31 P2.9：设置 x 轴断裂区间（mpl brokenaxes 语义子集——数据
    /// 跨度不均轴的区间压缩/移除）。
    ///
    /// 参数:
    ///     breaks: [(lo, hi), ...] 数据坐标断裂区间（升序自动排序 + 重叠合并；
    ///         空列表 = 清除断裂）
    ///     ratio: 压缩比（0.0 = 完全移除——默认；0.5 = 压缩一半；1.0 = 不压缩）
    ///
    /// 示例:
    ///     >>> ax.set_xbroken([(100, 10000)])   # 股价轴断裂（多数 <100 含 10000）
    ///     >>> ax.set_xbroken([(100, 1000)], ratio=0.3)  # 压缩而非移除
    ///     >>> ax.set_xbroken([])                # 清除断裂
    #[pyo3(signature = (breaks, ratio=None))]
    pub fn set_xbroken(&mut self, breaks: Vec<(f64, f64)>, ratio: Option<f64>) {
        if breaks.is_empty() {
            self.x_broken = None;
        } else {
            self.x_broken = Some(crate::figure::broken_axis::BrokenAxis::new(
                breaks,
                ratio.unwrap_or(0.0),
            ));
        }
    }

    /// y 轴断裂（set_xbroken 对称——mpl brokenaxes y 方向）。
    #[pyo3(signature = (breaks, ratio=None))]
    pub fn set_ybroken(&mut self, breaks: Vec<(f64, f64)>, ratio: Option<f64>) {
        if breaks.is_empty() {
            self.y_broken = None;
        } else {
            self.y_broken = Some(crate::figure::broken_axis::BrokenAxis::new(
                breaks,
                ratio.unwrap_or(0.0),
            ));
        }
    }

    /// 读取 x/y 轴断裂配置（(breaks, ratio)；None = 无断裂）。
    pub fn get_xbroken(&self) -> Option<(Vec<(f64, f64)>, f64)> {
        self.x_broken
            .as_ref()
            .map(|ba| (ba.breaks.clone(), ba.ratio))
    }

    pub fn get_ybroken(&self) -> Option<(Vec<(f64, f64)>, f64)> {
        self.y_broken
            .as_ref()
            .map(|ba| (ba.breaks.clone(), ba.ratio))
    }

    #[pyo3(signature = (ticks=None, labels=None, rotation=None, labelpad=None))]
    /// mpl Axes.xticks：读取或设置 x 轴刻度（yticks 对称）。
    ///
    /// 示例:
    ///     >>> ax.xticks([0, 5, 10], ["零", "五", "十"], rotation=45)
    ///     >>> locs = ax.xticks()  # 无参读取当前刻度位置
    pub fn xticks(
        &mut self,
        ticks: Option<Vec<f64>>,
        labels: Option<Vec<String>>,
        rotation: Option<f64>,
        labelpad: Option<f64>,
    ) {
        self.xticks_val = ticks;
        self.xtick_labels = labels;
        if rotation.is_some() {
            self.x_tick_rotation = rotation;
        }
        if labelpad.is_some() {
            self.x_tick_labelpad = labelpad;
        }
    }

    #[pyo3(signature = (ticks=None, labels=None, rotation=None, labelpad=None))]
    /// mpl Axes.set_xticks：设置 x 轴刻度位置（可带标签，set_yticks 对称）。
    ///
    /// 示例:
    ///     >>> ax.set_xticks([0, 0.5, 1], ["0", "50%", "100%"])
    ///     >>> ax.set_yticks(range(0, 11, 2))
    pub fn set_xticks(
        &mut self,
        ticks: Option<Vec<f64>>,
        labels: Option<Vec<String>>,
        rotation: Option<f64>,
        labelpad: Option<f64>,
    ) {
        self.xticks_val = ticks;
        self.xtick_labels = labels;
        if rotation.is_some() {
            self.x_tick_rotation = rotation;
        }
        if labelpad.is_some() {
            self.x_tick_labelpad = labelpad;
        }
    }

    #[pyo3(signature = (ticks=None, labels=None, rotation=None, labelpad=None))]
    /// mpl Axes.yticks：读取或设置 y 轴刻度（与 xticks 对称）。
    ///
    /// 示例:
    ///     >>> ax.yticks([-1, 0, 1], ["低", "中", "高"])
    pub fn yticks(
        &mut self,
        ticks: Option<Vec<f64>>,
        labels: Option<Vec<String>>,
        rotation: Option<f64>,
        labelpad: Option<f64>,
    ) {
        self.yticks_val = ticks;
        self.ytick_labels = labels;
        if rotation.is_some() {
            self.y_tick_rotation = rotation;
        }
        if labelpad.is_some() {
            self.y_tick_labelpad = labelpad;
        }
    }

    #[pyo3(signature = (ticks=None, labels=None, rotation=None, labelpad=None))]
    /// mpl Axes.set_yticks：设置 y 轴刻度位置（与 set_xticks 对称）。
    ///
    /// 示例:
    ///     >>> ax.set_yticks([-0.5, 0, 0.5], ["负", "零", "正"])
    pub fn set_yticks(
        &mut self,
        ticks: Option<Vec<f64>>,
        labels: Option<Vec<String>>,
        rotation: Option<f64>,
        labelpad: Option<f64>,
    ) {
        self.yticks_val = ticks;
        self.ytick_labels = labels;
        if rotation.is_some() {
            self.y_tick_rotation = rotation;
        }
        if labelpad.is_some() {
            self.y_tick_labelpad = labelpad;
        }
    }

    #[doc = "设置 x 轴刻度标签文本（须先经 set_xticks 固定刻度位置）。\n\n仅更新标签文本，不改动刻度位置；标签按位置与 xticks_val 对应（类别型 x 轴）。"]
    #[pyo3(signature = (labels))]
    /// mpl Axes.set_xticklabels：设置 x 轴刻度标签文本（set_yticklabels 对称）。
    ///
    /// 示例:
    ///     >>> ax.set_xticks([0, 1, 2])
    ///     >>> ax.set_xticklabels(["一月", "二月", "三月"])
    pub fn set_xticklabels(&mut self, labels: Vec<String>) {
        self.xtick_labels = Some(labels);
    }

    #[doc = "设置 y 轴刻度标签文本（须先经 set_yticks 固定刻度位置）。\n\n仅更新标签文本，不改动刻度位置；标签按位置与 yticks_val 对应（类别型 y 轴）。"]
    #[pyo3(signature = (labels))]
    /// mpl Axes.set_yticklabels：设置 y 轴刻度标签文本（与 set_xticklabels 对称）。
    ///
    /// 示例:
    ///     >>> ax.set_yticks([0, 1, 2])
    ///     >>> ax.set_yticklabels(["低", "中", "高"])
    pub fn set_yticklabels(&mut self, labels: Vec<String>) {
        self.ytick_labels = Some(labels);
    }

    /// mpl Axes.get_position@1152——轴在 figure 中的位置（[left, bottom,
    /// width, height] list——rsplotlib 子集：list 而非 Bbox——可索引/可
    /// 迭代——记录）。original=True → 分配位置（position——创建期注入）；
    /// False/None（默认）→ active 位置（position_override 优先——
    /// set_position——mpl 'active' 语义——rsplotlib 无 aspect 调整
    /// active——记录）。创建期恒注入（subplots/add_axes/add_subplot/
    /// twin 继承）→ 通常非 None（防御 None → py None）。
    #[pyo3(signature = (original=None))]
    pub fn get_position(&self, original: Option<bool>) -> Option<Vec<f64>> {
        let pos = if original.unwrap_or(false) {
            self.position
        } else {
            self.position_override.or(self.position)
        };
        pos.map(|(l, b, w, h)| vec![l, b, w, h])
    }

    /// mpl Axes.set_position@1176——设置轴位置（pos = [left, bottom,
    /// width, height]——list/tuple 4 元素——非 4 ValueError；Bbox 对象
    /// 不支持——子集）。which：'both'（默认——original+active 双写）/
    /// 'original'（仅写 position——注意 active 未显式设置时 get_position()
    /// 跟随 position——mpl 独立 active 需创建注入→渲染风险——务实取舍
    /// ——记录）/ 'active'（仅写 position_override——渲染优先消费）/
    /// 无效值 ValueError。
    #[pyo3(signature = (pos, which=None))]
    pub fn set_position(&mut self, pos: Vec<f64>, which: Option<String>) -> PyResult<()> {
        if pos.len() != 4 {
            return Err(PyValueError::new_err(format!(
                "pos must be [left, bottom, width, height] (4 elements), got {}",
                pos.len()
            )));
        }
        let p = (pos[0], pos[1], pos[2], pos[3]);
        match which.as_deref() {
            None | Some("both") => {
                self.position = Some(p);
                self.position_override = Some(p);
            }
            Some("active") => {
                self.position_override = Some(p);
            }
            Some("original") => {
                self.position = Some(p);
            }
            Some(other) => {
                return Err(PyValueError::new_err(format!(
                    "which must be 'both'/'original'/'active', got {other:?}"
                )));
            }
        }
        Ok(())
    }

    /// mpl Axes.twinx：共享 x 轴的双 y 轴（右侧），返回新 Axes。
    ///
    /// 示例:
    ///     >>> ax2 = ax.twinx()
    ///     >>> ax2.plot(x, pressure, color="red", label="压强")
    pub fn twinx(&mut self, py: Python) -> PyResult<Py<Axes>> {
        let mut twin = Axes::new();
        twin.xlim = self.xlim;
        twin.is_twin_x = true;
        // 第十三批：twin 继承主轴位置（mpl twin 同位置——get_position
        // 一致；override 不继承——新 twin 无显式设置）。
        twin.position = self.position;
        let twin_py = Py::new(py, twin)?;
        crate::utils::pyfuncs::init_axes_self_py(&twin_py, py);
        // 存活引用（与返回给 Python 的对象同一份），使后续在 twin 上的 plot/legend
        // 能被渲染读取到——而非早期实现里存的空快照。
        self.twin_axes.push(twin_py.clone_ref(py));
        Ok(twin_py)
    }

    /// mpl Axes.twiny：共享 y 轴的双 x 轴（顶部），返回新 Axes。
    ///
    /// 示例:
    ///     >>> ax2 = ax.twiny()
    ///     >>> ax2.set_xlabel("温度 (K)")
    pub fn twiny(&mut self, py: Python) -> PyResult<Py<Axes>> {
        let mut twin = Axes::new();
        twin.ylim = self.ylim;
        twin.is_twin_y = true;
        // 第十三批：twin 继承主轴位置（同 twinx）。
        twin.position = self.position;
        let twin_py = Py::new(py, twin)?;
        crate::utils::pyfuncs::init_axes_self_py(&twin_py, py);
        self.twin_axes.push(twin_py.clone_ref(py));
        Ok(twin_py)
    }

    /// 注册二级坐标轴（secondary_xaxis / secondary_yaxis）。
    /// `which` 为 "x" 或 "y"；`forward` 把主轴数据映射到二级刻度值，`inverse` 可选。
    #[pyo3(signature = (which, location, forward, inverse=None))]
    pub fn register_secondary_axis(
        &mut self,
        which: &str,
        location: &str,
        forward: Py<PyAny>,
        inverse: Option<Py<PyAny>>,
    ) {
        let spec = SecondaryAxisSpec {
            forward,
            inverse,
            location: location.to_string(),
            label: String::new(),
        };
        if which == "y" {
            self.secondary_y = Some(spec);
        } else {
            self.secondary_x = Some(spec);
        }
    }

    /// 设置单个元素的 zorder（mpl Artist.set_zorder 语义子集——P1.3，2026-12-30）。
    ///
    /// `index` 为元素下标（绘图 API 调用序——与 elements/z_orders 对齐）；
    /// 越界静默忽略（防御：句柄失效场景与 remove 同约束——记录）。
    /// 渲染按 (zorder, 原序) 稳定排序：同 z 保持插入序，跨 z 低→高。
    /// 默认 zorder 按 mpl 类别映射（patch/fill=1、line/marker=2、text=3——
    /// 见各 push 点注释），显式设置覆盖默认。
    #[pyo3(signature = (index, z))]
    pub fn set_element_zorder(&mut self, index: usize, z: i32) {
        if index < self.z_orders.len() {
            self.z_orders[index] = z;
        }
    }

    /// 读取单个元素的 zorder（越界返回 None——防御）。
    pub fn get_element_zorder(&self, index: usize) -> Option<i32> {
        self.z_orders.get(index).copied()
    }

    /// 设置二级坐标轴的轴标签（由 _SecondaryAxis.set_xlabel/set_ylabel 回写）。
    pub fn set_secondary_label(&mut self, which: &str, label: &str) {
        if which == "y" {
            if let Some(spec) = &mut self.secondary_y {
                spec.label = label.to_string();
            }
        } else if let Some(spec) = &mut self.secondary_x {
            spec.label = label.to_string();
        }
    }

    /// mpl Axes.cla/clear 重置范围（_base.py __clear:1341）：children/
    /// title/轴标签/scale（回 linear）/ticks/grid/spine/margins/显式 limits
    /// 全部回到默认；stash 保留：轴可见性（axis_off ≈ mpl xaxis/yaxis
    /// visibility stash）与 patch 状态（facecolor）、结构性链接（self_py
    /// Python 对象链接 / twin_axes / projection）。实现镜像 Axes::new
    /// 默认值（单一事实来源——新增字段自动覆盖）。
    /// 子集：mpl 同时重置共享轴 scale——twin 链接保留不联动重置（记录）。
    pub fn cla(&mut self) {
        let self_py = self.self_py.take();
        let twin_axes = std::mem::take(&mut self.twin_axes);
        let is_twin_x = self.is_twin_x;
        let is_twin_y = self.is_twin_y;
        let axis_off = self.axis_off;
        let facecolor = std::mem::take(&mut self.facecolor);
        let projection = std::mem::take(&mut self.projection);
        // 第十三批：mpl cla 不移动轴——position（original/active）跨
        // clear 保持（Option<(f64×4)> Copy——直接复制）。
        let position = self.position;
        let position_override = self.position_override;
        *self = Axes::new();
        self.self_py = self_py;
        self.twin_axes = twin_axes;
        self.is_twin_x = is_twin_x;
        self.is_twin_y = is_twin_y;
        self.facecolor = facecolor;
        self.projection = projection;
        self.position = position;
        self.position_override = position_override;
        // mpl stash：轴可见性跨 clear 保留——rsplotlib 的 off 状态是
        // 分布式的（_axis_off 设 axis_off + spine/刻度标签/grid 隐藏 +
        // 背景透明），重施整份状态；仅保 axis_off 标志不够（spine/刻度
        // 标签会被重置恢复——实证：off+clear 渲染与 on 字节相同）。
        if axis_off {
            self._axis_off();
        }
    }

    /// mpl Axes.clear（_base.py:1483）：clear/cla 互为别名（mpl 按
    /// _subclass_uses_cla 分发——对 rsplotlib 单实现即同一操作）；
    /// mpl 主名入口。
    pub fn clear(&mut self) {
        self.cla();
    }

    #[pyo3(signature = (axis="both", labelsize=None, rotation=None, labelpad=None, color=None, labelcolor=None, bottom=None, top=None, left=None, right=None, labelbottom=None, labeltop=None, labelleft=None, labelright=None, which="major"))]
    #[allow(unused_variables)]
    #[allow(clippy::too_many_arguments)]
    /// mpl Axes.tick_params：刻度线与刻度标签样式。
    ///
    /// 参数:
    ///     axis: 'both'、'x'、'y'；which: 'major'、'minor'、'both'
    ///     labelsize/rotation/labelpad: 标签字号/旋转/边距
    ///     color/labelcolor: 刻度线色/标签色
    ///     bottom/top/left/right: 刻度线显隐；labelbottom 等: 标签显隐
    ///
    /// 示例:
    ///     >>> ax.tick_params(axis="y", labelsize=10, labelcolor="blue")
    ///     >>> ax.tick_params(top=False, right=True)  # 显隐刻度线
    pub fn tick_params(
        &mut self,
        axis: &str,
        labelsize: Option<f64>,
        rotation: Option<f64>,
        labelpad: Option<f64>,
        color: Option<String>,
        labelcolor: Option<String>,
        bottom: Option<bool>,
        top: Option<bool>,
        left: Option<bool>,
        right: Option<bool>,
        labelbottom: Option<bool>,
        labeltop: Option<bool>,
        labelleft: Option<bool>,
        labelright: Option<bool>,
        which: &str,
    ) {
        // axis 决定作用于哪条轴：'x' 仅 x、'y' 仅 y、'both'（默认）两者。
        // 对齐 matplotlib：bottom/top/labelbottom/labeltop 属 x 轴，left/right/labelleft/
        // labelright 属 y 轴；当 axis 与之不符时忽略（matplotlib 在内部 pop 掉）。
        // which 指定操作主刻度 ('major'，默认) 还是次刻度 ('minor')，当前只支持主刻度。
        let apply_x = axis == "x" || axis == "both";
        let apply_y = axis == "y" || axis == "both";
        if let Some(v) = labelsize {
            self.tick_labelsize = v;
        }
        if let Some(r) = rotation {
            if apply_x {
                self.x_tick_rotation = Some(r);
            }
            if apply_y {
                self.y_tick_rotation = Some(r);
            }
        }
        if let Some(p) = labelpad {
            if apply_x {
                self.x_tick_labelpad = Some(p);
            }
            if apply_y {
                self.y_tick_labelpad = Some(p);
            }
        }
        if let Some(c) = &color {
            if apply_x {
                self.x_tick_color = Some(c.clone());
            }
            if apply_y {
                self.y_tick_color = Some(c.clone());
            }
        }
        if let Some(c) = &labelcolor {
            if apply_x {
                self.x_tick_labelcolor = Some(c.clone());
            }
            if apply_y {
                self.y_tick_labelcolor = Some(c.clone());
            }
        }
        // 刻度线（marks）可见性
        if apply_x {
            if let Some(v) = bottom {
                self.tick_bottom = v;
            }
            if let Some(v) = top {
                self.tick_top = v;
            }
        }
        if apply_y {
            if let Some(v) = left {
                self.tick_left = v;
            }
            if let Some(v) = right {
                self.tick_right = v;
            }
        }
        // 刻度标签（labels）可见性
        if apply_x {
            if let Some(v) = labelbottom {
                self.label_bottom = v;
            }
            if let Some(v) = labeltop {
                self.label_top = v;
            }
        }
        if apply_y {
            if let Some(v) = labelleft {
                self.label_left = v;
            }
            if let Some(v) = labelright {
                self.label_right = v;
            }
        }
    }

    pub fn _axis_off(&mut self) {
        self.grid_visible = false;
        self.spine_top = false;
        self.spine_bottom = false;
        self.spine_left = false;
        self.spine_right = false;
        self.tick_bottom = false;
        self.tick_top = false;
        self.tick_left = false;
        self.tick_right = false;
        self.label_bottom = false;
        self.label_top = false;
        self.label_left = false;
        self.label_right = false;
        self.axis_off = true;
    }

    /// matplotlib 兼容：启用次刻度（major + minor）
    pub fn minorticks_on(&mut self) {
        self.minor_grid_visible = true;
        self.minor_grid_x_visible = true;
        self.minor_grid_y_visible = true;
    }

    /// matplotlib 兼容：禁用次刻度
    pub fn minorticks_off(&mut self) {
        self.minor_grid_visible = false;
        self.minor_grid_x_visible = false;
        self.minor_grid_y_visible = false;
    }

    /// 设置纵横比：'auto'（默认，填满子图框）、'equal'（X/Y 轴单位长度相同）、
    /// 数值比例（>0，如 2.0）或数值字符串。matplotlib 兼容：接受 str/float/int。
    ///
    /// mpl 扩参（2026-12-18——vswr_analyze.py set_aspect('equal', adjustable='box')
    /// 断点）：anchor/adjustable/numerically 接线签名——adjustable='box'/None 为
    /// 现有行为（数据区等比缩放居中——figure.rs aspect 消费）；'datalim'（mpl
    /// 扩展数据限语义）/显式 anchor（rsplotlib 恒中心锚 'C'）/numerically 未接线
    /// ——显式 UserWarning 不静默（P0-10 先例）。
    #[pyo3(signature = (aspect, anchor=None, adjustable=None, numerically=None))]
    pub fn set_aspect(
        &mut self,
        py: Python<'_>,
        aspect: &Bound<'_, PyAny>,
        anchor: Option<Bound<'_, PyAny>>,
        adjustable: Option<&str>,
        numerically: Option<bool>,
    ) -> PyResult<()> {
        if anchor.is_some() {
            let warnings = py.import("warnings")?;
            warnings.call_method1(
                "warn",
                ("set_aspect: anchor 参数暂未支持（rsplotlib 恒中心锚点 'C' 缩放），已忽略",),
            )?;
        }
        match adjustable.map(|a| a.to_ascii_lowercase()).as_deref() {
            Some("datalim") => {
                let warnings = py.import("warnings")?;
                warnings.call_method1(
                    "warn",
                    ("set_aspect: adjustable='datalim' 暂未支持（rsplotlib 为固定框内等比缩放——近似 'box' 行为），已忽略",),
                )?;
            }
            Some("box") | None => {}
            Some(other) => {
                return Err(pyo3::exceptions::PyValueError::new_err(format!(
                    "adjustable must be 'box', 'datalim' or None, got '{other}'"
                )));
            }
        }
        if numerically.is_some() {
            let warnings = py.import("warnings")?;
            warnings.call_method1(
                "warn",
                ("set_aspect: numerically 参数暂未支持（rsplotlib 无数值/字符串 aspect 区分调整），已忽略",),
            )?;
        }
        if let Ok(text) = aspect.extract::<String>() {
            self.aspect = parse_aspect(&text);
            return Ok(());
        }
        let value = aspect.extract::<f64>().map_err(|_| {
            pyo3::exceptions::PyTypeError::new_err(
                "aspect must be 'auto'/'equal', a numeric string, or a positive number",
            )
        })?;
        if value <= 0.0 || !value.is_finite() {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "aspect must be greater than 0",
            ));
        }
        self.aspect = Some(value);
        Ok(())
    }

    /// mpl Axis.set_major_locator：设置主刻度定位器（Python Locator 对象）。
    ///
    /// 示例:
    ///     >>> from rsplotlib.ticks.ticker import MultipleLocator
    ///     >>> ax.yaxis.set_major_locator(MultipleLocator(0.2))
    pub fn set_xaxis_major_locator(&mut self, locator: Py<PyAny>) {
        self.xaxis_major_locator = Some(locator);
    }

    pub fn set_xaxis_minor_locator(&mut self, locator: Py<PyAny>) {
        self.xaxis_minor_locator = Some(locator);
    }

    pub fn set_yaxis_major_locator(&mut self, locator: Py<PyAny>) {
        self.yaxis_major_locator = Some(locator);
    }

    pub fn set_yaxis_minor_locator(&mut self, locator: Py<PyAny>) {
        self.yaxis_minor_locator = Some(locator);
    }

    pub fn set_facecolor(&mut self, color: &str) {
        self.facecolor = color.to_string();
    }

    #[getter]
    /// mpl Axes.xaxis：返回 x 轴 Axis 句柄（yaxis 对称）。
    ///
    /// 示例:
    ///     >>> ax.xaxis.set_major_locator(MultipleLocator(1))
    ///     >>> ax.yaxis.get_majorticklabels()
    pub fn get_xaxis(&self, py: Python) -> PyResult<Py<Axis>> {
        let mut axis = Axis::new();
        axis.which = "x".to_string();
        axis.parent = self.self_py.as_ref().map(|p| p.clone_ref(py));
        Py::new(py, axis)
    }

    #[getter]
    /// mpl Axes.yaxis：返回 y 轴 Axis 句柄（与 xaxis 对称）。
    ///
    /// 示例:
    ///     >>> ax.yaxis.set_major_formatter(ScalarFormatter())
    pub fn get_yaxis(&self, py: Python) -> PyResult<Py<Axis>> {
        let mut axis = Axis::new();
        axis.which = "y".to_string();
        axis.parent = self.self_py.as_ref().map(|p| p.clone_ref(py));
        Py::new(py, axis)
    }

    #[doc = "返回 x 轴混合变换的标记 (x 取 data 坐标, y 取 axes 分数)。\n\n可作为 annotate 的 xycoords 传入, 语义同 matplotlib 的 ax.get_xaxis_transform()。"]
    pub fn get_xaxis_transform(&self) -> &'static str {
        "xaxis_transform"
    }

    #[doc = "返回 y 轴混合变换的标记 (x 取 axes 分数, y 取 data 坐标)。\n\n可作为 annotate 的 xycoords 传入, 语义同 matplotlib 的 ax.get_yaxis_transform()。"]
    pub fn get_yaxis_transform(&self) -> &'static str {
        "yaxis_transform"
    }

    #[getter]
    /// mpl Axes.patch：返回轴背景矩形 Patch 句柄（可设 facecolor 等）。
    ///
    /// 示例:
    ///     >>> ax.patch.set_facecolor("#f8f8f8")
    pub fn get_patch(&self, py: Python) -> PyResult<Py<Patch>> {
        let mut patch = Patch::new();
        patch.facecolor = self.facecolor.clone();
        patch.parent = self.self_py.as_ref().map(|p| p.clone_ref(py));
        Py::new(py, patch)
    }

    #[getter]
    /// mpl Axes.spines：返回四条轴脊的句柄字典（top/bottom/left/right）。
    ///
    /// 示例:
    ///     >>> ax.spines["top"].set_visible(False)   # 隐藏顶脊
    ///     >>> ax.spines["right"].set_color("gray")
    pub fn get_spines(&self, py: Python) -> PyResult<Py<SpineDict>> {
        let mut sd = SpineDict::new();
        for spine in &mut sd.spines {
            match spine.name.as_str() {
                "top" => spine.visible = self.spine_top,
                "bottom" => spine.visible = self.spine_bottom,
                "left" => spine.visible = self.spine_left,
                "right" => spine.visible = self.spine_right,
                _ => {}
            }
        }
        sd.parent = self.self_py.as_ref().map(|p| p.clone_ref(py));
        Py::new(py, sd)
    }

    fn subplots_adjust(
        &self,
        py: Python<'_>,
        left: Option<f64>,
        right: Option<f64>,
        bottom: Option<f64>,
        top: Option<f64>,
        wspace: Option<f64>,
        hspace: Option<f64>,
    ) {
        if let Ok(fig) = crate::figure::figure::get_current_figure(py) {
            fig.borrow_mut()
                .subplots_adjust(left, right, bottom, top, wspace, hspace);
        }
    }
}

impl Axes {
    pub fn compute_bounds(&self) -> ((f64, f64), (f64, f64)) {
        if self.projection.eq_ignore_ascii_case("polar") {
            if let Some((y_min, y_max)) = self.ylim {
                let bound = y_max.max(y_min.abs()).max(1.0);
                let margin = bound * 0.25;
                let bound = bound + margin;
                return ((-bound, bound), (-bound, bound));
            }

            if let Some(bounds) = self.polar_bounds {
                return bounds;
            }

            let mut max_r = 0.0;
            for elem in &self.elements {
                match elem {
                    PlotElement::Line { y, .. } => {
                        for &r in y {
                            if r > max_r {
                                max_r = r;
                            }
                        }
                    }
                    PlotElement::Scatter { y, .. } => {
                        for &r in y {
                            if r > max_r {
                                max_r = r;
                            }
                        }
                    }
                    _ => {}
                }
            }
            max_r = max_r.max(1.0);
            let margin = max_r * 0.25;
            let bound = max_r + margin;
            ((-bound, bound), (-bound, bound))
        } else {
            let ((mut x_min, mut x_max), (mut y_min, mut y_max)) =
                crate::figure::axes_bounds::compute_bounds(
                    &self.elements,
                    self.xlim,
                    self.ylim,
                    // P0-14：AxisScale 直传（替代 xlog/ylog bool 推导）
                    self.xscale,
                    self.yscale,
                    // P2.9 brokenaxes（2026-12-31）：断裂轴组合（与渲染管线同款）
                    self.x_broken.as_ref(),
                    self.y_broken.as_ref(),
                    self.xmargin,
                    self.ymargin,
                );
            // 应用轴反转
            if self.x_axis_inverted {
                std::mem::swap(&mut x_min, &mut x_max);
            }
            if self.y_axis_inverted {
                std::mem::swap(&mut y_min, &mut y_max);
            }
            ((x_min, x_max), (y_min, y_max))
        }
    }

    fn render_polar<DB: DrawingBackend>(
        &self,
        _py: Python<'_>,
        chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
        (x_min, x_max): (f64, f64),
        (y_min, y_max): (f64, f64),
        font_scale: f64,
        marker_scale: f64,
        _bitmap: bool,
        _ss: f64,
    ) -> PyResult<()>
    where
        DB::ErrorType: 'static,
    {
        let center_x = 0.0;
        let center_y = 0.0;

        let max_r = if let Some((_, y_max)) = self.ylim {
            y_max
        } else {
            // 从数据元素中计算最大半径，与 compute_bounds 保持一致
            let mut max_r = 0.0;
            for elem in &self.elements {
                match elem {
                    PlotElement::Line { y, .. } => {
                        for &r in y {
                            if r > max_r {
                                max_r = r;
                            }
                        }
                    }
                    PlotElement::Scatter { y, .. } => {
                        for &r in y {
                            if r > max_r {
                                max_r = r;
                            }
                        }
                    }
                    _ => {}
                }
            }
            max_r.max(1.0)
        };

        let grid_color = self
            .grid_color
            .as_deref()
            .and_then(|c| parse_color(c, 0).ok())
            .unwrap_or(RgbColor(192, 192, 192));
        let grid_lw = self.grid_linewidth.unwrap_or(0.5);
        let grid_style: ShapeStyle =
            to_plotters_color(grid_color).stroke_width(grid_lw.round().max(1.0) as u32);

        // 根据 max_r 动态生成圆环刻度值，标签与实际位置 1:1 对应
        // 选择步长使圆环数量在 4-6 个之间
        let step = if max_r <= 0.5 {
            0.1
        } else if max_r <= 1.0 {
            0.2
        } else if max_r <= 2.0 {
            0.5
        } else {
            (max_r / 5.0).ceil() * 1.0
        };
        let num_rings = (max_r / step).floor() as usize;
        let ring_values: Vec<f64> = (1..=num_rings).map(|i| step * i as f64).collect();
        // 添加一个额外的最外圈圆环（不显示标签），提供额外留白
        let mut ring_radii: Vec<f64> = ring_values.clone();
        ring_radii.push(max_r * 1.2);
        let outer_r = max_r * 1.2;

        for &r in &ring_radii {
            let mut points = Vec::new();
            for angle in 0..=360 {
                let theta = angle as f64 * std::f64::consts::PI / 180.0;
                let x = center_x + r * theta.cos();
                let y = center_y + r * theta.sin();
                points.push((x, y));
            }
            chart
                .draw_series(std::iter::once(PathElement::new(points, grid_style)))
                .map_err(|e| {
                    PyRuntimeError::new_err(format!("Failed to draw polar ring: {}", e))
                })?;
        }

        let num_radial = 12;
        let angle_labels = [
            "0", "30", "60", "90", "120", "150", "180", "210", "240", "270", "300", "330",
        ];
        let label_font_size = font_scale * 18.0;
        let label_color = RGBColor(80, 80, 80);

        for (i, label) in angle_labels.iter().enumerate() {
            let theta = i as f64 * 2.0 * std::f64::consts::PI / num_radial as f64;
            let x_end = center_x + outer_r * theta.cos();
            let y_end = center_y + outer_r * theta.sin();
            chart
                .draw_series(std::iter::once(PathElement::new(
                    vec![(center_x, center_y), (x_end, y_end)],
                    grid_style,
                )))
                .map_err(|e| {
                    PyRuntimeError::new_err(format!("Failed to draw radial line: {}", e))
                })?;

            let label_r = match i {
                0 | 3 | 6 | 9 | 4 => outer_r * 1.05,
                1 | 2 => outer_r * 1.03,
                5 | 7 | 8 => outer_r * 1.08,
                10 | 11 => outer_r * 1.1,
                _ => outer_r * 1.08,
            };
            let label_x = center_x + label_r * theta.cos();
            let label_y = center_y + label_r * theta.sin();
            let (h_align, v_align) = match i {
                0 => (HAlign::Left, VAlign::Center),
                3 => (HAlign::Center, VAlign::Center),
                6 => (HAlign::Right, VAlign::Center),
                9 => (HAlign::Center, VAlign::Top),
                1 | 2 => (HAlign::Left, VAlign::Center),
                4 | 5 => (HAlign::Center, VAlign::Center),
                7 | 8 => (HAlign::Center, VAlign::Center),
                10 | 11 => (HAlign::Center, VAlign::Center),
                _ => (HAlign::Right, VAlign::Center),
            };
            crate::utils::mathtext::draw_math_chart(
                chart,
                label_x,
                label_y,
                label,
                label_font_size,
                label_color,
                None,
                h_align,
                v_align,
                0.0,
                0.0,
                0.0,
                None,
                -outer_r * 1.2,
                outer_r * 1.2,
                -outer_r * 1.2,
                outer_r * 1.2,
                false,
            )
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw angle label: {}", e)))?;
        }

        for (&r, &val) in ring_radii.iter().zip(ring_values.iter()) {
            let label_x = center_x + r * 1.02;
            let label_y = center_y;
            let label_text = format!("{:.2}", val);
            crate::utils::mathtext::draw_math_chart(
                chart,
                label_x,
                label_y,
                &label_text,
                label_font_size / 2.0,
                label_color,
                None,
                HAlign::Left,
                VAlign::Center,
                0.0,
                0.0,
                0.0,
                None,
                -max_r,
                max_r,
                -max_r,
                max_r,
                false,
            )
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw radius label: {}", e)))?;
        }

        for elem in &self.elements {
            match elem {
                PlotElement::Line {
                    x,
                    y,
                    color,
                    linewidth,
                    linestyle,
                    marker,
                    markersize,
                    markerfacecolor,
                    markeredgecolor,
                    color_idx,
                    ..
                } => {
                    let col = parse_color(color, *color_idx).unwrap_or(default_color(*color_idx));
                    let rgb = to_plotters_color(col);

                    if linestyle != " " {
                        let mut points = Vec::new();
                        for i in 0..x.len() {
                            let theta = x[i];
                            let r = y[i];
                            let px = center_x + r * theta.cos();
                            let py = center_y + r * theta.sin();
                            points.push((px, py));
                        }
                        let lw_px = ((*linewidth) * font_scale).max(1.0).round() as u32;
                        let line_style: ShapeStyle = rgb.stroke_width(lw_px);
                        chart
                            .draw_series(LineSeries::new(points, line_style))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!("Failed to draw line: {}", e))
                            })?;
                    }

                    if let Some(marker_val) = marker {
                        let ms = markersize.unwrap_or(6.0);
                        let fc = markerfacecolor.clone().unwrap_or_else(|| color.clone());
                        let ec = markeredgecolor.clone().unwrap_or_else(|| color.clone());
                        let fc_col = parse_color(&fc, 0).unwrap_or(col);
                        let ec_col = parse_color(&ec, 0).unwrap_or(col);
                        let fc_rgb = to_plotters_color(fc_col);
                        let ec_rgb = to_plotters_color(ec_col);
                        for i in 0..x.len() {
                            let theta = x[i];
                            let r = y[i];
                            let px = center_x + r * theta.cos();
                            let py = center_y + r * theta.sin();
                            crate::core::marker::draw_marker(
                                chart,
                                marker_val,
                                px,
                                py,
                                ms * marker_scale,
                                fc_rgb,
                                ec_rgb,
                                1.0,
                                0.0,
                            )?;
                        }
                    }
                }
                PlotElement::Scatter {
                    x, y, c, marker, s, ..
                } => {
                    let col = parse_color(c, 0).unwrap_or(default_color(0));
                    let rgb = to_plotters_color(col);
                    for i in 0..x.len() {
                        let theta = x[i];
                        let r = y[i];
                        let px = center_x + r * theta.cos();
                        let py = center_y + r * theta.sin();
                        crate::core::marker::draw_marker(
                            chart,
                            marker,
                            px,
                            py,
                            *s * marker_scale,
                            rgb,
                            rgb,
                            1.0,
                            0.0,
                        )?;
                    }
                }
                PlotElement::Text {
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
                    dx: _,
                    dy: _,
                    bbox: _,
                    visible,
                    effects: _,   // 极坐标臂不消费 patheffects（子集——记录）
                    transform: _, // 极坐标臂不消费 transform（子集——记录）
                    clip_on: _,   // 极坐标臂不消费 clip_on（子集——记录）
                    clip_path: _, // 极坐标臂不消费 clip_path（子集——记录）
                } => {
                    // P0-3 子集：不可见文本不绘制（mpl Artist.set_visible）
                    if !*visible {
                        continue;
                    }
                    let theta = *x;
                    let r = *y;
                    let px = center_x + r * theta.cos();
                    let py = center_y + r * theta.sin();
                    if !px.is_finite() || !py.is_finite() {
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
                    let rgb = to_plotters_color(*color);
                    crate::utils::mathtext::draw_math_chart(
                        chart,
                        px,
                        py,
                        text,
                        fs,
                        rgb,
                        font_family.clone().as_deref(),
                        h_align,
                        v_align,
                        *rotation,
                        0.0,
                        0.0,
                        None,
                        -max_r,
                        max_r,
                        -max_r,
                        max_r,
                        crate::utils::mathtext::is_bold_weight(font_weight.as_deref()),
                    )
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw text: {}", e)))?;
                }
                _ => {}
            }
        }

        // 渲染图例（极坐标图）
        if !self.legend_labels.is_empty() {
            let legend_facecolor = self
                .legend_facecolor
                .as_deref()
                .map(|c| parse_color(c, 0).unwrap_or(RgbColor(255, 255, 255)));
            let legend_edgecolor = self
                .legend_edgecolor
                .as_deref()
                .map(|c| parse_color(c, 0).unwrap_or(RgbColor(180, 180, 180)));
            crate::figure::axes_legend::draw_legend(
                chart,
                self.legend_loc.as_ref(),
                &self.legend_labels,
                &self.elements,
                font_scale,
                x_min,
                x_max,
                y_min,
                y_max,
                AxisScale::Linear, // 极坐标无尺度（P0-14）
                AxisScale::Linear,
                legend_facecolor,
                self.legend_framealpha,
                legend_edgecolor,
                self.legend_fontsize,
                self.legend_ncol,
                self.legend_frameon,
                self.legend_shadow,
                self.legend_title.as_deref(),
                self.legend_title_fontsize,
                self.legend_labelcolor.as_deref(),
                self.legend_borderpad,
                self.legend_labelspacing,
                self.legend_handlelength,
                self.legend_handletextpad,
                self.legend_columnspacing,
                self.legend_bbox_to_anchor,
            )?;
        }

        Ok(())
    }

    pub fn render<DB: DrawingBackend>(
        &self,
        py: Python<'_>,
        chart: &mut ChartContext<DB, Cartesian2d<RangedCoordf64, RangedCoordf64>>,
        (x_min, x_max): (f64, f64),
        (y_min, y_max): (f64, f64),
        font_scale: f64,
        marker_scale: f64,
        fill_bg: bool,
        bitmap: bool,
        ss: f64,
        _subplot_info: Option<&(f64, f64, f64, f64)>,
    ) -> PyResult<()>
    where
        DB::ErrorType: 'static,
    {
        // 仅主轴填充背景，twin axes 不填充以避免覆盖主轴数据
        // 当 axis("off") 被调用时，子图背景设为透明（不填充）
        if fill_bg && !self.axis_off {
            let bg_color = parse_color(&self.facecolor, 0).unwrap_or(RgbColor(255, 255, 255));
            chart
                .plotting_area()
                .fill(&to_plotters_color(bg_color))
                .map_err(|e| {
                    PyRuntimeError::new_err(format!("Failed to fill background: {}", e))
                })?;
        }

        // 在 chart 进入可变借用前，先取出绘图区像素尺寸（用于判断副刻度密度）
        let (plot_pixel_width, plot_pixel_height) = {
            let dim = chart.plotting_area().dim_in_pixel();
            (dim.0, dim.1)
        };

        let is_polar = self.projection.eq_ignore_ascii_case("polar");
        // P0-14：AxisScale（Copy）替代 xlog/ylog bool
        let xs = self.xscale;
        let ys = self.yscale;

        if is_polar {
            self.render_polar(
                py,
                chart,
                (x_min, x_max),
                (y_min, y_max),
                font_scale,
                marker_scale,
                bitmap,
                ss,
            )?;
        } else {
            let x_tick_font_size = scale_font(self.tick_labelsize, font_scale);

            let ticks_info = crate::figure::axes_mesh::compute_ticks(
                py,
                &self.xticks_val,
                &self.yticks_val,
                &self.xaxis_major_locator,
                &self.yaxis_major_locator,
                &self.xaxis_minor_locator,
                &self.yaxis_minor_locator,
                x_min,
                x_max,
                y_min,
                y_max,
                plot_pixel_width,
                plot_pixel_height,
                self.minor_grid_x_visible,
                self.minor_grid_y_visible,
                self.minor_grid_visible,
                x_tick_font_size,
                xs,
            );

            // 计算网格线颜色/线宽/样式
            let grid_style = crate::figure::axes_mesh::compute_grid_style(
                &self.grid_color,
                self.grid_linewidth,
                &self.grid_linestyle,
                self.grid_alpha,
                &self.minor_grid_color,
                self.minor_grid_linewidth,
                &self.minor_grid_linestyle,
            );

            // 配置并绘制 mesh（与 ChartContext 的借用密切相关，必须内联）
            {
                let frame_color = parse_color(&self.spine_color, 0).unwrap_or(RgbColor(0, 0, 0));
                let frame_lw = self.spine_linewidth.round().max(1.0) as u32;
                let frame_style: ShapeStyle = to_plotters_color(frame_color).stroke_width(frame_lw);
                let label_size: f64 = scale_font(self.tick_labelsize, font_scale);
                // plotters 的 configure_mesh 只有单一 axis_desc_style（x_desc 与 y_desc 共用），
                // 无法给 xlabel/ylabel 各自设样式。这里让二者共用一套：优先采用 xlabel 的
                // fontdict（family/size/color），其次 ylabel，最后回退默认。TextStyle 借用
                // desc_family 字符串，故其必须与 mesh_builder 同作用域。
                let x_has_custom = self.xlabel_family.is_some()
                    || self.xlabel_fontsize > 0.0
                    || !(self.xlabel_color.0 == 0
                        && self.xlabel_color.1 == 0
                        && self.xlabel_color.2 == 0)
                    || crate::utils::mathtext::is_bold_weight(self.xlabel_fontweight.as_deref());
                let y_has_custom = self.ylabel_family.is_some()
                    || self.ylabel_fontsize > 0.0
                    || !(self.ylabel_color.0 == 0
                        && self.ylabel_color.1 == 0
                        && self.ylabel_color.2 == 0)
                    || crate::utils::mathtext::is_bold_weight(self.ylabel_fontweight.as_deref());
                // 2026-12-19：desc_bold 与 family/size/color 同套选择（x 优先、
                // y 次之）——fontweight='bold' 显式加粗接线内置 desc 路径
                let (desc_family_opt, desc_fontsize, desc_color, desc_bold) = if x_has_custom {
                    (
                        self.xlabel_family.clone(),
                        self.xlabel_fontsize,
                        self.xlabel_color,
                        crate::utils::mathtext::is_bold_weight(self.xlabel_fontweight.as_deref()),
                    )
                } else if y_has_custom {
                    (
                        self.ylabel_family.clone(),
                        self.ylabel_fontsize,
                        self.ylabel_color,
                        crate::utils::mathtext::is_bold_weight(self.ylabel_fontweight.as_deref()),
                    )
                } else {
                    (None, 0.0, RgbColor(0, 0, 0), false)
                };
                // family：显式指定优先，否则按标签文本自动选字（含 CJK 回退）。
                let desc_text = if !self.xlabel.is_empty() {
                    self.xlabel.as_str()
                } else {
                    self.ylabel.as_str()
                };
                let axis_desc_family =
                    font_stack::resolve_font_family(desc_text, desc_family_opt.as_deref());
                // 默认回退（无显式 fontsize）乘 AXIS_LABEL_FONT_SCALE（2026-12-19
                // ——轴标签缩小 15%）；显式 fontsize 原值。label_size 是像素字号
                // （scale_font 已 round 到整数），直接 ×0.85 后再 round。
                let axis_desc_size = if desc_fontsize > 0.0 {
                    scale_font(desc_fontsize, font_scale)
                } else {
                    (label_size * AXIS_LABEL_FONT_SCALE).round()
                };
                let axis_desc_rgb = to_plotters_color(desc_color);
                // 类别型 x 轴：同时提供刻度位置 (xticks_val) 与字符串标签 (xtick_labels) 时，
                // 把落在这些位置的刻度渲染成对应字符串（如柱状图的类别名），其余刻度回退为
                // 数值格式。plotters 仅按数量自动布点，故用位置匹配 (容差 1e-6) 做映射。
                // 在 mesh_builder 之前声明，保证其生命周期长于持有其引用的 builder。
                let xtick_label_map: Vec<(f64, String)> =
                    match (&self.xticks_val, &self.xtick_labels) {
                        (Some(ticks), Some(labels)) => {
                            ticks.iter().cloned().zip(labels.iter().cloned()).collect()
                        }
                        // 第三批（2026-12-05）：mpl 无「须先 set_xticks」顺序
                        // 要求——labels 未配固定刻度时与自动刻度按序对齐（mpl
                        // set_ticklabels 语义；长度不匹配 zip 截断——子集记录）。
                        (None, Some(labels)) => ticks_info
                            .xticks
                            .iter()
                            .cloned()
                            .zip(labels.iter().cloned())
                            .collect(),
                        _ => Vec::new(),
                    };
                let has_xcat = !xtick_label_map.is_empty();
                // 步长自适应小数位（mpl 对齐——从 xticks 序列推导步长）
                let x_step = crate::figure::axes_mesh::tick_step(&ticks_info.xticks);
                let x_cat_fmt = move |v: &f64| -> String {
                    for (t, l) in &xtick_label_map {
                        if (t - *v).abs() < 1e-6 {
                            return crate::utils::mathtext::to_plain(l);
                        }
                    }
                    crate::figure::axes_mesh::format_linear_tick_step(*v, x_step)
                };
                // 类别型 y 轴：与 x 轴对称（如 barh 的类别名），落在 yticks_val 位置的刻度渲染
                // 为对应字符串标签，其余回退数值格式。
                let ytick_label_map: Vec<(f64, String)> =
                    match (&self.yticks_val, &self.ytick_labels) {
                        (Some(ticks), Some(labels)) => {
                            ticks.iter().cloned().zip(labels.iter().cloned()).collect()
                        }
                        // 顺序要求修复（与 x 轴对称，第三批）
                        (None, Some(labels)) => ticks_info
                            .yticks
                            .iter()
                            .cloned()
                            .zip(labels.iter().cloned())
                            .collect(),
                        _ => Vec::new(),
                    };
                let has_ycat = !ytick_label_map.is_empty();
                let y_step = crate::figure::axes_mesh::tick_step(&ticks_info.yticks);
                let y_cat_fmt = move |v: &f64| -> String {
                    for (t, l) in &ytick_label_map {
                        if (t - *v).abs() < 1e-6 {
                            return crate::utils::mathtext::to_plain(l);
                        }
                    }
                    crate::figure::axes_mesh::format_linear_tick_step(*v, y_step)
                };
                // 主刻度线像素长度（matplotlib 风格，向外）。plotters 中 label_dist = 2*tick_px。
                let tick_px = (3.5 * font_scale).round().max(1.0) as i32;
                // 仅主轴（非 twin）的底部 x 轴：抑制 plotters 内置刻度标签文本，改在 mesh
                // 绘制后手动绘制，使标签相对 plotters 默认位置再下移 2 个最终像素（渲染像素 =
                // round(2*ss)）。刻度线仍由 plotters 在相同 key points 处绘制，保证标签与刻度线
                // 水平对齐。twin 轴的 x 标签在顶部，位置不同，故不处理。
                let x_axis_on = self.spine_bottom || self.spine_top;
                let y_axis_on = self.spine_left || self.spine_right;
                // 刻度线（marks）/ 刻度标签（labels）各侧独立可见性。plotters 仅渲染底部 x、
                // 左侧 y（top/right 无刻度），故以 bottom/left 为准；label* 控制标签、tick* 控制线。
                let x_labels_visible = self.label_bottom;
                let y_labels_visible = self.label_left;
                let x_marks_visible = self.tick_bottom;
                let y_marks_visible = self.tick_left;
                // 用户显式设置空刻度（plt.xticks([]) / plt.yticks([])）：此时最终刻度为空，
                // 应完全不画刻度线与刻度值（包括 0），而不是回退到默认最少 2 个标签。
                let x_ticks_empty = ticks_info.xticks.is_empty();
                let y_ticks_empty = ticks_info.yticks.is_empty();
                let do_manual_x = !self.is_twin_x
                    && !self.is_twin_y
                    && x_axis_on
                    && x_labels_visible
                    && !x_ticks_empty;
                // 取 plotters 实际用于底部 x 标签的 key points（与刻度线位置一致）。
                let x_key_points: Vec<f64> = if do_manual_x {
                    let n_x = ticks_info.xticks.len().max(2);
                    chart
                        .plotting_area()
                        .as_coord_spec()
                        .x_spec()
                        .key_points(BoldPoints(n_x))
                } else {
                    Vec::new()
                };

                // tick_params(labelcolor=...) 刻度标签颜色（默认黑）；x/y 各自解析。
                let x_label_rgb = self
                    .x_tick_labelcolor
                    .as_deref()
                    .and_then(|s| parse_color(s, 0).ok())
                    .map(to_plotters_color)
                    .unwrap_or(BLACK);
                let y_label_rgb = self
                    .y_tick_labelcolor
                    .as_deref()
                    .and_then(|s| parse_color(s, 0).ok())
                    .map(to_plotters_color)
                    .unwrap_or(BLACK);
                // tick_params(color=...) 刻度线颜色：plotters mesh 的 axis_style 会把刻度线
                // 与轴线、且 x/y 一并染色，无法逐轴独立控制。故对设置了颜色的一侧关闭 plotters
                // 内置刻度线（set_tick_mark_size=0），改用手动短线覆盖（仅对该侧生效，轴线保持默认色）。
                let x_tick_style: Option<ShapeStyle> = self
                    .x_tick_color
                    .as_deref()
                    .and_then(|s| parse_color(s, 0).ok())
                    .map(|c| to_plotters_color(c).stroke_width(frame_lw));
                let y_tick_style: Option<ShapeStyle> = self
                    .y_tick_color
                    .as_deref()
                    .and_then(|s| parse_color(s, 0).ok())
                    .map(|c| to_plotters_color(c).stroke_width(frame_lw));
                let do_manual_y_ticks = y_tick_style.is_some()
                    && !self.is_twin_x
                    && !self.is_twin_y
                    && (self.spine_left || self.spine_right)
                    && (self.tick_left || self.tick_right)
                    && !y_ticks_empty;
                // Y 轴标签手动绘制条件：
                // 1. 所有 spine 隐藏时（plotters disable_y_axis 移除内置 y 标签）
                // 2. 设置了 yaxis_major_formatter 时（需用 formatter 替代默认 format_linear_tick）
                let do_manual_y_labels = !self.is_twin_x
                    && !self.is_twin_y
                    && y_labels_visible
                    && !y_ticks_empty
                    && (!y_axis_on || self.yaxis_major_formatter.is_some());
                let y_key_points: Vec<f64> = if do_manual_y_ticks || do_manual_y_labels {
                    let n_y = ticks_info.yticks.len().max(2);
                    chart
                        .plotting_area()
                        .as_coord_spec()
                        .y_spec()
                        .key_points(BoldPoints(n_y))
                } else {
                    Vec::new()
                };

                let mut mesh_builder = chart.configure_mesh();
                mesh_builder
                    .x_labels(
                        if x_ticks_empty || (!x_labels_visible && !x_marks_visible) {
                            0
                        } else {
                            ticks_info.xticks.len().max(2)
                        },
                    )
                    .y_labels(
                        if y_ticks_empty || (!y_labels_visible && !y_marks_visible) {
                            0
                        } else {
                            ticks_info.yticks.len().max(2)
                        },
                    )
                    .x_label_style(("sans-serif", label_size).into_font().color(&x_label_rgb))
                    .y_label_style(("sans-serif", label_size).into_font().color(&y_label_rgb))
                    .bold_line_style(frame_style);

                // xlabel/ylabel 用 plotters 内置 x_desc/y_desc 自动定位，共用 axis_desc_style。
                // 但 plotters 只能居中；当 loc 非居中时，此处传空串禁用内置绘制，
                // 改由 figure.rs 在 root 上按绝对像素手动绘制（见 axes_title::draw_{x,y}label_manual）。
                // 居中且**含数学 IR** 的标签同样传空串禁用内置绘制，改由 figure.rs 走二维排版引擎
                // （xlabel 水平二维；ylabel 旋转二维），以真实呈现上/下标、分式、根号等。
                // 仅「居中 + 纯文本」才由 plotters 内置绘制。
                let x_desc_text = if self.xlabel_loc == "center"
                    && !crate::utils::mathtext::contains_ir(&self.xlabel)
                {
                    self.xlabel.clone()
                } else {
                    String::new()
                };
                let y_desc_text = if self.ylabel_loc == "center"
                    && !crate::utils::mathtext::contains_ir(&self.ylabel)
                {
                    self.ylabel.clone()
                } else {
                    String::new()
                };
                mesh_builder
                    .x_desc(x_desc_text)
                    .y_desc(y_desc_text)
                    .axis_desc_style({
                        // 2026-12-19：fontweight='bold' 显式加粗（FontDesc.style
                        // 在 .color() 前应用——TextStyle 无 style 方法）
                        let font = (axis_desc_family.as_str(), axis_desc_size).into_font();
                        let font = if desc_bold {
                            font.style(plotters::style::FontStyle::Bold)
                        } else {
                            font
                        };
                        font.color(&axis_desc_rgb)
                    });

                // 逐轴独立尺度格式化（P0-14 重构：此前 ylog=false 时 else 分支
                // 把 x 轴 log 格式覆盖回 linear——xlog-only 路径刻度标签被错误
                // 格式化；format_tick_value 统一 linear/log/symlog）
                // let 绑定延长闭包生命周期（内联 &move 临时值语句末析构，E0716）
                let x_scale_fmt = move |v: &f64| format_tick_value(&xs, *v, x_step);
                let y_scale_fmt = move |v: &f64| format_tick_value(&ys, *v, y_step);
                mesh_builder.x_label_formatter(&x_scale_fmt);
                mesh_builder.y_label_formatter(&y_scale_fmt);
                // 类别标签覆盖 x 轴数值格式（plotters 后一次 x_label_formatter 覆盖前一次）。
                if has_xcat {
                    mesh_builder.x_label_formatter(&x_cat_fmt);
                }
                // 类别标签覆盖 y 轴数值格式（barh 等场景）。
                if has_ycat {
                    mesh_builder.y_label_formatter(&y_cat_fmt);
                }

                if !self.spine_bottom && !self.spine_top {
                    mesh_builder.disable_x_axis();
                }
                if !self.spine_left && !self.spine_right {
                    mesh_builder.disable_y_axis();
                }

                // matplotlib 风格刻度线：向外、长度约 3.5pt（正值 = 向外）。plotters 默认刻度长为
                // 绘图区 5%，本项目自定义布局下极短（~1px），故显式设为固定像素 tick_px。
                // draw_impl 中 label_dist = 2*tick_size：仅当 spine 存在却要隐藏刻度线
                // （bottom/left=False）时把该侧尺寸置 0；spine 本身不可见时刻度线已随之消失，
                // 仍保留 tick_px 以维持标签与边框间距（否则 label_dist=0 会让标签贴到边）。
                let x_tick_sz = if !x_marks_visible && x_axis_on {
                    0
                } else {
                    tick_px
                };
                let y_tick_sz = if !y_marks_visible && y_axis_on {
                    0
                } else {
                    tick_px
                };
                mesh_builder
                    .set_tick_mark_size(LabelAreaPosition::Bottom, x_tick_sz)
                    .set_tick_mark_size(LabelAreaPosition::Left, y_tick_sz);

                // x 标签：do_manual_x 时改为手动绘制（空串抑制内置文本，刻度线保留）；
                // labelbottom=False 时同样置空以隐藏底部 x 标签。
                if do_manual_x || !x_labels_visible {
                    mesh_builder.x_label_formatter(&|_: &f64| String::new());
                }
                // labelleft=False：隐藏左侧 y 标签（y 标签由 plotters 直接绘制，置空即可）。
                // do_manual_y_labels 时也置空，改由手动绘制标签（支持 yaxis_major_formatter）。
                if !y_labels_visible || do_manual_y_labels {
                    mesh_builder.y_label_formatter(&|_: &f64| String::new());
                }

                // 手动绘制 mesh：禁用内置网格线（由 axes_grid 模块统一绘制）
                mesh_builder
                    .disable_x_mesh()
                    .disable_y_mesh()
                    .draw()
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to draw mesh: {}", e)))?;
                // mesh 绘制完成后释放 mesh_builder 对 chart 的可变借用，以便后续手动叠画
                // 刻度标签 / 刻度线（x 手动标签、x/y 彩色刻度覆盖）。
                drop(mesh_builder);

                // 手动绘制底部 x 刻度标签：相对 plotters 默认位置（label_dist = 2*tick_px）
                // 再向下偏移 2 个最终像素（渲染像素 = round(2*ss)）。锚点 (t, y_min) 映射到
                // 绘图区底边，Text 的像素偏移 (0, offset_y) 使文字顶端下移，与刻度线对齐。
                // 支持 rotation（旋转角度）和 labelpad（标签与轴的距离）。
                if do_manual_x {
                    let (x_lo, x_hi) = (x_min.min(x_max), x_min.max(x_max));
                    // 若设置了主刻度 formatter（如 ConciseDateFormatter），一次性对落在数据区内
                    // 的刻度点调用 format_ticks 生成标签（其粒度依赖整体跨度），再按顺序取用。
                    let vis_points: Vec<f64> = x_key_points
                        .iter()
                        .cloned()
                        .filter(|t| *t >= x_lo && *t <= x_hi)
                        .collect();
                    let fmt_labels: Option<Vec<String>> =
                        self.xaxis_major_formatter.as_ref().and_then(|fmt| {
                            let pts = PyList::new(py, vis_points.iter().copied()).ok()?;
                            fmt.bind(py)
                                .call_method1("format_ticks", (pts,))
                                .ok()?
                                .extract::<Vec<String>>()
                                .ok()
                        });
                    // 2026-12-19：恢复 2*tick_px（与 subplot_x_label_area 预算
                    // label_dist 同步；此前 1*tick_px 是误判根因——内容区偏小
                    // 真因是 tight 裁剪边距过大）
                    let base_offset_y = tick_px * 2 + (2.0 * ss).round() as i32;
                    let labelpad_offset = self
                        .x_tick_labelpad
                        .map(|p| (p * ss).round() as i32)
                        .unwrap_or(0);
                    let offset_y = base_offset_y + labelpad_offset;
                    let rotation = self.x_tick_rotation.unwrap_or(0.0);
                    let text_style: TextStyle = ("sans-serif", label_size)
                        .into_font()
                        .color(&x_label_rgb)
                        .pos(Pos::new(HPos::Center, VPos::Top));
                    let mut vis_i = 0usize;
                    for &t in &x_key_points {
                        if t < x_lo || t > x_hi {
                            continue;
                        }
                        let text = if let Some(labels) = &fmt_labels {
                            labels.get(vis_i).cloned().unwrap_or_else(|| {
                                crate::figure::axes_mesh::format_linear_tick_step(t, x_step)
                            })
                        } else if !xs.is_linear() {
                            // P0-14：统一尺度格式化（log 幂标签 / symlog inverse）
                            format_tick_value(&xs, t, x_step)
                        } else if has_xcat {
                            x_cat_fmt(&t)
                        } else {
                            crate::figure::axes_mesh::format_linear_tick_step(t, x_step)
                        };
                        vis_i += 1;
                        crate::utils::glyph_cache::set_current_rotation(rotation);
                        chart
                            .draw_series(std::iter::once(
                                plotters::element::EmptyElement::at((t, y_min))
                                    + plotters::element::Text::new(
                                        text,
                                        (0, offset_y),
                                        text_style.clone(),
                                    ),
                            ))
                            .map_err(|e| {
                                crate::utils::glyph_cache::set_current_rotation(0.0);
                                PyRuntimeError::new_err(format!(
                                    "Failed to draw x tick label: {}",
                                    e
                                ))
                            })?;
                        crate::utils::glyph_cache::set_current_rotation(0.0);
                        // tick_params(color=...): 在 plotters 黑刻度线上叠画同几何的彩色短线覆盖之
                        // （向外 tick_px 像素，锚点为绘图区底边）。保留 plotters 刻度尺寸不动，
                        // 避免改变标签间距。
                        if let Some(style) = &x_tick_style {
                            chart
                                .draw_series(std::iter::once(
                                    plotters::element::EmptyElement::at((t, y_min))
                                        + plotters::element::PathElement::new(
                                            vec![(0, 0), (0, tick_px)],
                                            *style,
                                        ),
                                ))
                                .map_err(|e| {
                                    PyRuntimeError::new_err(format!(
                                        "Failed to draw x tick mark: {}",
                                        e
                                    ))
                                })?;
                        }
                    }
                }

                // tick_params(color=...) 的 y 侧：在 plotters 左侧黑刻度线上叠画同几何彩色短线
                // （向外 tick_px 像素，锚点为绘图区左边）。y 标签仍由 plotters 绘制（其颜色见
                // y_label_style），此处仅覆盖刻度线，不改变标签间距。
                if do_manual_y_ticks && let Some(style) = &y_tick_style {
                    let (y_lo, y_hi) = (y_min.min(y_max), y_min.max(y_max));
                    for &t in &y_key_points {
                        if t < y_lo || t > y_hi {
                            continue;
                        }
                        chart
                            .draw_series(std::iter::once(
                                plotters::element::EmptyElement::at((x_min, t))
                                    + plotters::element::PathElement::new(
                                        vec![(0, 0), (-tick_px, 0)],
                                        *style,
                                    ),
                            ))
                            .map_err(|e| {
                                PyRuntimeError::new_err(format!(
                                    "Failed to draw y tick mark: {}",
                                    e
                                ))
                            })?;
                    }
                }

                // 手动绘制左侧 y 刻度标签：当所有 spine 隐藏时，plotters 会 disable_y_axis
                // 连带移除内置 y 标签；但若 labelleft 仍为真且刻度非空（如 test9 的
                // tick_params(left=False)+spines 全隐藏但保留 yticklabels），需镜像 do_manual_x
                // 手动补画。锚点 (x_min, t) 映射到绘图区左边，右对齐 + 垂直居中，向左偏移
                // label_dist=2*tick_px，使标签落在预留的左边距内。
                // 支持 rotation（旋转角度）和 labelpad（标签与轴的距离）。
                if do_manual_y_labels {
                    let (y_lo, y_hi) = (y_min.min(y_max), y_min.max(y_max));
                    // 2026-12-19：恢复 2*tick_px（与底部 x 同款 + 预算 label_dist 同步）
                    let base_offset_x = tick_px * 2;
                    let labelpad_offset = self
                        .y_tick_labelpad
                        .map(|p| (p * ss).round() as i32)
                        .unwrap_or(0);
                    let offset_x = base_offset_x + labelpad_offset;
                    let rotation = self.y_tick_rotation.unwrap_or(0.0);
                    let text_style: TextStyle = ("sans-serif", label_size)
                        .into_font()
                        .color(&y_label_rgb)
                        .pos(Pos::new(HPos::Right, VPos::Center));
                    // 若设置了主刻度 formatter，一次性对落在数据区内的刻度点调用 format_ticks
                    // 生成标签（与 X 轴 do_manual_x 路径一致），否则回退到默认格式化。
                    let vis_points: Vec<f64> = y_key_points
                        .iter()
                        .cloned()
                        .filter(|t| *t >= y_lo && *t <= y_hi)
                        .collect();
                    let fmt_labels: Option<Vec<String>> =
                        self.yaxis_major_formatter.as_ref().and_then(|fmt| {
                            let pts = PyList::new(py, vis_points.iter().copied()).ok()?;
                            fmt.bind(py)
                                .call_method1("format_ticks", (pts,))
                                .ok()?
                                .extract::<Vec<String>>()
                                .ok()
                        });
                    let mut vis_i = 0usize;
                    for &t in &y_key_points {
                        if t < y_lo || t > y_hi {
                            continue;
                        }
                        let text = if let Some(labels) = &fmt_labels {
                            labels.get(vis_i).cloned().unwrap_or_else(|| {
                                crate::figure::axes_mesh::format_linear_tick_step(t, y_step)
                            })
                        } else if has_ycat {
                            y_cat_fmt(&t)
                        } else if !ys.is_linear() {
                            // P0-14：统一尺度格式化（log 幂标签 / symlog inverse）
                            format_tick_value(&ys, t, y_step)
                        } else {
                            crate::figure::axes_mesh::format_linear_tick_step(t, y_step)
                        };
                        vis_i += 1;
                        crate::utils::glyph_cache::set_current_rotation(rotation);
                        chart
                            .draw_series(std::iter::once(
                                plotters::element::EmptyElement::at((x_min, t))
                                    + plotters::element::Text::new(
                                        text,
                                        (-offset_x, 0),
                                        text_style.clone(),
                                    ),
                            ))
                            .map_err(|e| {
                                crate::utils::glyph_cache::set_current_rotation(0.0);
                                PyRuntimeError::new_err(format!(
                                    "Failed to draw y tick label: {}",
                                    e
                                ))
                            })?;
                        crate::utils::glyph_cache::set_current_rotation(0.0);
                    }
                }
            }

            // 手动绘制顶部和右侧 spine（plotters mesh 只绘制左侧和底部边框）
            {
                let spine_col = parse_color(&self.spine_color, 0).unwrap_or(RgbColor(0, 0, 0));
                let spine_rgb = to_plotters_color(spine_col);
                let spine_lw = self.spine_linewidth.round().max(1.0) as u32;
                let spine_style: ShapeStyle = spine_rgb.stroke_width(spine_lw);
                if self.spine_top {
                    chart
                        .draw_series(std::iter::once(PathElement::new(
                            vec![(x_min, y_max), (x_max, y_max)],
                            spine_style,
                        )))
                        .map_err(|e| {
                            PyRuntimeError::new_err(format!("Failed to draw top spine: {}", e))
                        })?;
                }
                if self.spine_right {
                    chart
                        .draw_series(std::iter::once(PathElement::new(
                            vec![(x_max, y_min), (x_max, y_max)],
                            spine_style,
                        )))
                        .map_err(|e| {
                            PyRuntimeError::new_err(format!("Failed to draw right spine: {}", e))
                        })?;
                }
            }

            // matplotlib 默认 axisbelow='line'：先绘制归属网格下方的填充元素
            // （bar/barh/hist 柱、fill_between、stackplot、scatter、axhspan/axvspan），
            // 使随后绘制的网格线覆盖其上。
            // P1.3 zorder：传入 z_orders——render_elements 内按 (zorder, 原序) 稳定排序。
            crate::figure::axes_render_elements::render_elements(
                chart,
                &self.elements,
                &self.z_orders,
                crate::figure::axes_render_elements::GridLayer::BelowGrid,
                font_scale,
                marker_scale,
                xs,
                ys,
                self.x_broken.as_ref(),
                self.y_broken.as_ref(),
                x_min,
                x_max,
                y_min,
                y_max,
                bitmap,
            )?;

            // 绘制主网格线
            if self.grid_visible {
                let major_ls = grid_style.major_ls.as_deref();
                if self.grid_axis == "both" || self.grid_axis == "x" {
                    crate::figure::axes_grid::draw_grid_lines(
                        chart,
                        true,
                        &ticks_info.xticks,
                        grid_style.major_color,
                        grid_style.major_lw,
                        major_ls,
                        false,
                        font_scale,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        grid_style.major_alpha,
                    )?;
                }
                if self.grid_axis == "both" || self.grid_axis == "y" {
                    crate::figure::axes_grid::draw_grid_lines(
                        chart,
                        false,
                        &ticks_info.yticks,
                        grid_style.major_color,
                        grid_style.major_lw,
                        major_ls,
                        false,
                        font_scale,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        grid_style.major_alpha,
                    )?;
                }
            }

            // 绘制副网格线
            if self.minor_grid_visible {
                let minor_ls = grid_style.minor_ls.as_deref();
                // 过滤掉与主刻度位置重叠的副刻度，避免副网格线覆盖主网格线
                let xmin_filtered = ticks_info.xminor.as_ref().map(|minor| {
                    crate::figure::axes_grid::filter_minor_ticks(minor, &ticks_info.xticks)
                });
                let ymin_filtered = ticks_info.yminor.as_ref().map(|minor| {
                    crate::figure::axes_grid::filter_minor_ticks(minor, &ticks_info.yticks)
                });
                let show_x_minor = self.minor_grid_x_visible || !self.minor_grid_y_visible;
                let show_y_minor = self.minor_grid_y_visible || !self.minor_grid_x_visible;
                if show_x_minor && let Some(ref ticks) = xmin_filtered {
                    crate::figure::axes_grid::draw_grid_lines(
                        chart,
                        true,
                        ticks,
                        grid_style.minor_color,
                        grid_style.minor_lw,
                        minor_ls,
                        true,
                        font_scale,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        grid_style.minor_alpha,
                    )?;
                }
                if show_y_minor && let Some(ref ticks) = ymin_filtered {
                    crate::figure::axes_grid::draw_grid_lines(
                        chart,
                        false,
                        ticks,
                        grid_style.minor_color,
                        grid_style.minor_lw,
                        minor_ls,
                        true,
                        font_scale,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        grid_style.minor_alpha,
                    )?;
                }
            }

            // 渲染网格上方的数据元素（折线、hist step 轮廓、误差棒、文本、饼图等）
            // P1.3 zorder：传入 z_orders——render_elements 内按 (zorder, 原序) 稳定排序。
            crate::figure::axes_render_elements::render_elements(
                chart,
                &self.elements,
                &self.z_orders,
                crate::figure::axes_render_elements::GridLayer::AboveGrid,
                font_scale,
                marker_scale,
                xs,
                ys,
                self.x_broken.as_ref(),
                self.y_broken.as_ref(),
                x_min,
                x_max,
                y_min,
                y_max,
                bitmap,
            )?;
        }

        if !self.legend_labels.is_empty() {
            let legend_facecolor = self
                .legend_facecolor
                .as_deref()
                .map(|c| parse_color(c, 0).unwrap_or(RgbColor(255, 255, 255)));
            let legend_edgecolor = self
                .legend_edgecolor
                .as_deref()
                .map(|c| parse_color(c, 0).unwrap_or(RgbColor(180, 180, 180)));
            crate::figure::axes_legend::draw_legend(
                chart,
                self.legend_loc.as_ref(),
                &self.legend_labels,
                &self.elements,
                font_scale,
                x_min,
                x_max,
                y_min,
                y_max,
                xs,
                ys,
                legend_facecolor,
                self.legend_framealpha,
                legend_edgecolor,
                self.legend_fontsize,
                self.legend_ncol,
                self.legend_frameon,
                self.legend_shadow,
                self.legend_title.as_deref(),
                self.legend_title_fontsize,
                self.legend_labelcolor.as_deref(),
                self.legend_borderpad,
                self.legend_labelspacing,
                self.legend_handlelength,
                self.legend_handletextpad,
                self.legend_columnspacing,
                self.legend_bbox_to_anchor,
            )?;
        }

        // 渲染 axes 标题（在数据区域上方的 margin_top 区域内）
        // fontweight='bold' 显式加粗（2026-12-19——is_bold_weight 判定；
        // 默认 None/normal 不加粗）
        crate::figure::axes_title::draw_title(
            chart,
            &self.title,
            self.title_fontsize,
            font_scale,
            self.title_color,
            self.title_family.as_deref(),
            &self.title_loc,
            self.title_pad,
            x_min,
            x_max,
            y_min,
            y_max,
            self.title_y,
            crate::utils::mathtext::is_bold_weight(self.title_fontweight.as_deref()),
        )?;
        Ok(())
    }

    pub fn parse_hist_data(x: &Bound<'_, PyAny>) -> PyResult<Vec<Vec<f64>>> {
        // 快路径：numpy 风格数值数组直接零拷贝读原始缓冲区，避免把百万级数据点逐元素
        // extract 成 Python/Rust 对象（hist 大数据的主要边界开销）。一维视为单组数据，
        // 二维按行拆为多组，与旧 `_to_list_recursive`→行 及 py_to_vec_vec_f64 语义一致。
        // Python list / list-of-lists 无缓冲协议，array_interface_flat 返回 None，
        // 落到下方原有逐元素路径，行为不变。
        if let Some((shape, flat)) = array_interface_flat(x) {
            match shape.as_slice() {
                [_] => return Ok(vec![flat]),
                [rows, cols] => {
                    let mut out = Vec::with_capacity(*rows);
                    for r in 0..*rows {
                        out.push(flat[r * cols..(r + 1) * cols].to_vec());
                    }
                    return Ok(out);
                }
                _ => {}
            }
        }
        if let Ok(lst) = x.extract::<Vec<Bound<'_, PyAny>>>() {
            if lst.is_empty() {
                return Ok(Vec::new());
            }
            if lst[0].extract::<f64>().is_ok() {
                let flat: Vec<f64> = lst
                    .iter()
                    .map(|item| item.extract::<f64>())
                    .collect::<Result<Vec<f64>, _>>()
                    .map_err(|e| PyValueError::new_err(format!("hist data parse error: {}", e)))?;
                Ok(vec![flat])
            } else {
                let multi: Vec<Vec<f64>> = lst
                    .iter()
                    .map(|item| {
                        item.extract::<Vec<f64>>().map_err(|e| {
                            PyValueError::new_err(format!("hist multi-data parse error: {}", e))
                        })
                    })
                    .collect::<Result<Vec<Vec<f64>>, _>>()?;
                Ok(multi)
            }
        } else {
            Err(PyValueError::new_err(
                "hist data must be a list or list of lists",
            ))
        }
    }

    pub fn parse_color_list(
        color: &Bound<'_, PyAny>,
        expected_len: usize,
    ) -> PyResult<Vec<String>> {
        if let Ok(single) = color.extract::<String>() {
            Ok(vec![single; expected_len])
        } else if let Ok(lst) = color.extract::<Vec<String>>() {
            if lst.len() >= expected_len {
                Ok(lst[..expected_len].to_vec())
            } else {
                let mut result = lst.clone();
                while result.len() < expected_len {
                    result.push(default_color_str(result.len()));
                }
                Ok(result)
            }
        } else {
            Ok((0..expected_len).map(default_color_str).collect())
        }
    }

    /// 标量或序列广播（numpy 语义：序列长度须 expected_len 或 1，否则
    /// ValueError——hlines 端点广播同款模式）。None → vec![default;
    /// expected_len]（未显式给出——调用方据此判定 explicit/implicit）。
    /// 第四批（2026-12-06）：bar bottom / barh left / linewidth 逐柱参数共用。
    fn broadcast_f64(
        obj: Option<&Bound<'_, PyAny>>,
        default: f64,
        expected_len: usize,
    ) -> PyResult<Vec<f64>> {
        match obj {
            None => Ok(vec![default; expected_len]),
            Some(o) => {
                if let Ok(v) = o.extract::<f64>() {
                    Ok(vec![v; expected_len])
                } else if let Ok(lst) = o.extract::<Vec<f64>>() {
                    if lst.len() == 1 {
                        Ok(vec![lst[0]; expected_len])
                    } else if lst.len() == expected_len {
                        Ok(lst)
                    } else {
                        Err(PyValueError::new_err(format!(
                            "cannot broadcast sequence of length {} to bar count {}",
                            lst.len(),
                            expected_len
                        )))
                    }
                } else {
                    Err(PyTypeError::new_err(
                        "expected scalar or sequence of float (bar parameter)",
                    ))
                }
            }
        }
    }
}

/// mpl violinplot 返回 dict artist 句柄（2026-12-13）：Violin 元素 + 身体位置。
/// mpl 'bodies' = PathCollection（每小提琴一个 Path）——rsplotlib 子集用
/// ViolinBodyHandle：set_color/get_color/set_visible/get_visible（Violin.colors
/// 逐箱写入——fill 与 stroke 同消费——渲染臂已按 colors[i] 取色）；'cbars' =
/// 空列表（无 colorbar 模型——记录）。BoxPlotHandle 同款 parent+index 模式。
#[pyclass]
pub struct ViolinBodyHandle {
    pub parent: Option<Py<PyAny>>,
    pub index: usize,
    /// 小提琴位置（0-based）。
    pub body_idx: usize,
}

impl ViolinBodyHandle {
    /// 构造（violinplot 返回 dict 用——同 crate 跨模块需 pub）。
    pub fn new(parent: Option<Py<PyAny>>, index: usize, body_idx: usize) -> Self {
        Self {
            parent,
            index,
            body_idx,
        }
    }
}

impl ViolinBodyHandle {
    fn with_body<F: FnOnce(&mut PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if let Some(elem) = ax.elements.get_mut(self.index) {
                f(elem);
            }
        }
    }

    fn read_body<F: FnOnce(&PlotElement)>(&self, py: Python<'_>, f: F) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            if let Some(elem) = ax.elements.get(self.index) {
                f(elem);
            }
        }
    }
}

#[pymethods]
impl ViolinBodyHandle {
    /// 颜色写入（Violin.colors[body_idx]——fill 与 stroke 同消费——渲染臂逐箱取色）。
    fn set_color(&self, py: Python<'_>, color: &str) {
        self.with_body(py, |elem| {
            if let PlotElement::Violin { colors, .. } = elem
                && self.body_idx < colors.len()
            {
                colors[self.body_idx] = color.to_string();
            }
        });
    }

    /// 已解析颜色（'#rrggbb'——空/未解析回退 color_idx 默认色——与渲染臂一致）。
    fn get_color(&self, py: Python<'_>) -> Option<String> {
        let mut out = None;
        self.read_body(py, |elem| {
            if let PlotElement::Violin {
                colors, color_idx, ..
            } = elem
            {
                let raw = colors.get(self.body_idx).map(|s| s.as_str()).unwrap_or("");
                let rgb =
                    parse_color(raw, *color_idx).unwrap_or_else(|_| default_color(*color_idx));
                out = Some(format!("#{:02x}{:02x}{:02x}", rgb.0, rgb.1, rgb.2));
            }
        });
        out
    }

    fn set_visible(&self, py: Python<'_>, visible: bool) {
        self.with_body(py, |elem| {
            if let PlotElement::Violin {
                colors, color_idx, ..
            } = elem
                && self.body_idx < colors.len()
            {
                // 不可见 = 颜色置 'none'（渲染臂 parse_color('none') 回退——
                // 用透明色实现跳过：colors 写 '' 且渲染臂空串→默认色——故用
                // 'none' 显式——渲染臂需识别——子集：写 '' + visible 标志经
                // color_idx 奇偶不可靠——直接写 'none' 并渲染臂识别（同批接线）
                let _ = (color_idx,);
                colors[self.body_idx] = if visible {
                    "C0".to_string()
                } else {
                    "none".to_string()
                };
            }
        });
    }

    fn get_visible(&self, py: Python<'_>) -> Option<bool> {
        let mut out = None;
        self.read_body(py, |elem| {
            if let PlotElement::Violin { colors, .. } = elem {
                out = Some(!matches!(
                    colors.get(self.body_idx).map(|s| s.as_str()),
                    Some("none")
                ));
            }
        });
        out
    }

    /// 移除（Violin.colors[body_idx] 置 'none'——元素保留——stats 线仍画——子集记录：
    /// mpl remove 移除整个 PathCollection——此处逐箱隐藏近似）。
    fn remove(&self, py: Python<'_>) {
        self.set_visible(py, false);
    }
}
