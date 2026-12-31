"""P1.3 zorder 回归测试（2026-12-30）。

对应路线图 3.5「zorder 渲染顺序系统」：元素级 z 字段（z_orders 并行向量）
+ 渲染前 (zorder, 原序) 稳定排序。核心不变量：
- 默认 zorder 按 mpl 类别映射（patch/fill=1、line/marker=2、text=3）
- 同层元素 zorder 控制叠放（低→高，后绘制者在上）
- 同 zorder 保持插入序（稳定排序——mpl 语义）
- 网格分层（axisbelow）优先于 zorder（bar BelowGrid / line AboveGrid——
  跨层 zorder 不改变网格分界，与 mpl axisbelow='line' 语义一致）
- set_element_zorder 显式覆盖默认；越界静默忽略（防御）
"""

import os
import tempfile

from PIL import Image

import rsplotlib.pyplot as plt

# 跨平台临时目录（Windows 无 /tmp——CI 曾因硬编码 /tmp 全部 savefig 失败）
_TMP_DIR = tempfile.gettempdir()


def _center_rgb(path):
    """采样 PNG 中心像素 RGB。"""
    img = Image.open(path).convert("RGB")
    w, h = img.size
    return img.getpixel((w // 2, h // 2))


def _two_overlapping_lines(zorder_line2=None):
    """两条重叠水平线（均 AboveGrid pass）——zorder 控制叠放。"""
    fig, ax = plt.subplots(figsize=(4, 4))
    ax.plot([-0.4, 0.4], [0.5, 0.5], color="red", linewidth=10)   # 元素0 line1 z=2
    ax.plot([-0.4, 0.4], [0.5, 0.5], color="blue", linewidth=10)  # 元素1 line2 z=2
    if zorder_line2 is not None:
        ax.set_element_zorder(1, zorder_line2)
    fig.savefig(os.path.join(_TMP_DIR, "_zorder_test.png"), dpi=50)
    plt.close("all")
    return _center_rgb(os.path.join(_TMP_DIR, "_zorder_test.png"))


def test_default_zorder_category_mapping():
    """默认 zorder 按 mpl 类别映射：line=2、bar/patch=1、text=3。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])          # 元素0：Line z=2
    ax.bar([0, 1], [2, 3])                 # 元素1：Bar z=1
    ax.text(0.5, 0.5, "label")        # 元素2：Text z=3
    assert ax.get_element_zorder(0) == 2, "Line 默认 zorder 应为 2"
    assert ax.get_element_zorder(1) == 1, "Bar 默认 zorder 应为 1"
    assert ax.get_element_zorder(2) == 3, "Text 默认 zorder 应为 3"
    plt.close("all")


def test_set_element_zorder_overrides_default():
    """set_element_zorder 显式覆盖默认 zorder。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.bar([0, 1], [2, 3])
    ax.set_element_zorder(1, 5)  # bar 提到 5
    assert ax.get_element_zorder(1) == 5
    plt.close("all")


def test_zorder_out_of_bounds_defensive():
    """越界 zorder 操作静默忽略（防御——句柄失效场景与 remove 同约束）。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    assert ax.get_element_zorder(99) is None  # 越界读取 → None
    ax.set_element_zorder(99, 3)  # 越界写入 → 静默忽略，不崩
    plt.close("all")


def test_same_layer_zorder_stacking():
    """同层元素 zorder 控制叠放（低→高，后绘制者在上）。

    两条重叠线（均 AboveGrid）：默认同 z=2 → 稳定排序保持插入序 →
    line2(蓝) 后绘制在上；line2 z=1 → 排序 [line2, line1] → line1(红)
    在上；line2 z=5 → 排序 [line1, line2] → line2(蓝) 在上。
    """
    # 默认：蓝在上
    assert _two_overlapping_lines() == (0, 0, 255), "默认应蓝在上（插入序）"
    # line2 z=1 < line1 z=2 → 红在上
    assert _two_overlapping_lines(zorder_line2=1) == (255, 0, 0), "z=1 应红在上"
    # line2 z=5 > line1 → 蓝在上
    assert _two_overlapping_lines(zorder_line2=5) == (0, 0, 255), "z=5 应蓝在上"


def test_same_zorder_stable_insertion_order():
    """同 zorder 保持插入序（稳定排序——mpl 语义）。

    三线同 z=2：插入序 [l1红, l2绿, l3蓝] → 稳定排序不变 → l3(蓝) 最后
    绘制在上。交换 l1/l3 的 zorder 为相同值不改变相对序。
    """
    fig, ax = plt.subplots(figsize=(4, 4))
    ax.plot([-0.4, 0.4], [0.5, 0.5], color="red", linewidth=10)
    ax.plot([-0.4, 0.4], [0.5, 0.5], color="green", linewidth=10)
    ax.plot([-0.4, 0.4], [0.5, 0.5], color="blue", linewidth=10)
    # 全部显式设同 zorder=2（与默认相同——验证稳定性）
    ax.set_element_zorder(0, 2)
    ax.set_element_zorder(1, 2)
    ax.set_element_zorder(2, 2)
    fig.savefig(os.path.join(_TMP_DIR, "_zorder_stable.png"), dpi=50)
    plt.close("all")
    # 蓝（最后插入）应在最上
    assert _center_rgb(os.path.join(_TMP_DIR, "_zorder_stable.png")) == (0, 0, 255), "同 z 应稳定插入序（蓝在上）"


def test_grid_layer_dominates_cross_layer_zorder():
    """网格分层（axisbelow）优先于 zorder——跨层 zorder 不改变网格分界。

    bar（BelowGrid，z=1 默认）与 line（AboveGrid，z=2 默认）：即使 bar
    zorder 提到 5 > line，bar 仍在 BelowGrid pass 绘制（网格分层由元素
    类型决定，非 zorder）——与 mpl axisbelow='line' 语义一致。此测试
    锁定该行为不被 zorder 破坏：bar zorder 变更前后渲染字节完全相同
    （跨层 zorder 无效——网格分界由元素类型硬决定）。
    """
    def _render(bar_z=None):
        fig, ax = plt.subplots(figsize=(4, 4))
        ax.bar([0], [1], width=0.8, color="red")   # 元素0：BelowGrid
        ax.plot([-0.4, 0.4], [0.5, 0.5], color="blue", linewidth=10)  # 元素1：AboveGrid
        if bar_z is not None:
            ax.set_element_zorder(0, bar_z)
        fig.savefig(os.path.join(_TMP_DIR, "_zorder_grid.png"), dpi=50)
        plt.close("all")
        with open(os.path.join(_TMP_DIR, "_zorder_grid.png"), "rb") as f:
            return f.read()

    default_bytes = _render()
    z5_bytes = _render(bar_z=5)
    # 跨层 zorder 不改变渲染（网格分界由元素类型决定——bar 恒 BelowGrid）
    assert default_bytes == z5_bytes, (
        "跨层 zorder 不应改变渲染（网格分层优先——bar 恒 BelowGrid）"
    )


def test_zorder_cla_resets():
    """cla/clear 重置 z_orders（*self = Axes::new() 自动清空）。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.set_element_zorder(0, 7)
    assert ax.get_element_zorder(0) == 7
    ax.cla()
    # cla 后元素清空——z_orders 同步清空（越界读取 None）
    assert ax.get_element_zorder(0) is None, "cla 应重置 z_orders"
    plt.close("all")


def test_zorder_handle_remove_sync():
    """句柄 remove 同步删除 z_orders（保持与 elements 索引对齐）。

    Text.remove() → elements.remove(index) 同步移除 z_orders 同一索引：
    三元素 [Line z=2, text1 z=7(显式), text2 z=3(默认)]，remove text1
    （索引1）后索引左移——索引1 应变为原 text2 的 z=3；若 z_orders 未
    同步删除则读到残留的 7 或错位值。
    """
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 9])          # 元素0：Line z=2
    t1 = ax.text(0.1, 0.1, "A")            # 元素1：Text z=3（显式改 7）
    t2 = ax.text(0.2, 0.2, "B")            # 元素2：Text z=3（左移验证的填充元素）# noqa: F841
    ax.set_element_zorder(1, 7)
    assert ax.get_element_zorder(1) == 7

    t1.remove()  # 句柄 remove → elements 与 z_orders 同步删除索引1

    # 索引对齐验证：索引1 现为原 text2（默认 z=3），不得读到残留的 7
    assert ax.get_element_zorder(0) == 2, "未移除的元素0 zorder 不变"
    assert ax.get_element_zorder(1) == 3, (
        "remove 后 z_orders 应同步删除：索引1 应为原 text2 的 z=3 而非残留 7"
    )
    assert ax.get_element_zorder(2) is None, "元素总数减一：索引2 应越界（None）"

    # 越界防御：remove 后对已失效高位索引的读写均安全
    ax.set_element_zorder(2, 5)  # 越界写 → 静默忽略，不崩
    plt.close("all")
