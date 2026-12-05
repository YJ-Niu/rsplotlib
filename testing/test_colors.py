"""P0-5 回归：颜色严格转换（Rust color_to_rgba 导出 + Python colors 接线）。

行为修正：未知颜色此前静默回退黑色（colorConverter），现按 mpl 语义抛
ValueError；新增模块级 to_rgba/to_rgb/to_hex/is_color_like。渲染路径的
parse_color 宽容回退保持不变（test_render_path_still_lenient 锁定）。
"""

import pytest

from rsplotlib import colors
from rsplotlib.colors import colorConverter


def test_to_rgba_hex_and_named():
    assert colors.to_rgba('#ff0000') == (1.0, 0.0, 0.0, 1.0)
    assert colors.to_rgba('#FF0000') == (1.0, 0.0, 0.0, 1.0)
    assert colors.to_rgba('red') == (1.0, 0.0, 0.0, 1.0)
    assert colors.to_rgba('RebeccaPurple') == pytest.approx(
        (102 / 255, 51 / 255, 153 / 255, 1.0))
    # C0-C9 循环记号（C0 = 默认循环首色 #1f77b4）
    assert colors.to_rgba('C0') == pytest.approx(
        (31 / 255, 119 / 255, 180 / 255, 1.0))


def test_to_rgba_sequence_and_none():
    assert colors.to_rgba((1.0, 0.5, 0.0)) == (1.0, 0.5, 0.0, 1.0)
    assert colors.to_rgba([0.0, 1.0, 0.0, 0.5]) == (0.0, 1.0, 0.0, 0.5)
    assert colors.to_rgba(None) == (0.0, 0.0, 0.0, 0.0)
    assert colors.to_rgba('none') == (0.0, 0.0, 0.0, 0.0)


def test_unknown_color_raises():
    # mpl 语义：显式报错（旧实现静默回退黑色——P0-5 修复点）
    with pytest.raises(ValueError):
        colors.to_rgba('notacolor')
    with pytest.raises(ValueError):
        colors.to_rgba('#gg0000')
    with pytest.raises(ValueError):
        colors.to_rgba((1.0, 0.0))  # 序列长度非法
    with pytest.raises(TypeError):
        colors.to_rgba(object())


def test_to_rgb_to_hex_and_alpha():
    assert colors.to_rgb('red') == (1.0, 0.0, 0.0)
    assert colors.to_hex('red') == '#ff0000'
    assert colors.to_hex('#00ff00') == '#00ff00'
    assert colors.to_rgba('red', alpha=0.5) == (1.0, 0.0, 0.0, 0.5)


def test_is_color_like():
    assert colors.is_color_like('red') is True
    assert colors.is_color_like('#123456') is True
    assert colors.is_color_like((0, 0, 0)) is True
    assert colors.is_color_like('notacolor') is False
    assert colors.is_color_like(object()) is False


def test_color_converter():
    rows = colorConverter.to_rgba_array(['red', '#00ff00', (0.0, 0.0, 1.0)])
    assert rows[0] == [1.0, 0.0, 0.0, 1.0]
    assert rows[1] == [0.0, 1.0, 0.0, 1.0]
    assert rows[2] == [0.0, 0.0, 1.0, 1.0]
    with pytest.raises(ValueError):
        colorConverter.to_rgba_array(['notacolor'])
    assert colorConverter.to_hex('red') == '#ff0000'
    assert colorConverter.is_color_like('C9') is True


def test_render_path_still_lenient(tmp_path):
    # 渲染路径走 parse_color 宽容回退（未改动）：正常颜色串/循环记号渲染无恙
    import rsplotlib.pyplot as plt

    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2], color='#ff0000')
    ax.plot([1, 2], [2, 1], color='C1')
    ax.plot([1, 2], [1, 1], color='rebeccapurple')
    out = tmp_path / "colors_render.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0