"""semilogx/semilogy/loglog mpl 语义对齐回归：kwargs 不再静默丢弃。

旧行为（三处分叉，2026-12-05 前）：
- Python 层固定子集签名 (x, y, label, color, linestyle, marker, linewidth,
  **kwargs) 把 **kwargs 静默丢弃——fmt 字符串/alpha/markersize 等全部无效；
- 第 3 位置参数被当作 label（mpl 视为 fmt：plt.semilogx(x, y, 'ro') 会让
  'ro' 成为图例标签，线仍是默认蓝色无标记）；
- Rust 模块级同名函数 make_fig_ax! 向已有 figure 追加多余 axes，且签名
  不含 alpha/scale 参数。
现在：pyplot 按 mpl axes/_axes.py 的 Axes.semilogx/semilogy/loglog 原文
语义实现（xscale('log') + plot 全 kwargs 直通）；scale kwargs 中 base
转发 xscale（scale.rs Log{base}，对齐 mpl LogTransform(base)：base 参与
数据变换，含 2/10 快路径与 'The log base cannot be <= 0 or == 1' 校验）；
subs/nonpositive 及轴后缀变体尚未实现 → 显式 TypeError（不静默丢弃）；
Rust 分叉轨已删除，core.api 经 _rebind_to_pyplot 统一。
子集限制：log 轴非正值保持 mask 语义（v<=0 → 跳过渲染；mpl 默认
nonpositive='clip' 为 clip 到轴底——差异记录于 docs/API_GAP_ANALYSIS.md）。
"""

import pytest

import rsplotlib.pyplot as plt


# ==================== mpl 语义：fmt / kwargs 直通 ====================


def test_semilogx_fmt_positional_no_longer_label():
    # 旧行为：'ro' → label（图例出现 'ro'，线默认蓝无标记）；
    # 现在：fmt → 红色圆标记，无标签
    plt.figure()
    plt.semilogx([1, 10, 100], [1, 10, 100], 'ro')
    ax = plt.gca()
    lines = ax.get_lines()
    assert len(lines) == 1
    line = lines[0]
    assert line.get_color() == '#ff0000'  # 'r' → 红
    assert line.get_marker() == 'o'
    assert line.get_label() is None  # 不再被当作 label


def test_semilogx_kwargs_no_longer_dropped():
    # 旧行为：alpha/linewidth 等 **kwargs 静默丢弃；现在直通 plot
    plt.figure()
    plt.semilogx([1, 10, 100], [1, 4, 16], alpha=0.5, linewidth=3, marker='s')
    ax = plt.gca()
    line = ax.get_lines()[0]
    assert line.get_alpha() == pytest.approx(0.5)
    assert line.get_linewidth() == pytest.approx(3.0)
    assert line.get_marker() == 's'


def test_semilogx_unknown_kwarg_typeerror():
    # 未知 plot kwargs → TypeError（pyo3 签名校验），不静默丢弃
    plt.figure()
    with pytest.raises(TypeError):
        plt.semilogx([1, 10], [1, 10], foo=1)


def test_semilogx_multiple_lines():
    # mpl 多线形式：([x], y, [fmt], [x2], y2, [fmt2], ...)
    plt.figure()
    plt.semilogx([1, 10], [1, 10], [10, 100], [100, 1000])
    ax = plt.gca()
    assert len(ax.get_lines()) == 2
    assert ax.get_xscale() == 'log'


# ==================== 尺度设置 ====================


def test_semilogx_sets_xscale_only():
    plt.figure()
    plt.semilogx([1, 10], [1, 10])
    ax = plt.gca()
    assert ax.get_xscale() == 'log'
    assert ax.get_yscale() == 'linear'


def test_semilogy_sets_yscale_only():
    plt.figure()
    plt.semilogy([1, 10], [1, 100])
    ax = plt.gca()
    assert ax.get_yscale() == 'log'
    assert ax.get_xscale() == 'linear'


def test_loglog_sets_both_scales():
    plt.figure()
    plt.loglog([1, 10], [1, 100])
    ax = plt.gca()
    assert ax.get_xscale() == 'log'
    assert ax.get_yscale() == 'log'


def test_semilog_reuses_current_axes_no_extra():
    # 旧 Rust make_fig_ax! 路径：每次调用向已有 figure 追加一个新 axes；
    # 现在复用当前 axes（mpl gca() 语义），第二次调用不新增 axes
    plt.semilogx([1, 10], [1, 100])  # 不先 figure()——惰性创建可用
    ax1 = plt.gca()
    assert ax1.get_xscale() == 'log'
    assert len(ax1.get_lines()) == 1

    plt.semilogx([10, 100], [100, 1000])
    ax2 = plt.gca()
    assert ax1 is ax2  # 同一 axes（未追加）
    assert len(ax2.get_lines()) == 2


# ==================== base 参数（mpl LogTransform(base)） ====================


def test_semilogx_base_validated():
    # mpl LogTransform.__init__（scale.py:323-324）：base <= 0 或 == 1 → ValueError
    plt.figure()
    with pytest.raises(ValueError, match='log base'):
        plt.semilogx([1, 10], [1, 10], base=1)
    plt.figure()
    with pytest.raises(ValueError):
        plt.semilogx([1, 10], [1, 10], base=0)
    plt.figure()
    with pytest.raises(ValueError):
        plt.semilogx([1, 10], [1, 10], base=-2)


def test_semilogx_base_changes_transform(tmp_path):
    # base 参与数据变换：base=2 与 base=10 同数据输出字节必须不同
    # （旧行为 base 被静默丢弃——两者会相同）
    plt.figure()
    plt.semilogx([1, 2, 4, 8, 16], [1, 2, 4, 8, 16])
    p10 = tmp_path / 'b10.png'
    plt.savefig(str(p10), dpi=60)

    plt.figure()
    plt.semilogx([1, 2, 4, 8, 16], [1, 2, 4, 8, 16], base=2)
    p2 = tmp_path / 'b2.png'
    plt.savefig(str(p2), dpi=60)
    assert p10.read_bytes() != p2.read_bytes()


def test_loglog_base_applies_both_axes():
    # mpl loglog：base 等 scale kwargs 同时转发 x/y 两轴
    plt.figure()
    plt.loglog([1, 4, 16], [1, 2, 4], base=2)
    ax = plt.gca()
    assert ax.get_xscale() == 'log'
    assert ax.get_yscale() == 'log'


# ==================== 未支持 scale kwargs → 显式 TypeError ====================


def test_semilog_unsupported_scale_kwargs_typeerror():
    # subs/nonpositive 及轴后缀变体尚未实现 → 显式报错（mpl 中这些参数
    # 属于 set_xscale/set_yscale；rsplotlib log 尺度暂不支持，不静默丢弃）
    plt.figure()
    with pytest.raises(TypeError, match='subs'):
        plt.semilogx([1, 10], [1, 10], subs=[2, 5])
    plt.figure()
    with pytest.raises(TypeError):
        plt.semilogx([1, 10], [1, 10], nonpositive='clip')
    plt.figure()
    with pytest.raises(TypeError):
        plt.semilogy([1, 10], [1, 10], nonposy='mask')
    plt.figure()
    with pytest.raises(TypeError):
        plt.loglog([1, 10], [1, 10], basex=2)


def test_unsupported_kwargs_raise_before_scale_change():
    # 报错发生在尺度设置之前：axes 尺度保持 linear（无半成品状态）
    plt.figure()
    with pytest.raises(TypeError):
        plt.semilogx([1, 10], [1, 10], subs=[2])
    assert plt.gca().get_xscale() == 'linear'


# ==================== 渲染 smoke ====================


def test_semilogx_nonpositive_masked_render(tmp_path):
    # log 轴非正值 mask 语义保持（v<=0 → -inf → 跳过渲染），不崩溃
    plt.figure()
    plt.semilogx([0, -1, 1, 10, 100], [1, 2, 3, 4, 5])
    out = tmp_path / 'mask.png'
    plt.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_semilogx_log_differs_from_linear(tmp_path):
    # 行为断言：log vs linear 输出字节必须不同（变换真实生效）
    plt.figure()
    ax = plt.gca()
    ax.plot([1, 10, 100], [1, 10, 100])
    p_lin = tmp_path / 'lin.png'
    plt.savefig(str(p_lin), dpi=60)

    plt.figure()
    plt.semilogx([1, 10, 100], [1, 10, 100])
    p_log = tmp_path / 'log.png'
    plt.savefig(str(p_log), dpi=60)
    assert p_lin.read_bytes() != p_log.read_bytes()


# ==================== 双轨统一 ====================


def test_core_api_rebind_unified():
    # 顶层 rsplotlib.semilogx / core.api.semilogx 与 pyplot 同一实现
    # （_rebind_to_pyplot 统一；Rust 模块级分叉函数已删除）
    import rsplotlib
    from rsplotlib.core import api as core_api

    assert core_api.semilogx is plt.semilogx
    assert core_api.semilogy is plt.semilogy
    assert core_api.loglog is plt.loglog
    assert rsplotlib.semilogx is plt.semilogx