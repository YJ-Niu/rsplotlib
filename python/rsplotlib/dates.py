"""rsplotlib.dates - Matplotlib dates 兼容接口 (子集)。

提供日期刻度格式化器 ConciseDateFormatter，兼容 matplotlib.dates 的常用 API。
日期数值沿用 matplotlib 约定：浮点数表示自 1970-01-01 (UTC) 起的天数。
"""

import datetime as _datetime

from .ticks.ticker import Formatter

# matplotlib 自 3.3 起默认纪元为 1970-01-01
_EPOCH = _datetime.datetime(1970, 1, 1)


def num2date(x):
    """将 matplotlib 日期数值 (自纪元起的天数) 转为 datetime。"""
    return _EPOCH + _datetime.timedelta(days=float(x))


class ConciseDateFormatter(Formatter):
    """紧凑日期格式化器，兼容 matplotlib.dates.ConciseDateFormatter。

    根据刻度跨度自动选择合适的日期/时间粒度，尽量少地重复上层信息
    (年/月/日)，产出简洁的刻度标签。

    Args:
        locator: 关联的刻度定位器 (与 matplotlib 一致，可选用于确定跨度)。
        tz, formats, offset_formats, zero_formats, show_offset, usetex:
            为兼容 matplotlib 签名而接受，当前实现下部分参数不生效。
    """

    def __init__(self, locator=None, tz=None, formats=None,
                 offset_formats=None, zero_formats=None, show_offset=True,
                 *, usetex=None):
        self._locator = locator
        self._tz = tz
        self.formats = formats
        self.zero_formats = zero_formats
        self.offset_formats = offset_formats
        self.show_offset = show_offset
        self._usetex = usetex
        self.offset_string = ''

    def _to_datetime(self, value):
        if isinstance(value, _datetime.datetime):
            return value
        if isinstance(value, _datetime.date):
            return _datetime.datetime(value.year, value.month, value.day)
        if isinstance(value, str):
            return None
        return num2date(value)

    def _choose_scale(self, values):
        """根据刻度跨度选择格式粒度。返回 strftime 模式。"""
        dts = [self._to_datetime(v) for v in values]
        dts = [d for d in dts if d is not None]
        if len(dts) < 2:
            return '%b %d'
        span = max(dts) - min(dts)
        secs = abs(span.total_seconds())
        if secs > 365 * 24 * 3600:
            return '%Y'
        if secs > 30 * 24 * 3600:
            return '%Y-%m'
        if secs > 24 * 3600:
            return '%b %d'
        if secs > 3600:
            return '%H:%M'
        return '%H:%M:%S'

    def format_ticks(self, values):
        fmt = self._choose_scale(values)
        return [self._format_one(v, fmt) for v in values]

    def _format_one(self, value, fmt):
        dt = self._to_datetime(value)
        if dt is None:
            return str(value)
        return dt.strftime(fmt)

    def __call__(self, value, pos=None):
        return self._format_one(value, '%b %d')

    def __repr__(self):
        return 'ConciseDateFormatter()'


# ==================== 2026-12-05 批次 2 补齐：日期数值转换与定位器（quick win 9） ====================
# 日期数值约定与本文件既有部分一致：自 1970-01-01 (UTC) 起的浮点天数
# （matplotlib 约定，_maybe_dates_to_num 同基准）。
# 定位器协议与 ticks.ticker.Locator 一致：tick_values(vmin, vmax) → 刻度值列表，
# Rust 渲染端反射自动调用，无需额外注册。

def date2num(d):
    """将 datetime/date 转为 matplotlib 日期数值（自纪元起天数）；num2date 的逆变换。"""
    if isinstance(d, _datetime.datetime):
        dt = d
    elif isinstance(d, _datetime.date):
        dt = _datetime.datetime(d.year, d.month, d.day)
    else:
        raise TypeError(f"date2num expects datetime/date, got {type(d).__name__}")
    return (dt - _EPOCH).total_seconds() / 86400.0


class DateLocator:
    """日期定位器基类（协议与 ticks.ticker.Locator 一致）。"""

    def tick_values(self, vmin, vmax):
        raise NotImplementedError


def _align_to_step(d0, step_seconds):
    """不早于 d0 且对齐到 step 整数倍（相对纪元）的第一个刻度时刻。"""
    import math
    secs = (d0 - _EPOCH).total_seconds()
    k = math.ceil(secs / step_seconds - 1e-9)
    return _EPOCH + _datetime.timedelta(seconds=k * step_seconds)


class _IntervalDateLocator(DateLocator):
    """固定步长日期定位器基类（Day/Hour/Minute/Second/Weekday 族）。"""

    step_seconds = 86400.0

    def tick_values(self, vmin, vmax):
        d0, d1 = num2date(vmin), num2date(vmax)
        if d1 < d0:
            d0, d1 = d1, d0
        out = []
        dt = _align_to_step(d0, self.step_seconds)
        step = _datetime.timedelta(seconds=self.step_seconds)
        guard = 0
        while dt <= d1 and guard < 100000:  # 防御病态步长/跨度组合
            if self._accept(dt):
                out.append(date2num(dt))
            dt += step
            guard += 1
        return out

    def _accept(self, dt):
        return True


class DayLocator(_IntervalDateLocator):
    """日定位器：每 interval 天一个刻度。"""

    def __init__(self, interval=1):
        self.interval = max(1, int(interval))
        self.step_seconds = 86400.0 * self.interval


class HourLocator(_IntervalDateLocator):
    """小时定位器：每 interval 小时一个刻度。"""

    def __init__(self, interval=1):
        self.interval = max(1, int(interval))
        self.step_seconds = 3600.0 * self.interval


class MinuteLocator(_IntervalDateLocator):
    """分钟定位器：每 interval 分钟一个刻度。"""

    def __init__(self, interval=1):
        self.interval = max(1, int(interval))
        self.step_seconds = 60.0 * self.interval


class SecondLocator(_IntervalDateLocator):
    """秒定位器：每 interval 秒一个刻度。"""

    def __init__(self, interval=1):
        self.interval = max(1, int(interval))
        self.step_seconds = float(self.interval)


class WeekdayLocator(_IntervalDateLocator):
    """星期定位器：按星期几筛选刻度（0=周一 … 6=周日）。

    Args:
        byweekday: 星期集合或单个值；None 表示所有星期几（等价 DayLocator）
        interval: 每 interval 个匹配日取一个刻度
    """

    def __init__(self, byweekday=None, interval=1):
        self.interval = max(1, int(interval))
        self.step_seconds = 86400.0
        if byweekday is None:
            self.byweekday = None
        elif isinstance(byweekday, (list, tuple, set, frozenset)):
            self.byweekday = {int(w) % 7 for w in byweekday}
        else:
            self.byweekday = {int(byweekday) % 7}

    def _accept(self, dt):
        return self.byweekday is None or dt.weekday() in self.byweekday

    def tick_values(self, vmin, vmax):
        base = super().tick_values(vmin, vmax)
        return base[::self.interval] if self.interval > 1 else base


class YearLocator(DateLocator):
    """年定位器：每年在 month/day（默认 1 月 1 日）布一个刻度。"""

    def __init__(self, month=1, day=1):
        self.month = int(month)
        self.day = int(day)

    def tick_values(self, vmin, vmax):
        d0, d1 = num2date(vmin), num2date(vmax)
        out = []
        year = d0.year - 1
        while year <= d1.year + 1:
            try:
                dt = _datetime.datetime(year, self.month, self.day)
            except ValueError:
                year += 1  # 例如非闰年的 2 月 29
                continue
            if d0 <= dt <= d1:
                out.append(date2num(dt))
            year += 1
        return out


class MonthLocator(DateLocator):
    """月定位器：每 interval 个月的 1 号布一个刻度（默认逐月）。"""

    def __init__(self, interval=1):
        self.interval = max(1, int(interval))

    def tick_values(self, vmin, vmax):
        d0, d1 = num2date(vmin), num2date(vmax)
        out = []
        y, m = d0.year, d0.month
        # 对齐到不早于 d0 的月首
        while True:
            dt = _datetime.datetime(y, m, 1)
            if dt >= d0:
                break
            m += self.interval
            y += (m - 1) // 12
            m = (m - 1) % 12 + 1
        while dt <= d1:
            out.append(date2num(dt))
            m += self.interval
            y += (m - 1) // 12
            m = (m - 1) % 12 + 1
            dt = _datetime.datetime(y, m, 1)
        return out


class AutoDateLocator(DateLocator):
    """自动日期定位器（简化子集）：按时间跨度选择粒度。

    跨度 > 1 年 → Year；> 60 天 → Month；> 2 天 → Day；> 2 小时 → Hour；
    > 2 分钟 → Minute；否则 Second。（mpl 的 AutoDateLocator 粒度规则更细，
    此为实现常用子集）
    """

    def tick_values(self, vmin, vmax):
        span = abs(float(vmax) - float(vmin))  # 单位：天
        if span > 365:
            inner = YearLocator()
        elif span > 60:
            inner = MonthLocator()
        elif span > 2:
            inner = DayLocator()
        elif span > 2 / 24:
            inner = HourLocator()
        elif span > 2 / 1440:
            inner = MinuteLocator()
        else:
            inner = SecondLocator()
        return inner.tick_values(vmin, vmax)
