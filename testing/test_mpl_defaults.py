"""matplotlib 基准对齐回归测试（决策项 D1/D2/D3/D5，2026-12-05）。

对应 docs/API_GAP_ANALYSIS.md 第 5 节；数据基准来自 matplotlib-main：
_axes.py:5396-5398（scatter 默认 s = lines.markersize ** 2）、
rcsetup.py figure.figsize、_cm.py 分类色表。
"""

import importlib

import pytest

import rsplotlib.pyplot as plt

_rs = importlib.import_module("rsplotlib.rsplotlib")


def test_d1_default_figsize_matches_mpl():
    # D1: figure.figsize = 6.4 × 4.8（此前误为 12 × 9）
    assert _rs.get_default_figsize() == (6.4, 4.8)
    assert _rs.get_default_dpi() == 100.0


def test_d2_scatter_default_s_renders(tmp_path):
    # D2: 未指定 s → 36.0；标量路径与逐点颜色路径都应正常渲染
    fig, ax = plt.subplots()
    ax.scatter([1, 2, 3], [1, 2, 3])
    ax.scatter([1, 2], [1, 2], c=[0.1, 0.9], cmap="viridis")
    out = tmp_path / "scatter.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_d3_text_renders_with_default_fontsize(tmp_path):
    # D3: text 默认字号 10.0（Text 句柄对象未实现，仅做渲染回归）
    fig, ax = plt.subplots()
    ax.text(0.5, 0.5, "default fontsize 10")
    out = tmp_path / "text.png"
    fig.savefig(str(out), dpi=60)
    assert out.stat().st_size > 0


def test_set_aspect_accepts_numeric():
    # Quick win 5: set_aspect 数值签名（此前 float 直接 TypeError）
    _, ax = plt.subplots()
    ax.set_aspect(1.0)
    ax.set_aspect(2)
    ax.set_aspect("equal")
    ax.set_aspect("auto")
    ax.set_aspect("1.5")
    with pytest.raises(ValueError):
        ax.set_aspect(0)
    with pytest.raises(ValueError):
        ax.set_aspect(-1.0)
    with pytest.raises(TypeError):
        ax.set_aspect([1.0])


def test_d5_categorical_colormaps():
    # D5: 分类色表与 matplotlib 注册名及首色一致
    expected_first = {
        "tab10": "#1f77b4",
        "tab20": "#1f77b4",
        "tab20b": "#393b79",
        "tab20c": "#3182bd",
        "Set1": "#e41a1c",
        "Set2": "#66c2a5",
        "Set3": "#8dd3c7",
        "Paired": "#a6cee3",
        "Pastel1": "#fbb4ae",
        "Pastel2": "#b3e2cd",
        "Dark2": "#1b9e77",
        "Accent": "#7fc97f",
        "okabe_ito": "#000000",
    }
    for name, want in expected_first.items():
        got = _rs.colormap_hex([0.0], name, 0.0, 1.0)[0].lower()
        assert got == want, f"cmap {name}: got {got}, want {want}"
    # ListedColormap 索引语义：tab10 t=0.5 → 第 6 色，t=1.0 → 末色
    trio = [c.lower() for c in _rs.colormap_hex([0.0, 0.5, 1.0], "tab10", 0.0, 1.0)]
    assert trio == ["#1f77b4", "#8c564b", "#17becf"]
    # _r 反转变体：tab10_r t=0 → 基础色表 t=1 → #17becf
    rev = _rs.colormap_hex([0.0], "tab10_r", 0.0, 1.0)[0].lower()
    assert rev == "#17becf"