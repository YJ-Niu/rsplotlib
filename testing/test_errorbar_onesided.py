"""errorbar 单侧极限回归（第二十六批，2026-12-07）。

对照 mpl errorbar（3983-3984 签名 + 4302 体）：单侧极限公式 low = dep -
(1-lolims)×err / high = dep + (1-uplims)×err——lolims=True→y 下限→err bar
仅向上延伸（ty_lo=ty(yv)）/ uplims=True→仅向下（ty_hi=ty(yv)）/ 正常 dep±err
双侧；x 方向 xlolims/xuplims 同公式（xerr→hlines）；broadcast 4276-4277
（标量→len(dep)——rsplotlib 标量子集——array-like 未接线→pyo3 TypeError
显式——P0-10 先例）；caps 随端点（mpl vlines/caps 同款行为——公式 low/high
直接用于 vlines+caps——无子集疑虑）；默认全 False=双侧零变化。
- **ebarfmt/elinestyle 不存在**（mpl errorbar 签名无此二参——backlog 误记录
  修正——早先 gap 行「仍缺 ebarfmt...elinestyle」错误）；barsabove（zorder
  无基础设施）/errorevery（niche mask——_errorevery_to_mask）顺延。
- pyplot 层：body 不转 **kwargs（1663 _route_to_ax 止 capthick——kwargs
  静默丢弃既有）→ 显式参数 +4 位置转发（匹配 Rust 参数序——mpl keyword-only
  vs rsplotlib positional-or-keyword 小 API 形态差异）。
- 数据：x=[1,2,3]/y=[2,4,6]/yerr=0.5 标量（make_vec broadcast）。
"""
import pytest

import rsplotlib.pyplot as plt

X = [1.0, 2.0, 3.0]
Y = [2.0, 4.0, 6.0]


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestErrorbarOneSided:
    def test_lolims_ne_default(self, tmp_path):
        # lolims=True → err bar 仅向上（≠ 默认双侧字节）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, 0.5, lolims=True)
        p1 = _bytes(fig, tmp_path / "lo.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar(X, Y, 0.5)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_uplims_ne_default(self, tmp_path):
        # uplims=True → 仅向下（≠ 默认）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, 0.5, uplims=True)
        p1 = _bytes(fig, tmp_path / "up.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar(X, Y, 0.5)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_lolims_uplims_both_zero_bar(self, tmp_path):
        # lolims+uplims 双 True → 零长棒（low=high=dep——cap 留数据点处——
        # ≠ 默认字节）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, 0.5, lolims=True, uplims=True)
        p1 = _bytes(fig, tmp_path / "b.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar(X, Y, 0.5)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_xlolims_ne_default(self, tmp_path):
        # xlolims=True（xerr 方向——hlines 仅右）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, xerr=0.5, xlolims=True)
        p1 = _bytes(fig, tmp_path / "xlo.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar(X, Y, xerr=0.5)
        p2 = _bytes(fig2, tmp_path / "hd.png")
        assert p1 != p2

    def test_xuplims_ne_default(self, tmp_path):
        # xuplims=True（xerr 仅左）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, xerr=0.5, xuplims=True)
        p1 = _bytes(fig, tmp_path / "xup.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar(X, Y, xerr=0.5)
        p2 = _bytes(fig2, tmp_path / "hd2.png")
        assert p1 != p2

    def test_xy_combined_smoke(self, tmp_path):
        # yerr+xlolims+xuplims 组合（独立——渲染）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, 0.5, xerr=0.3, lolims=True, xuplims=True)
        p = tmp_path / "comb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_explicit_false_equals_default(self, tmp_path):
        # 显式 False ×4 ≡ 默认（双侧零变化——字节一致守卫）
        fig, ax = plt.subplots()
        ax.errorbar(X, Y, 0.5, lolims=False, uplims=False, xlolims=False, xuplims=False)
        p1 = _bytes(fig, tmp_path / "f.png")
        fig2, ax2 = plt.subplots()
        ax2.errorbar(X, Y, 0.5)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_array_like_typeerror(self):
        # array-like 未接线（标量子集——pyo3 bool 提取失败 → TypeError
        # 显式——P0-10 先例）
        fig, ax = plt.subplots()
        with pytest.raises(TypeError):
            ax.errorbar(X, Y, 0.5, lolims=[True, False, True])

    def test_plt_passthrough(self, tmp_path):
        # plt.errorbar 显式参直通（body 1663 +4 参——container 契约第二十一批）
        fig, ax = plt.subplots()
        bp = plt.errorbar(X, Y, 0.5, lolims=True)
        assert bp is not None
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0