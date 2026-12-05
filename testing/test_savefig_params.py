"""P0-8 回归：savefig 扩参（facecolor 覆盖 / bbox_inches='tight' / 未支持参数告警）。

对应审计报告 P0-8：savefig 此前只认 filename+dpi，其余 mpl 参数被静默丢弃。
现在 facecolor 真实生效（仅本次保存临时覆盖、渲染后恢复）、bbox_inches='tight'
落地为保存前应用紧凑布局；pad_inches/edgecolor/orientation/transparent 与未知
参数显式告警而非静默丢弃。
"""

import warnings

import pytest

import rsplotlib.pyplot as plt


def _make_fig():
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 2], label='a')
    ax.legend()
    ax.set_title('savefig params')
    return fig


def test_savefig_facecolor_override_takes_effect(tmp_path):
    # facecolor 覆盖真实改变输出（黑底 vs 默认底字节不同），且保存后恢复持久状态
    fig = _make_fig()
    out_black = tmp_path / "fc_black.png"
    out_normal = tmp_path / "fc_normal.png"
    fig.savefig(str(out_black), facecolor='black')
    fig.savefig(str(out_normal))
    assert out_black.stat().st_size > 0
    assert out_normal.stat().st_size > 0
    assert out_black.read_bytes() != out_normal.read_bytes()


def test_savefig_svg_and_dpi(tmp_path):
    fig = _make_fig()
    out_svg = tmp_path / "fc.svg"
    fig.savefig(str(out_svg), facecolor='white')
    assert out_svg.exists() and out_svg.stat().st_size > 0
    out_100 = tmp_path / "d100.png"
    out_300 = tmp_path / "d300.png"
    fig.savefig(str(out_100), dpi=100)
    fig.savefig(str(out_300), dpi=300)
    # 300dpi 像素数为 100dpi 的 9 倍，PNG 体积应更大
    assert out_300.stat().st_size > out_100.stat().st_size


def test_module_savefig_bbox_tight(tmp_path):
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    out = tmp_path / "tight.png"
    plt.savefig(str(out), dpi=120, facecolor='white', bbox_inches='tight')
    assert out.exists() and out.stat().st_size > 0


def test_unsupported_kwargs_warn(tmp_path):
    plt.figure()
    plt.plot([1, 2], [1, 2])
    path = tmp_path / "warn.png"
    # orientation 已对齐 mpl 改为静默接受（单独由 test_orientation_silent_mpl_parity 覆盖）
    for kw in ({'pad_inches': 0.5}, {'edgecolor': 'black'},
               {'transparent': True}, {'bogus_param': 1}, {'bbox_inches': (0, 0, 1, 1)}):
        with pytest.warns(UserWarning):
            plt.savefig(str(path), **kw)


def test_default_kwargs_no_warn(tmp_path):
    # mpl 默认值不触发告警
    plt.figure()
    plt.plot([1, 2], [1, 2])
    path = tmp_path / "ok.png"
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        plt.savefig(str(path), orientation='portrait', bbox_inches='standard')
    assert path.exists()


def test_axes_facecolor_fill_takes_effect(tmp_path):
    # #20 实证回归：axes 区域背景填充已接线（render fill_bg 分支：主轴填充 /
    # twin 不填充 / axis_off 透明）——黑底与默认底的 PNG 字节必须不同。
    # 历史注：曾误判为 no-op（宽 grep 30 条截断未见消费点），像素探针推翻。
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 4, 2])
    out_default = tmp_path / "ax_fc_default.png"
    fig.savefig(str(out_default), dpi=60)
    ax.set_facecolor("black")
    out_black = tmp_path / "ax_fc_black.png"
    fig.savefig(str(out_black), dpi=60)
    assert out_default.read_bytes() != out_black.read_bytes()


def test_orientation_silent_mpl_parity(tmp_path):
    # mpl 仅对 PostScript 打印应用 orientation（backend_bases.py），栅格输出静默接受——对齐（#22）
    plt.figure()
    plt.plot([1, 2], [1, 2])
    path = tmp_path / "orient.png"
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        plt.savefig(str(path), orientation='landscape')
    assert path.exists()


def test_svg_transparent_no_warn(tmp_path):
    # SVG 输出无背景矩形（fill_bg=False）天然透明——transparent=True 静默通过（#22）
    plt.figure()
    plt.plot([1, 2], [1, 2])
    path = tmp_path / "transparent.svg"
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        plt.savefig(str(path), transparent=True)
    assert path.exists()