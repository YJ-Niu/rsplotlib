"""P0-10 回归：plot/Line alpha 落地。

旧行为（两条路径还不一致）：
- ax.plot(alpha=0.5)：Python 补丁把 alpha 列入 unsupported_args 显式过滤
  → 静默 no-op；
- plt.plot(alpha=0.5)：模块层直接转发 → pyo3 TypeError（Rust 签名无 alpha）。
现在：Rust plot 签名加 alpha，Line 元素带 alpha 字段（AA coverage × 线
alpha 合成 + marker alpha + 图例色块 alpha）；Line2D 加 set_alpha/get_alpha。
注：SVG 输出忽略线 alpha（plotters SVG 无 stroke-opacity 通道；位图完整
支持）——子集限制，记录于 render_polyline doc。
"""

import pytest

import rsplotlib.pyplot as plt


def test_ax_plot_alpha_renders_differs(tmp_path):
    # 行为断言：alpha=0（不可见）vs alpha=1（不透明）输出字节必须不同
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 2], alpha=0.0)
    p0 = tmp_path / "a0.png"
    fig.savefig(str(p0), dpi=60)

    fig2, ax2 = plt.subplots()
    ax2.plot([1, 2, 3], [1, 4, 2], alpha=1.0)
    p1 = tmp_path / "a1.png"
    fig2.savefig(str(p1), dpi=60)
    assert p0.read_bytes() != p1.read_bytes()


def test_ax_plot_alpha_half_renders(tmp_path):
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 2], alpha=0.5)
    out = tmp_path / "half.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_module_plot_alpha_no_longer_typeerror(tmp_path):
    # 旧行为：pyo3 TypeError（签名无 alpha）；现在模块层直通 Rust
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2], alpha=0.3)
    out = tmp_path / "mod.png"
    plt.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_plot_alpha_with_marker_and_dash(tmp_path):
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 2], marker='o', alpha=0.4)
    ax.plot([1, 2, 3], [4, 1, 4], linestyle='--', alpha=0.4)
    out = tmp_path / "md.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_line2d_alpha_roundtrip(tmp_path):
    fig, ax = plt.subplots()
    l, = ax.plot([1, 2], [1, 2])
    assert l.get_alpha() == pytest.approx(1.0)  # 默认不透明
    l.set_alpha(0.3)
    assert l.get_alpha() == pytest.approx(0.3)
    out = tmp_path / "set.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists()


def test_markevery_alpha_flows_both(tmp_path):
    # markevery 路径：折线 + scatter 标记点都拿到 alpha
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3, 4, 5], [1, 4, 9, 16, 25], marker='o', markevery=2, alpha=0.5)
    out = tmp_path / "me.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_alpha_clamped(tmp_path):
    # 越界 alpha clamp 到 [0,1]（不崩、不产生异常合成）
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2], alpha=1.5)      # >1 → clamp 1.0
    l = ax.plot([1, 2], [2, 1], alpha=-0.3)[0]  # <0 → clamp 0.0
    assert l.get_alpha() == pytest.approx(0.0)
    out = tmp_path / "clamp.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists()