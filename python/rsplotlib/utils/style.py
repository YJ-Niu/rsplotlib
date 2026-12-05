"""rsplotlib.style - Matplotlib style 兼容接口（P0-7 实实现，2026-12-05）。

底层实现：Rust Style 类（名称记录）+ P0-7 样式 override 注册表（Rust 静态表
STYLE_OVERRIDES，utils/style.rs）：use() 把可消费键子集同步进 rcParams 并推入
注册表；Rust 消费点（Axes::new 种子 / Figure::new 与 pyfuncs figure·subplots
解析 / colors prop_cycle 循环 / plot·text 的 linewidth·fontsize·color 默认）
经访问器读取。此前为空壳（只记名字不改任何渲染参数）——P0-7 已实实现。

语义（mpl style.use 子集兼容）：
- str：内置样式名（STYLELIB/AVAILABLE_STYLES）；未知名 → OSError（mpl 文案
  语义）；'default' = 恢复默认设置（mpl 保留语义：rcParams.reset() + 清注册表）。
- dict：自定义 rcParams 子集——未知键 UserWarning + 忽略（mpl _STYLE_BLACKLIST
  告警 analogous）。
- list：按序应用（每个元素 str/dict）。
- mpl 累积语义：样式未定义的键保持当前值（rcParams.update 合并 + 注册表合并）。
- 样式文件路径/URL/点分包名形式不支持（TypeError——子集）。

子集限制（docs/API_GAP_ANALYSIS.md 记录明细）：可消费键 = rsplotlib 渲染端
已接线键集（STYLELIB 逐样式注释）；'fast' 样式键集全部未接线 → use() 告警。
"""

import warnings

from .. import rsplotlib as _rs
from ._rcparams import rcParams
from .stylelib import STYLELIB


# ==================== 可用样式 ====================

AVAILABLE_STYLES = [
    'default',
    'classic',
    'ggplot',
    'seaborn-v0_8',
    'fast',
    'fivethirtyeight',
    'grayscale',
    'dark_background',
    'bmh',
    'tableau-colorblind10',
]


def _stringify(v):
    """样式值字符串化（Rust 注册表存储格式）：list/tuple → ',' 连接；
    bool → 'True'/'False'（Rust 侧大小写不敏感解析）；标量 → str()。"""
    if isinstance(v, (list, tuple)):
        return ','.join(str(x) for x in v)
    if isinstance(v, bool):
        return 'True' if v else 'False'
    return str(v)


def _record_current(label):
    """记录当前样式名（Rust Style 类——mpl style.current 类似）。"""
    style._impl.use_(label)


class Style:
    """样式管理器

    底层实现：Rust Style + P0-7 override 注册表
    """

    def __init__(self):
        self._impl = _rs.Style()

    def use(self, style_spec):
        """应用样式（mpl style.use 子集语义——见模块 docstring）。

        Args:
            style_spec: 内置样式名 (str) / 自定义 rcParams 子集 (dict) /
                列表（按序应用）
        """
        if isinstance(style_spec, str):
            specs = [style_spec]
        elif isinstance(style_spec, dict):
            specs = [style_spec]
        elif isinstance(style_spec, (list, tuple)):
            specs = list(style_spec)
        else:
            raise TypeError(
                f"style.use() expects str/dict/list, got {type(style_spec).__name__} "
                f"(rsplotlib does not support style file paths/URLs/dotted names)")
        for spec in specs:
            self._apply_one(spec)

    def _apply_one(self, spec):
        if isinstance(spec, dict):
            # 自定义 rcParams 子集：未知键 UserWarning + 忽略
            unknown = [k for k in spec if k not in rcParams]
            for k in unknown:
                warnings.warn(
                    f"Style includes unsupported key {k!r} — ignoring "
                    f"(rsplotlib rcParams subset)",
                    stacklevel=3,
                )
            data = {k: v for k, v in spec.items() if k in rcParams}
            label = '<dict>'
        else:
            if not isinstance(spec, str):
                raise TypeError(
                    f"style.use() list elements must be str/dict, got "
                    f"{type(spec).__name__}")
            if spec == 'default':
                # mpl 保留语义：恢复默认设置（全量 rcParams + 清注册表）
                rcParams.reset()
                _rs.clear_style_overrides()
                _record_current('default')
                return
            if spec not in STYLELIB:
                raise OSError(
                    f"{spec!r} is not a valid style name (available styles: "
                    f"{', '.join(sorted(STYLELIB))})")
            data = dict(STYLELIB[spec])
            if not data:
                warnings.warn(
                    f"style {spec!r}: no keys supported by rsplotlib's subset "
                    f"— no visible effect",
                    stacklevel=3,
                )
            label = spec
        # 应用（mpl 累积语义：样式未定义的键保持当前值）
        rcParams.update(data)  # 合并 + font.sans-serif 触发字体钩子
        current = dict(_rs.get_style_overrides())  # 注册表读回（合并基底）
        current.update({k: _stringify(v) for k, v in data.items()})
        keys = list(current.keys())
        _rs.set_style_overrides(keys, [current[k] for k in keys])
        _record_current(label)

    def available(self):
        """返回可用样式列表"""
        return self._impl.available()

    @property
    def current(self):
        return self._impl.current

    def context(self, style_spec):
        """返回一个上下文管理器，用于临时应用样式

        退出时完整恢复状态（rcParams + override 注册表 + 当前名）。

        Example:
            with style.context('seaborn-v0_8'):
                plt.plot(x, y)
        """
        return _StyleContext(style_spec)


# 全局样式实例
style = Style()


def use(style_spec):
    """应用样式（模块级函数；mpl style.use 子集语义）"""
    style.use(style_spec)


def available():
    """返回可用样式列表"""
    return style.available()


def current():
    """返回当前样式名称"""
    return style.current


class _StyleContext:
    """样式上下文管理器（完整状态保存/恢复）"""

    def __init__(self, style_spec):
        self._spec = style_spec
        self._saved = None

    def __enter__(self):
        self._saved = (
            dict(rcParams),                    # rcParams 快照
            dict(_rs.get_style_overrides()),   # override 注册表快照
            style.current,                    # 当前名
        )
        style.use(self._spec)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._saved is not None:
            rc_copy, overrides, cur = self._saved
            rcParams.clear()       # 清空恢复（update 走 C 级通道 + 字体钩子）
            rcParams.update(rc_copy)
            keys = list(overrides.keys())
            _rs.set_style_overrides(keys, [overrides[k] for k in keys])
            _record_current(cur)
            self._saved = None
        return False


def context(style_spec):
    """返回一个上下文管理器，用于临时应用样式

    Example:
        with style.context('seaborn-v0_8'):
            plt.plot(x, y)
    """
    return _StyleContext(style_spec)