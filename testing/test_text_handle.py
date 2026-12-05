"""P0-3 回归：Text 句柄对象模型（ax.text/plt.text 返回句柄，set_*/get_*/remove）。

旧行为：ax.text() 恒返回 None——`t = ax.text(...); t.set_fontsize(14)` 这类
标准 mpl OO 代码直接 AttributeError。现在返回 Rust Text 句柄（parent+index
模式，同 Line2D），修改直接作用于渲染元素。
默认值锁定：fontsize 10.0（D3/mpl font.size；plt.text 包装层此前默认 12，
已对齐）、ha='left'、va='center'、color 黑。
"""

import pytest

import rsplotlib.pyplot as plt
from rsplotlib.text import Text


def test_ax_text_returns_handle_with_defaults():
    fig, ax = plt.subplots()
    t = ax.text(1.0, 2.0, "hello")
    assert isinstance(t, Text)
    assert t.get_text() == "hello"
    assert t.get_fontsize() == pytest.approx(10.0)  # D3：mpl font.size 默认
    assert t.get_color() == "#000000"
    assert t.get_ha() == "left"
    assert t.get_va() == "center"
    assert t.get_rotation() == pytest.approx(0.0)
    assert t.get_position() == pytest.approx((1.0, 2.0))


def test_text_setters_roundtrip(tmp_path):
    fig, ax = plt.subplots()
    t = ax.text(1.0, 1.0, "before", fontsize=12, color="red")
    assert t.get_fontsize() == pytest.approx(12.0)
    assert t.get_color() == "#ff0000"
    t.set_text("after")
    t.set_fontsize(16)
    t.set_color("#00ff00")
    t.set_ha("right")
    t.set_va("top")
    t.set_position((2.0, 3.0))
    t.set_rotation(45.0)
    assert t.get_text() == "after"
    assert t.get_fontsize() == pytest.approx(16.0)
    assert t.get_color() == "#00ff00"
    assert t.get_ha() == "right"
    assert t.get_va() == "top"
    assert t.get_position() == pytest.approx((2.0, 3.0))
    assert t.get_rotation() == pytest.approx(45.0)
    fig.savefig(str(tmp_path / "t.png"), dpi=60)
    assert (tmp_path / "t.png").stat().st_size > 0


def test_text_family_and_mpl_aliases(tmp_path):
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, "font")
    t.set_family("DejaVu Sans")  # 本机无此字体也存原名（渲染回退，不抛错）
    assert t.get_family() == "DejaVu Sans"
    t.set_horizontalalignment("center")  # mpl 别名
    t.set_verticalalignment("bottom")
    assert t.get_ha() == "center"
    assert t.get_va() == "bottom"
    fig.savefig(str(tmp_path / "family.png"), dpi=60)
    assert (tmp_path / "family.png").stat().st_size > 0


def test_plt_text_returns_handle():
    plt.figure()
    t = plt.text(1.0, 1.0, "module level", fontsize=14)
    assert isinstance(t, Text)
    assert t.get_fontsize() == pytest.approx(14.0)
    t.set_text("changed")
    assert t.get_text() == "changed"


def test_plt_text_default_fontsize_aligned(tmp_path):
    # plt.text 与 ax.text 默认一致（D3/mpl font.size=10；包装层曾默认 12，#23 修正）
    plt.figure()
    t = plt.text(1.0, 1.0, "d")
    assert t.get_fontsize() == pytest.approx(10.0)
    fig = plt.gcf()
    fig.savefig(str(tmp_path / "d.png"), dpi=60)
    assert (tmp_path / "d.png").stat().st_size > 0


def test_text_remove_invalidates_handle(tmp_path):
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2])
    t1 = ax.text(1.0, 1.0, "t1")
    t2 = ax.text(2.0, 2.0, "t2")
    # 移除最后一个元素：t1 句柄不受影响；被移除句柄失效（set_* no-op）
    t2.remove()
    t1.set_text("still works")
    assert t1.get_text() == "still works"
    assert t2.get_text() is None
    t2.set_text("ignored")  # 失效句柄 no-op，不崩不误改
    fig.savefig(str(tmp_path / "rm.png"), dpi=60)
    assert (tmp_path / "rm.png").stat().st_size > 0


def test_mathtext_text_handle(tmp_path):
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, r"$\alpha+\beta$", fontsize=14)
    assert isinstance(t, Text)
    t.set_fontsize(18)
    assert t.get_fontsize() == pytest.approx(18.0)
    fig.savefig(str(tmp_path / "math.png"), dpi=60)
    assert (tmp_path / "math.png").stat().st_size > 0