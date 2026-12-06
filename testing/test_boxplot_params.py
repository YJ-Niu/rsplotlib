"""boxplot 扩参 + dict 返回句柄回归（第六批，2026-12-06）。

对照 mpl axes/_axes.py boxplot（4369-4378 签名 / 5079 bxp 返回
dict(whiskers=..., caps=..., boxes=..., ...)）：
- 扩参：positions/widths（广播——默认 1..n / 0.6）、whis（标量须栏
  因子——tuple 未接线）、showfliers。
- **vert=False 真实接线**（历史偏差：参数接受但渲染恒竖直——本批
  修复——hist swap 先例）。
- whisker 语义 = fence 内最远数据点（mpl——此前 clamp min/max 可致
  须线落在无数据位置）；fliers 渲染补全（mpl showfliers 默认 true——
  此前完全缺失）。
- dict 返回（mpl bxp 契约——子集）：'boxes'/'medians' = BoxPlotHandle
  句柄列表（boxes: color/linewidth/visible；medians: 仅 color——linewidth/
  visible set → NotImplementedError）；'fliers'/'whiskers'/'caps'/'means' =
  空列表（无对应存储——记录）。
- 句柄索引 = 真实 vec 索引（elements.len()——boxplot 不增
  element_count——bar-after-boxplot 漂移回归）。
- bounds：horizontal 轴互换 + positions 覆盖（默认并集与现状一致）。
"""
import pytest

import rsplotlib.pyplot as plt

D1 = [1, 2, 3, 4, 5]
D2 = [2, 3, 4, 5, 6]
D3 = [3, 4, 5, 6, 7]
D_OUTLIER = [1, 2, 3, 4, 5, 10]  # fence_hi(1.5)=9.5 → 10 为 flier


class TestBoxplotParams:
    def test_boxplot_default_smoke(self, tmp_path):
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2, D3], labels=["a", "b", "c"])
        p = tmp_path / "smoke.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_boxplot_default_bounds(self):
        # 零视觉变化守卫：默认 xlim 覆盖 [0, n+1]（sticky+margin）、ylim 覆盖数据域
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2, D3])
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        assert xlim[0] <= 0 and xlim[1] >= 4  # n+1 = 4
        assert ylim[0] <= 0 and ylim[1] >= 7  # 数据 max=7（sticky y_min=0）

    def test_boxplot_positions_render_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "p_default.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.boxplot([D1, D2, D3], positions=[1, 3, 5])
        p1 = tmp_path / "p_spread.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_boxplot_positions_bounds(self):
        # positions=[5,6] → x 覆盖 6.3 > 默认 n+1=3（n=2）
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2], positions=[5, 6])
        assert ax.get_xlim()[1] > 6

    def test_boxplot_widths_render_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "w_default.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.boxplot([D1, D2, D3], widths=1.2)
        p1 = tmp_path / "w_wide.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_boxplot_whis_render_differs(self, tmp_path):
        # whis=100 → fence 扩至 305 → whisker 伸到 10 + flier 消失 → 字节必异
        fig, ax = plt.subplots()
        ax.boxplot([D_OUTLIER])
        p0 = tmp_path / "whis15.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.boxplot([D_OUTLIER], whis=100)
        p1 = tmp_path / "whis100.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_boxplot_showfliers_false_differs(self, tmp_path):
        # 默认渲染 flier（补全）；showfliers=False → flier 消失 → 字节异
        fig, ax = plt.subplots()
        ax.boxplot([D_OUTLIER])
        p0 = tmp_path / "fl_on.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.boxplot([D_OUTLIER], showfliers=False)
        p1 = tmp_path / "fl_off.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_boxplot_horizontal_render_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "v.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.boxplot([D1, D2, D3], vert=False)
        p1 = tmp_path / "h.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_boxplot_horizontal_bounds_swap(self):
        # vert=False：数据→x（xlim[1] > 7）、positions→y（ylim[1] > 3）
        # ——竖直时 xlim[1] ≈ n+1+margin ≈ 4.2 < 7，判据决定性
        fig, ax = plt.subplots()
        ax.boxplot([D1, D2, D3], vert=False)
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        assert xlim[1] > 7
        assert ylim[1] > 3


class TestBoxplotDictAndHandles:
    def test_dict_keys_and_lengths(self):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        assert isinstance(bp, dict)
        assert set(bp.keys()) >= {"boxes", "medians", "fliers", "whiskers", "caps", "means"}
        assert len(bp["boxes"]) == 3 and len(bp["medians"]) == 3
        assert bp["fliers"] == [] and bp["whiskers"] == []
        assert bp["caps"] == [] and bp["means"] == []

    def test_box_handle_color_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "hc0.png"
        fig.savefig(str(p0), dpi=60)
        bp["boxes"][0].set_color("red")
        p1 = tmp_path / "hc1.png"
        fig.savefig(str(p1), dpi=60)
        assert bp["boxes"][0].get_facecolor() == "#ff0000"
        assert bp["boxes"][0].get_color() == "#ff0000"  # 别名
        assert p0.read_bytes() != p1.read_bytes()

    def test_box_handle_independent_per_box(self):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        bp["boxes"][0].set_color("red")
        assert bp["boxes"][1].get_facecolor() != "#ff0000"
        assert bp["boxes"][2].get_facecolor() != "#ff0000"

    def test_box_handle_linewidth(self, tmp_path):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "lw0.png"
        fig.savefig(str(p0), dpi=60)
        bp["boxes"][0].set_linewidth(6.0)
        p1 = tmp_path / "lw1.png"
        fig.savefig(str(p1), dpi=60)
        assert bp["boxes"][0].get_linewidth() == 6.0
        assert p0.read_bytes() != p1.read_bytes()

    def test_box_handle_visible(self, tmp_path):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "vi1.png"
        fig.savefig(str(p0), dpi=60)
        bp["boxes"][0].set_visible(False)
        p1 = tmp_path / "vi0.png"
        fig.savefig(str(p1), dpi=60)
        assert bp["boxes"][0].get_visible() is False
        assert p0.read_bytes() != p1.read_bytes()

    def test_median_handle_color(self, tmp_path):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        p0 = tmp_path / "md0.png"
        fig.savefig(str(p0), dpi=60)
        bp["medians"][0].set_color("red")
        p1 = tmp_path / "md1.png"
        fig.savefig(str(p1), dpi=60)
        assert bp["medians"][0].get_facecolor() == "#ff0000"
        assert p0.read_bytes() != p1.read_bytes()

    def test_median_handle_unsupported_explicit(self):
        # medians linewidth/visible 未接线 → set 显式 NotImplementedError（P0-10 先例）
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2, D3])
        med = bp["medians"][0]
        with pytest.raises(NotImplementedError):
            med.set_linewidth(3.0)
        with pytest.raises(NotImplementedError):
            med.set_visible(False)
        assert med.get_linewidth() is None
        assert med.get_visible() is None

    def test_handles_after_cla_invalid(self):
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2])
        ax.cla()
        assert bp["boxes"][0].get_facecolor() is None
        assert bp["medians"][0].get_facecolor() is None
        bp["boxes"][0].set_color("red")  # no-op — 不崩溃
        assert bp["boxes"][0].get_facecolor() is None


class TestModuleLevelAndDrift:
    def test_module_level_returns_dict(self):
        # _route_to_ax 返回语义：plt.boxplot 返回 dict（mpl 方向）
        fig, ax = plt.subplots()
        result = plt.boxplot([D1, D2, D3])
        assert isinstance(result, dict)
        assert len(result["boxes"]) == 3

    def test_module_level_new_params(self):
        fig, ax = plt.subplots()
        bp = plt.boxplot([D1, D2], positions=[1, 3], widths=0.8,
                          whis=2.0, showfliers=False)
        assert isinstance(bp, dict) and len(bp["boxes"]) == 2

    def test_handles_bar_after_boxplot_no_drift(self):
        # boxplot 不增 element_count → bar 句柄若用 element_count 会漂移到
        # boxplot 元素（set_color no-op + get None）；修复后正确作用于 bar。
        fig, ax = plt.subplots()
        bp = ax.boxplot([D1, D2])
        bars = ax.bar([0, 1], [1, 2])
        bars[0].set_color("red")
        assert bars[0].get_facecolor() == "#ff0000"  # 作用于 bar
        assert bp["boxes"][0].get_facecolor() != "#ff0000"  # box 未受染