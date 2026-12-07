"""LineCollection 活更新回归（第二十七批，2026-12-07）。

对照 mpl LineCollection（collections.py）：set_colors/set_linewidths 为
live 方法（post-add 修改 → 下次 draw 重渲染）；mpl 的 collections 是
live artist。rsplotlib 第九/十/十六批：add_line_collection push N 个
Line 元素（add-time 快照——LineCollection 纯 Python 容器——set_array/
set_cmap/set_clim 存储 only no-op——4290-4291 自证「post-add setters
仅写字段不重渲染——子集记录」）。第二十七批修复：add_line_collection
返 (start, n_pushed) 索引暴露 + _add_collection 接线（owner/start/n）
+ LineCollection.set_colors/set_linewidths live（post-add → _owner.
set_line_colors/set_line_linewidths 更新 N 个 Line 元素——elements.
get_mut 区间——bounds 守卫）；pre-add → 存储（_add_collection 消费——
既有路径）。
- 长度校验 n-or-1 严格（ValueError——numpy 语义——第九批先例）；len<2
  段跳过边缘 = 退化（n_pushed < len(segments)——按 n_pushed 校验——子集
  记录）；set_array/cmap/clim live 顺延（array→cmap 重算复杂）；array+
  cmap 数值色路径顺延。
- 数据：SEGS 3 段各 len=2（n_pushed=3）。
"""
import pytest

import rsplotlib.pyplot as plt
from rsplotlib.collections import LineCollection

SEGS = [[(0.0, 0.0), (1.0, 1.0)], [(1.0, 1.0), (2.0, 0.0)], [(2.0, 0.0), (3.0, 1.0)]]


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestLineCollectionLive:
    def test_set_colors_post_add_live(self, tmp_path):
        # post-add set_colors → 实时更新（≠ 改前字节）
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS, colors=['red', 'green', 'blue'])
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "before.png")
        lc.set_colors(['black', 'black', 'black'])
        p2 = _bytes(fig, tmp_path / "after.png")
        assert p1 != p2

    def test_set_colors_scalar_broadcast(self, tmp_path):
        # set_colors 单色串 → broadcast 全段
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ax.add_collection(lc)
        lc.set_colors('red')
        p = tmp_path / "scalar.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_set_colors_wrong_length_valueerror(self):
        # 错长度 → ValueError（n-or-1 严格）
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ax.add_collection(lc)
        with pytest.raises(ValueError):
            lc.set_colors(['red', 'green'])  # 2 ≠ 3 or 1

    def test_set_linewidths_post_add_live(self, tmp_path):
        # post-add set_linewidths → 实时更新（≠ 字节）
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ax.add_collection(lc)
        p1 = _bytes(fig, tmp_path / "before.png")
        lc.set_linewidths(5.0)
        p2 = _bytes(fig, tmp_path / "after.png")
        assert p1 != p2

    def test_set_linewidths_list(self, tmp_path):
        # set_linewidths 逐段列表 → 更新
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ax.add_collection(lc)
        lc.set_linewidths([1.0, 3.0, 5.0])
        p = tmp_path / "lw.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_set_linewidths_wrong_length_valueerror(self):
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ax.add_collection(lc)
        with pytest.raises(ValueError):
            lc.set_linewidths([1.0, 2.0])

    def test_pre_add_set_colors_stored(self, tmp_path):
        # pre-add set_colors → 存储 → add 消费（既有路径——渲染）
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        lc.set_colors('red')  # pre-add — 存储
        ax.add_collection(lc)
        p = tmp_path / "pre.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_not_added_set_colors_no_crash(self):
        # 未 add（_owner None）set_colors/set_linewidths → 存储 only 不崩溃
        lc = LineCollection(SEGS)
        lc.set_colors('red')
        lc.set_linewidths(3.0)
        assert lc.colors == 'red'
        assert lc.linewidths == 3.0

    def test_add_collection_returns_collection(self):
        # add_collection 返 collection（mpl 契约 4319）——set_colors 返 None
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ret = ax.add_collection(lc)
        assert ret is lc
        assert lc.set_colors('red') is None

    def test_live_multiple_setters_combined(self, tmp_path):
        # 多 setters 组合（set_colors 后 set_linewidths——两者生效）
        fig, ax = plt.subplots()
        lc = LineCollection(SEGS)
        ax.add_collection(lc)
        lc.set_colors(['red', 'green', 'blue'])
        lc.set_linewidths(4.0)
        p = tmp_path / "comb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0