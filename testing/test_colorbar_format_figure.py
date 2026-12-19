"""colorbar 余量回归（第十二批，2026-12-06）。

对照 mpl figure.py:1282 Figure.colorbar(mappable, cax=None, ax=None,
use_gridspec=True, **kwargs) + format 参数（str 或 Formatter 实例）：
- format callable/Formatter：enable_colorbar_ex duck 判定——str → 格式串
  路径（启发式——现状一致）；callable → **enable 期刻度标签预计算**
  （colorbar_tick_values 确定性序列——call1(v) 逐刻度 → str →
  spec.tick_labels——渲染零 py 依赖——colorbar_ticks_labels + figure.rs
  布局点优先消费）；非 str 非 callable → TypeError 传播；pyplot.
  _apply_colorbar format 原样直通（旧 isinstance str filter 静默丢弃
  Formatter/callable bug 修复）。
- Figure.colorbar 入口：fig.colorbar(im, ...)——目标解析 ax > mappable.axes
  （getattr——rsplotlib imshow 返回 () 故 mappable.axes 实际不存在——
  mappable 仅 API 兼容——记录）> 当前轴（实用兜底——记录）；显式 12 参
  （mpl 关键字直通——不支持的 mpl kwargs → TypeError 显式）；返回
  ColorbarHandle（mpl 返回 Colorbar）。
- 未接线（记录）：cax/use_gridspec/on-the-fly Colorizer/Formatter pos 参。
"""
import pytest

import rsplotlib
import rsplotlib.pyplot as plt


def _scattered():
    fig, ax = plt.subplots()
    plt.scatter([1, 2, 3], [1, 2, 3], c=[1.0, 2.0, 3.0], cmap="viridis")
    return fig, ax


class FakeFormatter:
    """Formatter 实例 duck（__call__——mpl Formatter 惯例）。"""

    def __call__(self, v):
        return f"f{v:.0f}"


class FakeMappable:
    """mappable.axes getattr 路径测试件（rsplotlib imshow 返回 ()）。"""

    def __init__(self, ax):
        self.axes = ax


class TestFormatCallable:
    def test_format_callable_bytes_differs_default(self, tmp_path):
        fig, ax = _scattered()
        ax.enable_colorbar_ex(ticks=[1.0, 2.0], format=lambda v: f"v{v:.0f}")
        p1 = tmp_path / "callable.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = _scattered()
        ax2.enable_colorbar_ex(ticks=[1.0, 2.0])
        p2 = tmp_path / "default.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_format_callable_equals_equivalent_format_string(self, tmp_path):
        # 预计算正确性决定性证明：callable f"{v:.1f}" ≡ 格式串 '%.1f'
        # （启发式末端类型字符+精度提取 → {:.1} → '1.0'——colorbar 启发式
        # 不处理 '%%' 后缀（pie autopct 为不同实现——其支持 '%%'）——用纯
        # 数值格式）——两路径标签一致 → 字节一致
        fig, ax = _scattered()
        ax.enable_colorbar_ex(ticks=[1.0, 2.0],
                              format=lambda v: f"{v:.1f}")
        p1 = tmp_path / "callable.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = _scattered()
        ax2.enable_colorbar_ex(ticks=[1.0, 2.0], format="%.1f")
        p2 = tmp_path / "fmtstr.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() == p2.read_bytes()

    def test_format_callable_auto_ticks(self, tmp_path):
        # 无显式 ticks → colorbar_tick_values 自动序列（nice_ticks）预计算
        fig, ax = _scattered()
        ax.enable_colorbar_ex(format=lambda v: f"a{v:.1f}")
        p1 = tmp_path / "auto.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = _scattered()
        ax2.enable_colorbar_ex()
        p2 = tmp_path / "plain.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_formatter_instance_duck(self, tmp_path):
        fig, ax = _scattered()
        ax.enable_colorbar_ex(ticks=[1.0, 2.0], format=FakeFormatter())
        p = tmp_path / "duck.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_format_non_str_non_callable_typeerror(self):
        fig, ax = _scattered()
        with pytest.raises(TypeError):
            ax.enable_colorbar_ex(format=123)

    def test_format_non_str_returns_typeerror(self):
        # callable 返回非 str → TypeError（"format callable must return str"）
        fig, ax = _scattered()
        with pytest.raises(TypeError):
            ax.enable_colorbar_ex(format=lambda v: 42)

    def test_pyplot_colorbar_format_callable(self, tmp_path):
        # plt.colorbar 直通修复（旧 isinstance str filter 静默丢弃）
        fig, ax = _scattered()
        plt.colorbar(format=lambda v: f"p{v:.0f}")
        p1 = tmp_path / "pc.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = _scattered()
        plt.colorbar()
        p2 = tmp_path / "pd.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_pyplot_colorbar_format_str_regression(self):
        fig, ax = _scattered()
        cb = plt.colorbar(format="%.1f%%", ticks=[1.0, 2.0])
        assert cb is not None  # 回归：格式串路径仍工作


class TestFigureColorbar:
    def test_figure_colorbar_basic(self, tmp_path):
        fig, ax = _scattered()
        cb = fig.colorbar()  # 当前轴兜底（实用子集——记录）
        assert cb is not None
        assert hasattr(cb, "set_label") and hasattr(cb, "remove")
        p = tmp_path / "fc.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_figure_colorbar_mappable_axes_getattr(self):
        fig, ax = _scattered()
        cb = fig.colorbar(FakeMappable(ax), label="x")
        assert cb.get_label() == "x"

    def test_figure_colorbar_ax_param(self):
        fig, ax = _scattered()
        cb = fig.colorbar(None, ax=ax, label="y")
        assert cb.get_label() == "y"

    def test_figure_colorbar_kwargs_flow(self, tmp_path):
        fig, ax = _scattered()
        cb = fig.colorbar(label="z", ticks=[1.0, 2.0], location="top")
        assert cb.get_label() == "z"
        assert cb.get_ticks() == [1.0, 2.0]
        p = tmp_path / "kw.png"
        fig.savefig(str(p), dpi=60)
        fig2, ax2 = _scattered()
        fig2.colorbar()
        p2 = tmp_path / "plain.png"
        fig2.savefig(str(p2), dpi=60)
        assert p.read_bytes() != p2.read_bytes()  # top 位置差异

    def test_figure_colorbar_format_callable(self, tmp_path):
        fig, ax = _scattered()
        fig.colorbar(label="f", ticks=[1.0, 2.0],
                     format=lambda v: f"{v:.0f}")
        p = tmp_path / "ffc.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_figure_colorbar_unsupported_kwarg_typeerror(self):
        fig, ax = _scattered()
        with pytest.raises(TypeError):
            fig.colorbar(drawedges=True)  # 未接线 → 直通 Rust → TypeError 显式

    def test_figure_colorbar_cax_absorbed(self):
        # cax/use_gridspec 在 stub 层吸收（未接线——记录）——graceful 忽略
        # 不抛（mpl cax 语义子集——委派后 Rust 方法返回句柄）。
        fig, ax = _scattered()
        cb = fig.colorbar(cax=None)
        assert cb is not None

    def test_figure_colorbar_no_axes_runtime_error(self):
        fig = rsplotlib.Figure()  # 空 Figure（无轴）
        with pytest.raises(RuntimeError):
            fig.colorbar()

    def test_figure_colorbar_returns_handle_remove(self, tmp_path):
        fig, ax = _scattered()
        cb = fig.colorbar(label="rm")
        p1 = tmp_path / "r1.png"
        fig.savefig(str(p1), dpi=60)
        cb.remove()
        p2 = tmp_path / "r0.png"
        fig.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()
        assert cb.get_label() is None  # remove 后失效