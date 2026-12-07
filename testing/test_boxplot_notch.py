"""boxplot notch + median 对齐回归（第二十四批，2026-12-06）。

对照 mpl bxp（4980-5001）：notch 多边形 11 顶点——notch_left/right = pos±
0.25×width 内凹（box 边 ±0.5）——box_x/box_y 顶点序镜像（4988-4994——
(q1,box_left)→(q1,box_right)→(cilo,box_right)→(med,notch_right)→(cihi,
box_right)→(q3,box_right)→(q3,box_left)→(cihi,box_left)→(med,notch_left)→
(cilo,box_left)→闭合）——median 线 notch 宽度跨度（med_x=notch_left..
notch_right 窄于 plain 全宽 5001）；CI = cilo/cihi（cbook 1253-1254 Gaussian
渐近 = med±1.57×iqr/√N）；rcParams boxplot.notch 默认 False（3349——消费
顺延——None→False 与 showmeans 同款模式）；median 色/宽对齐（medianprops
color C1 3407——旧 box 色偏差修正 / linewidth 1.0 3409——旧 2 偏差修正——
视觉变化记录）。
- notch=False → 既有 Rectangle 对字节级守卫（零变化）；iqr=0 退化（ci_half
  =0——notch med 处零宽——渲染不崩溃——mpl 同款）。
- 数据：OUT=[1,2,3,4,5,100]（100 超 fence → flier——第二十三批同源）；
  DEG=[1,1,1,1]（iqr=0 退化）。
"""
import pytest

import rsplotlib.pyplot as plt

OUT = [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]
DEG = [1.0, 1.0, 1.0, 1.0]


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestBoxplotNotch:
    def test_notch_ne_plain(self, tmp_path):
        # notch=True → notch 多边形（≠ plain Rectangle 字节——形状变化）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], notch=True)
        p1 = _bytes(fig, tmp_path / "n.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT])
        p2 = _bytes(fig2, tmp_path / "p.png")
        assert p1 != p2

    def test_notch_false_equals_default(self, tmp_path):
        # notch=False ≡ 默认（Rectangle 既有路径——字节级守卫——零变化）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], notch=False)
        p1 = _bytes(fig, tmp_path / "f.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_notch_vert_false(self, tmp_path):
        # 水平 + notch（≠ 默认水平）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], vert=False, notch=True)
        p1 = _bytes(fig, tmp_path / "h.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT], vert=False)
        p2 = _bytes(fig2, tmp_path / "hd.png")
        assert p1 != p2

    def test_notch_iqr_zero_degenerate(self, tmp_path):
        # iqr=0 退化（DEG 全等——ci_half=0——notch med 处零宽——渲染不崩溃）
        fig, ax = plt.subplots()
        ax.boxplot([DEG], notch=True)
        p = tmp_path / "deg.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_notch_showmeans_combined(self, tmp_path):
        # notch + showmeans 组合（独立——两者渲染）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], notch=True, showmeans=True)
        p = tmp_path / "ns.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_notch_multi_box(self, tmp_path):
        # 多箱 notch（3 箱各自 notch——渲染）
        fig, ax = plt.subplots()
        ax.boxplot([OUT, OUT, OUT], notch=True)
        p = tmp_path / "mb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_notch_plt_passthrough(self, tmp_path):
        # plt.boxplot kwargs 直通（notch=True——**kwargs 自动——dict 契约）
        fig, ax = plt.subplots()
        bp = plt.boxplot([OUT], notch=True)
        assert isinstance(bp, dict) and "boxes" in bp
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_median_width_storage_guard(self, tmp_path):
        # median 宽 1.0 对齐（rcsetup 3409——视觉变化——smoke——handle
        # get_linewidth 存储语义不变（None））
        fig, ax = plt.subplots()
        bp = ax.boxplot([OUT])
        assert bp["medians"][0].get_linewidth() is None
        p = tmp_path / "mw.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0