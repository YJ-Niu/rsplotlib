"""colorbar 句柄补齐回归（第二十五批，2026-12-06）—— set_ticklabels/
get_ticklabels + set_alpha/get_alpha。

对照 mpl Colorbar API（colorbar.py）：set_ticklabels@934（**Discouraged**——
依赖 tick 位置——mpl 推荐 set_ticks(positions, labels) 替代——但 rsplotlib
set_ticks 拒 labels kwarg（第七批 TypeError 显式）→ set_ticklabels 成
labels 可用路径——minor=False kwarg——rsplotlib minor=True → NotImplementedError
显式（无 minor 刻度基础设施——顺延——P0-10 先例））；set_alpha@1008-1015
（标量→存储；array→None 用 cmap 透明——rsplotlib cmap 无透明通道→None=
不透明——mpl 语义记录）——渲染消费 = bitmap 渐变/extends 填充 mix(alpha)
（6 处 replace_all——map_or_else None→filled() 字节守卫/Some→mix(a).filled()）。
- 创建路径（既有测试同源）：plt.colorbar() / ax.enable_colorbar() 返句柄
  （第七批）。
- 顺延（记录）：minorticks_on/off（无 minor 基础设施）、locator/formatter
  property（无对象模型/第十二批 format = 创建期参数）、update_ticks（rsplotlib
  ticks 渲染恒新——本质 no-op）、SVG 色带 alpha（plotters SVG 行为——另探针）。
"""
import pytest

import rsplotlib.pyplot as plt


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestColorbarTicklabels:
    def test_set_ticklabels_renders(self, tmp_path):
        # set_ticklabels → 标签渲染（≠ 默认数字标签字节）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        cb.set_ticklabels(["a", "b", "c"])
        p1 = _bytes(fig, tmp_path / "lbl.png")
        fig2, ax2 = plt.subplots()
        ax2.enable_colorbar()
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_get_ticklabels_roundtrip(self):
        # get_ticklabels 往返（未设置 → None；set → get 一致）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        assert cb.get_ticklabels() is None
        cb.set_ticklabels(["x", "y"])
        assert cb.get_ticklabels() == ["x", "y"]

    def test_set_ticklabels_minor_notimpl(self):
        # minor=True → NotImplementedError 显式（无 minor 基础设施——P0-10）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        with pytest.raises(NotImplementedError):
            cb.set_ticklabels(["a"], minor=True)

    def test_set_ticklabels_plt_handle(self, tmp_path):
        # plt.colorbar() 句柄同方法（创建路径既有同源）
        fig, ax = plt.subplots()
        cb = plt.colorbar()
        cb.set_ticklabels(["p", "q"])
        assert cb.get_ticklabels() == ["p", "q"]
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0


class TestColorbarAlpha:
    def test_set_alpha_renders(self, tmp_path):
        # set_alpha(0.5) → 渐变半透明（≠ 默认不透明字节）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        cb.set_alpha(0.5)
        p1 = _bytes(fig, tmp_path / "a.png")
        fig2, ax2 = plt.subplots()
        ax2.enable_colorbar()
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_get_alpha_roundtrip(self):
        # get_alpha 往返（未设置 → None；set → 值）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        assert cb.get_alpha() is None
        cb.set_alpha(0.7)
        assert cb.get_alpha() == pytest.approx(0.7)

    def test_set_alpha_array_none_semantics(self):
        # set_alpha(array) → None（mpl cmap 透明语义——rsplotlib cmap 无透明
        # → None=不透明——记录）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        cb.set_alpha([0.1, 0.5, 0.9])
        assert cb.get_alpha() is None

    def test_alpha_unset_byte_guard(self, tmp_path):
        # set_alpha(None) → alpha None ≡ 默认不透明路径（字节一致守卫——
        # map_or_else None 分支——零变化）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        cb.set_alpha(None)
        p1 = _bytes(fig, tmp_path / "n.png")
        fig2, ax2 = plt.subplots()
        cb2 = ax2.enable_colorbar()
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_alpha_ticklabels_combined(self, tmp_path):
        # set_alpha + set_ticklabels 组合（独立——两者生效）
        fig, ax = plt.subplots()
        cb = ax.enable_colorbar()
        cb.set_alpha(0.5)
        cb.set_ticklabels(["m", "n"])
        p = tmp_path / "comb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0