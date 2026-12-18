"""Python 批次 1 回归测试（quick wins 2/3/4/12 + P0-1/P0-2，2026-12-05）。

覆盖：
- 模块级 legend(handles, labels) 双参形式（此前 TypeError）
- plt.polar 入口（Rust 已有极坐标渲染，此前未暴露）
- add_patch 未知类型显式报错（此前静默丢弃）
- 双轨统一：顶层 rsplotlib.* 与 rsplotlib.pyplot.* 同一实现
  （此前顶层 hlines/vlines 必 TypeError、plot 不支持 fmt 等）
- hlines/vlines 裁剪参数接线（第二批 2026-12-05：mpl 线段语义，此前告警并忽略）
"""

import pytest

import rsplotlib
import rsplotlib.pyplot as plt
from rsplotlib.patches import FancyArrowPatch


def test_legend_handles_labels_module_level(tmp_path):
    # quick win 2：plt.legend(handles, labels) 位置形式
    fig, ax = plt.subplots()
    l1, = ax.plot([1, 2, 3], [1, 2, 3], label='A')
    l2, = ax.plot([1, 2, 3], [3, 2, 1], label='B')
    plt.legend([l1, l2], ['Alpha', 'Beta'])
    out = tmp_path / "legend.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_legend_handles_labels_keyword_form(tmp_path):
    # 关键字形式 handles=/labels=
    fig, ax = plt.subplots()
    h1, = ax.plot([1, 2], [1, 2])
    h2, = ax.plot([1, 2], [2, 1])
    plt.legend(handles=[h1, h2], labels=['X', 'Y'])
    out = tmp_path / "legend_kw.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_legend_plain_forms_still_work(tmp_path):
    # 回归：原有形式（无参 / loc 字符串）不受影响
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2], label='A')
    plt.legend()
    plt.legend(loc='upper left')
    out = tmp_path / "legend_plain.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_polar_entry(tmp_path):
    # quick win 4：plt.polar — 极坐标投影渲染
    plt.polar([0, 1, 2, 3, 4], [1, 2, 3, 2, 1], label='rose')
    out = tmp_path / "polar.png"
    plt.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_add_patch_unknown_raises():
    # quick win 12：未知补丁类型必须显式报错，不再静默丢弃
    _, ax = plt.subplots()

    class _UnknownPatch:
        pass

    with pytest.raises(NotImplementedError):
        ax.add_patch(_UnknownPatch())


def test_add_patch_fancy_arrow_still_works(tmp_path):
    # 回归：FancyArrowPatch 仍受支持
    fig, ax = plt.subplots()
    ax.add_patch(FancyArrowPatch(posA=(0, 0), posB=(1, 1)))
    out = tmp_path / "arrow.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_dual_track_unified():
    # quick win 3：顶层 rsplotlib.* 与 pyplot.* 为同一实现
    for name in ("plot", "scatter", "legend", "hlines", "vlines", "savefig",
                 "subplots", "figure", "imshow", "bar", "hist"):
        assert getattr(rsplotlib, name) is getattr(plt, name), (
            f"rsplotlib.{name} 与 plt.{name} 不是同一实现"
        )
    # core.api 命名空间同样统一（显式导入拿到新实现）
    from rsplotlib.core.api import plot as _plot
    assert _plot is plt.plot
    # pyplot 未覆盖的函数保留 core/api 实现
    assert callable(rsplotlib.use)
    assert hasattr(rsplotlib, "Figure") and hasattr(rsplotlib, "Axes")


def test_hlines_vlines_top_level_work(tmp_path):
    # P0-1：顶层 hlines/vlines 此前必 TypeError（6 位置参数 vs Rust 4 参）
    fig, ax = plt.subplots()
    rsplotlib.hlines([1, 2, 3])
    rsplotlib.vlines([1, 2, 3])
    out = tmp_path / "lines.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_top_level_plot_accepts_fmt(tmp_path):
    # P0-2：顶层 plot 此前不支持 fmt 位置参数（rsplotlib.plot(x,y,'ro') 必 TypeError）
    fig, ax = plt.subplots()
    rsplotlib.plot([1, 2, 3], [1, 4, 2], 'ro-')
    out = tmp_path / "fmt.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_hlines_clip_args_wired():
    # 第二批（2026-12-05）：xmin/xmax 从「告警并忽略」改为 mpl 线段语义
    # 接线——不再告警、端点真实生效（详细回归见 test_hlines_vlines_segments.py）
    import warnings

    _, ax = plt.subplots()
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)  # 任何 UserWarning → 错误
        rsplotlib.hlines([1.0], xmin=0, xmax=1)
        rsplotlib.vlines([1.0], ymin=0, ymax=1)


def test_ax_legend_handles_labels(tmp_path):
    # Axes 级 handles 路径此前必 TypeError（位置 17 参 vs Rust 16 参签名，
    # 无 ncol）——同批修复的既有 bug
    fig, ax = plt.subplots()
    h1, = ax.plot([1, 2], [1, 2])
    h2, = ax.plot([1, 2], [2, 1])
    ax.legend([h1, h2], ['X', 'Y'])
    out = tmp_path / "ax_legend.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_legend_ncol_in_handles_path_supported(tmp_path):
    # mpl 语义：ncol 是标准 legend 参数，handles+labels 形式同样支持并生效
    #（set_legend_entries → legend_ncol → draw_legend 列布局，与常规路径共用
    # 渲染端）。此前「期望 UserWarning」系 ncol 支持加入前的过时断言——ncol 现
    # 已 honored（驱动 draw_legend 列数），不应告警。更新为验证其生效而非过时
    # 的「不支持应告警」假设（mpl legend(handles, labels, ncol=...) 正常支持）。
    _, ax = plt.subplots()
    h1, = ax.plot([1, 2], [1, 2])
    h2, = ax.plot([2, 1], [1, 2])
    import warnings

    with warnings.catch_warnings(record=True) as wl:
        warnings.simplefilter("always")
        plt.legend(handles=[h1, h2], labels=['X', 'Y'], ncol=2)
    assert not any(
        "ncol" in str(w.message).lower() for w in wl
    ), f"ncol 受支持不应告警: {[str(w.message) for w in wl]}"
    out = tmp_path / "legend_ncol_handles.png"
    plt.gcf().savefig(str(out), dpi=60)
    assert out.stat().st_size > 0