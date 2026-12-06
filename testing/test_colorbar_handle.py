"""colorbar 句柄对象化回归（第七批，2026-12-06）。

对照 mpl colorbar.py Colorbar API（set_label@981/set_ticks@895/
get_ticks@920/remove@1046）：
- plt.colorbar 此前恒返 None（gap：mpl 返回 Colorbar）——第七批修复：
  返回 ColorbarHandle（parent=Axes 引用——colorbar 每 Axes 单一故无需
  索引，比 BarHandle 族更简）。
- 句柄方法：set_label/get_label（空串=未设置 → None——Option 语义）/
  set_ticks/get_ticks（子集 = 仅显式设置的 ticks，自动刻度渲染期计算
  → None；labels/minor kwargs → TypeError 显式——P0-10 先例）/remove
  （Axes.colorbar=None——渲染/布局自动跳过；remove 后读 None/写 no-op）。
- enable_colorbar/enable_colorbar_ex 改返句柄（mpl 方向——Rust OO 路径；
  调用点核查：无 Rust 内部调用者——仅 Python getattr——返回类型变更零风险）。
- 单一 colorbar 语义：同 Axes 两次 colorbar 共享同一 ColorbarSpec（后创建
  覆盖配置——句柄同引用——现状记录）。
- 顺延（记录）：format Formatter 实例/callable（draw_colorbar 纯渲染函数
  无 py 管道——后续批）、cax（仍忽略——无独立轴模型）、Figure.colorbar
  入口、set_alpha/set_ticklabels/minorticks/几何 setter。
"""
import pytest

import rsplotlib.pyplot as plt


def _scatter_fig():
    """scatter 数值上色图（mappable 元数据记录 → colorbar 数据源）。"""
    fig, ax = plt.subplots()
    plt.scatter([1, 2, 3], [1, 2, 3], c=[1.0, 2.0, 3.0], cmap="viridis")
    return fig, ax


class TestColorbarHandleReturn:
    def test_pyplot_colorbar_returns_handle(self):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        assert cb is not None  # 此前恒 None——第七批修复
        assert hasattr(cb, "set_label") and hasattr(cb, "remove")

    def test_enable_colorbar_ex_returns_handle(self):
        fig, ax = _scatter_fig()
        cb = ax.enable_colorbar_ex(label="pre-set")
        assert cb.get_label() == "pre-set"

    def test_enable_colorbar_returns_handle(self):
        fig, ax = _scatter_fig()
        cb = ax.enable_colorbar()
        assert cb is not None and cb.get_label() is None


class TestColorbarHandleMethods:
    def test_label_roundtrip_and_render(self, tmp_path):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        p0 = tmp_path / "lb0.png"
        fig.savefig(str(p0), dpi=60)
        cb.set_label("value")
        p1 = tmp_path / "lb1.png"
        fig.savefig(str(p1), dpi=60)
        assert cb.get_label() == "value"
        assert p0.read_bytes() != p1.read_bytes()

    def test_label_default_none(self):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        assert cb.get_label() is None  # 空串 = 未设置

    def test_label_set_twice_last_wins(self):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        cb.set_label("a")
        cb.set_label("b")
        assert cb.get_label() == "b"

    def test_ticks_roundtrip_and_render(self, tmp_path):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        p0 = tmp_path / "tk0.png"
        fig.savefig(str(p0), dpi=60)
        cb.set_ticks([1.0, 2.0, 3.0])
        p1 = tmp_path / "tk1.png"
        fig.savefig(str(p1), dpi=60)
        assert cb.get_ticks() == [1.0, 2.0, 3.0]
        assert p0.read_bytes() != p1.read_bytes()

    def test_ticks_default_none_auto(self):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        assert cb.get_ticks() is None  # 自动刻度不存储

    def test_ticks_labels_kwarg_typeerror(self):
        # mpl set_ticks(ticks, labels=...)——labels 未接线 → pyo3 签名
        # TypeError 显式（P0-10 先例）
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        with pytest.raises(TypeError):
            cb.set_ticks([1.0, 2.0], labels=["a", "b"])

    def test_remove_hides_colorbar(self, tmp_path):
        fig, ax = _scatter_fig()
        cb = plt.colorbar()
        p0 = tmp_path / "rm1.png"
        fig.savefig(str(p0), dpi=60)
        cb.remove()
        p1 = tmp_path / "rm0.png"
        fig.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()  # colorbar 消失
        assert cb.get_label() is None  # remove 后读取 None
        cb.set_label("x")  # no-op — 不崩溃
        assert cb.get_label() is None

    def test_kwargs_flow_to_handle(self):
        # plt.colorbar(label=..., ticks=...) kwargs → 句柄读取往返
        fig, ax = _scatter_fig()
        cb = plt.colorbar(label="cb-label", ticks=[1.0, 3.0])
        assert cb.get_label() == "cb-label"
        assert cb.get_ticks() == [1.0, 3.0]

    def test_single_colorbar_shared_spec(self):
        # 同 Axes 两次 colorbar → 共享同一 ColorbarSpec（单一 colorbar
        # 语义——现状记录：后创建覆盖配置，句柄同引用）
        fig, ax = _scatter_fig()
        cb1 = plt.colorbar()
        cb2 = plt.colorbar()
        cb1.set_label("shared")
        assert cb2.get_label() == "shared"

    def test_colorbar_smoke_render(self, tmp_path):
        # colorbar 全链路回归 smoke（渲染/布局/刻度格式不变更守卫）
        fig, ax = _scatter_fig()
        cb = plt.colorbar(location="right", label="v", format="%.1f",
                           ticks=[1.0, 2.0])
        p = tmp_path / "cb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0