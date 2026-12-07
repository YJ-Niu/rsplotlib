"""boxplot sym/showmeans/meanline 回归（第二十三批，2026-12-06）。

对照 mpl boxplot 体（4633-4662 sym / 4797-4801+4895-4898 mean）：sym=''→
隐藏 fliers（4642-4646 showfliers=False）；sym 串→_process_plot_format
marker/color 独立覆盖（4651-4662——color→fill+edge——None 分量保持默认）；
showmeans=True → mean 点（'^'——meanprops.marker rcsetup 3415）或线段
（meanline——'--' 虚线——meanprops.linestyle 3423——C2 色——meanprops.color
3413）；meanline 仅 showmeans=True 生效（4522）；默认 showmeans/meanline
False（rcsetup 3362/3370——rcParams 消费顺延）。
rsplotlib：sym=None→现状 'o'+box 循环色（第六批选择——零视觉变化——rcsetup
默认 'o'/'black' 未填充环差异记录）；Some(s)→parse_fmt_string（axes.rs——
**返回序 (marker, linestyle, color)——与 mpl (linestyle, marker, color) 序
不同**）marker/color 独立覆盖；Some('')→隐藏；mean 色 default_color(2)（mpl
C2）；mean 点 size 5.0（rsplotlib marker 约定——mpl markersize 6.0 差异记录）；
meanline 宽 1.0（mpl meanprops.linewidth）——'--' 虚线 compute_dash_segments
（axline 同款先例——BoxPlot 臂局部 per_pix）。
- 测试数据：outlier 数据 [1,2,3,4,5,100]（100 超 fence 9.5 → flier——n=6
  q1=2/q3=5/iqr=3——rsplotlib 四分位 split）；mean 数据同（mean 19.17 ≠
  median 3.5——clean 分离）。
"""
import pytest

import rsplotlib.pyplot as plt

OUT = [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestBoxplotSym:
    def test_sym_default_smoke(self, tmp_path):
        # sym=None → 现状默认渲染（零变化守卫——smoke）
        fig, ax = plt.subplots()
        ax.boxplot([OUT])
        p = tmp_path / "d.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_sym_bplus_ne_default(self, tmp_path):
        # sym='b+' → '+' 蓝 marker（≠ 默认 'o' 循环色——marker+color 覆盖）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], sym="b+")
        p1 = _bytes(fig, tmp_path / "bp.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_sym_rdot_ne_bplus(self, tmp_path):
        # sym='r.' → 红点（≠ 'b+'——color+marker 独立覆盖）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], sym="r.")
        p1 = _bytes(fig, tmp_path / "rd.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT], sym="b+")
        p2 = _bytes(fig2, tmp_path / "bp.png")
        assert p1 != p2

    def test_sym_empty_hides_fliers(self, tmp_path):
        # sym='' → 隐藏 fliers ≡ showfliers=False（字节一致——决定性守卫——
        # mpl 4642-4646）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], sym="")
        p1 = _bytes(fig, tmp_path / "hide.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT], showfliers=False)
        p2 = _bytes(fig2, tmp_path / "sf.png")
        assert p1 == p2

    def test_sym_explicit_o_equals_default(self, tmp_path):
        # sym='o' ≡ 默认（marker 'o' + color None → box 循环色——字节一致守卫）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], sym="o")
        p1 = _bytes(fig, tmp_path / "o.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_sym_plt_passthrough(self, tmp_path):
        # plt.boxplot kwargs 直通（sym='b+'——**kwargs 自动——dict 契约）
        fig, ax = plt.subplots()
        bp = plt.boxplot([OUT], sym="b+")
        assert isinstance(bp, dict) and "boxes" in bp
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0


class TestBoxplotMean:
    def test_showmeans_default_smoke(self, tmp_path):
        # showmeans 默认（False——rcParams 消费顺延）——渲染
        fig, ax = plt.subplots()
        ax.boxplot([OUT])
        p = tmp_path / "d.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_showmeans_point_ne_default(self, tmp_path):
        # showmeans=True → mean 点 '^' C2（≠ 默认——mean 19.17 ≠ median
        # 3.5 clean 分离）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], showmeans=True)
        p1 = _bytes(fig, tmp_path / "m.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_meanline_ne_point_mode(self, tmp_path):
        # showmeans+meanline → '--' 线段（≠ 点模式——字节差异）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], showmeans=True, meanline=True)
        p1 = _bytes(fig, tmp_path / "ml.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT], showmeans=True)
        p2 = _bytes(fig2, tmp_path / "pt.png")
        assert p1 != p2

    def test_meanline_alone_no_effect(self, tmp_path):
        # meanline=True 单独（showmeans None→False）→ ≡ 默认（mpl 4522——
        # meanline 仅 showmeans 生效——字节一致守卫）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], meanline=True)
        p1 = _bytes(fig, tmp_path / "alone.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_showmeans_vert_false(self, tmp_path):
        # 水平 + showmeans（≠ 默认水平）
        fig, ax = plt.subplots()
        ax.boxplot([OUT], vert=False, showmeans=True)
        p1 = _bytes(fig, tmp_path / "h.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([OUT], vert=False)
        p2 = _bytes(fig2, tmp_path / "hd.png")
        assert p1 != p2

    def test_showmeans_plt_passthrough(self, tmp_path):
        # plt.boxplot kwargs 直通（showmeans=True——dict 'means' 键契约）
        fig, ax = plt.subplots()
        bp = plt.boxplot([OUT], showmeans=True)
        assert isinstance(bp, dict) and "means" in bp
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0