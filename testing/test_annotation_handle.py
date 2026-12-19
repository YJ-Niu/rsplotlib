"""Annotation 句柄对象化回归（第八批，2026-12-06）。

对照 mpl text.py Annotation(Text, _AnnotationBase)@1910：
- ax.annotate 此前恒返 None（gap：mpl 返回 Annotation）；plt.annotate
  此前恒返 _get_figure()（bar「恒返 figure」同型 gap）——第八批修复：
  返回 AnnotationHandle（Text 族读写 + 位置 + visible + remove）。
- 句柄方法（17）：get/set_text（Bound+str 回退）、get/set_color（有效
  hex——宽松解析回退黑色与渲染一致）、get/set_fontsize、get/set_ha、
  get/set_family、get/set_position（Text@1373——xytext 语义：None = 与
  xy 同）、get/set_xy（rsplotlib 扩展——本 mpl 版本 API 面未见——记录）、
  get/set_visible（新字段——渲染跳过文本+箭头）、remove（&mut self +
  parent.take 失效——防陈旧索引误改）。
- patch 零改动：py 参 pyo3 注入（Python 侧不可见）+ _orig_annotate
  return 透传；pyplot.annotate 返回修复（mpl 方向）。
- 子集限制（记录）：set_arrowprops/va/annotation_clip 未接线；cla/
  remove 后句柄失效；移除中间元素后后续句柄索引漂移（TextHandle 同约束）。
"""
import pytest

import rsplotlib.pyplot as plt


class TestAnnotationHandleReturn:
    def test_ax_annotate_returns_handle(self):
        fig, ax = plt.subplots()
        h = ax.annotate("note", xy=(1, 2))
        assert h is not None  # 此前恒 None
        assert hasattr(h, "set_text") and hasattr(h, "remove")

    def test_plt_annotate_returns_handle(self):
        fig, ax = plt.subplots()
        h = plt.annotate("note", xy=(1, 2))
        assert h is not None  # 此前恒返 _get_figure()
        assert hasattr(h, "get_text")


class TestAnnotationHandleMethods:
    def test_text_roundtrip_and_render(self, tmp_path):
        fig, ax = plt.subplots()
        h = ax.annotate("old", xy=(1, 2))
        p0 = tmp_path / "t0.png"
        fig.savefig(str(p0), dpi=60)
        h.set_text("new")
        p1 = tmp_path / "t1.png"
        fig.savefig(str(p1), dpi=60)
        assert h.get_text() == "new"
        assert p0.read_bytes() != p1.read_bytes()

    def test_color_roundtrip(self, tmp_path):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2), color="black")
        p0 = tmp_path / "c0.png"
        fig.savefig(str(p0), dpi=60)
        h.set_color("red")
        p1 = tmp_path / "c1.png"
        fig.savefig(str(p1), dpi=60)
        assert h.get_color() == "#ff0000"
        assert p0.read_bytes() != p1.read_bytes()

    def test_fontsize_roundtrip(self):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2), fontsize=10.0)
        assert h.get_fontsize() == 10.0
        h.set_fontsize(20.0)
        assert h.get_fontsize() == 20.0

    def test_ha_roundtrip(self):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2))
        h.set_ha("left")
        assert h.get_ha() == "left"

    def test_family_roundtrip(self):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2))
        assert h.get_family() is None  # 未设置（或失效——TextHandle 同款歧义）
        h.set_family("serif")
        assert h.get_family() == "serif"
        h.set_family(None)
        assert h.get_family() is None

    def test_position_roundtrip(self):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2), xytext=(3, 4))
        assert h.get_position() == (3, 4)
        h.set_position((5, 6))
        assert h.get_position() == (5, 6)

    def test_position_default_xy(self):
        # xytext None = 与 xy 同（annotate 创建语义）
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2))
        assert h.get_position() == (1, 2)

    def test_xy_extension_roundtrip(self):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2), xytext=(3, 4), arrowprops={})
        assert h.get_xy() == (1, 2)
        h.set_xy((7, 8))
        assert h.get_xy() == (7, 8)

    def test_visible_skip_render(self, tmp_path):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2))
        p0 = tmp_path / "v1.png"
        fig.savefig(str(p0), dpi=60)
        assert h.get_visible() is True
        h.set_visible(False)
        p1 = tmp_path / "v0.png"
        fig.savefig(str(p1), dpi=60)
        assert h.get_visible() is False
        assert p0.read_bytes() != p1.read_bytes()

    def test_remove_invalidates(self, tmp_path):
        fig, ax = plt.subplots()
        h1 = ax.annotate("a", xy=(1, 2))
        ax.annotate("b", xy=(3, 4))
        p_before = tmp_path / "before.png"
        fig.savefig(str(p_before), dpi=60)
        h1.remove()
        p_after = tmp_path / "after.png"
        fig.savefig(str(p_after), dpi=60)
        assert p_before.read_bytes() != p_after.read_bytes()  # "a" 消失
        assert h1.get_text() is None  # 失效（parent.take——防陈旧索引）
        h1.set_text("x")  # no-op — 不崩溃
        assert h1.get_text() is None

    def test_handles_after_cla_invalid(self):
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(1, 2))
        ax.cla()
        assert h.get_text() is None
        h.set_color("red")  # no-op — 不崩溃
        assert h.get_color() is None


class TestPatchAndFlow:
    def test_patch_kwargs_flow(self):
        # patch 层 kwargs（xycoords/horizontalalignment/fontfamily）转发 +
        # 句柄透传（py 参注入 Python 侧不可见——patch 零改动验证）
        fig, ax = plt.subplots()
        h = ax.annotate("n", xy=(0.5, 0.5), xycoords="axes fraction",
                         horizontalalignment="left", fontfamily="serif")
        assert h is not None
        assert h.get_ha() == "left"
        assert h.get_family() == "serif"

    def test_arrow_annotation_smoke(self, tmp_path):
        fig, ax = plt.subplots()
        h = ax.annotate("note", xy=(1, 2), xytext=(3, 4),
                         arrowprops=dict(arrowstyle="->"))
        p = tmp_path / "arrow.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0
        assert h.get_text() == "note"

    def test_mathtext_flow(self):
        # patch 层 _render_mathtext 透传（mathtext 渲染后句柄仍可用）
        fig, ax = plt.subplots()
        h = ax.annotate(r"$\alpha$", xy=(1, 2))
        assert h is not None
        assert h.get_text() is not None