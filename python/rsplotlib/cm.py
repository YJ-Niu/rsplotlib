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


class _RgbaRows(list):
    """RGBA 行列表 + ndarray 双模索引（2026-12-31 三消费面兼容）。

    mpl Colormap.__call__ 序列输入返回 ndarray；rs_test 内部测试套件按
    list-of-lists 消费（testing/test_python_batch2.py:211-213 seq[1] ==
    pytest.approx((r,g,b,a)——元素为纯 tuple，list 子类直接命中）；rs_test
    脚本（bunny.py:117 / bunny-8:83 / bunnies.py:91）又需 colors[I, :]
    元组索引（list 无此语义 → "tuple indices must be integers"）。
    关键实现事实：Python 特殊方法（__getitem__ 等）在**类型**上解析，
    __getattr__ 实例钩子无法拦截 a[I, :] 语法——必须显式覆写
    __getitem__：普通 int/slice key 走 list 语义（基类方法），其余
    （ndarray/元组/list 花式索引）经惰性 rsarray 视图转发（(N,4)
    索引结果语义与 mpl ndarray 一致）。
    """

    def __getitem__(self, key):
        if isinstance(key, (int, slice)):
            return list.__getitem__(self, key)
        try:
            import rsarray as _ra
            view = _ra.array(list(self))
            # bool ndarray 掩码 key 先转 Python bool list（sphere.py:255 实证
            # facecolor[front]——front 为 glm.frontback 的 Z<0 比较结果
            # (8192,) bool ndarray：rsarray fancy 路径对 bool ndarray 在
            # (8192,4) 视图上触发 __index__ 劫持 TypeError。隔离复现
            # arr[front] 通过——差异在 _RgbaRows 视图路径。bool list 走
            # rsarray 既有 _bool_key Python 逐元素选择路径（已验证可用））
            # dtype 检测用 str()（sphere 实证：front.dtype 为 DType 对象，
            # 其 __name__ 为 'DType' 且非 str——getattr(__name__) 取不到
            # 'bool'；str(DType) 正确返回 'bool'）。bool 掩码转 Python
            # bool list 走 rsarray 既有 _bool_key 逐元素选择路径。
            _kd = getattr(key, 'dtype', None)
            try:
                _kd_s = str(_kd) if _kd is not None else ''
            except Exception:
                _kd_s = ''
            if _kd_s in ('bool', 'bool_') and hasattr(key, 'tolist'):
                key = [bool(b) for b in key.tolist()]
            return view[key]
        except Exception:
            return list.__getitem__(self, key)

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        try:
            import rsarray as _ra
            view = _ra.array(list(self))
        except Exception:
            raise AttributeError(name)
        attr = getattr(view, name, None)
        if attr is None:
            raise AttributeError(name)
        return attr

    def __getattribute__(self, name):
        try:
            return object.__getattribute__(self, name)
        except AttributeError:
            return object.__getattribute__(self, '__getattr__')(name)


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
        """t: [0,1] 标量或序列 → RGBA 浮点元组（标量）或 (N,4) ndarray（序列）。

        序列输入返回 ndarray（2026-12-31 修正——bunny.py:117 / bunny-8:83 /
        bunnies.py:91 实证 colors = get_cmap("magma")(zbuffer) 后 colors[I, :]
        元组索引消费：此前返回纯 list → tuple indices must be integers）。
        ndarray 化保持 .shape/.astype/列索引链式运算能力；标量路径仍返回
        RGBA 元组（mpl 同款语义）。"""
        # rsarray ndarray 等序列对象判定（2026-12-31 修正——bunny.py:113
        # 实证 get_cmap("magma")(zbuffer) 中 zbuffer 为 rsarray ndarray：
        # 此前 isinstance(t, (list, tuple)) 判 False → 走 scalar 分支 →
        # float(ndarray) 或 tuple 返回致 colors[I, :] 元组索引失败）。
        # 序列判定：list/tuple 或任意带 __len__+可迭代对象（ndarray/生成器
        # 消费面）；标量仅 int/float/complex（bool 视为非法输入交由 float()
        # 语义——与 mpl 一致）。
        if isinstance(t, (list, tuple)):
            scalar = False
        elif isinstance(t, (int, float, complex)) and not isinstance(t, bool):
            scalar = True
        elif hasattr(t, '__len__') or hasattr(t, '__array_interface__') \
                or hasattr(t, '_array'):
            scalar = False
        else:
            scalar = not hasattr(t, '__iter__')
        if not scalar and hasattr(t, 'tolist'):
            t = t.tolist()
        vals = [float(t)] if scalar else [float(x) for x in t]
        vals = [max(0.0, min(1.0, v)) for v in vals]
        hexes = _rs.colormap_hex(vals, self.name, 0.0, 1.0)
        out = [_hex_to_rgba(h) for h in hexes]
        if scalar:
            return out[0]
        # 序列路径返回 _RgbaRows（list 子类：tuple 相等比较/len/迭代 +
        # __getattr__ 惰性 ndarray 视图供 colors[I, :] 索引消费——
        # testing/test_python_batch2.py tuple 比较与 bunny 系列元组索引
        # 双消费面兼容；rsarray 缺席回退纯 list）
        return _RgbaRows(out)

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

    # ---- interactive-loupe.py:103 实证：image.set_extent([...]) ----
    def set_extent(self, extent=None):
        """记录显示范围（子集： imshow 数据坐标映射未接线渲染端）。"""
        if extent is not None:
            self._extent = tuple(float(v) for v in extent)
        return getattr(self, '_extent', None)

    def get_extent(self):
        return getattr(self, '_extent', None)

    def set_array(self, A):
        """设置映射数组（子集：记录）。"""
        self._array = A
        return None

    def get_array(self):
        return getattr(self, '_array', None)

    def set_cmap(self, cmap):
        """设置色图（Colormap 或名称字符串）。"""
        self.cmap = cmap if isinstance(cmap, Colormap) else Colormap(cmap or 'viridis')
        return None

    def get_cmap(self):
        return self.cmap

    def set_norm(self, norm):
        self.norm = norm
        return None

    def get_norm(self):
        return self.norm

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