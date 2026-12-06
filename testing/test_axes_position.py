"""Axes.get/set_position 回归（第十三批，2026-12-06）。

对照 mpl axes/_base.py：get_position@1152(original=False) → Bbox（original
=分配 / active=实际绘制——aspect 调整）+ set_position@1176(pos,
which='both')（'both'/'original'/'active'）。
- rsplotlib hybrid 设计：position（创建期注入——original——5 创建点：
  subplots 单轴全幅/多轴 track_edges 网格边/add_subplot spec/add_axes
  直接/twin 继承）+ position_override（set_position——active——渲染优先
  消费）；get_position 返回 [l,b,w,h] list（非 Bbox——子集——记录）。
- which 语义：'both'（默认——双写）/ 'original'（仅写 position——active
  未显式设置时 get_position() 跟随——务实取舍——记录）/ 'active'（仅写
  override——渲染优先）/ 无效 ValueError；pos 非 4 元素 ValueError。
- cla 跨 clear 保持（mpl cla 不移动轴）。
"""
import pytest

import rsplotlib.pyplot as plt


class TestGetPosition:
    def test_subplots_single_full_frame(self):
        fig, ax = plt.subplots()
        assert ax.get_position() == [0.0, 0.0, 1.0, 1.0]

    def test_subplots_multi_grid_edges(self):
        fig, axes = plt.subplots(1, 2)
        ax1, ax2 = axes[0], axes[1]
        p1 = ax1.get_position()
        p2 = ax2.get_position()
        assert p1 is not None and p2 is not None
        assert len(p1) == 4 and len(p2) == 4
        assert p1[2] > 0 and p2[2] > 0  # 宽度正
        assert p2[0] > p1[0]  # 第二列在右（track_edges 含 wspace）

    def test_add_axes_direct(self):
        fig = plt.figure()
        ax = fig.add_axes([0.2, 0.3, 0.4, 0.5])
        assert ax.get_position() == [0.2, 0.3, 0.4, 0.5]

    def test_add_axes_legacy_four_arg(self):
        # rsplotlib 既有四参形态向后兼容（pyplot.py:2941 调用点——mpl
        # rect 形态双轨）。
        fig = plt.figure()
        ax = fig.add_axes(0.2, 0.3, 0.4, 0.5)
        assert ax.get_position() == [0.2, 0.3, 0.4, 0.5]

    def test_twin_inherits_position(self):
        fig, ax = plt.subplots()
        ax.set_position([0.15, 0.25, 0.35, 0.45])
        ax2 = ax.twinx()
        assert ax2.get_position() == ax.get_position()

    def test_add_subplot_injection_loose(self):
        fig = plt.figure()
        ax = fig.add_subplot(2, 1, 1)  # pyplot patch → SubplotSpec 转换
        p = ax.get_position()
        assert p is not None and len(p) == 4
        assert p[2] > 0 and p[3] > 0  # 宽高正


class TestSetPosition:
    def test_set_position_both_default(self):
        fig, ax = plt.subplots()
        ax.set_position([0.1, 0.2, 0.3, 0.4])
        assert ax.get_position() == [0.1, 0.2, 0.3, 0.4]  # active → override
        assert ax.get_position(original=True) == [0.1, 0.2, 0.3, 0.4]  # 双写

    def test_set_position_which_active(self):
        fig, ax = plt.subplots()
        ax.set_position([0.1, 0.2, 0.3, 0.4], which="active")
        assert ax.get_position() == [0.1, 0.2, 0.3, 0.4]
        # original 仍为创建注入值（单轴全幅——确定性）
        assert ax.get_position(original=True) == [0.0, 0.0, 1.0, 1.0]

    def test_set_position_which_original_follows(self):
        fig, ax = plt.subplots()
        ax.set_position([0.5, 0.5, 0.2, 0.2], which="original")
        assert ax.get_position(original=True) == [0.5, 0.5, 0.2, 0.2]
        # 务实取舍：active 未显式设置 → get_position() 跟随 position（记录）
        assert ax.get_position() == [0.5, 0.5, 0.2, 0.2]

    def test_set_position_tuple_input(self):
        fig, ax = plt.subplots()
        ax.set_position((0.1, 0.2, 0.3, 0.4))  # tuple 输入
        assert ax.get_position() == [0.1, 0.2, 0.3, 0.4]

    def test_set_position_invalid_len_valueerror(self):
        fig, ax = plt.subplots()
        with pytest.raises(ValueError):
            ax.set_position([0.1, 0.2])

    def test_set_position_invalid_which_valueerror(self):
        fig, ax = plt.subplots()
        with pytest.raises(ValueError):
            ax.set_position([0.1, 0.2, 0.3, 0.4], which="bogus")

    def test_set_position_bytes_effect(self, tmp_path):
        # 渲染效果决定性：override 移动轴 → 字节差异
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        p1 = tmp_path / "default.png"
        fig.savefig(str(p1), dpi=60)
        ax.set_position([0.5, 0.5, 0.4, 0.4])
        p2 = tmp_path / "moved.png"
        fig.savefig(str(p2), dpi=60)
        assert p1.read_bytes() != p2.read_bytes()

    def test_cla_preserves_position(self):
        fig, ax = plt.subplots()
        ax.set_position([0.2, 0.3, 0.4, 0.5])
        ax.cla()  # mpl cla 不移动轴——stash 保持
        assert ax.get_position() == [0.2, 0.3, 0.4, 0.5]
        assert ax.get_position(original=True) == [0.2, 0.3, 0.4, 0.5]