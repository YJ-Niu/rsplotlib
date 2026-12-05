"""图例布局行为契约（迁移自 debug/test_legend_orient.py，2026-12-05）。

原脚本期望「竖直图例扩 xlim / ncol=3 水平图例扩 ylim」——2026-12-05 实证：
当前构建的 legend **不改变轴范围**（三个场景 xlim/ylim 前后完全一致），这与
matplotlib 行为一致（mpl 的 legend 同样不修改轴限）。本测试锁定该 mpl 兼容
契约：legend() 不改轴范围 + 渲染链路完好。若未来引入"图例感知轴扩展"，
此测试会有意失败以提醒更新契约（并同步核对审计报告与 README 约定）。

改造说明：去掉 rsnumpy 依赖（纯 stdlib math）；原顶层裸执行改为 pytest 函数；
`import rsplotlib as plt` 顶层入口替换为 pyplot（双轨统一已由
test_pyplot_api.py::test_dual_track_unified 守卫）；本机绝对路径改 tmp_path。
"""

import math

import rsplotlib.pyplot as plt

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def test_legend_does_not_change_axis_limits(tmp_path):
    fig, axes = plt.subplots(1, 3, figsize=(24, 6))
    x = [i * 0.1 for i in range(100)]

    # 场景 1：6 条曲线的竖直图例（原脚本期望扩 xlim——当前行为为不变）
    ax1 = axes[0]
    for i in range(6):
        ax1.plot(x, [math.sin(v + i * 0.5) for v in x], label=f"curve {i + 1}")
    ax1.set_title("Vertical legend (limits unchanged)")
    before1 = ax1.get_xlim()
    ax1.legend(loc="upper right")
    assert ax1.get_xlim() == before1

    # 场景 2：ncol=3 水平图例（原脚本期望扩 ylim——当前行为为不变）
    ax2 = axes[1]
    for i in range(3):
        ax2.plot(x, [math.cos(v + i * 0.5) for v in x], label=f"cos {i + 1}")
    ax2.set_title("Horizontal legend (limits unchanged)")
    before2 = ax2.get_ylim()
    ax2.legend(loc="upper right", ncol=3)
    assert ax2.get_ylim() == before2

    # 场景 3：稀疏数据图例落入空白区（与原脚本预期一致：轴不变）
    ax3 = axes[2]
    ax3.plot(x, [math.sin(v) * 0.5 + 0.5 for v in x], label="sparse data")
    ax3.set_title("Legend in blank (no axis change)")
    before3 = (ax3.get_xlim(), ax3.get_ylim())
    ax3.legend(loc="upper right")
    assert (ax3.get_xlim(), ax3.get_ylim()) == before3

    out = tmp_path / "legend_layout.png"
    fig.savefig(str(out), dpi=80)
    assert out.exists()
    assert out.stat().st_size > 0
    assert out.read_bytes()[:8] == _PNG_MAGIC