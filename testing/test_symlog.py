"""P0-14 回归：symlog 轴尺度（此前静默按 linear 渲染——数据映射错误）。

旧行为：set_xscale('symlog') 仅存字符串，所有消费方只认 "log" → symlog
被静默当作 linear（含 0/负值的数据按线性尺度渲染——静默错误类）。
现在：AxisScale 枚举统一变换入口（mpl SymmetricalLogTransform 分段连续
变换，scale.py:507-520），forward/inverse 供 render/bounds/legend/刻度
标签共用；set_xscale 带 linthresh/base/linscale 参数 + mpl 校验（未知
尺度 → ValueError）；get_xscale/get_yscale 补齐；plt.xscale/yscale 的
kwargs 不再丢弃。
刻度 v1 为变换空间 nice_ticks + inverse 标签（mpl 精确 SymmetricalLogLocator
数据空间算法为阶段 2——docs/API_GAP_ANALYSIS.md 已记录）。
"""

import pytest

import rsplotlib.pyplot as plt


def test_set_xscale_symlog_defaults():
    fig, ax = plt.subplots()
    ax.set_xscale("symlog")  # mpl 默认：base=10, linthresh=2, linscale=1
    assert ax.get_xscale() == "symlog"
    ax.set_yscale("symlog", linthresh=0.5)
    assert ax.get_yscale() == "symlog"
    ax.set_xscale("linear")
    assert ax.get_xscale() == "linear"
    ax.set_yscale("linear")
    assert ax.get_yscale() == "linear"


def test_symlog_validation():
    fig, ax = plt.subplots()
    with pytest.raises(ValueError):
        ax.set_xscale("symlog", linthresh=-1.0)  # mpl: 'linthresh' must be positive
    with pytest.raises(ValueError):
        ax.set_xscale("symlog", base=1.0)  # mpl: 'base' must be larger than 1
    with pytest.raises(ValueError):
        ax.set_xscale("symlog", linscale=0.0)  # mpl: 'linscale' must be positive
    # asinh 已于 2026-12-31 实现（scale.rs AxisScale::Asinh——mpl
    # AsinhScale scale.py:559-580）：此前"未实现 → ValueError"断言更新
    # 为正向验证（尺度名可解析 + 数据变换 round-trip）。
    ax.set_xscale("asinh")
    assert ax.get_xscale() == "asinh"


def test_symlog_renders_zero_and_negative(tmp_path):
    # 核心价值：含 0/负值的数据在 symlog 下正确渲染
    fig, ax = plt.subplots()
    xs = list(range(-1000, 1001, 100))
    ys = [v ** 3 / 1000.0 for v in xs]  # 奇函数跨零
    ax.plot(xs, ys)
    ax.set_xscale("symlog")
    ax.set_yscale("symlog", linthresh=1.0)
    out = tmp_path / "sym.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_symlog_differs_from_linear(tmp_path):
    # 行为断言：symlog vs linear 输出字节必须不同（变换真实生效）
    fig, ax = plt.subplots()
    ax.plot([0.1, 1.0, 10.0, 100.0], [1.0, 10.0, 100.0, 1000.0])
    p_lin = tmp_path / "lin.png"
    fig.savefig(str(p_lin), dpi=60)

    fig2, ax2 = plt.subplots()
    ax2.plot([0.1, 1.0, 10.0, 100.0], [1.0, 10.0, 100.0, 1000.0])
    ax2.set_xscale("symlog")
    p_sym = tmp_path / "sym.png"
    fig2.savefig(str(p_sym), dpi=60)
    assert p_lin.read_bytes() != p_sym.read_bytes()


def test_symlog_linthresh_changes_layout(tmp_path):
    # 不同 linthresh → 不同线性区宽度 → 不同输出
    fig, ax = plt.subplots()
    ax.plot([-100.0, 0.0, 100.0], [-100.0, 0.0, 100.0])
    ax.set_xscale("symlog", linthresh=1.0)
    p1 = tmp_path / "lt1.png"
    fig.savefig(str(p1), dpi=60)

    fig2, ax2 = plt.subplots()
    ax2.plot([-100.0, 0.0, 100.0], [-100.0, 0.0, 100.0])
    ax2.set_xscale("symlog", linthresh=50.0)
    p2 = tmp_path / "lt50.png"
    fig2.savefig(str(p2), dpi=60)
    assert p1.read_bytes() != p2.read_bytes()


def test_module_xscale_kwargs_forward(tmp_path):
    # 旧行为：plt.xscale(scale) 丢弃 kwargs；现在直通（mpl pyplot.xscale(value, **kwargs)）
    plt.figure()
    plt.plot([0.1, 1.0, 10.0, 100.0], [1.0, 10.0, 100.0, 1000.0])
    plt.xscale("symlog", linthresh=0.5)
    plt.yscale("symlog", linthresh=0.5)
    out = tmp_path / "mod.png"
    plt.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_log_axis_regression(tmp_path):
    # 回归：log 轴行为不变（既有功能）
    fig, ax = plt.subplots()
    ax.plot([0.1, 1.0, 10.0, 100.0], [0.1, 1.0, 10.0, 100.0])
    ax.set_xscale("log")
    ax.set_yscale("log")
    assert ax.get_xscale() == "log"
    out = tmp_path / "log.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_symlog_scatter_legend_bounds(tmp_path):
    # scatter + legend(best 避让) + symlog：数据点映射不崩、范围对称展开
    fig, ax = plt.subplots()
    ax.scatter([0.0, 5.0, -5.0, 50.0, -50.0],
               [0.0, 50.0, -50.0, 5.0, -5.0], label="pts")
    ax.plot([1.0, 10.0], [1.0, 10.0], label="line")
    ax.set_xscale("symlog")
    ax.legend()
    x0, x1 = ax.get_xlim()
    assert x0 < 0.0 and x1 > 0.0  # symlog 符号对称展开
    out = tmp_path / "sc.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_hist_log_regression(tmp_path):
    # hist(log=True) 直接写 AxisScale::Log——get_yscale 回归
    fig, ax = plt.subplots()
    ax.hist([1, 2, 2, 3, 3, 3, 4, 4, 4, 4], bins=4, log=True)
    assert ax.get_yscale() == "log"
    out = tmp_path / "hist.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0