"""Axis 方法补齐（2.3）回归 — ax.xaxis/ax.yaxis OO 刻度/标签/视图 API。

对照 mpl axis.py Axis 基类（625-2616）公开 API（第三批 2026-12-05）：
- get_scale / get_view_interval / set_view_interval / get_inverted / set_inverted
- get_label_text / set_label_text（fontdict + 命名 kwargs 子集：fontsize/color/family）
- set_minor_formatter / get_minor_formatter（往返可用；渲染 no-op——mpl 默认亦隐藏）
- get_majorticklocs / get_minorticklocs / get_ticklocs（locator > xticks_val >
  nice_ticks；minor = minor locator 或主刻度四等分）
- get_majorticklabels / get_minorticklabels / get_ticklabels（字符串子集；
  优先级镜像渲染手动路径：formatter > 非线性尺度 > 类别匹配 > 尺度格式）
- set_ticks / set_ticklabels（minor → NotImplementedError；labels 未配固定
  刻度时与自动刻度按序对齐——渲染顺序修复）
- set_tick_params / get_tick_params（子集映射 + reset；不支持键 → TypeError）
审计修正：locator/formatter property 属 Ticker 类（内部件）、set_pad/get_pad
属 Tick 类——均非 Axis API，未接线。未接线（无对应基础设施）：units/converter
族、tick 艺术家族（get_major_ticks/get_*ticklines）、transform/clip/draw/
contains、get_children、label/ticks_position、data_interval 等。
"""
import pytest

import rsplotlib.pyplot as plt


class _FixedLocator:
    """最小 locator（tick_values duck 协议——渲染反射同款）。"""

    def __init__(self, locs):
        self._locs = list(locs)

    def tick_values(self, vmin, vmax):
        return list(self._locs)


class _UpperFormatter:
    """最小 formatter（format_ticks(list) 批量协议——渲染反射同款）。"""

    def format_ticks(self, values):
        return [f"v{v:g}" for v in values]


# ==================== get_scale ====================


def test_get_scale_linear_default():
    fig, ax = plt.subplots()
    assert ax.xaxis.get_scale() == "linear"
    assert ax.yaxis.get_scale() == "linear"


def test_get_scale_log_symlog():
    fig, ax = plt.subplots()
    ax.set_xscale("log")
    ax.set_yscale("symlog")
    assert ax.xaxis.get_scale() == "log"
    assert ax.yaxis.get_scale() == "symlog"


# ==================== view_interval / inverted ====================


def test_view_interval_roundtrip_x():
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [4, 5, 6])
    ax.xaxis.set_view_interval(-10, 10)
    assert ax.xaxis.get_view_interval() == (-10.0, 10.0)
    # 与 Axes.get_xlim 同源（bounds 模型）
    assert ax.get_xlim() == (-10.0, 10.0)


def test_view_interval_roundtrip_y():
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [4, 5, 6])
    ax.yaxis.set_view_interval(0, 100)
    assert ax.yaxis.get_view_interval() == (0.0, 100.0)
    assert ax.get_ylim() == (0.0, 100.0)


def test_view_interval_ignore_kwarg_accepted():
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [4, 5, 6])
    ax.xaxis.set_view_interval(-1, 1, ignore=True)  # 接受不生效（子集）
    assert ax.xaxis.get_view_interval() == (-1.0, 1.0)


def test_inverted_roundtrip():
    fig, ax = plt.subplots()
    assert ax.xaxis.get_inverted() is False
    ax.xaxis.set_inverted(True)
    assert ax.xaxis.get_inverted() is True
    assert ax.yaxis.get_inverted() is False  # 互不影响
    ax.yaxis.set_inverted(True)
    assert ax.yaxis.get_inverted() is True


# ==================== label_text ====================


def test_get_label_text_roundtrip():
    fig, ax = plt.subplots()
    ax.set_xlabel("X轴")
    ax.set_ylabel("Y")
    assert ax.xaxis.get_label_text() == "X轴"
    assert ax.yaxis.get_label_text() == "Y"


def test_set_label_text_plain():
    fig, ax = plt.subplots()
    ax.xaxis.set_label_text("hello")
    assert ax.get_xlabel() == "hello"
    ax.yaxis.set_label_text("world")
    assert ax.get_ylabel() == "world"


def test_set_label_text_kwargs():
    fig, ax = plt.subplots()
    ax.yaxis.set_label_text("B", fontsize=16, color="blue")
    assert ax.get_ylabel() == "B"


def test_set_label_text_fontdict_renders(tmp_path):
    # fontdict fontsize/color 影响渲染（字节差异）；文本往返正确
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 2])
    ax.set_xlabel("same")
    p0 = tmp_path / "plain.png"
    fig.savefig(str(p0), dpi=60)
    fig2, ax2 = plt.subplots()
    ax2.plot([1, 2, 3], [1, 4, 2])
    ax2.xaxis.set_label_text("same", {"size": 20, "color": "red"})
    p1 = tmp_path / "styled.png"
    fig2.savefig(str(p1), dpi=60)
    assert p0.read_bytes() != p1.read_bytes()
    assert ax2.xaxis.get_label_text() == "same"


def test_set_label_text_unsupported_kwarg_typeerror():
    fig, ax = plt.subplots()
    # 子集：仅 fontsize/color/family 接线——其余 mpl Text 属性显式 TypeError
    with pytest.raises(TypeError):
        ax.xaxis.set_label_text("X", weight="bold")


# ==================== minor_formatter ====================


def test_minor_formatter_roundtrip():
    fig, ax = plt.subplots()
    fmt = _UpperFormatter()
    ax.xaxis.set_minor_formatter(fmt)
    assert ax.xaxis.get_minor_formatter() is fmt
    assert ax.yaxis.get_minor_formatter() is None
    ax.yaxis.set_minor_formatter(fmt)
    assert ax.yaxis.get_minor_formatter() is fmt


def test_minor_formatter_render_noop(tmp_path):
    # minor formatter 无渲染效果（minor 标签不渲染——mpl 默认亦隐藏）
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [4, 5, 6])
    p0 = tmp_path / "a.png"
    fig.savefig(str(p0), dpi=60)
    fig2, ax2 = plt.subplots()
    ax2.plot([1, 2, 3], [4, 5, 6])
    ax2.xaxis.set_minor_formatter(_UpperFormatter())
    p1 = tmp_path / "b.png"
    fig2.savefig(str(p1), dpi=60)
    assert p0.read_bytes() == p1.read_bytes()


# ==================== ticklocs ====================


def test_majorticklocs_xticks_val():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([1, 2, 3])
    assert ax.xaxis.get_majorticklocs() == [1.0, 2.0, 3.0]


def test_majorticklocs_locator_priority():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([1, 2, 3])
    # locator 优先于 xticks_val（compute_ticks 同优先级）
    ax.xaxis.set_major_locator(_FixedLocator([0.5, 1.5]))
    assert ax.xaxis.get_majorticklocs() == [0.5, 1.5]


def test_majorticklocs_default_nice():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    locs = ax.xaxis.get_majorticklocs()
    assert len(locs) >= 2
    assert locs == sorted(locs)  # 单调


def test_majorticklocs_y_axis():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.yaxis.set_ticks([2, 4])
    assert ax.yaxis.get_majorticklocs() == [2.0, 4.0]


def test_minorticklocs_quartic_split():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 10])
    assert ax.xaxis.get_majorticklocs() == [0.0, 10.0]
    # 无 minor locator → 主刻度四等分（mpl AutoMinorLocator 语义）
    assert ax.xaxis.get_minorticklocs() == [2.5, 5.0, 7.5]


def test_minorticklocs_locator():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_minor_locator(_FixedLocator([1.0, 2.0]))
    assert ax.xaxis.get_minorticklocs() == [1.0, 2.0]


def test_ticklocs_dispatch():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 10])
    assert ax.xaxis.get_ticklocs() == ax.xaxis.get_majorticklocs()
    assert ax.xaxis.get_ticklocs(minor=True) == ax.xaxis.get_minorticklocs()


# ==================== ticklabels ====================


def test_majorticklabels_categorical_position_match():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 5, 10], ["a", "b", "c"])
    assert ax.xaxis.get_majorticklabels() == ["a", "b", "c"]


def test_majorticklabels_labels_without_ticks_order_align():
    # 渲染顺序修复镜像：labels 未配固定刻度 → 与自动 locs 按序对齐
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticklabels(["a", "b"])  # 无 set_ticks
    locs = ax.xaxis.get_majorticklocs()
    labels = ax.xaxis.get_majorticklabels()
    assert len(labels) == len(locs)
    assert labels[0] == "a"
    assert labels[1] == "b"


def test_majorticklabels_formatter_priority():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 5, 10], ["a", "b", "c"])
    # formatter 反射优先于类别（镜像渲染手动路径优先级）
    ax.xaxis.set_major_formatter(_UpperFormatter())
    assert ax.xaxis.get_majorticklabels() == ["v0", "v5", "v10"]


def test_majorticklabels_numeric_linear():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 5, 10])
    labels = ax.xaxis.get_majorticklabels()
    assert len(labels) == 3
    assert all(isinstance(s, str) for s in labels)
    assert any(l_.startswith("5") for l_ in labels)  # 线性数值格式


def test_minorticklabels_strings():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 10])
    labels = ax.xaxis.get_minorticklabels()  # 四等分 [2.5, 5, 7.5]
    assert len(labels) == 3
    assert all(isinstance(s, str) for s in labels)


def test_get_ticklabels_dispatch_and_which():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 10], ["a", "b"])
    assert ax.xaxis.get_ticklabels() == ["a", "b"]
    # which 接受不生效（子集）
    assert ax.xaxis.get_ticklabels(minor=False, which="major") == ["a", "b"]
    minor_labels = ax.xaxis.get_ticklabels(minor=True)
    assert len(minor_labels) == 3  # 四等分 [2.5,5,7.5] → 数值格式


# ==================== set_ticks / set_ticklabels ====================


def test_set_ticks_roundtrip_xy():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 5, 10])
    assert ax.xaxis.get_majorticklocs() == [0.0, 5.0, 10.0]
    ax.yaxis.set_ticks([1, 2])
    assert ax.yaxis.get_majorticklocs() == [1.0, 2.0]


def test_set_ticks_labels_combined():
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    ax.xaxis.set_ticks([0, 5, 10], ["a", "b", "c"])
    assert ax.xaxis.get_majorticklabels() == ["a", "b", "c"]


def test_set_ticks_minor_not_implemented():
    fig, ax = plt.subplots()
    with pytest.raises(NotImplementedError):
        ax.xaxis.set_ticks([0, 1], minor=True)
    with pytest.raises(NotImplementedError):
        ax.xaxis.set_ticklabels(["a"], minor=True)


def test_set_ticklabels_render_order_fix(tmp_path):
    # 渲染顺序修复：labels 未配固定刻度也参与渲染对齐（修复前被忽略→字节相同）
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    p0 = tmp_path / "plain.png"
    fig.savefig(str(p0), dpi=60)
    fig2, ax2 = plt.subplots()
    ax2.plot([0, 10], [0, 10])
    ax2.xaxis.set_ticklabels(["alpha", "beta"])
    p1 = tmp_path / "labeled.png"
    fig2.savefig(str(p1), dpi=60)
    assert p0.read_bytes() != p1.read_bytes()


def test_set_ticklabels_y_axis_render(tmp_path):
    # y 轴渲染顺序修复（内置标签路径：has_ycat → y_label_formatter 覆盖）
    fig, ax = plt.subplots()
    ax.plot([0, 10], [0, 10])
    p0 = tmp_path / "y_plain.png"
    fig.savefig(str(p0), dpi=60)
    fig2, ax2 = plt.subplots()
    ax2.plot([0, 10], [0, 10])
    ax2.yaxis.set_ticklabels(["lo", "hi"])
    p1 = tmp_path / "y_labeled.png"
    fig2.savefig(str(p1), dpi=60)
    assert p0.read_bytes() != p1.read_bytes()


# ==================== tick_params ====================


def test_tick_params_roundtrip():
    fig, ax = plt.subplots()
    ax.xaxis.set_tick_params(labelsize=14, rotation=45, pad=3, color="red")
    d = ax.xaxis.get_tick_params()
    assert d["labelsize"] == 14.0
    assert d["rotation"] == 45.0
    assert d["pad"] == 3.0
    assert d["color"] == "red"
    # color → 刻度线色+标签色 belt-and-suspenders（mpl color 语义两可）
    assert d["labelcolor"] == "red"
    # y 轴不受影响
    yd = ax.yaxis.get_tick_params()
    assert "rotation" not in yd
    assert "color" not in yd


def test_tick_params_reset():
    fig, ax = plt.subplots()
    d0 = ax.xaxis.get_tick_params()  # 默认快照
    ax.xaxis.set_tick_params(labelsize=14, rotation=45, color="red")
    ax.xaxis.set_tick_params(reset=True)
    assert ax.xaxis.get_tick_params() == d0  # 完整恢复默认


def test_tick_params_reset_then_apply():
    fig, ax = plt.subplots()
    ax.xaxis.set_tick_params(labelsize=14)
    ax.xaxis.set_tick_params(reset=True, labelsize=15)
    assert ax.xaxis.get_tick_params()["labelsize"] == 15.0


def test_tick_params_which_accepted():
    fig, ax = plt.subplots()
    # which='minor' 接受（rsplotlib 无独立 minor 状态——子集：样式仍落共享字段）
    ax.xaxis.set_tick_params(which="minor", labelsize=13)
    assert ax.xaxis.get_tick_params()["labelsize"] == 13.0


def test_tick_params_unsupported_key_warns():
    """direction/length 等 Rust 无对应字段的 mpl 合法键 → 告警忽略不崩。

    P0-10 先例演进：pyo3 显式签名 TypeError → Python 包装层告警吸收
    （0.3.8 兼容工作——direction/length 在 mpl 是合法键，35+ 实证脚本
    在用，抛 TypeError 会破坏迁移兼容；告警保证用户可见性）。
    """
    fig, ax = plt.subplots()
    with pytest.warns(UserWarning, match="unsupported keys"):
        ax.xaxis.set_tick_params(direction="in")
    with pytest.warns(UserWarning, match="unsupported keys"):
        ax.xaxis.set_tick_params(length=5)
    # 已支持键不受影响、不告警
    import warnings as _w
    with _w.catch_warnings():
        _w.simplefilter("error")
        ax.xaxis.set_tick_params(labelsize=11)


def test_tick_params_colors_alias():
    fig, ax = plt.subplots()
    ax.yaxis.set_tick_params(colors="green")  # mpl 复数别名
    d = ax.yaxis.get_tick_params()
    assert d["color"] == "green"
    assert d["labelcolor"] == "green"


def test_get_tick_params_default_keys():
    fig, ax = plt.subplots()
    d = ax.xaxis.get_tick_params()
    assert "labelsize" in d  # 共享字段恒有值
    assert isinstance(d["labelsize"], float)
