use pyo3::prelude::*;
use std::collections::HashMap;
use std::sync::{OnceLock, RwLock};

/// 可用样式列表
pub static AVAILABLE_STYLES: &[&str] = &[
    "default",
    "classic",
    "ggplot",
    "seaborn-v0_8",
    "fast",
    "fivethirtyeight",
    "grayscale",
    "dark_background",
    "bmh",
    "tableau-colorblind10",
];

/// Style - 样式管理器
#[pyclass]
#[derive(Clone)]
pub struct Style {
    #[pyo3(get)]
    current: String,
}

#[pymethods]
impl Style {
    #[new]
    fn new() -> Self {
        Style {
            current: "default".to_string(),
        }
    }

    /// 应用样式
    fn use_(&mut self, style_name: &str) {
        self.current = style_name.to_string();
    }

    /// 返回可用样式列表
    fn available(&self) -> Vec<String> {
        AVAILABLE_STYLES.iter().map(|s| s.to_string()).collect()
    }

    fn __repr__(&self) -> String {
        format!("<Style: {}>", self.current)
    }
}

// ==================== P0-7：样式 override 注册表 ====================

/// 样式 override 注册表（P0-7 单一事实来源）：style.use() 从 Python 侧推入
/// 渲染端可消费键子集（字符串化：标量 str()、列表 ',' 连接）。Rust 消费点
/// （Axes::new / Figure::new / pyfuncs::figure / colors 循环 / plot·text 默认）
/// 经下方访问器读取。纯 Rust 静态表——消费点位于渲染路径，无 GIL 依赖。
static STYLE_OVERRIDES: OnceLock<RwLock<HashMap<String, String>>> = OnceLock::new();

fn overrides() -> &'static RwLock<HashMap<String, String>> {
    STYLE_OVERRIDES.get_or_init(|| RwLock::new(HashMap::new()))
}

/// 写锁（毒恢复：临界区极短且仅含无副作用插入，恢复安全）
fn write_lock() -> std::sync::RwLockWriteGuard<'static, HashMap<String, String>> {
    overrides().write().unwrap_or_else(|e| e.into_inner())
}

fn read_lock() -> std::sync::RwLockReadGuard<'static, HashMap<String, String>> {
    overrides().read().unwrap_or_else(|e| e.into_inner())
}

/// 推入 override 表（先清后插——style.use 全量替换语义）。键/值为两个平行
/// 列表（值由 Python 侧字符串化）。
#[pyfunction]
pub fn set_style_overrides(keys: Vec<String>, values: Vec<String>) -> PyResult<()> {
    if keys.len() != values.len() {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "set_style_overrides: keys and values length mismatch",
        ));
    }
    let mut map = write_lock();
    map.clear();
    for (k, v) in keys.into_iter().zip(values) {
        map.insert(k, v);
    }
    Ok(())
}

/// 清空 override 表（style.use('default') revert 语义）
#[pyfunction]
pub fn clear_style_overrides() {
    write_lock().clear();
}

/// 读回当前 override 表（context 管理器保存/恢复用；(键, 值) 元组列表）
#[pyfunction]
pub fn get_style_overrides() -> Vec<(String, String)> {
    read_lock()
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect()
}

/// 读字符串 override（None = 未设置）——各类型访问器的共用基础。
pub fn style_override_str(key: &str) -> Option<String> {
    read_lock().get(key).cloned()
}

/// 读 f64 override（解析失败视同未设置）
pub fn style_override_f64(key: &str) -> Option<f64> {
    style_override_str(key)?.trim().parse::<f64>().ok()
}

/// 读 bool override（'True'/'False'（Python str() 产物）/'1'/'0'，大小写不敏感）
pub fn style_override_bool(key: &str) -> Option<bool> {
    let s = style_override_str(key)?.trim().to_ascii_lowercase();
    match s.as_str() {
        "true" | "1" => Some(true),
        "false" | "0" => Some(false),
        _ => None,
    }
}

/// 读逗号分隔颜色列表 override（axes.prop_cycle 等；空列表 → None）
pub fn style_override_color_list(key: &str) -> Option<Vec<String>> {
    let list: Vec<String> = style_override_str(key)?
        .split(',')
        .map(|t| t.trim().to_string())
        .filter(|t| !t.is_empty())
        .collect();
    if list.is_empty() { None } else { Some(list) }
}

/// 读逗号分隔二元组 override（figure.figsize "w,h"）
pub fn style_override_pair(key: &str) -> Option<(f64, f64)> {
    let s = style_override_str(key)?;
    let mut it = s.split(',').filter_map(|t| t.trim().parse::<f64>().ok());
    Some((it.next()?, it.next()?))
}

/// 注册 style 模块中的类
pub fn register(_py: Python, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Style>()?;
    Ok(())
}
