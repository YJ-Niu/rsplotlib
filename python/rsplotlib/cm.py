"""rsplotlib.cm - Colormap 对象与 ScalarMappable（matplotlib.cm 兼容子集）

颜色数据由 Rust 的 colormap_color/colormap_hex 查表提供（src/core/colormap.rs：
60+ 连续/发散/分类色图及 _r 反转变体）；本模块提供 matplotlib 兼容的对象语义：
Colormap.__call__/.colors/.resampled/.name，以及 ScalarMappable.to_rgba
（修复原恒返黑色的空实现，2026-12-05 quick win 10）。
"""

from . import rsplotlib as _rs

# 与 src/core/colormap.rs 的具名 match 臂保持同步（含 viridis 与 _r 反转变体）
_CMAP_BASE_NAMES = (
    'viridis', 'gray', 'grey', 'gist_gray', 'gist_yarg', 'binary', 'Greys', 'hot',
    'afmhot', 'gist_heat', 'plasma', 'inferno', 'magma', 'cividis', 'cool', 'spring',
    'summer', 'autumn', 'winter', 'jet', 'rainbow', 'gist_rainbow', 'hsv', 'bwr',
    'seismic', 'coolwarm', 'RdBu', 'RdYlBu', 'RdYlGn', 'RdGy', 'PuOr', 'BrBG', 'PiYG',
    'PRGn', 'bone', 'copper', 'pink', 'Blues', 'Greens', 'Reds', 'Oranges', 'Purples',
    'Spectral', 'terrain', 'ocean', 'twilight', 'twilight_shifted', 'cubehelix',
    'gist_earth', 'nipy_spectral',
    # 分类色图（D5，2026-12-05）
    'tab10', 'tab20', 'tab20b', 'tab20c', 'Set1', 'Set2', 'Set3', 'Paired',
    'Pastel1', 'Pastel2', 'Dark2', 'Accent', 'okabe_ito',
)

#: 全部已注册 colormap 名称（含 _r 反转变体）；供 plt.get_cmap 校验/告警
KNOWN_CMAPS = _CMAP_BASE_NAMES + tuple(n + '_r' for n in _CMAP_BASE_NAMES)


def _hex_to_rgba(h):
    """'#rrggbb' → (r, g, b, a) 浮点元组（0-1）。"""
    h = h.lstrip('#')
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
        1.0,
    )


class Colormap:
    """Colormap 对象（matplotlib.colors.Colormap 兼容子集）。

    Args:
        name: 色图名（见 KNOWN_CMAPS）
        N: .colors 采样的离散级数（默认 256，与 mpl 一致）
    """

    def __init__(self, name, N=256):
        self.name = str(name)
        self.N = int(N)

    def __call__(self, t):
        """t: [0,1] 标量或序列 → RGBA 浮点元组（标量）或列表（序列）。"""
        scalar = not isinstance(t, (list, tuple))
        vals = [float(t)] if scalar else [float(x) for x in t]
        vals = [max(0.0, min(1.0, v)) for v in vals]
        hexes = _rs.colormap_hex(vals, self.name, 0.0, 1.0)
        out = [_hex_to_rgba(h) for h in hexes]
        return out[0] if scalar else out

    @property
    def colors(self):
        """N 个 RGBA 颜色的列表（均匀采样整个色图）。"""
        return [self(i / max(self.N - 1, 1)) for i in range(self.N)]

    def resampled(self, N):
        """返回重采样到 N 级的新 Colormap（mpl 兼容）。"""
        return Colormap(self.name, N)

    def __repr__(self):
        return f'{type(self).__name__}({self.name!r}, N={self.N})'


class ScalarMappable:
    """标量可映射对象基类（兼容子集）：设置 clim 后可 to_rgba。

    修复原恒返黑色的空实现（2026-12-05）：to_rgba 按 vmin/vmax（或数据
    min/max）归一后经 Colormap 查色。
    """

    def __init__(self, cmap=None, norm=None):
        self.cmap = cmap if isinstance(cmap, Colormap) else Colormap(cmap or 'viridis')
        self.norm = norm
        self.vmin = None
        self.vmax = None

    def set_clim(self, vmin=None, vmax=None):
        """设置色标范围（mpl 兼容）。"""
        if vmin is not None:
            self.vmin = float(vmin)
        if vmax is not None:
            self.vmax = float(vmax)

    def to_rgba(self, values):
        """数值序列 → RGBA 元组列表（经 cmap 归一查色）。"""
        if not isinstance(values, (list, tuple)):
            values = [values]
        vals = [float(v) for v in values]
        if not vals:
            return []
        lo = self.vmin if self.vmin is not None else min(vals)
        hi = self.vmax if self.vmax is not None else max(vals)
        rng = (hi - lo) or 1.0
        return [tuple(self.cmap(max(0.0, min(1.0, (v - lo) / rng)))) for v in vals]