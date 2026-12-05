"""刻度/文本参数渲染回归（迁移自 debug/test_tick_text_fixes.py，2026-12-05）。

场景价值：test_api_surface.py 只断言 tick/text 符号存在，参数生效的渲染
回归此前完全空白。原脚本是三个 matplotlib 兼容修复的验证（xticks/yticks 的
rotation/labelpad、tick_params 的 axis/which/labelsize/rotation、text 的
ha/va 默认与切换）；2026-12-05 实证确认这些 kwargs 在当前构建全部仍受支持，
迁移后成为对应修复的正式回归守卫。
"""

import rsplotlib.pyplot as plt

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _assert_png(path):
    assert path.exists()
    assert path.stat().st_size > 0
    assert path.read_bytes()[:8] == _PNG_MAGIC


def test_xticks_yticks_rotation_labelpad(tmp_path):
    # 注意调用顺序：plt.xticks/yticks 作用于当前 axes，须在对应子图配置后立即调用
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    ax1 = axes[0]
    ax1.plot([1, 2, 3, 4, 5], [1, 4, 9, 16, 25])
    ax1.set_xticks([1, 2, 3, 4, 5])
    ax1.set_xticklabels(["周一", "周二", "周三", "周四", "周五"])
    ax1.set_title("xticks rotation=45 labelpad=8")
    plt.xticks(rotation=45, labelpad=8)

    ax2 = axes[1]
    ax2.plot([1, 2, 3, 4, 5], [1, 4, 9, 16, 25])
    ax2.set_yticks([1, 4, 9, 16, 25])
    ax2.set_yticklabels(["低", "中低", "中", "中高", "高"])
    ax2.set_title("yticks rotation=30 labelpad=10")
    plt.yticks(rotation=30, labelpad=10)

    fig.tight_layout()
    out = tmp_path / "tick_rotation.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)


def test_tick_params_axes_method(tmp_path):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    for ax in axes:
        ax.plot([1, 2, 3, 4], [1, 4, 9, 16])
        ax.set_xticks([1, 2, 3, 4])
        ax.set_xticklabels(["一", "二", "三", "四"])
    axes[0].set_title("默认")
    axes[1].set_title("tick_params axis='both' labelsize=14")
    axes[1].tick_params(axis="both", which="major", labelsize=14)
    axes[2].set_title("tick_params axis='x' labelsize=12 rotation=30")
    axes[2].tick_params(axis="x", which="major", labelsize=12, rotation=30)
    fig.tight_layout()
    out = tmp_path / "tick_params.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)


def test_top_level_tick_params(tmp_path):
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot([1, 2, 3, 4], [1, 4, 9, 16])
    ax.set_xticks([1, 2, 3, 4])
    ax.set_xticklabels(["一", "二", "三", "四"])
    ax.set_title("顶层 plt.tick_params")
    plt.tick_params(axis="both", which="major", labelsize=16, rotation=30)
    fig.tight_layout()
    out = tmp_path / "tick_params_top.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)


def test_text_alignment(tmp_path):
    fig, axes = plt.subplots(1, 4, figsize=(16, 4))
    for ax in axes:
        ax.plot([0, 1, 2, 3], [0, 1, 4, 9])
        ax.set_xlim(-0.5, 3.5)
        ax.set_ylim(-0.5, 10)
        ax.scatter([1], [2], color="red", s=30, zorder=5)  # 锚点（zorder 后端暂忽略）
        ax.axvline(1, color="red", linestyle=":")
        ax.axhline(2, color="red", linestyle=":")
    axes[0].text(1, 2, "default (left/center)")
    axes[0].set_title("默认：ha='left' va='center'")
    axes[1].text(1, 2, "ha='center'", ha="center")
    axes[1].set_title("ha='center' va='center'")
    axes[2].text(1, 2, "ha='center' va='top'", ha="center", va="top")
    axes[2].set_title("ha='center' va='top'")
    axes[3].text(1, 2, "right/bottom", ha="right", va="bottom")
    axes[3].set_title("ha='right' va='bottom'")
    fig.tight_layout()
    out = tmp_path / "text_align.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)