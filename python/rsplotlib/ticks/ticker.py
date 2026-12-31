"""rsplotlib.ticker - Matplotlib ticker 兼容接口

提供刻度定位器和格式化器类。
底层实现已迁移至 Rust 层，此模块为保持完整 Python 接口的薄包装层。
"""

from .. import rsplotlib as _rs


class Tick:
    """刻度对象"""

    def __init__(self, loc, label=''):
        self.loc = loc
        self.label = label


# ==================== 定位器 ====================

class Locator:
    """刻度定位器基类"""

    def tick_values(self, vmin, vmax):
        raise NotImplementedError

    def __call__(self):
        return []


class MultipleLocator(Locator):
    """倍数定位器 - 刻度位置是基数的整数倍

    底层实现: Rust MultipleLocator

    Args:
        base: 刻度间距
    """

    def __init__(self, base=1.0):
        self.base = base
        self._impl = _rs.MultipleLocator(base)

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)

    def __repr__(self):
        return f'MultipleLocator(base={self.base})'


class MaxNLocator(Locator):
    """最大数量定位器 - 最多 nbins+1 个刻度

    底层实现: Rust MaxNLocator

    Args:
        nbins: 最大区间数 (默认: 10)
        integer: 是否只使用整数 (默认: False)
    """

    def __init__(self, nbins=10, integer=False):
        self.nbins = nbins
        self.integer = integer
        self._impl = _rs.MaxNLocator(nbins, integer)

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)

    def __repr__(self):
        return f'MaxNLocator(nbins={self.nbins}, integer={self.integer})'


class AutoLocator(Locator):
    """自动定位器（mpl AutoLocator 语义，2026-12-19 对齐）

    mpl 3.x AutoLocator（独立于 MaxNLocator——此前误继承 MaxNLocator(nbins=10)
    + step_by(2) 稀释，语义不同）：
    - nbins=9（目标区间数）
    - steps=[1, 2, 2.5, 5, 10] × 10^k（此前 Rust nice_step 缺 2.5 档——
      [-1.1,1.1] 取 0.5 而 mpl 取 0.25 的根因之一）
    - 刻度锚定 0（k×step 序列）且**允许越界**（mpl 行为——渲染/布局消费点
      已有界内过滤）；此前 floor 锚 + step_by(2) 稀释均不符
    """

    def __init__(self):
        self.nbins = 9

    def tick_values(self, vmin, vmax):
        if not (vmin < vmax):
            return [vmin]
        rng = vmax - vmin
        rough = rng / self.nbins
        import math
        mag = 10.0 ** math.floor(math.log10(rough))
        norm = rough / mag
        # mpl AutoLocator steps 边界（2.25/3.75/7.5 分档——与 Rust
        # axes_mesh::nice_ticks_with_intervals 一致）
        if norm < 1.5:
            step = mag
        elif norm < 2.25:
            step = 2.0 * mag
        elif norm < 3.75:
            step = 2.5 * mag
        elif norm < 7.5:
            step = 5.0 * mag
        else:
            step = 10.0 * mag
        # 锚定 0 + 越界保留（mpl：k 从 floor(vmin/step) 到 ceil(vmax/step)）
        k0 = math.floor(vmin / step)
        k1 = math.ceil(vmax / step)
        return [k * step for k in range(k0, k1 + 1)]


class AutoMinorLocator(Locator):
    """自动次要刻度定位器

    底层实现: Rust AutoMinorLocator

    Args:
        n: 每个主要间隔中的次要刻度数 (默认: 5)
    """

    def __init__(self, n=5):
        self.n = n
        self._impl = _rs.AutoMinorLocator(n)

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)

    def __repr__(self):
        return f'AutoMinorLocator(n={self.n})'


class FixedLocator(Locator):
    """固定位置定位器

    底层实现: Rust FixedLocator
    """

    def __init__(self, locs):
        self.locs = list(locs)
        self._impl = _rs.FixedLocator(list(locs))

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)


class LinearLocator(Locator):
    """线性定位器

    底层实现: Rust LinearLocator
    """

    def __init__(self, numticks=10):
        self.numticks = numticks
        self._impl = _rs.LinearLocator(numticks)

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)


class LogLocator(Locator):
    """对数定位器

    底层实现: Rust LogLocator
    """

    def __init__(self, base=10.0, numticks=10):
        self.base = base
        self.numticks = numticks
        self._impl = _rs.LogLocator(base, numticks)

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)


class IndexLocator(Locator):
    """索引定位器（tick-locator.py:64 实证 ticker.IndexLocator(base=0.5, offset=0.25）。

    mpl IndexLocator 语义：在 [vmin, vmax] 区间内按 base 步长生成刻度，
    整体偏移 offset——tick_values = offset + k*base（k 为整数，覆盖区间）。
    纯 Python 实现（Rust 无对应定位器——子集：数值列表返回）。
    """

    def __init__(self, base=1.0, offset=0.0):
        self.base = float(base)
        self.offset = float(offset)

    def tick_values(self, vmin, vmax):
        import math as _math
        if self.base <= 0:
            return []
        # 区间内索引范围：k 满足 vmin <= offset + k*base <= vmax
        k_min = _math.ceil((vmin - self.offset) / self.base)
        k_max = _math.floor((vmax - self.offset) / self.base)
        if k_max < k_min:
            return []
        return [self.offset + k * self.base
                for k in range(int(k_min), int(k_max) + 1)]


class NullLocator(Locator):
    """空定位器 - 不显示刻度

    底层实现: Rust NullLocator
    """

    def __init__(self):
        self._impl = _rs.NullLocator()

    def tick_values(self, vmin, vmax):
        return self._impl.tick_values(vmin, vmax)


# ==================== 格式化器 ====================

class Formatter:
    """刻度格式化器基类"""

    def format_ticks(self, values):
        return [self(val) for val in values]

    def __call__(self, value):
        return str(value)


class NullFormatter(Formatter):
    """不显示标签

    底层实现: Rust NullFormatter
    """

    def __init__(self):
        self._impl = _rs.NullFormatter()

    def __call__(self, value):
        return self._impl.__call__(value)


class FixedFormatter(Formatter):
    """固定标签格式化器

    底层实现: Rust FixedFormatter
    """

    def __init__(self, seq):
        self.seq = list(seq)
        self._impl = _rs.FixedFormatter([str(s) for s in seq])

    def __call__(self, value):
        return self._impl.__call__(value)


class FormatStrFormatter(Formatter):
    """格式化字符串

    底层实现: Rust FormatStrFormatter
    """

    def __init__(self, fmt):
        self.fmt = fmt
        self._impl = _rs.FormatStrFormatter(fmt)

    def __call__(self, value):
        return self._impl.__call__(value)


class ScalarFormatter(Formatter):
    """标量格式化器

    底层实现: Rust ScalarFormatter
    """

    def __init__(self, useMathText=None, useOffset=None, useLocale=None,
                 useUnits=None, sciling=None, scalar格式化=None, **kwargs):
        # mpl ScalarFormatter kwargs 吸收（tick-formatter.py:86 实证
        # useMathText=True——Rust ScalarFormatter 无形参；子集：记录属性，
        # 渲染端格式化行为不变）。其余 mpl 键（useOffset/useLocale/useUnits/
        # sciling 等）同通道吸收。
        self.useMathText = bool(useMathText) if useMathText is not None else False
        self.useOffset = useOffset
        self.useLocale = useLocale
        self.useUnits = useUnits
        self.sciling = sciling
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"ScalarFormatter: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        self._impl = _rs.ScalarFormatter()

    def __call__(self, value):
        return self._impl.__call__(value)


class LogFormatterSciNotation(Formatter):
    """科学计数法格式化器

    底层实现: Rust LogFormatterSciNotation
    """

    def __init__(self):
        self._impl = _rs.LogFormatterSciNotation()

    def __call__(self, value):
        return self._impl.__call__(value)


class FuncFormatter(Formatter):
    """函数格式化器

    底层实现: Rust FuncFormatter
    """

    def __init__(self, func):
        self.func = func
        self._impl = _rs.FuncFormatter(func)

    def __call__(self, value):
        return self._impl.__call__(value)


class StrMethodFormatter(Formatter):
    """字符串方法格式化器

    底层实现: Rust StrMethodFormatter
    """

    def __init__(self, fmt):
        self.fmt = fmt
        self._impl = _rs.StrMethodFormatter(fmt)

    def __call__(self, value):
        return self._impl.__call__(value)


# ==================== 2026-12-05 批次 2 补齐的纯 Python 格式化器/定位器 ====================
# 说明：审计报告曾列 SingleIntervalTicker/SingleIntervalLocator/LogTicker，经与
# matplotlib-main 核对，mpl.ticker 中并不存在这三个类（任务口误，已从报告清单
# 移除）；以下三个类在 mpl 中均有真实对应（ticker.py:1617/1404/2676），按纯
# Python 实现，遵循 tick_values/format_ticks 反射协议（渲染端自动回调，无需改 Rust）。

import math


class PercentFormatter(Formatter):
    """百分比格式化器（mpl ticker.PercentFormatter 兼容子集，2026-12-05）。

    按 x / xmax * 100 把数据值转换为百分比：xmax=100 时数据已是百分比刻度，
    xmax=1.0 时数据为 0-1 区间。

    Args:
        xmax: 对应 100% 的数据值（默认 100）
        decimals: 小数位数；None 时固定 2 位（mpl 会按轴显示范围自适应，
            rsplotlib 的格式化器未绑定轴，见 format_pct）
        symbol: 附加到标签的百分号（默认 '%'；None/'' 表示无符号）
        is_latex: 仅接受，本子集实现不生效
    """

    def __init__(self, xmax=100, decimals=None, symbol='%', is_latex=False):
        self.xmax = float(xmax)
        self.decimals = decimals
        self.symbol = symbol
        self.is_latex = is_latex

    def convert_to_pct(self, x):
        """数据值 → 百分比数值（x / xmax * 100）。"""
        return float(x) / self.xmax * 100.0

    def format_pct(self, x, display_range=None):
        """格式化为百分比字符串；display_range 为轴显示范围（decimals=None 时自适应精度用）。"""
        pct = self.convert_to_pct(x)
        if self.decimals is not None:
            decimals = self.decimals
        elif display_range:
            scaled = display_range / self.xmax * 100.0
            if scaled <= 0:
                decimals = 0
            else:
                # mpl 自适应规则（mpl ticker.py:1685-1699）
                decimals = math.ceil(2.0 - math.log10(2.0 * scaled))
                decimals = max(0, min(5, decimals))
        else:
            # 子集回退：mpl 按轴范围自适应，rsplotlib 格式化器未绑定轴
            decimals = 2
        s = f'{pct:.{decimals}f}'
        if self.symbol:
            s += self.symbol
        return s

    def __call__(self, value, pos=None):
        return self.format_pct(value)


class EngFormatter(Formatter):
    """工程计数法格式化器（mpl ticker.EngFormatter 兼容子集，2026-12-05）。

    用 SI 工程前缀表示 1000 的幂次（如 10 MHz 而非 1e7；sep 位于数值与前缀
    之间，前缀与单位直接连接——与 mpl 行为一致）。mpl 版继承
    ScalarFormatter，本子集继承 rsplotlib 的 Formatter。

    Args:
        unit: 单位符号（默认 ''，如 'Hz'）
        places: 小数位数（默认 None → '%g' 最多 6 位有效数字，mpl 兼容）
        sep: 数值与前缀间的分隔符（默认 ' '，如 '10 MHz'）
    """

    # SI 工程前缀（与 mpl ticker.EngFormatter.ENG_PREFIXES 一致）
    ENG_PREFIXES = {
        -30: 'q', -27: 'r', -24: 'y', -21: 'z', -18: 'a', -15: 'f', -12: 'p',
        -9: 'n', -6: '\N{MICRO SIGN}', -3: 'm', 0: '', 3: 'k', 6: 'M', 9: 'G',
        12: 'T', 15: 'P', 18: 'E', 21: 'Z', 24: 'Y', 27: 'R', 30: 'Q',
    }

    def __init__(self, unit='', places=None, sep=' '):
        self.unit = unit or ''
        self.places = places
        self.sep = sep

    def __call__(self, value, pos=None):
        v = float(value)
        if v == 0.0:
            return f'0{self.unit}'
        exp = math.floor(math.log10(abs(v)))
        exp3 = 3 * (exp // 3)  # 对齐到 3 的倍数（Python 地板除法对负数正确）
        mant = v / (10.0 ** exp3)
        prefix = self.ENG_PREFIXES.get(exp3, f'1e{exp3}')
        mant_str = f'{mant:g}' if self.places is None else f'{mant:.{self.places}f}'
        return f'{mant_str}{self.sep}{prefix}{self.unit}'


class SymmetricalLogLocator(Locator):
    """对称对数定位器（mpl ticker.SymmetricalLogLocator 兼容子集，2026-12-05）。

    刻度布点：±linthresh 内线性间隔，阈值外按 linthresh·base^k 量级布点。

    .. warning:: rsplotlib 尚未实现 symlog 轴尺度（审计报告 P0-14：
        xscale('symlog') 当前静默按线性渲染）；本定位器的刻度值按 symlog
        语义计算，与其他功能配合使用时需注意。

    Args:
        transform: 仅接受不生效（rsplotlib 无 transform 对象模型）
        subs: 仅接受不生效（不支持次刻度细分）
        linthresh: 线性区半宽（默认 1.0）
        base: 对数基（默认 10.0）
    """

    def __init__(self, transform=None, subs=None, linthresh=None, base=None):
        self.transform = transform
        self.subs = subs
        self.linthresh = 1.0 if linthresh is None else float(linthresh)
        self.base = 10.0 if base is None else float(base)

    def tick_values(self, vmin, vmax):
        lt = self.linthresh
        base = self.base
        if base <= 1 or lt <= 0:
            return []
        ticks = []
        # 线性区：复用 Rust MaxNLocator 取 nice 刻度
        lo_lin = max(vmin, -lt)
        hi_lin = min(vmax, lt)
        if lo_lin < hi_lin:
            try:
                ticks.extend(_rs.MaxNLocator(4).tick_values(lo_lin, hi_lin))
            except Exception:
                pass
            if vmin <= 0.0 <= vmax:
                ticks.append(0.0)
        elif vmin <= 0.0 <= vmax:
            ticks.append(0.0)
        # 对数区：阈值之外的量级刻度
        a_lo = min(abs(vmin), abs(vmax))
        a_hi = max(abs(vmin), abs(vmax))
        if a_hi > lt:
            if vmin <= 0.0 <= vmax:
                k_lo = 0
            else:
                k_lo = max(0, math.floor(math.log(max(a_lo, lt) / lt, base)))
            k_hi = math.ceil(math.log(a_hi / lt, base))
            for k in range(int(k_lo), int(k_hi) + 1):
                mag = lt * (base ** k)
                for t in (mag, -mag):
                    if vmin <= t <= vmax:
                        ticks.append(t)
        return sorted(set(ticks))


# ==================== 便捷函数 ====================

def auto_locator():
    """创建自动定位器（mpl AutoLocator 语义——nbins=9 + 2.5 步长档）"""
    return AutoLocator()
