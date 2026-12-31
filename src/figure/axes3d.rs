//! 3D 坐标轴（Axes3D）：plot3D/scatter3D/plot_surface 的最小实现。
//!
//! 渲染基于 plotters 的 `build_cartesian_3d`（与 2D 共用 DrawingBackend——
//! RgbBufferBackend/SVGBackend 均可直接构建 3D chart）。
//! 子集（记录）：3D 轴占满整个 figure（多 3D 子图布局未接线）、
//! scatter 渲染为小十字线段、plot_surface 渲染为网格线框（wireframe）。

use crate::utils::mathtext::{HAlign, VAlign};
use plotters::coord::Shift;
use plotters::prelude::*;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;

/// 解析颜色字符串（"C0"/名称/"#rrggbb"）为 plotters 颜色，失败回退黑色。
fn resolve_color(name: &str, idx: usize) -> RGBColor {
    crate::core::colors::parse_color(name, idx)
        .map(crate::core::colors::to_plotters_color)
        .unwrap_or(RGBColor(0, 0, 0))
}

#[pyclass]
pub struct Axes3D {
    // lines: (点列 (x,y,z), 颜色, 线宽)
    pub lines: Vec<(Vec<(f64, f64, f64)>, String, f64)>,
    // scatters: (点列, 颜色, 点大小)
    pub scatters: Vec<(Vec<(f64, f64, f64)>, String, f64)>,
    // surfaces: (x 网格, y 网格, Z 值网格 [j][i], 颜色, filled——false 为纯线框, alpha 透明度)
    pub surfaces: Vec<(Vec<f64>, Vec<f64>, Vec<Vec<f64>>, String, bool, f64)>,
    pub xlim: Option<(f64, f64)>,
    pub ylim: Option<(f64, f64)>,
    pub zlim: Option<(f64, f64)>,
    pub title: Option<String>,
    pub title_fontsize: Option<f64>,
    pub xlabel: Option<String>,
    pub ylabel: Option<String>,
    pub zlabel: Option<String>,
    /// 视角：仰角与方位角（单位为度，mpl Axes3D.view_init 语义——
    /// 自定义投影管线 Proj3d::build 直接消费）
    pub elev: f64,
    pub azim: f64,
    /// 子图网格位置 (nrows, ncols, index)——None 占满整个 figure
    pub cell: Option<(usize, usize, usize)>,
    /// 是否绘制最近曲面的颜色条（fig.colorbar 等价物）
    pub colorbar_flag: bool,
}

impl Default for Axes3D {
    fn default() -> Self {
        Axes3D::new()
    }
}

// ==================== plotters 原生 3D 渲染（build_cartesian_3d + SurfaceSeries/LineSeries/PointSeries） ====================

impl Axes3D {
    /// 内部构造（figure.rs 的 add_subplot_3d 使用——pymethods 的 #[new] 委托至此）。
    pub fn new() -> Self {
        Axes3D {
            lines: Vec::new(),
            scatters: Vec::new(),
            surfaces: Vec::new(),
            xlim: None,
            ylim: None,
            zlim: None,
            title: None,
            title_fontsize: None,
            colorbar_flag: false,
            xlabel: None,
            ylabel: None,
            zlabel: None,
            // 视角：mpl 默认 (elev=30°, azim=-60°)——Proj3d::build 直接消费（度）
            elev: 30.0,
            azim: -60.0,
            cell: None,
        }
    }
}

#[pymethods]
impl Axes3D {
    #[new]
    fn py_new() -> Self {
        Axes3D::new()
    }

    /// mpl Axes3D.plot（plot3D）：3D 折线。
    #[pyo3(signature = (x, y, z, color=None, linewidth=None))]
    fn plot3d(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        z: Vec<f64>,
        color: Option<String>,
        linewidth: Option<f64>,
    ) -> PyResult<()> {
        if x.len() != y.len() || x.len() != z.len() {
            return Err(PyValueError::new_err("x/y/z must be equal length"));
        }
        let pts: Vec<(f64, f64, f64)> = x
            .into_iter()
            .zip(y)
            .zip(z)
            .map(|((a, b), c)| (a, b, c))
            .collect();
        self.lines.push((
            pts,
            color.unwrap_or_else(|| "C0".to_string()),
            linewidth.unwrap_or(2.0),
        ));
        Ok(())
    }

    /// mpl Axes3D.scatter（scatter3D）：3D 散点。
    #[pyo3(signature = (x, y, z, color=None, sizes=None))]
    fn scatter3d(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        z: Vec<f64>,
        color: Option<String>,
        sizes: Option<f64>,
    ) -> PyResult<()> {
        if x.len() != y.len() || x.len() != z.len() {
            return Err(PyValueError::new_err("x/y/z must be equal length"));
        }
        let pts: Vec<(f64, f64, f64)> = x
            .into_iter()
            .zip(y)
            .zip(z)
            .map(|((a, b), c)| (a, b, c))
            .collect();
        self.scatters.push((
            pts,
            color.unwrap_or_else(|| "C0".to_string()),
            sizes.unwrap_or(36.0),
        ));
        Ok(())
    }

    /// mpl Axes3D.plot_surface：规则网格曲面（渲染为网格线框——wireframe 子集）。
    #[pyo3(signature = (x, y, z, cmap=None, alpha=None))]
    fn plot_surface(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        z: Vec<Vec<f64>>,
        cmap: Option<String>,
        alpha: Option<f64>,
    ) -> PyResult<()> {
        let ny = y.len();
        let nx = x.len();
        if z.len() != ny || z.iter().any(|r| r.len() != nx) {
            return Err(PyValueError::new_err("Z shape must match (len(y), len(x))"));
        }
        self.surfaces.push((
            x,
            y,
            z,
            cmap.unwrap_or_else(|| "viridis".to_string()),
            true,
            alpha.unwrap_or(1.0),
        ));
        Ok(())
    }

    /// mpl Axes3D.plot_wireframe：纯网格线框曲面（不填充）。
    #[pyo3(signature = (x, y, z, color=None))]
    fn plot_wireframe(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        z: Vec<Vec<f64>>,
        color: Option<String>,
    ) -> PyResult<()> {
        let ny = y.len();
        let nx = x.len();
        if z.len() != ny || z.iter().any(|r| r.len() != nx) {
            return Err(PyValueError::new_err("Z shape must match (len(y), len(x))"));
        }
        self.surfaces.push((
            x,
            y,
            z,
            color.unwrap_or_else(|| "viridis".to_string()),
            false,
            1.0,
        ));
        Ok(())
    }

    #[pyo3(signature = (t, fontsize=None))]
    fn set_title(&mut self, t: String, fontsize: Option<f64>) {
        self.title = Some(t);
        self.title_fontsize = fontsize;
    }

    /// 显示最近一个曲面的颜色条（fig.colorbar 等价物）。
    fn colorbar(&mut self) {
        self.colorbar_flag = true;
    }
    fn set_xlabel(&mut self, t: String) {
        self.xlabel = Some(t);
    }
    fn set_ylabel(&mut self, t: String) {
        self.ylabel = Some(t);
    }
    fn set_zlabel(&mut self, t: String) {
        self.zlabel = Some(t);
    }
    fn set_xlim(&mut self, lo: f64, hi: f64) {
        self.xlim = Some((lo, hi));
    }
    fn set_ylim(&mut self, lo: f64, hi: f64) {
        self.ylim = Some((lo, hi));
    }
    fn set_zlim(&mut self, lo: f64, hi: f64) {
        self.zlim = Some((lo, hi));
    }

    /// mpl Axes3D.view_init(elev, azim)：设置视角（单位为度，与 mpl 一致；
    /// 自定义投影管线直接消费 elev/azim）。
    fn view_init(&mut self, elev: f64, azim: f64) {
        self.elev = elev;
        self.azim = azim;
    }

    /// 直接设置视角（单位为度，mpl 语义）。
    fn set_projection(&mut self, elev: f64, azim: f64) {
        self.elev = elev;
        self.azim = azim;
    }
}

impl Axes3D {
    /// 渲染 3D chart 到父区域（figure.rs 循环渲染 axes3d_list——
    /// 按 cell 网格位置 margin 派生子区域，父区域统一 present）。
    pub fn render<B: DrawingBackend>(
        &self,
        root: &DrawingArea<B, Shift>,
        font_scale: f64,
        fig_w: u32,
        fig_h: u32,
    ) -> PyResult<()>
    where
        B::ErrorType: 'static,
    {
        // mpl 数据范围→单位盒；字号基准 font_scale = dpi/72（tick 10pt/轴标签 12pt/标题 12pt）
        // 数据边界（自动 or 显式）
        let mut all_pts: Vec<(f64, f64, f64)> = Vec::new();
        for (pts, _, _) in &self.lines {
            all_pts.extend(pts.iter().copied());
        }
        for (pts, _, _) in &self.scatters {
            all_pts.extend(pts.iter().copied());
        }
        for (xs, ys, zz, _, _, _) in &self.surfaces {
            for (j, row) in zz.iter().enumerate() {
                for (i, zval) in row.iter().enumerate() {
                    let x = xs[i.min(xs.len() - 1)];
                    let y = ys[j.min(ys.len() - 1)];
                    all_pts.push((x, y, *zval));
                }
            }
        }
        fn auto_axis<I: Iterator<Item = f64> + Clone>(vals: I) -> (f64, f64) {
            let lo = vals.clone().fold(f64::INFINITY, f64::min);
            let hi = vals.fold(f64::NEG_INFINITY, f64::max);
            let pad = (hi - lo).abs().max(1e-9) * 0.05;
            (lo - pad, hi + pad)
        }
        fn to_pyerr(e: impl std::fmt::Display) -> PyErr {
            PyRuntimeError::new_err(format!("3D render failed: {}", e))
        }
        let (x0, x1) = self
            .xlim
            .unwrap_or_else(|| auto_axis(all_pts.iter().map(|p| p.0)));
        let (y0, y1) = self
            .ylim
            .unwrap_or_else(|| auto_axis(all_pts.iter().map(|p| p.1)));
        let (z0, z1) = self
            .zlim
            .unwrap_or_else(|| auto_axis(all_pts.iter().map(|p| p.2)));

        // ============ mpl 同款投影管线（手动渲染，复刻 mplot3d） ============
        // axes 矩形：mpl 默认 subplot 参数（left=0.125, right=0.9, bottom=0.11, top=0.88）；
        // 多 3D 子图时先按 cell 网格切分再在 cell 内套用同款参数。
        let (cl, cr, cb, ct) = match self.cell {
            Some((nr, nc, idx)) => {
                let ncols = nc.max(1);
                let nrows = nr.max(1);
                let col = idx.saturating_sub(1) % ncols;
                let row = idx.saturating_sub(1) / ncols;
                (
                    col as f64 / ncols as f64,
                    (col + 1) as f64 / ncols as f64,
                    1.0 - (row + 1) as f64 / nrows as f64,
                    1.0 - row as f64 / nrows as f64,
                )
            }
            None => (0.0, 1.0, 0.0, 1.0),
        };
        let fw = fig_w as f64;
        let fh = fig_h as f64;
        let lerp = |a: f64, b: f64, t: f64| a + (b - a) * t;
        // mpl 3D axes 矩形（ground-truth dump：figfrac left=0.2375 right=0.7875
        // bottom=0.11 top=0.88——比 2D 默认左右各收窄 0.1125 给刻度/z 标签留位）
        let ax_l = lerp(cl, cr, 0.2375) * fw;
        let ax_r = lerp(cl, cr, 0.7875) * fw;
        let ax_t = (1.0 - lerp(cb, ct, 0.88)) * fh;
        let ax_b = (1.0 - lerp(cb, ct, 0.11)) * fh;
        let rect = (ax_l, ax_t, ax_r - ax_l, ax_b - ax_t);

        // 投影：mpl get_proj 复刻（elev/azim 度、box_aspect 4:4:3、dist=10、focal=1）
        let proj = crate::figure::proj3d::Proj3d::build(
            (x0, x1),
            (y0, y1),
            (z0, z1),
            self.elev,
            self.azim,
            crate::figure::proj3d::DEF_BOX_ASPECT,
            crate::figure::proj3d::DEF_DIST,
            crate::figure::proj3d::DEF_FOCAL,
        );
        // autofit 映射：mpl 的 NDC→像素是固定尺度（ground-truth：~2081px/NDC @dpi100，
        // 内容占 axes 矩形 ~90% 居中）；此处测 8 角点 NDC 跨度等比缩放到同款占比，
        // 数据自适应且与 mpl 观感一致（避免 [-1,1]→矩形映射导致内容过小）。
        let (mut nmin_x, mut nmin_y) = (f64::INFINITY, f64::INFINITY);
        let (mut nmax_x, mut nmax_y) = (f64::NEG_INFINITY, f64::NEG_INFINITY);
        for &cx in &[x0, x1] {
            for &cy in &[y0, y1] {
                for &cz in &[z0, z1] {
                    let (nx, ny, _) = proj.project((cx, cy, cz));
                    nmin_x = nmin_x.min(nx);
                    nmax_x = nmax_x.max(nx);
                    nmin_y = nmin_y.min(ny);
                    nmax_y = nmax_y.max(ny);
                }
            }
        }
        let span = (nmax_x - nmin_x).max(nmax_y - nmin_y).max(1e-9);
        let zoom = 0.9 * rect.2.min(rect.3) / span;
        let ndc_cx = (nmin_x + nmax_x) / 2.0;
        let ndc_cy = (nmin_y + nmax_y) / 2.0;
        let rect_cx = rect.0 + rect.2 / 2.0;
        let rect_cy = rect.1 + rect.3 / 2.0;
        // 数据点 → 屏幕像素（root 区域绝对坐标，内容居中填满 ~90% 矩形）
        let ppx = |p: (f64, f64, f64)| {
            let (nx, ny, nz) = proj.project(p);
            (
                rect_cx + (nx - ndc_cx) * zoom,
                rect_cy - (ny - ndc_cy) * zoom,
                nz,
            )
        };
        // 深度（w·p，越大越靠近观察者）——画家算法排序键
        let depth_of = |p: (f64, f64, f64)| proj.w[0] * p.0 + proj.w[1] * p.1 + proj.w[2] * p.2;

        // 刻度（MaxNLocator 风格 nice-step，≤9 档——x/y 0.2 步长 6 档、z 0.25 步长 9 档，
        // 与 mpl 基准图一致）；小数位由步长决定（0.2→1 位、0.25→2 位）
        let (xstep, xticks) = crate::figure::proj3d::nice_ticks(x0, x1, 9);
        let (ystep, yticks) = crate::figure::proj3d::nice_ticks(y0, y1, 9);
        let (zstep, zticks) = crate::figure::proj3d::nice_ticks(z0, z1, 9);
        let xdec = decimals_of_step(xstep);
        let ydec = decimals_of_step(ystep);
        let zdec = decimals_of_step(zstep);

        // 盒子背/前面：背面由屏幕外法向 w 决定（观察者侧的近面不画 pane）
        let xb = if proj.w[0] > 0.0 { x0 } else { x1 };
        let yb = if proj.w[1] < 0.0 { y1 } else { y0 };
        let zb = if proj.w[2] > 0.0 { z0 } else { z1 };
        let xf = if proj.w[0] > 0.0 { x1 } else { x0 };
        let yf = if proj.w[1] < 0.0 { y0 } else { y1 };
        let zf = if proj.w[2] > 0.0 { z1 } else { z0 };

        // pane 背板：三个背面填浅灰（mpl pane 色），再画网格线与 pane 边框
        let pane_color = RGBColor(240, 240, 240);
        let grid_color = RGBColor(170, 170, 175);
        let panes: [[(f64, f64, f64); 4]; 3] = [
            [(xb, y0, z0), (xb, y1, z0), (xb, y1, z1), (xb, y0, z1)],
            [(x0, yb, z0), (x1, yb, z0), (x1, yb, z1), (x0, yb, z1)],
            [(x0, y0, zb), (x1, y0, zb), (x1, y1, zb), (x0, y1, zb)],
        ];
        for pane in panes {
            let mut q = [(0.0f64, 0.0f64); 4];
            for k in 0..4 {
                let (px, py, _) = ppx(pane[k]);
                q[k] = (px, py);
            }
            fill_quad(root, q, pane_color, 1.0).map_err(to_pyerr)?;
            for k in 0..4 {
                stroke_px(
                    root,
                    q[k],
                    q[(k + 1) % 4],
                    ShapeStyle::from(&grid_color).stroke_width(1),
                )
                .map_err(to_pyerr)?;
            }
        }
        // 网格线：各背面上刻度位置的横/竖线（mpl light_grid）
        let grid_line = |a: (f64, f64, f64), b: (f64, f64, f64)| {
            let (pa, qa, _) = ppx(a);
            let (pb, qb, _) = ppx(b);
            stroke_px(
                root,
                (pa, qa),
                (pb, qb),
                ShapeStyle::from(&grid_color).stroke_width(1),
            )
            .map_err(to_pyerr)
        };
        for t in &zticks {
            grid_line((xb, y0, *t), (xb, y1, *t))?;
            grid_line((x0, yb, *t), (x1, yb, *t))?;
        }
        for t in &yticks {
            grid_line((xb, *t, z0), (xb, *t, z1))?;
            grid_line((x0, *t, zb), (x1, *t, zb))?;
        }
        for t in &xticks {
            grid_line((*t, yb, z0), (*t, yb, z1))?;
            grid_line((*t, y0, zb), (*t, y1, zb))?;
        }

        // ============ 数据图元：面片/线框/线/点统一收集 → 深度排序（画家算法）→ 绘制 ============
        enum Prim {
            /// 凸四边形（屏幕坐标）+ 填充色 + 透明度
            Quad([(f64, f64); 4], RGBColor, f64),
            /// 折线（屏幕坐标）+ 颜色 + 线宽（像素）
            Line(Vec<(f64, f64)>, RGBColor, f64),
            /// 散点（屏幕圆心, 半径像素）+ 颜色
            Dot((f64, f64), RGBColor, f64),
        }
        let mut prims: Vec<(f64, Prim)> = Vec::new();

        for (gx, gy, zz, cmap_name, filled, alpha) in &self.surfaces {
            if *filled {
                // surface：每面片按 4 角平均 z 经 cmap 着色（mpl plot_surface 同款）
                let zmin = zz.iter().flatten().cloned().fold(f64::INFINITY, f64::min);
                let zmax = zz
                    .iter()
                    .flatten()
                    .cloned()
                    .fold(f64::NEG_INFINITY, f64::max);
                let zspan = (zmax - zmin).abs().max(1e-12);
                for j in 0..zz.len().saturating_sub(1) {
                    for i in 0..gx.len().saturating_sub(1) {
                        let corners = [
                            (gx[i], gy[j], zz[j][i]),
                            (gx[i + 1], gy[j], zz[j][i + 1]),
                            (gx[i + 1], gy[j + 1], zz[j + 1][i + 1]),
                            (gx[i], gy[j + 1], zz[j + 1][i]),
                        ];
                        let zmean = corners.iter().map(|c| c.2).sum::<f64>() / 4.0;
                        let t = ((zmean - zmin) / zspan).clamp(0.0, 1.0);
                        let color = crate::core::colormap::colormap_color(cmap_name, t);
                        let mut dsum = 0.0;
                        let mut q = [(0.0f64, 0.0f64); 4];
                        for (k, c) in corners.iter().enumerate() {
                            let (px, py, _) = ppx(*c);
                            q[k] = (px, py);
                            dsum += depth_of(*c);
                        }
                        prims.push((dsum / 4.0, Prim::Quad(q, color, *alpha)));
                    }
                }
            } else {
                // wireframe：行/列双向网格线（mpl plot_wireframe 同款，细线 1pt）
                let wf_color = resolve_color(cmap_name, 0);
                let mut push_line = |pts3: &[(f64, f64, f64)]| {
                    let mut dsum = 0.0;
                    let mut q = Vec::with_capacity(pts3.len());
                    for c in pts3 {
                        let (px, py, _) = ppx(*c);
                        q.push((px, py));
                        dsum += depth_of(*c);
                    }
                    prims.push((
                        dsum / pts3.len().max(1) as f64,
                        Prim::Line(q, wf_color, font_scale),
                    ));
                };
                for (j, row) in zz.iter().enumerate() {
                    let pts3: Vec<(f64, f64, f64)> = row
                        .iter()
                        .enumerate()
                        .map(|(i, z)| (gx[i.min(gx.len() - 1)], gy[j.min(gy.len() - 1)], *z))
                        .collect();
                    push_line(&pts3);
                }
                for i in 0..gx.len() {
                    let pts3: Vec<(f64, f64, f64)> = zz
                        .iter()
                        .enumerate()
                        .map(|(j, row)| (gx[i], gy[j.min(gy.len() - 1)], row[i.min(row.len() - 1)]))
                        .collect();
                    push_line(&pts3);
                }
            }
        }

        // lines：3D 折线（mpl plot3d 同款，默认线宽 2pt）
        for (pts, color, lw) in &self.lines {
            let c = resolve_color(color, 0);
            let mut dsum = 0.0;
            let mut q = Vec::with_capacity(pts.len());
            for p in pts {
                let (px, py, _) = ppx(*p);
                q.push((px, py));
                dsum += depth_of(*p);
            }
            prims.push((
                dsum / pts.len().max(1) as f64,
                Prim::Line(q, c, lw * font_scale),
            ));
        }

        // scatters：3D 散点（mpl scatter 默认 s=lines.markersize²=36 → 半径 px = sqrt(s/π)*font_scale）
        for (pts, color, s) in &self.scatters {
            let c = resolve_color(color, 0);
            let r = (s.max(1.0) / std::f64::consts::PI).sqrt() * font_scale;
            for p in pts {
                let (px, py, _) = ppx(*p);
                prims.push((depth_of(*p), Prim::Dot((px, py), c, r)));
            }
        }

        // 画家算法：远→近绘制（稳定排序保持同深度插入序）
        prims.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
        for (_, prim) in &prims {
            match prim {
                Prim::Quad(q, c, a) => fill_quad(root, *q, *c, *a).map_err(to_pyerr)?,
                Prim::Line(pts, c, w) => {
                    let style = ShapeStyle::from(c).stroke_width((w.round().max(1.0)) as u32);
                    root.draw(&plotters::element::PathElement::new(
                        pts.iter()
                            .map(|p| (p.0.round() as i32, p.1.round() as i32))
                            .collect::<Vec<_>>(),
                        style,
                    ))
                    .map_err(to_pyerr)?;
                }
                Prim::Dot((cx, cy), c, r) => {
                    let style = ShapeStyle::from(c).filled();
                    root.draw(&plotters::element::Circle::new(
                        (cx.round() as i32, cy.round() as i32),
                        (r.round().max(1.0)) as i32,
                        style,
                    ))
                    .map_err(to_pyerr)?;
                }
            }
        }

        // ============ 轴脊线（黑色，前面角三边）+ 刻度线 + 刻度数字 ============
        // 字号统一走 2D 同款 scale_font 体系（含 figsize 自适应因子：小图字小、大图字大；
        // 0.8 系数与 DEFAULT_FONT_SCALE 加成已内含）——基准 pt 对齐 2D：标题 12/轴标签
        // 12/刻度 10（2026-12-19 对齐 mpl 默认——此前标题 9.6 为特有缩小档）。
        let f_title = crate::figure::axes::scale_font(
            self.title_fontsize.unwrap_or(12.0) * crate::figure::axes::DEFAULT_FONT_SCALE,
            font_scale,
        );
        // 基准 pt 对齐 2D 实测带高（dpi100 默认图：标题 16px/轴标签 ~15px/刻度 ~12px；
        // scale_font = size×2×figsize×0.8 → 13/12/10 base）。刻度另受密度自适应收缩。
        let f_label = crate::figure::axes::scale_font(
            12.0 * crate::figure::axes::DEFAULT_FONT_SCALE,
            font_scale,
        );
        let f_tick_base = crate::figure::axes::scale_font(
            10.0 * crate::figure::axes::DEFAULT_FONT_SCALE,
            font_scale,
        );
        // 三轴统一刻度字号（2026-12-21——对齐 mpl font.size 全轴一致）：此前每轴按
        // 最密刻度间距独立收缩（tick_font/min_gap_of）致 z 轴垂直刻度间距小→字号被
        // 压小、三轴不一，且径向间距随字号漂移。mpl 3D 刻度不分轴收缩、统一字号。
        let f_tick = f_tick_base;
        let black = RGBColor(0, 0, 0);
        let spine_w = (font_scale).round().max(1.0) as u32; // mpl 脊线 ~1pt
        // ============ mpl 刻度定位忠实移植（2026-12-21）============
        // 旧实现用 w 向量选背面 + 屏幕法向启发式，默认视角下三处错位：x 刻度压
        // 底面网格线、y 刻度贴轴、z 刻度斜排（z 边选错面）。mpl 真实算法（ground-
        // truth 探针验证，elev=30/azim=-60, highs=[F,T,F]）：
        //   x 边 (min_x, near_y, min_z)→(max_x, near_y, min_z)  底面前侧边
        //   y 边 (near_x, min_y, min_z)→(near_x, max_y, min_z)  底面右侧边
        //   z 边 (near_x, near_y, min_z)→(near_x, near_y, max_z) 右前垂直边
        // near(a) = highs[a] ? max : min；highs = 平行面中屏幕投影更近观察者侧。
        let limits = [(x0, x1), (y0, y1), (z0, z1)];
        let highs = crate::figure::proj3d::compute_highs(&proj, limits);
        let (x_e0, x_e1) = crate::figure::proj3d::tick_edge_points(0, &highs, limits);
        let (y_e0, y_e1) = crate::figure::proj3d::tick_edge_points(1, &highs, limits);
        let (z_e0, z_e1) = crate::figure::proj3d::tick_edge_points(2, &highs, limits);
        // mpl tickdelta = deltas[tickdir] × (highs ? +1 : -1)——tickdir（_get_tickdir
        // _vertical_axis=2 默认行 [1,0,0]，ground-truth 探针验证）：x 轴=1(y)、
        // y/z 轴=0(x)。
        let centers = [(x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0];
        let scale08 = |lo: f64, hi: f64| (hi - lo) * 0.08; // mpl _calc_centers_deltas scale=0.08
        let deltas = [scale08(x0, x1), scale08(y0, y1), scale08(z0, z1)];
        let tick_dirs = crate::figure::proj3d::tick_dirs_vertical_z();
        let td_of = |axis_idx: usize| {
            let td = tick_dirs[axis_idx];
            if highs[td] { deltas[td] } else { -deltas[td] }
        };
        // y 轴刻度横移（2026-12-21 用户要求）：数字沿 y 轴大值方向（屏幕空间）横移
        // 20% 相邻刻度间距。方向判定（2026-12-21 修复）：比较边两端点的真实 y 坐标
        // 值（y_e0.1 vs y_e1.1）定大值端——旧投影比较 proj1>=proj0 恒真（投影方向
        // 即 e0→e1 本身，proj1-proj0=|e1-e0|>0），方向退化为依赖 e0/e1 arbitrary
        // 顺序而非真实值，致横移方向错乱。
        let (ye_a, ye_b) = if y_e1.1 >= y_e0.1 {
            (y_e0, y_e1) // ye_a = 小值端, ye_b = 大值端
        } else {
            (y_e1, y_e0)
        };
        let (yax_a, yay_a, _) = ppx(ye_a);
        let (yax_b, yay_b, _) = ppx(ye_b);
        let ylen = ((yax_b - yax_a).powi(2) + (yay_b - yay_a).powi(2))
            .sqrt()
            .max(1e-9);
        // 指向 y 大值端（小→大）
        let y_ux = (yax_b - yax_a) / ylen;
        let y_uy = (yay_b - yay_a) / ylen;
        // 相邻 y 刻度屏幕间距（前两个刻度值）
        let y_spacing = if yticks.len() >= 2 {
            let (a0, b0, _) = ppx((y_e0.0, yticks[0], y_e0.2));
            let (a1, b1, _) = ppx((y_e0.0, yticks[1], y_e0.2));
            let ddx = a1 - a0;
            let ddy = b1 - b0;
            (ddx * ddx + ddy * ddy).sqrt()
        } else {
            0.0
        };
        // 横移幅度 = 20% × 相邻刻度间距（屏幕像素）
        let y_slide_x = y_ux * y_spacing * 0.2;
        let y_slide_y = y_uy * y_spacing * 0.2;
        // z 轴刻度横移（2026-12-21 用户要求）：刻度值沿 z 小值方向（屏幕向下，z
        // 增大朝上故小值=下）横移 20% 相邻刻度间距。方向判定同 y 轴修复：比较边
        // 两端点真实 z 坐标值（z_e0.2 vs z_e1.2）定小值端，横移指向小值端。
        let (ze_a, ze_b) = if z_e1.2 >= z_e0.2 {
            (z_e1, z_e0) // ze_a = 大值端, ze_b = 小值端（横移指向 ze_b）
        } else {
            (z_e0, z_e1)
        };
        let (zax_a, yay_a, _) = ppx(ze_a);
        let (zax_b, yay_b, _) = ppx(ze_b);
        let zlen = ((zax_b - zax_a).powi(2) + (yay_b - yay_a).powi(2))
            .sqrt()
            .max(1e-9);
        // 指向 z 小值端（大→小）
        let z_ux = (zax_b - zax_a) / zlen;
        let z_uy = (yay_b - yay_a) / zlen;
        // 相邻 z 刻度屏幕间距
        let z_spacing = if zticks.len() >= 2 {
            let (a0, b0, _) = ppx((z_e0.0, z_e0.1, zticks[0]));
            let (a1, b1, _) = ppx((z_e0.0, z_e0.1, zticks[1]));
            let ddx = a1 - a0;
            let ddy = b1 - b0;
            (ddx * ddx + ddy * ddy).sqrt()
        } else {
            0.0
        };
        // 横移幅度 = 35% × 相邻刻度间距（2026-12-21 用户要求调大：20%→35%）
        let z_slide_x = z_ux * z_spacing * 0.35;
        let z_slide_y = z_uy * z_spacing * 0.35;
        // 脊线（刻度边黑色粗线）：mpl edgep1→edgep2
        for (a, b) in [(x_e0, x_e1), (y_e0, y_e1), (z_e0, z_e1)] {
            let (pa, qa, _) = ppx(a);
            let (pb, qb, _) = ppx(b);
            stroke_px(
                root,
                (pa, qa),
                (pb, qb),
                ShapeStyle::from(&black).stroke_width(spine_w),
            )
            .map_err(to_pyerr)?;
        }
        // 刻度线 + 刻度数字（mpl _get_updated_ticks 精确移植）：
        //   tick 线：(轴=t, tickdir=edge+0.1·td) ↔ (轴=t, tickdir=edge−0.2·td)
        //   数字锚点：pos=(轴=t, 余坐标=edge)，再 _move_from_center——除轴自身外
        //   两坐标各 + copysign(1, coord−center)×labeldeltas（含 tickdir 坐标与
        //   第三坐标——此前只移第三坐标致 x 刻度仍压网格线）。
        // labeldeltas = (pad 3.5 + 8) × deltas_per_point × deltas；deltas_per_point
        // = 48/(72×(轴宽+高)英寸)——dpi 在 render 签名中不可得，以 rect 像素 ÷72
        // 折算点（dpi 约掉，量纲正确）。
        let label_deltas =
            crate::figure::proj3d::tick_label_deltas(limits, rect.2 / 72.0, rect.3 / 72.0);
        // 对齐（ground-truth 目测 mpl 默认视角）：x=Center/Top（底边下方）、
        // y=Center/Top（底右边下方）、z=Left/Center（2026-12-21 用户要求刻度值
        // 移出轴外——Left 使文字从锚点向右延伸，配合 off 外推锚点即落在轴外侧；
        // 旧 Right 使文字向左折回压在轴线上）。
        // 其他视角沿用同套对齐（mpl 对齐随视角微调——子集记录，默认视角精确）。
        let tick_group = |e0: [f64; 3],
                          axis_idx: usize,
                          td: f64,
                          ticks: &[f64],
                          dec: usize,
                          fs: f64,
                          hal: HAlign,
                          val: VAlign|
         -> PyResult<()> {
            let tickdir = tick_dirs[axis_idx];
            let out_td = e0[tickdir] + 0.1 * td; // outward_factor=0.1
            let in_td = e0[tickdir] - 0.2 * td; // inward_factor=0.2
            // 数字偏移：除轴自身外两坐标 copysign(边值−center)×labeldeltas（_move_from_center）
            let mut off = [0.0f64; 3];
            for a in 0..3 {
                if a != axis_idx {
                    let s = if e0[a] - centers[a] >= 0.0 { 1.0 } else { -1.0 };
                    off[a] = s * label_deltas[a];
                }
            }
            for t in ticks {
                // tick 线两端（世界坐标：轴=i 取刻度值 t，tickdir 取 out/in）
                let mut p_out = e0;
                let mut p_in = e0;
                p_out[axis_idx] = *t;
                p_in[axis_idx] = *t;
                p_out[tickdir] = out_td;
                p_in[tickdir] = in_td;
                let (ax_, ay_, _) = ppx((p_out[0], p_out[1], p_out[2]));
                let (bx_, by_, _) = ppx((p_in[0], p_in[1], p_in[2]));
                stroke_px(
                    root,
                    (ax_, ay_),
                    (bx_, by_),
                    ShapeStyle::from(&black).stroke_width(spine_w),
                )
                .map_err(to_pyerr)?;
                // 数字锚点：边点（轴=刻度值，余坐标=边值）+ 双坐标 outward 偏移
                let mut lp = e0;
                lp[axis_idx] = *t;
                lp[0] += off[0];
                lp[1] += off[1];
                lp[2] += off[2];
                let (mut lx, mut ly, _) = ppx((lp[0], lp[1], lp[2]));
                // y 轴刻度数字屏幕空间横移（沿 y 大值方向 20% 刻度间距）
                if axis_idx == 1 {
                    lx += y_slide_x;
                    ly += y_slide_y;
                }
                // z 轴刻度数字屏幕空间横移（沿 z 小值方向 20% 刻度间距）
                if axis_idx == 2 {
                    lx += z_slide_x;
                    ly += z_slide_y;
                }
                // -0.0 归一（ceil×step 算术产生 -0.0，format 会显示 "-0.0"）
                let t_norm = if t.abs() < 1e-12 { 0.0 } else { *t };
                crate::utils::mathtext::draw_math_area(
                    root,
                    lx,
                    ly,
                    &format!("{:.*}", dec, t_norm),
                    fs,
                    black,
                    None,
                    hal,
                    val,
                    0.0,
                    false,
                )?;
            }
            Ok(())
        };
        tick_group(
            [x_e0.0, x_e0.1, x_e0.2],
            0,
            td_of(0),
            &xticks,
            xdec,
            f_tick,
            HAlign::Center,
            VAlign::Top,
        )?;
        tick_group(
            [y_e0.0, y_e0.1, y_e0.2],
            1,
            td_of(1),
            &yticks,
            ydec,
            f_tick,
            HAlign::Center,
            VAlign::Top,
        )?;
        tick_group(
            [z_e0.0, z_e0.1, z_e0.2],
            2,
            td_of(2),
            &zticks,
            zdec,
            f_tick,
            HAlign::Left,
            VAlign::Center,
        )?;

        // 轴标签定位（mpl _move_from_center 精确复刻）：标签锚点 = 刻度边中点 +
        // 除轴自身外两坐标各按 sign(坐标-中心) 移 frac×range（axis3d.py：
        // labeldeltas=(labelpad+21)×deltas_per_point×deltas，deltas=range_world×0.08，
        // (4+21)×0.08=2，deltas_per_point=48×font_scale/(rect_w+rect_h) → frac 跨轴相同）。
        // 旋转（get_rotate_label：len>4 沿投影轴方向；glyph_cache 逐像素，屏幕 y 向下）。
        let frac = 96.0 * font_scale / (rect.2 + rect.3);
        // 轴标签 outward 方向符号（沿用旧语义：刻度边 (yf,zb)/(xf,zb)/(xf,yb) 的
        // 外法向——y/z 取 front-back 符号，x 取 front 符号）
        let sx = if xf >= xb { 1.0 } else { -1.0 };
        let sy = if yf >= yb { 1.0 } else { -1.0 };
        let sz = if zf >= zb { 1.0 } else { -1.0 };
        let ox = frac * (x1 - x0);
        let oy = frac * (y1 - y0);
        let oz = frac * (z1 - z0);
        let edge_angle = |a: (f64, f64, f64), b: (f64, f64, f64)| {
            let (pa, qa, _) = ppx(a);
            let (pb, qb, _) = ppx(b);
            let (mut ex, mut ey) = (pb - pa, qb - qa);
            if ex < 0.0 {
                ex = -ex;
                ey = -ey;
            }
            ey.atan2(ex).to_degrees()
        };
        let ang_x = edge_angle((x0, yf, zb), (x1, yf, zb));
        let ang_y = edge_angle((xf, y0, zb), (xf, y1, zb));
        let ang_z = edge_angle((xf, yb, z0), (xf, yb, z1));
        let label_at = |base: (f64, f64, f64), off: (f64, f64, f64)| {
            let (px, py, _) = ppx((base.0 + off.0, base.1 + off.1, base.2 + off.2));
            (px, py)
        };
        if let Some(t) = &self.xlabel {
            // x 标签：边 (yf,zb) 中点 + y/z 双轴 outward 偏移
            let (lx, ly) = label_at(((x0 + x1) / 2.0, yf, zb), (0.0, sy * oy, -sz * oz));
            let ang = if t.chars().count() > 4 { ang_x } else { 0.0 };
            draw_axis_label(
                root,
                lx,
                ly,
                t,
                f_label,
                ang,
                HAlign::Center,
                VAlign::Center,
            )?;
        }
        if let Some(t) = &self.ylabel {
            // y 标签：边 (xf,zb) 中点 + x/z 双轴 outward 偏移
            let (lx, ly) = label_at((xf, (y0 + y1) / 2.0, zb), (sx * ox, 0.0, -sz * oz));
            let ang = if t.chars().count() > 4 { ang_y } else { 0.0 };
            draw_axis_label(
                root,
                lx,
                ly,
                t,
                f_label,
                ang,
                HAlign::Center,
                VAlign::Center,
            )?;
        }
        if let Some(t) = &self.zlabel {
            // z 标签：边 (xf,yb) 中点 + x/y 双轴 outward 偏移
            let (lx, ly) = label_at((xf, yb, (z0 + z1) / 2.0), (sx * ox, -sy * oy, 0.0));
            let ang = if t.chars().count() > 4 { ang_z } else { 0.0 };
            draw_axis_label(
                root,
                lx,
                ly,
                t,
                f_label,
                ang,
                HAlign::Center,
                VAlign::Center,
            )?;
        }

        // 标题：axes 矩形顶边上方居中（mpl 标题在 axes 上方；字号走 scale_font 统一体系）
        if let Some(t) = &self.title {
            crate::utils::mathtext::draw_math_area(
                root,
                rect.0 + rect.2 / 2.0,
                rect.1 - f_title * 0.45,
                t,
                f_title,
                black,
                None,
                HAlign::Center,
                VAlign::Bottom,
                0.0,
                false,
            )?;
        }

        // 颜色条：手动绘制（mpl fig.colorbar 等价物——axes 矩形右侧渐变条 + 刻度）
        let colorbar_target = self.colorbar_flag.then(|| {
            self.surfaces.last().map(|(_, _, zz, cmap_name, _, _)| {
                (
                    cmap_name,
                    zz.iter().flatten().cloned().fold(f64::INFINITY, f64::min),
                    zz.iter()
                        .flatten()
                        .cloned()
                        .fold(f64::NEG_INFINITY, f64::max),
                )
            })
        });
        if let Some(Some((cmap_name, zmin, zmax))) = colorbar_target {
            let bar_w = (rect.2 * 0.04).max(4.0) as i32;
            let bar_h = (rect.3 * 0.6) as i32;
            let bx = (rect.0 + rect.2 + font_scale * 4.0) as i32;
            let by = (rect.1 + rect.3 * 0.2) as i32;
            let n_steps = 30;
            for i in 0..n_steps {
                let t = 1.0 - (i as f64) / (n_steps as f64);
                let c = crate::core::colormap::colormap_color(cmap_name, t);
                let y0 = by + (bar_h * i) / n_steps;
                let y1 = by + (bar_h * (i + 1)) / n_steps;
                root.draw(&plotters::element::Rectangle::new(
                    [(bx, y0), (bx + bar_w, y1)],
                    ShapeStyle::from(&c).filled(),
                ))
                .map_err(to_pyerr)?;
            }
            // 刻度标签：max / mid / min（字号用 z 轴自适应档）
            for frac in [1.0f64, 0.5, 0.0] {
                let v = zmin + (zmax - zmin) * frac;
                let ty = by + (bar_h as f64 * (1.0 - frac)) as i32;
                crate::utils::mathtext::draw_math_area(
                    root,
                    (bx + bar_w + 4) as f64,
                    ty as f64,
                    &format!("{:.2}", v),
                    f_tick,
                    black,
                    None,
                    HAlign::Left,
                    VAlign::Center,
                    0.0,
                    false,
                )?;
            }
        }
        Ok(()) // present 由父区域统一执行
    }
}

/// 3D 轴标签绘制：angle_deg ≠ 0 时经 glyph_cache 逐像素旋转（mpl 3D 轴标签
/// len>4 时沿投影轴方向旋转——axis3d.get_rotate_label）。Drop guard 保证
/// 出错路径也复位旋转状态（与 mathtext::draw_math_chart 同款模式）。
fn draw_axis_label<B: DrawingBackend>(
    area: &DrawingArea<B, Shift>,
    x: f64,
    y: f64,
    s: &str,
    size: f64,
    angle_deg: f64,
    h: HAlign,
    v: VAlign,
) -> PyResult<()>
where
    B::ErrorType: 'static,
{
    // Drop guard 须在**函数作用域**（if 块内会让 guard 在块末立即复位旋转）
    struct ResetRotation;
    impl Drop for ResetRotation {
        fn drop(&mut self) {
            crate::utils::glyph_cache::set_current_rotation(0.0);
        }
    }
    if angle_deg.abs() > 0.5 {
        crate::utils::glyph_cache::set_current_rotation(angle_deg);
    }
    let _reset = ResetRotation;
    // rotation 0.0：本包装自带 glyph_cache guard（set_current_rotation +
    // ResetRotation）——draw_math_area 内层 guard 传 0.0 不触发（避免双重设置）
    crate::utils::mathtext::draw_math_area(
        area,
        x,
        y,
        s,
        size,
        RGBColor(0, 0, 0),
        None,
        h,
        v,
        0.0,
        false,
    )
}

/// 像素域凸四边形扫描线填充（逐行 draw_rect；mpl surface 面片等价物）。
/// alpha < 1 时与背景色（默认白）线性混合——扫描线填充无逐像素 alpha 通道，
/// 预混合等效视觉透明度（mpl surface alpha 默认 1.0，此处仅 < 1 时混合）。
fn fill_quad<B: DrawingBackend>(
    area: &DrawingArea<B, Shift>,
    pts: [(f64, f64); 4],
    color: RGBColor,
    alpha: f64,
) -> Result<(), plotters::drawing::DrawingAreaErrorKind<B::ErrorType>> {
    // alpha 预混合：c' = c*a + bg*(1-a)，bg 默认白（255,255,255）
    let a = alpha.clamp(0.0, 1.0);
    let blended = if a >= 1.0 {
        color
    } else {
        let ia = 1.0 - a;
        RGBColor(
            (color.0 as f64 * a + 255.0 * ia) as u8,
            (color.1 as f64 * a + 255.0 * ia) as u8,
            (color.2 as f64 * a + 255.0 * ia) as u8,
        )
    };
    let ymin = pts
        .iter()
        .map(|p| p.1)
        .fold(f64::INFINITY, f64::min)
        .floor() as i32;
    let ymax = pts
        .iter()
        .map(|p| p.1)
        .fold(f64::NEG_INFINITY, f64::max)
        .ceil() as i32;
    for y in ymin..=ymax {
        let yc = y as f64 + 0.5;
        let mut xs: Vec<f64> = Vec::new();
        for k in 0..4 {
            let (x1, y1) = pts[k];
            let (x2, y2) = pts[(k + 1) % 4];
            if (y1 <= yc && y2 > yc) || (y2 <= yc && y1 > yc) {
                let t = (yc - y1) / (y2 - y1);
                xs.push(x1 + t * (x2 - x1));
            }
        }
        xs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        for pair in xs.as_chunks::<2>().0 {
            let x0 = pair[0].floor() as i32;
            let x1e = (pair[1].ceil() as i32).max(x0 + 1);
            area.draw(&plotters::element::Rectangle::new(
                [(x0, y), (x1e, y + 1)],
                ShapeStyle::from(&blended).filled(),
            ))?;
        }
    }
    Ok(())
}

/// 像素域单段描边。
fn stroke_px<B: DrawingBackend>(
    area: &DrawingArea<B, Shift>,
    a: (f64, f64),
    b: (f64, f64),
    style: ShapeStyle,
) -> Result<(), plotters::drawing::DrawingAreaErrorKind<B::ErrorType>> {
    area.draw(&plotters::element::PathElement::new(
        vec![
            (a.0.round() as i32, a.1.round() as i32),
            (b.0.round() as i32, b.1.round() as i32),
        ],
        style,
    ))
}

/// 刻度步长的小数位数：step×10^d 为整数的最小 d（0.2→1、0.25→2、1→0）。
fn decimals_of_step(step: f64) -> usize {
    for d in 0..=6usize {
        let v = step * 10f64.powi(d as i32);
        if (v - v.round()).abs() < 1e-9 {
            return d;
        }
    }
    2
}
