//! 轴尺度变换（P0-14，2026-12-05）：linear/log/symlog 统一入口。
//!
//! 此前 xscale/yscale 为 String 字段 + 各消费方自行推导 xlog/ylog bool，
//! 变换散落在多处 log10 特判里，symlog 被静默当作 linear（数据映射错误）。
//! 现在 AxisScale 枚举为单一事实来源：forward/inverse/format_tick_value
//! 供 render/bounds/legend/刻度标签共用。
//!
//! mpl 参考：scale.py SymmetricalLogTransform（492-520 分段连续变换）、
//! SymmetricalLogScale 默认 base=10, linthresh=2, linscale=1（610-613）。
//!
//! 子集限制：asinh/logit/logistic 尺度未实现；刻度 v1 为变换空间
//! nice_ticks + inverse 标签（mpl 精确 SymmetricalLogLocator 数据空间算法
//! 见 docs/API_GAP_ANALYSIS.md 阶段 2）。

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;

/// 轴尺度（mpl 尺度名：linear/log/symlog）
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum AxisScale {
    Linear,
    /// 以 base 为底对数（mpl LogTransform(base)：transform = log_b(v)，base 参与
    /// 数据变换——scale.py:334-341；v<=0 → -inf 掩码语义保持）。默认 base=10
    /// 与原 log10 行为位级一致。
    Log {
        base: f64,
    },
    /// 对称对数：|v|<=linthresh 线性区，之外对称对数。
    /// 参数默认 mpl SymmetricalLogScale（base=10, linthresh=2, linscale=1）。
    SymLog {
        base: f64,
        linthresh: f64,
        linscale: f64,
    },
    /// 反双曲正弦（mpl AsinhScale，scale.py:559-580）：forward = asinh(v/scale)，
    /// 负值/零天然可表示；scale 参数默认 1.0。2026-12-31 扩展（scale-logit/
    /// scales-* 系列实证 'asinh' 需求）。
    Asinh {
        scale: f64,
    },
    /// 对数几率（mpl LogisticTransform，scale.py:583-620）：forward = logit(v) =
    /// ln(v/(1-v)，定义域 (0,1) 开区间；越界 → ±inf 掩码语义与 Log 同款）。
    /// scale 参数默认 1.0（mpl LogisticScale）。2026-12-31 扩展（scale-logit.py
    /// 实证 set_xscale("logit")）。
    Logit {
        scale: f64,
    },
}

impl AxisScale {
    /// mpl 尺度名（get_xscale/get_yscale 返回值）
    pub fn name(&self) -> &'static str {
        match self {
            AxisScale::Linear => "linear",
            AxisScale::Log { .. } => "log",
            AxisScale::SymLog { .. } => "symlog",
            AxisScale::Asinh { .. } => "asinh",
            AxisScale::Logit { .. } => "logit",
        }
    }

    pub fn is_linear(&self) -> bool {
        matches!(self, AxisScale::Linear)
    }

    /// 数据 → 变换空间（图表坐标）。
    ///
    /// - Log：v<=0 → NEG_INFINITY（原行为；下游跳过非有限值）
    /// - SymLog：mpl scale.py:507-520 原文分段连续变换——0/负值天然可表示
    ///   （symlog 的意义所在）；非有限值透传。
    pub fn forward(&self, v: f64) -> f64 {
        match self {
            AxisScale::Linear => v,
            AxisScale::Log { base } => {
                if v > 0.0 {
                    // mpl LogTransform._log_funcs 快路径（scale.py:337-341）：
                    // base 2/10 用专用函数，其余 ln(v)/ln(base)；base=10 与
                    // 原 log10 行为位级一致。
                    if *base == 10.0 {
                        v.log10()
                    } else if *base == 2.0 {
                        v.log2()
                    } else {
                        v.ln() / base.ln()
                    }
                } else {
                    f64::NEG_INFINITY
                }
            }
            AxisScale::SymLog {
                base,
                linthresh,
                linscale,
            } => {
                if !v.is_finite() {
                    return v;
                }
                let linscale_adj = linscale / (1.0 - 1.0 / base);
                let abs_a = v.abs();
                if abs_a <= *linthresh {
                    // 线性区：恒等 × linscale_adj
                    v * linscale_adj
                } else {
                    // 对数区：sign(v)*linthresh*(linscale_adj - log_b(linthresh) + log_b(|v|)
                    let ln_base = base.ln();
                    v.signum()
                        * linthresh
                        * (linscale_adj - linthresh.ln() / ln_base + abs_a.ln() / ln_base)
                }
            }
            AxisScale::Asinh { scale } => {
                // mpl AsinhTransform.forward（scale.py:566-570）：asinh(v/scale)。
                // std f64 无 asinh 内建——asinh(x) = ln(x + sqrt(x²+1))。
                if !v.is_finite() {
                    return v;
                }
                let x = v / scale;
                (x + (x * x + 1.0).sqrt()).ln()
            }
            AxisScale::Logit { scale } => {
                // mpl LogisticTransform.forward（scale.py:596-604）：
                // scale * logit(v/scale)，logit(p) = ln(p/(1-p)，定义域 (0,1)。
                // v<=0 → NEG_INFINITY / v>=1 → INFINITY（与 Log 的 v<=0 掩码
                // 语义同款——下游跳过非有限值）。
                if !v.is_finite() {
                    return v;
                }
                let x = v / scale;
                if x <= 0.0 || x >= 1.0 {
                    if x <= 0.0 {
                        f64::NEG_INFINITY
                    } else {
                        f64::INFINITY
                    }
                } else {
                    scale * (x.ln() - (1.0 - x).ln())
                }
            }
        }
    }

    /// 变换空间 → 数据（刻度标签等逆映射）。
    ///
    /// SymLog 按符号分段逆映射，边界 |t| = linthresh*linscale_adj 处连续。
    pub fn inverse(&self, t: f64) -> f64 {
        match self {
            AxisScale::Linear => t,
            // mpl InvertedLogTransform._exp_funcs 快路径（scale.py:371-375）；
            // base=10 与原 10^t 行为位级一致。
            AxisScale::Log { base } => {
                if *base == 10.0 {
                    10.0f64.powf(t)
                } else if *base == 2.0 {
                    t.exp2()
                } else {
                    base.powf(t)
                }
            }
            AxisScale::SymLog {
                base,
                linthresh,
                linscale,
            } => {
                if !t.is_finite() {
                    return t;
                }
                let linscale_adj = linscale / (1.0 - 1.0 / base);
                if t.abs() <= linthresh * linscale_adj {
                    t / linscale_adj
                } else {
                    let ln_base = base.ln();
                    let s = t.signum();
                    // 由 t = s*linthresh*(linscale_adj - log_b(linthresh) + log_b(|v|)：
                    // log_b(|v|) = t/(s*linthresh) - linscale_adj + log_b(linthresh)
                    let m = t / (s * linthresh) - linscale_adj + linthresh.ln() / ln_base;
                    s * base.powf(m)
                }
            }
            AxisScale::Asinh { scale } => {
                // mpl AsinhTransform.inverse（scale.py:572-575）：sinh(t)*scale。
                // sinh(x) = (eˣ - e⁻ˣ)/2。
                (t.exp() - (-t).exp()) / 2.0 * scale
            }
            AxisScale::Logit { scale } => {
                // mpl LogisticTransform.inverse（scale.py:606-612）：
                // scale * expit(t/scale)，expit(x) = 1/(1+e⁻ˣ)（值域 (0,1)
                // 开区间——与 forward 定义域互逆）。
                scale / (1.0 + (-t / scale).exp())
            }
        }
    }
}

/// 刻度标签格式化（render/legend 测量/figure 标签站点共用）：
/// Linear → format_linear_tick_step（步长自适应小数位——mpl 对齐）；
/// Log → 10 的整数幂 Unicode 上标幂标签（"10⁻³"——mpl mathtext 幂的视觉等价
/// 子集；非整幂回退科学计数）；SymLog → inverse(v) 后线性格式（v1 近似）。
///
/// `step` 为刻度步长（None = 无步长上下文回退默认 2 位去尾零）。
pub fn format_tick_value(scale: &AxisScale, v: f64, step: Option<f64>) -> String {
    match scale {
        AxisScale::Linear => crate::figure::axes_mesh::format_linear_tick_step(v, step),
        AxisScale::Log { .. } => {
            let raw = scale.inverse(v);
            crate::figure::axes_mesh::format_log_tick(raw)
        }
        AxisScale::SymLog { .. } => {
            crate::figure::axes_mesh::format_linear_tick_step(scale.inverse(v), step)
        }
        AxisScale::Asinh { .. } | AxisScale::Logit { .. } => {
            // v1 近似：inverse(v) 后线性格式（mpl 精确 AsinhLocator/
            // LogitLocator 数据空间算法见 docs/API_GAP_ANALYSIS.md 阶段 2）
            crate::figure::axes_mesh::format_linear_tick_step(scale.inverse(v), step)
        }
    }
}

/// 解析尺度名 + 尺度参数（set_xscale/set_yscale/plt.xscale/semilogx 族入口）。
///
/// 未知尺度 → ValueError（mpl 行为；此前静默存字符串当 linear）。
/// symlog 校验与报错文案同 mpl SymmetricalLogTransform.__init__（scale.py:497-502）；
/// log 的 base 校验同 LogTransform.__init__（scale.py:323-324，base 参与数据
/// 变换 log_b，默认 10；linthresh/linscale 为 symlog 专属 → TypeError）。
/// 默认 base=10, linthresh=2, linscale=1（mpl SymmetricalLogScale，scale.py:613）。
pub fn parse_axis_scale(
    name: &str,
    linthresh: Option<f64>,
    base: Option<f64>,
    linscale: Option<f64>,
) -> PyResult<AxisScale> {
    match name.trim().to_ascii_lowercase().as_str() {
        "linear" => {
            // mpl LinearScale 不收任何参数（任何 kwarg → TypeError）；
            // 此前静默忽略，现显式报错（不静默 no-op）。
            if base.is_some() || linthresh.is_some() || linscale.is_some() {
                return Err(PyTypeError::new_err(
                    "scale kwargs (base/linthresh/linscale) are not supported by the 'linear' scale",
                ));
            }
            Ok(AxisScale::Linear)
        }
        "log" => {
            // mpl LogTransform.__init__（scale.py:323-324）base 校验；
            // base 参与数据变换（log_b），默认 10。
            let base_v = base.unwrap_or(10.0);
            if base_v <= 0.0 || base_v == 1.0 {
                return Err(PyValueError::new_err("The log base cannot be <= 0 or == 1"));
            }
            if linthresh.is_some() || linscale.is_some() {
                return Err(PyTypeError::new_err(
                    "'linthresh'/'linscale' are only supported by the 'symlog' scale",
                ));
            }
            Ok(AxisScale::Log { base: base_v })
        }
        "symlog" => {
            let base_v = base.unwrap_or(10.0);
            let linthresh_v = linthresh.unwrap_or(2.0);
            let linscale_v = linscale.unwrap_or(1.0);
            if base_v <= 1.0 {
                return Err(PyValueError::new_err("'base' must be larger than 1"));
            }
            if linthresh_v <= 0.0 {
                return Err(PyValueError::new_err("'linthresh' must be positive"));
            }
            if linscale_v <= 0.0 {
                return Err(PyValueError::new_err("'linscale' must be positive"));
            }
            Ok(AxisScale::SymLog {
                base: base_v,
                linthresh: linthresh_v,
                linscale: linscale_v,
            })
        }
        "asinh" => {
            // mpl AsinhScale（scale.py:559-563）：scale 参数默认 1.0；
            // linthresh/linscale 为 logit/symlog 专属 → TypeError。
            // parse_axis_scale 无形参 scale（签名 4 参保持兼容）；mpl
            // AsinhScale 的单标量参数经 base 通道透传（与 log 的 base 位同款）。
            let scale_v = base.unwrap_or(1.0);
            if linthresh.is_some() || linscale.is_some() {
                return Err(PyTypeError::new_err(
                    "'linthresh'/'linscale' are not supported by the 'asinh' scale",
                ));
            }
            Ok(AxisScale::Asinh { scale: scale_v })
        }
        "logit" => {
            // mpl LogisticScale（scale.py:583-587）：scale 参数默认 1.0；
            // linthresh 为 symlog 专属 → TypeError。base 未被 mpl 接受 → 忽略透传。
            // 同 asinh：单标量参数经 base 通道透传（mpl LogisticScale）。
            let scale_v = base.unwrap_or(1.0);
            if linthresh.is_some() {
                return Err(PyTypeError::new_err(
                    "'linthresh' is not supported by the 'logit' scale",
                ));
            }
            Ok(AxisScale::Logit { scale: scale_v })
        }
        _ => Err(PyValueError::new_err(format!(
            "Unrecognized scale '{}'; supported: linear/log/symlog/asinh/logit",
            name
        ))),
    }
}
