"""rsplotlib._rcparams - Matplotlib 兼容的 rcParams 配置管理

提供类似 matplotlib.rcParams 的全局配置字典，保存绘图相关的默认参数。

**字体钩子**：当用户设置 `rcParams["font.sans-serif"]` 时，会自动调用
Rust 的字体解析器，把对应的字体文件注册到 plotters 的字体数据库中，
从而真正影响文本渲染（而不是像普通 dict 一样只更新值）。

**键校验（mpl 兼容，2026-12-05 扩表 quick win 8）**：读写未知键抛 KeyError
（原实现读未知键静默返回 None，掩盖拼写错误）。默认表为 mpl 常用键子集，
新键默认值取自 matplotlib-main lib/matplotlib/rcsetup.py 的 _Param default；
`rcParams.update(...)` 走 dict C 级通道、不受键校验限制（可作扩表逃逸口）。
"""

# 默认配置：原有 5 键 + 2026-12-05 扩表 13 个常用键。
# 新键默认值取自 matplotlib-main 的 rcsetup.py（_Param default），非臆造。
_DEFAULT_RC = {
    # 跨平台无衬线字体回退链：macOS/Windows 优先 Helvetica/Arial，其后回退到
    # DejaVu Sans / Liberation Sans（Linux 常见字体，也是 matplotlib 的默认字体）。
    # 这些名字按家族名从系统字体索引解析，不依赖具体安装路径，因此在没有
    # Helvetica/Arial 的 Linux 上也能解析到真实字体，避免渲染时回退到无法解析的 "sans-serif"。
    'font.sans-serif': ['Helvetica', 'Arial', 'DejaVu Sans', 'Liberation Sans', 'sans-serif'],
    'axes.unicode_minus': True,
    'font.size': 10,
    'figure.figsize': [6.4, 4.8],
    'figure.dpi': 100.0,
    # --- 扩表键（mpl rcsetup.py 默认值，2026-12-05） ---
    'lines.linewidth': 1.5,
    'lines.color': 'C0',
    'lines.marker': 'None',
    'lines.markersize': 6.0,
    'figure.facecolor': 'white',
    'figure.edgecolor': 'white',
    'axes.facecolor': 'white',
    'axes.edgecolor': 'black',
    'axes.grid': False,
    'axes.axisbelow': 'line',
    'text.color': 'black',
    'savefig.dpi': 'figure',
    'savefig.format': 'png',
    # --- P0-7 样式接线键（2026-12-05；默认 = rsplotlib 当前生效值）---
    'axes.xmargin': 0.05,   # #18 mpl 对齐（Axes::new 种子消费）
    'axes.ymargin': 0.05,
    'axes.linewidth': 0.8,       # spine 线宽（渲染端生效默认）
    'grid.color': '#999999',     # 153,153,153（渲染端生效默认）
    'grid.linestyle': '-',
    'grid.linewidth': 0.8,
    'xtick.color': 'black',     # 刻度线+标签（mpl 单色语义，两字段共施）
    'ytick.color': 'black',
    'axes.labelcolor': 'black',  # xlabel/ylabel 颜色
    'image.cmap': 'viridis',    # imshow/imsave 默认（Python 侧消费）
    'axes.prop_cycle': ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
                        '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf'],  # = Rust DEFAULT_COLORS (tab10)
    # --- rs_test 扩表（2026-12-31；默认值取自 matplotlib-main rcsetup.py 官方 _Param default）---
    'font.family': ['sans-serif'],
    'font.style': 'normal',
    'font.variant': 'normal',
    'font.weight': 'normal',
    'font.stretch': 'normal',
    'font.serif': ['DejaVu Serif', 'Bitstream Vera Serif', 'Computer Modern Roman',
                   'New Century Schoolbook', 'Century Schoolbook L', 'Utopia',
                   'ITC Bookman', 'Bookman', 'Nimbus Roman No9 L', 'Times New Roman',
                   'Times', 'Palatino', 'Charter', 'serif'],
    'font.monospace': ['DejaVu Sans Mono', 'Bitstream Vera Sans Mono',
                       'Computer Modern Typewriter', 'Andale Mono', 'Nimbus Mono L',
                       'Courier New', 'Courier', 'Fixed', 'Terminal', 'monospace'],
    'text.usetex': False,
    'mathtext.fontset': 'dejavusans',
    'hatch.color': 'edge',
    'hatch.linewidth': 1.0,
    'axes.labelweight': 'normal',
    'axes.grid.axis': 'both',
    'axes.spines.top': True,
    'axes.spines.bottom': True,
    'axes.spines.left': True,
    'axes.spines.right': True,
    'figure.frameon': True,
    'figure.subplot.wspace': 0.2,
    'figure.subplot.hspace': 0.2,
    'lines.linestyle': '-',
    'lines.markerfacecolor': 'auto',
    'lines.markeredgewidth': 1.0,
    'lines.markeredgecolor': 'auto',
    'xtick.direction': 'out',
    'xtick.major.size': 3.5,
    'xtick.major.width': 0.8,
    'xtick.major.pad': 3.5,
    'xtick.minor.size': 2.0,
    'xtick.minor.width': 0.6,
    'xtick.minor.visible': False,
    'xtick.top': False,
    'xtick.bottom': True,
    'ytick.direction': 'out',
    'ytick.major.size': 3.5,
    'ytick.major.width': 0.8,
    'ytick.major.pad': 3.5,
    'ytick.minor.size': 2.0,
    'ytick.minor.width': 0.6,
    'ytick.minor.visible': False,
    'ytick.left': True,
    'ytick.right': False,
    # 刻度标签字号（interactive-loupe 等实证读写；数值默认对齐 font.size=10
    # 的 medium 档——字符串档位由 rc/tick_params 路径解析为数值后写入）
    'xtick.labelsize': 10.0,
    'ytick.labelsize': 10.0,
    # 轴标签/标题字号（interactive-loupe plt.rc("axes", labelsize=, titlesize=)
    # 实证写入；mpl 默认 medium/large @ font.size=10 → 10.0/12.0）
    'axes.labelsize': 10.0,
    'axes.titlesize': 12.0,
}


class RcParams(dict):
    """与 matplotlib.rcParams 兼容的配置字典

    区别于普通 dict：
    1. 读写默认表之外的键抛 KeyError（mpl 兼容；原实现返回 None，掩盖拼写
       错误）。rcParams.update() 不受此限制（dict C 级通道，可作扩表逃逸口）。
    2. **设置 `font.sans-serif` 时自动调用字体解析器**，把对应字体文件
       注册到 plotters 的字体数据库中，使 plotters 真正使用用户指定的字体
       渲染文字（而不是只更新一个不会生效的字符串列表）。
    3. find() / reset() 方法（mpl 兼容子集）。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.update(_DEFAULT_RC)

    def __getitem__(self, key):
        if key not in self:
            raise KeyError(
                f"{key!r} is not a valid rc parameter "
                "(可用键见 rsplotlib.utils._rcparams._DEFAULT_RC)"
            )
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if key not in _DEFAULT_RC:
            raise KeyError(
                f"{key!r} is not a valid rc parameter "
                "(可用键见 rsplotlib.utils._rcparams._DEFAULT_RC)"
            )
        super().__setitem__(key, value)
        self._trigger_font_hook(key)

    def find(self, key):
        """mpl 兼容：键存在返回 key，否则 None。"""
        return key if key in _DEFAULT_RC else None

    def reset(self):
        """恢复全部参数为默认值（深复制避免 list 等可变值别名）。"""
        self.clear()
        for k, v in _DEFAULT_RC.items():
            dict.__setitem__(self, k, list(v) if isinstance(v, list) else v)
        self._trigger_font_hook('font.sans-serif')

    def update(self, *args, **kwargs):
        super().update(*args, **kwargs)
        # update 也需要触发字体钩子，否则初始化时默认字体不会被注册
        if args:
            other = args[0]
            if isinstance(other, dict):
                keys = other.keys()
            else:
                keys = [k for k, _ in other]
        else:
            keys = kwargs.keys()
        if 'font.sans-serif' in keys:
            self._trigger_font_hook('font.sans-serif')

    def _trigger_font_hook(self, key: str) -> None:
        # 字体钩子：用户在 Python 端改字体时同步通知字体注册
        if key == 'font.sans-serif':
            try:
                # 延迟导入避免循环依赖
                from .. import rsplotlib as _rs
                from ._font_resolver import resolve_font_path
                sans_serif = self.get('font.sans-serif')
                if not sans_serif:
                    return
                if isinstance(sans_serif, str):
                    candidates = [sans_serif]
                else:
                    candidates = list(sans_serif)
                candidates = [c for c in candidates if c and c.lower() != 'sans-serif']
                # 清空旧的字体栈
                _rs.clear_font_stack()
                # 注册所有字体
                for family in candidates:
                    path = resolve_font_path(family)
                    if path is None:
                        import os
                        if os.path.isfile(family):
                            path = family
                    if path is not None:
                        try:
                            _rs.register_sans_serif_font(path, family)
                        except Exception:
                            pass
            except Exception:
                # 注册失败不影响 rcParams 写入
                pass


# 全局单例
rcParams = RcParams()
# 原始默认配置的独立副本（供 rcParams.reset() 等恢复操作使用）。
# _DEFAULT_RC 的值仅含 list 与不可变标量，逐项复制 list 即可得到与 rcParams
# 互不影响的快照，因此不依赖 copy 模块。dict.__setitem__ 直写以跳过字体钩子。
rcParamsOrig = RcParams()
for _k, _v in rcParams.items():
    dict.__setitem__(rcParamsOrig, _k, list(_v) if isinstance(_v, list) else _v)
