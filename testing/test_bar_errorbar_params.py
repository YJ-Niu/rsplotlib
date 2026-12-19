"""bar/barh/errorbar 扩参 + BarHandle 句柄回归（第四批，2026-12-06）。

对照 mpl axes/_axes.py（bar:2308 / errorbar:3981）：
- bar: bottom（标量或逐柱序列广播——显式影响自动缩放；默认隐含 0 + sticky
  基线零视觉变化）、edgecolor/linewidth（逐柱描边——默认空 = 不描边）。
- BarHandle（mpl BarContainer 子集——Python list）：len/index/迭代 + 逐柱
  get/set；mpl Rectangle 语义：get_x/get_y = 左下角；set_height/set_width/
  set_x/set_y；set_color（= 同设填充与描边）/set_facecolor/set_edgecolor/
  set_linewidth/set_visible；cla 后句柄失效（get None / set no-op）。
- barh: left 对称；errorbar: ecolor/elinelinewidth/capthick（默认随
  color/1.0/1.0）。
- _route_to_ax 返回语义：plt.bar/barh 返回句柄列表（mpl 方向——此前恒返
  figure）。
- pie/boxplot 顺延下一批（不在本批）。
"""
import pytest

import rsplotlib.pyplot as plt


class TestBarParams:
    def test_bar_default_renders_smoke(self, tmp_path):
        fig, ax = plt.subplots()
        ax.bar([0, 1, 2], [1, 2, 3])
        p = tmp_path / "smoke.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_bar_default_ylim_sticky_zero(self):
        # 零视觉变化守卫：默认柱 sticky 基线 0（ylim[0] == 0.0）
        fig, ax = plt.subplots()
        ax.bar([0, 1, 2], [1, 2, 3])
        assert ax.get_ylim()[0] == 0.0

    def test_bar_bottom_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.bar([0, 1, 2], [1, 2, 3])
        p0 = tmp_path / "base.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.bar([0, 1, 2], [1, 2, 3], bottom=5)
        p1 = tmp_path / "bottom.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_bar_bottom_bounds_participate(self):
        # 显式 bottom 参与自动缩放（sticky 解除——ylim[0] ≈ bottom - margin；
        # 默认路径为 0.0——决定性区分）
        fig, ax = plt.subplots()
        ax.bar([0, 1, 2], [1, 2, 3], bottom=5)
        ylim = ax.get_ylim()
        assert 4.0 < ylim[0] < 5.0

    def test_bar_bottom_sequence_broadcast(self, tmp_path):
        fig, ax = plt.subplots()
        ax.bar([0, 1, 2], [1, 2, 3], bottom=[2, 4, 6])  # 逐柱序列
        p0 = tmp_path / "seq.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.bar([0, 1, 2], [1, 2, 3], bottom=2)  # 标量广播
        p1 = tmp_path / "scalar.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_bar_bottom_wrong_len_valueerror(self):
        fig, ax = plt.subplots()
        with pytest.raises(ValueError):
            ax.bar([0, 1], [1, 2], bottom=[1, 2, 3])  # 长度 3 ≠ 2 柱

    def test_bar_edgecolor_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.bar([0, 1], [1, 2])
        p0 = tmp_path / "plain.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.bar([0, 1], [1, 2], edgecolor="red")
        p1 = tmp_path / "edge.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_bar_linewidth_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.bar([0, 1], [1, 2], edgecolor="red")
        p0 = tmp_path / "lw1.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.bar([0, 1], [1, 2], edgecolor="red", linewidth=4)
        p1 = tmp_path / "lw4.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_bar_categorical_with_new_params(self, tmp_path):
        # 类别型 x 与新参共存（刻度标签仍接线 + 句柄返回）
        fig, ax = plt.subplots()
        bars = ax.bar(["A", "B", "C"], [1, 2, 3], edgecolor="red")
        p = tmp_path / "cat.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists()
        assert len(bars) == 3
        assert ax.xaxis.get_majorticklabels() == ["A", "B", "C"]


class TestBarHandle:
    def test_returns_handle_list(self):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 10, 20], [2, 4, 6], width=1.0)
        assert isinstance(bars, list)
        assert len(bars) == 3
        assert [b.get_height() for b in bars] == [2.0, 4.0, 6.0]

    def test_handle_get_geometry_mpl_semantics(self):
        # mpl Rectangle 语义：get_x = 左下角 = 中心 - 宽/2；get_y = 基线
        fig, ax = plt.subplots()
        bars = ax.bar([0, 10], [2, 4], width=1.0)
        h = bars[1]
        assert h.get_height() == 4.0
        assert h.get_width() == 1.0
        assert h.get_x() == 9.5
        assert h.get_y() == 0.0

    def test_handle_set_height_renders(self, tmp_path):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3])
        p0 = tmp_path / "before.png"
        fig.savefig(str(p0), dpi=60)
        bars[0].set_height(8)
        p1 = tmp_path / "after.png"
        fig.savefig(str(p1), dpi=60)
        assert bars[0].get_height() == 8.0
        assert p0.read_bytes() != p1.read_bytes()

    def test_handle_set_width_bounds(self):
        # set_width → bounds 变化（柱加宽 → xlim 左缘外扩）
        fig, ax = plt.subplots()
        bars = ax.bar([0, 10], [2, 3], width=1.0)
        xlim_before = ax.get_xlim()
        bars[0].set_width(6.0)
        assert bars[0].get_width() == 6.0
        assert ax.get_xlim()[0] < xlim_before[0]

    def test_handle_set_x_bounds(self):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 10], [2, 3], width=1.0)
        xlim_before = ax.get_xlim()
        bars[1].set_x(30)  # 左下角 → 中心 30.5
        assert bars[1].get_x() == 30.0
        assert ax.get_xlim()[1] > xlim_before[1]

    def test_handle_set_y_releases_sticky(self):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3])
        assert ax.get_ylim()[0] == 0.0  # 默认 sticky 基线
        bars[0].set_y(5)
        bars[1].set_y(5)  # 双柱显式（单柱时另一柱隐含 0 仍参与 bounds）
        assert bars[0].get_y() == 5.0
        ylim = ax.get_ylim()
        assert 4.0 < ylim[0] < 5.0

    def test_handle_set_color_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3])
        p0 = tmp_path / "plain.png"
        fig.savefig(str(p0), dpi=60)
        bars[0].set_color("red")
        p1 = tmp_path / "red.png"
        fig.savefig(str(p1), dpi=60)
        assert bars[0].get_facecolor() == "#ff0000"
        assert bars[0].get_color() == "#ff0000"  # 别名
        assert bars[0].get_edgecolor() == "#ff0000"  # set_color 同设描边
        assert p0.read_bytes() != p1.read_bytes()

    def test_handle_set_edgecolor(self, tmp_path):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3])
        p0 = tmp_path / "plain.png"
        fig.savefig(str(p0), dpi=60)
        bars[0].set_edgecolor("blue")
        p1 = tmp_path / "blue.png"
        fig.savefig(str(p1), dpi=60)
        assert bars[0].get_edgecolor() == "#0000ff"
        assert p0.read_bytes() != p1.read_bytes()

    def test_handle_get_edgecolor_fallback_facecolor(self):
        # 未设描边 → get_edgecolor 回退填充色（mpl 默认 ec≈fc 视觉等价）
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3], color="green")
        assert bars[0].get_facecolor() == "#008000"
        assert bars[0].get_edgecolor() == bars[0].get_facecolor()

    def test_handle_set_linewidth(self):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3], edgecolor="red")
        assert bars[0].get_linewidth() == 1.0  # 默认
        bars[0].set_linewidth(3.5)
        assert bars[0].get_linewidth() == 3.5

    def test_handle_set_visible(self, tmp_path):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3])
        ax.plot([0, 1], [0, 0])  # 参考线：柱隐藏后画面非全空
        p0 = tmp_path / "vis.png"
        fig.savefig(str(p0), dpi=60)
        bars[0].set_visible(False)
        p1 = tmp_path / "hidden.png"
        fig.savefig(str(p1), dpi=60)
        assert bars[0].get_visible() is False
        assert p0.read_bytes() != p1.read_bytes()
        bars[0].set_visible(True)
        p2 = tmp_path / "vis2.png"
        fig.savefig(str(p2), dpi=60)
        assert p0.read_bytes() == p2.read_bytes()  # 恢复 = 基线（同图确定性）

    def test_handle_independent_per_bar(self):
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1, 2], [1, 2, 3])
        bars[0].set_color("red")
        assert bars[0].get_facecolor() == "#ff0000"
        assert bars[1].get_facecolor() != "#ff0000"
        assert bars[2].get_facecolor() != "#ff0000"

    def test_handle_after_cla_invalid(self):
        # cla 清元素 → 句柄失效安全（get None / set no-op——Text 同款约束）
        fig, ax = plt.subplots()
        bars = ax.bar([0, 1], [2, 3])
        ax.cla()
        assert bars[0].get_height() is None
        bars[0].set_height(9)  # no-op — 不崩溃
        assert bars[0].get_height() is None


class TestBarhParams:
    def test_barh_left_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.barh([0, 1], [3, 4], height=0.5)
        p0 = tmp_path / "base.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.barh([0, 1], [3, 4], height=0.5, left=2)
        p1 = tmp_path / "left.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_barh_handle_geometry(self):
        # mpl Rectangle 语义：get_x = left 起点；get_y = 中心 - 厚/2
        fig, ax = plt.subplots()
        bars = ax.barh([0, 10], [3, 4], height=0.5, left=2)
        h = bars[1]
        assert h.get_x() == 2.0
        assert h.get_width() == 4.0
        assert h.get_height() == 0.5
        assert h.get_y() == 9.75

    def test_barh_handle_set_visible(self, tmp_path):
        fig, ax = plt.subplots()
        bars = ax.barh([0, 1], [3, 4], height=0.5)
        p0 = tmp_path / "vis.png"
        fig.savefig(str(p0), dpi=60)
        bars[0].set_visible(False)
        p1 = tmp_path / "hidden.png"
        fig.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()


class TestErrorbarParams:
    def _eb(self, ax, **kw):
        ax.errorbar([0, 1, 2], [1, 2, 3], yerr=0.5, **kw)

    def test_errorbar_default_smoke(self, tmp_path):
        fig, ax = plt.subplots()
        self._eb(ax)
        p = tmp_path / "eb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_errorbar_ecolor_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        self._eb(ax)
        p0 = tmp_path / "plain.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        self._eb(ax2, ecolor="red")
        p1 = tmp_path / "ecolor.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_errorbar_elinewidth_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        self._eb(ax)
        p0 = tmp_path / "plain.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        self._eb(ax2, elinewidth=4)
        p1 = tmp_path / "lw.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_errorbar_capthick_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        self._eb(ax)
        p0 = tmp_path / "plain.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        self._eb(ax2, capthick=4)  # 端帽线宽 4 vs 默认 1
        p1 = tmp_path / "cap.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_errorbar_module_level_params(self, tmp_path):
        fig, ax = plt.subplots()
        plt.errorbar([0, 1], [1, 2], yerr=0.3, ecolor="red", elinewidth=2, capthick=3)
        p = tmp_path / "mod.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists()

    def test_errorbar_returns_container(self):
        # 第二十一批：mpl ErrorbarContainer 契约（container.py:139——lines
        # 元组本身 + has_xerr/has_yerr + label——rsplotlib 单元素 parts 子集
        # 记录——旧 test_errorbar_returns_none 钉 None 契约——更新为容器
        # 契约（mpl-faithful 行为变化——合法））。
        fig, ax = plt.subplots()
        container = ax.errorbar([0, 1], [1, 2], yerr=0.1)
        assert container is not None
        assert container.has_yerr and not container.has_xerr
        assert len(container) == 3


class TestModuleLevelReturns:
    def test_plt_bar_returns_handles(self):
        # _route_to_ax 返回语义（第四批）：plt.bar 返回句柄列表（mpl 方向）
        fig, ax = plt.subplots()
        bars = plt.bar([0, 1, 2], [1, 2, 3])
        assert isinstance(bars, list)
        assert len(bars) == 3
        assert bars[0].get_height() == 1.0

    def test_plt_barh_returns_handles(self):
        fig, ax = plt.subplots()
        bars = plt.barh([0, 1], [2, 3], left=1)
        assert isinstance(bars, list)
        assert len(bars) == 2
        assert bars[0].get_x() == 1.0