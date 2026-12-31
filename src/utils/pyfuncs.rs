use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyAny, PyBytes, PyList, PyTuple};

use plotters::style::{FontStyle, register_font};

use crate::figure::axes::Axes;
use crate::figure::figure::{
    DEFAULT_DPI, DEFAULT_FIGSIZE, Figure, get_current_figure, set_current_figure,
};
use crate::utils::font_stack;

/// 从文件路径注册一个字体到字体系统。
///
/// 该方法执行以下操作：
/// 1. 读取字体文件到内存
/// 2. 如果传入了 family_name，直接使用；否则从字体文件中提取真实家族名称
/// 3. 用家族名称注册到 plotters 字体数据库
/// 4. 将字体数据推入全局 `font_stack`，用于后续 glyph 覆盖检测
///
/// 这样 Python 端 `plt.rcParams["font.sans-serif"] = ["Helvetica", "Arial Unicode MS"]`
/// 设置的多个字体可以形成"字体栈"，渲染时根据文本字符自动选择最佳字体。
///
/// # 参数
/// - `path`: 字体文件路径（.ttf/.otf/.ttc）
/// - `family_name`: 可选的字体族名。如果提供，直接使用；否则从字体文件中提取。
///
/// # 返回
/// - 成功返回 Ok(())
/// - 文件不存在或字体解析失败返回 Err
#[pyfunction]
#[pyo3(signature = (path, family_name=None))]
pub fn register_sans_serif_font(
    py: Python,
    path: String,
    family_name: Option<String>,
) -> PyResult<()> {
    let font_data = std::fs::read(&path)
        .map_err(|e| PyValueError::new_err(format!("Cannot read font file '{}': {}", path, e)))?;

    // 优先使用传入的 family_name，否则从字体文件中提取
    let family = match family_name {
        Some(name) if !name.is_empty() => name,
        _ => {
            font_stack::extract_family_name(&font_data).unwrap_or_else(|| "sans-serif".to_string())
        }
    };

    // 用家族名称注册到 plotters
    let font_ref: &'static [u8] = Box::leak(font_data.into_boxed_slice());
    register_font(&family, FontStyle::Normal, font_ref)
        .map_err(|_| PyValueError::new_err(format!("Failed to register font from '{}'", path)))?;
    crate::utils::glyph_cache::register_ab_glyph(&family, FontStyle::Normal, font_ref);

    // 推入字体栈（重新读取，因为 font_data 已被 Box::leak 消耗）
    let font_data2 = std::fs::read(&path)
        .map_err(|e| PyValueError::new_err(format!("Cannot read font file '{}': {}", path, e)))?;
    font_stack::push_font(family, font_data2);

    let _ = py; // suppress unused warning
    Ok(())
}

pub fn get_current_axes(py: Python<'_>) -> PyResult<Py<Axes>> {
    // 已有当前 figure 时的处理
    if let Ok(fig) = get_current_figure(py) {
        {
            let fig_ref = fig.borrow();
            if !fig_ref.axes_list.is_empty() {
                // 返回当前选中的 axes（plt.subplot 选中的子图；否则为最近创建的那个）
                let idx = fig_ref.current_axes_index.min(fig_ref.axes_list.len() - 1);
                return Ok(fig_ref.axes_list[idx].clone_ref(py));
            }
        }
        // 当前 figure 存在但还没有 axes：向其补一个全幅 axes，
        // 保留用户已在 figure 上设置的属性（figsize / dpi 等）。
        let ax_py = Py::new(py, Axes::new())?;
        init_axes_self_py(&ax_py, py);
        let mut fig_mut = fig.borrow_mut();
        fig_mut.axes_list.push(ax_py.clone_ref(py));
        fig_mut.axes_positions.push((0.0, 1.0, 0.0, 1.0));
        fig_mut.current_axes_index = 0;
        return Ok(ax_py);
    }
    // 没有任何当前 figure：按 matplotlib gca() 语义惰性创建 figure + 全幅 axes，
    // 这样 title / xlabel / ylabel 等可在 plot 之前调用而不再报错。
    let (_fig_py, ax_py) = _make_fig_ax(py, Axes::new())?;
    Ok(ax_py)
}

pub fn init_axes_self_py(ax_py: &Py<Axes>, py: Python<'_>) {
    let obj: Py<PyAny> = ax_py.clone_ref(py).into();
    let mut ax_ref = ax_py.borrow_mut(py);
    ax_ref.self_py = Some(obj);
}

fn _make_fig_ax(py: Python<'_>, ax: Axes) -> PyResult<(Py<Figure>, Py<Axes>)> {
    let fig_py = match get_current_figure(py) {
        Ok(fig) => fig.into(),
        Err(_) => {
            let mut fig = Figure::new();
            fig.axes_list.clear();
            fig.axes_positions.clear();
            // #21：惰性创建同样入册（make_fig_ax! 族函数 / gca 惰性创建的图
            // 必须对 get_fignums 可见）
            let number = crate::figure::figure::next_figure_number();
            fig.number = number;
            let fig_py = Py::new(py, fig)?;
            crate::figure::figure::register_figure(py, number, &fig_py);
            set_current_figure(fig_py.clone_ref(py));
            fig_py
        }
    };
    let ax_py = Py::new(py, ax)?;
    init_axes_self_py(&ax_py, py);
    fig_py.borrow_mut(py).axes_list.push(ax_py.clone_ref(py));
    fig_py
        .borrow_mut(py)
        .axes_positions
        .push((0.0, 1.0, 0.0, 1.0));
    Ok((fig_py, ax_py))
}

/// 宏：消除创建 figure+axes 并返回 PyTuple 的样板代码
macro_rules! make_fig_ax {
    ($py:expr, |$ax:ident| $($body:tt)*) => {{
        let mut $ax = Axes::new();
        $($body)*
        let (fig_py, ax_py) = _make_fig_ax($py, $ax)?;
        let fig_obj = fig_py.bind($py).as_any().clone();
        let ax_obj = ax_py.bind($py).as_any().clone();
        PyTuple::new($py, [fig_obj, ax_obj])
    }};
}

#[pyfunction]
#[pyo3(signature = (text, color=None, fontsize=None, family=None, loc=None, fontweight=None, fontstyle=None, variant=None))]
pub fn xlabel(
    py: Python,
    text: String,
    color: Option<String>,
    fontsize: Option<f64>,
    family: Option<String>,
    loc: Option<String>,
    fontweight: Option<String>,
    fontstyle: Option<String>,
    variant: Option<String>,
) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    let mut ax_ref = ax.borrow_mut(py);
    Axes::set_xlabel(
        &mut ax_ref,
        py,
        text,
        color,
        fontsize,
        family,
        loc,
        fontweight,
        fontstyle,
        variant,
    )?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (text, color=None, fontsize=None, family=None, loc=None, fontweight=None, fontstyle=None, variant=None))]
pub fn ylabel(
    py: Python,
    text: String,
    color: Option<String>,
    fontsize: Option<f64>,
    family: Option<String>,
    loc: Option<String>,
    fontweight: Option<String>,
    fontstyle: Option<String>,
    variant: Option<String>,
) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    let mut ax_ref = ax.borrow_mut(py);
    Axes::set_ylabel(
        &mut ax_ref,
        py,
        text,
        color,
        fontsize,
        family,
        loc,
        fontweight,
        fontstyle,
        variant,
    )?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (text, color=None, fontsize=None, family=None, loc=None, pad=None, y=None, fontweight=None, fontstyle=None, variant=None))]
pub fn title(
    py: Python,
    text: String,
    color: Option<String>,
    fontsize: Option<f64>,
    family: Option<String>,
    loc: Option<String>,
    pad: Option<f64>,
    y: Option<f64>,
    fontweight: Option<String>,
    fontstyle: Option<String>,
    variant: Option<String>,
) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    let mut ax_ref = ax.borrow_mut(py);
    // 第十批：y 直通（mpl plt.title y——axes fraction；fontdict 在 pyplot
    // 层已平铺——此处 None）。字体样式三参 2026-12-13 直通。
    Axes::set_title(
        &mut ax_ref,
        py,
        text,
        color,
        fontsize,
        family,
        loc,
        pad,
        None,
        y,
        fontweight,
        fontstyle,
        variant,
    )?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (visible=None, c=None, ls=None, lw=None, axis=None, which=None, linestyle=None, alpha=None))]
#[allow(clippy::too_many_arguments)]
pub fn grid(
    py: Python,
    visible: Option<bool>,
    c: Option<String>,
    ls: Option<String>,
    lw: Option<f64>,
    axis: Option<String>,
    which: Option<String>,
    linestyle: Option<String>,
    alpha: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .grid(visible, c, ls, lw, axis, which, linestyle, alpha);
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (loc="best", facecolor=None, framealpha=None, edgecolor=None, fontsize=None, ncol=None, frameon=None, shadow=None, title=None, title_fontsize=None, labelcolor=None, borderpad=None, labelspacing=None, handlelength=None, handletextpad=None, columnspacing=None, bbox_to_anchor=None))]
#[allow(clippy::too_many_arguments)]
pub fn legend(
    py: Python,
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
) -> PyResult<()> {
    get_current_axes(py)?.borrow_mut(py).legend(
        loc,
        facecolor,
        framealpha,
        edgecolor,
        fontsize,
        ncol,
        frameon,
        shadow,
        title,
        title_fontsize,
        labelcolor,
        borderpad,
        labelspacing,
        handlelength,
        handletextpad,
        columnspacing,
        bbox_to_anchor,
    );
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (left=None, right=None))]
pub fn xlim(py: Python, left: Option<f64>, right: Option<f64>) -> PyResult<()> {
    if let (Some(lo), Some(hi)) = (left, right) {
        get_current_axes(py)?.borrow_mut(py).set_xlim(
            Some(lo),
            Some(hi),
            None,
            None,
            None,
            true,
            None,
        );
    }
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (bottom=None, top=None))]
pub fn ylim(py: Python, bottom: Option<f64>, top: Option<f64>) -> PyResult<()> {
    if let (Some(lo), Some(hi)) = (bottom, top) {
        get_current_axes(py)?
            .borrow_mut(py)
            .set_ylim(Some(lo), Some(hi), true, None);
    }
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (x, y, s=None, c=None, marker="o", label=None, alpha=1.0, edgecolor=None, linewidths=None))]
/// plt.scatter：在当前轴上绘制散点图（语义同 Axes.scatter）。
///
/// 示例:
///     >>> plt.scatter(x, y, s=50, c="red", marker="^", label="观测")
///     >>> plt.legend()
#[allow(clippy::too_many_arguments)]
pub fn scatter<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y: Bound<'a, PyAny>,
    s: Option<f64>,
    c: Option<String>,
    marker: &'a str,
    label: Option<String>,
    alpha: f64,
    edgecolor: Option<String>,
    linewidths: Option<f64>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.scatter(py, x, y, s, c, marker, label, alpha, edgecolor, linewidths)?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, y, s=None, c=None, marker="o", label=None, alpha=1.0, edgecolor=None, linewidths=None, cmap=None, vmin=None, vmax=None))]
#[allow(clippy::too_many_arguments)]
pub fn scatter_multi<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y: Bound<'a, PyAny>,
    s: Option<Bound<'a, PyAny>>,
    c: Option<Bound<'a, PyAny>>,
    marker: &'a str,
    label: Option<String>,
    alpha: f64,
    edgecolor: Option<String>,
    linewidths: Option<f64>,
    cmap: Option<String>,
    vmin: Option<f64>,
    vmax: Option<f64>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.scatter_multi(
            py, x, y, s, c, marker, label, alpha, edgecolor, linewidths, cmap, vmin, vmax,
        )?;
    })
}

/// 将一组数值按 colormap 映射为 `#rrggbb` 颜色字符串。
///
/// 用于 scatter 的 `c=数值数组, cmap=...` 场景：Python 层把数值映射为颜色后，
/// 再作为逐点颜色传给 `scatter_multi`。未指定 vmin/vmax 时按数据的 min/max 归一化。
#[pyfunction]
#[pyo3(signature = (values, cmap="viridis", vmin=None, vmax=None))]
pub fn colormap_hex(
    values: Vec<f64>,
    cmap: &str,
    vmin: Option<f64>,
    vmax: Option<f64>,
) -> Vec<String> {
    let vmin = vmin.unwrap_or_else(|| {
        values
            .iter()
            .cloned()
            .filter(|v| v.is_finite())
            .fold(f64::INFINITY, f64::min)
    });
    let vmax = vmax.unwrap_or_else(|| {
        values
            .iter()
            .cloned()
            .filter(|v| v.is_finite())
            .fold(f64::NEG_INFINITY, f64::max)
    });
    let range = if (vmax - vmin).abs() < 1e-12 {
        1.0
    } else {
        vmax - vmin
    };
    values
        .iter()
        .map(|&v| {
            let t = ((v - vmin) / range).clamp(0.0, 1.0);
            let color = crate::core::colormap::colormap_color(cmap, t);
            format!("#{:02x}{:02x}{:02x}", color.0, color.1, color.2)
        })
        .collect()
}

#[pyfunction]
#[pyo3(signature = (x, height, width=0.8, color=None, label=None, bottom=None, edgecolor=None, linewidth=None))]
#[allow(clippy::too_many_arguments)]
pub fn bar<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    height: Bound<'a, PyAny>,
    width: f64,
    color: Option<Bound<'a, PyAny>>,
    label: Option<String>,
    bottom: Option<Bound<'a, PyAny>>,
    edgecolor: Option<Bound<'a, PyAny>>,
    linewidth: Option<Bound<'a, PyAny>>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.bar(
            py, x, height, width, color, label, bottom, edgecolor, linewidth,
        )?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, bins=None, range=None, density=false, weights=None, cumulative=0, bottom=None, histtype=None, align=None, orientation=None, rwidth=None, log=false, color=None, facecolor=None, label=None, stacked=false, alpha=1.0))]
#[allow(clippy::too_many_arguments)]
pub fn hist<'py>(
    py: Python<'py>,
    x: Bound<'py, PyAny>,
    bins: Option<Bound<'py, PyAny>>,
    range: Option<(f64, f64)>,
    density: bool,
    weights: Option<Bound<'py, PyAny>>,
    cumulative: i64,
    bottom: Option<f64>,
    histtype: Option<String>,
    align: Option<String>,
    orientation: Option<String>,
    rwidth: Option<f64>,
    log: bool,
    color: Option<Bound<'py, PyAny>>,
    facecolor: Option<Bound<'py, PyAny>>,
    label: Option<Bound<'py, PyAny>>,
    stacked: bool,
    alpha: f64,
) -> PyResult<(Py<PyAny>, Vec<f64>, Option<Vec<Vec<f64>>>)> {
    let (_fig_py, ax_py) = _make_fig_ax(py, Axes::new())?;
    let mut ax_ref = ax_py.borrow_mut(py);
    ax_ref.hist(
        py,
        x,
        bins,
        range,
        density,
        weights,
        cumulative,
        bottom,
        histtype,
        align,
        orientation,
        rwidth,
        log,
        color,
        facecolor,
        label,
        stacked,
        alpha,
    )
}

#[pyfunction]
#[pyo3(signature = (x, y1, y2=None, color=None, alpha=0.3, label=None))]
pub fn fill_between<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y1: Bound<'a, PyAny>,
    y2: Option<Bound<'a, PyAny>>,
    color: Option<String>,
    alpha: f64,
    label: Option<String>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.fill_between(py, x, y1, y2, color, alpha, label)?;
    })
}

#[pyfunction]
#[pyo3(signature = (y, x1, x2=None, color=None, alpha=0.3, label=None))]
pub fn fill_betweenx<'a>(
    py: Python<'a>,
    y: Bound<'a, PyAny>,
    x1: Bound<'a, PyAny>,
    x2: Option<Bound<'a, PyAny>>,
    color: Option<String>,
    alpha: f64,
    label: Option<String>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.fill_betweenx(py, y, x1, x2, color, alpha, label)?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, *args, labels=None, colors=None, alpha=1.0))]
pub fn stackplot<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    args: &Bound<'a, PyTuple>,
    labels: Option<Vec<String>>,
    colors: Option<Vec<String>>,
    alpha: f64,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.stackplot(py, x, args, labels, colors, alpha)?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, y, yerr=None, xerr=None, fmt="", color=None, label=None, capsize=3.0, ecolor=None, elinewidth=None, capthick=None, lolims=false, uplims=false, xlolims=false, xuplims=false))]
#[allow(clippy::too_many_arguments)]
pub fn errorbar<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y: Bound<'a, PyAny>,
    yerr: Option<Py<PyAny>>,
    xerr: Option<Py<PyAny>>,
    fmt: &'a str,
    color: Option<String>,
    label: Option<String>,
    capsize: f64,
    ecolor: Option<String>,
    elinewidth: Option<f64>,
    capthick: Option<f64>,
    lolims: bool,
    uplims: bool,
    xlolims: bool,
    xuplims: bool,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.errorbar(
            py, x, y, yerr, xerr, fmt, color, label, capsize, ecolor, elinewidth, capthick, lolims,
            uplims, xlolims, xuplims,
        )?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, y, linefmt="-", markerfmt="o", label=None))]
pub fn stem<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y: Bound<'a, PyAny>,
    linefmt: &'a str,
    markerfmt: &'a str,
    label: Option<String>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.stem(py, x, y, linefmt, markerfmt, label)?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, y, where_="pre", label=None, color=None, linestyle="-", linewidth=None))]
pub fn step<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y: Bound<'a, PyAny>,
    where_: &'a str,
    label: Option<String>,
    color: Option<String>,
    linestyle: &'a str,
    linewidth: Option<f64>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.step(py, x, y, where_, label, color, linestyle, linewidth)?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, cmap="viridis", aspect="equal", vmin=None, vmax=None, alpha=None, origin=None, interpolation=None, norm=None, extent=None))]
pub fn imshow<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    cmap: &'a str,
    aspect: &'a str,
    vmin: Option<f64>,
    vmax: Option<f64>,
    alpha: Option<f64>,
    origin: Option<&'a str>,
    interpolation: Option<&'a str>,
    norm: Option<&'a str>,
    extent: Option<(f64, f64, f64, f64)>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.imshow(
            &x,
            cmap,
            aspect,
            vmin,
            vmax,
            alpha,
            origin,
            interpolation,
            norm,
            extent,
        )?;
    })
}

/// matplotlib.pyplot.imsave 兼容：把图像数组直接写入图片文件（无坐标轴 / 边距 / 留白），
/// 输出像素尺寸等于数组尺寸（N 列 -> 宽，M 行 -> 高）。
///
/// - 二维标量数组：按 vmin/vmax（缺省取数据 min/max）归一化后经 `cmap`（默认 viridis）上色；
/// - 三维 RGB(A) 数组：直接作为逐像素颜色（浮点取 [0,1]，整数取 [0,255]）。
///
/// `origin` 默认 "upper"（数组首行在图像顶部）；"lower" 时上下翻转。格式由 `format`
/// 显式指定，否则按文件扩展名推断，支持 PNG 与 JPEG。`dpi` 仅写入 PNG 的分辨率元数据。
#[pyfunction]
#[pyo3(signature = (fname, arr, cmap="viridis", vmin=None, vmax=None, origin=None, format=None, dpi=100.0))]
pub fn imsave(
    fname: &str,
    arr: Bound<'_, PyAny>,
    cmap: &str,
    vmin: Option<f64>,
    vmax: Option<f64>,
    origin: Option<&str>,
    format: Option<&str>,
    dpi: f64,
) -> PyResult<()> {
    let (mut pixels, width_u, height_u) =
        crate::figure::axes::image_array_to_rgb_rows(&arr, cmap, vmin, vmax)?;
    if width_u == 0 || height_u == 0 {
        return Err(PyValueError::new_err("imsave: empty image array"));
    }
    // origin: 默认 "upper"（首行在顶部，行序即输出行序）；"lower" 需翻转行序。
    if matches!(origin, Some(o) if o.eq_ignore_ascii_case("lower")) {
        crate::figure::axes::flip_image_rows(&mut pixels, width_u, height_u);
    }
    let height = height_u as u32;
    let width = width_u as u32;
    // 展平为行主序 RGB 缓冲（每像素 R,G,B）。
    let mut rgb = Vec::with_capacity(width_u * height_u * 3);
    for &(r, g, b) in &pixels {
        rgb.extend_from_slice(&[r, g, b]);
    }
    let fmt = match format {
        Some(f) => f.trim().to_ascii_lowercase(),
        None => {
            let lower = fname.to_ascii_lowercase();
            if lower.ends_with(".jpg") || lower.ends_with(".jpeg") {
                "jpeg".to_string()
            } else {
                "png".to_string()
            }
        }
    };
    match fmt.as_str() {
        "jpg" | "jpeg" => {
            use jpeg_encoder::{ColorType, Encoder};
            let encoder = Encoder::new_file(fname, 90).map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to create JPEG encoder: {}", e))
            })?;
            encoder
                .encode(&rgb, width as u16, height as u16, ColorType::Rgb)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to encode JPEG: {}", e)))?;
        }
        _ => {
            // 真彩 24-bit RGB PNG，内嵌 DPI 分辨率元数据。
            let ppm = (dpi / 0.0254).round() as u32;
            let dims = png::PixelDimensions {
                xppu: ppm,
                yppu: ppm,
                unit: png::Unit::Meter,
            };
            let file = std::fs::File::create(fname)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to create file: {}", e)))?;
            let mut encoder = png::Encoder::new(file, width, height);
            encoder.set_color(png::ColorType::Rgb);
            encoder.set_depth(png::BitDepth::Eight);
            encoder.set_pixel_dims(Some(dims));
            encoder.set_compression(png::Compression::Fast);
            let mut writer = encoder.write_header().map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to write PNG header: {}", e))
            })?;
            writer
                .write_image_data(&rgb)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to write PNG data: {}", e)))?;
        }
    }
    Ok(())
}

/// matplotlib.pyplot.imread 兼容：从图像文件读取像素数据，返回 rsarray ndarray。
///
/// 形状约定：灰度图为 2D `(nrows, ncols)`；彩色图为 3D `(nrows, ncols, nchannels)`，
/// nchannels 为 3 (RGB) 或 4 (RGBA)。数值约定：PNG 归一化为 [0,1] 浮点，其余格式
/// (JPEG 等) 为 [0,255] 整数，与 matplotlib 一致。格式由 `format` 显式指定，否则先按
/// 文件 magic 字节嗅探，再退回扩展名。图像解码完全由 Rust 底层完成（png / jpeg-decoder）。
#[pyfunction]
#[pyo3(signature = (fname, format=None))]
pub fn imread<'py>(
    py: Python<'py>,
    fname: &str,
    format: Option<&str>,
) -> PyResult<Bound<'py, PyAny>> {
    let bytes = std::fs::read(fname)
        .map_err(|e| PyRuntimeError::new_err(format!("imread: failed to read {}: {}", fname, e)))?;

    // 确定格式：显式 format 优先，其次按 magic 字节嗅探，最后退回扩展名。
    let is_png = match format {
        Some(f) => match f.trim().to_ascii_lowercase().as_str() {
            "png" => true,
            "jpg" | "jpeg" => false,
            other => {
                return Err(PyValueError::new_err(format!(
                    "imread: unsupported format '{}'",
                    other
                )));
            }
        },
        None => {
            if bytes.starts_with(&[0x89, 0x50, 0x4E, 0x47]) {
                true
            } else if bytes.starts_with(&[0xFF, 0xD8]) {
                false
            } else {
                let lower = fname.to_ascii_lowercase();
                !(lower.ends_with(".jpg") || lower.ends_with(".jpeg"))
            }
        }
    };

    // 解码为 (width, height, channels, 行主序样本, 行跨度)。
    let (width, height, channels, samples, stride) = if is_png {
        let mut decoder = png::Decoder::new(std::io::Cursor::new(&bytes[..]));
        decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
        let mut reader = decoder
            .read_info()
            .map_err(|e| PyRuntimeError::new_err(format!("imread: PNG decode error: {}", e)))?;
        let buf_size = reader
            .output_buffer_size()
            .ok_or_else(|| PyRuntimeError::new_err("imread: PNG image too large"))?;
        let mut buf = vec![0u8; buf_size];
        let info = reader
            .next_frame(&mut buf)
            .map_err(|e| PyRuntimeError::new_err(format!("imread: PNG decode error: {}", e)))?;
        let channels = match info.color_type {
            png::ColorType::Grayscale => 1usize,
            png::ColorType::GrayscaleAlpha => 2,
            png::ColorType::Rgb => 3,
            png::ColorType::Rgba | png::ColorType::Indexed => 4,
        };
        let stride = info.line_size;
        (
            info.width as usize,
            info.height as usize,
            channels,
            buf,
            stride,
        )
    } else {
        let mut decoder = jpeg_decoder::Decoder::new(std::io::Cursor::new(&bytes[..]));
        let pixels = decoder
            .decode()
            .map_err(|e| PyRuntimeError::new_err(format!("imread: JPEG decode error: {}", e)))?;
        let info = decoder
            .info()
            .ok_or_else(|| PyRuntimeError::new_err("imread: failed to read JPEG info"))?;
        let channels = match info.pixel_format {
            jpeg_decoder::PixelFormat::L8 => 1usize,
            jpeg_decoder::PixelFormat::RGB24 => 3,
            other => {
                return Err(PyValueError::new_err(format!(
                    "imread: unsupported JPEG pixel format {:?}",
                    other
                )));
            }
        };
        let (w, h) = (info.width as usize, info.height as usize);
        (w, h, channels, pixels, w * channels)
    };

    if width == 0 || height == 0 {
        return Err(PyValueError::new_err("imread: empty image"));
    }

    let np = py
        .import("rsarray")
        .map_err(|e| PyRuntimeError::new_err(format!("imread: cannot import rsarray: {}", e)))?;

    // 构造 ndarray：灰度 -> 2D，彩色 -> 3D。PNG 归一化为 [0,1] 浮点；其余格式
    // (JPEG 等) 保留 [0,255] 整数，与 matplotlib 一致。通过 rsarray 的
    // `_core.from_buffer_typed` 从紧凑字节缓冲区直接构造，避免嵌套 Python 列表
    // 产生的百万级对象开销（大图 imread 的主要瓶颈）。
    let shape = if channels == 1 {
        vec![height, width]
    } else {
        vec![height, width, channels]
    };
    let row_bytes = width * channels; // 无行填充的紧凑行字节数
    if is_png {
        // PNG -> float64 [0,1]：直接构造 f64 小端字节缓冲区。
        let mut buf = Vec::with_capacity(height * row_bytes * 8);
        for r in 0..height {
            for &b in &samples[r * stride..r * stride + row_bytes] {
                buf.extend_from_slice(&(b as f64 / 255.0).to_le_bytes());
            }
        }
        ndarray_from_bytes(py, &np, &buf, "<f8", "float64", shape)
    } else if stride == row_bytes {
        // JPEG 缓冲区已紧凑：以 u8 直读（值 0..255），dtype 标为 int64 与旧行为一致。
        ndarray_from_bytes(
            py,
            &np,
            &samples[..height * row_bytes],
            "|u1",
            "int64",
            shape,
        )
    } else {
        let mut buf = Vec::with_capacity(height * row_bytes);
        for r in 0..height {
            buf.extend_from_slice(&samples[r * stride..r * stride + row_bytes]);
        }
        ndarray_from_bytes(py, &np, &buf, "|u1", "int64", shape)
    }
}

/// 用 rsarray 的 `_core.from_buffer_typed` + `ndarray._wrap`，从一段紧凑（C 序）
/// 原始字节缓冲区直接构造 ndarray，避免嵌套 Python 列表产生的百万级对象开销。
///
/// - `typestr`: numpy 风格类型串（如 `<f8`、`|u1`），描述 `data` 中每个元素的编码；
/// - `dtype`: 结果 ndarray 对外呈现的 dtype 名称（如 `float64`、`int64`）。
fn ndarray_from_bytes<'py>(
    py: Python<'py>,
    np: &Bound<'py, PyModule>,
    data: &[u8],
    _typestr: &str,
    dtype: &str,
    shape: Vec<usize>,
) -> PyResult<Bound<'py, PyAny>> {
    let bytes = PyBytes::new(py, data);
    let arr = np.call_method1("frombuffer", (bytes, dtype))?;
    arr.call_method1("reshape", (shape,))
}

#[pyfunction]
#[pyo3(signature = (x, labels=None, colors=None, autopct=None, startangle=0.0, explode=None, radius=1.0, center=None, counterclock=true, pctdistance=None, labeldistance=None))]
#[allow(clippy::too_many_arguments)]
pub fn pie<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    labels: Option<Vec<String>>,
    colors: Option<Vec<String>>,
    autopct: Option<Bound<'a, PyAny>>,
    startangle: f64,
    explode: Option<Vec<f64>>,
    radius: f64,
    center: Option<(f64, f64)>,
    counterclock: bool,
    pctdistance: Option<f64>,
    labeldistance: Option<f64>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        let x_vec = if let Ok(v) = x.extract::<Vec<f64>>() {
            v
        } else if x.hasattr("tolist")? {
            let list = x.call_method0("tolist")?;
            list.extract::<Vec<f64>>()?
        } else {
            x.extract::<Vec<f64>>()?
        };
        // 第五批：新参直通；句柄三元组在此丢弃（模块 fallback 路径——
        // matplotlib 方向见 pyplot._route_to_ax 返回语义）。
        ax.pie(
            py,
            x_vec,
            labels,
            colors,
            autopct,
            startangle,
            explode,
            radius,
            center,
            counterclock,
            pctdistance,
            labeldistance,
        )?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, labels=None, vert=true, positions=None, widths=None, whis=1.5, showfliers=true, sym=None, showmeans=None, meanline=None, notch=None, patch_artist=None))]
#[allow(clippy::too_many_arguments)]
pub fn boxplot<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    labels: Option<Vec<String>>,
    vert: bool,
    positions: Option<Bound<'a, PyAny>>,
    widths: Option<Bound<'a, PyAny>>,
    whis: f64,
    showfliers: bool,
    sym: Option<String>,
    showmeans: Option<bool>,
    meanline: Option<bool>,
    notch: Option<bool>,
    patch_artist: Option<bool>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        // 第六批：新参直通；句柄 dict 在此丢弃（模块 fallback 路径）。
        ax.boxplot(
            py,
            x,
            labels,
            vert,
            positions,
            widths,
            whis,
            showfliers,
            sym,
            showmeans,
            meanline,
            notch,
            patch_artist,
        )?;
    })
}

#[pyfunction]
#[pyo3(signature = (x, y, text, fontsize=None, color=None, c=None, family=None, ha=None, va=None, rotation=None, dx=None, dy=None, bbox=None, fontweight=None, fontstyle=None, variant=None, path_effects=None))]
pub fn text(
    py: Python,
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
) -> PyResult<Py<crate::figure::axes::Text>> {
    let ax = get_current_axes(py)?;
    let mut ax_ref = ax.borrow_mut(py);
    // P0-3（2026-12-05）：透传 Text 句柄返回（mpl plt.text 兼容；此前丢弃返回恒 None）
    Axes::text(
        &mut ax_ref,
        py,
        x,
        y,
        text,
        fontsize,
        color,
        c,
        family,
        ha,
        va,
        rotation,
        dx,
        dy,
        bbox,
        fontweight,
        fontstyle,
        variant,
        path_effects,
    )
}

#[pyfunction]
#[pyo3(signature = (y, color=None, linestyle=None, linewidth=None, xmin=None, xmax=None, alpha=None))]
pub fn axhline(
    py: Python,
    y: Option<f64>,
    color: Option<String>,
    linestyle: Option<String>,
    linewidth: Option<f64>,
    xmin: Option<f64>,
    xmax: Option<f64>,
    alpha: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .axhline(y, color, linestyle, linewidth, xmin, xmax, alpha);
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (x, color=None, linestyle=None, linewidth=None, ymin=None, ymax=None, alpha=None))]
pub fn axvline(
    py: Python,
    x: Option<f64>,
    color: Option<String>,
    linestyle: Option<String>,
    linewidth: Option<f64>,
    ymin: Option<f64>,
    ymax: Option<f64>,
    alpha: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .axvline(x, color, linestyle, linewidth, ymin, ymax, alpha);
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (y, xmin=None, xmax=None, color=None, linestyle=None, linewidth=None))]
pub fn hlines(
    py: Python,
    y: Bound<'_, PyAny>,
    xmin: Option<Bound<'_, PyAny>>,
    xmax: Option<Bound<'_, PyAny>>,
    color: Option<String>,
    linestyle: Option<String>,
    linewidth: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .hlines(py, y, xmin, xmax, color, linestyle, linewidth)?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (x, ymin=None, ymax=None, color=None, linestyle=None, linewidth=None))]
pub fn vlines(
    py: Python,
    x: Bound<'_, PyAny>,
    ymin: Option<Bound<'_, PyAny>>,
    ymax: Option<Bound<'_, PyAny>>,
    color: Option<String>,
    linestyle: Option<String>,
    linewidth: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .vlines(py, x, ymin, ymax, color, linestyle, linewidth)?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (ticks=None, labels=None, rotation=None, labelpad=None))]
pub fn xticks(
    py: Python,
    ticks: Option<Vec<f64>>,
    labels: Option<Vec<String>>,
    rotation: Option<f64>,
    labelpad: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .xticks(ticks, labels, rotation, labelpad);
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (ticks=None, labels=None, rotation=None, labelpad=None))]
pub fn yticks(
    py: Python,
    ticks: Option<Vec<f64>>,
    labels: Option<Vec<String>>,
    rotation: Option<f64>,
    labelpad: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .yticks(ticks, labels, rotation, labelpad);
    Ok(())
}

#[pyfunction]
pub fn cla(py: Python) -> PyResult<()> {
    get_current_axes(py)?.borrow_mut(py).cla();
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (fig=None))]
pub fn close(py: Python<'_>, fig: Option<Bound<'_, PyAny>>) -> PyResult<()> {
    // mpl close 兼容语义（#21，2026-12-05；此前忽略参数恒关当前图）：
    // None = 当前图；'all' = 全部；Figure 对象 = 按身份；编号 = 按编号。
    // 关闭当前图时清空 CURRENT_FIGURE；关闭不在册的图（直接 Figure() 构造 /
    // 已关闭）静默兼容——清理脚本场景不报错。
    // 注：mpl 关闭当前图后下次绘图自动重建；rsplotlib 后续模块函数经
    // _make_fig_ax 惰性创建（同样自动、编号续增）——行为近似。
    let Some(f) = fig else {
        if let Ok(mut current) = crate::figure::figure::CURRENT_FIGURE.lock() {
            *current = None;
        }
        return Ok(());
    };
    if let Ok(s) = f.extract::<&str>() {
        if s.eq_ignore_ascii_case("all") {
            crate::figure::figure::clear_figure_registry();
            if let Ok(mut current) = crate::figure::figure::CURRENT_FIGURE.lock() {
                *current = None;
            }
            return Ok(());
        }
        return Err(pyo3::exceptions::PyValueError::new_err(format!(
            "close: 不支持的字符串参数 {:?}（仅支持 'all'）",
            s
        )));
    }
    if let Ok(fig_obj) = f.cast::<Figure>() {
        let target_ptr = fig_obj.as_ptr();
        crate::figure::figure::remove_figure(py, fig_obj);
        if let Ok(mut current) = crate::figure::figure::CURRENT_FIGURE.lock() {
            let is_current = current
                .as_ref()
                .map(|c| c.bind(py).as_ptr() == target_ptr)
                .unwrap_or(false);
            if is_current {
                *current = None;
            }
        }
        return Ok(());
    }
    if let Ok(n) = f.extract::<u32>() {
        if let Some(removed) = crate::figure::figure::remove_figure_by_number(n) {
            let target_ptr = removed.bind(py).as_ptr();
            if let Ok(mut current) = crate::figure::figure::CURRENT_FIGURE.lock() {
                let is_current = current
                    .as_ref()
                    .map(|c| c.bind(py).as_ptr() == target_ptr)
                    .unwrap_or(false);
                if is_current {
                    *current = None;
                }
            }
        }
        return Ok(());
    }
    Err(pyo3::exceptions::PyTypeError::new_err(
        "close: 参数必须为 None / 'all' / Figure / 编号",
    ))
}

#[pyfunction]
pub fn get_fignums() -> Vec<u32> {
    // mpl get_fignums 兼容：全部打开的图编号（升序；#21，2026-12-05）
    crate::figure::figure::registry_fignums()
}

/// mpl plt.delaxes(ax)：从图形移除坐标区（2026-12-13 gap 修复——此前缺失）。
///
/// ax 必须属于该图的 axes_list（指针同一性——close 同款判别）；不在册 → ValueError
///（mpl delaxes 对非本图 axes 抛 ValueError）。移除后 current_axes_index 收敛到
/// 剩余列表（clamp——子集：mpl 的 canvas 重绘/交互失效无对应）。
#[pyfunction]
pub fn delaxes(py: Python<'_>, fig: &Bound<'_, Figure>, ax: &Bound<'_, Axes>) -> PyResult<()> {
    let target_ptr = ax.as_ptr();
    let mut fig_mut = fig.borrow_mut();
    let pos = fig_mut
        .axes_list
        .iter()
        .position(|a| a.bind(py).as_ptr() == target_ptr);
    let Some(idx) = pos else {
        return Err(PyValueError::new_err(
            "delaxes: Axes 不属于该 figure（无法移除）",
        ));
    };
    fig_mut.axes_list.remove(idx);
    // current_axes_index 收敛：指向被删项 → clamp 到剩余末位（空列表 → 0）
    if fig_mut.current_axes_index >= fig_mut.axes_list.len() {
        fig_mut.current_axes_index = fig_mut.axes_list.len().saturating_sub(1);
    }
    Ok(())
}

#[pyfunction]
pub fn twinx(py: Python) -> PyResult<Py<Axes>> {
    let ax = get_current_axes(py)?;
    let twin_py = ax.borrow_mut(py).twinx(py)?;
    Ok(twin_py)
}

#[pyfunction]
pub fn twiny(py: Python) -> PyResult<Py<Axes>> {
    let ax = get_current_axes(py)?;
    let twin_py = ax.borrow_mut(py).twiny(py)?;
    Ok(twin_py)
}

#[pyfunction]
pub fn tight_layout(py: Python) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    fig.call_method0("tight_layout")?;
    Ok(())
}

#[pyfunction]
pub fn set_size(py: Python, width: u32, height: u32) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    fig.call_method1("set_size", (width, height))?;
    Ok(())
}

#[pyfunction]
pub fn set_dpi(py: Python, dpi: f64) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    fig.call_method1("set_dpi", (dpi,))?;
    Ok(())
}

/// 子图水平方向的基础间距（wspace）：相邻列间隔占单个子图宽度的比例。
/// 当任一子图设置了 Y 轴标签时，渲染阶段会将其翻倍以容纳 y 刻度数字 + y 轴标签。
pub const BASE_WSPACE: f64 = 0.15;
/// 子图垂直方向的基础间距（hspace）：相邻行间隔占单个子图高度的比例。
/// 当任一子图设置了 X 轴标签时，渲染阶段会将其翻倍以容纳 x 刻度数字 + x 轴标签 + 下方 title。
pub const BASE_HSPACE: f64 = 0.25;

/// 计算第 `row` 行、第 `col` 列子图在 [0,1] 网格坐标系中的位置 (left, right, bottom, top)。
///
/// 采用与 matplotlib 一致的 wspace/hspace 语义，为内侧子图的刻度/坐标标签留出间隙，
/// 避免相互重叠。`wspace`/`hspace` 分别为相邻列/行间隔占单个子图宽/高的比例。
/// 行号 0 在最上方（top=1.0 一侧）。
pub fn grid_position(
    row: usize,
    col: usize,
    nrows: usize,
    ncols: usize,
    wspace: f64,
    hspace: f64,
) -> (f64, f64, f64, f64) {
    let ncols_f = ncols as f64;
    let nrows_f = nrows as f64;
    let cell_w = 1.0 / (ncols_f + (ncols_f - 1.0) * wspace);
    let cell_h = 1.0 / (nrows_f + (nrows_f - 1.0) * hspace);
    let gap_w = cell_w * wspace;
    let gap_h = cell_h * hspace;
    let left = col as f64 * (cell_w + gap_w);
    let right = left + cell_w;
    let top = 1.0 - row as f64 * (cell_h + gap_h);
    let bottom = top - cell_h;
    (left, right, bottom, top)
}

/// 计算跨越多个格子的子图位置：从 (row_start, col_start) 到 (row_stop, col_stop)
/// （均为 0 基、含端点）构成的矩形块的外接框 (left, right, bottom, top)。
///
/// 用于 matplotlib 风格的 `subplot(nrows, ncols, (first, last))` 跨格子子图：
/// 取起始格的 left/top 与终止格的 right/bottom，间距语义与 `grid_position` 一致。
pub fn grid_position_span(
    row_start: usize,
    row_stop: usize,
    col_start: usize,
    col_stop: usize,
    nrows: usize,
    ncols: usize,
    wspace: f64,
    hspace: f64,
) -> (f64, f64, f64, f64) {
    let (left, _, _, top) = grid_position(row_start, col_start, nrows, ncols, wspace, hspace);
    let (_, right, bottom, _) = grid_position(row_stop, col_stop, nrows, ncols, wspace, hspace);
    (left, right, bottom, top)
}

/// 把 [0,1] 沿一个方向分成 `n` 条轨道，相邻轨道间留 `space` 比例间隙，各轨道尺寸按
/// `ratios` 成比例分配。返回长度 `n` 的 `[(start, size), ...]`（沿正方向）。
///
/// 与 matplotlib 的 gridspec `width_ratios`/`height_ratios` + wspace/hspace 语义一致：
/// 间隙以「平均轨道尺寸」为单位（`gap_r = space * total_r / n`）。当 `ratios` 为
/// None 或长度不符时退化为等分，此时结果与 [`grid_position`] 完全一致（无回归）。
pub fn track_edges(n: usize, ratios: Option<&[f64]>, space: f64) -> Vec<(f64, f64)> {
    if n == 0 {
        return Vec::new();
    }
    let ratios: Vec<f64> = match ratios {
        Some(r) if r.len() == n && r.iter().all(|v| v.is_finite() && *v > 0.0) => r.to_vec(),
        _ => vec![1.0; n],
    };
    let total_r: f64 = ratios.iter().sum();
    let n_f = n as f64;
    let gap_r = space * (total_r / n_f);
    let denom = total_r + (n_f - 1.0) * gap_r;
    let unit = if denom > 0.0 { 1.0 / denom } else { 1.0 };
    let mut edges = Vec::with_capacity(n);
    let mut cursor = 0.0;
    for r in &ratios {
        let size = r * unit;
        edges.push((cursor, size));
        cursor += size + gap_r * unit;
    }
    edges
}

#[pyfunction]
#[pyo3(signature = (nrows=1, ncols=1, index=None))]
pub fn subplot<'py>(
    py: Python<'py>,
    nrows: usize,
    ncols: usize,
    index: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyTuple>> {
    // index 可为整数（单格子）或 (first, last) 二元组（跨格子, 基于 1、含端点）。
    let (first, last) = match index {
        None => (1usize, 1usize),
        Some(obj) => {
            if let Ok((a, b)) = obj.extract::<(usize, usize)>() {
                (a, b)
            } else if let Ok(i) = obj.extract::<usize>() {
                (i, i)
            } else {
                return Err(PyValueError::new_err(
                    "subplot index 必须是整数或 (first, last) 二元组",
                ));
            }
        }
    };

    let total = nrows * ncols;
    if first == 0 || last == 0 || first > total || last > total || first > last {
        return Err(PyValueError::new_err("Index out of range"));
    }

    // 由 (first, last) 两个格子的外接框确定跨格子子图的行列范围（0 基、含端点）。
    let (f0, l0) = (first - 1, last - 1);
    let (r0, c0) = (f0 / ncols, f0 % ncols);
    let (r1, c1) = (l0 / ncols, l0 % ncols);
    let (row_start, row_stop) = (r0.min(r1), r0.max(r1));
    let (col_start, col_stop) = (c0.min(c1), c0.max(c1));
    let pos = grid_position_span(
        row_start,
        row_stop,
        col_start,
        col_stop,
        nrows,
        ncols,
        BASE_WSPACE,
        BASE_HSPACE,
    );

    // 复用当前 figure（保留用户已设置的 figsize / dpi 等）；没有则新建一个。
    let fig_bound = match get_current_figure(py) {
        Ok(f) => f,
        Err(_) => {
            let fig_py = Py::new(py, Figure::new())?;
            set_current_figure(fig_py.clone_ref(py));
            fig_py.bind(py).clone()
        }
    };

    // matplotlib 语义的惰性子图管理：
    // - 网格几何 (nrows×ncols) 改变时清空重来，避免不同网格的子图叠加；
    // - 同一位置已存在则复用（不重复创建）；否则按需新建一个子图（不预建整格网格），
    //   使规则子图与跨格子子图 (first, last) 可在同一 figure 中共存。
    {
        let mut fig_ref = fig_bound.borrow_mut();
        if fig_ref.nrows != nrows || fig_ref.ncols != ncols {
            fig_ref.axes_list.clear();
            fig_ref.axes_positions.clear();
            fig_ref.nrows = nrows;
            fig_ref.ncols = ncols;
        }
        let existing = fig_ref.axes_positions.iter().position(|p| {
            (p.0 - pos.0).abs() < 1e-9
                && (p.1 - pos.1).abs() < 1e-9
                && (p.2 - pos.2).abs() < 1e-9
                && (p.3 - pos.3).abs() < 1e-9
        });
        let sel = match existing {
            Some(i) => i,
            None => {
                let ax_py = Py::new(py, Axes::new())?;
                init_axes_self_py(&ax_py, py);
                fig_ref.axes_list.push(ax_py.clone_ref(py));
                fig_ref.axes_positions.push(pos);
                fig_ref.axes_list.len() - 1
            }
        };
        fig_ref.current_axes_index = sel;
    }

    let ax_py = {
        let fig_ref = fig_bound.borrow();
        fig_ref.axes_list[fig_ref.current_axes_index].clone_ref(py)
    };
    let fig_obj = fig_bound.as_any().clone();
    let ax_obj = ax_py.bind(py).as_any().clone();
    PyTuple::new(py, [fig_obj, ax_obj])
}

#[pyfunction]
#[pyo3(signature = (nrows=1, ncols=1, figsize=None, dpi=None, width_ratios=None, height_ratios=None, layout=None, projection=None))]
/// plt.subplots：创建 Figure + Axes 网格，返回 (fig, ax) 或 (fig, axes 数组)。
///
/// 参数:
///     nrows/ncols: 子图行列数；figsize: (宽, 高) 英寸；dpi: 分辨率
///     width_ratios/height_ratios: 各子图宽/高比例序列
///     projection: 'polar' 等投影类型
///
/// 示例:
///     >>> fig, ax = plt.subplots(figsize=(8, 6))
///     >>> fig, axes = plt.subplots(2, 2, width_ratios=[1, 2])
pub fn subplots<'a>(
    py: Python<'a>,
    nrows: usize,
    ncols: usize,
    figsize: Option<(f64, f64)>,
    dpi: Option<f64>,
    width_ratios: Option<Vec<f64>>,
    height_ratios: Option<Vec<f64>>,
    layout: Option<&'a str>,
    projection: Option<&'a str>,
) -> PyResult<Bound<'a, PyTuple>> {
    let total = nrows * ncols;
    // P0-7：显式参数 > 样式 override（style.use 推入注册表）> mpl 默认——
    // 与 figure()/Figure::new 种子语义一致
    let dpi_val = dpi
        .or_else(|| crate::utils::style::style_override_f64("figure.dpi"))
        .unwrap_or(DEFAULT_DPI);
    let (fw, fh) = figsize
        .or_else(|| crate::utils::style::style_override_pair("figure.figsize"))
        .unwrap_or(DEFAULT_FIGSIZE);
    let width = (fw * dpi_val).round() as u32;
    let height = (fh * dpi_val).round() as u32;

    let proj_str = projection.unwrap_or("rectilinear").to_string();

    let mut fig = Figure::new();
    fig.nrows = nrows;
    fig.ncols = ncols;
    fig.width = width.max(100);
    fig.height = height.max(100);
    fig.dpi = dpi_val;
    fig.figsize = (fw, fh); // figsize property 同步（width/height/dpi 覆写写点）
    fig.constrained_layout = layout.is_some_and(|l| l == "constrained" || l == "tight");
    let width_ratios = width_ratios.filter(|r| r.len() == ncols);
    let height_ratios = height_ratios.filter(|r| r.len() == nrows);
    fig.width_ratios = width_ratios.clone();
    fig.height_ratios = height_ratios.clone();
    fig.axes_list.clear();
    fig.axes_positions.clear();
    // #21：subplots 创建路径入册（get_fignums 的主路径）
    let number = crate::figure::figure::next_figure_number();
    fig.number = number;
    let fig_py = Py::new(py, fig)?;
    crate::figure::figure::register_figure(py, number, &fig_py);
    set_current_figure(fig_py.clone_ref(py));

    // 3D 路由（projection='3d'）：创建 Axes3D 推入 axes3d_list，与 plt.subplot
    // 同款路径——渲染分派靠 axes3d_list 非空（figure.rs render），各 Axes3D 按
    // cell (nrows,ncols,index) 分配区域。此前 subplots(subplot_kw={'projection':
    // '3d'}) 误创建 2D Axes（projection 字段记 '3d' 但无 3D 方法/不入渲染列表）。
    if proj_str.eq_ignore_ascii_case("3d") {
        let fig_obj = fig_py.bind(py).as_any().clone();
        if total == 1 {
            let ax3 =
                fig_py
                    .bind(py)
                    .call_method("add_subplot_3d", (1usize, 1usize, 1usize), None)?;
            PyTuple::new(py, [fig_obj, ax3])
        } else {
            let mut py_axes: Vec<Bound<'_, PyAny>> = Vec::new();
            for k in 1..=(total as u32) {
                let ax3 = fig_py
                    .bind(py)
                    .call_method("add_subplot_3d", (nrows, ncols, k), None)?;
                py_axes.push(ax3);
            }
            let axes_list = PyList::new(py, py_axes)?;
            PyTuple::new(py, [fig_obj, axes_list.as_any().clone()])
        }
    } else if total == 1 {
        let mut ax = Axes::new();
        ax.projection = proj_str.clone();
        // 第十三批：单轴全幅注入（get_position——渲染照旧 (0,1,0,1) 分支——
        // 零变化）。
        ax.position = Some((0.0, 0.0, 1.0, 1.0));
        if proj_str == "polar" {
            ax.aspect = Some(1.0);
        }
        let ax_py = Py::new(py, ax)?;
        init_axes_self_py(&ax_py, py);
        {
            let mut fig_ref = fig_py.borrow_mut(py);
            fig_ref.axes_list.push(ax_py.clone_ref(py));
            fig_ref.axes_positions.push((0.0, 1.0, 0.0, 1.0));
            fig_ref.current_axes_index = 0;
        }
        let fig_obj = fig_py.bind(py).as_any().clone();
        let ax_obj = ax_py.bind(py).as_any().clone();
        PyTuple::new(py, [fig_obj, ax_obj])
    } else {
        let col_edges = track_edges(ncols, width_ratios.as_deref(), BASE_WSPACE);
        let row_edges = track_edges(nrows, height_ratios.as_deref(), BASE_HSPACE);
        let mut py_axes: Vec<Bound<'_, PyAny>> = Vec::new();
        {
            let mut fig_ref = fig_py.borrow_mut(py);
            for k in 0..total {
                let mut ax = Axes::new();
                ax.projection = proj_str.clone();
                if proj_str == "polar" {
                    ax.aspect = Some(1.0);
                }
                let ax_py = Py::new(py, ax)?;
                init_axes_self_py(&ax_py, py);
                let (col_start, col_size) = col_edges[k % ncols];
                let (row_start, row_size) = row_edges[k / ncols];
                let top = 1.0 - row_start;
                let pos = (col_start, col_start + col_size, top - row_size, top);
                // 第十三批：网格边位置注入（track_edges 含 wspace/hspace/
                // ratios——与渲染 is_regular_grid 分支同源——get_position
                // 读；ax 已移入 Py::new 故 borrow_mut 回写）。
                ax_py.borrow_mut(py).position = Some((pos.0, pos.2, pos.1 - pos.0, pos.3 - pos.2));
                fig_ref.axes_list.push(ax_py.clone_ref(py));
                fig_ref.axes_positions.push(pos);
                py_axes.push(ax_py.bind(py).as_any().clone());
            }
            fig_ref.current_axes_index = 0;
        }
        let fig_obj = fig_py.bind(py).as_any().clone();
        let axes_list = PyList::new(py, py_axes)?;
        PyTuple::new(py, [fig_obj, axes_list.as_any().clone()])
    }
}

#[pyfunction]
#[pyo3(signature = (x, y, fmt=None, label=None, color=None, linestyle=None, marker=None, linewidth=None, lw=None, c=None, ls=None, markersize=None, markeredgewidth=None, markerfacecolor=None, markeredgecolor=None, solid_capstyle=None, alpha=None))]
/// plt.plot：在当前轴上绘制折线/标记图（语义同 Axes.plot），返回 Line2D 列表。
///
/// 示例:
///     >>> plt.plot([0, 1, 2], [0, 1, 4], "ro-", label="平方")
///     >>> plt.legend()
#[allow(clippy::too_many_arguments)]
pub fn plot<'a>(
    py: Python<'a>,
    x: Bound<'a, PyAny>,
    y: Bound<'a, PyAny>,
    fmt: Option<String>,
    label: Option<String>,
    color: Option<String>,
    linestyle: Option<String>,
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
    alpha: Option<f64>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.plot(
            py,
            x,
            y,
            fmt,
            label,
            color,
            &linestyle.unwrap_or_else(|| "-".to_string()),
            marker,
            // P0-7：linewidth Option 直通（None → Axes.plot 侧解析
            // lines.linewidth override → mpl 默认 1.5）
            linewidth,
            lw,
            c,
            ls,
            markersize,
            markeredgewidth,
            markerfacecolor,
            markeredgecolor,
            solid_capstyle,
            // P0-10：alpha 转发（None → 1.0 不透明，与 Axes.plot 默认一致）
            alpha.unwrap_or(1.0),
        )?;
    })
}

#[pyfunction]
#[pyo3(signature = (filename, dpi=None, facecolor=None, format=None, quality=None, transparent=None, bbox_inches=None, lossy=None, compression=None))]
/// plt.savefig：保存当前图形到文件（.png / .jpg / .svg / .pdf / .webp / .tiff
/// 按扩展名选择格式；format= 显式格式覆盖扩展名推断——mpl savefig format
/// 参数，2026-12-13）。
///
/// 2026-12-18：filename 改 Bound 透传——文件对象（io.BytesIO 等 write 协议）
/// 亦可达 Figure.savefig（此前 &str 提取拒非字符串——vswr_analyze.py
/// savefig(buf, format='png') 断点）。
///
/// 2026-12-19：bbox_inches 直通 Figure.savefig（'tight' → 内容裁剪——mpl
/// savefig tight 语义；此前 plt 层仅 tight_layout 不裁剪）。
///
/// 2026-12-30：lossy 直通 Figure.savefig（WebP 有损 VP8 切换——默认无损
/// VP8L；P1.4 WebP 输出）；compression 直通（TIFF 压缩算法——lzw 默认/
/// deflate/none；P1.4 TIFF 输出）。
///
/// 示例:
///     >>> plt.savefig("output.png", dpi=200)
///     >>> plt.savefig("output.svg", facecolor="white")
///     >>> plt.savefig("output.webp", lossy=True)  # 有损 VP8
///     >>> plt.savefig("output.tiff", compression="deflate")
pub fn savefig(
    py: Python,
    filename: Bound<'_, PyAny>,
    dpi: Option<f64>,
    facecolor: Option<String>,
    format: Option<String>,
    quality: Option<u32>,
    transparent: Option<bool>,
    bbox_inches: Option<String>,
    lossy: Option<bool>,
    compression: Option<String>,
) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    // Option 实现 ToPyObject：None → None、Some → 值（P0-8 facecolor 扩展，2026-12-05；
    // format/quality 2026-12-13 gap 修复——mpl savefig 同名参数；transparent
    // 2026-12-13——Figure.savefig 签名兼容（SVG 天然透明/位图告警）；bbox_inches
    // 2026-12-19——Figure.savefig tight 裁剪接线；lossy 2026-12-30——WebP
    // 有损切换接线；compression 2026-12-30——TIFF 压缩算法接线）
    fig.call_method1(
        "savefig",
        (
            filename,
            dpi,
            facecolor,
            format,
            quality,
            transparent,
            bbox_inches,
            lossy,
            compression,
        ),
    )?;
    Ok(())
}

#[pyfunction]
/// plt.show：显示当前图形（阻塞式窗口或当前后端的展示方式）。
///
/// 示例:
///     >>> plt.plot([1, 2, 3])
///     >>> plt.show()
pub fn show(py: Python) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    fig.call_method0("show")?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (num=None, figsize=None, dpi=None, layout=None))]
/// plt.figure：创建新 Figure（无参 = 新建并置为当前）。
///
/// 参数:
///     num: 图编号（已有则复用置前）；figsize: (宽, 高) 英寸；dpi: 分辨率
///
/// 示例:
///     >>> fig = plt.figure(figsize=(10, 4), dpi=120)
///     >>> ax = fig.add_subplot()
pub fn figure(
    py: Python,
    num: Option<u32>,
    figsize: Option<(f64, f64)>,
    dpi: Option<f64>,
    layout: Option<&str>,
) -> PyResult<Py<Figure>> {
    // mpl figure(num) 语义：编号已打开 → 激活并返回该图；不存在/None → 创建并入册（#21）
    if let Some(n) = num
        && let Some(existing) = crate::figure::figure::find_registered_figure(py, n)
    {
        set_current_figure(existing.clone_ref(py));
        return Ok(existing);
    }
    // P0-7：显式参数 > 样式 override（style.use 推入注册表）> mpl 默认——
    // 本函数覆写 width/height/dpi，故需自行解析（与 Figure::new 种子语义一致）
    let dpi_val = dpi
        .or_else(|| crate::utils::style::style_override_f64("figure.dpi"))
        .unwrap_or(DEFAULT_DPI);
    let (fw, fh) = figsize
        .or_else(|| crate::utils::style::style_override_pair("figure.figsize"))
        .unwrap_or(DEFAULT_FIGSIZE);
    let width = (fw * dpi_val).round() as u32;
    let height = (fh * dpi_val).round() as u32;
    let mut fig = Figure::new();
    fig.width = width.max(100);
    fig.height = height.max(100);
    fig.dpi = dpi_val;
    fig.figsize = (fw, fh); // figsize property 同步（width/height/dpi 覆写写点）
    fig.constrained_layout = layout.is_some_and(|l| l == "constrained" || l == "tight");
    let number = num.unwrap_or_else(crate::figure::figure::next_figure_number);
    fig.number = number;
    let fig_py = Py::new(py, fig)?;
    crate::figure::figure::register_figure(py, number, &fig_py);
    set_current_figure(fig_py.clone_ref(py));
    Ok(fig_py)
}

#[pyfunction]
pub fn gca(py: Python) -> PyResult<Py<Axes>> {
    let fig = get_current_figure(py)?;
    let fig_ref = fig.borrow();
    if fig_ref.axes_list.is_empty() {
        return Err(PyRuntimeError::new_err(
            "No axes found. Create a figure first.",
        ));
    }
    // 返回当前选中的 axes（plt.subplot 选中的子图；否则为最近创建的那个）
    let idx = fig_ref.current_axes_index.min(fig_ref.axes_list.len() - 1);
    Ok(fig_ref.axes_list[idx].clone_ref(py))
}

#[pyfunction]
pub fn clf(py: Python) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    let mut fig_ref = fig.borrow_mut();
    fig_ref.axes_list.clear();
    fig_ref.axes_positions.clear();
    fig_ref.current_axes_index = 0;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (y, width, height=0.8, color=None, label=None, left=None, edgecolor=None, linewidth=None))]
#[allow(clippy::too_many_arguments)]
pub fn barh<'a>(
    py: Python<'a>,
    y: Bound<'a, PyAny>,
    width: Bound<'a, PyAny>,
    height: f64,
    color: Option<Bound<'a, PyAny>>,
    label: Option<String>,
    left: Option<Bound<'a, PyAny>>,
    edgecolor: Option<Bound<'a, PyAny>>,
    linewidth: Option<Bound<'a, PyAny>>,
) -> PyResult<Bound<'a, PyTuple>> {
    make_fig_ax!(py, |ax| {
        ax.barh(
            py, y, width, height, color, label, left, edgecolor, linewidth,
        )?;
    })
}

// semilogx/semilogy/loglog 模块级函数已移除（2026-12-05）：固定子集签名
// 不转发 plot 全 kwargs（fmt/alpha/markersize 等静默丢弃）、第 3 位置参数
// 语义与 mpl 相悖、且 make_fig_ax! 会向已有 figure 追加多余 axes。Python
// 层 pyplot.py 按 mpl Axes.semilogx 原文语义实现（xscale('log') + plot 全
// kwargs 直通），core/api 经 _rebind_to_pyplot 统一——分叉轨消除。

#[pyfunction]
pub fn use_(_backend: String) {}

#[pyfunction]
pub fn gcf(py: Python<'_>) -> PyResult<Bound<'_, PyAny>> {
    get_current_figure(py).map(|f| f.as_any().clone())
}

#[pyfunction]
#[pyo3(signature = (scale, linthresh=None, base=None, linscale=None))]
pub fn xscale(
    py: Python<'_>,
    scale: &str,
    linthresh: Option<f64>,
    base: Option<f64>,
    linscale: Option<f64>,
) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    // P0-14：symlog 参数转发 + 校验（mpl pyplot.xscale(value, **kwargs)）
    ax.borrow_mut(py)
        .set_xscale(scale, linthresh, base, linscale)
}

#[pyfunction]
#[pyo3(signature = (scale, linthresh=None, base=None, linscale=None))]
pub fn yscale(
    py: Python<'_>,
    scale: &str,
    linthresh: Option<f64>,
    base: Option<f64>,
    linscale: Option<f64>,
) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    // P0-14：symlog 参数转发 + 校验（mpl pyplot.yscale(value, **kwargs)）
    ax.borrow_mut(py)
        .set_yscale(scale, linthresh, base, linscale)
}

#[pyfunction]
#[pyo3(signature = (*margins, x=None, y=None, tight=None))]
pub fn margins(
    py: Python<'_>,
    margins: Vec<f64>,
    x: Option<f64>,
    y: Option<f64>,
    tight: Option<bool>,
) -> PyResult<Option<(f64, f64)>> {
    // #18（2026-12-05）：mpl 完整兼容语义——mpl.pyplot.margins 同样是从
    // Axes.margins 自动生成转发；逻辑（getter 模式 / 单位置参双轴 / > -0.5
    // 校验 / 位置+关键字混用 TypeError）统一在 Axes::margins，模块级仅路由。
    let ax = get_current_axes(py)?;
    ax.borrow_mut(py).margins(margins, x, y, tight)
}

#[pyfunction]
pub fn box_(_py: Python<'_>, _on: Option<bool>) -> PyResult<()> {
    Ok(())
}

#[pyfunction]
/// plt.sca(ax)：把 ax 设为当前 Axes（ax 必须属于当前 Figure）。
///
/// 参数:
///     ax: 目标 Axes（须由当前 figure 的 add_subplot/subplots 创建；twin 轴
///     不在 axes_list 中，传入将抛 ValueError——子集记录）
///
/// 示例:
///     >>> fig, axes = plt.subplots(2, 2)
///     >>> plt.sca(axes[1, 0])   # 后续 plt.* 调用作用于该子图
///     >>> plt.plot([1, 2], [1, 2])
pub fn sca(py: Python<'_>, ax: &Bound<'_, Axes>) -> PyResult<()> {
    let fig = get_current_figure(py)?;
    let target = ax.as_ptr();
    {
        let fig_ref = fig.borrow();
        for (i, a) in fig_ref.axes_list.iter().enumerate() {
            if a.bind(py).as_ptr() == target {
                drop(fig_ref);
                fig.borrow_mut().current_axes_index = i;
                return Ok(());
            }
        }
    }
    Err(PyValueError::new_err("ax is not in the current Figure"))
}

#[pyfunction]
pub fn minorticks_on(py: Python<'_>) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    let mut ax_ref = ax.borrow_mut(py);
    ax_ref.minor_grid_visible = true;
    Ok(())
}

#[pyfunction]
pub fn minorticks_off(py: Python<'_>) -> PyResult<()> {
    let ax = get_current_axes(py)?;
    let mut ax_ref = ax.borrow_mut(py);
    ax_ref.minor_grid_visible = false;
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (ymin, ymax, color=None, alpha=0.3, label=None))]
pub fn axhspan(
    py: Python<'_>,
    ymin: f64,
    ymax: f64,
    color: Option<String>,
    alpha: f64,
    label: Option<String>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .axhspan(ymin, ymax, color, alpha, label);
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (xmin, xmax, color=None, alpha=0.3, label=None))]
pub fn axvspan(
    py: Python<'_>,
    xmin: f64,
    xmax: f64,
    color: Option<String>,
    alpha: f64,
    label: Option<String>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .axvspan(xmin, xmax, color, alpha, label);
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (xy1, xy2=None, slope=None, color=None, linestyle=None, linewidth=None))]
pub fn axline(
    py: Python<'_>,
    xy1: (f64, f64),
    xy2: Option<(f64, f64)>,
    slope: Option<f64>,
    color: Option<String>,
    linestyle: Option<String>,
    linewidth: Option<f64>,
) -> PyResult<()> {
    get_current_axes(py)?
        .borrow_mut(py)
        .axline(xy1, xy2, slope, color, linestyle, linewidth)?;
    Ok(())
}

/// P2.9 offsetbox：通用定位规格解析（mpl OffsetBox loc/bbox_to_anchor 语义）。
///
/// 把定位规格（loc 九宫格字符串 / bbox_to_anchor axes-fraction 锚点 +
/// box_anchor 框角）解析为框体数据坐标矩形 (x1, y1, x2, y2)。Python 侧
/// `AnchoredText`/`OffsetBox` 类消费——框体矩形经 add_patch_data 渲染、
/// 文本经 text 渲染。
///
/// 参数：
/// - `loc`: 九宫格位置字符串（'upper right' 等；bbox_to_anchor=None 时消费）
/// - `bbox_to_anchor`: axes-fraction 锚点 (fx, fy)（Some = 显式锚点定位——优先 loc）
/// - `box_anchor`: 框体对齐到锚点的角 ('left'/'center'/'right', 'bottom'/'center'/'top')
/// - `x_min/x_max/y_min/y_max`: 轴范围（数据坐标）
/// - `box_w/box_h`: 框体尺寸（数据坐标——调用方从像素度量换算）
/// - `pad_frac`: 内边距比例（默认 0.02——轴范围 2%）
///
/// 返回：(x1, y1, x2, y2) 框体左下角 + 右上角（数据坐标，越界 clamp 到轴内）。
#[pyfunction]
#[pyo3(signature = (loc=None, bbox_to_anchor=None, box_anchor=("left", "bottom"), x_min=0.0, x_max=1.0, y_min=0.0, y_max=1.0, box_w=0.1, box_h=0.1, pad_frac=0.02))]
pub fn offsetbox_resolve(
    loc: Option<&str>,
    bbox_to_anchor: Option<(f64, f64)>,
    box_anchor: (&str, &str),
    x_min: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
    box_w: f64,
    box_h: f64,
    pad_frac: f64,
) -> (f64, f64, f64, f64) {
    use crate::utils::anchored::{HAnchor, OffsetBoxSpec, VAnchor};
    let bh = HAnchor::parse(box_anchor.0).unwrap_or(HAnchor::Left);
    let bv = VAnchor::parse(box_anchor.1).unwrap_or(VAnchor::Bottom);
    let spec = OffsetBoxSpec {
        bbox_to_anchor,
        box_anchor: (bh, bv),
        loc: loc.map(|s| s.to_string()),
    };
    spec.resolve(x_min, x_max, y_min, y_max, box_w, box_h, pad_frac)
}
