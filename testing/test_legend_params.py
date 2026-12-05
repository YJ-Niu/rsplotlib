"""图例增强参数渲染回归（迁移自 debug/test_legend_enhanced.py，2026-12-05）。

场景价值：既有 legend 测试只覆盖 handles/labels 与 loc 路径，**kwargs 渲染
路径（frameon/shadow/title/labelcolor/spacing 等）此前零覆盖。按 testing/README.md
约定改造：tmp_path 产物 + PNG 校验断言，去掉 main()/print 与本机路径。
"""

import rsplotlib.pyplot as plt

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _assert_png(path):
    assert path.exists()
    assert path.stat().st_size > 0
    assert path.read_bytes()[:8] == _PNG_MAGIC


def _two_lines(ax):
    ax.plot([1, 2, 3], [1, 2, 3], label="线条A")
    ax.plot([1, 2, 3], [3, 2, 1], label="线条B")


def test_frameon_and_shadow(tmp_path):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    _two_lines(axes[0])
    axes[0].set_title("默认 frameon=True")
    axes[0].legend()
    _two_lines(axes[1])
    axes[1].set_title("frameon=False")
    axes[1].legend(frameon=False)
    _two_lines(axes[2])
    axes[2].set_title("shadow=True")
    axes[2].legend(shadow=True)
    fig.tight_layout()
    out = tmp_path / "frameon_shadow.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)


def test_title_and_labelcolor(tmp_path):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    _two_lines(axes[0])
    axes[0].set_title("带标题")
    axes[0].legend(title="图例标题")
    _two_lines(axes[1])
    axes[1].set_title("标题字号 14")
    axes[1].legend(title="图例标题", title_fontsize=14)
    axes[2].set_facecolor("#333333")
    axes[2].plot([1, 2, 3], [1, 2, 3], label="线条A", color="cyan")
    axes[2].plot([1, 2, 3], [3, 2, 1], label="线条B", color="magenta")
    axes[2].set_title("labelcolor=white")
    axes[2].legend(
        labelcolor="white",
        facecolor="#333333",
        edgecolor="white",
        title="深色主题",
        title_fontsize=12,
    )
    fig.tight_layout()
    out = tmp_path / "title_labelcolor.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)


def test_spacing_params(tmp_path):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    _two_lines(axes[0])
    axes[0].set_title("默认间距")
    axes[0].legend()
    _two_lines(axes[1])
    axes[1].set_title("紧凑间距")
    axes[1].legend(
        borderpad=0.2, labelspacing=0.3, handlelength=1.5, handletextpad=0.5
    )
    axes[2].plot([1, 2, 3], [1, 2, 3], label="线条A")
    axes[2].plot([1, 2, 3], [3, 2, 1], label="线条B")
    axes[2].plot([1, 2, 3], [2, 1, 2], label="线条C")
    axes[2].set_title("宽松间距 + ncol=2")
    axes[2].legend(
        ncol=2,
        borderpad=0.8,
        labelspacing=1.0,
        handlelength=3.0,
        handletextpad=1.2,
        columnspacing=2.5,
    )
    fig.tight_layout()
    out = tmp_path / "spacing.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)


def test_combined(tmp_path):
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot([1, 2, 3], [1, 2, 3], label="正弦", linestyle="--", marker="o")
    ax.plot([1, 2, 3], [3, 2, 1], label="余弦", linestyle=":", marker="s")
    ax.set_title("组合参数：title + shadow + spacing")
    ax.legend(
        title="函数",
        title_fontsize=13,
        shadow=True,
        borderpad=0.5,
        labelspacing=0.6,
        handlelength=2.5,
        handletextpad=0.8,
        fontsize=11,
    )
    fig.tight_layout()
    out = tmp_path / "combined.png"
    fig.savefig(str(out), dpi=120)
    _assert_png(out)