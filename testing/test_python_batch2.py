"""Python 批次 2 回归测试（quick wins 6/7/8/9/10，2026-12-05）。

覆盖：PercentFormatter/EngFormatter/SymmetricalLogLocator、Path 常量与几何方法、
rcParams 扩表 + 未知键 KeyError + find/reset、date2num + 日期定位器族、
Colormap 对象/get_cmap/ScalarMappable.to_rgba 修复。
注：mpl 中不存在 SingleIntervalTicker/SingleIntervalLocator/LogTicker
（审计口误，未实现，见 docs/API_GAP_ANALYSIS.md 修正注记）。
"""

import datetime as _dt

import pytest

import rsplotlib.pyplot as plt
from rsplotlib.cm import KNOWN_CMAPS, Colormap, ScalarMappable
from rsplotlib.dates import (
    AutoDateLocator,
    DayLocator,
    HourLocator,
    MonthLocator,
    WeekdayLocator,
    YearLocator,
    date2num,
    num2date,
)
from rsplotlib.path import Path
from rsplotlib.ticks.ticker import (
    EngFormatter,
    PercentFormatter,
    SymmetricalLogLocator,
)
from rsplotlib.utils._rcparams import _DEFAULT_RC, rcParams


# ==================== ticker（quick win 6） ====================

def test_percent_formatter():
    f = PercentFormatter(xmax=1.0, decimals=1)
    assert f(0.1234) == '12.3%'
    assert f.format_ticks([0.5, 1.0]) == ['50.0%', '100.0%']
    # decimals=None 且未绑定轴 → 子集回退 2 位小数
    assert PercentFormatter(xmax=100)(50) == '50.00%'
    assert PercentFormatter(xmax=1.0, decimals=0)(0.3456) == '35%'
    assert PercentFormatter(xmax=1.0, decimals=0, symbol='')(0.3456) == '35'


def test_eng_formatter():
    assert EngFormatter()(1500) == '1.5 k'
    assert EngFormatter(sep='')(1500) == '1.5k'
    assert EngFormatter(unit='Hz')(1e7) == '10 MHz'  # sep 在数值与前缀间，前缀与单位连接（与 mpl 一致）
    assert EngFormatter()(0) == '0'
    assert EngFormatter(places=1)(1234) == '1.2 k'
    assert EngFormatter()(0.001) == '1 m'
    assert EngFormatter()(2_000_000) == '2 M'


def test_symmetrical_log_locator():
    loc = SymmetricalLogLocator(linthresh=1.0, base=10.0)
    ticks = loc.tick_values(-100, 100)
    assert 0.0 in ticks
    for want in (1.0, 10.0, 100.0):
        assert any(abs(t - want) < 1e-9 for t in ticks), f'缺 {want}'
        assert any(abs(t + want) < 1e-9 for t in ticks), f'缺 {-want}'


def test_ticker_render_smoke(tmp_path):
    # 端到端：formatter 反射链路（Rust 渲染端回调 format_ticks）
    fig, ax = plt.subplots()
    ax.plot([0, 0.5, 1], [0, 0.5, 1])
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=1.0, decimals=0))
    out = tmp_path / "pct.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


# ==================== Path（quick win 7） ====================

def test_path_constants_and_extents():
    assert (Path.STOP, Path.MOVETO, Path.LINETO, Path.CURVE3, Path.CURVE4,
            Path.CLOSEPOLY) == (0, 1, 2, 3, 4, 79)
    p = Path([(0, 0), (1, 2), (3, -1)],
             [Path.MOVETO, Path.LINETO, Path.LINETO])
    assert p.get_extents() == (0, -1, 3, 2)
    assert len(p) == 3


def test_path_interpolated_curve():
    # 二次 Bezier：起点 (0,0) 控制点 (0,1) 终点 (1,1) → 稠密化为 LINETO
    p = Path([(0, 0), (0, 1), (1, 1)],
             [Path.MOVETO, Path.CURVE3, Path.CURVE3])
    q = p.interpolated(steps=10)
    assert len(q.vertices) == 11  # 1 MOVETO + 10 采样点
    assert all(c == Path.LINETO for c in q.codes[1:])
    assert q.vertices[-1] == pytest.approx((1.0, 1.0))
    # B(0.5) = (1-t)²P0 + 2(1-t)t·P1 + t²·P2 = (0.25, 0.75)
    assert q.vertices[5] == pytest.approx((0.25, 0.75))


def test_path_to_polygons():
    p = Path([(0, 0), (1, 0), (1, 1)],
             [Path.MOVETO, Path.LINETO, Path.CLOSEPOLY])
    polys = p.to_polygons(fill=True)
    assert len(polys) == 1
    assert polys[0][0] == (0.0, 0.0)
    assert polys[0][-1] == (0.0, 0.0)  # 闭合回起点
    p2 = Path([(0, 0), (1, 0), (5, 5), (6, 5)],
              [Path.MOVETO, Path.LINETO, Path.MOVETO, Path.LINETO])
    assert len(p2.to_polygons(fill=False)) == 2


# ==================== rcParams 扩表（quick win 8） ====================

def test_rcparams_expanded_defaults():
    # 默认值取自 mpl rcsetup.py 的 _Param default（已核对，非臆造）
    assert rcParams['figure.figsize'] == [6.4, 4.8]
    assert rcParams['lines.linewidth'] == 1.5
    assert rcParams['lines.markersize'] == 6.0
    assert rcParams['lines.marker'] == 'None'
    assert rcParams['axes.grid'] is False
    assert rcParams['axes.edgecolor'] == 'black'
    assert rcParams['savefig.dpi'] == 'figure'
    assert rcParams['savefig.format'] == 'png'
    assert rcParams['text.color'] == 'black'
    assert len(_DEFAULT_RC) >= 18


def test_rcparams_unknown_key_raises():
    # mpl 兼容：未知键读写抛 KeyError（原实现静默返回 None）
    with pytest.raises(KeyError):
        rcParams['totally.unknown.key']
    with pytest.raises(KeyError):
        rcParams['lines.nonexistent'] = 1
    # dict.get 通道不受影响（与 mpl 一致）；find 返回键或 None
    assert rcParams.get('totally.unknown.key') is None
    assert rcParams.find('lines.linewidth') == 'lines.linewidth'
    assert rcParams.find('nope.nope') is None


def test_rcparams_set_and_reset():
    rcParams['lines.linewidth'] = 3.0
    assert rcParams['lines.linewidth'] == 3.0
    rcParams.reset()
    assert rcParams['lines.linewidth'] == 1.5
    # 字体钩子在 reset 后仍生效（恢复默认回退链）
    rcParams['font.sans-serif'] = ['DejaVu Sans']
    rcParams.reset()
    assert 'Helvetica' in rcParams['font.sans-serif']


# ==================== 日期（quick win 9） ====================

def test_date2num_roundtrip():
    d = _dt.datetime(2026, 12, 5, 12, 30)
    assert num2date(date2num(d)) == d
    assert date2num(_dt.datetime(1970, 1, 1)) == 0.0
    with pytest.raises(TypeError):
        date2num("2026-01-01")


def test_day_and_hour_locators():
    vmin = date2num(_dt.datetime(2026, 1, 1))
    vmax = date2num(_dt.datetime(2026, 1, 5, 12))
    ticks = DayLocator().tick_values(vmin, vmax)
    assert ticks[0] == date2num(_dt.datetime(2026, 1, 1))
    assert ticks[-1] == date2num(_dt.datetime(2026, 1, 5))
    assert len(ticks) == 5
    hours = HourLocator().tick_values(vmin, date2num(_dt.datetime(2026, 1, 1, 6)))
    assert len(hours) == 7


def test_month_year_locators():
    months = MonthLocator().tick_values(
        date2num(_dt.datetime(2026, 1, 15)), date2num(_dt.datetime(2026, 12, 20)))
    assert len(months) == 11  # 2月1日 .. 12月1日（1月1日早于起点）
    assert months[0] == date2num(_dt.datetime(2026, 2, 1))
    years = YearLocator().tick_values(
        date2num(_dt.datetime(2020, 6, 1)), date2num(_dt.datetime(2026, 6, 1)))
    assert years == [date2num(_dt.datetime(y, 1, 1)) for y in range(2021, 2027)]


def test_weekday_and_auto_locators():
    # 2026-01-05 为周一，2026-01-18 为周日
    assert _dt.datetime(2026, 1, 5).weekday() == 0
    vmin = date2num(_dt.datetime(2026, 1, 5))
    vmax = date2num(_dt.datetime(2026, 1, 18))
    assert len(WeekdayLocator(byweekday=0).tick_values(vmin, vmax)) == 2  # 周一 5/12
    assert len(WeekdayLocator().tick_values(vmin, vmax)) == 14
    # AutoDateLocator：跨度 > 1 年 → 年粒度
    auto = AutoDateLocator().tick_values(
        date2num(_dt.datetime(2020, 1, 1)), date2num(_dt.datetime(2026, 1, 1)))
    assert len(auto) >= 5


def test_date_locator_render_smoke(tmp_path):
    # 端到端：locator 反射链路（数值 x + MonthLocator）
    fig, ax = plt.subplots()
    xs = [date2num(_dt.datetime(2026, m, 1)) for m in range(1, 13)]
    ax.plot(xs, range(12))
    ax.set_xlim(xs[0], date2num(_dt.datetime(2026, 12, 31)))
    ax.xaxis.set_major_locator(MonthLocator())
    out = tmp_path / "dates.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


# ==================== Colormap 对象（quick win 10 + D5 告警） ====================

def test_colormap_object():
    cm10 = Colormap('tab10')
    assert cm10(0.0) == pytest.approx((31 / 255, 119 / 255, 180 / 255, 1.0))
    seq = cm10([0.0, 1.0])
    assert len(seq) == 2
    assert seq[1] == pytest.approx((23 / 255, 190 / 255, 207 / 255, 1.0))
    assert len(cm10.colors) == 256
    assert cm10.resampled(10).N == 10
    assert 'tab10' in KNOWN_CMAPS and 'tab10_r' in KNOWN_CMAPS


def test_get_cmap_returns_object_and_warns():
    cmap = plt.get_cmap('viridis')
    assert isinstance(cmap, Colormap)
    with pytest.warns(UserWarning):
        cmap = plt.get_cmap('definitely_not_a_cmap')
    assert cmap.name == 'viridis'  # 未知名 → 告警 + 回退 viridis


def test_scalar_mappable_to_rgba_fixed():
    # 原实现恒返黑色（空壳）——修复为真实查 colormap
    sm = ScalarMappable(cmap='Set1')
    rows = sm.to_rgba([0.0, 1.0])
    assert len(rows) == 2
    assert rows[0] != (0.0, 0.0, 0.0, 1.0)
    assert rows[0][0] == pytest.approx(228 / 255)  # Set1 首色 #e41a1c


def test_scatter_accepts_colormap_object(tmp_path):
    # get_cmap 返回对象后，渲染链路经 _cmap_name 归一仍可用
    fig, ax = plt.subplots()
    cmap = plt.get_cmap('tab10')
    ax.scatter([1, 2, 3], [1, 2, 3], c=[0.0, 0.5, 1.0], cmap=cmap)
    out = tmp_path / "cmap_obj.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0