"""rsplotlib.style - Matplotlib style 兼容接口（P0-7 实实现，2026-12-05）。

底层实现：Rust Style 类（名称记录）+ P0-7 样式 override 注册表（Rust 静态表
STYLE_OVERRIDES，utils/style.rs）：use() 把可消费键子集同步进 rcParams 并推入
注册表；Rust 消费点（Axes::new 种子 / Figure::new 与 pyfuncs figure·subplots
解析 / colors prop_cycle 循环 / plot·text 的 linewidth·fontsize·color 默认）
经访问器读取。此前为空壳（只记名字不改任何渲染参数）——P0-7 已实实现。

语义（mpl style.use 子集兼容——第十一批扩展外部 .mplstyle）：
- str：内置样式名（STYLELIB）+ 别名（mpl15/mpl20——mpl style_alias）+ **路径
  形态**（.mplstyle 后缀/现存文件——mpl use str/Path → rc_params_from_file
  语义）+ **名称形态用户库扫描**（按需——$MPLCONFIGDIR/stylelib（mpl 兼容
  ——mplstyle 可移植——默认 ~/.config/matplotlib/stylelib 镜像 mpl
  get_configdir）+ cwd（rsplotlib 实用扩展——mpl 不扫描 cwd——记录））；
  未知名 → OSError（mpl 文案语义适配）；'default' = 恢复默认设置（mpl 保留
  语义：rcParams.reset() + 清注册表）。
- Path：pathlib.Path → 路径形态。
- dict：自定义 rcParams 子集——未知键 UserWarning + 忽略（mpl _STYLE_BLACKLIST
  告警 analogous）。
- list：按序应用（每个元素 str/Path/dict）。
- mpl 累积语义：样式未定义的键保持当前值（rcParams.update 合并 + 注册表合并）。
- available = 内置 + 用户库扫描合并排序（**列表属性**——mpl available 语义
  （style/__init__.py@243）——_ 前缀私有样式不列；Style.available @property）。
- URL/点分包名（importlib.resources）形式不支持（OSError/TypeError——子集——
  记录）。

子集限制（docs/API_GAP_ANALYSIS.md 记录明细）：可消费键 = rsplotlib 渲染端
已接线键集（STYLELIB 逐样式注释）；'fast' 样式键集全部未接线 → use() 告警。
"""

import os
import pathlib
import warnings

from .. import rsplotlib as _rs
from ._rcparams import rcParams
from .stylelib import STYLELIB


# ==================== 外部 .mplstyle（第十一批）====================

_STYLE_EXTENSION = 'mplstyle'

# mpl style_alias（style/__init__.py@101）。
_STYLE_ALIAS = {'mpl20': 'default', 'mpl15': 'classic'}


def _infer_value(value):
    """mplstyle 值类型推断：'True'/'False' → bool；int/float → 数值；
    逗号分隔数值对 → tuple（mpl _rc_params_in_file 对 figure.figsize 等
    双值键的惯例：'6,2.5' → (6.0, 2.5)——defaults-step-4/5 实证
    mystyle.txt 'figure.figsize: 6,2.5' 此前返 str 致 figure() 收
    字符串 figsize 报 "expected tuple of length 2, but got tuple of
    length 5"（字符串按字符迭代 5 元素））；其余 str（hex 颜色含 '#'
    ——注释仅整行——不内联剥——mpl mplstyle 惯例）。"""
    if value == 'True':
        return True
    if value == 'False':
        return False
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    # 逗号分隔数值对（mplstyle figsize 等双值键惯例）
    if ',' in value:
        parts = [p.strip() for p in value.split(',')]
        if len(parts) >= 2:
            try:
                nums = [float(p) for p in parts if p]
                if nums:
                    return tuple(nums) if len(nums) != 1 else nums[0]
            except ValueError:
                pass
    return value


def _parse_mplstyle(path):
    """解析 .mplstyle 文件（matplotlibrc 格式子集——mpl _rc_params_in_file
    等效）：整行 # 注释 + 空行跳过；首个 ':' 分割（冒号前空格兼容——
    'key : value'）；坏行（无冒号/空键）宽松跳过（记录）。"""
    data = {}
    with open(path, 'r', encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            key, sep, value = line.partition(':')
            if not sep:
                continue
            key = key.strip()
            if not key:
                continue
            data[key] = _infer_value(value.strip())
    return data


def _user_library_paths():
    """用户样式库目录（第十一批——mpl 兼容 + rsplotlib 扩展——记录）：
    $MPLCONFIGDIR/stylelib（mpl env——mplstyle 可移植——默认
    ~/.config/matplotlib/stylelib 镜像 mpl get_configdir）+ cwd（rsplotlib
    实用扩展——mpl 不扫描 cwd）。"""
    cfg = os.environ.get('MPLCONFIGDIR') or os.path.join(
        os.path.expanduser('~'), '.config', 'matplotlib')
    return [os.path.join(cfg, 'stylelib'), os.getcwd()]


def _scan_user_style(name):
    """扫描用户样式库找 {name}.mplstyle（按需——无预计算 library 缓存——
    文件出现即生效——记录）；不可读/解析失败 → None（视为未找到——mpl
    _read_style_directory log.warning 宽松语义适配）。"""
    fname = f"{name}.{_STYLE_EXTENSION}"
    for d in _user_library_paths():
        cand = os.path.join(d, fname)
        if os.path.isfile(cand):
            try:
                return _parse_mplstyle(cand)
            except OSError:
                return None
    return None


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
        if isinstance(style_spec, (str, pathlib.Path)):
            specs = [style_spec]
        elif isinstance(style_spec, dict):
            specs = [style_spec]
        elif isinstance(style_spec, (list, tuple)):
            specs = list(style_spec)
        else:
            raise TypeError(
                f"style.use() expects str/Path/dict/list, got {type(style_spec).__name__} "
                f"(rsplotlib does not support style URLs/dotted package names)")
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
            if isinstance(spec, pathlib.Path):
                spec = str(spec)  # 第十一批：Path → str（路径形态）
            if not isinstance(spec, str):
                raise TypeError(
                    f"style.use() list elements must be str/Path/dict, got "
                    f"{type(spec).__name__}")
            # 第十一批：别名（mpl style_alias@101——mpl20/mpl15）。
            spec = _STYLE_ALIAS.get(spec, spec)
            if spec == 'default':
                # mpl 保留语义：恢复默认设置（全量 rcParams + 清注册表）
                rcParams.reset()
                _rs.clear_style_overrides()
                _record_current('default')
                return
            if spec in STYLELIB:
                data = dict(STYLELIB[spec])
            else:
                # 第十一批：外部样式——路径形态（.mplstyle 后缀/现存文件——
                # mpl use str/Path → rc_params_from_file）优先；名称形态 →
                # 用户库扫描（按需——MPLCONFIGDIR/stylelib + cwd——记录）。
                parsed = None
                # 相对路径按调用方 __file__ 目录解析（defaults-step-4/5 实证：
                # plt.style.use("./mystyle.txt")——mystyle.txt 与脚本同目录，
                # 直接 os.path.isfile(spec) 依赖进程 cwd（scan_runner 设 cwd=
                # 脚本目录可中，手动运行/其他 cwd 即失败）。调用方帧回溯
                # （sys._getframe 上溯本模块帧），取其 __file__ 目录拼接。
                _spec_path = spec
                if not os.path.isabs(spec) and not os.path.isfile(spec):
                    try:
                        import sys as _sys_style
                        _fr = _sys_style._getframe(1)
                        while _fr is not None:
                            _mod_name = _fr.f_globals.get('__name__', '')
                            _mod_file = _fr.f_globals.get('__file__')
                            if (not _mod_name.startswith(__name__.rsplit('.', 1)[0]
                                                        if '.' in __name__ else _mod_name)
                                    and _mod_file):
                                _spec_path = os.path.join(
                                    os.path.dirname(os.path.abspath(_mod_file)),
                                    spec)
                                break
                            _fr = _fr.f_back
                    except Exception:
                        _spec_path = spec
                if (_spec_path.endswith('.' + _STYLE_EXTENSION)
                        or os.path.isfile(_spec_path)):
                    try:
                        parsed = _parse_mplstyle(_spec_path)
                    except OSError as err:
                        raise OSError(
                            f"{spec!r} is not a valid style file path — {err}"
                        ) from err
                else:
                    parsed = _scan_user_style(spec)
                if parsed is None:
                    raise OSError(
                        f"{spec!r} is not a valid style name (available styles: "
                        f"{', '.join(sorted(STYLELIB))}; external: path form "
                        f"(.mplstyle/existing file) or user library name)")
                # 外部样式未知键过滤（dict 分支同源——rsplotlib rcParams
                # 子集——mpl _STYLE_BLACKLIST 告警 analogous；内置 STYLELIB
                # 为精选集无需过滤）。
                unknown = [k for k in parsed if k not in rcParams]
                for k in unknown:
                    warnings.warn(
                        f"Style includes unsupported key {k!r} — ignoring "
                        f"(rsplotlib rcParams subset)",
                        stacklevel=3,
                    )
                data = {k: v for k, v in parsed.items() if k in rcParams}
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

    @property
    def available(self):
        """返回可用样式列表（第十一批：内置 + 用户库扫描合并排序——mpl
        available 语义（_ 前缀私有样式不列——镜像）。"""
        names = set(self._impl.available())
        for d in _user_library_paths():
            if os.path.isdir(d):
                for fn in os.listdir(d):
                    if (fn.endswith('.' + _STYLE_EXTENSION)
                            and not fn.startswith('_')):
                        names.add(fn[: -(len(_STYLE_EXTENSION) + 1)])
        return sorted(names)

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


def __getattr__(name):
    """PEP 562 模块动态属性——第十一批 #6：mpl 语义 available 为**列表属性**
    （style/__init__.py@243 `available = []` + reload_library 切片赋值——
    `'x' in plt.style.available` 成员语义——mpl pyplot.py:67 镜像 `from
    matplotlib import style as style` 暴露）——每次访问返回新列表（内置 +
    用户库扫描合并排序——按需扫描——无 mpl reload_library 手动刷新——记录）；
    旧 available() 函数形态废弃（列表不可调用——mpl 一致——Style.available
    现为 @property（列表属性——style.available 直接访问）。"""
    if name == 'available':
        return style.available  # property 访问（返回列表——不可调用）
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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