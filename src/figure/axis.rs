use crate::figure::axes::Axes;
use crate::figure::scale::format_tick_value;
use pyo3::exceptions::{PyKeyError, PyNotImplementedError, PyRuntimeError, PyTypeError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySlice};

#[pyclass]
pub struct Axis {
    pub grid_visible: bool,
    pub grid_color: Option<String>,
    pub grid_linewidth: Option<f64>,
    pub grid_linestyle: Option<String>,
    pub minor_grid_color: Option<String>,
    pub minor_grid_linewidth: Option<f64>,
    pub minor_grid_linestyle: Option<String>,
    #[allow(dead_code)]
    pub major_locator: String,
    #[allow(dead_code)]
    pub minor_locator: String,
    /// 存储 set_major_locator 传入的 Python locator 对象（用于反射）
    pub major_locator_py: Option<Py<PyAny>>,
    /// 存储 set_minor_locator 传入的 Python locator 对象（用于反射）
    pub minor_locator_py: Option<Py<PyAny>>,
    pub parent: Option<Py<PyAny>>,
    pub which: String,
}

impl Default for Axis {
    fn default() -> Self {
        Self::new()
    }
}

#[pymethods]
impl Axis {
    #[new]
    pub fn new() -> Self {
        Axis {
            grid_visible: false,
            grid_color: None,
            grid_linewidth: None,
            grid_linestyle: None,
            minor_grid_color: None,
            minor_grid_linewidth: None,
            minor_grid_linestyle: None,
            major_locator: "auto".to_string(),
            minor_locator: "auto".to_string(),
            major_locator_py: None,
            minor_locator_py: None,
            parent: None,
            which: "x".to_string(),
        }
    }

    #[allow(unused_variables)]
    #[pyo3(signature = (visible=None, which="major", ls=None, c=None, lw=None))]
    fn grid(
        &mut self,
        py: Python<'_>,
        visible: Option<bool>,
        which: &str,
        ls: Option<&str>,
        c: Option<&str>,
        lw: Option<f64>,
    ) {
        self.grid_visible = visible.unwrap_or(true);
        if "minor".eq_ignore_ascii_case(which) || "both".eq_ignore_ascii_case(which) {
            self.minor_grid_color = c.map(|s| s.to_string());
            self.minor_grid_linewidth = lw;
            self.minor_grid_linestyle = ls.map(|s| s.to_string());
        }
        if "major".eq_ignore_ascii_case(which) || "both".eq_ignore_ascii_case(which) {
            self.grid_color = c.map(|s| s.to_string());
            self.grid_linewidth = lw;
            self.grid_linestyle = ls.map(|s| s.to_string());
        }
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if "minor".eq_ignore_ascii_case(which) || "both".eq_ignore_ascii_case(which) {
                ax.minor_grid_visible = true;
                ax.minor_grid_color = c.map(|s| s.to_string());
                ax.minor_grid_linewidth = lw;
                ax.minor_grid_linestyle = ls.map(|s| s.to_string());
                if self.which == "x" {
                    ax.minor_grid_x_visible = true;
                } else {
                    ax.minor_grid_y_visible = true;
                }
            }
            if "major".eq_ignore_ascii_case(which) || "both".eq_ignore_ascii_case(which) {
                ax.grid_color = c.map(|s| s.to_string());
                ax.grid_linewidth = lw;
                ax.grid_linestyle = ls.map(|s| s.to_string());
                if visible.unwrap_or(true) {
                    ax.grid_visible = true;
                }
            }
        }
    }

    fn set_major_locator(&mut self, py: Python<'_>, locator: &Bound<'_, PyAny>) {
        // 保存 locator 引用（用于 Python 端反射以及 Axes 端 tick 计算）
        self.major_locator_py = Some(locator.clone().unbind());
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if self.which == "x" {
                ax.xaxis_major_locator = Some(locator.clone().unbind());
            } else {
                ax.yaxis_major_locator = Some(locator.clone().unbind());
            }
        }
    }

    fn set_minor_locator(&mut self, py: Python<'_>, locator: &Bound<'_, PyAny>) {
        // 保存 locator 引用
        self.minor_locator_py = Some(locator.clone().unbind());
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if self.which == "x" {
                ax.xaxis_minor_locator = Some(locator.clone().unbind());
            } else {
                ax.yaxis_minor_locator = Some(locator.clone().unbind());
            }
        }
    }

    fn get_major_locator<'py>(&self, py: Python<'py>) -> Option<Bound<'py, PyAny>> {
        // 优先使用本对象缓存的 locator
        if let Some(loc) = self.major_locator_py.as_ref() {
            return Some(loc.bind(py).clone());
        }
        // 回退到 parent Axes 上的 locator
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            let stored = if self.which == "x" {
                ax.xaxis_major_locator.as_ref()
            } else {
                ax.yaxis_major_locator.as_ref()
            };
            if let Some(loc) = stored {
                return Some(loc.bind(py).clone());
            }
        }
        None
    }

    fn get_minor_locator<'py>(&self, py: Python<'py>) -> Option<Bound<'py, PyAny>> {
        // 优先使用本对象缓存的 locator
        if let Some(loc) = self.minor_locator_py.as_ref() {
            return Some(loc.bind(py).clone());
        }
        // 回退到 parent Axes 上的 locator
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            let stored = if self.which == "x" {
                ax.xaxis_minor_locator.as_ref()
            } else {
                ax.yaxis_minor_locator.as_ref()
            };
            if let Some(loc) = stored {
                return Some(loc.bind(py).clone());
            }
        }
        None
    }

    fn set_major_formatter(&mut self, py: Python<'_>, formatter: &Bound<'_, PyAny>) {
        // 保存 formatter 引用（如 ConciseDateFormatter），渲染刻度标签时调用其
        // format_ticks 生成文本。存到 parent Axes 上，供 render 读取。
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            if self.which == "x" {
                ax.xaxis_major_formatter = Some(formatter.clone().unbind());
            } else {
                ax.yaxis_major_formatter = Some(formatter.clone().unbind());
            }
        }
    }

    fn get_major_formatter<'py>(&self, py: Python<'py>) -> Option<Bound<'py, PyAny>> {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            let stored = if self.which == "x" {
                ax.xaxis_major_formatter.as_ref()
            } else {
                ax.yaxis_major_formatter.as_ref()
            };
            if let Some(fmt) = stored {
                return Some(fmt.bind(py).clone());
            }
        }
        None
    }

    // ==================== 第三批（2026-12-05）：Axis 方法补齐（2.3） ====================
    // 对照 mpl axis.py Axis 基类（625-2616 区间）公开 API。审计误归属修正：
    // locator/formatter property 属 Ticker 类（530-590，内部件）；set_pad/get_pad/
    // get_view_interval@334 属 Tick 类（39-407）——均非 Axis API，不接线。未接线
    // （无对应基础设施，API_GAP_ANALYSIS 记录）：units/converter 族、tick 艺术家族
    // （get_major_ticks/get_*ticklines）、transform/clip/draw/contains、get_children、
    // label/ticks_position、data_interval、minorticks_on/off、tick_space 等。
    // 注意：pyo3 0.30 同一 pyclass 只允许一个 #[pymethods] 块（多块 → E0119）。

    /// mpl Axis.get_scale（axis.py:831）：尺度名 'linear'/'log'/'symlog'。
    fn get_scale(&self, py: Python<'_>) -> PyResult<&'static str> {
        self.axes_result(py, |ax| {
            if self.which == "x" {
                ax.xscale.name()
            } else {
                ax.yscale.name()
            }
        })
    }

    /// mpl Axis.get_view_interval（axis.py:1248）：当前视图范围——与 rsplotlib
    /// bounds 模型同源（含 margin/显式 limits），即 Axes.get_xlim/get_ylim。
    fn get_view_interval(&self, py: Python<'_>) -> PyResult<(f64, f64)> {
        self.axes_result(py, |ax| {
            if self.which == "x" {
                ax.get_xlim()
            } else {
                ax.get_ylim()
            }
        })
        .and_then(|r| r)
    }

    /// mpl Axis.set_view_interval（axis.py:1252）：设置视图范围（= Axes.set_xlim/
    /// ylim）。ignore 参数接受不生效（rsplotlib bounds 模型无 mpl ignore/
    /// inverted 联动——子集记录）。
    #[pyo3(signature = (vmin, vmax, ignore=false))]
    fn set_view_interval(
        &self,
        py: Python<'_>,
        vmin: f64,
        vmax: f64,
        ignore: bool,
    ) -> PyResult<()> {
        let _ = ignore; // 接受不生效（见 doc）
        self.axes_result_mut(py, |ax| {
            if self.which == "x" {
                ax.set_xlim(Some(vmin), Some(vmax), None, None, None, false, None);
            } else {
                ax.set_ylim(Some(vmin), Some(vmax), false, None);
            }
        })
    }

    /// mpl Axis.get_inverted（axis.py:1285）：轴方向是否反转。
    fn get_inverted(&self, py: Python<'_>) -> PyResult<bool> {
        self.axes_result(py, |ax| {
            if self.which == "x" {
                ax.x_axis_inverted
            } else {
                ax.y_axis_inverted
            }
        })
    }

    /// mpl Axis.set_inverted（axis.py:1296）：设置轴方向反转。
    fn set_inverted(&self, py: Python<'_>, inverted: bool) -> PyResult<()> {
        self.axes_result_mut(py, |ax| {
            if self.which == "x" {
                ax.x_axis_inverted = inverted;
            } else {
                ax.y_axis_inverted = inverted;
            }
        })
    }

    /// mpl Axis.get_label_text（axis.py:1852）：轴标签文本。子集：mpl 返回
    /// Text 对象（常接 .get_text()）；rsplotlib 标签为字符串字段——直接返回
    /// 字符串（Axes.get_xlabel 同款模式，记录）。
    fn get_label_text(&self, py: Python<'_>) -> PyResult<String> {
        self.axes_result(py, |ax| {
            if self.which == "x" {
                ax.xlabel.clone()
            } else {
                ax.ylabel.clone()
            }
        })
    }

    /// mpl Axis.set_label_text（axis.py:2106）：设置轴标签。子集：fontdict 与
    /// 命名 kwargs 支持 fontsize/color/family（mpl 全量传 Text 属性——rsplotlib
    /// 仅接线这三个，其余 kwargs 由 pyo3 签名校验 TypeError——记录）；转发
    /// Axes.set_xlabel/ylabel（None 保持既有值——if-let-Some 模式）。
    #[pyo3(signature = (label, fontdict=None, fontsize=None, color=None, family=None))]
    fn set_label_text(
        &self,
        py: Python<'_>,
        label: String,
        fontdict: Option<Bound<'_, PyAny>>,
        fontsize: Option<f64>,
        color: Option<String>,
        family: Option<String>,
    ) -> PyResult<()> {
        // fontdict 提取（命名 kwargs 优先——mpl 语义）；dict.get 协议
        // （parse_bbox_props 同款——duck typing 避免 PyDict API 差异）
        let mut fd_size: Option<f64> = None;
        let mut fd_color: Option<String> = None;
        let mut fd_family: Option<String> = None;
        if let Some(fd) = &fontdict {
            if let Ok(v) = fd.call_method1("get", ("size",))
                && let Ok(Some(fs)) = v.extract::<Option<f64>>()
            {
                fd_size = Some(fs);
            }
            if fd_size.is_none()
                && let Ok(v) = fd.call_method1("get", ("fontsize",))
                && let Ok(Some(fs)) = v.extract::<Option<f64>>()
            {
                fd_size = Some(fs);
            }
            if let Ok(v) = fd.call_method1("get", ("color",))
                && let Ok(Some(c)) = v.extract::<Option<String>>()
            {
                fd_color = Some(c);
            }
            if let Ok(v) = fd.call_method1("get", ("family",))
                && let Ok(Some(fm)) = v.extract::<Option<String>>()
            {
                fd_family = Some(fm);
            }
        }
        let fontsize = fontsize.or(fd_size);
        let color = color.or(fd_color);
        let family = family.or(fd_family);
        self.axes_result_mut(py, move |ax| {
            if self.which == "x" {
                let _ = ax.set_xlabel(py, label, color, fontsize, family, None, None, None, None);
            } else {
                let _ = ax.set_ylabel(py, label, color, fontsize, family, None, None, None, None);
            }
        })
    }

    /// mpl Axis.set_minor_formatter（axis.py:2160）：存储 minor formatter。
    /// 子集：rsplotlib 不渲染 minor 刻度标签（mpl 默认亦隐藏）——set/get
    /// 往返可用（内省可用），无渲染效果（记录）。
    fn set_minor_formatter(&self, py: Python<'_>, formatter: &Bound<'_, PyAny>) -> PyResult<()> {
        self.axes_result_mut(py, |ax| {
            if self.which == "x" {
                ax.xaxis_minor_formatter = Some(formatter.clone().unbind());
            } else {
                ax.yaxis_minor_formatter = Some(formatter.clone().unbind());
            }
        })
    }

    /// mpl Axis.get_minor_formatter（axis.py:1868）：返回存储的 minor formatter
    /// （未设置 → None——mpl 返回默认 formatter 对象；rsplotlib 子集 None 语义，记录）。
    fn get_minor_formatter<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyAny>>> {
        self.axes_result(py, |ax| {
            let stored = if self.which == "x" {
                ax.xaxis_minor_formatter.as_ref()
            } else {
                ax.yaxis_minor_formatter.as_ref()
            };
            stored.map(|f| f.bind(py).clone())
        })
    }

    /// mpl Axis.get_majorticklocs（axis.py:1751）：主刻度位置。子集：不含
    /// 像素稀释（渲染期优化；mpl locator 层同样不稀释——记录）。
    fn get_majorticklocs(&self, py: Python<'_>) -> PyResult<Vec<f64>> {
        self.majorticklocs(py).ok_or_else(parent_err)
    }

    /// mpl Axis.get_minorticklocs（axis.py:1755）：minor 刻度位置——minor
    /// locator 反射优先；否则主刻度四等分。
    fn get_minorticklocs(&self, py: Python<'_>) -> PyResult<Vec<f64>> {
        self.minorticklocs(py).ok_or_else(parent_err)
    }

    /// mpl Axis.get_ticklocs（axis.py:1773，keyword-only minor）：主/minor
    /// 刻度位置。
    #[pyo3(signature = (*, minor=false))]
    fn get_ticklocs(&self, py: Python<'_>, minor: bool) -> PyResult<Vec<f64>> {
        if minor {
            self.get_minorticklocs(py)
        } else {
            self.get_majorticklocs(py)
        }
    }

    /// mpl Axis.get_majorticklabels（axis.py:1616）：主刻度标签字符串。子集：
    /// mpl 返回 Text 对象列表（常接 set_*）；rsplotlib 返回字符串列表（与
    /// get_label_text 同款模式，记录）。优先级镜像手动绘制路径：formatter
    /// 反射 > 非线性尺度格式 > 类别位置匹配 > 尺度格式。
    fn get_majorticklabels(&self, py: Python<'_>) -> PyResult<Vec<String>> {
        let locs = self.get_majorticklocs(py)?;
        self.ticklabel_strings(py, &locs).ok_or_else(parent_err)
    }

    /// mpl Axis.get_minorticklabels（axis.py:1635）：minor 刻度标签字符串——
    /// rsplotlib 不渲染 minor 标签（mpl 默认亦隐藏），返回与 major 同规则的
    /// 格式化字符串（记录）。
    fn get_minorticklabels(&self, py: Python<'_>) -> PyResult<Vec<String>> {
        let locs = self.get_minorticklocs(py)?;
        self.ticklabel_strings(py, &locs).ok_or_else(parent_err)
    }

    /// mpl Axis.get_ticklabels（axis.py:1654）：主/minor 刻度标签字符串。
    /// which 参数接受不生效（rsplotlib 无 which 区分——记录）。返回字符串
    /// 列表（非 Text 对象——子集记录）。
    #[pyo3(signature = (minor=false, which=None))]
    fn get_ticklabels(
        &self,
        py: Python<'_>,
        minor: bool,
        which: Option<String>,
    ) -> PyResult<Vec<String>> {
        let _ = which; // 接受不生效（见 doc）
        if minor {
            self.get_minorticklabels(py)
        } else {
            self.get_majorticklabels(py)
        }
    }

    /// mpl Axis.set_ticklabels（axis.py:2257）：设置刻度标签文本。子集：
    /// minor → NotImplementedError（rsplotlib 不渲染 minor 标签）；fontdict/
    /// kwargs Text 属性未接线（mpl 全量传递；rsplotlib 刻度标签随 per-axis
    /// tick_labelsize——记录）。渲染依赖刻度位置：固定刻度（xticks）按位置
    /// 匹配，无固定刻度与自动刻度按序对齐（mpl 语义——第三批修复，见渲染
    /// xtick_label_map）。
    #[pyo3(signature = (labels, *, minor=false))]
    fn set_ticklabels(&self, py: Python<'_>, labels: Vec<String>, minor: bool) -> PyResult<()> {
        if minor {
            return Err(PyNotImplementedError::new_err(
                "rsplotlib 不支持 minor 刻度标签（minor tick labels not rendered）",
            ));
        }
        self.axes_result_mut(py, move |ax| {
            if self.which == "x" {
                ax.xtick_labels = Some(labels);
            } else {
                ax.ytick_labels = Some(labels);
            }
        })
    }

    /// mpl Axis.set_ticks（axis.py:2414）：设置刻度位置（及可选标签）。子集：
    /// minor → NotImplementedError（自动 minor 刻度由 locator/四等分决定，
    /// 无显式位置——记录）；kwargs 未接线。转发 Axes.xticks/yticks。
    #[pyo3(signature = (ticks, labels=None, *, minor=false))]
    fn set_ticks(
        &self,
        py: Python<'_>,
        ticks: Vec<f64>,
        labels: Option<Vec<String>>,
        minor: bool,
    ) -> PyResult<()> {
        if minor {
            return Err(PyNotImplementedError::new_err(
                "rsplotlib 不支持显式 minor 刻度位置（自动 minor 由 minor locator/四等分决定）",
            ));
        }
        self.axes_result_mut(py, move |ax| {
            if self.which == "x" {
                ax.xticks(Some(ticks), labels, None, None);
            } else {
                ax.yticks(Some(ticks), labels, None, None);
            }
        })
    }

    /// mpl Axis.set_tick_params（axis.py:1072）：刻度参数样式。子集映射：
    /// pad→labelpad、labelsize→tick_labelsize、rotation→per-axis 旋转、
    /// color/colors→刻度线色+标签色（mpl color 语义两可——belt-and-suspenders
    /// 同时设）、labelcolor→标签色；which/reset 支持（reset 恢复样式字段与
    /// 可见性标志为默认——tick_labelsize 为共享字段，reset 影响双轴——记录）。
    /// 其余 mpl 键（direction/length/width/tick1On…）无 rsplotlib 对应字段 →
    /// pyo3 签名 TypeError（显式——P0-10 先例一致）。
    #[pyo3(signature = (which="major", reset=false, *, pad=None, labelsize=None, rotation=None, color=None, colors=None, labelcolor=None))]
    #[allow(clippy::too_many_arguments)]
    fn set_tick_params(
        &self,
        py: Python<'_>,
        which: &str,
        reset: bool,
        pad: Option<f64>,
        labelsize: Option<f64>,
        rotation: Option<f64>,
        color: Option<String>,
        colors: Option<String>,
        labelcolor: Option<String>,
    ) -> PyResult<()> {
        // mpl 别名：显式名优先（P0-7 _hlines_style_kwargs 同款模式）
        let color_eff = color.or(colors);
        // color/colors → 刻度线色；标签色 = labelcolor ?? color（两可语义
        // 兜底：同时设置）
        let label_color_eff = labelcolor.clone().or_else(|| color_eff.clone());
        self.axes_result_mut(py, move |ax| {
            if reset {
                // 样式字段恢复默认（tick_labelsize 共享——影响双轴，子集记录）
                ax.tick_labelsize = crate::figure::axes::DEFAULT_FONT_SCALE * 10.0;
                ax.x_tick_rotation = None;
                ax.y_tick_rotation = None;
                ax.x_tick_labelpad = None;
                ax.y_tick_labelpad = None;
                ax.x_tick_color = None;
                ax.y_tick_color = None;
                ax.x_tick_labelcolor = None;
                ax.y_tick_labelcolor = None;
                ax.tick_bottom = true;
                ax.tick_top = true;
                ax.tick_left = true;
                ax.tick_right = true;
                ax.label_bottom = true;
                ax.label_top = true;
                ax.label_left = true;
                ax.label_right = true;
            }
            ax.tick_params(
                self.which.as_str(),
                labelsize,
                rotation,
                pad,             // mpl pad → labelpad
                color_eff,       // 刻度线色
                label_color_eff, // 标签色
                None,
                None,
                None,
                None, // bottom/top/left/right
                None,
                None,
                None,
                None, // labelbottom/labeltop/labelleft/labelright
                which,
            );
        })
    }

    /// mpl Axis.get_tick_params（axis.py:1117）：当前刻度参数 dict。子集：仅
    /// 返回 rsplotlib 接线的样式字段（labelsize/rotation/pad/color/labelcolor
    /// ——None 字段省略）；which 参数接受不生效（tick_labelsize 共享——记录）。
    #[pyo3(signature = (which="major"))]
    fn get_tick_params<'py>(&self, py: Python<'py>, which: &str) -> PyResult<Bound<'py, PyDict>> {
        let _ = which; // 接受不生效（见 doc）
        self.axes_result(py, |ax| {
            let is_x = self.which == "x";
            let dict = PyDict::new(py);
            // 样式字段（None 字段省略——子集记录）
            let _ = dict.set_item("labelsize", ax.tick_labelsize);
            let rot = if is_x {
                ax.x_tick_rotation
            } else {
                ax.y_tick_rotation
            };
            if let Some(r) = rot {
                let _ = dict.set_item("rotation", r);
            }
            let pad = if is_x {
                ax.x_tick_labelpad
            } else {
                ax.y_tick_labelpad
            };
            if let Some(p) = pad {
                let _ = dict.set_item("pad", p);
            }
            let c = if is_x {
                ax.x_tick_color.as_ref()
            } else {
                ax.y_tick_color.as_ref()
            };
            if let Some(cv) = c {
                let _ = dict.set_item("color", cv);
            }
            let lc = if is_x {
                ax.x_tick_labelcolor.as_ref()
            } else {
                ax.y_tick_labelcolor.as_ref()
            };
            if let Some(lcv) = lc {
                let _ = dict.set_item("labelcolor", lcv);
            }
            dict
        })
    }
}

/// 缺 parent Axes 的统一错误（内部不变量违规——ax.xaxis/ax.yaxis 恒携带
/// parent；防御分支）。
fn parent_err() -> PyErr {
    PyRuntimeError::new_err("Axis has no parent Axes (internal invariant violation)")
}

/// 纯 Rust 辅助方法（不在 #[pymethods] 内——不暴露给 Python）。
/// 所有状态经 parent Axes（ax.xaxis 每次访问新建实例——本对象字段为
/// 瞬态，以父侧为准）。
impl Axis {
    /// 父 Axes 共享不可变借用（无 parent/转换失败 → None）——T 须为
    /// 拥有类型（借用随闭包结束释放）。
    fn with_axes<T>(&self, py: Python<'_>, f: impl FnOnce(&Axes) -> T) -> Option<T> {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let ax = ax_bound.borrow();
            return Some(f(&ax));
        }
        None
    }

    /// 父 Axes 共享可变借用（同 with_axes 约束）。
    fn with_axes_mut<T>(&self, py: Python<'_>, f: impl FnOnce(&mut Axes) -> T) -> Option<T> {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            return Some(f(&mut ax));
        }
        None
    }

    /// with_axes + 统一父错误。
    fn axes_result<T>(&self, py: Python<'_>, f: impl FnOnce(&Axes) -> T) -> PyResult<T> {
        self.with_axes(py, f).ok_or_else(parent_err)
    }

    /// with_axes_mut + 统一父错误。
    fn axes_result_mut<T>(&self, py: Python<'_>, f: impl FnOnce(&mut Axes) -> T) -> PyResult<T> {
        self.with_axes_mut(py, f).ok_or_else(parent_err)
    }

    /// 主刻度位置（compute_ticks 主路径紧凑镜像：locator > xticks_val >
    /// nice_ticks）。子集：不含像素稀释 thin_x_ticks（渲染期优化；mpl
    /// get_majorticklocs 在 locator 层同样不稀释——近 mpl 语义，记录）。
    fn majorticklocs(&self, py: Python<'_>) -> Option<Vec<f64>> {
        self.with_axes(py, |ax| {
            let ((x_min, x_max), (y_min, y_max)) = ax.compute_bounds();
            let is_x = self.which == "x";
            let (lo, hi) = if is_x { (x_min, x_max) } else { (y_min, y_max) };
            let locator = if is_x {
                ax.xaxis_major_locator.as_ref()
            } else {
                ax.yaxis_major_locator.as_ref()
            };
            locator
                .and_then(|l| {
                    l.bind(py)
                        .call_method1("tick_values", (lo, hi))
                        .ok()
                        .and_then(|r| r.extract::<Vec<f64>>().ok())
                })
                .or_else(|| {
                    if is_x {
                        ax.xticks_val.clone()
                    } else {
                        ax.yticks_val.clone()
                    }
                })
                .unwrap_or_else(|| crate::figure::axes_mesh::nice_ticks(lo, hi))
        })
    }

    /// minor 刻度位置：minor locator 反射优先（未设/解析失败/空结果回退
    /// 等分）；否则主刻度四等分（rsplotlib auto-minor = 4 等分——与 mpl
    /// AutoMinorLocator 默认语义一致）。
    fn minorticklocs(&self, py: Python<'_>) -> Option<Vec<f64>> {
        let locator_locs = self
            .with_axes(py, |ax| {
                let ((x_min, x_max), (y_min, y_max)) = ax.compute_bounds();
                let is_x = self.which == "x";
                let (lo, hi) = if is_x { (x_min, x_max) } else { (y_min, y_max) };
                let locator = if is_x {
                    ax.xaxis_minor_locator.as_ref()
                } else {
                    ax.yaxis_minor_locator.as_ref()
                };
                locator
                    .and_then(|l| {
                        l.bind(py)
                            .call_method1("tick_values", (lo, hi))
                            .ok()
                            .and_then(|r| r.extract::<Vec<f64>>().ok())
                    })
                    .filter(|v| !v.is_empty())
            })
            .flatten();
        if let Some(locs) = locator_locs {
            return Some(locs);
        }
        // 自动：主刻度四等分
        let major = self.majorticklocs(py)?;
        let mut out = Vec::with_capacity(major.len().saturating_sub(1) * 3);
        for w in major.windows(2) {
            for i in 1..4 {
                out.push(w[0] + (w[1] - w[0]) * f64::from(i) / 4.0);
            }
        }
        Some(out)
    }

    /// 刻度标签字符串镜像（手动绘制路径 axes.rs 优先级）：formatter 反射 >
    /// 非线性尺度格式 > 类别位置匹配（容差 1e-6）> 尺度格式。子集：twin/
    /// 隐藏标签走内置路径（类别 > 尺度，无 formatter）——getter 镜像主轴
    /// 路径（记录）。
    fn ticklabel_strings(&self, py: Python<'_>, locs: &[f64]) -> Option<Vec<String>> {
        self.with_axes(py, |ax| {
            let is_x = self.which == "x";
            let scale = if is_x { ax.xscale } else { ax.yscale };
            // 类别标签 map（xticks_val 位置匹配；labels 无 ticks_val → 与
            // locs 按序对齐——渲染第三批新行为镜像）
            let label_map: Vec<(f64, String)> = {
                let ticks = if is_x {
                    ax.xticks_val.as_ref()
                } else {
                    ax.yticks_val.as_ref()
                };
                let labels = if is_x {
                    ax.xtick_labels.as_ref()
                } else {
                    ax.ytick_labels.as_ref()
                };
                match (ticks, labels) {
                    (Some(t), Some(l)) => t.iter().cloned().zip(l.iter().cloned()).collect(),
                    (None, Some(l)) => locs.iter().cloned().zip(l.iter().cloned()).collect(),
                    _ => Vec::new(),
                }
            };
            // major formatter 反射（渲染 format_ticks(list) 批量协议）
            let fmt_labels: Option<Vec<String>> = {
                let fmt = if is_x {
                    ax.xaxis_major_formatter.as_ref()
                } else {
                    ax.yaxis_major_formatter.as_ref()
                };
                fmt.and_then(|f| {
                    let pts = PyList::new(py, locs.iter().copied()).ok()?;
                    f.bind(py)
                        .call_method1("format_ticks", (pts,))
                        .ok()?
                        .extract::<Vec<String>>()
                        .ok()
                })
            };
            // 步长自适应小数位（mpl 对齐——从 locs 序列推导步长）
            let step = crate::figure::axes_mesh::tick_step(locs);
            locs.iter()
                .enumerate()
                .map(|(i, v)| {
                    if let Some(fl) = &fmt_labels {
                        fl.get(i)
                            .cloned()
                            .unwrap_or_else(|| format_tick_value(&scale, *v, step))
                    } else if !scale.is_linear() {
                        format_tick_value(&scale, *v, step)
                    } else if let Some((_, l)) =
                        label_map.iter().find(|(t, _)| (t - *v).abs() < 1e-6)
                    {
                        crate::utils::mathtext::to_plain(l)
                    } else {
                        // Linear 臂 = format_linear_tick_step（scale.rs）
                        format_tick_value(&scale, *v, step)
                    }
                })
                .collect()
        })
    }
}

#[pyclass]
pub struct Patch {
    pub facecolor: String,
    pub edgecolor: String,
    pub parent: Option<Py<PyAny>>,
}

impl Default for Patch {
    fn default() -> Self {
        Self::new()
    }
}

#[pymethods]
impl Patch {
    #[new]
    pub fn new() -> Self {
        Patch {
            facecolor: "white".to_string(),
            edgecolor: "black".to_string(),
            parent: None,
        }
    }

    fn set_facecolor(&mut self, color: &str, py: Python<'_>) {
        self.facecolor = color.to_string();
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            ax.facecolor = color.to_string();
        }
    }

    fn get_facecolor(&self) -> &str {
        &self.facecolor
    }

    fn set_edgecolor(&mut self, color: &str) {
        self.edgecolor = color.to_string();
    }
}

#[pyclass]
pub struct SpineDict {
    pub spines: Vec<Spine>,
    pub parent: Option<Py<PyAny>>,
}

impl Default for SpineDict {
    fn default() -> Self {
        Self::new()
    }
}

#[pymethods]
impl SpineDict {
    #[new]
    pub fn new() -> Self {
        let names = ["top", "bottom", "left", "right"];
        SpineDict {
            spines: names
                .iter()
                .map(|n| Spine {
                    name: n.to_string(),
                    visible: true,
                    parent: None,
                })
                .collect(),
            parent: None,
        }
    }

    /// 索引取 spine：字符串键返回单个 Spine；切片（如 `ax.spines[:]`）或名称列表返回
    /// 广播代理 SpineProxy，其方法（set_visible/set_color/set_linewidth）作用于所选全部
    /// spine，对齐 matplotlib 的 `SpinesProxy` 行为。
    fn __getitem__(&mut self, py: Python<'_>, key: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        if let Ok(name) = key.extract::<String>() {
            return match self.spines.iter().position(|s| s.name == name) {
                Some(i) => {
                    let mut spine = self.spines[i].clone();
                    spine.parent = self.parent.as_ref().map(|p| p.clone_ref(py));
                    Ok(Py::new(py, spine)?.into_any())
                }
                None => Err(PyKeyError::new_err(name)),
            };
        }
        let names: Vec<String> = if key.is_instance_of::<PySlice>() {
            self.spines.iter().map(|s| s.name.clone()).collect()
        } else if let Ok(list) = key.extract::<Vec<String>>() {
            list
        } else {
            return Err(PyTypeError::new_err(
                "spines index must be a str, slice, or list of str",
            ));
        };
        let proxy = SpineProxy {
            names,
            parent: self.parent.as_ref().map(|p| p.clone_ref(py)),
        };
        Ok(Py::new(py, proxy)?.into_any())
    }

    fn items(&self, _py: Python<'_>) -> Vec<(String, Spine)> {
        self.spines
            .iter()
            .map(|s| (s.name.clone(), s.clone()))
            .collect()
    }
}

#[pyclass]
pub struct Spine {
    pub name: String,
    pub visible: bool,
    pub parent: Option<Py<PyAny>>,
}

impl Clone for Spine {
    fn clone(&self) -> Self {
        Spine {
            name: self.name.clone(),
            visible: self.visible,
            parent: None,
        }
    }
}

#[pymethods]
impl Spine {
    fn set_visible(&mut self, visible: bool, py: Python<'_>) {
        self.visible = visible;
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            match self.name.as_str() {
                "top" => ax.spine_top = visible,
                "bottom" => ax.spine_bottom = visible,
                "left" => ax.spine_left = visible,
                "right" => ax.spine_right = visible,
                _ => {}
            }
        }
    }

    fn get_visible(&self) -> bool {
        self.visible
    }

    fn get_color(&self) -> String {
        "black".to_string()
    }

    fn set_color(&mut self, color: &str, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            ax.spine_color = color.to_string();
        }
    }

    fn set_linewidth(&mut self, lw: f64, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            ax.spine_linewidth = lw;
        }
    }
}

/// `ax.spines[:]` / `ax.spines[['left', 'bottom']]` 返回的广播代理：方法调用作用于
/// 选中的全部 spine（matplotlib 中为 `SpinesProxy`）。
#[pyclass]
pub struct SpineProxy {
    pub names: Vec<String>,
    pub parent: Option<Py<PyAny>>,
}

#[pymethods]
impl SpineProxy {
    fn set_visible(&self, visible: bool, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            for name in &self.names {
                match name.as_str() {
                    "top" => ax.spine_top = visible,
                    "bottom" => ax.spine_bottom = visible,
                    "left" => ax.spine_left = visible,
                    "right" => ax.spine_right = visible,
                    _ => {}
                }
            }
        }
    }

    fn set_color(&self, color: &str, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            ax.spine_color = color.to_string();
        }
    }

    fn set_linewidth(&self, lw: f64, py: Python<'_>) {
        if let Some(parent) = &self.parent
            && let Ok(ax_bound) = parent.bind(py).cast::<Axes>()
        {
            let mut ax = ax_bound.borrow_mut();
            ax.spine_linewidth = lw;
        }
    }
}
