"""hlines/vlines mpl 线段语义回归（第二批 2026-12-05）。

旧行为：Python 层接受 xmin/xmax（ymin/ymax）但告警并忽略（绘制全幅线）——
丢参类差距（docs/API_GAP_ANALYSIS.md 2.2「hlines/vlines 接受但静默丢弃」）。
现在：mpl Axes.hlines/vlines 原文语义——每个 y/x 一条从 xmin 到 xmax 的
线段（数据坐标）；标量或序列（广播：长度须为 len(y) 或 1，否则 ValueError
——numpy 广播语义）；未指定 → mpl 经典默认 0/1；线段端点参与 autoscale
（mpl LineCollection datalim 语义）。axhline/axvline 仍为全幅参考线
（None 端点；其 axes-fraction 参数 xmin/xmax/ymin/ymax 尚未接线）。

断言策略：get_xlim/get_ylim 的 None 分支走 compute_bounds（margin 公式
细节不影响断言）——用中心点（对称 margin 不移动中心）+ 宽度带 + 字节
差异，全部 margin 无关且对旧行为有区分度。
"""

import warnings

import pytest

import rsplotlib.pyplot as plt


def _center_width(lo, hi):
    return (lo + hi) / 2.0, hi - lo


# ==================== 默认端点与显式端点 ====================


def test_hlines_default_endpoints_0_1():
    # mpl 经典默认 xmin=0/xmax=1：中心 0.5（旧行为全幅回退中心为 0）
    plt.figure()
    plt.hlines([2])
    lo, hi = plt.gca().get_xlim()
    c, w = _center_width(lo, hi)
    assert c == pytest.approx(0.5, abs=0.15)
    assert 0.5 < w < 2.0  # 端点范围 1.0（±margin）；旧回退为 2.2


def test_hlines_explicit_endpoints_bounds():
    # 端点参与 autoscale（mpl datalim 语义）：中心 6.5（旧行为中心 0）
    plt.figure()
    plt.hlines([2], 5, 8)
    lo, hi = plt.gca().get_xlim()
    c, w = _center_width(lo, hi)
    assert c == pytest.approx(6.5, abs=0.15)
    assert 2.5 < w < 4.0  # 端点范围 3.0（±margin）


def test_hlines_scalar_endpoints_multi_y():
    # mpl：标量端点 → 所有线段同长度；渲染 smoke
    plt.figure()
    plt.hlines([1, 2, 3], 0.5, 2.5)
    lo, hi = plt.gca().get_xlim()
    c, w = _center_width(lo, hi)
    assert c == pytest.approx(1.5, abs=0.15)
    assert 1.5 < w < 3.0  # 范围 2.0（±margin）


def test_hlines_list_endpoints_broadcast():
    # mpl：序列端点逐段生效（长度 == len(y)）；x 并集 [0,7]
    plt.figure()
    plt.hlines([1, 2, 3], [0, 1, 2], [5, 6, 7])
    lo, hi = plt.gca().get_xlim()
    c, w = _center_width(lo, hi)
    assert c == pytest.approx(3.5, abs=0.15)
    assert 6.0 < w < 9.0  # 范围 7.0（±margin）


def test_hlines_broadcast_len1_splat():
    # 长度 1 的序列广播到所有线段
    plt.figure()
    plt.hlines([1, 2], [0], [5])
    lo, hi = plt.gca().get_xlim()
    c, _ = _center_width(lo, hi)
    assert c == pytest.approx(2.5, abs=0.15)


def test_hlines_broadcast_mismatch_valueerror():
    # 长度不匹配 → ValueError（numpy 广播语义；mpl 经 _combine_masks 同理）
    plt.figure()
    with pytest.raises(ValueError):
        plt.hlines([1, 2], [0, 1, 2], [3, 4])


def test_vlines_symmetric():
    # vlines(x, ymin, ymax)：y 端点参与 autoscale（中心 2.5；旧全幅回退中心 0）
    plt.figure()
    plt.vlines(2, 1, 4)
    lo, hi = plt.gca().get_ylim()
    c, w = _center_width(lo, hi)
    assert c == pytest.approx(2.5, abs=0.15)
    assert 2.5 < w < 4.0


def test_vlines_list_broadcast():
    # vlines 序列端点广播：y 并集 [1,5] 中心 3；x ∈ {1,2} 中心 1.5
    plt.figure()
    plt.vlines([1, 2], [1, 4], [2, 5])
    lo, hi = plt.gca().get_ylim()
    c, _ = _center_width(lo, hi)
    assert c == pytest.approx(3.0, abs=0.15)
    lox, hix = plt.gca().get_xlim()
    cx, _ = _center_width(lox, hix)
    assert cx == pytest.approx(1.5, abs=0.15)


# ==================== axhline/axvline 全幅语义不变 ====================


def test_axhline_stays_full_width():
    # axhline 非线段：无端点 → x 回退 [-1,1]（既有行为保持）
    plt.figure()
    ax = plt.gca()
    ax.axhline(0.5)
    lo, hi = ax.get_xlim()
    c, w = _center_width(lo, hi)
    assert c == pytest.approx(0.0, abs=0.15)
    assert 1.5 < w < 2.5  # 范围 2.0（±margin）


def test_axhline_does_not_pollute_segment_bounds():
    # axhline（全幅）不参与 x 范围；hlines 线段端点参与
    plt.figure()
    ax = plt.gca()
    ax.axhline(0.5)
    plt.hlines([1], 5, 8)
    lo, hi = ax.get_xlim()
    c, _ = _center_width(lo, hi)
    assert c == pytest.approx(6.5, abs=0.15)  # 仅 hlines 端点 [5,8]


# ==================== 渲染行为 ====================


def test_hlines_render_differs_by_endpoints(tmp_path):
    # 端点不同 → 输出字节必须不同（端点真实参与渲染）
    plt.figure()
    plt.hlines([1], 0, 1)
    p1 = tmp_path / 'a.png'
    plt.savefig(str(p1), dpi=60)

    plt.figure()
    plt.hlines([1], -5, 5)
    p2 = tmp_path / 'b.png'
    plt.savefig(str(p2), dpi=60)
    assert p1.read_bytes() != p2.read_bytes()


def test_hlines_default_differs_from_full_width(tmp_path):
    # 默认 0→1 线段 vs axhline 全幅：输出必须不同（范围/刻度都不同）
    plt.figure()
    plt.hlines([1])
    p1 = tmp_path / 'seg.png'
    plt.savefig(str(p1), dpi=60)

    plt.figure()
    plt.gca().axhline(1)
    p2 = tmp_path / 'full.png'
    plt.savefig(str(p2), dpi=60)
    assert p1.read_bytes() != p2.read_bytes()


def test_log_scale_segment_smoke(tmp_path):
    # log 轴：正端点线段渲染；非正端点 → mask 跳过整段（不崩溃，
    # 与 rsplotlib log 语义一致；mpl 默认 nonpositive='clip' 为 clip 到轴底）
    plt.figure()
    ax = plt.gca()
    ax.set_xscale('log')
    plt.hlines([1, 10], 1, 100)
    plt.hlines([5], -1, 10)  # 非正端点 → 跳过
    out = tmp_path / 'log.png'
    plt.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_plural_style_aliases_no_warning(tmp_path):
    # mpl 规范名 colors/linestyles（复数）接线；不再产生 UserWarning
    plt.figure()
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        plt.hlines([1, 2], 0, 1, colors='red', linestyles='--')
        plt.vlines([1, 2], 0, 1, colors='blue', linestyles='-.')
    out = tmp_path / 'alias.png'
    plt.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_singular_aliases_still_work(tmp_path):
    # 本库历史单数名 color/linestyle 保持兼容
    plt.figure()
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        plt.hlines([1, 2], 0, 1, color='red', linestyle='--')
    out = tmp_path / 'sing.png'
    plt.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0