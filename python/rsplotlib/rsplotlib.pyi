# 自动生成：debug/gen_stubs.py（勿手改）——pyo3 扩展模块存根
import typing


class AutoMinorLocator:
    """
    自动次要刻度定位器
    
    底层实现: Rust AutoMinorLocator
    
    Args:
        n: 每个主要间隔中的次要刻度数 (默认: 5)
    """

    def __init__(self, n = 5) -> typing.Any:
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class Axes:

    def __init__(self, *args, **kwargs) -> typing.Any:
        """
        Initialize self.  See help(type(self)) for accurate signature.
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

    def add_patch_data(self, vertices, closed = True, face = None, edge = None, fill = True, linewidth = 1.0, alpha = 1.0) -> typing.Any:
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
        """
        ...

    def annotate(self, text, xy, xytext = None, fontsize = None, color = None, arrowprops = None, xycoords = 'data', textcoords = None, ha = None, family = None, **kwargs) -> typing.Any:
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

    def axhline(self, y = None, color = None, linestyle = None, linewidth = None, xmin = None, xmax = None) -> typing.Any:
        """
        mpl Axes.axhline（第十批扩参 2026-12-06）：xmin/xmax = axes fraction
        跨距（mpl axhline@749——get_yaxis_transform(which='grid') 语义——
        x 取 axes 分数、y 取数据；任一给定 → x_frac（缺省补 0.0/1.0——mpl
        默认），渲染期 against bounds 解析（draw-time——limits 未定亦正确）；
        两 None → 全幅参考线（现状零变化）。bounds 不变（fraction 与全幅
        同语义——不参与 x 范围）。
        mpl Axes.axhline：水平参考线（横贯 x 轴全宽）。
        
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

    def axvline(self, x = None, color = None, linestyle = None, linewidth = None, ymin = None, ymax = None) -> typing.Any:
        """
        mpl Axes.axvline（第十批扩参 2026-12-06）：ymin/ymax = axes fraction
        跨距（同 axhline 对称——get_xaxis_transform 语义——y 取 axes 分数、
        x 取数据）。
        mpl Axes.axvline：垂直参考线（纵贯 y 轴全高）。
        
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

    def bar(self, x, height, width = 0.8, color = None, label = None, bottom = None, edgecolor = None, linewidth = None, **kwargs) -> typing.Any:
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

    def barh(self, y, width, height = 0.8, color = None, label = None, left = None, edgecolor = None, linewidth = None, **kwargs) -> typing.Any:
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

    def clear(self, ) -> typing.Any:
        """
        mpl Axes.clear（_base.py:1483）：clear/cla 互为别名（mpl 按
        _subclass_uses_cla 分发——对 rsplotlib 单实现即同一操作）；
        mpl 主名入口。
        """
        ...

    def contourf(self, *args, **kwargs) -> typing.Any:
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

    def get_clim(self, ) -> typing.Any:
        """
        mpl Axes.get_clim：最近图像元素的 (vmin, vmax)（构建时含自动范围）。
        
        示例:
            >>> lo, hi = ax.get_clim()
        """
        ...

    def get_gridspec(self, ) -> typing.Any:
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

    def get_xlim(self, ) -> typing.Any:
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

    def get_ylim(self, ) -> typing.Any:
        """
        获取 y 轴范围
        """
        ...

    def get_yscale(self, ) -> typing.Any:
        ...

    def grid(self, visible = None, c = None, ls = None, lw = None, axis = None, which = None) -> typing.Any:
        """
        mpl Axes.grid（第十批扩参 2026-12-06）：which（mpl grid@_base.py:
        3405 默认 'major'——'minor'/'both' → 启用 minor 网格（镜像
        minorticks_on——mesh per-axis 派生 axes_mesh:213/225 双向开启）；
        None/'major' → 不触碰 minor 状态（零变化默认）；major 抑制/minor
        样式字段（minor_grid_color 等独立）未接线——子集记录；无效值静默
        忽略（宽松——记录）。
        
        签名: grid(visible=None, c=None, ls=None, lw=None, axis=None, which=None)
        
        示例:
            >>> ax.grid(True, ls="--", lw=0.5, axis="y")  # 仅 y 向网格
            >>> ax.grid(True, which="both")               # 含 minor 网格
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

    def imshow(self, x, cmap = None, aspect = 'equal', vmin = None, vmax = None, alpha = None, origin = None, interpolation = None, norm = None, **kwargs) -> typing.Any:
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

    def legend(self, *args, **kwargs) -> typing.Any:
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

    def plot(self, *args, **kwargs) -> typing.Any:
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

    def register_secondary_axis(self, which, location, forward, inverse = None) -> typing.Any:
        """
        注册二级坐标轴（secondary_xaxis / secondary_yaxis）。
        `which` 为 "x" 或 "y"；`forward` 把主轴数据映射到二级刻度值，`inverse` 可选。
        """
        ...

    def remove(self, ) -> typing.Any:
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

    def set_aspect(self, aspect) -> typing.Any:
        """
        设置纵横比：'auto'（默认，填满子图框）、'equal'（X/Y 轴单位长度相同）、
        数值比例（>0，如 2.0）或数值字符串。matplotlib 兼容：接受 str/float/int。
        """
        ...

    def set_clim(self, vmin = None, vmax = None) -> typing.Any:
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

    def set_facecolor(self, color) -> typing.Any:
        ...

    def set_legend_entries(self, entries, loc = 'best', facecolor = None, framealpha = None, edgecolor = None, fontsize = None, frameon = None, shadow = None, title = None, title_fontsize = None, labelcolor = None, borderpad = None, labelspacing = None, handlelength = None, handletextpad = None, columnspacing = None, ncol = None) -> typing.Any:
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

    def set_title(self, text, *args, labelpad = None, loc = None, y = None, fontdict = None, **kwargs) -> typing.Any:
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

    def set_xlabel(self, text, *args, labelpad = None, loc = None, **kwargs) -> typing.Any:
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

    def set_xlim(self, left = None, right = None, **kwargs) -> typing.Any:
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

    def set_ylabel(self, text, *args, labelpad = None, loc = None, **kwargs) -> typing.Any:
        """
        mpl Axes.set_ylabel：设置 y 轴标签（与 set_xlabel 对称）。
        
        示例:
            >>> ax.set_ylabel("幅度 (dB)", fontsize=12)
        """
        ...

    def set_ylim(self, bottom = None, top = None, **kwargs) -> typing.Any:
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

    def subplots_adjust(self, left, right, bottom, top, wspace, hspace) -> typing.Any:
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

    def text(self, x, y, s, fontsize = None, color = None, c = None, family = None, rotation = None, horizontalalignment = None, verticalalignment = None, transform = None, bbox = None, clip_on = None, alpha = None, weight = None, dx = None, dy = None, **kwargs) -> typing.Any:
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

    def twinx(self, ) -> typing.Any:
        """
        mpl Axes.twinx：共享 x 轴的双 y 轴（右侧），返回新 Axes。
        
        示例:
            >>> ax2 = ax.twinx()
            >>> ax2.plot(x, pressure, color="red", label="压强")
        """
        ...

    def twiny(self, ) -> typing.Any:
        """
        mpl Axes.twiny：共享 y 轴的双 x 轴（顶部），返回新 Axes。
        
        示例:
            >>> ax2 = ax.twiny()
            >>> ax2.set_xlabel("温度 (K)")
        """
        ...

    def update_datalim(self, xydata, update_datalim = True) -> typing.Any:
        ...

    def violinplot(self, dataset, positions = None, widths = None, showmeans = False, showmedians = True, showextrema = True, vert = True, quantiles = None, points = 100, bw_method = None) -> typing.Any:
        """
        mpl Axes.violinplot：小提琴图，返回含各部件的 dict。
        
        参数:
            dataset: 数据（序列或多数据集嵌套序列）
            positions: 各小提琴中心位置；widths: 小提琴最大宽度
            showmeans/showmedians/showextrema: 均值/中位数/极值线开关
            quantiles: 分位数线；vert: 竖向（False 为横向）
        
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

    def add_subplot(self, *args, **kwargs) -> typing.Any:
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

    def height_ratios(self, ) -> typing.Any:
        """
        获取行高比例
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

    def savefig(self, filename, dpi = None, facecolor = None) -> typing.Any:
        """
        保存图形到文件
        
        参数:
            filename: 文件名, 支持 .png/.jpg/.svg
            dpi: 可选分辨率, 默认与创建时一致
            facecolor: 可选，仅覆盖本次保存的图形背景色（渲染后恢复，不影响 figure 持久状态；对 PNG/JPG 生效，SVG 保持透明画布与 mpl 一致）
        """
        ...

    def savefig_impl(self, filename, dpi) -> typing.Any:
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

    def subplots_adjust(self, left = None, right = None, bottom = None, top = None, wspace = None, hspace = None) -> typing.Any:
        """
        mpl Figure.subplots_adjust：调整子图布局边距（None = 保持现值）。
        
        参数:
            left/right/bottom/top: 画布四边留白（0–1 画布分数）
            wspace/hspace: 子图间水平/垂直间距（相对子图平均宽/高）
        
        示例:
            >>> fig.subplots_adjust(wspace=0.4, top=0.9)
        """
        ...

    def suptitle(self, text, pad = 5.0) -> typing.Any:
        ...

    def text(self, x, y, s, fontsize = None, color = None, ha = None, va = None, family = None) -> typing.Any:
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

class GridSpec:
    """
    GridSpec 布局管理器
    
    用于在 Figure 中创建子图网格布局。
    底层实现: Rust GridSpec
    
    Args:
        nrows: 行数
        ncols: 列数
        left: 左边界 (0-1)
        bottom: 下边界 (0-1)
        right: 右边界 (0-1)
        top: 上边界 (0-1)
        wspace: 列间距
        hspace: 行间距
        width_ratios: 列宽比例
        height_ratios: 行高比例
    """

    def __init__(self, nrows = 1, ncols = 1, left = None, bottom = None, right = None, top = None, wspace = None, hspace = None, width_ratios = None, height_ratios = None) -> typing.Any:
        ...

    def get_subplot_params(self, figure = None) -> typing.Any:
        """
        获取子图布局参数
        """
        ...

    def tight_layout(self, figure = None, renderer = None, pad = 1.08, h_pad = None, w_pad = None, rect = None) -> typing.Any:
        """
        自动调整布局
        """
        ...

class MaxNLocator:
    """
    最大数量定位器 - 最多 nbins+1 个刻度
    
    底层实现: Rust MaxNLocator
    
    Args:
        nbins: 最大区间数 (默认: 10)
        integer: 是否只使用整数 (默认: False)
    """

    def __init__(self, nbins = 10, integer = False) -> typing.Any:
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

class MultipleLocator:
    """
    倍数定位器 - 刻度位置是基数的整数倍
    
    底层实现: Rust MultipleLocator
    
    Args:
        base: 刻度间距
    """

    def __init__(self, base = 1.0) -> typing.Any:
        ...

    def tick_values(self, vmin, vmax) -> typing.Any:
        ...

def _patch_rsnumpy_repr() -> typing.Any:
    """
    优化 rsnumpy.ndarray 的显示格式，使其输出更简洁易读。
    """
    ...

def _round_float_for_display() -> typing.Any:
    ...

def axhline(**kwargs) -> typing.Any:
    """
    绘制水平参考线。
    
    Args:
        y: y 坐标位置
        color: 线颜色
        linestyle: 线型 ('-', '--', ':', '-.')
        linewidth: 线宽
        xmin/xmax: axes fraction 跨距 (第十批——mpl axhline 语义; None = 全幅)
    """
    ...

def axvline(**kwargs) -> typing.Any:
    """
    绘制垂直参考线。
    
    Args:
        x: x 坐标位置
        color: 线颜色
        linestyle: 线型
        linewidth: 线宽
        ymin/ymax: axes fraction 跨距 (第十批——同 axhline 对称)
    """
    ...

def bar(height, width = 0.8, color = None, label = None, bottom = None, edgecolor = None, linewidth = None) -> typing.Any:
    """
    绘制柱状图。
    
    Args:
        x: 每个柱子的 x 坐标 (list / tuple / array)
        height: 每个柱子的高度 (y 值)
        width: 柱子的宽度 (默认 0.8)
        color: 柱子的颜色字符串
        label: 图例标签
        bottom: 基线（标量或逐柱序列广播——mpl 语义；显式 bottom 影响自动缩放）
        edgecolor: 描边色（标量或逐柱序列）
        linewidth: 描边线宽（标量或逐柱序列）
    
    用法:
        plt.bar([0, 1, 2], [1, 2, 3])
        plt.bar(["A", "B", "C"], [1, 2, 3])  # 字符串 x 作为类别标签
    
    Returns:
        BarHandle 列表（mpl BarContainer 子集——逐柱 get/set；mpl 返回容器
        对象，容器级方法未接线记录）。
    """
    ...

def barh(width, height = 0.8, color = None, label = None, left = None, edgecolor = None, linewidth = None) -> typing.Any:
    """
    绘制水平柱状图。
    
    Args:
        y: 每个柱子的 y 坐标
        width: 每个柱子的宽度 (x 方向长度)
        height: 柱子的高度 (y 方向, 默认 0.8)
        color: 颜色
        label: 图例标签
        left: 起点 (标量或逐柱序列广播——对应 bar 的 bottom)
        edgecolor: 描边色（标量或逐柱序列）
        linewidth: 描边线宽（标量或逐柱序列）
    
    Returns:
        BarHandle 列表（与 bar 对称）。
    """
    ...

def box() -> typing.Any:
    """
    设置坐标轴边框。
    """
    ...

def boxplot(labels = None, vert = True, positions = None, widths = None, whis = 1.5, showfliers = True, **kwargs) -> typing.Any:
    """
    绘制箱线图 (box-and-whisker plot)。
    
    展示数据的中位数、四分位、离群值等统计信息。
    
    用法:
        plt.boxplot([data1, data2, data3])
        bp = plt.boxplot([data1, data2]); bp['boxes'][0].set_color('r')
    
    Args:
        x: 数据集 (可以是一个或多个一维数组)
        labels: 每个箱的标签列表
        vert: 是否垂直绘制 (默认 True——第六批：False 真实接线（水平）；
            此前静默忽略恒竖直)
        positions: 箱位置 (默认 1..n)
        widths: 箱宽 (默认 0.6)
        whis: 须栏因子 (默认 1.5——fence = Q±whis×IQR; tuple 形式未接线)
        showfliers: 是否绘制离群值 (默认 True——第六批渲染补全，此前缺失)
        sym: 离群值标记符号 (默认 None——现状 'o'+box 循环色；''=隐藏离群值；
            其余 parse_fmt_string 解析 marker/color 独立覆盖——mpl 4638-4662)
        showmeans: 是否渲染均值 (默认 None→False——mpl rcParams boxplot.showmeans
            一致——rcParams 消费顺延)；meanline: 均值以线段渲染 (默认 None→
            False——仅 showmeans=True 生效——'--' 虚线 C2 色；否则 '^' marker
            点——mpl 4895-4898)
        notch: 凹口箱 (CI notch——默认 None→False——rcParams boxplot.notch 一致;
            True → 11 顶点 notch 多边形 + median 线 notch 宽度跨度（±0.25 宽）
            ——CI = med±1.57×iqr/√N——mpl 4985-4995)
        **kwargs: 其他关键字参数
    
    Returns:
        dict (mpl bxp 契约——子集): 'boxes'/'medians' = 句柄列表
        (get/set_color, boxes 另有 linewidth/visible); 'fliers'/'whiskers'/
        'caps'/'means' = 空列表（无对应存储——记录）。2D 输入取向:
        ndarray 2D = 列箱（第十七批修复——mpl _reshape_2D 类型判别）;
        list/sequence = 行箱（逐元素 = 1 箱）。whisker 语义 = fence 内最远
        数据点（mpl——此前 clamp min/max，本批修复）。
    """
    ...

def cla() -> typing.Any:
    """
    清空当前 Axes 内容。
    """
    ...

def clf() -> typing.Any:
    """
    清空当前 Figure 内容 (清除所有子图)。
    """
    ...

def close() -> typing.Any:
    """
    关闭图形（mpl close 兼容语义，#21——2026-12-05；此前忽略参数恒关当前图）。
    
    Args:
        fig: None = 当前图；'all' = 全部打开的图；
             Figure 对象 = 按身份关闭；编号 = 按编号关闭。
             关闭当前图后清除当前态（后续模块函数调用会惰性创建新图，
             编号续增——与 mpl 的自动重建行为近似）。
    """
    ...

def errorbar(y, yerr = None, xerr = None, fmt = '', color = None, label = None, capsize = 3.0, ecolor = None, elinewidth = None, capthick = None, lolims = False, uplims = False, xlolims = False, xuplims = False, **kwargs) -> typing.Any:
    """
    绘制带误差棒的图。
    
    用法:
        plt.errorbar(x, y, yerr=0.1)
    
    Args:
        x: x 坐标数据
        y: y 坐标数据
        yerr: y 方向误差 (标量或数组)
        xerr: x 方向误差 (标量或数组)
        fmt: 数据点/线格式字符串 (默认 'o')
        color: 颜色
        label: 图例标签
        capsize: 误差棒末端横线长度 (默认 3.0)
        lolims: y 下限标记 (False→双侧 dep±err; True→yerr 仅向上延伸——单侧
            极限 mpl 4302 公式; array-like 未接线——标量子集 TypeError 显式)
        uplims: y 上限标记 (True→仅向下延伸)
        xlolims / xuplims: x 方向单侧极限 (xerr 同公式 4302)
        ecolor: 误差棒颜色 (None 随 color——mpl 语义)
        elinewidth: 误差棒线宽 (None=1.0——mpl elinewidth)
        capthick: 端帽线宽 (None 随 elinewidth——mpl capthick)
    
    子集记录: barsabove/lolims/errorevery/elinestyle 及 **kwargs 的 Text 属性
    未接线（既有行为）；mpl 返回 errorbar 容器——rsplotlib 返回 None。
    """
    ...

def figure(figsize = None, dpi = None, **kwargs) -> typing.Any:
    """
    创建或获取 Figure 对象（mpl figure 兼容语义，#21——2026-12-05）。
    
    Args:
        num: 图形编号——已打开则激活并返回该图（同时设为当前图）；
             未打开则以该编号创建；None 表示自动分配编号
        figsize: (width, height) 英寸数
        dpi: 分辨率
        **kwargs: 其他关键字参数（layout 等）
    
    Returns:
        Figure 对象（mpl 兼容：带 .number 属性）
    """
    ...

def fill_between(y1, y2 = 0.0, color = None, alpha = 0.3, label = None, **kwargs) -> typing.Any:
    """
    填充两条曲线之间的区域。
    
    用法:
        plt.fill_between(x, y1, y2, color='red', alpha=0.3)
    
    Args:
        x: x 坐标数据
        y1: 第一条曲线的 y 坐标
        y2: 第二条曲线的 y 坐标 (默认 0.0)
        color: 填充颜色
        alpha: 透明度 (0.0-1.0, 默认 0.3)
        label: 图例标签
    """
    ...

def gca(**kwargs) -> typing.Any:
    """
    获取当前 Axes；无当前 figure/axes 时自动新建（与 matplotlib 一致）。
    """
    ...

def gcf() -> typing.Any:
    """
    获取当前 Figure。
    """
    ...

def grid(**kwargs) -> typing.Any:
    """
    显示或隐藏网格线。
    
    Args:
        visible: 是否显示 (默认 True)
        color/c: 线颜色
        linestyle/ls: 线型
        linewidth/lw: 线宽
        axis: 坐标轴 ('x', 'y', 或 'both')
    """
    ...

def hist(bins = None, range = None, density = False, weights = None, cumulative = False, bottom = None, histtype = 'bar', align = 'mid', orientation = 'vertical', rwidth = None, log = False, color = None, label = None, stacked = False, **kwargs) -> typing.Any:
    """
    绘制直方图。
    
    用法:
        plt.hist(data, bins=20)
        plt.hist([data1, data2], bins=10, color=['red', 'blue'], stacked=True)
        plt.hist(data, histtype='step', cumulative=True, density=True)
        plt.hist(data, orientation='horizontal', log=True)
    
    Args:
        x: 数据 (一维数组, 或多组数据组成的列表)
        bins: 分箱数量 (默认 10)、箱边界列表、或策略字符串
             ('auto'/'sturges'/'fd'/'scott'，numpy.histogram_bin_edges 对齐子集)
        range: 值域范围 (lo, hi)，None 表示使用数据的最小/最大值
        density: 是否归一化为概率密度 (默认 False)
        weights: 每个数据点的权重
        cumulative: 是否绘制累积分布 (True/False/-1)
        bottom: 每个柱子的起始基线 (默认 0)
        histtype: 'bar' | 'barstacked' | 'step' | 'stepfilled'
        align: 'left' | 'mid' | 'right'
        orientation: 'vertical' | 'horizontal'
        rwidth: 每个柱子相对于分箱宽度的比例 (0~1)
        log: 计数轴是否使用对数刻度
        color: 颜色或颜色列表
        label: 图例标签
        stacked: 是否堆叠多组直方图
        **kwargs: 额外关键字参数 (facecolor, alpha)
    """
    ...

def hlines(xmin = None, xmax = None, **kwargs) -> typing.Any:
    """
    在指定 y 位置绘制多条水平线段（mpl Axes.hlines 语义）。
    
    每个 y 绘制一条从 xmin 到 xmax 的线段（数据坐标）；支持标量或序列
    （序列长度须为 len(y) 或 1 以广播，否则 ValueError——numpy 广播
    语义）。未指定时按 mpl 经典默认 xmin=0、xmax=1。线段端点参与
    autoscale（mpl LineCollection datalim 语义）。axhline/axvline 仍为
    全幅参考线（其 axes-fraction 参数 xmin/xmax/ymin/ymax 尚未接线）。
    
    Args:
        y: 单个 y 值 或 多个 y 值的列表
        xmin: 线段起始 x（默认 0）
        xmax: 线段结束 x（默认 1）
        **kwargs: color/colors、linestyle/linestyles、linewidth
    
    Returns:
        与其它 pyplot 绘图函数一致（Figure；mpl 返回 LineCollection——
        偏差记录于 docs/API_GAP_ANALYSIS.md）。
    """
    ...

def imshow(cmap = None, norm = None, aspect = None, interpolation = None, alpha = None, vmin = None, vmax = None, origin = None, extent = None, **kwargs) -> typing.Any:
    """
    显示图像 (矩阵热力图 / 灰度图 / RGB 彩色图)。
    
    Args:
        x: 图像数据。2D 数组 (行->y 轴, 列->x 轴) 经 cmap 上色；
           3D 数组 (H, W, 3/4) 视为 RGB(A) 彩色图，直接按像素颜色绘制
           (浮点取值 [0,1]，整数取值 [0,255])。
        cmap: 颜色映射名称 (默认 rcParams['image.cmap']，初值 'viridis'；P0-7)，
           仅对 2D 数据生效
        aspect: 宽高比。'equal'(默认) 使 X/Y 轴单位长度相同 (图像单元为正方形)；
           'auto' 让图像填满子图框；也可传数值比例
        alpha: 图像整体透明度 (0.0-1.0)
        vmin, vmax: 2D 数据的颜色映射值域 (缺省取数据 min/max)
        origin: 'upper' (默认, 首行在顶部) 或 'lower' (首行在底部)
        interpolation: 插值方法，控制平滑程度。'nearest'/'none'/'antialiased'(默认)
           为块状显示、有明显分界线；'bilinear'/'bicubic' 等对像素做平滑上采样，
           颜色渐变、无硬分界线
        norm: matplotlib Normalize/LogNorm 或 'linear'/'log'。LogNorm 时按对数刻度
           归一化上色，颜色条刻度呈 10 的幂；extent 等: 接受但当前不生效
    """
    ...

def legend(**kwargs) -> typing.Any:
    """
    显示图例 (需要 plot 时设置 label 参数)。
    
    Args:
        *args: matplotlib 兼容位置形式——legend(handles, labels)、legend(handles)、
               legend(labels) 或 legend(loc)
        handles: 显式图例句柄（如 plot 返回的对象）；与 labels 联用时构建显式
                 图例条目，替代自动收集
        labels: 图例文本列表
        loc: 图例位置 ('best', 'upper right', 'upper left', 'lower left',
              'lower right', 'upper center', 'lower center',
              'center left', 'center right', 'center')，也支持整数 0-10
        facecolor: 图例框背景色 (颜色名或 '#RRGGBB')，默认沿用半透明白底
        framealpha: 图例框背景不透明度 (0-1)，默认 0.8
        edgecolor: 图例框边框色，默认浅灰
        fontsize: 图例文字字号 (point)，默认 11.0
        ncol: 图例列数，默认根据位置和空间自动判定（上部/下部居中位置自动启用多列）
        frameon: 是否绘制图例框（背景 + 边框），默认 True
        shadow: 是否绘制图例阴影，默认 False
        title: 图例标题文本，默认 None
        title_fontsize: 图例标题字号 (point)
        labelcolor: 图例标签文字颜色（如 'white'、'#RRGGBB'），默认黑色
        borderpad: 图例框内边距（字号单位），默认 0.4
        labelspacing: 标签行间距（字号单位），默认 0.5
        handlelength: 句柄长度（字号单位），默认 2.0
        handletextpad: 句柄与文本间距（字号单位），默认 0.8
        columnspacing: 列间距（字号单位），默认 2.0
    
    中文用法示例：
        >>> plt.plot([1, 2, 3], label="线条A")
        >>> plt.plot([3, 2, 1], label="线条B")
        >>> plt.legend()  # 默认 best 位置
        >>> plt.legend(loc='upper right')  # 右上角
        >>> plt.legend(loc='upper right', frameon=False)  # 无边框
        >>> plt.legend(shadow=True)  # 带阴影
        >>> plt.legend(title="图例标题", title_fontsize=13)  # 带标题
        >>> plt.legend(labelcolor='white', facecolor='black')  # 暗色主题
        >>> plt.legend(ncol=2, columnspacing=1.5)  # 两列，缩小列间距
    """
    ...

def loglog(**kwargs) -> typing.Any:
    """
    绘制双对数刻度图。
    
    等价于 plt.xscale('log') + plt.yscale('log') 后 plt.plot(*args,
    **kwargs)（mpl Axes.loglog 语义：base 等 scale kwargs 同时转发两
    轴，其余参数原样直通 plot）。
    """
    ...

def margins(x = None, y = None, tight = None) -> typing.Any:
    """
    设置或查询自动缩放边距（作用于当前 Axes；mpl margins 完整兼容语义，#18）。
    
    - 无参数：返回 (xmargin, ymargin)，不修改任何值（getter 模式，mpl 一致）
    - 单个位置参数：同时设置 x/y 两轴；两个位置参数：依次设置 x/y
    - 关键字 x=/y=：设置单轴；位置与关键字混用抛 TypeError（mpl 一致）
    - margin 必须 > -0.5，否则 ValueError（mpl 一致）；负值向内收缩（zoom in）
    - tight 参数仅接受不生效（rsplotlib 自动缩放为边距占比惰性计算，
      无刻度对齐 padding 机制）
    
    默认边距：x=0.05、y=0.05（与 mpl rcParams axes.xmargin/ymargin 一致；
    #18 将 y 轴既有的 0.10 不对称对齐到 mpl——用户 2026-12-05 决策）。
    显式 set_xlim/set_ylim 优先，不受边距影响。
    另可用轴方法：ax.margins(...)（Axes 方法，同语义）。
    """
    ...

def minorticks_off() -> typing.Any:
    """
    隐藏次要刻度。
    """
    ...

def minorticks_on() -> typing.Any:
    """
    显示次要刻度。
    """
    ...

def pie(labels = None, colors = None, autopct = None, startangle = 0.0, explode = None, radius = 1.0, center = None, counterclock = True, pctdistance = None, labeldistance = None, **kwargs) -> typing.Any:
    """
    绘制饼图。
    
    用法:
        plt.pie([30, 40, 30], labels=['A', 'B', 'C'])
    
    Args:
        x: 数据列表 (各部分数值)
        labels: 每部分的标签列表
        colors: 每部分的颜色列表
        autopct: 百分比格式字符串 (如 '%1.1f%%')、callable(pct) 或布尔值 True
            (第五批：callable 直通——此前被搅成默认格式串)
        startangle: 起始角度 (度), 默认从 x 轴正方向逆时针画起
        explode: 各扇形沿半径方向向外偏移的比例列表 (如 (0, 0.1, 0, 0))
        radius: 整体半径 (mpl — 默认 1.0)
        center: 圆心数据坐标 (mpl — 默认 (0, 0))
        counterclock: 逆时针 (mpl — 默认 True; False = 顺时针)
        pctdistance: autopct 径向距离 (rsplotlib 默认 0.7 — mpl 0.6)
        labeldistance: 标签径向距离 (rsplotlib 默认 1.3 — mpl ≈1.1)
        **kwargs: 其他关键字参数
    
    Returns:
        (wedges, texts, autotexts) 三元组句柄列表 (mpl 经典契约——现代版 mpl
        返回 pc 容器对象; rsplotlib 子集用元组——记录)。子集未接线 (TypeError):
        shadow/wedgeprops/textprops/frame/rotatelabels/normalize/hatch/
        wedge_labels。
    """
    ...

def plot(**kwargs) -> typing.Any:
    """
    绘制折线图。
    
    用法:
        plt.plot(x, y)              # 以 x 为横坐标, y 为纵坐标
        plt.plot(y)                 # 仅提供 y, 自动 x = [0, 1, ...]
        plt.plot(x, y, lw=2.0)     # 自定义线宽
        plt.plot(x, y, x, z)       # 绘制多条线
        plt.plot(y, 'o:r')         # 格式字符串: 圆标记 + 点线 + 红色
    
    格式字符串 fmt = '[marker][line][color]', 各部分均可省略, 例如:
        'o'   仅圆形标记        '--'  仅虚线
        'o:r' 圆标记+点线+红色  '^-g' 三角标记+实线+绿色
    颜色单字母: b=blue g=green r=red c=cyan m=magenta y=yellow k=black w=white
    (注意 black 用 'k' 而非 'b', 'b' 表示 blue, 避免与 blue 首字母冲突)
    显式关键字参数优先于 fmt 中的同名设置。
    
    关键字参数 (matplotlib 兼容别名):
        lw / linewidth: 线宽 (float)
        c / color: 颜色 (如 'red', '#FF0000')
        ls / linestyle: 线型 ('-', '--', ':', '-.')
        marker: 数据点标记 ('o', 's', '^', 'D', '*', 'x', '+')
        ms / markersize: 标记大小 (float)
        mfc / markerfacecolor: 标记内部填充色
        mec / markeredgecolor: 标记边框色
        solid_capstyle: 端点 ('butt', 'round', 'projecting')
        label: 图例标签
        alpha: 透明度 (0.0 - 1.0；P0-10 落地——位图渲染完整支持，SVG 输出忽略)
    
    Returns:
        (Figure, Axes) 元组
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

def savefig(**kwargs) -> typing.Any:
    """
    保存图形到文件。
    
    支持的文件格式:
        - .png: 便携式网络图形 (位图)
        - .jpg: JPEG 图像
        - .svg: 可缩放矢量图形
    
    Args:
        fname: 输出文件名 (含扩展名)
        dpi: 分辨率 (每英寸点数, 默认与创建时一致)。
             对于高清晰度出版物, 使用 300 或更高。
        facecolor: 仅覆盖本次保存的图形背景色（不改变 figure 持久状态）
        bbox_inches: 'tight' → 保存前应用智能紧凑布局；None/'standard' → 原样
        orientation: 接受但不生效（mpl 仅对 PostScript 打印应用该参数，对齐）
        pad_inches, edgecolor, transparent: 暂未支持——显式提供时会
            UserWarning 并忽略（完整实现见审计报告 P0-8 追踪项）
    
    用法:
        plt.savefig('figure.png')
        plt.savefig('figure.png', dpi=300)   # 高分辨率
        plt.savefig('figure.png', facecolor='white', bbox_inches='tight')
        plt.savefig('figure.svg')
    """
    ...

def scatter(y, s = None, c = None, marker = None, cmap = None, norm = None, vmin = None, vmax = None, alpha = None, linewidths = None, edgecolors = None, colorizer = None, plotnonfinite = False, data = None, **kwargs) -> typing.Any:
    """
    绘制散点图，兼容 matplotlib.pyplot.scatter 的参数签名。
    
    用法:
        plt.scatter(x, y)                              # 默认大小 36（mpl lines.markersize²）、默认蓝色
        plt.scatter(x, y, s=50, c='red')               # 统一大小和颜色
        plt.scatter(x, y, s=[10, 20, 30], c=['r','g','b'])   # 逐点大小/颜色
        plt.scatter(x, y, c=values, cmap='viridis')    # 数值经 colormap 映射
        plt.scatter(x, y, c=[[1,0,0],[0,1,0]])         # RGB(A) 二维行数组
        plt.scatter(x, y, edgecolors='black', linewidths=1.5)  # 黑色描边
    
    Args:
        x, y: 长度相同的数据点坐标 (list / tuple / array)
        s: 点大小, 默认 36 (matplotlib lines.markersize ** 2); 可为标量或与点数等长的数组
        c: 颜色; 默认蓝色; 可为颜色字符串、颜色字符串数组、数值数组
           (配合 cmap) 或 RGB(A) 二维行数组
        marker: 标记形状, 默认 'o'
        cmap: 当 c 为数值数组时使用的 colormap 名称 (缺省 rcParams['image.cmap']，
           初值 'viridis'；P0-7)
        vmin, vmax: colormap 归一化范围
        alpha: 透明度 (0.0 - 1.0)
        linewidths: 标记边缘线宽 (points); 后端取统一线宽, 序列取首个元素
        edgecolors: 标记边缘颜色; 'face'/'none' 表示不额外描边, 其他颜色启用描边
            (后端仅支持统一描边色, 逐点颜色取首个元素)。也接受单数别名 edgecolor。
        norm / colorizer / plotnonfinite: 接受但当前不生效
        data: 若提供 (如 dict / DataFrame)，x/y/s/c 等字符串参数将按键在 data 中查找取值
        **kwargs: 额外关键字参数 (color 将作为 c 的别名)
    """
    ...

def semilogx(**kwargs) -> typing.Any:
    """
    绘制 x 轴对数刻度图。
    
    等价于 plt.xscale('log') 后 plt.plot(*args, **kwargs)（mpl
    Axes.semilogx 语义：scale kwargs 转发 xscale，其余 plot 参数——
    fmt 字符串/alpha/markersize/多线等——原样直通）。
    
    Args:
        *args: plot 位置参数 ([x], y, [fmt], [x2], y2, [fmt2], ...)
        **kwargs: plot 关键字参数；其中 base（对数底数，默认 10，须
            >0 且 ≠1）转发 xscale('log')；subs/nonpositive 尚未支持
            （显式 TypeError）。
    
    Returns:
        与 plt.plot 一致。
    """
    ...

def semilogy(**kwargs) -> typing.Any:
    """
    绘制 y 轴对数刻度图。
    
    等价于 plt.yscale('log') 后 plt.plot(*args, **kwargs)（mpl
    Axes.semilogy 语义；参数说明同 semilogx，base 转发 yscale('log')）。
    """
    ...

def set_size(height) -> typing.Any:
    """
    设置图形像素尺寸。
    """
    ...

def show() -> typing.Any:
    """
    在默认应用中显示图形。无当前 figure 时静默返回（与 matplotlib 一致）。
    """
    ...

def stem(y, linefmt = None, markerfmt = None, label = None, **kwargs) -> typing.Any:
    """
    绘制茎叶图 (火柴杆图)。
    
    Args:
        x: x 坐标数据
        y: y 坐标数据
        linefmt: 线样式
        markerfmt: 标记样式
        label: 图例标签
    """
    ...

def step(y, where = 'pre', label = None, color = None, linestyle = '-', linewidth = None, **kwargs) -> typing.Any:
    """
    绘制阶梯图。
    
    Args:
        x: x 坐标数据
        y: y 坐标数据
        where: 阶梯位置 ('pre', 'mid', 'post', 默认 'pre')
        label: 图例标签
        color: 颜色
        linestyle: 线型
        linewidth: 线宽
    """
    ...

def subplot(**kwargs) -> typing.Any:
    """
    在当前 figure 中添加一个子图 (Axes)，兼容 matplotlib 的调用签名。
    
    调用签名:
        subplot(nrows, ncols, index, **kwargs)
        subplot(pos, **kwargs)   # pos 为三位整数, 如 subplot(131) 等价于 subplot(1, 3, 1)
        subplot(**kwargs)        # 无位置参数, 默认为 (1, 1, 1)
    
    *args 描述子图位置, 可为下列之一:
        - 三个整数 (nrows, ncols, index): 子图占据 nrows 行 ncols 列网格中的 index
          位置, index 从左上角的 1 开始向右递增。index 也可为二元组 (first, last)
          (基于 1, 含 last), 表示子图跨越 first 到 last 的格子, 例如
          subplot(3, 1, (1, 2)) 创建一个跨越上部 2/3 的子图。
        - 一个三位整数 (如 131 等价于 1, 3, 1), 仅在子图数不超过 9 时可用。
        - 一个 SubplotSpec。
    
    关键字参数:
        projection: 投影类型。当前后端仅支持默认的直角坐标 (rectilinear),
                    其他值被接受但不生效。
        polar (bool): 为 True 时等价于 projection='polar' (当前后端不支持, 接受但不生效)。
        sharex, sharey: 与之共享 x / y 轴的 Axes (当前接受但不生效)。
        label (str): 返回 Axes 的标签。
    
    Returns:
        Axes: 新建或已存在的子图。
    """
    ...

def subplots(ncols = 1, figsize = None, dpi = None, squeeze = True, **kwargs) -> typing.Any:
    """
    创建子图网格 (Figure + Axes)。
    
    用法:
        fig, ax = plt.subplots()                    # 单图 (1x1)
        fig, axes = plt.subplots(2, 2)             # 2x2 网格
        fig, axes = plt.subplots(1, 2, figsize=(10, 5))  # 自定义尺寸
        fig, ax = plt.subplots(subplot_kw={'projection': 'polar'})  # 极坐标
    
    Args:
        nrows: 子图行数 (默认 1)
        ncols: 子图列数 (默认 1)
        figsize: 图的尺寸 (width, height), 单位英寸
        dpi: 分辨率 (每英寸点数)
        squeeze: 是否压缩返回的 Axes 数组维度 (默认 True), 与 matplotlib 一致
        **kwargs: 其他关键字参数，包括 subplot_kw 用于传递子图参数如 projection
    
    Returns:
        与 matplotlib 一致的返回值 (squeeze=True 时):
        - 1x1: (Figure, Axes)
        - 1xN 或 Nx1: (Figure, 一维 ndarray[Axes])
        - MxN: (Figure, 二维 ndarray[Axes]), 支持 axs[i, j] 索引
    """
    ...

def tight_layout() -> typing.Any:
    """
    自动调整子图布局, 避免标签重叠。
    """
    ...

def title(fontdict = None, loc = None, **kwargs) -> typing.Any:
    """
    设置图表标题文本，并可通过 fontdict / 关键字参数自定义字体属性。
    
        支持的字体属性 (fontdict 的键或直接关键字参数, 关键字参数优先):
            family / fontfamily / fontname: 字体族名 (如 'Courier'、'Times New Roman'、
                'SimHei' 等)
            size / fontsize: 字号 (points)
            color: 文本颜色 (如 'r'、'#ff0000'、'SeaGreen')
    
        loc: 标题水平位置，可选 'left'、'center'、'right'，默认 'center'。
        pad: 标题与数据区顶部的间距（points，默认 5.0）。
        y: 标题 y 位置（axes fraction——第十批；默认 None = 轴顶现状）。
    
        用法:
            plt.title("标题")
            plt.title("标题", fontdict={"family": "Courier", "size": 18, "color": "red"})
            plt.title("标题", fontsize=18, color='b')
            plt.title("标题", loc="left")
            plt.title("第一行
    第二行", pad=0.02)
        
    """
    ...

def twinx() -> typing.Any:
    """
    创建共享 x 轴的双 y 轴。
    """
    ...

def twiny() -> typing.Any:
    """
    创建共享 y 轴的双 x 轴。
    """
    ...

def use() -> typing.Any:
    """
    选择后端 (兼容 matplotlib API)
    
    Args:
        backend: 后端名称 (如 'Agg', 'SVG')
    """
    ...

def vlines(ymin = None, ymax = None, **kwargs) -> typing.Any:
    """
    在指定 x 位置绘制多条垂直线段（mpl Axes.vlines 语义）。
    
    每个 x 绘制一条从 ymin 到 ymax 的线段（数据坐标）；支持标量或序列
    （广播规则同 hlines）。未指定时按 mpl 经典默认 ymin=0、ymax=1。
    
    Args:
        x: 单个 x 值 或 多个 x 值的列表
        ymin: 线段起始 y（默认 0）
        ymax: 线段结束 y（默认 1）
        **kwargs: color/colors、linestyle/linestyles、linewidth
    
    Returns:
        与 hlines 一致（Figure；mpl 返回 LineCollection）。
    """
    ...

def xlabel(fontdict = None, loc = None, **kwargs) -> typing.Any:
    """
    设置 x 轴标签文本，并可通过 fontdict / 关键字参数自定义字体属性。
    
    支持的字体属性 (fontdict 的键或直接关键字参数, 关键字参数优先):
        family / fontfamily / fontname: 字体族名 (如 'Courier'、'STHeiti Light' 等)
        size / fontsize: 字号 (points)
        color: 文本颜色 (如 'r'、'#ff0000'、'SeaGreen')
    
    loc: 标签水平位置，可选 'left'、'center'、'right'，默认 'center'。
    
    用法:
        plt.xlabel("x - label")
        plt.xlabel("x 轴", fontdict={"family": "STHeiti Light", "size": 16, "color": "b"})
        plt.xlabel("x 轴", loc="left")
    """
    ...

def xlim(right = None, **kwargs) -> typing.Any:
    """
    设置 x 轴显示范围。
    
    Args:
        left: x 轴最小值
        right: x 轴最大值
    """
    ...

def xscale(**kwargs) -> typing.Any:
    """
    设置 x 轴刻度类型 ('linear'/'log'/'symlog')。
    
    symlog 附加参数（mpl pyplot.xscale(value, **kwargs) 直通）：
        linthresh: 线性区半宽（默认 2，mpl SymmetricalLogScale）
        base: 对数底数（默认 10，须 >1）
        linscale: 线性区拉伸系数（默认 1）
    """
    ...

def xticks(labels = None, rotation = None, labelpad = None, **kwargs) -> typing.Any:
    """
    设置 x 轴刻度。
    
    Args:
        ticks: 刻度位置列表（可选）
        labels: 刻度标签列表（可选）
        rotation: 刻度标签旋转角度（默认：0，不旋转）
        labelpad: 刻度标签与坐标轴的距离（默认：None，自动计算）
    
    中文用法示例：
        >>> plt.xticks([0, 1, 2], ["一月", "二月", "三月"])  # 设置刻度位置和标签
        >>> plt.xticks(rotation=45)  # 旋转 x 轴刻度标签 45 度
        >>> plt.xticks(labelpad=10)  # 设置刻度标签与轴的距离为 10 像素
        >>> plt.xticks([0, 1, 2], ["一月", "二月", "三月"], rotation=45, labelpad=10)  # 同时设置所有参数
    """
    ...

def ylabel(fontdict = None, loc = None, **kwargs) -> typing.Any:
    """
    设置 y 轴标签文本，并可通过 fontdict / 关键字参数自定义字体属性。
    
    支持的字体属性同 xlabel（family / size / color，关键字参数优先于 fontdict）。
    
    loc: 标签垂直位置，可选 'bottom'、'center'、'top'，默认 'center'。
    
    用法:
        plt.ylabel("y - label")
        plt.ylabel("y 轴", fontdict={"family": "STHeiti Light", "size": 16, "color": "g"})
        plt.ylabel("y 轴", loc="top")
    """
    ...

def ylim(top = None, **kwargs) -> typing.Any:
    """
    设置 y 轴显示范围。
    
    Args:
        bottom: y 轴最小值
        top: y 轴最大值
    """
    ...

def yscale(**kwargs) -> typing.Any:
    """
    设置 y 轴刻度类型（参数同 xscale）。
    """
    ...

def yticks(labels = None, rotation = None, labelpad = None, **kwargs) -> typing.Any:
    """
    设置 y 轴刻度。
    
    Args:
        ticks: 刻度位置列表（可选）
        labels: 刻度标签列表（可选）
        rotation: 刻度标签旋转角度（默认：0，不旋转）
        labelpad: 刻度标签与坐标轴的距离（默认：None，自动计算）
    
    中文用法示例：
        >>> plt.yticks([0, 1, 2], ["低", "中", "高"])  # 设置刻度位置和标签
        >>> plt.yticks(rotation=45)  # 旋转 y 轴刻度标签 45 度
        >>> plt.yticks(labelpad=10)  # 设置刻度标签与轴的距离为 10 像素
        >>> plt.yticks([0, 1, 2], ["低", "中", "高"], rotation=45, labelpad=10)  # 同时设置所有参数
    """
    ...

