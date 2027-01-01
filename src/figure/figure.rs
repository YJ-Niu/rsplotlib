use plotters::prelude::*;
use pyo3::exceptions::{PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyAny, PyBytes};
use std::fs::File;
use std::io::Write;
use std::sync::Mutex;

use crate::figure::axes::{Axes, ColorbarHandle};
use crate::figure::axes3d::Axes3D;
use crate::utils::font_stack;
use crate::utils::pyfuncs::{BASE_HSPACE, BASE_WSPACE, track_edges};
// colors not needed directly in this module

/// 默认图形尺寸（英寸），与 matplotlib 默认一致：figure.figsize = 6.4 × 4.8
/// (matplotlib-main rcsetup.py "figure.figsize"；此前误写为 12×9 且注释声称与 mpl 一致，2026-12-05 依决策 D1 修正)
pub const DEFAULT_FIGSIZE: (f64, f64) = (6.4, 4.8);
/// 默认 DPI
pub const DEFAULT_DPI: f64 = 100.0;

/// savefig 位图输出的超采样倍数：先按此倍数放大渲染（2× 边长 = 4× 像素），
/// 再用盒式滤波（box filter）平均缩回目标尺寸。等效于 2×2 超采样抗锯齿（SSAA），
/// 让文字、marker、曲线边缘平滑，明显优于无抗锯齿；相比 4×4 只渲染 1/4 像素，
/// savefig 速度约为 4×4 的 2.7 倍，是画质与速度的平衡点。
pub const SUPERSAMPLE: u32 = 2;

pub(crate) static CURRENT_FIGURE: Mutex<Option<Py<Figure>>> = Mutex::new(None);

pub fn set_current_figure(fig: Py<Figure>) {
    if let Ok(mut current) = CURRENT_FIGURE.lock() {
        *current = Some(fig);
    }
}

pub fn get_current_figure(py: Python<'_>) -> PyResult<Bound<'_, Figure>> {
    let guard = CURRENT_FIGURE
        .lock()
        .map_err(|_| PyRuntimeError::new_err("Mutex poisoned"))?;
    match guard.as_ref() {
        Some(fig) => Ok(fig.bind(py).clone()),
        None => Err(PyRuntimeError::new_err(
            "No current figure. Create one with figure() or subplots() first.",
        )),
    }
}

/// figure 注册表（#21，2026-12-05，mpl figure 编号语义）：编号 → Figure 引用。
/// 单一事实来源：所有创建路径（figure() / subplots() / _make_fig_ax 惰性创建）
/// 都登记于此；get_fignums() 枚举、close(fig/'all'/编号) 移除。
/// 直接 rsplotlib.Figure() 构造的图不入册（mpl 亦不支持该用法，number 恒 0）。
pub(crate) static FIGURE_REGISTRY: Mutex<Vec<(u32, Py<Figure>)>> = Mutex::new(Vec::new());

/// 图号自增计数器（单调递增、不复用已关编号——与 mpl 一致）。
static NEXT_FIG_NUM: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(1);

/// 分配下一个自动编号。
pub fn next_figure_number() -> u32 {
    NEXT_FIG_NUM.fetch_add(1, std::sync::atomic::Ordering::Relaxed)
}

/// 登记 figure；编号冲突 = 覆盖登记（支持关闭后同号重建）。
pub fn register_figure(py: Python<'_>, number: u32, fig: &Py<Figure>) {
    if let Ok(mut reg) = FIGURE_REGISTRY.lock() {
        reg.retain(|(n, _)| *n != number);
        reg.push((number, fig.clone_ref(py)));
    }
}

/// 全部打开的图编号（升序）。
pub fn registry_fignums() -> Vec<u32> {
    FIGURE_REGISTRY
        .lock()
        .map(|reg| {
            let mut nums: Vec<u32> = reg.iter().map(|(n, _)| *n).collect();
            nums.sort_unstable();
            nums
        })
        .unwrap_or_default()
}

/// 按编号查找已登记的 figure。
pub fn find_registered_figure(py: Python<'_>, number: u32) -> Option<Py<Figure>> {
    FIGURE_REGISTRY.lock().ok().and_then(|reg| {
        reg.iter()
            .find(|(n, _)| *n == number)
            .map(|(_, f)| f.clone_ref(py))
    })
}

/// 按对象身份移除（返回是否在册）。
pub fn remove_figure(py: Python<'_>, target: &Bound<'_, Figure>) -> bool {
    let target_ptr = target.as_ptr();
    FIGURE_REGISTRY
        .lock()
        .map(|mut reg| {
            let before = reg.len();
            reg.retain(|(_, f)| f.bind(py).as_ptr() != target_ptr);
            reg.len() != before
        })
        .unwrap_or(false)
}

/// 按编号移除并返回被移除的引用（None = 不在册）。
pub fn remove_figure_by_number(number: u32) -> Option<Py<Figure>> {
    FIGURE_REGISTRY.lock().ok().and_then(|mut reg| {
        reg.iter()
            .position(|(n, _)| *n == number)
            .map(|idx| reg.remove(idx).1)
    })
}

/// 清空整个注册表（close('all') 用）。
pub fn clear_figure_registry() {
    if let Ok(mut reg) = FIGURE_REGISTRY.lock() {
        reg.clear();
    }
}

/// Figure 级文本（plt.figtext / fig.text）：画布分数坐标 (0-1)。
#[derive(Clone)]
pub struct FigureText {
    pub x: f64,
    pub y: f64,
    pub text: String,
    pub fontsize: f64,
    /// 颜色串（空 = 黑）；渲染期经 parse_color 解析。
    pub color: String,
    pub ha: String,
    pub va: String,
    pub family: Option<String>,
}

/// Figure 级图例（plt.figlegend / fig.legend）。
#[derive(Clone)]
pub struct FigureLegendSpec {
    /// 条目 (label, color, linestyle, marker, linewidth, alpha)
    pub entries: Vec<(
        String,
        crate::core::colors::RgbColor,
        String,
        Option<String>,
        f64,
        f64,
    )>,
    pub loc: String,
    pub fontsize: f64,
    pub title: Option<String>,
}

#[pyclass]
pub struct Figure {
    pub axes_list: Vec<Py<Axes>>,
    /// 3D 子图（add_subplot_3d / projection='3d'）——占满整个 figure（MVP）。
    pub axes3d_list: Vec<Py<Axes3D>>,
    pub nrows: usize,
    pub ncols: usize,
    pub suptitle: String,
    pub suptitle_pad: f64,
    /// mpl 字体样式 kwargs 存储（2026-12-13——校验后存；渲染按 normal 字体槽
    /// （无 bold/italic 变体——既有子集，mpl 合成 bold 亦走 normal 槽加粗，
    /// 行为近似）。与 Axes title_font* 同款语义。
    pub suptitle_fontweight: Option<String>,
    pub suptitle_fontstyle: Option<String>,
    pub suptitle_variant: Option<String>,
    /// Figure 级文本（plt.figtext / fig.text）。
    pub figure_texts: Vec<FigureText>,
    /// Figure 级图例（plt.figlegend / fig.legend）。
    pub figure_legend: Option<FigureLegendSpec>,
    pub width: u32,
    pub height: u32,
    /// mpl Figure.dpi 属性语义（只读访问）——#[pyo3(get) 暴露]
    #[pyo3(get)]
    pub dpi: f64,
    /// mpl Figure.figsize property：(width_in, height_in)——#[pyo3(get) 暴露。
    /// 派生存储（width/height/dpi 同源）：全部写点（new/set_size/set_dpi/
    /// set_size_inches/pyfuncs figure·subplots 覆写）经 sync_figsize() 同步——
    /// 2026-12-13 探针捕获陈旧值修复（此前 pyplot.figure(figsize=...) 构造后
    /// 覆写 width/height/dpi 不回写 → figsize 恒默认 6.4×4.8）
    #[pyo3(get)]
    pub figsize: (f64, f64),
    pub axes_positions: Vec<(f64, f64, f64, f64)>,
    /// 当前选中的子图下标（plt.subplot 选中后，plt.* 路由到此 axes）
    pub current_axes_index: usize,
    pub facecolor: String,
    /// 图形编号（mpl Figure.number 兼容，#21——2026-12-05）。0 = 未入册
    /// （直接 rsplotlib.Figure() 构造的图）。
    /// #[pyo3(get)] 暴露为 Python 属性——mpl 的 fig.number 是属性访问而非方法调用
    #[pyo3(get)]
    pub number: u32,
    pub subplot_left: f64,
    pub subplot_right: f64,
    pub subplot_bottom: f64,
    pub subplot_top: f64,
    /// 用户经 subplots_adjust / gridspec_kw 显式指定的列间距；None 时走内置默认 + 启发式。
    pub subplot_wspace: Option<f64>,
    /// 用户经 subplots_adjust / gridspec_kw 显式指定的行间距；None 时走内置默认 + 启发式。
    pub subplot_hspace: Option<f64>,
    /// layout='constrained'/'tight' 或 tight_layout() 开启：渲染时按各边装饰范围智能
    /// 反解四周边距，使图四周留白均匀、适中（保持 figsize 不变）。
    pub constrained_layout: bool,
    /// 用户是否经 subplots_adjust 显式设过任一边距（left/right/bottom/top）。为 true 时
    /// 显式值优先，constrained 智能边距不再覆盖，与 matplotlib「显式 subplotpars 关闭
    /// constrained_layout」的行为一致。
    pub margins_user_set: bool,
    /// 规则网格各列宽度相对比例（matplotlib width_ratios）；None 时等分。长度应为 ncols。
    pub width_ratios: Option<Vec<f64>>,
    /// 规则网格各行高度相对比例（matplotlib height_ratios）；None 时等分。长度应为 nrows。
    pub height_ratios: Option<Vec<f64>>,
}

impl Default for Figure {
    fn default() -> Self {
        Self::new()
    }
}

#[pymethods]
impl Figure {
    #[new]
    pub fn new() -> Self {
        // P0-7（2026-12-05）：样式 override 种子（figure.figsize/dpi/facecolor——
        // style.use 推入注册表）；默认 = mpl 对齐当前值（零 override → 行为与
        // 改动前相同）。惰性创建（_make_fig_ax）与 Python Figure() 构造都经此；
        // pyfuncs::figure 显式路径另行解析（该函数覆写 width/height/dpi）。
        let dpi = crate::utils::style::style_override_f64("figure.dpi").unwrap_or(DEFAULT_DPI);
        let (fw, fh) =
            crate::utils::style::style_override_pair("figure.figsize").unwrap_or(DEFAULT_FIGSIZE);
        let w = (fw * dpi).round() as u32;
        let h = (fh * dpi).round() as u32;
        let facecolor_ov = crate::utils::style::style_override_str("figure.facecolor");
        // matplotlib 兼容的默认 subplots_adjust 边距
        // matplotlib 默认: left=0.125, right=0.9, bottom=0.11, top=0.88
        Figure {
            axes_list: Vec::new(),
            axes3d_list: Vec::new(),
            nrows: 1,
            ncols: 1,
            suptitle: String::new(),
            suptitle_pad: 5.0,
            suptitle_fontweight: None,
            suptitle_fontstyle: None,
            suptitle_variant: None,
            figure_texts: Vec::new(),
            figure_legend: None,
            width: w,
            height: h,
            dpi,               // P0-7：override 种子（局部变量已解析）
            figsize: (fw, fh), // mpl figsize property 种子（与 width/height/dpi 同源）
            number: 0,         // #21：0 = 未入册（直接 rsplotlib.Figure() 构造）
            axes_positions: Vec::new(),
            current_axes_index: 0,
            facecolor: facecolor_ov.unwrap_or_else(|| "white".to_string()), // P0-7 种子
            subplot_left: 0.125,
            subplot_right: 0.9,
            subplot_bottom: 0.11,
            subplot_top: 0.88,
            subplot_wspace: None,
            subplot_hspace: None,
            constrained_layout: false,
            margins_user_set: false,
            width_ratios: None,
            height_ratios: None,
        }
    }

    #[doc = "获取网格行数"]
    fn nrows(&self) -> usize {
        self.nrows
    }

    #[doc = "获取网格列数"]
    fn ncols(&self) -> usize {
        self.ncols
    }

    #[doc = "获取子图左边界"]
    fn subplot_left(&self) -> f64 {
        self.subplot_left
    }

    #[doc = "获取子图右边界"]
    fn subplot_right(&self) -> f64 {
        self.subplot_right
    }

    #[doc = "获取子图下边界"]
    fn subplot_bottom(&self) -> f64 {
        self.subplot_bottom
    }

    #[doc = "获取子图上边界"]
    fn subplot_top(&self) -> f64 {
        self.subplot_top
    }

    #[doc = "获取子图列间距"]
    fn subplot_wspace(&self) -> Option<f64> {
        self.subplot_wspace
    }

    #[doc = "获取子图行间距"]
    fn subplot_hspace(&self) -> Option<f64> {
        self.subplot_hspace
    }

    #[doc = "获取列宽比例"]
    fn width_ratios(&self) -> Option<Vec<f64>> {
        self.width_ratios.clone()
    }

    #[doc = "获取行高比例"]
    fn height_ratios(&self) -> Option<Vec<f64>> {
        self.height_ratios.clone()
    }

    #[doc = "设置图形像素尺寸"]
    fn set_size(&mut self, width: u32, height: u32) {
        self.width = width;
        self.height = height;
        self.sync_figsize();
    }

    #[doc = "设置图形分辨率 (每英寸点数)"]
    fn set_dpi(&mut self, dpi: f64) {
        self.dpi = dpi;
        self.sync_figsize();
    }

    #[pyo3(signature = (text, pad=5.0, fontweight=None, fontstyle=None, variant=None))]
    fn suptitle(
        &mut self,
        text: String,
        pad: f64,
        fontweight: Option<String>,
        fontstyle: Option<String>,
        variant: Option<String>,
    ) -> PyResult<()> {
        // 字体样式 kwargs 校验（mpl ValueError 语义——无效值硬断点消除；
        // helper 在 axes.rs（pub(crate) 可见性——同 crate figure 模块互用））
        crate::figure::axes::validate_font_style_kwargs(
            fontweight.as_deref(),
            fontstyle.as_deref(),
            variant.as_deref(),
        )?;
        self.suptitle = text;
        self.suptitle_pad = pad;
        self.suptitle_fontweight = fontweight;
        self.suptitle_fontstyle = fontstyle;
        self.suptitle_variant = variant;
        Ok(())
    }

    /// mpl Figure.legend（plt.figlegend）：Figure 级图例。
    ///
    /// handles 未传时自动收集各 Axes 的图例条目（labels 可覆盖条目文本）。
    /// 子集：返回 None（mpl 返回 Legend）；样例线仅实线渲染
    /// （linestyle/marker 样式记录为子集）。
    #[pyo3(signature = (handles=None, labels=None, loc=None, fontsize=None, title=None))]
    fn legend(
        &mut self,
        py: Python<'_>,
        handles: Option<Bound<'_, PyAny>>,
        labels: Option<Bound<'_, PyAny>>,
        loc: Option<String>,
        fontsize: Option<f64>,
        title: Option<String>,
    ) -> PyResult<()> {
        let mut entries: Vec<(
            String,
            crate::core::colors::RgbColor,
            String,
            Option<String>,
            f64,
            f64,
        )> = Vec::new();
        if let Some(h) = handles {
            let mut lbls: Vec<String> = Vec::new();
            if let Some(l) = labels {
                lbls = l.extract::<Vec<String>>().unwrap_or_else(|_| {
                    let mut out = Vec::new();
                    if let Ok(it) = l.try_iter() {
                        for v in it.flatten() {
                            out.push(v.to_string());
                        }
                    }
                    out
                });
            }
            for item in h.try_iter()?.flatten() {
                let color = item
                    .getattr("get_color")
                    .ok()
                    .and_then(|f| f.call0().ok())
                    .and_then(|v| v.extract::<String>().ok())
                    .and_then(|s| crate::core::colors::parse_color(&s, 0).ok())
                    .unwrap_or(crate::core::colors::RgbColor(0, 0, 0));
                let label = lbls.get(entries.len()).cloned().unwrap_or_default();
                entries.push((label, color, "-".to_string(), None, 1.5, 1.0));
            }
        } else {
            for ax_py in &self.axes_list {
                let ax_ref = ax_py.bind(py);
                entries.extend(ax_ref.borrow().legend_labels.iter().cloned());
            }
            if let Some(l) = labels {
                let lbls = l.extract::<Vec<String>>().unwrap_or_else(|_| {
                    let mut out = Vec::new();
                    if let Ok(it) = l.try_iter() {
                        for v in it.flatten() {
                            out.push(v.to_string());
                        }
                    }
                    out
                });
                for (i, e) in entries.iter_mut().enumerate() {
                    if i < lbls.len() {
                        e.0 = lbls[i].clone();
                    }
                }
            }
        }
        if entries.is_empty() {
            return Ok(());
        }
        self.figure_legend = Some(FigureLegendSpec {
            entries,
            loc: loc.unwrap_or_else(|| "center".to_string()),
            fontsize: fontsize.unwrap_or(10.0),
            title,
        });
        Ok(())
    }

    /// mpl Figure.text（plt.figtext）：画布分数坐标 (0-1) 绘制文本。
    ///
    /// 子集记录：返回 ()（mpl 返回 Text——figure 级无元素模型）；va='baseline'
    /// 用 mathtext Baseline 对齐实现；fontdict 未接线（kwargs 直传 fontsize/
    /// color/ha/va/family）。
    ///
    /// 示例:
    ///     >>> fig.text(0.5, 0.02, "注：数据来源", ha="center", fontsize=8)
    #[pyo3(signature = (x, y, s, fontsize=None, color=None, ha=None, va=None, family=None))]
    fn text(
        &mut self,
        x: f64,
        y: f64,
        s: String,
        fontsize: Option<f64>,
        color: Option<String>,
        ha: Option<String>,
        va: Option<String>,
        family: Option<String>,
    ) {
        self.figure_texts.push(FigureText {
            x,
            y,
            text: s,
            fontsize: fontsize.unwrap_or(10.0),
            color: color.unwrap_or_default(),
            ha: ha.unwrap_or_else(|| "left".to_string()),
            va: va.unwrap_or_else(|| "baseline".to_string()),
            family,
        });
    }

    /// mpl Figure.colorbar（第十二批，2026-12-06）：`fig.colorbar(im, ...)`
    /// 入口——目标解析 ax > mappable.axes（getattr——rsplotlib imshow 返回
    /// () 故 mappable.axes 实际不存在——mappable 仅 API 兼容——记录）>
    /// 当前轴（axes_list[current]——rsplotlib 实用兜底——mpl 强制
    /// mappable/ax——记录）；kwargs = 显式参数（mpl 关键字直通——不支持的
    /// mpl kwargs（cax/use_gridspec/drawedges/boundaries…）→ pyo3 TypeError
    /// 显式——子集）；返回 ColorbarHandle（mpl 返回 Colorbar）。
    ///
    /// 未接线（记录）：cax（colorbar 无独立轴模型——仍忽略）、use_gridspec、
    /// on-the-fly Colorizer；format 与 enable_colorbar_ex 同款 duck（str/
    /// callable——callable → enable 期刻度标签预计算）。
    ///
    /// 示例:
    ///     >>> im = ax.imshow(data, cmap="hot")
    ///     >>> fig.colorbar(im, label="强度", shrink=0.8)
    #[pyo3(signature = (mappable=None, ax=None, location=None, orientation=None,
        shrink=None, aspect=None, pad=None, fraction=None, label=None, extend=None,
        ticks=None, format=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn colorbar(
        &self,
        py: Python<'_>,
        mappable: Option<&Bound<'_, PyAny>>,
        ax: Option<&Bound<'_, PyAny>>,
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
        // 目标解析：ax > mappable.axes（getattr——失败宽松 fall-through 当前
        // 轴）> 当前轴（实用兜底——记录）。
        let target: Bound<'_, Axes> = if let Some(ax_b) = ax {
            ax_b.cast::<Axes>()?.into()
        } else if let Some(m) = mappable {
            match m.getattr("axes") {
                Ok(o) => o.cast::<Axes>()?.into(),
                Err(_) => {
                    if self.axes_list.is_empty() {
                        return Err(PyRuntimeError::new_err(
                            "Figure has no axes (cannot resolve colorbar target)",
                        ));
                    }
                    let idx = self.current_axes_index.min(self.axes_list.len() - 1);
                    self.axes_list[idx].bind(py).into()
                }
            }
        } else {
            if self.axes_list.is_empty() {
                return Err(PyRuntimeError::new_err(
                    "Figure has no axes (cannot resolve colorbar target)",
                ));
            }
            let idx = self.current_axes_index.min(self.axes_list.len() - 1);
            self.axes_list[idx].bind(py).into()
        };
        let mut ax_mut = target.borrow_mut();
        let handle = ax_mut.enable_colorbar_ex(
            py,
            location,
            orientation,
            shrink,
            aspect,
            pad,
            fraction,
            label,
            extend,
            ticks,
            format,
        )?;
        Ok(handle)
    }

    #[pyo3(signature = (left=None, right=None, bottom=None, top=None, wspace=None, hspace=None))]
    /// mpl Figure.subplots_adjust：调整子图布局边距（None = 保持现值）。
    ///
    /// 参数:
    ///     left/right/bottom/top: 画布四边留白（0–1 画布分数）
    ///     wspace/hspace: 子图间水平/垂直间距（相对子图平均宽/高）
    ///
    /// 示例:
    ///     >>> fig.subplots_adjust(wspace=0.4, top=0.9)
    pub fn subplots_adjust(
        &mut self,
        left: Option<f64>,
        right: Option<f64>,
        bottom: Option<f64>,
        top: Option<f64>,
        wspace: Option<f64>,
        hspace: Option<f64>,
    ) {
        if let Some(v) = left {
            self.subplot_left = v;
            self.margins_user_set = true;
        }
        if let Some(v) = right {
            self.subplot_right = v;
            self.margins_user_set = true;
        }
        if let Some(v) = bottom {
            self.subplot_bottom = v;
            self.margins_user_set = true;
        }
        if let Some(v) = top {
            self.subplot_top = v;
            self.margins_user_set = true;
        }
        if let Some(v) = wspace {
            self.subplot_wspace = Some(v);
        }
        if let Some(v) = hspace {
            self.subplot_hspace = Some(v);
        }
    }

    #[doc = "开启/关闭智能布局引擎（layout='constrained'/'tight' 或 tight_layout()）。\n开启后渲染时按各边装饰范围反解四周边距，使留白均匀、适中（保持 figsize 不变）。"]
    fn set_constrained_layout(&mut self, on: bool) {
        self.constrained_layout = on;
    }

    /// mpl Figure.get_size_inches：返回 (width_in, height_in)（dpi 换算）。
    pub fn get_size_inches(&self) -> (f64, f64) {
        let dpi = if self.dpi > 0.0 { self.dpi } else { 100.0 };
        (self.width as f64 / dpi, self.height as f64 / dpi)
    }

    /// figsize 字段同步（width/height/dpi → figsize inches——全部写点调用；
    /// 单一事实来源不变量守卫见 testing/ 探针）。
    fn sync_figsize(&mut self) {
        let dpi = if self.dpi > 0.0 { self.dpi } else { 100.0 };
        self.figsize = (self.width as f64 / dpi, self.height as f64 / dpi);
    }

    /// mpl Figure.set_size_inches(w, h, forward=True)：按英寸重设画布尺寸。
    /// forward 参数接受但不生效（无 canvas 交互模型——子集记录）；w/h 亦接受
    /// 单序列参数（(w, h) tuple/list——mpl set_size_inches 双形态同款）。
    #[pyo3(signature = (w, h=None, forward=true))]
    pub fn set_size_inches(
        &mut self,
        w: &Bound<'_, PyAny>,
        h: Option<f64>,
        forward: bool,
    ) -> PyResult<()> {
        // mpl forward 参数（forward=True 同时传播到 canvas/子图）——无 canvas
        // 交互模型，接受但不生效（子集记录）
        let _ = forward;
        let (wi, hi) = match h {
            Some(hv) => (w.extract::<f64>()?, hv),
            None => {
                // 单参形态：(w, h) 序列
                let seq: Vec<f64> = w.extract()?;
                if seq.len() != 2 {
                    return Err(PyValueError::new_err(
                        "set_size_inches: 单参形态需要 (width, height) 两个值",
                    ));
                }
                (seq[0], seq[1])
            }
        };
        if wi <= 0.0 || hi <= 0.0 {
            return Err(PyValueError::new_err("set_size_inches: 尺寸必须为正"));
        }
        let dpi = if self.dpi > 0.0 { self.dpi } else { 100.0 };
        self.width = (wi * dpi).round().max(1.0) as u32;
        self.height = (hi * dpi).round().max(1.0) as u32;
        self.sync_figsize();
        Ok(())
    }

    #[doc = "调整子图间距"]
    fn tight_layout(&mut self) {
        self.constrained_layout = true;
    }

    #[doc = "设置图形背景颜色"]
    fn set_facecolor(&mut self, color: &str) {
        self.facecolor = color.to_string();
    }

    #[doc = "清除所有子图"]
    fn clear(&mut self) {
        self.axes_list.clear();
        self.axes_positions.clear();
        self.current_axes_index = 0;
    }

    #[doc = "返回所有子图的列表"]
    fn axes<'a>(&self, py: Python<'a>) -> Vec<Bound<'a, Axes>> {
        self.axes_list
            .iter()
            .map(|ax| ax.bind(py).clone())
            .collect()
    }

    #[doc = "移除指定的子图"]
    #[allow(unused_variables)]
    fn remove_axes(&mut self, py: Python, ax: &Bound<'_, PyAny>) {
        if let Some(idx) = self
            .axes_list
            .iter()
            .position(|a| a.as_ptr() == ax.as_ptr())
        {
            self.axes_list.remove(idx);
            self.axes_positions.remove(idx);
            if self.current_axes_index >= self.axes_list.len() {
                self.current_axes_index = self.axes_list.len().saturating_sub(1);
            }
        }
    }

    #[doc = "清除所有子图"]
    fn clf(&mut self) {
        self.axes_list.clear();
        self.axes_positions.clear();
        self.current_axes_index = 0;
    }

    #[doc = "添加子图"]
    /// 创建 3D 子图（projection='3d' 路由）。
    /// (nrows, ncols, index) 指定子图网格位置；缺省 (1,1,1) 占满 figure。
    #[pyo3(signature = (nrows=1, ncols=1, index=1))]
    fn add_subplot_3d(
        &mut self,
        py: Python,
        nrows: usize,
        ncols: usize,
        index: usize,
    ) -> PyResult<Py<Axes3D>> {
        let mut ax = Axes3D::new();
        ax.cell = Some((nrows.max(1), ncols.max(1), index.max(1)));
        let ax = Py::new(py, ax)?;
        self.axes3d_list.push(ax.clone_ref(py));
        Ok(ax)
    }

    #[pyo3(signature = (spec))]
    #[allow(unused_variables)]
    fn add_subplot(&mut self, py: Python, spec: &Bound<'_, PyAny>) -> PyResult<Py<Axes>> {
        let (left, right, bottom, top) = if spec.getattr("rowStart").is_ok() {
            let num_rows: f64 = spec
                .getattr("numRows")?
                .extract::<i32>()
                .map(|v| v as f64)
                .unwrap_or(100.0);
            let num_cols: f64 = spec
                .getattr("numCols")?
                .extract::<i32>()
                .map(|v| v as f64)
                .unwrap_or(100.0);
            let row_start: f64 = spec
                .getattr("rowStart")?
                .extract::<i32>()
                .map(|v| v as f64)
                .unwrap_or(0.0);
            let row_stop: f64 = spec
                .getattr("rowStop")?
                .extract::<i32>()
                .map(|v| v as f64)
                .unwrap_or(num_rows);
            let col_start: f64 = spec
                .getattr("colStart")?
                .extract::<i32>()
                .map(|v| v as f64)
                .unwrap_or(0.0);
            let col_stop: f64 = spec
                .getattr("colStop")?
                .extract::<i32>()
                .map(|v| v as f64)
                .unwrap_or(num_cols);

            let left = col_start / num_cols;
            let right = col_stop / num_cols;
            let bottom = 1.0 - row_stop / num_rows;
            let top = 1.0 - row_start / num_rows;

            (left, right, bottom, top)
        } else {
            (0.0, 1.0, 0.0, 1.0)
        };
        let projection = spec
            .getattr("projection")
            .ok()
            .and_then(|p| p.extract::<String>().ok())
            .unwrap_or_else(|| "rectilinear".to_string());
        let mut ax = Axes::new();
        ax.projection = projection;
        // 第十三批：spec-based 位置注入（get_position——original 分配位置；
        // 渲染照旧网格/axes_positions 分支——零变化）。
        ax.position = Some((left, bottom, right - left, top - bottom));

        // 继承已有 axes 的样式
        if !self.axes_list.is_empty() {
            let first_ax = self.axes_list[0].borrow(py);
            ax.facecolor = first_ax.facecolor.clone();
            ax.grid_visible = first_ax.grid_visible;
            ax.grid_axis = first_ax.grid_axis.clone();
            ax.grid_color = first_ax.grid_color.clone();
            ax.grid_linestyle = first_ax.grid_linestyle.clone();
            ax.grid_linewidth = first_ax.grid_linewidth;
            ax.x_tick_color = first_ax.x_tick_color.clone();
            ax.y_tick_color = first_ax.y_tick_color.clone();
            ax.x_tick_labelcolor = first_ax.x_tick_labelcolor.clone();
            ax.y_tick_labelcolor = first_ax.y_tick_labelcolor.clone();
            ax.xlabel_color = first_ax.xlabel_color;
            ax.ylabel_color = first_ax.ylabel_color;
            ax.tick_labelsize = first_ax.tick_labelsize;
        }

        let ax_py = Py::new(py, ax)?;
        crate::utils::pyfuncs::init_axes_self_py(&ax_py, py);
        self.axes_list.push(ax_py.clone_ref(py));
        self.axes_positions.push((left, right, bottom, top));
        self.current_axes_index = self.axes_list.len() - 1;
        Ok(ax_py)
    }

    #[doc = "按图内相对位置直接添加子图。\n\n第十三批：mpl rect 形态 add_axes([left, bottom, width, height])（list/tuple\n单参——mpl Figure.add_axes 单参语义）+ rsplotlib 既有四参形态向后兼容。\n均为 [0,1] 使用区（去除四周边距后的绘图区）分数。\nsubplot_mosaic 等自定义布局据此放置带间距的跨格子图。"]
    #[pyo3(signature = (left, bottom=None, width=None, height=None, projection=None))]
    fn add_axes(
        &mut self,
        py: Python,
        left: &Bound<'_, PyAny>,
        bottom: Option<f64>,
        width: Option<f64>,
        height: Option<f64>,
        projection: Option<String>,
    ) -> PyResult<Py<Axes>> {
        // 第十三批：形态判别——mpl rect 形态（[l,b,w,h] 单参——bottom/
        // width/height 全 None）vs 既有四参形态（pyplot.py:2941 调用点——
        // 向后兼容）；混合/部分给定 → TypeError 显式。
        let (left, bottom, width, height) = match (bottom, width, height) {
            (None, None, None) => {
                let rect: Vec<f64> = left.extract().map_err(|_| PyTypeError::new_err(
                    "add_axes() rect must be a sequence of 4 numbers [left, bottom, width, height]",
                ))?;
                if rect.len() != 4 {
                    return Err(PyValueError::new_err(format!(
                        "rect must be [left, bottom, width, height] (4 elements), got {}",
                        rect.len()
                    )));
                }
                (rect[0], rect[1], rect[2], rect[3])
            }
            (Some(b), Some(w), Some(h)) => {
                let l: f64 = left.extract().map_err(|_| {
                    PyTypeError::new_err("add_axes() takes rect [l,b,w,h] or 4 positional numbers")
                })?;
                (l, b, w, h)
            }
            _ => {
                return Err(PyTypeError::new_err(
                    "add_axes() takes rect [left, bottom, width, height] or 4 positional arguments",
                ));
            }
        };
        let mut ax = Axes::new();
        ax.projection = projection.unwrap_or_else(|| "rectilinear".to_string());
        // 第十三批：add_axes 直接注入（left/bottom/width/height mpl 语义——
        // get_position 读；渲染照旧 axes_positions 分支——零变化）。
        ax.position = Some((left, bottom, width, height));
        let ax_py = Py::new(py, ax)?;
        crate::utils::pyfuncs::init_axes_self_py(&ax_py, py);
        self.axes_list.push(ax_py.clone_ref(py));
        self.axes_positions
            .push((left, left + width, bottom, bottom + height));
        self.current_axes_index = self.axes_list.len() - 1;
        Ok(ax_py)
    }

    #[doc = "返回所有坐标轴对象列表"]
    fn get_axes<'a>(&self, py: Python<'a>) -> Vec<Bound<'a, Axes>> {
        self.axes_list
            .iter()
            .map(|ax| ax.bind(py).clone())
            .collect()
    }

    #[doc = "保存图形到文件\n\n参数:\n    filename: 文件名, 支持 .png/.jpg/.svg/.pdf/.webp/.tiff（PathLike 亦可）；文件对象（io.BytesIO 等 write 协议——2026-12-18，mpl savefig 同款）渲染到内存后单次 write()，格式需显式 format=（无扩展名可推断）\n    dpi: 可选分辨率, 默认与创建时一致\n    facecolor: 可选，仅覆盖本次保存的图形背景色（渲染后恢复，不影响 figure 持久状态；对 PNG/JPG 生效，SVG 保持透明画布与 mpl 一致）\n    format: 可选输出格式（'png'/'jpg'/'jpeg'/'svg'/'pdf'/'webp'/'tiff'——覆盖 filename 扩展名推断，mpl savefig format 参数）\n    quality: JPEG/WebP 有损编码质量 1-100（默认 90——mpl jpeg 默认一致；仅 lossy=True 时 WebP 生效）\n    transparent: mpl savefig transparent——SVG 输出天然透明画布（no-op）；位图（PNG/JPG）需 RGBA 渲染管线（阶段 3 工程）——显式提供时 UserWarning 并忽略（plt.savefig 同款策略）\n    bbox_inches: 'tight' → 渲染后按内容边界裁剪（+12px pad——mpl tight 语义，\n        2026-12-19 接线：此前仅 tight_layout 不裁剪——固定 cell 边距致图四周\n        留白 12-16% 远大于 mpl ~2%）；None/'standard' → 原样；数值裁剪框暂未\n        支持（plt.savefig 层告警忽略）\n    lossy: WebP 有损编码切换（默认 False → 无损 VP8L——图表内容无损更小且\n        精确；True → 有损 VP8 quality 90——照片类内容或极限体积用。实测\n        image-webp 有损编码器对图表反大于无损：q90 23.5KB > VP8L 16.3KB）\n    compression: TIFF 压缩算法（'lzw' 默认——TIFF 最通用 / 'deflate' 更高\n        压缩比 / 'none' 无压缩最大兼容；仅 TIFF 格式生效）"]
    #[pyo3(signature = (filename, dpi=None, facecolor=None, format=None, quality=None, transparent=None, bbox_inches=None, lossy=None, compression=None))]
    fn savefig(
        &mut self,
        py: Python<'_>,
        filename: &Bound<'_, PyAny>,
        dpi: Option<f64>,
        facecolor: Option<String>,
        format: Option<String>,
        quality: Option<u32>,
        transparent: Option<bool>,
        bbox_inches: Option<String>,
        lossy: Option<bool>,
        compression: Option<String>,
    ) -> PyResult<()> {
        let tight_crop = bbox_inches
            .as_deref()
            .map(|s| s.eq_ignore_ascii_case("tight"))
            .unwrap_or(false);
        // 文件对象支持（2026-12-18——vswr_analyze.py savefig(io.BytesIO()) 断点；
        // mpl savefig 接受任意 write 协议对象）：write 属性探测 → 渲染到内存
        // 缓冲后单次 write()。探测置于 PathLike 提取前（BytesIO 无 fspath——
        // 提取必失败）。format 显式给定亦覆盖扩展名推断（无扩展名场景）。
        if filename.hasattr("write")? {
            let fmt_owned = format.map(|f| f.to_ascii_lowercase());
            let fmt_ref = fmt_owned.as_deref();
            // 文件对象无扩展名可推断——仅显式 format= 决定格式（默认 PNG）
            let is_svg = fmt_ref.map(|f| f == "svg").unwrap_or(false);
            let is_jpg = fmt_ref.map(|f| f == "jpg" || f == "jpeg").unwrap_or(false);
            let is_pdf = fmt_ref.map(|f| f == "pdf").unwrap_or(false);
            let is_webp = fmt_ref.map(|f| f == "webp").unwrap_or(false);
            let is_tiff = fmt_ref.map(|f| f == "tiff").unwrap_or(false);
            let is_ps = fmt_ref.map(|f| f == "ps").unwrap_or(false);
            let is_eps = fmt_ref.map(|f| f == "eps").unwrap_or(false);
            // WebP lossy 参数（savefig lossy=——默认无损 VP8L；lossy=True 切
            // 有损 VP8 quality 90。图表内容无损更小且精确——image-webp 有损
            // 编码器压缩比不及 libwebp，q90 反大于无损实证）
            let webp_lossy = lossy.unwrap_or(false);
            let used_dpi = dpi.unwrap_or(self.dpi);
            let font_scale = used_dpi / 72.0;
            let res = if self.dpi > 0.0 {
                used_dpi / self.dpi
            } else {
                1.0
            };
            let out_w = ((self.width as f64 * res).round() as u32).max(1);
            let out_h = ((self.height as f64 * res).round() as u32).max(1);
            // facecolor 仅覆盖本次保存（P0-8 同款语义）
            let saved =
                facecolor.map(|new_color| std::mem::replace(&mut self.facecolor, new_color));
            let result = (|| -> PyResult<()> {
                if is_svg {
                    let content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                    filename.call_method1("write", (PyBytes::new(py, content.as_bytes()),))?;
                } else if is_pdf {
                    // PDF（format='pdf'）：SVG 渲染管线 → pdf-writer 转字节流。
                    // 字体嵌入：默认 sans TTF 二进制（font_stack 启动期注册），
                    // 未注册时 PDF 仍有效（文本跳过）。
                    let svg_content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                    let width_in = out_w as f64 / used_dpi;
                    let height_in = out_h as f64 / used_dpi;
                    let font_ttf = crate::utils::font_stack::default_font_bytes();
                    let bytes = crate::utils::pdf_backend::svg_to_pdf_bytes(
                        &svg_content,
                        width_in,
                        height_in,
                        font_ttf,
                    )
                    .map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to generate PDF: {}", e))
                    })?;
                    filename.call_method1("write", (PyBytes::new(py, &bytes),))?;
                } else if is_jpg {
                    let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                    // tight 裁剪（2026-12-19——mpl savefig tight 语义）
                    let (rgb, cw, ch) = if tight_crop {
                        self.crop_rgb_tight(&rgb, out_w, out_h)
                    } else {
                        (rgb, out_w, out_h)
                    };
                    let q = quality.unwrap_or(90).clamp(1, 100) as u8;
                    let bytes = self.encode_jpg_bytes(&rgb, cw, ch, q)?;
                    filename.call_method1("write", (PyBytes::new(py, &bytes),))?;
                } else if is_webp {
                    // WebP（format='webp'）：SSAA 渲染 → 无损 VP8L 编码
                    let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                    // tight 裁剪（同 PNG 分支）
                    let (rgb, cw, ch) = if tight_crop {
                        self.crop_rgb_tight(&rgb, out_w, out_h)
                    } else {
                        (rgb, out_w, out_h)
                    };
                    let bytes = self.encode_webp_bytes(&rgb, cw, ch, webp_lossy, quality)?;
                    filename.call_method1("write", (PyBytes::new(py, &bytes),))?;
                } else if is_tiff {
                    // TIFF（format='tiff'）：SSAA 渲染 → RGB8 + LZW 压缩
                    let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                    // tight 裁剪（同 PNG 分支）
                    let (rgb, cw, ch) = if tight_crop {
                        self.crop_rgb_tight(&rgb, out_w, out_h)
                    } else {
                        (rgb, out_w, out_h)
                    };
                    let bytes = self.encode_tiff_bytes(&rgb, cw, ch, compression.as_deref())?;
                    filename.call_method1("write", (PyBytes::new(py, &bytes),))?;
                } else if is_ps || is_eps {
                    // PostScript（format='ps'/'eps'）：SVG 渲染管线 → hand-generated
                    // PS 栈式指令（矢量输出——学术出版/打印传统格式）
                    let width_pt = out_w as f64 / used_dpi * 72.0;
                    let height_pt = out_h as f64 / used_dpi * 72.0;
                    let svg_content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                    let bytes = crate::utils::ps_backend::svg_to_ps_bytes(
                        &svg_content,
                        width_pt,
                        height_pt,
                        is_eps,
                    )
                    .map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to generate PostScript: {}", e))
                    })?;
                    filename.call_method1("write", (PyBytes::new(py, &bytes),))?;
                } else {
                    let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                    // tight 裁剪（2026-12-19——mpl savefig tight 语义）
                    let (rgb, cw, ch) = if tight_crop {
                        self.crop_rgb_tight(&rgb, out_w, out_h)
                    } else {
                        (rgb, out_w, out_h)
                    };
                    let bytes = if self.has_gradient_content(py) {
                        self.encode_png_truecolor_bytes(&rgb, cw, ch, used_dpi)?
                    } else {
                        self.encode_png_indexed_bytes(&rgb, cw, ch, used_dpi)?
                    };
                    filename.call_method1("write", (PyBytes::new(py, &bytes),))?;
                }
                Ok(())
            })();
            if let Some(old) = saved {
                self.facecolor = old;
            }
            return result;
        }
        // PathLike 支持：非 str（pathlib.Path 等）经 pyo3 原生 PathBuf 提取
        //（os.PathLike 协议——pyo3 0.30 extract::<PathBuf> 内建支持，避免
        // call_method1("fspath") 的 IntoPyObject 递归溢出）
        let filename: String = match filename.extract::<String>() {
            Ok(s) => s,
            Err(_) => {
                let p: std::path::PathBuf = filename.extract()?;
                p.to_string_lossy().to_string()
            }
        };
        // mpl savefig transparent（2026-12-13 接线）：SVG 渲染管线本就不画背景
        // 矩形（fill_bg=false——天然透明，no-op）；位图需 RGBA 全链路（后端缓冲
        // 3 通道→4、canvas blit、SSAA 降采样、PNG Rgba 编码——阶段 3 工程），
        // 显式提供时 UserWarning 并忽略（plt.savefig 同款策略——P0-8 先例：
        // 不静默丢弃）。
        if transparent.unwrap_or(false) {
            let is_svg = format
                .as_deref()
                .map(|f| f.eq_ignore_ascii_case("svg"))
                .unwrap_or({
                    let lower = filename.to_ascii_lowercase();
                    lower.ends_with(".svg")
                });
            if !is_svg {
                let warnings = py.import("warnings")?;
                warnings.call_method1(
                    "warn",
                    (
                        "savefig: transparent 对位图格式（PNG/JPG）暂未支持（需 RGBA 渲染管线，见审计报告 P0-8 追踪项）；SVG 输出天然透明",
                    ),
                )?;
            }
        }
        // P0-8（2026-12-05）：facecolor 仅覆盖本次保存，渲染完成后恢复原值
        let saved = facecolor.map(|new_color| std::mem::replace(&mut self.facecolor, new_color));
        let result = self.savefig_impl(
            py,
            &filename,
            dpi,
            format.as_deref(),
            quality,
            tight_crop,
            lossy,
            compression.as_deref(),
        );
        if let Some(old) = saved {
            self.facecolor = old;
        }
        result
    }

    fn savefig_impl(
        &self,
        py: Python,
        filename: &str,
        dpi: Option<f64>,
        format: Option<&str>,
        quality: Option<u32>,
        tight_crop: bool,
        lossy: Option<bool>,
        compression: Option<&str>,
    ) -> PyResult<()> {
        let used_dpi = dpi.unwrap_or(self.dpi);
        // dpi 只决定输出分辨率(清晰度)，不改变字体/线宽/布局相对图形的观感。
        // figure 自身像素尺寸 self.width×self.height = figsize×self.dpi 是「基准画布」，
        // 字体等一切几何按此基准校准。输出时整幅按 res = used_dpi/self.dpi 同比缩放：
        // 输出像素 = figsize×used_dpi，字体像素也同比放大，两者抵消后字体占比恒定——
        // 因此改变 dpi 只改变像素数（更清晰/更模糊），图面观感不变。
        let res = if self.dpi > 0.0 {
            used_dpi / self.dpi
        } else {
            1.0
        };
        let out_w = ((self.width as f64 * res).round() as u32).max(1);
        let out_h = ((self.height as f64 * res).round() as u32).max(1);
        let font_scale = used_dpi / 72.0;
        // format 参数（mpl savefig format=）：显式格式覆盖 filename 扩展名推断；
        // 无扩展名且无 format → ValueError（mpl 同款校验语义）
        let fmt = match format.map(|f| f.to_ascii_lowercase()) {
            Some(f) => Some(f),
            None => {
                let lower = filename.to_ascii_lowercase();
                if lower.ends_with(".png") {
                    Some("png".to_string())
                } else if lower.ends_with(".jpg") || lower.ends_with(".jpeg") {
                    Some("jpg".to_string())
                } else if lower.ends_with(".svg") {
                    Some("svg".to_string())
                } else if lower.ends_with(".pdf") {
                    Some("pdf".to_string())
                } else if lower.ends_with(".webp") {
                    Some("webp".to_string())
                } else if lower.ends_with(".tif") || lower.ends_with(".tiff") {
                    Some("tiff".to_string())
                } else if lower.ends_with(".ps") {
                    Some("ps".to_string())
                } else if lower.ends_with(".eps") {
                    Some("eps".to_string())
                } else {
                    return Err(PyValueError::new_err(format!(
                        "Format could not be determined from file extension: '{filename}'"
                    )));
                }
            }
        };
        match fmt.as_deref() {
            Some("png") => {
                // SSAA 超采样：先按 SUPERSAMPLE 倍边长渲染，再盒式滤波缩回目标尺寸。
                // 含平滑渐变（colorbar / imshow）时颜色数远超 256，量化会产生明显色带，改写
                // 真彩 RGB PNG 保留平滑渐变；其余（折线/散点等）量化到 256 色近乎无损且体积仅
                // 真彩 1/3~1/4。
                let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                // tight 裁剪（2026-12-19——mpl savefig bbox_inches='tight' 语义）
                let (rgb, out_w, out_h) = if tight_crop {
                    self.crop_rgb_tight(&rgb, out_w, out_h)
                } else {
                    (rgb, out_w, out_h)
                };
                if self.has_gradient_content(py) {
                    self.write_rgb_png_truecolor(filename, &rgb, out_w, out_h, used_dpi)
                } else {
                    self.write_rgb_png_indexed(filename, &rgb, out_w, out_h, used_dpi)
                }
            }
            Some("jpg") | Some("jpeg") => {
                let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                // tight 裁剪（同 PNG 分支）
                let (rgb, out_w, out_h) = if tight_crop {
                    self.crop_rgb_tight(&rgb, out_w, out_h)
                } else {
                    (rgb, out_w, out_h)
                };
                // mpl jpeg 默认 quality=90——参数化（jpeg_encoder quality: u8）
                let q = quality.unwrap_or(90).clamp(1, 100) as u8;
                self.write_rgb_jpg(filename, &rgb, out_w, out_h, q)
            }
            // WebP（format='webp' 或扩展名推断）：SSAA 渲染 → 无损 VP8L 默认
            // （图表内容无损 16.3KB 视觉精确无损）/ lossy=True 切有损 VP8
            // quality 90——image-webp 有损编码器对图表反更大（q90 23.5KB >
            // VP8L 16.3KB 实证，crate 文档自述 encoder 较 basic）
            Some("webp") => {
                let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                // tight 裁剪（同 PNG 分支）
                let (rgb, out_w, out_h) = if tight_crop {
                    self.crop_rgb_tight(&rgb, out_w, out_h)
                } else {
                    (rgb, out_w, out_h)
                };
                self.write_rgb_webp(
                    filename,
                    &rgb,
                    out_w,
                    out_h,
                    lossy.unwrap_or(false),
                    quality,
                )
            }
            // TIFF（format='tiff' 或 .tif/.tiff 扩展名推断）：SSAA 渲染 →
            // RGB8 + LZW 压缩（地理/医学影像标准格式；LZW 为 TIFF 最通用
            // 压缩算法——所有阅读器支持）。compression= 切 deflate/none。
            Some("tiff") => {
                let rgb = self.render_downsampled_rgb(py, out_w, out_h, font_scale)?;
                // tight 裁剪（同 PNG 分支）
                let (rgb, out_w, out_h) = if tight_crop {
                    self.crop_rgb_tight(&rgb, out_w, out_h)
                } else {
                    (rgb, out_w, out_h)
                };
                self.write_rgb_tiff(filename, &rgb, out_w, out_h, compression)
            }
            // PostScript（format='ps' 或 .ps/.eps 扩展名推断）：SVG 渲染管线
            // → hand-generated PS 栈式指令（矢量输出——学术出版/打印传统格式）。
            // .eps 扩展名 → EPS 变体（EPSF 头 + 无 showpage）。
            Some("ps") | Some("eps") => {
                let width_pt = out_w as f64 / used_dpi * 72.0;
                let height_pt = out_h as f64 / used_dpi * 72.0;
                let svg_content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                let eps = fmt.as_deref() == Some("eps")
                    || filename.to_ascii_lowercase().ends_with(".eps");
                let ps_bytes = crate::utils::ps_backend::svg_to_ps_bytes(
                    &svg_content,
                    width_pt,
                    height_pt,
                    eps,
                )
                .map_err(|e| {
                    PyRuntimeError::new_err(format!("Failed to generate PostScript: {}", e))
                })?;
                std::fs::write(filename, ps_bytes).map_err(|e| {
                    PyRuntimeError::new_err(format!("Failed to write PostScript: {}", e))
                })?;
                Ok(())
            }
            // SVG（format='svg' 或扩展名推断）
            Some("svg") => {
                // 使用完整像素尺寸作为SVG坐标空间，确保字体大小正确
                let mut content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                // 后处理：设置SVG物理尺寸为英寸单位，与matplotlib一致
                let width_in = out_w as f64 / used_dpi;
                let height_in = out_h as f64 / used_dpi;
                // plotters SVGBackend 输出 width="pixel_width" height="pixel_height"，替换为英寸单位
                content = content
                    .replacen(
                        &format!("width=\"{}\"", out_w),
                        &format!("width=\"{:.4}in\"", width_in),
                        1,
                    )
                    .replacen(
                        &format!("height=\"{}\"", out_h),
                        &format!("height=\"{:.4}in\"", height_in),
                        1,
                    );
                std::fs::write(filename, content)
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to write SVG: {}", e)))?;
                Ok(())
            }
            // PDF（format='pdf' 或扩展名推断）：SVG 渲染管线 → pdf-writer 转换
            // （rect/polyline/circle/text + Type0 TTF 嵌入——P1.4）
            Some("pdf") => {
                let width_in = out_w as f64 / used_dpi;
                let height_in = out_h as f64 / used_dpi;
                let svg_content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                let font_ttf = crate::utils::font_stack::default_font_bytes();
                let pdf_bytes = crate::utils::pdf_backend::svg_to_pdf_bytes(
                    &svg_content,
                    width_in,
                    height_in,
                    font_ttf,
                )
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to generate PDF: {}", e)))?;
                std::fs::write(filename, pdf_bytes)
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to write PDF: {}", e)))?;
                Ok(())
            }
            // 未知格式回退到 SVG（保持向后兼容）
            _ => {
                let mut content = self.render_svg_string(py, out_w, out_h, font_scale)?;
                let width_in = out_w as f64 / used_dpi;
                let height_in = out_h as f64 / used_dpi;
                content = content
                    .replacen(
                        &format!("width=\"{}\"", out_w),
                        &format!("width=\"{:.4}in\"", width_in),
                        1,
                    )
                    .replacen(
                        &format!("height=\"{}\"", out_h),
                        &format!("height=\"{:.4}in\"", height_in),
                        1,
                    );
                std::fs::write(filename, content)
                    .map_err(|e| PyRuntimeError::new_err(format!("Failed to write SVG: {}", e)))?;
                Ok(())
            }
        }
    }

    fn show(&self, py: Python) -> PyResult<()> {
        let cwd = std::env::current_dir().unwrap_or_else(|_| std::path::PathBuf::from("."));
        let path = cwd.join("rsplot_output.png");
        let filename = path.to_str().unwrap_or("rsplot_output.png").to_string();
        let font_scale = self.dpi / 72.0;
        let backend = BitMapBackend::new(&filename, (self.width, self.height));
        self.render_to_backend(py, backend, self.width, self.height, true, font_scale)?;

        if cfg!(target_os = "macos") {
            let _ = std::process::Command::new("open").arg(&filename).spawn();
        } else if cfg!(target_os = "linux") {
            let _ = std::process::Command::new("xdg-open")
                .arg(&filename)
                .spawn();
        }

        println!("Figure saved to: {}", filename);
        Ok(())
    }
}

impl Figure {
    /// 用 SVG 矢量后端把整张图渲染为 SVG 字符串（坐标空间为像素尺寸）。
    ///
    /// savefig(".svg") 用此入口，再把 width/height 改成英寸后落盘。
    ///
    /// 只注入 stroke-linejoin="round"（让折线拐角平滑，与位图 AA 的 round join 一致），
    /// **不注入** stroke-linecap="round"：dash 段用 matplotlib 默认的 butt 平头端点。
    /// 若强制 round 端点，每段短划 / 点会被两端半圆撑大且半圆朝向随切线变化，
    /// 视觉上呈现"方向杂乱、不沿整体方向"——正是要避免的。默认 butt 端点使 dash
    /// 段严格沿线方向、点保持短促，与位图路径 (draw_thick_polyline_aa, "butt") 一致。
    fn render_svg_string(
        &self,
        py: Python,
        out_w: u32,
        out_h: u32,
        font_scale: f64,
    ) -> PyResult<String> {
        use crate::figure::axes_render_elements::{
            clear_svg_alpha_injects, clear_svg_dash_injects, take_svg_alpha_injects,
            take_svg_dash_injects,
        };
        // 渲染前清空收集表，避免上一次渲染残留的注入信息。
        clear_svg_dash_injects();
        clear_svg_alpha_injects();
        let mut svg = String::new();
        {
            let backend = SVGBackend::with_string(&mut svg, (out_w, out_h));
            self.render_to_backend(py, backend, out_w, out_h, false, font_scale)?;
        }
        // 虚线在 SVG 分支被画成整条连续 polyline；此处按收集到的 (颜色, 首点, dasharray)
        // 精确定位每条并注入原生 stroke-dasharray + butt 端点，使各段 dash 相位连续、
        // 像素形状规律一致。必须在下面 linejoin 替换之前做（那次替换会在 `<polyline `
        // 之后再插入 linejoin，两属性并存、互不影响）。
        let injects = take_svg_dash_injects();
        Self::inject_dash(&mut svg, &injects);
        // 第十九批：SVG Line alpha 注入（P0-10 gap 修复——render_polyline
        // SVG 分支记录 alpha<1 条目）。
        let alpha_injects = take_svg_alpha_injects();
        Self::inject_alpha(&mut svg, &alpha_injects);
        let svg = svg.replace("<polyline ", "<polyline stroke-linejoin=\"round\" ");
        Ok(svg)
    }

    /// 给 SVG 中的虚线 polyline 注入原生 `stroke-dasharray`（及 butt 端点）。
    ///
    /// plotters 的 SVG 后端不支持 dasharray，虚线在渲染阶段被画成一条**完整连续**的
    /// polyline，同时把 (stroke 颜色 hex, 首点整数像素坐标, dasharray 字符串) 记录到线程
    /// 本地收集表。这里用「颜色 + 首点坐标」在生成的 SVG 里唯一定位对应 polyline，
    /// 在 `<polyline ` 之后插入 `stroke-dasharray="..." stroke-linecap="butt" `。
    ///
    /// plotters draw_path 输出的属性顺序固定为
    /// `<polyline fill="none" opacity="1" stroke="#RRGGBB" stroke-width="N" points="X0,Y0 ..."/>`，
    /// 故用 `stroke="{color}" stroke-width="` 作为锚点定位标签，再核对 `points="X0,Y0 `
    /// 前缀确认是目标虚线。已注入过 dasharray 的标签会被跳过，避免重复注入。
    fn inject_dash(svg: &mut String, injects: &[(String, i32, i32, String)]) {
        for (color, x0, y0, darr) in injects {
            let color_needle = format!("stroke=\"{}\" stroke-width=\"", color);
            let pts_prefix = format!("{},{} ", x0, y0);
            let mut from = 0usize;
            while let Some(rel) = svg[from..].find(&color_needle) {
                let cpos = from + rel;
                let tag_start = match svg[..cpos].rfind('<') {
                    Some(p) => p,
                    None => {
                        from = cpos + color_needle.len();
                        continue;
                    }
                };
                if svg[tag_start..].starts_with("<polyline")
                    && let Some(prel) = svg[cpos..].find("points=\"")
                {
                    let ppos = cpos + prel + "points=\"".len();
                    if svg[ppos..].starts_with(&pts_prefix) {
                        if !svg[tag_start..ppos].contains("stroke-dasharray") {
                            let attr =
                                format!("stroke-dasharray=\"{}\" stroke-linecap=\"butt\" ", darr);
                            svg.insert_str(tag_start + "<polyline ".len(), &attr);
                        }
                        break;
                    }
                }
                from = cpos + color_needle.len();
            }
        }
    }

    /// 第十九批：SVG Line alpha 注入——镜像 inject_dash——(stroke hex,
    /// 首点像素坐标) 锚点定位 polyline，alpha<1 插入 stroke-opacity
    /// （幂等：已注入跳过）——plotters SVG 无 stroke-opacity 通道
    /// （P0-10 gap——render_polyline SVG 分支记录）。
    fn inject_alpha(svg: &mut String, injects: &[(String, i32, i32, f64)]) {
        for (color, x0, y0, alpha) in injects {
            let color_needle = format!("stroke=\"{}\" stroke-width=\"", color);
            let pts_prefix = format!("{},{} ", x0, y0);
            let mut from = 0usize;
            while let Some(rel) = svg[from..].find(&color_needle) {
                let cpos = from + rel;
                let tag_start = match svg[..cpos].rfind('<') {
                    Some(p) => p,
                    None => {
                        from = cpos + color_needle.len();
                        continue;
                    }
                };
                if svg[tag_start..].starts_with("<polyline")
                    && let Some(prel) = svg[cpos..].find("points=\"")
                {
                    let ppos = cpos + prel + "points=\"".len();
                    if svg[ppos..].starts_with(&pts_prefix) {
                        if !svg[tag_start..ppos].contains("stroke-opacity") {
                            let attr = format!("stroke-opacity=\"{:.3}\" ", alpha);
                            svg.insert_str(tag_start + "<polyline ".len(), &attr);
                        }
                        break;
                    }
                }
                from = cpos + color_needle.len();
            }
        }
    }

    /// 以 SUPERSAMPLE 倍边长渲染整张图到 RGB 缓冲，再盒式滤波缩回目标尺寸 `out_w×out_h`。
    ///
    /// 等效 SUPERSAMPLE×SUPERSAMPLE 超采样抗锯齿：在 (out_w*ss, out_h*ss) 的大画布上光栅化，
    /// 每 ss×ss 个源像素取平均得到一个目标像素，使文字、marker、曲线边缘更平滑。
    /// `out_w/out_h` 为按 dpi 缩放后的输出像素尺寸（见 savefig），返回长度 out_w*out_h*3 的
    /// RGB 缓冲（行主序，每像素 R,G,B）。
    fn render_downsampled_rgb(
        &self,
        py: Python,
        out_w: u32,
        out_h: u32,
        font_scale: f64,
    ) -> PyResult<Vec<u8>> {
        let ss = SUPERSAMPLE;
        let sw = out_w * ss;
        let sh = out_h * ss;
        // 目标缓冲放在 Rc<RefCell<..>> 里，与自定义后端 RgbBufferBackend 及线程本地 canvas
        // 共享同一块内存：plotters 常规绘制经后端落盘，热路径（折线 AA / imshow）经线程
        // 本地 canvas 直接 blit，二者写同一缓冲。渲染结束取回缓冲再盒式滤波缩放。
        let shared: std::rc::Rc<std::cell::RefCell<Vec<u8>>> =
            std::rc::Rc::new(std::cell::RefCell::new(vec![
                0u8;
                (sw as usize)
                    * (sh as usize)
                    * 3
            ]));
        crate::utils::rgb_backend::set_canvas(shared.clone(), sw, sh);
        let render_res = {
            let backend =
                crate::utils::rgb_backend::RgbBufferBackend::new(shared.clone(), (sw, sh));
            let backend = crate::utils::glyph_cache::GlyphCacheBackend::new(backend);
            // 传 actual_w/h = 超采样尺寸（render_to_backend 据此算出相对 self.width 的总缩放
            // 比例并放大各布局常量），font_scale 也乘以 ss，让字体/线宽在放大画布上同比放大。
            self.render_to_backend(py, backend, sw, sh, true, font_scale * ss as f64)
        };
        // 先清线程本地 canvas 释放其 Rc 引用，再取回缓冲（此时 shared 引用计数应为 1）。
        crate::utils::rgb_backend::clear_canvas();
        render_res?;
        let hi = std::rc::Rc::try_unwrap(shared)
            .map_err(|_| PyRuntimeError::new_err("canvas buffer still borrowed after render"))?
            .into_inner();
        Ok(downsample_box(&hi, sw, sh, ss))
    }

    /// 图中是否含平滑渐变内容（colorbar 或 imshow 图像）——决定 PNG 是否用真彩输出。
    ///
    /// 折线/散点等即便因抗锯齿产生上万种混合色，量化到 256 色仍近乎无损；只有 colorbar
    /// 渐变色带与 imshow 栅格图才需要真彩以避免可见色带。
    fn has_gradient_content(&self, py: Python) -> bool {
        for ax_py in &self.axes_list {
            let ax = ax_py.borrow(py);
            if ax.colorbar.is_some() {
                return true;
            }
            if ax
                .elements
                .iter()
                .any(|e| matches!(e, crate::core::elements::PlotElement::Image { .. }))
            {
                return true;
            }
        }
        false
    }

    /// 将 RGB 像素缓冲量化为至多 256 色调色板后写入索引（8-bit indexed）PNG 文件, 内嵌 DPI 元数据。
    ///
    /// 超采样降采样后的图含上万种颜色（多为抗锯齿混合色），真彩 PNG 每像素 3 字节、
    /// 文件较大。用八叉树（octree）量化出至多 256 色调色板、每像素只存 1 字节索引，
    /// 文件体积约为真彩的 1/3~1/4，且绘图内容（少数纯色 + 边缘混合色）用 256 色足以
    /// 近乎无损重现。八叉树映射只需 O(树深) 遍历，比 NeuQuant 快一个量级。
    fn write_rgb_png_indexed(
        &self,
        filename: &str,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        dpi: f64,
    ) -> PyResult<()> {
        let bytes = self.encode_png_indexed_bytes(rgb, out_w, out_h, dpi)?;
        let mut file = File::create(filename)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to create file: {}", e)))?;
        file.write_all(&bytes)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to write PNG: {}", e)))?;
        Ok(())
    }

    /// 索引 PNG 编码到内存缓冲（2026-12-18——文件对象 savefig 共用；落盘层
    /// write_rgb_png_indexed 委托此函数）。
    fn encode_png_indexed_bytes(
        &self,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        dpi: f64,
    ) -> PyResult<Vec<u8>> {
        // palette: 长度 = 3*色数 的 RGB 连续调色板；indices: 每像素调色板下标。
        let (palette, indices) = quantize_octree(rgb, 256);

        let ppm = (dpi / 0.0254).round() as u32;
        let dims = png::PixelDimensions {
            xppu: ppm,
            yppu: ppm,
            unit: png::Unit::Meter,
        };
        let mut buf: Vec<u8> = Vec::new();
        {
            // Writer Drop 前释放对 buf 的借用（E0505——内层块收窄作用域）
            let mut encoder = png::Encoder::new(&mut buf, out_w, out_h);
            encoder.set_color(png::ColorType::Indexed);
            encoder.set_depth(png::BitDepth::Eight);
            encoder.set_palette(palette);
            encoder.set_pixel_dims(Some(dims));
            // PNG 无损：Fast(fdeflate) 编码极快，索引数据本就小，压缩比也很好。
            encoder.set_compression(png::Compression::Fast);
            let mut writer = encoder.write_header().map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to write PNG header: {}", e))
            })?;
            writer
                .write_image_data(&indices)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to write PNG data: {}", e)))?;
        }
        Ok(buf)
    }

    /// 将 RGB 像素缓冲写入真彩（24-bit RGB）PNG 文件, 内嵌 DPI 元数据。
    ///
    /// 用于含平滑渐变（colorbar / imshow）的图：颜色数远超 256, 索引量化会产生色带,
    /// 真彩输出可无损保留渐变。
    fn write_rgb_png_truecolor(
        &self,
        filename: &str,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        dpi: f64,
    ) -> PyResult<()> {
        let bytes = self.encode_png_truecolor_bytes(rgb, out_w, out_h, dpi)?;
        let mut file = File::create(filename)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to create file: {}", e)))?;
        file.write_all(&bytes)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to write PNG: {}", e)))?;
        Ok(())
    }

    /// 真彩 PNG 编码到内存缓冲（2026-12-18——文件对象 savefig 共用；落盘层
    /// write_rgb_png_truecolor 委托此函数）。
    fn encode_png_truecolor_bytes(
        &self,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        dpi: f64,
    ) -> PyResult<Vec<u8>> {
        let ppm = (dpi / 0.0254).round() as u32;
        let dims = png::PixelDimensions {
            xppu: ppm,
            yppu: ppm,
            unit: png::Unit::Meter,
        };
        let mut buf: Vec<u8> = Vec::new();
        {
            // Writer Drop 前释放对 buf 的借用（E0505——内层块收窄作用域）
            let mut encoder = png::Encoder::new(&mut buf, out_w, out_h);
            encoder.set_color(png::ColorType::Rgb);
            encoder.set_depth(png::BitDepth::Eight);
            encoder.set_pixel_dims(Some(dims));
            encoder.set_compression(png::Compression::Fast);
            let mut writer = encoder.write_header().map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to write PNG header: {}", e))
            })?;
            writer
                .write_image_data(rgb)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to write PNG data: {}", e)))?;
        }
        Ok(buf)
    }

    /// RGB 缓冲内容 bbox 裁剪（bbox_inches='tight' 位图路径，2026-12-19——mpl
    /// savefig tight 语义：裁剪到内容边界 + 小 pad；此前仅 tight_layout 不裁剪，
    /// 固定 cell 边距致图四周留白 12-16% 远大于 mpl ~2%）。
    ///
    /// 内容判定：像素与 facecolor 背景差 ≥ 8/255（抗锯齿边缘浅色像素亦计入）。
    /// 全背景（空白图）/ 裁剪退化（< 1px）→ 原样返回（零变化安全）。
    fn crop_rgb_tight(&self, rgb: &[u8], w: u32, h: u32) -> (Vec<u8>, u32, u32) {
        let bg = crate::core::colors::parse_bg_color(&self.facecolor);
        let (bg0, bg1, bg2) = (bg.0 as i32, bg.1 as i32, bg.2 as i32);
        let mut min_x = u32::MAX;
        let mut min_y = u32::MAX;
        let mut max_x = 0u32;
        let mut max_y = 0u32;
        for y in 0..h {
            let row = y as usize * w as usize * 3;
            for x in 0..w {
                let p = row + x as usize * 3;
                let d = ((rgb[p] as i32 - bg0).abs()
                    + (rgb[p + 1] as i32 - bg1).abs()
                    + (rgb[p + 2] as i32 - bg2).abs()) as u32;
                if d >= 8 {
                    if x < min_x {
                        min_x = x;
                    }
                    if x > max_x {
                        max_x = x;
                    }
                    if y < min_y {
                        min_y = y;
                    }
                    if y > max_y {
                        max_y = y;
                    }
                }
            }
        }
        if max_x == 0 && max_y == 0 {
            return (rgb.to_vec(), w, h); // 全背景——不裁剪
        }
        // 2026-12-19：tight 边距 = 内容尺寸 × 0.02（mpl tight-bbox 实测四边
        // 装饰外留白 12-16px @dpi120；内容 ~600px × 0.02 ≈ 12px 对齐 mpl）。
        // 此前 0.06→0.03 仍 18-23px 偏大。cap 20px 防大图异常边距。
        let content_w = (max_x - min_x + 1).max(1) as f64;
        let content_h = (max_y - min_y + 1).max(1) as f64;
        let pad_x = ((content_w * 0.02) as u32).min(20);
        let pad_y = ((content_h * 0.02) as u32).min(20);
        let cx0 = min_x.saturating_sub(pad_x);
        let cy0 = min_y.saturating_sub(pad_y);
        let cx1 = (max_x + pad_x + 1).min(w);
        let cy1 = (max_y + pad_y + 1).min(h);
        if cx1 <= cx0 || cy1 <= cy0 {
            return (rgb.to_vec(), w, h);
        }
        let cw = cx1 - cx0;
        let ch = cy1 - cy0;
        let mut out = Vec::with_capacity(cw as usize * ch as usize * 3);
        for y in cy0..cy1 {
            let row = y as usize * w as usize * 3;
            out.extend_from_slice(&rgb[row + cx0 as usize * 3..row + cx1 as usize * 3]);
        }
        (out, cw, ch)
    }

    /// 将 RGB 像素缓冲编码为 JPEG（质量 90）写入文件。
    fn write_rgb_jpg(
        &self,
        filename: &str,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        quality: u8,
    ) -> PyResult<()> {
        use jpeg_encoder::{ColorType, Encoder};
        let encoder = Encoder::new_file(filename, quality).map_err(|e| {
            PyRuntimeError::new_err(format!("Failed to create JPEG encoder: {}", e))
        })?;
        encoder
            .encode(rgb, out_w as u16, out_h as u16, ColorType::Rgb)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to encode JPEG: {}", e)))?;
        Ok(())
    }

    /// JPEG 编码到内存缓冲（2026-12-18——文件对象 savefig 共用；jpeg-encoder
    /// JfifWrite for Vec<u8>——std feature 下 std::io::Write 全实现）。
    fn encode_jpg_bytes(
        &self,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        quality: u8,
    ) -> PyResult<Vec<u8>> {
        use jpeg_encoder::{ColorType, Encoder};
        let mut buf: Vec<u8> = Vec::new();
        // jpeg-encoder 0.7.1：Encoder::new 直接返回 Encoder<W>（非 Result）
        Encoder::new(&mut buf, quality)
            .encode(rgb, out_w as u16, out_h as u16, ColorType::Rgb)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to encode JPEG: {}", e)))?;
        Ok(buf)
    }

    /// WebP 编码到文件（P1.4——image-webp 纯 Rust）。
    ///
    /// 默认**无损 VP8L**：实测图表内容（少色 + 大面积纯色背景）无损编码
    /// 16.3KB 比 PNG 12.1KB 仅大 35% 但**视觉精确无损**；有损 VP8 对图表
    /// 反而更大（image-webp 有损编码器压缩比不及 libwebp——q90 23.5KB >
    /// 无损 16.3KB 实证，crate 文档自述 "encoder implementation is
    /// relatively basic"）。`lossy=True`（savefig 参数）显式切有损
    /// VP8（quality 90）——照片类内容或需极限体积时用。
    fn write_rgb_webp(
        &self,
        filename: &str,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        lossy: bool,
        quality: Option<u32>,
    ) -> PyResult<()> {
        let bytes = self.encode_webp_bytes(rgb, out_w, out_h, lossy, quality)?;
        std::fs::write(filename, &bytes)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to write WebP: {}", e)))?;
        Ok(())
    }

    /// WebP 编码到内存缓冲（文件对象 savefig 共用）。
    ///
    /// `lossless` 语义反转于直觉命名：参数名 `lossy`（默认 false=无损）——
    /// 实测图表内容无损 VP8L 16.3KB 视觉精确无损，有损 VP8 对图表反更大
    /// （image-webp 有损编码器压缩比不及 libwebp，q90 23.5KB > 无损 16.3KB
    /// 实证）。`lossy=True` 显式切有损 VP8（quality 默认 90）——照片类内容
    /// 或需极限体积时用。
    fn encode_webp_bytes(
        &self,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        lossy: bool,
        quality: Option<u32>,
    ) -> PyResult<Vec<u8>> {
        use image_webp::{ColorType, EncoderParams, WebPEncoder};
        let mut params = EncoderParams::default(); // 默认无损 VP8L
        if lossy {
            params.use_lossy = true;
            params.lossy_quality = quality.unwrap_or(90).clamp(0, 100) as u8;
        }
        let mut buf: Vec<u8> = Vec::new();
        let mut encoder = WebPEncoder::new(&mut buf);
        encoder.set_params(params);
        encoder
            .encode(rgb, out_w, out_h, ColorType::Rgb8)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to encode WebP: {}", e)))?;
        Ok(buf)
    }

    /// TIFF 编码到文件（P1.4——tiff crate 纯 Rust；RGB8 + LZW 压缩——地理/
    /// 医学影像标准格式，LZW 为 TIFF 最通用压缩算法）。
    ///
    /// LZW 对图表内容（少色 + 大面积纯色背景）压缩高效且解码兼容性最广
    /// （所有 TIFF 阅读器支持）；`compression='deflate'` 切 Deflate（更高
    /// 压缩比但部分老阅读器不支持）。
    fn write_rgb_tiff(
        &self,
        filename: &str,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        compression: Option<&str>,
    ) -> PyResult<()> {
        let bytes = self.encode_tiff_bytes(rgb, out_w, out_h, compression)?;
        std::fs::write(filename, &bytes)
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to write TIFF: {}", e)))?;
        Ok(())
    }

    /// TIFF 编码到内存缓冲（文件对象 savefig 共用）。
    ///
    /// `compression`：'lzw'（默认——TIFF 最通用）/ 'deflate'（更高压缩比）/
    /// 'none'（无压缩——最大兼容但体积大）。
    fn encode_tiff_bytes(
        &self,
        rgb: &[u8],
        out_w: u32,
        out_h: u32,
        compression: Option<&str>,
    ) -> PyResult<Vec<u8>> {
        use std::io::Cursor;
        use tiff::encoder::colortype::RGB8;
        use tiff::encoder::{Compression, DeflateLevel, TiffEncoder};

        let comp = match compression.map(|c| c.to_ascii_lowercase()).as_deref() {
            Some("deflate") => Compression::Deflate(DeflateLevel::Balanced),
            Some("none") => Compression::Uncompressed,
            // 默认 LZW（TIFF 最通用压缩算法——所有阅读器支持）
            _ => Compression::Lzw,
        };

        let mut buf: Vec<u8> = Vec::new();
        {
            let cursor = Cursor::new(&mut buf);
            let mut encoder = TiffEncoder::new(cursor).map_err(|e| {
                PyRuntimeError::new_err(format!("Failed to create TIFF encoder: {}", e))
            })?;
            encoder = encoder.with_compression(comp);
            // RGB8：Inner = u8，直接写 RGB 缓冲（3 字节/像素）
            encoder
                .write_image::<RGB8>(out_w, out_h, rgb)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to encode TIFF: {}", e)))?;
        }
        Ok(buf)
    }

    /// 字体随 figsize 缩放的因子：以默认 figsize (`DEFAULT_FIGSIZE`) 为基准返回 1.0，
    /// 按当前图形面积与默认面积之比的平方根缩放（几何均值缩放），使小图字体变小、大图字体
    /// 变大，从而让文字相对图形尺寸的占比大致恒定。为避免极端值把字体缩到不可读或撑爆，
    /// 结果夹到 [0.35, 3.0]。仅用于字体（经 `scale_font`），不改变线宽/marker/dash。
    fn figsize_font_factor(&self) -> f64 {
        let (dw, dh) = DEFAULT_FIGSIZE;
        let default_area = dw * dh;
        if default_area <= 0.0 || self.dpi <= 0.0 {
            return 1.0;
        }
        let w_in = self.width as f64 / self.dpi;
        let h_in = self.height as f64 / self.dpi;
        let area = w_in * h_in;
        if area <= 0.0 {
            return 1.0;
        }
        // 字体占比恒定：字号像素 ∝ √图面积 → 字体相对图尺寸的占比不随 figsize 变化
        // （小图字占比不显大、大图字占比不显小——「显示适中」）。dpi 只改像素数不改观感
        // （font_scale=dpi/72 与图像素同比放大抵消）。clamp [0.3, 3.0] 覆盖常见尺寸，
        // 极端小图略保可读（0.3× 而非理想 0.18×）。
        (area / default_area).sqrt().clamp(0.3, 3.0)
    }

    fn render_to_backend<B: DrawingBackend>(
        &self,
        py: Python,
        backend: B,
        actual_w: u32,
        actual_h: u32,
        fill_bg: bool,
        font_scale: f64,
    ) -> PyResult<()>
    where
        B::ErrorType: 'static,
    {
        // 默认字体大小随 figsize 变化：小图字体变小、大图字体变大（见 figsize_font_factor）。
        // 仅经 scale_font 作用于字体与文字布局，不影响线宽/marker。
        crate::figure::axes::set_font_size_factor(self.figsize_font_factor());

        // 3D axes（projection='3d'）：独立渲染路径（plotters build_cartesian_3d）。
        // 循环渲染所有 3D 子图（各自按 cell margin 派生子区域），父区域统一 present。
        if !self.axes3d_list.is_empty() {
            let root = backend.into_drawing_area();
            if fill_bg {
                let bg = crate::core::colors::parse_bg_color(&self.facecolor);
                let _ = root.fill(&bg);
            }
            for ax3 in &self.axes3d_list {
                ax3.borrow(py)
                    .render(&root, font_scale, actual_w, actual_h)?;
            }
            root.present()
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to present: {}", e)))?;
            return Ok(());
        }

        let root = backend.into_drawing_area();

        // 超采样倍数：位图 savefig 会以 self.width*ss × self.height*ss 的画布渲染
        // （actual_w = self.width*ss），再盒式滤波缩回原尺寸。ss>1 时所有尺寸
        // （字体/线宽已由 font_scale 体现、marker、以及下面的固定像素常量）都要
        // 同步放大，否则超采样画布上的布局比例会失真。SVG/普通位图 ss=1。
        let ss = (actual_w as f64 / (self.width.max(1) as f64)).max(1.0);

        // marker 尺寸单位是 points，其像素大小取决于图形真实分辨率 (self.dpi)，
        // 与 savefig 传入的 font_scale (影响字体/线宽) 解耦：markersize 只调整
        // marker 大小，不随字体/线宽缩放变化。超采样时需乘以 ss 才能在放大画布上
        // 保持正确的相对大小。
        let marker_scale = (self.dpi / 72.0) * ss;

        // tick/label 区域里除字体外的固定像素 padding，超采样时按 ss 放大。
        // 2026-12-19：恢复 6ss（此前 3ss 是误判根因——内容区偏小真因是 tight
        // 裁剪边距过大而非装饰间距；压缩装饰间距只损内容区不 gain 输出尺寸）
        let pad6 = (6.0 * ss).round() as u32;
        let pad2 = (2.0 * ss).round() as u32;
        // 2026-12-19：title_gap 再减（2.8→1.4ss）——与 TIGHT_CROP_PAD 12→6、
        // TITLE_PAD_SCALE 0.7→0.5 全链路协同（title 与图间距对齐 mpl ~19px）。
        let title_gap = (1.4 * ss).round() as u32;

        // 仅位图后端填充背景，避免在SVG中产生额外的背景rect，
        // 保持与matplotlib的SVG输出一致（matplotlib SVG仅在axes区域内有白色背景）。
        // 背景色读取 Figure.facecolor（P0-8 修复 2026-12-05：此前硬编码 WHITE，
        // set_facecolor 与 savefig(facecolor=) 均为静默 no-op）；不可识别回退白色。
        if fill_bg {
            let bg = crate::core::colors::parse_bg_color(&self.facecolor);
            let _ = root.fill(&bg);
        }

        if self.axes_list.is_empty() {
            root.present()
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to present: {}", e)))?;
            return Ok(());
        }

        let _nrows = self.nrows;
        let _ncols = self.ncols;

        let total_w = actual_w as f64;
        let total_h = actual_h as f64;

        let sup_height_ratio = if !self.suptitle.is_empty() {
            // mpl suptitle 默认字号 12pt（与标题一致——此前 9.6 为特有缩小档，
            // 且与渲染/边距两处 12.0 不一致）
            let sup_size = 12.0 * crate::figure::axes::DEFAULT_FONT_SCALE * font_scale;
            let sup_top_pad = sup_size * 0.3;
            let sup_bottom_pad = self.suptitle_pad * font_scale;
            (sup_top_pad + sup_size + sup_bottom_pad) / total_h
        } else {
            0.0
        };

        // 规则网格：由 subplot/subplots 创建（格子数 == nrows×ncols 且多于 1 个）。
        // 仅此类网格在渲染阶段按坐标轴标签/刻度值宽度动态调整间距；add_subplot/gridspec
        // 等自定义布局（nrows×ncols 与格子数不符）保持原位置不变。
        let is_regular_grid =
            self.axes_list.len() == self.nrows * self.ncols && self.axes_list.len() > 1;

        // 图形级顶部预留：secondary_xaxis 'top' 与 twiny 的顶部 x 轴画在数据区上方，
        // 需要预留刻度线 + 刻度值 + 轴标签的竖向空间。为使同一 figure 内所有子图数据区
        // 等高（顶部对齐、大小一致），取所有子图所需预留的最大值，统一施加到每个子图的
        // margin_top。坐标轴标签槽始终预留（无标签时留白），使有无标签的子图预留一致——
        // 从而避免"有标签的子图数据区被额外压小"。无任何顶部附加轴时预留为 0，其余测试不受影响。
        let uniform_top_reserve: f64 = {
            let tick_len = (4.0 * ss).max(2.0);
            // 刻度线 + 刻度值离轴间隙 + 刻度值 + 标签间隙 + 标签 + 顶部余量（标签槽始终计入）。
            let reserve_for = |font_px: f64| -> f64 {
                tick_len + 3.0 * ss + font_px + 6.0 * ss + font_px + 4.0 * ss
            };
            let mut reserve = 0.0f64;
            for ax_py in &self.axes_list {
                let ax = ax_py.borrow(py);
                if let Some(spec) = &ax.secondary_x
                    && !spec.location.eq_ignore_ascii_case("bottom")
                {
                    let f = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
                    reserve = reserve.max(reserve_for(f));
                }
                for twin_py in &ax.twin_axes {
                    let tw = twin_py.borrow(py);
                    if tw.is_twin_y {
                        let f = crate::figure::axes::scale_font(tw.tick_labelsize, font_scale);
                        reserve = reserve.max(reserve_for(f));
                    }
                }
            }
            reserve
        };

        // 规则网格下，底部 x 标签区域取各子图最大值统一预留（无 xlabel 的子图留白），
        // 使所有子图数据区等高（下边对齐）。这与"所有坐标轴标签默认打开、无值时留空白"
        // 一致：有标签的子图不再因标签占位而被额外压小。非网格布局（单图/自定义位置）
        // 保持各自 x_label_area 不变，不受影响。
        let uniform_x_label_area: u32 = self
            .axes_list
            .iter()
            .map(|a| subplot_x_label_area(&a.borrow(py), font_scale, pad2, pad6))
            .max()
            .unwrap_or(0);

        // 智能均匀边距（layout='constrained'/tight_layout()）：保持 figsize 不变，按各边
        // 装饰（刻度值 / 坐标轴标签 / 标题 / 顶部附加轴 / 右侧 twin / colorbar）的像素范围
        // 反解四周边距，使图四周留白均匀、适中——不太大也不太小。用户经 subplots_adjust
        // 显式设过任一边距时不覆盖（与 matplotlib「显式 subplotpars 关闭 constrained_layout」
        // 一致）。未开启时沿用原固定分数边距，非 constrained 图不受影响。
        let (eff_left, eff_right, eff_bottom, eff_top) =
            if self.constrained_layout && !self.margins_user_set {
                self.compute_auto_margins(
                    py,
                    font_scale,
                    ss,
                    pad2,
                    pad6,
                    title_gap,
                    total_w,
                    total_h,
                    uniform_top_reserve,
                    uniform_x_label_area,
                    is_regular_grid,
                )
            } else {
                (
                    self.subplot_left,
                    self.subplot_right,
                    self.subplot_bottom,
                    (self.subplot_top - sup_height_ratio).max(0.0),
                )
            };

        // 自适应列间距：预扫描各子图，测量右列（col>0）子图 y 刻度值 + y 轴标签向左占用的
        // 像素宽度，以及有右邻居的子图最右端 x 刻度值向右溢出的半宽；据此反解所需的 wspace，
        // 使右列 y 刻度值与左列绘图区/x 刻度值之间留有足够间隙。刻度值越长，列间距越大。
        let auto_wspace = if is_regular_grid && self.ncols > 1 {
            let tick_px = (3.5 * font_scale).round().max(1.0) as u32;
            // 2026-12-19：恢复 2*tick_px（与渲染侧/其他预算 label_dist 同步）
            let label_dist = tick_px * 2;
            let mut max_left_ext = 0u32; // 右列子图向左延伸像素（y 刻度值 + y 标签）
            let mut max_x_half = 0u32; // 有右邻居的子图最右 x 刻度值半宽像素
            for (i, ax_py) in self.axes_list.iter().enumerate() {
                let ((x_min, x_max), (y_min, y_max));
                {
                    let ax = ax_py.borrow(py);
                    ((x_min, x_max), (y_min, y_max)) = ax.compute_bounds();
                    let is_polar = ax.projection.eq_ignore_ascii_case("polar");
                    if is_polar && ax.polar_bounds.is_none() {
                        drop(ax);
                        let mut ax_mut = ax_py.borrow_mut(py);
                        ax_mut.polar_bounds = Some(((x_min, x_max), (y_min, y_max)));
                    }
                }
                let ax = ax_py.borrow(py);
                let col = i % self.ncols;
                let tick_font_size = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
                let tick_label_h = tick_font_size.ceil() as u32;
                let y_shown =
                    ax.label_left && !matches!(ax.yticks_val, Some(ref v) if v.is_empty());
                if col > 0 && y_shown {
                    let labels = y_tick_label_strings(py, &ax, y_min, y_max);
                    let y_tick_area = measure_max_text_width(&labels, tick_font_size) + label_dist;
                    let ext = if ax.ylabel.is_empty() {
                        y_tick_area + pad2
                    } else {
                        let base = pad6 + tick_label_h;
                        let extra = if crate::utils::mathtext::has_script(&ax.ylabel) {
                            (base as f64 * 1.4).round() as u32
                        } else {
                            base
                        };
                        y_tick_area + extra
                    };
                    max_left_ext = max_left_ext.max(ext);
                }
                let x_shown = (ax.tick_bottom || ax.tick_top)
                    && (ax.spine_bottom || ax.spine_top)
                    && !matches!(ax.xticks_val, Some(ref v) if v.is_empty());
                if col + 1 < self.ncols && x_shown {
                    let xticks_v = crate::figure::axes_mesh::nice_ticks(x_min, x_max);
                    let x_step = crate::figure::axes_mesh::tick_step(&xticks_v);
                    let xlabels: Vec<String> = xticks_v
                        .iter()
                        // P0-14：统一尺度标签格式化（linear 步长自适应/log 幂/symlog）
                        .map(|&v| crate::figure::scale::format_tick_value(&ax.xscale, v, x_step))
                        .collect();
                    max_x_half =
                        max_x_half.max(measure_max_text_width(&xlabels, tick_font_size) / 2);
                }
            }
            if max_left_ext == 0 {
                0.0
            } else {
                // 反解 wspace：像素列间距 = U*wspace/(ncols + (ncols-1)*wspace) ≥ needed。
                let needed = (max_left_ext + max_x_half + pad6) as f64;
                let u_px = (eff_right - eff_left) * total_w;
                let ncf = self.ncols as f64;
                let denom = u_px - needed * (ncf - 1.0);
                if denom > 1.0 {
                    (needed * ncf / denom).clamp(0.0, 1.5)
                } else {
                    1.5
                }
            }
        } else {
            0.0
        };

        // 规则网格（由 subplot/subplots 创建，格子数 == nrows×ncols 且多于 1 个）在渲染阶段
        // 依据坐标轴标签动态调整间距：只要有子图设置了 Y 轴标签，水平间距翻倍；只要有子图
        // 设置了 X 轴标签，垂直间距翻倍——为标签腾出空间，避免与相邻子图重叠。
        // 水平间距再与 auto_wspace（按刻度值宽度反解）取较大者。
        // 通过 add_subplot/gridspec 等自定义布局（nrows×ncols 与格子数不符）保持原位置不变。
        // 用户经 subplots_adjust(wspace=/hspace=) 或 gridspec_kw 显式指定的间距是权威值：
        // 与 matplotlib 一致，直接采用（覆盖默认/标签启发式/auto_wspace），即便可能导致
        // 标签相互靠近——由用户自行负责。仅当未显式指定时才走内置默认 + 启发式。
        let (grid_wspace, grid_hspace) = if is_regular_grid {
            let w = if let Some(v) = self.subplot_wspace {
                v
            } else {
                let any_ylabel = self
                    .axes_list
                    .iter()
                    .any(|a| !a.borrow(py).ylabel.is_empty());
                let w = if any_ylabel {
                    BASE_WSPACE * 2.0
                } else {
                    BASE_WSPACE
                };
                w.max(auto_wspace)
            };
            let h = if let Some(v) = self.subplot_hspace {
                v
            } else {
                let any_xlabel = self
                    .axes_list
                    .iter()
                    .any(|a| !a.borrow(py).xlabel.is_empty());
                if any_xlabel {
                    BASE_HSPACE * 2.0
                } else {
                    BASE_HSPACE
                }
            };
            (w, h)
        } else {
            (
                self.subplot_wspace.unwrap_or(BASE_WSPACE),
                self.subplot_hspace.unwrap_or(BASE_HSPACE),
            )
        };

        // 规则网格按 width_ratios/height_ratios 沿各列/行分配轨道尺寸（ratios 为 None 时
        // 退化为等分，结果与 grid_position 完全一致）。渲染循环对 is_regular_grid 用这里
        // 预算的边缘，取代此前一律均分的 grid_position，从而让比例真正生效。
        let col_edges = track_edges(self.ncols, self.width_ratios.as_deref(), grid_wspace);
        let row_edges = track_edges(self.nrows, self.height_ratios.as_deref(), grid_hspace);

        for (i, ax_py) in self.axes_list.iter().enumerate() {
            let ((x_min, x_max), (y_min, y_max));
            let is_polar;
            {
                let ax = ax_py.borrow(py);
                ((x_min, x_max), (y_min, y_max)) = ax.compute_bounds();
                is_polar = ax.projection.eq_ignore_ascii_case("polar");
            }
            if is_polar {
                let mut ax_mut = ax_py.borrow_mut(py);
                if ax_mut.polar_bounds.is_none() && ax_mut.ylim.is_none() {
                    ax_mut.polar_bounds = Some(((x_min, x_max), (y_min, y_max)));
                }
                if ax_mut.aspect.is_none() {
                    ax_mut.aspect = Some(1.0);
                }
            }

            let ax = ax_py.borrow(py);
            // 第十三批：position_override 优先（set_position 显式——mpl
            // 'active' 语义——(l,b,w,h) → (left,right,bottom,top) 换算）；
            // None = 现有分支不变（创建注入 position 不参与渲染——零风险）。
            let (left, right, bottom, top) = if let Some((pl, pb, pw, ph)) = ax.position_override {
                (pl, pl + pw, pb, pb + ph)
            } else if is_regular_grid {
                let (col_start, col_size) = col_edges[i % self.ncols];
                let (row_start, row_size) = row_edges[i / self.ncols];
                let top = 1.0 - row_start;
                (col_start, col_start + col_size, top - row_size, top)
            } else if i < self.axes_positions.len() {
                self.axes_positions[i]
            } else {
                (0.0, 1.0, 0.0, 1.0)
            };

            let margin_l = eff_left;
            let margin_r = 1.0 - eff_right;
            let margin_b = eff_bottom;
            let margin_t = 1.0 - eff_top;
            let usable_w = 1.0 - margin_l - margin_r;
            let usable_h = 1.0 - margin_b - margin_t;
            let plot_left = left * usable_w + margin_l;
            let plot_right = right * usable_w + margin_l;
            let plot_bottom_frac = bottom * usable_h + margin_b;
            let plot_top_frac = top * usable_h + margin_b;

            let mut x0 = plot_left * total_w;
            let mut y0 = (1.0 - plot_top_frac) * total_h;
            let mut sub_w = (plot_right - plot_left) * total_w;
            let mut sub_h = (plot_top_frac - plot_bottom_frac) * total_h;

            let mut scale_w = 0.95;
            let mut scale_h = 1.0;

            let ax_width = right - left;
            let ax_height = top - bottom;

            let is_special_layout = self.axes_list.len() == 3 && self.axes_positions.len() == 3;
            let mut is_wide_subplot = false;

            if is_special_layout {
                let mut wide_count = 0;
                let mut narrow_count = 0;
                for &(l, r, _, _) in &self.axes_positions {
                    let w = r - l;
                    if w > 0.9 {
                        wide_count += 1;
                    } else if w > 0.3 {
                        narrow_count += 1;
                    }
                }

                if wide_count == 1 && narrow_count == 2 {
                    if ax_width < 0.99 {
                        scale_w = 0.9;
                    }
                    if ax_height < 0.99 {
                        scale_h = 0.9;
                    }
                    is_wide_subplot = ax_width > 0.9;
                }
            }

            let sub_w_original = sub_w;
            let sub_h_original = sub_h;
            sub_w *= scale_w;
            sub_h *= scale_h;
            x0 += (sub_w_original - sub_w) / 2.0;
            if is_special_layout && scale_h < 1.0 {
                if is_wide_subplot {
                    // 底部宽子图：保持底边固定，仅从顶部减少高度
                    y0 += sub_h_original - sub_h;
                }
                // 顶部子图：保持顶边固定，底部上移
            } else {
                y0 += (sub_h_original - sub_h) / 2.0;
            }

            if sub_w <= 0.0 || sub_h <= 0.0 {
                drop(ax);
                continue;
            }

            // —— 颜色条预算：从子图数据区「窃取」一条空间给色带 + 刻度 + 标签，使色带
            // 紧贴数据区（无论子图在网格哪一列/行，都不再飘到图中间）。预算在 aspect
            // 约束「之前」用单元格尺寸计算，避免与 imshow 的 aspect 缩放循环耦合；随后
            // 从 sub_w/sub_h 扣除，left/top 方向还需相应平移 x0/y0 让出外侧空间。
            let cb_layout: Option<(bool, String, f64, f64, f64)> = if let Some(spec) = &ax.colorbar
            {
                let horiz = spec.is_horizontal();
                // 厚度 = 短轴 × fraction × 0.7，夹在 [12, 80]*ss。
                // 2026-12-19（mpl 实测对齐 + 用户「再减30%」）：
                // - mpl make_axes：pb.splitx(fraction, fraction+pad)——**fraction
                //   是色带占父区短轴的份额**（用户调用 fraction=0.046 → 色带宽
                //   0.046×父区宽；此前 rs 用 aspect=20 算 thickness 且 fraction
                //   仅存储不消费——实测色带宽/axes高 0.068 vs mpl 0.0503，宽 35%）。
                //   现 thickness = 短轴 × fraction（ mpl 语义接线）。
                // - ×0.7：用户显式「colorbar 宽度再减 30%」（在 fraction 语义基础上
                //   再收窄——mpl 默认 fraction=0.15 时 0.15×0.7=0.105）。
                // - aspect 保留为字段（mpl 同款参数名——box_aspect 长宽比语义，
                //   rs 渲染路径未消费——记录）。
                // 2026-12-19 根因修复③（budget 压缩——数据区仍小 18%）：移除
                // ×0.7——实测 rs 色带宽/axes高 0.0494 vs mpl 0.0487 已对齐（×0.7
                // 是历史「再减30%」误判：该需求已由 fraction 语义接线满足，×0.7
                // 反而使 budget 虚高压缩数据区）。
                let short_ref = if horiz { sub_w } else { sub_h };
                let thickness =
                    (spec.shrink * short_ref * spec.fraction).clamp(12.0 * ss, 80.0 * ss);
                // pad 以窃取方向的父区尺寸为基准。
                // 2026-12-19 根因修复②（budget 压缩——数据区仍小 18%）：mpl
                // make_axes `pb.splitx(fraction, fraction + pad)`——**fraction 是
                // 色带宽份额、pad 是色带与 axes 的间隙**（两回事）。此前 pad_px
                // 误用 fraction（0.046×sub_w≈51 超采样——最大单项）；现改用
                // spec.pad（默认 0.05，与 mpl 同款间隙语义）。
                let steal_dim = if horiz { sub_h } else { sub_w };
                let pad_px = (spec.pad * steal_dim).max(2.0 * ss);
                let tick_len = crate::figure::axes_colorbar::colorbar_tick_len(ss);
                // 2026-12-19：3ss→1ss（mpl tight 下 colorbar→frame gap=0；
                // 全尺寸实测 rs gap=22px 压缩数据区宽度）
                let tick_gap = tick_len + 1.0 * ss;
                // 2026-12-19：与绘制路径（axes_colorbar.rs tick_font_size =
                // scale_font(9.0 * DEFAULT_FONT_SCALE)）同字号——刻度值字号减
                // 10%（用户「colorbar 刻度值文字大小减 10%」）；预算与渲染同步
                // 防标签与刻度值重叠。标签默认字号仍按 font_size(10.0) 档。
                let cb_font = crate::figure::axes::scale_font(
                    9.0 * crate::figure::axes::DEFAULT_FONT_SCALE,
                    font_scale,
                );
                // 刻度值占位：竖直→最宽刻度值实测宽；水平→一个字高。
                let tick_label_extent = if horiz {
                    cb_font.ceil()
                } else {
                    let ticks = spec.ticks.clone().unwrap_or_else(|| {
                        crate::figure::axes_mesh::nice_ticks(spec.vmin, spec.vmax)
                    });
                    let (lo, hi) = (spec.vmin.min(spec.vmax), spec.vmin.max(spec.vmax));
                    // 步长自适应小数位（与 colorbar_ticks_labels 绘制路径一致）
                    let cb_step = crate::figure::axes_mesh::tick_step(&ticks);
                    // 第十二批：tick_labels 预计算优先（format callable——
                    // enable 期计算——布局宽度实测与绘制标签一致）。
                    let labels: Vec<String> = if let Some(pre) = &spec.tick_labels {
                        pre.clone()
                    } else {
                        ticks
                            .iter()
                            .filter(|&&v| v >= lo - 1e-9 && v <= hi + 1e-9)
                            .map(|&v| {
                                crate::figure::axes_colorbar::fmt_colorbar_tick(
                                    v,
                                    spec.format.as_deref(),
                                    cb_step,
                                )
                            })
                            .collect()
                    };
                    measure_max_text_width(&labels, cb_font) as f64
                };
                // 标签占位：竖直色带标签旋转 90°（顺时针竖排）后**横向占位 =
                // 块高**（rotated_label_extent 实测——上标/分式结构正确计入）。
                // 绘制路径（axes_colorbar.rs 竖直分支）FontTransform::Rotate90
                // + HPos::Left：文字块左缘在锚点、向右延伸一个块高；锚点 =
                // 刻度值外缘 + 3ss + labelpad → 预算右缘 = 锚点 + 块高。
                // （2026-12-19 item 3：间距 6ss→3ss 减半；item 1：默认字号
                // ×0.85——测量与绘制同字号。）
                // 水平色带标签默认不旋转，横向占位 = 一个字高近似。
                let label_fs_measure = spec
                    .label_fontsize
                    .map(|s| {
                        crate::figure::axes::scale_font(
                            s * crate::figure::axes::DEFAULT_FONT_SCALE,
                            font_scale,
                        )
                    })
                    .unwrap_or((cb_font * crate::figure::axes::AXIS_LABEL_FONT_SCALE).round());
                // 2026-12-19 根因修复④（budget 压缩）：竖直分支移除 tick_label_extent
                // 双计——budget 总和已含独立 tick_label_extent 项，label_col 再计
                // 一次致重复 ~30px（超采样）。竖直 label_col = 标签块高 + labelpad
                // + 间隙（刻度值宽由 budget 的 tick_label_extent 项承担）。
                let label_col = if spec.label.is_empty() {
                    0.0
                } else if horiz {
                    label_fs_measure.ceil() + 1.0 * ss
                } else {
                    1.0 * ss
                        + spec.label_pad.unwrap_or(0.0) * font_scale
                        + crate::utils::mathtext::rotated_label_extent(
                            &spec.label,
                            label_fs_measure,
                            Some(font_stack::select_family(&spec.label).as_str()),
                        )
                };
                let budget = pad_px + thickness + tick_gap + tick_label_extent + label_col;
                Some((horiz, spec.location.clone(), thickness, pad_px, budget))
            } else {
                None
            };
            // 2026-12-19 根因修复（数据区比 mpl 小 15-23% 的最终真因——布局模拟
            // 实证）：mpl colorbar 在 axes **外部**（make_axes 把父 axes 经
            // BboxTransform 压缩到剩余空间，colorbar axes 独立占右侧 fraction+pad
            // 条带；square 数据 + aspect='equal' 时 mpl 数据区高度 = axes 高度
            // ≈ 0.71×fig）。rs 此前从 sub_h（高）窃取 budget——square 数据区 s=
            // min(sub_w/dx, sub_h/dy) 被压缩的 sub_h 主导，高度同缩 → 数据区
            // 396px vs mpl 466px。现竖直色带**外部放置**：sub_h 保持（数据区高度
            // 不被压缩），色带绘制在数据区右缘外侧（draw_colorbar 的 data_right
            // + budget 锚点——与 mpl axes 外置几何一致）。水平色带同理外部放置
            // （sub_w 保持，色带在数据区上方/下方外侧）。
            // 外部放置接线①：colorbar 条带在 cell 右缘/顶缘**外侧预留**——
            // sub_w/sub_h 不压缩（数据区全尺寸，aspect square 不再被压缩的
            // sub_h 主导缩小）；cell 右缘内缩 budget 划定数据区可用范围。
            // 水平色带 cell 底缘同理内缩（数据区高度让出顶部/底部条带）。
            if let Some((horiz, location, _, _, budget)) = &cb_layout {
                if *horiz {
                    if location == "top" {
                        sub_h = (sub_h - budget).max(1.0);
                    } else {
                        // bottom：cell 底缘内缩——数据区上移（y0 下移 budget）
                        y0 += budget;
                        sub_h = (sub_h - budget).max(1.0);
                    }
                } else {
                    // 竖直：cell 宽度内缩 budget 让出 colorbar 条带（色带+刻度值
                    // +旋转标签画在数据区右缘/左缘外侧）。2026-12-19 右侧裁剪
                    // 根因修复：此前 location=right 时 cell 宽不缩——数据区占满
                    // cell 宽，colorbar 条带画在数据区右缘外**超出画布**被裁
                    // （实测右 margin=0，色带刻度值/标签截断）。现 sub_w 内缩
                    // budget，数据区在剩余空间内 aspect 居中（左右都留出条带）。
                    if location == "left" {
                        x0 += budget;
                        sub_w = (sub_w - budget).max(1.0);
                    } else {
                        // right：cell 右缘内缩——数据区可用宽度减 budget（居中由
                        // aspect 块 (sub_w-new_w)/2 平移处理）
                        sub_w = (sub_w - budget).max(1.0);
                    }
                }
            }

            // 纵横比约束（imshow 默认 aspect='equal'）：使 X/Y 轴单位长度按给定比例一致。
            // aspect = 一个 y 单位显示长度 / 一个 x 单位显示长度；取能放进子图框的最大统一
            // 缩放，随后把缩小后的数据区在原框内居中（与 matplotlib anchor='C' 一致）。
            if let Some(aspect_ratio) = ax.aspect {
                let dx = x_max - x_min;
                let dy = y_max - y_min;
                if dx > 0.0 && dy > 0.0 && aspect_ratio > 0.0 {
                    let s = (sub_w / dx).min(sub_h / (dy * aspect_ratio));
                    if s.is_finite() && s > 0.0 {
                        let new_w = s * dx;
                        let new_h = s * dy * aspect_ratio;
                        x0 += (sub_w - new_w) / 2.0;
                        y0 += (sub_h - new_h) / 2.0;
                        sub_w = new_w;
                        sub_h = new_h;
                    }
                }
            }

            // —— 刻度值 / 坐标轴标签区域尺寸（随刻度值位数、字号自动调整）——
            // tick 标签渲染字体：与 axes.rs 的 label_size 完全一致，用于精确测量刻度值像素宽度。
            let tick_font_size = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
            // 字体高度：x 刻度值竖向占位、坐标轴标签旋转后横向占位的近似值。
            let tick_label_size = tick_font_size.ceil() as u32;
            // plotters 刻度线长度 tick_px；刻度值离轴距离 label_dist = 2*tick_px
            // （mpl label_dist=2*tick_size 同款）。2026-12-19：预算与渲染侧
            // （axes.rs base_offset = 2*tick_px）统一——此前预算 1*tick_px 与
            // 渲染 2*tick_px 失配，刻度值溢出预留区被 tight 裁剪压缩数据区。
            let tick_px = (3.5 * font_scale).round().max(1.0) as u32;
            let label_dist = tick_px * 2;

            // 是否真正显示刻度值：由 labelleft/labelbottom 控制（与刻度线 tick_*、spine 可见性
            // 独立，对齐 matplotlib——隐藏 spine/刻度线仍可显示刻度标签）；未被 plt.{x,y}ticks([])
            // 显式清空时才显示。左侧 y 标签占左边距，故按 label_left；底部 x 标签同理按 label_bottom。
            let y_ticklabels_shown =
                ax.label_left && !matches!(ax.yticks_val, Some(ref v) if v.is_empty());
            let x_ticklabels_shown =
                ax.label_bottom && !matches!(ax.xticks_val, Some(ref v) if v.is_empty());

            // y 刻度值从轴线向外占用的空间：最长刻度值的实际渲染宽度（位数越多 / 字号越大越宽）
            // + 离轴距离；无刻度值时为 0，使坐标轴标签紧贴坐标轴。
            let y_tick_area = if y_ticklabels_shown {
                let labels = y_tick_label_strings(py, &ax, y_min, y_max);
                measure_max_text_width(&labels, tick_font_size) + label_dist
            } else {
                0
            };
            // x 刻度值为水平文本，竖向占用 = 字体高度 + 离轴距离；无刻度值时为 0。
            let x_tick_area = if x_ticklabels_shown {
                tick_label_size + label_dist
            } else {
                0
            };

            // 坐标轴标签（ylabel/xlabel）在刻度值之外：额外留 pad6 间隙 + 标签自身占位（字体高度）。
            // plotters 把 y_desc 贴 y_label_area 左边缘、刻度值贴右边缘（近轴），故加宽 y_tick_area
            // 会自动把 ylabel 左移、远离刻度值；刻度值为空时 y_tick_area=0，ylabel 紧贴坐标轴。
            // 无标签也无刻度值时最小保留 pad2，确保 plotters 正确绘制边界 spine。
            // 带上/下标的数学标签排版块比单行更高，离轴距离额外加 30%，避免上标/下标挤向刻度值。
            let label_extra = |label: &str| -> u32 {
                let base = pad6 + tick_label_size;
                if crate::utils::mathtext::has_script(label) {
                    (base as f64 * 1.4).round() as u32
                } else {
                    base
                }
            };
            let y_label_area = if ax.ylabel.is_empty() {
                if y_ticklabels_shown {
                    y_tick_area + pad2
                } else {
                    pad2
                }
            } else {
                y_tick_area + label_extra(&ax.ylabel)
            };
            let _x_label_area = if ax.xlabel.is_empty() {
                if x_ticklabels_shown {
                    x_tick_area + pad2
                } else {
                    pad2
                }
            } else {
                x_tick_area + label_extra(&ax.xlabel)
            };

            // 顶部边距：ax.title 是通过 chart.draw_series(Text) 渲染的，
            // 文字在数据区顶部 y_max 处向上延伸 (VPos::Bottom)，所以不需要 plotters margin_top
            // 保留少量 margin_top 作为 title 与数据区之间的视觉间距
            let margin_top_internal = if ax.title.is_empty() { 0u32 } else { title_gap };

            // 关键修复：chart 区域向左侧/上扩展，使 plotters 的 y_label_area 和 margin_top
            // 容纳在子图外部，最终 data area 正好等于 subplot 区域（与 matplotlib 一致）
            // plotters 内部布局：
            //   drawing_area = chart_area - margin(top, bottom, left, right)
            //   然后按 label_areas 切分出 plotting area (data area)
            // 因此：
            //   data_area.top    = chart_y0 + margin_top
            //   data_area.bottom = chart_y0 + chart_h - x_label_area
            //   data_area.left   = chart_x0 + y_label_area
            //   data_area.right  = chart_x0 + chart_w
            // 要使 data_area = subplot：
            //   chart_x0 = subplot_x - y_label_area
            //   chart_w  = subplot_w + y_label_area
            //   chart_y0 = subplot_y - margin_top
            //   chart_h  = subplot_h + x_label_area
            let y_label_actual = y_label_area;
            let x_label_actual = uniform_x_label_area;
            let margin_top_actual = margin_top_internal;

            // 限制扩展不超过 figure 边界（最左侧/最上侧子图可扩展到边）
            let chart_x0 = (x0 - y_label_actual as f64).max(0.0);
            let chart_y0 = (y0 - margin_top_actual as f64).max(0.0);
            let chart_w = sub_w + y_label_actual as f64;
            let chart_h = sub_h + x_label_actual as f64;

            // 防止超出 figure 右/下边界
            // clamp 上限保底 >= 下限（total_w - chart_x0 可能 < 1.0——
            // .min(b).max(1.0) 顺序在 b<1 时结果被 max 抬回 1 安全；但
            // 为与 render_elements 同款防御，显式保底）
            let chart_w = chart_w.min((total_w - chart_x0).max(1.0)).max(1.0);
            let chart_h = chart_h.min((total_h - chart_y0).max(1.0)).max(1.0);

            let chart_area = root.clone().shrink(
                (chart_x0 as i32, chart_y0 as i32),
                (chart_w as u32, chart_h as u32),
            );

            // 子图内部边距：y_label_area / x_label_area 已在 chart_area 尺寸中体现
            // margin_top 取最小值(4)用于 title 与数据区视觉间距
            let margin_left = 0u32;
            let margin_right = 0u32;
            let margin_bottom = 0u32;
            // 顶部附加 x 轴（secondary_xaxis 'top' 或 twiny 的顶部 x 轴）在数据区上方绘制
            // 刻度/刻度值/轴标签。统一施加图形级预留 uniform_top_reserve（见循环外计算）到
            // 每个子图 margin_top，使同一 figure 内所有子图数据区等高（顶部对齐）。通过增大
            // margin_top（不改 chart_y0）把数据区整体下压让出空间，空间来自本子图内部，
            // 不与相邻子图重叠。
            let margin_top = margin_top_actual + uniform_top_reserve.round() as u32;

            let mut chart = ChartBuilder::on(&chart_area)
                .margin_top(margin_top)
                .margin_right(margin_right)
                .margin_bottom(margin_bottom)
                .margin_left(margin_left)
                .x_label_area_size(x_label_actual)
                .y_label_area_size(y_label_actual)
                .build_cartesian_2d(x_min..x_max, y_min..y_max)
                .map_err(|e| PyRuntimeError::new_err(format!("Failed to build chart: {}", e)))?;

            let _is_polar = ax.projection.eq_ignore_ascii_case("polar");

            // 将标题信息存到 axes 之外用：传入 subplot 在 figure 中的位置，用于在 figure root 上绘制
            let fig_subplot_info = (x0, y0, sub_w, sub_h);
            ax.render(
                py,
                &mut chart,
                (x_min, x_max),
                (y_min, y_max),
                font_scale,
                marker_scale,
                true,
                fill_bg,
                ss,
                Some(&fig_subplot_info),
            )?;

            // 非居中的 xlabel/ylabel，或居中但含数学 IR 的标签：plotters 的 x_desc/y_desc
            // 只能居中且无法承载二维排版，Axes::render 已在这些情形禁用内置 desc，
            // 这里用绝对像素在 root 上手动绘制（含二维排版）。
            // 数据区四边的绝对像素坐标（与 plotters 布局一致）：
            //   data_left = chart_x0 + y_label_area, data_right = chart_x0 + chart_w
            //   data_top  = chart_y0 + margin_top,   data_bottom = chart_y0 + chart_h - x_label_area
            let x_manual = !ax.xlabel.is_empty()
                && (ax.xlabel_loc != "center" || crate::utils::mathtext::contains_ir(&ax.xlabel));
            let y_manual = !ax.ylabel.is_empty()
                && (ax.ylabel_loc != "center" || crate::utils::mathtext::contains_ir(&ax.ylabel));
            if x_manual {
                // 默认回退乘 AXIS_LABEL_FONT_SCALE（2026-12-19——轴标签缩小 15%，
                // 与 axes.rs axis_desc_size 默认路径同款）；显式 fontsize 原值。
                let tick_px = (crate::figure::axes::scale_font(ax.tick_labelsize, font_scale)
                    * crate::figure::axes::AXIS_LABEL_FONT_SCALE)
                    .round();
                let data_left = chart_x0 + y_label_actual as f64;
                let data_right = chart_x0 + chart_w;
                let xsize = if ax.xlabel_fontsize > 0.0 {
                    crate::figure::axes::scale_font(ax.xlabel_fontsize, font_scale) * 0.9
                } else {
                    0.0
                };
                crate::figure::axes_title::draw_xlabel_manual(
                    &root,
                    &ax.xlabel,
                    &ax.xlabel_loc,
                    xsize,
                    tick_px,
                    ax.xlabel_color,
                    ax.xlabel_family.as_deref(),
                    data_left,
                    data_right,
                    chart_y0 + chart_h,
                    crate::utils::mathtext::is_bold_weight(ax.xlabel_fontweight.as_deref()),
                )?;
            }
            if y_manual {
                let tick_px = (crate::figure::axes::scale_font(ax.tick_labelsize, font_scale)
                    * crate::figure::axes::AXIS_LABEL_FONT_SCALE)
                    .round();
                let data_top = chart_y0 + margin_top as f64;
                let data_bottom = chart_y0 + chart_h - x_label_actual as f64;
                let ysize = if ax.ylabel_fontsize > 0.0 {
                    crate::figure::axes::scale_font(ax.ylabel_fontsize, font_scale) * 0.9
                } else {
                    0.0
                };
                crate::figure::axes_title::draw_ylabel_manual(
                    &root,
                    &ax.ylabel,
                    &ax.ylabel_loc,
                    ysize,
                    tick_px,
                    ax.ylabel_color,
                    ax.ylabel_family.as_deref(),
                    chart_x0,
                    data_top,
                    data_bottom,
                    crate::utils::mathtext::is_bold_weight(ax.ylabel_fontweight.as_deref()),
                )?;
            }

            // 颜色条：外部放置（2026-12-19 根因修复）——色带条带在数据区右缘/
            // 顶缘外侧（cell 缘内缩 budget 预留），draw_colorbar 的锚点偏移
            // cb_offset = budget（色带紧贴数据区外缘，与 mpl axes 外置几何一致）。
            // 需在 drop(ax) 之前读取 ax.colorbar。数据区四边像素坐标与 plotters
            // 布局一致（见上文 xlabel/ylabel 手动绘制处的推导）。
            if let (Some(spec), Some((_, _, thickness, pad_px, _budget))) =
                (&ax.colorbar, &cb_layout)
            {
                let data_left = chart_x0 + y_label_actual as f64;
                let data_right = chart_x0 + chart_w;
                let data_top = chart_y0 + margin_top as f64;
                let data_bottom = chart_y0 + chart_h - x_label_actual as f64;
                // 2026-12-19 锚点修正：cb_offset=0——色带紧贴数据区外缘（pad_px
                // 间隙），条带（厚+刻度+标签）自然落在 cell 内缩 budget 预留带内。
                // 此前 cb_offset=budget 把色带推到 cell 外缘 → 与数据区/刻度值
                // 重叠（cb 绘制在 data_right+pad+budget 处侵入数据区）。
                // cell 内缩预留已由上方 cb_layout 块完成（sub_h/sub_w 不压缩）。
                crate::figure::axes_colorbar::draw_colorbar_ex(
                    &root,
                    spec,
                    *thickness,
                    *pad_px,
                    0.0,
                    data_left,
                    data_right,
                    data_top,
                    data_bottom,
                    font_scale,
                    ss,
                )?;
            }

            // 二级坐标轴：不新建坐标系，仅在主轴对侧（x 顶部 / y 右侧）画变换后的刻度。
            // 与 colorbar 同样在 drop(ax) 之前读取，数据区四边像素坐标同上文推导。
            if ax.secondary_x.is_some() || ax.secondary_y.is_some() {
                let data_left = chart_x0 + y_label_actual as f64;
                let data_right = chart_x0 + chart_w;
                let data_top = chart_y0 + margin_top as f64;
                let data_bottom = chart_y0 + chart_h - x_label_actual as f64;
                if let Some(spec) = &ax.secondary_x {
                    crate::figure::axes_secondary::draw_secondary_xaxis(
                        &root,
                        py,
                        spec,
                        data_left,
                        data_right,
                        data_top,
                        data_bottom,
                        x_min,
                        x_max,
                        tick_font_size,
                        ss,
                    )?;
                }
                if let Some(spec) = &ax.secondary_y {
                    crate::figure::axes_secondary::draw_secondary_yaxis(
                        &root,
                        py,
                        spec,
                        data_left,
                        data_right,
                        data_top,
                        data_bottom,
                        y_min,
                        y_max,
                        tick_font_size,
                        ss,
                    )?;
                }
            }

            let twin_axes: Vec<Py<Axes>> = ax.twin_axes.iter().map(|t| t.clone_ref(py)).collect();
            // 数据区四边像素（与主 chart 一致）——twin 对侧坐标轴据此手动绘制。
            let data_left = chart_x0 + y_label_actual as f64;
            let data_right = chart_x0 + chart_w;
            let data_top = chart_y0 + margin_top as f64;
            let data_bottom = chart_y0 + chart_h - x_label_actual as f64;

            // 表格：在画布坐标系中绘制，位于子图区域下方
            if let Some(table) = &ax.table {
                crate::figure::axes_table::draw_table(
                    &root, table, font_scale, x0, y0, sub_w, sub_h,
                )?;
            }

            drop(ax);
            for twin_py in &twin_axes {
                // 先禁用 twin 自身的框线与内置刻度，使其 render 只绘制数据（折线/图例）；
                // 对侧坐标轴改由下方手动绘制（twinx → 右 y 轴，twiny → 顶 x 轴），
                // 从而与 matplotlib 一致，并让 twin 数据区与主数据区精确重合。
                let (is_twin_x, is_twin_y, twin_xlabel, twin_ylabel, twin_tick_size) = {
                    let mut tw = twin_py.borrow_mut(py);
                    tw.spine_top = false;
                    tw.spine_bottom = false;
                    tw.spine_left = false;
                    tw.spine_right = false;
                    tw.tick_top = false;
                    tw.tick_bottom = false;
                    tw.tick_left = false;
                    tw.tick_right = false;
                    // 2026-12-20 修复（twin ylabel 左侧重复显示根因）：twin 自身的
                    // xlabel/ylabel 清空——twin 的轴标签由下方 draw_twin_right_yaxis /
                    // draw_twin_top_xaxis 手动绘制在对侧（twinx → 右 y 轴标签，
                    // twiny → 顶 x 轴标签）；twin 自身 render 若保留 ylabel，plotters
                    // 内置 y_desc 会把它画在左侧（与主轴 ylabel 重叠——用户看到左侧
                    // 同时出现主轴与 twin 两个 ylabel）。先 clone 保存供手动绘制，
                    // 再清空防左侧误绘。
                    let saved_xlabel = tw.xlabel.clone();
                    let saved_ylabel = tw.ylabel.clone();
                    tw.xlabel.clear();
                    tw.ylabel.clear();
                    (
                        tw.is_twin_x,
                        tw.is_twin_y,
                        saved_xlabel,
                        saved_ylabel,
                        crate::figure::axes::scale_font(tw.tick_labelsize, font_scale),
                    )
                };
                // 2026-12-20：twin 刻度标签颜色（tick_params(labelcolor=...)）——
                // draw_twin_right_yaxis / draw_twin_top_xaxis 消费（此前硬编码黑，
                // twin 副轴刻度标签不随 labelcolor 变色根因）。
                let (twin_y_labelcolor, twin_x_labelcolor) = {
                    let tw = twin_py.borrow(py);
                    (tw.y_tick_labelcolor.clone(), tw.x_tick_labelcolor.clone())
                };
                let twin = twin_py.borrow(py);
                let ((tx_min, tx_max), (ty_min, ty_max)) = twin.compute_bounds();
                // twinx: 与主轴共享 x，y 轴独立（画在右侧）。
                // twiny: 与主轴共享 y，x 轴独立（画在顶部）。
                let (ux_min, ux_max) = if is_twin_y {
                    (tx_min, tx_max)
                } else {
                    (x_min, x_max)
                };
                let (uy_min, uy_max) = if is_twin_x {
                    (ty_min, ty_max)
                } else {
                    (y_min, y_max)
                };
                // twin chart 使用与主 chart 完全相同的 builder 配置，使数据区精确重合。
                let mut twin_chart = ChartBuilder::on(&chart_area)
                    .margin_top(margin_top)
                    .margin_right(margin_right)
                    .margin_bottom(margin_bottom)
                    .margin_left(margin_left)
                    .x_label_area_size(x_label_actual)
                    .y_label_area_size(y_label_actual)
                    .build_cartesian_2d(ux_min..ux_max, uy_min..uy_max)
                    .map_err(|e| {
                        PyRuntimeError::new_err(format!("Failed to build twin chart: {}", e))
                    })?;
                // twin axes 不填充背景，避免覆盖主轴数据
                twin.render(
                    py,
                    &mut twin_chart,
                    (ux_min, ux_max),
                    (uy_min, uy_max),
                    font_scale,
                    marker_scale,
                    false,
                    fill_bg,
                    ss,
                    None,
                )?;
                drop(twin);
                // 手动绘制 twin 的对侧坐标轴（含轴线 + 刻度 + 刻度值 + 轴标签）。
                if is_twin_x {
                    crate::figure::axes_secondary::draw_twin_right_yaxis(
                        &root,
                        data_right,
                        data_top,
                        data_bottom,
                        uy_min,
                        uy_max,
                        &twin_ylabel,
                        twin_tick_size,
                        ss,
                        twin_y_labelcolor.as_deref(),
                    )?;
                }
                if is_twin_y {
                    crate::figure::axes_secondary::draw_twin_top_xaxis(
                        &root,
                        data_left,
                        data_right,
                        data_top,
                        ux_min,
                        ux_max,
                        &twin_xlabel,
                        twin_tick_size,
                        ss,
                        twin_x_labelcolor.as_deref(),
                    )?;
                }
            }
        }

        if !self.suptitle.is_empty() {
            let sup_plain = crate::utils::mathtext::to_plain(&self.suptitle);
            let sup_family = font_stack::select_family(&sup_plain);
            // mpl suptitle 默认字号 12pt（与高度估计/边距预留两处一致）
            let sup_size = 12.0 * crate::figure::axes::DEFAULT_FONT_SCALE * font_scale;
            let sup_bottom_pad = self.suptitle_pad * font_scale;

            let sup_y = (1.0 - eff_top) * total_h - sup_bottom_pad;
            let sup_x = total_w / 2.0;

            crate::utils::mathtext::draw_math_area(
                &root,
                sup_x,
                sup_y,
                &self.suptitle,
                sup_size,
                RGBColor(0, 0, 0),
                Some(sup_family.as_str()),
                crate::utils::mathtext::HAlign::Center,
                crate::utils::mathtext::VAlign::Bottom,
                0.0,
                false,
            )?;
        }

        // Figure 级文本（plt.figtext / fig.text）：画布分数坐标，逐条绘制在 root 上。
        for ft in &self.figure_texts {
            let ft_color = if ft.color.is_empty() {
                RGBColor(0, 0, 0)
            } else {
                crate::core::colors::to_plotters_color(crate::core::colors::parse_color(
                    &ft.color, 0,
                )?)
            };
            let h = match ft.ha.as_str() {
                "center" => crate::utils::mathtext::HAlign::Center,
                "right" => crate::utils::mathtext::HAlign::Right,
                _ => crate::utils::mathtext::HAlign::Left,
            };
            let v = match ft.va.as_str() {
                "top" => crate::utils::mathtext::VAlign::Top,
                "center" => crate::utils::mathtext::VAlign::Center,
                "bottom" => crate::utils::mathtext::VAlign::Bottom,
                _ => crate::utils::mathtext::VAlign::Baseline,
            };
            crate::utils::mathtext::draw_math_area(
                &root,
                ft.x * total_w,
                ft.y * total_h,
                &ft.text,
                ft.fontsize,
                ft_color,
                ft.family.as_deref(),
                h,
                v,
                0.0,
                false,
            )?;
        }

        // Figure 级图例（plt.figlegend / fig.legend）：按 loc 布局逐条绘制。
        if let Some(leg) = &self.figure_legend {
            let row_h = leg.fontsize + 8.0;
            let n = leg.entries.len();
            let est_w = |s: &str| -> f64 {
                s.chars()
                    .map(|c| if c.is_ascii() { 0.6 } else { 1.0 })
                    .sum::<f64>()
                    * leg.fontsize
            };
            let block_w = 44.0
                + leg
                    .entries
                    .iter()
                    .map(|(l, ..)| est_w(l))
                    .fold(0.0, f64::max);
            let block_h = n as f64 * row_h + 10.0;
            let loc = leg.loc.as_str();
            let bx = if loc.contains("right") {
                total_w - block_w - 20.0
            } else if loc.contains("left") {
                20.0
            } else {
                (total_w - block_w) / 2.0
            };
            let by = if loc.contains("upper") || loc.contains("top") {
                20.0
            } else if loc.contains("lower") || loc.contains("bottom") {
                total_h - block_h - 20.0
            } else {
                (total_h - block_h) / 2.0
            };
            if let Some(t) = &leg.title {
                crate::utils::mathtext::draw_math_area(
                    &root,
                    bx + block_w / 2.0,
                    by,
                    t,
                    leg.fontsize + 1.0,
                    RGBColor(0, 0, 0),
                    None,
                    crate::utils::mathtext::HAlign::Center,
                    crate::utils::mathtext::VAlign::Bottom,
                    0.0,
                    false,
                )?;
            }
            for (i, (label, color, _ls, _marker, _lw, _alpha)) in leg.entries.iter().enumerate() {
                let cy = (by + 10.0 + i as f64 * row_h + row_h / 2.0).round() as i32;
                let line_x0 = (bx.round() as i32) + 8;
                let line_x1 = line_x0 + 30;
                let style_color = crate::core::colors::to_plotters_color(*color);
                for px in line_x0..=line_x1 {
                    let _ = root.draw_pixel((px, cy), &style_color);
                }
                crate::utils::mathtext::draw_math_area(
                    &root,
                    (line_x1 + 6) as f64,
                    cy as f64,
                    label,
                    leg.fontsize,
                    style_color,
                    None,
                    crate::utils::mathtext::HAlign::Left,
                    crate::utils::mathtext::VAlign::Center,
                    0.0,
                    false,
                )?;
            }
        }

        root.present()
            .map_err(|e| PyRuntimeError::new_err(format!("Failed to present: {}", e)))?;

        Ok(())
    }

    /// 智能均匀边距（constrained_layout / tight_layout）：保持 figsize 不变，测量各边缘子图
    /// 装饰（左：y 刻度值+ylabel；右：twinx/secondary_y 右轴或末 x 刻度半宽；下：x 刻度值+
    /// xlabel；上：标题 / 顶部附加轴 / 半个刻度字高）向数据区外延伸的像素范围，再叠加统一目标
    /// 留白 `pad`，反解出四周有效边距分数 (eff_left, eff_right, eff_bottom, eff_top)，使图四周
    /// 留白均匀、适中。
    ///
    /// 反解依据主渲染循环几何：左缘 data 区左边 = eff_left*total_w，其外 y 装饰宽 = left_ext，
    /// 故 eff_left = (pad + left_ext)/total_w；右/下/上同理（上边因 uniform_top_reserve 会把
    /// 数据区整体下压，需扣除该预留）。颜色条从子图数据区内部窃取空间绘制，不占外边距。
    #[allow(clippy::too_many_arguments)]
    fn compute_auto_margins(
        &self,
        py: Python,
        font_scale: f64,
        ss: f64,
        pad2: u32,
        pad6: u32,
        title_gap: u32,
        total_w: f64,
        total_h: f64,
        uniform_top_reserve: f64,
        uniform_x_label_area: u32,
        is_regular_grid: bool,
    ) -> (f64, f64, f64, f64) {
        // 目标四周留白（最终像素）：随图尺寸温和缩放并夹在 [3,7]——2026-12-19
        // 缩半（此前 [6,14] 致四周留白过大；与 TIGHT_CROP_PAD/title_gap 协同）。
        // 乘 ss 转换到超采样像素空间，与 total_w/total_h 及各 extent 同量纲。
        let pad_out = (self.width.min(self.height) as f64 * 0.01).clamp(3.0, 7.0);
        let pad = pad_out * ss;

        let mut left_ext = 0.0f64;
        let mut right_ext = 0.0f64;
        let mut bottom_ext_ng = 0.0f64;
        let mut top_extra = 0.0f64;

        for (i, ax_py) in self.axes_list.iter().enumerate() {
            let ax = ax_py.borrow(py);
            let ((x_min, x_max), (y_min, y_max)) = ax.compute_bounds();

            let (touches_left, touches_right, touches_top, touches_bottom) = if is_regular_grid {
                let col = i % self.ncols;
                let row = i / self.ncols;
                (
                    col == 0,
                    col + 1 == self.ncols,
                    row == 0,
                    row + 1 == self.nrows,
                )
            } else if i < self.axes_positions.len() {
                let (fl, fr, fb, ft) = self.axes_positions[i];
                (fl <= 1e-3, fr >= 1.0 - 1e-3, ft >= 1.0 - 1e-3, fb <= 1e-3)
            } else {
                (true, true, true, true)
            };

            let tick_font_size = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
            let x_shown = (ax.tick_bottom || ax.tick_top)
                && (ax.spine_bottom || ax.spine_top)
                && !matches!(ax.xticks_val, Some(ref v) if v.is_empty());
            // 首/末 x 刻度值以数据区左/右边为中心，向外溢出约半个字宽。
            let x_tick_half = if x_shown {
                let xs = x_tick_label_strings(py, &ax, x_min, x_max);
                (measure_max_text_width(&xs, tick_font_size) / 2) as f64
            } else {
                0.0
            };

            if touches_left {
                let yl = subplot_y_label_area(py, &ax, y_min, y_max, font_scale, pad2, pad6) as f64;
                left_ext = left_ext.max(yl).max(x_tick_half);
            }
            if touches_right {
                let re = subplot_right_axis_extent(py, &ax, font_scale, ss);
                right_ext = right_ext.max(re).max(x_tick_half);
            }
            if touches_bottom && !is_regular_grid {
                bottom_ext_ng =
                    bottom_ext_ng.max(subplot_x_label_area(&ax, font_scale, pad2, pad6) as f64);
            }
            if touches_top {
                let title_ext = if ax.title.is_empty() {
                    0.0
                } else {
                    let ts = if ax.title_fontsize > 0.0 {
                        ax.title_fontsize
                    } else {
                        // mpl 默认标题字号 12pt（此前 9.6 为 rsplotlib 特有缩小档）
                        12.0 * crate::figure::axes::DEFAULT_FONT_SCALE
                    };
                    // 显式 title_pad 同步 TITLE_PAD_SCALE（draw_title 同款——
                    // 布局测量与绘制一致；2026-12-19 间距修复）
                    crate::figure::axes::scale_font(ts, font_scale)
                        + title_gap as f64
                        + pad2 as f64
                        + ax.title_pad * crate::figure::axes::TITLE_PAD_SCALE * font_scale
                };
                // 顶部最外沿 = max(标题, 半个刻度字高的刻度值溢出)；扣除已下压数据区的顶部预留。
                let top_here = title_ext.max(tick_font_size * 0.5);
                top_extra = top_extra.max((top_here - uniform_top_reserve).max(0.0));
            }
        }

        let bottom_ext = uniform_x_label_area as f64;

        let eff_left = (pad + left_ext) / total_w;
        let eff_bottom = (pad + bottom_ext) / total_h;

        let mut margin_t_px = pad + top_extra;
        // 有 suptitle 时，图顶预留其文字带 + pad，避免总标题压到顶行子图。
        if !self.suptitle.is_empty() {
            let sup_size = 12.0 * crate::figure::axes::DEFAULT_FONT_SCALE * font_scale;
            let sup_top_pad = sup_size * 0.3;
            let sup_bottom_pad = self.suptitle_pad * font_scale;
            margin_t_px = margin_t_px.max(sup_top_pad + sup_size + sup_bottom_pad + pad);
        }
        let eff_top = 1.0 - margin_t_px / total_h;

        // 右侧留白比其余三边多 50%（pad*1.5），使右缘不显局促。颜色条现从子图数据区
        // 内部窃取空间绘制，不再影响右边距，故右缘统一按装饰宽度反解。
        let eff_right = 1.0 - (pad * 1.5 + right_ext) / total_w;

        // 防御性夹取：极端装饰下仍保证绘图区每维至少约一半可用，不越界、不塌缩。
        (
            eff_left.clamp(0.0, 0.45),
            eff_right.clamp(0.55, 1.0),
            eff_bottom.clamp(0.0, 0.45),
            eff_top.clamp(0.55, 1.0),
        )
    }
}

/// 返回默认图形尺寸 (width, height)
#[pyfunction]
pub fn get_default_figsize() -> (f64, f64) {
    DEFAULT_FIGSIZE
}

/// 返回默认 DPI
#[pyfunction]
pub fn get_default_dpi() -> f64 {
    DEFAULT_DPI
}

/// 用与 axes.rs 渲染刻度值一致的字体（"sans-serif" + 指定字号）测量一组标签的最大
/// 渲染像素宽度。据此按刻度值实际宽度（随位数、字号变化）预留 y 轴刻度值区域，使
/// 坐标轴标签与刻度值不重叠。空标签集或非法字号返回 0。
fn measure_max_text_width(labels: &[String], font_size: f64) -> u32 {
    if font_size <= 0.0 {
        return 0;
    }
    let font = ("sans-serif", font_size).into_font();
    labels
        .iter()
        .filter(|s| !s.is_empty())
        // 刻度标签渲染时含 IR 会被降级为单行 Unicode，测量也用降级后的文本
        // 以保证预留宽度与实际渲染一致。
        .filter_map(|s| {
            let plain = crate::utils::mathtext::to_plain(s);
            font.box_size(&plain).ok().map(|(w, _)| w)
        })
        .max()
        .unwrap_or(0)
}

/// 计算某子图 x 轴（底部）标签区域的像素高度：x 刻度值高度 + 离轴距离，再加 xlabel 槽。
///
/// xlabel 为空时仍保留最小间隙（pad2）；非空时预留标签自身占位（含上/下标数学标签加高）。
/// 规则网格下对各子图取此值的最大者作为统一底部预留，使所有子图数据区等高（顶部/底部对齐）。
fn subplot_x_label_area(ax: &Axes, font_scale: f64, pad2: u32, pad6: u32) -> u32 {
    let tick_font_size = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
    let tick_label_size = tick_font_size.ceil() as u32;
    let tick_px = (3.5 * font_scale).round().max(1.0) as u32;
    // 2026-12-19：与渲染侧（axes.rs base_offset = 2*tick_px）统一——mpl label_dist 同款
    let label_dist = tick_px * 2;
    let x_shown = (ax.tick_bottom || ax.tick_top)
        && (ax.spine_bottom || ax.spine_top)
        && !matches!(ax.xticks_val, Some(ref v) if v.is_empty());
    let x_tick_area = if x_shown {
        tick_label_size + label_dist
    } else {
        0
    };
    if ax.xlabel.is_empty() {
        if x_shown { x_tick_area + pad2 } else { pad2 }
    } else {
        // xlabel 槽按实际字号（默认 = tick 字号 × AXIS_LABEL_FONT_SCALE——与
        // axes.rs 渲染默认路径一致；2026-12-19 轴标签缩小 15% 同步）
        let label_px = if ax.xlabel_fontsize > 0.0 {
            crate::figure::axes::scale_font(ax.xlabel_fontsize, font_scale)
        } else {
            (tick_font_size * crate::figure::axes::AXIS_LABEL_FONT_SCALE).round()
        };
        let base = pad6 + label_px.ceil() as u32;
        let extra = if crate::utils::mathtext::has_script(&ax.xlabel) {
            (base as f64 * 1.4).round() as u32
        } else {
            base
        };
        x_tick_area + extra
    }
}

/// 计算 y 轴刻度值的显示字符串，与 axes.rs 的渲染逻辑保持一致：
/// - 类别型（同时设置 yticks + ytick_labels）直接用字符串标签；
/// - 否则按 locator > yticks_val > nice_ticks 得到主刻度值，log 轴用科学计数、
///   线性轴用 format_linear_tick 格式化。
///
/// 仅用于测量刻度值宽度，plotters 实际渲染的 key points 与此同量级（位数一致），
/// 足以准确预留区域。
fn y_tick_label_strings(py: Python<'_>, ax: &Axes, y_min: f64, y_max: f64) -> Vec<String> {
    if let (Some(ticks), Some(labels)) = (&ax.yticks_val, &ax.ytick_labels)
        && !ticks.is_empty()
        && !labels.is_empty()
    {
        return labels.clone();
    }
    let yticks: Vec<f64> = ax
        .yaxis_major_locator
        .as_ref()
        .and_then(|loc| {
            loc.bind(py)
                .call_method1("tick_values", (y_min, y_max))
                .ok()
                .and_then(|r| r.extract::<Vec<f64>>().ok())
        })
        .or_else(|| ax.yticks_val.clone())
        .unwrap_or_else(|| crate::figure::axes_mesh::nice_ticks(y_min, y_max));
    // P0-14：统一尺度标签格式化（linear 步长自适应/log 幂/symlog）
    let y_step = crate::figure::axes_mesh::tick_step(&yticks);
    yticks
        .iter()
        .map(|v| crate::figure::scale::format_tick_value(&ax.yscale, *v, y_step))
        .collect()
}

/// 计算某子图左侧 y 轴装饰（刻度值 + ylabel）向数据区外延伸的像素宽度。
///
/// 与主渲染循环的 `y_label_area` 完全同构（刻度值实际渲染宽度 + 离轴距离，再加 ylabel
/// 槽），供 constrained 智能边距按左缘子图装饰宽度反解 eff_left。无刻度值 / 无 ylabel
/// 时退化为最小 pad2。
fn subplot_y_label_area(
    py: Python<'_>,
    ax: &Axes,
    y_min: f64,
    y_max: f64,
    font_scale: f64,
    pad2: u32,
    pad6: u32,
) -> u32 {
    let tick_font_size = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
    let tick_px = (3.5 * font_scale).round().max(1.0) as u32;
    // 2026-12-19：与渲染侧（axes.rs base_offset = 2*tick_px）统一——mpl label_dist 同款
    let label_dist = tick_px * 2;
    let y_shown = ax.label_left && !matches!(ax.yticks_val, Some(ref v) if v.is_empty());
    let y_tick_area = if y_shown {
        let labels = y_tick_label_strings(py, ax, y_min, y_max);
        measure_max_text_width(&labels, tick_font_size) + label_dist
    } else {
        0
    };
    if ax.ylabel.is_empty() {
        if y_shown { y_tick_area + pad2 } else { pad2 }
    } else {
        // ylabel 槽按实际字号（默认 = tick 字号 × AXIS_LABEL_FONT_SCALE——与
        // axes.rs 渲染默认路径一致；2026-12-19 轴标签缩小 15% 同步）
        let label_px = if ax.ylabel_fontsize > 0.0 {
            crate::figure::axes::scale_font(ax.ylabel_fontsize, font_scale)
        } else {
            (tick_font_size * crate::figure::axes::AXIS_LABEL_FONT_SCALE).round()
        };
        let base = pad6 + label_px.ceil() as u32;
        let extra = if crate::utils::mathtext::has_script(&ax.ylabel) {
            (base as f64 * 1.4).round() as u32
        } else {
            base
        };
        y_tick_area + extra
    }
}

/// 计算 x 轴刻度值的显示字符串，与 `y_tick_label_strings` 对称（用于测量首/末刻度值
/// 向数据区左/右溢出的半宽）：类别型（xticks + xtick_labels）用字符串标签；否则按
/// locator > xticks_val > nice_ticks 得主刻度值，log 轴科学计数、线性轴 format_linear_tick。
fn x_tick_label_strings(py: Python<'_>, ax: &Axes, x_min: f64, x_max: f64) -> Vec<String> {
    if let (Some(ticks), Some(labels)) = (&ax.xticks_val, &ax.xtick_labels)
        && !ticks.is_empty()
        && !labels.is_empty()
    {
        return labels.clone();
    }
    let xticks: Vec<f64> = ax
        .xaxis_major_locator
        .as_ref()
        .and_then(|loc| {
            loc.bind(py)
                .call_method1("tick_values", (x_min, x_max))
                .ok()
                .and_then(|r| r.extract::<Vec<f64>>().ok())
        })
        .or_else(|| ax.xticks_val.clone())
        .unwrap_or_else(|| crate::figure::axes_mesh::nice_ticks(x_min, x_max));
    // P0-14：统一尺度标签格式化（linear 步长自适应/log 幂/symlog）
    let x_step = crate::figure::axes_mesh::tick_step(&xticks);
    xticks
        .iter()
        .map(|v| crate::figure::scale::format_tick_value(&ax.xscale, *v, x_step))
        .collect()
}

/// 估算某子图右侧附加坐标轴（twinx 的右 y 轴 / 右侧 secondary_yaxis）向数据区外延伸的
/// 像素宽度，供 constrained 智能边距按末列子图右装饰反解 eff_right。
///
/// 与 `axes_secondary::draw_y_marks(right=true)` 的几何一致：刻度线长 tick_len、刻度值离轴
/// 3ss、刻度值宽（twinx 用自身 y 范围的 nice_ticks 刻度值实测；secondary 近似 4 位数字），
/// 若有竖排轴标签再加 6ss + 一个字高。无右侧附加轴时返回 0。
fn subplot_right_axis_extent(py: Python<'_>, ax: &Axes, font_scale: f64, ss: f64) -> f64 {
    let tick_len = (4.0 * ss).max(2.0);
    let mut ext = 0.0f64;

    // twinx：右侧独立 y 轴，按自身数据范围的线性 nice_ticks 绘制刻度值。
    // 标签格式与 axes_secondary::fmt_tick 一致（步长自适应小数位——mpl 对齐）。
    for twin_py in &ax.twin_axes {
        let tw = twin_py.borrow(py);
        if !tw.is_twin_x {
            continue;
        }
        let (_, (ty_min, ty_max)) = tw.compute_bounds();
        let tick_font = crate::figure::axes::scale_font(tw.tick_labelsize, font_scale);
        let ty_ticks = crate::figure::axes_mesh::nice_ticks(ty_min.min(ty_max), ty_min.max(ty_max));
        let ty_step = crate::figure::axes_mesh::tick_step(&ty_ticks);
        let labels: Vec<String> = ty_ticks
            .iter()
            .map(|v| crate::figure::axes_mesh::format_linear_tick_step(*v, ty_step))
            .collect();
        let tick_w = measure_max_text_width(&labels, tick_font) as f64;
        // 2026-12-19：恢复 3ss/6ss（装饰间距非根因）
        let mut e = tick_len + 3.0 * ss + tick_w;
        if !tw.ylabel.is_empty() {
            e += 6.0 * ss + tick_font;
        }
        ext = ext.max(e);
    }

    // 右侧 secondary_yaxis：变换后的刻度值宽度未知，按约 4 位数字近似估计。
    if let Some(spec) = &ax.secondary_y
        && !spec.location.eq_ignore_ascii_case("left")
    {
        let tick_font = crate::figure::axes::scale_font(ax.tick_labelsize, font_scale);
        let tick_w = measure_max_text_width(&["0000".to_string()], tick_font) as f64;
        // 2026-12-19：恢复 3ss/6ss（装饰间距非根因）
        let mut e = tick_len + 3.0 * ss + tick_w;
        if !spec.label.is_empty() {
            e += 6.0 * ss + tick_font;
        }
        ext = ext.max(e);
    }

    ext
}

/// 盒式滤波下采样：把 (sw, sh) 的 RGB 缓冲按 factor×factor 块求平均，
/// 缩到 (sw/factor, sh/factor)。用于 savefig 的超采样抗锯齿。
///
/// 每个目标像素 = 对应 factor×factor 源像素各通道的算术平均（带 +area/2 四舍五入）。
/// 要求 sw、sh 均为 factor 的整数倍（render_downsampled_rgb 保证：sw=width*ss）。
///
/// 输出按目标行水平切块，用 std::thread::scope 并行填充：各线程读取源缓冲的
/// 只读切片、写各自独立的输出行段，无数据竞争。大图（16× 像素）下明显提速。
fn downsample_box(src: &[u8], sw: u32, sh: u32, factor: u32) -> Vec<u8> {
    let dw = (sw / factor) as usize;
    let dh = (sh / factor) as usize;
    let sw = sw as usize;
    let mut out = vec![0u8; dw * dh * 3];
    if dh == 0 || dw == 0 {
        return out;
    }
    let nthreads = std::thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(1)
        .min(dh)
        .min(8);
    if nthreads <= 1 {
        downsample_rows(src, &mut out, 0, dh, dw, sw, factor as usize);
        return out;
    }
    let rows_per = dh.div_ceil(nthreads);
    std::thread::scope(|scope| {
        let mut rest = out.as_mut_slice();
        let mut start = 0usize;
        while start < dh {
            let end = (start + rows_per).min(dh);
            let take = (end - start) * dw * 3;
            let (chunk, tail) = rest.split_at_mut(take);
            rest = tail;
            scope.spawn(move || {
                downsample_rows(src, chunk, start, end, dw, sw, factor as usize);
            });
            start = end;
        }
    });
    out
}

/// 对目标行区间 [dy_start, dy_end) 做盒式平均，结果写入 `dst`（dst 从该区间起始行开始，
/// 局部下标从 0 计）。供 downsample_box 单线程或并行分块调用。
fn downsample_rows(
    src: &[u8],
    dst: &mut [u8],
    dy_start: usize,
    dy_end: usize,
    dw: usize,
    sw: usize,
    f: usize,
) {
    let area = (f * f) as u32;
    let half = area / 2;
    let stride = sw * 3;
    for dy in dy_start..dy_end {
        let row_base = dy * f * stride;
        let dst_row = (dy - dy_start) * dw * 3;
        for dx in 0..dw {
            let mut r = 0u32;
            let mut g = 0u32;
            let mut b = 0u32;
            let mut base = row_base + dx * f * 3;
            for _ in 0..f {
                let mut idx = base;
                for _ in 0..f {
                    // SAFETY: 调用方保证 sw、sh 均为 f 的整数倍，故 dy*f+j < sh、dx*f+k < sw，
                    // 因此 idx+2 < src.len()、o+2 < dst.len()，全部索引恒在界内。用 get_unchecked
                    // 消除逐像素边界检查，让这段热循环可被自动向量化。
                    unsafe {
                        r += *src.get_unchecked(idx) as u32;
                        g += *src.get_unchecked(idx + 1) as u32;
                        b += *src.get_unchecked(idx + 2) as u32;
                    }
                    idx += 3;
                }
                base += stride;
            }
            let o = dst_row + dx * 3;
            unsafe {
                *dst.get_unchecked_mut(o) = ((r + half) / area) as u8;
                *dst.get_unchecked_mut(o + 1) = ((g + half) / area) as u8;
                *dst.get_unchecked_mut(o + 2) = ((b + half) / area) as u8;
            }
        }
    }
}

/// 八叉树深度：RGB 各 8 bit，最多 8 层细分。
const OCTREE_LEVELS: usize = 8;
/// children 中"无子节点"的哨兵值（节点存于 arena 的下标，u32::MAX 表示空）。
const OCTREE_NONE: u32 = u32::MAX;

/// 八叉树节点。内部节点只做路由（children 指向子节点，累加量为 0）；
/// 叶子节点累计落入该颜色区域的像素数与各通道分量之和，用于算平均色。
struct OctreeNode {
    is_leaf: bool,
    pixel_count: u64,
    r_sum: u64,
    g_sum: u64,
    b_sum: u64,
    children: [u32; 8],
    palette_index: u16,
}

impl OctreeNode {
    fn new(is_leaf: bool) -> Self {
        OctreeNode {
            is_leaf,
            pixel_count: 0,
            r_sum: 0,
            g_sum: 0,
            b_sum: 0,
            children: [OCTREE_NONE; 8],
            palette_index: 0,
        }
    }
}

/// Gervautz–Purgathofer 八叉树颜色量化器。
///
/// 每种颜色按 RGB 比特位从高到低逐层选子节点插入，到第 8 层落成叶子。叶子数超过
/// 上限时，从最深可归约层取一个内部节点，把它的（此时必为叶子的）子节点合并进它、
/// 自身变叶子，从而减少颜色数。映射时同样按比特位下行到叶子取调色板下标，O(树深)。
struct Octree {
    nodes: Vec<OctreeNode>,
    /// reducible[level] = 该层所有"内部节点"的 arena 下标；归约时优先取最深层。
    reducible: Vec<Vec<u32>>,
    leaf_count: usize,
    max_colors: usize,
}

impl Octree {
    fn new(max_colors: usize) -> Self {
        let mut nodes = Vec::with_capacity(2048);
        nodes.push(OctreeNode::new(false)); // 根节点（内部节点），下标 0
        Octree {
            nodes,
            reducible: vec![Vec::new(); OCTREE_LEVELS],
            leaf_count: 0,
            max_colors,
        }
    }

    /// 第 `level` 层用哪个 bit 选子节点（0 层用最高位 bit7）。
    #[inline(always)]
    fn child_index(r: u32, g: u32, b: u32, level: usize) -> usize {
        let bit = 7 - level;
        ((((r >> bit) & 1) << 2) | (((g >> bit) & 1) << 1) | ((b >> bit) & 1)) as usize
    }

    /// 插入一种颜色（`weight` = 该颜色的像素数）：下行到叶子并按权累加，
    /// 之后按需归约到颜色上限内。加权累加使叶子平均色为像素加权质心，
    /// 画质与"逐像素插入"完全等价，但只需按唯一色调用一次。
    fn add_color(&mut self, r: u8, g: u8, b: u8, weight: u64) {
        let (r, g, b) = (r as u32, g as u32, b as u32);
        let mut nid = 0usize;
        for level in 0..OCTREE_LEVELS {
            if self.nodes[nid].is_leaf {
                break;
            }
            let ci = Self::child_index(r, g, b, level);
            let child = self.nodes[nid].children[ci];
            nid = if child == OCTREE_NONE {
                let new_id = self.nodes.len();
                let make_leaf = level + 1 >= OCTREE_LEVELS;
                self.nodes.push(OctreeNode::new(make_leaf));
                self.nodes[nid].children[ci] = new_id as u32;
                if make_leaf {
                    self.leaf_count += 1;
                } else {
                    self.reducible[level + 1].push(new_id as u32);
                }
                new_id
            } else {
                child as usize
            };
        }
        let node = &mut self.nodes[nid];
        node.pixel_count += weight;
        node.r_sum += r as u64 * weight;
        node.g_sum += g as u64 * weight;
        node.b_sum += b as u64 * weight;

        while self.leaf_count > self.max_colors {
            self.reduce();
        }
    }

    /// 归约一次：取最深可归约层的一个内部节点，合并其子叶子、自身变叶子。
    ///
    /// 因为总是取最深非空层，被归约节点的子节点必然都已是叶子（若有内部子节点，
    /// 它会登记在更深层，与"最深非空"矛盾），故可直接累加子节点的分量和。
    fn reduce(&mut self) {
        let mut level = OCTREE_LEVELS - 1;
        while level > 0 && self.reducible[level].is_empty() {
            level -= 1;
        }
        let nid = match self.reducible[level].pop() {
            Some(id) => id as usize,
            None => return,
        };
        let children = self.nodes[nid].children;
        let mut r = 0u64;
        let mut g = 0u64;
        let mut b = 0u64;
        let mut cnt = 0u64;
        let mut merged = 0usize;
        for c in children {
            if c != OCTREE_NONE {
                let child = &self.nodes[c as usize];
                r += child.r_sum;
                g += child.g_sum;
                b += child.b_sum;
                cnt += child.pixel_count;
                merged += 1;
            }
        }
        let node = &mut self.nodes[nid];
        node.is_leaf = true;
        node.r_sum = r;
        node.g_sum = g;
        node.b_sum = b;
        node.pixel_count = cnt;
        node.children = [OCTREE_NONE; 8];
        self.leaf_count -= merged;
        self.leaf_count += 1;
    }

    /// 遍历所有叶子生成 RGB 调色板（叶子平均色），同时把调色板下标写回叶子节点。
    fn build_palette(&mut self) -> Vec<u8> {
        let mut palette = Vec::with_capacity(self.leaf_count * 3);
        let mut idx: u16 = 0;
        let mut stack = vec![0u32];
        while let Some(nid) = stack.pop() {
            let nid = nid as usize;
            if self.nodes[nid].is_leaf {
                let cnt = self.nodes[nid].pixel_count.max(1);
                palette.push((self.nodes[nid].r_sum / cnt) as u8);
                palette.push((self.nodes[nid].g_sum / cnt) as u8);
                palette.push((self.nodes[nid].b_sum / cnt) as u8);
                self.nodes[nid].palette_index = idx;
                idx += 1;
            } else {
                let children = self.nodes[nid].children;
                for c in children {
                    if c != OCTREE_NONE {
                        stack.push(c);
                    }
                }
            }
        }
        palette
    }

    /// 把一种颜色映射到调色板下标：按比特位下行到叶子取 palette_index。
    #[inline]
    fn index_of(&self, r: u8, g: u8, b: u8) -> u8 {
        let (r, g, b) = (r as u32, g as u32, b as u32);
        let mut nid = 0usize;
        for level in 0..OCTREE_LEVELS {
            let node = &self.nodes[nid];
            if node.is_leaf {
                return node.palette_index as u8;
            }
            let ci = Self::child_index(r, g, b, level);
            let child = node.children[ci];
            if child == OCTREE_NONE {
                return node.palette_index as u8; // 防御：映射的颜色均已插入过，理论上不会走到
            }
            nid = child as usize;
        }
        self.nodes[nid].palette_index as u8
    }
}

/// Fibonacci 散列常数（2^32 / 黄金比例），用于去重哈希表。
const DEDUP_HASH_MUL: u32 = 0x9E37_79B1;

/// 单个像素条带（band）去重结果。
struct BandDedup {
    /// local id -> 24-bit 颜色（首次出现顺序）
    keys: Vec<u32>,
    /// local id -> 该颜色在本条带内的像素数
    cnt: Vec<u32>,
    /// 本条带每像素的 local id（长度 = 条带像素数）
    ids: Vec<u32>,
}

/// 对一段连续 RGB 像素做颜色去重：返回条带内唯一色（首次出现顺序）、各色像素数、
/// 及每像素的条带内 local id。开放寻址哈希表（2 的幂容量、Fibonacci 散列、线性探测）
/// + "上一像素颜色"缓存吃掉大片同色区。供 quantize_octree 单线程或并行分块调用。
fn dedup_band(rgb: &[u8]) -> BandDedup {
    let npix = rgb.len() / 3;
    let mut bits = 14u32; // 每条带初始 16384 槽，驻留 CPU 缓存
    let mut slots = vec![u32::MAX; 1usize << bits];
    let mut mask = slots.len() - 1;
    let mut keys: Vec<u32> = Vec::new();
    let mut cnt: Vec<u32> = Vec::new();
    let mut ids = vec![0u32; npix];
    let mut prev_key = u32::MAX;
    let mut prev_id = 0u32;
    for i in 0..npix {
        let key =
            ((rgb[i * 3] as u32) << 16) | ((rgb[i * 3 + 1] as u32) << 8) | (rgb[i * 3 + 2] as u32);
        let id = if key == prev_key {
            prev_id
        } else {
            let mut slot = (key.wrapping_mul(DEDUP_HASH_MUL) >> (32 - bits)) as usize;
            loop {
                let s = slots[slot];
                if s == u32::MAX {
                    let id = keys.len() as u32;
                    slots[slot] = id;
                    keys.push(key);
                    cnt.push(0);
                    // 装载率 > 3/4 时翻倍重散列（极少触发）。
                    if keys.len() * 4 >= slots.len() * 3 {
                        bits += 1;
                        slots = vec![u32::MAX; 1usize << bits];
                        mask = slots.len() - 1;
                        for (uid, &k) in keys.iter().enumerate() {
                            let mut sl = (k.wrapping_mul(DEDUP_HASH_MUL) >> (32 - bits)) as usize;
                            while slots[sl] != u32::MAX {
                                sl = (sl + 1) & mask;
                            }
                            slots[sl] = uid as u32;
                        }
                    }
                    break id;
                } else if keys[s as usize] == key {
                    break s;
                }
                slot = (slot + 1) & mask;
            }
        };
        prev_key = key;
        prev_id = id;
        ids[i] = id;
        cnt[id as usize] += 1;
    }
    BandDedup { keys, cnt, ids }
}

/// 八叉树颜色量化：把 RGB 缓冲量化到至多 `max_colors` 种颜色。
///
/// 返回 `(palette, indices)`：palette 为 RGB 三元组连续排列（长度 = 3 * 色数），
/// indices 为每像素的调色板下标（长度 = 像素数）。用于把真彩缓冲写成索引 PNG，
/// 文件体积约降到真彩的 1/3~1/4，且映射为 O(树深)、确定性、对纯色保留极好。
///
/// 去重是最重的一步（要扫描全部像素）。将像素按条带切分、多线程各自建局部去重表，
/// 再按**固定的条带顺序**合并为全局唯一色（保证结果确定、可复现），最后按条带并行
/// 回填每像素索引。建树/求调色板只处理去重后的少量颜色（典型上万），成本很小。
fn quantize_octree(rgb: &[u8], max_colors: usize) -> (Vec<u8>, Vec<u8>) {
    let npix = rgb.len() / 3;

    // ---- 并行去重 ----
    // 绘图图像颜色种类通常只有上万种（远少于像素数），但抗锯齿边缘会产生大量混合色。
    // 各线程处理一段像素、产出局部唯一色 + 每像素 local id，避免对上百万像素串行走哈希。
    let nthreads = std::thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(1)
        .min(8);
    let bands: Vec<BandDedup> = if nthreads <= 1 || npix < 200_000 {
        vec![dedup_band(rgb)]
    } else {
        let pix_per = npix.div_ceil(nthreads);
        std::thread::scope(|scope| {
            let mut handles = Vec::new();
            let mut start = 0usize;
            while start < npix {
                let end = (start + pix_per).min(npix);
                let slice = &rgb[start * 3..end * 3];
                handles.push(scope.spawn(move || dedup_band(slice)));
                start = end;
            }
            handles.into_iter().map(|h| h.join().unwrap()).collect()
        })
    };

    // ---- 合并各条带唯一色为全局唯一色 ----
    // 按 band 顺序、band 内首次出现顺序插入全局哈希表，结果确定、可复现。
    // 全局表按各条带唯一色总数一次性开够（装载率 < 3/4），合并中不再重散列。
    let total_local: usize = bands.iter().map(|b| b.keys.len()).sum();
    let mut gbits = 15u32;
    while (1usize << gbits) * 3 < total_local.saturating_mul(4).max(1) {
        gbits += 1;
    }
    let mut gslots = vec![u32::MAX; 1usize << gbits];
    let gmask = gslots.len() - 1;
    let mut uniq_key: Vec<u32> = Vec::new();
    let mut uniq_cnt: Vec<u32> = Vec::new();
    // 每条带 local id -> 全局 id 的重映射表
    let mut remaps: Vec<Vec<u32>> = Vec::with_capacity(bands.len());
    for b in &bands {
        let mut remap = vec![0u32; b.keys.len()];
        for (lid, &key) in b.keys.iter().enumerate() {
            let mut slot = (key.wrapping_mul(DEDUP_HASH_MUL) >> (32 - gbits)) as usize;
            let gid = loop {
                let s = gslots[slot];
                if s == u32::MAX {
                    let gid = uniq_key.len() as u32;
                    gslots[slot] = gid;
                    uniq_key.push(key);
                    uniq_cnt.push(0);
                    break gid;
                } else if uniq_key[s as usize] == key {
                    break s;
                }
                slot = (slot + 1) & gmask;
            };
            remap[lid] = gid;
            uniq_cnt[gid as usize] += b.cnt[lid];
        }
        remaps.push(remap);
    }

    // ---- 建树 ----
    // 只对每种全局唯一色调用一次 add_color，按其像素数加权，叶子平均色即像素加权质心。
    let mut tree = Octree::new(max_colors);
    for (id, &key) in uniq_key.iter().enumerate() {
        tree.add_color(
            (key >> 16) as u8,
            (key >> 8) as u8,
            key as u8,
            uniq_cnt[id] as u64,
        );
    }
    let palette = tree.build_palette();

    // ---- 映射 ----
    // 每种全局唯一色求一次调色板下标，再按条带并行回填每像素：
    // 条带内 local id --remap--> 全局 id --uniq_pidx--> 调色板下标（顺序访问、查小表，缓存友好）。
    let uniq_pidx: Vec<u8> = uniq_key
        .iter()
        .map(|&key| tree.index_of((key >> 16) as u8, (key >> 8) as u8, key as u8))
        .collect();
    let mut indices = vec![0u8; npix];
    if bands.len() == 1 {
        let b = &bands[0];
        let remap = &remaps[0];
        for (i, &lid) in b.ids.iter().enumerate() {
            indices[i] = uniq_pidx[remap[lid as usize] as usize];
        }
    } else {
        std::thread::scope(|scope| {
            let mut rest = indices.as_mut_slice();
            for (b, remap) in bands.iter().zip(remaps.iter()) {
                let (chunk, tail) = rest.split_at_mut(b.ids.len());
                rest = tail;
                let ids = &b.ids;
                let up = &uniq_pidx;
                scope.spawn(move || {
                    for (j, &lid) in ids.iter().enumerate() {
                        chunk[j] = up[remap[lid as usize] as usize];
                    }
                });
            }
        });
    }
    (palette, indices)
}
