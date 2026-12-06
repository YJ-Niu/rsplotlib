"""pie 扩参 + 三元组句柄回归（第五批，2026-12-06）。

对照 mpl axes/_axes.py pie（3543-3845）：
- 扩参：radius/center/counterclock/pctdistance/labeldistance（默认保持
  rsplotlib 现值 0.7/1.3——mpl 0.6/≈1.1 偏差记录）+ autopct callable
  （创建期预计算 mpl autopct(100*frac) 语义——pyplot 层 callable 直通
  修复：此前被搅成 '%1.1f%%'）。
- 返回 (wedges, texts, autotexts) 三元组句柄列表（mpl 经典契约——现代版
  mpl 返回 pc 容器对象——子集记录）。
- WedgeHandle：set_color/get_facecolor（有效色 hex——空串回退
  default_color 与渲染一致）/set_visible（多边形跳过——label/autopct 仍
  绘制）/set_explode（rsplotlib 扩展便捷件）。
- PieTextHandle：get_text/set_text（role 分派 label/autotext）。
- bounds：center±extent 公式——默认（radius=1、无 explode、labeldistance
  1.3）→ ±1.5 精确保持现状（零视觉变化守卫）。
- 句柄索引：真实 vec 索引（elements.len()）——pie 先于 bar 时 bar 句柄
  不漂移（第四批潜在 bug 修复回归）。
- 子集未接线（TypeError 显式）：shadow/wedgeprops/textprops/frame/
  rotatelabels/normalize/hatch/wedge_labels。
"""
import pytest

import rsplotlib.pyplot as plt


class TestPieParams:
    def test_pie_default_smoke(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20], labels=["A", "B", "C"])
        p = tmp_path / "smoke.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_pie_default_bounds_cover_unit_box(self):
        # 零视觉变化守卫：默认 bounds 覆盖 ±1.5（含 margin 外扩）
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20])
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        assert xlim[0] <= -1.5 and xlim[1] >= 1.5
        assert ylim[0] <= -1.5 and ylim[1] >= 1.5

    def test_pie_radius_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20])
        p0 = tmp_path / "r1.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([50, 30, 20], radius=2)
        p1 = tmp_path / "r2.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_radius_bounds(self):
        # radius=2 → extent = 2×max(1.0, 1.3)+0.2 = 2.8 → xlim 左缘 < -2.5
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20], radius=2)
        assert ax.get_xlim()[0] < -2.5

    def test_pie_center_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20])
        p0 = tmp_path / "c0.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([50, 30, 20], center=(2, 0))
        p1 = tmp_path / "c2.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_center_bounds_shift(self):
        # center=(2,0) → x bounds [0.5, 3.5]（margin 后左缘 > 0——默认约 -1.65）
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20], center=(2, 0))
        assert ax.get_xlim()[0] > 0

    def test_pie_counterclock_renders_differs(self, tmp_path):
        # 非对称数据：CW vs CCW 楔角位置镜像 → 字节差异
        fig, ax = plt.subplots()
        ax.pie([1, 2, 3], labels=["a", "b", "c"])
        p0 = tmp_path / "ccw.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([1, 2, 3], labels=["a", "b", "c"], counterclock=False)
        p1 = tmp_path / "cw.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_pctdistance_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20], autopct="%1.1f%%")
        p0 = tmp_path / "pd07.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([50, 30, 20], autopct="%1.1f%%", pctdistance=0.9)
        p1 = tmp_path / "pd09.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_labeldistance_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20], labels=["A", "B", "C"])
        p0 = tmp_path / "ld13.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([50, 30, 20], labels=["A", "B", "C"], labeldistance=1.6)
        p1 = tmp_path / "ld16.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_explode_renders_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20])
        p0 = tmp_path / "ex0.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([50, 30, 20], explode=[0.3, 0, 0])
        p1 = tmp_path / "ex3.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()


class TestAutopct:
    def test_autopct_format_string_values(self):
        # x=[50,30,20] → total=100 → pct 50/30/20 → 启发式 '{:.1}%'
        fig, ax = plt.subplots()
        _, _, autotexts = ax.pie([50, 30, 20], autopct="%1.1f%%")
        assert [t.get_text() for t in autotexts] == ["50.0%", "30.0%", "20.0%"]

    def test_autopct_callable_module_level(self):
        # pyplot 层 callable 直通修复（此前被搅成 '%1.1f%%'）
        fig, ax = plt.subplots()
        _, _, autotexts = plt.pie(
            [50, 30, 20], autopct=lambda p: f"p={p:.0f}"
        )
        assert [t.get_text() for t in autotexts] == ["p=50", "p=30", "p=20"]

    def test_autopct_callable_oo_path(self):
        fig, ax = plt.subplots()
        _, _, autotexts = ax.pie([50, 30, 20], autopct=lambda p: f"{p:.1f}%")
        assert [t.get_text() for t in autotexts] == ["50.0%", "30.0%", "20.0%"]

    def test_autopct_true_default_format(self):
        # 既有约定保持：True → '%1.1f%%'
        fig, ax = plt.subplots()
        _, _, autotexts = plt.pie([50, 30, 20], autopct=True)
        assert [t.get_text() for t in autotexts] == ["50.0%", "30.0%", "20.0%"]

    def test_autopct_false_no_autotexts(self):
        fig, ax = plt.subplots()
        _, _, autotexts = plt.pie([50, 30, 20], autopct=False)
        assert autotexts == []

    def test_autopct_non_callable_typeerror(self):
        # int 既非 str 亦非 callable → pyo3 TypeError 传播
        fig, ax = plt.subplots()
        with pytest.raises(TypeError):
            ax.pie([50, 30, 20], autopct=123)

    def test_autopct_render_differs(self, tmp_path):
        fig, ax = plt.subplots()
        ax.pie([50, 30, 20])
        p0 = tmp_path / "noap.png"
        fig.savefig(str(p0), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.pie([50, 30, 20], autopct="%1.1f%%")
        p1 = tmp_path / "ap.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()


class TestReturnTripleAndHandles:
    def test_return_triple_structure(self):
        fig, ax = plt.subplots()
        wedges, texts, autotexts = ax.pie([50, 30, 20], labels=["A", "B", "C"],
                                          autopct="%1.1f%%")
        assert len(wedges) == 3 and len(texts) == 3 and len(autotexts) == 3
        # 无 labels/autopct → 对应列表空（mpl 语义）
        _, texts2, autotexts2 = ax.pie([50, 30, 20])
        assert texts2 == [] and autotexts2 == []

    def test_wedge_color_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        wedges, _, _ = ax.pie([50, 30, 20])
        p0 = tmp_path / "w0.png"
        fig.savefig(str(p0), dpi=60)
        wedges[0].set_color("red")
        p1 = tmp_path / "w1.png"
        fig.savefig(str(p1), dpi=60)
        assert wedges[0].get_facecolor() == "#ff0000"
        assert wedges[0].get_color() == "#ff0000"  # 别名
        assert p0.read_bytes() != p1.read_bytes()

    def test_wedge_independent_per_position(self):
        fig, ax = plt.subplots()
        wedges, _, _ = ax.pie([50, 30, 20])
        wedges[0].set_color("red")
        assert wedges[1].get_facecolor() != "#ff0000"
        assert wedges[2].get_facecolor() != "#ff0000"

    def test_wedge_visible_skip_polygon(self, tmp_path):
        fig, ax = plt.subplots()
        wedges, _, _ = ax.pie([50, 30, 20])
        p0 = tmp_path / "v1.png"
        fig.savefig(str(p0), dpi=60)
        wedges[0].set_visible(False)
        p1 = tmp_path / "v0.png"
        fig.savefig(str(p1), dpi=60)
        assert wedges[0].get_visible() is False
        assert p0.read_bytes() != p1.read_bytes()

    def test_wedge_explode_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        wedges, _, _ = ax.pie([50, 30, 20])
        p0 = tmp_path / "e0.png"
        fig.savefig(str(p0), dpi=60)
        wedges[1].set_explode(0.5)
        p1 = tmp_path / "e1.png"
        fig.savefig(str(p1), dpi=60)
        assert wedges[1].get_explode() == 0.5
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_text_label_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        _, texts, _ = ax.pie([50, 30, 20], labels=["A", "B", "C"])
        p0 = tmp_path / "t0.png"
        fig.savefig(str(p0), dpi=60)
        assert texts[0].get_text() == "A"
        texts[0].set_text("Z")
        p1 = tmp_path / "t1.png"
        fig.savefig(str(p1), dpi=60)
        assert texts[0].get_text() == "Z"
        assert p0.read_bytes() != p1.read_bytes()

    def test_pie_text_autotext_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        _, _, autotexts = ax.pie([50, 30, 20], autopct="%1.1f%%")
        p0 = tmp_path / "a0.png"
        fig.savefig(str(p0), dpi=60)
        autotexts[0].set_text("X")
        p1 = tmp_path / "a1.png"
        fig.savefig(str(p1), dpi=60)
        assert autotexts[0].get_text() == "X"
        assert p0.read_bytes() != p1.read_bytes()

    def test_handles_after_cla_invalid(self):
        # cla 清元素 → 句柄失效安全（get None / set no-op——Text 同款约束）
        fig, ax = plt.subplots()
        wedges, texts, autotexts = ax.pie([50, 30, 20], labels=["A"],
                                         autopct="%1.1f%%")
        ax.cla()
        assert wedges[0].get_facecolor() is None
        assert texts[0].get_text() is None
        assert autotexts[0].get_text() is None
        wedges[0].set_color("red")  # no-op — 不崩溃
        assert wedges[0].get_facecolor() is None

    def test_handles_bar_after_pie_no_drift(self):
        # 第四批潜在 bug 修复回归：pie 不增 element_count → bar 句柄若用
        # element_count 会漂移到 pie 元素；修复后（elements.len()-1）bar
        # 句柄正确作用于 bar。
        fig, ax = plt.subplots()
        wedges, _, _ = ax.pie([50, 30, 20])
        bars = ax.bar([0, 1], [1, 2])
        bars[0].set_color("red")
        assert bars[0].get_facecolor() == "#ff0000"  # 作用于 bar
        assert wedges[0].get_facecolor() != "#ff0000"  # pie 未受染


class TestModuleLevelAndSubset:
    def test_module_level_pie_returns_triple(self):
        # _route_to_ax 返回语义（第四批）：plt.pie 返回三元组（mpl 方向）
        fig, ax = plt.subplots()
        result = plt.pie([50, 30, 20], labels=["A", "B", "C"])
        assert isinstance(result, tuple) and len(result) == 3
        wedges, texts, _ = result
        assert len(wedges) == 3 and len(texts) == 3

    def test_module_level_new_params(self):
        fig, ax = plt.subplots()
        wedges, texts, autotexts = plt.pie(
            [50, 30, 20], labels=["A", "B", "C"], autopct="%1.1f%%",
            radius=1.5, center=(1, 0), counterclock=False,
            pctdistance=0.8, labeldistance=1.4,
        )
        assert len(wedges) == 3 and len(texts) == 3 and len(autotexts) == 3

    def test_unsupported_param_typeerror_oo(self):
        # shadow/wedgeprops 等无对应参数 → pyo3 签名 TypeError 显式
        fig, ax = plt.subplots()
        with pytest.raises(TypeError):
            ax.pie([50, 30, 20], shadow=True)
        with pytest.raises(TypeError):
            ax.pie([50, 30, 20], wedgeprops={"lw": 2})