# 自动生成：debug/gen_stubs.py（勿手改）——pyo3 扩展模块存根
import typing


class AnnotationHandle:
    """
    mpl Annotation 句柄（第八批，2026-12-06）：引用父 Axes 中的 Annotate
    元素——mpl ax.annotate 返回 Annotation 艺术家（Text 子类 + _AnnotationBase
    ——text.py:1910）；rsplotlib 子集：Text 族读写（text/color/fontsize/ha/
    family）+ 位置（xytext——mpl Text.set_position@1373）+ visible（新字段
    ——Text P0-3 先例）+ remove（Artist 基类）。与 TextHandle 同款
    parent+index 模式（索引漂移约束相同——移除中间元素后请重新获取句柄）。
    
    未接线（记录）：set_arrowprops（本 mpl 版本 Annotation API 面未见——
    arrowprops 创建期固定）、va（patch 层已丢弃——无字段）、annotation_clip/
    draggable（交互基础设施）；set_xy/get_xy 为 rsplotlib 扩展收录（经典 mpl
    + 野生代码惯例——本版本 API 面未见——记录，WedgeHandle.set_explode 同
    处理）。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_color(self, ) -> typing.Any:
        """
        mpl Text.get_color——有效 hex（宽松解析回退黑色——渲染臂
        parse_color(...).unwrap_or(RgbColor(0, 0, 0)) 语义一致；Annotate.
        color 存原始串——渲染逐帧解析）。
        """
        ...

    def get_family(self, ) -> typing.Any:
        """
        mpl Text.get_family（None = 未设置字体族（或句柄失效——TextHandle
        同款歧义，记录）。
        """
        ...

    def get_fontsize(self, ) -> typing.Any:
        """
        mpl Text.get_fontsize。
        """
        ...

    def get_ha(self, ) -> typing.Any:
        """
        mpl Text.get_ha（水平对齐——"left"/"center"/"right"）。
        """
        ...

    def get_position(self, ) -> typing.Any:
        """
        mpl Text.get_position@1033——有效文本位置（xytext；None = 与 xy 同
        ——annotate 创建语义）。
        """
        ...

    def get_text(self, ) -> typing.Any:
        """
        mpl Text.get_text（None = 句柄失效，如 cla/remove 后）。
        """
        ...

    def get_visible(self, ) -> typing.Any:
        """
        mpl Artist.get_visible（false = 渲染跳过文本+箭头——bounds/legend
        不受影响——Text P0-3 同款子集）。
        """
        ...

    def get_xy(self, ) -> typing.Any:
        """
        rsplotlib 扩展（经典 mpl Annotation.set_xy——本 mpl 版本 API 面未见
        ——记录，WedgeHandle.set_explode 同处理）：被标注点（= xy 字段——
        箭头尖端）。
        """
        ...

    def remove(self, ) -> None:
        """
        mpl Artist.remove——移除标注（elements.remove(index)——后续句柄索引
        漂移——TextHandle 同约束记录；本句柄 remove 后失效（parent.take——
        防陈旧索引误改他元素）。
        """
        ...

    def set_color(self, color) -> None:
        """
        mpl Text.set_color（原始串存储——渲染逐帧宽松解析——创建路径语义
        一致）。
        """
        ...

    def set_family(self, family) -> typing.Any:
        """
        mpl Text.set_family（None = 清除字体族——回退渲染字体栈选择）。
        """
        ...

    def set_fontsize(self, size) -> None:
        ...

    def set_ha(self, ha) -> typing.Any:
        ...

    def set_position(self, xy) -> typing.Any:
        """
        mpl Text.set_position@1373——文本位置（= xytext 字段）。
        """
        ...

    def set_text(self, text) -> None:
        """
        mpl Text.set_text（Bound + str 回退——TextHandle 同款；绑定 `text: t`
        改名避免参数遮蔽——第四批教训）。
        """
        ...

    def set_visible(self, visible) -> None:
        ...

    def set_xy(self, xy) -> typing.Any:
        ...

class AutoMinorLocator:
    """
    AutoMinorLocator - 自动次要刻度定位器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class Axes:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def acorr(self, x, normed = True, detrend = None, usevlines = False, maxlags = 10, **kwargs) -> typing.Any:
        """
        mpl Axes.acorr：自相关（maxlags 默认 10）。
        """
        ...

    def add_artist(self, artist) -> typing.Any:
        ...

    def add_collection(self, collection, autolim = True) -> typing.Any:
        ...

    def add_line_collection(self, segments, colors = None, linewidths = None, linestyle = None, alpha = None) -> typing.Any:
        """
        mpl LineCollection Rust 批量入口（第九批，2026-12-06）：单次调用 →
        Rust 循环 → N 个 Line 元素（复用 Line 全链：AA 渲染/linestyle 解码/
        alpha 合成/bounds autoscale——外观与旧逐段 plot() 路径一致；性能：
        单次 Python 调用替代 N 次调用开销）。colors/linewidths 广播（严格
        n-or-1——否则 ValueError——numpy 语义——bar 先例）。**旧偏差修复**：
        逐段 Python plot() 循环 + except pass 静默吞（malformed → 异常传播）
        + colors 列表恒黑（_to_color_string n≠3/4 → 'black'）+ linewidths
        列表静默不绘。
        
        未接线（记录）：cmap/vmin/vmax（无数组数据源——set_cmap/set_clim
        写字段仍不参与渲染）、antialiaseds/zorder（无 zorder 基础设施）、
        label（旧亦忽略——图例不含 collection）；PathCollection 仍丢弃
        （patch else 分支——旧行为）。
        """
        ...

    def add_patch(self, patch) -> typing.Any:
        ...

    def add_patch_batch(self, polygons, closed = True, facecolors = None, edge = None, fill = True, linewidth = 0.0, alpha = 1.0, linestyle = None) -> typing.Any:
        """
        批量多边形入口：一次跨边界调用 push N 个 Patch 元素（quiver/hexbin
        性能——消除逐多边形 N 次 add_patch_data 的调用开销）。facecolors
        逐多边形循环取色（n-or-1 广播）；None → add_patch_data 内部默认循环色。
        """
        ...

    def add_patch_data(self, vertices, closed = True, face = None, edge = None, fill = True, linewidth = 1.0, alpha = 1.0, linestyle = None) -> typing.Any:
        """
        P0-12（2026-12-05）：添加数据 Patch——Python 侧 add_patch 消费
        （Rectangle/Circle/Ellipse/Polygon 预计算顶点；plotters Polygon 填充 + 逐边描边）。
        
        参数:
            vertices: 顶点序列 [(x, y), ...]（数据坐标）
            closed: 是否闭合（填充自动闭合；描边按此闭合回起点）
            face: 填充色（'none'/空白 = 不填充；fill=True 且未指定 = mpl 'auto' 默认循环色）
            edge: 描边色（'none'/空白/未指定 = 不描边，mpl Patch._edge_default=False）
            fill: 是否填充（mpl fill 参数，默认 True）
            linewidth: 描边宽度（points，默认 1.0 = mpl lines.linewidth）
            alpha: 透明度（0-1，自动 clamp）
            linestyle: 描边线型（2026-12-19 item 5——mpl Patch linestyle；'--'/':'
                /'-.' 虚线/点线，'-' / None = 实线）
        """
        ...

    def angle_spectrum(self, x, Fs = None, **kwargs) -> typing.Any:
        """
        mpl Axes.angle_spectrum：相位谱 angle(X)，返回 (spectrum, freqs)。
        """
        ...

    def annotate(self, text, xy, xytext = None, fontsize = None, color = None, arrowprops = None, xycoords = 'data', textcoords = None, ha = None, family = None, **kwargs) -> AnnotationHandle:
        """
        添加带箭头的文本标注 (由 Rust 层实现)
        
        参数:
            text: 标注文本
            xy: 被标注点的坐标 (x, y)
            xytext: 文本放置位置, 若提供且 arrowprops 非 None 则绘制箭头到 xy
            fontsize: 字体大小 (默认 12.0)
            color: 文本颜色
            arrowprops: 箭头属性字典 (None 表示不画箭头; 空 dict 表示简单箭头)
            xycoords: xy 的坐标系 ('data' / 'axes fraction' / 'yaxis_transform' / 'xaxis_transform')
            textcoords: xytext 的坐标系 ('data' / 'offset points' / ...); None 时与 xycoords 一致
            ha: 水平对齐 ('left' / 'center' / 'right')
            family: 字体族
        """
        ...

    def autoscale(self, enable = True, axis = 'both', tight = None) -> typing.Any:
        ...

    def autoscale_view(self, tight = None, scalex = True, scaley = True) -> typing.Any:
        ...

    def axhline(self, y = None, color = None, linestyle = None, linewidth = None, xmin = None, xmax = None, alpha = None) -> typing.Any:
        """
        mpl Axes.axhline（第十批扩参 2026-12-06）：xmin/xmax = axes fraction
        跨距（mpl axhline@749——get_yaxis_transform(which='grid') 语义——
        x 取 axes 分数、y 取数据；任一给定 → x_frac（缺省补 0.0/1.0——mpl
        默认），渲染期 against bounds 解析（draw-time——limits 未定亦正确）；
        两 None → 全幅参考线（现状零变化）。bounds 不变（fraction 与全幅
        同语义——不参与 x 范围）。
        mpl Axes.axhline：水平参考线（横贯 x 轴全宽）。
        
        2026-12-18 扩参（vswr_analyze.py axhline(alpha=0.5) 断点）：alpha =
        线透明度（mpl **kwargs→Line2D alpha 子集——HLine.alpha 字段，渲染期
        draw_single_line_alpha mix 消费；hlines/vlines 同字段暂恒 1.0——子集记录）。
        
        示例:
            >>> ax.axhline(0, color="red", linestyle="--", linewidth=1)
            >>> ax.axhline(0.5, xmin=0.2, xmax=0.8)  # 轴分数范围
        """
        ...

    def axhspan(self, ymin, ymax, color = None, alpha = 0.3, label = None) -> typing.Any:
        """
        绘制水平区间填充 (在 y 方向高亮 ymin 到 ymax 的水平带)
        
        参数:
            ymin: y 轴下限
            ymax: y 轴上限
            color: 填充颜色
            alpha: 透明度 (0.0-1.0, 默认 0.3)
            label: 图例标签
        mpl Axes.axhspan：横跨 y ∈ [ymin, ymax] 的水平色带。
        
        示例:
            >>> ax.axhspan(0.8, 1.0, color="green", alpha=0.2)
        """
        ...

    def axis(self, arg = None, **kwargs) -> typing.Any:
        """
        mpl Axes.axis：读取或设置轴显隐状态。
        
        示例:
            >>> ax.axis("off")     # 隐藏坐标轴（图片显示常用）
            >>> ax.axis("on")
            >>> print(ax.axis())   # 读取当前 (xmin, xmax, ymin, ymax)
        """
        ...

    def axline(self, xy1, xy2 = None, slope = None, color = None, linestyle = None, linewidth = None) -> typing.Any:
        """
        绘制无限长直线（mpl Axes.axline 语义：两点形式或一点 + 斜率形式，
        "Exactly one of 'xy2' and 'slope' must be given"——lines.py:1540-1543；
        渲染图表空间无限延伸后裁剪到绘图区）。
        
        slope 仅线性尺度可用（mpl：非线性 → TypeError——slope 在非线性尺度
        下无明确意义，_axes.py axline 原文）；datalim 仅贡献用户给定点
        （slope 形式只贡献 xy1，见 compute_bounds AxLine 臂）。
        """
        ...

    def axvline(self, x = None, color = None, linestyle = None, linewidth = None, ymin = None, ymax = None, alpha = None) -> typing.Any:
        """
        mpl Axes.axvline（第十批扩参 2026-12-06）：ymin/ymax = axes fraction
        跨距（同 axhline 对称——get_xaxis_transform 语义——y 取 axes 分数、
        x 取数据）。
        mpl Axes.axvline：垂直参考线（纵贯 y 轴全高）。
        
        2026-12-18 扩参：alpha 同 axhline 对称（线透明度——VLine.alpha 字段）。
        
        示例:
            >>> ax.axvline(0, color="gray", linestyle=":")
            >>> ax.axvline(2.5, ymin=0.1, ymax=0.9)
        """
        ...

    def axvspan(self, xmin, xmax, color = None, alpha = 0.3, label = None) -> typing.Any:
        """
        绘制垂直区间填充 (在 x 方向高亮 xmin 到 xmax 的垂直带)
        
        参数:
            xmin: x 轴下限
            xmax: x 轴上限
            color: 填充颜色
            alpha: 透明度 (0.0-1.0, 默认 0.3)
            label: 图例标签
        mpl Axes.axvspan：纵跨 x ∈ [xmin, xmax] 的垂直色带。
        
        示例:
            >>> ax.axvspan(2, 3.5, color="orange", alpha=0.2, label="异常区")
        """
        ...

    def bar(self, x, height, width = 0.8, color = None, label = None, bottom = None, edgecolor = None, linewidth = None, **kwargs) -> list[BarHandle]:
        """
        mpl Axes.bar（第四批扩参 2026-12-06）：bottom（标量或序列广播——
        显式影响 sticky 基线/margin 语义）、edgecolor/linewidth（逐柱描边——
        mpl kwargs 子集）；返回 BarHandle 列表（mpl BarContainer 子集——
        list-like 逐柱 get/set，容器级方法未接线记录）。
        
        签名: bar(x, height, width=0.8, color=None, label=None, bottom=None,
            edgecolor=None, linewidth=None)
        
        示例:
            >>> ax.bar(["A", "B", "C"], [3, 7, 5], width=0.6,
            ...        color="steelblue", label="销量")
            >>> ax.bar(x2, h2, bottom=h1, label="堆叠段")  # 堆叠
            >>> ax.legend()
        """
        ...

    def bar_label(self, container, labels = None, fmt = '%g', label_type = 'edge', padding = 0, **kwargs) -> typing.Any:
        """
        mpl Axes.bar_label（3.4+）：给条形图柱子加数值标注，返回 Text 列表。
        
        纯 Python 实现：遍历 container 句柄取柱几何，调 self.text 标注。
        子集：竖向 Bar 语义（BarH 横向标注位置近似——get_height 对 BarH
        返回厚度）；sticky padding 细节未接线。
        """
        ...

    def barh(self, y, width, height = 0.8, color = None, label = None, left = None, edgecolor = None, linewidth = None, **kwargs) -> list[BarHandle]:
        """
        mpl Axes.barh（第四批扩参——left 对应 bar 的 bottom，对称；返回
        BarHandle 列表）。
        
        签名: barh(y, width, height=0.8, color=None, label=None, left=None,
            edgecolor=None, linewidth=None)
        
        示例:
            >>> ax.barh(["任务1", "任务2"], [5, 8], color="orange", label="耗时")
            >>> ax.legend()
        """
        ...

    def boxplot(self, x, labels = None, vert = True, positions = None, widths = None, whis = 1.5, showfliers = True, sym = None, showmeans = None, meanline = None, notch = None, patch_artist = None) -> typing.Any:
        """
        mpl Axes.boxplot（第六批扩参 2026-12-06）：positions/widths（广播——
        默认 1..n / 0.6）、whis（标量须栏因子——tuple 形式 TypeError）、
        showfliers；**vert=False 真实接线**（历史偏差：参数接受但渲染恒
        竖直——本批修复）；whisker 语义 = fence 内最远数据点（mpl——此前
        clamp min/max 可致须线落在无数据位置）；fliers 渲染补全（mpl 默认
        行为——此前缺失）。返回 dict（mpl bxp 契约：'boxes'/'medians' 句柄
        列表；'fliers'/'whiskers'/'caps'/'means' 空列表——子集记录）。
        
        未接线（记录）：notch/patch_artist/meanline/showmeans/bootstrap/
        usermedians/conf_intervals/capwidths/boxprops 族/orientation/tick_
        labels/manage_ticks/autorange/zorder/label；2D 输入取向偏差（rsplotlib
        按行箱、mpl 按列箱）；median 线宽/visible（句柄 set → NotImplementedError
        显式）。
        """
        ...

    def bxp(self, *args, **kwargs) -> typing.Any:
        """
        mpl Axes.bxp：boxplot 的底层名（rsplotlib 转发 boxplot）。
        
        子集：mpl bxp 接受预计算统计量（bxpstats），rsplotlib 仅支持原始
        数据形态——统计量形态按 boxplot 的原始数据路径处理（记录）。
        """
        ...

    def cla(self, ) -> typing.Any:
        """
        mpl Axes.cla/clear 重置范围（_base.py __clear:1341）：children/
        title/轴标签/scale（回 linear）/ticks/grid/spine/margins/显式 limits
        全部回到默认；stash 保留：轴可见性（axis_off ≈ mpl xaxis/yaxis
        visibility stash）与 patch 状态（facecolor）、结构性链接（self_py
        Python 对象链接 / twin_axes / projection）。实现镜像 Axes::new
        默认值（单一事实来源——新增字段自动覆盖）。
        子集：mpl 同时重置共享轴 scale——twin 链接保留不联动重置（记录）。
        """
        ...

    def clabel(self, cs, fontsize = None, **kwargs) -> typing.Any:
        """
        mpl Axes.clabel：在等值线上标注 level 值（简化——每级取一条
        线段中点）。返回标注文本句柄列表（Line2D/Text 模型外——None 记录）。
        """
        ...

    def clear(self, ) -> typing.Any:
        """
        mpl Axes.clear（_base.py:1483）：clear/cla 互为别名（mpl 按
        _subclass_uses_cla 分发——对 rsplotlib 单实现即同一操作）；
        mpl 主名入口。
        """
        ...

    def cohere(self, x, y, NFFT = 256, Fs = None, noverlap = None, **_) -> typing.Any:
        """
        mpl Axes.cohere：相干性 |Pxy|²/(Pxx·Pyy)，返回 (Cxy, freqs)。
        """
        ...

    def contour(self, X, Y, Z, levels = None, cmap = None, **kwargs) -> typing.Any:
        """
        mpl Axes.contour：线式等高线（marching squares 纯 Python 实现）。
        
        用法:
            ax.contour(X, Y, Z)                  # 自动 7 级
            ax.contour(X, Y, Z, levels=[0, 1, 2], cmap="viridis")
        
        Args:
            X/Y: 1D 坐标（或 meshgrid 2D，取首行/首列）；Z: 二维值网格
            levels: None（自动 7 级均分）或显式 level 列表
            cmap: 色图名（按 level 线性采样）
        
        子集：返回轻量 _ContourSet（mpl 返回 QuadContourSet——含 levels/
        线段数据源，供 clabel 使用）；clabel 为简化标注（每级取一条线段
        中点）；等值线不参与 bounds autoscale（建议先画底图或手动 set_xlim）。
        """
        ...

    def contourf(self, *args, **kwargs) -> typing.Any:
        ...

    def csd(self, x, y, NFFT = None, Fs = None, noverlap = None, **_) -> typing.Any:
        """
        mpl Axes.csd：交叉谱密度（复数），返回 (Pxy, freqs)。
        """
        ...

    def ecdf(self, x, weights = None, complementary = False, orientation = 'vertical', compress = False, **kwargs) -> Line2D:
        """
        mpl Axes.ecdf（3.8+）：经验累积分布函数阶梯线，返回 Line2D。
        
        纯 Python 实现：排序 x → 累计概率 → steps 阶梯线（drawstyle 由
        complementary/orientation 组合决定，与 mpl _axes.py:8131-8146 一致）。
        子集：sticky_edges 未接线；compress 为相邻同值合并（语义等价）。
        """
        ...

    def enable_colorbar(self, ) -> typing.Any:
        """
        基于当前记录的 mappable 启用颜色条；无 mappable 时按 viridis / [0,1] 兜底。
        第七批：返回 ColorbarHandle（mpl Figure.colorbar 返回 Colorbar——
        set_label/set_ticks/remove 链式）。
        """
        ...

    def enable_colorbar_ex(self, location = None, orientation = None, shrink = None, aspect = None, pad = None, fraction = None, label = None, extend = None, ticks = None, format = None) -> typing.Any:
        """
        启用颜色条并应用 matplotlib `Figure.colorbar` 的完整参数。
        
        location 优先于 orientation（若给定 top/bottom 则强制水平）。未提供的参数
        沿用 `from_mappable` 的 matplotlib 缺省值。第七批：返回 ColorbarHandle
        （mpl 方向——链式 set_label/set_ticks/remove）。
        """
        ...

    def errorbar(self, x, y, yerr = None, xerr = None, fmt = '', color = None, label = None, capsize = 3.0, ecolor = None, elinewidth = None, capthick = None, lolims = False, uplims = False, xlolims = False, xuplims = False) -> typing.Any:
        """
        mpl Axes.errorbar（第四批扩参——mpl 签名 (…, fmt, ecolor, elinewidth,
        capsize, …, capthick)；rsplotlib 顺序偏差系既有，新参 append 尾部）：
        ecolor（误差棒色——None 随 color）、elinewidth（误差棒线宽——None=1.0）、
        capthick（端帽线宽——None 随 elinewidth）。barsabove/lolims/errorevery/
        elinestyle 未接线（子集记录）。返回 None（mpl 返回 errorbar 容器——
        子集记录）。
        
        示例:
            >>> ax.errorbar(x, y, yerr=err, fmt="o-", capsize=4,
            ...             ecolor="gray", label="测量")
            >>> ax.legend()
        """
        ...

    def eventplot(self, positions, orientation = 'horizontal', lineoffsets = 1, linelengths = 1, linewidths = None, colors = None, alpha = None, linestyles = 'solid', **kwargs) -> typing.Any:
        """
        mpl Axes.eventplot：在给定位置绘制相同组平行线（spike raster）。
        
        纯 Python 实现：逐行经 vlines/hlines 通道绘制（与 mpl 广播逻辑一致）。
        子集：返回 None（mpl 返回 EventCollection 列表——无该容器模型
        记录）；sticky_edges 未接线。
        """
        ...

    def fill(self, *args, **kwargs) -> typing.Any:
        """
        mpl Axes.fill：绘制一个或多个闭合填充多边形。
        
        子集：经 add_patch_data 通道实现，返回 None（mpl 返回 Polygon 列表
        ——无句柄模型记录）；仅支持 color/facecolor/alpha/linewidth kwargs。
        """
        ...

    def fill_between(self, x, y1, y2 = None, color = None, alpha = 0.3, label = None) -> typing.Any:
        """
        mpl Axes.fill_between：填充两条水平曲线之间的区域。
        
        参数:
            x: 共享横坐标；y1/y2: 上下边界曲线（y2 缺省 = 0）
            color: 填充色；alpha: 透明度（默认 0.3）；label: 图例标签
        
        示例:
            >>> ax.fill_between(x, y - err, y + err, color="blue", alpha=0.2)
            >>> ax.fill_between(x, y, 0, label="面积")  # 曲线到 0 基线
        """
        ...

    def fill_betweenx(self, y, x1, x2 = None, color = None, alpha = 0.3, label = None) -> typing.Any:
        """
        mpl Axes.fill_betweenx：填充两条垂直曲线之间的区域（fill_between 横纵对称）。
        
        示例:
            >>> ax.fill_betweenx(y, x1, x2, color="teal", alpha=0.3)
        """
        ...

    def get_clim(self, ) -> tuple[float, float]:
        """
        mpl Axes.get_clim：最近图像元素的 (vmin, vmax)（构建时含自动范围）。
        
        示例:
            >>> lo, hi = ax.get_clim()
        """
        ...

    def get_cmap(self, ) -> str:
        """
        mpl Image.get_cmap：最近图像元素的色图名。
        
        示例:
            >>> print(ax.get_cmap())
        """
        ...

    def get_gridspec(self, ) -> typing.Any:
        ...

    def get_legend_entries(self, ) -> typing.Any:
        """
        当前图例条目 (label, color_hex, linestyle, marker, linewidth, alpha) 列表
        ——get_legend_handles_labels 的数据源，与 set_legend_entries 输入形态一致。
        """
        ...

    def get_legend_handles_labels(self, legend_handler_map = None) -> typing.Any:
        """
        mpl Axes.get_legend_handles_labels：返回当前轴的 (handles, labels)。
        
        handles 为内部条目元组 (label, color_hex, ls, marker, lw, alpha)——
        可无损传回 ax.legend(handles, labels)（legend 的 handles 路径已兼容
        元组条目）。子集：不含 patch/collection 句柄对象（无句柄模型记录）。
        """
        ...

    def get_lines(self, ) -> typing.Any:
        """
        matplotlib 兼容：返回本坐标轴上所有折线（plot 生成的 Line2D）句柄列表。
        与 matplotlib 语义一致，仅收集 Line 元素（不含 scatter/bar/fill 等）。
        """
        ...

    def get_position(self, original = None) -> typing.Any:
        """
        mpl Axes.get_position@1152——轴在 figure 中的位置（[left, bottom,
        width, height] list——rsplotlib 子集：list 而非 Bbox——可索引/可
        迭代——记录）。original=True → 分配位置（position——创建期注入）；
        False/None（默认）→ active 位置（position_override 优先——
        set_position——mpl 'active' 语义——rsplotlib 无 aspect 调整
        active——记录）。创建期恒注入（subplots/add_axes/add_subplot/
        twin 继承）→ 通常非 None（防御 None → py None）。
        """
        ...

    def get_projection(self, ) -> typing.Any:
        """
        获取投影类型（matplotlib 兼容）
        """
        ...

    def get_title(self, ) -> typing.Any:
        """
        返回坐标轴标题
        """
        ...

    def get_xaxis_transform(self, ) -> typing.Any:
        """
        返回 x 轴混合变换的标记 (x 取 data 坐标, y 取 axes 分数)。
        
        可作为 annotate 的 xycoords 传入, 语义同 matplotlib 的 ax.get_xaxis_transform()。
        """
        ...

    def get_xlabel(self, ) -> typing.Any:
        """
        mpl Axes.get_xlabel（_base.py:3677）：mpl 返回 x 轴标签 Text 对象
        （常接 .get_text()）；子集：rsplotlib 标签为字符串字段——直接返回
        字符串（Text 对象方法未接线，记录于 API_GAP_ANALYSIS）。
        """
        ...

    def get_xlim(self, ) -> tuple[float, float]:
        """
        获取 x 轴范围
        """
        ...

    def get_xscale(self, ) -> typing.Any:
        """
        mpl Axes.get_xscale：返回尺度名（'linear'/'log'/'symlog'，P0-14 补齐）
        """
        ...

    def get_yaxis_transform(self, ) -> typing.Any:
        """
        返回 y 轴混合变换的标记 (x 取 axes 分数, y 取 data 坐标)。
        
        可作为 annotate 的 xycoords 传入, 语义同 matplotlib 的 ax.get_yaxis_transform()。
        """
        ...

    def get_ylabel(self, ) -> typing.Any:
        """
        mpl Axes.get_ylabel（与 get_xlabel 对称；_base.py:3945）。
        """
        ...

    def get_ylim(self, ) -> tuple[float, float]:
        """
        获取 y 轴范围
        """
        ...

    def get_yscale(self, ) -> typing.Any:
        ...

    def grid(self, visible = None, c = None, ls = None, lw = None, axis = None, which = None, linestyle = None, alpha = None) -> None:
        """
        mpl Axes.grid（第十批扩参 2026-12-06）：which（mpl grid@_base.py:
        3405 默认 'major'——'minor'/'both' → 启用 minor 网格（镜像
        minorticks_on——mesh per-axis 派生 axes_mesh:213/225 双向开启）；
        None/'major' → 不触碰 minor 状态（零变化默认）；major 抑制/minor
        样式字段（minor_grid_color 等独立）未接线——子集记录；无效值静默
        忽略（宽松——记录）。
        
        签名: grid(visible=None, c=None, ls=None, lw=None, axis=None, which=None,
            linestyle=None, alpha=None)
        
        2026-12-18 扩参（vswr_analyze.py grid(True, linestyle=':', alpha=0.6)
        断点）：linestyle = mpl 名（优先于 rsplotlib 别名 ls——两者同语义）；
        alpha = 网格线透明度（0-1，渲染期 grid_alpha 消费——draw_grid_lines
        mix 路径；主/副网格共用单一字段——per-which alpha 区分子集记录）。
        
        示例:
            >>> ax.grid(True, ls="--", lw=0.5, axis="y")  # 仅 y 向网格
            >>> ax.grid(True, which="both")               # 含 minor 网格
            >>> ax.grid(True, linestyle=":", alpha=0.6)   # mpl 命名
        """
        ...

    def hexbin(self, x, y, gridsize = 20, cmap = None, **kwargs) -> typing.Any:
        """
        mpl Axes.hexbin：二维直方六边形分箱热图。
        
        用法:
            ax.hexbin(x, y, gridsize=20, cmap="viridis")
        
        Args:
            gridsize: x 方向六边形列数（默认 20——mpl 100，性能子集记录）
            cmap: 色图名（计数线性采样，viridis 默认）
        
        子集：返回 None（mpl 返回 PolyCollection）；mincnt/extents/
        edgecolors 未接线。分箱归属计算在 Rust 端 hexbin_bins 完成
        （性能——纯 Python 循环 62ms → <5ms，PERF_AUDIT P1）。
        """
        ...

    def hexbin_bins(self, x, y, xmin, xmax, ymin, ymax, gridsize = 20) -> typing.Any:
        """
        hexbin 分箱入口（性能——分箱归属计算全部 Rust 内完成，Python 层仅
        cmap 映色与批量渲染）：返回非空六边形的 (中心 x, 中心 y, 计数) 列表。
        错列网格最近中心 = 六边形归属（与 mpl hexbin 分箱语义一致）。
        """
        ...

    def hist(self, x, bins = None, range = None, density = False, weights = None, cumulative = 0, bottom = None, histtype = None, align = None, orientation = None, rwidth = None, log = False, color = None, facecolor = None, label = None, stacked = False, alpha = 1.0) -> typing.Any:
        """
        mpl Axes.hist：直方图，返回 (n, bins, patches)。
        
        签名: hist(x, bins=None, range=None, density=False, weights=None,
            cumulative=0, bottom=None, histtype=None, align=None, orientation=None,
            rwidth=None, log=False, color=None, facecolor=None, label=None,
            stacked=False, alpha=1.0)
        
        参数:
            x: 数据（序列或多数据集嵌套序列）
            bins: 柱数(int)或显式分箱边界序列；range: 统计范围 (min, max)
            density: 归一化为概率密度；cumulative: 累积直方图
            histtype: 'bar'、'step'；color/facecolor: 填充色
            label: 图例标签；alpha: 透明度
        
        示例:
            >>> n, bins, patches = ax.hist(data, bins=20, density=True,
            ...                             color="skyblue", label="分布")
            >>> ax.legend()
        """
        ...

    def hlines(self, y, xmin = None, xmax = None, color = None, linestyle = None, linewidth = None, **kwargs) -> typing.Any:
        """
        在指定 y 位置绘制多条水平线段（mpl Axes.hlines 语义：每个 y 一条
        从 xmin 到 xmax 的线段，数据坐标；标量或序列广播）。未提供端点 →
        mpl 经典默认 0.0/1.0。axhline 支持 axes-fraction xmin/xmax（第十批
        ——x_frac 字段；hlines 自身端点仍数据坐标）。
        
        示例:
            >>> ax.hlines([1, 2, 3], 0, 10, color="green", linestyle="-")
        """
        ...

    def imshow(self, x, cmap = None, aspect = 'equal', vmin = None, vmax = None, alpha = None, origin = None, interpolation = None, norm = None, extent = None, **kwargs) -> ScalarFormatter:
        """
        mpl Axes.imshow：显示二维图像/矩阵。
        
        签名: imshow(x, cmap="viridis", aspect="equal", vmin=None, vmax=None,
            alpha=None, origin=None, interpolation=None, norm=None)
        
        参数:
            x: 2D 数组（嵌套序列）或 RGB(A) 3D 数组
            cmap: 色图名（"viridis"、"hot"、"coolwarm" 等）
            vmin/vmax: 色值归一化上下限；alpha: 透明度
            origin: 'upper'（默认）或 'lower'，行序方向
        
        示例:
            >>> ax.imshow([[0, 1], [2, 3]], cmap="hot", vmin=0, vmax=3)
            >>> fig.colorbar()  # 附加色条
        """
        ...

    def invert_xaxis(self, ) -> typing.Any:
        """
        反转 x 轴方向（matplotlib 兼容）
        """
        ...

    def invert_yaxis(self, ) -> typing.Any:
        """
        反转 y 轴方向（matplotlib 兼容）
        """
        ...

    def legend(self, *args, **kwargs) -> None:
        """
        mpl Axes.legend：在轴上放置图例。
        
        签名: legend(loc="best", facecolor=None, framealpha=None, edgecolor=None,
            fontsize=None, ncol=None, frameon=None, shadow=None, title=None,
            title_fontsize=None, labelcolor=None, borderpad=None, labelspacing=None,
            handlelength=None, handletextpad=None, columnspacing=None)
        
        参数:
            loc: 位置 'best'、'upper right'、'lower left'、'center' 等
            ncol: 图例列数；fontsize: 字号；title: 图例标题
            frameon: 是否显示边框；facecolor/edgecolor/framealpha: 框样式
            labelspacing/handlelength/handletextpad/columnspacing: 间距微调
        
        示例:
            >>> ax.plot(x, y, label="正弦")
            >>> ax.legend(loc="upper right", ncol=2, frameon=False, title="图例")
        """
        ...

    def loglog(self, *args, **kwargs) -> typing.Any:
        """
        双轴对数刻度绘图（mpl Axes.loglog——OO patch——语义同 plt.loglog）。
        """
        ...

    def magnitude_spectrum(self, x, Fs = None, **kwargs) -> typing.Any:
        """
        mpl Axes.magnitude_spectrum：幅值谱 |X|/win.sum()，返回 (spectrum, freqs)。
        """
        ...

    def margins(self, *margins, x = None, y = None, tight = None) -> typing.Any:
        """
        设置或查询自动缩放边距（mpl Axes.margins 完整兼容语义，#18——2026-12-05）。
        
        - 无参数：返回 (xmargin, ymargin)，不修改任何值（getter 模式）
        - 单个位置参数：同时设置 x/y 双轴；两个位置参数：依次设置 x/y
        - 关键字 x=/y=：设置单轴；位置与关键字混用抛 TypeError（mpl 一致）
        - margin 必须大于 -0.5，否则 ValueError（mpl set_xmargin/set_ymargin 校验一致）
        - tight 仅接受不生效（rsplotlib 自动缩放为边距占比惰性计算，无刻度对齐
          padding 机制，tight=True 恒为实际语义）
        - 显式 set_xlim/set_ylim 优先；负值向内收缩（zoom in）
        """
        ...

    def minorticks_off(self, ) -> typing.Any:
        """
        matplotlib 兼容：禁用次刻度
        """
        ...

    def minorticks_on(self, ) -> typing.Any:
        """
        matplotlib 兼容：启用次刻度（major + minor）
        """
        ...

    def pcolormesh(self, *args, **kwargs) -> typing.Any:
        ...

    def phase_spectrum(self, x, Fs = None, **kwargs) -> typing.Any:
        """
        mpl Axes.phase_spectrum：解缠绕相位谱，返回 (spectrum, freqs)。
        """
        ...

    def pie(self, x, labels = None, colors = None, autopct = None, startangle = 0.0, explode = None, radius = 1.0, center = None, counterclock = True, pctdistance = None, labeldistance = None) -> typing.Any:
        """
        mpl Axes.pie（第五批扩参 2026-12-06）：radius/center/counterclock/
        pctdistance/labeldistance + autopct callable（创建期预计算——mpl
        autopct(100*frac) 语义）；返回 (wedges, texts, autotexts) 三元组句柄
        列表（mpl 经典契约——现代版 mpl 返回 pc 容器对象；rsplotlib 子集用
        元组，记录）。
        
        子集未接线（mpl 签名无对应参数 → pyo3 TypeError 显式）：shadow/
        wedgeprops/textprops/frame/rotatelabels/normalize/hatch/wedge_labels/
        wedge_label_distance（mpl 3.12 新 API）。其余 mpl 偏差（记录）：
        autopct 格式串 = rsplotlib 启发式（覆盖常见 %%/%d%% 形式——mpl 为
        真 Python % 格式化）；mpl pie 另设固定 xlim/ylim（center±1.25）+ 隐藏
        刻度——rsplotlib 保持 bounds 贡献模型 + 刻度可见；labels 楔上放置
        mpl 3.12 起弃用（→ wedge_labels）——rsplotlib 保持既有行为；
        pctdistance/labeldistance 默认保持 rsplotlib 现值（0.7/1.3——mpl
        0.6/≈1.1）。
        """
        ...

    def plot(self, *args, **kwargs) -> list[Line2D]:
        """
        mpl Axes.plot：绘制折线/标记图，返回 Line2D 句柄。
        
        签名: plot(x, y, fmt=None, label=None, color=None, linestyle="-", marker=None,
            linewidth=None, lw=None, c=None, ls=None, markersize=None,
            markeredgewidth=None, markerfacecolor=None, markeredgecolor=None,
            solid_capstyle=None, alpha=1.0)
        
        参数:
            x, y: 等长数据序列
            fmt: 格式串（第 3 位置参数），如 "ro-"=红圆实线、"g^"=绿三角
            label: 图例标签；color/c: 颜色；linestyle/ls: '-'、'--'、'-.'、':'
            marker: 'o'、'^'、's' 等；linewidth/lw 线宽；markersize 标记大小
            alpha: 透明度 [0, 1]
        
        示例:
            >>> ax.plot([0, 1, 2], [0, 1, 4], "ro-", label="平方")
            >>> ax.plot([0, 1, 2], [1, 2, 3], linestyle="--", color="blue")
            >>> ax.legend()
        """
        ...

    def psd(self, x, NFFT = None, Fs = None, detrend = None, window = None, noverlap = None, pad_to = None, sides = 'default', scale_by_freq = None) -> typing.Any:
        """
        mpl Axes.psd：功率谱密度，返回 (Pxx, freqs)。
        """
        ...

    def quiver(self, x, y, u, v, scale = None, color = None, **kwargs) -> typing.Any:
        """
        mpl Axes.quiver：向量场箭头（每支箭一个五边形闭合多边形）。
        
        Args:
            x/y: 箭尾位置；u/v: 向量分量
            scale: None = 自动（最大箭长 ≈ 3 �网格间距）；标量 = 数据单位/箭长
        
        子集：angles 固定 'xy'（数据坐标）；linewidths/alpha 透传；
        返回 None（mpl 返回 Quiver）。
        """
        ...

    def quiverkey(self, X, Y, U, label, scale = None, **kwargs) -> typing.Any:
        """
        mpl Axes.quiverkey：参考箭 + 标签（axes 分数坐标 0-1）。
        
        用法:
            q = ax.quiver(X, Y, U, V, scale=0.08)
            ax.quiverkey(0.85, 0.9, 2.0, "2 m/s", scale=0.08)
        
        Args:
            X/Y: 参考箭尾位置（axes 分数坐标）；U: 参考长度（数据单位）
            scale: 数据单位/箭长（需与 quiver 调用一致——缺省 1.0）
        
        子集：Q 参数忽略（无 Quiver 句柄模型）；参考箭固定水平；
        返回 None。
        """
        ...

    def register_secondary_axis(self, which, location, forward, inverse = None) -> typing.Any:
        """
        注册二级坐标轴（secondary_xaxis / secondary_yaxis）。
        `which` 为 "x" 或 "y"；`forward` 把主轴数据映射到二级刻度值，`inverse` 可选。
        """
        ...

    def remove(self, ) -> None:
        ...

    def scatter(self, x, y, s = None, c = None, marker = None, label = None, alpha = 1.0, edgecolor = None, linewidth = None, **kwargs) -> typing.Any:
        """
        mpl Axes.scatter：散点图。
        
        签名: scatter(x, y, s=None, c=None, marker="o", label=None, alpha=1.0,
            edgecolor=None, linewidths=None)
        
        参数:
            x, y: 等长数据序列
            s: 标记面积（mpl 语义 = markersize²，默认 36.0）
            c: 颜色；marker: 标记样式（默认 'o'）；label: 图例标签
            edgecolor/linewidths: 标记描边色与线宽；alpha: 透明度
        
        示例:
            >>> ax.scatter(x, y, s=50, c="red", marker="^", label="观测")
            >>> ax.legend()
        """
        ...

    def scatter_multi(self, x, y, s = None, c = None, marker = 'o', label = None, alpha = 1.0, edgecolor = None, linewidths = None, cmap = None, vmin = None, vmax = None) -> typing.Any:
        """
        散点图 (支持每个点独立颜色和大小, Rust 层批量实现)
        
        参数:
            x: x 坐标列表
            y: y 坐标列表
            s: 每个点的大小 (列表), 或 None 用默认
            c: 每个点的颜色 (颜色字符串列表), 或数值列表配合 cmap 经 colormap 上色, 或 None 用默认
            marker: 标记形状 ('o', 's', '^', 'D', '*', 'x', '+', 'v', '<', '>')
            label: 图例标签
            alpha: 透明度 (0.0-1.0)
            cmap/vmin/vmax: 当 c 为数值列表时, 用该 colormap 与归一化范围直接求逐点 RGB
        """
        ...

    def secondary_xaxis(self, location = None, functions = None, *args, **kwargs) -> typing.Any:
        ...

    def secondary_yaxis(self, location = None, functions = None, *args, **kwargs) -> typing.Any:
        ...

    def semilogx(self, *args, **kwargs) -> typing.Any:
        """
        x 轴对数刻度绘图（mpl Axes.semilogx——OO patch——语义同 plt.semilogx）。
        """
        ...

    def semilogy(self, *args, **kwargs) -> typing.Any:
        """
        y 轴对数刻度绘图（mpl Axes.semilogy——OO patch——语义同 plt.semilogy）。
        """
        ...

    def set(self, **kwargs) -> typing.Any:
        ...

    def set_aspect(self, aspect, anchor = None, adjustable = None, numerically = None) -> typing.Any:
        """
        设置纵横比：'auto'（默认，填满子图框）、'equal'（X/Y 轴单位长度相同）、
        数值比例（>0，如 2.0）或数值字符串。matplotlib 兼容：接受 str/float/int。
        
        mpl 扩参（2026-12-18——vswr_analyze.py set_aspect('equal', adjustable='box')
        断点）：anchor/adjustable/numerically 接线签名——adjustable='box'/None 为
        现有行为（数据区等比缩放居中——figure.rs aspect 消费）；'datalim'（mpl
        扩展数据限语义）/显式 anchor（rsplotlib 恒中心锚 'C'）/numerically 未接线
        ——显式 UserWarning 不静默（P0-10 先例）。
        """
        ...

    def set_clim(self, vmin = None, vmax = None) -> None:
        """
        mpl Axes.set_clim：更新最近图像元素的色值归一化范围。
        
        None 参数保持现值（mpl clim(vmin=None, vmax=None) 语义）；对原始二维
        数据以新范围重上色（log/线性沿用构建时归一化类型）。RGB 路径图像与
        imshow 之外的元素不受影响。找不到可更新图像时抛 ValueError（mpl 文案）。
        
        示例:
            >>> ax.imshow(data, cmap="hot")
            >>> ax.set_clim(0, 10)
        """
        ...

    def set_cmap(self, cmap) -> None:
        """
        mpl Image.set_cmap：更新最近图像元素的色图（cmap）。
        
        与 set_clim 同构：对原始二维数据以新色图重上色（norm 范围不变）。
        RGB 路径图像（无 raw 快照）不受影响。找不到可更新图像时抛 ValueError。
        
        示例:
            >>> ax.imshow(data)
            >>> ax.set_cmap("cool")
        """
        ...

    def set_facecolor(self, color) -> typing.Any:
        ...

    def set_legend_entries(self, entries, loc = 'best', facecolor = None, framealpha = None, edgecolor = None, fontsize = None, frameon = None, shadow = None, title = None, title_fontsize = None, labelcolor = None, borderpad = None, labelspacing = None, handlelength = None, handletextpad = None, columnspacing = None, ncol = None, bbox_to_anchor = None) -> typing.Any:
        """
        用显式的 (label, color, linestyle, marker, linewidth) 条目替换图例内容并显示。
        供 Python 端 `ax.legend(handles, labels)` 使用：从 handles 取样式、labels 取文本。
        """
        ...

    def set_line_colors(self, start, colors) -> typing.Any:
        """
        第二十七批：LineCollection 活更新（mpl set_colors/set_linewidths
        live 语义——post-add 按 start 索引更新 N 个 Line 元素色/线宽）。
        colors = 逐元素色串（broadcast + 长度校验 Python 侧——n or 1）；
        越界/非 Line 元素跳过（bounds 守卫）。len<2 段跳过边缘 = 退化
        （n_pushed < len(segments)——set_colors 按 n_pushed 校验——子集记录）。
        """
        ...

    def set_line_linewidths(self, start, linewidths) -> typing.Any:
        """
        第二十七批：set_linewidths live（linewidths = 逐元素线宽——
        broadcast Python 侧）。
        """
        ...

    def set_mappable(self, cmap, vmin, vmax, norm = None) -> typing.Any:
        """
        记录最近一次可映射绘制的 (cmap, vmin, vmax[, norm])，供随后的 colorbar() 使用。
        norm 缺省为 "linear"（scatter 数值上色恒为线性）。
        """
        ...

    def set_position(self, pos, which = None) -> typing.Any:
        """
        mpl Axes.set_position@1176——设置轴位置（pos = [left, bottom,
        width, height]——list/tuple 4 元素——非 4 ValueError；Bbox 对象
        不支持——子集）。which：'both'（默认——original+active 双写）/
        'original'（仅写 position——注意 active 未显式设置时 get_position()
        跟随 position——mpl 独立 active 需创建注入→渲染风险——务实取舍
        ——记录）/ 'active'（仅写 position_override——渲染优先消费）/
        无效值 ValueError。
        """
        ...

    def set_secondary_label(self, which, label) -> typing.Any:
        """
        设置二级坐标轴的轴标签（由 _SecondaryAxis.set_xlabel/set_ylabel 回写）。
        """
        ...

    def set_title(self, text, *args, labelpad = None, loc = None, y = None, fontdict = None, fontweight = None, fontstyle = None, variant = None, **kwargs) -> None:
        """
        mpl Axes.set_title（第十批扩参 2026-12-06）：fontdict（dict 键提取
        fontsize/color/family——fontweight/fontstyle 忽略（字体基础设施限制
        ——P0-3 同记录）；update 次序从 mpl（default < fontdict < kwargs——
        平铺参数 ≈ kwargs 优先级最高 → fontdict 块先、平铺块后）+ y（axes
        fraction——mpl 默认 1.0 = 轴顶；None = title_y None → draw_title
        用 y_max 现状）。返回仍 ()——mpl 返回 Text——title 无元素模型不能
        返 TextHandle（记录）。
        
        签名: set_title(text, color=None, fontsize=None, family=None, loc=None,
            pad=None, fontdict=None, y=None)
        
        示例:
            >>> ax.set_title("频响曲线", fontsize=14, loc="center")
            >>> ax.set_title("局部放大", y=0.85)  # 标题下移（axes fraction）
        """
        ...

    def set_xaxis_major_locator(self, locator) -> typing.Any:
        """
        mpl Axis.set_major_locator：设置主刻度定位器（Python Locator 对象）。
        
        示例:
            >>> from rsplotlib.ticks.ticker import MultipleLocator
            >>> ax.yaxis.set_major_locator(MultipleLocator(0.2))
        """
        ...

    def set_xaxis_minor_locator(self, locator) -> typing.Any:
        ...

    def set_xlabel(self, text, *args, labelpad = None, loc = None, fontweight = None, fontstyle = None, variant = None, **kwargs) -> None:
        """
        mpl Axes.set_xlabel / set_ylabel：设置轴标签。
        
        签名: set_xlabel(text, color=None, fontsize=None, family=None, loc=None)
        
        参数:
            text: 标签文本；fontsize: 字号；color: 颜色
            family: 字体族（"sans-serif"、"monospace"、具体字体名）
            loc: 对齐 'left'、'center'、'right'
        
        示例:
            >>> ax.set_xlabel("时间 (s)", fontsize=12, color="black")
            >>> ax.set_ylabel("幅度 (dB)")
        """
        ...

    def set_xlim(self, left = None, right = None, **kwargs) -> None:
        """
        mpl Axes.set_xlim：设置 x 轴显示范围（set_ylim 对称）。
        
        签名: set_xlim(left=None, right=None) 或 set_xlim(l, r)；
            get_xlim() 返回当前 (left, right)。
        
        示例:
            >>> ax.set_xlim(0, 10)          # 等价 set_xlim(left=0, right=10)
            >>> lo, hi = ax.get_xlim()
        """
        ...

    def set_xscale(self, scale, linthresh = None, base = None, linscale = None) -> typing.Any:
        """
        P0-14：symlog 落地——linthresh/base/linscale 参数（mpl 默认 2/10/1，scale.py:613）。
        未知尺度或非法参数 → ValueError（mpl 行为；此前静默存字符串当 linear）。
        """
        ...

    def set_xticklabels(self, labels, **kwargs) -> typing.Any:
        """
        设置 x 轴刻度标签文本（须先经 set_xticks 固定刻度位置）。
        
        仅更新标签文本，不改动刻度位置；标签按位置与 xticks_val 对应（类别型 x 轴）。
        mpl Axes.set_xticklabels：设置 x 轴刻度标签文本（set_yticklabels 对称）。
        
        示例:
            >>> ax.set_xticks([0, 1, 2])
            >>> ax.set_xticklabels(["一月", "二月", "三月"])
        """
        ...

    def set_xticks(self, ticks = None, labels = None, **kwargs) -> typing.Any:
        """
        mpl Axes.set_xticks：设置 x 轴刻度位置（可带标签，set_yticks 对称）。
        
        示例:
            >>> ax.set_xticks([0, 0.5, 1], ["0", "50%", "100%"])
            >>> ax.set_yticks(range(0, 11, 2))
        """
        ...

    def set_yaxis_major_locator(self, locator) -> typing.Any:
        ...

    def set_yaxis_minor_locator(self, locator) -> typing.Any:
        ...

    def set_ylabel(self, text, *args, labelpad = None, loc = None, fontweight = None, fontstyle = None, variant = None, **kwargs) -> None:
        """
        mpl Axes.set_ylabel：设置 y 轴标签（与 set_xlabel 对称）。
        
        示例:
            >>> ax.set_ylabel("幅度 (dB)", fontsize=12)
        """
        ...

    def set_ylim(self, bottom = None, top = None, **kwargs) -> None:
        """
        mpl Axes.set_ylim：设置 y 轴显示范围（与 set_xlim 对称）。
        
        示例:
            >>> ax.set_ylim(-1, 1)          # 等价 set_ylim(bottom=-1, top=1)
            >>> lo, hi = ax.get_ylim()
        """
        ...

    def set_yscale(self, scale, linthresh = None, base = None, linscale = None) -> typing.Any:
        """
        mpl Axes.set_yscale：设置 y 轴尺度（set_xscale 对称）。
        
        参数:
            scale: 'linear'、'log'、'symlog'
            linthresh/base/linscale: symlog 专属参数（mpl scale.py 语义）
        
        示例:
            >>> ax.set_yscale("log")                    # 对数轴
            >>> ax.set_yscale("symlog", linthresh=2.0)  # 0/负值可用的对称对数
        """
        ...

    def set_yticklabels(self, labels, **kwargs) -> typing.Any:
        """
        设置 y 轴刻度标签文本（须先经 set_yticks 固定刻度位置）。
        
        仅更新标签文本，不改动刻度位置；标签按位置与 yticks_val 对应（类别型 y 轴）。
        mpl Axes.set_yticklabels：设置 y 轴刻度标签文本（与 set_xticklabels 对称）。
        
        示例:
            >>> ax.set_yticks([0, 1, 2])
            >>> ax.set_yticklabels(["低", "中", "高"])
        """
        ...

    def set_yticks(self, ticks = None, labels = None, **kwargs) -> typing.Any:
        """
        mpl Axes.set_yticks：设置 y 轴刻度位置（与 set_xticks 对称）。
        
        示例:
            >>> ax.set_yticks([-0.5, 0, 0.5], ["负", "零", "正"])
        """
        ...

    def specgram(self, x, NFFT = None, Fs = None, noverlap = None, **_) -> typing.Any:
        """
        mpl Axes.specgram：逐窗功率谱（不平均），返回 (Pxx, freqs, t)。
        
        Pxx 为每窗一列的谱列表（未平均——与 mpl 的逐列语义对应）。
        """
        ...

    def spy(self, Z, precision = 0, marker = None, markersize = None, aspect = 'equal', origin = 'upper', **kwargs) -> typing.Any:
        """
        mpl Axes.spy：稀疏模式可视化（非零元掩码 imshow）。
        
        marker/markersize 为 None 时走 imshow 路径（与 mpl 一致）；
        precision>0 时画 |Z| > precision 的元素。返回可映射句柄。
        """
        ...

    def stackplot(self, x, *args, labels = None, colors = None, alpha = 1.0) -> typing.Any:
        """
        mpl Axes.stackplot：堆叠面积图。
        
        参数:
            x: 共享横坐标；args: 多条数据序列（逐层堆叠）
            labels: 各层图例标签；colors: 各层颜色序列
        
        示例:
            >>> ax.stackplot(x, a, b, c, labels=["甲", "乙", "丙"])
            >>> ax.legend(loc="upper left")
        """
        ...

    def stairs(self, values, edges = None, orientation = 'vertical', baseline = 0, fill = False, **kwargs) -> typing.Any:
        """
        mpl Axes.stairs：阶梯平台图（StepPatch 语义）。
        
        纯 Python 实现：由 edges×values 构造阶梯多边形，经 add_patch_data
        通道绘制。子集：返回 None（mpl 返回 StepPatch——无该句柄模型记录）；
        baseline 仅支持标量（数组 baseline 记录）。
        """
        ...

    def stem(self, x, y, linefmt = '-', markerfmt = 'o', label = None) -> typing.Any:
        """
        mpl Axes.stem：茎叶图（stem plot），返回 (markerline, stemlines, baseline)。
        
        参数:
            linefmt: 茎线格式串（如 "-r" 实线红）；markerfmt: 顶端标记（如 "o"）
        
        示例:
            >>> ml, sl, bl = ax.stem(x, y, linefmt="-b", markerfmt="o")
            >>> ax.stem(x, y, label="采样")  # linefmt 支持 mpl 复合格式
        """
        ...

    def step(self, x, y, where_ = 'pre', label = None, color = None, linestyle = '-', linewidth = None) -> typing.Any:
        """
        mpl Axes.step：阶梯折线图（数据点间以台阶方式连接）。
        
        参数:
            where_: 台阶位置 'pre'（默认）、'post'、'mid'
        
        示例:
            >>> ax.step(x, y, where="post", color="darkgreen", linewidth=1.5)
        """
        ...

    def streamplot(self, x, y, u, v, density = 1.0, color = None, linewidth = None, **kwargs) -> typing.Any:
        """
        mpl Axes.streamplot：矢量场流线（RK2 积分 + 单元占用掩码）。
        
        用法:
            ax.streamplot(X, Y, U, V, density=1.0)
        
        Args:
            x/y: 1D 规则网格坐标；u/v: 网格上的速度分量（二维）
            density: 种子密度（1.0 ≈ 30x30 掩码，mpl 语义）
        
        子集：返回 None（mpl 返回 StreamplotSet）；start_points/&
        integration_direction/linewidth 数组未接线；integrator 为 RK2
        （Rust 端 streamplot_lines——积分与掩码全部 Rust 内完成）。
        """
        ...

    def streamplot_lines(self, x, y, u, v, density = 1.0, color = None, linewidth = None) -> typing.Any:
        """
        mpl Axes.streamplot 的 Rust 积分入口：RK2 双向积分 + 单元占用掩码
        （密度控制）+ 线段经 add_line_collection 批量 push——积分与掩码全部
        在 Rust 内完成（消除原纯 Python 积分的性能子集），单次跨边界调用。
        """
        ...

    def subplots_adjust(self, left, right, bottom, top, wspace, hspace) -> None:
        ...

    def table(self, cellText = None, colWidths = None, rowLabels = None, colLabels = None, rowColours = None, loc = 'bottom', **kwargs) -> typing.Any:
        """
        mpl Axes.table：在轴下方（或指定位置）绘制表格。
        
        参数:
            cell_text: 单元格文本（行×列嵌套序列）
            col_widths: 各列相对宽度；row_labels/col_labels: 行/列表头
            row_colors: 行底色序列；loc: 表格位置 'bottom' 等
        
        示例:
            >>> ax.table(cell_text=[["1.0", "2.0"], ["3.0", "4.0"]],
            ...          row_labels=["行A", "行B"], col_labels=["列1", "列2"])
        """
        ...

    def text(self, *args, **kwargs) -> Text:
        """
        在指定位置绘制文本
        
        参数:
            x: x 坐标
            y: y 坐标
            text: 文本内容
            fontsize: 字体大小 (可选)
            color/c: 颜色 (可选)
            family: 字体族 (可选)
            ha: 水平对齐方式 (可选)
            va: 垂直对齐方式 (可选)
            rotation: 旋转角度 (可选)
            dx: 水平像素偏移 (可选)
            dy: 垂直像素偏移 (可选)
            bbox: 文本背景框参数 (可选)
        """
        ...

    def tick_params(self, **kwargs) -> typing.Any:
        """
        mpl Axes.tick_params：刻度线与刻度标签样式。
        
        参数:
            axis: 'both'、'x'、'y'；which: 'major'、'minor'、'both'
            labelsize/rotation/labelpad: 标签字号/旋转/边距
            color/labelcolor: 刻度线色/标签色
            bottom/top/left/right: 刻度线显隐；labelbottom 等: 标签显隐
        
        示例:
            >>> ax.tick_params(axis="y", labelsize=10, labelcolor="blue")
            >>> ax.tick_params(top=False, right=True)  # 显隐刻度线
        """
        ...

    def twinx(self, ) -> Axes:
        """
        mpl Axes.twinx：共享 x 轴的双 y 轴（右侧），返回新 Axes。
        
        示例:
            >>> ax2 = ax.twinx()
            >>> ax2.plot(x, pressure, color="red", label="压强")
        """
        ...

    def twiny(self, ) -> Axes:
        """
        mpl Axes.twiny：共享 y 轴的双 x 轴（顶部），返回新 Axes。
        
        示例:
            >>> ax2 = ax.twiny()
            >>> ax2.set_xlabel("温度 (K)")
        """
        ...

    def update_datalim(self, xydata, update_datalim = True) -> typing.Any:
        ...

    def violin(self, *args, **kwargs) -> typing.Any:
        """
        mpl Axes.violin：violinplot 的别名转发（子集：签名以 violinplot 为准）。
        """
        ...

    def violinplot(self, dataset, positions = None, widths = None, showmeans = False, showmedians = True, showextrema = True, vert = True, quantiles = None, points = 100, bw_method = None) -> typing.Any:
        """
        mpl Axes.violinplot：小提琴图，返回含各部件的 dict。
        
        参数:
            dataset: 数据（序列或多数据集嵌套序列）
            positions: 各小提琴中心位置；widths: 小提琴最大宽度
            showmeans/showmedians/showextrema: 均值/中位数/极值线开关
            quantiles: 分位数线（序列——每个分位数一条横线，[0,1]）；
                vert: 竖向（False 为横向）
            bw_method: KDE 带宽因子（标量——std×factor；'scott'/'silverman'
                字符串子集数值化为 1.06/0.9——mpl Scott/Silverman 公式子集）
        
        返回: dict（'bodies' = ViolinBodyHandle 列表——set_color/set_visible；
            'cbars' 空列表——无 colorbar 模型——记录；mpl 'axes' 键未含——子集）
        
        示例:
            >>> ax.violinplot([data1, data2], positions=[0, 1], showmedians=True)
        """
        ...

    def vlines(self, x, ymin = None, ymax = None, color = None, linestyle = None, linewidth = None, **kwargs) -> typing.Any:
        """
        在指定 x 位置绘制多条垂直线段（mpl Axes.vlines 语义：每个 x 一条
        从 ymin 到 ymax 的线段，数据坐标；标量或序列广播）。未提供端点 →
        mpl 经典默认 0.0/1.0。axvline 支持 axes-fraction ymin/ymax（第十批
        ——y_frac 字段；vlines 自身端点仍数据坐标）。
        
        示例:
            >>> ax.vlines([1, 2, 3], 0, 5, color="purple", linewidth=2)
        """
        ...

    def xcorr(self, x, y = None, normed = True, detrend = None, usevlines = False, maxlags = None, **kwargs) -> typing.Any:
        """
        mpl Axes.xcorr：互相关 + lags 轴，返回 (lags, c, a, b)。
        """
        ...

    def xticks(self, ticks = None, labels = None, rotation = None, labelpad = None) -> typing.Any:
        """
        mpl Axes.xticks：读取或设置 x 轴刻度（yticks 对称）。
        
        示例:
            >>> ax.xticks([0, 5, 10], ["零", "五", "十"], rotation=45)
            >>> locs = ax.xticks()  # 无参读取当前刻度位置
        """
        ...

    def yticks(self, ticks = None, labels = None, rotation = None, labelpad = None) -> typing.Any:
        """
        mpl Axes.yticks：读取或设置 y 轴刻度（与 xticks 对称）。
        
        示例:
            >>> ax.yticks([-1, 0, 1], ["低", "中", "高"])
        """
        ...

class Axes3D:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def colorbar(self, ) -> typing.Any:
        """
        显示最近一个曲面的颜色条（fig.colorbar 等价物）。
        """
        ...

    def plot3d(self, x, y, z, color = None, linewidth = None) -> typing.Any:
        """
        mpl Axes3D.plot（plot3D）：3D 折线。
        """
        ...

    def plot_surface(self, x, y, z, cmap = None) -> typing.Any:
        """
        mpl Axes3D.plot_surface：规则网格曲面（渲染为网格线框——wireframe 子集）。
        """
        ...

    def plot_wireframe(self, x, y, z, color = None) -> typing.Any:
        """
        mpl Axes3D.plot_wireframe：纯网格线框曲面（不填充）。
        """
        ...

    def scatter3d(self, x, y, z, color = None, sizes = None) -> typing.Any:
        """
        mpl Axes3D.scatter（scatter3D）：3D 散点。
        """
        ...

    def set_projection(self, elev, azim) -> typing.Any:
        """
        直接设置视角（单位为度，mpl 语义）。
        """
        ...

    def set_title(self, t, fontsize = None) -> None:
        ...

    def set_xlabel(self, t) -> None:
        ...

    def set_xlim(self, lo, hi) -> None:
        ...

    def set_ylabel(self, t) -> None:
        ...

    def set_ylim(self, lo, hi) -> None:
        ...

    def set_zlabel(self, t) -> typing.Any:
        ...

    def set_zlim(self, lo, hi) -> typing.Any:
        ...

    def view_init(self, elev, azim) -> typing.Any:
        """
        mpl Axes3D.view_init(elev, azim)：设置视角（单位为度，与 mpl 一致；
        自定义投影管线直接消费 elev/azim）。
        """
        ...

class Axis:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_inverted(self, ) -> typing.Any:
        """
        mpl Axis.get_inverted（axis.py:1285）：轴方向是否反转。
        """
        ...

    def get_label_text(self, ) -> typing.Any:
        """
        mpl Axis.get_label_text（axis.py:1852）：轴标签文本。子集：mpl 返回
        Text 对象（常接 .get_text()）；rsplotlib 标签为字符串字段——直接返回
        字符串（Axes.get_xlabel 同款模式，记录）。
        """
        ...

    def get_major_formatter(self, ) -> typing.Any:
        ...

    def get_major_locator(self, ) -> typing.Any:
        ...

    def get_majorticklabels(self, ) -> typing.Any:
        """
        mpl Axis.get_majorticklabels（axis.py:1616）：主刻度标签字符串。子集：
        mpl 返回 Text 对象列表（常接 set_*）；rsplotlib 返回字符串列表（与
        get_label_text 同款模式，记录）。优先级镜像手动绘制路径：formatter
        反射 > 非线性尺度格式 > 类别位置匹配 > 尺度格式。
        """
        ...

    def get_majorticklocs(self, ) -> typing.Any:
        """
        mpl Axis.get_majorticklocs（axis.py:1751）：主刻度位置。子集：不含
        像素稀释（渲染期优化；mpl locator 层同样不稀释——记录）。
        """
        ...

    def get_minor_formatter(self, ) -> typing.Any:
        """
        mpl Axis.get_minor_formatter（axis.py:1868）：返回存储的 minor formatter
        （未设置 → None——mpl 返回默认 formatter 对象；rsplotlib 子集 None 语义，记录）。
        """
        ...

    def get_minor_locator(self, ) -> typing.Any:
        ...

    def get_minorticklabels(self, ) -> typing.Any:
        """
        mpl Axis.get_minorticklabels（axis.py:1635）：minor 刻度标签字符串——
        rsplotlib 不渲染 minor 标签（mpl 默认亦隐藏），返回与 major 同规则的
        格式化字符串（记录）。
        """
        ...

    def get_minorticklocs(self, ) -> typing.Any:
        """
        mpl Axis.get_minorticklocs（axis.py:1755）：minor 刻度位置——minor
        locator 反射优先；否则主刻度四等分。
        """
        ...

    def get_scale(self, ) -> typing.Any:
        """
        mpl Axis.get_scale（axis.py:831）：尺度名 'linear'/'log'/'symlog'。
        """
        ...

    def get_tick_params(self, which = 'major') -> typing.Any:
        """
        mpl Axis.get_tick_params（axis.py:1117）：当前刻度参数 dict。子集：仅
        返回 rsplotlib 接线的样式字段（labelsize/rotation/pad/color/labelcolor
        ——None 字段省略）；which 参数接受不生效（tick_labelsize 共享——记录）。
        """
        ...

    def get_ticklabels(self, minor = False, which = None) -> typing.Any:
        """
        mpl Axis.get_ticklabels（axis.py:1654）：主/minor 刻度标签字符串。
        which 参数接受不生效（rsplotlib 无 which 区分——记录）。返回字符串
        列表（非 Text 对象——子集记录）。
        """
        ...

    def get_ticklocs(self, minor = False) -> typing.Any:
        """
        mpl Axis.get_ticklocs（axis.py:1773，keyword-only minor）：主/minor
        刻度位置。
        """
        ...

    def get_view_interval(self, ) -> typing.Any:
        """
        mpl Axis.get_view_interval（axis.py:1248）：当前视图范围——与 rsplotlib
        bounds 模型同源（含 margin/显式 limits），即 Axes.get_xlim/get_ylim。
        """
        ...

    def grid(self, visible = None, which = 'major', ls = None, c = None, lw = None) -> None:
        ...

    def set_inverted(self, inverted) -> typing.Any:
        """
        mpl Axis.set_inverted（axis.py:1296）：设置轴方向反转。
        """
        ...

    def set_label_text(self, label, fontdict = None, fontsize = None, color = None, family = None) -> typing.Any:
        """
        mpl Axis.set_label_text（axis.py:2106）：设置轴标签。子集：fontdict 与
        命名 kwargs 支持 fontsize/color/family（mpl 全量传 Text 属性——rsplotlib
        仅接线这三个，其余 kwargs 由 pyo3 签名校验 TypeError——记录）；转发
        Axes.set_xlabel/ylabel（None 保持既有值——if-let-Some 模式）。
        """
        ...

    def set_major_formatter(self, formatter) -> typing.Any:
        ...

    def set_major_locator(self, locator) -> typing.Any:
        ...

    def set_minor_formatter(self, formatter) -> typing.Any:
        """
        mpl Axis.set_minor_formatter（axis.py:2160）：存储 minor formatter。
        子集：rsplotlib 不渲染 minor 刻度标签（mpl 默认亦隐藏）——set/get
        往返可用（内省可用），无渲染效果（记录）。
        """
        ...

    def set_minor_locator(self, locator) -> typing.Any:
        ...

    def set_tick_params(self, which = 'major', reset = False, pad = None, labelsize = None, rotation = None, color = None, colors = None, labelcolor = None) -> typing.Any:
        """
        mpl Axis.set_tick_params（axis.py:1072）：刻度参数样式。子集映射：
        pad→labelpad、labelsize→tick_labelsize、rotation→per-axis 旋转、
        color/colors→刻度线色+标签色（mpl color 语义两可——belt-and-suspenders
        同时设）、labelcolor→标签色；which/reset 支持（reset 恢复样式字段与
        可见性标志为默认——tick_labelsize 为共享字段，reset 影响双轴——记录）。
        其余 mpl 键（direction/length/width/tick1On…）无 rsplotlib 对应字段 →
        pyo3 签名 TypeError（显式——P0-10 先例一致）。
        """
        ...

    def set_ticklabels(self, labels, minor = False) -> typing.Any:
        """
        mpl Axis.set_ticklabels（axis.py:2257）：设置刻度标签文本。子集：
        minor → NotImplementedError（rsplotlib 不渲染 minor 标签）；fontdict/
        kwargs Text 属性未接线（mpl 全量传递；rsplotlib 刻度标签随 per-axis
        tick_labelsize——记录）。渲染依赖刻度位置：固定刻度（xticks）按位置
        匹配，无固定刻度与自动刻度按序对齐（mpl 语义——第三批修复，见渲染
        xtick_label_map）。
        """
        ...

    def set_ticks(self, ticks, labels = None, minor = False) -> typing.Any:
        """
        mpl Axis.set_ticks（axis.py:2414）：设置刻度位置（及可选标签）。子集：
        minor → NotImplementedError（自动 minor 刻度由 locator/四等分决定，
        无显式位置——记录）；kwargs 未接线。转发 Axes.xticks/yticks。
        """
        ...

    def set_view_interval(self, vmin, vmax, ignore = False) -> typing.Any:
        """
        mpl Axis.set_view_interval（axis.py:1252）：设置视图范围（= Axes.set_xlim/
        ylim）。ignore 参数接受不生效（rsplotlib bounds 模型无 mpl ignore/
        inverted 联动——子集记录）。
        """
        ...

class BarHandle:
    """
    mpl BarContainer 逐柱句柄（第四批，2026-12-06）：引用父 Axes 中的柱元素
    （Bar/BarH）+ 柱内位置，支持事后修改（`bars[0].set_color('r')` 等）——与
    Text/Line2D 同款 parent+index 模式 + bar_idx（多句柄对应同一元素，逐柱）。
    
    子集限制：mpl 返回 BarContainer（list-like 容器对象，含容器级 set_*）；
    rsplotlib 返回 Python list（len/index/迭代等价——容器级方法未接线记录）。
    mpl Rectangle 几何语义从之：get_x/get_y = 左下角（非中心/基线）；
    set_xy/set_bounds/hatch/zorder 未接线。句柄在父 Axes 元素被移除后失效
    （set_*/get_* 均 no-op——Text 同款）。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_color(self, ) -> typing.Any:
        """
        mpl Rectangle.get_color —— get_facecolor 别名（超集兼容）。
        """
        ...

    def get_edgecolor(self, ) -> typing.Any:
        """
        mpl Rectangle.get_edgecolor——未设置时回退填充色（mpl 默认
        edge≈fill 视觉等价）。
        """
        ...

    def get_facecolor(self, ) -> typing.Any:
        """
        mpl Rectangle.get_facecolor（有效色 hex——回退语义与渲染一致）。
        """
        ...

    def get_height(self, ) -> typing.Any:
        """
        mpl Rectangle.get_height（Bar = 高度，BarH = 厚度）。
        """
        ...

    def get_linewidth(self, ) -> typing.Any:
        ...

    def get_visible(self, ) -> typing.Any:
        ...

    def get_width(self, ) -> typing.Any:
        """
        mpl Rectangle.get_width（水平 extent——Bar/BarH 同语义）。
        """
        ...

    def get_x(self, ) -> typing.Any:
        """
        mpl Rectangle.get_x = 左下角 x（Bar = 中心 - 宽/2；BarH = left）。
        """
        ...

    def get_y(self, ) -> typing.Any:
        """
        mpl Rectangle.get_y = 左下角 y（Bar = 基线 bottom；BarH = 中心 - 厚/2）。
        """
        ...

    def set_color(self, color) -> None:
        """
        mpl 语义 set_color = 同设填充与描边（belt-and-suspenders——两种
        解读均覆盖；tick_params color 先例一致）。
        """
        ...

    def set_edgecolor(self, color) -> typing.Any:
        """
        mpl Rectangle.set_edgecolor（空串 = 不描边——恢复默认外观）。
        """
        ...

    def set_facecolor(self, color) -> typing.Any:
        """
        mpl Rectangle.set_facecolor（存原始色串——渲染路径解析；未解析回退
        default_color，与创建路径语义一致）。
        """
        ...

    def set_height(self, height) -> typing.Any:
        ...

    def set_linewidth(self, lw) -> typing.Any:
        """
        mpl Rectangle.set_linewidth。
        """
        ...

    def set_visible(self, visible) -> None:
        """
        mpl Artist.set_visible（Bar/BarH 渲染跳过——bounds/legend 不受影响，
        Text.set_visible 同款子集）。
        """
        ...

    def set_width(self, width) -> typing.Any:
        ...

    def set_x(self, x) -> typing.Any:
        ...

    def set_y(self, y) -> typing.Any:
        ...

class BoxPlotHandle:
    """
    mpl boxplot 返回 dict artist 句柄（第六批）：BoxPlot 元素 + 箱位置 +
    role 分派（"boxes"/"medians"）——mpl 返回 bxp dict（boxes=Rectangle/
    medians=Line2D 艺术家）。rsplotlib 子集：箱填充+描边单色通道（set_color
    → box_colors——fill·border 同消费——记录）+ 描边线宽 + visible；medians
    仅颜色（线宽/visible 未接线 → set 显式 NotImplementedError）。whiskers/
    caps/fliers/means = 空列表（无对应存储——记录）。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_color(self, ) -> typing.Any:
        """
        mpl get_color 别名。
        """
        ...

    def get_facecolor(self, ) -> typing.Any:
        """
        mpl Rectangle.get_facecolor——箱填充色（有效 hex；medians role =
        中线色）。
        """
        ...

    def get_linewidth(self, ) -> typing.Any:
        """
        mpl Line2D.get_linewidth（仅 boxes role——medians 未接线 → None）。
        """
        ...

    def get_visible(self, ) -> typing.Any:
        """
        mpl Artist.get_visible（仅 boxes role——medians 未接线 → None）。
        """
        ...

    def set_color(self, color) -> None:
        """
        mpl 语义 set_color = set_facecolor（箱单色通道——填充+描边）。
        """
        ...

    def set_facecolor(self, color) -> typing.Any:
        """
        mpl set_facecolor（role 分派：boxes → box_colors（填充+描边同消费）/
        medians → median_colors）。
        """
        ...

    def set_linewidth(self, lw) -> typing.Any:
        """
        mpl Line2D.set_linewidth（仅 boxes role——medians → NotImplementedError
        显式（无存储——P0-10 先例一致））。
        """
        ...

    def set_visible(self, visible) -> None:
        """
        mpl Artist.set_visible（仅 boxes role——false = 箱矩形+描边跳过；
        whiskers/caps/median/fliers 独立（mpl showbox 语义）——medians →
        NotImplementedError 显式）。
        """
        ...

class ColorbarHandle:
    """
    mpl Colorbar 句柄（第七批，2026-12-06）：引用父 Axes 的颜色条配置
    （ColorbarSpec——每 Axes 单一 colorbar 故无需索引，比 BarHandle 族
    更简）——mpl Figure.colorbar/plt.colorbar 返回 Colorbar 艺术家对象
    （set_label/set_ticks/remove… 链式）；rsplotlib 子集：label/ticks
    读写 + remove——colorbar 为父轴窃取空间绘制（非独立轴——cb.ax 不适用，
    记录）。
    
    未接线（记录）：set_alpha/set_ticklabels（format 串覆盖常见需求）/
    minorticks_on·off/locator·formatter property/几何 setter（本 mpl 版本
    Colorbar 无 set_size·set_anchor·set_padding 方法——几何参数在创建期
    enable_colorbar_ex kwargs）/label 的 loc 参数；cax 仍忽略（colorbar 无
    独立轴模型）；Figure.colorbar 入口未接线（pyplot.colorbar 覆盖常用）。
    cla 后 colorbar 配置保持（现状行为——句柄仍可用，与 mpl 独立轴保持
    语义一致）。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_alpha(self, ) -> typing.Any:
        """
        色带 alpha 读取（mpl .alpha 属性——rsplotlib 句柄方法惯例——None =
        未设置/不透明）。
        """
        ...

    def get_label(self, ) -> typing.Any:
        """
        rsplotlib 扩展便捷（mpl Colorbar 无 get_label——空串=未设置返回
        None，句柄族 Option 语义一致）。
        """
        ...

    def get_ticklabels(self, ) -> typing.Any:
        """
        色带刻度标签读取（第七批 get_ticks 对称扩展——None = 未设置）。
        """
        ...

    def get_ticks(self, ) -> typing.Any:
        """
        mpl Colorbar.get_ticks（子集：仅返回显式设置的 ticks——自动刻度
        渲染期计算不存储 → None = 自动/未设置，记录）。
        """
        ...

    def remove(self, ) -> None:
        """
        mpl Colorbar.remove——移除颜色条（Axes.colorbar = None——渲染/布局
        自动跳过（figure.rs cb_layout Some(spec) 守卫）；remove 后句柄读取
        None / 写入 no-op）。
        """
        ...

    def set_alpha(self, alpha) -> typing.Any:
        """
        mpl Colorbar.set_alpha（1008-1015——标量→存储；**array→None（用
        cmap 透明——rsplotlib cmap 无透明通道→None=不透明——mpl 语义记录）**）
        ——渲染消费 = bitmap 渐变/extends 填充 mix(alpha)（SVG 色带 alpha =
        plotters SVG 行为——另探针——记录）。
        """
        ...

    def set_label(self, label, loc = None, fontsize = None, color = None, labelpad = None, rotation = None) -> typing.Any:
        """
        mpl Colorbar.set_label（colorbar.py:981——label/loc/**kwargs 中
        fontsize/color/labelpad/rotation 接线；loc 未接线记录）。
        rotation：None=方向默认（竖直 270° 自下而上/水平 0°）；Some=任意角
        （glyph_cache 逐像素旋转——FontTransform 90° 倍数限制绕过）。
        labelpad：标签与刻度外侧的额外间距（font_scale 像素）。
        """
        ...

    def set_ticklabels(self, ticklabels, minor = False) -> typing.Any:
        """
        mpl Colorbar.set_ticklabels（934——**Discouraged**（依赖 tick 位置——
        mpl 推荐 set_ticks(positions, labels) 替代——但 rsplotlib set_ticks
        拒 labels kwarg（第七批 TypeError 显式）→ set_ticklabels 成 labels
        可用路径）——tick_labels 存储（第十二批字段——渲染消费在 axes_colorbar
        125——tick 位置依赖子集记录）；minor=True → NotImplementedError 显式
        （无 minor 刻度基础设施——minorticks 顺延——P0-10 先例）。
        """
        ...

    def set_ticks(self, ticks) -> typing.Any:
        """
        mpl Colorbar.set_ticks（labels/minor kwargs 未接线 → pyo3 签名
        TypeError 显式——P0-10 先例；format 串覆盖刻度标签样式需求）。
        """
        ...

class Figure:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def add_axes(self, left, bottom = None, width = None, height = None, projection = None) -> typing.Any:
        """
        按图内相对位置直接添加子图。
        
        第十三批：mpl rect 形态 add_axes([left, bottom, width, height])（list/tuple
        单参——mpl Figure.add_axes 单参语义）+ rsplotlib 既有四参形态向后兼容。
        均为 [0,1] 使用区（去除四周边距后的绘图区）分数。
        subplot_mosaic 等自定义布局据此放置带间距的跨格子图。
        """
        ...

    def add_subplot(self, *args, **kwargs) -> Axes:
        ...

    def add_subplot_3d(self, nrows = 1, ncols = 1, index = 1) -> typing.Any:
        """
        添加子图
        创建 3D 子图（projection='3d' 路由）。
        (nrows, ncols, index) 指定子图网格位置；缺省 (1,1,1) 占满 figure。
        """
        ...

    def axes(self, ) -> typing.Any:
        """
        返回所有子图的列表
        """
        ...

    def clear(self, ) -> typing.Any:
        """
        清除所有子图
        """
        ...

    def clf(self, ) -> typing.Any:
        """
        清除所有子图
        """
        ...

    def colorbar(self, mappable = None, cax = None, ax = None, use_gridspec = True, **kwargs) -> typing.Any:
        """
        在目标子图上启用颜色条（第十二批：委派 Rust Figure.colorbar——
        目标解析 ax > mappable.axes > 当前轴 + 返回 ColorbarHandle（mpl
        返回 Colorbar）；cax/use_gridspec 吸收——未接线——记录；
        location/orientation/shrink/aspect/pad/fraction/label/extend/ticks/
        format 直通——format 支持 str 或 callable/Formatter（enable 期刻度
        标签预计算）。
        """
        ...

    def get_axes(self, ) -> typing.Any:
        """
        返回所有坐标轴对象列表
        """
        ...

    def get_size_inches(self, ) -> typing.Any:
        """
        mpl Figure.get_size_inches：返回 (width_in, height_in)（dpi 换算）。
        """
        ...

    def height_ratios(self, ) -> typing.Any:
        """
        获取行高比例
        """
        ...

    def legend(self, handles = None, labels = None, loc = None, fontsize = None, title = None) -> None:
        """
        mpl Figure.legend（plt.figlegend）：Figure 级图例。
        
        handles 未传时自动收集各 Axes 的图例条目（labels 可覆盖条目文本）。
        子集：返回 None（mpl 返回 Legend）；样例线仅实线渲染
        （linestyle/marker 样式记录为子集）。
        """
        ...

    def ncols(self, ) -> typing.Any:
        """
        获取网格列数
        """
        ...

    def nrows(self, ) -> typing.Any:
        """
        获取网格行数
        """
        ...

    def remove_axes(self, ax) -> typing.Any:
        """
        移除指定的子图
        """
        ...

    def savefig(self, filename, dpi = None, facecolor = None, format = None, quality = None, transparent = None, bbox_inches = None) -> None:
        """
        保存图形到文件
        
        参数:
            filename: 文件名, 支持 .png/.jpg/.svg（PathLike 亦可）；文件对象（io.BytesIO 等 write 协议——2026-12-18，mpl savefig 同款）渲染到内存后单次 write()，格式需显式 format=（无扩展名可推断）
            dpi: 可选分辨率, 默认与创建时一致
            facecolor: 可选，仅覆盖本次保存的图形背景色（渲染后恢复，不影响 figure 持久状态；对 PNG/JPG 生效，SVG 保持透明画布与 mpl 一致）
            format: 可选输出格式（'png'/'jpg'/'jpeg'/'svg'——覆盖 filename 扩展名推断，mpl savefig format 参数）
            quality: JPEG 编码质量 1-100（默认 90——mpl jpeg 默认一致）
            transparent: mpl savefig transparent——SVG 输出天然透明画布（no-op）；位图（PNG/JPG）需 RGBA 渲染管线（阶段 3 工程）——显式提供时 UserWarning 并忽略（plt.savefig 同款策略）
            bbox_inches: 'tight' → 渲染后按内容边界裁剪（+12px pad——mpl tight 语义，
                2026-12-19 接线：此前仅 tight_layout 不裁剪——固定 cell 边距致图四周
                留白 12-16% 远大于 mpl ~2%）；None/'standard' → 原样；数值裁剪框暂未
                支持（plt.savefig 层告警忽略）
        """
        ...

    def savefig_impl(self, filename, dpi, format, quality, tight_crop) -> typing.Any:
        ...

    def set_constrained_layout(self, on) -> typing.Any:
        """
        开启/关闭智能布局引擎（layout='constrained'/'tight' 或 tight_layout()）。
        开启后渲染时按各边装饰范围反解四周边距，使留白均匀、适中（保持 figsize 不变）。
        """
        ...

    def set_dpi(self, dpi) -> typing.Any:
        """
        设置图形分辨率 (每英寸点数)
        """
        ...

    def set_facecolor(self, color) -> typing.Any:
        """
        设置图形背景颜色
        """
        ...

    def set_size(self, width, height) -> typing.Any:
        """
        设置图形像素尺寸
        """
        ...

    def set_size_inches(self, w, h = None, forward = True) -> typing.Any:
        """
        mpl Figure.set_size_inches(w, h, forward=True)：按英寸重设画布尺寸。
        forward 参数接受但不生效（无 canvas 交互模型——子集记录）；w/h 亦接受
        单序列参数（(w, h) tuple/list——mpl set_size_inches 双形态同款）。
        """
        ...

    def show(self, ) -> typing.Any:
        ...

    def subplot_bottom(self, ) -> typing.Any:
        """
        获取子图下边界
        """
        ...

    def subplot_hspace(self, ) -> typing.Any:
        """
        获取子图行间距
        """
        ...

    def subplot_left(self, ) -> typing.Any:
        """
        获取子图左边界
        """
        ...

    def subplot_right(self, ) -> typing.Any:
        """
        获取子图右边界
        """
        ...

    def subplot_top(self, ) -> typing.Any:
        """
        获取子图上边界
        """
        ...

    def subplot_wspace(self, ) -> typing.Any:
        """
        获取子图列间距
        """
        ...

    def subplots_adjust(self, left = None, right = None, bottom = None, top = None, wspace = None, hspace = None) -> None:
        """
        mpl Figure.subplots_adjust：调整子图布局边距（None = 保持现值）。
        
        参数:
            left/right/bottom/top: 画布四边留白（0–1 画布分数）
            wspace/hspace: 子图间水平/垂直间距（相对子图平均宽/高）
        
        示例:
            >>> fig.subplots_adjust(wspace=0.4, top=0.9)
        """
        ...

    def suptitle(self, text, pad = 5.0, fontweight = None, fontstyle = None, variant = None) -> None:
        ...

    def sync_figsize(self, ) -> typing.Any:
        """
        figsize 字段同步（width/height/dpi → figsize inches——全部写点调用；
        单一事实来源不变量守卫见 testing/ 探针）。
        """
        ...

    def text(self, x, y, s, fontsize = None, color = None, ha = None, va = None, family = None) -> None:
        """
        mpl Figure.text（plt.figtext）：画布分数坐标 (0-1) 绘制文本。
        
        子集记录：返回 ()（mpl 返回 Text——figure 级无元素模型）；va='baseline'
        用 mathtext Baseline 对齐实现；fontdict 未接线（kwargs 直传 fontsize/
        color/ha/va/family）。
        
        示例:
            >>> fig.text(0.5, 0.02, "注：数据来源", ha="center", fontsize=8)
        """
        ...

    def tight_layout(self, ) -> typing.Any:
        """
        调整子图间距
        """
        ...

    def width_ratios(self, ) -> typing.Any:
        """
        获取列宽比例
        """
        ...

class FixedFormatter:
    """
    FixedFormatter - 固定标签格式化器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class FixedLocator:
    """
    FixedLocator - 固定位置定位器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class FormatStrFormatter:
    """
    FormatStrFormatter - 格式化字符串
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class FuncFormatter:
    """
    FuncFormatter - 函数格式化器，包装一个 Python 可调用对象
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class GridSpec:
    """
    GridSpec 布局管理器
    
    用于在 Figure 中创建子图网格布局。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_subplot_params(self, _figure) -> typing.Any:
        ...

    def tight_layout(self, _figure, _renderer) -> typing.Any:
        ...

class Line2D:
    """
    matplotlib Line2D 兼容句柄：引用父 Axes 中某条折线元素，支持事后修改样式
    （如 `l.set_linestyle(':')`）。修改直接作用于父 Axes 存储的绘图元素。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_alpha(self, ) -> typing.Any:
        ...

    def get_color(self, ) -> typing.Any:
        """
        返回已解析的线条颜色（'#rrggbb'）：与图例取色一致，空色回退到 color_idx 默认色。
        """
        ...

    def get_label(self, ) -> typing.Any:
        ...

    def get_linestyle(self, ) -> typing.Any:
        ...

    def get_linewidth(self, ) -> typing.Any:
        ...

    def get_marker(self, ) -> typing.Any:
        ...

    def get_visible(self, ) -> typing.Any:
        ...

    def set_alpha(self, alpha) -> typing.Any:
        """
        mpl Line2D.set_alpha：线/marker 透明度（0-1，越界 clamp；P0-10——修改
        作用于父 Axes 元素，下次渲染生效）
        """
        ...

    def set_color(self, color) -> None:
        ...

    def set_label(self, label) -> typing.Any:
        ...

    def set_linestyle(self, ls) -> typing.Any:
        ...

    def set_linewidth(self, lw) -> typing.Any:
        ...

    def set_marker(self, marker) -> typing.Any:
        ...

    def set_markevery(self, markevery) -> typing.Any:
        ...

    def set_visible(self, b) -> None:
        """
        mpl Artist.set_visible（Line2D 继承——P0-3 子集补齐）：false = 渲染时
        不绘制。仅影响渲染；数据范围/图例行为不变（子集语义）。
        """
        ...

class LinearLocator:
    """
    LinearLocator - 线性定位器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class LogFormatterSciNotation:
    """
    LogFormatterSciNotation - 科学计数法格式化器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class LogLocator:
    """
    LogLocator - 对数定位器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class MaxNLocator:
    """
    MaxNLocator - 最大数量定位器，最多 nbins+1 个刻度
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class MultipleLocator:
    """
    MultipleLocator - 倍数定位器，刻度位置是基数的整数倍
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class NullFormatter:
    """
    NullFormatter - 不显示标签
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class NullLocator:
    """
    NullLocator - 空定位器，不显示刻度
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def tick_values(self, _vmin, _vmax) -> typing.Any:
        ...

class Patch:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_facecolor(self, ) -> typing.Any:
        ...

    def set_edgecolor(self, color) -> typing.Any:
        ...

    def set_facecolor(self, color) -> typing.Any:
        ...

class PieTextHandle:
    """
    mpl pie texts/autotexts 句柄（第五批）：Pie 元素 + 子位置 + role 分派
    （"label"/"autotext"）——mpl 返回 Text 艺术家列表（常接 get_text/set_text/
    set_fontsize…）；rsplotlib 子集：get_text/set_text（fontsize/color 等未接线
    ——pie 标签样式为固定值（12×scale/BLACK）——记录）。与 BarHandle 同款
    parent+index+sub_idx+role 模式。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_text(self, ) -> typing.Any:
        """
        mpl Text.get_text——返回标签/百分比字符串（None = 句柄失效，如 cla
        后）。
        """
        ...

    def set_text(self, text) -> None:
        """
        mpl Text.set_text（逐条可写——labels/autopct_labels 对应 role；
        None = 句柄失效 no-op（如 cla 后））。
        """
        ...

class ScalarFormatter:
    """
    ScalarFormatter - 标量格式化器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class Spine:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_color(self, ) -> typing.Any:
        ...

    def get_visible(self, ) -> typing.Any:
        ...

    def set_color(self, color) -> None:
        ...

    def set_linewidth(self, lw) -> typing.Any:
        ...

    def set_visible(self, visible) -> None:
        ...

class SpineDict:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def items(self, ) -> typing.Any:
        ...

class StrMethodFormatter:
    """
    StrMethodFormatter - 字符串方法格式化器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def format_ticks(self, values) -> typing.Any:
        ...

class Style:
    """
    Style - 样式管理器
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def available(self, ) -> typing.Any:
        """
        返回可用样式列表
        """
        ...

    def use_(self, style_name) -> typing.Any:
        """
        应用样式
        """
        ...

class SubplotSpec:
    """
    SubplotSpec - 子图定位器
    
    字段使用 snake_case （Rust 惯例），
    通过 `#[pyo3(name = "...")]` 在 Python 侧显示为 camelCase
    （与 matplotlib API 兼容）。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_grid_span(self, ) -> typing.Any:
        ...

    def get_position(self, _figure) -> typing.Any:
        ...

class Text:
    """
    matplotlib Text 兼容句柄（P0-3，2026-12-05）：引用父 Axes 中的文本元素，
    支持事后修改（如 `t.set_fontsize(14)`）——修改直接作用于父 Axes 存储的
    绘图元素并在下次渲染生效（与 Line2D 同款的 parent+index 模式）。
    
    子集限制：set_visible/set_bbox 已实现（P0-3 补齐）；set_fontweight/set_fontstyle
    未实现——字体基础设施限制（全链路仅注册 FontStyle::Normal，plotters 无合成
    bold/italic，无多字重字体文件设施）。remove() 后句柄失效（后续 set_*/get_*
    均为 no-op，防止索引错位误改他元素）；多个文本句柄并存时移除中间元素会使其
    后句柄索引错位（与 mpl 的 artist 列表同约束，届时请重新获取句柄）。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_color(self, ) -> typing.Any:
        ...

    def get_family(self, ) -> typing.Any:
        ...

    def get_fontsize(self, ) -> typing.Any:
        ...

    def get_ha(self, ) -> typing.Any:
        ...

    def get_position(self, ) -> typing.Any:
        ...

    def get_rotation(self, ) -> typing.Any:
        ...

    def get_text(self, ) -> typing.Any:
        ...

    def get_va(self, ) -> typing.Any:
        ...

    def get_visible(self, ) -> typing.Any:
        ...

    def remove(self, ) -> None:
        """
        从父 Axes 移除文本元素并使本句柄失效（后续 set_*/get_* 均为 no-op——
        防止索引错位后误改其他元素）。多个文本元素并存时移除中间元素会使其
        后句柄索引错位（与 mpl 的 artist 列表同约束，届时请重新获取句柄）。
        """
        ...

    def set_bbox(self, rectprops = None) -> typing.Any:
        """
        mpl Text.set_bbox(rectprops)：设置/替换文本背景框（dict 型：
        facecolor/edgecolor/pad/alpha）。None → 移除背景框（比 mpl 更宽松：
        允许显式清除）。
        """
        ...

    def set_color(self, color) -> None:
        ...

    def set_family(self, family) -> typing.Any:
        ...

    def set_fontsize(self, size) -> None:
        ...

    def set_ha(self, ha) -> typing.Any:
        ...

    def set_horizontalalignment(self, ha) -> typing.Any:
        """
        mpl 别名：set_horizontalalignment
        """
        ...

    def set_position(self, pos) -> typing.Any:
        ...

    def set_rotation(self, rotation) -> typing.Any:
        ...

    def set_text(self, text) -> None:
        ...

    def set_va(self, va) -> typing.Any:
        ...

    def set_verticalalignment(self, va) -> typing.Any:
        """
        mpl 别名：set_verticalalignment
        """
        ...

    def set_visible(self, b) -> None:
        """
        mpl Artist.set_visible（Text 继承——P0-3 子集补齐）：false = 渲染时
        不绘制。仅影响渲染；数据范围/图例行为不变（子集语义）。
        """
        ...

class Tick:
    """
    Tick - 刻度对象
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

class WedgeHandle:
    """
    mpl pie wedges 句柄（第五批，2026-12-06）：引用父 Axes 中的 Pie 元素 +
    wedge 内位置——mpl 返回 (wedges, texts, autotexts)，wedges 为 Polygon
    艺术家；rsplotlib 子集：Polygon 无独立艺术家模型——WedgeHandle 提供
    常用 get/set（颜色/explode/visible）。与 BarHandle 同款 parent+index
    +wedge_idx 模式。
    
    子集限制：set_edgecolor/set_linewidth/set_center 等未接线（wedge 渲染
    仅填充、无描边通道——mpl wedge 默认 edge≈fill 视觉等价）；get_center
    未接线。
    """

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
        """
        ...

    def get_color(self, ) -> typing.Any:
        """
        mpl Polygon.get_color——get_facecolor 别名（wedge 仅填充，无独立
        描边通道）。
        """
        ...

    def get_explode(self, ) -> typing.Any:
        """
        wedge explode 比例（半径的分数——rsplotlib 扩展便捷件：mpl 在
        pie(explode=) 创建期给定，Polygon 无独立 setter；此处支持事后
        调整（记录为非 mpl API）。
        """
        ...

    def get_facecolor(self, ) -> typing.Any:
        """
        mpl Polygon.get_facecolor——有效色 hex（空串回退 default_color
        (wedge_idx)——渲染臂宽松 parse_color 语义一致）。
        """
        ...

    def get_visible(self, ) -> typing.Any:
        """
        mpl Artist.get_visible（false = 渲染跳过多边形——label/autopct 为
        独立艺术家仍绘制）。
        """
        ...

    def set_color(self, color) -> None:
        """
        mpl 语义 set_color = set_facecolor（wedge 仅填充——无需
        belt-and-suspenders）。
        """
        ...

    def set_explode(self, explode) -> typing.Any:
        ...

    def set_facecolor(self, color) -> typing.Any:
        """
        mpl Polygon.set_facecolor（逐 wedge 可写——colors 恒满长度 vec，
        写入必落）。
        """
        ...

    def set_visible(self, visible) -> None:
        ...

def apply_rcparams_font() -> typing.Any:
    """
    读取 rcParams["font.sans-serif"]，把第一个能解析到本地文件的字体注册到 plotters
    """
    ...

def auto_locator() -> typing.Any:
    """
    便捷函数：创建自动定位器
    """
    ...

def axhline(color = None, linestyle = None, linewidth = None, xmin = None, xmax = None, alpha = None) -> typing.Any:
    ...

def axhspan(ymax, color = None, alpha = 0.3, label = None) -> typing.Any:
    ...

def axline(xy2 = None, slope = None, color = None, linestyle = None, linewidth = None) -> typing.Any:
    ...

def axvline(color = None, linestyle = None, linewidth = None, ymin = None, ymax = None, alpha = None) -> typing.Any:
    ...

def axvspan(xmax, color = None, alpha = 0.3, label = None) -> typing.Any:
    ...

def bar(height, width = 0.8, color = None, label = None, bottom = None, edgecolor = None, linewidth = None) -> list[BarHandle]:
    ...

def barh(width, height = 0.8, color = None, label = None, left = None, edgecolor = None, linewidth = None) -> list[BarHandle]:
    ...

def box_() -> typing.Any:
    ...

def boxplot(labels = None, vert = True, positions = None, widths = None, whis = 1.5, showfliers = True, sym = None, showmeans = None, meanline = None, notch = None, patch_artist = None) -> typing.Any:
    ...

def cla() -> typing.Any:
    ...

def clear_font_stack() -> typing.Any:
    """
    清空字体栈（主要用于测试 / 重置）。
    """
    ...

def clear_style_overrides() -> typing.Any:
    """
    清空 override 表（style.use('default') revert 语义）
    """
    ...

def clf() -> typing.Any:
    ...

def close() -> typing.Any:
    ...

def color_to_rgba() -> typing.Any:
    """
    matplotlib colors.to_rgba 兼容的严格颜色解析（P0-5，2026-12-05）。
    
    支持：#RRGGBB、C0-C9 循环记号、命名颜色（140 CSS 色 + 单字母缩写，大小写不敏感）。
    未知颜色抛 ValueError——与渲染路径的 parse_color 不同，不回退默认色：
    颜色转换失败必须显式，杜绝静默错色（审计报告 P0-5）。
    返回 (r, g, b, a) 浮点（0-1）；后端暂不支持逐色 alpha，a 恒为 1.0。
    """
    ...

def colormap_hex(cmap = 'viridis', vmin = None, vmax = None) -> typing.Any:
    """
    将一组数值按 colormap 映射为 `#rrggbb` 颜色字符串。
    
    用于 scatter 的 `c=数值数组, cmap=...` 场景：Python 层把数值映射为颜色后，
    再作为逐点颜色传给 `scatter_multi`。未指定 vmin/vmax 时按数据的 min/max 归一化。
    """
    ...

def debug_font_stack() -> typing.Any:
    """
    Python 可调用：返回当前字体栈中所有字体的家族名称列表（调试用）。
    """
    ...

def debug_select_family() -> typing.Any:
    """
    Python 可调用：测试某段文本会选择哪个字体（调试用）。
    """
    ...

def delaxes(ax) -> typing.Any:
    """
    mpl plt.delaxes(ax)：从图形移除坐标区（2026-12-13 gap 修复——此前缺失）。
    
    ax 必须属于该图的 axes_list（指针同一性——close 同款判别）；不在册 → ValueError
    （mpl delaxes 对非本图 axes 抛 ValueError）。移除后 current_axes_index 收敛到
    剩余列表（clamp——子集：mpl 的 canvas 重绘/交互失效无对应）。
    """
    ...

def errorbar(y, yerr = None, xerr = None, fmt = '', color = None, label = None, capsize = 3.0, ecolor = None, elinewidth = None, capthick = None, lolims = False, uplims = False, xlolims = False, xuplims = False) -> typing.Any:
    ...

def figure(figsize = None, dpi = None, layout = None) -> Figure:
    """
    plt.figure：创建新 Figure（无参 = 新建并置为当前）。
    
    参数:
        num: 图编号（已有则复用置前）；figsize: (宽, 高) 英寸；dpi: 分辨率
    
    示例:
        >>> fig = plt.figure(figsize=(10, 4), dpi=120)
        >>> ax = fig.add_subplot()
    """
    ...

def fill_between(y1, y2 = None, color = None, alpha = 0.3, label = None) -> typing.Any:
    ...

def fill_betweenx(x1, x2 = None, color = None, alpha = 0.3, label = None) -> typing.Any:
    ...

def gca() -> Axes:
    ...

def gcf() -> Figure:
    ...

def get_default_dpi() -> typing.Any:
    """
    返回默认 DPI
    """
    ...

def get_default_figsize() -> typing.Any:
    """
    返回默认图形尺寸 (width, height)
    """
    ...

def get_fignums() -> typing.Any:
    ...

def get_style_overrides() -> typing.Any:
    """
    读回当前 override 表（context 管理器保存/恢复用；(键, 值) 元组列表）
    """
    ...

def glyph_supported() -> typing.Any:
    """
    Python 侧查询：给定单个字符，判断实际渲染字体能否绘制其字形。
    供 `_convert_math` 的数学字体命令（\\mathcal/\\mathbb/…）映射到 Unicode
    数学字母符号时做回退决策，缺字形则退回普通字符，避免「豆腐块」。
    """
    ...

def grid(c = None, ls = None, lw = None, axis = None, which = None, linestyle = None, alpha = None) -> None:
    ...

def gridspec_from_subplotspec(ncols, _subplot_spec = None, left = None, bottom = None, right = None, top = None, wspace = None, hspace = None, width_ratios = None, height_ratios = None) -> typing.Any:
    """
    从 SubplotSpec 创建 GridSpec
    """
    ...

def hist(bins = None, range = None, density = False, weights = None, cumulative = 0, bottom = None, histtype = None, align = None, orientation = None, rwidth = None, log = False, color = None, facecolor = None, label = None, stacked = False, alpha = 1.0) -> typing.Any:
    ...

def hlines(xmin = None, xmax = None, color = None, linestyle = None, linewidth = None) -> typing.Any:
    ...

def imread(format = None) -> typing.Any:
    """
    matplotlib.pyplot.imread 兼容：从图像文件读取像素数据，返回 rsnumpy ndarray。
    
    形状约定：灰度图为 2D `(nrows, ncols)`；彩色图为 3D `(nrows, ncols, nchannels)`，
    nchannels 为 3 (RGB) 或 4 (RGBA)。数值约定：PNG 归一化为 [0,1] 浮点，其余格式
    (JPEG 等) 为 [0,255] 整数，与 matplotlib 一致。格式由 `format` 显式指定，否则先按
    文件 magic 字节嗅探，再退回扩展名。图像解码完全由 Rust 底层完成（png / jpeg-decoder）。
    """
    ...

def imsave(arr, cmap = 'viridis', vmin = None, vmax = None, origin = None, format = None, dpi = 100.0) -> typing.Any:
    """
    matplotlib.pyplot.imsave 兼容：把图像数组直接写入图片文件（无坐标轴 / 边距 / 留白），
    输出像素尺寸等于数组尺寸（N 列 -> 宽，M 行 -> 高）。
    
    - 二维标量数组：按 vmin/vmax（缺省取数据 min/max）归一化后经 `cmap`（默认 viridis）上色；
    - 三维 RGB(A) 数组：直接作为逐像素颜色（浮点取 [0,1]，整数取 [0,255]）。
    
    `origin` 默认 "upper"（数组首行在图像顶部）；"lower" 时上下翻转。格式由 `format`
    显式指定，否则按文件扩展名推断，支持 PNG 与 JPEG。`dpi` 仅写入 PNG 的分辨率元数据。
    """
    ...

def imshow(cmap = 'viridis', aspect = 'equal', vmin = None, vmax = None, alpha = None, origin = None, interpolation = None, norm = None, extent = None) -> ScalarFormatter:
    ...

def legend(facecolor = None, framealpha = None, edgecolor = None, fontsize = None, ncol = None, frameon = None, shadow = None, title = None, title_fontsize = None, labelcolor = None, borderpad = None, labelspacing = None, handlelength = None, handletextpad = None, columnspacing = None, bbox_to_anchor = None) -> None:
    ...

def margins(x = None, y = None, tight = None) -> typing.Any:
    ...

def minorticks_off() -> typing.Any:
    ...

def minorticks_on() -> typing.Any:
    ...

def pie(labels = None, colors = None, autopct = None, startangle = 0.0, explode = None, radius = 1.0, center = None, counterclock = True, pctdistance = None, labeldistance = None) -> typing.Any:
    ...

def plot(y, fmt = None, label = None, color = None, linestyle = None, marker = None, linewidth = None, lw = None, c = None, ls = None, markersize = None, markeredgewidth = None, markerfacecolor = None, markeredgecolor = None, solid_capstyle = None, alpha = None) -> list[Line2D]:
    """
    plt.plot：在当前轴上绘制折线/标记图（语义同 Axes.plot），返回 Line2D 列表。
    
    示例:
        >>> plt.plot([0, 1, 2], [0, 1, 4], "ro-", label="平方")
        >>> plt.legend()
    """
    ...

def register_sans_serif_font(family_name = None) -> typing.Any:
    """
    从文件路径注册一个字体到字体系统。
    
    该方法执行以下操作：
    1. 读取字体文件到内存
    2. 如果传入了 family_name，直接使用；否则从字体文件中提取真实家族名称
    3. 用家族名称注册到 plotters 字体数据库
    4. 将字体数据推入全局 `font_stack`，用于后续 glyph 覆盖检测
    
    这样 Python 端 `plt.rcParams["font.sans-serif"] = ["Helvetica", "Arial Unicode MS"]`
    设置的多个字体可以形成"字体栈"，渲染时根据文本字符自动选择最佳字体。
    
    # 参数
    - `path`: 字体文件路径（.ttf/.otf/.ttc）
    - `family_name`: 可选的字体族名。如果提供，直接使用；否则从字体文件中提取。
    
    # 返回
    - 成功返回 Ok(())
    - 文件不存在或字体解析失败返回 Err
    """
    ...

def resolve_font_path() -> typing.Any:
    """
    根据字体族名查找本地的字体文件路径（Python 可调用）
    """
    ...

def savefig(dpi = None, facecolor = None, format = None, quality = None, transparent = None, bbox_inches = None) -> None:
    """
    plt.savefig：保存当前图形到文件（.png / .jpg / .svg 按扩展名选择格式；
    format= 显式格式覆盖扩展名推断——mpl savefig format 参数，2026-12-13）。
    
    2026-12-18：filename 改 Bound 透传——文件对象（io.BytesIO 等 write 协议）
    亦可达 Figure.savefig（此前 &str 提取拒非字符串——vswr_analyze.py
    savefig(buf, format='png') 断点）。
    
    2026-12-19：bbox_inches 直通 Figure.savefig（'tight' → 内容裁剪——mpl
    savefig tight 语义；此前 plt 层仅 tight_layout 不裁剪）。
    
    示例:
        >>> plt.savefig("output.png", dpi=200)
        >>> plt.savefig("output.svg", facecolor="white")
    """
    ...

def sca() -> None:
    """
    plt.sca(ax)：把 ax 设为当前 Axes（ax 必须属于当前 Figure）。
    
    参数:
        ax: 目标 Axes（须由当前 figure 的 add_subplot/subplots 创建；twin 轴
        不在 axes_list 中，传入将抛 ValueError——子集记录）
    
    示例:
        >>> fig, axes = plt.subplots(2, 2)
        >>> plt.sca(axes[1, 0])   # 后续 plt.* 调用作用于该子图
        >>> plt.plot([1, 2], [1, 2])
    """
    ...

def scatter(y, s = None, c = None, marker = 'o', label = None, alpha = 1.0, edgecolor = None, linewidths = None) -> typing.Any:
    """
    plt.scatter：在当前轴上绘制散点图（语义同 Axes.scatter）。
    
    示例:
        >>> plt.scatter(x, y, s=50, c="red", marker="^", label="观测")
        >>> plt.legend()
    """
    ...

def scatter_multi(y, s = None, c = None, marker = 'o', label = None, alpha = 1.0, edgecolor = None, linewidths = None, cmap = None, vmin = None, vmax = None) -> typing.Any:
    ...

def set_dpi() -> typing.Any:
    ...

def set_size(height) -> typing.Any:
    ...

def set_style_overrides(values) -> typing.Any:
    """
    推入 override 表（先清后插——style.use 全量替换语义）。键/值为两个平行
    列表（值由 Python 侧字符串化）。
    """
    ...

def show() -> typing.Any:
    """
    plt.show：显示当前图形（阻塞式窗口或当前后端的展示方式）。
    
    示例:
        >>> plt.plot([1, 2, 3])
        >>> plt.show()
    """
    ...

def stackplot(*args, labels = None, colors = None, alpha = 1.0) -> typing.Any:
    ...

def stem(y, linefmt = '-', markerfmt = 'o', label = None) -> typing.Any:
    ...

def step(y, where_ = 'pre', label = None, color = None, linestyle = '-', linewidth = None) -> typing.Any:
    ...

def subplot(ncols = 1, index = None) -> typing.Any:
    ...

def subplots(ncols = 1, figsize = None, dpi = None, width_ratios = None, height_ratios = None, layout = None, projection = None) -> tuple[Figure, Axes] | tuple[Figure, typing.Any]:
    """
    plt.subplots：创建 Figure + Axes 网格，返回 (fig, ax) 或 (fig, axes 数组)。
    
    参数:
        nrows/ncols: 子图行列数；figsize: (宽, 高) 英寸；dpi: 分辨率
        width_ratios/height_ratios: 各子图宽/高比例序列
        projection: 'polar' 等投影类型
    
    示例:
        >>> fig, ax = plt.subplots(figsize=(8, 6))
        >>> fig, axes = plt.subplots(2, 2, width_ratios=[1, 2])
    """
    ...

def text(y, text, fontsize = None, color = None, c = None, family = None, ha = None, va = None, rotation = None, dx = None, dy = None, bbox = None, fontweight = None, fontstyle = None, variant = None) -> None:
    ...

def tight_layout() -> typing.Any:
    ...

def title(color = None, fontsize = None, family = None, loc = None, pad = None, y = None, fontweight = None, fontstyle = None, variant = None) -> typing.Any:
    ...

def twinx() -> Axes:
    ...

def twiny() -> Axes:
    ...

def use_() -> typing.Any:
    ...

def vlines(ymin = None, ymax = None, color = None, linestyle = None, linewidth = None) -> typing.Any:
    ...

def xlabel(color = None, fontsize = None, family = None, loc = None, fontweight = None, fontstyle = None, variant = None) -> None:
    ...

def xlim(right = None) -> typing.Any:
    ...

def xscale(linthresh = None, base = None, linscale = None) -> typing.Any:
    ...

def xticks(labels = None, rotation = None, labelpad = None) -> typing.Any:
    ...

def ylabel(color = None, fontsize = None, family = None, loc = None, fontweight = None, fontstyle = None, variant = None) -> None:
    ...

def ylim(top = None) -> typing.Any:
    ...

def yscale(linthresh = None, base = None, linscale = None) -> typing.Any:
    ...

def yticks(labels = None, rotation = None, labelpad = None) -> typing.Any:
    ...

