"""LineCollection Rust 批量入口回归（第九批，2026-12-06）。

对照 mpl _base.py:2335 add_collection（"return the collection"）+
collections.py:1716 LineCollection：
- Rust 批量入口：单次 ax.add_collection(LineCollection(...)) 调用 → Rust
  循环 → N 个 Line 元素（复用 Line 全链：AA 渲染/linestyle 解码/alpha
  合成/bounds autoscale——外观与旧逐段 plot() 路径一致）。
- **旧偏差修复**：逐段 Python plot() 循环 + except pass 静默吞（malformed
  → 异常传播）+ colors 列表恒黑（_to_color_string n≠3/4 → 'black'）+
  linewidths 列表静默不绘 + 返回恒 None（mpl 返回 collection——修复）。
- 广播：colors/linewidths 严格 n-or-1（否则 ValueError——numpy 语义——
  bar 先例）；默认 black/1.0/'-' 与旧一致。
- 未接线（记录）：cmap/clim（无数组数据源）、antialiaseds/zorder、label
  （旧亦忽略）、autolim（忽略——bounds 恒参与）；PathCollection 仍丢弃。
"""
import pytest

import rsplotlib.pyplot as plt
from rsplotlib.collections import LineCollection, PathCollection

SEGS2 = [[[0, 0], [1, 1]], [[1, 0], [2, 1]]]  # 2 段 × 2 点
SEGS3 = [[[0, 0], [1, 2], [2, 0]], [[1, 0], [1, 1]], [[0, 1], [2, 2]]]


class TestLineCollectionBatch:
    def test_add_collection_returns_collection(self):
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS2)
        result = ax.add_collection(lc)
        assert result is lc  # mpl 契约——旧 patch 恒 None

    def test_smoke_render(self, tmp_path):
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS3))
        p = tmp_path / "lc.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_default_render_differs_empty(self, tmp_path):
        # 默认（black lw1 '-'）真实绘制 → 与空图字节差异
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2))
        p1 = tmp_path / "with.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = plt.subplots()
        p2 = tmp_path / "empty.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_colors_single_string(self, tmp_path):
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2, colors="red"))
        p1 = tmp_path / "c_red.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(SEGS2))
        p2 = tmp_path / "c_default.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_colors_per_segment_list_fix(self, tmp_path):
        # 旧 bug：colors 列表 → _to_color_string n≠3/4 → 'black' 恒黑——
        # 修复后逐段上色 → 与单色字节差异
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2, colors=["red", "blue"]))
        p1 = tmp_path / "c_list.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(SEGS2, colors=["red", "red"]))
        p2 = tmp_path / "c_same.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_colors_rgb_tuple_list(self, tmp_path):
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2, colors=[(1, 0, 0), (0, 0, 1)]))
        p = tmp_path / "rgb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_colors_wrong_length_valueerror(self):
        fig, ax = plt.subplots()
        with pytest.raises(ValueError):
            ax.add_collection(LineCollection(SEGS3, colors=["red", "blue"]))

    def test_linewidths_broadcast_and_valueerror(self, tmp_path):
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2, linewidths=3.0))
        p1 = tmp_path / "lw3.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(SEGS2, linewidths=1.0))
        p2 = tmp_path / "lw1.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()
        fig3, ax3 = plt.subplots()
        with pytest.raises(ValueError):
            ax3.add_collection(LineCollection(SEGS3, linewidths=[1.0, 2.0]))

    def test_linestyle_wire(self, tmp_path):
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2, linestyle="--"))
        p1 = tmp_path / "ls_dash.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(SEGS2))
        p2 = tmp_path / "ls_solid.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_alpha_wire(self, tmp_path):
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(SEGS2, alpha=0.4))
        p1 = tmp_path / "a04.png"
        fig.savefig(str(p1), dpi=60)
        fig2, ax2 = plt.subplots()
        ax2.add_collection(LineCollection(SEGS2, alpha=1.0))
        p2 = tmp_path / "a10.png"
        fig2.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_malformed_raises_not_silent(self):
        # 旧：except pass 静默吞（不绘）——修复后：pyo3 提取 TypeError 传播
        fig, ax = plt.subplots()
        with pytest.raises(TypeError):
            ax.add_collection(LineCollection([[[0, 0], ["x", "y"]]]))

    def test_short_segment_skipped(self, tmp_path):
        # len<2 段 = 无线（旧判定一致）——不崩溃 + 其余段绘制
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection([[[0, 0]], [[1, 1], [2, 2]]]))
        p = tmp_path / "skip.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_bounds_participation(self):
        # 线段端点参与 autoscale（Line 机制——旧 plot() 一致）
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection([[[0, 0], [5, 7]]]))
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        assert xlim[1] >= 5 and ylim[1] >= 7

    def test_batch_large_smoke(self, tmp_path):
        # 50 段 × 100 点批量 smoke（单次 Python 调用路径可行）
        segs = []
        for k in range(50):
            seg = [[float(i), float(i % 10) + k] for i in range(100)]
            segs.append(seg)
        fig, ax = plt.subplots()
        ax.add_collection(LineCollection(segs))
        p = tmp_path / "big.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_pathcollection_discarded_returns(self):
        # PathCollection 仍丢弃（旧行为——gap 行 168 部分开放）——返回
        # collection（mpl 契约——不崩溃）
        fig, ax = plt.subplots()
        pc = PathCollection([[0, 0], [1, 1]])
        result = ax.add_collection(pc)
        assert result is pc