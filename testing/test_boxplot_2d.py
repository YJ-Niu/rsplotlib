"""boxplot 2D 列箱偏差修正回归（第十七批，2026-12-06）。

对照 mpl cbook.py _reshape_2D@1426-1454（boxplot_stats 数据判别权威）：
**类型判别**——2D ndarray → X.transpose() → 列箱（转置后行遍历 = 原列）；
Python list/sequence → 行箱（asanyarray 逐元素 = 1 箱——sequence 语义）；
1D ndarray → [X] 单箱；>2D → ValueError。rsplotlib 旧行箱对 2D ndarray 为
偏差——修复 = boxplot 入口 type-based 转置（array_interface_flat shape[2]
判别——py_to_vec_vec_f64 零改动——list 行箱现状零变化守卫）。
- .venv 无 numpy/rsnumpy（探针实证）——FakeArray 手工 __array_interface__
  （array_interface_flat 183-191：shape/typestr '<f8'/data PyBytes 路径）
  构造 2D/1D 数组输入。
- ragged list ValueError（mpl sequence 语义支持——另 gap 顺延记录——不钉
  测试）。
"""
import struct

import pytest

import rsplotlib.pyplot as plt


class FakeArray:
    """最小 __array_interface__ 数组测试件（.venv 无 numpy——
    array_interface_flat 的 __array_interface__ 路径：shape/typestr
    '<f8'/data PyBytes）。"""

    def __init__(self, flat, shape):
        self.__array_interface__ = {
            'shape': tuple(shape),
            'typestr': '<f8',
            'data': struct.pack(f'<{len(flat)}d', *flat),
        }


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class Test2DColumnBoxes:
    def test_2d_box_count_columns(self):
        # 2D 数组 → 列箱数 = cols（3——非 rows 2）——决定性
        fig, ax = plt.subplots()
        bp = ax.boxplot(FakeArray([1., 2., 3., 4., 5., 6.], (2, 3)))
        assert len(bp['boxes']) == 3

    def test_2d_equals_explicit_columns_bytes(self, tmp_path):
        # 2D 数组（列箱）≡ 显式列 list（行箱）——字节一致——转置正确性
        # 决定性证明（同箱数据同布局）
        fig, ax = plt.subplots()
        ax.boxplot(FakeArray([1., 2., 3., 4., 5., 6.], (2, 3)))
        p1 = _bytes(fig, tmp_path / "2d.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([[1., 4.], [2., 5.], [3., 6.]])
        p2 = _bytes(fig2, tmp_path / "cols.png")
        assert p1 == p2

    def test_2d_differs_from_rowwise_list(self, tmp_path):
        # 2D 数组（列箱 3 箱）≠ 行箱 list（2 箱）——偏差修正证明
        fig, ax = plt.subplots()
        ax.boxplot(FakeArray([1., 2., 3., 4., 5., 6.], (2, 3)))
        p1 = _bytes(fig, tmp_path / "2d.png")
        fig2, ax2 = plt.subplots()
        ax2.boxplot([[1., 2., 3.], [4., 5., 6.]])
        p2 = _bytes(fig2, tmp_path / "row.png")
        assert p1 != p2

    def test_list_rowwise_guard_count(self):
        # Python list → 行箱数 = len(list)（2——既有语义零变化守卫）
        fig, ax = plt.subplots()
        bp = ax.boxplot([[1., 2., 3.], [4., 5., 6.]])
        assert len(bp['boxes']) == 2

    def test_1d_single_box(self):
        # 1D 数组 → 单箱（py_to_vec_vec_f64 [_] 臂——mpl [X] 语义）
        fig, ax = plt.subplots()
        bp = ax.boxplot(FakeArray([1., 2., 3., 4., 5.], (5,)))
        assert len(bp['boxes']) == 1

    def test_3d_valueerror(self):
        # >2D → ValueError（mpl "must have 2 or fewer dimensions" 语义）
        fig, ax = plt.subplots()
        with pytest.raises(ValueError):
            ax.boxplot(FakeArray([float(i) for i in range(24)], (2, 3, 4)))

    def test_2d_positions_labels(self, tmp_path):
        # positions/labels 广播 n=cols（3）——渲染
        fig, ax = plt.subplots()
        fa = FakeArray([1., 2., 3., 4., 5., 6.], (2, 3))
        bp = ax.boxplot(fa, positions=[10., 20., 30.], labels=['a', 'b', 'c'])
        assert len(bp['boxes']) == 3
        p = tmp_path / "pos.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_2d_vert_false(self, tmp_path):
        # vert=False 水平 + 2D 列箱——渲染
        fig, ax = plt.subplots()
        fa = FakeArray([1., 2., 3., 4., 5., 6.], (2, 3))
        bp = ax.boxplot(fa, vert=False)
        assert len(bp['boxes']) == 3
        p = tmp_path / "h.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_plt_boxplot_2d_passthrough(self):
        # plt.boxplot 模块级直通（FakeArray 不被预转换——类型判别生效）
        fig, ax = plt.subplots()
        bp = plt.boxplot(FakeArray([1., 2., 3., 4., 5., 6.], (2, 3)))
        assert len(bp['boxes']) == 3