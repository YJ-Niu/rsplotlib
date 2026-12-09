//! 3D 坐标轴（Axes3D）：plot3D/scatter3D/plot_surface 的最小实现。
//!
//! 渲染基于 plotters 的 `build_cartesian_3d`（与 2D 共用 DrawingBackend——
//! RgbBufferBackend/SVGBackend 均可直接构建 3D chart）。
//! 子集（记录）：3D 轴占满整个 figure（多 3D 子图布局未接线）、
//! scatter 渲染为小十字线段、plot_surface 渲染为网格线框（wireframe）。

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
    // surfaces: (x 网格, z 网格, Z 值网格 [j][i], 颜色)
    pub surfaces: Vec<(Vec<f64>, Vec<f64>, Vec<Vec<f64>>, String)>,
    pub xlim: Option<(f64, f64)>,
    pub ylim: Option<(f64, f64)>,
    pub zlim: Option<(f64, f64)>,
    pub title: Option<String>,
    pub xlabel: Option<String>,
    pub ylabel: Option<String>,
    pub zlabel: Option<String>,
    pub yaw: f64,
    pub pitch: f64,
    pub scale: f64,
}

impl Default for Axes3D {
    fn default() -> Self {
        Axes3D::new()
    }
}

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
            xlabel: None,
            ylabel: None,
            zlabel: None,
            yaw: -60.0,
            pitch: 30.0,
            scale: 1.0,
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
            linewidth.unwrap_or(1.5),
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
            sizes.unwrap_or(1.0),
        ));
        Ok(())
    }

    /// mpl Axes3D.plot_surface：规则网格曲面（渲染为网格线框——wireframe 子集）。
    #[pyo3(signature = (x, y, z, cmap=None))]
    fn plot_surface(
        &mut self,
        x: Vec<f64>,
        y: Vec<f64>,
        z: Vec<Vec<f64>>,
        cmap: Option<String>,
    ) -> PyResult<()> {
        let ny = y.len();
        let nx = x.len();
        if z.len() != ny || z.iter().any(|r| r.len() != nx) {
            return Err(PyValueError::new_err("Z shape must match (len(y), len(x))"));
        }
        self.surfaces
            .push((x, y, z, cmap.unwrap_or_else(|| "viridis".to_string())));
        Ok(())
    }

    fn set_title(&mut self, t: String) {
        self.title = Some(t);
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

    /// mpl Axes3D.view_init(elev, azim)：设置视角。
    fn view_init(&mut self, elev: f64, azim: f64) {
        self.pitch = elev;
        self.yaw = -azim;
    }
}

impl Axes3D {
    /// 渲染 3D chart（figure.rs 的渲染循环在 axes3d_list 非空时调用——
    /// 3D 轴占满整个 figure 区域）。
    pub fn render<B: DrawingBackend>(&self, backend: B, font_scale: f64) -> PyResult<()> {
        let fs = 14.0 * font_scale;
        // 数据边界（自动 or 显式）
        let mut all_pts: Vec<(f64, f64, f64)> = Vec::new();
        for (pts, _, _) in &self.lines {
            all_pts.extend(pts.iter().copied());
        }
        for (pts, _, _) in &self.scatters {
            all_pts.extend(pts.iter().copied());
        }
        for (_, _, zz, _) in &self.surfaces {
            for (j, row) in zz.iter().enumerate() {
                for (i, zval) in row.iter().enumerate() {
                    let x = self
                        .surfaces
                        .last()
                        .map(|(xs, _, _, _)| xs[i.min(xs.len() - 1)])
                        .unwrap_or(0.0);
                    let y = self
                        .surfaces
                        .last()
                        .map(|(_, zs, _, _)| zs[j.min(zs.len() - 1)])
                        .unwrap_or(0.0);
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

        let root = backend.into_drawing_area();
        root.fill(&WHITE).map_err(to_pyerr)?;
        let mut builder = ChartBuilder::on(&root);
        if let Some(t) = &self.title {
            // caption 返回 &mut Self——链式调用即可（不重新赋值 owned builder）
            builder.caption(t.as_str(), ("sans-serif", fs));
        }
        let mut chart = builder
            .build_cartesian_3d(x0..x1, y0..y1, z0..z1)
            .map_err(to_pyerr)?;
        let (yaw, pitch, scale) = (self.yaw, self.pitch, self.scale);
        chart.with_projection(|mut pb| {
            pb.yaw = yaw;
            pb.pitch = pitch;
            pb.scale = scale;
            pb.into_matrix()
        });
        chart.configure_axes().draw().map_err(to_pyerr)?;

        // surfaces：填充曲面（SurfaceSeries——规则网格查表闭包）+ 网格线框
        for (gx, gy, zz, cmap_name) in &self.surfaces {
            let cm = crate::core::colors::parse_color(cmap_name, 0)
                .map(crate::core::colors::to_plotters_color)
                .unwrap_or(RGBColor(30, 100, 200));
            let (x_min, y_min) = (gx[0], gy[0]);
            let ddx = ((gx[gx.len() - 1] - gx[0]).abs()).max(1e-12) / (gx.len() - 1).max(1) as f64;
            let ddy = ((gy[gy.len() - 1] - gy[0]).abs()).max(1e-12) / (gy.len() - 1).max(1) as f64;
            let grid = zz.clone();
            let xs_len = gx.len();
            let zs_len = gy.len();
            let z_at = move |x: f64, y: f64| -> f64 {
                let i = (((x - x_min) / ddx).round() as usize).min(xs_len.saturating_sub(1));
                let j = (((y - y_min) / ddy).round() as usize).min(zs_len.saturating_sub(1));
                grid[j.min(grid.len().saturating_sub(1))][i]
            };
            let surf =
                plotters::series::SurfaceSeries::xoz(gx.iter().copied(), gy.iter().copied(), z_at)
                    .style(cm.mix(0.55).filled());
            chart.draw_series(surf).map_err(to_pyerr)?;
        }

        // lines：3D 折线
        for (i, (pts, color, _lw)) in self.lines.iter().enumerate() {
            let c = resolve_color(color, i);
            let style = c.mix(1.0);
            chart
                .draw_series(plotters::series::LineSeries::new(
                    pts.iter().map(|p| (p.0, p.1, p.2)),
                    &style,
                ))
                .map_err(to_pyerr)?;
        }

        // scatters：逐点小十字（x/y 方向两条短线段）
        for (color_i, (pts, color, s)) in self.scatters.iter().enumerate() {
            let c = resolve_color(color, color_i);
            let half = (*s).max(1.0) * 2.0;
            for p in pts {
                let (px, py, pz) = *p;
                for seg in [
                    vec![(px - half, py, pz), (px + half, py, pz)],
                    vec![(px, py - half, pz), (px, py + half, pz)],
                ] {
                    let style = c.mix(1.0);
                    chart
                        .draw_series(plotters::series::LineSeries::new(seg, &style))
                        .map_err(to_pyerr)?;
                }
            }
        }
        root.present().map_err(to_pyerr)?;
        Ok(())
    }
}
