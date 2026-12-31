//! 变换系统（P1.3——mpl Transforms 语义子集）。
//!
//! `TransformNode` 树：affine / blended / offset 组合——mpl 变换体系的核心
//! 抽象（matplotlib.transforms.TransformNode）。每个节点表示一个坐标映射，
//! 可组合（blended 嵌套）形成变换链。
//!
//! 设计原则：
//! - 与 mpl 对齐的语义（Affine 矩阵 / Blended 嵌套 / Offset 平移）；
//! - 零依赖（纯数学——不引外部线性代数库）；
//! - 可组合性（transform_point/transform_path 递归求值）。
//!
//! 子集限制（记录）：mpl 完整变换体系含更多节点类型（Identity/Scale/
//! rotation/shear/sqrt 等）与 blended 的坐标空间绑定（Bbox/Transform 混成）
//! ——本模块实现核心三型（Affine/Blended/Offset）+ 点/路径变换，覆盖
//! rsplotlib 渲染管线的实际消费需求。

/// 2D 仿射矩阵（3×2 齐次坐标 [[a, b, d], [c, e, f]]——x' = a·x + b·y + d,
/// y' = c·x + e·y + f）。与 plotters/PDF 的矩阵约定对齐（行主序 2×3）。
pub type AffineMatrix = [[f64; 3]; 2];

/// 单位矩阵（恒等变换）。
pub const IDENTITY: AffineMatrix = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]];

/// 变换节点树（mpl TransformNode 语义子集）。
///
/// 三种核心节点：
/// - `Affine`：仿射矩阵（平移/缩放/旋转/切变的统一表示）；
/// - `Blended`：嵌套组合（inner 先变换、outer 后变换——mpl blended 语义）；
/// - `Offset`：纯平移（dx, dy——等价 Affine 平移但语义更直观）。
#[derive(Debug, Clone, PartialEq)]
pub enum TransformNode {
    /// 仿射矩阵变换。
    Affine { matrix: AffineMatrix },
    /// 嵌套组合：先 `inner` 后 `outer`（mpl Blended 语义——inner 的输出
    /// 作为 outer 的输入）。
    Blended {
        inner: Box<TransformNode>,
        outer: Box<TransformNode>,
    },
    /// 纯平移（dx, dy）。
    Offset { dx: f64, dy: f64 },
}

impl TransformNode {
    /// 单位变换（恒等——点/路径原样通过）。
    pub fn identity() -> Self {
        TransformNode::Affine { matrix: IDENTITY }
    }

    /// 平移变换构造（dx, dy）。
    pub fn translate(dx: f64, dy: f64) -> Self {
        TransformNode::Offset { dx, dy }
    }

    /// 缩放变换构造（sx, sy——绕原点）。
    pub fn scale(sx: f64, sy: f64) -> Self {
        TransformNode::Affine {
            matrix: [[sx, 0.0, 0.0], [0.0, sy, 0.0]],
        }
    }

    /// 旋转变换构造（angle_deg 度——绕原点逆时针；mpl 角度为正时针因 y-down，
    /// 本模块 y-up 约定下逆时针为正——调用方按坐标系约定转换）。
    pub fn rotate(angle_deg: f64) -> Self {
        let rad = angle_deg.to_radians();
        let (c, s) = (rad.cos(), rad.sin());
        TransformNode::Affine {
            matrix: [[c, -s, 0.0], [s, c, 0.0]],
        }
    }

    /// 组合变换（this 先、other 后——等价 Blended { inner: this, outer: other }）。
    pub fn then(self, other: TransformNode) -> Self {
        TransformNode::Blended {
            inner: Box::new(self),
            outer: Box::new(other),
        }
    }

    /// 单点变换：(x, y) → (x', y')。递归求值（Blended 先 inner 后 outer）。
    pub fn transform_point(&self, x: f64, y: f64) -> (f64, f64) {
        match self {
            TransformNode::Affine { matrix } => {
                let xp = matrix[0][0] * x + matrix[0][1] * y + matrix[0][2];
                let yp = matrix[1][0] * x + matrix[1][1] * y + matrix[1][2];
                (xp, yp)
            }
            TransformNode::Blended { inner, outer } => {
                let (xi, yi) = inner.transform_point(x, y);
                outer.transform_point(xi, yi)
            }
            TransformNode::Offset { dx, dy } => (x + dx, y + dy),
        }
    }

    /// 路径变换：顶点序列逐点变换（mpl transform_path 语义子集——路径
    /// codes/贝塞尔控制点同款逐点处理；渲染管线消费）。
    pub fn transform_path(&self, path: &[(f64, f64)]) -> Vec<(f64, f64)> {
        path.iter()
            .map(|&(x, y)| self.transform_point(x, y))
            .collect()
    }

    /// 展开为等价仿射矩阵（仅 Affine/Offset 节点可展开；Blended 嵌套
    /// 若两侧均可展开则矩阵乘积——否则 None）。用于渲染管线需要单矩阵
    /// 的场景（如 PDF/PS 的 cm/Tm 矩阵——一次设置全路径变换）。
    pub fn to_affine(&self) -> Option<AffineMatrix> {
        match self {
            TransformNode::Affine { matrix } => Some(*matrix),
            TransformNode::Offset { dx, dy } => Some([[1.0, 0.0, *dx], [0.0, 1.0, *dy]]),
            TransformNode::Blended { inner, outer } => {
                let mi = inner.to_affine()?;
                let mo = outer.to_affine()?;
                // 矩阵乘积：outer ∘ inner（先 inner 后 outer）——3×3 齐次乘 2×3
                // [mo] × [mi]：result[r][c] = Σ_k mo[r][k] · mi[k][c]（k<2）
                // 第三列（平移）单独：mo[r][2] + Σ_{k<2} mo[r][k] · mi[k][2]
                let mut out = [[0.0f64; 3]; 2];
                for r in 0..2 {
                    out[r][0] = mo[r][0] * mi[0][0] + mo[r][1] * mi[1][0];
                    out[r][1] = mo[r][0] * mi[0][1] + mo[r][1] * mi[1][1];
                    out[r][2] = mo[r][2] + mo[r][0] * mi[0][2] + mo[r][1] * mi[1][2];
                }
                Some(out)
            }
        }
    }
}

/// 数据坐标 → 显示坐标的常用变换工厂（rsplotlib 渲染管线消费）。
///
/// 这些工厂把 mpl 的 data transform / axes-fraction transform 等常用
/// 坐标映射封装为 TransformNode——渲染臂/导出后端按需求取用，避免
/// 各处重复内联矩阵。
pub mod factory {
    use super::*;

    /// 数据坐标 → chart 坐标（线性映射 [x_min,x_max]→[0,1] 等——渲染管线
    /// 的 data→display 基础变换；tx/ty 同款语义的 TransformNode 封装）。
    pub fn linear_map(x_min: f64, x_max: f64, y_min: f64, y_max: f64) -> TransformNode {
        let sx = if (x_max - x_min).abs() > 1e-12 {
            1.0 / (x_max - x_min)
        } else {
            1.0
        };
        let sy = if (y_max - y_min).abs() > 1e-12 {
            1.0 / (y_max - y_min)
        } else {
            1.0
        };
        TransformNode::Affine {
            matrix: [[sx, 0.0, -x_min * sx], [0.0, sy, -y_min * sy]],
        }
    }

    /// axes-fraction → 数据坐标（[0,1]→[x_min,x_max]——legend bbox_to_anchor /
    /// annotate axes fraction 同款映射）。
    pub fn fraction_to_data(x_min: f64, x_max: f64, y_min: f64, y_max: f64) -> TransformNode {
        TransformNode::Affine {
            matrix: [[x_max - x_min, 0.0, x_min], [0.0, y_max - y_min, y_min]],
        }
    }

    /// SVG y-down → PDF/PS y-up（y 翻转 + 平移 height——导出后端的全局 cm
    /// 矩阵同款；svg_height 为 SVG 画布高度）。
    pub fn flip_y(svg_height: f64) -> TransformNode {
        TransformNode::Affine {
            matrix: [[1.0, 0.0, 0.0], [0.0, -1.0, svg_height]],
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_identity_transform() {
        let t = TransformNode::identity();
        assert_eq!(t.transform_point(3.0, 4.0), (3.0, 4.0));
        assert_eq!(t.to_affine(), Some(IDENTITY));
    }

    #[test]
    fn test_translate() {
        let t = TransformNode::translate(10.0, -5.0);
        assert_eq!(t.transform_point(1.0, 2.0), (11.0, -3.0));
        assert_eq!(t.to_affine(), Some([[1.0, 0.0, 10.0], [0.0, 1.0, -5.0]]));
    }

    #[test]
    fn test_scale() {
        let t = TransformNode::scale(2.0, 3.0);
        assert_eq!(t.transform_point(4.0, 5.0), (8.0, 15.0));
    }

    #[test]
    fn test_rotate_90() {
        // 90° 逆时针：(1,0) → (0,1)
        let t = TransformNode::rotate(90.0);
        let (x, y) = t.transform_point(1.0, 0.0);
        assert!(x.abs() < 1e-9, "x 应 ≈ 0: {}", x);
        assert!((y - 1.0).abs() < 1e-9, "y 应 ≈ 1: {}", y);
    }

    #[test]
    fn test_blended_order() {
        // Blended：先 inner（translate 10）后 outer（scale 2）——
        // (1,1) → inner (11,11) → outer (22,22)
        let t = TransformNode::translate(10.0, 10.0).then(TransformNode::scale(2.0, 2.0));
        assert_eq!(t.transform_point(1.0, 1.0), (22.0, 22.0));
    }

    #[test]
    fn test_to_affine_blended_product() {
        // translate(10,0) ∘ scale(2,2)：矩阵乘积 = [[2,0,20],[0,2,0]]
        // 验证：(1,1) → scale (2,2) → translate (12,2)——等等，顺序是
        // inner=translate 先、outer=scale 后：(1,1)→translate(11,11)→scale(22,22)
        // 矩阵：outer(scale) × inner(translate) = [[2,0,0],[0,2,0]]×[[1,0,10],[0,1,10]]
        //      = [[2,0,20],[0,2,20]]
        let t = TransformNode::translate(10.0, 10.0).then(TransformNode::scale(2.0, 2.0));
        let m = t.to_affine().unwrap();
        // 用矩阵直接算 (1,1) 验证与 transform_point 一致
        let xp = m[0][0] * 1.0 + m[0][1] * 1.0 + m[0][2];
        let yp = m[1][0] * 1.0 + m[1][1] * 1.0 + m[1][2];
        let (tp_x, tp_y) = t.transform_point(1.0, 1.0);
        assert!(
            (xp - tp_x).abs() < 1e-9 && (yp - tp_y).abs() < 1e-9,
            "矩阵与逐点变换不一致: matrix=({}, {}) point=({}, {})",
            xp,
            yp,
            tp_x,
            tp_y
        );
    }

    #[test]
    fn test_transform_path() {
        let t = TransformNode::translate(5.0, 5.0);
        let path = vec![(0.0, 0.0), (1.0, 2.0), (3.0, 4.0)];
        let out = t.transform_path(&path);
        assert_eq!(out, vec![(5.0, 5.0), (6.0, 7.0), (8.0, 9.0)]);
    }

    #[test]
    fn test_factory_linear_map() {
        // [0,10]→[0,1]：x=5 → 0.5
        let t = factory::linear_map(0.0, 10.0, 0.0, 10.0);
        let (x, y) = t.transform_point(5.0, 5.0);
        assert!((x - 0.5).abs() < 1e-9 && (y - 0.5).abs() < 1e-9);
    }

    #[test]
    fn test_factory_fraction_to_data() {
        // fraction 0.5 → [0,10] 中点 5
        let t = factory::fraction_to_data(0.0, 10.0, 0.0, 10.0);
        let (x, y) = t.transform_point(0.5, 0.5);
        assert!((x - 5.0).abs() < 1e-9 && (y - 5.0).abs() < 1e-9);
    }

    #[test]
    fn test_factory_flip_y() {
        // y-down 3 → y-up (height - 3)
        let t = factory::flip_y(100.0);
        let (_, y) = t.transform_point(0.0, 3.0);
        assert!((y - 97.0).abs() < 1e-9, "flip_y(100)(3) 应 = 97: {}", y);
    }

    #[test]
    fn test_compose_chain() {
        // 三节点链：scale(2) ∘ translate(5) ∘ rotate(90)
        let t = TransformNode::scale(2.0, 2.0)
            .then(TransformNode::translate(5.0, 0.0))
            .then(TransformNode::rotate(90.0));
        // 矩阵展开验证与逐点一致
        let m = t.to_affine().unwrap();
        for &(px, py) in &[(1.0, 1.0), (-3.0, 2.0), (0.0, 0.0)] {
            let xp = m[0][0] * px + m[0][1] * py + m[0][2];
            let yp = m[1][0] * px + m[1][1] * py + m[1][2];
            let (tp_x, tp_y) = t.transform_point(px, py);
            assert!(
                (xp - tp_x).abs() < 1e-9 && (yp - tp_y).abs() < 1e-9,
                "链矩阵不一致 at ({}, {})",
                px,
                py
            );
        }
    }
}
