"""P0-7 style.use 实实现回归（第二批 2026-12-05）。

旧行为：style.use() 空壳——Rust Style.use_ 只记名字，不改任何渲染参数
（docs/API_GAP_ANALYSIS.md P0-7）。现在：mpl style.use 子集兼容实实现——
STYLELIB 数据（10 样式，可消费键子集，移植自 mplstyle）+ rcParams 与 Rust
override 注册表双写 + 消费点（Axes::new 种子 / Figure·figure·subplots 解析 /
prop_cycle 颜色循环 / plot·text·scatter·imshow 的 linewidth·fontsize·color·
cmap 默认）。mpl 累积语义（样式未定义的键保持当前值）；'default' = 恢复默认；
未知名 → OSError；'fast' 无接线键 → 告警；dict/list 形式支持；context 完整
恢复状态（rcParams + 注册表 + 名）。

隔离断言技巧：dict 形式只设单个键 → 渲染字节差异唯一归因该键接线
（text.color/xtick.color/axes.grid/image.cmap）；getter 可观察者
（prop_cycle 线色 / lines.linewidth / font.size / margins / PNG 尺寸）直接
断言值。
"""

import hashlib
import struct

import pytest

import rsplotlib.pyplot as plt
import rsplotlib.rsplotlib as _rs
from rsplotlib.utils import style as style_mod
from rsplotlib.utils._rcparams import rcParams
from rsplotlib.utils.stylelib import STYLELIB


@pytest.fixture(autouse=True)
def _reset_style():
    """每用例后恢复默认样式 + 关图（conftest 只管图，样式状态需本 fixture
    隔离——rcParams 与注册表都是全局态）"""
    yield
    style_mod.use('default')
    plt.close('all')


def _md5(path):
    return hashlib.md5(open(path, 'rb').read()).hexdigest()


# ==================== 应用 / rcParams / 注册表同步 ====================


def test_use_ggplot_syncs_rcparams_and_registry():
    style_mod.use('ggplot')
    assert style_mod.current() == 'ggplot'
    assert rcParams['axes.grid'] is True
    assert rcParams['axes.facecolor'] == '#e5e5e5'
    assert rcParams['axes.linewidth'] == 1.0
    ov = dict(_rs.get_style_overrides())
    assert ov['axes.grid'] == 'True'  # 字符串化（bool → 'True'）
    assert ov['axes.prop_cycle'].startswith('#e24a33')


def test_default_reverts_everything():
    style_mod.use('ggplot')
    style_mod.use('default')
    assert style_mod.current() == 'default'
    assert rcParams['axes.grid'] is False
    assert rcParams['axes.facecolor'] == 'white'
    assert _rs.get_style_overrides() == []


def test_cumulative_semantics():
    # mpl：样式未定义的键保持当前值——ggplot（无 figsize）接在
    # seaborn（figsize 8×5.5）之后，figsize 保持 seaborn 值
    style_mod.use('seaborn-v0_8')
    assert tuple(rcParams['figure.figsize']) == (8.0, 5.5)
    style_mod.use('ggplot')
    assert tuple(rcParams['figure.figsize']) == (8.0, 5.5)  # 保持
    assert rcParams['axes.grid'] is True  # ggplot 自身设置
    ov = dict(_rs.get_style_overrides())
    assert ov['figure.figsize'] == '8.0,5.5'  # 注册表同为累积语义


def test_unknown_style_oserror():
    with pytest.raises(OSError, match='is not a valid style name'):
        style_mod.use('nonexistent-style')


def test_fast_warns_no_effect():
    # fast 的 mplstyle 键集（path.simplify/agg.path.chunksize）全不在
    # rsplotlib 控制面 → 告警而非静默 no-op
    with pytest.warns(UserWarning, match='no keys supported'):
        style_mod.use('fast')
    assert style_mod.current() == 'fast'


def test_dict_form_and_unknown_key_warning():
    with pytest.warns(UserWarning, match='bogus.key'):
        style_mod.use({'axes.grid': True, 'bogus.key': 1})
    assert rcParams['axes.grid'] is True
    assert 'bogus.key' not in rcParams  # 未知键未写入


def test_list_form_applies_in_order():
    style_mod.use(['ggplot', 'dark_background'])
    assert style_mod.current() == 'dark_background'
    assert rcParams['axes.facecolor'] == 'black'  # 后者生效


def test_bad_spec_type():
    with pytest.raises(TypeError):
        style_mod.use(123)


def test_context_restores_rcparams_and_registry():
    before = dict(rcParams)
    before_ov = dict(_rs.get_style_overrides())
    with style_mod.context('ggplot'):
        assert rcParams['axes.grid'] is True
    assert dict(rcParams) == before  # 完整恢复
    assert dict(_rs.get_style_overrides()) == before_ov


# ==================== 样式面/数据完整性 ====================


def test_new_rcparams_keys_present():
    for k in ('axes.xmargin', 'axes.ymargin', 'axes.linewidth', 'grid.color',
             'grid.linestyle', 'grid.linewidth', 'xtick.color', 'ytick.color',
             'axes.labelcolor', 'image.cmap', 'axes.prop_cycle'):
        assert k in rcParams
        assert rcParams.find(k) == k


def test_stylelib_keys_subset_of_rcparams():
    # 一致性不变量：样式数据键 ⊆ rcParams 键表（双写一致——防止未来
    # 样式数据加入 rcParams 拒收的键造成两侧状态分裂）
    for name, data in STYLELIB.items():
        for k in data:
            assert k in rcParams, f"style {name!r} key {k!r} not in rcParams"
            assert rcParams.find(k) == k


def test_available_matches_stylelib(tmp_path, monkeypatch):
    # 第十一批 #6：available 为列表属性（mpl 语义——Style.available
    # @property + 模块 __getattr__——不可调用）；扫描合并 → monkeypatch
    # 隔离（MPLCONFIGDIR + cwd → 空 tmp——确定性）；断言放宽为子集（Rust
    # 静态表 + 扫描可扩展——STYLELIB ⊆ available 不变量保持）。
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    assert sorted(style_mod.AVAILABLE_STYLES) == sorted(STYLELIB.keys())
    assert style_mod.available == sorted(style_mod.available)
    assert set(STYLELIB.keys()) <= set(style_mod.available)


def test_pyplot_style_reexport():
    # pyplot 重导出的 style 实例与 utils.style 同一（plt.style.use 可用）
    assert plt.style is style_mod.style
    plt.style.use('ggplot')
    assert rcParams['axes.grid'] is True


# ==================== 渲染消费（getter 直接观察） ====================


def test_prop_cycle_changes_line_color():
    plt.figure()
    plt.plot([1, 2], [1, 2])
    assert plt.gca().get_lines()[0].get_color() == '#1f77b4'  # 默认 C0 tab10
    plt.close('all')
    style_mod.use('ggplot')
    plt.figure()
    plt.plot([1, 2], [1, 2])
    assert plt.gca().get_lines()[0].get_color() == '#e24a33'  # ggplot C0
    plt.close('all')


def test_lines_linewidth_wiring():
    plt.figure()
    plt.plot([1, 2], [1, 2])
    assert plt.gca().get_lines()[0].get_linewidth() == pytest.approx(1.5)
    plt.close('all')
    style_mod.use({'lines.linewidth': 5.0})
    plt.figure()
    plt.plot([1, 2], [1, 2])
    assert plt.gca().get_lines()[0].get_linewidth() == pytest.approx(5.0)
    plt.close('all')


def test_font_size_wiring():
    fig, ax = plt.subplots()
    t1 = ax.text(1, 1, 'x')
    assert t1.get_fontsize() == pytest.approx(10.0)  # 默认 font.size
    plt.close('all')
    style_mod.use({'font.size': 14.0})
    fig2, ax2 = plt.subplots()
    t2 = ax2.text(1, 1, 'y')
    assert t2.get_fontsize() == pytest.approx(14.0)
    plt.close('all')


def test_classic_margins_and_seaborn_figsize(tmp_path):
    # classic：axes.xmargin/ymargin 0 → margins getter；
    # seaborn：figure.figsize 8×5.5 → savefig PNG 800×550（dpi=100）
    style_mod.use('classic')
    fig, ax = plt.subplots()
    assert ax.margins() == pytest.approx((0.0, 0.0))
    plt.close('all')
    style_mod.use('default')
    fig2, ax2 = plt.subplots()
    assert ax2.margins() == pytest.approx((0.05, 0.05))  # 恢复默认
    plt.close('all')
    style_mod.use('seaborn-v0_8')
    plt.figure()
    out = tmp_path / 'seaborn.png'
    plt.savefig(str(out), dpi=100)
    plt.close('all')
    data = out.read_bytes()
    w, h = struct.unpack('>II', data[16:24])  # PNG IHDR
    assert (w, h) == (800, 550)


# ==================== 渲染消费（单键隔离字节差异） ====================


def test_text_color_wiring_isolated(tmp_path):
    # dict 只设 text.color → 背景/spine 不变，仅文本色变（默认黑 vs 白——
    # 白底白字不可见 → 字节差异唯一归因文本色接线）
    plt.figure()
    plt.text(1, 1, 'hello')
    p1 = tmp_path / 'black.png'
    plt.savefig(str(p1), dpi=60)
    plt.close('all')
    style_mod.use({'text.color': 'white'})
    plt.figure()
    plt.text(1, 1, 'hello')
    p2 = tmp_path / 'white.png'
    plt.savefig(str(p2), dpi=60)
    plt.close('all')
    assert _md5(str(p1)) != _md5(str(p2))


def test_tick_color_wiring_isolated(tmp_path):
    # dict 只设 xtick.color → x 刻度标签/刻度线白（不可见）vs 默认黑
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    p1 = tmp_path / 'tick_black.png'
    plt.savefig(str(p1), dpi=60)
    plt.close('all')
    style_mod.use({'xtick.color': 'white'})
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    p2 = tmp_path / 'tick_white.png'
    plt.savefig(str(p2), dpi=60)
    plt.close('all')
    assert _md5(str(p1)) != _md5(str(p2))


def test_axes_grid_wiring_isolated(tmp_path):
    # dict 只设 axes.grid → 新 axes 网格开（网格线出现 → 字节差异）
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    p1 = tmp_path / 'grid_off.png'
    plt.savefig(str(p1), dpi=60)
    plt.close('all')
    style_mod.use({'axes.grid': True})
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    p2 = tmp_path / 'grid_on.png'
    plt.savefig(str(p2), dpi=60)
    plt.close('all')
    assert _md5(str(p1)) != _md5(str(p2))


def test_scatter_cmap_wiring(tmp_path):
    # image.cmap 接 scatter 数值 c 路径（mpl Colorizer _val_or_rc 语义）：
    # gray vs 默认 viridis 字节差异
    vals = list(range(10))
    plt.figure()
    plt.scatter(vals, vals, c=vals)
    p1 = tmp_path / 'sc_viridis.png'
    plt.savefig(str(p1), dpi=60)
    plt.close('all')
    style_mod.use({'image.cmap': 'gray'})
    plt.figure()
    plt.scatter(vals, vals, c=vals)
    p2 = tmp_path / 'sc_gray.png'
    plt.savefig(str(p2), dpi=60)
    plt.close('all')
    assert _md5(str(p1)) != _md5(str(p2))


def test_get_cmap_none_uses_image_cmap():
    # mpl get_cmap(None) → rcParams['image.cmap']（pyplot.py:2731 实证）
    assert plt.get_cmap().name == 'viridis'
    style_mod.use({'image.cmap': 'gray'})
    assert plt.get_cmap().name == 'gray'


# ==================== 逐样式渲染验证 ====================


@pytest.mark.parametrize('style_name', [
    'classic', 'ggplot', 'seaborn-v0_8', 'fivethirtyeight', 'grayscale',
    'dark_background', 'bmh', 'tableau-colorblind10',
])
def test_each_style_changes_rendering(style_name, tmp_path):
    # 8 个有接线键的样式各自产生可见渲染差异（'fast' 无接线键 →
    # 告警测试单独覆盖；'default' → 恢复测试单独覆盖）
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    p_base = tmp_path / 'base.png'
    plt.savefig(str(p_base), dpi=60)
    plt.close('all')
    style_mod.use(style_name)
    plt.figure()
    plt.plot([1, 2, 3], [1, 4, 2])
    p_styled = tmp_path / 'styled.png'
    plt.savefig(str(p_styled), dpi=60)
    plt.close('all')
    assert _md5(str(p_base)) != _md5(str(p_styled)), \
        f"style {style_name!r} produced no visible rendering change"