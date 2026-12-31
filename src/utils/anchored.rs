//! 锚点定位（P2.9 anchored artistry——mpl `OffsetFrom`/`anchored` 语义子集）。
//!
//! mpl `OffsetFrom`（`offsetbox.py`）支持带命名对齐锚点的文本放置：
//! `OffsetFrom(xy, 'left top', 'center center', text, offset_points, ...)`——
//! 把文本框的某个对齐锚点（如 `'center center'`）放置到参考点的某个对齐
//! 锚点（如 `'left top'）上，再加可选像素/点偏移。rsplotlib 的 annotate
//! 此前仅支持 `'offset points'`（纯偏移、无锚点对齐）——本模块补齐
//! **命名锚点对齐**语义。
//!
//! 设计：解析 `textcoords` 字符串为结构化 `AnchoredOffset`，渲染臂的
//! `to_chart` 解析器消费。支持语法（textcoords 字符串）：
//!
//! - `"<ref_anchor> <text_anchor> <dx> <dy>"`——四元组（点单位偏移）：
//!   - `ref_anchor`：参考点（`xy`）的对齐锚点——`'left'`/`'center'`/`'right'`
//!     × `'bottom'`/`'center'`/`'top'`（如 `'left top'`）；
//!   - `text_anchor`：文本框的对齐锚点（同集合——如 `'center center'`）；
//!   - `dx`/`dy`：点单位偏移（可负；默认 0）。
//! - `"<ref_anchor> <text_anchor>"`——二元组（零偏移）。
//! - 单锚点（`'left top'`）→ ref_anchor=text_anchor=该锚点、零偏移。
//!
//! 锚点坐标解析（渲染臂提供文本框/参考点尺寸后）：
//! - ref_anchor 在参考点尺寸内取对齐位置（如 `'left top'` = 参考框左上角）；
//! - text_anchor 在文本框尺寸内取对齐位置；
//! - 文本放置点 = ref_anchor 位置 − text_anchor 位置 + (dx, dy) 点偏移
//!   （使文本框的 text_anchor 锚点对齐到参考点的 ref_anchor 锚点）。
//!
//! 子集限制（记录）：mpl 完整 `OffsetFrom` 支持 `units`（points/pixels/
//! data/dpi 混合）、`ann` 联动、`across`/`across_frac` 跨轴对齐、`borderpad`
//! 内边距、`x/y` 比例缩放——本模块实现核心锚点对齐 + 点偏移（覆盖
//! rsplotlib 实际消费需求：标注框对齐到数据点/图例锚点）。

/// 水平对齐锚点（左/中/右）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HAnchor {
    /// 左（最小 x 侧）。
    Left,
    /// 水平居中。
    Center,
    /// 右（最大 x 侧）。
    Right,
}

impl HAnchor {
    /// 解析水平锚点词（'left'/'center'/'right' + 方向别名）。未知词 → None。
    pub fn parse(word: &str) -> Option<HAnchor> {
        match word.trim().to_ascii_lowercase().as_str() {
            "left" | "west" => Some(HAnchor::Left),
            "center" | "centre" | "middle" => Some(HAnchor::Center),
            "right" | "east" => Some(HAnchor::Right),
            _ => None,
        }
    }

    /// 比例因子（Left/Center/Right → 0/0.5/1——框内水平位置比例）。
    pub fn factor(self) -> f64 {
        match self {
            HAnchor::Left => 0.0,
            HAnchor::Center => 0.5,
            HAnchor::Right => 1.0,
        }
    }
}

/// 垂直对齐锚点（底/中/顶）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VAnchor {
    /// 底（最小 y 侧——y-up 坐标下 Bottom=0）。
    Bottom,
    /// 垂直居中。
    Center,
    /// 顶（最大 y 侧——y-up 坐标下 Top=1）。
    Top,
}

impl VAnchor {
    /// 解析垂直锚点词（'bottom'/'center'/'top' + 方向别名）。未知词 → None。
    pub fn parse(word: &str) -> Option<VAnchor> {
        match word.trim().to_ascii_lowercase().as_str() {
            "bottom" | "south" | "lower" => Some(VAnchor::Bottom),
            "center" | "centre" | "middle" => Some(VAnchor::Center),
            "top" | "north" | "upper" => Some(VAnchor::Top),
            _ => None,
        }
    }

    /// 比例因子（Bottom/Center/Top → 0/0.5/1——框内垂直位置比例，y-up）。
    pub fn factor(self) -> f64 {
        match self {
            VAnchor::Bottom => 0.0,
            VAnchor::Center => 0.5,
            VAnchor::Top => 1.0,
        }
    }
}

/// 解析后的锚点对齐偏移（mpl `OffsetFrom` 语义子集）。
#[derive(Debug, Clone, PartialEq)]
pub struct AnchoredOffset {
    /// 参考点（`xy`）的对齐锚点（水平，默认 Center）。
    pub ref_h: HAnchor,
    /// 参考点的对齐锚点（垂直，默认 Center）。
    pub ref_v: VAnchor,
    /// 文本框的对齐锚点（水平，默认 Center）。
    pub text_h: HAnchor,
    /// 文本框的对齐锚点（垂直，默认 Center）。
    pub text_v: VAnchor,
    /// 点单位 x 偏移（可负）。
    pub dx_pts: f64,
    /// 点单位 y 偏移（可负；渲染臂 y-up 下 +y 向上）。
    pub dy_pts: f64,
}

impl Default for AnchoredOffset {
    fn default() -> Self {
        Self {
            ref_h: HAnchor::Center,
            ref_v: VAnchor::Center,
            text_h: HAnchor::Center,
            text_v: VAnchor::Center,
            dx_pts: 0.0,
            dy_pts: 0.0,
        }
    }
}

impl AnchoredOffset {
    /// 解析 `textcoords` 字符串为锚点对齐偏移。
    ///
    /// 语法（空格分隔 token）：
    /// - 1 token：单锚点（如 `'center'` → ref=text=该锚点；水平/垂直按词类）；
    /// - 2 token：`'<ref_h> <ref_v>'`——参考锚点（水平+垂直），text 默认 Center；
    /// - 3 token：`'<ref_h> <ref_v> <dx>'`——加 x 偏移（y 默认 0）；
    /// - 4 token：`'<ref_h> <ref_v> <text_h> <text_v>'` 或
    ///   `'<ref_h> <ref_v> <dx> <dy>'`——启发式：后两个 token 若均为锚点词
    ///   → text 锚点；否则 → 数值偏移 (dx, dy)。
    ///
    /// 返回 None 表示非锚点语法（调用方走既有 to_chart 路径——'data'/
    /// 'axes fraction'/'offset points' 等）。解析失败（无法识别的 token 组合）
    /// 同样返回 None（宽松——不崩渲染）。
    pub fn parse(textcoords: &str) -> Option<AnchoredOffset> {
        let tokens: Vec<&str> = textcoords.split_whitespace().collect();
        if tokens.is_empty() || tokens.len() > 4 {
            return None;
        }

        // 逐 token 尝试解析为 (水平?, 垂直?) 锚点（单词或两词组合）
        // token 级解析：每个 token 要么是 HAnchor 词、要么是 VAnchor 词、
        // 都不是（数值/未知）→ None。
        let parsed: Vec<Option<(Option<HAnchor>, Option<VAnchor>)>> = tokens
            .iter()
            .map(|t| {
                let h = HAnchor::parse(t);
                let v = VAnchor::parse(t);
                if h.is_some() || v.is_some() {
                    Some((h, v))
                } else {
                    None
                }
            })
            .collect();

        // 全 token 均为锚点词 → 锚点组合（无偏移）
        if parsed.iter().all(|p| p.is_some()) {
            // 收集所有 (h, v) 对——按出现顺序填充 ref_h/ref_v/text_h/text_v
            let mut hs: Vec<HAnchor> = Vec::new();
            let mut vs: Vec<VAnchor> = Vec::new();
            for p in parsed.iter().flatten() {
                if let Some(h) = p.0 {
                    hs.push(h);
                }
                if let Some(v) = p.1 {
                    vs.push(v);
                }
            }
            // 启发式填充：水平词依次填 ref_h→text_h，垂直词依次填 ref_v→text_v；
            // 不足默认 Center。单词既非纯 h 也非纯 v 时按出现维分配。
            let ref_h = hs.first().copied().unwrap_or(HAnchor::Center);
            let text_h = hs.get(1).copied().unwrap_or(HAnchor::Center);
            let ref_v = vs.first().copied().unwrap_or(VAnchor::Center);
            let text_v = vs.get(1).copied().unwrap_or(VAnchor::Center);
            return Some(AnchoredOffset {
                ref_h,
                ref_v,
                text_h,
                text_v,
                ..Default::default()
            });
        }

        // 含数值 token → 锚点 + 偏移混合语法：
        // `'<ref_h> <ref_v> <dx> <dy>'`（前两锚点词 + 后两数值）
        if tokens.len() == 4
            && let (Some((rh, _)), Some((_, rv))) = (parsed[0], parsed[1])
            && rh.is_some()
            && rv.is_some()
            && let (Ok(dx), Ok(dy)) = (tokens[2].parse::<f64>(), tokens[3].parse::<f64>())
        {
            return Some(AnchoredOffset {
                ref_h: rh.unwrap(),
                ref_v: rv.unwrap(),
                dx_pts: dx,
                dy_pts: dy,
                ..Default::default()
            });
        }
        // `'<ref_h> <ref_v> <dx>'`（前两锚点 + 一个数值）
        if tokens.len() == 3
            && let (Some((rh, _)), Some((_, rv))) = (parsed[0], parsed[1])
            && rh.is_some()
            && rv.is_some()
            && let Ok(dx) = tokens[2].parse::<f64>()
        {
            return Some(AnchoredOffset {
                ref_h: rh.unwrap(),
                ref_v: rv.unwrap(),
                dx_pts: dx,
                ..Default::default()
            });
        }

        // 非锚点语法（'data'/'axes fraction'/'offset points' 等）→ None
        None
    }

    /// 计算文本放置点（chart 坐标）。
    ///
    /// 参数（渲染臂提供）：
    /// - `ref_pos`：参考点（`xy` 解析后）chart 坐标 (x, y)；
    /// - `ref_w`/`ref_h`：参考点包围盒尺寸（chart 单位——axes fraction 参考时
    ///   为轴范围；数据点参考时通常为零尺寸点 → 锚点退化为点本身）；
    /// - `text_w`/`text_h`：文本框尺寸（chart 单位——mathtext 度量）；
    /// - `pts_to_data_x`/`pts_to_data_y`：点 → chart 数据单位换算因子
    ///   （font_scale × 每像素数据跨度——渲染臂同款）。
    ///
    /// 返回文本框**左下角**放置点（渲染臂按 text_h/text_v 再调整对齐）。
    /// 公式：文本放置 = ref 锚点位置 − text 锚点位置 + 偏移。
    pub fn place(
        &self,
        ref_pos: (f64, f64),
        ref_w: f64,
        ref_h: f64,
        text_w: f64,
        text_h: f64,
        pts_to_data_x: f64,
        pts_to_data_y: f64,
    ) -> (f64, f64) {
        // 参考点锚点位置（ref 框内按锚点比例取点）
        let rx = ref_pos.0 + self.ref_h.factor() * ref_w;
        let ry = ref_pos.1 + self.ref_v.factor() * ref_h;
        // 文本框锚点位置偏移（text 框内按锚点比例——从文本框左下角起）
        let tx_off = self.text_h.factor() * text_w;
        let ty_off = self.text_v.factor() * text_h;
        // 文本左下角 = ref 锚点 − text 锚点偏移 + 点偏移换算
        let x = rx - tx_off + self.dx_pts * pts_to_data_x;
        let y = ry - ty_off + self.dy_pts * pts_to_data_y;
        (x, y)
    }
}

// ==================== P2.9 offsetbox 完整体系（2026-12-31） ====================
//
// mpl `offsetbox.py` 的通用偏移框体系：`OffsetBox`（基类——loc/bbox_to_anchor
// 定位）、`AnchoredText`（带框锚定文本——`Text` + `OffsetBox` 混合）、
// `OffsetFrom`（锚点对齐——已在上方 `AnchoredOffset` 实现）。本段补齐
// **通用 loc 解析引擎**：九宫格位置（'upper right' 等）+ `bbox_to_anchor`
// 分数锚点 → 框体数据坐标矩形。legend 的 `best_box`/`find_best_blank_region`
// 为图例专用（数据避让扫描）——本引擎为通用版（无数据避让——offsetbox
// 语义：用户显式指定位置，不自动避让），供 `AnchoredText`/`add_offset_text`
// 及未来通用 offsetbox 消费。

/// offsetbox 通用定位规格（mpl `OffsetBox` loc/bbox_to_anchor 语义子集）。
///
/// 两种定位模式（mpl 同款优先级——`bbox_to_anchor` 显式 > `loc` 九宫格）：
/// - `bbox_to_anchor`：Some((fx, fy)) axes-fraction 锚点——框体以锚点为
///   **对齐点**放置（`box_anchor` 指定框体哪角对齐到锚点，默认左下角）；
/// - `loc`：九宫格字符串（'upper right'/'lower left'/'center' 等）——框体贴
///   近轴角（2% 内边距），越界 clamp。
#[derive(Debug, Clone, PartialEq)]
pub struct OffsetBoxSpec {
    /// axes-fraction 锚点 (fx, fy)（Some = 显式锚点定位——优先 loc）。
    pub bbox_to_anchor: Option<(f64, f64)>,
    /// 框体对齐到锚点的角（默认左下角——mpl bbox_to_anchor 默认语义；
    /// 如 (Right, Top) = 框体右上角对齐到锚点）。
    pub box_anchor: (HAnchor, VAnchor),
    /// 九宫格位置字符串（bbox_to_anchor=None 时消费——'upper right' 等）。
    pub loc: Option<String>,
}

impl Default for OffsetBoxSpec {
    fn default() -> Self {
        Self {
            bbox_to_anchor: None,
            box_anchor: (HAnchor::Left, VAnchor::Bottom),
            loc: Some("upper right".to_string()),
        }
    }
}

impl OffsetBoxSpec {
    /// 解析 loc 字符串为 (水平锚, 垂直锚) 九宫格对。
    ///
    /// 支持：'upper right'/'upper left'/'lower right'/'lower left'/'upper
    /// center'/'lower center'/'center right'/'center left'/'center center'/
    /// 'best'（回退 center center）及两词组合（'right top' 等——顺序无关）。
    /// 未识别 → (Right, Top)（mpl 默认 upper right 回退）。
    pub fn parse_loc(loc: &str) -> (HAnchor, VAnchor) {
        let lower = loc.trim().to_ascii_lowercase();
        // 'best' 特判（必须在单词循环前——VAnchor::parse 不匹配 'best'，但
        // 语义上 best = center center 回退，单独处理避免落入默认 right/top）。
        if lower == "best" {
            return (HAnchor::Center, VAnchor::Center);
        }
        // 两词组合解析（顺序无关——'right top' == 'top right'）
        let mut h: Option<HAnchor> = None;
        let mut v: Option<VAnchor> = None;
        for word in lower.split_whitespace() {
            let hw = HAnchor::parse(word);
            let vw = VAnchor::parse(word);
            // 'center'/'middle' 同时是 H/V 词——只填未设置的维度（避免
            // 'upper center' 中 'center' 覆盖已设置的 v=Top）。
            if hw.is_some() && (h.is_none() || v.is_none()) {
                if h.is_none() {
                    h = hw;
                }
                // 若 v 未设置且该词也是 V 词——填 v（'center' 单词情形）
                if v.is_none() && vw.is_some() {
                    v = vw;
                }
                continue;
            }
            // 纯垂直词（'upper'/'lower'/'top'/'bottom'）
            if vw.is_some() && v.is_none() {
                v = vw;
                continue;
            }
            // 纯水平词（'left'/'right'）
            if hw.is_some() && h.is_none() {
                h = hw;
                continue;
            }
        }
        (h.unwrap_or(HAnchor::Right), v.unwrap_or(VAnchor::Top))
    }

    /// 解析框体定位为数据坐标矩形 (x1, y1, x2, y2)（左下角 + 宽高）。
    ///
    /// 参数（渲染臂/调用方提供）：
    /// - `x_min/x_max/y_min/y_max`：轴范围（数据坐标）；
    /// - `box_w/box_h`：框体尺寸（数据坐标——调用方从像素度量换算）；
    /// - `pad_frac`：内边距比例（默认 0.02——轴范围 2%——legend 同款）。
    ///
    /// 返回框体左下角 + 右上角。越界 clamp 到轴内（保留 pad）。
    pub fn resolve(
        &self,
        x_min: f64,
        x_max: f64,
        y_min: f64,
        y_max: f64,
        box_w: f64,
        box_h: f64,
        pad_frac: f64,
    ) -> (f64, f64, f64, f64) {
        let x_range = (x_max - x_min).abs();
        let y_range = (y_max - y_min).abs();
        let px = x_range * pad_frac;
        let py = y_range * pad_frac;
        // 框尺寸 clamp 到轴内可用范围（超轴时收缩到 pad 内可用宽度——避免
        // clamp 下界 > 上界导致溢出）。可用范围 = 轴范围 - 2×pad。
        let avail_w = (x_range - 2.0 * px).max(0.0);
        let avail_h = (y_range - 2.0 * py).max(0.0);
        let box_w = box_w.min(avail_w);
        let box_h = box_h.min(avail_h);

        // 模式 1：bbox_to_anchor 显式锚点（优先）
        if let Some((fx, fy)) = self.bbox_to_anchor {
            let fx = fx.clamp(0.0, 1.0);
            let fy = fy.clamp(0.0, 1.0);
            let anchor_x = x_min + fx * x_range;
            let anchor_y = y_min + fy * y_range;
            // 框体 box_anchor 角对齐到锚点：角在框内的比例 → 框左下角反推
            let (bh, bv) = self.box_anchor;
            let bx1 = anchor_x - bh.factor() * box_w;
            let by1 = anchor_y - bv.factor() * box_h;
            // clamp 到轴内（保留 pad——框不溢出轴；框已 clamp 到 avail 故下界≤上界）
            let bx1c = bx1.max(x_min + px).min(x_max - px - box_w);
            let by1c = by1.max(y_min + py).min(y_max - py - box_h);
            return (bx1c, by1c, bx1c + box_w, by1c + box_h);
        }

        // 模式 2：loc 九宫格（框体贴近轴角——2% 内边距）
        let (h, v) = match &self.loc {
            Some(l) => Self::parse_loc(l),
            None => (HAnchor::Right, VAnchor::Top), // 默认 upper right
        };
        let bx1 = match h {
            HAnchor::Left => x_min + px,
            HAnchor::Right => x_max - px - box_w,
            HAnchor::Center => (x_min + x_max) / 2.0 - box_w / 2.0,
        };
        let by1 = match v {
            VAnchor::Bottom => y_min + py,
            VAnchor::Top => y_max - py - box_h,
            VAnchor::Center => (y_min + y_max) / 2.0 - box_h / 2.0,
        };
        // clamp（框已 clamp 到 avail 故下界≤上界——安全）
        let bx1c = bx1.max(x_min + px).min(x_max - px - box_w);
        let by1c = by1.max(y_min + py).min(y_max - py - box_h);
        (bx1c, by1c, bx1c + box_w, by1c + box_h)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_hanchor_parse() {
        assert_eq!(HAnchor::parse("left"), Some(HAnchor::Left));
        assert_eq!(HAnchor::parse("center"), Some(HAnchor::Center));
        assert_eq!(HAnchor::parse("right"), Some(HAnchor::Right));
        // 别名
        assert_eq!(HAnchor::parse("west"), Some(HAnchor::Left));
        assert_eq!(HAnchor::parse("east"), Some(HAnchor::Right));
        assert_eq!(HAnchor::parse("middle"), Some(HAnchor::Center));
        // 垂直词/未知 → None
        assert_eq!(HAnchor::parse("top"), None);
        assert_eq!(HAnchor::parse("bottom"), None);
        assert_eq!(HAnchor::parse("foo"), None);
        assert_eq!(HAnchor::parse(""), None);
    }

    #[test]
    fn test_hanchor_factor() {
        assert_eq!(HAnchor::Left.factor(), 0.0);
        assert_eq!(HAnchor::Center.factor(), 0.5);
        assert_eq!(HAnchor::Right.factor(), 1.0);
    }

    #[test]
    fn test_vanchor_parse() {
        assert_eq!(VAnchor::parse("bottom"), Some(VAnchor::Bottom));
        assert_eq!(VAnchor::parse("center"), Some(VAnchor::Center));
        assert_eq!(VAnchor::parse("top"), Some(VAnchor::Top));
        // 别名
        assert_eq!(VAnchor::parse("south"), Some(VAnchor::Bottom));
        assert_eq!(VAnchor::parse("north"), Some(VAnchor::Top));
        assert_eq!(VAnchor::parse("lower"), Some(VAnchor::Bottom));
        assert_eq!(VAnchor::parse("upper"), Some(VAnchor::Top));
        // 水平词/未知 → None
        assert_eq!(VAnchor::parse("left"), None);
        assert_eq!(VAnchor::parse("right"), None);
        assert_eq!(VAnchor::parse("foo"), None);
    }

    #[test]
    fn test_vanchor_factor() {
        assert_eq!(VAnchor::Bottom.factor(), 0.0);
        assert_eq!(VAnchor::Center.factor(), 0.5);
        assert_eq!(VAnchor::Top.factor(), 1.0);
    }

    #[test]
    fn test_parse_single_anchor() {
        // 双锚点 'left top' → ref_h=Left, ref_v=Top, text 默认 Center
        let ao = AnchoredOffset::parse("left top").unwrap();
        assert_eq!(ao.ref_h, HAnchor::Left);
        assert_eq!(ao.ref_v, VAnchor::Top);
        assert_eq!(ao.text_h, HAnchor::Center);
        assert_eq!(ao.text_v, VAnchor::Center);
        assert_eq!(ao.dx_pts, 0.0);
    }

    #[test]
    fn test_parse_single_word() {
        // 单词 'center' → ref_h=Center（水平）, ref_v=Center（默认——'center'
        // 同时是 H/V 词，hs=[Center], vs=[Center] → ref_h=Center, ref_v=Center）
        let ao = AnchoredOffset::parse("center").unwrap();
        assert_eq!(ao.ref_h, HAnchor::Center);
        assert_eq!(ao.ref_v, VAnchor::Center);
    }

    #[test]
    fn test_parse_four_anchors() {
        // 四锚点 'left top center center' → ref=(Left,Top), text=(Center,Center)
        // hs=[Left, Center], vs=[Top, Center] → ref_h=Left, text_h=Center,
        // ref_v=Top, text_v=Center
        let ao = AnchoredOffset::parse("left top center center").unwrap();
        assert_eq!(ao.ref_h, HAnchor::Left);
        assert_eq!(ao.ref_v, VAnchor::Top);
        assert_eq!(ao.text_h, HAnchor::Center);
        assert_eq!(ao.text_v, VAnchor::Center);
    }

    #[test]
    fn test_parse_anchor_with_offset() {
        // 锚点+偏移 'left top 5 10' → ref=(Left,Top), dx=5, dy=10
        let ao = AnchoredOffset::parse("left top 5 10").unwrap();
        assert_eq!(ao.ref_h, HAnchor::Left);
        assert_eq!(ao.ref_v, VAnchor::Top);
        assert_eq!(ao.dx_pts, 5.0);
        assert_eq!(ao.dy_pts, 10.0);
    }

    #[test]
    fn test_parse_non_anchor_returns_none() {
        // 非锚点语法 → None（走既有 to_chart 路径）
        assert!(AnchoredOffset::parse("data").is_none());
        assert!(AnchoredOffset::parse("axes fraction").is_none());
        assert!(AnchoredOffset::parse("offset points").is_none());
        assert!(AnchoredOffset::parse("figure fraction").is_none());
        assert!(AnchoredOffset::parse("").is_none());
    }

    #[test]
    fn test_place_zero_size_ref() {
        // 零尺寸参考点（数据点）+ 零尺寸文本 → 放置点 = ref_pos + 偏移
        let ao = AnchoredOffset::default(); // 全 Center、零偏移
        let (x, y) = ao.place((10.0, 20.0), 0.0, 0.0, 0.0, 0.0, 1.0, 1.0);
        // ref Center = (10, 20)；text Center 偏移 = 0 → 放置 (10, 20)
        assert!((x - 10.0).abs() < 1e-9);
        assert!((y - 20.0).abs() < 1e-9);
    }

    #[test]
    fn test_place_with_offset_points() {
        // 零尺寸参考 + 偏移 (5, 10) 点 → 放置点 = ref + (5×scale, 10×scale)
        let ao = AnchoredOffset {
            dx_pts: 5.0,
            dy_pts: 10.0,
            ..Default::default()
        };
        let (x, y) = ao.place((0.0, 0.0), 0.0, 0.0, 0.0, 0.0, 2.0, 2.0);
        // scale=2 → (10, 20)
        assert!((x - 10.0).abs() < 1e-9);
        assert!((y - 20.0).abs() < 1e-9);
    }

    #[test]
    fn test_place_text_anchor_alignment() {
        // ref='left top'（参考框左上）+ text='left bottom'（文本框左下对齐到 ref）
        // 参考框 (0,0,10,10)，ref left top = (0, 10)；文本框宽 4 高 2，
        // text left bottom 偏移 = (0, 0) → 文本左下角 = (0, 10)
        let ao = AnchoredOffset {
            ref_h: HAnchor::Left,
            ref_v: VAnchor::Top,
            text_h: HAnchor::Left,
            text_v: VAnchor::Bottom,
            ..Default::default()
        };
        let (x, y) = ao.place((0.0, 0.0), 10.0, 10.0, 4.0, 2.0, 1.0, 1.0);
        // ref left top = (0 + 0×10, 0 + 1×10) = (0, 10)
        // text left bottom 偏移 = (0×4, 0×2) = (0, 0)
        // 放置 = (0 - 0, 10 - 0) = (0, 10)
        assert!((x - 0.0).abs() < 1e-9);
        assert!((y - 10.0).abs() < 1e-9);
    }

    #[test]
    fn test_place_center_alignment() {
        // ref='center center' + text='center center'（中心对齐——默认）
        // 参考框 (0,0,10,10) center = (5, 5)；文本框 (4,2) center 偏移 = (2, 1)
        // 文本左下角 = (5 - 2, 5 - 1) = (3, 4) → 文本中心 = (3+2, 4+1) = (5, 5) ✓
        let ao = AnchoredOffset::default();
        let (x, y) = ao.place((0.0, 0.0), 10.0, 10.0, 4.0, 2.0, 1.0, 1.0);
        assert!((x - 3.0).abs() < 1e-9);
        assert!((y - 4.0).abs() < 1e-9);
    }

    #[test]
    fn test_default_offset() {
        let ao = AnchoredOffset::default();
        assert_eq!(ao.ref_h, HAnchor::Center);
        assert_eq!(ao.ref_v, VAnchor::Center);
        assert_eq!(ao.text_h, HAnchor::Center);
        assert_eq!(ao.text_v, VAnchor::Center);
        assert_eq!(ao.dx_pts, 0.0);
        assert_eq!(ao.dy_pts, 0.0);
    }

    #[test]
    fn test_parse_mixed_invalid_returns_none() {
        // 混合非法（锚点词 + 非数值）→ None
        assert!(AnchoredOffset::parse("left top foo bar").is_none());
        // 超 4 token → None
        assert!(AnchoredOffset::parse("left top center center 5").is_none());
    }

    // ==================== OffsetBoxSpec 测试（P2.9 offsetbox） ====================

    #[test]
    fn test_offsetbox_parse_loc_nine_grid() {
        // 九宫格解析（顺序无关）
        assert_eq!(
            OffsetBoxSpec::parse_loc("upper right"),
            (HAnchor::Right, VAnchor::Top)
        );
        assert_eq!(
            OffsetBoxSpec::parse_loc("right top"),
            (HAnchor::Right, VAnchor::Top)
        );
        assert_eq!(
            OffsetBoxSpec::parse_loc("lower left"),
            (HAnchor::Left, VAnchor::Bottom)
        );
        assert_eq!(
            OffsetBoxSpec::parse_loc("upper center"),
            (HAnchor::Center, VAnchor::Top)
        );
        assert_eq!(
            OffsetBoxSpec::parse_loc("center center"),
            (HAnchor::Center, VAnchor::Center)
        );
        // best 回退 center center
        assert_eq!(
            OffsetBoxSpec::parse_loc("best"),
            (HAnchor::Center, VAnchor::Center)
        );
        // 未识别回退 upper right
        assert_eq!(
            OffsetBoxSpec::parse_loc("foo"),
            (HAnchor::Right, VAnchor::Top)
        );
        assert_eq!(OffsetBoxSpec::parse_loc(""), (HAnchor::Right, VAnchor::Top));
    }

    #[test]
    fn test_offsetbox_resolve_loc_upper_right() {
        // loc='upper right'：框体贴近轴右上角（2% 内边距）
        let spec = OffsetBoxSpec {
            bbox_to_anchor: None,
            box_anchor: (HAnchor::Left, VAnchor::Bottom),
            loc: Some("upper right".to_string()),
        };
        // 轴 [0,10]×[0,10]，框 2×1，pad=0.02 → px=py=0.2
        let (x1, y1, x2, y2) = spec.resolve(0.0, 10.0, 0.0, 10.0, 2.0, 1.0, 0.02);
        // upper right：bx1 = 10 - 0.2 - 2 = 7.8；by1 = 10 - 0.2 - 1 = 8.8
        assert!((x1 - 7.8).abs() < 1e-9, "x1={}", x1);
        assert!((y1 - 8.8).abs() < 1e-9, "y1={}", y1);
        assert!((x2 - 9.8).abs() < 1e-9);
        assert!((y2 - 9.8).abs() < 1e-9);
    }

    #[test]
    fn test_offsetbox_resolve_loc_lower_left() {
        // loc='lower left'：框体贴近轴左下角
        let spec = OffsetBoxSpec {
            bbox_to_anchor: None,
            box_anchor: (HAnchor::Left, VAnchor::Bottom),
            loc: Some("lower left".to_string()),
        };
        let (x1, y1, _, _) = spec.resolve(0.0, 10.0, 0.0, 10.0, 2.0, 1.0, 0.02);
        // lower left：bx1 = 0 + 0.2 = 0.2；by1 = 0 + 0.2 = 0.2
        assert!((x1 - 0.2).abs() < 1e-9, "x1={}", x1);
        assert!((y1 - 0.2).abs() < 1e-9, "y1={}", y1);
    }

    #[test]
    fn test_offsetbox_resolve_bbox_to_anchor() {
        // bbox_to_anchor=(0.5, 0.5) + 默认 box_anchor=(Left, Bottom)：
        // 锚点 (5, 5)，框体左下角对齐到锚点 → bx1=5, by1=5
        let spec = OffsetBoxSpec {
            bbox_to_anchor: Some((0.5, 0.5)),
            box_anchor: (HAnchor::Left, VAnchor::Bottom),
            loc: None,
        };
        let (x1, y1, x2, y2) = spec.resolve(0.0, 10.0, 0.0, 10.0, 2.0, 1.0, 0.02);
        assert!((x1 - 5.0).abs() < 1e-9, "x1={}", x1);
        assert!((y1 - 5.0).abs() < 1e-9, "y1={}", y1);
        assert!((x2 - 7.0).abs() < 1e-9);
        assert!((y2 - 6.0).abs() < 1e-9);
    }

    #[test]
    fn test_offsetbox_resolve_bbox_to_anchor_right_top() {
        // bbox_to_anchor=(0.5, 0.5) + box_anchor=(Right, Top)：
        // 框体右上角对齐到锚点 (5,5) → bx1=5-2=3, by1=5-1=4
        let spec = OffsetBoxSpec {
            bbox_to_anchor: Some((0.5, 0.5)),
            box_anchor: (HAnchor::Right, VAnchor::Top),
            loc: None,
        };
        let (x1, y1, x2, y2) = spec.resolve(0.0, 10.0, 0.0, 10.0, 2.0, 1.0, 0.02);
        assert!((x1 - 3.0).abs() < 1e-9, "x1={}", x1);
        assert!((y1 - 4.0).abs() < 1e-9, "y1={}", y1);
        assert!((x2 - 5.0).abs() < 1e-9); // 右上角 = 锚点 x
        assert!((y2 - 5.0).abs() < 1e-9); // 右上角 = 锚点 y
    }

    #[test]
    fn test_offsetbox_resolve_clamp_overflow() {
        // 框尺寸超轴范围 → clamp 到轴内（不溢出）
        let spec = OffsetBoxSpec {
            bbox_to_anchor: None,
            box_anchor: (HAnchor::Left, VAnchor::Bottom),
            loc: Some("upper right".to_string()),
        };
        // 轴 [0,1]，框 5×5（超轴）——clamp 后不溢出
        let (x1, y1, x2, y2) = spec.resolve(0.0, 1.0, 0.0, 1.0, 5.0, 5.0, 0.02);
        assert!(x1 >= 0.0 && x2 <= 1.0 + 1e-9, "x 溢出: ({}, {})", x1, x2);
        assert!(y1 >= 0.0 && y2 <= 1.0 + 1e-9, "y 溢出: ({}, {})", y1, y2);
    }

    #[test]
    fn test_offsetbox_default_spec() {
        let spec = OffsetBoxSpec::default();
        assert!(spec.bbox_to_anchor.is_none());
        assert_eq!(spec.box_anchor, (HAnchor::Left, VAnchor::Bottom));
        assert_eq!(spec.loc, Some("upper right".to_string()));
    }
}
