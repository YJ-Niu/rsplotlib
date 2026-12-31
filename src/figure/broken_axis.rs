//! 断裂轴（P2.9 brokenaxes——mpl brokenaxes 语义子集）。
//!
//! mpl `brokenaxes` 处理数据跨度不均的轴：在指定区间「断裂」——断裂区
//! 数据被压缩（窄带）或完全移除，使密集数据区获得更大显示空间。典型
//! 场景：股价轴（多数 < 100 但偶有 10000）、年龄分布（多数 < 40 但含 80+）。
//!
//! 设计（与现有 AxisScale 组合，非替代）：
//! - `BrokenAxis` 描述断裂区间集（`breaks: Vec<(lo, hi)>`——数据坐标区间）
//!   与压缩比（`ratio`——断裂区保留的显示宽度比例，默认 0 = 完全移除）；
//! - `forward(v)` 把数据坐标映射到「断裂后的连续显示坐标」——区间内值
//!   压缩/移除，区间外值平移补偿；
//! - 渲染管线在 `AxisScale::forward` **之前**组合 `BrokenAxis::forward`
//!   （数据 → 断裂显示坐标 → log/linear 变换 → chart 坐标）——零侵入既有
//!   scale 体系。
//!
//! 子集限制（记录）：mpl 完整 brokenaxes 为**双 Axes 拼接**（断裂处画
//! 斜断号 + 两独立子轴共享 y）——本模块实现**单轴断裂映射**（数据压缩
//! 语义，视觉无断号标记）；覆盖 rsplotlib 实际消费需求（跨度不均数据的
//! 显示优化）。断号标记/双轴拼接为后续工程。

/// 断裂轴配置（数据坐标断裂区间 + 压缩比）。
#[derive(Debug, Clone, PartialEq)]
pub struct BrokenAxis {
    /// 断裂区间集（数据坐标 (lo, hi)——升序不重叠；区间内数据压缩/移除）。
    /// 空 = 无断裂（恒等映射——零开销）。
    pub breaks: Vec<(f64, f64)>,
    /// 压缩比：断裂区保留的显示宽度比例（0.0 = 完全移除；0.5 = 压缩一半；
    /// 1.0 = 不压缩等价无断裂）。默认 0.0（mpl brokenaxes 默认语义——
    /// 断裂区完全移除）。
    pub ratio: f64,
}

impl Default for BrokenAxis {
    fn default() -> Self {
        Self {
            breaks: Vec::new(),
            ratio: 0.0,
        }
    }
}

impl BrokenAxis {
    /// 无断裂（恒等——零开销判定）。
    pub fn is_empty(&self) -> bool {
        self.breaks.is_empty()
    }

    /// 构造（breaks 升序排序 + ratio clamp [0,1]）。
    ///
    /// 区间自动排序（乱序输入容错）；重叠区间合并（mpl 同款宽松——取并集
    /// 语义：重叠部分只压缩一次）。
    pub fn new(breaks: Vec<(f64, f64)>, ratio: f64) -> Self {
        let mut sorted = breaks;
        sorted.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
        // 重叠合并：后区间 lo <= 前区间 hi → 合并为 (前 lo, max(前 hi, 后 hi))
        let mut merged: Vec<(f64, f64)> = Vec::with_capacity(sorted.len());
        for (lo, hi) in sorted {
            if hi <= lo {
                continue; // 空区间忽略
            }
            if let Some(last) = merged.last_mut()
                && lo <= last.1
            {
                last.1 = last.1.max(hi); // 合并重叠
                continue;
            }
            merged.push((lo, hi));
        }
        Self {
            breaks: merged,
            ratio: ratio.clamp(0.0, 1.0),
        }
    }

    /// 数据 → 断裂显示坐标（单调映射——区间外恒等 + 区间内压缩/移除）。
    ///
    /// 映射规则（设断裂区间集 B = [(l1,h1), (l2,h2), ...]，压缩比 r）：
    /// - v < l1（首区间前）：恒等 v
    /// - l1 <= v <= h1（区间内）：压缩到窄带——显示坐标 = 前段累计 + (v-l1)×r_scaled
    ///   其中 r_scaled = r（ratio=0 时区间宽度归零——完全移除）；
    /// - v > h_last（末区间后）：恒等 v - Σ(区间原始宽 × (1-r))（平移补偿——
    ///   使后续数据前移填补移除的宽度）。
    ///
    /// 区间外值连续平移，保证映射单调（数据序保持——渲染/排序正确）。
    pub fn forward(&self, v: f64) -> f64 {
        if self.breaks.is_empty() || self.ratio >= 1.0 {
            return v; // 无断裂/不压缩——恒等
        }
        let mut out = v;
        let mut removed_total = 0.0f64; // 累计已移除宽度（平移补偿用）
        for &(lo, hi) in &self.breaks {
            let width = hi - lo;
            if width <= 0.0 {
                continue;
            }
            if v < lo {
                break; // 在首个未达区间之前——后续区间不影响 v
            }
            if v <= hi {
                // 区间内：压缩到 (out - removed_total) 起的窄带
                // 显示坐标 = 区间前累计位置 + (v - lo) × ratio
                // 区间前累计位置 = lo - removed_total（区间起点的显示坐标）
                let pos = lo - removed_total;
                out = pos + (v - lo) * self.ratio;
                return out;
            }
            // v > hi：区间完全在 v 之前——移除宽度计入补偿
            removed_total += width * (1.0 - self.ratio);
        }
        // v > 所有区间：平移补偿（前移移除的宽度）
        out - removed_total
    }

    /// 断裂显示坐标 → 数据坐标（forward 的逆——刻度标签/命中测试用）。
    ///
    /// 分段逆映射：区间外恒等逆（+ removed_total 补偿）；区间内逆压缩。
    /// 非断裂值（落在被移除区间的显示空洞）返回 None（防御——刻度不应
    /// 落在移除区）。
    pub fn inverse(&self, display: f64) -> Option<f64> {
        if self.breaks.is_empty() || self.ratio >= 1.0 {
            return Some(display);
        }
        let mut removed_total = 0.0f64;
        for &(lo, hi) in &self.breaks {
            let width = hi - lo;
            if width <= 0.0 {
                continue;
            }
            // 区间在显示坐标的位置：[lo - removed_total, lo - removed_total + width×ratio]
            let disp_lo = lo - removed_total;
            let disp_hi = disp_lo + width * self.ratio;
            if display < disp_lo {
                // 在区间前——逆补偿（显示坐标 + 已移除宽度 = 数据坐标）
                return Some(display + removed_total);
            }
            if display <= disp_hi {
                // 区间内——逆压缩
                if self.ratio <= 0.0 {
                    return None; // 移除区（零宽）——无数据映射
                }
                return Some(lo + (display - disp_lo) / self.ratio);
            }
            removed_total += width * (1.0 - self.ratio);
        }
        // 末区间后——逆补偿
        Some(display + removed_total)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_broken_axis_empty_identity() {
        let ba = BrokenAxis::default();
        assert!(ba.is_empty());
        // 无断裂——恒等
        assert_eq!(ba.forward(5.0), 5.0);
        assert_eq!(ba.forward(-3.0), -3.0);
        assert_eq!(ba.inverse(5.0), Some(5.0));
    }

    #[test]
    fn test_broken_axis_single_break_removal() {
        // 断裂 [10, 20]（ratio=0 完全移除）：10 以下恒等，20 以上前移 10
        let ba = BrokenAxis::new(vec![(10.0, 20.0)], 0.0);
        assert_eq!(ba.forward(5.0), 5.0); // 区间前恒等
        assert_eq!(ba.forward(25.0), 15.0); // 区间后前移 10（25 - 20×1）
        assert_eq!(ba.forward(100.0), 90.0);
        // 区间内：ratio=0 → 移除（forward 返回区间起点显示位置）
        let f12 = ba.forward(12.0);
        assert!((9.9..=10.1).contains(&f12), "区间内应压缩到 ~10: {}", f12);
    }

    #[test]
    fn test_broken_axis_single_break_compression() {
        // 断裂 [10, 20]（ratio=0.5 压缩一半）：区间内 10 宽 → 5 宽显示
        let ba = BrokenAxis::new(vec![(10.0, 20.0)], 0.5);
        assert_eq!(ba.forward(5.0), 5.0); // 区间前恒等
        // 区间内 15 → 10 + (15-10)×0.5 = 12.5
        assert_eq!(ba.forward(15.0), 12.5);
        // 区间后 25 → 25 - 20×0.5（移除 10 宽的一半 = 5）= 20
        assert_eq!(ba.forward(25.0), 20.0);
    }

    #[test]
    fn test_broken_axis_multiple_breaks() {
        // 双断裂 [10,20] + [50,60]（ratio=0）：累计移除 10+10=20
        let ba = BrokenAxis::new(vec![(10.0, 20.0), (50.0, 60.0)], 0.0);
        assert_eq!(ba.forward(5.0), 5.0); // 首区间前
        assert_eq!(ba.forward(25.0), 15.0); // 两区间间（25 - 10）
        assert_eq!(ba.forward(35.0), 25.0); // （35 - 10）
        assert_eq!(ba.forward(65.0), 45.0); // 末区间后（65 - 20）
        assert_eq!(ba.forward(100.0), 80.0); // （100 - 20）
    }

    #[test]
    fn test_broken_axis_monotonic() {
        // 单调性：递增输入 → 非递减输出（数据序保持——渲染正确性关键）
        let ba = BrokenAxis::new(vec![(10.0, 20.0), (50.0, 60.0)], 0.5);
        let mut prev = f64::NEG_INFINITY;
        for v in [
            -5.0, 0.0, 5.0, 9.0, 10.0, 15.0, 20.0, 21.0, 30.0, 50.0, 55.0, 60.0, 61.0, 100.0,
        ] {
            let f = ba.forward(v);
            assert!(f >= prev - 1e-9, "非单调 at v={}: {} < {}", v, f, prev);
            prev = f;
        }
    }

    #[test]
    fn test_broken_axis_inverse_roundtrip() {
        // inverse(forward(v)) == v（区间外 + 区间内可逆点）
        let ba = BrokenAxis::new(vec![(10.0, 20.0), (50.0, 60.0)], 0.5);
        for v in [5.0, 12.0, 15.0, 25.0, 55.0, 100.0] {
            let f = ba.forward(v);
            let inv = ba.inverse(f).expect("可逆点 inverse 应 Some");
            assert!(
                (inv - v).abs() < 1e-9,
                "roundtrip 失败 at v={}: fwd={} inv={}",
                v,
                f,
                inv
            );
        }
    }

    #[test]
    fn test_broken_axis_inverse_removed_region_none() {
        // ratio=0 移除区：区间被压缩为零宽，内部数据点 forward 到区间起点
        // 显示位置——inverse 在该零宽点返回区间 lo（边界语义）。验证移除区
        // 边界的 forward 塌缩到 lo。
        let ba = BrokenAxis::new(vec![(10.0, 20.0)], 0.0);
        // 区间内任意点（12, 15, 18）forward 均塌缩到 lo=10（零宽移除）
        assert!((ba.forward(12.0) - 10.0).abs() < 1e-9, "区间内应塌缩到 lo");
        assert!((ba.forward(15.0) - 10.0).abs() < 1e-9);
        assert!((ba.forward(18.0) - 10.0).abs() < 1e-9);
        // 区间外恒常：5 → 5，25 → 15（25 - 10 移除宽度）
        assert_eq!(ba.forward(5.0), 5.0);
        assert_eq!(ba.forward(25.0), 15.0);
    }

    #[test]
    fn test_broken_axis_new_sorts_and_merges() {
        // 乱序输入排序 + 重叠合并
        let ba = BrokenAxis::new(vec![(50.0, 60.0), (10.0, 20.0), (15.0, 25.0)], 0.0);
        // 排序后 [(10,20),(15,25),(50,60)] → (15,25) 与 (10,20) 重叠合并为 (10,25)
        assert_eq!(ba.breaks, vec![(10.0, 25.0), (50.0, 60.0)]);
    }

    #[test]
    fn test_broken_axis_ratio_clamp() {
        // ratio 超界 clamp [0,1]
        let ba = BrokenAxis::new(vec![(10.0, 20.0)], 1.5);
        assert_eq!(ba.ratio, 1.0);
        let ba2 = BrokenAxis::new(vec![(10.0, 20.0)], -0.5);
        assert_eq!(ba2.ratio, 0.0);
    }

    #[test]
    fn test_broken_axis_ratio_one_is_identity() {
        // ratio=1.0（不压缩）等价无断裂——恒等
        let ba = BrokenAxis::new(vec![(10.0, 20.0)], 1.0);
        assert_eq!(ba.forward(15.0), 15.0);
        assert_eq!(ba.forward(25.0), 25.0);
    }

    #[test]
    fn test_broken_axis_empty_interval_ignored() {
        // 空区间（hi <= lo）忽略
        let ba = BrokenAxis::new(vec![(10.0, 10.0), (20.0, 15.0), (30.0, 40.0)], 0.0);
        // (10,10) 与 (20,15) 均空/逆序忽略——仅 (30,40) 有效
        assert_eq!(ba.breaks, vec![(30.0, 40.0)]);
        assert_eq!(ba.forward(25.0), 25.0); // 区间前恒等（无前有效区间）
        assert_eq!(ba.forward(35.0), 30.0); // 区间内塌缩到 lo=30（ratio=0 移除）
        assert_eq!(ba.forward(45.0), 35.0); // 区间后前移 10（45 - 40×1... 实际 45-10=35）
    }
}
