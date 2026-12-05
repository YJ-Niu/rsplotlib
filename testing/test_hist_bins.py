"""#19 回归：hist 字符串 bins 策略（numpy.histogram_bin_edges 对齐纯 Python 子集）。

此前 bins='auto' 等字符串走 int(bins) 必崩；现在 auto/sturges/fd/scott 经
_hist_string_bins 纯函数计算边界后下沉 Rust；其余 numpy 策略（doane/rice/
sqrt/stone）显式 ValueError——不静默错误分箱。
"""

import pytest

import rsplotlib.pyplot as plt
from rsplotlib.pyplot import _hist_string_bins


def test_hist_string_bins_counts():
    data = [i * 0.1 for i in range(100)]  # 0..9.9，n=100
    # sturges: ceil(log2(100)) + 1 = 7 + 1 = 8 bins → 9 条边界
    edges = _hist_string_bins('sturges', data)
    assert len(edges) == 9
    assert edges[0] == pytest.approx(0.0)
    assert edges[-1] == pytest.approx(9.9)
    # auto = max(sturges, fd)：边界数 >= sturges
    assert len(_hist_string_bins('auto', data)) >= len(edges)
    # scott：width = 3.49·σ·n^(-1/3)（均匀数据 σ≈2.9 → 约 5 bins）
    assert len(_hist_string_bins('scott', data)) >= 2
    # 显式 range 优先
    ranged = _hist_string_bins('sturges', data, range_=(0.0, 20.0))
    assert ranged[-1] == pytest.approx(20.0)


def test_hist_bins_strategies_render(tmp_path):
    data = [i * 0.1 for i in range(200)]
    for strategy in ('auto', 'sturges', 'fd', 'scott'):
        fig, ax = plt.subplots()
        plt.hist(data, bins=strategy)
        out = tmp_path / f"hist_{strategy}.png"
        fig.savefig(str(out), dpi=60)
        assert out.stat().st_size > 0


def test_hist_bins_unsupported_strategy_raises():
    with pytest.raises(ValueError):
        plt.hist([1.0, 2.0, 3.0], bins='doane')
    with pytest.raises(ValueError):
        _hist_string_bins('rice', [1.0, 2.0])


def test_hist_bins_constant_data():
    # 常量数据：单 bin 兜底（[4.5, 5.5]），渲染链路不崩
    assert _hist_string_bins('auto', [5.0] * 50) == [4.5, 5.5]
    fig, ax = plt.subplots()
    plt.hist([5.0] * 50, bins='auto')
    assert True


def test_hist_bins_empty_raises():
    with pytest.raises(ValueError):
        _hist_string_bins('auto', [])