//! mpl mplot3d 投影管线的 Rust 复刻（Axes3D 手动渲染用）。
//!
//! 与 matplotlib 源码逐一对应（mpl_toolkits/mplot3d/proj3d.py + axes3d.py）：
//! - [`world_transformation`]：数据范围 → 单位盒（pb_aspect 可选，默认 None → [0,1]³）
//! - [`view_axes`]：eye/R/V → u,v,w 屏幕基（_view_axes）
//! - [`persp_transformation`]：透视投影（_persp_transformation，focal 默认 1）
//! - [`Proj3d::build`]：get_proj 合成 M = persp @ viewM(eye_focal) @ worldM
//! - [`Proj3d::project`]：数据点 → NDC（x/w, y/w，y 向上）
//!
//! 默认视角常量与 mpl Axes3D 一致：elev=30°、azim=-60°、dist=10、focal=1、
//! box_aspect=(4,4,3)（mpl 3D 默认 _box_aspect）。

/// mpl Axes3D 默认视角/相机常量（axes3d.py：elev=30, azim=-60, _dist=10, focal=1）。
pub const DEF_ELEV: f64 = 30.0;
pub const DEF_AZIM: f64 = -60.0;
pub const DEF_DIST: f64 = 10.0;
pub const DEF_FOCAL: f64 = 1.0;
/// mpl 3D 默认 plotbox 长宽高比（box_aspect，x:y:z）。
pub const DEF_BOX_ASPECT: (f64, f64, f64) = (4.0, 4.0, 3.0);

pub type Mat4 = [[f64; 4]; 4];

fn mat_identity() -> Mat4 {
    [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
}

fn mat_mul(a: &Mat4, b: &Mat4) -> Mat4 {
    let mut ret = [[0.0; 4]; 4];
    for r in 0..4 {
        for c in 0..4 {
            let mut s = 0.0;
            for k in 0..4 {
                s += a[r][k] * b[k][c];
            }
            ret[r][c] = s;
        }
    }
    ret
}

fn mat_vec(m: &Mat4, v: [f64; 4]) -> [f64; 4] {
    let mut ret = [0.0; 4];
    for r in 0..4 {
        let mut s = 0.0;
        for k in 0..4 {
            s += m[r][k] * v[k];
        }
        ret[r] = s;
    }
    ret
}

/// proj3d.world_transformation：数据范围 → [0,1]³（pb_aspect=Some 时 → [0,aspect]³）。
pub fn world_transformation(
    (xmin, xmax): (f64, f64),
    (ymin, ymax): (f64, f64),
    (zmin, zmax): (f64, f64),
    pb_aspect: Option<(f64, f64, f64)>,
) -> Mat4 {
    let (mut dx, mut dy, mut dz) = (xmax - xmin, ymax - ymin, zmax - zmin);
    if let Some((ax, ay, az)) = pb_aspect {
        dx /= ax;
        dy /= ay;
        dz /= az;
    }
    [
        [1.0 / dx, 0.0, 0.0, -xmin / dx],
        [0.0, 1.0 / dy, 0.0, -ymin / dy],
        [0.0, 0.0, 1.0 / dz, -zmin / dz],
        [0.0, 0.0, 0.0, 1.0],
    ]
}

/// proj3d._view_axes：eye/R/V/roll → u,v,w（屏幕右/上/外单位向量）。
pub fn view_axes(eye: [f64; 3], r: [f64; 3], v_up: [f64; 3]) -> ([f64; 3], [f64; 3], [f64; 3]) {
    let sub = |a: [f64; 3], b: [f64; 3]| [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    let cross = |a: [f64; 3], b: [f64; 3]| {
        [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]
    };
    let norm = |a: [f64; 3]| (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt();
    let w = sub(eye, r);
    let nw = norm(w);
    let w = [w[0] / nw, w[1] / nw, w[2] / nw];
    let mut u = cross(v_up, w);
    let nu = norm(u);
    u = [u[0] / nu, u[1] / nu, u[2] / nu];
    let v = cross(w, u);
    (u, v, w)
}

/// proj3d._view_transformation_uvw。
fn view_transformation_uvw(u: [f64; 3], v: [f64; 3], w: [f64; 3], eye: [f64; 3]) -> Mat4 {
    let mut mr = mat_identity();
    mr[0] = [u[0], u[1], u[2], 0.0];
    mr[1] = [v[0], v[1], v[2], 0.0];
    mr[2] = [w[0], w[1], w[2], 0.0];
    let mut mt = mat_identity();
    mt[0][3] = -eye[0];
    mt[1][3] = -eye[1];
    mt[2][3] = -eye[2];
    mat_mul(&mr, &mt)
}

/// proj3d._persp_transformation（focal_length 默认 1）。
fn persp_transformation(zfront: f64, zback: f64, focal_length: f64) -> Mat4 {
    let e = focal_length;
    let a = 1.0;
    let b = (zfront + zback) / (zfront - zback);
    let c = -2.0 * (zfront * zback) / (zfront - zback);
    [
        [e, 0.0, 0.0, 0.0],
        [0.0, e / a, 0.0, 0.0],
        [0.0, 0.0, b, c],
        [0.0, 0.0, -1.0, 0.0],
    ]
}

/// mpl Axes3D.get_proj 合成的完整投影。
pub struct Proj3d {
    m: Mat4,
    /// 屏幕外法向（朝观察者）——pane 背面选择用
    pub w: [f64; 3],
    /// 世界盒尺寸（= box_aspect，单位盒缩放后）
    pub box_size: [f64; 3],
}

impl Proj3d {
    /// axes3d.py get_proj：M = persp @ viewM(eye_focal) @ worldM。
    ///
    /// box_aspect 归一化（2026-12-21——对齐 mpl set_box_aspect）：mpl 对默认
    /// (4,4,3) 做 `aspect *= 1.8294640721620434 * 25/24 / norm(aspect)`，得
    /// [1.1905,1.1905,0.8929]（world box 量级 ~1.19）。rs 此前直接用未归一化
    /// (4,4,3)（量级 4，3.36× 于 mpl）→ 眼睛 dist=10 相对盒子更近→透视过强→
    /// z 轴脊线倾角 8° vs mpl 2.6°（xz/yz 面 z 向网格线随之倾斜）。归一化保持
    /// 4:4:3 比例不变、仅校准量级至 mpl 观感——z 轴近垂直、网格线垂直。
    pub fn build(
        xr: (f64, f64),
        yr: (f64, f64),
        zr: (f64, f64),
        elev_deg: f64,
        azim_deg: f64,
        box_aspect: (f64, f64, f64),
        dist: f64,
        focal_length: f64,
    ) -> Self {
        // mpl set_box_aspect 归一化：aspect *= 1.8294640721620434 * 25/24 / norm
        let ba_norm = (box_aspect.0 * box_aspect.0
            + box_aspect.1 * box_aspect.1
            + box_aspect.2 * box_aspect.2)
            .sqrt()
            .max(1e-12);
        let ba_scale = 1.8294640721620434 * 25.0 / 24.0 / ba_norm;
        let box_aspect = (
            box_aspect.0 * ba_scale,
            box_aspect.1 * ba_scale,
            box_aspect.2 * ba_scale,
        );
        let world_m = world_transformation(xr, yr, zr, Some(box_aspect));
        let r = [0.5 * box_aspect.0, 0.5 * box_aspect.1, 0.5 * box_aspect.2];
        let elev = elev_deg.to_radians();
        let azim = azim_deg.to_radians();
        let ps = [elev.cos() * azim.cos(), elev.cos() * azim.sin(), elev.sin()];
        let eye = [
            r[0] + dist * ps[0],
            r[1] + dist * ps[1],
            r[2] + dist * ps[2],
        ];
        // V = 竖直轴（默认 z 向上；roll=0 不旋转）
        let (u, v, w) = view_axes(eye, r, [0.0, 0.0, 1.0]);
        let eye_focal = [
            r[0] + dist * ps[0] * focal_length,
            r[1] + dist * ps[1] * focal_length,
            r[2] + dist * ps[2] * focal_length,
        ];
        let view_m = view_transformation_uvw(u, v, w, eye_focal);
        let persp_m = persp_transformation(-dist, dist, focal_length);
        let m0 = mat_mul(&view_m, &world_m);
        let m = mat_mul(&persp_m, &m0);
        Self {
            m,
            w,
            box_size: [box_aspect.0, box_aspect.1, box_aspect.2],
        }
    }

    /// 数据点 → NDC（x/w, y/w；y 向上；z 为深度，仅供排序参考）。
    pub fn project(&self, p: (f64, f64, f64)) -> (f64, f64, f64) {
        let q = mat_vec(&self.m, [p.0, p.1, p.2, 1.0]);
        (q[0] / q[3], q[1] / q[3], q[2] / q[3])
    }

    /// 数据点 → 屏幕像素（rect = (x0, y_top, w, h)，y 向下；NDC [-1,1]² 拉伸到矩形）。
    /// 注意：mpl 实际用固定尺度（NDC→像素 ~2081px/单位 @dpi100）而非 [-1,1]→矩形，
    /// 调用方应使用 autofit 映射（测 8 角 NDC 跨度等比缩放到目标占比）。
    pub fn project_px(&self, p: (f64, f64, f64), rect: (f64, f64, f64, f64)) -> (f64, f64, f64) {
        let (nx, ny, nz) = self.project(p);
        let (rx, ry, rw, rh) = rect;
        let cx = rx + rw / 2.0;
        let cy = ry + rh / 2.0;
        (cx + nx * rw / 2.0, cy - ny * rh / 2.0, nz)
    }
}

/// mpl MaxNLocator 风格 nice-step 刻度：步长取 {1,2,2.5,5}×10^k 中
/// 「落在 [lo,hi] 内的刻度数 ≤ max_ticks」的最细档；返回 (step, ticks)。
pub fn nice_ticks(lo: f64, hi: f64, max_ticks: usize) -> (f64, Vec<f64>) {
    let span = (hi - lo).abs().max(f64::EPSILON);
    let nice = [1.0f64, 2.0, 2.5, 5.0];
    let mut best: Option<f64> = None;
    for decade in -6..9i32 {
        let base = 10f64.powi(decade);
        for &n in &nice {
            let step = n * base;
            let first = (lo / step).ceil();
            let last = (hi / step).floor();
            let count = (last - first + 1.0).max(0.0) as usize;
            if count >= 2 && count <= max_ticks {
                // 取最细（step 最小）且满足档位约束的档
                match best {
                    None => best = Some(step),
                    Some(b) if step < b => best = Some(step),
                    _ => {}
                }
            }
        }
    }
    let step = best.unwrap_or(span);
    let first = (lo / step).ceil();
    let last = (hi / step).floor();
    let mut ticks = Vec::new();
    let mut k = first;
    while k <= last {
        ticks.push(k * step);
        k += 1.0;
    }
    (step, ticks)
}

/// mpl axis3d.Axis._PLANES：6 个单位立方体面（每轴 2 个平行面，角点索引）。
/// 角点编号与 mpl _transformed_cube 生成顺序一致（z 面分组）：
///   k 0-3 = z=min 环 (min,min)→(max,min)→(max,max)→(min,max)；k 4-7 = z=max 环同序。
///   即 iz=k/4，环内 ix=[0,1,1,0][k%4]、iy=[0,0,1,1][k%4]。
///   yz 面: (0,3,7,4),(1,2,6,5) | xz 面: (0,1,5,4),(3,2,6,7) | xy 面: (0,1,2,3),(4,5,6,7)
const PLANES: [[usize; 4]; 6] = [
    [0, 3, 7, 4],
    [1, 2, 6, 5],
    [0, 1, 5, 4],
    [3, 2, 6, 7],
    [0, 1, 2, 3],
    [4, 5, 6, 7],
];

/// mpl axis3d.Axis._get_coord_info 的 highs 判定：每轴两平行面中「投影 NDC z
/// 更小（更近相机）」的一面为 high（mpl means_z0 < means_z1，z = 透视除法后的
/// 第三分量）。返回 [high_x, high_y, high_z]。proj: 已构建的投影。
pub fn compute_highs(proj: &Proj3d, bounds: [(f64, f64); 3]) -> [bool; 3] {
    // 8 角点投影 NDC（与 mpl _transformed_cube 同款顺序——z 面分组：k 0-3 = z=min
    // 环 (min,min)→(max,min)→(max,max)→(min,max)，k 4-7 = z=max 环同序；PLANES
    // 索引依赖此顺序——位掩码顺序（k&1=x）与 PLANES 不匹配致非默认视角 highs 错）。
    // clippy 1.101 needless_range_loop 修复：环序计算需同时用 k 的商/余数，改用
    // enumerate 迭代器形式满足 lint（语义逐字节不变）。
    let mut corner_ndc = [(0.0f64, 0.0f64, 0.0f64); 8];
    for (k, slot) in corner_ndc.iter_mut().enumerate() {
        let iz = k / 4; // 0/1：z 面
        let r = k % 4; // 环内位置
        let ix = [0.0f64, 1.0, 1.0, 0.0][r]; // mpl 环序 x 位
        let iy = [0.0f64, 0.0, 1.0, 1.0][r]; // mpl 环序 y 位
        let p = (
            if ix != 0.0 { bounds[0].1 } else { bounds[0].0 },
            if iy != 0.0 { bounds[1].1 } else { bounds[1].0 },
            if iz != 0 { bounds[2].1 } else { bounds[2].0 },
        );
        *slot = proj.project(p);
    }
    // 每轴两平行面（PLANES[2i]/[2i+1]）平均 NDC z 比较——mpl 语义：z 小 = 近
    let mut highs = [false; 3];
    for i in 0..3 {
        let m0: f64 = PLANES[2 * i].iter().map(|&k| corner_ndc[k].2).sum::<f64>() / 4.0;
        let m1: f64 = PLANES[2 * i + 1]
            .iter()
            .map(|&k| corner_ndc[k].2)
            .sum::<f64>()
            / 4.0;
        highs[i] = m0 < m1; // mpl means_z0 < means_z1
    }
    highs
}

/// mpl axis3d.Axis._get_axis_line_edge_points（default position 分支精确移植）。
/// 算法（ground-truth 探针逐轴验证，_vertical_axis=2 → mm=[minmax,maxmin]）：
///   edge_point_0 = minmax（coord juggled[0] ← maxmin[juggled[0]]）
///   edge_point_1 = edge_point_0（coord juggled[1] ← maxmin[juggled[1]]）
///   minmax[a] = highs[a] ? max : min；maxmin = 反向。
///   juggled（_AXINFO）：x=(1,0,2), y=(0,1,2), z=(0,2,1)。
/// 默认视角（highs=[F,T,F]）ground-truth：
///   x 边 (min_x, min_y, min_z)→(max_x, min_y, min_z)
///   y 边 (max_x, max_y, min_z)→(max_x, min_y, min_z)
///   z 边 (max_x, max_y, min_z)→(max_x, max_y, max_z)——右前垂直边（屏幕垂直）
pub fn tick_edge_points(
    axis_idx: usize,
    highs: &[bool; 3],
    limits: [(f64, f64); 3],
) -> ((f64, f64, f64), (f64, f64, f64)) {
    let mins = [limits[0].0, limits[1].0, limits[2].0];
    let maxs = [limits[0].1, limits[1].1, limits[2].1];
    let minmax = [
        if highs[0] { maxs[0] } else { mins[0] },
        if highs[1] { maxs[1] } else { mins[1] },
        if highs[2] { maxs[2] } else { mins[2] },
    ];
    let maxmin = [
        if highs[0] { mins[0] } else { maxs[0] },
        if highs[1] { mins[1] } else { maxs[1] },
        if highs[2] { mins[2] } else { maxs[2] },
    ];
    let juggled: [[usize; 3]; 3] = [[1, 0, 2], [0, 1, 2], [0, 2, 1]];
    let jg = juggled[axis_idx];
    let mut e0 = minmax;
    e0[jg[0]] = maxmin[jg[0]];
    let mut e1 = e0;
    e1[jg[1]] = maxmin[jg[1]];
    ((e0[0], e0[1], e0[2]), (e1[0], e1[1], e1[2]))
}

/// mpl _get_updated_ticks 的标签偏移量：(tick.pad + default_label_offset=8) ×
/// deltas_per_point × deltas，deltas_per_point = 48 / (72×(轴宽+高)英寸)，
/// deltas = (max-min)×0.08（_calc_centers_deltas）。返回各轴 labeldeltas。
pub fn tick_label_deltas(limits: [(f64, f64); 3], ax_w_in: f64, ax_h_in: f64) -> [f64; 3] {
    let ax_points = 72.0 * (ax_w_in + ax_h_in);
    let deltas_per_point = 48.0 / ax_points.max(1e-9);
    // mpl tick.get_pad() 默认 3.5（xtick.major.pad）+ default_label_offset 8；
    // ×1.9——2026-12-21 用户要求刻度数字离轴间距在 mpl 基准上再大 90%
    let pad_pts = (3.5 + 8.0) * 1.9;
    limits.map(|(lo, hi)| pad_pts * deltas_per_point * (hi - lo) * 0.08)
}

/// mpl _get_tickdir（_vertical_axis=2 默认行 [1,0,0]）：x 轴 tick 沿 y、y/z 轴
/// tick 沿 x。ground-truth 探针验证（x:tickdir=1, y:tickdir=0, z:tickdir=0）。
pub fn tick_dirs_vertical_z() -> [usize; 3] {
    [1, 0, 0]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_proj_axis_directions_match_mpl() {
        // mpl 默认视角 (elev=30, azim=-60) 的轴屏幕方向基准（NDC，y 向上）：
        // 数值由 debug/calib_view.py 的 mpl 复刻计算（y 向下基准取反）：
        //   x: (0.919, -0.394)  y: (0.784, 0.621)  z: (-0.170, 0.985)
        let proj = Proj3d::build(
            (0.0, 1.0),
            (0.0, 1.0),
            (0.0, 1.0),
            30.0,
            -60.0,
            DEF_BOX_ASPECT,
            DEF_DIST,
            DEF_FOCAL,
        );
        let o = proj.project((0.0, 0.0, 0.0));
        let dx = proj.project((1.0, 0.0, 0.0));
        let dy = proj.project((0.0, 1.0, 0.0));
        let dz = proj.project((0.0, 0.0, 1.0));
        let norm = |a: (f64, f64, f64), o: (f64, f64, f64)| {
            let (vx, vy, _) = (a.0 - o.0, a.1 - o.1, a.2 - o.2);
            let l = (vx * vx + vy * vy).sqrt();
            (vx / l, vy / l)
        };
        let (ux, uy) = norm(dx, o);
        let (vx2, vy2) = norm(dy, o);
        let (wx, wy) = norm(dz, o);
        // 方向象限与近似角度校验（透视下有轻微形变，容差 0.15）
        assert!(ux > 0.5 && uy < -0.1, "x 应朝右下: ({ux:.3}, {uy:.3})");
        assert!(vx2 > 0.5 && vy2 > 0.3, "y 应朝右上: ({vx2:.3}, {vy2:.3})");
        assert!(wx.abs() < 0.4 && wy > 0.7, "z 应朝上: ({wx:.3}, {wy:.3})");
    }

    #[test]
    fn test_nice_ticks_matches_mpl_scene() {
        // 对比场景：x/y 范围 [0,1] → 0.2 步长 6 档；z 范围 [-1,1] → 0.25 步长 9 档
        let (_, xt) = nice_ticks(0.0, 1.0, 9);
        assert_eq!(xt.len(), 6, "x ticks: {xt:?}");
        assert!((xt[1] - 0.2).abs() < 1e-9);
        let (_, zt) = nice_ticks(-1.0, 1.0, 9);
        assert_eq!(zt.len(), 9, "z ticks: {zt:?}");
        assert!((zt[1] - -0.75).abs() < 1e-9);
    }

    #[test]
    fn test_world_transformation_unit_cube() {
        let m = world_transformation((0.0, 2.0), (0.0, 4.0), (-1.0, 1.0), None);
        let q = mat_vec(&m, [1.0, 2.0, 0.0, 1.0]);
        assert!(
            (q[0] - 0.5).abs() < 1e-9 && (q[1] - 0.5).abs() < 1e-9 && (q[2] - 0.5).abs() < 1e-9
        );
    }
}
