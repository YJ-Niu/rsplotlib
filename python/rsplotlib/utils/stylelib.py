"""rsplotlib.utils.stylelib - 内置样式数据（P0-7，2026-12-05）。

移植自 matplotlib-main lib/matplotlib/mpl-data/stylelib/*.mplstyle（与
AVAILABLE_STYLES 对应的 10 个样式），仅保留 rsplotlib 渲染端**已接线**的
可消费键子集（⊆ utils._rcparams._DEFAULT_RC 键表——style.use 同时写
rcParams 与 Rust override 注册表，两侧保持一致）。

忽略键（rsplotlib 无对应机制或语义不同——docs/API_GAP_ANALYSIS.md 记录）：
- patch.*/hatch.*：数据 Patch 样式体系未接线（add_patch 'auto' 语义为循环
  色，与 mpl patch.facecolor 不同）；
- xtick.labelsize/ytick.labelsize/axes.titlesize/labelsize 等字号键：rsplotlib
  字号随自有缩放机制（DEFAULT_FONT_SCALE），mpl 相对字号解析（medium/large）
  未建——font.size 仅影响 text()；
- axes.axisbelow：rsplotlib 网格恒在数据之下（= mpl 默认 'line' 行为）；
- figure.subplot.*/figure.title*/figure.label*/legend.*：布局/装饰体系未接线；
- contour.*/boxplot.*/date.*/mathtext.*/text.usetex/path.*/agg.*：无对应模块。
- 'fast' 样式全部键集（path.simplify/path.simplify_threshold/
  agg.path.chunksize）不在 rsplotlib 控制面 → STYLELIB['fast'] 为空 dict，
  use() 告警无可见效果。

值格式：颜色统一 '#rrggbb' 或 CSS 名字符串（mplstyle 的裸 hex 与灰度标量
串 '0.40' 已换算为等价 hex——不依赖 Rust parse_color 的标量串解析）；列表
为 Python list（推入 Rust 注册表时字符串化为 ',' 连接）。
"""

STYLELIB = {
    # 'default' = 恢复默认设置（mpl 保留语义——style.use 特判：rcParams.reset()
    # + 清注册表，无需数据）
    'default': {},
    'classic': {
        # mpl v1.5 风格复刻（可消费子集）：灰画布 8×6@80 + bgrcmyk 循环 +
        # margins 0 + font 12 + 点线网格
        'lines.linewidth': 1.0,
        'font.size': 12.0,
        'font.sans-serif': ['DejaVu Sans', 'Lucida Grande', 'Verdana', 'Geneva',
                            'Lucid', 'Arial', 'Helvetica', 'Avant Garde',
                            'sans-serif'],
        'text.color': 'black',
        'axes.facecolor': 'white',
        'axes.edgecolor': 'black',
        'axes.linewidth': 1.0,
        'axes.grid': False,
        'axes.labelcolor': 'black',
        'grid.color': 'black',
        'grid.linestyle': ':',
        'grid.linewidth': 0.5,
        'axes.prop_cycle': ['#0000ff', '#008000', '#ff0000', '#00ffff',
                            '#ff00ff', '#ffff00', '#000000'],  # bgrcmyk
        'axes.xmargin': 0.0,
        'axes.ymargin': 0.0,
        'xtick.color': 'black',
        'ytick.color': 'black',
        'figure.figsize': [8.0, 6.0],
        'figure.dpi': 80,
        'figure.facecolor': '#bfbfbf',  # mplstyle 0.75 灰度标量 → 等价 hex
    },
    'ggplot': {
        'font.size': 10.0,
        'axes.facecolor': '#e5e5e5',
        'axes.edgecolor': 'white',
        'axes.grid': True,
        'axes.linewidth': 1.0,
        'axes.labelcolor': '#555555',
        'xtick.color': '#555555',
        'ytick.color': '#555555',
        'axes.prop_cycle': ['#e24a33', '#348abd', '#988ed5', '#777777',
                            '#fbc15e', '#8eba42', '#ffb5b8'],
        'grid.color': 'white',
        'grid.linestyle': '-',
        'figure.facecolor': 'white',
        # 忽略：patch.* / axes.axisbelow / figure.edgecolor（未接线）
    },
    'seaborn-v0_8': {
        'axes.edgecolor': 'white',
        'axes.facecolor': '#eaeaf2',
        'axes.grid': True,
        'axes.linewidth': 0.0,  # seaborn 无 spine
        'axes.labelcolor': '#262626',  # mplstyle .15 → 等价 hex
        'xtick.color': '#262626',
        'ytick.color': '#262626',
        'axes.prop_cycle': ['#4c72b0', '#55a868', '#c44e52', '#8172b2',
                            '#ccb974', '#64b5cd'],
        'figure.facecolor': 'white',
        'figure.figsize': [8.0, 5.5],
        'font.sans-serif': ['Arial', 'Liberation Sans', 'DejaVu Sans',
                            'Bitstream Vera Sans', 'sans-serif'],
        'grid.color': 'white',
        'grid.linestyle': '-',
        'grid.linewidth': 1.0,
        'image.cmap': 'Greys',
        'lines.linewidth': 1.75,
        'text.color': '#262626',
        # 忽略：font.family / xtick.labelsize（缩放机制）/ patch.* /
        # axes.axisbelow
    },
    'fast': {
        # mplstyle 全部键集 = path.simplify / path.simplify_threshold /
        # agg.path.chunksize —— 均不在 rsplotlib 控制面 → 空子集，
        # use() 告警无可见效果
    },
    'fivethirtyeight': {
        'lines.linewidth': 4.0,
        'axes.prop_cycle': ['#008fd5', '#fc4f30', '#e5ae38', '#6d904f',
                            '#8b8b8b', '#810f7c'],
        'axes.facecolor': '#f0f0f0',
        'axes.grid': True,
        'axes.edgecolor': '#f0f0f0',
        'axes.linewidth': 3.0,
        'grid.color': '#cbcbcb',
        'grid.linestyle': '-',
        'grid.linewidth': 1.0,
        'font.size': 14.0,
        'figure.facecolor': '#f0f0f0',
        # 忽略：patch.* / svg.fonttype / axes.axisbelow
    },
    'grayscale': {
        'text.color': 'black',
        'axes.facecolor': 'white',
        'axes.edgecolor': 'black',
        'axes.labelcolor': 'black',
        'xtick.color': 'black',
        'ytick.color': 'black',
        'axes.prop_cycle': ['#000000', '#666666', '#999999', '#b2b2b2'],
        # mplstyle 0.00/0.40/0.60/0.70 灰度标量 → 等价 hex
        'grid.color': 'black',
        'figure.facecolor': '#bfbfbf',  # 0.75
        'image.cmap': 'gray',
        # 忽略：lines.color（mpl 自注：对 plot 无效果）/ patch.*
    },
    'dark_background': {
        'text.color': 'white',
        'axes.facecolor': 'black',
        'axes.edgecolor': 'white',
        'axes.labelcolor': 'white',
        'xtick.color': 'white',
        'ytick.color': 'white',
        'axes.prop_cycle': ['#8dd3c7', '#feffb3', '#bfbbd9', '#fa8174',
                            '#81b1d2', '#fdb462', '#b3de69', '#bc82bd',
                            '#ccebc4', '#ffed6f'],
        'grid.color': 'white',
        'figure.facecolor': 'black',
        # 忽略：lines.color（对 plot 无效果）/ patch.edgecolor / figure.edgecolor
    },
    'bmh': {
        'lines.linewidth': 2.0,
        'axes.facecolor': '#eeeeee',
        'axes.edgecolor': '#bcbcbc',
        'axes.grid': True,
        'axes.prop_cycle': ['#348abd', '#a60628', '#7a68a6', '#467821',
                            '#d55e00', '#cc79a7', '#56b4e9', '#009e73',
                            '#f0e442', '#0072b2'],
        'grid.color': '#b2b2b2',
        'grid.linestyle': '--',
        'grid.linewidth': 0.5,
        # 忽略：patch.*
    },
    'tableau-colorblind10': {
        'axes.prop_cycle': ['#006ba4', '#ff800e', '#ababab', '#595959',
                            '#5f9ed1', '#c85200', '#898989', '#a2c8ec',
                            '#ffbc79', '#cfcfcf'],
        # 忽略：patch.facecolor
    },
}