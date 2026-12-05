"""scatter 纯数值 list 快分支回归（2026-12-05 性能优化）。

对应 benchmarks/BASELINE.md 头号优化候选：ax.scatter 逐点着色此前对普通
list 要走 5 遍 Python 全量遍历（100k 点 ~115ms），现改为——_to_seq 对普通
序列直通 + _normalize_scatter 单遍 float 转换（目标 ~20-40ms）。
本文件锁定快分支的行为等价性：数值列表保持原值直传 Rust（无 hex 往返）、
单 RGB(A) 歧义语义不变、字符串色序列与 RGB 行数组仍走慢路径、混合内容回退。
"""

import rsplotlib.pyplot as plt
from rsplotlib.pyplot import _normalize_scatter, _to_seq


def test_to_seq_passthrough_plain_sequences():
    # 性能契约：普通 list/tuple 原样透传（不复制、不逐元素 _round_float）
    lst = [1, 2.5, 3]
    assert _to_seq(lst) is lst
    tup = (1, 2)
    assert _to_seq(tup) is tup
    # 标量仍走 _to_list（_round_float 归一）
    assert _to_seq(5) == 5


def test_numeric_list_fastpath():
    x = [0.0, 1.0, 2.0]
    y = [0.0, 1.0, 0.0]
    c = [0.0, 0.5, 1.0]
    use_multi, args, mappable = _normalize_scatter(
        x, y, None, c, 'o', None, 1.0, None, None, {'cmap': 'viridis'})
    assert use_multi is True
    # args 布局: (x, y, s, c, marker, label, alpha, edgecolor, linewidth, cmap, vmin, vmax)
    assert args[3] == c  # 数值保持原值（无 hex 往返）
    assert mappable == ('viridis', 0.0, 1.0)
    assert args[9] == 'viridis'  # cmap 名下传（快分支必须同时设置 cmap_name）
    assert args[10] == 0.0 and args[11] == 1.0


def test_fastpath_respects_vmin_vmax():
    use_multi, args, mappable = _normalize_scatter(
        [0.0, 1.0], [0.0, 1.0], None, [0.2, 0.8], 'o', None, 1.0, None, None,
        {'cmap': 'plasma', 'vmin': 0.0, 'vmax': 1.0})
    assert use_multi is True
    assert mappable == ('plasma', 0.0, 1.0)


def test_single_rgb_ambiguity_preserved():
    # 长度 3/4 且 != 点数 → 统一单色（既有语义，快分支不接管）
    use_multi, args, mappable = _normalize_scatter(
        [0.0, 1.0], [0.0, 1.0], None, [1.0, 0.0, 0.0], 'o', None, 1.0, None, None, {})
    assert use_multi is False
    assert args[3] == '#ff0000'


def test_string_color_sequence_slowpath():
    # 字符串色序列不满足快分支前置条件，走慢路径
    use_multi, args, mappable = _normalize_scatter(
        [0.0, 1.0], [0.0, 1.0], None, ['red', 'blue'], 'o', None, 1.0, None, None, {})
    assert use_multi is True
    assert args[3] == ['red', 'blue']
    assert mappable is None


def test_rgb_rows_slowpath():
    # 二维 RGB 行数组：慢路径 _rgba_to_hex 逐行
    use_multi, args, mappable = _normalize_scatter(
        [0.0, 1.0], [0.0, 1.0], None,
        [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], 'o', None, 1.0, None, None, {})
    assert use_multi is True
    assert args[3] == ['#ff0000', '#00ff00']
    assert mappable is None


def test_scatter_numeric_list_renders(tmp_path):
    # 端到端：1k 点逐点着色 + 分类 colormap 渲染
    fig, ax = plt.subplots()
    xs = [i * 0.1 for i in range(1000)]
    ax.scatter(xs, [v * 2 for v in xs],
               c=[(i % 100) / 100 for i in range(1000)], cmap='tab10')
    out = tmp_path / "fast_scatter.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0