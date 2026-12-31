use crate::core::colors::RgbColor;

/// 标注箭头参数（对应 matplotlib annotate 的 arrowprops）。
///
/// `arrowprops` 为 None 时不绘制箭头；非 None（哪怕空 dict）即绘制。
/// 两种模式：
/// - 「花式」：提供 `arrowstyle`（如 "->"、"<->"、"-|>"），按样式画杆 + 端点箭头；
/// - 「简单」：无 `arrowstyle`，用 `width`/`headwidth`/`headlength` 画一个实心渐变箭头。
#[derive(Clone)]
pub struct ArrowSpec {
    /// 归一化后的箭头样式（"-"/"->"/"<-"/"<->"/"-|>"/"<|-"/"<|-|>"/"simple"/"fancy"/"wedge"）。
    /// 空串表示未指定 arrowstyle（走「简单」实心箭头）。
    pub style: String,
    /// 描边 / 空心箭头颜色（来自 color / ec / edgecolor，回退到标注文本色）。
    pub color: String,
    /// 实心填充色（来自 facecolor / fc；None 时用 `color`）。
    pub face_color: Option<String>,
    /// 杆线宽（points）。
    pub linewidth: f64,
    /// 箭头头部尺寸缩放（points）；matplotlib 默认取文本字号。
    pub mutation_scale: f64,
    /// 文本一侧收缩量（points）。
    pub shrink_a: f64,
    /// 被标注点一侧收缩量（points）。
    pub shrink_b: f64,
    /// 「简单」箭头 `shrink`：从两端各收缩的总长度比例（0.0-0.5）。
    pub shrink_frac: f64,
    /// 透明度。
    pub alpha: f64,
    /// 「简单」箭头：杆宽（points）。
    pub width: f64,
    /// 「简单」箭头：头部底宽（points）。
    pub head_width: f64,
    /// 「简单」箭头：头部长度（points）。
    pub head_length: f64,
    /// 第十四批：connectionstyle 'arc3,rad=X' 曲率（mpl Arc3 二次 Bézier
    /// ——None = 直线；解析 parse_arrowprops——渲染曲线采样
    /// draw_annotation_arrow）。
    pub arc_rad: Option<f64>,
}

#[derive(Clone)]
pub struct BBox {
    pub face_color: Option<String>,
    pub edge_color: Option<String>,
    pub pad: f64,
    pub alpha: f64,
}

#[derive(Clone)]
pub struct ImageRaw {
    /// 二维标量原始数据（未上色），set_clim 重上色时复用。
    pub data: Vec<Vec<f64>>,
    /// 上色所用色图名。
    pub cmap: String,
    /// 生效归一化下/上限（自动范围时为数据实际范围），get_clim 返回值。
    pub lo: f64,
    pub hi: f64,
    /// 归一化类型：true = log。
    pub is_log: bool,
    /// 构建时是否应用了行翻转（origin='upper'）——重上色后需再次翻转。
    pub flip_rows: bool,
    /// mpl imshow extent (x0, x1, y0, y1)——数据坐标系图像覆盖范围
    ///（2026-12-13：此前 extent 接受但忽略——bounds/渲染按像素索引 [0,w]×[0,h]）；
    /// None = 默认像素索引坐标（零变化）。
    pub extent: Option<(f64, f64, f64, f64)>,
}

#[derive(Clone)]
pub enum PlotElement {
    Line {
        /// X 坐标，行主序。缺失值（Python 的 None/空串）与非法值统一以 `NaN`
        /// 作为哨兵存储：渲染/边界/图例遇到 `NaN` 即视为断点（gap），效果等同旧的
        /// `Option::None`。用 `Vec<f64>` 替代 `Vec<Option<f64>>` 使每元素从 16 字节
        /// 降到 8 字节（省一半内存并改善缓存局部性）。
        x: Vec<f64>,
        y: Vec<f64>,
        label: Option<String>,
        color: String,
        linestyle: String,
        marker: Option<String>,
        linewidth: f64,
        /// 线/marker 透明度（0-1；P0-10，2026-12-05——AA coverage × 线 alpha 合成，
        /// 图例色块与 marker 同步；SVG 输出暂忽略）
        alpha: f64,
        color_idx: usize,
        solid_capstyle: String,
        markersize: Option<f64>,
        markerfacecolor: Option<String>,
        markeredgecolor: Option<String>,
        markevery: Option<String>,
        /// 可见性（P0-3 子集补齐——mpl Artist.set_visible；false = 渲染时跳过）
        visible: bool,
        /// 2026-12-31：裁剪开关（mpl Artist.set_clip_on 语义子集）。true
        ///（默认）= 数据裁剪到轴范围；false = 允许越界绘制（绕过轴裁剪）。
        clip_on: bool,
        /// 2026-12-31：自定义裁剪路径（mpl Artist.set_clip_path 语义子集）。
        /// None = 无自定义裁剪（走轴范围/clip_on）；Some(顶点序列) = 数据经
        /// Sutherland-Hodgman 多边形裁剪到该闭合路径内（越界部分剔除）。
        /// 渲染臂在 tx/ty 尺度映射**前**应用（数据坐标空间裁剪——与 mpl
        /// clip_path 数据坐标语义一致）。
        clip_path: Option<Vec<(f64, f64)>>,
    },
    Scatter {
        x: Vec<f64>,
        y: Vec<f64>,
        s: f64,
        c: String,
        marker: String,
        label: Option<String>,
        alpha: f64,
        color_idx: usize,
        edgecolor: Option<String>,
        linewidth: Option<f64>,
    },
    ScatterMulti {
        x: Vec<f64>,
        y: Vec<f64>,
        s_list: Option<Vec<f64>>,
        /// 预解析的逐点颜色（构建时一次算好，渲染直接索引）。
        /// `None` 表示所有点用 `default_color(color_idx)`；某点索引越界时同样回退到该默认色。
        /// 数值 c + cmap 场景直接经 `colormap_color` 求 RGB，与旧的 hex 字符串往返按位相同。
        colors: Option<Vec<RgbColor>>,
        marker: String,
        label: Option<String>,
        alpha: f64,
        color_idx: usize,
        edgecolor: Option<String>,
        linewidth: Option<f64>,
    },
    Bar {
        x: Vec<f64>,
        height: Vec<f64>,
        /// 逐柱宽度（第三批后第四批：width 标量→vec——句柄 set_width 逐柱；
        /// 构造时标量广播）。
        widths: Vec<f64>,
        /// 逐柱基线（bottom 广播；bottom_explicit=false 时为默认 0——
        /// sticky 基线/margin 语义见 bounds）。
        bottoms: Vec<f64>,
        /// bottom 是否显式给出（影响 sticky 基线与句柄 set_y 物化）。
        bottom_explicit: bool,
        /// 逐柱描边色（空串 = 不描边——mpl 默认 edge≈fill 视觉等价无描边）。
        edgecolors: Vec<String>,
        /// 逐柱描边宽（默认 1.0——仅 edgecolor 非空时消费）。
        linewidths: Vec<f64>,
        /// 可见性（句柄 set_visible——false = 渲染跳过；bounds/legend 不受
        /// 影响，Text 同款子集）。
        visible: bool,
        colors: Vec<String>,
        label: Option<String>,
        color_idx: usize,
    },
    BarH {
        y: Vec<f64>,
        width: Vec<f64>,
        /// 逐柱厚度（height 标量→heights vec——同 Bar.widths 广播模式）。
        heights: Vec<f64>,
        /// 逐柱起点（left 广播；left_explicit=false 默认 0）。
        lefts: Vec<f64>,
        /// left 是否显式给出。
        left_explicit: bool,
        edgecolors: Vec<String>,
        linewidths: Vec<f64>,
        visible: bool,
        colors: Vec<String>,
        label: Option<String>,
        color_idx: usize,
    },
    Hist {
        /// 每个 dataset 的柱子几何: (pos_left, pos_right, val_base, val_top)
        /// pos = 分箱位置轴, val = 计数轴; 方向(横/竖)在渲染时交换坐标。
        bars: Vec<Vec<(f64, f64, f64, f64)>>,
        /// step/stepfilled 的轮廓折线, 每个 dataset 一条: (pos, val)
        outlines: Vec<Vec<(f64, f64)>>,
        histtype: String,
        orientation: String,
        label: Option<String>,
        alpha: f64,
        colors: Vec<String>,
        color_idx: usize,
    },
    Image {
        /// 逐像素已解析的 RGB，行主序**扁平**存储（长度 = img_w * img_h）。origin
        /// 已在构建时应用：绘制时第 0 行画在数据区底部，最后一行画在顶部。扁平化
        /// 避免了每行一次堆分配（大图数百次）并改善采样时的缓存局部性。
        pixels: Vec<(u8, u8, u8)>,
        /// 图像列数（宽度，像素）。
        img_w: usize,
        /// 图像行数（高度，像素）。
        img_h: usize,
        /// 整体透明度（0.0-1.0）
        alpha: f64,
        /// 插值方法：`nearest`（块状、有分界线）或 `bilinear`/`bicubic`（平滑渐变）。
        interpolation: String,
        /// 二维标量路径的原始数据快照（RGB 路径为 None）——set_clim 重上色用。
        raw: Option<ImageRaw>,
        /// mpl imshow extent (x0, x1, y0, y1)——图像在数据坐标系的覆盖范围
        ///（bounds/渲染臂坐标映射消费；None = 像素索引 [0,w]×[0,h] 默认——零变化）。
        extent: Option<(f64, f64, f64, f64)>,
    },
    Text {
        x: f64,
        y: f64,
        text: String,
        fontsize: f64,
        color: RgbColor,
        font_family: Option<String>,
        /// fontweight 存储（2026-12-19——fontweight='bold' 显式加粗链路；
        /// None/'normal' = 不加粗，渲染消费 is_bold_weight 判定）
        font_weight: Option<String>,
        ha: String,
        va: String,
        rotation: f64,
        dx: f64,
        dy: f64,
        bbox: Option<BBox>,
        /// 可见性（P0-3 子集补齐——mpl Artist.set_visible；false = 渲染时跳过）
        visible: bool,
        /// 2026-12-30 P2.9：路径效果（mpl patheffects——withStroke 描边光晕/
        /// withShadow 投影阴影）。空 = 无效果（渲染臂零开销跳过）；非空 =
        /// 主体绘制前后叠加效果层（under/over 分组）。
        effects: Option<crate::utils::patheffects::PathEffects>,
        /// 2026-12-31 P1.3：通用变换（mpl Artist.set_transform 语义子集）。
        /// None = 恒等（渲染臂零开销跳过）；Some = 文本位置经 TransformNode
        /// 变换（数据坐标 → 变换后坐标——渲染臂在 tx/ty 前应用）。Python 侧
        /// 经 set_transform(matrix) 传入 2×3 仿射矩阵（[[a,b,d],[c,e,f]]）。
        transform: Option<crate::transforms::TransformNode>,
        /// 2026-12-31：裁剪开关（mpl Artist.set_clip_on 语义子集）。true
        ///（默认）= 数据裁剪到轴范围（plotters build_cartesian_2d 天然行为）；
        /// false = 允许越界绘制（渲染臂绕过轴裁剪——文本/标记可超出轴外）。
        /// 句柄 set_clip_on(bool) 后置设置。
        clip_on: bool,
        /// 2026-12-31：自定义裁剪路径（mpl Artist.set_clip_path 语义子集）。
        /// None = 无自定义裁剪；Some(顶点序列) = 文本位置经点-in-多边形判定
        /// 裁剪（位置在路径外 → 不绘制）。渲染臂在 tx/ty 尺度映射前应用。
        clip_path: Option<Vec<(f64, f64)>>,
    },
    HLine {
        y: f64,
        color: String,
        linestyle: String,
        linewidth: f64,
        color_idx: usize,
        /// 线段端点（数据坐标，mpl Axes.hlines 语义）：None = 全幅
        /// （axhline 参考线语义）；Some = 从 x_min 到 x_max 的线段
        x_min: Option<f64>,
        x_max: Option<f64>,
        /// 第十批：axes fraction 跨距（mpl axhline xmin/xmax——
        /// get_yaxis_transform 语义——渲染期 against bounds 解析）；
        /// None = 数据端点/全幅（上两态）。
        x_frac: Option<(f64, f64)>,
        /// 2026-12-18：线透明度（mpl axhline **kwargs→Line2D alpha 子集——
        /// 渲染期 draw_single_line_alpha mix 消费；hlines/vlines 暂恒 1.0）
        alpha: f64,
    },
    VLine {
        x: f64,
        color: String,
        linestyle: String,
        linewidth: f64,
        color_idx: usize,
        /// 线段端点（数据坐标，mpl Axes.vlines 语义）：None = 全幅
        /// （axvline 参考线语义）；Some = 从 y_min 到 y_max 的线段
        y_min: Option<f64>,
        y_max: Option<f64>,
        /// 第十批：axes fraction 跨距（mpl axvline ymin/ymax——渲染期
        /// against bounds 解析）；None = 数据端点/全幅（上两态）。
        y_frac: Option<(f64, f64)>,
        /// 2026-12-18：线透明度（同 HLine.alpha——axvline alpha= 接线）
        alpha: f64,
    },
    Pie {
        x: Vec<f64>,
        labels: Option<Vec<String>>,
        /// 逐 wedge 填充色（第五批：Option → 恒满长度空串 vec——空串=未设置，
        /// 渲染 parse_color("") 宽松回退 default_color 与原 None 分支视觉
        /// 相同；WedgeHandle set_color 逐柱可写——第四批约定同款）。
        colors: Vec<String>,
        /// autopct 预计算字符串（第五批：格式串启发式 / callable(pct) 逐 wedge
        /// 调用均在创建期计算——渲染优先用此；None = 无 autopct。旧 autopct
        /// 格式串字段删除：预计算统一两路径，单一事实来源）。
        autopct_labels: Option<Vec<String>>,
        startangle: f64,
        /// 逐 wedge explode 比例（Option → 恒满长度零 vec——半径的分数，mpl
        /// explode 语义；WedgeHandle set_explode 逐柱可写）。
        explode: Vec<f64>,
        /// 整体半径（mpl radius——默认 1.0；渲染/标签/bounds 按比例缩放）。
        radius: f64,
        /// 圆心（mpl center 数据坐标——默认 (0,0)；bounds 绕其对称外扩）。
        center: (f64, f64),
        /// 逆时针（mpl counterclock——默认 true；false = 顺时针）。
        counterclock: bool,
        /// autopct 径向距离（mpl pctdistance——rsplotlib 保持现默认 0.7，
        /// mpl 默认 0.6——偏差记录；随 radius 比例）。
        pctdistance: f64,
        /// 标签径向距离（rsplotlib 保持现默认 1.3，mpl labeldistance≈1.1——
        /// 偏差记录；随 radius 比例）。
        labeldistance: f64,
        /// 逐 wedge 可见性（WedgeHandle set_visible——false = 跳过多边形；
        /// label/autopct 为独立艺术家（mpl 语义）仍绘制）。
        wedge_visible: Vec<bool>,
    },
    FillBetween {
        x: Vec<f64>,
        y1: Vec<f64>,
        y2: Vec<f64>,
        color: String,
        alpha: f64,
        label: Option<String>,
        horizontal: bool,
    },
    ErrorBar {
        x: Vec<f64>,
        y: Vec<f64>,
        yerr: Option<Vec<f64>>,
        xerr: Option<Vec<f64>>,
        fmt: String,
        color: String,
        label: Option<String>,
        capsize: f64,
        /// 误差棒颜色（None = 随 color——mpl ecolor）。
        ecolor: Option<String>,
        /// 误差棒线宽（None = 1.0——mpl elinewidth）。
        elinewidth: Option<f64>,
        /// 误差棒端帽线宽（None = 随 elinewidth——mpl capthick）。
        capthick: Option<f64>,
        /// 单侧极限（mpl lolims/uplims/xlolims/xuplims 3983——恒满长度
        /// broadcast vec（标量→全部点——4276-4277）；lolims=True→y 下限→
        /// err bar 仅向上（ty_lo=ty(yv)）；uplims=True→仅向下（ty_hi=ty(yv)）
        /// ——公式 4302：low = dep-(1-lolims)×err / high = dep+(1-uplims)×err；
        /// 默认全 false=双侧 dep±err 零变化）。
        lolims: Vec<bool>,
        uplims: Vec<bool>,
        /// x 方向单侧极限（xerr 同公式——xlolims/xuplims）。
        xlolims: Vec<bool>,
        xuplims: Vec<bool>,
        /// (n,2) 误差形态（mpl errorbar yerr=[[lo..],[hi..]]/[[lo,hi]逐点]——
        /// 2026-12-13）：Some = 逐点 (下, 上) 误差（yerr_lo[i]/yerr_hi[i]——
        /// 渲染/bounds 优先消费；None = 旧对称 ±err 形态零变化）。xerr 同款。
        yerr_lo: Option<Vec<f64>>,
        yerr_hi: Option<Vec<f64>>,
        xerr_lo: Option<Vec<f64>>,
        xerr_hi: Option<Vec<f64>>,
    },
    Stem {
        x: Vec<f64>,
        y: Vec<f64>,
        linefmt: String,
        markerfmt: String,
        label: Option<String>,
    },
    Step {
        x: Vec<f64>,
        y: Vec<f64>,
        where_: String,
        label: Option<String>,
        color: String,
        linestyle: String,
        linewidth: f64,
    },
    BoxPlot {
        data: Vec<Vec<f64>>,
        labels: Option<Vec<String>>,
        vert: bool,
        /// 逐箱位置（positions 广播——默认 1..n；horizontal 时为 y 轴）。
        positions: Vec<f64>,
        /// 逐箱厚度（widths 广播——默认 0.6；沿位置轴方向）。
        widths: Vec<f64>,
        /// 须栏因子（mpl whis 标量——默认 1.5；fence = Q ± whis×IQR）。
        whis: f64,
        /// 离群值是否绘制（mpl showfliers——默认 true）。
        show_fliers: bool,
        /// 逐箱填充+描边色（恒满长度空串 vec——空 = default_color(i) 循环；
        /// BoxPlotHandle set_color 可写）。
        box_colors: Vec<String>,
        /// 逐箱描边线宽（恒满长度 2.0——现状 stroke_width(2)；BoxPlotHandle
        /// set_linewidth 可写）。
        box_linewidths: Vec<f64>,
        /// 逐箱可见性（恒满长度 true——false = 整箱绘制跳过）。
        box_visible: Vec<bool>,
        /// 逐箱中线色（恒满长度空串 vec——空 = 随箱色；BoxPlotHandle
        /// medians role 可写）。
        median_colors: Vec<String>,
        /// 离群值标记符号（mpl sym——None = 默认 'b+'（marker '+' color 'b'
        /// ——rcsetup 默认——docstring 4427/注释 4634 双源）；Some("") = 隐藏
        /// fliers（mpl 4642-4646）；其余 parse_fmt_string 解析（marker/color
        /// 独立覆盖——mpl 4651-4662——color→fill+edge）。
        sym: Option<String>,
        /// 是否渲染均值（mpl showmeans——默认 False——rcParams boxplot.showmeans
        /// 消费顺延——记录）。
        show_means: bool,
        /// 均值以线段渲染（mpl meanline——仅 showmeans=True 生效（4522/
        /// 4895-4898——meanline→marker ''纯线段/否则 linestyle ''纯点）——默认
        /// False）。
        mean_line: bool,
        /// 凹口箱（CI notch——mpl notch/shownotches 4985-4995——notch 多边形
        /// 11 顶点（notch_left/right = pos±0.25×width 内凹）+ median 线 notch
        /// 宽度跨度（±0.25 vs plain ±0.5）；CI = med ± 1.57×iqr/√N（cbook
        /// 1253-1254 Gaussian 渐近）——默认 False——rcParams boxplot.notch
        /// 消费顺延——记录）。
        notch: bool,
        /// 箱填充（mpl patch_artist——bxp 5005 do_box = do_patch if patch_artist
        /// else do_plot——4924-4932：do_plot = self.plot（Line2D 不填充轮廓）/
        /// do_patch = closed PathPatch（填充）；False 默认→仅轮廓不填充
        /// （rsplotlib 恒填充 mix(0.3) = mpl 默认偏差——修正——视觉变化记录）；
        /// True→填充（现 mix 0.3 子集——mpl patch.facecolor 差异记录）——notch
        /// 多边形同步 gate。
        patch_artist: bool,
    },
    Violin {
        data: Vec<Vec<f64>>,
        positions: Vec<f64>,
        widths: Vec<f64>,
        showmeans: bool,
        showmedians: bool,
        showextrema: bool,
        /// mpl quantiles（None=不画分位线；Some(list)=每个分位数一条横线——
        /// violinplot 接线 2026-12-13：此前参数接受但 `let _ =` 静默丢弃）
        quantiles: Vec<f64>,
        /// mpl bw_method（标量带宽因子；None=KDE 默认 1.0——消费接线同日：
        /// std×factor 参与高斯核带宽；'scott'/'silverman' 字符串子集——数值化）
        bw_method: f64,
        vert: bool,
        colors: Vec<String>,
        label: Option<String>,
        color_idx: usize,
        alpha: f64,
        points: usize,
    },
    Annotate {
        text: String,
        xy: (f64, f64),
        xytext: Option<(f64, f64)>,
        fontsize: f64,
        color: String,
        /// 箭头参数；None 表示不画箭头（仅放置文本）。
        arrow: Option<ArrowSpec>,
        /// `xy` 的坐标系："data" / "axes fraction" / "yaxis_transform"
        /// (x 轴取 axes 分数, y 轴取 data) / "xaxis_transform" (x 取 data, y 取 axes 分数)。
        xycoords: String,
        /// `xytext` 的坐标系："data" / "offset points" / "axes fraction" 等；
        /// 未显式指定时与 `xycoords` 一致 (matplotlib 语义)。
        textcoords: String,
        /// 文本水平对齐："left" / "center" / "right"。
        ha: String,
        /// 字体族 (family / fontfamily)，None 表示用默认族。
        family: Option<String>,
        /// 第八批：可见性（AnnotationHandle set_visible——false = 渲染跳过
        /// 文本+箭头；bounds/legend 不受影响——Text P0-3 同款子集）。
        visible: bool,
    },
    Stack {
        x: Vec<f64>,
        y_series: Vec<Vec<f64>>,
        labels: Option<Vec<String>>,
        colors: Option<Vec<String>>,
        alpha: f64,
    },
    HSpan {
        y1: f64,
        y2: f64,
        color: String,
        alpha: f64,
        label: Option<String>,
    },
    VSpan {
        x1: f64,
        x2: f64,
        color: String,
        alpha: f64,
        label: Option<String>,
    },
    AxLine {
        xy1: (f64, f64),
        /// 第二点（两点形式，mpl axline）：None = slope 形式（mpl
        /// "Exactly one of 'xy2' and 'slope' must be given"）
        xy2: Option<(f64, f64)>,
        /// 斜率（slope 形式；仅线性尺度——入口已校验，mpl "'slope' cannot
        /// be used with non-linear scales"）
        slope: Option<f64>,
        color: String,
        linestyle: String,
        linewidth: f64,
    },
    /// 数据 Patch（P0-12，2026-12-05）：数据坐标的通用填充/描边多边形。
    /// Python 侧补丁类（Rectangle/Circle/Ellipse/Polygon）预计算顶点传入
    /// （Circle/Ellipse 为 N 边形逼近）。face/edge 为已解析颜色（None =
    /// 不填充/不描边）；mpl 'auto' 默认循环色语义在构建时（add_patch_data）解析。
    Patch {
        vertices: Vec<(f64, f64)>,
        closed: bool,
        face: Option<RgbColor>,
        edge: Option<RgbColor>,
        linewidth: f64,
        alpha: f64,
        /// 2026-12-19 item 5：描边线型（mpl Patch linestyle——'--'/':'/'-.' 等；
        /// "-" / 空 = 实线。渲染臂 compute_dash_segments 切分——Line 臂同款图案）
        linestyle: String,
        /// 2026-12-30 P2.9：填充 hatch 图案（mpl Patch hatch——'/'/'\'/'|'/'-'/'+'/'x'/'*'/'.'/'o'/'O' 及组合；
        /// 空串 = 无 hatch）。渲染臂 parse_hatch_pattern 解析为平行线索引集，
        /// 多边形裁剪后逐线绘制（fill-only 聚合路径不兼容 hatch——hatch 存在时
        /// 强制走逐元素 draw_series 路径）。
        hatch: String,
        /// 2026-12-31：裁剪开关（mpl Artist.set_clip_on 语义子集）。true
        ///（默认）= 数据裁剪到轴范围；false = 允许越界绘制（绕过轴裁剪）。
        clip_on: bool,
        /// 2026-12-31：自定义裁剪路径（mpl Artist.set_clip_path 语义子集）。
        /// None = 无自定义裁剪；Some(顶点序列) = Patch 顶点经 Sutherland-Hodgman
        /// 裁剪到该闭合路径内。渲染臂在 tx/ty 尺度映射前应用（数据坐标空间）。
        clip_path: Option<Vec<(f64, f64)>>,
    },
}
