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

/// 命名对齐锚点（水平 × 垂直）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Anchor {
    /// 左/下/底（最小坐标侧）。
    Left,
    /// 水平/垂直居中。
    Center,
    /// 右/上/顶（最大坐标侧）。
    Right,
    Bottom,
    Top,
}

impl Anchor {
    /// 解析单个锚点词（'left'/'center'/'right'/'bottom'/'top'/'upper'/'lower'）。
    /// 未知词 → None（宽松——调用方回退）。
    pub fn parse(word: &str) -> Option<Anchor> {
        match word.trim().to_ascii_lowercase().as_str() {
            "left" | "west" => Some(Anchor::Left),
            "center" | "centre" | "middle" => Some(Anchor::Center),
            "right" | "east" => Some(Anchor::Right),
            "bottom" | "south" | "lower" => Some(Anchor::Bottom),
            "top" | "north" | "upper" => Some(Anchor::Top),
            _ => None,
        }
    }

    /// 水平分量（Left/Center/Right → -1/0/+1 比例因子；垂直词 → None）。
    pub fn h_factor(self) -> Option<f64> {
        match self {
            Anchor::Left => Some(0.0),
            Anchor::Center => Some(0.5),
            Anchor::Right => Some(1.0),
            _ => None,
        }
    }

    /// 垂直分量（Bottom/Center/Top → 0/0.5/1 比例因子；水平词 → None）。
    /// 注意：返回「从底部起的比例」——渲染臂 y-up 坐标下 Bottom=0、Top=1。
    pub fn v_factor(self) -> Option<f64> {
        match self {
            Anchor::Bottom => Some(0.0),
            Anchor::Center => Some(0.5),
            Anchor::Top => Some(1.0),
            _ => None,
        }
    }
}

/// 解析后的锚点对齐偏移（mpl `OffsetFrom` 语义子集）。
#[derive(Debug, Clone, PartialEq)]
pub struct AnchoredOffset {
    /// 参考点（`xy`）的对齐锚点（水平，默认 Center）。
    pub ref_h: Anchor,
    /// 参考点的对齐锚点（垂直，默认 Center）。
    pub ref_v: Anchor,
    /// 文本框的对齐锚点（水平，默认 Center）。
    pub text_h: Anchor,
    /// 文本框的对齐锚点（垂直，默认 Center）。
    pub text_v: Anchor,
    /// 点单位 x 偏移（可负）。
    pub dx_pts: f64,
    /// 点单位 y 偏移（可负；渲染臂 y-up 下 +y 向上）。
    pub dy_pts: f64,
}

impl Default for AnchoredOffset {
    fn default() -> Self {
        Self {
            ref_h: Anchor::Center,
            ref_v: Anchor::Center,
            text_h: Anchor::Center,
            text_v: Anchor::Center,
            dx_pts: 0.0,
            dy_pts: 0.0,
        }
    }
}

impl AnchoredOffset {
    /// 解析 `textcoords` 字符串为锚点对齐偏移。
    ///
    /// 语法（空格分隔 token）：
    /// - 1 token：单锚点（如 `'left top'` 视为两 token 但同指——实际单 token
    ///   如 `'center'` → ref=text=该锚点水平分量、垂直默认 Center）；
    /// - 2 token：`'<ref_h> <ref_v>'` 或 `'<h1> <h2>'`——尝试解析为参考锚点
    ///   （水平+垂直），text 锚点默认 Center/Center；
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

        // 尝试把 token 解析为锚点词
        let anchor_tokens: Vec<Option<Anchor>> = tokens.iter().map(|t| Anchor::parse(t)).collect();

        // 全 token 均为锚点词 → 锚点组合（无偏移）
        if anchor_tokens.iter().all(|a| a.is_some()) {
            let mut it = anchor_tokens.iter().flatten();
            let first = it.next()?;
            match tokens.len() {
                1 => {
                    // 单锚点：水平或垂直——另一维默认 Center
                    return Some(AnchoredOffset {
                        ref_h: match first.h_factor() {
                            Some(_) => *first,
                            None => Anchor::Center,
                        },
                        ref_v: match first.v_factor() {
                            Some(_) => *first,
                            None => Anchor::Center,
                        },
                        ..Default::default()
                    });
                }
                2 => {
                    // 双锚点：参考锚点（水平+垂直）；text 默认 Center
                    let ref_h = first.h_factor().map(|_| *first).unwrap_or(Anchor::Center);
                    let second = it.next()?;
                    let ref_v = second.v_factor().map(|_| *second).unwrap_or(Anchor::Center);
                    // 若两个都是水平词（如 'left right'）——第二个作 text_h
                    let (th, tv) = if first.h_factor().is_some() && second.h_factor().is_some() {
                        (*first, Anchor::Center)
                    } else {
                        (Anchor::Center, Anchor::Center)
                    };
                    return Some(AnchoredOffset {
                        ref_h,
                        ref_v,
                        text_h: th,
                        text_v: tv,
                        ..Default::default()
                    });
                }
                3 => {
                    // 三锚点：参考（水平+垂直）+ text 水平；text 垂直默认 Center
                    let ref_h = first.h_factor().map(|_| *first).unwrap_or(Anchor::Center);
                    let second = it.next()?;
                    let ref_v = second.v_factor().map(|_| *second).unwrap_or(Anchor::Center);
                    let third = it.next()?;
                    let text_h = third.h_factor().map(|_| *third).unwrap_or(Anchor::Center);
                    return Some(AnchoredOffset {
                        ref_h,
                        ref_v,
                        text_h,
                        text_v: Anchor::Center,
                        ..Default::default()
                    });
                }
                4 => {
                    // 四锚点：参考（水平+垂直）+ text（水平+垂直）
                    let ref_h = first.h_factor().map(|_| *first).unwrap_or(Anchor::Center);
                    let second = it.next()?;
                    let ref_v = second.v_factor().map(|_| *second).unwrap_or(Anchor::Center);
                    let third = it.next()?;
                    let text_h = third.h_factor().map(|_| *third).unwrap_or(Anchor::Center);
                    let fourth = it.next()?;
                    let text_v = fourth.v_factor().map(|_| *fourth).unwrap_or(Anchor::Center);
                    return Some(AnchoredOffset {
                        ref_h,
                        ref_v,
                        text_h,
                        text_v,
                        ..Default::default()
                    });
                }
                _ => return None,
            }
        }

        // 含数值 token → 锚点 + 偏移混合语法：
        // `'<ref_h> <ref_v> <dx> <dy>'`（前两个锚点词 + 后两个数值）
        if tokens.len() == 4
            && let (Some(ref_h), Some(ref_v)) = (anchor_tokens[0], anchor_tokens[1])
            && let (Ok(dx), Ok(dy)) = (tokens[2].parse::<f64>(), tokens[3].parse::<f64>())
        {
            return Some(AnchoredOffset {
                ref_h,
                ref_v,
                dx_pts: dx,
                dy_pts: dy,
                ..Default::default()
            });
        }
        // `'<ref_h> <ref_v> <dx>'`（前两锚点 + 一个数值）
        if tokens.len() == 3
            && let (Some(ref_h), Some(ref_v)) = (anchor_tokens[0], anchor_tokens[1])
            && let Ok(dx) = tokens[2].parse::<f64>()
        {
            return Some(AnchoredOffset {
                ref_h,
                ref_v,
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
        let rx = ref_pos.0 + self.ref_h.h_factor().unwrap_or(0.5) * ref_w;
        let ry = ref_pos.1 + self.ref_v.v_factor().unwrap_or(0.5) * ref_h;
        // 文本框锚点位置偏移（text 框内按锚点比例——从文本框左下角起）
        let tx_off = self.text_h.h_factor().unwrap_or(0.5) * text_w;
        let ty_off = self.text_v.v_factor().unwrap_or(0.5) * text_h;
        // 文本左下角 = ref 锚点 − text 锚点偏移 + 点偏移换算
        let x = rx - tx_off + self.dx_pts * pts_to_data_x;
        let y = ry - ty_off + self.dy_pts * pts_to_data_y;
        (x, y)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_anchor_parse() {
        assert_eq!(Anchor::parse("left"), Some(Anchor::Left));
        assert_eq!(Anchor::parse("center"), Some(Anchor::Center));
        assert_eq!(Anchor::parse("right"), Some(Anchor::Right));
        assert_eq!(Anchor::parse("top"), Some(Anchor::Top));
        assert_eq!(Anchor::parse("bottom"), Some(Anchor::Bottom));
        // 别名
        assert_eq!(Anchor::parse("upper"), Some(Anchor::Top));
        assert_eq!(Anchor::parse("lower"), Some(Anchor::Bottom));
        assert_eq!(Anchor::parse("middle"), Some(Anchor::Center));
        // 未知 → None
        assert_eq!(Anchor::parse("foo"), None);
        assert_eq!(Anchor::parse(""), None);
    }

    #[test]
    fn test_anchor_factors() {
        assert_eq!(Anchor::Left.h_factor(), Some(0.0));
        assert_eq!(Anchor::Center.h_factor(), Some(0.5));
        assert_eq!(Anchor::Right.h_factor(), Some(1.0));
        assert_eq!(Anchor::Top.h_factor(), None); // 垂直词无水平分量
        assert_eq!(Anchor::Bottom.v_factor(), Some(0.0));
        assert_eq!(Anchor::Center.v_factor(), Some(0.5));
        assert_eq!(Anchor::Top.v_factor(), Some(1.0));
        assert_eq!(Anchor::Left.v_factor(), None); // 水平词无垂直分量
    }

    #[test]
    fn test_parse_single_anchor() {
        // 单锚点 'left top'（两 token）→ ref_h=Left, ref_v=Top, text 默认 Center
        let ao = AnchoredOffset::parse("left top").unwrap();
        assert_eq!(ao.ref_h, Anchor::Left);
        assert_eq!(ao.ref_v, Anchor::Top);
        assert_eq!(ao.text_h, Anchor::Center);
        assert_eq!(ao.text_v, Anchor::Center);
        assert_eq!(ao.dx_pts, 0.0);
    }

    #[test]
    fn test_parse_single_word() {
        // 单词 'center' → ref_h=Center（水平）, ref_v=Center（默认）
        let ao = AnchoredOffset::parse("center").unwrap();
        assert_eq!(ao.ref_h, Anchor::Center);
        assert_eq!(ao.ref_v, Anchor::Center);
    }

    #[test]
    fn test_parse_four_anchors() {
        // 四锚点 'left top center center' → ref=(Left,Top), text=(Center,Center)
        let ao = AnchoredOffset::parse("left top center center").unwrap();
        assert_eq!(ao.ref_h, Anchor::Left);
        assert_eq!(ao.ref_v, Anchor::Top);
        assert_eq!(ao.text_h, Anchor::Center);
        assert_eq!(ao.text_v, Anchor::Center);
    }

    #[test]
    fn test_parse_anchor_with_offset() {
        // 锚点+偏移 'left top 5 10' → ref=(Left,Top), dx=5, dy=10
        let ao = AnchoredOffset::parse("left top 5 10").unwrap();
        assert_eq!(ao.ref_h, Anchor::Left);
        assert_eq!(ao.ref_v, Anchor::Top);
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
            ref_h: Anchor::Left,
            ref_v: Anchor::Top,
            text_h: Anchor::Left,
            text_v: Anchor::Bottom,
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
        assert_eq!(ao.ref_h, Anchor::Center);
        assert_eq!(ao.ref_v, Anchor::Center);
        assert_eq!(ao.text_h, Anchor::Center);
        assert_eq!(ao.text_v, Anchor::Center);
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
}
