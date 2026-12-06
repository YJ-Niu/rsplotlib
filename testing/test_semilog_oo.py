"""ax.semilogx/semilogy/loglog OO 族回归（第二十批，2026-12-06）。

对照 mpl _axes.py:1804/1858/1905——三方法均 *args/**kwargs（"Make a plot
with log scaling on ..."）——rsplotlib plt 级 1844/1865/1876 已存在
（_pop_semilog_scale_kwargs pop scale kwargs + xscale/yscale('log') + plot
直通——第二批 mpl 语义）——OO gap（第十九批测试 ax.semilogx AttributeError
发现）——修复 = 纯 Python patch 三方法（零 Rust——_rsplotlib.Axes 属性赋值
add_collection patch 先例——self.set_xscale/yscale Rust 5344/5356 命名参
linthresh/base/linscale——scale_kwargs ∈ {base}/{} 兼容——语义同
plt.semilogx）。
"""
import pytest

import rsplotlib.pyplot as plt


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


X = [1.0, 10.0, 100.0]
Y = [1.0, 10.0, 100.0]


class TestSemilogOO:
    def test_ax_semilogx_renders_log_scale(self, tmp_path):
        # ax.semilogx → x 对数刻度渲染（与 linear 字节差异——scale 效果）
        fig, ax = plt.subplots()
        ax.semilogx(X, Y)
        p1 = _bytes(fig, tmp_path / "sl.png")
        fig2, ax2 = plt.subplots()
        ax2.plot(X, Y)
        p2 = _bytes(fig2, tmp_path / "lin.png")
        assert p1 != p2

    def test_ax_semilogy_renders_log_scale(self, tmp_path):
        # ax.semilogy → y 对数刻度
        fig, ax = plt.subplots()
        ax.semilogy(X, Y)
        p1 = _bytes(fig, tmp_path / "sly.png")
        fig2, ax2 = plt.subplots()
        ax2.plot(X, Y)
        p2 = _bytes(fig2, tmp_path / "lin.png")
        assert p1 != p2

    def test_ax_loglog_renders(self, tmp_path):
        # ax.loglog → 双轴对数
        fig, ax = plt.subplots()
        ax.loglog(X, Y)
        p1 = _bytes(fig, tmp_path / "ll.png")
        fig2, ax2 = plt.subplots()
        ax2.plot(X, Y)
        p2 = _bytes(fig2, tmp_path / "lin.png")
        assert p1 != p2

    def test_ax_semilogx_equals_plt_semilogx_bytes(self, tmp_path):
        # OO ≡ plt 级字节一致（同语义镜像——决定性证明）
        fig, ax = plt.subplots()
        ax.semilogx(X, Y)
        p1 = _bytes(fig, tmp_path / "oo.png")
        fig2, ax2 = plt.subplots()
        plt.semilogx(X, Y)
        p2 = _bytes(fig2, tmp_path / "plt.png")
        assert p1 == p2

    def test_ax_semilogy_equals_plt_semilogy_bytes(self, tmp_path):
        # semilogy OO ≡ plt 级
        fig, ax = plt.subplots()
        ax.semilogy(X, Y)
        p1 = _bytes(fig, tmp_path / "oo.png")
        fig2, ax2 = plt.subplots()
        plt.semilogy(X, Y)
        p2 = _bytes(fig2, tmp_path / "plt.png")
        assert p1 == p2

    def test_ax_loglog_equals_plt_loglog_bytes(self, tmp_path):
        # loglog OO ≡ plt 级
        fig, ax = plt.subplots()
        ax.loglog(X, Y)
        p1 = _bytes(fig, tmp_path / "oo.png")
        fig2, ax2 = plt.subplots()
        plt.loglog(X, Y)
        p2 = _bytes(fig2, tmp_path / "plt.png")
        assert p1 == p2

    def test_base_kwarg_forwarding(self, tmp_path):
        # base=2 → set_xscale 转发（渲染 + 与 base=10 字节差异——log 底效果）
        fig, ax = plt.subplots()
        ax.semilogx(X, Y, base=2)
        p1 = _bytes(fig, tmp_path / "b2.png")
        fig2, ax2 = plt.subplots()
        ax2.semilogx(X, Y, base=10)
        p2 = _bytes(fig2, tmp_path / "b10.png")
        assert p1 != p2

    def test_kwargs_passthrough_color_alpha(self, tmp_path):
        # kwargs 直通（color/alpha——第二批全 kwargs——OO 同款）
        fig, ax = plt.subplots()
        ax.semilogx(X, Y, color='red', alpha=0.5)
        p1 = _bytes(fig, tmp_path / "ca.png")
        fig2, ax2 = plt.subplots()
        ax2.semilogx(X, Y)
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_multi_line_passthrough(self, tmp_path):
        # 多线直通（*args——ax.semilogx(x1, y1, x2, y2)）
        fig, ax = plt.subplots()
        ax.semilogx(X, Y, X, [v * 2 for v in Y])
        p = tmp_path / "ml.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_scale_persists_smoke(self, tmp_path):
        # scale 持久（semilogx 后 plot 仍 log——scale 为 ax 状态——smoke）
        fig, ax = plt.subplots()
        ax.semilogx(X, Y)
        ax.plot(X, [v * 2 for v in Y])
        p = tmp_path / "pers.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_sub_kwarg_typeerror(self):
        # subs kwarg → TypeError（pop helper 显式——OO 同款）
        fig, ax = plt.subplots()
        with pytest.raises(TypeError):
            ax.semilogx(X, Y, subs='on')

    def test_loglog_base_forwarding(self, tmp_path):
        # loglog base → 双轴转发（与 base=10 字节差异）
        fig, ax = plt.subplots()
        ax.loglog(X, Y, base=2)
        p1 = _bytes(fig, tmp_path / "llb2.png")
        fig2, ax2 = plt.subplots()
        ax2.loglog(X, Y, base=10)
        p2 = _bytes(fig2, tmp_path / "llb10.png")
        assert p1 != p2