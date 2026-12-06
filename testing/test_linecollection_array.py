"""LineCollection 数组数据源回归（第十六批，2026-12-06）。

对照 mpl collections.py set_array@2362 + colorizer（标量序列 → norm/clim
归一 → cmap 查色；(N,3)/(N,4) 三元组直接色；默认 cmap = _ensure_cmap(None)
→ image.cmap）——rsplotlib 实现：add-time 解析（标准 mpl 流程 = 创建→
setters→add；post-add setters 仅写字段不重渲染——子集记录）——array 标量
→ lo/hi/rng=(hi-lo) or 1.0 归一（ScalarMappable.to_rgba 同款先例）→ clip
[0,1] → get_cmap 校验（未知名告警回退 viridis——P0-7 同源）→ _rs.colormap_hex
→ colors 通道（n-or-1 严格广播——长度不符 ValueError 既有通道保证）。
- 纯 Python 批（零 Rust 改动）——colors 通道复用第九批 add_line_collection
  全链。
"""
import pytest

import rsplotlib.pyplot as plt
from rsplotlib.collections import LineCollection


def _seg(n=4):
    """n 个两点线段（对角带区域）。"""
    return [[[i * 0.5, 0.0], [i * 0.5 + 0.4, 1.0]] for i in range(n)]


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestArrayCmap:
    def test_set_array_cmap_colors(self, tmp_path):
        # set_array+set_cmap → 逐段颜色（与默认黑字节差异）
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())
        lc.set_array([0.0, 1.0, 2.0, 3.0])
        lc.set_cmap("viridis")
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "cmap.png")
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(_seg()))
        p2 = _bytes(fig2, tmp_path / "plain.png")
        assert p1 != p2

    def test_default_cmap_image_cmap(self, tmp_path):
        # 无 set_cmap → 默认（image.cmap——P0-7 同源）——字节异于黑
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())
        lc.set_array([0.0, 1.0, 2.0, 3.0])
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "d.png")
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(_seg()))
        p2 = _bytes(fig2, tmp_path / "plain.png")
        assert p1 != p2

    def test_clim_normalization_effect(self, tmp_path):
        # set_clim → 归一范围异于数据 min/max → 颜色差异
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())
        lc.set_array([0.0, 1.0, 2.0, 3.0])
        lc.set_clim(0.0, 10.0)  # t ∈ [0, 0.3]
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "clim.png")
        fig2, ax2 = plt.subplots()
        lc2 = LineCollection(_seg())
        lc2.set_array([0.0, 1.0, 2.0, 3.0])  # 数据 min/max → t ∈ [0, 1]
        ax2.add_collection(lc2)
        p2 = _bytes(fig2, tmp_path / "data.png")
        assert p1 != p2

    def test_clip_decisive_guard(self, tmp_path):
        # 超 clim 裁剪 → array [5,15] clim [0,10] ≡ array [5,10] clim [0,10]
        # （字节一致——clip 决定性证明）
        segs = [[[0.0, 0.0], [0.4, 1.0]], [[1.0, 0.0], [1.4, 1.0]]]
        fig, ax = plt.subplots()
        lc = LineCollection(segs)
        lc.set_array([5.0, 15.0])  # 15 → clip 10
        lc.set_clim(0.0, 10.0)
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "clip.png")
        fig2, ax2 = plt.subplots()
        lc2 = LineCollection(segs)
        lc2.set_array([5.0, 10.0])
        lc2.set_clim(0.0, 10.0)
        ax2.add_collection(lc2)
        p2 = _bytes(fig2, tmp_path / "exact.png")
        assert p1 == p2

    def test_span_zero_renders(self, tmp_path):
        # 全值相等 → span 0 → rng=1.0 → t=0（ScalarMappable 先例）——渲染
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())
        lc.set_array([2.0, 2.0, 2.0, 2.0])
        ax.add_collection(lc)
        p = tmp_path / "span0.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_length_mismatch_valueerror(self):
        # 长度不符 → ValueError（既有 colors 通道 n-or-1 严格保证）
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())  # 4 段
        lc.set_array([0.0, 1.0])  # 2 ≠ 4
        lc.set_cmap("viridis")
        with pytest.raises(ValueError):
            ax.add_collection(lc)

    def test_array_overrides_explicit_colors(self, tmp_path):
        # array+cmap 优先于显式 colors（mpl 单一数据源）——字节异于仅 colors
        fig, ax = plt.subplots()
        lc = LineCollection(_seg(), colors="red")
        lc.set_array([0.0, 1.0, 2.0, 3.0])
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "arr.png")
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(_seg(), colors="red"))
        p2 = _bytes(fig2, tmp_path / "red.png")
        assert p1 != p2

    def test_no_array_zero_change_guard(self, tmp_path):
        # 无 array → 既有行为（显式 colors 路径——两次渲染字节一致）
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(_seg(), colors="red"))
        p1 = _bytes(fig, tmp_path / "a.png")
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(_seg(), colors="red"))
        p2 = _bytes(fig2, tmp_path / "b.png")
        assert p1 == p2

    def test_reverse_cmap_differs(self, tmp_path):
        # viridis_r vs viridis → 字节差异（反转变体）
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())
        lc.set_array([0.0, 1.0, 2.0, 3.0])
        lc.set_cmap("viridis")
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "v.png")
        fig2, ax2 = plt.subplots()
        lc2 = LineCollection(_seg())
        lc2.set_array([0.0, 1.0, 2.0, 3.0])
        lc2.set_cmap("viridis_r")
        ax2.add_collection(lc2)
        p2 = _bytes(fig2, tmp_path / "vr.png")
        assert p1 != p2

    def test_post_add_setter_documented(self, tmp_path):
        # post-add set_array → 仅写字段不重渲染（子集记录）——字节 = 无 array
        fig, ax = plt.subplots()
        lc = LineCollection(_seg())
        ax.add_collection(lc)
        lc.set_array([0.0, 1.0, 2.0, 3.0])  # add 后——不重渲染
        lc.set_cmap("viridis")
        p1 = _bytes(fig, tmp_path / "post.png")
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(_seg()))
        p2 = _bytes(fig2, tmp_path / "plain.png")
        assert p1 == p2

    def test_polyline_segments_array(self, tmp_path):
        # 多点折线线段 + array → 渲染
        segs = [[[0.0, 0.0], [0.3, 1.0], [0.6, 0.0]] for _ in range(3)]
        fig, ax = plt.subplots()
        lc = LineCollection(segs)
        lc.set_array([0.0, 0.5, 1.0])
        lc.set_cmap("plasma")
        ax.add_collection(lc)
        p = tmp_path / "poly.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0