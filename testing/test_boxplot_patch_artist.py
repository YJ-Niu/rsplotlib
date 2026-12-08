"""boxplot patch_artist 回归（第二十八批，2026-12-07）。

对照 mpl bxp（4924-4932 + 5005）：do_plot@4924 = self.plot（Line2D 不填充
轮廓）/ do_patch@4927 = closed PathPatch（填充）；do_box = do_patch if
patch_artist else do_plot（5005）——patch_artist=False 默认→箱仅轮廓不填充 /
True→填充。rsplotlib 第六批恒填充 mix(0.3) = mpl 默认偏差——第二十八批修正：
默认（False）→仅线不填充（视觉变化记录——第十五/二十四批偏差修正先例）；
patch_artist=True→填充（现 mix 0.3 子集——mpl patch.facecolor 差异记录）；
notch 多边形同步 gate（fill 条件）。
- patch_artist=False ≡ 默认（两者均不填充——字节级守卫）；notch +
patch_artist 组合（notch 填充 vs 不填充 ≠）。
- 数据：DATA=[1,2,3,4,5,6]（单箱）。
"""
import pytest

import rsplotlib.pyplot as plt

DATA = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestBoxplotPatchArtist:
    def test_patch_artist_true_ne_default(self, tmp_path):
        # patch_artist=True → 填充（≠ 默认不填充字节）
        fig, ax = plt.subplots()
        ax.boxplot([DATA], patch_artist=True)
        p1 = _bytes(fig, tmp_path / "pa.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([DATA])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 != p2

    def test_patch_artist_false_equals_default(self, tmp_path):
        # patch_artist=False ≡ 默认（两者均不填充——字节级守卫）
        fig, ax = plt.subplots()
        ax.boxplot([DATA], patch_artist=False)
        p1 = _bytes(fig, tmp_path / "pf.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([DATA])
        p2 = _bytes(fig2, tmp_path / "d.png")
        assert p1 == p2

    def test_default_unfilled_smoke(self, tmp_path):
        # 默认（patch_artist None→False）→ 不填充渲染
        fig, ax = plt.subplots()
        ax.boxplot([DATA])
        p = tmp_path / "d.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_patch_artist_notch_combined(self, tmp_path):
        # notch + patch_artist=True（notch 填充 vs notch 默认不填充 ≠）
        fig, ax = plt.subplots()
        ax.boxplot([DATA], notch=True, patch_artist=True)
        p1 = _bytes(fig, tmp_path / "np.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([DATA], notch=True)
        p2 = _bytes(fig2, tmp_path / "nu.png")
        assert p1 != p2

    def test_patch_artist_vert_false(self, tmp_path):
        # 水平 + patch_artist=True（≠ 默认水平）
        fig, ax = plt.subplots()
        ax.boxplot([DATA], vert=False, patch_artist=True)
        p1 = _bytes(fig, tmp_path / "h.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([DATA], vert=False)
        p2 = _bytes(fig2, tmp_path / "hd.png")
        assert p1 != p2

    def test_patch_artist_multi_box(self, tmp_path):
        # 多箱填充（3 箱各自 patch_artist=True）
        fig, ax = plt.subplots()
        ax.boxplot([DATA, DATA, DATA], patch_artist=True)
        p = tmp_path / "mb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_patch_artist_box_colors(self, tmp_path):
        # box_colors + patch_artist=True（填充色通道——post-creation set_color
        # 写 box_colors——savefig 渲染消费）
        fig, ax = plt.subplots()
        bp = ax.boxplot([DATA], patch_artist=True)
        bp["boxes"][0].set_color("red")
        p = tmp_path / "bc.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_patch_artist_plt_passthrough(self, tmp_path):
        # plt.boxplot kwargs 直通（patch_artist=True——**kwargs 自动——dict 契约）
        fig, ax = plt.subplots()
        bp = plt.boxplot([DATA], patch_artist=True)
        assert isinstance(bp, dict) and "boxes" in bp
        p = tmp_path / "plt.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0