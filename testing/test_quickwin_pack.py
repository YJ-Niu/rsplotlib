"""快速收益包回归（第十批，2026-12-06）——3 小项。

对照 mpl：axhline@749（xmin/xmax axes fraction——get_yaxis_transform）/
set_title@139（fontdict→update + y axes fraction 默认 1.0）/
grid@_base.py:3405（which='major' 默认）。
- ① axhline/axvline axes-fraction：xmin/xmax（ymin/ymax）= axes fraction
  跨距——渲染期 against bounds 解析（draw-time 语义）；None = 全幅现状；
  bounds 不变（fraction 不参与 x/y 范围）；hlines/vlines 数据端点回归。
- ② set_title fontdict（fontsize/color/family 提取——平铺优先）+ y
  （axes fraction——y=1.0 ≡ 默认 y_max 字节级一致——零变化守卫）；
  family 无条件赋值清除偏差修复（if-let——未给定不触碰）；plt.title y
  转发（此前 kwargs 静默吞）。
- ③ grid which：'minor'/'both' → minor 网格（镜像 minorticks_on——
  mesh 派生双向）；None/'major' 不触碰（零变化默认）；无效值静默忽略；
  minor 刻度默认 = 主刻度四等分（AutoMinorLocator 语义——第三批）。
"""
import pytest

import rsplotlib.pyplot as plt


class TestAxhlineFraction:
    def test_axhline_default_smoke(self, tmp_path):
        fig, ax = plt.subplots()
        ax.axhline(0.5)
        p = tmp_path / "default.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_axhline_fraction_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.axhline(0.5)
        p0 = tmp_path / "full.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.axhline(0.5, xmin=0.25, xmax=0.75)
        p1 = tmp_path / "frac.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_axhline_fraction_bounds_unchanged(self):
        # fraction 不参与 bounds（与全幅同语义——xlim 一致）
        fig, ax = plt.subplots()
        ax.axhline(0.5)
        x_default = ax.get_xlim()
        fig2, ax2 = plt.subplots()
        ax2.axhline(0.5, xmin=0.25, xmax=0.75)
        assert ax2.get_xlim() == x_default

    def test_axhline_one_sided_mpl_default_fill(self):
        # 仅 xmin → xmax 补 1.0（mpl 默认）——bounds 不变
        fig, ax = plt.subplots()
        ax.axhline(0.5, xmin=0.3)
        fig2, ax2 = plt.subplots()
        ax2.axhline(0.5)
        assert ax.get_xlim() == ax2.get_xlim()

    def test_axvline_fraction_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.axvline(0.5)
        p0 = tmp_path / "vf.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.axvline(0.5, ymin=0.2, ymax=0.6)
        p1 = tmp_path / "vc.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_hlines_data_endpoints_regression(self):
        # hlines 数据端点语义回归（x_frac None——bounds 参与数据端点）
        fig, ax = plt.subplots()
        ax.hlines([1, 2], xmin=0, xmax=5)
        assert ax.get_xlim()[1] >= 5

    def test_module_level_axhline_fraction(self):
        # 模块层直通——不崩溃（smoke）
        fig, ax = plt.subplots()
        plt.axhline(0.5, xmin=0.25, xmax=0.75, color="red")


class TestSetTitleFontdictY:
    def test_set_title_fontdict_fontsize_bytes(self, tmp_path):
        fig, ax = plt.subplots()
        ax.set_title("t")
        p0 = tmp_path / "d.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.set_title("t", fontdict={"fontsize": 18})
        p1 = tmp_path / "fd.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_set_title_fontdict_color_bytes(self, tmp_path):
        fig, ax = plt.subplots()
        ax.set_title("t")
        p0 = tmp_path / "d.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.set_title("t", fontdict={"color": "red"})
        p1 = tmp_path / "c.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_set_title_fontdict_family_smoke(self):
        fig, ax = plt.subplots()
        ax.set_title("t", fontdict={"family": "Courier"})  # 不崩溃

    def test_set_title_flat_overrides_fontdict_smoke(self):
        fig, ax = plt.subplots()
        ax.set_title("t", fontdict={"fontsize": 18}, fontsize=24)  # 平铺优先

    def test_set_title_y_fraction_bytes(self, tmp_path):
        fig, ax = plt.subplots()
        ax.set_title("t")
        p0 = tmp_path / "d.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.set_title("t", y=0.9)
        p1 = tmp_path / "y.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_set_title_y_one_equals_default_bytes(self, tmp_path):
        # 零变化守卫：y=1.0（mpl 默认）≡ 未给 y —— 字节级一致
        fig, ax = plt.subplots()
        ax.set_title("t")
        p0 = tmp_path / "none.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.set_title("t", y=1.0)
        p1 = tmp_path / "one.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() == p1.read_bytes()

    def test_set_title_y_none_equals_default_bytes(self, tmp_path):
        fig, ax = plt.subplots()
        ax.set_title("t", y=None)
        p0 = tmp_path / "none.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.set_title("t")
        p1 = tmp_path / "plain.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() == p1.read_bytes()

    def test_plt_title_y_forward(self, tmp_path):
        # plt.title y 转发（此前 kwargs 静默吞）
        fig, ax = plt.subplots()
        plt.title("t")
        p0 = tmp_path / "d.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        plt.title("t", y=0.85)
        p1 = tmp_path / "y.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_plt_title_fontdict_regression(self):
        # Python 层 fontdict 平铺路径回归（Rust fontdict 新增不影响）
        fig, ax = plt.subplots()
        plt.title("t", fontdict={"size": 16, "color": "red", "family": "Courier"})


class TestGridWhich:
    def _plotted(self):
        fig, ax = plt.subplots()
        ax.plot([0, 1, 2], [0, 1, 0])
        return fig, ax

    def test_grid_which_minor_differs(self, tmp_path):
        fig, ax = self._plotted()
        ax.grid()
        p0 = tmp_path / "major.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = self._plotted()
        ax2.grid(which="minor")
        p1 = tmp_path / "minor.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_grid_which_major_equals_default_bytes(self, tmp_path):
        # 零变化守卫：which='major' ≡ 默认 —— 字节级一致
        fig, ax = self._plotted()
        ax.grid()
        p0 = tmp_path / "d.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = self._plotted()
        ax2.grid(which="major")
        p1 = tmp_path / "m.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() == p1.read_bytes()

    def test_grid_which_both_smoke(self):
        fig, ax = self._plotted()
        ax.grid(which="both")

    def test_grid_which_invalid_ignored_smoke(self):
        fig, ax = self._plotted()
        ax.grid(which="bogus")  # 静默忽略 — 不崩溃

    def test_grid_minor_equals_minorticks_on_bytes(self, tmp_path):
        # 接线一致性：which='minor' 与 minorticks_on() 同效果（mesh 派生
        # 双向开启——字节级一致）
        fig, ax = self._plotted()
        ax.grid(which="minor")
        p0 = tmp_path / "w.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = self._plotted()
        ax2.minorticks_on()
        ax2.grid()
        p1 = tmp_path / "m.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() == p1.read_bytes()

    def test_module_level_grid_which(self):
        fig, ax = plt.subplots()
        plt.grid(which="both", color="red")