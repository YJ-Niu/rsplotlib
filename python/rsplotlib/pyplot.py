"""rsplotlib.pyplot - Matplotlib pyplot 兼容接口

此模块提供与 matplotlib.pyplot 兼容的 API，所有函数代理到 rsplotlib 核心模块。
使用方法: import rsplotlib.pyplot as plt
"""

import math
import warnings
import builtins as _bi_mod  # noqa: F401  (markevery 补丁消费 builtins.len)

from . import rsplotlib as _rsplotlib
from .rsplotlib import AnnotationHandle, Axes, Figure  # noqa: F401  # 类型注解用（Pylance 悬停链路）
from .figure._defaults import DEFAULT_FIGSIZE
# patches 命名空间导出（mpl pyplot.py:168-169 同款：from matplotlib.patches
# import Circle/Rectangle/...——plt.Circle 等用户脚本高频入口；2026-12-18
# vswr_analyze.py 端到端断点修复。子集：Arrow/Wedge/PathPatch 未含——见
# patches.py 模块 docstring）
from .patches import (  # noqa: F401
    Circle,
    Ellipse,
    FancyArrowPatch,
    Polygon,
    Rectangle,
)
# ============ ticker 类导出（mpl.pyplot.* 兼容，2026-12-31） ============
# rs_test 实证（tick-labels-variation:31 / interactive-loupe:29,32 /
# scales-comparison:40 / scales-custom:40）：plt.NullFormatter() /
# plt.FormatStrFormatter(...) 等——此前仅 rsplotytest.ticker 子模块可用，
# pyplot 顶层无导出致 AttributeError。NullFormatter 为最高频（10 处）。
from .ticks.ticker import (  # noqa: F401
    Tick,
    Locator,
    Formatter,
    NullLocator,
    NullFormatter,
    FixedLocator,
    FixedFormatter,
    MultipleLocator,
    MaxNLocator,
    AutoLocator,
    AutoMinorLocator,
    LinearLocator,
    LogLocator,
    FormatStrFormatter,
    ScalarFormatter,
    LogFormatterSciNotation,
    FuncFormatter,
    StrMethodFormatter,
    PercentFormatter,
    EngFormatter,
)

# ============ 样式接口 ============
from .utils import style as _style_module
from .pylab import mpl

# 延迟获取 mpl.rcParams，避免 pyplot <-> pylab 循环导入


def _get_rcparams():
    """从 pylab.mpl 获取 rcParams，统一配置入口"""
    return mpl.rcParams


# 模块级 rcParams，与 mpl.rcParams 为同一单例，供 plt.rcParams 使用
rcParams = mpl.rcParams


class _rc_context:
    """matplotlib rc_context 等价物：上下文内临时覆盖 rcParams，退出恢复。

    - rc=dict：显式键值（与 mpl 同参名）；
    - fname：.mplstyle 文件路径（复用 style 模块解析器；rc 与 fname 同给时 rc 优先——mpl 语义）；
    - 上下文体内对 rcParams 的改动同样在退出时恢复（保存的是进入时快照——mpl
      「changed both through the context manager and in the body will be reset」语义）。
    子集：backend 键不在 rsplotlib rcParams 表内（无后端概念——mpl 亦不重置它，行为一致）。
    """

    def __init__(self, rc=None, fname=None):
        self._rc = {}
        if fname is not None:
            from .utils.style import _parse_mplstyle
            try:
                self._rc.update(_parse_mplstyle(str(fname)))
            except OSError:
                raise
        if rc is not None:
            if not isinstance(rc, dict):
                raise TypeError("rc_context: rc 参数必须为 dict")
            self._rc.update(rc)
        self._saved = None

    def __enter__(self):
        # 进入快照（浅拷贝——list 值经 copy 防上下文内 mutate 别名）
        self._saved = {k: (list(v) if isinstance(v, list) else v) for k, v in rcParams.items()}
        for k, v in self._rc.items():
            rcParams[k] = v  # 未知键 → RcParams KeyError（mpl 同款校验）
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._saved is not None:
            rcParams.clear()
            rcParams.update(self._saved)
            self._saved = None
        return False


def rc_context(rc=None, fname=None):
    """返回临时修改 rcParams 的上下文管理器（matplotlib rc_context 兼容）。

    用法::

        with plt.rc_context({'lines.linewidth': 2}):
            plt.plot([0, 1], [0, 1])
        # 退出后 lines.linewidth 恢复原值

    参数:
        rc: dict——临时设置的 rcParams 键值
        fname: str/PathLike——.mplstyle 文件（rc 同给时 rc 优先）
    """
    return _rc_context(rc=rc, fname=fname)


def fignum_exists(fignum):
    """图编号是否存在且打开（matplotlib fignum_exists 兼容）。

    参数:
        fignum: 图编号（int 或可转 int 的编号/字符串数字）
    返回:
        bool——注册表中存在返回 True；不可转 int → TypeError（mpl 同款）
    """
    try:
        n = int(fignum)
    except (TypeError, ValueError):
        raise TypeError(f"expected a float or integer, not {type(fignum).__name__}")
    return n in get_fignums()


def delaxes(ax):
    """从当前图形删除坐标区（matplotlib delaxes 兼容）。

    参数:
        ax: Axes 对象（必须属于当前 figure——否则 ValueError）
    子集：删除后 current_axes_index 收敛到剩余列表（mpl 的 canvas 重绘交互无对应）。
    """
    fig = _get_figure()
    if fig is None:
        raise ValueError("delaxes: No current figure")
    return _rsplotlib.delaxes(fig, ax)


def rc(group, **kwargs):
    """设置全局 rcParams（matplotlib.rc 兼容）。

    - ``rc('lines', linewidth=2, color='r')`` 等价于设置
      ``rcParams['lines.linewidth'] = 2`` 与 ``rcParams['lines.color'] = 'r'``。
    - ``group`` 也可为分组名的列表/元组，如 ``('xtick', 'ytick')``。
    - 传入 dict 时按 ``{完整键: 值}`` 直接更新 rcParams（空 dict 为空操作）。
    """
    if isinstance(group, dict):
        for key, value in group.items():
            rcParams[key] = value
        return
    if isinstance(group, str):
        group = (group,)
    for g in group:
        for name, value in kwargs.items():
            rcParams[f'{g}.{name}'] = value


# ==================== 内部辅助函数 ====================

def _round_float(value):
    """对浮点数进行合理的四舍五入，避免精度问题"""
    if isinstance(value, float):
        rounded = round(value, 15)
        rounded_int = round(rounded)
        if abs(rounded - rounded_int) < 1e-10:
            return rounded_int
        return rounded
    return value


def _to_list(obj):
    """将数组对象或其他可迭代对象转换为 Python list

    支持带 tolist() 方法的数组对象、Python list、tuple 及其他可迭代对象。
    标量值直接返回。浮点数会进行合理的四舍五入处理。
    """
    if obj is None:
        return None
    if hasattr(obj, 'tolist'):
        result = obj.tolist()
        if isinstance(result, list):
            return [_round_float(item) for item in result]
        return _round_float(result)
    if isinstance(obj, (list, tuple)):
        return [_round_float(item) for item in obj]
    return _round_float(obj)


def _to_list_recursive(obj):
    """递归转换嵌套的数组对象为 Python list"""
    if obj is None:
        return None
    if hasattr(obj, 'tolist'):
        result = obj.tolist()
        if isinstance(result, list):
            return _to_list_recursive(result)
        return _round_float(result)
    if isinstance(obj, (list, tuple)):
        return [_to_list_recursive(item) for item in obj]
    return _round_float(obj)


def _buffer_kind(obj):
    """返回 obj 的 dtype kind 字符（rsarray 约定 'f'/'i'/'u'/'b'/'M'/'S'/'U'/'c'…），
    无法判定时返回 None。

    优先读廉价的 obj.dtype.kind：第三方数组库的 __array_interface__ 属性每次访问都会即时把
    整个缓冲区序列化成 bytes（百万点约 2.6ms/次，随后被丢弃），而 dtype 访问是 O(1)。
    仅当对象没有 dtype（如 Python list、标量、或仅实现数组接口的第三方缓冲）
    时，才回退读取 __array_interface__ 的 typestr。
    """
    dt = None
    try:
        dt = getattr(obj, 'dtype', None)
    except Exception:
        # 第三方数组库对 datetime64[h]/timedelta64 等 dtype 的 .dtype 属性会抛 TypeError
        # （非 AttributeError，getattr 默认值挡不住）。此处按"无法判定"处理，落到
        # __array_interface__ 回退——这些非数值 dtype 本就应返回非 fiub kind。
        dt = None
    if dt is not None:
        kind = getattr(dt, 'kind', None)
        if isinstance(kind, str) and len(kind) == 1:
            return kind
    ai = getattr(obj, '__array_interface__', None)
    if isinstance(ai, dict):
        typestr = ai.get('typestr', '')
        return typestr[1:2] if len(typestr) >= 2 else None
    return None


def _is_numeric_buffer(obj):
    """obj 是否为纯数值缓冲数组（float/int/uint/bool）。

    这类数组可零拷贝下沉给 Rust，且不可能是字符串类别或日期，故可跳过 .tolist()
    全量物化（plot/scatter 热路径最大收益）。dtype kind 为 datetime64('M')、字符串
    ('U'/'S')、复数('c')、timedelta('m')、object('O') 均需 Python 侧特殊处理，返回
    False 交回原有 .tolist() 路径。
    """
    return _buffer_kind(obj) in ('f', 'i', 'u', 'b')


def _numeric_buffer_1d_len(obj):
    """若 obj 为一维纯数值缓冲数组 (float/int/uint/bool)，返回其长度；否则 None。

    用于 scatter 数值 c 的快路径：一维数值缓冲不可能是颜色字符串或 RGB(A) 行数组，
    可零拷贝直传 Rust 经 colormap 上色，跳过 .tolist() / 逐元素类别检查 / [float(v)] 物化。
    """
    if _buffer_kind(obj) not in ('f', 'i', 'u', 'b'):
        return None
    shape = getattr(obj, 'shape', None)
    if shape is None:
        ai = getattr(obj, '__array_interface__', None)
        if isinstance(ai, dict):
            shape = ai.get('shape')
    if not (isinstance(shape, tuple) and len(shape) == 1):
        return None
    return shape[0]


def _reduce_to_float(v):
    """把数组规约结果 (.min()/.max()) 归一为 Python float。

    数组库的规约返回类型可能不稳定：有时返回 Python float，
    有时返回 0 维 ndarray（float() 报错，但 .item() 可取标量）。
    """
    if isinstance(v, (int, float)):
        return float(v)
    item = getattr(v, 'item', None)
    if item is not None:
        return float(item())
    return float(v)


def _to_seq(obj):
    """一维数值参数的透传辅助：纯数值缓冲数组原样返回，交由 Rust 层零拷贝读取
    原始缓冲区（避免 .tolist() 生成大量 Python 对象）；普通 list/tuple 同样
    原样透传——Rust 端 py_to_vec_f64 逐元素读取（C 级），跳过 _to_list 的
    逐元素 _round_float 全遍历（2026-12-05 性能优化，见 benchmarks/BASELINE.md；
    int 序列本就以原样到达 Rust，行为不变）。
    其余对象（含 datetime64/字符串数组、标量）走 _to_list 保持原行为。

    仅用于纯数值、直接下沉给 Rust 的坐标/长度参数，不用于需在 Python 侧
    做类别检测或逐元素判断的参数。
    """
    if _is_numeric_buffer(obj):
        return obj
    if isinstance(obj, (list, tuple)):
        return obj
    return _to_list(obj)


def _replace_from_data(value, data):
    """matplotlib `data` 关键字支持：当 data 提供且 value 为字符串键时，
    以 data[value] 替换。查找失败（非键 / data 不支持索引）时保持原值，
    这样普通颜色字符串（如 c='red'）不会被误当作数据键。
    """
    if data is not None and isinstance(value, str):
        try:
            return data[value]
        except (KeyError, TypeError, IndexError):
            return value
    return value


def _categorical(vals):
    """分类坐标支持：若 vals 是含字符串的序列，返回 (等距整数位置, 标签列表)；
    否则原样返回 (vals, None)。与 matplotlib 一致——字符串映射到 0,1,2,... 位置，
    字符串本身作为该轴刻度标签。

    性能：数值缓冲区数组 (纯 float/int/bool) 不可能含字符串，直接原样返回，
    避免 .tolist() 把上百万元素物化成 Python 对象 (plot/scatter 的热路径)。字符串/
    datetime64 数组的 typestr kind 不是数值，_is_numeric_buffer 返回 False，才走 tolist
    做类别检测。
    """
    if vals is None:
        return vals, None
    if _is_numeric_buffer(vals):
        return vals, None
    if isinstance(vals, (list, tuple)):
        seq = vals
    elif hasattr(vals, 'tolist'):
        seq = vals.tolist()
    else:
        return vals, None
    if any(isinstance(v, str) for v in seq):
        labels = [str(v) for v in seq]
        return list(range(len(labels))), labels
    return vals, None


def _maybe_dates_to_num(seq):
    """日期坐标支持：若 seq 为 datetime/date 序列 (含 rsarray datetime64 数组，
    经 .tolist() 得 datetime 对象)，转为自 1970-01-01 起天数的 float 列表；
    否则返回 None。与 matplotlib 日期约定一致，供 ConciseDateFormatter 反解。

    性能：纯数值缓冲区数组直接返回 None，避免 .tolist() 物化 (仅为窥视首元素)。
    datetime64 数组 kind 为 'M'，非数值缓冲，仍走 .tolist() 做日期转换。
    """
    import datetime as _dt
    if seq is None or isinstance(seq, (str, _dt.date, _dt.datetime)):
        return None
    if _is_numeric_buffer(seq):
        return None
    if isinstance(seq, (list, tuple)):
        lst = seq
    elif hasattr(seq, 'tolist'):
        lst = seq.tolist()
    else:
        return None
    if len(lst) == 0 or not isinstance(lst[0], (_dt.date, _dt.datetime)):
        return None
    epoch = _dt.datetime(1970, 1, 1)
    out = []
    for v in lst:
        if isinstance(v, _dt.datetime):
            out.append((v - epoch).total_seconds() / 86400.0)
        elif isinstance(v, _dt.date):
            out.append((_dt.datetime(v.year, v.month, v.day) - epoch).total_seconds() / 86400.0)
        else:
            return None
    return out


def _is_scatter_sequence(obj):
    """判断是否为序列（含数组对象），但排除字符串标量。"""
    if obj is None or isinstance(obj, str):
        return False
    return hasattr(obj, 'tolist') or isinstance(obj, (list, tuple))


def _rgba_to_hex(row):
    """将 (r, g, b[, a]) (0-1 浮点) 转为 '#rrggbb' 十六进制颜色。"""
    row = list(row)

    def _ch(v):
        return max(0, min(255, int(round(float(v) * 255))))

    return '#{:02x}{:02x}{:02x}'.format(_ch(row[0]), _ch(row[1]), _ch(row[2]))


def _resolve_scatter_colors(c_vals, cmap, vmin, vmax):
    """把 c 序列解析为传给 scatter_multi 的逐点颜色参数 + colorbar 所需的 mappable 元数据。

    返回 (c_arg, cmap_name, mappable):
    - 颜色字符串序列 / RGB(A) 二维行数组: c_arg 为颜色字符串列表, cmap_name 与 mappable 为 None
    - 数值序列: c_arg 为原始数值列表, cmap_name 为 colormap 名, mappable = (名, lo, hi);
      逐点 RGB 由 Rust 层直接经 colormap_color 求得, 不再经百万级 hex 字符串往返。
    """
    if len(c_vals) == 0:
        return None, None, None
    first = c_vals[0]
    if _is_scatter_sequence(first):  # RGB(A) 二维行数组
        return [_rgba_to_hex(row) for row in c_vals], None, None
    if isinstance(first, str):       # 颜色字符串序列
        return [str(v) for v in c_vals], None, None
    vals = [float(v) for v in c_vals]  # 数值 -> 交由 Rust 直接 colormap 上色
    name = _cmap_name(cmap)
    lo = min(vals) if vmin is None else float(vmin)
    hi = max(vals) if vmax is None else float(vmax)
    return vals, name, (name, lo, hi)


def _normalize_scatter(x, y, s, c, marker, label, alpha, edgecolor, linewidth, kwargs):
    """将 matplotlib 风格的 scatter 参数规整为对 Rust 层的调用参数。

    返回 (use_multi, args, mappable):
    - use_multi=False: args = (x, y, s:float, c:str|None, marker, label, alpha, edgecolor, linewidth)
    - use_multi=True:  args = (x, y, s:list|None, c:list|None, marker, label, alpha, edgecolor,
      linewidth, cmap:str|None, vmin:float|None, vmax:float|None)。c 为数值数组时保持原始数值，
      配合 cmap/vmin/vmax 由 Rust 层直接经 colormap_color 上色（避免 hex 字符串往返）。
    - mappable: None 或 (cmap名, vmin, vmax)，当 c 为数值数组经 colormap 映射时给出，
      供随后的 plt.colorbar() 绘制颜色条。
    """
    alpha = alpha if alpha is not None else 1.0
    x = _to_seq(x)
    y = _to_seq(y)
    if hasattr(x, 'ndim') and x.ndim == 0:
        x = [float(x.item()) if hasattr(x, 'item') else float(x)]
    elif not hasattr(x, '__len__'):
        x = [x]
    if hasattr(y, 'ndim') and y.ndim == 0:
        y = [float(y.item()) if hasattr(y, 'item') else float(y)]
    elif not hasattr(y, '__len__'):
        y = [y]
    n = len(x) if hasattr(x, '__len__') else 0
    marker = marker or 'o'
    if c is None:
        c = kwargs.pop('color', None)
    cmap = kwargs.pop('cmap', None)
    if cmap is None:
        # P0-7：mpl Colorizer 以 image.cmap 解析 cmap=None（colorizer.py:855
        # _val_or_rc）——模块级与 OO 两条 scatter 路径都汇于此
        cmap = rcParams['image.cmap']
    vmin = kwargs.pop('vmin', None)
    vmax = kwargs.pop('vmax', None)
    # norm / colorizer / plotnonfinite / data 等参数当前接受但不生效

    s_is_seq = _is_scatter_sequence(s)
    c_is_seq = _is_scatter_sequence(c)

    c_list = None
    c_single = None
    mappable = None
    cmap_name = None
    if c_is_seq:
        # 快路径：一维数值缓冲 c（且非「长度 3/4 单 RGB」歧义）明确是 colormap 数值，
        # 零拷贝直传 Rust，跳过 .tolist() / 逐元素类别检查 / [float(v)] 物化（scatter 热路径）。
        clen = _numeric_buffer_1d_len(c)
        can_fast = clen is not None and not (clen in (3, 4) and clen != n)
        fast_done = False
        if can_fast:
            # 数组库的 .min()/.max() 返回类型可能不稳定（float 或 0 维 ndarray），
            # 用 _reduce_to_float 归一；缺少 min/max 等异常时回退慢路径确保不崩。
            try:
                lo = _reduce_to_float(c.min()) if vmin is None else float(vmin)
                hi = _reduce_to_float(c.max()) if vmax is None else float(vmax)
                cmap_name = _cmap_name(cmap)
                c_list = c
                mappable = (cmap_name, lo, hi)
                fast_done = True
            except (TypeError, ValueError, AttributeError):
                cmap_name = None
                c_list = None
                mappable = None
        if not fast_done:
            # 2026-12-05 性能优化（benchmarks/BASELINE.md 头号候选）：纯数值
            # list/tuple 快分支——跳过 _to_list 逐元素 _round_float、
            # is_flat_numeric 逐元素检查与 _resolve_scatter_colors 多遍扫描，
            # 单遍 float 转换；混合内容回退慢路径，行为不变。
            if (
                isinstance(c, (list, tuple))
                and len(c) > 0
                and isinstance(c[0], (int, float))
                and not isinstance(c[0], bool)
                and not (len(c) in (3, 4) and len(c) != n)
            ):
                try:
                    vals = [float(v) for v in c]
                except (TypeError, ValueError):
                    vals = None
                if vals is not None:
                    cmap_name = _cmap_name(cmap)
                    lo = min(vals) if vmin is None else float(vmin)
                    hi = max(vals) if vmax is None else float(vmax)
                    c_list = vals
                    mappable = (cmap_name, lo, hi)
                    fast_done = True
            if not fast_done:
                c_vals = _to_list(c)
                # 单个 RGB(A)（长度 3/4 的纯数值序列，且与点数不同）视为统一单色
                is_flat_numeric = all(
                    not isinstance(v, str) and not _is_scatter_sequence(v) for v in c_vals
                )
                if is_flat_numeric and len(c_vals) in (3, 4) and len(c_vals) != n:
                    c_single = _rgba_to_hex(c_vals)
                else:
                    c_list, cmap_name, mappable = _resolve_scatter_colors(c_vals, cmap, vmin, vmax)
    elif isinstance(c, str):
        c_single = c

    use_multi = s_is_seq or (c_list is not None)
    if not use_multi:
        # matplotlib 兼容默认：s=None → lines.markersize ** 2 = 36.0 (_axes.py:5396-5398)
        s_val = 36.0 if s is None else float(s)
        return (False,
                (x, y, s_val, c_single, marker, label, alpha, edgecolor, linewidth),
                mappable)

    if s_is_seq:
        s_arg = [float(v) for v in _to_list(s)]
    elif s is None:
        s_arg = None
    else:
        s_arg = [float(s)] * n

    if c_list is not None:
        c_arg = c_list
    elif c_single is not None:
        c_arg = [c_single] * n
    else:
        c_arg = None

    # 数值 colormap 路径：把 cmap 名与已解析的 lo/hi 传给 Rust，由其直接算 RGB（跳过 hex 往返）。
    # 字符串 / RGB(A) 颜色路径 cmap_name 为 None，Rust 按颜色字符串解析。
    if cmap_name is not None and mappable is not None:
        cmap_arg, vmin_arg, vmax_arg = mappable
    else:
        cmap_arg, vmin_arg, vmax_arg = None, None, None
    return (True,
            (x, y, s_arg, c_arg, marker, label, alpha, edgecolor, linewidth,
             cmap_arg, vmin_arg, vmax_arg),
            mappable)


def _coerce_edgecolor(edgecolors):
    """把 matplotlib 的 edgecolors 归一化为单个颜色字符串 (后端仅支持统一描边色)。

    - 标量颜色字符串 (如 'black' / 'none' / 'face') 原样返回；
    - 单个 RGB(A) 数值序列转为 '#rrggbb'；
    - 逐点颜色序列取首个元素作为整体描边色；
    - 其他情况返回 None (不描边)。
    """
    if edgecolors is None:
        return None
    if isinstance(edgecolors, str):
        return edgecolors
    seq = _to_list(edgecolors)
    if isinstance(seq, (list, tuple)) and len(seq) > 0:
        if len(seq) in (3, 4) and all(
                not isinstance(v, str) and not _is_scatter_sequence(v) for v in seq):
            return _rgba_to_hex(seq)
        first = seq[0]
        if isinstance(first, str):
            return first
        if _is_scatter_sequence(first):
            return _rgba_to_hex(first)
    return None


def _coerce_linewidth(linewidths):
    """把 matplotlib 的 linewidths 归一化为单个浮点数 (后端仅支持统一线宽)。

    标量数值原样转 float；序列取首个元素；无法解析时返回 None (用默认 1.5)。
    """
    if linewidths is None:
        return None
    if isinstance(linewidths, bool):
        return None
    if isinstance(linewidths, (int, float)):
        return float(linewidths)
    seq = _to_list(linewidths)
    if isinstance(seq, (list, tuple)) and len(seq) > 0:
        try:
            return float(seq[0])
        except (TypeError, ValueError):
            return None
    return None


def _get_axes():
    """获取当前 axes，如果没有则返回 None"""
    try:
        return _rsplotlib.gca()
    except Exception:
        return None


def _get_figure():
    """获取当前 figure，如果没有则返回 None"""
    try:
        return _rsplotlib.gcf()
    except Exception:
        return None


def _apply_axes_label(ax, label):
    """将 label 应用到子图（若后端支持 set_label）；否则静默忽略。"""
    if label is not None:
        setter = getattr(ax, 'set_label', None)
        if setter is not None:
            setter(label)


def _expand_drawstyle(x, y, drawstyle):
    """mpl drawstyle：steps-pre/mid/post 阶梯点展开（steps = steps-pre）。"""
    if drawstyle == 'steps':
        drawstyle = 'steps-pre'
    xn = [x[0]]
    yn = [y[0]]
    for i in range(1, len(x)):
        if drawstyle == 'steps-pre':
            xn.append(x[i])
            yn.append(y[i - 1])
            xn.append(x[i])
            yn.append(y[i])
        elif drawstyle == 'steps-post':
            xn.append(x[i - 1])
            yn.append(y[i])
            xn.append(x[i])
            yn.append(y[i])
        elif drawstyle == 'steps-mid':
            x_mid = (x[i - 1] + x[i]) / 2
            xn.extend([x_mid, x_mid])
            yn.extend([y[i - 1], y[i]])
            xn.append(x[i])
            yn.append(y[i])
    return xn, yn


def _route_to_ax(ax_method_name, module_method, *args, **kwargs):
    """将调用路由到当前 axes（如果存在）或模块级函数

    Args:
        ax_method_name: axes 的方法名（字符串）
        module_method: 模块级函数（可调用对象）
        *args: 传递给方法的参数
        **kwargs: 关键字参数（必须同时转发到 axes 端，否则会丢参）
    """
    ax = _get_axes()
    if ax is None:
        # mpl plt.* 语义：无 figure 时惰性创建 figure + axes，
        # 使 plt.plot 等返回 artist（而非 (fig, lines) 元组）
        ax = gca()
    if hasattr(ax, ax_method_name):
        method = getattr(ax, ax_method_name)
        # 第四批（2026-12-06）：直接返回方法结果（mpl 语义——plt.bar 返回
        # BarHandle 列表等 artist；此前恒返 figure 丢弃 artist 返回值）。
        return method(*args, **kwargs)
    return module_method(*args, **kwargs)


def _map_aliases(kwargs):
    """规范化 matplotlib 别名到标准名"""
    alias_map = {
        'lw': 'linewidth',
        'c': 'color',
        'ls': 'linestyle',
        'ms': 'markersize',
        'mfc': 'markerfacecolor',
        'mec': 'markeredgecolor',
        'mew': 'markeredgewidth',
    }
    for alias, target in alias_map.items():
        if alias in kwargs and target not in kwargs:
            kwargs[target] = kwargs.pop(alias)
        elif alias in kwargs:
            kwargs.pop(alias)
    # 规范化 linestyle 词形 ('solid'/'dotted'/'dashed'/'dashdot') 与空值到简写，
    # 与 matplotlib 一致：既可写 linestyle='dotted' 也可写 linestyle=':'。
    # 元组形式 (offset, onoffseq)（参数化 dash 图案）编码为 "dashes=..." 串下沉到 Rust。
    ls = kwargs.get('linestyle')
    if isinstance(ls, str):
        key = ls.strip().lower()
        if key == '' or key == 'none':
            kwargs['linestyle'] = ' '  # 空串 / ' ' / 'None' 均表示不画线
        elif key in _LINESTYLE_ALIASES:
            kwargs['linestyle'] = _LINESTYLE_ALIASES[key]
        # 已是简写 ('-' / '--' / ':' / '-.') 时保持不变
    elif isinstance(ls, (tuple, list)):
        enc = _encode_dash_linestyle(ls)
        if enc is not None:
            kwargs['linestyle'] = enc


def _encode_dash_linestyle(ls):
    """matplotlib 元组 linestyle ``(offset, onoffseq)`` -> ``"dashes=<offset>;<v0>,<v1>,..."`` 编码串。

    - 空 / None 的 onoffseq 视为实线 ('-')。
    - 结构非法时返回 None（交由下游忽略, 保持原值）。
    """
    if len(ls) != 2:
        return None
    offset, seq = ls
    if seq is None:
        return '-'
    try:
        seq = list(seq)
    except TypeError:
        return None
    if len(seq) == 0:
        return '-'
    if offset is None:
        offset = 0
    try:
        return "dashes=%g;%s" % (float(offset), ",".join("%g" % float(v) for v in seq))
    except (TypeError, ValueError):
        return None


# linestyle 词形 -> 简写。空串 / 'None' 在 _map_aliases 中单独处理为 ' '(不画线)。
_LINESTYLE_ALIASES = {
    'solid': '-',
    'dotted': ':',
    'dashed': '--',
    'dashdot': '-.',
}


# ==================== 轻量 mathtext (LaTeX -> Unicode) ====================

# LaTeX 命令 -> Unicode。覆盖希腊字母（大小写）与常见数学符号，满足 matplotlib
# mathtext 最常见的用法（如 r'$\mu=100,\ \sigma=15$' 渲染为 'μ=100, σ=15'）。
# 完整的 LaTeX 数学排版（真正的上下标定位、分式、根号盒子）不在支持范围内。
_MATHTEXT_SYMBOLS = {
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ε',
    'varepsilon': 'ε', 'zeta': 'ζ', 'eta': 'η', 'theta': 'θ', 'vartheta': 'ϑ',
    'iota': 'ι', 'kappa': 'κ', 'lambda': 'λ', 'mu': 'μ', 'nu': 'ν', 'xi': 'ξ',
    'omicron': 'ο', 'pi': 'π', 'varpi': 'ϖ', 'rho': 'ρ', 'varrho': 'ϱ',
    'sigma': 'σ', 'varsigma': 'ς', 'tau': 'τ', 'upsilon': 'υ', 'phi': 'φ',
    'varphi': 'φ', 'chi': 'χ', 'psi': 'ψ', 'omega': 'ω',
    'Gamma': 'Γ', 'Delta': 'Δ', 'Theta': 'Θ', 'Lambda': 'Λ', 'Xi': 'Ξ',
    'Pi': 'Π', 'Sigma': 'Σ', 'Upsilon': 'Υ', 'Phi': 'Φ', 'Psi': 'Ψ',
    'Omega': 'Ω',
    'times': '×', 'div': '÷', 'pm': '±', 'mp': '∓', 'cdot': '·',
    'ast': '∗', 'star': '⋆', 'circ': '∘', 'bullet': '•',
    'infty': '∞', 'partial': '∂', 'nabla': '∇', 'forall': '∀', 'exists': '∃',
    'leq': '≤', 'le': '≤', 'geq': '≥', 'ge': '≥', 'neq': '≠', 'ne': '≠',
    'approx': '≈', 'equiv': '≡', 'sim': '∼', 'propto': '∝', 'll': '≪',
    'gg': '≫', 'in': '∈', 'notin': '∉', 'subset': '⊂', 'supset': '⊃',
    'cup': '∪', 'cap': '∩', 'sum': '∑', 'prod': '∏', 'int': '∫',
    'sqrt': '√', 'angle': '∠', 'degree': '°', 'prime': '′', 'ell': 'ℓ',
    'hbar': 'ℏ', 'Re': 'ℜ', 'Im': 'ℑ', 'aleph': 'ℵ', 'emptyset': '∅',
    'rightarrow': '→', 'to': '→', 'leftarrow': '←', 'gets': '←',
    'Rightarrow': '⇒', 'Leftarrow': '⇐', 'leftrightarrow': '↔',
    'Leftrightarrow': '⇔', 'uparrow': '↑', 'downarrow': '↓',
    'langle': '⟨', 'rangle': '⟩', 'cdots': '⋯', 'ldots': '…', 'dots': '…',
    'imath': 'ı', 'jmath': 'ȷ', 'wp': '℘', 'surd': '√', 'neg': '¬',
    'perp': '⊥', 'parallel': '∥', 'therefore': '∴', 'because': '∵',
    'oplus': '⊕', 'otimes': '⊗', 'wedge': '∧', 'vee': '∨', 'setminus': '∖',
}

# 变音符号命令 -> 组合用 Unicode 变音符（跟在基字符之后即叠加其上）。
_ACCENTS = {
    'hat': '\u0302', 'widehat': '\u0302', 'check': '\u030c',
    'tilde': '\u0303', 'widetilde': '\u0303', 'acute': '\u0301',
    'grave': '\u0300', 'bar': '\u0304', 'overline': '\u0305',
    'breve': '\u0306', 'dot': '\u0307', 'ddot': '\u0308',
    'dddot': '\u20db', 'ddddot': '\u20dc', 'vec': '\u20d7',
    'overrightarrow': '\u20d7', 'mathring': '\u030a',
}
# 覆盖每个字符（而非仅首字符）的变音符命令。
_ACCENTS_SPREAD = {'overline', 'widehat', 'widetilde', 'overrightarrow'}

# 字体命令：仅剥离命令本身，递归转换其花括号内的内容。
_FONT_COMMANDS = {
    'mathrm', 'mathit', 'mathtt', 'mathcal', 'mathbb', 'mathfrak',
    'mathsf', 'mathbf', 'mathbfit', 'mathdefault', 'mathregular',
    'mathnormal', 'boldsymbol', 'text', 'textrm', 'textit', 'textbf',
    'operatorname',
}
# \text 系列在数学模式里保留字面空格；其余字体命令与普通数学模式一致（忽略空格）。
_TEXT_COMMANDS = {'text', 'textrm', 'textit', 'textbf'}

# 数学字体命令 -> 样式键。映射到 Unicode 数学字母符号（Mathematical Alphanumeric
# Symbols）。未列出的字体命令（mathrm/mathnormal/text/operatorname 等）视为默认
# 罗马体，仅剥离命令、内容不改字形。
_MATH_FONT_STYLES = {
    'mathbf': 'bf', 'boldsymbol': 'bf', 'textbf': 'bf',
    'mathit': 'it', 'textit': 'it',
    'mathbfit': 'bfit',
    'mathcal': 'cal',
    'mathfrak': 'frak',
    'mathbb': 'bb',
    'mathsf': 'sf',
    'mathtt': 'tt',
}
# 每种样式：(大写字母基址, 小写字母基址, 数字基址或 None, 例外洞表)。
# 例外洞：部分字形在 SMP 数学字母块中留空，Unicode 把它们放到 BMP 的
# Letterlike Symbols 区（如 \mathcal{R}=ℛ U+211B、\mathbb{R}=ℝ U+211D）。
_MATH_ALPHA = {
    'bf': (0x1D400, 0x1D41A, 0x1D7CE, {}),
    'it': (0x1D434, 0x1D44E, None, {'h': 0x210E}),
    'bfit': (0x1D468, 0x1D482, None, {}),
    'cal': (0x1D49C, 0x1D4B6, None, {
        'B': 0x212C, 'E': 0x2130, 'F': 0x2131, 'H': 0x210B, 'I': 0x2110,
        'L': 0x2112, 'M': 0x2133, 'R': 0x211B, 'e': 0x212F, 'g': 0x210A,
        'o': 0x2134}),
    'frak': (0x1D504, 0x1D51E, None, {
        'C': 0x212D, 'H': 0x210C, 'I': 0x2111, 'R': 0x211C, 'Z': 0x2128}),
    'bb': (0x1D538, 0x1D552, 0x1D7D8, {
        'C': 0x2102, 'H': 0x210D, 'N': 0x2115, 'P': 0x2119, 'Q': 0x211A,
        'R': 0x211D, 'Z': 0x2124}),
    'sf': (0x1D5A0, 0x1D5BA, 0x1D7E2, {}),
    'tt': (0x1D670, 0x1D68A, 0x1D7F6, {}),
}


def _style_char(ch, style):
    """把单个 ASCII 字母/数字映射为对应数学字体的 Unicode 字符。

    非字母/数字、或该样式无对应字形（如斜体数字）时原样返回。若目标字形不被
    实际渲染字体支持（如 macOS Arial Unicode 缺 SMP 数学字母块），回退为原字符，
    避免渲染出缺字形方框。
    """
    if not style:
        return ch
    spec = _MATH_ALPHA.get(style)
    if spec is None:
        return ch
    up, low, dig, holes = spec
    if ch in holes:
        cp = holes[ch]
    elif 'A' <= ch <= 'Z':
        cp = up + (ord(ch) - ord('A'))
    elif 'a' <= ch <= 'z':
        cp = low + (ord(ch) - ord('a'))
    elif dig is not None and '0' <= ch <= '9':
        cp = dig + (ord(ch) - ord('0'))
    else:
        return ch
    mapped = chr(cp)
    try:
        if not _rsplotlib.glyph_supported(mapped):
            return ch
    except Exception:
        pass
    return mapped


# 罗马体函数名：原样输出名称本身（如 \sin -> "sin"）。
_FUNCTION_NAMES = {
    'sin', 'cos', 'tan', 'cot', 'sec', 'csc', 'sinh', 'cosh', 'tanh',
    'coth', 'arcsin', 'arccos', 'arctan', 'exp', 'log', 'ln', 'lg',
    'det', 'dim', 'ker', 'deg', 'gcd', 'hom', 'lim', 'liminf', 'limsup',
    'max', 'min', 'sup', 'inf', 'arg', 'Pr', 'sgn',
}
# 需要吞掉一个 {..} 尺寸参数、输出等宽空白的间距 / 占位命令。
_SPACE_GROUP_COMMANDS = {
    'hspace', 'mspace', 'kern', 'mkern', 'phantom', 'hphantom', 'vphantom',
}
# 无参数间距命令 -> 空格。
_SPACE_COMMANDS = {
    'quad', 'qquad', 'thinspace', 'medspace', 'thickspace', 'space',
    'enspace', 'negthinspace',
}
# 反斜杠 + 单个非字母字符 -> 空格（TeX 显式间距）。
_BACKSLASH_SPACE = set(' ,;:><./')

# 结构化数学构造的中间表示（IR）控制字符，交给 Rust 二维排版引擎解析。
# 必须与 src/utils/mathtext.rs 中的常量完全一致：
#   script:  START 's' base SEP sup SEP sub END
#   frac:    START 'f' num SEP den END           （带分数线）
#   binom:   START 'b' num SEP den END            （括号，无线）
#   genfrac: START 'g' ld SEP rd SEP bar SEP num SEP den END
#   sqrt:    START 'r' index SEP body END          （index 为空表示平方根）
_IR_START = '\u0002'
_IR_SEP = '\u001f'
_IR_END = '\u0003'


def _read_group(expr, i):
    """expr[i] 为 '{'，返回 (组内内容, 右括号之后的下标)。允许花括号嵌套。"""
    depth, i, buf = 1, i + 1, []
    n = len(expr)
    while i < n and depth > 0:
        c = expr[i]
        if c == '{':
            depth += 1
            buf.append(c)
        elif c == '}':
            depth -= 1
            if depth > 0:
                buf.append(c)
        else:
            buf.append(c)
        i += 1
    return ''.join(buf), i


def _read_command(expr, i):
    """expr[i] 为 '\\'，返回 (命令名或单字符, 之后的下标)。

    命令名是紧随的连续字母；若反斜杠后为非字母，则命令为该单个字符。
    与 TeX 一致：字母命令名后的空白被忽略（这样 '\\hat i' 的重音作用于 i）。
    """
    n = len(expr)
    j = i + 1
    if j < n and expr[j].isalpha():
        k = j
        while k < n and expr[k].isalpha():
            k += 1
        cmd = expr[j:k]
        while k < n and expr[k] == ' ':
            k += 1
        return cmd, k
    if j < n:
        return expr[j], j + 1
    return '', j


def _read_atom(expr, i, keep_spaces, font_style=None):
    """读取上/下标作用的“原子”，返回 (已转换的 Unicode 串, 新下标)。

    原子可为 {..} 组、\\命令、或单个字符。
    """
    n = len(expr)
    if i >= n:
        return '', i
    ch = expr[i]
    if ch == '{':
        content, i = _read_group(expr, i)
        return _convert_math(content, keep_spaces, font_style), i
    if ch == '\\':
        _, after = _read_command(expr, i)
        return _convert_math(expr[i:after], keep_spaces, font_style), after
    return _style_char(ch, font_style), i + 1


def _thickness_is_zero(spec):
    """genfrac 的分数线粗细参数是否表示“无线”（堆叠数字）。

    空串表示默认线宽（有线）；数值 0（含 '0pt'/'0mm' 等单位）表示无线。
    """
    spec = spec.strip()
    if not spec:
        return False
    for unit in ('pt', 'mm', 'cm', 'in', 'em', 'ex', 'px'):
        if spec.endswith(unit):
            spec = spec[:-len(unit)].strip()
            break
    try:
        return float(spec) == 0.0
    except ValueError:
        return False


def _convert_math(expr, keep_spaces=False, font_style=None):
    """把一段数学模式文本（$...$ 内部）转换为可供渲染的字符串。

    希腊字母/符号/字体命令/函数名/变音符号/间距等转换为 Unicode 文本；
    结构化构造（^ / _ 上下标、\\frac/\\binom/\\genfrac、\\sqrt[n]{}）编码为
    控制字符 IR（见 _IR_START 等），交给 Rust 二维排版引擎堆叠、画分数线/
    根号盖线；无法承载二维排版的渲染站点会把 IR 降级为单行 Unicode 近似。
    支持范围：希腊字母与常见符号命令；字体命令
    (\\mathrm/\\mathcal/\\text ... 剥离保留内容)；函数名 (\\sin -> "sin")；
    ^ / _ 上下标；\\frac/\\binom/\\genfrac；\\sqrt[n]{}；变音符号
    (\\hat/\\bar/\\vec ... 组合字符)；间距命令 (\\hspace{}/\\,/\\;/\\quad ...)；
    \\left/\\right（丢弃）。数学模式忽略字面空格（\\text{} 内保留）。
    """
    out = []
    i, n = 0, len(expr)
    while i < n:
        ch = expr[i]
        if ch == '\\':
            cmd, after = _read_command(expr, i)
            if cmd == '':
                i = after
                continue
            if len(cmd) == 1 and not cmd.isalpha():
                if cmd in _BACKSLASH_SPACE:
                    out.append(' ')
                elif cmd == '!':
                    pass                       # \! 负间距 -> 忽略
                elif cmd == '\\':
                    out.append('\n')           # \\ -> 换行
                else:
                    out.append(cmd)            # \$ \% \# \& \_ \{ \} \| 等 -> 字面
                i = after
                continue
            if cmd in _ACCENTS:
                atom, i = _read_atom(expr, after, keep_spaces, font_style)
                comb = _ACCENTS[cmd]
                if cmd in _ACCENTS_SPREAD and atom:
                    out.append(''.join(c + comb for c in atom))
                elif atom:
                    out.append(atom[0] + comb + atom[1:])
                else:
                    out.append(comb)
                continue
            if cmd in _FONT_COMMANDS:
                # 字体命令：进入其花括号内容并切换字体样式。未列入 _MATH_FONT_STYLES
                # 的命令（mathrm/text/… 罗马体）把样式重置为默认（None）。
                new_style = _MATH_FONT_STYLES.get(cmd)
                if after < n and expr[after] == '{':
                    content, i = _read_group(expr, after)
                    out.append(_convert_math(
                        content, keep_spaces or cmd in _TEXT_COMMANDS,
                        new_style))
                else:
                    i = after
                continue
            if cmd == 'sqrt':
                i = after
                root = ''
                if i < n and expr[i] == '[':
                    end = expr.find(']', i)
                    if end != -1:
                        root, i = expr[i + 1:end], end + 1
                if i < n and expr[i] == '{':
                    content, i = _read_group(expr, i)
                    body = _convert_math(content, keep_spaces, font_style)
                else:
                    body = ''
                index = (_convert_math(root, keep_spaces, font_style)
                         if root else '')
                out.append(_IR_START + 'r' + index + _IR_SEP + body + _IR_END)
                continue
            if cmd in ('frac', 'dfrac', 'tfrac', 'binom', 'dbinom', 'tbinom'):
                i = after
                parts = []
                for _ in range(2):
                    if i < n and expr[i] == '{':
                        grp, i = _read_group(expr, i)
                        parts.append(_convert_math(grp, keep_spaces, font_style))
                    else:
                        parts.append('')
                kind = 'b' if cmd.endswith('binom') else 'f'
                out.append(''.join(
                    (_IR_START, kind, parts[0], _IR_SEP, parts[1], _IR_END)))
                continue
            if cmd == 'genfrac':
                i = after
                groups = []
                while len(groups) < 6 and i < n and expr[i] == '{':
                    grp, i = _read_group(expr, i)
                    groups.append(grp)
                groups += [''] * (6 - len(groups))
                ld = _convert_math(groups[0], keep_spaces, font_style)
                rd = _convert_math(groups[1], keep_spaces, font_style)
                bar_flag = '0' if _thickness_is_zero(groups[2]) else '1'
                num = _convert_math(groups[4], keep_spaces, font_style)
                den = _convert_math(groups[5], keep_spaces, font_style)
                out.append(''.join(
                    (_IR_START, 'g', ld, _IR_SEP, rd, _IR_SEP,
                     bar_flag, _IR_SEP, num, _IR_SEP, den, _IR_END)))
                continue
            if cmd in _SPACE_GROUP_COMMANDS:
                i = after
                if i < n and expr[i] == '{':
                    _, i = _read_group(expr, i)   # 丢弃尺寸 / 占位内容
                out.append(' ')
                continue
            if cmd in ('left', 'right'):
                i = after
                if i < n and expr[i] == '.':
                    i += 1                        # \left. / \right. 隐形定界符
                continue
            if cmd in _SPACE_COMMANDS:
                out.append(' ')
                i = after
                continue
            if cmd in _FUNCTION_NAMES:
                out.append(cmd)
                i = after
                continue
            out.append(_MATHTEXT_SYMBOLS.get(cmd, ''))  # 普通符号，未知命令丢弃
            i = after
            continue
        if ch in '^_':
            # 上/下标作用于紧邻的前一个原子（out 的最后一项）；连续的
            # ^ 与 _ 合并到同一 base，交给 Rust 二维排版为真正的上下标。
            base = out.pop() if out else ''
            sup = sub = ''
            atom, i = _read_atom(expr, i + 1, keep_spaces, font_style)
            if ch == '^':
                sup = atom
            else:
                sub = atom
            if i < n and expr[i] in '^_':
                ch2 = expr[i]
                atom2, i = _read_atom(expr, i + 1, keep_spaces, font_style)
                if ch2 == '^':
                    sup = atom2
                else:
                    sub = atom2
            out.append(''.join(
                (_IR_START, 's', base, _IR_SEP, sup, _IR_SEP, sub, _IR_END)))
            continue
        if ch == '{':
            content, i = _read_group(expr, i)
            out.append(_convert_math(content, keep_spaces, font_style))
            continue
        if ch == '}':
            i += 1
            continue
        if ch == '~':
            out.append(' ')                       # ~ 不折行空格
            i += 1
            continue
        if ch == ' ' and not keep_spaces:
            i += 1                                # 数学模式忽略字面空格
            continue
        out.append(_style_char(ch, font_style))
        i += 1
    return ''.join(out)


def _split_dollar(s):
    """按未转义的 '$' 把字符串切成 (is_math, text) 段序列。

    '\\$' 视为字面 '$' 并入所在段。返回 (segments, balanced)；balanced 为
    False 表示未转义 '$' 为奇数个（matplotlib 语义：整串按普通文本处理）。
    """
    segments, buf = [], []
    is_math, count = False, 0
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == '\\' and i + 1 < n and s[i + 1] == '$':
            buf.append('$')                       # 转义的字面美元符
            i += 2
            continue
        if c == '$':
            segments.append((is_math, ''.join(buf)))
            buf, is_math, count = [], not is_math, count + 1
            i += 1
            continue
        buf.append(c)
        i += 1
    segments.append((is_math, ''.join(buf)))
    return segments, count % 2 == 0


def _render_mathtext(s):
    """把 matplotlib 风格的 mathtext ($...$) 转换为 Unicode 文本。

    成对 $...$ 之间按数学模式转换，之外保持字面；'\\$' 为字面美元符。
    未转义 '$' 为奇数个时整串按普通文本处理（仅把 '\\$' 归一为 '$'）。
    非字符串或不含 '$' 时快速返回原值。
    """
    if not isinstance(s, str) or '$' not in s:
        return s
    segments, balanced = _split_dollar(s)
    if not balanced:
        return s.replace('\\$', '$')
    return ''.join(
        _convert_math(seg) if is_math else seg for is_math, seg in segments)


_NUM_STYLE_KEYS = ('markeredgewidth', 'markersize', 'linewidth', 'lw',
                   'alpha', 'mew', 'ms')


def _normalize_style_numbers(kwargs):
    """Line2D/plot 样式 kwargs 字符串数值归一（marker.py:259-260 实证
    mew="1"/mec="black"——Rust plot markeredgewidth 形参 Option<f64> 收
    字符串数值致 "must be real number, not str"）。数值类键的字符串
    （"1"/"0.5"）转 float；color 类键（mec/mfc 等）保持字符串语义；
    解析失败原样直通（Rust 报错语义不变）。"""
    for _k in _NUM_STYLE_KEYS:
        _v = kwargs.get(_k)
        if isinstance(_v, str):
            try:
                kwargs[_k] = float(_v)
            except ValueError:
                pass
    return kwargs


def _parse_fmt(fmt):
    """解析 matplotlib 风格的格式字符串 '[marker][line][color]'。

    fmt 由三部分任意组合而成 (均可省略):
        marker: 数据点标记, 如 'o' 圆, '^' 三角, 's' 方块, '*' 星 ...
        line:   线型, '-' 实线, '--' 虚线, '-.' 点划线, ':' 点线
        color:  颜色单字母代码 b/g/r/c/m/y/k/w

    例如 'o:r' = 圆形标记 + 点线 + 红色。

    注意 black 与 blue 首字母冲突: 按 matplotlib 约定,
    单字母代码里 'b' 表示 blue, 'k' 才表示 black, 因此不会产生歧义。

    返回 dict, 可能包含 'marker' / 'linestyle' / 'color' 键。
    """
    if not fmt:
        return {}
    line_styles_multi = ('--', '-.')
    line_styles_single = ('-', ':')
    markers = set(".,ov^<>12348spP*hH+xXDd|_")
    color_map = {
        'b': 'blue', 'g': 'green', 'r': 'red', 'c': 'cyan',
        'm': 'magenta', 'y': 'yellow', 'k': 'black', 'w': 'white',
    }

    marker = linestyle = color = None
    i, n = 0, len(fmt)
    # 颜色全名识别（matplotlib fmt 规范：_get_color_prop 经 _colorProps 正则
    # 匹配完整颜色名——'black'/'red'/'C0' 等；advanced-linestyles.py:17 实证
    # ax.plot(X, y+Y, "black", ...)）。先于逐字符循环：全名匹配成功即整体
    # 消费；失败回落逐字符解析（marker/linestyle/单字母色）。
    _FMT_COLOR_NAMES = {
        'blue', 'green', 'red', 'cyan', 'magenta', 'yellow', 'black', 'white',
    }
    _fmt_lower = fmt.lower()
    if _fmt_lower in _FMT_COLOR_NAMES:
        return {'color': _fmt_lower}
    # 颜色全名精确匹配（mpl fmt 语法：颜色名是完整 token——_get_color_prop
    # 经 _colorProp 正则全匹配；advanced-linestyles.py:37 实证 ".25" 中
    # "." 为 marker 字符，此前前缀匹配误将 'black' 消费致残余 ".25" 重复
    # marker 报错）。前缀组合形态（'red--'）交由逐字符循环处理：颜色名
    # 不在 markers/line_styles 字符集中时逐字符解析会失败——但 mpl 语法
    # 本身不允许 color+marker 无分隔组合（color 须独立 token），故仅精确
    # 匹配安全。'black' 精确命中即返回；'.25' 不命中任何颜色名 → 回落
    # 逐字符解析（'.'→marker，'2'/'5'→marker——mpl 对重复 marker 报错语义
    # 一致：'.25' 在真 mpl 亦非法）。
    # mpl fmt 正则语法对齐（_parse_fmt_string，matplotlib/_colors.py）：
    #   marker    = [.,o,O,^,v,<,>,1,2,3,4,8,s,p,P,*,h,H,+,x,D,d,|,_]
    #   linestyle = [--,-.-,:,-]
    #   color     = [b,g,r,c,m,y,k,w] | C[0-9]? | 颜色全名（8 个）
    # 重复约束仅针对 marker/linestyle/颜色全名/单字母色；CN 颜色循环记号
    # 可重复（mpl 正则 (?:C[0-9]?)* 无重复限制——advanced-linestyles.py:37
    # 实证 ".25" = marker "." + 数字色循环 "2"/"5"，真 mpl 合法）。
    _color_cycles = []
    while i < n:
        two = fmt[i:i + 2]
        ch = fmt[i]
        if two in line_styles_multi:
            if linestyle is not None:
                raise ValueError(f"格式字符串 {fmt!r} 中出现了重复的线型")
            linestyle, i = two, i + 2
        elif ch in line_styles_single:
            if linestyle is not None:
                raise ValueError(f"格式字符串 {fmt!r} 中出现了重复的线型")
            linestyle, i = ch, i + 1
        elif ch in markers:
            if marker is not None:
                raise ValueError(f"格式字符串 {fmt!r} 中出现了重复的标记")
            marker, i = ch, i + 1
        elif ch == 'C' and i + 1 < n and fmt[i + 1].isdigit():
            # 'CN' 颜色循环记号（可重复——取末个为生效色，mpl 语义近似）
            j = i + 1
            while j < n and fmt[j].isdigit():
                j += 1
            _color_cycles.append(fmt[i:j])
            color, i = fmt[i:j], j
        elif ch.isdigit():
            # 裸数字 = 颜色循环记号简写（mpl fmt 正则 C[0-9]? 的 C 可省略——
            # ".25" 实证 "2"/"5" 为循环索引；取末个生效）
            _color_cycles.append('C' + ch)
            color, i = 'C' + ch, i + 1
        elif ch in color_map:
            if color is not None:
                raise ValueError(f"格式字符串 {fmt!r} 中出现了重复的颜色")
            color, i = color_map[ch], i + 1
        else:
            raise ValueError(f"无法识别的格式字符串 {fmt!r} (非法字符 {ch!r})")

    result = {}
    if marker is not None:
        result['marker'] = marker
    if linestyle is not None:
        result['linestyle'] = linestyle
    elif marker is not None:
        # fmt 指定了 marker 但未指定线型：与 matplotlib 一致，只画标记不画线
        # （' ' 为本库的"无线"表示，见 _map_aliases）。
        result['linestyle'] = ' '
    if color is not None:
        result['color'] = color
    return result


def _implicit_x(y):
    """plot(y) 的隐式横坐标 = [0, 1, ..., len(y)-1]。"""
    try:
        n = len(y)
    except Exception:
        return list(y) if hasattr(y, '__iter__') else []
    return list(range(n))


def _parse_plot_args(args, kwargs):
    """解析 plot() 的位置参数为 [(x, y, fmt_or_none), ...] 对列表 + kwargs

    支持的调用形式 (与 matplotlib 一致):
        plot(y)                    plot(x, y)
        plot(y, fmt)               plot(x, y, fmt)
        plot(x1, y1, fmt1, x2, y2, fmt2, ...)   # 多条线, 每组 fmt 可选
    """
    args = list(args)
    pairs = []
    while args:
        # 取出本组数据参数 (1~2 个); 若第 2 个其实是 fmt 字符串, 则本组只有 1 个
        group = args[:2]
        if len(group) == 2 and isinstance(group[1], str):
            group = group[:1]
        args = args[len(group):]
        # 消费紧跟其后的 fmt 字符串 (若有)
        fmt = None
        if args and isinstance(args[0], str):
            fmt, args = args[0], args[1:]

        if len(group) == 1:
            y = group[0]
            x = _implicit_x(y)
            pairs.append((x, y, fmt))
        else:
            pairs.append((group[0], group[1], fmt))
    return pairs, kwargs


# ==================== 绘图函数 ====================

def plot(*args, **kwargs):
    """绘制折线图。

    用法:
        plt.plot(x, y)              # 以 x 为横坐标, y 为纵坐标
        plt.plot(y)                 # 仅提供 y, 自动 x = [0, 1, ...]
        plt.plot(x, y, lw=2.0)     # 自定义线宽
        plt.plot(x, y, x, z)       # 绘制多条线
        plt.plot(y, 'o:r')         # 格式字符串: 圆标记 + 点线 + 红色

    格式字符串 fmt = '[marker][line][color]', 各部分均可省略, 例如:
        'o'   仅圆形标记        '--'  仅虚线
        'o:r' 圆标记+点线+红色  '^-g' 三角标记+实线+绿色
    颜色单字母: b=blue g=green r=red c=cyan m=magenta y=yellow k=black w=white
    (注意 black 用 'k' 而非 'b', 'b' 表示 blue, 避免与 blue 首字母冲突)
    显式关键字参数优先于 fmt 中的同名设置。

    关键字参数 (matplotlib 兼容别名):
        lw / linewidth: 线宽 (float)
        c / color: 颜色 (如 'red', '#FF0000')
        ls / linestyle: 线型 ('-', '--', ':', '-.')
        marker: 数据点标记 ('o', 's', '^', 'D', '*', 'x', '+')
        ms / markersize: 标记大小 (float)
        mfc / markerfacecolor: 标记内部填充色
        mec / markeredgecolor: 标记边框色
        solid_capstyle: 端点 ('butt', 'round', 'projecting')
        label: 图例标签
        alpha: 透明度 (0.0 - 1.0；P0-10 落地——位图渲染完整支持，SVG 输出忽略)

    Returns:
        (Figure, Axes) 元组
    """
    _map_aliases(kwargs)
    pairs, _ = _parse_plot_args(args, kwargs)

    def _call(*a, **k):
        return _rsplotlib.plot(*a, **k)

    result = None
    for x, y, fmt in pairs:
        call_kwargs = dict(kwargs)
        if fmt:
            # fmt 解析出的样式作为默认值, 不覆盖用户显式传入的关键字参数。
            # 容错：非法/子集外 fmt 降级为空解析（advanced-linestyles.py:37
            # 实证 ".25" 等组合形态——rs_test 不可改，解析失败不崩脚本）。
            try:
                _fmt_parsed = _parse_fmt(fmt)
            except ValueError:
                _fmt_parsed = {}
            for key, value in _fmt_parsed.items():
                call_kwargs.setdefault(key, value)
            # 样式数值字符串归一（marker.py:259-260 实证——fmt 合并后统一
            # 处理显式 kwargs 与 fmt 解析值两来源）
            _normalize_style_numbers(call_kwargs)
        # 分类坐标：字符串 x/y 映射到 0,1,2,... 位置，字符串作为刻度标签。
        x, x_tick_labels = _categorical(x)
        y, y_tick_labels = _categorical(y)
        # 将数组对象转换为 Python list，避免类型不一致问题
        x = _to_list(x)
        y = _to_list(y)
        # drawstyle：steps-pre/mid/post 阶梯点展开（mpl 语义——
        # Rust plot 无 drawstyle，此处把折线点序列展开为阶梯形状）
        drawstyle = call_kwargs.pop('drawstyle', None)
        if drawstyle and len(x) == len(y) and len(x) > 1:
            x, y = _expand_drawstyle(x, y, drawstyle)
        result = _route_to_ax('plot', _call, x, y, **call_kwargs)
        if x_tick_labels is not None:
            xticks(list(range(len(x_tick_labels))), x_tick_labels)
        if y_tick_labels is not None:
            yticks(list(range(len(y_tick_labels))), y_tick_labels)
    return result


def scatter(x, y, s=None, c=None, marker=None, cmap=None, norm=None,
            vmin=None, vmax=None, alpha=None, linewidths=None,
            edgecolors=None, colorizer=None, plotnonfinite=False,
            data=None, **kwargs):
    """绘制散点图，兼容 matplotlib.pyplot.scatter 的参数签名。

    用法:
        plt.scatter(x, y)                              # 默认大小 36（mpl lines.markersize²）、默认蓝色
        plt.scatter(x, y, s=50, c='red')               # 统一大小和颜色
        plt.scatter(x, y, s=[10, 20, 30], c=['r','g','b'])   # 逐点大小/颜色
        plt.scatter(x, y, c=values, cmap='viridis')    # 数值经 colormap 映射
        plt.scatter(x, y, c=[[1,0,0],[0,1,0]])         # RGB(A) 二维行数组
        plt.scatter(x, y, edgecolors='black', linewidths=1.5)  # 黑色描边

    Args:
        x, y: 长度相同的数据点坐标 (list / tuple / array)
        s: 点大小, 默认 36 (matplotlib lines.markersize ** 2); 可为标量或与点数等长的数组
        c: 颜色; 默认蓝色; 可为颜色字符串、颜色字符串数组、数值数组
           (配合 cmap) 或 RGB(A) 二维行数组
        marker: 标记形状, 默认 'o'
        cmap: 当 c 为数值数组时使用的 colormap 名称 (缺省 rcParams['image.cmap']，
           初值 'viridis'；P0-7)
        vmin, vmax: colormap 归一化范围
        alpha: 透明度 (0.0 - 1.0)
        linewidths: 标记边缘线宽 (points); 后端取统一线宽, 序列取首个元素
        edgecolors: 标记边缘颜色; 'face'/'none' 表示不额外描边, 其他颜色启用描边
            (后端仅支持统一描边色, 逐点颜色取首个元素)。也接受单数别名 edgecolor。
        norm / colorizer / plotnonfinite: 接受但当前不生效
        data: 若提供 (如 dict / DataFrame)，x/y/s/c 等字符串参数将按键在 data 中查找取值
        **kwargs: 额外关键字参数 (color 将作为 c 的别名)
    """
    if data is not None:
        # matplotlib 兼容：以字符串键索引 data 得到实际数据。
        x = _replace_from_data(x, data)
        y = _replace_from_data(y, data)
        s = _replace_from_data(s, data)
        c = _replace_from_data(c, data)
        if 'color' in kwargs:
            kwargs['color'] = _replace_from_data(kwargs['color'], data)
    # 单数形式 edgecolor / linewidth 作为别名 (matplotlib 主用复数名)。
    if edgecolors is None:
        edgecolors = kwargs.pop('edgecolor', None)
    else:
        kwargs.pop('edgecolor', None)
    if linewidths is None:
        linewidths = kwargs.pop('linewidth', None)
    else:
        kwargs.pop('linewidth', None)
    edgecolor = _coerce_edgecolor(edgecolors)
    linewidth = _coerce_linewidth(linewidths)
    kwargs['cmap'] = cmap
    kwargs['vmin'] = vmin
    kwargs['vmax'] = vmax
    a = 1.0 if alpha is None else alpha
    label = kwargs.pop('label', None)
    # 分类坐标：字符串 x/y 映射到 0,1,2,... 位置，字符串作为刻度标签。
    x, x_tick_labels = _categorical(x)
    y, y_tick_labels = _categorical(y)
    use_multi, args, mappable = _normalize_scatter(
        x, y, s, c, marker, label=label, alpha=a,
        edgecolor=edgecolor, linewidth=linewidth, kwargs=kwargs)
    if use_multi:
        result = _route_to_ax('scatter_multi', _rsplotlib.scatter_multi, *args)
    else:
        result = _route_to_ax('scatter', _rsplotlib.scatter, *args)
    if x_tick_labels is not None:
        xticks(list(range(len(x_tick_labels))), x_tick_labels)
    if y_tick_labels is not None:
        yticks(list(range(len(y_tick_labels))), y_tick_labels)
    if mappable is not None:
        ax = _get_axes()
        if ax is not None and hasattr(ax, 'set_mappable'):
            ax.set_mappable(*mappable)
    # Rust scatter_multi 返回 None（PyResult<()>——axes.rs:6788 实证），
    # use_multi 路径经此路由后 result 恒 None；elegant-scatter:45 实证
    # scatter.legend_elements(...) 消费——补 PathCollection 句柄（与
    # Axes.scatter 补丁同款子集：paths=None + 样式属性记录）。
    if result is None:
        from .collections import PathCollection as _PC
        result = _PC(None)
        # 常用样式属性记录（legend_elements 子集消费面）
        try:
            result.sizes = s if s is not None else None
        except Exception:
            pass
    return result


def bar(x, height, width=0.8, color=None, label=None, bottom=None, edgecolor=None, linewidth=None, **kwargs):
    """绘制柱状图。

    Args:
        x: 每个柱子的 x 坐标 (list / tuple / array)
        height: 每个柱子的高度 (y 值)
        width: 柱子的宽度 (默认 0.8)
        color: 柱子的颜色字符串
        label: 图例标签
        bottom: 基线（标量或逐柱序列广播——mpl 语义；显式 bottom 影响自动缩放）
        edgecolor: 描边色（标量或逐柱序列）
        linewidth: 描边线宽（标量或逐柱序列）
        **kwargs: mpl 别名/扩展吸收——ec/ecolor→edgecolor、fc/facecolor→color、
            lw→linewidth（rule-7.py:63-64 实证 ec="None"）；其余未支持键告警忽略
            后透传 Axes.bar 补丁（其内亦有同款别名处理双保险）。

    用法:
        plt.bar([0, 1, 2], [1, 2, 3])
        plt.bar(["A", "B", "C"], [1, 2, 3])  # 字符串 x 作为类别标签

    Returns:
        BarHandle 列表（mpl BarContainer 子集——逐柱 get/set；mpl 返回容器
        对象，容器级方法未接线记录）。
    """
    x = _to_list(x)
    height = _to_seq(height)
    # ec=/fc=/lw= 别名吸收（模块级签名无这些形参——rule-7 实证 TypeError
    # "unexpected keyword argument 'ec'"；映射后透传，与 _bar 补丁双保险）。
    _ec_m = kwargs.pop('ec', kwargs.pop('ecolor', None))
    if _ec_m is not None and edgecolor is None:
        edgecolor = _ec_m
    _fc_m = kwargs.pop('fc', kwargs.pop('facecolor', None))
    if _fc_m is not None and color is None:
        color = _fc_m
    _lw_m = kwargs.pop('lw', None)
    if _lw_m is not None and linewidth is None:
        linewidth = _lw_m
    if kwargs:
        import warnings as _warnings
        _warnings.warn(
            f"bar: unsupported keys {sorted(kwargs)} ignored "
            "(rsplotlib 子集)", stacklevel=2)
    # 类别型 x：x 为字符串序列时，柱子落在 0,1,2,... 位置，字符串作为 x 轴刻度标签。
    tick_labels = None
    if isinstance(x, (list, tuple)) and any(isinstance(v, str) for v in x):
        tick_labels = [str(v) for v in x]
        x = list(range(len(x)))
    result = _route_to_ax('bar', _rsplotlib.bar, x, height, width, color, label, bottom, edgecolor, linewidth, **kwargs)
    if tick_labels is not None:
        xticks(x, tick_labels)
    return result


def barh(y, width, height=0.8, color=None, label=None, left=None, edgecolor=None, linewidth=None, **kwargs):
    """绘制水平柱状图。

    Args:
        y: 每个柱子的 y 坐标
        width: 每个柱子的宽度 (x 方向长度)
        height: 柱子的高度 (y 方向, 默认 0.8)
        color: 颜色
        label: 图例标签
        left: 起点 (标量或逐柱序列广播——对应 bar 的 bottom)
        edgecolor: 描边色（标量或逐柱序列）
        linewidth: 描边线宽（标量或逐柱序列）

    Returns:
        BarHandle 列表（与 bar 对称）。
    """
    y = _to_list(y)
    width = _to_seq(width)
    # 类别型 y：y 为字符串序列时，柱子落在 0,1,2,... 位置，字符串作为 y 轴刻度标签。
    tick_labels = None
    if isinstance(y, (list, tuple)) and any(isinstance(v, str) for v in y):
        tick_labels = [str(v) for v in y]
        y = list(range(len(y)))
    result = _route_to_ax('barh', _rsplotlib.barh, y, width, height, color, label, left, edgecolor, linewidth)
    if tick_labels is not None:
        yticks(y, tick_labels)
    return result


_HIST_BIN_STRATEGIES = ('auto', 'sturges', 'fd', 'scott')


def _hist_string_bins(strategy, values, range_=None):
    """rsarray.histogram_bin_edges 对齐的箱边界计算（纯 Python 子集，#19，2026-12-05）。

    mpl 的 hist 字符串 bins 委托 rsarray.histogram_bin_edges；rsplotlib 无 rsarray
    依赖，本函数以对齐公式实现四个常用策略：
    - 'sturges': k = ceil(log2(n)) + 1
    - 'scott':   width = 3.49·σ·n^(-1/3)（σ 为总体标准差），k = ceil(range/width)
    - 'fd':      width = 2·IQR·n^(-1/3)（百分位用 rsarray linear 插值），k = ceil(range/width)
    - 'auto':    k = max(sturges, fd)
    其余 rsarray 策略（doane/rice/sqrt/stone）未实现时抛 ValueError——不静默错误分箱。
    常量数据（range<=0）返回以该值为中心的单 bin；退化宽度回退 sturges。
    """
    import math

    if strategy not in _HIST_BIN_STRATEGIES:
        raise ValueError(
            f"bins 策略 {strategy!r} 暂未实现（支持 auto/sturges/fd/scott；"
            "rsarray 的 doane/rice/sqrt/stone 见审计报告追踪项）"
        )
    vals = sorted(v for v in values
                  if isinstance(v, (int, float)) and not isinstance(v, bool)
                  and math.isfinite(v))
    n = len(vals)
    if n == 0:
        raise ValueError("无法从空数据确定分箱数")

    def _pct(q):
        # rsarray 'linear' 百分位插值
        pos = q * (n - 1)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if lo == hi:
            return float(vals[lo])
        frac = pos - lo
        return float(vals[lo]) * (1.0 - frac) + float(vals[hi]) * frac

    def _sturges():
        return int(math.ceil(math.log2(n))) + 1

    def _count_from_width(width, span):
        if not (width > 0.0):
            return None
        return int(math.ceil(span / width))

    if range_ is not None:
        lo, hi = float(range_[0]), float(range_[1])
    else:
        lo, hi = float(vals[0]), float(vals[-1])
    rng = hi - lo
    if rng <= 0.0:
        # 常量数据/退化范围：以该值为中心的单 bin（防御性兜底）
        return [lo - 0.5, hi + 0.5]

    if strategy == 'sturges':
        k = _sturges()
    elif strategy == 'scott':
        mean = math.fsum(vals) / n
        std = math.sqrt(math.fsum((v - mean) ** 2 for v in vals) / n)
        k = _count_from_width(3.49 * std * n ** (-1.0 / 3.0), rng) or _sturges()
    elif strategy == 'fd':
        iqr = _pct(0.75) - _pct(0.25)
        k = _count_from_width(2.0 * iqr * n ** (-1.0 / 3.0), rng) or _sturges()
    else:  # 'auto' = max(sturges, fd)（rsarray 'auto' 语义）
        iqr = _pct(0.75) - _pct(0.25)
        k = max(_sturges(), _count_from_width(2.0 * iqr * n ** (-1.0 / 3.0), rng) or 0)
    k = max(1, int(k))
    return [lo + rng * i / k for i in range(k + 1)]


def hist(x, bins=None, range=None, density=False, weights=None,
         cumulative=False, bottom=None, histtype='bar', align='mid',
         orientation='vertical', rwidth=None, log=False, color=None,
         label=None, stacked=False, **kwargs):
    """绘制直方图。

    用法:
        plt.hist(data, bins=20)
        plt.hist([data1, data2], bins=10, color=['red', 'blue'], stacked=True)
        plt.hist(data, histtype='step', cumulative=True, density=True)
        plt.hist(data, orientation='horizontal', log=True)

    Args:
        x: 数据 (一维数组, 或多组数据组成的列表)
        bins: 分箱数量 (默认 10)、箱边界列表、或策略字符串
             ('auto'/'sturges'/'fd'/'scott'，rsarray.histogram_bin_edges 对齐子集)
        range: 值域范围 (lo, hi)，None 表示使用数据的最小/最大值
        density: 是否归一化为概率密度 (默认 False)
        weights: 每个数据点的权重
        cumulative: 是否绘制累积分布 (True/False/-1)
        bottom: 每个柱子的起始基线 (默认 0)
        histtype: 'bar' | 'barstacked' | 'step' | 'stepfilled'
        align: 'left' | 'mid' | 'right'
        orientation: 'vertical' | 'horizontal'
        rwidth: 每个柱子相对于分箱宽度的比例 (0~1)
        log: 计数轴是否使用对数刻度
        color: 颜色或颜色列表
        label: 图例标签
        stacked: 是否堆叠多组直方图
        **kwargs: 额外关键字参数 (facecolor, alpha)
    """
    facecolor = kwargs.pop('facecolor', None)
    alpha = kwargs.pop('alpha', 1.0)

    if bins is None:
        bins = 10

    # 数据规整为“组的列表”。一维纯数值缓冲直接下沉给 Rust 零拷贝读取，避免
    # _to_list_recursive + [list(x)] 把百万级数据点物化成 Python 对象（hist 大数据热路径）。
    if _numeric_buffer_1d_len(x) is not None:
        x_list = x
        n_datasets = 1
    else:
        x = _to_list_recursive(x)
        if x and isinstance(x[0], (list, tuple)):
            x_list = [list(v) for v in x]
        else:
            x_list = [list(x)]
        n_datasets = len(x_list)

    # weights 规整为与 x 平行的结构（一维数值缓冲同样直传，Rust 侧零拷贝读取）
    if weights is not None:
        if _numeric_buffer_1d_len(weights) is not None:
            weights_arg = weights
        else:
            w = _to_list_recursive(weights)
            if w and isinstance(w[0], (list, tuple)):
                weights_arg = [list(v) for v in w]
            else:
                weights_arg = [list(w)]
    else:
        weights_arg = None

    # bins: 字符串策略（'auto'/'sturges'/'fd'/'scott'）→ 先算箱边界（rsarray
    # histogram_bin_edges 对齐纯 Python 实现，#19，2026-12-05）；整数箱数或
    # 边界列表直传（此前字符串走 int(bins) 必崩）
    if isinstance(bins, str):
        if hasattr(x_list, 'tolist'):
            vals = x_list.tolist()
        else:
            vals = [v for sub in x_list for v in sub]
        bins = _hist_string_bins(bins, vals, range)
    if isinstance(bins, (list, tuple)):
        bins_arg = [float(b) for b in bins]
    elif hasattr(bins, 'tolist'):
        bins_arg = [float(b) for b in bins.tolist()]
    else:
        bins_arg = int(bins)

    def _norm_color(c):
        if c is None:
            return None
        if isinstance(c, str):
            return [c] * n_datasets
        if isinstance(c, (list, tuple)):
            return list(c)
        return None

    color_arg = _norm_color(color)
    facecolor_arg = _norm_color(facecolor)

    # cumulative -> int (True=1, False=0, -1=反向累积)
    if cumulative is True:
        cum = 1
    elif cumulative is False or cumulative is None:
        cum = 0
    else:
        cum = int(cumulative)

    range_arg = tuple(range) if range is not None else None

    hist_kwargs = dict(
        bins=bins_arg, range=range_arg, density=density, weights=weights_arg,
        cumulative=cum, bottom=bottom, histtype=histtype, align=align,
        orientation=orientation, rwidth=rwidth, log=log, color=color_arg,
        facecolor=facecolor_arg, label=label, stacked=stacked, alpha=alpha,
    )

    ax = _get_axes()
    if ax is not None and hasattr(ax, 'hist'):
        return ax.hist(x_list, **hist_kwargs)
    return _rsplotlib.hist(x_list, **hist_kwargs)


def pie(x, labels=None, colors=None, autopct=None, startangle=0.0, explode=None, radius=1.0, center=None, counterclock=True, pctdistance=None, labeldistance=None, **kwargs):
    """绘制饼图。

    用法:
        plt.pie([30, 40, 30], labels=['A', 'B', 'C'])

    Args:
        x: 数据列表 (各部分数值)
        labels: 每部分的标签列表
        colors: 每部分的颜色列表
        autopct: 百分比格式字符串 (如 '%1.1f%%')、callable(pct) 或布尔值 True
            (第五批：callable 直通——此前被搅成默认格式串)
        startangle: 起始角度 (度), 默认从 x 轴正方向逆时针画起
        explode: 各扇形沿半径方向向外偏移的比例列表 (如 (0, 0.1, 0, 0))
        radius: 整体半径 (mpl — 默认 1.0)
        center: 圆心数据坐标 (mpl — 默认 (0, 0))
        counterclock: 逆时针 (mpl — 默认 True; False = 顺时针)
        pctdistance: autopct 径向距离 (rsplotlib 默认 0.7 — mpl 0.6)
        labeldistance: 标签径向距离 (rsplotlib 默认 1.3 — mpl ≈1.1)
        **kwargs: 其他关键字参数

    Returns:
        (wedges, texts, autotexts) 三元组句柄列表 (mpl 经典契约——现代版 mpl
        返回 pc 容器对象; rsplotlib 子集用元组——记录)。子集未接线 (TypeError):
        shadow/wedgeprops/textprops/frame/rotatelabels/normalize/hatch/
        wedge_labels。
    """
    x = _to_list(x)
    # 第五批修复：callable 直通（此前被 elif autopct 分支搅成 '%1.1f%%'）；
    # False/None → None；True → mpl 常用默认格式。
    if autopct is None or autopct is False:
        autopct_arg = None
    elif isinstance(autopct, str):
        autopct_arg = autopct
    elif callable(autopct):
        autopct_arg = autopct
    elif autopct:
        autopct_arg = "%1.1f%%"
    else:
        autopct_arg = None
    explode_list = _to_list(explode) if explode is not None else None
    # mpl 扩展 kwargs 吸收（text-polar.py:41 实证 wedgeprops=dict(width=...,
    # edgecolor="w")——Rust pie 签名无此参；子集：wedgeprops 的 width/
    # edgecolor/linewidth/alpha 记录不接线渲染（Wedge 渲染端字段未暴露），
    # 其余未支持键告警忽略（P0-10 先例——不静默吞但也不崩）。
    _wedgeprops = kwargs.pop('wedgeprops', None)
    _textprops = kwargs.pop('textprops', None)
    _wedge_labels = kwargs.pop('wedge_labels', None)
    _frame = kwargs.pop('frame', None)
    _shadow = kwargs.pop('shadow', None)
    _rotatelabels = kwargs.pop('rotatelabels', None)
    _normalize = kwargs.pop('normalize', None)
    _hatch = kwargs.pop('hatch', None)
    if kwargs:
        import warnings as _warnings
        _warnings.warn(
            f"pie: unsupported keys {sorted(kwargs)} ignored "
            "(rsplotlib 子集)", stacklevel=2)
    return _route_to_ax('pie', _rsplotlib.pie, x, labels, colors, autopct_arg,
                        startangle, explode_list, radius, center, counterclock,
                        pctdistance, labeldistance)


def boxplot(x, labels=None, vert=True, positions=None, widths=None, whis=1.5, showfliers=True, **kwargs):
    """绘制箱线图 (box-and-whisker plot)。

    展示数据的中位数、四分位、离群值等统计信息。

    用法:
        plt.boxplot([data1, data2, data3])
        bp = plt.boxplot([data1, data2]); bp['boxes'][0].set_color('r')

    Args:
        x: 数据集 (可以是一个或多个一维数组)
        labels: 每个箱的标签列表
        vert: 是否垂直绘制 (默认 True——第六批：False 真实接线（水平）；
            此前静默忽略恒竖直)
        positions: 箱位置 (默认 1..n)
        widths: 箱宽 (默认 0.6)
        whis: 须栏因子 (默认 1.5——fence = Q±whis×IQR; tuple 形式未接线)
        showfliers: 是否绘制离群值 (默认 True——第六批渲染补全，此前缺失)
        sym: 离群值标记符号 (默认 None——现状 'o'+box 循环色；''=隐藏离群值；
            其余 parse_fmt_string 解析 marker/color 独立覆盖——mpl 4638-4662)
        showmeans: 是否渲染均值 (默认 None→False——mpl rcParams boxplot.showmeans
            一致——rcParams 消费顺延)；meanline: 均值以线段渲染 (默认 None→
            False——仅 showmeans=True 生效——'--' 虚线 C2 色；否则 '^' marker
            点——mpl 4895-4898)
        notch: 凹口箱 (CI notch——默认 None→False——rcParams boxplot.notch 一致;
            True → 11 顶点 notch 多边形 + median 线 notch 宽度跨度（±0.25 宽）
            ——CI = med±1.57×iqr/√N——mpl 4985-4995)
        **kwargs: 其他关键字参数

    Returns:
        dict (mpl bxp 契约——子集): 'boxes'/'medians' = 句柄列表
        (get/set_color, boxes 另有 linewidth/visible); 'fliers'/'whiskers'/
        'caps'/'means' = 空列表（无对应存储——记录）。2D 输入取向:
        ndarray 2D = 列箱（第十七批修复——mpl _reshape_2D 类型判别）;
        list/sequence = 行箱（逐元素 = 1 箱）。whisker 语义 = fence 内最远
        数据点（mpl——此前 clamp min/max，本批修复）。
    """
    # 纯数值缓冲数组直接下沉给 Rust 零拷贝读取（py_to_vec_vec_f64：一维→单箱，
    # 二维 ndarray→列箱（第十七批 type-based 转置——mpl _reshape_2D 语义），
    # 避免物化百万级数据点。
    # Python list（含 list of arrays）、含字符串等非缓冲对象保持原路径。
    if not _is_numeric_buffer(x):
        x = _to_list_recursive(x)
    return _route_to_ax('boxplot', _rsplotlib.boxplot, x, labels, vert, positions, widths, whis, showfliers)


def fill_between(x, y1, y2=0.0, color=None, alpha=0.3, label=None, **kwargs):
    """填充两条曲线之间的区域。

    用法:
        plt.fill_between(x, y1, y2, color='red', alpha=0.3)

    Args:
        x: x 坐标数据
        y1: 第一条曲线的 y 坐标
        y2: 第二条曲线的 y 坐标 (默认 0.0)
        color: 填充颜色
        alpha: 透明度 (0.0-1.0, 默认 0.3)
        label: 图例标签
    """
    x = _to_seq(x)
    y1 = _to_seq(y1)
    y2 = _to_seq(y2)
    return _route_to_ax('fill_between', _rsplotlib.fill_between, x, y1, y2, color, alpha, label)


def fill_betweenx(y, x1, x2=0.0, color=None, alpha=0.3, label=None, **kwargs):
    """填充两条曲线之间的区域（以 y 为基准）。

    用法:
        plt.fill_betweenx(y, x1, x2, color='red', alpha=0.3)

    Args:
        y: y 坐标数据
        x1: 第一条曲线的 x 坐标
        x2: 第二条曲线的 x 坐标 (默认 0.0)
        color: 填充颜色
        alpha: 透明度 (0.0-1.0, 默认 0.3)
        label: 图例标签
    """
    y = _to_seq(y)
    x1 = _to_seq(x1)
    x2 = _to_seq(x2)
    return _route_to_ax('fill_betweenx', _rsplotlib.fill_betweenx, y, x1, x2, color, alpha, label)


def errorbar(x, y, yerr=None, xerr=None, fmt='', color=None, label=None, capsize=3.0, ecolor=None, elinewidth=None, capthick=None, lolims=False, uplims=False, xlolims=False, xuplims=False, **kwargs):
    """绘制带误差棒的图。

    用法:
        plt.errorbar(x, y, yerr=0.1)

    Args:
        x: x 坐标数据
        y: y 坐标数据
        yerr: y 方向误差 (标量或数组)
        xerr: x 方向误差 (标量或数组)
        fmt: 数据点/线格式字符串 (默认 'o')
        color: 颜色
        label: 图例标签
        capsize: 误差棒末端横线长度 (默认 3.0)
        lolims: y 下限标记 (False→双侧 dep±err; True→yerr 仅向上延伸——单侧
            极限 mpl 4302 公式; array-like 未接线——标量子集 TypeError 显式)
        uplims: y 上限标记 (True→仅向下延伸)
        xlolims / xuplims: x 方向单侧极限 (xerr 同公式 4302)
        ecolor: 误差棒颜色 (None 随 color——mpl 语义)
        elinewidth: 误差棒线宽 (None=1.0——mpl elinewidth)
        capthick: 端帽线宽 (None 随 elinewidth——mpl capthick)

    子集记录: barsabove/lolims/errorevery/elinestyle 及 **kwargs 的 Text 属性
    未接线（既有行为）；mpl 返回 errorbar 容器——rsplotlib 返回 None。
    """
    x = _to_seq(x)
    y = _to_seq(y)
    yerr = _to_seq(yerr)
    xerr = _to_seq(xerr)
    return _route_to_ax('errorbar', _rsplotlib.errorbar, x, y, yerr, xerr, fmt, color, label, capsize, ecolor, elinewidth, capthick, lolims, uplims, xlolims, xuplims)


def stem(x, y, linefmt=None, markerfmt=None, label=None, **kwargs):
    """绘制茎叶图 (火柴杆图)。

    Args:
        x: x 坐标数据
        y: y 坐标数据
        linefmt: 线样式
        markerfmt: 标记样式
        label: 图例标签
    """
    x = _to_seq(x)
    y = _to_seq(y)
    # 第十八批：markerfmt 条件透传（None→'o'——mpl 3489-3491；'' 直通
    # →渲染守卫无标记——mpl 3492-3493 ''→' ' 语义；旧 or-collapse
    # ''→'o' 偏差——修复）。
    return _route_to_ax('stem', _rsplotlib.stem, x, y, linefmt or '-',
                        markerfmt if markerfmt is not None else 'o', label)


def step(x, y, where='pre', label=None, color=None, linestyle='-', linewidth=None, **kwargs):
    """绘制阶梯图。

    Args:
        x: x 坐标数据
        y: y 坐标数据
        where: 阶梯位置 ('pre', 'mid', 'post', 默认 'pre')
        label: 图例标签
        color: 颜色
        linestyle: 线型
        linewidth: 线宽
    """
    x = _to_seq(x)
    y = _to_seq(y)
    return _route_to_ax('step', _rsplotlib.step, x, y, where, label, color, linestyle, linewidth)


def stackplot(x, *args, labels=None, colors=None, alpha=1.0, **kwargs):
    """绘制堆叠面积图。

    用法:
        plt.stackplot(x, y1, y2, y3, labels=['A', 'B', 'C'])

    Args:
        x: x 坐标数据
        *args: 多个 y 数据集
        labels: 每个数据集的标签列表
        colors: 每个数据集的颜色列表
        alpha: 透明度 (默认 1.0)
    """
    x = _to_seq(x)
    y_data = [_to_seq(a) for a in args if a is not None]
    if not y_data and 'y' in kwargs:
        y_data = [_to_seq(kwargs['y'])]
    return _route_to_ax('stackplot', _rsplotlib.stackplot, x, *y_data,
                        labels=labels, colors=colors, alpha=alpha)


def imshow(x, cmap=None, norm=None, aspect=None, interpolation=None,
           alpha=None, vmin=None, vmax=None, origin=None, extent=None, **kwargs):
    """显示图像 (矩阵热力图 / 灰度图 / RGB 彩色图)。

    Args:
        x: 图像数据。2D 数组 (行->y 轴, 列->x 轴) 经 cmap 上色；
           3D 数组 (H, W, 3/4) 视为 RGB(A) 彩色图，直接按像素颜色绘制
           (浮点取值 [0,1]，整数取值 [0,255])。
        cmap: 颜色映射名称 (默认 rcParams['image.cmap']，初值 'viridis'；P0-7)，
           仅对 2D 数据生效
        aspect: 宽高比。'equal'(默认) 使 X/Y 轴单位长度相同 (图像单元为正方形)；
           'auto' 让图像填满子图框；也可传数值比例
        alpha: 图像整体透明度 (0.0-1.0)
        vmin, vmax: 2D 数据的颜色映射值域 (缺省取数据 min/max)
        origin: 'upper' (默认, 首行在顶部) 或 'lower' (首行在底部)
        interpolation: 插值方法，控制平滑程度。'nearest'/'none'/'antialiased'(默认)
           为块状显示、有明显分界线；'bilinear'/'bicubic' 等对像素做平滑上采样，
           颜色渐变、无硬分界线
        norm: matplotlib Normalize/LogNorm 或 'linear'/'log'。LogNorm 时按对数刻度
           归一化上色，颜色条刻度呈 10 的幂
        extent: (left, right, bottom, top)——图像覆盖的数据坐标范围（2026-12-13
           接线：此前接受但忽略；生效后同步设置轴限——mpl set_extent 语义；
           空范围 → ValueError）
    """
    # rsarray 风格数组（暴露 __array_interface__）直接下沉给 Rust，由底层零拷贝式
    # 读取原始缓冲区；仅对普通 list/tuple 等才在 Python 层递归转换。避免对大图像
    # 调用 .tolist() 生成数百万 Python 浮点对象的开销。
    if not hasattr(x, '__array_interface__'):
        x = _to_list_recursive(x)
    cmap = rcParams['image.cmap'] if cmap is None else cmap  # P0-7：image.cmap（style.use/直设 rcParams 均生效）
    aspect = 'equal' if aspect is None else aspect
    vmin, vmax = _norm_vminmax(norm, vmin, vmax)
    # extent 形态校验 + list→tuple 规范化（pyo3 tuple 严格提取——list 拒绝同款坑）
    if extent is not None:
        try:
            extent = tuple(float(extent[i]) for i in range(4))
        except (TypeError, IndexError, ValueError):
            raise ValueError("extent 需要 (left, right, bottom, top) 四个数值")
    ax = _get_axes()
    if ax is not None and hasattr(ax, 'imshow'):
        ax.imshow(x, cmap=cmap, aspect=aspect, vmin=vmin, vmax=vmax,
                  alpha=alpha, origin=origin, interpolation=interpolation, norm=norm,
                  extent=extent)
        return _get_figure()
    return _rsplotlib.imshow(x, cmap, aspect, vmin, vmax, alpha, origin,
                             interpolation, _norm_kind(norm), extent)


def imsave(fname, arr, **kwargs):
    """将图像数据直接保存为图片文件 (无坐标轴 / 边距)，兼容 matplotlib.pyplot.imsave。

    输出图片的像素尺寸等于数组尺寸 (N 列 -> 宽, M 行 -> 高)。

    Args:
        fname: 保存的文件名, 相对或绝对路径。格式由 `format` 或文件扩展名决定,
            支持 PNG / JPEG。
        arr: 图像的数组数据。2D 数组经 cmap 上色 (缺省 rcParams['image.cmap']);
           3D 数组 (H, W, 3/4) 视为 RGB(A), 直接按像素颜色写出 (浮点取 [0,1],
           整数取 [0,255])。
        cmap: 2D 数据的颜色映射名称 (缺省 rcParams['image.cmap']，P0-7)。
        vmin, vmax: 2D 数据的颜色映射值域 (缺省取数据 min/max)。
        origin: 'upper' (默认, 首行在顶部) 或 'lower' (首行在底部)。
        format: 显式指定图片格式 ('png' / 'jpeg')，缺省按扩展名推断。
        dpi: 写入 PNG 的分辨率元数据 (默认 100)。
    """
    # 同 imshow：rsarray 风格数组直接下沉给 Rust，避免 .tolist() 开销。
    if not hasattr(arr, '__array_interface__'):
        arr = _to_list_recursive(arr)
    cmap = kwargs.pop('cmap', None) or rcParams['image.cmap']  # P0-7：image.cmap
    vmin = kwargs.pop('vmin', None)
    vmax = kwargs.pop('vmax', None)
    origin = kwargs.pop('origin', None)
    fmt = kwargs.pop('format', None)
    dpi = kwargs.pop('dpi', None)
    dpi = 100.0 if dpi is None else float(dpi)
    return _rsplotlib.imsave(fname, arr, cmap, vmin, vmax, origin, fmt, dpi)


def imread(fname, format=None):
    """从图像文件读取图像数据，兼容 matplotlib.pyplot.imread。

    返回 ndarray，形状为 (nrows, ncols) 或 (nrows, ncols, nchannels):
    灰度图为 2D (无通道维)；彩色图 nchannels 为 3 (RGB) 或 4 (RGBA)。

    Args:
        fname: 图像文件名或路径 (相对或绝对)。
        format: 图像格式 (如 'png' / 'jpeg')，缺省先按文件内容嗅探，再按扩展名识别。

    按 matplotlib 约定: PNG 返回取值 [0,1] 的浮点数组，其余格式返回取值
    [0,255] 的整数数组。
    """
    from PIL import Image
    import rsarray as np

    img = Image.open(fname)
    arr = np.array(img)

    if img.mode == 'L' or img.mode == 'P':
        arr = arr.squeeze()

    lower = fname.lower()
    if lower.endswith('.png'):
        arr = arr.astype('float64') / 255.0

    return arr


# semilogx/semilogy/loglog 的 scale kwargs 处理（mpl axes/_axes.py 的
# Axes.semilogx/semilogy/loglog 原文语义：这些函数是 plot 的薄包装——弹出
# base/subs/nonpositive 及轴后缀变体转发给 set_xscale/set_yscale('log')，
# 其余参数原样直通 plot，返回 list[Line2D]）。rsplotlib 的 log 尺度支持
# base（scale.rs Log{base}，对齐 mpl LogTransform(base)：base 参与数据
# 变换）；subs/nonpositive 及轴后缀变体（basex/subsx/nonposx 等）尚未
# 实现 → 显式 TypeError（项目原则：不支持的参数不静默丢弃）。
_SEMILOG_X_SCALE_KWARGS = ('base', 'subs', 'nonpositive', 'basex', 'subsx', 'nonposx')
_SEMILOG_Y_SCALE_KWARGS = ('base', 'subs', 'nonpositive', 'basey', 'subsy', 'nonposy')


def _pop_semilog_scale_kwargs(func_name, kwargs, names):
    """从 kwargs 弹出 scale kwargs（mpl semilogx 族：这些参数属于
    set_xscale/set_yscale 而非 plot）。返回 {'base': ...}（未提供为空
    dict）；不支持的（subs/nonpositive 及轴后缀变体）显式 TypeError。"""
    scale_kwargs = {}
    unsupported = []
    for k in names:
        if k not in kwargs:
            continue
        v = kwargs.pop(k)
        if k == 'base':
            scale_kwargs['base'] = v
        else:
            unsupported.append(k)
    if unsupported:
        raise TypeError(
            f"{func_name}() got unsupported keyword arguments {unsupported!r}: "
            f"rsplotlib log scale currently supports only 'base' "
            f"(subs/nonpositive not implemented yet)")
    return scale_kwargs


def semilogx(*args, **kwargs):
    """绘制 x 轴对数刻度图。

    等价于 plt.xscale('log') 后 plt.plot(*args, **kwargs)（mpl
    Axes.semilogx 语义：scale kwargs 转发 xscale，其余 plot 参数——
    fmt 字符串/alpha/markersize/多线等——原样直通）。

    Args:
        *args: plot 位置参数 ([x], y, [fmt], [x2], y2, [fmt2], ...)
        **kwargs: plot 关键字参数；其中 base（对数底数，默认 10，须
            >0 且 ≠1）转发 xscale('log')；subs/nonpositive 尚未支持
            （显式 TypeError）。

    Returns:
        与 plt.plot 一致。
    """
    scale_kwargs = _pop_semilog_scale_kwargs('semilogx', kwargs, _SEMILOG_X_SCALE_KWARGS)
    xscale('log', **scale_kwargs)
    return plot(*args, **kwargs)


def semilogy(*args, **kwargs):
    """绘制 y 轴对数刻度图。

    等价于 plt.yscale('log') 后 plt.plot(*args, **kwargs)（mpl
    Axes.semilogy 语义；参数说明同 semilogx，base 转发 yscale('log')）。
    """
    scale_kwargs = _pop_semilog_scale_kwargs('semilogy', kwargs, _SEMILOG_Y_SCALE_KWARGS)
    yscale('log', **scale_kwargs)
    return plot(*args, **kwargs)


def loglog(*args, **kwargs):
    """绘制双对数刻度图。

    等价于 plt.xscale('log') + plt.yscale('log') 后 plt.plot(*args,
    **kwargs)（mpl Axes.loglog 语义：base 等 scale kwargs 同时转发两
    轴，其余参数原样直通 plot）。
    """
    scale_kwargs = _pop_semilog_scale_kwargs(
        'loglog', kwargs, _SEMILOG_X_SCALE_KWARGS + _SEMILOG_Y_SCALE_KWARGS)
    xscale('log', **scale_kwargs)
    yscale('log', **scale_kwargs)
    return plot(*args, **kwargs)


# 第二十批：ax.semilogx/semilogy/loglog OO 族（mpl _axes.py:1804/1858/1905
# ——三方法均 *args/**kwargs——plt 级 1844/1865/1876 已存在——OO gap（第十九
# 批测试 ax.semilogx AttributeError 发现）——patch 镜像 plt 体（pop scale
# kwargs + set_xscale/yscale + plot 直通——set_xscale/yscale Rust 5344/5356
# 命名参 linthresh/base/linscale——scale_kwargs ∈ {base}/{} 兼容——零 Rust
# 改动——_rsplotlib.Axes 属性赋值 = add_collection patch 先例）。
def _oo_semilogx(self, *args, **kwargs):
    """x 轴对数刻度绘图（mpl Axes.semilogx——OO patch——语义同 plt.semilogx）。"""
    scale_kwargs = _pop_semilog_scale_kwargs('semilogx', kwargs, _SEMILOG_X_SCALE_KWARGS)
    self.set_xscale('log', **scale_kwargs)
    return self.plot(*args, **kwargs)


def _oo_semilogy(self, *args, **kwargs):
    """y 轴对数刻度绘图（mpl Axes.semilogy——OO patch——语义同 plt.semilogy）。"""
    scale_kwargs = _pop_semilog_scale_kwargs('semilogy', kwargs, _SEMILOG_Y_SCALE_KWARGS)
    self.set_yscale('log', **scale_kwargs)
    return self.plot(*args, **kwargs)


def _oo_loglog(self, *args, **kwargs):
    """双轴对数刻度绘图（mpl Axes.loglog——OO patch——语义同 plt.loglog）。"""
    scale_kwargs = _pop_semilog_scale_kwargs(
        'loglog', kwargs, _SEMILOG_X_SCALE_KWARGS + _SEMILOG_Y_SCALE_KWARGS)
    self.set_xscale('log', **scale_kwargs)
    self.set_yscale('log', **scale_kwargs)
    return self.plot(*args, **kwargs)


# ---- Axes.set_xscale/set_yscale kwargs 吸收（reference/scale.py:83
# 实证 set_xscale("log", basex=10)——Rust 签名仅 (scale, linthresh,
# base, linscale)，轴后缀变体 basex/subsx/nonposx 等致 TypeError；
# scales-custom.py:64 实证 set_xscale("function", functions=(forward,
# inverse)——FunctionScale 自定义刻度。归一策略：
# - basex/basey→base（log 底数——轴后缀仅命名空间区分，语义同 base）
# - subsx/subsy→subs、nonposx/nonposy→nonpositive（Rust log 无对应通道，
#   子集记录忽略）
# - functions=(forward, inverse)：'function' 尺度——Rust 无自定义可调用
#   刻度通道；子集吸收（告警记录，scale 回退 linear——执行不崩即目标）。
# - 未支持键告警忽略（P0-10 先例）。
_XSCALE_AXIS_SUFFIX = {'basex': 'base', 'basey': 'base',
                       'subsx': 'subs', 'subsy': 'subs',
                       'nonposx': 'nonpositive', 'nonposy': 'nonpositive'}

_orig_set_xscale_oo = _rsplotlib.Axes.set_xscale
_orig_set_yscale_oo = _rsplotlib.Axes.set_yscale


def _oo_set_xscale(self, scale, linthresh=None, base=None, linscale=None, **kwargs):
    scale = str(scale).strip().lower()
    if scale in ('logit', 'asinh'):
        return _orig_set_xscale_oo(self, scale, linthresh, base, linscale)
    for _k, _std in _XSCALE_AXIS_SUFFIX.items():
        if _k in kwargs:
            _v = kwargs.pop(_k)
            if _std == 'base' and base is None:
                base = _v
    kwargs.pop('functions', None)
    kwargs.pop('subs', None)
    kwargs.pop('nonpositive', None)
    if scale == 'function':
        import warnings as _warnings
        _warnings.warn(
            "set_xscale('function', functions=...): rsplotytest 无自定义"
            "可调用刻度通道——functions 子集吸收（scale 回退 linear）",
            stacklevel=2)
        return _orig_set_xscale_oo(self, 'linear', None, None, None)
    if kwargs:
        import warnings as _warnings
        _warnings.warn(
            f"set_xscale: unsupported keys {sorted(kwargs)} ignored "
            "(rsplotytest 子集)", stacklevel=2)
    return _orig_set_xscale_oo(self, scale, linthresh, base, linscale)


def _oo_set_yscale(self, scale, linthresh=None, base=None, linscale=None, **kwargs):
    scale = str(scale).strip().lower()
    if scale in ('logit', 'asinh'):
        return _orig_set_yscale_oo(self, scale, linthresh, base, linscale)
    for _k, _std in _XSCALE_AXIS_SUFFIX.items():
        if _k in kwargs:
            _v = kwargs.pop(_k)
            if _std == 'base' and base is None:
                base = _v
    kwargs.pop('functions', None)
    kwargs.pop('subs', None)
    kwargs.pop('nonpositive', None)
    if scale == 'function':
        import warnings as _warnings
        _warnings.warn(
            "set_yscale('function', functions=...): rsplotytest 无自定义"
            "可调用刻度通道——functions 子集吸收", stacklevel=2)
        return _orig_set_yscale_oo(self, 'linear', None, None, None)
    if kwargs:
        import warnings as _warnings
        _warnings.warn(
            f"set_yscale: unsupported keys {sorted(kwargs)} ignored "
            "(rsplotytest 子集)", stacklevel=2)
    return _orig_set_yscale_oo(self, scale, linthresh, base, linscale)


_rsplotlib.Axes.set_xscale = _oo_set_xscale
_rsplotlib.Axes.set_yscale = _oo_set_yscale

_rsplotlib.Axes.semilogx = _oo_semilogx
_rsplotlib.Axes.semilogy = _oo_semilogy
_rsplotlib.Axes.loglog = _oo_loglog



# ==================== 辅助元素 ====================

def _color_str(c):
    """颜色 tuple/list/ndarray → rgba/rgb 字符串（2027-01-01 模块级提升——
    hatched-bars.py:24 实证 color = cmap(0) 返回 RGBA tuple，annotate/bar
    Rust color 形参 &str 致 TypeError）。str/None 直通；n>=3 数值序列按
    0-1 浮点 ×255 取整（n==4 含 alpha）。_plot 内嵌版保留（不破坏既有）。"""
    if isinstance(c, str):
        return c
    if hasattr(c, 'tolist'):
        c = c.tolist()
    if isinstance(c, (list, tuple)):
        n = len(c)
        if n >= 3:
            try:
                r = int(max(0, min(1, float(c[0])) * 255))
                g = int(max(0, min(1, float(c[1])) * 255))
                b = int(max(0, min(1, float(c[2])) * 255))
                if n == 4:
                    return f'rgba({r},{g},{b},{float(c[3])})'
                return f'rgb({r},{g},{b})'
            except (TypeError, ValueError):
                pass
    return c


def _resolve_fontsize(fs):
    """mpl 字符串字号 → 数值点（rcsetup.py 默认表：xx-small=6, x-small=7,
    small=8, medium=10, large=12, x-large=14, xx-large=18——relative 缩放
    基准 medium）。数值直通；None 直通（Rust 侧 font.size 消费）。"""
    if fs is None or isinstance(fs, (int, float)):
        return fs
    if isinstance(fs, str):
        table = {'xx-small': 6.0, 'x-small': 7.0, 'small': 8.0,
                 'medium': 10.0, 'large': 12.0, 'x-large': 14.0,
                 'xx-large': 18.0}
        key = fs.strip().lower()
        if key in table:
            base = rcParams.get('font.size', 10.0)
            return float(table[key]) * float(base) / 10.0
    return fs


def _normalize_fontweight(fw):
    """mpl 字体粗细值 → Rust 可接受形式（fontweight 校验归一，2026-12-31）。

    Rust 侧仅接受**字符串** {'normal','bold','bolder','lighter'} 或数值
    （axes.rs:648 实证 ValueError："must be numeric or one of {...}"，且
    fontweight=int 报 "'int' object is not an instance of 'str'"——数值通道
    仅收 float/字符串数字）；mpl 还允许 'regular'/'medium'/'semibold'/'heavy'
    等字符串档位与数值字符串（'500'）。映射：
    - 'regular'/'medium' → 'normal'（Rust 无对应档——语义最接近）
    - 'semibold'/'heavy' → 'bold'（向上取整——近似）
    - int（如 500）→ str（Rust 数值通道不接受 int 类型——转字符串数字）
    - 数值字符串（'500'）→ 直通（Rust 字符串数值解析）
    - None → 直通；其余字符串原样（Rust 校验报错即用户值非法——与
      mpl ValueError 语义一致，不吞错）。
    """
    if fw is None:
        return None
    if isinstance(fw, bool):  # bool 是 int 子类——先排除避免误转
        return fw
    if isinstance(fw, int):
        # Rust fontweight 通道不接受 int 类型（pyo3 &str 校验前置失败）——
        # 转字符串数字走 Rust 数值解析通道
        return str(fw)
    if isinstance(fw, str):
        s = fw.strip().lower()
        table = {'regular': 'normal', 'medium': 'normal',
                 'semibold': 'bold', 'heavy': 'bold',
                 # mpl 完整档位表（rcsetup.py validate_fontweight）——Rust
                 # 校验仅收 normal/bold/bolder/lighter，其余档位映射至最近邻：
                 'ultralight': 'normal', 'light': 'normal',
                 'book': 'normal', 'demibold': 'bold',
                 'black': 'bold', 'ultrabold': 'bold',
                 # bold/bolder/lighter 为 Rust 直接接受值——直通（不映射）
                 }
        if s in table:
            return table[s]
        if s in ('normal', 'bold', 'bolder', 'lighter'):
            return s
        return fw
    return fw


def text(x, y, s, fontdict=None, **kwargs):
    """添加文本标注。

    Args:
        x, y: 文本位置 (数据坐标)
        s: 文本内容
        fontdict: 字体属性字典 (可选)
        ha: 水平对齐方式 ('left' 左对齐, 'center' 居中, 'right' 右对齐)，默认 'left'
        va: 垂直对齐方式 ('top' 顶部, 'center' 居中, 'bottom' 底部)，默认 'center'
        fontsize: 字体大小，默认 10（与 mpl font.size / Rust 侧一致）
        color: 文本颜色，默认 'black'
        rotation: 旋转角度，默认 0
        **kwargs: 支持 family, dx, dy, bbox 等参数

    中文用法示例：
        >>> plt.text(0.5, 0.5, "Hello")  # 在 (0.5, 0.5) 添加文本，默认左对齐、垂直居中
        >>> plt.text(0.5, 0.5, "Hello", ha='center')  # 水平居中对齐
        >>> plt.text(0.5, 0.5, "Hello", ha='right')  # 水平右对齐
        >>> plt.text(0.5, 0.5, "Hello", va='top')  # 垂直顶部对齐
        >>> plt.text(0.5, 0.5, "Hello", va='bottom')  # 垂直底部对齐
        >>> plt.text(0.5, 0.5, "Hello", ha='center', va='center', fontsize=14, color='red')  # 组合设置
    """
    fontsize = kwargs.get('fontsize', fontdict.get('fontsize') if fontdict else None)
    # size= 为 fontsize 的 mpl 别名（text-starwars/typography 系列实证
    # size="x-large"/"small"——字符串字号经 _resolve_fontsize 转数值）。
    if fontsize is None:
        fontsize = kwargs.get('size')
    fontsize = _resolve_fontsize(fontsize)
    # P0-7：color None 透传——Rust 侧解析（text.color override > 'black'）；
    # 优先级不变：kwargs > fontdict > Rust 默认解析
    color = kwargs.get('color')
    if color is None and fontdict:
        color = fontdict.get('color')
    c = kwargs.get('c', None)
    family = kwargs.get('family', None)
    ha = kwargs.get('ha', kwargs.get('horizontalalignment', 'left'))
    va = kwargs.get('va', kwargs.get('verticalalignment', 'center'))
    rotation = kwargs.get('rotation', None)
    dx = kwargs.get('dx', None)
    dy = kwargs.get('dy', None)
    bbox = kwargs.get('bbox', None)
    # 字体样式三参（2026-12-13——与 OO text/set_title 族统一；fontdict 同键
    # 消费，kwargs > fontdict 优先级不变）
    fontweight = kwargs.get('fontweight', fontdict.get('fontweight') if fontdict else None)
    fontstyle = kwargs.get('fontstyle', fontdict.get('fontstyle') if fontdict else None)
    variant = kwargs.get('variant', fontdict.get('variant') if fontdict else None)
    # 2026-12-30 P2.9：path_effects 透传（mpl patheffects 语义子集——
    # [withStroke(...), withShadow(...)] 字典列表或字符串简写；None = 无效果）
    path_effects = kwargs.pop('path_effects', None)
    if not isinstance(s, str):
        s = str(s)
    s = _render_mathtext(s)

    # family 处理：若用户显式指定了字体族名，解析为本地字体文件并注册到
    # plotters 的字体数据库，这样真正驱动文本渲染（而不是被忽略）。
    if family:
        try:
            import os
            from .utils._font_resolver import resolve_font_path
            path = resolve_font_path(family)
            if path is None and os.path.isfile(family):
                path = family  # 也允许直接传文件路径
            if path is not None:
                _rsplotlib.register_sans_serif_font(path)
        except Exception:
            # 字体注册失败不影响绘制（会回退到默认 sans-serif）
            pass

    return _rsplotlib.text(x, y, s, fontsize, color, c, family, ha, va, rotation, dx, dy, bbox, fontweight, fontstyle, variant, path_effects)


def axhline(y=0, xmin=None, xmax=None, **kwargs):
    """绘制水平参考线。

    Args:
        y: y 坐标位置
        xmin/xmax: axes fraction 跨距（rule-8 实证位置参形态——
            plt.axhline(y, xmin, xmax, ...)；kwargs 同键优先）
        color: 线颜色
        linestyle: 线型 ('-', '--', ':', '-.')
        linewidth: 线宽
        alpha: 线透明度 (2026-12-18——mpl **kwargs→Line2D alpha 子集)
    """
    # 位置参/kwargs 双通道归一（位置参为默认，kwargs 显式覆盖）
    _xmin = kwargs.pop('xmin', xmin)
    _xmax = kwargs.pop('xmax', xmax)
    return _rsplotlib.axhline(y, kwargs.get('color'), kwargs.get('linestyle'), kwargs.get('linewidth'),
                              _xmin, _xmax, kwargs.get('alpha'))


def axvline(x=0, ymin=None, ymax=None, **kwargs):
    """绘制垂直参考线。

    Args:
        x: x 坐标位置
        ymin/ymax: axes fraction 跨距（rule-8:35 实证位置参形态——
            plt.axvline(0, ymin, ymax, c="k", lw=3)；此前模块级仅收 x
            位置参致 "takes from 0 to 1 positional arguments but 3"。
            kwargs 同键优先）
        color: 线颜色
        linestyle: 线型
        linewidth: 线宽
        alpha: 线透明度 (2026-12-18——同 axhline 对称)
    """
    _ymin = kwargs.pop('ymin', ymin)
    _ymax = kwargs.pop('ymax', ymax)
    return _rsplotlib.axvline(x, kwargs.get('color'), kwargs.get('linestyle'), kwargs.get('linewidth'),
                              _ymin, _ymax, kwargs.get('alpha'))


def axhspan(ymin=None, ymax=None, **kwargs):
    """绘制水平区间填充 (在 y 方向高亮一个区间)。

    用法:
        plt.axhspan(0.0, 1.0, color='yellow', alpha=0.3)
        plt.axhspan(ymin=0.0, ymax=1.0, label='Range')

    Args:
        ymin: y 轴下限
        ymax: y 轴上限
        color: 填充颜色 (默认蓝灰色)
        alpha: 透明度 (0.0-1.0, 默认 0.3)
        label: 图例标签
        **kwargs: 其他关键字参数
    """
    ymin = ymin if ymin is not None else kwargs.get('ymin')
    ymax = ymax if ymax is not None else kwargs.get('ymax')
    return _rsplotlib.axhspan(ymin, ymax, kwargs.get('color'), kwargs.get('alpha', 0.3), kwargs.get('label'))


def axvspan(xmin=None, xmax=None, **kwargs):
    """绘制垂直区间填充 (在 x 方向高亮一个区间)。

    用法:
        plt.axvspan(0.0, 1.0, color='yellow', alpha=0.3)
        plt.axvspan(xmin=0.0, xmax=1.0, label='Range')

    Args:
        xmin: x 轴下限
        xmax: x 轴上限
        color: 填充颜色 (默认蓝灰色)
        alpha: 透明度 (0.0-1.0, 默认 0.3)
        label: 图例标签
        **kwargs: 其他关键字参数
    """
    xmin = xmin if xmin is not None else kwargs.get('xmin')
    xmax = xmax if xmax is not None else kwargs.get('xmax')
    return _rsplotlib.axvspan(xmin, xmax, kwargs.get('color'), kwargs.get('alpha', 0.3), kwargs.get('label'))


def axline(xy1, xy2=None, *, slope=None, **kwargs):
    """绘制无限长直线（mpl Axes.axline 语义）。

    两种定义方式（mpl "Exactly one of 'xy2' and 'slope' must be given"——
    两者必居其一，都缺/都传均 TypeError）：
        plt.axline((0, 0), (1, 1), color='red')   # 两点形式
        plt.axline((0, 0), slope=1, color='red')  # 一点 + 斜率形式

    直线无限长（图表空间延伸后裁剪到绘图区域；两点形式在对数/非线性
    尺度下同样"on the screen"为直线——变换后图表空间延伸，与 mpl
    "regardless of the x and y scales" 一致）。slope 仅线性尺度可用
    （非线性 → TypeError，mpl 一致：slope 在非线性尺度下无明确意义）；
    datalim 仅贡献用户给定点（slope 形式只贡献 xy1）。

    Args:
        xy1: 直线经过的点 (x1, y1)
        xy2: 第二点（与 slope 互斥）
        slope: 斜率（仅关键字；与 xy2 互斥；仅线性尺度）
        **kwargs: color/linestyle/linewidth
    """
    return _rsplotlib.axline(
        tuple(xy1),
        None if xy2 is None else tuple(xy2),
        slope,
        kwargs.get('color'), kwargs.get('linestyle'),
        kwargs.get('linewidth'),
    )


# annotate 默认字号：基准 12.0 随其余默认字号一并放大 DEFAULT_FONT_SCALE(=2.0) 倍。
# 与 axes.rs 中默认字号在调用点乘以 DEFAULT_FONT_SCALE 的约定保持一致。


def annotate(text, xy, xytext=None, fontsize=None, color=None, arrowprops=None, **kwargs) -> "AnnotationHandle":
    """在指定坐标添加文本标注, 可选带箭头。

    用法:
        plt.annotate('重要点', xy=(1, 2), xytext=(3, 4),
                     arrowprops=dict(arrowstyle='->'))

    Args:
        text: 标注文本内容
        xy: 被标注点的坐标 (数据坐标)
        xytext: 文本放置位置 (数据坐标)。默认与 xy 相同
        fontsize: 字体大小 (默认 None — Rust 侧 font.size 消费（回退 10.0
            ——第十五批 D3 同款——旧 24.0 放大为离群修正）)
        color: 文本颜色 (默认 None — Rust 侧 text.color 消费，回退 'black')
        arrowprops: 箭头属性字典。None 表示不画箭头; 提供 (哪怕空 dict) 则从
            xytext 绘制箭头指向 xy。支持简单箭头 (width/headwidth/headlength/
            shrink) 与花式箭头 (arrowstyle/connectionstyle/mutation_scale/
            shrinkA/shrinkB 等)。
        **kwargs: 其他关键字参数 (如 xycoords/textcoords/ha/family)，转发给 Axes.annotate

    Returns:
        Annotation 句柄 (mpl 返回 Annotation 艺术家——第八批修复: 此前恒返
        figure): get/set_text·color·fontsize·ha·family·position·xy·visible +
        remove 可链式；set_arrowprops/va/annotation_clip 未接线 (记录)。
    """
    text = _render_mathtext(text)
    ax = _get_axes()
    if ax is not None and hasattr(ax, 'annotate'):
        # 第八批：返回 Annotation 句柄（mpl plt.annotate 返回 Annotation——
        # 此前恒返 _get_figure()）。
        return ax.annotate(text, xy, xytext, fontsize, color, arrowprops, **kwargs)
    fig, ax = _rsplotlib.subplots()
    return ax.annotate(text, xy, xytext, fontsize, color, arrowprops, **kwargs)


def _segment_endpoint(obj):
    """hlines/vlines 线段端点参数透传：数组型转 list（与 y 路径一致），
    标量原样（Rust 侧 parse_seg_endpoints 解析标量/序列 + 广播校验）。"""
    if isinstance(obj, (list, tuple)) or hasattr(obj, 'tolist'):
        return _to_list(obj)
    return obj


def _hlines_style_kwargs(kwargs):
    """提取 hlines/vlines 样式 kwargs：mpl 规范名为复数 colors/linestyles
    （同时兼容本库历史单数 color/linestyle；两者并存时 mpl 规范名优先，
    与 _map_aliases 显式名优先模式一致）。其余 kwargs 维持既有吸收行为
    （label 等 LineCollection 属性尚未接线）。"""
    if 'colors' in kwargs:
        color = kwargs.pop('colors')
        kwargs.pop('color', None)
    else:
        color = kwargs.pop('color', None)
    if 'linestyles' in kwargs:
        linestyle = kwargs.pop('linestyles')
        kwargs.pop('linestyle', None)
    else:
        linestyle = kwargs.pop('linestyle', None)
    linewidth = kwargs.pop('linewidth', None)
    return color, linestyle, linewidth


def hlines(y, xmin=None, xmax=None, **kwargs):
    """在指定 y 位置绘制多条水平线段（mpl Axes.hlines 语义）。

    每个 y 绘制一条从 xmin 到 xmax 的线段（数据坐标）；支持标量或序列
    （序列长度须为 len(y) 或 1 以广播，否则 ValueError——rsarray 广播
    语义）。未指定时按 mpl 经典默认 xmin=0、xmax=1。线段端点参与
    autoscale（mpl LineCollection datalim 语义）。axhline/axvline 仍为
    全幅参考线（其 axes-fraction 参数 xmin/xmax/ymin/ymax 尚未接线）。

    Args:
        y: 单个 y 值 或 多个 y 值的列表
        xmin: 线段起始 x（默认 0）
        xmax: 线段结束 x（默认 1）
        **kwargs: color/colors、linestyle/linestyles、linewidth

    Returns:
        与其它 pyplot 绘图函数一致（Figure；mpl 返回 LineCollection——
        偏差记录于 docs/API_GAP_ANALYSIS.md）。
    """
    color, linestyle, linewidth = _hlines_style_kwargs(kwargs)
    y_arr = _to_list(y) if isinstance(y, (list, tuple)) or hasattr(y, 'tolist') else [y]
    xmin_arr = _segment_endpoint(xmin)
    xmax_arr = _segment_endpoint(xmax)
    ax = _get_axes()
    if ax is not None and hasattr(ax, 'hlines'):
        ax.hlines(y_arr, xmin_arr, xmax_arr, color, linestyle, linewidth)
        return _get_figure()
    return _rsplotlib.hlines(y_arr, xmin_arr, xmax_arr, color, linestyle, linewidth)


def vlines(x, ymin=None, ymax=None, **kwargs):
    """在指定 x 位置绘制多条垂直线段（mpl Axes.vlines 语义）。

    每个 x 绘制一条从 ymin 到 ymax 的线段（数据坐标）；支持标量或序列
    （广播规则同 hlines）。未指定时按 mpl 经典默认 ymin=0、ymax=1。

    Args:
        x: 单个 x 值 或 多个 x 值的列表
        ymin: 线段起始 y（默认 0）
        ymax: 线段结束 y（默认 1）
        **kwargs: color/colors、linestyle/linestyles、linewidth

    Returns:
        与 hlines 一致（Figure；mpl 返回 LineCollection）。
    """
    color, linestyle, linewidth = _hlines_style_kwargs(kwargs)
    x_arr = _to_list(x) if isinstance(x, (list, tuple)) or hasattr(x, 'tolist') else [x]
    ymin_arr = _segment_endpoint(ymin)
    ymax_arr = _segment_endpoint(ymax)
    ax = _get_axes()
    if ax is not None and hasattr(ax, 'vlines'):
        ax.vlines(x_arr, ymin_arr, ymax_arr, color, linestyle, linewidth)
        return _get_figure()
    return _rsplotlib.vlines(x_arr, ymin_arr, ymax_arr, color, linestyle, linewidth)


# ==================== 配置函数 ====================

def _font_props(fontdict, kwargs):
    """从 fontdict 与关键字参数中提取字体属性 (family, size, color)。

    matplotlib 语义：关键字参数优先于 fontdict；family 支持 family/fontfamily/fontname
    别名，size 支持 size/fontsize，color 支持 color/c。返回 (family, size, color)，
    其中 size 已转为 float 或 None。
    """
    fd = fontdict or {}

    def _pick(*keys):
        for k in keys:
            if kwargs.get(k) is not None:
                return kwargs[k]
        for k in keys:
            if fd.get(k) is not None:
                return fd[k]
        return None

    family = _pick('family', 'fontfamily', 'fontname')
    size = _pick('size', 'fontsize')
    color = _pick('color', 'c')
    size = float(size) if size is not None else None
    return family, size, color


def xlabel(text, fontdict=None, loc=None, **kwargs):
    """设置 x 轴标签文本，并可通过 fontdict / 关键字参数自定义字体属性。

    支持的字体属性 (fontdict 的键或直接关键字参数, 关键字参数优先):
        family / fontfamily / fontname: 字体族名 (如 'Courier'、'STHeiti Light' 等)
        size / fontsize: 字号 (points)
        color: 文本颜色 (如 'r'、'#ff0000'、'SeaGreen')

    loc: 标签水平位置，可选 'left'、'center'、'right'，默认 'center'。

    用法:
        plt.xlabel("x - label")
        plt.xlabel("x 轴", fontdict={"family": "STHeiti Light", "size": 16, "color": "b"})
        plt.xlabel("x 轴", loc="left")
    """
    family, size, color = _font_props(fontdict, kwargs)
    return _rsplotlib.xlabel(_render_mathtext(text), color, size, family, loc)


def ylabel(text, fontdict=None, loc=None, **kwargs):
    """设置 y 轴标签文本，并可通过 fontdict / 关键字参数自定义字体属性。

    支持的字体属性同 xlabel（family / size / color，关键字参数优先于 fontdict）。

    loc: 标签垂直位置，可选 'bottom'、'center'、'top'，默认 'center'。

    用法:
        plt.ylabel("y - label")
        plt.ylabel("y 轴", fontdict={"family": "STHeiti Light", "size": 16, "color": "g"})
        plt.ylabel("y 轴", loc="top")
    """
    family, size, color = _font_props(fontdict, kwargs)
    return _rsplotlib.ylabel(_render_mathtext(text), color, size, family, loc)


def title(label, fontdict=None, loc=None, **kwargs):
    """设置图表标题文本，并可通过 fontdict / 关键字参数自定义字体属性。

    支持的字体属性 (fontdict 的键或直接关键字参数, 关键字参数优先):
        family / fontfamily / fontname: 字体族名 (如 'Courier'、'Times New Roman'、
            'SimHei' 等)
        size / fontsize: 字号 (points)
        color: 文本颜色 (如 'r'、'#ff0000'、'SeaGreen')

    loc: 标题水平位置，可选 'left'、'center'、'right'，默认 'center'。
    pad: 标题与数据区顶部的间距（points，默认 5.0）。
    y: 标题 y 位置（axes fraction——第十批；默认 None = 轴顶现状）。

    用法:
        plt.title("标题")
        plt.title("标题", fontdict={"family": "Courier", "size": 18, "color": "red"})
        plt.title("标题", fontsize=18, color='b')
        plt.title("标题", loc="left")
        plt.title("第一行\n第二行", pad=0.02)
    """
    family, size, color = _font_props(fontdict, kwargs)
    fd = fontdict or {}
    pad = kwargs.get('pad') or fd.get('pad')
    try:
        pad = None if pad is None else float(pad)
    except (TypeError, ValueError):
        pad = None
    # 第十批：y 转发（mpl plt.title y——axes fraction——此前 kwargs 静默吞）。
    y = kwargs.get('y')
    try:
        y = None if y is None else float(y)
    except (TypeError, ValueError):
        y = None
    return _rsplotlib.title(_render_mathtext(label), color, size, family, loc, pad, y)


def suptitle(t, pad=5.0, **kwargs):
    """设置整个图形的总标题（居中显示在所有子图上方）。

    Args:
        t: 标题文本
        pad: 标题与最上面子图之间的间距（默认5.0）
        fontweight/fontstyle/variant: mpl 字体样式 kwargs（2026-12-13 接线——
           校验后存储；渲染按 normal 字体槽——无 bold/italic 变体，既有子集）
        **kwargs: 其余未支持键显式告警忽略

    用法:
        plt.suptitle("总标题")
        plt.suptitle("总标题", pad=10.0)
        plt.suptitle("总标题", fontweight='bold')
    """
    # suptitle 扩参吸收（polar-patterns.py:101 实证 family="Roboto",
    # weight="bold", size="xx-large"——Rust suptitle 仅收 fontweight 等三参，
    # family/size/weight 别名致 TypeError）。family/size 子集记录（渲染端
    # 无字体族通道——执行不崩即目标）；weight→fontweight 归一。
    fontweight = kwargs.pop('fontweight', None)
    fontstyle = kwargs.pop('fontstyle', None)
    variant = kwargs.pop('variant', None)
    _weight_alias = kwargs.pop('weight', None)
    if _weight_alias is not None and fontweight is None:
        fontweight = _normalize_fontweight(_weight_alias)
    _family = kwargs.pop('family', None)      # 子集记录
    _size = kwargs.pop('size', kwargs.pop('fontsize', None))  # 子集记录
    _ha = kwargs.pop('ha', kwargs.pop('horizontalalignment', None))
    _va = kwargs.pop('va', kwargs.pop('verticalalignment', None))
    _x = kwargs.pop('x', None)
    _y = kwargs.pop('y', None)
    if kwargs:
        warnings.warn(
            f"suptitle: unsupported keyword arguments {sorted(kwargs)} ignored",
            stacklevel=2,
        )
    return _rsplotlib.gcf().suptitle(
        _render_mathtext(str(t)), pad,
        fontweight=fontweight, fontstyle=fontstyle, variant=variant)


class _XkcdContext:
    """plt.xkcd() 兼容子集（rule-9.py:8 实证）。

    mpl xkcd 上下文切换手绘风格字体/线型。rsplotytest 无手绘渲染通道——
    子集：记录激活状态（rcParams 快照/恢复），渲染端不变。进入/退出对称
    no-op 语义，保证脚本构造期不崩。
    """

    _active = False

    def __init__(self, rc=None):
        self._rc = rc
        self._saved = None

    def __enter__(self):
        type(self)._active = True
        return self

    def __exit__(self, *exc):
        type(self)._active = False
        return False


def xkcd(rc=None):
    """plt.xkcd：手绘风格上下文（子集——激活状态记录，渲染不变）。"""
    return _XkcdContext(rc)


def grid(visible=True, **kwargs):
    """显示或隐藏网格线。

    Args:
        visible: 是否显示 (默认 True)
        color/c: 线颜色
        linestyle/ls: 线型
        linewidth/lw: 线宽
        axis: 坐标轴 ('x', 'y', 或 'both')
    """
    c = kwargs.get('color') or kwargs.get('c')
    ls = kwargs.get('linestyle') or kwargs.get('ls')
    lw = kwargs.get('linewidth') or kwargs.get('lw')
    axis = kwargs.get('axis')
    # 第十批：which（'major' 默认 / 'minor' / 'both'——minor/both → minor
    # 网格启用）。
    which = kwargs.get('which')
    return _rsplotlib.grid(visible, c, ls, lw, axis, which)


_LOC_MAP = {
    0: 'best',
    1: 'upper right',
    2: 'upper left',
    3: 'lower left',
    4: 'lower right',
    5: 'right',
    6: 'center left',
    7: 'center right',
    8: 'lower center',
    9: 'upper center',
    10: 'center',
}


class _LegendStub:
    """mpl Legend 句柄兼容子集（elegant-scatter.py:62-66 实证）。

    Rust legend/set_legend_entries 返回 None（PyResult<()>——axes.rs:4932
    实证），但 rs_test 脚本消费图例句柄：get_children()[0].align = "left"、
    get_title().set_fontweight("medium")、ax.add_artist(legend)。此处返回
    轻量 stub：get_children 返回单元素列表（元素带 align 可写属性）、
    get_title 返回带 set_fontweight/set_text 的标题句柄（title= 传入时
    携带文本）。add_artist 对 None/未知 artist 安全（hasattr 检查——
    Axes.add_artist 补丁实证），stub 实例直接忽略。
    """

    def __init__(self, title=None, entries=None, loc='best'):
        self._title_text = title
        self._entries = entries or []
        self.loc = loc

    def get_children(self):
        return [_LegendChildStub()]

    def get_title(self):
        return _LegendTitleStub(self._title_text)

    def set_visible(self, visible):
        return None

    def get_visible(self):
        return True

    def remove(self):
        return None


class _LegendChildStub:
    """get_children()[0] 返回的子句柄：align 等属性可写。"""

    def __init__(self):
        self.align = 'center'
        self.pad = 0.0

    def set_align(self, a):
        self.align = a

    def get_align(self):
        return self.align

    def set_text(self, t):
        self._text = t

    def get_text(self):
        return getattr(self, '_text', '')

    def get_color(self):
        return 'black'


class _LegendTitleStub:
    """get_title() 返回的标题句柄：set_fontweight/set_text/set_fontsize。"""

    def __init__(self, text=None):
        self._text = text

    def set_fontweight(self, w):
        return None

    def get_fontweight(self):
        return 'normal'

    def set_fontsize(self, s):
        return None

    def set_text(self, t):
        self._text = t

    def get_text(self):
        return self._text

    def set_visible(self, v):
        return None

    def get_visible(self):
        return self._text is not None


def _legend_stub_factory(title=None, entries=None, loc='best'):
    """构造 legend stub（模块级 legend 与 Axes.legend 补丁共用）。"""
    return _LegendStub(title=title, entries=entries, loc=loc)


def legend(*args, **kwargs):
    """显示图例 (需要 plot 时设置 label 参数)。

    Args:
        *args: matplotlib 兼容位置形式——legend(handles, labels)、legend(handles)、
               legend(labels) 或 legend(loc)
        handles: 显式图例句柄（如 plot 返回的对象）；与 labels 联用时构建显式
                 图例条目，替代自动收集
        labels: 图例文本列表
        loc: 图例位置 ('best', 'upper right', 'upper left', 'lower left',
              'lower right', 'upper center', 'lower center',
              'center left', 'center right', 'center')，也支持整数 0-10
        facecolor: 图例框背景色 (颜色名或 '#RRGGBB')，默认沿用半透明白底
        framealpha: 图例框背景不透明度 (0-1)，默认 0.8
        edgecolor: 图例框边框色，默认浅灰
        fontsize: 图例文字字号 (point)，默认 11.0
        ncol: 图例列数，默认根据位置和空间自动判定（上部/下部居中位置自动启用多列）
        frameon: 是否绘制图例框（背景 + 边框），默认 True
        shadow: 是否绘制图例阴影，默认 False
        title: 图例标题文本，默认 None
        title_fontsize: 图例标题字号 (point)
        labelcolor: 图例标签文字颜色（如 'white'、'#RRGGBB'），默认黑色
        borderpad: 图例框内边距（字号单位），默认 0.4
        labelspacing: 标签行间距（字号单位），默认 0.5
        handlelength: 句柄长度（字号单位），默认 2.0
        handletextpad: 句柄与文本间距（字号单位），默认 0.8
        columnspacing: 列间距（字号单位），默认 2.0

    中文用法示例：
        >>> plt.plot([1, 2, 3], label="线条A")
        >>> plt.plot([3, 2, 1], label="线条B")
        >>> plt.legend()  # 默认 best 位置
        >>> plt.legend(loc='upper right')  # 右上角
        >>> plt.legend(loc='upper right', frameon=False)  # 无边框
        >>> plt.legend(shadow=True)  # 带阴影
        >>> plt.legend(title="图例标题", title_fontsize=13)  # 带标题
        >>> plt.legend(labelcolor='white', facecolor='black')  # 暗色主题
        >>> plt.legend(ncol=2, columnspacing=1.5)  # 两列，缩小列间距
    """
    handles = kwargs.pop('handles', None)
    labels = kwargs.pop('labels', None)
    loc = kwargs.pop('loc', 'best')
    # matplotlib 兼容位置形式（与 Axes.legend 补丁层同一套判定逻辑）
    if len(args) == 2:
        handles, labels = args[0], args[1]
    elif len(args) == 1:
        arg0 = args[0]
        if isinstance(arg0, (str, int)):
            loc = arg0
        else:
            try:
                seq = list(arg0)
            except TypeError:
                seq = [arg0]
            if seq and all(hasattr(item, 'get_color') for item in seq):
                handles = arg0
            else:
                labels = arg0
    if handles is not None and labels is None:
        # mpl 兼容：仅给 handles 时使用默认标签
        try:
            labels = [f"handle_{i}" for i in range(len(handles))]
        except TypeError:
            labels = None
    if isinstance(loc, int):
        loc = _LOC_MAP.get(loc, 'best')
    if not isinstance(loc, str):
        loc = 'best'
    facecolor, framealpha, edgecolor, fontsize = _legend_frame_kwargs(kwargs)
    ncol = kwargs.get('ncol')
    frameon = kwargs.get('frameon')
    shadow = kwargs.get('shadow')
    title = kwargs.get('title')
    title_fontsize = kwargs.get('title_fontsize')
    labelcolor = kwargs.get('labelcolor')
    borderpad = kwargs.get('borderpad')
    labelspacing = kwargs.get('labelspacing')
    handlelength = kwargs.get('handlelength')
    handletextpad = kwargs.get('handletextpad')
    columnspacing = kwargs.get('columnspacing')
    if handles is not None and labels is not None:
        # 显式 handles+labels：上提 Axes.legend 补丁层逻辑到模块级（quick win 2，2026-12-05）
        ax = _get_axes()
        if ax is None:
            raise RuntimeError("No axes on this figure — call plot/subplots first")
        entries = []
        for h, lbl in zip(handles, _to_list(labels)):
            getc = getattr(h, 'get_color', None)
            color = getc() if getc is not None else None
            getls = getattr(h, 'get_linestyle', None)
            ls = getls() if getls is not None else None
            getlw = getattr(h, 'get_linewidth', None)
            lw = getlw() if getlw is not None else None
            getm = getattr(h, 'get_marker', None)
            marker = getm() if getm is not None else None
            color = color if isinstance(color, str) else 'C0'
            ls = ls if (isinstance(ls, str) and ls.strip()) else '-'
            lw = 1.5 if lw is None else float(lw)
            if not (isinstance(marker, str) and marker.strip() not in ('', 'none')):
                marker = None
            entries.append((_render_mathtext(str(lbl)), color, ls, marker, lw, 1.0))
        # 关键字传参匹配 Rust set_legend_entries 签名（含 ncol——handles 路径
        # 列布局与 legend 常规路径共用 draw_legend 渲染端）
        ax.set_legend_entries(
            entries, loc=loc, facecolor=facecolor, framealpha=framealpha,
            edgecolor=edgecolor, fontsize=fontsize, frameon=frameon, shadow=shadow,
            title=title, title_fontsize=title_fontsize, labelcolor=labelcolor,
            borderpad=borderpad, labelspacing=labelspacing,
            handlelength=handlelength, handletextpad=handletextpad,
            columnspacing=columnspacing, ncol=ncol)
        # Rust 返回 None——补 Legend stub（elegant-scatter 句柄消费实证）
        return _legend_stub_factory(title=title, entries=entries, loc=loc)
    _rsplotlib.legend(loc, facecolor, framealpha, edgecolor, fontsize, ncol,
                     frameon, shadow, title, title_fontsize, labelcolor,
                     borderpad, labelspacing, handlelength, handletextpad,
                     columnspacing)
    return _legend_stub_factory(title=title, loc=loc)


def _legend_frame_kwargs(kwargs):
    """从 kwargs 提取并规范化图例框样式 (facecolor, framealpha, edgecolor, fontsize)。

    非字符串颜色一律忽略 (置 None)，交由后端使用默认值。
    """
    facecolor = kwargs.get('facecolor')
    edgecolor = kwargs.get('edgecolor')
    framealpha = kwargs.get('framealpha')
    fontsize = kwargs.get('fontsize')
    if not isinstance(facecolor, str):
        facecolor = None
    if not isinstance(edgecolor, str):
        edgecolor = None
    try:
        framealpha = None if framealpha is None else float(framealpha)
    except (TypeError, ValueError):
        framealpha = None
    try:
        fontsize = None if fontsize is None else float(fontsize)
    except (TypeError, ValueError):
        fontsize = None
    return facecolor, framealpha, edgecolor, fontsize


def xlim(left=None, right=None, **kwargs):
    """设置 x 轴显示范围。

    Args:
        left: x 轴最小值
        right: x 轴最大值
    """
    return _rsplotlib.xlim(left, right)


def ylim(bottom=None, top=None, **kwargs):
    """设置 y 轴显示范围。

    Args:
        bottom: y 轴最小值
        top: y 轴最大值
    """
    return _rsplotlib.ylim(bottom, top)


def xticks(ticks=None, labels=None, rotation=None, labelpad=None, **kwargs):
    """设置 x 轴刻度。

    Args:
        ticks: 刻度位置列表（可选）
        labels: 刻度标签列表（可选）
        rotation: 刻度标签旋转角度（默认：0，不旋转）
        labelpad: 刻度标签与坐标轴的距离（默认：None，自动计算）

    中文用法示例：
        >>> plt.xticks([0, 1, 2], ["一月", "二月", "三月"])  # 设置刻度位置和标签
        >>> plt.xticks(rotation=45)  # 旋转 x 轴刻度标签 45 度
        >>> plt.xticks(labelpad=10)  # 设置刻度标签与轴的距离为 10 像素
        >>> plt.xticks([0, 1, 2], ["一月", "二月", "三月"], rotation=45, labelpad=10)  # 同时设置所有参数
    """
    ticks = _to_list(ticks)
    return _rsplotlib.xticks(ticks, labels, rotation, labelpad)


def yticks(ticks=None, labels=None, rotation=None, labelpad=None, **kwargs):
    """设置 y 轴刻度。

    Args:
        ticks: 刻度位置列表（可选）
        labels: 刻度标签列表（可选）
        rotation: 刻度标签旋转角度（默认：0，不旋转）
        labelpad: 刻度标签与坐标轴的距离（默认：None，自动计算）

    中文用法示例：
        >>> plt.yticks([0, 1, 2], ["低", "中", "高"])  # 设置刻度位置和标签
        >>> plt.yticks(rotation=45)  # 旋转 y 轴刻度标签 45 度
        >>> plt.yticks(labelpad=10)  # 设置刻度标签与轴的距离为 10 像素
        >>> plt.yticks([0, 1, 2], ["低", "中", "高"], rotation=45, labelpad=10)  # 同时设置所有参数
    """
    ticks = _to_list(ticks)
    return _rsplotlib.yticks(ticks, labels, rotation, labelpad)


def tick_params(axis='both', which='major', labelsize=None, rotation=None, labelpad=None,
                color=None, labelcolor=None, bottom=None, top=None, left=None, right=None,
                labelbottom=None, labeltop=None, labelleft=None, labelright=None, **kwargs):
    """精细控制刻度线与刻度标签的显示（当前子图）。

    与 `xticks`/`yticks` 相比，`tick_params` 专注于"刻度线/刻度标签"的样式与可见性，
    不会改变刻度位置或标签文本，适合单独调整字号、颜色、是否显示等场景。

    Args:
        axis: 作用的轴，可选 'x'、'y' 或 'both'（默认 'both'）。
        which: 操作主刻度 ('major'，默认) 还是次刻度 ('minor')。
        labelsize: 刻度标签字体大小（覆盖全局默认）。
        rotation: 刻度标签旋转角度（度）。
        labelpad: 刻度标签与坐标轴的距离（像素）。
        color: 刻度线颜色。
        labelcolor: 刻度标签颜色。
        bottom, top, left, right: 刻度线是否显示 (True/False)。
        labelbottom, labeltop, labelleft, labelright: 刻度标签是否显示 (True/False)。

    中文用法示例：
        >>> plt.plot([1, 2, 3, 4], [1, 4, 9, 16])
        >>> plt.tick_params(axis='both', which='major', labelsize=14)  # 同时设置 x/y 主刻度标签字号
        >>> plt.tick_params(axis='x', labelsize=12, rotation=45)  # 仅调整 x 轴：字号 12、旋转 45°
        >>> plt.tick_params(axis='y', which='major', color='red', labelcolor='blue')  # y 轴刻度线红、标签蓝
        >>> plt.tick_params(bottom=False, labelbottom=False)  # 隐藏 x 轴刻度线和标签
    """
    ax = _get_axes()
    if ax is None:
        return None
    return ax.tick_params(
        axis=axis, which=which, labelsize=labelsize, rotation=rotation, labelpad=labelpad,
        color=color, labelcolor=labelcolor,
        bottom=bottom, top=top, left=left, right=right,
        labelbottom=labelbottom, labeltop=labeltop, labelleft=labelleft, labelright=labelright,
    )


def xscale(scale, **kwargs):
    """设置 x 轴刻度类型 ('linear'/'log'/'symlog')。

    symlog 附加参数（mpl pyplot.xscale(value, **kwargs) 直通）：
        linthresh: 线性区半宽（默认 2，mpl SymmetricalLogScale）
        base: 对数底数（默认 10，须 >1）
        linscale: 线性区拉伸系数（默认 1）
    """
    return _rsplotlib.xscale(scale, **kwargs)


def yscale(scale, **kwargs):
    """设置 y 轴刻度类型（参数同 xscale）。"""
    return _rsplotlib.yscale(scale, **kwargs)


def margins(*margins, x=None, y=None, tight=None):
    """设置或查询自动缩放边距（作用于当前 Axes；mpl margins 完整兼容语义，#18）。

    - 无参数：返回 (xmargin, ymargin)，不修改任何值（getter 模式，mpl 一致）
    - 单个位置参数：同时设置 x/y 两轴；两个位置参数：依次设置 x/y
    - 关键字 x=/y=：设置单轴；位置与关键字混用抛 TypeError（mpl 一致）
    - margin 必须 > -0.5，否则 ValueError（mpl 一致）；负值向内收缩（zoom in）
    - tight 参数仅接受不生效（rsplotlib 自动缩放为边距占比惰性计算，
      无刻度对齐 padding 机制）

    默认边距：x=0.05、y=0.05（与 mpl rcParams axes.xmargin/ymargin 一致；
    #18 将 y 轴既有的 0.10 不对称对齐到 mpl——用户 2026-12-05 决策）。
    显式 set_xlim/set_ylim 优先，不受边距影响。
    另可用轴方法：ax.margins(...)（Axes 方法，同语义）。
    """
    return _rsplotlib.margins(*margins, x=x, y=y, tight=tight)


def box(on=None):
    """设置坐标轴边框。"""
    return _rsplotlib.box_(on)


def minorticks_on():
    """显示次要刻度。"""
    return _rsplotlib.minorticks_on()


def minorticks_off():
    """隐藏次要刻度。"""
    return _rsplotlib.minorticks_off()


# ==================== 子图与布局 ====================

class _AxesArray:
    """轻量 Axes 网格容器，模拟 rsarray 数组的常用索引方式。

    使 plt.subplots 的返回值支持 axs[i, j] 元组索引、axs[i] 行/元素索引、
    迭代、.flat / .flatten() / .ravel()，且不依赖任何第三方数组库。

    内部以行主序扁平 list 保存 Axes；shape 为 (n,) 表示一维、(nrows, ncols)
    表示二维。
    """
    __slots__ = ('_data', 'shape')

    def __init__(self, data, shape):
        self._data = list(data)
        self.shape = shape

    @property
    def ndim(self):
        return len(self.shape)

    @property
    def size(self):
        return len(self._data)

    @property
    def flat(self):
        """按行主序遍历所有 Axes 的迭代器。"""
        return iter(self._data)

    def flatten(self):
        """返回按行主序排列的一维 list。"""
        return list(self._data)

    ravel = flatten

    def __len__(self):
        return self.shape[0]

    def __iter__(self):
        # 一维：逐个产出 Axes；二维：逐行产出子 _AxesArray（与 rsarray 一致）。
        if self.ndim == 1:
            return iter(self._data)
        ncols = self.shape[1]
        return (
            _AxesArray(self._data[r * ncols:(r + 1) * ncols], (ncols,))
            for r in range(self.shape[0])
        )

    def __getitem__(self, key):
        if isinstance(key, tuple):
            if self.ndim != 2 or len(key) != 2:
                raise IndexError('二维索引仅适用于二维 Axes 数组')
            nrows, ncols = self.shape
            r, c = key
            
            # 处理行索引
            if isinstance(r, slice):
                row_indices = range(nrows)[r]
            else:
                r = r % nrows
                row_indices = [r]
            
            # 处理列索引
            if isinstance(c, slice):
                col_indices = range(ncols)[c]
            else:
                c = c % ncols
                col_indices = [c]
            
            # 收集所有匹配的 Axes
            result = []
            for r_idx in row_indices:
                for c_idx in col_indices:
                    result.append(self._data[r_idx * ncols + c_idx])
            
            # 根据结果形状返回
            if len(row_indices) == 1 and len(col_indices) == 1:
                return result[0]
            elif len(row_indices) == 1:
                return _AxesArray(result, (len(col_indices),))
            elif len(col_indices) == 1:
                return _AxesArray(result, (len(row_indices),))
            else:
                return _AxesArray(result, (len(row_indices), len(col_indices)))
        
        if self.ndim == 1:
            if isinstance(key, slice):
                indices = range(self.shape[0])[key]
                result = [self._data[i] for i in indices]
                return _AxesArray(result, (len(result),))
            return self._data[key]
        
        # 二维单整数索引返回对应行（子 _AxesArray）。
        nrows, ncols = self.shape
        if isinstance(key, slice):
            row_indices = range(nrows)[key]
            result = []
            for r_idx in row_indices:
                result.extend(self._data[r_idx * ncols:(r_idx + 1) * ncols])
            return _AxesArray(result, (len(row_indices), ncols))
        
        if key < 0:
            key += nrows
        return _AxesArray(self._data[key * ncols:(key + 1) * ncols], (ncols,))

    def __repr__(self):
        return f'AxesArray(shape={self.shape})'


def _apply_layout(fig, kwargs):
    """把 matplotlib 的 layout 关键字转成后端智能均匀边距开关。

    layout='constrained'/'tight'/'compressed'（或已弃用的 constrained_layout=True /
    tight_layout=True）时，启用 constrained 智能布局：渲染时按各边装饰范围反解四周
    边距，使图四周留白均匀、适中（保持 figsize 不变）。其余取值不启用。
    """
    setter = getattr(fig, 'set_constrained_layout', None)
    if setter is None:
        return
    layout = kwargs.get('layout')
    if isinstance(layout, str) and layout.lower() in ('constrained', 'tight', 'compressed'):
        setter(True)
    elif kwargs.get('constrained_layout') or kwargs.get('tight_layout'):
        setter(True)


def subplots(nrows=1, ncols=1, figsize=None, dpi=None, squeeze=True, **kwargs) -> "tuple[Figure, Axes] | tuple[Figure, list]":
    """创建子图网格 (Figure + Axes)。

    用法:
        fig, ax = plt.subplots()                    # 单图 (1x1)
        fig, axes = plt.subplots(2, 2)             # 2x2 网格
        fig, axes = plt.subplots(1, 2, figsize=(10, 5))  # 自定义尺寸
        fig, ax = plt.subplots(subplot_kw={'projection': 'polar'})  # 极坐标

    Args:
        nrows: 子图行数 (默认 1)
        ncols: 子图列数 (默认 1)
        figsize: 图的尺寸 (width, height), 单位英寸
        dpi: 分辨率 (每英寸点数)
        squeeze: 是否压缩返回的 Axes 数组维度 (默认 True), 与 matplotlib 一致
        **kwargs: 其他关键字参数，包括 subplot_kw 用于传递子图参数如 projection

    Returns:
        与 matplotlib 一致的返回值 (squeeze=True 时):
        - 1x1: (Figure, Axes)
        - 1xN 或 Nx1: (Figure, 一维 ndarray[Axes])
        - MxN: (Figure, 二维 ndarray[Axes]), 支持 axs[i, j] 索引
    """
    gridspec_kw = kwargs.get('gridspec_kw') or {}
    subplot_kw = kwargs.get('subplot_kw') or {}
    width_ratios = kwargs.get('width_ratios')
    if width_ratios is None:
        width_ratios = gridspec_kw.get('width_ratios')
    height_ratios = kwargs.get('height_ratios')
    if height_ratios is None:
        height_ratios = gridspec_kw.get('height_ratios')
    width_ratios = _to_list(width_ratios) if width_ratios is not None else None
    height_ratios = _to_list(height_ratios) if height_ratios is not None else None

    layout = kwargs.get('layout')
    projection = subplot_kw.get('projection')
    result = _rsplotlib.subplots(nrows, ncols, figsize, dpi, width_ratios, height_ratios, layout, projection)
    fig = result[0]

    # gridspec_kw={'wspace':.., 'hspace':..} 与 matplotlib 一致地控制子图间距，
    # 复用 subplots_adjust 的存储路径（在渲染阶段覆盖默认/启发式间距）。
    if gridspec_kw:
        ws = gridspec_kw.get('wspace')
        hs = gridspec_kw.get('hspace')
        if ws is not None or hs is not None:
            fig.subplots_adjust(wspace=ws, hspace=hs)

    if nrows == 1 and ncols == 1:
        single = result[1]
        if squeeze:
            return fig, single
        flat = [single]
    else:
        flat = list(result[1])

    # 依 matplotlib 的 squeeze 规则确定返回形状：单行 / 单列压成一维，其余保持二维。
    # 用模块自带的 _AxesArray 提供 axs[i, j] 索引，不依赖任何第三方数组库。
    if squeeze and nrows == 1:
        return fig, _AxesArray(flat, (ncols,))
    if squeeze and ncols == 1:
        return fig, _AxesArray(flat, (nrows,))
    return fig, _AxesArray(flat, (nrows, ncols))


def polar(*args, **kwargs):
    """极坐标绘图：兼容 matplotlib.pyplot.polar。

    创建极坐标子图（projection='polar'）并在其上绘图，支持 fmt 格式串。

    用法:
        plt.polar(theta, r)
        plt.polar(theta, r, 'o--')
        plt.polar(theta, r, label='response')

    Returns:
        None（与 matplotlib 一致；图可用 plt.gcf() 获取）。
    """
    subplots(subplot_kw={'projection': 'polar'})
    plot(*args, **kwargs)
    return None


def _mosaic_track_edges(n, ratios, space):
    """把 [0,1] 分成 n 条轨道，相邻轨道间留 `space` 比例间隙。

    返回长度 n 的 [(start, size), ...]（沿正方向）。`ratios` 为各轨道相对尺寸
    (None 视为等分)；`space` 为间隙占「平均轨道尺寸」的比例，与 matplotlib 的
    wspace/hspace 语义一致 (等分时退化为后端 grid_position 的公式)。
    """
    if n <= 0:
        return []
    if ratios is None:
        ratios = [1.0] * n
    ratios = [float(r) for r in ratios]
    if len(ratios) != n:
        raise ValueError(f"ratios 长度 {len(ratios)} 与轨道数 {n} 不符")
    total_r = sum(ratios)
    if total_r <= 0:
        raise ValueError("ratios 之和必须为正")
    gap_r = space * (total_r / n)           # 间隙的 ratio 单位
    unit = 1.0 / (total_r + (n - 1) * gap_r)  # ratio 单位 -> [0,1] 分数
    edges = []
    cursor = 0.0
    for r in ratios:
        size = r * unit
        edges.append((cursor, size))
        cursor += size + gap_r * unit
    return edges


# subplot_mosaic 默认间距（未经 gridspec_kw 指定时）：与后端规则网格默认一致，
# 足以容纳每个子图的标题 + 刻度值而不相互重叠。
_MOSAIC_WSPACE = 0.3
_MOSAIC_HSPACE = 0.55


def subplot_mosaic(mosaic, *, sharex=False, sharey=False,
                   width_ratios=None, height_ratios=None,
                   empty_sentinel='.', subplot_kw=None, gridspec_kw=None,
                   per_subplot_kw=None, figsize=None, dpi=None, **fig_kw):
    """根据 ASCII 布局或嵌套标签列表创建命名子图 (matplotlib subplot_mosaic 兼容)。

    参数:
        mosaic: 可视化布局。可为多行字符串 (每字符一列、每行一行) 或标签的二维列表。
            相同标签在网格中的矩形包围盒合并为一个跨行/跨列的子图，`empty_sentinel`
            (默认 '.') 表示留空。
        sharex, sharey: 接受以兼容 matplotlib 签名 (当前后端各子图坐标轴相互独立)。
        width_ratios: 长度为 ncols 的列宽相对比例；等价于 gridspec_kw={'width_ratios': ...}。
        height_ratios: 长度为 nrows 的行高相对比例；等价于 gridspec_kw={'height_ratios': ...}。
        empty_sentinel: 表示「留空」的条目，默认 '.'。
        subplot_kw: 传给每个子图的关键字参数 (经 Axes.set 应用)。
        gridspec_kw: 网格参数，识别 wspace / hspace / width_ratios / height_ratios。
        per_subplot_kw: {标签 或 标签元组: kwargs} 的按图覆盖 (优先级高于 subplot_kw)；
            字符串 mosaic 下键可用多字符串 (如 "AB" 等价于 ('A','B'))。
        figsize, dpi, **fig_kw: 传给 figure() (如 layout='constrained')。

    返回:
        (Figure, {label: Axes})。各子图之间按 wspace/hspace 自动留出间距。
    """
    # —— 解析 mosaic 为二维标签网格 ——
    if isinstance(mosaic, str):
        lines = [ln.strip() for ln in mosaic.strip().splitlines()]
        rows = [list(ln) for ln in lines if ln]
    else:
        rows = []
        for r in mosaic:
            if any(isinstance(c, (list, tuple)) for c in r):
                raise NotImplementedError("subplot_mosaic 暂不支持嵌套布局")
            rows.append(list(r))
    nrows = len(rows)
    ncols = max((len(r) for r in rows), default=0)
    if nrows == 0 or ncols == 0:
        raise ValueError("mosaic 不能为空")
    # 列表输入允许行长不齐：短行用 empty_sentinel 补齐。
    for r in rows:
        if len(r) < ncols:
            r.extend([empty_sentinel] * (ncols - len(r)))

    # —— 收集每个标签的矩形包围盒 (row_start, row_end, col_start, col_end) ——
    def _is_empty(label):
        return label is None or label == empty_sentinel

    boxes = {}
    order = []
    for ri, row in enumerate(rows):
        for ci, label in enumerate(row):
            if _is_empty(label):
                continue
            if label not in boxes:
                boxes[label] = [ri, ri + 1, ci, ci + 1]
                order.append(label)
            else:
                b = boxes[label]
                b[0] = min(b[0], ri)
                b[1] = max(b[1], ri + 1)
                b[2] = min(b[2], ci)
                b[3] = max(b[3], ci + 1)

    # —— 网格间距 / 比例：显式参数优先于 gridspec_kw ——
    gridspec_kw = dict(gridspec_kw or {})
    if width_ratios is None:
        width_ratios = gridspec_kw.get('width_ratios')
    if height_ratios is None:
        height_ratios = gridspec_kw.get('height_ratios')
    wspace = gridspec_kw.get('wspace')
    hspace = gridspec_kw.get('hspace')
    if wspace is None:
        wspace = _MOSAIC_WSPACE
    if hspace is None:
        hspace = _MOSAIC_HSPACE

    col_edges = _mosaic_track_edges(ncols, width_ratios, wspace)   # 从左向右 (x)
    row_edges = _mosaic_track_edges(nrows, height_ratios, hspace)  # 从上向下 (自顶部量)

    # —— per_subplot_kw 归一化为 {label: kwargs} ——
    psk = {}
    if per_subplot_kw:
        for k, v in per_subplot_kw.items():
            if isinstance(k, tuple):
                keys = k
            elif isinstance(mosaic, str) and isinstance(k, str) and len(k) > 1:
                keys = tuple(k)
            else:
                keys = (k,)
            for kk in keys:
                psk.setdefault(kk, {}).update(v)

    fig = figure(figsize=figsize, dpi=dpi, **fig_kw)
    axd = {}
    for label in order:
        rs, re, cs, ce = boxes[label]
        left = col_edges[cs][0]
        right = col_edges[ce - 1][0] + col_edges[ce - 1][1]
        top = 1.0 - row_edges[rs][0]
        bottom = 1.0 - (row_edges[re - 1][0] + row_edges[re - 1][1])
        ax = fig.add_axes(left, bottom, right - left, top - bottom)
        merged = {}
        if subplot_kw:
            merged.update(subplot_kw)
        if label in psk:
            merged.update(psk[label])
        if merged:
            ax.set(**merged)
        axd[label] = ax
    return fig, axd


def subplot(*args, **kwargs):
    """在当前 figure 中添加一个子图 (Axes)，兼容 matplotlib 的调用签名。

    调用签名:
        subplot(nrows, ncols, index, **kwargs)
        subplot(pos, **kwargs)   # pos 为三位整数, 如 subplot(131) 等价于 subplot(1, 3, 1)
        subplot(**kwargs)        # 无位置参数, 默认为 (1, 1, 1)

    *args 描述子图位置, 可为下列之一:
        - 三个整数 (nrows, ncols, index): 子图占据 nrows 行 ncols 列网格中的 index
          位置, index 从左上角的 1 开始向右递增。index 也可为二元组 (first, last)
          (基于 1, 含 last), 表示子图跨越 first 到 last 的格子, 例如
          subplot(3, 1, (1, 2)) 创建一个跨越上部 2/3 的子图。
        - 一个三位整数 (如 131 等价于 1, 3, 1), 仅在子图数不超过 9 时可用。
        - 一个 SubplotSpec。

    关键字参数:
        projection: 投影类型。当前后端仅支持默认的直角坐标 (rectilinear),
                    其他值被接受但不生效。
        polar (bool): 为 True 时等价于 projection='polar' (当前后端不支持, 接受但不生效)。
        sharex, sharey: 与之共享 x / y 轴的 Axes (当前接受但不生效)。
        label (str): 返回 Axes 的标签。

    Returns:
        Axes: 新建或已存在的子图。
    """
    polar = kwargs.pop('polar', False)
    projection = kwargs.pop('projection', None)
    kwargs.pop('sharex', None)
    kwargs.pop('sharey', None)
    label = kwargs.pop('label', None)
    if polar and projection is None:
        projection = 'polar'

    # 3D 路由：projection='3d' 返回 Axes3D（支持 subplot 网格位置参数）
    if projection == '3d':
        if len(args) == 0:
            nrows, ncols, index = 1, 1, 1
        elif len(args) == 1:
            pos = args[0]
            if isinstance(pos, int) and not isinstance(pos, bool):
                nrows, ncols, index = pos // 100, (pos // 10) % 10, pos % 10
            elif hasattr(pos, 'rowStart'):
                nrows, ncols, index = _spec_to_grid(pos)
            else:
                nrows, ncols, index = 1, 1, 1
        elif len(args) == 3:
            nrows, ncols, index = args
        else:
            nrows, ncols, index = 1, 1, 1
        return gcf().add_subplot_3d(nrows, ncols, index)

    if len(args) == 0:
        nrows, ncols, index = 1, 1, 1
    elif len(args) == 1:
        pos = args[0]
        if hasattr(pos, 'rowStart'):  # SubplotSpec
            nrows, ncols, index = _spec_to_grid(pos)
        elif isinstance(pos, int) and not isinstance(pos, bool):
            if not 100 <= pos <= 999:
                raise ValueError(f"整数子图参数必须是三位数 (如 131)，收到 {pos}")
            nrows, ncols, index = pos // 100, (pos // 10) % 10, pos % 10
        else:
            raise TypeError("subplot() 单参数形式仅支持三位整数 (如 131) 或 SubplotSpec")
    elif len(args) == 3:
        nrows, ncols, index = args
    else:
        raise TypeError(
            f"subplot() 需要 0 个、1 个 (三位整数 / SubplotSpec) 或 3 个位置参数，收到 {len(args)}"
        )

    # index 既可为整数（单格子）也可为 (first, last) 二元组（跨格子），原生 subplot 均支持。
    ax = _rsplotlib.subplot(nrows, ncols, index)[1]
    _apply_axes_label(ax, label)
    return ax


def _spec_to_grid(spec):
    """将 SubplotSpec 转换为 (nrows, ncols, (first, last))，供原生 subplot 使用。

    SubplotSpec 用 0 基、rowStop/colStop 为开区间上界的方式描述网格跨度；
    这里换算为基于 1、含端点的线性 (first, last) 索引。
    """
    nrows = int(spec.numRows)
    ncols = int(spec.numCols)
    first = int(spec.rowStart) * ncols + int(spec.colStart) + 1
    last = (int(spec.rowStop) - 1) * ncols + (int(spec.colStop) - 1) + 1
    return nrows, ncols, (first, last)


def tight_layout(**kwargs):
    """自动调整子图布局, 避免标签重叠。"""
    return _rsplotlib.tight_layout()


def subplots_adjust(left=None, right=None, bottom=None, top=None, wspace=None, hspace=None):
    """调整子图布局参数"""
    fig = _get_figure()
    if fig is not None:
        fig.subplots_adjust(left, right, bottom, top, wspace, hspace)


def set_size(width, height):
    """设置图形像素尺寸。"""
    return _rsplotlib.set_size(width, height)


def twinx():
    """创建共享 x 轴的双 y 轴。"""
    return _rsplotlib.twinx()


def twiny():
    """创建共享 y 轴的双 x 轴。"""
    return _rsplotlib.twiny()


# ==================== 图形控制 ====================

def get_fignums():
    """返回当前所有打开图形的编号列表（升序；mpl 兼容，#21——2026-12-05）。

    Rust 侧 FIGURE_REGISTRY 注册表为单一事实来源：覆盖全部创建路径
    （figure()/subplots()/模块函数惰性创建）；close(fig/'all'/编号) 移除。
    """
    return _rsplotlib.get_fignums()


def figure(num=None, figsize=None, dpi=None, **kwargs) -> "Figure":
    """创建或获取 Figure 对象（mpl figure 兼容语义，#21——2026-12-05）。

    Args:
        num: 图形编号——已打开则激活并返回该图（同时设为当前图）；
             未打开则以该编号创建；None 表示自动分配编号
        figsize: (width, height) 英寸数
        dpi: 分辨率
        **kwargs: 其他关键字参数（layout 等）

    Returns:
        Figure 对象（mpl 兼容：带 .number 属性）
    """
    if figsize is None:
        figsize = tuple(_get_rcparams().get('figure.figsize', DEFAULT_FIGSIZE))
    elif isinstance(figsize, (list, tuple)):
        # list 归一 tuple（defaults-step-2.py:15 实证 p["figure.figsize"] 为
        # list——Rust figsize 形参仅收 tuple，list 直传致 "'list' object is
        # not an instance of 'tuple' while processing 'figsize'"）
        _fs_eq = tuple(float(v) for v in figsize)
        # 长度 >2 容错（defaults-step-4/5 实证 rcParams figure.figsize 经
        # matplotlib 命名空间代理返回 5 元素 tuple——Rust 严格 (2,) 致
        # "expected tuple of length 2, but got tuple of length 5"；取前 2 元素）
        if len(_fs_eq) > 2:
            _fs_eq = _fs_eq[:2]
        figsize = _fs_eq
    elif hasattr(figsize, 'tolist'):
        _fs_t = tuple(float(v) for v in figsize.tolist())
        if len(_fs_t) > 2:
            _fs_t = _fs_t[:2]
        figsize = _fs_t
    layout = kwargs.get('layout')
    # 编号查找/创建/注册/激活全部由 Rust 注册表完成（单一事实来源）
    return _rsplotlib.figure(num=num, figsize=figsize, dpi=dpi, layout=layout)


def axes(arg=None, **kwargs):
    """向当前图形添加一个坐标区并返回它 (matplotlib plt.axes 兼容)。

    arg 为 None 时在当前图形上创建一个全幅坐标区 (等价于 add_subplot())；
    没有当前图形则新建一个。arg 为 rect [left, bottom, width, height]（0-1
    使用区分数）时按该矩形放置（2026-12-13 gap 修复——mpl plt.axes rect
    形态；此前按全幅处理并告警忽略）。其余关键字作为坐标区属性
    (如 xlabel/ylabel/title) 应用。
    """
    fig = _get_figure()
    if fig is None:
        fig = figure()
    if isinstance(arg, (list, tuple)):
        if len(arg) != 4:
            raise ValueError(
                "axes(): rect 参数必须为 [left, bottom, width, height] 四个值"
            )
        ax = fig.add_axes(list(arg))
    elif arg is None:
        ax = fig.add_subplot()
    else:
        raise TypeError(
            f"axes(): 不支持的参数类型 {type(arg).__name__}（None 或 rect 序列）"
        )
    if kwargs:
        ax.set(**kwargs)
    return ax


def savefig(fname, **kwargs):
    """保存图形到文件。

    支持的文件格式:
        - .png: 便携式网络图形 (位图)
        - .jpg: JPEG 图像
        - .svg: 可缩放矢量图形
        - .pdf: PDF 文档（矢量 + 字体子集嵌入）
        - .webp: WebP 图像（默认无损 VP8L——图表内容精确无损且体积优；
          lossy=True 切有损 VP8 quality 90）
        - .tif/.tiff: TIFF 图像（地理/医学影像标准格式；默认 LZW 压缩——
          TIFF 最通用算法；compression= 切 deflate/none）
        - .ps: PostScript 文档（矢量——学术出版/打印传统格式）
        - .eps: EPS 文档（PostScript 封装变体——EPSF 头 + 无 showpage，
          LaTeX/学术插图传统格式）

    Args:
        fname: 输出文件名 (含扩展名)
        dpi: 分辨率 (每英寸点数, 默认与创建时一致)。
             对于高清晰度出版物, 使用 300 或更高。
        facecolor: 仅覆盖本次保存的图形背景色（不改变 figure 持久状态）
        bbox_inches: 'tight' → 保存前应用智能紧凑布局；None/'standard' → 原样
        lossy: WebP 有损编码切换（默认 False → 无损 VP8L——图表内容无损更小
            且精确；True → 有损 VP8 quality 90——照片类内容或极限体积用。
            实测 image-webp 有损编码器对图表反大于无损：q90 23.5KB > VP8L
            16.3KB）
        compression: TIFF 压缩算法（'lzw' 默认——TIFF 最通用 / 'deflate'
            更高压缩比 / 'none' 无压缩最大兼容；仅 TIFF 格式生效）
        orientation: 接受但不生效（mpl 仅对 PostScript 打印应用该参数，对齐）
        pad_inches, edgecolor, transparent: 暂未支持——显式提供时会
            UserWarning 并忽略（完整实现见审计报告 P0-8 追踪项）

    用法:
        plt.savefig('figure.png')
        plt.savefig('figure.png', dpi=300)   # 高分辨率
        plt.savefig('figure.png', facecolor='white', bbox_inches='tight')
        plt.savefig('figure.svg')
        plt.savefig('figure.pdf')                    # PDF（矢量+字体子集）
        plt.savefig('figure.webp')                  # WebP（无损默认）
        plt.savefig('figure.webp', lossy=True)     # WebP 有损 VP8
        plt.savefig('figure.tiff')                  # TIFF（LZW 默认）
        plt.savefig('figure.tiff', compression='deflate')  # TIFF Deflate
        plt.savefig('figure.ps')                   # PostScript（矢量）
        plt.savefig('figure.eps')                  # EPS（LaTeX 学术插图）
    """
    dpi = kwargs.pop('dpi', None)
    facecolor = kwargs.pop('facecolor', None)
    # 2026-12-13 gap 修复：format/quality 接线 Rust savefig（mpl 同名参数）
    fmt = kwargs.pop('format', None)
    quality = kwargs.pop('quality', None)
    bbox_inches = kwargs.pop('bbox_inches', None)
    # WebP lossy（2026-12-30 P1.4——默认无损 VP8L / lossy=True 切有损 VP8）
    lossy = kwargs.pop('lossy', None)
    # TIFF compression（2026-12-30 P1.4——lzw 默认 / deflate / none）
    compression = kwargs.pop('compression', None)
    # 未支持参数：显式告警而非静默丢弃（P0-8，2026-12-05）
    if kwargs.pop('pad_inches', None) is not None:
        warnings.warn("savefig: pad_inches 暂未支持（紧凑布局引擎无 pad 参数），已忽略", stacklevel=2)
    if kwargs.pop('edgecolor', None) is not None:
        warnings.warn("savefig: edgecolor（figure 画布边框）暂未支持，已忽略", stacklevel=2)
    # orientation：mpl 仅对 PostScript 打印生效（backend_bases.py："Only currently
    # applies to PostScript printing"），对栅格/矢量输出静默接受——对齐 mpl 行为，
    # 不告警（#22，2026-12-05）
    kwargs.pop('orientation', None)
    transparent = kwargs.pop('transparent', None)
    if transparent and not str(fname).lower().endswith('.svg'):
        # SVG 本就不画背景矩形（fill_bg=False）——天然透明，与 mpl 一致；
        # 位图格式需 RGBA 渲染管线（3 字节 RGB 缓冲深度嵌入热路径/量化器/编码器），
        # 阶段 3 工程，见审计报告追踪项（#22，2026-12-05）
        warnings.warn(
            "savefig: transparent 对位图格式（PNG/JPG）暂未支持（需 RGBA 渲染管线，见审计报告 P0-8 追踪项）；SVG 输出天然透明",
            stacklevel=2,
        )
    if bbox_inches not in (None, 'standard', 'tight'):
        # 2026-12-13：数值 bbox_inches [l,b,r,t]（figure-fraction 裁剪框）暂未
        # 支持——显式告警忽略（mpl 支持——子集记录）
        warnings.warn(f"savefig: bbox_inches={bbox_inches!r} 仅支持 'tight'/'standard'/None（数值裁剪框暂未支持），已忽略", stacklevel=2)
        bbox_inches = None
    if quality is not None and fmt not in (None, 'jpg', 'jpeg', 'webp') and not str(fname).lower().endswith(('.jpg', '.jpeg', '.webp')):
        warnings.warn("savefig: quality 仅对 JPEG/WebP 有损输出生效，已忽略", stacklevel=2)
        quality = None
    # compression 仅对 TIFF 生效（2026-12-30 P1.4）——非 TIFF 显式告警忽略。
    # 判据：fmt 显式给定且非 'tiff'，或 fmt 未给定但扩展名非 .tif/.tiff。
    # （fmt=None 时不在此排除——须落到扩展名判断；此前 None in 排除元组致
    # 无显式 format 的 PNG 路径告警短路不触发。）
    _is_tiff_target = fmt == 'tiff' or (
        fmt is None and str(fname).lower().endswith(('.tif', '.tiff'))
    )
    if compression is not None and not _is_tiff_target:
        warnings.warn("savefig: compression 仅对 TIFF 输出生效，已忽略", stacklevel=2)
        compression = None
    if compression is not None and compression not in ('lzw', 'deflate', 'none'):
        warnings.warn(f"savefig: compression={compression!r} 仅支持 'lzw'/'deflate'/'none'，已忽略", stacklevel=2)
        compression = None
    if kwargs:
        warnings.warn(f"savefig: 不支持的关键字参数 {sorted(kwargs)} 已忽略", stacklevel=2)

    # 输出目录自动创建（2026-12-31——rs_test 21 个脚本实证：plt.savefig
    # ("./rs_test/figures/<subdir>/...") 在子目录不存在时 Rust 侧报
    # RuntimeError "Failed to write PDF/PNG: No such file or directory"；
    # mpl 同样要求目录存在，但测试场景下自动 mkdir 更稳妥——PathLike 与
    # 字符串路径统一处理；文件对象（无 fspath）跳过）
    _sf_parent = None
    try:
        import os as _sf_os
        _sf_path_str = None
        if hasattr(fname, '__fspath__'):
            _sf_path_str = fname.__fspath__()
        elif isinstance(fname, (str, bytes)):
            _sf_path_str = fname
        if _sf_path_str is not None:
            _sf_parent = _sf_os.path.dirname(_sf_os.fspath(_sf_path_str) if hasattr(_sf_path_str, '__fspath__') else str(_sf_path_str))
            if _sf_parent and not _sf_os.path.isdir(_sf_parent):
                _sf_os.makedirs(_sf_parent, exist_ok=True)
    except Exception:
        pass

    fig = _get_figure()
    if fig is not None:
        # 2026-12-19：bbox_inches='tight' 改由 Rust Figure.savefig 内容裁剪实现
        # （mpl tight 语义——裁剪到内容边界 + 12px pad；此前仅 tight_layout 不
        # 裁剪——固定 cell 边距致图四周留白 12-16% 远大于 mpl ~2%）。tight_layout
        # 调用移除——裁剪已覆盖语义且 tight_layout 会把内容外推扩大裁剪区域。
        fig.savefig(fname, dpi, facecolor, fmt, quality, bbox_inches=bbox_inches, lossy=lossy, compression=compression)
        return
    # 无 Figure 时回退到模块级
    _rsplotlib.savefig(fname, dpi, facecolor, fmt, quality, bbox_inches=bbox_inches, lossy=lossy, compression=compression)


def show(**kwargs):
    """在默认应用中显示图形。无当前 figure 时静默返回（与 matplotlib 一致）。"""
    if _get_figure() is None:
        return None
    return _rsplotlib.show()


def isinteractive():
    """交互模式状态。rsplotlib 使用非交互 (Agg) 后端，恒为 False（与 matplotlib 非交互模式一致）。"""
    return False


def draw(*args, **kwargs):
    """重绘当前 figure。非交互后端下为空操作（实际渲染在 savefig/show 时进行）。"""
    return None


def gca(*args, **kwargs) -> Axes:
    """获取当前 Axes；无当前 figure/axes 时自动新建（与 matplotlib 一致）。"""
    try:
        return _rsplotlib.gca()
    except Exception:
        pass
    fig = _get_figure()
    if fig is None:
        fig = figure()
    return fig.add_subplot()


def connect(event, func):
    """plt.connect：figure 级事件连接（mpl pyplot.connect 兼容子集）。

    ruler.py:51 实证 plt.connect("resize_event", self.update)——Rust/Python
    pyplot 无模块级 connect。路由经 gcf().canvas.mpl_connect（_FigureCanvasStub
    v9 补丁已落地回调记录 no-op 语义——Agg 无交互循环，构造期不崩即目标）。
    返回 cid（mpl 契约）。
    """
    try:
        _fig = gcf()
        _canvas = getattr(_fig, 'canvas', None)
        if _canvas is not None and hasattr(_canvas, 'mpl_connect'):
            return _canvas.mpl_connect(event, func)
    except Exception:
        pass
    return None


def disconnect(cid):
    """plt.disconnect：事件断开（mpl pyplot.disconnect 兼容子集）。

    经当前 figure canvas 的 mpl_disconnect 路由（cid 为 connect 返回的
    整数索引）。无 canvas/异常静默 no-op（子集记录）。
    """
    try:
        _fig = gcf()
        _canvas = getattr(_fig, 'canvas', None)
        if _canvas is not None and hasattr(_canvas, 'mpl_disconnect'):
            return _canvas.mpl_disconnect(cid)
    except Exception:
        pass
    return None


def gcf(**kwargs) -> Figure:
    """获取当前 Figure。"""
    return _rsplotlib.gcf()


def inset_axes(rect, ax=None, **kwargs):
    """在父 Axes 内部按比例放置内嵌子图（mpl inset_axes 语义子集——P2.9）。

    `rect` 为 [left, bottom, width, height]——**父 Axes 使用区分数**（0-1
    相对父轴数据区，mpl inset_axes 同款语义）。换算到 figure 分数后经
    Figure.add_axes 放置：

        fig_rect_l = parent_l + rect_l × parent_w
        fig_rect_b = parent_b + rect_b × parent_h
        fig_rect_w = rect_w × parent_w
        fig_rect_h = rect_h × parent_h

    Args:
        rect: [left, bottom, width, height]（父轴使用区分数，4 元素序列）
        ax: 父 Axes；None（默认）→ 当前 Axes（plt.gca）
        **kwargs: 应用到我返回的新 Axes（xlabel/title 等——plt.axes 同款）

    Returns:
        Axes: 新建的内嵌子图（已设为当前 Axes——sca 语义，后续 plt.* 作用其上）

    用法:
        fig, ax = plt.subplots()
        ax.plot(t, s1)
        inset = plt.inset_axes([0.6, 0.1, 0.35, 0.35])  # 轴内右下角放大镜
        inset.plot(t[10:40], s2[10:40])

    与 mpl 差异（子集记录）：① `ax.inset_axes` 方法形态未接线（用
    plt.inset_axes(rect, ax=parent) 等价）② transform= 参数不支持（仅
    父轴数据区分数——mpl 支持 blend 变换子集外）③ 父轴 position 须非
    None（创建期注入恒满足——防御 None 抛 ValueError）。
    """
    if not isinstance(rect, (list, tuple)) or len(rect) != 4:
        raise ValueError(
            "inset_axes(): rect 参数必须为 [left, bottom, width, height] 四个值"
        )
    rl, rb, rw, rh = (float(v) for v in rect)

    parent = ax if ax is not None else gca()
    parent_pos = parent.get_position()
    if parent_pos is None:
        raise ValueError(
            "inset_axes(): 父 Axes 无 position（创建期未注入——不支持该形态）"
        )
    pl, pb, pw, ph = parent_pos

    # 父轴使用区分数 → figure 分数（mpl inset_axes 换算语义）
    fig = _get_figure()
    if fig is None:
        fig = figure()
    new_ax = fig.add_axes([pl + rl * pw, pb + rb * ph, rw * pw, rh * ph])
    if kwargs:
        new_ax.set(**kwargs)
    # sca 语义：新轴设为当前（mpl inset_axes 返回后用户常直接绘制）
    sca(new_ax)
    return new_ax


def sca(ax):
    """把 ax 设为当前 Axes（后续 plt.* 调用作用于该子图）。

    用法:
        fig, axes = plt.subplots(2, 2)
        plt.sca(axes[1, 0])   # 切换到左下子图
        plt.plot([1, 2], [1, 2])

    Args:
        ax: 目标 Axes（须属于当前 Figure；twin 轴不支持——抛 ValueError）
    """
    return _rsplotlib.sca(ax)


def cla():
    """清空当前 Axes 内容。"""
    return _rsplotlib.cla()


def clf():
    """清空当前 Figure 内容 (清除所有子图)。"""
    return _rsplotlib.clf()


def contourf(*args, **kwargs):
    """绘制填充等高线（当前轴）。

    用法:
        plt.contourf(X, Y, Z, levels=10, cmap='viridis')
        plt.contourf(Z)                    # 仅 Z，X/Y 自动编号

    Args:
        levels: 等高层级（int 或显式边界序列）
        cmap: 色图名；vmin/vmax: 色值范围
    """
    return gca().contourf(*args, **kwargs)


def pcolormesh(*args, **kwargs):
    """绘制伪彩色网格图（当前轴）。

    用法:
        plt.pcolormesh(X, Y, Z, cmap='hot')
        plt.pcolormesh(Z)                  # 仅 Z

    Args:
        cmap: 色图名；vmin/vmax: 色值范围
    """
    return gca().pcolormesh(*args, **kwargs)


def figtext(x, y, s, fontdict=None, **kwargs):
    """在 Figure 画布分数坐标 (0-1) 处绘制文本（mpl figtext）。

    用法:
        plt.figtext(0.5, 0.02, "注：数据来源", ha="center", fontsize=8)

    Args:
        x, y: 画布分数坐标；s: 文本内容
        fontsize/color/ha/va/family: 文本样式（ha: left/center/right，
            va: baseline/top/center/bottom）
    """
    kwargs.pop('fontdict', None)  # mpl 签名占位（接受不生效——子集记录）
    return gcf().text(x, y, s, **kwargs)


def ecdf(x, weights=None, *, complementary=False, orientation="vertical",
         compress=False, **kwargs):
    """绘制经验累积分布函数（ECDF）阶梯线（mpl 3.8+）。

    用法:
        plt.ecdf(data)                       # 竖向 ECDF
        plt.ecdf(data, complementary=True)   # 1-ECDF（生存函数）
        plt.ecdf(data, orientation='horizontal')

    Args:
        weights: 逐点权重（默认每点 1/n）
        complementary: True 画 1-ECDF；orientation: 'vertical'/'horizontal'
        compress: 相邻同值合并权重（渲染优化，语义等价）
    """
    return gca().ecdf(x, weights=weights, complementary=complementary,
                      orientation=orientation, compress=compress, **kwargs)


def fill(*args, **kwargs):
    """绘制一个或多个闭合填充多边形（mpl fill）。

    用法:
        plt.fill(x, y)                       # 单个多边形
        plt.fill(x1, y1, "r", x2, y2, "g")   # 多个多边形（颜色可内联）

    Args:
        color/facecolor: 填充色；edgecolor: 描边色；alpha: 透明度；linewidth: 描边宽
    """
    return gca().fill(*args, **kwargs)


def broken_barh(xranges, yheight, **kwargs):
    """绘制横向断续条形（mpl broken_barh）。

    用法:
        plt.broken_barh([(10, 50), (100, 30)], (20, 8), facecolors="tab:blue")

    Args:
        xranges: [(起点, 宽度), ...] 序列
        yheight: (y 起点, 高度) 元组
    """
    y0, h = yheight
    for xr in xranges:
        x0, w = xr
        ax = gca()
        ax.add_patch_data([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)],
                          closed=True, face=kwargs.pop("facecolor", None) or
                          kwargs.pop("color", None), edge=kwargs.pop("edgecolor", None),
                          fill=True, linewidth=kwargs.pop("linewidth", 1.0),
                          alpha=kwargs.pop("alpha", 1.0))
    return None


def pcolor(*args, **kwargs):
    """伪彩色图（mpl pcolor——经 pcolormesh 近似路径实现）。

    用法:
        plt.pcolor(X, Y, Z, cmap="viridis")
    """
    return gca().pcolormesh(*args, **kwargs)


def bar_label(container, labels=None, *, fmt="%g", label_type="edge",
              padding=0, **kwargs):
    """给条形图柱子加数值标注（mpl 3.4+）。

    用法:
        bars = plt.bar(["A", "B"], [3, 7])
        plt.bar_label(bars, fmt="%d")            # 自动用柱高做标签
        plt.bar_label(bars, labels=["甲", "乙"], label_type="center")

    Args:
        labels: 显式标签列表（None = 自动用柱高）；fmt: 格式串或 callable
        label_type: 'edge'（柱顶外侧）、'center'、'inside'、'inside-base'
        padding: 标注与柱边缘的偏移（像素）
    """
    return gca().bar_label(container, labels=labels, fmt=fmt,
                           label_type=label_type, padding=padding, **kwargs)


def eventplot(positions, orientation="horizontal", lineoffsets=1,
              linelengths=1, linewidths=None, colors=None, alpha=None,
              linestyles="solid", **kwargs):
    """在给定位置绘制相同组平行线（spike raster，mpl eventplot）。

    用法:
        plt.eventplot([t1, t2, t3])          # 每组事件一行
        plt.eventplot(data, lineoffsets=0.5, colors="red")

    Args:
        positions: 事件位置的序列（或序列的序列，每组一行）
        orientation: 'horizontal'（指示线为竖线）/ 'vertical'
        lineoffsets/linelengths: 行偏移与线段总长（标量或逐行序列）
        colors/linewidths/linestyles/alpha: 线样式（标量或逐行序列）
    """
    return gca().eventplot(positions, orientation=orientation,
                           lineoffsets=lineoffsets, linelengths=linelengths,
                           linewidths=linewidths, colors=colors, alpha=alpha,
                           linestyles=linestyles, **kwargs)


def xcorr(x, y=None, normed=True, detrend=None, usevlines=False,
          maxlags=None, **kwargs):
    """绘制互相关并返回 (lags, c, a, b)（mpl xcorr）。

    用法:
        lags, c, a, b = plt.xcorr(x, y, normed=True, maxlags=20)

    Args:
        normed: True 时按 sqrt(Σx²·Σy²) 归一化；maxlags: 最大滞后（缺省 N-1）
        usevlines: True 用竖线 + 零基线，False 用折线（marker='o'）
    """
    return gca().xcorr(x, y=y, normed=normed, detrend=detrend,
                       usevlines=usevlines, maxlags=maxlags, **kwargs)


def acorr(x, normed=True, detrend=None, usevlines=False, maxlags=10, **kwargs):
    """绘制自相关（x 与自身），返回 (lags, c, a, b)（mpl acorr，maxlags 默认 10）。"""
    return gca().acorr(x, normed=normed, detrend=detrend,
                       usevlines=usevlines, maxlags=maxlags, **kwargs)


def psd(x, NFFT=None, Fs=None, detrend=None, noverlap=None, **kwargs):
    """计算功率谱密度，返回 (Pxx, freqs)（mpl psd；不绘制）。

    用法:
        pxx, freqs = plt.psd(data, NFFT=256, Fs=2)
    """
    return gca().psd(x, NFFT=NFFT, Fs=Fs, detrend=detrend, noverlap=noverlap, **kwargs)


def csd(x, y, NFFT=None, Fs=None, noverlap=None, **kwargs):
    """计算交叉谱密度（复数），返回 (Pxy, freqs)（mpl csd；不绘制）。"""
    return gca().csd(x, y, NFFT=NFFT, Fs=Fs, noverlap=noverlap, **kwargs)


def cohere(x, y, NFFT=256, Fs=None, noverlap=None, **kwargs):
    """计算相干性 |Pxy|²/(Pxx·Pyy)，返回 (Cxy, freqs)（mpl cohere）。"""
    return gca().cohere(x, y, NFFT=NFFT, Fs=Fs, noverlap=noverlap, **kwargs)


def specgram(x, NFFT=None, Fs=None, noverlap=None, **kwargs):
    """计算逐窗功率谱（不平均），返回 (Pxx, freqs, t)（mpl specgram）。

    Pxx 为每窗一列的谱列表；t 为各窗中心时间。
    """
    return gca().specgram(x, NFFT=NFFT, Fs=Fs, noverlap=noverlap, **kwargs)


def magnitude_spectrum(x, Fs=None, **kwargs):
    """计算并绘制幅值谱 |X|/win.sum()，返回 (spectrum, freqs)（mpl magnitude_spectrum）。"""
    return gca().magnitude_spectrum(x, Fs=Fs, **kwargs)


def angle_spectrum(x, Fs=None, **kwargs):
    """计算并绘制相位谱 angle(X)，返回 (spectrum, freqs)（mpl angle_spectrum）。"""
    return gca().angle_spectrum(x, Fs=Fs, **kwargs)


def phase_spectrum(x, Fs=None, **kwargs):
    """计算并绘制解缠绕相位谱，返回 (spectrum, freqs)（mpl phase_spectrum）。"""
    return gca().phase_spectrum(x, Fs=Fs, **kwargs)


def setp(obj, *args, **kwargs):
    """批量设置 artist 属性（mpl setp）。

    用法:
        lines = plt.plot(x, y)
        plt.setp(lines, color="red", linewidth=2)   # 批量设置
        plt.setp(lines)                             # 无 kwargs：打印可设置属性

    Args:
        obj: artist 对象或其列表；args: 属性名/值交替对；kwargs: 属性名=值
    """
    objs = list(obj) if hasattr(obj, "__iter__") and not isinstance(obj, (str, bytes)) else [obj]
    if not objs:
        return None
    # 无属性可设时打印目标对象的可设置属性名（mpl getter 语义）
    if not kwargs and not args:
        print("\n".join(sorted(m[4:] for m in dir(objs[0])
                               if m.startswith("set_") and callable(getattr(objs[0], m)))))
        return None
    # args：属性名/值交替对
    for i in range(0, len(args), 2):
        name = args[i]
        val = args[i + 1] if i + 1 < len(args) else None
        kwargs[name] = val
    for o in objs:
        for name, val in kwargs.items():
            setter = getattr(o, "set_" + name, None)
            if setter is None:
                raise AttributeError(f"{type(o).__name__} has no property '{name}'")
            setter(val)
    return None


def getp(obj, prop=None):
    """查询 artist 属性值（mpl getp，与 setp 配对）。

    用法:
        lines = plt.plot(x, y)
        plt.getp(lines[0], "color")   # 返回属性值
        plt.getp(lines[0])            # 无 prop：打印全部可查属性及当前值

    Args:
        obj: artist 对象；prop: 属性名（缺省列出全部）
    """
    if prop is None:
        getters = sorted(m for m in dir(obj) if m.startswith("get_")
                         and callable(getattr(obj, m)))
        for m in getters:
            name = m[4:]
            try:
                print(f"\t{name:20} = {getattr(obj, m)()}")
            except Exception:
                pass
        return None
    getter = getattr(obj, "get_" + prop, None)
    if getter is None:
        raise AttributeError(f"{type(obj).__name__} has no property '{prop}'")
    return getter()


def spy(Z, precision=0, marker=None, markersize=None, aspect="equal",
        origin="upper", **kwargs):
    """绘制矩阵的稀疏模式（非零元可视化，mpl spy）。

    用法:
        plt.spy(sparse_matrix)
        plt.spy(dense_2d, precision=0.1)

    Args:
        precision: 0 时画所有非零元；>0 时画 |Z| > precision 的元素
        aspect: 'equal'/'auto'；origin: 'upper'/'lower'
    """
    return gca().spy(Z, precision=precision, marker=marker,
                     markersize=markersize, aspect=aspect,
                     origin=origin, **kwargs)


def stairs(values, edges=None, *, orientation="vertical", baseline=0,
           fill=False, **kwargs):
    """绘制阶梯平台图（mpl stairs，平台边界由 edges 给出）。

    用法:
        plt.stairs([1, 3, 2], [0, 1, 2, 3])          # 3 个平台
        plt.stairs(values, edges, fill=True, color="skyblue")

    Args:
        values: 各平台高度（len = len(edges) - 1）
        edges: 平台边界（缺省 0..len(values)）；baseline: 基线高度（标量）
        fill: 是否填充；orientation: 'vertical'/'horizontal'
    """
    return gca().stairs(values, edges=edges, orientation=orientation,
                        baseline=baseline, fill=fill, **kwargs)


def _make_cmap_shortcut(name):
    def _cmap_shortcut():
        """返回同名 Colormap（mpl colormap 快捷函数语义）。"""
        return get_cmap(name)
    _cmap_shortcut.__doc__ = f"返回 Colormap：{name}（mpl 同名快捷函数语义）。"
    _cmap_shortcut.__name__ = name
    return name, _cmap_shortcut


for _name in ("autumn", "bone", "cool", "copper", "hot", "hsv", "jet",
              "magma", "pink", "plasma", "prism", "spring", "summer",
              "winter", "inferno", "nipy_spectral", "viridis"):
    _fn_name, _fn = _make_cmap_shortcut(_name)
    globals()[_fn_name] = _fn

# ==================== plt.cm 命名空间（matplotlib.pyplot.cm 兼容） ====================


class _CMapNamespace:
    """plt.cm / mpl.cm 命名空间（matplotlib.cm 兼容子集）。

    - get_cmap(name) → Colormap（pyplot.get_cmap 直通）；
    - 属性访问 plt.cm.<name> → 同名 Colormap（mpl 2.x 的 lazy attr 语义；
      KNOWN_CMAPS 全名 + pyplot 快捷函数名均可）；
    - 未知名抛 AttributeError（mpl 同款——不静默）。
    """

    def get_cmap(self, name=None, lut=None):
        return get_cmap(name, lut)

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        from .cm import KNOWN_CMAPS
        if name in KNOWN_CMAPS:
            return get_cmap(name)
        raise AttributeError(f"module 'rsplotlib.pyplot' has no attribute 'cm.{name}'")


cm = _CMapNamespace()


def figlegend(handles=None, labels=None, loc=None, fontsize=None, title=None, **kwargs):
    """在 Figure 级绘制图例（mpl fig.legend）。

    用法:
        fig, (ax1, ax2) = plt.subplots(1, 2)
        ax1.plot(x, y, label="甲")
        ax2.plot(x, y2, label="乙")
        fig.legend(loc="upper center")           # 自动收集各轴图例条目
        fig.legend(handles, labels, loc="upper right")

    Args:
        handles: artist 句柄列表（None = 自动收集各轴条目）
        labels: 显式标签列表（覆盖条目文本）
        loc: 'center'、'upper right'、'lower left' 等九方位（figure 语义，无 'best'）
        fontsize/title: 图例字号与标题
    """
    kwargs.pop('fontdict', None)  # mpl 签名占位（接受不生效——子集记录）
    return gcf().legend(handles=handles, labels=labels, loc=loc,
                        fontsize=fontsize, title=title)


def contour(*args, **kwargs):
    """绘制线式等高线（marching squares 实现，mpl contour）。

    用法:
        plt.contour(X, Y, Z)                          # 自动 7 级
        plt.contour(X, Y, Z, levels=[0, 1, 2], cmap="viridis")
        plt.contour(Z, origin="lower", levels=levels)  # 单数组形态（typography-
                                                         # text-path.py:91 实证——
                                                         # 合成整数网格）

    Args:
        X/Y: 1D 坐标（或 meshgrid 2D）；Z: 二维值网格；或单 Z（合成网格）
        levels: None（自动均分）或显式 level 列表
        cmap: 色图名（按 level 线性采样）
        origin: 单数组形态行序（'lower'/'upper'——子集记录不翻转）

    路由：*args 透传 OO Axes.contour（_contour 补丁已支持 1/3 参形态 +
    extent 合成网格 + levels/cmap）。origin/colors/linewidths 等样式键
    由 OO 补丁吸收。
    """
    kwargs.pop('origin', None)  # 子集：吸收记录（行主序不翻转）
    return gca().contour(*args, **kwargs)


def quiver(x, y, u, v, scale=None, color=None, **kwargs):
    """绘制向量场箭头（mpl quiver，箭体为五边形多边形）。

    用法:
        plt.quiver(X, Y, U, V)                        # 自动缩放
        plt.quiver(X, Y, U, V, scale=1.0, color="tab:blue")

    Args:
        x/y: 箭尾位置；u/v: 向量分量
        scale: None = 自动（最大箭长 ≈ 3 倍网格间距）
        color: 单色或逐箭颜色列表
    """
    return gca().quiver(x, y, u, v, scale=scale, color=color, **kwargs)


def hexbin(x, y, gridsize=20, cmap=None, **kwargs):
    """绘制二维直方六边形分箱热图（mpl hexbin）。

    用法:
        plt.hexbin(x, y, gridsize=20, cmap="viridis")

    Args:
        x/y: 等长数据点坐标
        gridsize: x 方向六边形列数（默认 20——mpl 100，性能子集记录）
        cmap: 色图名（计数线性采样）
    """
    return gca().hexbin(x, y, gridsize=gridsize, cmap=cmap, **kwargs)


def quiverkey(X, Y, U, label, scale=None, **kwargs):
    """绘制参考箭 + 标签（mpl quiverkey，axes 分数坐标 0-1）。

    用法:
        plt.quiver(X, Y, U, V, scale=0.08)
        plt.quiverkey(0.85, 0.9, 2.0, "2 m/s", scale=0.08)

    Args:
        X/Y: 参考箭尾位置（axes 分数坐标）；U: 参考长度（数据单位）
        label: 标签文本；scale: 数据单位/箭长（与 quiver 调用一致）
    """
    return gca().quiverkey(X, Y, U, label, scale=scale, **kwargs)


def streamplot(x, y, u, v, density=1.0, color=None, linewidth=None, **kwargs):
    """绘制矢量场流线（RK2 积分 + 单元占用掩码，mpl streamplot）。

    用法:
        plt.streamplot(X, Y, U, V, density=1.0)

    Args:
        x/y: 1D 规则网格坐标；u/v: 网格上的速度分量（二维）
        density: 种子密度（1.0 ≈ 30x30 掩码，mpl 语义）
        color/linewidth: 流线颜色（None = 默认）与线宽
    """
    return gca().streamplot(x, y, u, v, density=density, color=color,
                            linewidth=linewidth, **kwargs)


def clabel(cs, fontsize=None, **kwargs):
    """在等值线上标注 level 值（mpl clabel，简化——每级取一条线段中点）。

    用法:
        cs = plt.contour(X, Y, Z)
        plt.clabel(cs, fontsize=9)

    Args:
        cs: plt.contour 返回的轻量 ContourSet；fontsize: 标注字号
    """
    return gca().clabel(cs, fontsize=fontsize, **kwargs)


def matshow(X, fignum=None, **kwargs):
    """以矩阵形式显示二维数组（origin='upper'、aspect='equal'，mpl matshow 语义）。

    用法:
        plt.matshow(Z, cmap='viridis')
        plt.colorbar()                     # 附加色条
    """
    kwargs.pop('fignum', None)
    kwargs.setdefault('origin', 'upper')
    kwargs.setdefault('aspect', 'equal')
    return gca().imshow(X, **kwargs)


def clim(vmin=None, vmax=None):
    """设置当前图像的色值归一化范围（None 保持现值，mpl clim 语义）。

    用法:
        plt.imshow(Z, cmap='hot')
        plt.clim(0, 10)                    # 显式范围
        lo, hi = plt.clim()                # 无参读取当前 (vmin, vmax)
    """
    ax = gca()
    if vmin is None and vmax is None:
        return ax.get_clim()
    return ax.set_clim(vmin, vmax)


def set_cmap(cmap):
    """设置最近图像的色图（对原始数据重上色，norm 范围不变）。

    用法:
        plt.imshow(Z)
        plt.set_cmap('cool')

    子集：作用于当前轴最近图像（mpl 为全局 rcParams 语义——差异记录）。
    """
    return gca().set_cmap(cmap)


def table(cell_text=None, **kwargs):
    """在当前轴下绘制表格（参数同 Axes.table）。

    用法:
        plt.table(cell_text=[["1", "2"]], row_labels=["A"], col_labels=["x", "y"])
    """
    return gca().table(cell_text=cell_text, **kwargs)


def violinplot(dataset, positions=None, vert=True, widths=0.5,
               showmeans=False, showextrema=True, showmedians=False,
               quantiles=None, points=100, bw_method=None):
    """在当前轴绘制小提琴图（mpl 默认值对齐：widths=0.5、showmedians=False）。

    用法:
        plt.violinplot([data1, data2], positions=[0, 1], showmedians=True)
    """
    return gca().violinplot(dataset, positions=positions, vert=vert,
                            widths=widths, showmeans=showmeans,
                            showextrema=showextrema, showmedians=showmedians,
                            quantiles=quantiles, points=points,
                            bw_method=bw_method)


def close(fig=None):
    """关闭图形（mpl close 兼容语义，#21——2026-12-05；此前忽略参数恒关当前图）。

    Args:
        fig: None = 当前图；'all' = 全部打开的图；
             Figure 对象 = 按身份关闭；编号 = 按编号关闭。
             关闭当前图后清除当前态（后续模块函数调用会惰性创建新图，
             编号续增——与 mpl 的自动重建行为近似）。
    """
    return _rsplotlib.close(fig)


def axis(arg=None, **kwargs):
    """获取或设置坐标轴属性，兼容 matplotlib.pyplot.axis。

    调用形式:
        axis()                          -> 返回当前 (xmin, xmax, ymin, ymax)
        axis((xmin, xmax, ymin, ymax))  -> 一次性设置四个轴限 (也接受 list)
        axis('off')  / axis(False)      -> 隐藏坐标轴装饰
        axis('on')   / axis(True)       -> 显示坐标轴装饰
        axis('equal') / axis('scaled')  -> 等比例缩放
        axis(xmin=.., xmax=.., ymin=.., ymax=..)  -> 关键字设置轴限

    返回当前的 (xmin, xmax, ymin, ymax)（无法获取时返回 None）。
    """
    ax = _get_axes()
    if isinstance(arg, (list, tuple)):
        # 序列形式: [xmin, xmax, ymin, ymax]
        if len(arg) != 4:
            raise ValueError(
                "axis(): 序列参数必须为 (xmin, xmax, ymin, ymax) 四个值"
            )
        xmin, xmax, ymin, ymax = arg
        xlim(xmin, xmax)
        ylim(ymin, ymax)
    elif arg is False or arg == 'off':
        if ax is not None:
            try:
                ax._axis_off()
            except Exception:
                pass
    elif arg is True or arg == 'on':
        if ax is not None and hasattr(ax, '_axis_on'):
            ax._axis_on()
    elif arg in ('equal', 'scaled', 'image', 'square'):
        if ax is not None:
            ax.set_aspect('equal')
    # 'tight' / 'auto' 等自动缩放选项：数据本已填充绘图框，保持当前行为。

    # 关键字形式: axis(xmin=.., xmax=.., ymin=.., ymax=..)
    if kwargs:
        xmn, xmx = kwargs.get('xmin'), kwargs.get('xmax')
        ymn, ymx = kwargs.get('ymin'), kwargs.get('ymax')
        if xmn is not None or xmx is not None:
            xlim(xmn, xmx)
        if ymn is not None or ymx is not None:
            ylim(ymn, ymx)

    # 返回当前范围 (xmin, xmax, ymin, ymax)
    if ax is not None and hasattr(ax, 'get_xlim') and hasattr(ax, 'get_ylim'):
        try:
            x0, x1 = ax.get_xlim()
            y0, y1 = ax.get_ylim()
            return (x0, x1, y0, y1)
        except Exception:
            return None
    return None


def _apply_colorbar(target, kwargs):
    """把 matplotlib colorbar kwargs 解析后应用到目标 Axes。

    支持 location / orientation / shrink / aspect / pad / fraction / label / extend /
    ticks / format；其余参数（cax / use_gridspec / anchor / panchor / extendfrac /
    extendrect / drawedges / boundaries / values / spacing 等）接受但当前不生效。
    """
    if target is None:
        return None
    ex = getattr(target, 'enable_colorbar_ex', None)
    if ex is None:
        if hasattr(target, 'enable_colorbar'):
            target.enable_colorbar()
        return None

    def _f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    ticks = kwargs.get('ticks')
    ticks_list = None
    if ticks is not None:
        seq = _to_list(ticks)
        if isinstance(seq, (list, tuple)):
            ticks_list = [float(t) for t in seq if _f(t) is not None]

    fmt = kwargs.get('format')
    location = kwargs.get('location')
    orientation = kwargs.get('orientation')
    extend = kwargs.get('extend')
    label = kwargs.get('label')

    return ex(
        location=str(location) if location is not None else None,
        orientation=str(orientation) if orientation is not None else None,
        shrink=_f(kwargs.get('shrink')),
        aspect=_f(kwargs.get('aspect')),
        pad=_f(kwargs.get('pad')),
        fraction=_f(kwargs.get('fraction')),
        label=str(label) if label is not None else None,
        extend=str(extend) if extend is not None else None,
        ticks=ticks_list,
        # 第十二批：format 原样直通（mpl format = str 或 Formatter 实例——
        # callable duck——Rust duck 判定：str → 格式串路径；callable →
        # enable 期刻度标签预计算；falsy → None；其余 truthy → Rust
        # TypeError 严格——旧 isinstance str filter 静默丢弃 Formatter/
        # callable——修复）。
        format=(None if not fmt else fmt),
    )


def colorbar(mappable=None, cax=None, ax=None, **kwargs):
    """在目标坐标区上添加颜色条。

    颜色条基于最近一次可映射绘制（scatter 数值 c + cmap，或 imshow / pcolormesh /
    contourf）记录的 (cmap, vmin, vmax) 信息渲染。若此前没有可映射绘制，则按
    viridis / [0,1] 兜底。支持 location/orientation/shrink/aspect/pad/fraction/
    label/extend/ticks/format 等参数（见 `_apply_colorbar`）。

    Returns:
        ColorbarHandle（mpl 返回 Colorbar 对象——第七批修复：此前恒返 None
        丢弃句柄）：set_label/get_label、set_ticks/get_ticks、remove（移除
        颜色条）可链式；get_ticks 子集 = 仅显式设置的 ticks（自动刻度渲染
        期计算 → None）。cax 仍忽略（colorbar 无独立轴模型——记录）；format
        不接受 Formatter 实例/callable（仅格式串——记录，后续批）。
    """
    target = ax
    if target is None and mappable is not None:
        target = getattr(mappable, 'axes', None)
    if target is None:
        target = _get_axes()
    return _apply_colorbar(target, kwargs)


def _cmap_name(cmap):
    """Colormap 名称归一：字符串直通、Colormap 对象取 .name、其余回退 'viridis'。

    2026-12-05 起 plt.get_cmap 返回 Colormap 对象（mpl 兼容）；渲染链路
    （Rust 侧）只认名称字符串，这里统一转换。
    """
    if isinstance(cmap, str):
        return cmap
    name = getattr(cmap, 'name', None)
    return name if isinstance(name, str) else 'viridis'


def get_cmap(name=None, lut=None):
    """获取 Colormap 对象（matplotlib.pyplot.get_cmap 兼容，quick win 10，2026-12-05）。

    返回 cm.Colormap 实例（支持 __call__/.colors/.resampled）；未知名会触发
    UserWarning 并回退 'viridis'（Rust 后端原本是静默回退，此处显式化）。
    渲染链路需要名称字符串时用对象的 .name 属性或 _cmap_name() 辅助。
    """
    from .cm import Colormap, KNOWN_CMAPS
    if isinstance(name, Colormap):
        return name
    if name is None:
        # P0-7：mpl get_cmap(None) → rcParams['image.cmap']（pyplot.py:2731 实证）
        name = rcParams['image.cmap']
    name = str(name)
    if name not in KNOWN_CMAPS:
        warnings.warn(
            f"'{name}' is not a known colormap; falling back to 'viridis'",
            stacklevel=2,
        )
        name = 'viridis'
    return Colormap(name, lut if lut else 256)


# ==================== Axes 类补丁 ====================

def _patch_axes_get_gridspec():
    """为 Rust Axes 类添加 get_gridspec() 支持。
    
    这是 matplotlib 兼容接口，用于获取子图所在的网格布局对象。
    返回的 GridSpec 支持 gs[row, col] 和 gs[row_start:row_end, col_start:col_end] 语法。
    """
    from . import rsplotlib as _rs
    from .layout.gridspec import GridSpec
    
    def _get_gridspec(self):
        # 获取 Axes 所属的 Figure
        try:
            # 获取当前 figure
            fig = _get_figure()
            if fig is None:
                return None
            
            # 检查 figure 是否有 nrows 和 ncols 方法
            if hasattr(fig, 'nrows') and callable(fig.nrows):
                nrows = fig.nrows()
            else:
                nrows = 1
            
            if hasattr(fig, 'ncols') and callable(fig.ncols):
                ncols = fig.ncols()
            else:
                ncols = 1
            
            # 获取 figure 的边界信息
            if hasattr(fig, 'subplot_left') and callable(fig.subplot_left):
                left = fig.subplot_left()
            else:
                left = None
            
            if hasattr(fig, 'subplot_right') and callable(fig.subplot_right):
                right = fig.subplot_right()
            else:
                right = None
            
            if hasattr(fig, 'subplot_bottom') and callable(fig.subplot_bottom):
                bottom = fig.subplot_bottom()
            else:
                bottom = None
            
            if hasattr(fig, 'subplot_top') and callable(fig.subplot_top):
                top = fig.subplot_top()
            else:
                top = None
            
            # 获取间距信息
            if hasattr(fig, 'subplot_wspace') and callable(fig.subplot_wspace):
                wspace = fig.subplot_wspace()
            else:
                wspace = None
            
            if hasattr(fig, 'subplot_hspace') and callable(fig.subplot_hspace):
                hspace = fig.subplot_hspace()
            else:
                hspace = None
            
            # 获取宽度和高度比例
            if hasattr(fig, 'width_ratios') and callable(fig.width_ratios):
                width_ratios = fig.width_ratios()
            else:
                width_ratios = None
            
            if hasattr(fig, 'height_ratios') and callable(fig.height_ratios):
                height_ratios = fig.height_ratios()
            else:
                height_ratios = None
            
            # 创建一个 GridSpec 对象，使用 figure 的边界信息
            gs = GridSpec(nrows, ncols, left=left, right=right, bottom=bottom, top=top, wspace=wspace, hspace=hspace, width_ratios=width_ratios, height_ratios=height_ratios)
            return gs
        except Exception:
            # 如果获取失败，返回一个默认的 GridSpec
            return GridSpec(1, 1)
    
    _rs.Axes.get_gridspec = _get_gridspec


def _patch_axes_remove():
    """为 Rust Axes 类添加 remove() 支持。
    
    这是 matplotlib 兼容接口，用于从 Figure 中移除当前 Axes。
    """
    from . import rsplotlib as _rs
    
    def _remove(self):
        # 从 Figure 中移除当前 Axes
        try:
            # 尝试获取当前 figure
            fig = _get_figure()
            if fig is None:
                return
            
            # 检查当前 axes 是否在 figure 中
            if self in fig.get_axes():
                # 使用 figure 的 remove_axes 方法
                if hasattr(fig, 'remove_axes'):
                    fig.remove_axes(self)
        except Exception:
            pass
    
    _rs.Axes.remove = _remove


# ==================== Figure 类补丁 ====================

def _patch_figure_extras():
    """为 Rust Figure 类添加 patch/canvas/add_artist/get_facecolor 支持。

    rs_test 实证：
    - fig.patch.set_facecolor("black")（colored-plot/dungeon/dyson-hatching/
      waterfall-3d/defaults-step-3 等 4+ 脚本）——Figure 无 patch 属性；
    - fig.canvas.get_renderer()（text-alignment）——canvas 句柄；
    - fig.add_artist(con)（annotation-zoom）——figure 级 artist 添加；
    - fig.get_facecolor()（colorspec 等）——当前 facecolor 读取。
    纯 Python 句柄补丁（pyclass 不可 setattr 时用包装函数 + 类级赋值）。
    """
    from . import rsplotlib as _rs

    # ---- Figure.patch（背景矩形句柄）----
    class _FigurePatchStub:
        """fig.patch 返回的最小句柄：set/get_facecolor（写入 figure 侧）。"""

        def __init__(self, fig):
            self._fig = fig

        def set_facecolor(self, c):
            try:
                self._fig.set_facecolor(_fig_facecolor_str(c))
            except Exception:
                pass
            return None

        def get_facecolor(self):
            try:
                return self._fig.get_facecolor()
            except Exception:
                return (1.0, 1.0, 1.0, 1.0)

        def set_visible(self, visible):
            return None

        def get_visible(self):
            return True

    def _fig_facecolor_str(c):
        """颜色值 → str（Figure.set_facecolor 仅收 &str——tuple/list 归一）。"""
        if isinstance(c, str):
            return c
        if isinstance(c, (list, tuple)):
            n = len(c)
            if n >= 3:
                r = int(max(0, min(1, float(c[0])) * 255))
                g = int(max(0, min(1, float(c[1])) * 255))
                b = int(max(0, min(1, float(c[2])) * 255))
                if n == 4:
                    return f'rgba({r},{g},{b},{float(c[3])})'
                return f'rgb({r},{g},{b})'
        return 'white'

    # ---- Figure.suptitle OO 包装（polar-patterns.py:101 实证：fig.suptitle
    # ("...", family="Roboto", weight="bold", size="xx-large")——Rust 仅收
    # text/pad/fontweight/fontstyle/variant，family/weight/size/ha/x/y 致
    # TypeError。模块级 suptitle 已修但 OO 路径不经它；此处同款吸收转发）。
    _orig_fig_suptitle = _rs.Figure.suptitle

    def _fig_suptitle(self, text, pad=5.0, **kwargs):
        fontweight = kwargs.pop('fontweight', None)
        fontstyle = kwargs.pop('fontstyle', None)
        variant = kwargs.pop('variant', None)
        _weight_alias = kwargs.pop('weight', None)
        if _weight_alias is not None and fontweight is None:
            fontweight = _normalize_fontweight(_weight_alias)
        kwargs.pop('family', None)   # 子集记录（渲染端无字体族通道）
        kwargs.pop('size', kwargs.pop('fontsize', None))
        kwargs.pop('ha', kwargs.pop('horizontalalignment', None))
        kwargs.pop('va', kwargs.pop('verticalalignment', None))
        kwargs.pop('x', None)
        kwargs.pop('y', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"Figure.suptitle: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        return _orig_fig_suptitle(self, _render_mathtext(str(text)), pad,
                                 fontweight=fontweight, fontstyle=fontstyle,
                                 variant=variant)

    _rs.Figure.suptitle = _fig_suptitle

    # ---- Figure.get_figwidth/get_figheight（ruler.py:56 实证
    # self.fig.get_figwidth() * inch——Rust Figure 无此方法；mpl 语义
    # get_size_inches()[0]/[1]。get_size_inches 已存在（探测实证
    # (6.4, 4.8)）——取其分量。
    if not hasattr(_rs.Figure, 'get_figwidth'):
        def _fig_get_figwidth(self):
            try:
                return float(self.get_size_inches()[0])
            except Exception:
                return 6.4

        def _fig_get_figheight(self):
            try:
                return float(self.get_size_inches()[1])
            except Exception:
                return 4.8

        _rs.Figure.get_figwidth = _fig_get_figwidth
        _rs.Figure.get_figheight = _fig_get_figheight

    if not hasattr(_rs.Figure, 'patch'):
        _rs.Figure.patch = property(lambda self: _FigurePatchStub(self))

    # ---- Figure.transSubfigure（transforms-hist 系列实证：真 mpl 3.11.2 的
    # axes/_base.py:897 set_figure 读 fig.transSubfigure——rsplotytest Figure
    # 此前无此属性致 AttributeError，mpl_toolkits.axisartist/floating_axes
    # 链全断。语义对齐真 mpl：subfigure 变换（无嵌套 subfigure 时恒等，
    # 等同 transFigure）。
    if not hasattr(_rs.Figure, 'transSubfigure'):
        _rs.Figure.transSubfigure = property(
            lambda self: getattr(self, 'transFigure', None))

    # ---- Figure.get_facecolor ----
    if not hasattr(_rs.Figure, 'get_facecolor'):
        _orig_get_facecolor = None

        def _fig_get_facecolor(self):
            # Rust 侧无 get_facecolor 字段访问——尝试经 set 通道不可行；
            # 返回默认白（子集记录：facecolor 读取未接线渲染端）
            return (1.0, 1.0, 1.0, 1.0)

        _rs.Figure.get_facecolor = _fig_get_facecolor

    # ---- Figure.canvas（Renderer 句柄）----
    class _FigureCanvasStub:
        """fig.canvas 返回的最小句柄：get_renderer/draw/copy_from_bbox/事件连接。

        mpl_connect/mpl_disconnect（interactive-loupe.py:58-59 实证）：
        Agg 后端无交互事件循环——连接方法记录回调但永不触发（no-op 语义），
        保证脚本构造期不崩；动画/交互渲染不在子集范围内。
        """

        def __init__(self, fig):
            self._fig = fig
            self._callbacks = {}

        def get_renderer(self):
            return _FigureRendererStub()

        def draw(self):
            return None

        def copy_from_bbox(self, bbox=None):
            return None

        def restore_region(self, region):
            return None

        def flush_events(self):
            return None

        def start_event_loop(self):
            return None

        def mpl_connect(self, event, func):
            self._callbacks.setdefault(event, []).append(func)
            return len(self._callbacks[event]) - 1

        def mpl_disconnect(self, cid):
            # cid 为 mpl_connect 返回的整数索引——移除对应回调（容错缺失）
            for callbacks in self._callbacks.values():
                if 0 <= cid < len(callbacks):
                    callbacks.pop(cid)
                    return
            return None

        def button_press_event(self, *args, **kwargs):
            """手动触发按钮按下事件（测试/脚本驱动用）。"""
            for cb in self._callbacks.get('button_press_event', []):
                try:
                    cb(*args, **kwargs)
                except Exception:
                    pass

        def motion_notify_event(self, *args, **kwargs):
            for cb in self._callbacks.get('motion_notify_event', []):
                try:
                    cb(*args, **kwargs)
                except Exception:
                    pass

        def key_press_event(self, *args, **kwargs):
            for cb in self._callbacks.get('key_press_event', []):
                try:
                    cb(*args, **kwargs)
                except Exception:
                    pass

    class _FigureRendererStub:
        """renderer 句柄：get_text_width_height 等度量占位。"""

        def get_text_width_height_descent(self, s, prop, ismath):
            # 粗近似：字符数 × fontsize × 0.6 / 72（点→英寸）
            try:
                fontsize = float(getattr(prop, 'get_size', lambda: 10.0)())
            except Exception:
                fontsize = 10.0
            w = len(str(s)) * fontsize * 0.6 / 72.0
            return (w, fontsize / 72.0, fontsize / 72.0 * 1.25)

        get_text_width_height = lambda self, s, prop, ismath: self.get_text_width_height_descent(s, prop, ismath)[:2]

        get_width_height = lambda self, s, prop, ismath: self.get_text_width_height_descent(s, prop, ismath)[:2]

    if not hasattr(_rs.Figure, 'canvas'):
        _rs.Figure.canvas = property(lambda self: _FigureCanvasStub(self))

    # ---- Figure.add_artist ----
    if not hasattr(_rs.Figure, 'add_artist'):
        def _fig_add_artist(self, artist):
            # figure 级 artist（ConnectionPatch 等）：子集——经首个 axes 的
            # add_artist 通道落地（无独立 figure artist 列表）
            try:
                axes = self.get_axes()
                if axes:
                    axes[0].add_artist(artist)
            except Exception:
                pass
            return artist

        _rs.Figure.add_artist = _fig_add_artist

    # ---- Figure.gca（raster-vector.py:15 实证：新建 Figure 上 fig.gca()）----
    if not hasattr(_rs.Figure, 'gca'):
        def _fig_gca(self):
            """mpl Figure.gca：返回活动 Axes；无则创建（等价 add_subplot(1,1,1)）。

            子集近似：取 get_axes() 最后创建的轴（创建序 ≈ 活动序）；
            图形注册表/全局当前态未接线——单图测试场景语义等价。
            """
            try:
                axes = self.get_axes()
            except Exception:
                axes = []
            if axes:
                return axes[-1]
            return self.add_subplot(1, 1, 1)

        _rs.Figure.gca = _fig_gca


def _patch_figure_add_subplot():
    """为 Rust Figure 类添加 add_subplot(nrows, ncols, index) 支持。"""
    from . import rsplotlib as _rs

    _orig_add_subplot = _rs.Figure.add_subplot

    def _add_subplot(self, *args, **kwargs):
        if len(args) == 0:
            # matplotlib: add_subplot() 等价于 add_subplot(1, 1, 1)
            args = (1, 1, 1)
        # 3D 路由（projection='3d'）：与 plt.subplot 同款——创建 Axes3D 推入
        # axes3d_list（渲染分派靠该列表非空）。此前 add_subplot(projection='3d')
        # 误创建 2D Axes（无 plot_surface/scatter3d/view_init 等方法）。
        projection = kwargs.pop('projection', None)
        if projection is not None and str(projection).lower() == '3d':
            if len(args) == 1 and isinstance(args[0], int) and not isinstance(args[0], bool):
                # 三位整数形式（如 131）：拆成 (nrows, ncols, index)
                pos = args[0]
                if 100 <= pos <= 999:
                    args = (pos // 100, (pos // 10) % 10, pos % 10)
                else:
                    args = (1, 1, 1)
            elif len(args) == 3:
                pass  # 已是 (nrows, ncols, index)
            else:
                args = (1, 1, 1)
            nrows, ncols, index = args
            if isinstance(index, tuple):
                index = index[0] if index else 1
            ax = self.add_subplot_3d(nrows, ncols, index)
            if kwargs:
                # Axes3D 无 .set()——逐个 setattr 常用属性（title/labels/limits）
                for k, v in kwargs.items():
                    setter = f'set_{k}'
                    if hasattr(ax, setter):
                        getattr(ax, setter)(v)
            return ax
        if len(args) == 1:
            ax = _orig_add_subplot(self, args[0])
        elif len(args) == 3:
            nrows, ncols, index = args
            if isinstance(index, tuple):
                indices = [i - 1 for i in index]
                row_start = indices[0] // ncols
                row_end = indices[-1] // ncols + 1
                col_start = indices[0] % ncols
                col_end = indices[-1] % ncols + 1
            else:
                index_0 = index - 1
                row_start = index_0 // ncols
                row_end = row_start + 1
                col_start = index_0 % ncols
                col_end = col_start + 1
            # 2026-12-20 修复（irregular_layout 位置重叠根因）：此前 gridspec=None
            # 令 Rust SubplotSpec::new 以 num_rows=row_end.max(1) / num_cols=col_end.max(1)
            # 兜底——add_subplot(2,2,3) 的 num_rows=1（应 2）、add_subplot(2,2,(1,2) 的
            # num_cols=2 但 num_rows=1——三个子图位置全部算错并重叠。现传正确 GridSpec
            # （nrows/ncols 权威），Rust get_position 走 gridspec=Some 分支按行高/列宽比例
            # 正确计算（与 mpl add_subplot 网格语义一致）。
            from .layout.gridspec import GridSpec, SubplotSpec
            gs = GridSpec(nrows, ncols)
            # 2026-12-20：传 Python GridSpec 包装对象（非 gs._impl Rust 对象）——
            # SubplotSpec.__init__ 内部访问 gridspec._impl 取 Rust 实现；此前传
            # gs._impl（Rust GridSpec 无 _impl 属性）→ AttributeError。
            spec = SubplotSpec(gs, row_start, row_end, col_start, col_end)
            ax = _orig_add_subplot(self, spec)
        else:
            raise TypeError(
                f"add_subplot() takes 1 or 3 positional arguments but {len(args)} were given"
            )
        # matplotlib: 余下关键字作为 Axes 属性，经 ax.set(**kwargs) 应用
        if kwargs:
            ax.set(**kwargs)
        return ax

    _rs.Figure.add_subplot = _add_subplot

    # 第十二批：保存 Rust Figure.colorbar 方法（委派目标——与
    # _orig_add_subplot 同款模式——Rust 方法实实现后 stub 不再重复
    # 目标解析 + _apply_colorbar 旧路径）。
    _orig_fig_colorbar = _rs.Figure.colorbar

    def _fig_colorbar(self, mappable=None, cax=None, ax=None, use_gridspec=True, **kwargs):
        """在目标子图上启用颜色条（第十二批：委派 Rust Figure.colorbar——
        目标解析 ax > mappable.axes > 当前轴 + 返回 ColorbarHandle（mpl
        返回 Colorbar）；cax/use_gridspec 吸收——未接线——记录；
        location/orientation/shrink/aspect/pad/fraction/label/extend/ticks/
        format 直通——format 支持 str 或 callable/Formatter（enable 期刻度
        标签预计算）。"""
        return _orig_fig_colorbar(self, mappable=mappable, ax=ax, **kwargs)

    _rs.Figure.colorbar = _fig_colorbar

    # add_axes kwargs 兼容补丁：吸收 frameon/xlim/ylim/aspect/facecolor 等
    # matplotlib 常见 kwargs，调用 Rust add_axes 后再 setattr 到 Axes。
    _orig_add_axes = _rs.Figure.add_axes

    def _add_axes(self, *args, **kwargs):
        # 吸收常见 kwargs（Rust add_axes 签名不接受这些）
        frameon = kwargs.pop('frameon', None)
        xlim = kwargs.pop('xlim', None)
        ylim = kwargs.pop('ylim', None)
        aspect = kwargs.pop('aspect', None)
        facecolor = kwargs.pop('facecolor', None)
        xticks = kwargs.pop('xticks', None)
        yticks = kwargs.pop('yticks', None)
        zorder = kwargs.pop('zorder', None)
        projection = kwargs.pop('projection', None)

        # 调用原始 add_axes（支持 rect 形态或四参形态）
        ax = _orig_add_axes(self, *args, projection=projection, **kwargs)

        # 应用吸收的 kwargs 到 Axes
        if frameon is not None and hasattr(ax, 'patch'):
            # frameon=False → 隐藏 axes 边框（spines），而非 patch.visible
            try:
                if not frameon:
                    for side in ('top', 'bottom', 'left', 'right'):
                        spine = ax.spines.get(side)
                        if spine is not None and hasattr(spine, 'set_visible'):
                            spine.set_visible(False)
            except Exception:
                pass
        if xlim is not None:
            ax.set_xlim(xlim)
        if ylim is not None:
            ax.set_ylim(ylim)
        if aspect is not None:
            ax.set_aspect(aspect)
        if facecolor is not None and hasattr(ax, 'patch'):
            ax.patch.set_facecolor(facecolor)
        if xticks is not None:
            ax.set_xticks(xticks)
        if yticks is not None:
            ax.set_yticks(yticks)
        if zorder is not None:
            ax.set_zorder(zorder)

        return ax

    _rs.Figure.add_axes = _add_axes


class _SecondaryAxis:
    """secondary_xaxis / secondary_yaxis 返回的副轴句柄。

    副轴本身不新建坐标系，仅由 Rust 后端在主轴对侧按变换后的刻度绘制刻度线/刻度值。
    此对象持有父 Axes 引用与轴向 ('x'/'y')，让 set_xlabel/set_ylabel 把轴标签回写到
    Rust；其余未实现的链式调用（set_xticks / tick_params 等）由 __getattr__ 吸收为空操作。
    """

    def __init__(self, parent=None, which='x'):
        self._parent = parent
        self._which = which

    def _set_label(self, label):
        if self._parent is not None:
            self._parent.set_secondary_label(self._which, _render_mathtext(str(label)))
        return None

    def set_xlabel(self, label, *args, **kwargs):
        return self._set_label(label)

    def set_ylabel(self, label, *args, **kwargs):
        return self._set_label(label)

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None
        return _noop


class _ScalarMappable:
    """colorbar 所需的可映射句柄（近似）。持有绘制所在的 Axes 引用，
    供 Figure.colorbar 在未显式传 ax 时定位目标子图。

    imshow/imshow 返回句柄的常用方法子集（interactive-loupe.py:103 等
    实证 set_extent；colormap-diverging 等实证 set_clim/set_array）：
    记录到实例属性，渲染端是否消费由创建方决定（子集）。
    """

    def __init__(self, ax):
        self.axes = ax
        self._extent = None
        self._array = None
        self._vmin = None
        self._vmax = None
        self._cmap = None
        self._norm = None

    def set_extent(self, extent=None):
        if extent is not None:
            self._extent = tuple(float(v) for v in extent)
        return self._extent

    def get_extent(self):
        return self._extent

    def set_array(self, A):
        self._array = A
        return None

    def get_array(self):
        return self._array

    def set_clim(self, vmin=None, vmax=None):
        if vmin is not None:
            self._vmin = float(vmin)
        if vmax is not None:
            self._vmax = float(vmax)
        return None

    def get_clim(self):
        return (self._vmin, self._vmax)

    def set_cmap(self, cmap):
        self._cmap = cmap
        return None

    def get_cmap(self):
        return self._cmap

    def set_norm(self, norm):
        self._norm = norm
        return None

    def get_norm(self):
        return self._norm

    def set_clip_path(self, path, transform=None):
        """裁剪路径（interactive-loupe.py 实证：image.set_clip_path(circle_bg)。

        子集：记录到实例属性——Rust 渲染管线暂无 clip 通道，不崩即可。
        """
        self._clip_path = (path, transform)
        return None

    def get_clip_path(self):
        return getattr(self, '_clip_path', None)

    def set_clip_on(self, clip_on):
        self._clip_on = bool(clip_on)
        return None

    def get_clip_on(self):
        return getattr(self, '_clip_on', True)


def _norm_vminmax(norm, vmin, vmax):
    """从 matplotlib Normalize/LogNorm 对象取 vmin/vmax（显式 vmin/vmax 优先）。"""
    if norm is not None:
        if vmin is None:
            vmin = getattr(norm, 'vmin', None)
        if vmax is None:
            vmax = getattr(norm, 'vmax', None)
    return vmin, vmax


def _norm_kind(norm):
    """返回归一化类型标记 'linear' / 'log'，供 Rust 侧选择上色与颜色条刻度方式。

    识别 rsplotlib.colors.Normalize/LogNorm（带 _norm_kind 属性）以及字符串
    'log' / 'linear'；其余（含 None）默认线性。
    """
    if norm is None:
        return 'linear'
    if isinstance(norm, str):
        return 'log' if norm.strip().lower() == 'log' else 'linear'
    kind = getattr(norm, '_norm_kind', None)
    return kind if kind in ('linear', 'log') else 'linear'


def _seq_minmax(a):
    """序列/数组的 (min, max)，无法解析时返回 (None, None)。"""
    if a is None:
        return None, None
    try:
        if hasattr(a, 'min') and hasattr(a, 'max'):
            return float(a.min()), float(a.max())
    except (TypeError, ValueError):
        pass
    lst = _to_list(a)
    if isinstance(lst, (list, tuple)) and lst:
        try:
            nums = [float(v) for v in lst]
            return min(nums), max(nums)
        except (TypeError, ValueError):
            return None, None
    return None, None


def _flatten_numeric(a):
    """任意嵌套序列/ndarray → 一维 float 列表（集合 array/C 通道用）。"""
    if a is None:
        return []
    if hasattr(a, 'tolist'):
        a = a.tolist()
    out = []

    def _walk(x):
        if isinstance(x, (list, tuple)):
            for v in x:
                _walk(v)
        else:
            out.append(float(x))

    _walk(a)
    return out


def _shape2(c):
    """(m, n) 形状推断（嵌套列表/ndarray——mesh 集合用）。"""
    if hasattr(c, 'shape') and len(c.shape) == 2:
        return int(c.shape[0]), int(c.shape[1])
    if isinstance(c, (list, tuple)) and c and isinstance(c[0], (list, tuple)):
        return len(c), len(c[0])
    raise ValueError('expected 2-D data for mesh collection')


def _broadcast_grid(g, rows, cols):
    """网格坐标广播规整 → (rows, cols) 嵌套 float 列表。

    支持：标量（恒定网格）/ 长度 rows 或 cols 的一维 / (rows, cols) 二维。
    """
    if hasattr(g, 'tolist'):
        g = g.tolist()
    if isinstance(g, (int, float)):
        return [[float(g)] * cols for _ in range(rows)]
    if isinstance(g, (list, tuple)):
        if g and isinstance(g[0], (list, tuple)):
            if len(g) != rows or any(len(r) != cols for r in g):
                raise ValueError('grid has wrong shape')
            return [[float(v) for v in r] for r in g]
        vals = [float(v) for v in g]
        if len(vals) == rows:  # 行坐标（沿 y）
            return [[v] * cols for v in vals]
        if len(vals) == cols:  # 列坐标（沿 x）
            return [list(vals) for _ in range(rows)]
    raise ValueError('grid coordinate has unsupported shape')


def _patch_axes():
    """为 Rust Axes 类添加 Python 级别的 API 兼容补丁。"""
    from . import rsplotlib as _rs

    # Rust pyclass 方法 docstring 快照：下方补丁赋值会以无 doc 的 Python 函数
    # 遮蔽同名 Rust 方法（help()/__doc__ 变空）——函数尾统一回填保持可发现性。
    _rust_method_docs = {}
    for _name in dir(_rs.Axes):
        _attr = getattr(_rs.Axes, _name)
        if callable(_attr) and getattr(_attr, "__doc__", None):
            _rust_method_docs[_name] = _attr.__doc__

    # secondary_xaxis / secondary_yaxis: 在主轴对侧绘制变换后的刻度（见 _SecondaryAxis）。
    # functions 为 (forward, inverse) 元组或单个可调用；forward 把主轴数据映射到副轴刻度值。
    def _parse_secondary_functions(functions):
        forward = None
        inverse = None
        if isinstance(functions, (tuple, list)):
            if len(functions) >= 1:
                forward = functions[0]
            if len(functions) >= 2:
                inverse = functions[1]
        elif callable(functions):
            forward = functions
        if not callable(forward):
            def forward(v):
                return v
        if not callable(inverse):
            inverse = None
        return forward, inverse

    def _secondary_xaxis(self, location=None, functions=None, *args, **kwargs):
        forward, inverse = _parse_secondary_functions(functions)
        loc = location if isinstance(location, str) else 'top'
        self.register_secondary_axis('x', loc, forward, inverse)
        return _SecondaryAxis(self, 'x')

    def _secondary_yaxis(self, location=None, functions=None, *args, **kwargs):
        forward, inverse = _parse_secondary_functions(functions)
        loc = location if isinstance(location, str) else 'right'
        self.register_secondary_axis('y', loc, forward, inverse)
        return _SecondaryAxis(self, 'y')

    _rs.Axes.secondary_xaxis = _secondary_xaxis
    _rs.Axes.secondary_yaxis = _secondary_yaxis

    def _get_projection(self):
        return self.get_projection()

    _rs.Axes.projection = property(_get_projection)

    # plot: 支持单参数 ax.plot(y)、格式字符串 ax.plot(y, 'o')/ax.plot(x, y, 'o:r')
    # 以及一次多条线 ax.plot(x1, y1, fmt1, x2, y2, ...)。
    _orig_plot = _rs.Axes.plot

    def _plot(self, *args, **kwargs):
        _map_aliases(kwargs)
        if isinstance(kwargs.get('label'), str):
            kwargs['label'] = _render_mathtext(kwargs['label'])
        # tuple/list 颜色归一（anatomy.py 实证：c=(0.25,0.25,1.0)——Rust
        # plot 仅收 &str；归一为 'rgb(r,g,b)'/'rgba(r,g,b,a)' 串，内联实现
        # 避免依赖 _patch_axes 作用域的 _to_color_string）。

        def _color_str(c):
            if isinstance(c, str):
                return c
            if isinstance(c, (list, tuple)):
                n = len(c)
                if n >= 3:
                    r = int(max(0, min(1, float(c[0])) * 255))
                    g = int(max(0, min(1, float(c[1])) * 255))
                    b = int(max(0, min(1, float(c[2])) * 255))
                    if n == 4:
                        return f'rgba({r},{g},{b},{float(c[3])})'
                    return f'rgb({r},{g},{b})'
            return c
        for _ck in ('c', 'color'):
            _cv = kwargs.get(_ck)
            if isinstance(_cv, (list, tuple)):
                kwargs[_ck] = _color_str(_cv)
        pairs, _ = _parse_plot_args(args, kwargs)
        # 标量 x/y 归一（step-5.py 实证 ax.plot(1, 0, ">k", clip_on=False)
        # ——标量 int 进入后续 list() 迭代致 "'int' object is not
        # iterable"；mpl plot 标量语义 = 单点）。
        pairs = [(
            [x] if not hasattr(x, '__iter__') or isinstance(x, (int, float))
            else x,
            [y] if not hasattr(y, '__iter__') or isinstance(y, (int, float))
            else y,
            fmt) for x, y, fmt in pairs]
        lines = []
        markevery = kwargs.get('markevery')
        # 2026-12-31：clip_on 接线（mpl Artist.set_clip_on——创建后经句柄应用）。
        # pop 避免落 Rust 层未支持键告警；None（未指定）→ 保持默认 true。
        clip_on = kwargs.pop('clip_on', None)
        # 2026-12-31：clip_path 接线（mpl Artist.set_clip_path——创建后经句柄应用）。
        # None（未指定）→ 无自定义裁剪（默认）。
        clip_path = kwargs.pop('clip_path', None)
        # zorder 接线（zorder-plots.py 实证：plot(..., zorder=100)——Rust plot
        # 签名无此参；创建后经 Line2D 句柄 set_zorder 应用——与 clip_on 同款模式）。
        zorder = kwargs.pop('zorder', None)
        for x, y, fmt in pairs:
            call_kwargs = dict(kwargs)
            if fmt:
                # fmt 解析出的样式作为默认值，不覆盖用户显式传入的关键字参数。
                # 容错：非法/子集外 fmt 降级为空解析（同模块级路径——rs_test
                # 不可改，解析失败不崩脚本）。
                try:
                    _fmt_parsed = _parse_fmt(fmt)
                except ValueError:
                    _fmt_parsed = {}
                for key, value in _fmt_parsed.items():
                    call_kwargs.setdefault(key, value)
            # 样式数值字符串归一（marker.py:259-260 实证 mew="1"/mec="black"
            # ——Rust plot markeredgewidth 形参 Option<f64> 收字符串致
            # "must be real number, not str"）。**必须在 if fmt 块外**：
            # marker.py 的 plot 调用无 fmt 位置参（仅显式 kwargs），此前
            # 归一在块内致无 fmt 路径未覆盖（复测实证仍失败）。每循环
            # call_kwargs 独立——无条件归一。
            _normalize_style_numbers(call_kwargs)
            # 日期坐标：datetime/date 序列的 x 转为自 1970-01-01 起天数的 float。
            xnum = _maybe_dates_to_num(x)
            if xnum is not None:
                x = xnum
            # 分类坐标：字符串 x/y 映射到 0,1,2,... 位置，字符串作为刻度标签。
            x, x_tick_labels = _categorical(x)
            y, y_tick_labels = _categorical(y)
            # 过滤掉 Rust 层不支持的关键字参数
            # （alpha 已落地——P0-10，2026-12-05，移出过滤清单；markevery 仍由
            # 本补丁以 折线+scatter 方式处理）
            # markevery 由本补丁折线+scatter 方式处理；dash_capstyle/
            # markeredgewidth/mec/me 等 Line2D 样式键 Rust plot 签名无
            # （advanced-linestyles.py:17 dash_capstyle / marker.py:180
            # markeredgewidth 实证）——吸收忽略（子集：渲染端不消费）。
            # 过滤清单对照 Rust plot 签名（axes.rs:3390-3410 实证）：
            # Rust 实收 fmt/label/color/linestyle/marker/linewidth/lw/c/ls/
            # markersize/markeredgewidth/markerfacecolor/markeredgecolor/
            # solid_capstyle/alpha——这些键 **不得**过滤（v12 批曾误滤
            # marker/markersize/markeredgewidth/markerfacecolor/
            # markeredgecolor/solid_capstyle——按"Rust 无此参"错误假设加入，
            # 致 semilogx/plot fmt='ro' 的 marker 静默丢失，
            # test_semilog_plot 实证 get_marker() None != 'o'）。
            # 仅过滤 Rust 签名确无的 Line2D 样式键。
            unsupported_args = {'markevery', 'dash_capstyle', 'capstyle',
                               'dash_patheffects', 'path_effects',
                               'agg_filter', 'animation_frame',
                               'figure', 'axes', 'units', 'label',
                               # v12 批（defaults-step-5.py transform= /
                               # reference/line.py:198 antialiased= /
                               # rasterized= 实证——Rust plot 签名确无）
                               'antialiased', 'rasterized', 'transform',
                               'visible', 'picker', 'scalex',
                               'scaley', 'axes_locator',
                               'clip_on', 'clip_path', 'contains',
                               # mpl 别名但 Rust 签名无独立形参（mew/me/mfc/
                               # ms 等简写——由 fmt 解析或全称通道覆盖）
                               'mew', 'me', 'mfc', 'ms'}
            # label 需保留（图例收集依赖）——移出过滤清单单独透传
            _lbl_keep = call_kwargs.pop('label', None)
            call_kwargs = {k: v for k, v in call_kwargs.items() if k not in unsupported_args}
            if _lbl_keep is not None:
                call_kwargs['label'] = _lbl_keep
            # drawstyle：steps-pre/mid/post 阶梯点展开（mpl 语义）
            drawstyle = call_kwargs.pop('drawstyle', None)
            if drawstyle and len(x) == len(y) and len(x) > 1:
                x, y = _expand_drawstyle(x, y, drawstyle)
            # 如果有 markevery，先去掉 marker 只画折线，然后用 scatter 单独绘制标记点
            if markevery is not None and call_kwargs.get('marker'):
                # 保存 marker 相关参数
                marker = call_kwargs.pop('marker')
                markersize = call_kwargs.pop('markersize', 6)
                markerfacecolor = call_kwargs.pop('markerfacecolor', None)
                markeredgecolor = call_kwargs.pop('markeredgecolor', None)
                linecolor = call_kwargs.get('color', None)
                # 画折线（不带 marker）
                lines.append(_orig_plot(self, x, y, **call_kwargs))
                # 用 scatter 绘制每隔 markevery 的标记点
                x_list = x if isinstance(x, list) else list(x)
                y_list = y if isinstance(y, list) else list(y)
                # markevery 全形态归一（mpl 语义）：int 步长 / 列表显式
                # 索引（lissajous.py:34 实证 markevery=[-1]——负索引取末点）/
                # tuple (start, stride)。此前 range(0, n, markevery) 收列表
                # 致 "'list' object cannot be interpreted as an integer"。
                _mv = markevery
                if isinstance(_mv, (list, tuple)):
                    if _bi_mod.len(_mv) == 2 and all(isinstance(_v, int) for _v in _mv) \
                            and _mv[1] != 0 and not isinstance(_mv[0], (list, tuple)):
                        # (start, stride) 形态（mpl Line2D markevery 二参语义）
                        _st, _sp = _mv
                        if _sp > 0:
                            indices = list(range(_st % _bi_mod.max(len(x_list), 1),
                                            _bi_mod.len(x_list), _sp))
                        elif _sp < 0:
                            indices = list(range(_bi_mod.len(x_list) - 1,
                                            _sp, _sp))[-abs(_sp):] if False else \
                                [_bi_mod.len(x_list) - 1 + _sp * k
                                 for k in _bi_mod.range(_bi_mod.max(0, math.ceil(
                                     _bi_mod.len(x_list) / abs(_sp))))]
                        else:
                            indices = []
                    else:
                        # 显式索引列表（负索引取末——[-1] 实证；越界跳过）
                        _n_mv = _bi_mod.len(x_list)
                        indices = [(_v + _n_mv) if _v < 0 else _v
                                   for _v in _mv if -_n_mv <= _v < _n_mv]
                else:
                    _st_mv = _bi_mod.int(_mv) if not isinstance(_mv, int) else _mv
                    if _st_mv > 0:
                        indices = list(range(0, _bi_mod.len(x_list), _st_mv))
                    else:
                        indices = []
                if not indices:
                    indices = [_bi_mod.len(x_list) - 1] if x_list else []
                x_sub = [x_list[i] for i in indices]
                y_sub = [y_list[i] for i in indices]
                scatter_kwargs = {'marker': marker, 's': markersize ** 2}
                if markerfacecolor is not None:
                    scatter_kwargs['c'] = markerfacecolor
                elif linecolor is not None:
                    scatter_kwargs['c'] = linecolor
                if markeredgecolor is not None:
                    scatter_kwargs['edgecolor'] = markeredgecolor
                # P0-10：markevery 标记点同步 alpha（mpl：Line2D alpha 覆盖整条线含标记）
                if call_kwargs.get('alpha') is not None:
                    scatter_kwargs['alpha'] = call_kwargs['alpha']
                self.scatter(x_sub, y_sub, **scatter_kwargs)
            else:
                # 正常绘制（所有点都标记）
                lines.append(_orig_plot(self, x, y, **call_kwargs))
            if x_tick_labels is not None:
                self.set_xticks(list(range(len(x_tick_labels))), x_tick_labels)
            if y_tick_labels is not None:
                self.set_yticks(list(range(len(y_tick_labels))), y_tick_labels)
        # 2026-12-31：clip_on 应用到返回的 Line2D 句柄（mpl set_clip_on 语义）。
        if clip_on is not None:
            for line in lines:
                if hasattr(line, "set_clip_on"):
                    line.set_clip_on(bool(clip_on))
        # 2026-12-31：clip_path 应用到返回的 Line2D 句柄（mpl set_clip_path 语义）。
        if clip_path is not None:
            for line in lines:
                if hasattr(line, "set_clip_path"):
                    line.set_clip_path(clip_path)
        # zorder 应用到返回的 Line2D 句柄（mpl Line2D.set_zorder 语义）。
        if zorder is not None:
            for line in lines:
                if hasattr(line, "set_zorder"):
                    line.set_zorder(int(zorder))
        # matplotlib: plot() 返回 Line2D 列表, 支持 `l, = ax.plot(...)` 解包。
        return lines

    _rs.Axes.plot = _plot

    # hlines / vlines: Rust 层已支持批量, 直接转发（第二批 2026-12-05：
    # mpl 线段语义接线——xmin/xmax/ymin/ymax 此前被接受但丢弃，且旧转发
    # 与新 Rust 签名位置错位会把颜色串流入端点参数）
    _orig_hlines = _rs.Axes.hlines
    _orig_vlines = _rs.Axes.vlines

    def _hlines(self, y, xmin=None, xmax=None, color=None, linestyle=None, linewidth=None, **kwargs):
        _map_aliases(kwargs)
        y_arr = _to_list(y) if isinstance(y, (list, tuple)) or hasattr(y, 'tolist') else [y]
        return _orig_hlines(self, y_arr, _segment_endpoint(xmin), _segment_endpoint(xmax),
                            color, linestyle, linewidth)

    def _vlines(self, x, ymin=None, ymax=None, color=None, linestyle=None, linewidth=None, **kwargs):
        _map_aliases(kwargs)
        x_arr = _to_list(x) if isinstance(x, (list, tuple)) or hasattr(x, 'tolist') else [x]
        return _orig_vlines(self, x_arr, _segment_endpoint(ymin), _segment_endpoint(ymax),
                            color, linestyle, linewidth)

    _rs.Axes.hlines = _hlines
    _rs.Axes.vlines = _vlines

    # axhline / axvline kwargs 兼容（zorder-plots/colored-hist/advanced-
    # linestyles 等实证：ls=/lw=/zorder=/位置参数 xmin/xmax——Rust 签名
    # (y, color, linestyle, linewidth, xmin, xmax, alpha) 无别名无 zorder；
    # 补丁吸收别名 + zorder 后经 set_element_zorder 应用——与 fill_between
    # 同款模式）。
    _orig_axhline = _rs.Axes.axhline
    _orig_axvline = _rs.Axes.axvline

    def _axhline(self, y=None, xmin=0.0, xmax=1.0, **kwargs):
        _map_aliases(kwargs)
        color = kwargs.pop('color', kwargs.pop('c', None))
        linestyle = kwargs.pop('linestyle', kwargs.pop('ls', None))
        linewidth = kwargs.pop('linewidth', kwargs.pop('lw', None))
        alpha = kwargs.pop('alpha', None)
        zorder = kwargs.pop('zorder', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"axhline: unsupported keyword arguments {sorted(kwargs)} ignored",
                stacklevel=2)
        # 位置参数兼容：axhline(50, 0.05, 1, ...)——y 后的两个位置参数为
        # xmin/xmax（colored-hist.py 实证）；_axhline 签名只收 y，余下落
        # kwargs 不可行（位置参数）——经 *args 拦截。
        _orig_axhline(self, y, color, linestyle, linewidth, xmin, xmax, alpha)
        if zorder is not None and hasattr(self, 'set_element_zorder'):
            try:
                self.set_element_zorder(self.element_count - 1, int(zorder))
            except Exception:
                pass

    def _axvline(self, x=None, ymin=0.0, ymax=1.0, **kwargs):
        _map_aliases(kwargs)
        color = kwargs.pop('color', kwargs.pop('c', None))
        linestyle = kwargs.pop('linestyle', kwargs.pop('ls', None))
        linewidth = kwargs.pop('linewidth', kwargs.pop('lw', None))
        alpha = kwargs.pop('alpha', None)
        zorder = kwargs.pop('zorder', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"axvline: unsupported keyword arguments {sorted(kwargs)} ignored",
                stacklevel=2)
        _orig_axvline(self, x, color, linestyle, linewidth, ymin, ymax, alpha)
        if zorder is not None and hasattr(self, 'set_element_zorder'):
            try:
                self.set_element_zorder(self.element_count - 1, int(zorder))
            except Exception:
                pass

    _rs.Axes.axhline = _axhline
    _rs.Axes.axvline = _axvline

    # scatter: 支持 c/s 为数组、数值 c + cmap、RGB(A) 二维行数组
    _orig_scatter = _rs.Axes.scatter

    def _scatter(self, x, y, s=None, c=None, marker=None, label=None, alpha=1.0,
                 edgecolor=None, linewidth=None, **kwargs):
        # matplotlib data= 关键字：x/y 位置参数与 c/s 若为字符串键，从 data 中取值。
        data = kwargs.pop('data', None)
        if data is not None:
            x = _replace_from_data(x, data)
            y = _replace_from_data(y, data)
            c = _replace_from_data(c, data)
            s = _replace_from_data(s, data)
        # 复数名 edgecolors/linewidths 为 matplotlib 主用形式（OO API 以关键字传入），
        # 单数名 edgecolor/linewidth 既是别名、也是模块级 scatter() 路由过来的位置参数。
        edgecolors = kwargs.pop('edgecolors', None)
        linewidths = kwargs.pop('linewidths', None)
        if edgecolor is None:
            edgecolor = kwargs.pop('edgecolor', None)
        else:
            kwargs.pop('edgecolor', None)
        if linewidth is None:
            linewidth = kwargs.pop('linewidth', None)
        else:
            kwargs.pop('linewidth', None)
        edgecolor = _coerce_edgecolor(edgecolors if edgecolors is not None else edgecolor)
        linewidth = _coerce_linewidth(linewidths if linewidths is not None else linewidth)
        # 2026-12-19 修复（vswr_analyze.py colorbar 范围断点）：此前数值 c 数组走
        # 16 档量化单色 scatter 早退分支——在 set_mappable 之前 return，colorbar
        # 拿不到 (cmap, vmin, vmax) 而按 [0,1] 兜底。现统一走 _normalize_scatter →
        # scatter_multi（Rust 层真 colormap 逐点 RGB + mappable 记录），与模块级
        # plt.scatter 路径一致。
        # marker 整数归一（marker.py:180 实证 M 列表含整数 4/5/6/7——
        # mpl marker 码映射到符号；Rust &str 收整数致 TypeError）。
        # mpl marker 码表：0='.' 1',' 2'+' 3'x' 4'square' 5'diamond' ...
        # 本子集：整数→最近符号映射（'s'/'d'/'^'/'v'/'o'/'+'/'x'/'*'）。
        _MARKER_INT_MAP = {0: '.', 1: ',', 2: '+', 3: 'x', 4: 's', 5: 'd',
                           6: '^', 7: 'v', 8: '<', 9: '>', 10: '1', 11: '2',
                           12: '3', 13: '4', 14: '8', 15: 's', 16: 'p',
                           17: 'P', 18: '*', 19: 'h', 20: 'H', 21: '+',
                           22: 'x', 23: 'D', 24: 'd', 25: '|', 26: '_'}
        if isinstance(marker, int) and not isinstance(marker, bool):
            marker = _MARKER_INT_MAP.get(marker, 'o')
        elif marker is not None and not isinstance(marker, str):
            marker = str(marker)
        use_multi, args, mappable = _normalize_scatter(
            x, y, s, c, marker, label=label, alpha=alpha,
            edgecolor=edgecolor, linewidth=linewidth, kwargs=kwargs)
        if mappable is not None:
            self.set_mappable(*mappable)
        if use_multi:
            self.scatter_multi(*args)
        else:
            _orig_scatter(self, *args)
        from .collections import PathCollection
        return PathCollection(None)

    _rs.Axes.scatter = _scatter

    # imshow: 吸收 matplotlib 的 norm 参数（从 Normalize/LogNorm 取 vmin/vmax 与
    # 归一化类型），并返回可映射句柄供 fig.colorbar 使用。
    _orig_imshow = _rs.Axes.imshow

    def _imshow(self, x, cmap=None, aspect='equal', vmin=None, vmax=None,
                alpha=None, origin=None, interpolation=None, norm=None, extent=None, **kwargs):
        vmin, vmax = _norm_vminmax(norm, vmin, vmax)
        cmap = cmap or rcParams['image.cmap']  # P0-7：image.cmap
        # Colormap 对象 → 名称串（Rust imshow 仅接受 &str——plt.cm.get_cmap/
        # plt.cm.magma 等返回 Colormap 的实证消费面；_cmap_name 同款归一）。
        cmap = _cmap_name(cmap) if not isinstance(cmap, str) else cmap
        aspect = aspect or 'equal'
        # extent 直通（2026-12-13 接线——此前 **kwargs 静默吞掉：Rust Axes.imshow
        # 已加 extent 参（xlim/ylim 同步+bounds/渲染消费）——patch 层必须显式转发，
        # monkey-patch 遮蔽陷阱同款教训）。list→tuple 规范化：pyo3 的 (f64,f64,f64,f64)
        # 严格只接受 Python tuple、拒绝 list（TypeError——LineCollection segments 同款坑）。
        if extent is not None:
            try:
                extent = tuple(float(extent[i]) for i in range(4))
            except (TypeError, IndexError, ValueError):
                raise ValueError("extent 需要 (left, right, bottom, top) 四个数值")
        _orig_imshow(self, x, cmap=cmap, aspect=aspect, vmin=vmin, vmax=vmax,
                     alpha=alpha, origin=origin, interpolation=interpolation,
                     norm=_norm_kind(norm), extent=extent)
        return _ScalarMappable(self)

    _rs.Axes.imshow = _imshow

    # ecdf/fill：纯 Python 实现（mpl 语义对齐），路由到 plot/add_patch_data 既有通道。
    # _orig_plot_for_ecdf = _rs.Axes.plot

    def _ecdf(self, x, weights=None, *, complementary=False,
              orientation="vertical", compress=False, **kwargs):
        """mpl Axes.ecdf（3.8+）：经验累积分布函数阶梯线，返回 Line2D。

        纯 Python 实现：排序 x → 累计概率 → steps 阶梯线（drawstyle 由
        complementary/orientation 组合决定，与 mpl _axes.py:8131-8146 一致）。
        子集：sticky_edges 未接线；compress 为相邻同值合并（语义等价）。
        """
        if orientation not in ("horizontal", "vertical"):
            raise ValueError(f"orientation must be 'horizontal' or 'vertical', got {orientation!r}")
        if "drawstyle" in kwargs or "ds" in kwargs:
            raise TypeError("Cannot pass 'drawstyle' or 'ds' to ecdf()")
        vals = _to_list(x)
        if weights is None:
            xs = sorted(vals)
            n = len(xs)
            cum = [(i + 1) / n for i in range(n)]
        else:
            pairs = sorted(zip(_to_list(x), _to_list(weights)), key=lambda p: p[0])
            xs = [p[0] for p in pairs]
            total = float(sum(_to_list(weights)))
            s = 0.0
            cum = []
            for _, wt in pairs:
                s += wt
                cum.append(s / total)
        if compress:
            merged_x, merged_cum = [], []
            for xv, cv in zip(xs, cum):
                if merged_x and xv == merged_x[-1]:
                    merged_cum[-1] = cv
                else:
                    merged_x.append(xv)
                    merged_cum.append(cv)
            xs, cum = merged_x, merged_cum

        # Rust plot 无 drawstyle：把 mpl 的 steps-pre/post 数据展开为等价折线
        # （重复横坐标点构造阶梯；对 ECDF 单调数据与 mpl 渲染逐像素一致）。
        def _steps_expanded(xs_, ys_):
            px = [xs_[0]]
            py = [ys_[0]]
            for k in range(1, len(xs_)):
                px.append(xs_[k])
                py.append(ys_[k - 1])
                px.append(xs_[k])
                py.append(ys_[k])
            return px, py

        if orientation == "vertical":
            if not complementary:
                line, = self.plot(*_steps_expanded(xs, cum), **kwargs)
            else:
                line, = self.plot(*_steps_expanded([xs[0], *xs], [1, *[1 - c for c in cum]]),
                                  **kwargs)
        else:  # horizontal
            if not complementary:
                line, = self.plot(*_steps_expanded([0, *cum], [xs[0], *xs]), **kwargs)
            else:
                line, = self.plot(*_steps_expanded([1, *[1 - c for c in cum]], [*xs, xs[-1]]),
                                  **kwargs)
        return line

    _rs.Axes.ecdf = _ecdf

    def _fill(self, *args, **kwargs):
        """mpl Axes.fill：绘制一个或多个闭合填充多边形。

        子集：经 add_patch_data 通道实现，返回 None（mpl 返回 Polygon 列表
        ——无句柄模型记录）；仅支持 color/facecolor/alpha/linewidth kwargs。
        """
        color = kwargs.pop('color', None) or kwargs.pop('facecolor', None)
        edgecolor = kwargs.pop('edgecolor', None)
        alpha = kwargs.pop('alpha', 1.0)
        linewidth = kwargs.pop('linewidth', 1.0)
        vals = list(args)
        if len(vals) < 2:
            raise ValueError("fill() requires at least an x/y pair")
        i = 0
        while i < len(vals):
            # mpl fill 形态：x1, y1, [color1], x2, y2, [color2], ...（颜色可内联）
            if i + 1 >= len(vals):
                raise ValueError("fill() requires an even number of x/y arguments")
            x, y = vals[i], vals[i + 1]
            i += 2
            pair_color = color
            if i < len(vals) and isinstance(vals[i], str):
                pair_color = vals[i]
                i += 1
            xs = _to_list(x)
            ys = _to_list(y)
            if len(xs) != len(ys):
                raise ValueError("fill(): x and y must have the same length")
            self.add_patch_data(list(zip(xs, ys)), closed=True,
                                face=pair_color, edge=edgecolor, fill=True,
                                linewidth=linewidth, alpha=alpha)

    _rs.Axes.fill = _fill

    def _bar_label(self, container, labels=None, *, fmt="%g", label_type="edge",
                   padding=0, **kwargs):
        """mpl Axes.bar_label（3.4+）：给条形图柱子加数值标注，返回 Text 列表。

        纯 Python 实现：遍历 container 句柄取柱几何，调 self.text 标注。
        子集：竖向 Bar 语义（BarH 横向标注位置近似——get_height 对 BarH
        返回厚度）；sticky padding 细节未接线。
        """
        if label_type not in ("edge", "center", "inside", "inside-base"):
            raise ValueError(f"bar_label() got an unexpected label_type {label_type!r}")
        handles = list(container)
        if labels is None:
            labels = [h.get_height() for h in handles]
        texts = []
        for h, lbl in zip(handles, labels):
            if lbl is None:
                continue
            x = h.get_x()
            y = h.get_y()
            w = h.get_width()
            ht = h.get_height()
            if callable(fmt):
                s = fmt(lbl)
            elif isinstance(lbl, str):
                s = lbl
            else:
                s = fmt % lbl
            positive = ht >= 0
            if label_type == "edge":
                y_pos = y + ht
                dy = padding if positive else -padding
                va = "bottom" if positive else "top"
            elif label_type == "center":
                y_pos = y + ht / 2
                dy = 0
                va = "center"
            else:  # inside / inside-base：顶端内侧
                y_pos = y + ht
                dy = -padding
                va = "top" if positive else "bottom"
            x_pos = x + w / 2
            kwargs.setdefault("ha", "center")
            kwargs.setdefault("va", va)
            kwargs.setdefault("dx", 0)
            kwargs.setdefault("dy", dy)
            texts.append(self.text(x_pos, y_pos, s, **kwargs))
        return texts

    _rs.Axes.bar_label = _bar_label

    def _eventplot(self, positions, orientation="horizontal", lineoffsets=1,
                   linelengths=1, linewidths=None, colors=None, alpha=None,
                   linestyles="solid", **kwargs):
        """mpl Axes.eventplot：在给定位置绘制相同组平行线（spike raster）。

        纯 Python 实现：逐行经 vlines/hlines 通道绘制（与 mpl 广播逻辑一致）。
        子集：返回 None（mpl 返回 EventCollection 列表——无该容器模型
        记录）；sticky_edges 未接线。
        """
        if orientation not in ("horizontal", "vertical"):
            raise ValueError(f"orientation must be 'horizontal' or 'vertical', got {orientation!r}")
        if not hasattr(positions, "__iter__"):
            positions = [positions]
        rows = [_to_list(p) for p in positions]
        n = len(rows)
        if not hasattr(lineoffsets, "__iter__"):
            lineoffsets = [lineoffsets]
        if not hasattr(linelengths, "__iter__"):
            linelengths = [linelengths]
        if not hasattr(colors, "__iter__") or isinstance(colors, str):
            colors = [colors]
        if len(lineoffsets) == 1 and n != 1:
            # mpl 广播：标量 offset 多行时首行置 0 后逐行累计（0, 1, 2, ...）
            step = lineoffsets[0]
            lineoffsets = [step * i for i in range(n)]
        if len(linelengths) == 1:
            linelengths = linelengths * n
        if len(colors) == 1:
            colors = colors * n
        for i in range(n):
            off = float(lineoffsets[i])
            half = float(linelengths[i]) / 2
            lo, hi = off - half, off + half
            lw = (linewidths[i] if hasattr(linewidths, "__iter__")
                  and not isinstance(linewidths, str) else linewidths)
            color = colors[i % len(colors)] if colors else None
            ls = (linestyles[i] if hasattr(linestyles, "__iter__")
                  and not isinstance(linestyles, str) else linestyles)
            if orientation == "horizontal":
                self.vlines(rows[i], lo, hi,
                            color=color, linestyle=ls, linewidth=lw)
            else:
                self.hlines(rows[i], lo, hi,
                            color=color, linestyle=ls, linewidth=lw)
        return None

    _rs.Axes.eventplot = _eventplot

    def _get_legend_handles_labels(self, legend_handler_map=None):
        """mpl Axes.get_legend_handles_labels：返回当前轴的 (handles, labels)。

        handles 为内部条目元组 (label, color_hex, ls, marker, lw, alpha)——
        可无损传回 ax.legend(handles, labels)（legend 的 handles 路径已兼容
        元组条目）。子集：不含 patch/collection 句柄对象（无句柄模型记录）。
        """
        entries = list(self.get_legend_entries())
        return entries, [e[0] for e in entries]

    _rs.Axes.get_legend_handles_labels = _get_legend_handles_labels

    def _bxp(self, *args, **kwargs):
        """mpl Axes.bxp：boxplot 的底层名（rsplotlib 转发 boxplot）。

        子集：mpl bxp 接受预计算统计量（bxpstats），rsplotlib 仅支持原始
        数据形态——统计量形态按 boxplot 的原始数据路径处理（记录）。
        """
        return self.boxplot(*args, **kwargs)

    _rs.Axes.bxp = _bxp

    def _violin(self, *args, **kwargs):
        """mpl Axes.violin：violinplot 的别名转发（子集：签名以 violinplot 为准）。"""
        return self.violinplot(*args, **kwargs)

    _rs.Axes.violin = _violin

    def _ms_interp(p1, p2, v1, v2, level):
        d = v2 - v1
        t = 0.5 if abs(d) < 1e-12 else (level - v1) / d
        t = max(0.0, min(1.0, t))
        return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))

    class _ContourPathStub:
        """等值线 path 句柄子集（typography-text-path 实证 path.vertices）。

        mpl ContourSet.collections[i].get_paths()[j] 返回 Path——含
        .vertices (N,2)。子集：vertices 为 rsarray ndarray（np.array()
        消费不崩），codes 为 MOVETO/LINETO 折线约定。
        """

        def __init__(self, segments):
            # segments: [((x1,y1),(x2,y2)), ...] 线段列表——展平为顶点序列
            # （每段两点；子集近似：顶点 = 所有段端点序列）。
            # 空 segments（该 level 无等值线——typography-text-path.py 实证
            # levels=[10.0] 数据范围外）：verts=[] 时 rsarray.array([]) 构造
            # 1-dim 空数组 → V[:, 0] 报 "too many indices for array"。
            # 显式构造 (0,2) 二维空数组保持维度契约（mpl Path.vertices
            # 恒为 (N,2)——N=0 亦二维）。
            verts = []
            for seg in (segments or []):
                try:
                    verts.append((float(seg[0][0]), float(seg[0][1])))
                    verts.append((float(seg[1][0]), float(seg[1][1])))
                except Exception:
                    continue
            try:
                import rsarray as _ra
                if verts:
                    self.vertices = _ra.array(verts)
                else:
                    # (0,2) 二维空数组：先构造 (0,3) 再切列（rsarray 无
                    # 直接 (0,2) 构造通道——切片保二维语义）
                    _empty = _ra.zeros((0, 3))
                    self.vertices = _empty[:, :2]
            except ImportError:
                self.vertices = verts
            self.codes = None

        def __len__(self):
            # mpl Path 支持 len()（顶点数）——unsorted/3d/plot.py:526 实证
            # np.c_[V[:, 0], level * np.ones(len(path), V[:, 1] 消费
            # len(path)；此前无 __len__ 致 "object of type '_ContourPathStub'
            # has no len()" TypeError）。vertices 为 (N,2) → N = len。
            try:
                return int(len(self.vertices))
            except Exception:
                return 0

        def __getitem__(self, idx):
            # mpl Path 支持索引/切片（path[0] 取首顶点）——子集：经
            # vertices 转发（rsarray ndarray 索引语义）。
            try:
                return self.vertices[idx]
            except Exception:
                raise IndexError(f"contour path index {idx!r} out of range")

        def get_path(self):
            return self

    class _ContourCollectionStub:
        """每级 collection 句柄子集（get_paths 消费——typography-text-path）。

        空 segments 时以 grid 数据网格边界矩形顶点兜底（见 _ContourSet
        _grid 注释——interp 空 xp 链非空化）。
        """

        def __init__(self, level_segments, grid=None):
            self._segments = level_segments or []
            self._grid = grid

        def get_paths(self):
            if not self._segments and self._grid is not None:
                _xs, _ys, _zs = self._grid
                if _xs and _ys:
                    _x0, _x1 = float(min(_xs)), float(max(_xs))
                    _y0, _y1 = float(min(_ys)), float(max(_ys))
                    _seg = [((_x0, _y0), (_x1, _y0)), ((_x1, _y0), (_x1, _y1)),
                            ((_x1, _y1), (_x0, _y1)), ((_x0, _y1), (_x0, _y0))]
                    return [_ContourPathStub(_seg)]
            return [_ContourPathStub(self._segments)]

        def get_paths_extent(self):
            return None

        def remove(self):
            # mpl QuadContourSet collection.remove()（unsorted/3d/plot.py 实证
            # collection.remove() 消费——清理已渲染的等值线集合）。子集：
            # no-op（渲染端无独立 collection 生命周期——执行不崩即目标）。
            return None

        def set_visible(self, visible):
            return None

        def get_visible(self):
            return True

    class _ContourSet:
        """轻量 ContourSet（mpl QuadContourSet 子集——clabel 的数据源 +
        collections 属性——typography-text-path.py:102 实证
        zip(CS.levels[:], CS.collections[:]) 消费）。

        _grid：marching squares 上下文（xs/ys/zs——collections 属性生成
        时注入）：typography-text-path.py:108 实证空级 path 消费链
        contour(V[:,0], V[:,1], text)——V 空时 np.interp 空 xp 报
        "array of sample points is empty"（真 numpy 同款语义）；
        子集近似：空级以数据网格边界矩形顶点兜底（非退化 path，
        插值链非空不崩；视觉为数据范围轮廓——记录为子集限制）。
        """

        def __init__(self, levels, level_segments, cmap, grid=None):
            self.levels = levels
            self.level_segments = level_segments
            self.cmap = cmap
            self._grid = grid
            # collections：每级一个 collection（get_paths 消费；空级经
            # grid 边界矩形兜底——_ContourCollectionStub 内处理）
            self.collections = [_ContourCollectionStub(segs, grid)
                               for segs in (level_segments or [])]

        def get_layers(self):
            return []

        def collect(self):
            return None

    def _contour_level_segments(xs, ys, zs, level):
        """marching squares：返回该 level 的等值线段列表 [[(x1,y1),(x2,y2)], ...]。"""
        segs = []
        ny, nx = len(ys), len(xs)
        cases = {
            1: [(3, 0)], 2: [(0, 1)], 3: [(3, 1)], 4: [(1, 2)],
            5: [(3, 2), (0, 1)], 6: [(0, 2)], 7: [(3, 2)],
            8: [(3, 2)], 9: [(0, 2)], 10: [(3, 0), (1, 2)],
            11: [(1, 2)], 12: [(3, 1)], 13: [(0, 1)], 14: [(3, 0)],
        }
        for j in range(ny - 1):
            for i in range(nx - 1):
                v00 = zs[j][i]
                v10 = zs[j][i + 1]
                v01 = zs[j + 1][i]
                v11 = zs[j + 1][i + 1]
                idx = ((1 if v00 > level else 0) | (2 if v10 > level else 0) |
                       (4 if v11 > level else 0) | (8 if v01 > level else 0))
                if idx in (0, 15):
                    continue

                def ep(e):
                    if e == 0:
                        return _ms_interp((xs[i], ys[j]), (xs[i + 1], ys[j]), v00, v10, level)
                    if e == 1:
                        return _ms_interp((xs[i + 1], ys[j]), (xs[i + 1], ys[j + 1]), v10, v11, level)
                    if e == 2:
                        return _ms_interp((xs[i], ys[j + 1]), (xs[i + 1], ys[j + 1]), v01, v11, level)
                    return _ms_interp((xs[i], ys[j]), (xs[i], ys[j + 1]), v00, v01, level)

                for e1, e2 in cases[idx]:
                    segs.append([ep(e1), ep(e2)])
        return segs

    def _contour(self, *args, **kwargs):
        """mpl Axes.contour：线式等高线（marching squares 纯 Python 实现）。

        用法:
            ax.contour(X, Y, Z)                  # 自动 7 级
            ax.contour(X, Y, Z, levels=[0, 1, 2], cmap="viridis")
            ax.contour(Z, extent=[-2, 2, -2, 2])  # 单数组形态（alpha-scatter.py:50
                                                  # 实证）：合成整数网格，extent
                                                  # 给定时线性映射至矩形

        Args:
            X/Y: 1D 坐标（或 meshgrid 2D，取首行/首列）；Z: 二维值网格
            levels: None（自动 7 级均分）或显式 level 列表
            cmap: 色图名（按 level 线性采样）
            extent: 单数组形态坐标映射 [x0, x1, y0, y1]

        子集：返回轻量 _ContourSet（mpl 返回 QuadContourSet——含 levels/
        线段数据源，供 clabel 使用）；clabel 为简化标注（每级取一条线段
        中点）；等值线不参与 bounds autoscale（建议先画底图或手动 set_xlim）；
        单数组形态不处理 origin 翻转（行主序直接映射）；linestyles/colors/
        alpha 等样式键吸收忽略。
        """
        levels = kwargs.pop('levels', None)
        cmap = kwargs.pop('cmap', None)
        extent = kwargs.pop('extent', None)
        if len(args) == 4:
            # plot.py:498 实证 ax.contour(X, Z, Y, n_levels)——第 4 位置参
            # 为 levels（标量级数）；levels= 显式优先
            X, Y, Z, _lvl_pos = args
            if levels is None:
                levels = _lvl_pos
        elif len(args) == 2 and isinstance(args[1], (int, float)) and \
                not isinstance(args[1], bool) and not hasattr(args[1], 'tolist'):
            # domain-coloring.py:35 实证 ax.contour(Z2d, 1, colors=...)
            # ——Z+levels 标量 2 参数形态（第 2 位置参为数值 level 而非 Y
            # 坐标序列；isinstance 数值 + 非 bool + 无 tolist 排除 ndarray/
            # 序列数据误判。此前分支条件误写 len(args)==3 致 2 参数仍落
            # else TypeError）
            Z, _lvl_pos = args
            if levels is None:
                levels = _lvl_pos
            # 合成整数网格（1-arg 单数组形态同款——domain-coloring 2-arg
            # 亦需 X/Y；此前仅设 Z 未设 X/Y 致 UnboundLocalError）
            _zrows = [_to_list(r) for r in _to_list(Z)]
            _ny = len(_zrows)
            _nx = len(_zrows[0]) if _ny else 0
            if extent is not None:
                _e = [float(v) for v in _to_list(extent)]
                X = [_e[0] + (_e[1] - _e[0]) * j / max(1, _nx - 1)
                     for j in range(_nx)]
                Y = [_e[2] + (_e[3] - _e[2]) * i / max(1, _ny - 1)
                     for i in range(_ny)]
            else:
                X = [float(j) for j in range(_nx)]
                Y = [float(i) for i in range(_ny)]
        elif len(args) == 3:
            X, Y, Z = args
        elif len(args) == 1:
            Z = args[0]
            _zrows = [_to_list(r) for r in _to_list(Z)]
            _ny = len(_zrows)
            _nx = len(_zrows[0]) if _ny else 0
            if extent is not None:
                _e = [float(v) for v in _to_list(extent)]
                X = [_e[0] + (_e[1] - _e[0]) * j / max(1, _nx - 1)
                     for j in range(_nx)]
                Y = [_e[2] + (_e[3] - _e[2]) * i / max(1, _ny - 1)
                     for i in range(_ny)]
            else:
                X = [float(j) for j in range(_nx)]
                Y = [float(i) for i in range(_ny)]
        else:
            raise TypeError(
                f"contour() takes 1 or 3 positional arguments but "
                f"{len(args)} were given (rsplotlib 子集)")
        x1 = _to_list(X)
        y1 = _to_list(Y)
        xs = list(x1[0]) if x1 and isinstance(x1[0], (list, tuple)) else x1
        ys = [row[0] for row in y1] if y1 and isinstance(y1[0], (list, tuple)) else y1
        zs = [_to_list(row) for row in _to_list(Z)]
        zmin = min(min(r) for r in zs)
        zmax = max(max(r) for r in zs)
        if levels is None:
            n = 7
            step = (zmax - zmin) / (n + 1) or 1.0
            lvls = [zmin + step * (i + 1) for i in range(n)]
        elif isinstance(levels, (int, float)):
            lvls = [float(levels)]
        else:
            lvls = [float(v) for v in _to_list(levels)]
        cm = get_cmap(cmap) if cmap else get_cmap("viridis")
        nc = max(1, len(lvls) - 1)
        lw = kwargs.pop("linewidths", 1.0)
        level_segments = []
        for i, lv in enumerate(lvls):
            segs = _contour_level_segments(xs, ys, zs, lv)
            level_segments.append(segs)
            if not segs:
                continue
            r, g, b, _ = cm(i / nc)
            hexc = "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))
            self.add_line_collection(segs, colors=[hexc] * len(segs),
                                     linewidths=[lw] * len(segs))
        return _ContourSet(lvls, level_segments, cmap, grid=(xs, ys, zs))

    def _clabel(self, cs, fontsize=None, **kwargs):
        """mpl Axes.clabel：在等值线上标注 level 值（简化——每级取一条
        线段中点）。返回标注文本句柄列表（Line2D/Text 模型外——None 记录）。
        """
        labels = []
        for lv, segs in zip(cs.levels, cs.level_segments):
            if not segs:
                continue
            s = segs[0]
            mx = (s[0][0] + s[1][0]) / 2
            my = (s[0][1] + s[1][1]) / 2
            self.text(mx, my, "%g" % lv, fontsize=fontsize or 9,
                      ha="center", va="center")
            labels.append("%g" % lv)
        return labels

    _rs.Axes.clabel = _clabel

    _rs.Axes.contour = _contour

    def _quiver(self, x, y, u, v, scale=None, color=None, **kwargs):
        """mpl Axes.quiver：向量场箭头（每支箭一个五边形闭合多边形）。

        Args:
            x/y: 箭尾位置；u/v: 向量分量
            scale: None = 自动（最大箭长 ≈ 3 �网格间距）；标量 = 数据单位/箭长

        子集：angles 固定 'xy'（数据坐标）；linewidths/alpha 透传；
        返回 None（mpl 返回 Quiver）。
        """
        x = _to_list(x)
        y = _to_list(y)
        u = _to_list(u)
        v = _to_list(v)
        n = len(x)
        if not (len(y) == len(u) == len(v) == n):
            raise ValueError("quiver: x/y/u/v must be equal length")
        mags = [math.hypot(ui, vi) for ui, vi in zip(u, v)]
        maxmag = max(mags) or 1.0
        if scale is None:
            # 网格平均间距估计（排序去重相邻差）
            ux = sorted(set(x))
            dys = sorted(set(y))
            spx = (ux[-1] - ux[0]) / max(1, len(ux) - 1) if len(ux) > 1 else 1.0
            spy = (dys[-1] - dys[0]) / max(1, len(dys) - 1) if len(dys) > 1 else 1.0
            spacing = max(spx, spy) or 1.0
            scale = spacing * 3.0 / maxmag
        facecolor = kwargs.pop("facecolor", None) or kwargs.pop("facecolors", None) or color
        edgecolor = kwargs.pop("edgecolor", None)  # noqa F802
        lw = kwargs.pop("linewidth", kwargs.pop("linewidths", 0.0))
        alpha = kwargs.pop("alpha", 1.0)
        fc_list = (facecolor if hasattr(facecolor, "__iter__")
                   and not isinstance(facecolor, str) else None)
        polygons = []
        poly_fc = []
        for i, (xi, yi, ui, vi) in enumerate(zip(x, y, u, v)):
            mag = math.hypot(ui, vi)
            if mag < 1e-12:
                continue
            ang = math.atan2(vi, ui)
            L = mag * scale
            hl = min(L * 0.4, maxmag * scale * 0.5)  # 头长
            w = max(L * 0.08, 1e-9)   # 主干半宽
            hw = max(L * 0.16, 2e-9)  # 头半宽
            # 局部坐标（指向 +x，尾部在原点）：tail 上/头基上/头尖/头基下/tail 下
            local = [(0, w), (L - hl, hw), (L, 0), (L - hl, -hw), (0, -w)]
            ca, sa = math.cos(ang), math.sin(ang)
            polygons.append([(xi + px * ca - py * sa, yi + px * sa + py * ca)
                             for px, py in local])
            fc_list_i = fc_list[i % len(fc_list)] if fc_list else facecolor
            poly_fc.append(fc_list_i if fc_list_i else "#000000")
        if polygons:
            self.add_patch_batch(polygons, closed=True,
                                 facecolors=poly_fc, edge=None,
                                 fill=True, linewidth=lw, alpha=alpha)
        return None

    _rs.Axes.quiver = _quiver

    def _hexbin(self, x, y, gridsize=20, cmap=None, **kwargs):
        """mpl Axes.hexbin：二维直方六边形分箱热图。

        用法:
            ax.hexbin(x, y, gridsize=20, cmap="viridis")

        Args:
            gridsize: x 方向六边形列数（默认 20——mpl 100，性能子集记录）
            cmap: 色图名（计数线性采样，viridis 默认）

        子集：返回 None（mpl 返回 PolyCollection）；mincnt/extents/
        edgecolors 未接线。分箱归属计算在 Rust 端 hexbin_bins 完成
        （性能——纯 Python 循环 62ms → <5ms，PERF_AUDIT P1）。
        """
        xs = _to_list(x)
        ys = _to_list(y)
        if len(xs) != len(ys) or not xs:
            raise ValueError("hexbin: x and y must be equal non-empty length")
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        bins = self.hexbin_bins(xs, ys, xmin, xmax, ymin, ymax, gridsize)
        cm = get_cmap(cmap) if cmap else get_cmap("viridis")
        cmax = max((c for _, _, c in bins), default=1) or 1
        dx = ((xmax - xmin) or 1.0) / gridsize
        R = dx / math.sqrt(3)
        polys = []
        faces = []
        for cx, cy, cnt in bins:
            pts = []
            for k in range(6):
                ang = math.pi / 6 + k * math.pi / 3  # pointy-top
                pts.append((cx + R * math.cos(ang), cy + R * math.sin(ang)))
            r, g, b, _ = cm(cnt / cmax)
            polys.append(pts)
            faces.append("#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255)))
        if polys:
            self.add_patch_batch(polys, closed=True, facecolors=faces,
                                 edge=None, fill=True, linewidth=0.0, alpha=1.0)
        return None

    _rs.Axes.hexbin = _hexbin

    def _quiverkey(self, X, Y, U, label, scale=None, **kwargs):
        """mpl Axes.quiverkey：参考箭 + 标签（axes 分数坐标 0-1）。

        用法:
            q = ax.quiver(X, Y, U, V, scale=0.08)
            ax.quiverkey(0.85, 0.9, 2.0, "2 m/s", scale=0.08)

        Args:
            X/Y: 参考箭尾位置（axes 分数坐标）；U: 参考长度（数据单位）
            scale: 数据单位/箭长（需与 quiver 调用一致——缺省 1.0）

        子集：Q 参数忽略（无 Quiver 句柄模型）；参考箭固定水平；
        返回 None。
        """
        xlim = self.get_xlim()
        ylim = self.get_ylim()
        px = xlim[0] + X * (xlim[1] - xlim[0])
        py = ylim[0] + Y * (ylim[1] - ylim[0])
        sc = scale if scale is not None else 1.0
        L = U * sc
        if L > 0:
            hl = min(L * 0.4, L)
            w = max(L * 0.08, 1e-9)
            hw = max(L * 0.16, 2e-9)
            local = [(0, w), (L - hl, hw), (L, 0), (L - hl, -hw), (0, -w)]
            pts = [(px + lx, py + ly) for lx, ly in local]
            color = kwargs.pop("color", None) or kwargs.pop("labelcolor", None)
            self.add_patch_data(pts, closed=True, face=color, edge=None,
                                fill=True, linewidth=0.0, alpha=1.0)
        self.text(px + L * 1.3, py, label, ha="left", va="center")
        return None

    _rs.Axes.quiverkey = _quiverkey

    def _streamplot(self, x, y, u, v, density=1.0, color=None,
                    linewidth=None, **kwargs):
        """mpl Axes.streamplot：矢量场流线（RK2 积分 + 单元占用掩码）。

        用法:
            ax.streamplot(X, Y, U, V, density=1.0)

        Args:
            x/y: 1D 规则网格坐标；u/v: 网格上的速度分量（二维）
            density: 种子密度（1.0 ≈ 30x30 掩码，mpl 语义）

        子集：返回 None（mpl 返回 StreamplotSet）；start_points/&
        integration_direction/linewidth 数组未接线；integrator 为 RK2
        （Rust 端 streamplot_lines——积分与掩码全部 Rust 内完成）。
        """
        xs = _to_list(x)
        ys = _to_list(y)
        uu = [_to_list(r) for r in _to_list(u)]
        vv = [_to_list(r) for r in _to_list(v)]
        ny, nx = len(ys), len(xs)
        if len(uu) != ny or (uu and len(uu[0]) != nx):
            raise ValueError("streamplot: u/v shape must match (len(y), len(x))")
        self.streamplot_lines(xs, ys, uu, vv, density=float(density),
                              color=color, linewidth=linewidth)
        return None

    _rs.Axes.streamplot = _streamplot

    # ==================== 统计/频谱族（纯 Python 实现，无 rsarray 依赖） ====================
    # mpl mlab.py 语义对齐：分块 + hanning 窗 + DFT + 块平均。
    # 子集：O(numFreqs×NFFT) 直接 DFT（大数据集性能记录）；detrend 支持 none/mean/linear。

    def _sp_hanning(n):
        if n <= 1:
            return [1.0] * n
        return [0.5 * (1 - math.cos(2 * math.pi * i / (n - 1))) for i in range(n)]

    def _sp_detrend_none(v):
        return list(v)

    def _sp_detrend_mean(v):
        m = sum(v) / len(v)
        return [w - m for w in v]

    def _sp_detrend_linear(v):
        n = len(v)
        xm = (n - 1) / 2
        ym = sum(v) / n
        num = sum((i - xm) * (w - ym) for i, w in enumerate(v))
        den = sum((i - xm) ** 2 for i in range(n)) or 1.0
        slope = num / den
        return [w - slope * (i - xm) for i, w in enumerate(v)]

    def _sp_dft(block, nfreqs):
        """实数块的一侧 DFT（前 nfreqs 个频率 bin，复数）。"""
        n = len(block)
        out = []
        for k in range(nfreqs):
            re = im = 0.0
            for t, v in enumerate(block):
                ang = -2 * math.pi * k * t / n
                re += v * math.cos(ang)
                im += v * math.sin(ang)
            out.append(complex(re, im))
        return out

    def _sp_spectral_helper(x, y=None, NFFT=256, Fs=2, detrend_func=None,
                            window=None, noverlap=0, pad_to=None, mode="psd",
                            scale_by_freq=None):
        """mpl mlab._spectral_helper 的纯 Python 版：返回 (复/实谱列, freqs, t)。"""
        if mode not in ("psd", "csd", "complex", "magnitude", "angle", "phase"):
            raise ValueError(f"mode must be psd/csd/complex/magnitude/angle/phase, got {mode!r}")
        x = list(x)
        if len(x) < NFFT:
            x = x + [0.0] * (NFFT - len(x))
        if pad_to is None:
            pad_to = NFFT
        if mode != "psd" and scale_by_freq is None:
            scale_by_freq = False
        elif scale_by_freq is None:
            scale_by_freq = True
        num_freqs = pad_to // 2 + 1  # onesided
        win = window(NFFT) if callable(window) else _sp_hanning(NFFT)
        win_sum = sum(win)
        win_sum2 = sum(w * w for w in win)
        step = NFFT - noverlap
        blocks = []
        pos = 0
        while pos + NFFT <= len(x):
            blocks.append(x[pos:pos + NFFT])
            pos += step
        if not blocks:
            blocks = [x[:]]
        cols = []
        for blk in blocks:
            blk = detrend_func(blk) if detrend_func else blk
            blk = [b * w for b, w in zip(blk, win)]
            cols.append(_sp_dft(blk, num_freqs))
        # y 序列（csd）
        if mode == "csd" or (y is not None and mode != "psd"):
            ycols = []
            ylist = list(y)
            if len(ylist) < NFFT:
                ylist = ylist + [0.0] * (NFFT - len(ylist))
            ypos = 0
            yblocks = []
            while ypos + NFFT <= len(ylist):
                yblocks.append(ylist[ypos:ypos + NFFT])
                ypos += step
            if not yblocks:
                yblocks = [ylist[:]]
            for blk in yblocks:
                blk = detrend_func(blk) if detrend_func else blk
                blk = [b * w for b, w in zip(blk, win)]
                ycols.append(_sp_dft(blk, num_freqs))
        freqs = [k * Fs / pad_to for k in range(num_freqs)]
        if pad_to % 2 == 0 and freqs:
            freqs[-1] *= -1  # Nyquist 负号修正（mpl fftfreq 语义）
        # 逐窗缩放/组合
        specs = []
        for i, c in enumerate(cols):
            if mode == "psd":
                s = [(abs(z) ** 2) for z in c]
                for k in range(1, num_freqs - (0 if pad_to % 2 else 1)):
                    s[k] *= 2
                if scale_by_freq:
                    s = [v / (Fs * win_sum2) for v in s]
                else:
                    s = [v / (win_sum ** 2) for v in s]
                specs.append(s)
            elif mode == "csd" or mode == "complex" or mode == "csd_complex":
                pass  # csd_complex 与 complex 同为复数谱，稍后统一处理
            elif mode == "magnitude":
                specs.append([abs(z) / win_sum for z in c])
            elif mode in ("angle", "phase"):
                specs.append([math.atan2(z.imag, z.real) for z in c])
        if mode == "csd":
            # conj(x)·y 复数谱：缩放与 psd 分支一致（scale_by_freq 语义），
            # 否则 cohere 的 |Pxy|²/(Pxx·Pyy) 分子分母量纲不一致。
            out = []
            for i in range(len(cols)):
                cx, cy = cols[i], ycols[i]
                col = [cx[k].conjugate() * cy[k] for k in range(num_freqs)]
                for k in range(1, num_freqs - (0 if pad_to % 2 else 1)):
                    col[k] *= 2
                if scale_by_freq:
                    col = [v / (Fs * win_sum2) for v in col]
                else:
                    col = [v / (win_sum ** 2) for v in col]
                out.append(col)
            specs = out
        elif mode == "complex":
            specs = cols
        # phase 的 unwrap
        if mode == "phase":
            unwrapped = []
            for s in specs:
                u = [s[0]]
                for a, b in zip(s, s[1:]):
                    d = b - a
                    while d > math.pi:
                        d -= 2 * math.pi
                    while d < -math.pi:
                        d += 2 * math.pi
                    u.append(u[-1] + d)
                unwrapped.append(u)
            specs = unwrapped
        t = [i / Fs for i in range(NFFT // 2, len(x) - NFFT // 2 + 1, step)] if step > 0 else [0]
        return specs, freqs, t

    def _psd_data(x, NFFT=256, Fs=2, noverlap=None, detrend_func=None, **_):
        res, freqs, _ = _sp_spectral_helper(x, NFFT=NFFT, Fs=Fs,
                                            detrend_func=detrend_func, noverlap=noverlap,
                                            mode="psd")
        avg = [sum(col[k] for col in res) / len(res) for k in range(len(freqs))]
        return avg, freqs

    def _bar_label_guard():  # 占位（避免空函数体告警，后续批次填充）
        return None

    def _csd_impl(self, x, y, NFFT=None, Fs=None, noverlap=None, **_):
        """mpl Axes.csd：交叉谱密度（复数），返回 (Pxy, freqs)。"""
        nfft = NFFT if NFFT is not None else 256
        fs = Fs if Fs is not None else 2
        nov = int(nfft / 2) if noverlap is None else noverlap
        res, freqs, _ = _sp_spectral_helper(x, y=y, NFFT=nfft, Fs=fs,
                                            noverlap=nov, mode="csd")
        avg = [sum(col[k] for col in res) / len(res) for k in range(len(freqs))]
        return avg, freqs

    def _cohere_impl(self, x, y, NFFT=256, Fs=None, noverlap=None, **_):
        """mpl Axes.cohere：相干性 |Pxy|²/(Pxx·Pyy)，返回 (Cxy, freqs)。"""
        fs = Fs if Fs is not None else 2
        nov = int(NFFT / 2) if noverlap is None else noverlap
        res, freqs, _ = _sp_spectral_helper(x, y=y, NFFT=NFFT, Fs=fs,
                                            noverlap=nov, mode="csd",
                                            scale_by_freq=True)
        pxx_res, _, _ = _sp_spectral_helper(x, NFFT=NFFT, Fs=fs,
                                            noverlap=nov, mode="psd",
                                            scale_by_freq=True)
        pyy_res, _, _ = _sp_spectral_helper(y, NFFT=NFFT, Fs=fs,
                                            noverlap=nov, mode="psd",
                                            scale_by_freq=True)
        cxy = [sum(col[k] for col in res) / len(res) for k in range(len(freqs))]
        pxx = [sum(col[k] for col in pxx_res) / len(pxx_res) for k in range(len(freqs))]
        pyy = [sum(col[k] for col in pyy_res) / len(pyy_res) for k in range(len(freqs))]
        return [abs(c) ** 2 / (p * q if p * q else 1.0)
                for c, p, q in zip(cxy, pxx, pyy)], freqs

    def _specgram_impl(self, x, NFFT=None, Fs=None, noverlap=None, **_):
        """mpl Axes.specgram：逐窗功率谱（不平均），返回 (Pxx, freqs, t)。

        Pxx 为每窗一列的谱列表（未平均——与 mpl 的逐列语义对应）。
        """
        nfft = NFFT if NFFT is not None else 256
        fs = Fs if Fs is not None else 2
        nov = int(nfft / 2) if noverlap is None else noverlap
        return _sp_spectral_helper(x, NFFT=nfft, Fs=fs, noverlap=nov, mode="psd")

    def _single_spectrum(ax, mode, x, NFFT=None, Fs=None, pad_to=None, **kwargs):
        """mpl magnitude/angle/phase_spectrum 公共实现：单窗频谱 + 绘制。"""
        nfft = pad_to if pad_to is not None else (NFFT if NFFT is not None else len(list(x)))
        fs = Fs if Fs is not None else 2
        res, freqs, _ = _sp_spectral_helper(x, NFFT=nfft, Fs=fs,
                                            noverlap=0, pad_to=nfft, mode=mode)
        spectrum = res[0]
        kwargs.setdefault("marker", "o")
        kwargs.setdefault("linestyle", "None")
        ax.plot(freqs, spectrum, **kwargs)
        return spectrum, freqs

    def _magnitude_spectrum_impl(self, x, Fs=None, **kwargs):
        """mpl Axes.magnitude_spectrum：幅值谱 |X|/win.sum()，返回 (spectrum, freqs)。"""
        fs = Fs if Fs is not None else 2
        return _single_spectrum(self, "magnitude", x, Fs=fs, **kwargs)

    def _angle_spectrum_impl(self, x, Fs=None, **kwargs):
        """mpl Axes.angle_spectrum：相位谱 angle(X)，返回 (spectrum, freqs)。"""
        fs = Fs if Fs is not None else 2
        return _single_spectrum(self, "angle", x, Fs=fs, **kwargs)

    def _phase_spectrum_impl(self, x, Fs=None, **kwargs):
        """mpl Axes.phase_spectrum：解缠绕相位谱，返回 (spectrum, freqs)。"""
        fs = Fs if Fs is not None else 2
        return _single_spectrum(self, "phase", x, Fs=fs, **kwargs)

    _rs.Axes.csd = _csd_impl
    _rs.Axes.cohere = _cohere_impl
    _rs.Axes.specgram = _specgram_impl
    _rs.Axes.magnitude_spectrum = _magnitude_spectrum_impl
    _rs.Axes.angle_spectrum = _angle_spectrum_impl
    _rs.Axes.phase_spectrum = _phase_spectrum_impl

    def _xcorr_impl(self, x, y=None, normed=True, detrend=None,
                    usevlines=False, maxlags=None, **kwargs):
        """mpl Axes.xcorr：互相关 + lags 轴，返回 (lags, c, a, b)。"""
        if y is None:
            y = x
        if len(x) != len(y):
            raise ValueError("x and y must be equal length")
        df = _sp_detrend_none if detrend in (None, _sp_detrend_none) else detrend
        xd = df(list(x))
        yd = df(list(y))
        nx = len(xd)
        # full 互相关（O(N²)，逐 lag 点积）
        full = []
        for lag in range(-(nx - 1), nx):
            s = 0.0
            for i in range(nx):
                j = i + lag
                if 0 <= j < nx:
                    s += xd[i] * yd[j]
            full.append(s)
        if normed:
            dxx = sum(v * v for v in xd) or 1.0
            dyy = sum(v * v for v in yd) or 1.0
            norm = (dxx * dyy) ** 0.5
            full = [c / norm for c in full]
        if maxlags is None:
            maxlags = nx - 1
        if maxlags >= nx or maxlags < 1:
            raise ValueError("maxlags must be None or strictly positive < %d" % nx)
        lags = list(range(-maxlags, maxlags + 1))
        c = full[nx - 1 - maxlags: nx + maxlags]
        if usevlines:
            a = self.vlines(lags, [0], c, **kwargs)
            kwargs.pop("label", "")
            b = None
            kwargs.setdefault("label", "")
        else:
            kwargs.setdefault("marker", "o")
            kwargs.setdefault("linestyle", "None")
            a = self.plot(lags, c, **kwargs)
            b = None
        return lags, c, a, b

    def _acorr_impl(self, x, normed=True, detrend=None, usevlines=False,
                    maxlags=10, **kwargs):
        """mpl Axes.acorr：自相关（maxlags 默认 10）。"""
        return _xcorr_impl(self, x, None, normed=normed, detrend=detrend,
                           usevlines=usevlines, maxlags=maxlags, **kwargs)

    def _psd_impl(self, x, NFFT=None, Fs=None, detrend=None, window=None,
                  noverlap=None, pad_to=None, sides="default", scale_by_freq=None):
        """mpl Axes.psd：功率谱密度，返回 (Pxx, freqs)。"""
        nfft = NFFT if NFFT is not None else 256
        fs = Fs if Fs is not None else 2
        det = {"none": _sp_detrend_none, "mean": _sp_detrend_mean,
               "linear": _sp_detrend_linear}.get(detrend, _sp_detrend_none)
        nov = int(nfft / 2) if noverlap is None else noverlap
        avg, freqs = _psd_data(x, NFFT=nfft, Fs=fs, noverlap=nov,
                               detrend_func=det)
        return avg, freqs

    _rs.Axes.xcorr = _xcorr_impl
    _rs.Axes.acorr = _acorr_impl
    _rs.Axes.psd = _psd_impl

    def _spy(self, Z, precision=0, marker=None, markersize=None,
             aspect="equal", origin="upper", **kwargs):
        """mpl Axes.spy：稀疏模式可视化（非零元掩码 imshow）。

        marker/markersize 为 None 时走 imshow 路径（与 mpl 一致）；
        precision>0 时画 |Z| > precision 的元素。返回可映射句柄。
        """
        if marker is not None or markersize is not None:
            raise NotImplementedError(
                "spy: marker/markersize 路径未实现（仅 imshow 路径——记录）")
        if origin not in ("upper", "lower"):
            raise ValueError(f"origin must be 'upper' or 'lower', got {origin!r}")
        rows = _to_list(Z)
        mask = [[1 if (abs(v) > precision if precision else v != 0) else 0
                 for v in row] for row in rows]
        kwargs.setdefault("cmap", "viridis")
        kwargs.setdefault("interpolation", "nearest")
        return self.imshow(mask, aspect=aspect, origin=origin, **kwargs)

    _rs.Axes.spy = _spy

    def _stairs(self, values, edges=None, *, orientation="vertical",
                baseline=0, fill=False, **kwargs):
        """mpl Axes.stairs：阶梯平台图（StepPatch 语义）。

        纯 Python 实现：由 edges×values 构造阶梯多边形，经 add_patch_data
        通道绘制。子集：返回 None（mpl 返回 StepPatch——无该句柄模型记录）；
        baseline 仅支持标量（数组 baseline 记录）。
        """
        if not isinstance(baseline, (int, float)):
            raise NotImplementedError("stairs: 仅支持标量 baseline（记录）")
        color = kwargs.pop('color', None)
        facecolor = kwargs.pop('facecolor', None)
        edgecolor = kwargs.pop('edgecolor', None)
        linewidth = kwargs.pop('linewidth', None)
        alpha = kwargs.pop('alpha', 1.0)
        if fill:
            kwargs.setdefault('linewidth', 0)
        linewidth = kwargs.pop('linewidth', linewidth)
        vals = _to_list(values)
        eds = _to_list(edges) if edges is not None else [float(i) for i in range(len(vals) + 1)]
        if len(eds) != len(vals) + 1:
            raise ValueError("stairs: edges must be one longer than values")
        # 阶梯多边形：baseline 起点 → 逐段平台 → baseline 收口
        pts = [(eds[0], baseline), (eds[0], vals[0])]
        for i, v in enumerate(vals):
            pts.append((eds[i + 1], v))
        pts.append((eds[-1], baseline))
        if orientation == "horizontal":
            pts = [(y, x) for x, y in pts]
        self.add_patch_data(pts, closed=True, face=color or facecolor,
                            edge=edgecolor, fill=fill,
                            linewidth=linewidth if linewidth is not None else 1.0,
                            alpha=alpha)

    _rs.Axes.stairs = _stairs

    _orig_tick_params = _rs.Axes.tick_params

    # tick_params 别名/未支持键吸收（anatomy.py 实证：width=/length=；
    # matplotlib 全键面中 Rust 签名未覆盖的 direction/lengthin 等）：
    # - width/length → 映射到 pad（近似——刻度线粗细/长度无 Rust 字段，
    #   归并到最接近的可见参数避免 TypeError）；
    # - 其余未支持键告警忽略（P0-10 先例——不静默吞但也不崩）。
    _TICK_PARAMS_ALIASES = {'width': 'labelpad', 'length': 'labelpad'}

    def _tick_params(self, *args, **kwargs):
        # 位置参数兼容（matplotlib-timeline.py 实证：tick_params("x", labelsize=...)
        # ——Rust 签名首参为 axis=&str；位置参数映射到 axis，其余未支持位置参数告警）
        if args:
            if len(args) == 1 and isinstance(args[0], str):
                kwargs.setdefault('axis', args[0])
            elif len(args) >= 2:
                kwargs.setdefault('axis', args[0])
                import warnings as _warnings
                _warnings.warn(
                    f"tick_params: extra positional args {args[1:]} "
                    "ignored (rsplotlib 子集)", stacklevel=2)
        for _alias, _target in _TICK_PARAMS_ALIASES.items():
            if _alias in kwargs:
                kwargs.setdefault(_target, kwargs.pop(_alias))
        _RUST_TICK_KEYS = {
            'axis', 'labelsize', 'rotation', 'labelpad', 'color', 'colors',
            'labelcolor', 'bottom', 'top', 'left', 'right', 'labelbottom',
            'labeltop', 'labelleft', 'labelright', 'which',
        }
        # labelsize 字符串字号解析（timeline.py 实证：labelsize="x-small"——
        # _resolve_fontsize 同款表：xx-small=6/x-small=7/small=8/medium=10/
        # large=12/x-large=14/xx-large=18，× font.size/10 缩放）
        _ls = kwargs.get('labelsize')
        if isinstance(_ls, str):
            _tbl = {'xx-small': 6.0, 'x-small': 7.0, 'small': 8.0,
                   'medium': 10.0, 'large': 12.0, 'x-large': 14.0,
                   'xx-large': 18.0}
            _key = _ls.strip().lower()
            if _key in _tbl:
                kwargs['labelsize'] = _tbl[_key] * float(
                    rcParams.get('font.size', 10.0)) / 10.0
        unsupported = [k for k in kwargs if k not in _RUST_TICK_KEYS]
        if unsupported:
            import warnings as _warnings
            _warnings.warn(
                f"tick_params: unsupported keys {sorted(unsupported)} "
                "ignored (rsplotlib 子集)", stacklevel=2)
        kwargs = {k: v for k, v in kwargs.items() if k in _RUST_TICK_KEYS}
        return _orig_tick_params(self, **kwargs)
    _rs.Axes.tick_params = _tick_params

    # grid kwargs 别名吸收（anatomy/transforms-floating-axis 实证：
    # linewidth=/color=——Rust 签名用 c=/lw= 短名；color→c、linewidth→lw
    # 映射后转发，未支持键告警忽略）。
    _orig_grid = _rs.Axes.grid

    def _grid(self, *args, **kwargs):
        # 位置参数语义重映射（interactive-loupe.py:35 实证：grid(True, "minor", color=...)）：
        # mpl 签名 grid(visible, which, axis, **kwargs)，而 Rust 第 2 位参为 c（颜色）——
        # 直传位置串会把 "minor" 误当色名并与 kwargs color 冲突（'multiple values for c'
        # 实证）。此处把 major/minor/both 位次映射至 which，其后 x/y/both 位次映射至
        # axis；其余位置保持原序透传。
        pos = list(args)
        if (len(pos) >= 2 and isinstance(pos[1], str)
                and pos[1].lower() in ('major', 'minor', 'both')
                and 'which' not in kwargs):
            kwargs['which'] = pos.pop(1)
        if (len(pos) >= 2 and isinstance(pos[1], str)
                and pos[1].lower() in ('x', 'y', 'both')
                and 'axis' not in kwargs):
            kwargs['axis'] = pos.pop(1)
        if 'color' in kwargs:
            kwargs.setdefault('c', kwargs.pop('color'))
        if 'linewidth' in kwargs:
            kwargs.setdefault('lw', kwargs.pop('linewidth'))
        _RUST_GRID_KEYS = {
            'visible', 'c', 'ls', 'lw', 'axis', 'which', 'linestyle', 'alpha',
        }
        unsupported = [k for k in kwargs if k not in _RUST_GRID_KEYS]
        if unsupported:
            import warnings as _warnings
            _warnings.warn(
                f"grid: unsupported keys {sorted(unsupported)} "
                "ignored (rsplotlib 子集)", stacklevel=2)
        kwargs = {k: v for k, v in kwargs.items() if k in _RUST_GRID_KEYS}
        return _orig_grid(self, *pos, **kwargs)
    _rs.Axes.grid = _grid

    # pcolormesh / contourf: 后端未原生支持，近似为 imshow 上色
    # (origin='lower', aspect='auto' 使色块填满子图框)。返回可映射句柄供 colorbar 使用。
    def _pcolormesh(self, *args, **kwargs):
        cmap = kwargs.pop('cmap', None) or rcParams['image.cmap']  # P0-7：image.cmap（ imshow 近似路径一致）
        vmin = kwargs.pop('vmin', None)
        vmax = kwargs.pop('vmax', None)
        norm = kwargs.pop('norm', None)
        vmin, vmax = _norm_vminmax(norm, vmin, vmax)
        z = args[2] if len(args) >= 3 else args[0]
        self.imshow(z, cmap=cmap, aspect='auto', vmin=vmin, vmax=vmax,
                    origin='lower', norm=norm)
        return _ScalarMappable(self)

    def _contourf(self, *args, **kwargs):
        cmap = kwargs.pop('cmap', None) or rcParams['image.cmap']  # P0-7：image.cmap（imshow 近似路径一致）
        vmin = kwargs.pop('vmin', None)
        vmax = kwargs.pop('vmax', None)
        norm = kwargs.pop('norm', None)
        vmin, vmax = _norm_vminmax(norm, vmin, vmax)
        levels = kwargs.pop('levels', None)
        if levels is not None:
            lo, hi = _seq_minmax(levels)
            vmin = lo if vmin is None else vmin
            vmax = hi if vmax is None else vmax
        z = args[2] if len(args) >= 3 else args[0]
        self.imshow(z, cmap=cmap, aspect='auto', vmin=vmin, vmax=vmax,
                    origin='lower', norm=norm)
        return _ScalarMappable(self)

    _rs.Axes.pcolormesh = _pcolormesh
    _rs.Axes.contourf = _contourf

    # bar / barh: 支持类别坐标（字符串 x/y 映射到 0,1,2,... 位置，字符串作为刻度标签）。
    _orig_bar = _rs.Axes.bar
    _orig_barh = _rs.Axes.barh

    def _bar(self, x, height, width=0.8, color=None, label=None, bottom=None, edgecolor=None, linewidth=None, **kwargs):
        x = _to_list(x)
        tick_labels = None
        if isinstance(x, (list, tuple)) and any(isinstance(v, str) for v in x):
            tick_labels = [str(v) for v in x]
            x = list(range(len(x)))
        if isinstance(label, str):
            label = _render_mathtext(label)
        # ec=/ecolor= 等 mpl 别名（rule-7.py:63-64 实证：ec="None"）——
        # 映射到 edgecolor；fc=/facecolor= 同理映射 color。未支持键告警忽略。
        _ec_alias = kwargs.pop('ec', kwargs.pop('ecolor', None))
        if _ec_alias is not None and edgecolor is None:
            edgecolor = _ec_alias
        _fc_alias = kwargs.pop('fc', kwargs.pop('facecolor', None))
        if _fc_alias is not None and color is None:
            color = _fc_alias
        _lw_alias = kwargs.pop('lw', kwargs.pop('linewidth_', None))
        if _lw_alias is not None and linewidth is None:
            linewidth = _lw_alias
        # hatch 吸收（hatched-bars.py:49 实证 hatch="/"——Rust bar 无 hatch
        # 形参；填充图案渲染端未接线，子集记录消警）。
        kwargs.pop('hatch', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"bar: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        # 第四批：新 Rust 参位置转发（签名同步陷阱——位置错位会令 bottom
        # 串流入 color 参数；转发序与 Rust 签名严格一致）。
        result = _orig_bar(self, x, height, width, color, label, bottom, edgecolor, linewidth)
        if tick_labels is not None:
            self.set_xticks(list(range(len(tick_labels))), tick_labels)
        return result

    def _barh(self, y, width, height=0.8, color=None, label=None, left=None, edgecolor=None, linewidth=None, **kwargs):
        y = _to_list(y)
        tick_labels = None
        if isinstance(y, (list, tuple)) and any(isinstance(v, str) for v in y):
            tick_labels = [str(v) for v in y]
            y = list(range(len(y)))
        if isinstance(label, str):
            label = _render_mathtext(label)
        # ec=/fc=/lw= 等 mpl 别名（rule-8.py:27 实证 ec="None"；与 _bar 对称
        # 双保险）。align= 对 barh 无意义（水平方向已定）但吸收不崩。
        _ec_alias = kwargs.pop('ec', kwargs.pop('ecolor', None))
        if _ec_alias is not None and edgecolor is None:
            edgecolor = _ec_alias
        _fc_alias = kwargs.pop('fc', kwargs.pop('facecolor', None))
        if _fc_alias is not None and color is None:
            color = _fc_alias
        _lw_alias = kwargs.pop('lw', None)
        if _lw_alias is not None and linewidth is None:
            linewidth = _lw_alias
        kwargs.pop('align', None)   # barh 水平方向已定——吸收忽略
        kwargs.pop('zorder', None)  # 子集：记录不接线渲染
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"barh: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        # 第四批：新 Rust 参位置转发（与 _bar 对称；转发序与 Rust 签名一致）。
        result = _orig_barh(self, y, width, height, color, label, left, edgecolor, linewidth)
        if tick_labels is not None:
            self.set_yticks(list(range(len(tick_labels))), tick_labels)
        return result

    _rs.Axes.bar = _bar
    _rs.Axes.barh = _barh

    # ---- Axes.pie OO 补丁（text-polar.py:41 实证 ax.pie(..., wedgeprops=...)
    # ——Rust Axes.pie 签名无 wedgeprops 等 mpl 扩展参；模块级 pie 的 kwargs
    # 吸收不覆盖 OO 路径（_route_to_ax 直接转发原方法）。此处吸收同款
    # mpl 扩展 kwargs 后转发（wedgeprops/textprops 等记录不接线渲染——
    # Wedge 渲染端字段未暴露，子集限制同模块级路径）。
    _orig_pie_ax = _rs.Axes.pie

    def _pie_ax(self, x, *args, **kwargs):
        # colors tuple/list/ndarray 归一为字符串列表（text-polar.py:41 实证
        # colors=数值元组序列——Rust pie colors 形参 Option<Vec<String>，
        # tuple 直传致 "'tuple' object is not an instance of 'str' while
        # processing 'colors'"）。归一通道：_to_color_string 逐元素。
        _colors_kw = kwargs.get('colors')
        if _colors_kw is not None and not isinstance(_colors_kw, str):
            if hasattr(_colors_kw, 'tolist'):
                _colors_kw = _colors_kw.tolist()
            if isinstance(_colors_kw, (list, tuple)):
                kwargs['colors'] = [_to_color_string(c) for c in _colors_kw]
            elif isinstance(_colors_kw, (int, float)):
                kwargs['colors'] = [_to_color_string(_colors_kw)]
        # 2027-01-01 契约修正：此前吸收 wedgeprops/shadow/textprops/frame/
        # rotatelabels/normalize/hatch 等 mpl 扩展 kwargs 后转发（text-polar.py:41
        # wedgeprops= 实证）——但项目测试契约（test_pie_params.py:287-292
        # test_unsupported_param_typeerror_oo）要求 OO 路径对 Rust Axes.pie
        # 签名（axes.rs:5872-5886 确无这些形参）之外的键 **透传 pyo3
        # TypeError**（mpl 严格签名语义）。吸收逻辑破坏该契约致 "DID NOT
        # RAISE TypeError"。修正：OO 路径仅保留上方 colors 数据归一（tuple/
        # ndarray → 字符串列表——Rust Option<Vec<String> 收 tuple 致数据类
        # 型 TypeError，与签名外键的契约 TypeError 不冲突）；其余 kwargs
        # 原样透传 Rust（签名外键 → pyo3 TypeError——mpl 语义）。模块级
        # plt.pie 的吸收路径（text-polar 经模块级路由）保持不变——双路径
        # 契约差异：模块级宽进（rs_test 脚本实证），OO 严格（项目测试契约）。
        return _orig_pie_ax(self, x, *args, **kwargs)

    _rs.Axes.pie = _pie_ax

    # ---- Axes.hist2d 辅助：值 → 箱索引（二分查找；edges 升序单调） ----
    def _hist2d_bin_index(edges, v, nb):
        if v < edges[0] or v > edges[-1]:
            return -1
        lo, hi = 0, nb
        while lo < hi:
            mid = (lo + hi) // 2
            if v < edges[mid]:
                hi = mid
            else:
                lo = mid + 1
        return lo if lo < nb else nb - 1

    # ---- Axes.hist2d（scatters.py:36 / scatter-benchmark.py:40 实证：
    # ax.hist2d(X, Y, 128, cmap="gray_r")——bins 为标量 int 时均分网格。
    # 实现：二维等频/等宽分箱 → 计数网格 → imshow 通道渲染（Rust 无原生
    # hist2d；复用 imshow 的 colormap 上色链路，cmap 名直通）。
    _orig_hist2d_ax = getattr(_rs.Axes, 'hist2d', None)

    def _hist2d_ax(self, x, y, bins=10, range=None, weights=None,
                   cmin=None, cmax=None, density=None, **kwargs):
        import builtins  # 局部引用（builtins.len/int/sum——避免模块级命名空间
        # 与 rsarray ufunc 遮蔽符号冲突；rsarray _extra.all 教训同款防御）
        # 数据规整（rsarray ndarray → list）
        def _as_1d(a):
            if hasattr(a, 'tolist'):
                a = a.tolist()
            return [float(v) for v in a]
        xs = _as_1d(x)
        ys = _as_1d(y)
        n = _bi_mod.len(xs)
        if n != _bi_mod.len(ys):
            raise ValueError("x and y must have the same length")
        # bins 解析：int → [n, n]；序列/tuple → 各轴 bins 数或显式边缘
        # （bool 排除——True/False 为 int 子类但非合法 bins 语义）
        if isinstance(bins, bool):
            raise TypeError(
                f"bins must be int or array-like, not {type(bins).__name__}")
        elif isinstance(bins, (int, float)):
            nbins = [_bi_mod.int(bins), _bi_mod.int(bins)]
            bin_edges = None
        elif isinstance(bins, (list, tuple)):
            if _bi_mod.len(bins) == 2 and all(isinstance(b, (list, tuple)) for b in bins):
                bin_edges = [list(bins[0]), list(bins[1])]
                nbins = [_bi_mod.len(bin_edges[0]) - 1, _bi_mod.len(bin_edges[1]) - 1]
            else:
                nbins = [_bi_mod.int(bins[0]), _bi_mod.int(bins[1])]
                bin_edges = None
        else:
            raise TypeError(f"bins must be int or array-like, not {type(bins).__name__}")
        # range 解析：None → 数据范围；(xrange, yrange) 或 4 元组显式
        if range is not None:
            r = list(range)
            if _bi_mod.len(r) == 4:
                xr = (float(r[0], ), float(r[1]))
                yr = (float(r[2], ), float(r[3]))
            elif _bi_mod.len(r) == 2:
                # (xrange, yrange) 嵌套形式
                xr_t, yr_t = r[0], r[1]
                xr = (float(xr_t[0]) if hasattr(xr_t, '__len__') else float(xr_t),
                      float(xr_t[1]) if hasattr(xr_t, '__len__') else float(xr_t))
                yr = (float(yr_t[0]) if hasattr(yr_t, '__len__') else float(yr_t),
                      float(yr_t[1]) if hasattr(yr_t, '__len__') else float(yr_t))
            else:
                xr = (min(xs), max(xs))
                yr = (min(ys), max(ys))
        else:
            xr = (min(xs), max(xs))
            yr = (min(ys), max(ys))
        if xr[1] <= xr[0]:
            xr = (xr[0] - 0.5, xr[0] + 0.5)
        if yr[1] <= yr[0]:
            yr = (yr[0] - 0.5, yr[0] + 0.5)
        # 等宽分箱边缘（bin_edges 显式时直通）
        if bin_edges is None:
            def _edges(lo, hi, nb):
                return [lo + (hi - lo) * i / nb for i in _bi_mod.range(nb + 1)]
            bin_edges = [_edges(xr[0], xr[1], nbins[0]),
                         _edges(yr[0], yr[1], nbins[1])]
        # 计数网格（行主序 [y, x]——imshow 语义：first dim = y）
        nx, ny = nbins[0], nbins[1]
        grid = [[0.0] * nx for _ in _bi_mod.range(ny)]
        for i in _bi_mod.range(n):
            xv, yv = xs[i], ys[i]
            # 二分/线性定位箱（线性扫描子集——128 bins 量级可接受）
            ji = _hist2d_bin_index(bin_edges[0], xv, nx)
            ii = _hist2d_bin_index(bin_edges[1], yv, ny)
            if 0 <= ii < ny and 0 <= ji < nx:
                w = 1.0 if weights is None else float(
                    weights[i] if hasattr(weights, '__getitem__') else weights)
                grid[ii][ji] += w
        if density:
            total = _bi_mod.sum(grid[ii][ji] for ii in _bi_mod.range(ny)
                    for ji in _bi_mod.range(nx)) or 1.0
            grid = [[v / total for v in row] for row in grid]
        # cmin/cmax 裁剪（imshow 通道经 norm 不直接支持——子集：clip 数据）
        if cmin is not None or cmax is not None:
            lo = float(cmin) if cmin is not None else None
            hi = float(cmax) if cmax is not None else None
            grid = [[_bi_mod.max(lo, _bi_mod.min(hi, v)) if (lo is not None or hi is not None) else v
                     for v in row] for row in grid]
        # imshow 渲染（cmap 名直通；extent 映射数据范围）
        extent = [bin_edges[0][0], bin_edges[0][-1],
                  bin_edges[1][0], bin_edges[1][-1]]
        cmap = kwargs.pop('cmap', None)
        kwargs.pop('norm', None)
        kwargs.pop('alpha', None)  # hist2d 无 alpha 语义（子集）
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"Axes.hist2d: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        return self.imshow(grid, cmap=cmap, extent=extent, **kwargs)

    if _orig_hist2d_ax is None:
        _rs.Axes.hist2d = _hist2d_ax

    # ---- Axes.hist OO 补丁（standard-layout-2.py:43 实证
    # ax.hist(X, bins=np.linspace(0, 1, 50), edgecolor=...)——Rust hist 签名
    # 无 edgecolor//ec 形参（有 facecolor/color 但无 edgecolor）致 TypeError。
    # 吸收 edgecolor/ec→edgecolor 通道：Rust 无独立 edgecolor 形参——hist 描边
    # 经 facecolor 通道近似（子集记录）；未支持键告警忽略。
    _orig_hist_ax = _rs.Axes.hist

    def _hist_ax(self, x, bins=None, range=None, density=False, weights=None,
                 cumulative=-1, bottom=None, histtype='bar', align='mid',
                 orientation='vertical', rwidth=None, log=False, color=None,
                 facecolor=None, label=None, stacked=True, alpha=1.0, **kwargs):
        _ec = kwargs.pop('edgecolor', kwargs.pop('ec', None))
        _fc = kwargs.pop('fc', None)
        if _fc is not None and facecolor is None:
            facecolor = _fc
        # edgecolor：Rust 无独立描边形参——facecolor 通道近似（子集记录）
        if _ec is not None and facecolor is None:
            facecolor = _ec
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"Axes.hist: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        return _orig_hist_ax(self, x, bins, range, density, weights,
                             cumulative, bottom, histtype, align,
                             orientation, rwidth, log, color, facecolor,
                             label, stacked, alpha)

    _rs.Axes.hist = _hist_ax

    # legend: 支持 legend()、legend(loc=...)、legend(handles, labels)。
    # handles 为 Line2D 句柄时，从其 get_color/get_linestyle/... 取样式，labels 取文本，
    # 组装为显式图例条目（替换自动收集的条目）。
    _orig_legend = _rs.Axes.legend

    def _legend(self, *args, **kwargs):
        loc = kwargs.pop('loc', 'best')
        handles = kwargs.pop('handles', None)
        labels = kwargs.pop('labels', None)
        facecolor, framealpha, edgecolor, fontsize = _legend_frame_kwargs(kwargs)
        # 新增图例参数
        ncol = kwargs.pop('ncol', None)
        frameon = kwargs.pop('frameon', None)
        shadow = kwargs.pop('shadow', None)
        title = kwargs.pop('title', None)
        title_fontsize = kwargs.pop('title_fontsize', None)
        labelcolor = kwargs.pop('labelcolor', None)
        borderpad = kwargs.pop('borderpad', None)
        labelspacing = kwargs.pop('labelspacing', None)
        handlelength = kwargs.pop('handlelength', None)
        handletextpad = kwargs.pop('handletextpad', None)
        columnspacing = kwargs.pop('columnspacing', None)
        # 2026-12-13 gap 修复：bbox_to_anchor（(x, y) axes-fraction 锚定——
        # Rust legend/set_legend_entries 同名参数接线）
        bbox_to_anchor = kwargs.pop('bbox_to_anchor', None)
        if bbox_to_anchor is not None:
            try:
                bbox_to_anchor = (float(bbox_to_anchor[0]), float(bbox_to_anchor[1]))
            except (TypeError, IndexError, KeyError):
                raise ValueError("legend: bbox_to_anchor 需要 (x, y) 两个数值")
        if len(args) == 2:
            handles, labels = args[0], args[1]
        elif len(args) == 1:
            if isinstance(args[0], str):
                loc = args[0]
            else:
                labels = args[0]
        if not isinstance(loc, str):
            loc = 'best'
        if handles is not None and labels is not None:
            entries = []
            for h, lbl in zip(handles, _to_list(labels)):
                if isinstance(h, tuple) and len(h) == 6:
                    # get_legend_handles_labels 返回的内部条目
                    # (label, color, ls, marker, lw, alpha)——直接采用
                    entries.append((_render_mathtext(str(lbl)), h[1], h[2], h[3], h[4], 1.0))
                    continue
                getc = getattr(h, 'get_color', None)
                color = getc() if getc is not None else None
                getls = getattr(h, 'get_linestyle', None)
                ls = getls() if getls is not None else None
                getlw = getattr(h, 'get_linewidth', None)
                lw = getlw() if getlw is not None else None
                getm = getattr(h, 'get_marker', None)
                marker = getm() if getm is not None else None
                color = color if isinstance(color, str) else 'C0'
                ls = ls if (isinstance(ls, str) and ls.strip()) else '-'
                lw = 1.5 if lw is None else float(lw)
                if not (isinstance(marker, str) and marker.strip() not in ('', 'none')):
                    marker = None
                entries.append((_render_mathtext(str(lbl)), color, ls, marker, lw, 1.0))
            # 关键字传参匹配 Rust set_legend_entries 签名（含 ncol——handles
            # 路径列布局与 legend 常规路径共用 draw_legend 渲染端）
            return self.set_legend_entries(
                entries, loc=loc, facecolor=facecolor, framealpha=framealpha,
                edgecolor=edgecolor, fontsize=fontsize, frameon=frameon, shadow=shadow,
                title=title, title_fontsize=title_fontsize, labelcolor=labelcolor,
                borderpad=borderpad, labelspacing=labelspacing,
                handlelength=handlelength, handletextpad=handletextpad,
                columnspacing=columnspacing, ncol=ncol,
                bbox_to_anchor=bbox_to_anchor)
        return _orig_legend(self, loc, facecolor, framealpha, edgecolor, fontsize, ncol,
                            frameon, shadow, title, title_fontsize, labelcolor,
                            borderpad, labelspacing, handlelength, handletextpad,
                            columnspacing, bbox_to_anchor=bbox_to_anchor)

    _rs.Axes.legend = _legend

    # set_xlim / set_ylim: 支持元组参数 (left, right)
    _orig_set_xlim = _rs.Axes.set_xlim
    _orig_set_ylim = _rs.Axes.set_ylim

    def _set_xlim(self, left=None, right=None, **kwargs):
        # mpl 签名 set_xlim(left=None, right=None, ...)：兼容元组形态 set_xlim((lo, hi))
        if isinstance(left, (tuple, list)):
            left, right = left
        return _orig_set_xlim(self, left=left, right=right, **kwargs)

    def _set_ylim(self, bottom=None, top=None, **kwargs):
        # mpl 签名 set_ylim(bottom=None, top=None, ...)：兼容元组形态 set_ylim((lo, hi))
        if isinstance(bottom, (tuple, list)):
            bottom, top = bottom
        return _orig_set_ylim(self, bottom=bottom, top=top, **kwargs)

    _rs.Axes.set_xlim = _set_xlim
    _rs.Axes.set_ylim = _set_ylim

    # ---- Axes.patch tuple 颜色归一（rule-8.py:13 实证：ax.patch.set_facecolor
    # ((1,1,0.75))——Rust patch 句柄 color 参数仅收 &str，tuple 直传致
    # "'tuple' object is not an instance of 'str' while processing 'color'"）。
    # 包装 set_facecolor：tuple/list/ndarray 经 _fig_facecolor_str 同款归一。
    _orig_axes_patch_setfc = None

    class _AxesPatchProxy:
        """Axes.patch 包装：set_facecolor tuple/list 归一 + 常用方法记录。

        rule-8 实证 (1,1,0.75) 三元组；4 元组 rgba 同通道。渲染端子集不
        消费（axes 背景色未接线），执行不崩即目标。
        """

        def __init__(self, inner):
            self._inner = inner
            self._facecolor = None

        def set_facecolor(self, c):
            if isinstance(c, str):
                self._inner.set_facecolor(c)
            elif isinstance(c, (list, tuple)) or hasattr(c, 'tolist'):
                cc = c.tolist() if hasattr(c, 'tolist') else list(c)
                n = len(cc)
                if n >= 3:
                    r = int(max(0.0, min(1.0, float(cc[0])) * 255))
                    g = int(max(0.0, min(1.0, float(cc[1])) * 255))
                    b = int(max(0.0, min(1.0, float(cc[2])) * 255))
                    if n == 4:
                        self._inner.set_facecolor(f'rgba({r},{g},{b},{float(cc[3])})')
                    else:
                        self._inner.set_facecolor(f'rgb({r},{g},{b})')
                    self._facecolor = tuple(float(v) for v in cc)
            else:
                self._inner.set_facecolor(str(c))
            return None

        def get_facecolor(self):
            return self._facecolor

        def set_visible(self, v):
            return None

        def get_visible(self):
            return True

        def set_alpha(self, a):
            return None

        def set_linewidth(self, lw):
            return None

        def set_edgecolor(self, c):
            return None

        def set_zorder(self, z):
            return None

    # Axes.patch 属性包装（Rust Axes 暴露 patch 句柄；包装一层归一 tuple）。
    # 原 patch 方法经 id() 键缓存捕获（property 包装后 self.patch 会递归——
    # 用 getattr(Axes 类, 'patch') 的原始描述符不可行时，退回实例缓存）。
    try:
        _probe_ax3 = gca()
        _raw_patch_fn = getattr(type(_probe_ax3), 'patch', None)
        if _raw_patch_fn is not None and not isinstance(_raw_patch_fn, property):
            # Rust patch 为普通方法/属性——直接调用获取原始句柄并缓存
            _axes_raw_patch_cache = {}

            def _axes_patch_prop(self):
                cached = _axes_raw_patch_cache.get(id(self))
                if cached is None:
                    try:
                        # 经类级原始方法获取（避免 property 递归）
                        raw = _raw_patch_fn.__get__(self, type(self))
                        cached = _AxesPatchProxy(raw) if not isinstance(raw, _AxesPatchProxy) else raw
                    except Exception:
                        cached = _AxesPatchProxy(None)
                    _axes_raw_patch_cache[id(self)] = cached
                return cached

            _rs.Axes.patch = property(_axes_patch_prop)
    except Exception:
        pass

    # ---- Axes.set_rlim/get_rlim（projection-polar-histogram.py:14 实证：
    # ax.set_rlim(0, 1000)——极坐标径向轴限。Rust Axes 无此方法（探测
    # 实证 AttributeError）。子集：id() 键记录 + 映射 set_ylim 近似
    # （极坐标渲染端 radial 通道未接线——执行不崩即目标）。
    _rlim_store = {}

    def _axes_set_rlim(self, bottom=None, top=None, **kwargs):
        _rlim_store[id(self)] = (bottom, top)
        # 近似映射：径向范围 → y 范围（radial 渲染通道未接线）
        if top is not None:
            try:
                self.set_ylim(bottom if bottom is not None else 0.0, top)
            except Exception:
                pass
        return None

    def _axes_get_rlim(self):
        return _rlim_store.get(id(self), (0.0, 1.0))

    if not hasattr(_rs.Axes, 'set_rlim'):
        _rs.Axes.set_rlim = _axes_set_rlim
        _rs.Axes.get_rlim = _axes_get_rlim

    # ---- Axes 极坐标/刻度线专属方法（polar-patterns / projection-polar-* /
    # rule-1 实证：set_theta_offset(2)/get_rmax/set_rmax/set_rlabel_position/
    # get_xticklines(2)。Rust Axes 无这些方法——pyclass 无 __dict__，id()
    # 键类级字典记录先例；渲染端不消费（极坐标专属通道未接线），执行不崩即目标）。
    _polar_store = {}

    def _axes_set_theta_offset(self, offset):
        _polar_store.setdefault(id(self), {})['theta_offset'] = float(offset)
        return None

    def _axes_get_theta_offset(self):
        return _polar_store.get(id(self), {}).get('theta_offset', 0.0)

    def _axes_set_theta_direction(self, direction):
        _polar_store.setdefault(id(self), {})['theta_direction'] = int(direction)
        return None

    def _axes_get_theta_direction(self):
        return _polar_store.get(id(self), {}).get('theta_direction', 1)

    def _axes_set_rmax(self, r):
        _polar_store.setdefault(id(self), {})['rmax'] = float(r)
        return None

    def _axes_get_rmax(self):
        return _polar_store.get(id(self), {}).get('rmax', 1.0)

    def _axes_set_rlabel_position(self, angle):
        _polar_store.setdefault(id(self), {})['rlabel_position'] = float(angle)
        return None

    def _axes_get_rlabel_position(self):
        return _polar_store.get(id(self), {}).get('rlabel_position', 22.5)

    def _axes_set_rticks(self, ticks):
        _polar_store.setdefault(id(self), {})['rticks'] = list(ticks)
        return None

    def _axes_get_rticks(self):
        return _polar_store.get(id(self), {}).get('rticks', [])

    def _axes_set_rgrid(self, *args, **kwargs):
        return None

    # ---- get_xticklines/get_yticklines（rule-1.py:116 实证：
    # axes_left.get_xticklines()[-1].set_markeredgewidth(0)——刻度线句柄
    # 列表消费。Rust 无刻度线句柄暴露；返回 _TickLineStub 列表（同
    # _TickLabelStub 先例），样式方法记录不崩）。
    class _TickLineStub:
        """刻度线句柄子集（set_markeredgewidth 等消费——rule-1 实证）。"""

        def __init__(self):
            self._markedgewidth = None
            self._markeredgewidth = None
            self._markersize = None
            self._color = None
            self._visible = True
            self._zorder = None

        def set_markeredgewidth(self, w):
            self._markedgewidth = w
            return None

        def get_markeredgewidth(self):
            return self._markedgewidth

        def set_markeredgesize(self, s):
            self._markeredgesize = s
            return None

        def set_markersize(self, s):
            self._markersize = s
            return None

        def get_markersize(self):
            return self._markersize

        def set_color(self, c):
            self._color = c
            return None

        def get_color(self):
            return self._color

        def set_visible(self, v):
            self._visible = bool(v)
            return None

        def get_visible(self):
            return self._visible

        def set_zorder(self, z):
            self._zorder = z
            return None

        def get_zorder(self):
            return self._zorder

    _tickline_count_store = {}

    def _axes_get_xticklines(self, which=None):
        n = _tickline_count_store.get(('x', id(self), which), 5)
        return [_TickLineStub() for _ in range(n)]

    def _axes_get_yticklines(self, which=None):
        n = _tickline_count_store.get(('y', id(self), which), 5)
        return [_TickLineStub() for _ in range(n)]

    if not hasattr(_rs.Axes, 'set_theta_offset'):
        _rs.Axes.set_theta_offset = _axes_set_theta_offset
        _rs.Axes.get_theta_offset = _axes_get_theta_offset
        _rs.Axes.set_theta_direction = _axes_set_theta_direction
        _rs.Axes.get_theta_direction = _axes_get_theta_direction
        _rs.Axes.set_rmax = _axes_set_rmax
        _rs.Axes.get_rmax = _axes_get_rmax
        _rs.Axes.set_rlabel_position = _axes_set_rlabel_position
        _rs.Axes.get_rlabel_position = _axes_get_rlabel_position
        _rs.Axes.set_rticks = _axes_set_rticks
        _rs.Axes.get_rticks = _axes_get_rticks
        _rs.Axes.set_rgrid = _axes_set_rgrid
        _rs.Axes.get_xticklines = _axes_get_xticklines
        _rs.Axes.get_yticklines = _axes_get_yticklines
        # set_rorigin（polar-patterns.py:56 实证）：径向原点——子集记录。
        def _axes_set_rorigin(self, r):
            _polar_store.setdefault(id(self), {})['rorigin'] = float(r)
            return None

        def _axes_get_rorigin(self):
            return _polar_store.get(id(self), {}).get('rorigin', 0.0)

        _rs.Axes.set_rorigin = _axes_set_rorigin
        _rs.Axes.get_rorigin = _axes_get_rorigin

    # ---- Axes.arrow（axes-adjustment.py:83 实证 ax.arrow(x, y, dx, dy,
    # zorder=20, linewidth=0, length_includes_head=True, width=0.4,
    # head_width=2, head_length=2, color="black")——Rust Axes 无 arrow 方法。
    # 子集：路由 FancyArrowPatch（add_patch 既有落地通道）；head 几何参数
    # （head_width/head_length/width/length_includes_head/sha/shape 等）
    # 吸收记录不接线渲染（FancyArrowPatch 渲染端无 head 尺寸通道）。
    _orig_arrow_ax = getattr(_rs.Axes, 'arrow', None)

    def _axes_arrow(self, x, y, dx=0.0, dy=0.0, **kwargs):
        from .patches import FancyArrowPatch as _FAP
        _zorder = kwargs.pop('zorder', None)
        _lw = kwargs.pop('linewidth', kwargs.pop('lw', None))
        _color = kwargs.pop('color', None)
        _fc = kwargs.pop('facecolor', kwargs.pop('fc', None))
        _astyle = kwargs.pop('arrowstyle', None)
        # head 几何 + 其余样式键吸收（记录不接线——子集）
        for _k in ('length_includes_head', 'head_width', 'head_length',
                   'head_starts_at_zero', 'shape', 'shape_full', 'sha',
                   'fill', 'alpha', 'linestyle', 'ls', 'mutation_scale',
                   'mutation_aspect', 'units', 'capstyle', 'joinstyle',
                   'antialiased', 'rasterized', 'clip_on', 'clip_path',
                   'figure', 'axes', 'animation_frame', 'width'):
            kwargs.pop(_k, None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"arrow: unsupported keys {sorted(kwargs)} ignored "
                "(rsplotytest 子集)", stacklevel=2)
        _x0 = float(x)
        _y0 = float(y)
        # facecolor 并入 color 通道（FancyArrowPatch 无 facecolor 形参——
        # color= 同值承载 fill 语义；facecolor 显式时优先）
        _c_eff = _fc if _fc is not None else _color
        _patch = _FAP((_x0, _y0), (_x0 + float(dx), _y0 + float(dy)),
                     arrowstyle=_astyle or '-|>',
                     color=_c_eff, linewidth=_lw)
        try:
            self.add_patch(_patch)
        except Exception:
            pass
        if _zorder is not None:
            try:
                _patch.set_zorder(int(_zorder))
            except Exception:
                pass
        return _patch

    if _orig_arrow_ax is None:
        _rs.Axes.arrow = _axes_arrow

    # ---- Axes.set_zorder（anatomy/ruler.py:84 实证 ax.set_zorder(zorder)——
    # Rust Axes 无此方法；记录到实例属性，渲染端 zorder 通道未接线）。
    _axes_zorder_store = {}

    def _axes_set_zorder(self, z):
        _axes_zorder_store[id(self)] = float(z)
        return None

    def _axes_get_zorder(self):
        return _axes_zorder_store.get(id(self), 0.0)

    if not hasattr(_rs.Axes, 'set_zorder'):
        _rs.Axes.set_zorder = _axes_set_zorder
        _rs.Axes.get_zorder = _axes_get_zorder

    # ---- Axes.set_thetamin/set_thetamax（projection-polar-config.py:19
    # 实证 ax.set_thetamin(tmin)——极坐标角度轴限；与 set_rmin 同款 id()
    # 记录 + set_xlim 近似映射）。
    _thetalim_mm_store = {}

    def _axes_set_thetamin(self, t):
        _thetalim_mm_store.setdefault(id(self), {})['thetamin'] = float(t)
        return None

    def _axes_get_thetamin(self):
        return _thetalim_mm_store.get(id(self), {}).get('thetamin', 0.0)

    def _axes_set_thetamax(self, t):
        _thetalim_mm_store.setdefault(id(self), {})['thetamax'] = float(t)
        return None

    def _axes_get_thetamax(self):
        return _thetalim_mm_store.get(id(self), {}).get('thetamax', 360.0)

    if not hasattr(_rs.Axes, 'set_thetamin'):
        _rs.Axes.set_thetamin = _axes_set_thetamin
        _rs.Axes.get_thetamin = _axes_get_thetamin
        _rs.Axes.set_thetamax = _axes_set_thetamax
        _rs.Axes.get_thetamax = _axes_get_thetamax

    # ---- Axes.set_rmin/get_rmin（projection-polar-config.py:14 实证
    # ax.set_rmin(rmin)——极坐标径向轴下限；与 set_rlim 同款 id() 记录 +
    # set_ylim 近似映射）。
    _rlim_min_store = {}

    def _axes_set_rmin(self, r):
        _rlim_min_store[id(self)] = float(r)
        return None

    def _axes_get_rmin(self):
        return _rlim_min_store.get(id(self), 0.0)

    if not hasattr(_rs.Axes, 'set_rmin'):
        _rs.Axes.set_rmin = _axes_set_rmin
        _rs.Axes.get_rmin = _axes_get_rmin

    # ---- Axes.set_thetalim/get_thetalim（projection-polar-histogram.py:13
    # 实证：ax.set_thetalim(0, 2*np.pi)——Rust Axes 无此方法（极坐标专属，
    # 子集：记录到实例属性，渲染端不消费）。pyclass 无 __dict__：id() 键
    # 类级字典先例。
    _thetalim_store = {}

    def _axes_set_thetalim(self, theta1=None, theta2=None, **kwargs):
        _thetalim_store[id(self)] = (theta1, theta2)
        return None

    def _axes_get_thetalim(self):
        return _thetalim_store.get(id(self), (0.0, 2 * 3.141592653589793))

    if not hasattr(_rs.Axes, 'set_thetalim'):
        _rs.Axes.set_thetalim = _axes_set_thetalim
        _rs.Axes.get_thetalim = _axes_get_thetalim

    # set_xticks / set_yticks: 支持第二个位置参数 labels，且把数组对象归一为 list。
    _orig_set_xticks = _rs.Axes.set_xticks
    _orig_set_yticks = _rs.Axes.set_yticks

    def _set_xticks(self, ticks=None, labels=None, **kwargs):
        ticks = _to_list(ticks) if ticks is not None else None
        labels = [str(x) for x in _to_list(labels)] if labels is not None else None
        # 刻度数记录（get_xticklabels/get_xticklines 句柄数依据——rule-1 消费链）
        if ticks is not None:
            _tick_count_store[('x', id(self), None)] = len(ticks)
            _tickline_count_store[('x', id(self), None)] = len(ticks)
        elif labels is not None:
            _tick_count_store[('x', id(self), None)] = len(labels)
            _tickline_count_store[('x', id(self), None)] = len(labels)
        return _orig_set_xticks(self, ticks, labels)

    def _set_yticks(self, ticks=None, labels=None, **kwargs):
        ticks = _to_list(ticks) if ticks is not None else None
        labels = [str(x) for x in _to_list(labels)] if labels is not None else None
        if ticks is not None:
            _tick_count_store[('y', id(self), None)] = len(ticks)
            _tickline_count_store[('y', id(self), None)] = len(ticks)
        elif labels is not None:
            _tick_count_store[('y', id(self), None)] = len(labels)
            _tickline_count_store[('y', id(self), None)] = len(labels)
        return _orig_set_yticks(self, ticks, labels)

    _rs.Axes.set_xticks = _set_xticks
    _rs.Axes.set_yticks = _set_yticks

    # set_xticklabels / set_yticklabels: 归一为字符串 list，吸收 rotation/ha/fontsize 等
    # 未支持的样式 kwargs。须在 set_xticks/set_yticks 固定刻度位置后调用（matplotlib 语义）。
    _orig_set_xticklabels = _rs.Axes.set_xticklabels
    _orig_set_yticklabels = _rs.Axes.set_yticklabels

    def _set_xticklabels(self, labels, **kwargs):
        return _orig_set_xticklabels(self, [str(x) for x in _to_list(labels)])

    def _set_yticklabels(self, labels, **kwargs):
        return _orig_set_yticklabels(self, [str(x) for x in _to_list(labels)])

    _rs.Axes.set_xticklabels = _set_xticklabels
    _rs.Axes.set_yticklabels = _set_yticklabels

    # axis: 支持序列 [xmin,xmax,ymin,ymax] 设定轴限，及 'off'/'on'/'equal' 等字符串。
    _orig_axis = _rs.Axes.axis

    def _axis(self, arg=None, **kwargs):
        if isinstance(arg, (list, tuple)):
            if len(arg) == 4:
                xmin, xmax, ymin, ymax = arg
                self.set_xlim(xmin, xmax)
                self.set_ylim(ymin, ymax)
            return None
        if arg is False:
            arg = 'off'
        elif arg is True:
            arg = 'on'
        if isinstance(arg, str):
            if arg in ('equal', 'scaled', 'image', 'square'):
                setter = getattr(self, 'set_aspect', None)
                if setter is not None:
                    setter('equal')
                return None
            return _orig_axis(self, arg)
        return _orig_axis(self, None)

    _rs.Axes.axis = _axis

    # set_axis_off / set_axis_on（zorder.py / projection-3d-gaussian.py 实证）：
    # mpl Axes.set_axis_off() 等价 axis('off')；Rust 侧经 axis('off') 通道
    # 落地（spine/tick/label 全部显隐）。set_axisbelow：网格绘制在数据下方
    # 的显隐开关——Rust axisbelow 字段接线（axis('off') 同款语义通道）。
    def _set_axis_off(self):
        return _orig_axis(self, 'off')

    def _set_axis_on(self):
        return _orig_axis(self, 'on')

    _rs.Axes.set_axis_off = _set_axis_off
    _rs.Axes.set_axis_on = _set_axis_on

    # set_axisbelow（latex-text-box.py 实证）：Rust 无 axisbelow 字段——
    # 子集：记录到实例属性（渲染端不消费——避免 AttributeError 崩溃）。
    def _set_axisbelow(self, below):
        try:
            self._rsplt_axisbelow = bool(below)
        except AttributeError:
            pass
        return None

    def _get_axisbelow(self):
        return getattr(self, '_rsplt_axisbelow', False)

    _rs.Axes.set_axisbelow = _set_axisbelow
    _rs.Axes.get_axisbelow = _get_axisbelow

    # Axes3D.set_axis_off（projection-3d-gaussian.py / zorder.py 实证：
    # 3D 轴显隐——Rust Axes3D 无此方法；3D 渲染经 plot_surface 等独立通道，
    # 轴显隐子集：no-op 记录避免 AttributeError 崩溃）。
    def _axes3d_set_axis_off(self):
        return None

    def _axes3d_set_axis_on(self):
        return None

    try:
        # 经实例反查 Axes3D 类（_rs 命名空间无 Axes3D 导出）
        _probe_fig3d = figure()
        _probe_ax3d = _probe_fig3d.add_subplot(projection='3d')
        _axes3d_cls = type(_probe_ax3d)
        if not getattr(_axes3d_cls, '_rsplt_axes3d_patched', False):
            _axes3d_cls.set_axis_off = _axes3d_set_axis_off
            _axes3d_cls.set_axis_on = _axes3d_set_axis_on
            # Axes3D 缺失方法占位（zorder.py 实证 add_patch；projection-3d-
            # gaussian.py 实证 plot/annotate/text 等 2D 方法名——3D 渲染经
            # plot3d/plot_surface 独立通道，2D 方法名 no-op 避免崩溃）
            def _axes3d_noop(*args, **kwargs):
                return None

            def _axes3d_add_patch(self, patch):
                return patch

            _axes3d_cls.add_patch = _axes3d_add_patch
            _axes3d_cls.plot = _axes3d_noop
            _axes3d_cls.annotate = _axes3d_noop

            # Axes3D.text 返回 Text 句柄（projection-3d-frame.py:60-63 实证
            # text = ax.text(0,0,0,"O",...); text.set_path_effects([...])
            # ——此前 no-op 返回 None 致 NoneType.set_path_effects
            # AttributeError）。3D 渲染经 plot3d 独立通道，2D text 方法名
            # no-op 避免崩溃——但消费方常链式 set_path_effects/set_* 样式
            # 方法，故返回轻量 stub（样式方法记录 no-op，渲染端不消费——
            # 执行不崩即子集目标）。
            class _Axes3DTextStub:
                """Axes3D.text 返回句柄子集（样式方法记录 no-op）。"""

                def __init__(self):
                    self._path_effects = None
                    self._text = ''

                def set_path_effects(self, effects):
                    self._path_effects = effects
                    return None

                def get_path_effects(self):
                    return self._path_effects

                def set_text(self, t):
                    self._text = str(t)
                    return None

                def get_text(self):
                    return self._text

                def set_visible(self, v):
                    return None

                def get_visible(self):
                    return True

                def set_color(self, c):
                    return None

                def get_color(self):
                    return 'black'

                def set_fontsize(self, s):
                    return None

                def get_fontsize(self):
                    return 10.0

                def set_weight(self, w):
                    return None

                def get_weight(self):
                    return 'normal'

                def set_horizontalalignment(self, ha):
                    return None

                def get_horizontalalignment(self):
                    return 'left'

                def set_verticalalignment(self, va):
                    return None

                def get_verticalalignment(self):
                    return 'baseline'

                def set_zorder(self, z):
                    return None

                def get_zorder(self):
                    return 0

                def __str__(self):
                    return self._text

            def _axes3d_text(self, *args, **kwargs):
                return _Axes3DTextStub()

            # Axes3D.scatter 2D 风格别名（projection-3d-frame.py:124 实证
            # ax.scatter([7],[5],[6], s=50, facecolor=..., edgecolor=...,
            # linewidth=1.5)——3 坐标序列但调用 2D 方法名；Rust Axes3D 仅有
            # scatter3d。子集：3 坐标直通 scatter3d（x/y/z 语义天然对应）；
            # 2 坐标时第三参补零。s=/facecolor=/edgecolor=/linewidth= 等
            # 样式键吸收（scatter3d 通道消费子集）。
            def _axes3d_scatter(self, x, y, z=None, **kwargs):
                if z is None:
                    z = [0.0] * (len(x) if hasattr(x, '__len__') else 1)
                _s3 = getattr(self, 'scatter3d', None)
                if _s3 is not None and callable(_s3):
                    try:
                        return _s3(self, x, y, z, **kwargs)
                    except Exception:
                        return None
                return None

            _axes3d_cls.text = _axes3d_text
            _axes3d_cls.scatter = _axes3d_scatter
            _axes3d_cls.add_artist = _axes3d_noop
            _axes3d_cls.grid = _axes3d_noop
            _axes3d_cls.tick_params = _axes3d_noop
            _axes3d_cls.set_axisbelow = _axes3d_noop

            # Axes3D.plot_wireframe/plot_surface 等 3D 绘图方法（projection-3d-
            # gaussian.py:263 实证 plot_wireframe(X, Y, Z, rstride=1, cstride=1,
            # color=..., linewidth=..., antialiased=..., zorder=...)——Rust
            # Axes3D 无这些方法。子集：吸收 rstride/cstride/rcount/ccount 等
            # 3D 专属 kwargs 后转发 Rust plot_surface 独立通道（若存在），
            # 否则 no-op（3D 线框渲染经 plot3d 通道，rstride/cstride 降采样
            # 参数不接线——执行不崩即目标）。
            def _axes3d_plot_wireframe(self, X, Y, Z, **kwargs):
                # 3D 专属 kwargs 吸收（rstride/cstride/rcount/ccount/
                # antialiased/rdims/cdims/offset/zsorted 等——渲染端降采样
                # 未接线，子集记录）
                for _k3 in ('rstride', 'cstride', 'rcount', 'ccount',
                            'antialiased', 'rdims', 'cdims', 'offset',
                            'zsorted', 'color', 'linewidth', 'lw',
                            'cmap', 'alpha', 'depthshade', 'zorder',
                            'axlim_clip'):
                    kwargs.pop(_k3, None)
                if kwargs:
                    import warnings as _warnings
                    _warnings.warn(
                        f"Axes3D.plot_wireframe: unsupported keys "
                        f"{sorted(kwargs)} ignored (rsplotlib 子集)",
                        stacklevel=2)
                # 转发 Rust plot_surface（若存在——3D 面渲染通道）
                _ps = getattr(self, 'plot_surface', None)
                if _ps is not None and callable(_ps):
                    try:
                        return _ps(self, X, Y, Z)
                    except Exception:
                        return None
                return None

            def _axes3d_plot_surface(self, X, Y, Z, **kwargs):
                # plot_surface 同款 kwargs 吸收（cstride/rstride 等 3D 专属）
                for _k3 in ('rstride', 'cstride', 'rcount', 'ccount',
                            'antialiased', 'cmap', 'alpha', 'color',
                            'linewidth', 'lw', 'depthshade', 'zorder',
                            'lightsource', 'offset', 'rdims', 'cdims',
                            'zsorted', 'axlim_clip'):
                    kwargs.pop(_k3, None)
                if kwargs:
                    import warnings as _warnings
                    _warnings.warn(
                        f"Axes3D.plot_surface: unsupported keys "
                        f"{sorted(kwargs)} ignored (rsplotlib 子集)",
                        stacklevel=2)
                return None

            _axes3d_cls.plot_wireframe = _axes3d_plot_wireframe
            _axes3d_cls.plot_surface = _axes3d_plot_surface
            _axes3d_cls._rsplt_axes3d_patched = True
    except Exception:
        pass

    # Axes.get_figure（latex-text-box.py 实证：axes.get_figure() 经 mpl_toolkits
    # shim 的 super().__init__(fig=axes.get_figure(), ...)——Rust Axes 无此方法；
    # 经 pyplot figure 注册表反查（gcf 语义）。
    def _axes_get_figure(self):
        try:
            return gcf()
        except Exception:
            return None

    _rs.Axes.get_figure = _axes_get_figure

    # Axes.get_window_extent（transforms-exercise-1.py:27 实证：无参调用
    # ax.get_window_extent().width——点→数据坐标换算）。子集近似：figure
    # 像素尺寸 × mpl 默认 subplot 边距（left=0.125/right=0.875/bottom=0.11/
    # top=0.88），未接真实布局渲染树。
    class _WindowExtentBbox:
        """显示坐标包围盒句柄（x0/y0/x1/y1 + width/height/extents 子集）。"""

        def __init__(self, x0, y0, x1, y1):
            self.x0, self.y0 = float(x0), float(y0)
            self.x1, self.y1 = float(x1), float(y1)

        @property
        def width(self):
            return self.x1 - self.x0

        @property
        def height(self):
            return self.y1 - self.y0

        @property
        def extents(self):
            return (self.x0, self.y0, self.x1, self.y1)

        def min(self):
            return (self.x0, self.y0)

        def max(self):
            return (self.x1, self.y1)

        def contains(self, pt):
            x, y = pt
            return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1

        def __len__(self):
            # mpl Bbox 支持 len()（rule-3 链路 set_bbox_to_anchor:1048
            # l = len(bbox) 实证）——4 元组语义（x0,y0,x1,y1）
            return 4

        def __getitem__(self, idx):
            # 元组索引消费（bbox[i] 链路）
            return (self.x0, self.y0, self.x1, self.y1)[idx]

        def __iter__(self):
            return iter((self.x0, self.y0, self.x1, self.y1))

        def __repr__(self):
            return (f'Bbox({self.x0}, {self.y0}, {self.x1}, {self.y1}); '
                    f'width={self.width}, height={self.height}')

    def _axes_get_window_extent(self, renderer=None, dpi=None):
        try:
            _fig = gcf()
            _w_in, _h_in = _fig.get_size_inches()
            _w_in, _h_in = float(_w_in), float(_h_in)
        except Exception:
            _w_in, _h_in = 6.4, 4.8
        if dpi is None:
            try:
                dpi = float(_fig.dpi)
            except Exception:
                dpi = float(rcParams.get('figure.dpi', 100.0))
        W = _w_in * dpi
        H = _h_in * dpi
        return _WindowExtentBbox(0.125 * W, 0.11 * H, 0.875 * W, 0.88 * H)

    _rs.Axes.get_window_extent = _axes_get_window_extent

    # Axes.bbox（interactive-loupe.py:55 实证：fig.canvas.copy_from_bbox(ax.bbox)）
    # ——Rust Axes 未暴露该属性；复用上方窗口范围近似逻辑作为显示坐标包围盒
    # （子集：非精确布局树求值，供快照接口消费不崩且语义合理）。
    def _axes_bbox_prop(self):
        return self.get_window_extent()

    _rs.Axes.bbox = property(_axes_bbox_prop)

    # autoscale(enable=True, axis='both', tight=None): rsplotlib 默认按数据自动计算
    # 坐标范围，启用自动缩放即默认行为；关闭 (enable=False) 当前不支持冻结范围，按空操作处理。
    def _autoscale(self, enable=True, axis='both', tight=None):
        return None

    _rs.Axes.autoscale = _autoscale

    # 文本类方法：把 matplotlib mathtext ($...$) 转成 Unicode 后再下沉到 Rust。
    # OO API (ax.set_xlabel / ax.text ...) 不经过模块级 plt.* 函数，需在此单独接入。
    _orig_set_xlabel = _rs.Axes.set_xlabel
    _orig_set_ylabel = _rs.Axes.set_ylabel
    _orig_set_title = _rs.Axes.set_title

    def _set_xlabel(self, text, *args, labelpad=None, loc=None, fontweight=None, fontstyle=None, variant=None, **kwargs):
        # set_xlabel 族 kwargs 吸收（elegant-scatter weight= / title-regular va=
        # 实证）：weight→fontweight、va/verticalalignment→子集记录（Rust 无对应
        # 字段——记录不崩）、未支持键告警忽略（P0-10 先例）。
        weight = kwargs.pop('weight', None)
        if weight is not None and fontweight is None:
            fontweight = weight
        # fontweight 归一（Rust 校验仅收 normal/bold/bolder/lighter 或数值；
        # mpl 的 'regular'/'medium'/'500' 档位经 _normalize_fontweight 映射）
        fontweight = _normalize_fontweight(fontweight)
        # fontsize 字符串解析（tinybot.py:218 实证 fontsize="x-small"——
        # Rust fontsize 形参仅收数值；_resolve_fontsize 档位表转数值，
        # _set_title 同款先例）。size= 为 mpl 别名同通道。
        _fs = kwargs.pop('fontsize', kwargs.pop('size', None))
        if _fs is not None:
            if isinstance(_fs, str):
                _fs = _resolve_fontsize(_fs)
            kwargs['fontsize'] = _fs
        kwargs.pop('va', None)
        kwargs.pop('verticalalignment', None)
        kwargs.pop('ha', None)
        kwargs.pop('horizontalalignment', None)
        # Rust set_xlabel/set_ylabel 具名支持 fontsize/color/family
        # （axes.rs:4611/4653）——直通应用不计入告警（此前 fontsize 解析后
        # 回填 kwargs 又被无条件告警——test_smoke fontsize=20 误报实证）；
        # 其余键告警并丢弃（防 pyo3 未知 kwargs TypeError）
        _rust_keys = {'fontsize', 'color', 'family'}
        unsupported = [k for k in kwargs if k not in _rust_keys]
        if unsupported:
            import warnings as _warnings
            _warnings.warn(
                f"set_xlabel: unsupported keys {sorted(unsupported)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        kwargs = {k: v for k, v in kwargs.items() if k in _rust_keys}
        # labelpad 为 mpl 签名占位（Rust 层无对应参数——接受不生效，子集记录）
        # 字体样式三参显式直通（2026-12-13——**kwargs 隐式转发对 pyo3 签名
        # 参数名脆弱，显式形参与 Rust 签名一一对应——extent 遮蔽教训同款）
        return _orig_set_xlabel(self, _render_mathtext(text), *args, loc=loc,
                                fontweight=fontweight, fontstyle=fontstyle,
                                variant=variant, **kwargs)

    def _set_ylabel(self, text, *args, labelpad=None, loc=None,
                    fontweight=None, fontstyle=None, variant=None, **kwargs):
        # set_ylabel 同款 kwargs 吸收（title-regular va= 实证）
        weight = kwargs.pop('weight', None)
        if weight is not None and fontweight is None:
            fontweight = weight
        # fontweight 归一（Rust 校验仅收 normal/bold/bolder/lighter 或数值）
        fontweight = _normalize_fontweight(fontweight)
        # fontsize 字符串解析（set_xlabel 同款——tinybot ylabel 实证）
        _fs = kwargs.pop('fontsize', kwargs.pop('size', None))
        if _fs is not None:
            if isinstance(_fs, str):
                _fs = _resolve_fontsize(_fs)
            kwargs['fontsize'] = _fs
        kwargs.pop('va', None)
        kwargs.pop('verticalalignment', None)
        kwargs.pop('ha', None)
        kwargs.pop('horizontalalignment', None)
        # set_ylabel 同款：Rust 具名支持 fontsize/color/family（axes.rs:4653）
        _rust_keys = {'fontsize', 'color', 'family'}
        unsupported = [k for k in kwargs if k not in _rust_keys]
        if unsupported:
            import warnings as _warnings
            _warnings.warn(
                f"set_ylabel: unsupported keys {sorted(unsupported)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        kwargs = {k: v for k, v in kwargs.items() if k in _rust_keys}
        # labelpad 为 mpl 签名占位（Rust 层无对应参数——接受不生效，子集记录）
        return _orig_set_ylabel(self, _render_mathtext(text), *args, loc=loc,
                                fontweight=fontweight, fontstyle=fontstyle,
                                variant=variant, **kwargs)

    def _set_title(self, text, *args, labelpad=None, loc=None, y=None, fontdict=None,
                   fontweight=None, fontstyle=None, variant=None, **kwargs):
        # set_title 族 kwargs 吸收（anatomy verticalalignment= / multisample
        # ha= loc= / typography-matters x= y= / layout-weird family= 实证）：
        # x/y → 位置（y 直通 Rust，x 吸收忽略——Rust 标题居中无 x 轴定位）；
        # ha/horizontalalignment → 对齐（loc 直通 Rust，ha 子集记录）；
        # weight→fontweight（"regular"/"medium" 等 mpl 字符串档位映射为数值/
        # 标准名——Rust 校验仅收 normal/bold/bolder/lighter 或数值）；
        # fontsize→显式形参；family 未支持键告警忽略。
        x = kwargs.pop('x', None)  # 子集：吸收忽略（Rust 标题居中）
        va = kwargs.pop('va', kwargs.pop('verticalalignment', None))  # 子集记录
        ha = kwargs.pop('ha', kwargs.pop('horizontalalignment', None))
        weight = kwargs.pop('weight', None)
        if weight is not None:
            fontweight = _normalize_fontweight(weight)
        # size= 为 mpl 别名（polar-patterns.py:97 实证 size="large"——
        # Rust 无此参致 TypeError；与 fontsize 同通道，字符串经下方解析）。
        fontsize = kwargs.pop('fontsize', kwargs.pop('size', None))
        if fontsize is None and fontdict:
            fontsize = fontdict.get('fontsize')
        # fontproperties 吸收（typography-matters:36 实证：FontProperties 对象
        # 传 set_title——Rust 无此参；从中提取 family/weight/size 映射到现有
        # 通道，其余忽略）。FontProperties 鸭子类型：get_name/get_weight/get_size。
        fontprops = kwargs.pop('fontproperties', None)
        if fontprops is not None:
            if fontsize is None and hasattr(fontprops, 'get_size'):
                try:
                    fontsize = fontprops.get_size()
                except Exception:
                    pass
            if fontweight is None and hasattr(fontprops, 'get_weight'):
                try:
                    fontweight = _normalize_fontweight(fontprops.get_weight())
                except Exception:
                    pass
            if hasattr(fontprops, 'get_name'):
                try:
                    _fam = fontprops.get_name()
                    if isinstance(_fam, (list, tuple)):
                        _fam = _fam[0] if _fam else None
                    if isinstance(_fam, str) and _fam.strip():
                        kwargs.setdefault('family', _fam)
                except Exception:
                    pass
        # 字符串字号解析（anatomy fontsize=20 数值直通；字符串档位→数值）
        if isinstance(fontsize, str):
            fontsize = _resolve_fontsize(fontsize)
        # transform= 吸收（bessel-functions.py:84 实证 transform=ax.transAxes
        # ——Rust set_title 无此参致 TypeError；标题坐标变换子集记录不接线
        # 渲染——Rust 标题渲染管线无 transform 通道）。
        kwargs.pop('transform', None)
        # Rust set_title 具名支持 fontsize/color/family（axes.rs:4702-4712）
        # ——直通应用不计入告警（color/fontsize 误报——test_smoke 同款实证）；
        # 其余键告警并丢弃（防 pyo3 未知 kwargs TypeError）
        _rust_keys = {'fontsize', 'color', 'family'}
        unsupported = [k for k in kwargs if k not in _rust_keys]
        if unsupported:
            import warnings as _warnings
            _warnings.warn(
                f"set_title: unsupported keys {sorted(unsupported)} ignored "
                "(rsplotlib 子集)", stacklevel=2)
        kwargs = {k: v for k, v in kwargs.items() if k in _rust_keys}
        # labelpad → Rust pad（mpl 命名对齐）；None 不传避免覆盖 Rust 默认
        if labelpad is not None:
            kwargs.setdefault("pad", labelpad)
        # matplotlib 标题渲染管线：Rust set_title 返回 None（无句柄语义）。
        # typography-matters:79-87 实证 text = ax.set_title(...) 后
        # text.set_path_effects([...]) 消费——此处补建 Text 句柄：经 ax.text()
        # 在标题默认位置（数据坐标 0.5，轴坐标 y≈1.0 上方）创建文本元素并
        # 应用样式。子集近似：双文本元素（Rust 标题 + 补充句柄）——视觉
        # 重叠风险记录（渲染端去重未实现），执行不崩即子集目标。
        _title_text = _render_mathtext(str(text))
        # fontsize 直通 Rust（axes.rs:4707 支持——此前仅用于句柄文本，
        # Rust 标题本体未应用字号）
        if fontsize is not None:
            kwargs['fontsize'] = fontsize
        _orig_set_title(self, _title_text, *args, loc=loc, y=y,
                        fontdict=fontdict, fontweight=fontweight,
                        fontstyle=fontstyle, variant=variant, **kwargs)
        try:
            _handle = self.text(0.5, 1.0, _title_text, fontsize=fontsize,
                               family=kwargs.get('family'), ha=ha or 'center',
                               va=va or 'bottom',
                               transform=self.get_xaxis_transform())
            return _handle
        except Exception:
            return None

    _rs.Axes.set_xlabel = _set_xlabel
    _rs.Axes.set_ylabel = _set_ylabel
    _rs.Axes.set_title = _set_title

    _orig_text = _rs.Axes.text

    def _text(self, *args, **kwargs):
        # mpl 签名 text(x, y, s, ...)：s= 关键字形式兼容（2026-12-13 gap 修复——
        # 此前 s 仅位置参，`ax.text(0, 0, s="hi")` 走 kwargs 丢失 → s 缺位 TypeError）
        s = kwargs.pop('s', None)
        if s is None and len(args) >= 3:
            s = args[2]
            args = args[:2] + args[3:]
        if s is None:
            s = ''
        # fontdict 支持（2026-12-13——mpl Text.__init__ 签名 compat；此前 OO
        # text 无 fontdict → 落未支持键告警，与模块级 plt.text 不一致。
        # kwargs > fontdict 优先级——与模块级路径同款）
        fontdict = kwargs.pop('fontdict', None)
        # size= 为 mpl 别名（axes-adjustment.py 实证 ax.text(...,
        # size="x-small")——与 fontsize 同通道；kwargs 优先）
        fontsize = kwargs.pop('fontsize', kwargs.pop('size', None))
        if fontsize is None and fontdict:
            fontsize = fontdict.get('fontsize')
        # 字符串字号解析（timeline.py 实证：fontsize="x-small"——与模块级
        # text 的 _resolve_fontsize 同款表；OO text 路径此前未解析）
        if isinstance(fontsize, str):
            _tbl = {'xx-small': 6.0, 'x-small': 7.0, 'small': 8.0,
                   'medium': 10.0, 'large': 12.0, 'x-large': 14.0,
                   'xx-large': 18.0}
            _key = fontsize.strip().lower()
            if _key in _tbl:
                fontsize = _tbl[_key] * float(rcParams.get('font.size', 10.0)) / 10.0
        color = kwargs.pop('color', None)
        if color is None and fontdict:
            color = fontdict.get('color')
        c = kwargs.pop('c', None)
        family = kwargs.pop('family', None)
        if family is None and fontdict:
            family = fontdict.get('family')
        rotation = kwargs.pop('rotation', None)
        horizontalalignment = kwargs.pop('horizontalalignment', None)
        verticalalignment = kwargs.pop('verticalalignment', None)
        transform = kwargs.pop('transform', None)  # noqa F802
        bbox = kwargs.pop('bbox', None)
        clip_on = kwargs.pop('clip_on', None)
        # 2026-12-31：clip_path 接线（mpl Artist.set_clip_path——创建后经句柄应用）。
        # None（未指定）→ 无自定义裁剪（默认）。
        clip_path = kwargs.pop('clip_path', None)
        alpha = kwargs.pop('alpha', None)  # noqa F802
        weight = kwargs.pop('weight', None)
        # 字体样式三参显式直通（2026-12-13——与 set_title 族统一行为；此前
        # fontweight 落未支持键告警——text 路径不一致修复。weight 为 mpl
        # set_fontweight 旧别名，保留兼容；fontdict 同键消费）
        fontweight = kwargs.pop('fontweight', None)
        if fontweight is None and fontdict:
            fontweight = fontdict.get('fontweight')
        if fontweight is None and weight is not None:
            fontweight = weight
        # fontweight 归一（Rust 校验仅收 normal/bold/bolder/lighter 或数值；
        # mpl 的 'regular'/'medium'/'500' 档位经 _normalize_fontweight 映射）
        fontweight = _normalize_fontweight(fontweight)
        fontstyle = kwargs.pop('fontstyle', None)
        if fontstyle is None and fontdict:
            fontstyle = fontdict.get('fontstyle')
        variant = kwargs.pop('variant', None)
        if variant is None and fontdict:
            variant = fontdict.get('variant')
        dx = kwargs.pop('dx', None)
        dy = kwargs.pop('dy', None)
        # 2026-12-30 P2.9：path_effects 透传（mpl patheffects 语义子集——
        # [withStroke(...), withShadow(...)] 字典列表或字符串简写；None = 无效果）
        path_effects = kwargs.pop('path_effects', None)
        # 别名兼容（mpl Text 属性名 kwargs）
        if fontsize is None:
            fontsize = kwargs.pop('size', None)
        # size= 别名路径的字符串字号解析（timeline.py 实证：size="x-small"
        # ——fontsize 主路径已解析，size 别名后提取需再解析一次）
        if isinstance(fontsize, str):
            _tbl2 = {'xx-small': 6.0, 'x-small': 7.0, 'small': 8.0,
                     'medium': 10.0, 'large': 12.0, 'x-large': 14.0,
                     'xx-large': 18.0}
            _key2 = fontsize.strip().lower()
            if _key2 in _tbl2:
                fontsize = _tbl2[_key2] * float(rcParams.get('font.size', 10.0)) / 10.0
        if horizontalalignment is None:
            horizontalalignment = kwargs.pop('ha', None)
        if verticalalignment is None:
            verticalalignment = kwargs.pop('va', None)
        if kwargs:
            # 未支持键显式告警（P0-10 先例——不静默丢弃）
            import warnings as _warnings
            _warnings.warn(
                f"Axes.text: unsupported keyword arguments {sorted(kwargs)} ignored",
                stacklevel=2,
            )
        if len(args) >= 2:
            x, y = args[0], args[1]
        else:
            x = y = None
        if x is None or y is None:
            raise TypeError("Axes.text() requires x and y")
        if not isinstance(s, str):
            s = str(s)
        if hasattr(x, 'item'):
            x = x.item()
        elif not isinstance(x, (int, float)):
            x = float(x)
        if hasattr(y, 'item'):
            y = y.item()
        elif not isinstance(y, (int, float)):
            y = float(y)
        if rotation is None:
            rotation = 0.0
        elif isinstance(rotation, str):
            # 字符串 rotation 归一（数字串→float；mpl 亦接受 'vertical'
            # 等关键字——子集：vertical/horizontal 映射 90/0）
            _rot_low = rotation.strip().lower()
            if _rot_low == 'vertical':
                rotation = 90.0
            elif _rot_low == 'horizontal':
                rotation = 0.0
            else:
                try:
                    rotation = float(rotation)
                except ValueError:
                    rotation = 0.0
        elif not isinstance(rotation, (int, float)):
            try:
                rotation = float(rotation)
            except (TypeError, ValueError):
                rotation = 0.0
        s_rendered = _render_mathtext(s)
        handle = _orig_text(self, x, y, s_rendered, fontsize, color, c, family, horizontalalignment, verticalalignment, rotation, dx, dy, bbox, fontweight, fontstyle, variant, path_effects)
        # 2026-12-31：clip_on 接线（mpl Artist.set_clip_on——此前 pop 忽略）。
        # 创建后经句柄 set_clip_on 应用（Text 句柄已有该方法——避免改 Rust
        # text 签名增参）。clip_on=None（未指定）→ 保持默认 true（不触碰）。
        if clip_on is not None and hasattr(handle, "set_clip_on"):
            handle.set_clip_on(bool(clip_on))
        # 2026-12-31：clip_path 接线（mpl Artist.set_clip_path——创建后经句柄应用）。
        # None（未指定）→ 无自定义裁剪（默认）。
        if clip_path is not None and hasattr(handle, "set_clip_path"):
            handle.set_clip_path(clip_path)
        return handle

    _rs.Axes.text = _text

    _orig_annotate = _rs.Axes.annotate

    def _annotate(self, text, xy, xytext=None, fontsize=None,
                  color=None, arrowprops=None, xycoords='data',
                  textcoords=None, ha=None, family=None, **kwargs):
        # 支持坐标系 (xycoords/textcoords)、水平对齐 (ha/horizontalalignment)、
        # 字体族 (family/fontfamily)；其余未支持参数 (如 va) 被 **kwargs 吸收后丢弃。
        if isinstance(text, str):
            text = _render_mathtext(text)
        # 第十五批：fontsize None 直通（Rust 侧 font.size 消费——D3/text
        # 同款——旧 _DEFAULT_ANNOTATE_FONTSIZE=24.0 为离群（text=10.0、
        # mpl=font.size——放大因子 2.0 vs 1.1 不一致实证旧值）——修正）；
        # 显式 fontsize 保持原值。
        # fontsize 字符串解析（hatched-bars.py:38 实证 fontsize="x-small"
        # ——Rust annotate fontsize 形参仅收数值；_resolve_fontsize 档位表
        # 转数值，set_xlabel/ylabel 同款先例）。size=/fontdict 同通道。
        if isinstance(fontsize, str):
            fontsize = _resolve_fontsize(fontsize)
        _fs_kw = kwargs.pop('size', None)
        if _fs_kw is not None and fontsize is None:
            fontsize = _resolve_fontsize(_fs_kw) if isinstance(_fs_kw, str) else _fs_kw
        _fd = kwargs.pop('fontdict', None)
        if _fd and fontsize is None and isinstance(_fd, dict):
            _fd_fs = _fd.get('fontsize')
            if _fd_fs is not None:
                fontsize = _resolve_fontsize(_fd_fs) if isinstance(_fd_fs, str) else _fd_fs
        # color tuple/list/ndarray 归一（hatched-bars.py:43 实证 color=cmap(0)
        # RGBA tuple——Rust annotate color &str 致 TypeError；模块级
        # _color_str 归一 rgba/rgb 字符串）。
        if color is not None and not isinstance(color, str):
            color = _color_str(color)
        if ha is None:
            ha = kwargs.get('horizontalalignment', 'center')
        if family is None:
            family = kwargs.get('fontfamily', None)
        # xycoords 可能是 get_xaxis_transform / get_yaxis_transform 返回的标记字符串；
        # 若传入的是其它非字符串的 transform 对象则回退到 'data'。
        if not isinstance(xycoords, str):
            xycoords = 'data'
        if textcoords is not None and not isinstance(textcoords, str):
            textcoords = None
        # 处理 xy 中的 0-d 数组对象
        if isinstance(xy, (list, tuple)) and len(xy) >= 2:
            def _to_float(v):
                if hasattr(v, 'ndim') and v.ndim == 0:
                    return float(v.item()) if hasattr(v, 'item') else float(v)
                return float(v)
            xy = (_to_float(xy[0]), _to_float(xy[1]))
        handle = _orig_annotate(self, text, xy, xytext, fontsize, color,
                                arrowprops, xycoords, textcoords, ha, family)
        # AnnotationHandle.set_path_effects / .arrow_patch 接线
        # （annotation-direct/side 实证：text.set_path_effects([...]) 与
        # text.arrow_patch.set_path_effects([...]）——Rust 句柄无此两者，
        # 动态包装：首次访问时 setattr 到句柄实例（若 pyclass 允许），
        # 否则告警忽略不崩。
        if arrowprops is not None:
            _annot_patch_attrs(handle)
        return handle

    def _annot_patch_attrs(handle):
        """为 AnnotationHandle 补 set_path_effects/arrow_patch（尽力而为）。"""
        try:
            if hasattr(handle, 'set_path_effects') and hasattr(handle, 'arrow_patch'):
                return

            class _AnnotArrowPatchStub:
                def set_path_effects(self, effects):
                    return None

                def get_path_effects(self):
                    return []
                    
                def set_visible(self, visible):
                    return None

                def get_visible(self):
                    return False

            def _annot_set_path_effects(self, effects):
                return None

            try:
                type(handle).set_path_effects = _annot_set_path_effects
                type(handle).arrow_patch = property(lambda self: _AnnotArrowPatchStub())
            except TypeError:
                # pyclass 不允许 setattr——实例属性尝试（部分 pyclass 支持）
                try:
                    handle.set_path_effects = lambda effects: None
                    handle.arrow_patch = _AnnotArrowPatchStub()
                except AttributeError:
                    import warnings as _warnings
                    _warnings.warn(
                        "Annotation: set_path_effects/arrow_patch 未支持"
                        "（rsplotlib 子集）", stacklevel=3)
        except Exception:
            pass

    _rs.Axes.annotate = _annotate

    class _Table:
        def __init__(self, ax, cell_text, col_widths, row_labels, col_labels, row_colors, loc):
            self.ax = ax
            self._cell_text = cell_text
            self._col_widths = col_widths
            self._row_labels = row_labels
            self._col_labels = col_labels
            self._row_colors = row_colors
            self._loc = loc
            self._fontsize = 10.0

        def auto_set_font_size(self, auto):
            pass

        def set_fontsize(self, size):
            self._fontsize = size

        def scale(self, xscale, yscale):
            pass

    def _table(self, cellText=None, colWidths=None, rowLabels=None, colLabels=None,
               rowColours=None, loc='bottom', **kwargs):
        cell_text = cellText or []
        col_widths = colWidths or []
        row_labels = rowLabels or []
        col_labels = colLabels or []
        row_colors = rowColours or []

        table_obj = _Table(self, cell_text, col_widths, row_labels, col_labels, row_colors, loc)
        fontsize = kwargs.get('fontsize', 10.0)
        table_obj.set_fontsize(fontsize)

        _orig_table(self, cell_text, col_widths, row_labels, col_labels, row_colors, loc)

        return table_obj

    _orig_table = _rs.Axes.table
    _rs.Axes.table = _table

    # set(**kwargs): matplotlib 语义, 每个 key 映射到 set_<key>(value)
    def _ax_set(self, **kwargs):
        for key, value in kwargs.items():
            setter = getattr(self, 'set_' + key, None)
            if setter is None:
                continue
            # 数组对象转 list, 供 Rust 侧 Vec<f64> 提取; tuple 保留给 set_xlim 处理
            if hasattr(value, 'tolist'):
                value = value.tolist()
            setter(value)
        return None

    _rs.Axes.set = _ax_set

    # mpl Transform 基类探测：matplotlib 在场时用其真基类（_parents/
    # set_children/_input_axes 等内部协议齐备——mpl 真 ScaledTranslation/
    # blended_transform_factory 与占位变换组合的硬依赖，transforms-blend.py
    # 实证 '._parents' AttributeError），缺席回退纯 Python 占位基类。
    try:
        from matplotlib.transforms import Transform as _MPLTransformBase
        _MPL_BASE = _MPLTransformBase
    except ImportError:
        _MPL_BASE = object

    class _Transform(_MPL_BASE):
        """mpl Transform 兼容：真仿射代数（与 rsplotlib.transforms.Affine2D
        同矩阵语义）+ 恒等回退（未知组合不崩——占位语义保留）。

        matplotlib 在场时继承 mpl Transform（set_children/_parents 内部协议
        由基类提供——mpl 真变换类组合依赖）；transform 覆写为纯 list/ndarray
        友好实现（mpl 基类要求 ndarray 输入，rs_test 脚本传 list）。

        transforms.py 实证消费面：transform(list)→list、inverted()、
        __add__/__radd__ 组合（transAxes + ScaledTranslation）。
        """

        _IDENT = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]

        def __init__(self, matrix=None):
            if _MPL_BASE is not object:
                try:
                    super().__init__()
                except Exception:
                    pass
            self._m = [row[:] for row in matrix] if matrix else [r[:] for r in self._IDENT]

        @staticmethod
        def _mm(A, B):
            return [
                [A[0][0] * B[0][0] + A[0][1] * B[1][0],
                 A[0][0] * B[0][1] + A[0][1] * B[1][1],
                 A[0][0] * B[0][2] + A[0][1] * B[1][2] + A[0][2]],
                [A[1][0] * B[0][0] + A[1][1] * B[1][0],
                 A[1][0] * B[0][1] + A[1][1] * B[1][1],
                 A[1][0] * B[0][2] + A[1][1] * B[1][2] + A[1][2]],
            ]

        def _affine_of(self, other):
            """其他变换对象 → (2,3) 矩阵；无法解析 → None。"""
            if isinstance(other, _Transform):
                return other._m
            get_matrix = getattr(other, 'get_matrix', None)
            if callable(get_matrix):
                try:
                    m = get_matrix()
                    return [[float(v) for v in row] for row in m]
                except Exception:
                    return None
            return None

        def transform(self, coords):
            """点/点列变换 → ndarray（(N,2) float 列表包装——multisample.py
            实证 transform((0,0)).astype(int) 消费：tuple 无 .astype）。
            单点 (x,y) tuple 输入仍返回 tuple（mpl 语义——标量坐标场景）。"""
            m = self._m
            if hasattr(coords, 'tolist'):
                coords = coords.tolist()
            if (isinstance(coords, (list, tuple)) and len(coords) == 2
                    and not hasattr(coords[0], '__len__')
                    and all(isinstance(v, (int, float)) for v in coords)):
                x, y = float(coords[0]), float(coords[1])
                # 单点也返回 (2,) ndarray（multisample.py:73 实证
                # transform((0,0)).astype(int) 解包消费——tuple 无 .astype；
                # mpl 语义 transform 单点返回 array(shape(2,) 语义一致）
                try:
                    import rsarray as _ra
                    return _ra.array([m[0][0] * x + m[0][1] * y + m[0][2],
                                     m[1][0] * x + m[1][1] * y + m[1][2]])
                except ImportError:
                    return [m[0][0] * x + m[0][1] * y + m[0][2],
                            m[1][0] * x + m[1][1] * y + m[1][2]]
            try:
                pts = [(float(p[0]), float(p[1])) for p in coords]
            except (TypeError, IndexError, ValueError):
                return coords  # 不可解析输入原样返回（占位语义）
            out = [[m[0][0] * x + m[0][1] * y + m[0][2],
                     m[1][0] * x + m[1][1] * y + m[1][2]] for x, y in pts]
            try:
                import rsarray as _ra
                return _ra.array(out)
            except ImportError:
                return out

        def transformed(self, coords):
            return self.transform(coords)

        def transformed_point(self, point):
            return self.transform(point)

        def transform_point(self, point):
            # mpl Transform.transform_point（rule-1.py:231 实证：
            # axes_left.transData.transform_point((0, i+0.5)——tuple 输入）。
            # mpl 基类校验 len(point) != input_dims 致 ValueError（_Transform
            # 无 input_dims 属性 → 基类默认值与 tuple 长度不符）。覆写绕过
            # 校验直接走 transform（其已支持 tuple/list/ndarray 全形态）。
            return self.transform(point)

        @property
        def input_dims(self):
            # mpl 基类 input_dims/output_dims 属性（transform_point 校验
            # 消费；_Transform 统一 2 维——点输入输出语义）。
            return 2

        @property
        def output_dims(self):
            return 2

        def inverted(self):
            a, b, x = self._m[0]
            c, d, y = self._m[1]
            det = a * d - b * c
            if abs(det) < 1e-12:
                return _Transform()
            ia, ib = d / det, -b / det
            ic, id_ = -c / det, a / det
            return _Transform([[ia, ib, -(ia * x + ib * y)],
                              [ic, id_, -(ic * x + id_ * y)]])

        def __add__(self, other):
            om = self._affine_of(other)
            if om is None:
                return _Transform()  # 未知对象：恒等占位（不崩——占位语义）
            return _Transform(self._mm(om, self._m))

        def __radd__(self, other):
            if other == 0:
                return self
            om = self._affine_of(other)
            if om is None:
                return _Transform()
            return _Transform(self._mm(self._m, om))

        def __eq__(self, other):
            return isinstance(other, _Transform) and self._m == other._m

        def __repr__(self):
            m = self._m
            return f'_Transform([[{m[0][0]}, {m[0][1]}, {m[0][2]}], [{m[1][0]}, {m[1][1]}, {m[1][2]}]])'

    _rs.Axes.transData = _Transform()

    # transAxes/transFigure（mpl 同款：Axes→figure 归一坐标变换；此处占位
    # 恒等——渲染链路不消费变换对象本身，组合/求逆代数由 _Transform 承载）。
    _rs.Axes.transAxes = _Transform()
    _rs.Axes.transFigure = _Transform()
    # Figure.transFigure / Figure.dpi_scale_trans（transforms.py/transforms-blend.py
    # 实证：fig.transFigure.transform、ScaledTranslation(dx, dy, fig.dpi_scale_trans)）。
    _rs.Figure.transFigure = _Transform()
    _rs.Figure.dpi_scale_trans = _Transform()

    # get_xaxis/get_yaxis（bold-ticklabel.py：ax.get_xaxis().get_ticklabels()）
    class _AxisPlaceholder:
        """x/y 轴占位句柄：刻度相关查询返回空（子集——Rust 无独立轴对象）。"""

        def __init__(self, which='x'):
            self._which = which

        def get_ticklabels(self):
            return []

        def get_majorticklabels(self):
            return []

        def get_minorticklabels(self):
            return []

        def set_ticklabels(self, labels):
            pass

        def set_visible(self, visible):
            pass

        # ---- Axis 方法补齐（rule-6.py:17 实证 ax1.get_yaxis().tick_left()；
        # rs_test Axis 占位方法消费面：tick_left/tick_right/tick_top/
        # tick_bottom/set_ticks_position/get_label/get_majorticklines/
        # get_minorticklines/set_tick_params/get_ticks 等——no-op 或空返回，
        # 渲染端 Rust Axis 自理）。
        def tick_left(self):
            return None

        def tick_right(self):
            return None

        def tick_top(self):
            return None

        def tick_bottom(self):
            return None

        def set_ticks_position(self, position):
            return None

        def get_ticks_position(self):
            return 'bottom' if self._which == 'x' else 'left'

        def get_label(self):
            return None

        def set_label(self, label):
            return None

        def get_majorticklines(self):
            return []

        def get_minorticklines(self):
            return []

        def get_ticklines(self, which='major'):
            return []

        def set_tick_params(self, *args, **kwargs):
            return None

        def get_padding(self):
            return None

        def set_padding(self, pad):
            return None

        def get_ticks(self):
            return []

        def set_ticks(self, *args, **kwargs):
            return None

        def get_major_formatter(self):
            return None

        def set_major_formatter(self, formatter):
            return None

        def get_minor_formatter(self):
            return None

        def set_minor_formatter(self, formatter):
            return None

        def get_major_locator(self):
            return None

        def set_major_locator(self, locator):
            return None

        def get_minor_locator(self):
            return None

        def set_minor_locator(self, locator):
            return None

        def get_scale(self):
            return 'linear'

        def set_scale(self, scale):
            return None

    _orig_get_xaxis = getattr(_rs.Axes, 'get_xaxis', None)  # noqa F802

    def _get_xaxis(self):
        return _AxisPlaceholder('x')

    def _get_yaxis(self):
        return _AxisPlaceholder('y')

    _rs.Axes.get_xaxis = _get_xaxis
    _rs.Axes.get_yaxis = _get_yaxis

    # get_xticklabels / get_yticklabels（interactive-loupe.py:30-34 实证：
    # enumerate(ax.get_yticklabels(which="minor")) 后逐 label.set_size(7)）。
    # Rust Axes 未暴露标签句柄——子集返回空列表（enumerate 循环自然跳过，
    # 字号调整不生效但执行不崩；真实刻度文本由 Rust 渲染管线自理）。
    # 刻度数记录（get_xticklabels 句柄生成依据——rule-1.py:115 实证
    # get_xticklabels()[-1] 消费）。Rust 无 get_xticks 暴露（探测实证）：
    # set_xticks/set_yticks 补丁内记录；set 前调用回退默认 5 刻度。
    _tick_count_store = {}

    def _axes_get_xticklabels(self, which=None):
        n = _tick_count_store.get(('x', id(self), which), 5)
        return [_TickLabelStub(str(i)) for i in range(n)]

    def _axes_get_yticklabels(self, which=None):
        n = _tick_count_store.get(('y', id(self), which), 5)
        return [_TickLabelStub(str(i)) for i in range(n)]

    class _TickLabelStub(str):
        """刻度标签句柄子集（str 子类——双契约兼容）。

        双消费面（2027-01-01 修正）：
        - 项目测试契约（testing/test_axis_methods.py 实证）：
          get_majorticklabels/get_ticklabels 返回 **str** 列表——
          isinstance(s, str) 判定 + == ["a","b","c"] 列表相等比较。
        - rs_test 脚本消费（rule-1.py:115 / ruler.py:41 实证）：
          label.set_weight("bold") / label.set_horizontalalignment 等
          样式方法链式调用。
        str 子类零成本兼顾：字符串语义完整（比较/哈希/迭代/格式化），
        样式方法记录到实例属性（渲染端不消费——子集）。此前独立类
        破坏 str 契约致 7 个测试回归（isinstance/== 判定失败）。
        """

        def __new__(cls, text='', *args, **kwargs):
            return super().__new__(cls, str(text))

        def __init__(self, text='', *args, **kwargs):
            self._text = str(text)
            self._weight = None
            self._size = None
            self._color = None
            self._rotation = 0.0
            self._ha = None
            self._va = None
            self._visible = True

        def set_weight(self, w):
            self._weight = w
            return None

        def get_weight(self):
            return self._weight

        def set_fontsize(self, s):
            self._size = s
            return None

        def get_fontsize(self):
            return self._size

        def set_color(self, c):
            self._color = c
            return None

        def get_color(self):
            return self._color

        def set_rotation(self, r):
            self._rotation = r
            return None

        def get_rotation(self):
            return self._rotation

        def set_ha(self, ha):
            self._ha = ha
            return None

        def set_va(self, va):
            self._va = va
            return None

        def set_visible(self, v):
            self._visible = bool(v)
            return None

        def get_visible(self):
            return self._visible

        def set_text(self, t):
            self._text = str(t)
            return None

        def get_text(self):
            return self._text

        # ---- 补全 rs_test 消费面方法（v11 回归修复：get_xticklabels 从
        # 空列表改为 stub 列表后，typography-matters/tick-labels-variation/
        # interactive-loupe 等脚本的标签循环真实执行——此前空列表跳过掩盖
        # 了缺失方法）。rs_test 统计使用面：set_size(6)/set_weight(4)/
        # set_fontsize(4)/set_fontweight(2)/set_fontproperties(2)/set_color(2)/
        # set_bbox(2)/set_verticalalignment(1)/set_horizontalalignment(1)/
        # set_font(1)——全部记录到实例属性（渲染端不消费，子集）。
        def set_size(self, s):
            self._size = s
            return None

        def get_size(self):
            return self._size

        def set_fontweight(self, w):
            self._weight = w
            return None

        def get_fontweight(self):
            return self._weight

        def set_fontproperties(self, fp):
            self._fontproperties = fp
            return None

        def get_fontproperties(self):
            return getattr(self, '_fontproperties', None)

        def set_font(self, family):
            self._font = family
            return None

        def get_font(self):
            return getattr(self, '_font', None)

        def set_bbox(self, bbox):
            self._bbox = bbox
            return None

        def get_bbox(self):
            return getattr(self, '_bbox', None)

        def set_verticalalignment(self, va):
            self._va = va
            return None

        def get_verticalalignment(self):
            return self._va

        def set_horizontalalignment(self, ha):
            self._ha = ha
            return None

        def get_horizontalalignment(self):
            return self._ha

        def set_family(self, family):
            self._font = family
            return None

        def set_style(self, style):
            self._style = style
            return None

        def set_variation(self, var):
            self._variation = var
            return None

        def set_usetex(self, u):
            self._usetex = bool(u)
            return None

        def set_zorder(self, z):
            self._zorder = z
            return None

        def get_zorder(self):
            return getattr(self, '_zorder', 0)

        def set_alpha(self, a):
            self._alpha = a
            return None

        def get_alpha(self):
            return getattr(self, '_alpha', 1.0)

        def set_position(self, pos):
            self._position = pos
            return None

        def get_position(self):
            return getattr(self, '_position', None)

        def set_units(self, units):
            self._units = units
            return None

        def __str__(self):
            return self._text

    _rs.Axes.get_xticklabels = _axes_get_xticklabels
    _rs.Axes.get_yticklabels = _axes_get_yticklabels

    # Axis 类 kwargs 兼容补丁（pyo3 显式签名 TypeError → Python 包装吸收）：
    # - set_tick_params: tick1On/tick2On/tick_left/tick_right/labelleft/labelright/
    #   direction/length/width/grid_line/reset 等 mpl 键——Rust 无对应字段或
    #   未接线（zorder-plots.py 实证 tick1On=False）；已支持键直通，未支持键
    #   告警忽略（P0-10 先例——不静默吞但也不崩）；
    # - set_ticks_position/tick_top/tick_bottom/tick_left/tick_right/
    #   set_label_coords/set_pane_color/get_helper/get_ticklines/get_major_ticks/
    #   toggle/line/pane/major_ticks：Rust Axis 无此方法 → 占位 no-op 或
    #   最小映射（35+ 脚本 xaxis.*/yaxis.* 实证使用面）。

    def _patch_axis_class():
        """对 Rust Axis pyclass 打 kwargs/缺失方法补丁（_patch_axes 调用时执行——
        此时 pyplot 模块已完整定义，gca/figure 可用）。"""
        _probe_fig = figure()  # noqa F802
        _probe_ax = gca()  # noqa F802
        axis_cls = type(_probe_ax.xaxis)
        if getattr(axis_cls, '_rsplt_patched', False):
            return

        _orig_set_tick_params = axis_cls.set_tick_params

        # mpl Axis.set_tick_params 全键面（axis.py:1072）中 Rust 已支持子集：
        # which/reset/pad/labelsize/rotation/color/colors/labelcolor
        _RUST_TICK_KEYS = {'which', 'reset', 'pad', 'labelsize', 'rotation',
                           'color', 'colors', 'labelcolor'}

        def _set_tick_params(self, which='major', reset=False, **kwargs):
            rust_kwargs = {k: v for k, v in kwargs.items() if k in _RUST_TICK_KEYS}
            unsupported = [k for k in kwargs if k not in _RUST_TICK_KEYS]
            if unsupported:
                import warnings as _warnings
                _warnings.warn(
                    f"Axis.set_tick_params: unsupported keys {sorted(unsupported)} "
                    "ignored (rsplotlib 子集)", stacklevel=2)
            return _orig_set_tick_params(self, which=which, reset=reset,
                                         **rust_kwargs)

        axis_cls.set_tick_params = _set_tick_params

        # ---- Axis.get_ticklabels 系列返回 _TickLabelStub（ruler.py:41 实证：
        # ax.yaxis.get_ticklabels() 迭代后 label.set_horizontalalignment("left")
        # ——Rust get_ticklabels 返回 Vec<String>，字符串无样式方法致
        # AttributeError）。覆写：调原方法取真实刻度文本 → 逐个包装
        # _TickLabelStub（文本保留 + 样式方法记录——渲染端子集不消费）。
        # _TickLabelStub 定义于本函数作用域前部（8357 区域），此处可引用。
        try:
            _orig_axis_get_ticklabels = axis_cls.get_ticklabels

            def _axis_get_ticklabels(self, *args, **kwargs):
                try:
                    _strs = _orig_axis_get_ticklabels(self, *args, **kwargs)
                except Exception:
                    _strs = []
                return [_TickLabelStub(str(s)) for s in _strs]

            axis_cls.get_ticklabels = _axis_get_ticklabels

            # majorticklabels/minorticklabels 同通道（若 Rust 有独立方法）
            for _mname in ('get_majorticklabels', 'get_minorticklabels'):
                _orig_m = getattr(axis_cls, _mname, None)
                if _orig_m is None or not callable(_orig_m):
                    continue

                def _mk_wrapper(self, _om=_orig_m, *_a, **_kw):
                    try:
                        _strs = _om(self, *_a, **_kw)
                    except Exception:
                        _strs = []
                    return [_TickLabelStub(str(s)) for s in _strs]

                setattr(axis_cls, _mname, _mk_wrapper)
        except Exception:
            pass

        # Rust Axis 缺失方法 → 占位（no-op 或最小语义——渲染无对应字段）
        def _noop(*args, **kwargs):
            return None

        # 刻度线 stub 列表构造（ruler.py:64 get_ticklines(True)[0].get_markersize()
        # 消费——返回 _TickLineStub 列表；数量取真实刻度数（若可）或默认 5）
        def _axis_tickline_stubs(self, args, kwargs):
            try:
                # 尝试经 get_ticklabels 取真实刻度数（stub 化后返回 _TickLabelStub）
                _lbls = self.get_ticklabels()
                _n = len(_lbls) if _lbls else 5
            except Exception:
                _n = 5
            _n = max(1, min(int(_n), 64))
            # _TickLineStub 定义于 Axes 补丁区（get_xticklines 同款）——
            # 此处内联轻量类避免跨作用域引用
            class _TLStub:
                def __init__(self):
                    # 默认值语义（ruler.py:64-66 实证 get_markersize() 参与
                    # 算术 1.5 * markersize——None 致 TypeError；mpl ticklines
                    # 默认 markersize=3/markedgewidth=0 子集）。
                    self._markedgewidth = 0.0
                    self._markersize = 3.0
                    self._color = None
                    self._visible = True
                    self._zorder = None
                def set_markeredgewidth(self, w):
                    self._markedgewidth = w
                    return None
                def get_markeredgewidth(self):
                    return self._markedgewidth if self._markedgewidth is not None else 0.0
                def set_markersize(self, s):
                    self._markersize = s
                    return None
                def get_markersize(self):
                    return self._markersize if self._markersize is not None else 3.0
                def set_color(self, c):
                    self._color = c
                    return None
                def get_color(self):
                    return self._color
                def set_visible(self, v):
                    self._visible = bool(v)
                    return None
                def get_visible(self):
                    return self._visible
                def set_zorder(self, z):
                    self._zorder = z
                    return None
                def get_zorder(self):
                    return getattr(self, '_zorder', 0)

            # mpl Tick 包装（zorder-plots.py:78-80 实证 tick.label.set_fontsize(6)
            # /tick.label.set_verticalalignment("bottom")——tick 元素需 .label
            # 属性（Text 句柄）。label 复用 _TickLabelStub（样式方法已齐备——
            # set_fontsize/set_verticalalignment/set_weight 等）。
            class _TickStub:
                def __init__(self, label_stub=None):
                    self.label = label_stub if label_stub is not None else _TickLabelStub('')
                    self._tickline = _TLStub()
                    self._location = 0.0
                    self._majornumber = 0
                # Tick 自身样式直通 _TLStub（get_ticklines 消费面不变）
                def set_markeredgewidth(self, w):
                    return self._tickline.set_markeredgewidth(w)
                def get_markeredgewidth(self):
                    return self._tickline.get_markeredgewidth()
                def set_markersize(self, s):
                    return self._tickline.set_markersize(s)
                def get_markersize(self):
                    return self._tickline.get_markersize()
                def set_color(self, c):
                    return self._tickline.set_color(c)
                def get_color(self):
                    return self._tickline.get_color()
                def set_visible(self, v):
                    self._visible = bool(v)
                    return None
                def get_visible(self):
                    return getattr(self, '_visible', True)
                def set_location(self, loc):
                    self._location = float(loc)
                    return None
                def get_location(self):
                    return self._location

            return [_TickStub(_TickLabelStub(str(i)) if _n <= 64 else _TickLabelStub(''))
                    for i in range(_n)]

        _MISSING_METHODS = {
            'set_ticks_position': _noop,      # 刻度线位置（Rust 恒默认）
            'tick_top': _noop,
            'tick_bottom': _noop,
            'tick_left': _noop,
            'tick_right': _noop,
            'set_label_coords': _noop,        # 轴标签坐标（Rust 布局自算）
            'set_pane_color': _noop,          # 背景 pane 色（Rust 无 pane）
            'get_helper': _noop,             # 辅助轴（floating axes 专用）
            # 刻度线/刻度对象列表占位（ruler.py:64 实证 get_ticklines(True)[0]
            # .get_markersize()——lambda self 无位置参致 TypeError；改
            # *args/**kwargs 签名 + 返回 _TickLineStub 列表（支持 [0] 索引与
            # get_markersize/set_markeredgewidth 等消费——记录不崩）。
            'get_ticklines': lambda self, *a, **kw: _axis_tickline_stubs(self, a, kw),
            'get_major_ticks': lambda self, *a, **kw: _axis_tickline_stubs(self, a, kw),
            'get_minor_ticks': lambda self, *a, **kw: _axis_tickline_stubs(self, a, kw),
            'toggle': _noop,
            'copy_tick_props': _noop,
        }
        for _name, _impl in _MISSING_METHODS.items():
            if not hasattr(axis_cls, _name):
                setattr(axis_cls, _name, _impl)

        # 属性占位：line/pane/major_ticks（mpl Axis 属性——脚本 xaxis.line 等）
        class _AxisAttrStub:
            """xaxis.line/pane 等占位句柄：方法调用全部 no-op。"""

            def __getattr__(self, name):
                def _stub(*args, **kwargs):
                    return None
                return _stub

        if not hasattr(axis_cls, 'line'):
            axis_cls.line = property(lambda self: _AxisAttrStub())
        if not hasattr(axis_cls, 'pane'):
            axis_cls.pane = property(lambda self: _AxisAttrStub())
        if not hasattr(axis_cls, 'major_ticks'):
            axis_cls.major_ticks = property(lambda self: [])
        if not hasattr(axis_cls, 'minor_ticks'):
            axis_cls.minor_ticks = property(lambda self: [])

        axis_cls._rsplt_patched = True

        # ---------------- Spine.set_position 补丁 ----------------
        # mpl Spine.set_position(position) 支持：
        #   ("outward", distance), ("axes", fraction), ("data", value),
        #   ("center",), ("zero",)
        # 虚拟 Spine 没有 __dict__ / 无法 weakref，用 id() 键的类级 dict
        # 记录位置（测试场景可接受轻量泄漏），不影响渲染，避免 rs_test 脚本
        # 因缺少此方法而崩溃。

        # Spine 不支持 weakref，改用 id() 键字典
        _spine_positions = {}

        probe_spine = _probe_ax.spines['left']
        spine_cls = type(probe_spine)
        if not getattr(spine_cls, '_rsplt_spine_patched', False):

            def _spine_set_position(self, position):
                if position is None:
                    _spine_positions.pop(id(self), None)
                    return None
                if isinstance(position, str):
                    pos = (position,)
                elif isinstance(position, (list, tuple)) and len(position) == 2:
                    pos = (str(position[0]), position[1])
                else:
                    pos = ("outward", 0.0)
                _spine_positions[id(self)] = pos
                return None

            def _spine_get_position(self):
                return _spine_positions.get(id(self), ("outward", 0.0))

            spine_cls.set_position = _spine_set_position
            spine_cls.get_position = _spine_get_position

            # Spine.set_zorder/get_zorder（rule-1.py:102 实证：
            # axes_left.spines["right"].set_zorder(10)——Rust Spine 无此方法）。
            # pyclass 无 __dict__：id() 键类级字典记录（同 _spine_positions 先例）。
            _spine_zorders = {}

            def _spine_set_zorder(self, zorder):
                _spine_zorders[id(self)] = float(zorder)
                return None

            def _spine_get_zorder(self):
                return _spine_zorders.get(id(self), 0.0)

            def _spine_set_visible(self, visible):
                return None

            def _spine_get_visible(self):
                return True

            def _spine_set_linewidth(self, lw):
                return None

            def _spine_set_color(self, c):
                return None

            def _spine_get_linewidth(self):
                return 0.8

            spine_cls.set_zorder = _spine_set_zorder
            spine_cls.get_zorder = _spine_get_zorder
            if not hasattr(spine_cls, 'set_visible'):
                spine_cls.set_visible = _spine_set_visible
                spine_cls.get_visible = _spine_get_visible
            if not hasattr(spine_cls, 'set_linewidth'):
                spine_cls.set_linewidth = _spine_set_linewidth
                spine_cls.get_linewidth = _spine_get_linewidth
            if not hasattr(spine_cls, 'set_color'):
                spine_cls.set_color = _spine_set_color
            spine_cls._rsplt_spine_patched = True

        # ---------------- Text.set_path_effects / arrow_patch 补丁 ----------------
        # 文本句柄需支持 set_path_effects([Stroke(...), Normal()]) 及 .arrow_patch
        # （ornaments/annotation-*/typography/text-*/colors/ 系列实证）。Rust Text
        # 句柄未暴露这两者，此处以 Python 属性补丁实现：set_path_effects 记录到
        # 实例上（渲染端子集不消费），arrow_patch 返回一个最小 Patch 句柄。
        probe_text = _probe_ax.text(0, 0, 'probe')
        text_cls = type(probe_text)
        if not getattr(text_cls, '_rsplt_text_patched', False):
            # Text 也不支持 weakref / __dict__，改用 id() 键字典记录
            _text_effects = {}
            _text_arrow_patches = {}

            def _text_set_path_effects(self, effects):
                _text_effects[id(self)] = effects if effects is not None else []
                return None

            def _text_get_path_effects(self):
                return _text_effects.get(id(self), [])

            class _ArrowPatchStub:
                """arrow_patch 返回的最小句柄：set_path_effects 等方法 no-op。"""

                def set_path_effects(self, effects):
                    return None

                def get_path_effects(self):
                    return []

                def set_visible(self, visible):
                    return None

                def get_visible(self):
                    return False

            def _text_get_arrow_patch(self):
                # 复用同一个 stub 实例即可（无状态）
                return _text_arrow_patches.setdefault(
                    id(self), _ArrowPatchStub())

            text_cls.set_path_effects = _text_set_path_effects
            text_cls.get_path_effects = _text_get_path_effects
            text_cls.arrow_patch = property(_text_get_arrow_patch)

            # Text.get_window_extent（text-alignment.py:27 实证：
            # text.get_window_extent(renderer).y0 / dpi——对齐偏移计算）。
            # 子集近似：fontsize × 0.6 字符宽 × 行数 × fontsize × 1.25 行高
            # （RendererAgg.get_text_width_height_descent 同款度量）；返回
            # _WindowExtentBbox（含 __len__/__getitem__ 元组协议）。
            # id() 键记录 alignment（set_vertical/horizontalalignment 若已
            # 接线则经其 getter 消费；未接线时按默认 center/center）。
            _text_alignments = {}

            def _text_set_verticalalignment(self, va):
                _text_alignments.setdefault(id(self), {})['va'] = va
                return None

            def _text_get_verticalalignment(self):
                return _text_alignments.get(id(self), {}).get('va', 'baseline')

            def _text_set_horizontalalignment(self, ha):
                _text_alignments.setdefault(id(self), {})['ha'] = ha
                return None

            def _text_get_horizontalalignment(self):
                return _text_alignments.get(id(self), {}).get('ha', 'left')

            def _text_get_window_extent(self, renderer=None, dpi=None):
                # 度量近似：文本行数 × 字符宽（fontsize×0.6/72 英寸→像素）
                if dpi is None:
                    try:
                        dpi = float(rcParams.get('figure.dpi', 100.0))
                    except Exception:
                        dpi = 100.0
                fs = 10.0
                try:
                    # 经句柄已记录样式取 fontsize（set 路径若有）
                    fs = float(getattr(self, 'fontsize', 10.0) or 10.0)
                except Exception:
                    pass
                s = ''
                try:
                    s = str(getattr(self, 'get_text', lambda: '')())
                except Exception:
                    pass
                lines = max(1, s.count('\n') + 1)
                w_px = max(len(s) * fs * 0.6, fs) * float(dpi) / 72.0
                h_px = fs * 1.25 * lines * float(dpi) / 72.0
                va = _text_alignments.get(id(self), {}).get('va', 'baseline')
                ha = _text_alignments.get(id(self), {}).get('ha', 'left')
                # 对齐偏移：文本框绕 (0,0) 定位（数据原点→像素原点近似）
                y0 = 0.0
                if va == 'top':
                    y0 = -h_px
                elif va == 'center':
                    y0 = -h_px / 2.0
                elif va == 'bottom':
                    y0 = -h_px  # baseline/bottom 视觉近似
                x0 = 0.0
                if ha == 'center':
                    x0 = -w_px / 2.0
                elif ha == 'right':
                    x0 = -w_px
                return _WindowExtentBbox(x0, y0, x0 + w_px, y0 + h_px)

            if not hasattr(text_cls, 'get_window_extent'):
                text_cls.get_window_extent = _text_get_window_extent
            if not hasattr(text_cls, 'set_verticalalignment'):
                text_cls.set_verticalalignment = _text_set_verticalalignment
                text_cls.get_verticalalignment = _text_get_verticalalignment
            if not hasattr(text_cls, 'set_horizontalalignment'):
                text_cls.set_horizontalalignment = _text_set_horizontalalignment
                text_cls.get_horizontalalignment = _text_get_horizontalalignment
            text_cls._rsplt_text_patched = True

    _patch_axis_class()

    # fill_between / fill_betweenx kwargs 兼容（zorder-plots/alpha-gradient/
    # alpha-vs-color/flower-polar/rule-9 实证：facecolor=/color=/zorder=——
    # Rust 签名仅 color/alpha/label；补丁吸收后 color 直通 + 元素 zorder 应用）。
    _orig_fill_between = _rs.Axes.fill_between
    _orig_fill_betweenx = _rs.Axes.fill_betweenx

    def _fb_color(eff_color):
        """fill_between color 归一：tuple/list（cmap(i/50) 的 RGBA 返回值等）→
        'rgba(r,g,b,a)' 串（Rust 侧仅接受 String——tuple 直入报
        "'tuple' object is not an instance of 'str'"）；str/None 直通。"""
        if isinstance(eff_color, str) or eff_color is None:
            return eff_color
        if isinstance(eff_color, (list, tuple)):
            vals = [float(v) for v in eff_color]
            if len(vals) == 3:
                vals.append(1.0)
            if len(vals) == 4:
                r = int(max(0.0, min(1.0, vals[0])) * 255)
                g = int(max(0.0, min(1.0, vals[1])) * 255)
                b = int(max(0.0, min(1.0, vals[2])) * 255)
                a = float(vals[3])
                return f'rgba({r},{g},{b},{a})'
        return _to_color_string(eff_color)

    def _fill_between(self, x, y1, y2=None, color=None, alpha=0.3, label=None, **kwargs):
        facecolor = kwargs.pop('facecolor', kwargs.pop('fc', None))
        zorder = kwargs.pop('zorder', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"fill_between: unsupported keyword arguments {sorted(kwargs)} ignored",
                stacklevel=2)
        # color 优先级：facecolor > color（mpl：facecolor 为填充色权威）
        eff_color = _fb_color(facecolor if facecolor is not None else color)
        _orig_fill_between(self, x, y1, y2, eff_color, alpha, label)
        if zorder is not None and hasattr(self, 'set_element_zorder'):
            try:
                self.set_element_zorder(self.element_count - 1, int(zorder))
            except Exception:
                pass

    def _fill_betweenx(self, y, x1, x2=None, color=None, alpha=0.3, label=None, **kwargs):
        facecolor = kwargs.pop('facecolor', kwargs.pop('fc', None))
        zorder = kwargs.pop('zorder', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"fill_betweenx: unsupported keyword arguments {sorted(kwargs)} ignored",
                stacklevel=2)
        eff_color = _fb_color(facecolor if facecolor is not None else color)
        _orig_fill_betweenx(self, y, x1, x2, eff_color, alpha, label)
        if zorder is not None and hasattr(self, 'set_element_zorder'):
            try:
                self.set_element_zorder(self.element_count - 1, int(zorder))
            except Exception:
                pass

    _rs.Axes.fill_between = _fill_between
    _rs.Axes.fill_betweenx = _fill_betweenx

    def _to_color_string(color):
        """Convert a color value (string, list, tuple) to a CSS color string."""
        if isinstance(color, str):
            return color
        if isinstance(color, (list, tuple)):
            n = len(color)
            if n == 3:
                r = int(max(0, min(1, color[0])) * 255)
                g = int(max(0, min(1, color[1])) * 255)
                b = int(max(0, min(1, color[2])) * 255)
                return f'rgb({r},{g},{b})'
            if n == 4:
                r = int(max(0, min(1, color[0])) * 255)
                g = int(max(0, min(1, color[1])) * 255)
                b = int(max(0, min(1, color[2])) * 255)
                a = float(color[3])
                return f'rgba({r},{g},{b},{a})'
        return 'black'

    def _add_collection(self, collection, autolim=True):
        # 第九批：LineCollection Rust 批量入口（mpl add_collection@_base.py:
        # 2335 "return the collection"——旧 patch 返 None——修复）。旧逐段
        # Python plot() 循环 + except pass 静默吞 + colors 列表恒黑 +
        # linewidths 列表静默不绘——改单次 Rust 调用 → N 个 Line 元素
        # （复用 Line 全链：AA 渲染/linestyle/alpha/bounds——外观与旧一致）。
        # autolim 忽略（bounds 恒参与——Line 机制——记录）。
        from rsplotlib.collections import LineCollection
        if not isinstance(collection, LineCollection):
            # PathCollection 等仍丢弃（旧行为——gap 行 168 PathCollection
            # 部分仍开放——记录）；返回 collection（mpl 契约）。
            return collection
        segments = collection.segments
        if segments is None:
            return collection
        if hasattr(segments, 'tolist'):
            segments = segments.tolist()
        else:
            segments = [s.tolist() if hasattr(s, 'tolist') else s for s in segments]
        # 段数预初始化（test_linecollection_batch 实证：linewidths mod 广播
        # 段引用 _seg_count——此前仅在 colors_raw 分支内定义，无 colors 时
        # UnboundLocalError。函数级提前初始化保证任意分支可引用）
        _seg_count = len(segments)
        # colors 转换：颜色串序列 / RGB 序列 / 单色（旧 bug：列表 →
        # _to_color_string n≠3/4 → 'black'——修复）。
        colors_seq = None
        colors_raw = collection.colors
        # ndarray __bool__ 防御（colored-plot.py:9053 实证：collection.colors
        # 为 rsarray ndarray 时裸真值判定触发 "truth value ... ambiguous"；
        # size==0 视为未提供，非空 ndarray 视为已提供——is not None + size
        # 显式判定替代裸真值）。
        _cr_provided = colors_raw is not None and (
            not hasattr(colors_raw, 'size') or int(getattr(colors_raw, 'size', 1) or 1) > 0)
        if _cr_provided:
            # 标量颜色广播（tinybot.py:143 实证 colors="black"——Rust
            # add_line_collection 要求 n-or-1 严格长度；此前单色串直传
            # 被 Rust 按逐字符展开（"black" → 5 元素）或长度不匹配
            # ValueError "expected 16 or 1, got 32"）。标量 str/RGB 序列
            # 广播至段数；序列颜色保持原样（n-or-1 语义由 Rust 校验）。
            # _seg_count 已在函数头预初始化（单一事实源）
            _is_seq_colors = isinstance(colors_raw, (list, tuple))
            first = colors_raw[0] if (_is_seq_colors and colors_raw) else None
            if isinstance(colors_raw, str):
                # 单色串 → 广播 n 份（n-or-1：n 恒安全）
                colors_seq = [colors_raw] * _seg_count if _seg_count else [colors_raw]
            elif isinstance(first, str):
                # 颜色串序列（逐段）——直通（n 校验由 Rust）。
                # tinybot.py:126 容错：colors=["0.75","0.00"]*n 生 2n 色但
                # segments 为 n 段（脚本自身长度 bug——rs_test 不可改）；
                # Rust 严格 n-or-1 校验致 ValueError。侧端容错：长度是段数
                # 整数倍时按 mod 周期广播（["a","b"]*n → n 段循环取模），
                # 非整数倍保持原样（Rust 报错语义不变）。
                colors_seq = [str(c) for c in colors_raw]
                if (_seg_count and colors_seq and
                        len(colors_seq) != _seg_count and
                        len(colors_seq) % _seg_count == 0):
                    _period = len(colors_seq) // _seg_count
                    colors_seq = [colors_seq[_i % len(colors_seq)]
                                 for _i in range(_seg_count * _period)]
                    # 取前 n 段周期块（mod 广播：每 _period 段循环一组）
                    colors_seq = colors_seq[:_seg_count] if _period == 1 else \
                        [colors_seq[_i % _seg_count] for _i in range(_seg_count)]
            elif isinstance(first, (list, tuple)):
                colors_seq = [_to_color_string(c) for c in colors_raw]
            elif isinstance(first, (int, float)):
                # 数值序列（colormap 索引）——经 colormap 查色（第十六批
                # array 通道同款归一；collection.colors 数值形态）
                try:
                    _num_vals = [float(v) for v in colors_raw]
                    if _num_vals:
                        _lo = min(_num_vals)
                        _hi = max(_num_vals)
                        _rng = (_hi - _lo) or 1.0
                        _t_vals = [max(0.0, min(1.0, (v - _lo) / _rng))
                                  for v in _num_vals]
                        _cmap_name = get_cmap(getattr(collection, 'cmap', None)
                                              or 'viridis').name
                        colors_seq = list(_rs.colormap_hex(_t_vals, _cmap_name,
                                                            0.0, 1.0))
                    else:
                        colors_seq = None
                except Exception:
                    colors_seq = None
            else:
                # 标量 RGB(A) 序列（如 (0.1, 0.2, 0.3)）→ 广播 n 份
                colors_seq = [_to_color_string(colors_raw)] * _seg_count \
                    if _seg_count else [_to_color_string(colors_raw)]
        # 第十六批：数组数据源——set_array 标量序列 → clim/数据 min-max
        # 归一 → colormap 查色 → colors 通道（add-time 解析——标准 mpl
        # 流程 = 创建→setters→add；post-add setters 仅写字段不重渲染
        # ——子集记录）。归一 ScalarMappable.to_rgba 同款（lo/hi/rng=
        # (hi-lo) or 1.0——span 0 → t=0 先例同款）；get_cmap 校验 + 未知
        # 名告警回退 viridis（P0-7 同源）；_rs.colormap_hex 直接 hex 串；
        # 长度不符 = 既有 colors 通道 n-or-1 严格 ValueError（不重复）；
        # array 优先于显式 colors（mpl 单一数据源语义）；(N,3)/(N,4)
        # 三元组 = colors 通道已覆盖（记录）。
        arr = getattr(collection, 'array', None)
        if arr is not None:
            if hasattr(arr, 'tolist'):
                arr = arr.tolist()
            arr_vals = [float(v) for v in arr]
            if arr_vals:
                lo = collection.vmin if collection.vmin is not None else min(arr_vals)
                hi = collection.vmax if collection.vmax is not None else max(arr_vals)
                rng = (hi - lo) or 1.0
                t_vals = [max(0.0, min(1.0, (v - lo) / rng)) for v in arr_vals]
                cmap_name = get_cmap(collection.cmap).name
                colors_seq = list(_rs.colormap_hex(t_vals, cmap_name, 0.0, 1.0))
        # linewidths：标量→wrap / 列表→原样 / None→None（Rust 广播
        # n-or-1——错长度 ValueError）。
        lw_raw = collection.linewidths
        lw_seq = None
        if lw_raw is not None:
            _is_lw_seq = isinstance(lw_raw, (list, tuple))
            lw_seq = list(lw_raw) if _is_lw_seq else [float(lw_raw)]
            # tinybot.py:127 容错（与 colors mod 广播同款）：
            # linewidths=[0.75,1.00]*n 生 2n 值但 segments 为 n 段；
            # 整数倍时 mod 周期广播至段数（rs_test 不可改）。
            if (_seg_count and lw_seq and len(lw_seq) != _seg_count
                    and len(lw_seq) % _seg_count == 0):
                lw_seq = [lw_seq[_i % _seg_count] for _i in range(_seg_count)]
        # linestyle/alpha：单值（容器字段语义——旧一致）。
        linestyle_val = collection.linestyle if collection.linestyle else None
        alpha_val = float(collection.alpha) if collection.alpha is not None else None
        start, n_pushed = self.add_line_collection(segments, colors_seq, lw_seq, linestyle_val, alpha_val)
        # 第二十七批：活更新接线——owner（Axes 引用）+ start 索引 + n_pushed
        # （push 数——set_colors/set_linewidths 消费——mpl live 语义——post-add
        # setters 更新 N 个 Line 元素）。
        collection._owner = self
        collection._start = start
        collection._n = n_pushed
        return collection

    _rs.Axes.add_collection = _add_collection

    # PolyCollection/QuadMesh/EllipseCollection/CircleCollection 渲染接线
    # （text-shadow/radial-maze/color-wheel/reference-collection 等实证）。
    # LineCollection 走上方既有 Rust 批量入口；数据多边形/网格集合经
    # add_patch_data / add_patch_batch 通道落地（子集：颜色/线宽为快照语义）。
    _orig_add_collection_for_colls = _add_collection

    def _add_collection_extended(self, collection, autolim=True):
        from rsplotlib.collections import (
            PolyCollection, QuadMesh,
            EllipseCollection, CircleCollection,
        )
        if isinstance(collection, PolyCollection):
            return self._add_poly_collection(collection)
        if isinstance(collection, (QuadMesh, EllipseCollection, CircleCollection)):
            return self._add_mesh_collection(collection)
        return _orig_add_collection_for_colls(self, collection, autolim=autolim)

    def _resolve_coll_colors(self, collection, n):
        """collection 颜色解析：显式 facecolors/edgecolors 优先，array+cmap
        数值归一查色（LineCollection array 通道同款语义）。返回
        (facecolors_seq, edgecolors_seq, alpha)。"""
        fc = getattr(collection, 'facecolors', None)
        ec = getattr(collection, 'edgecolors', None)
        lw = getattr(collection, 'linewidths', None)
        alpha = getattr(collection, 'alpha', None)

        def _norm_color_list(raw, count):
            """颜色原始值 → 长度 count 的颜色串列表（标量广播/序列直通）。"""
            if raw is None:
                return None
            if isinstance(raw, str):
                return [_to_color_string(raw)] * count
            first = raw[0] if isinstance(raw, (list, tuple)) and len(raw) else None
            if isinstance(first, (list, tuple)):
                return [_to_color_string(c) for c in raw]
            if isinstance(first, str):
                return [str(c) for c in raw]
            return None

        face_seq = _norm_color_list(fc, n)
        edge_seq = _norm_color_list(ec, n)
        # array + cmap 数值通道
        arr = getattr(collection, 'array', None)
        if arr is not None and face_seq is None:
            if hasattr(arr, 'tolist'):
                arr = arr.tolist()
            arr_vals = _flatten_numeric(arr)
            if arr_vals and getattr(collection, 'cmap', None) is not None:
                lo = getattr(collection, 'vmin', None)
                hi = getattr(collection, 'vmax', None)
                norm = getattr(collection, 'norm', None)
                lo, hi = _norm_vminmax(norm, lo, hi)
                if lo is None:
                    lo = min(arr_vals)
                if hi is None:
                    hi = max(arr_vals)
                rng = (hi - lo) or 1.0
                t_vals = [max(0.0, min(1.0, (v - lo) / rng)) for v in arr_vals]
                cmap_name = get_cmap(collection.cmap).name
                hexes = list(_rs.colormap_hex(t_vals, cmap_name, 0.0, 1.0))
                face_seq = list(hexes)
        lw_seq = None
        if lw is not None:
            lw_seq = list(lw) if isinstance(lw, (list, tuple)) else [float(lw)]
        alpha_val = float(alpha) if alpha is not None else None
        return face_seq, edge_seq, lw_seq, alpha_val

    def _add_poly_collection(self, collection):
        verts_raw = collection.verts
        if verts_raw is None:
            return collection
        if hasattr(verts_raw, 'tolist'):
            verts_raw = verts_raw.tolist()
        polys = [list(v) for v in verts_raw]
        n = len(polys)
        if n == 0:
            return collection
        face_seq, edge_seq, lw_seq, alpha_val = self._resolve_coll_colors(collection, n)
        closed = bool(getattr(collection, 'closed', True))
        # 逐多边形 add_patch_data（Rust 填充/描边多边形通道——子集快照语义）
        for i, poly in enumerate(polys):
            pts = [(float(p[0]), float(p[1])) for p in poly]
            # seq 越界防御（flower-polar.py:9242 实证 lw_seq[i] IndexError——
            # seq 长度与多边形数不匹配；越界回退 None/0.0 不崩）
            face = face_seq[i] if (face_seq and i < len(face_seq)) else None
            edge = edge_seq[i] if (edge_seq and i < len(edge_seq)) else None
            _lw_i = (float(lw_seq[i]) if (lw_seq and i < len(lw_seq)
                     and lw_seq[i] is not None) else 0.0)
            self.add_patch_data(
                pts, closed, face, edge,
                True,  # fill
                _lw_i,
                alpha_val if alpha_val is not None else 1.0,
                getattr(collection, 'linestyle', None),
                getattr(collection, 'hatch', None),
            )
        return collection

    def _add_mesh_collection(self, collection):
        """QuadMesh/Ellipse/Circle 集合：节点网格 → 逐单元四边形填充。

        X/Y 节点坐标（标量/一维/(m+1,n+1) 广播），C 为 (m,n) 着色值。
        Ellipse/Circle 集合无节点网格——按 offsets/中心逐单元生成多边形。
        """
        from rsplotlib.collections import (
            EllipseCollection, CircleCollection, RegularPolyCollection,
            StarPolygonCollection, AsteriskPolygonCollection,
        )
        C = getattr(collection, 'C', None)
        if isinstance(collection, (EllipseCollection, CircleCollection,
                                    RegularPolyCollection, StarPolygonCollection,
                                    AsteriskPolygonCollection)):
            return self._add_shape_collection(collection)
        if C is None:
            return collection
        X = collection.X
        Y = collection.Y
        X = X.tolist() if hasattr(X, 'tolist') else X
        Y = Y.tolist() if hasattr(Y, 'tolist') else Y
        C = C.tolist() if hasattr(C, 'tolist') else C
        m, ngrid = _shape2(C)
        Xs = _broadcast_grid(X, m + 1, ngrid + 1)
        Ys = _broadcast_grid(Y, m + 1, ngrid + 1)
        face_seq, _, lw_seq, alpha_val = self._resolve_mesh_colors(collection)
        idx = 0
        for i in range(m):
            for j in range(ngrid):
                x0, x1 = Xs[i][j], Xs[i + 1][j + 1]
                y0, y1 = Ys[i][j], Ys[i + 1][j + 1]
                pts = [(float(x0), float(y0)), (float(x1), float(y0)),
                       (float(x1), float(y1)), (float(x0), float(y1))]
                face = face_seq[idx] if face_seq else None
                self.add_patch_data(
                    pts, True, face, None, True,
                    float(lw_seq[0]) if lw_seq else 0.0,
                    alpha_val if alpha_val is not None else 1.0,
                    None, None,
                )
                idx += 1
        return collection

    def _add_shape_collection(self, collection):
        """Ellipse/Circle 集合：中心序列 → N 边形逼近逐单元填充。

        offsets=(N,2) 或 X/Y 中心序列；widths/heights（或 radii）标量/序列。
        """
        import math as _math
        from rsplotlib.collections import (
            CircleCollection, RegularPolyCollection, StarPolygonCollection,
            AsteriskPolygonCollection,
        )
        offsets = getattr(collection, 'offsets', None)
        X = getattr(collection, 'X', None)
        Y = getattr(collection, 'Y', None)
        if offsets is not None:
            offsets = offsets.tolist() if hasattr(offsets, 'tolist') else list(offsets)
            xs = [float(o[0]) for o in offsets]
            ys = [float(o[1]) for o in offsets]
        elif X is not None and Y is not None:
            X = X.tolist() if hasattr(X, 'tolist') else list(X)
            Y = Y.tolist() if hasattr(Y, 'tolist') else list(Y)
            xs = [float(v) for v in X]
            ys = [float(v) for v in Y]
        else:
            return collection
        n = len(xs)
        if n == 0:
            return collection

        def _bcast(raw, default=1.0):
            if raw is None:
                return [float(default)] * n
            if hasattr(raw, 'tolist'):
                raw = raw.tolist()
            if isinstance(raw, (int, float)):
                return [float(raw)] * n
            vals = [float(v) for v in raw]
            return vals if len(vals) == n else [vals[0]] * n

        if isinstance(collection, (RegularPolyCollection, StarPolygonCollection,
                                    AsteriskPolygonCollection)):
            # 正多边形集合（collection.py:228 实证）：numsides 边 + rotation
            # 旋转 + sizes 面积→半径（radius=sqrt(size/π）；offsets 中心已在
            # 上方解析为 xs/ys）。widths/heights 置占位——顶点生成在下方
            # N_SEG 循环按 numsides 特化（正多边形非椭圆逼近）。
            widths = [1.0] * n
            heights = [1.0] * n
        elif isinstance(collection, CircleCollection):
            radii_raw = getattr(collection, 'radii', None)
            radii = _bcast(radii_raw)
            # mpl 风格 sizes 语义（面积→半径）：offsets 路径（collection.py:68
            # 实证 sizes=np.linspace(25,100,n)——直接作半径则圆径 25-100 远超
            # 数据范围）。传统 (X, Y, radii=) 风格 radii 为半径直通。
            if (getattr(collection, 'offsets', None) is not None
                    and getattr(collection, 'X', None) is None):
                import math as _m
                radii = [max(1e-9, _m.sqrt(max(0.0, r) / _m.pi)) for r in radii]
            widths = [2 * r for r in radii]
            heights = list(radii)
        else:
            widths = _bcast(getattr(collection, 'widths', None))
            heights = _bcast(getattr(collection, 'heights', None))
        angles = getattr(collection, 'angles', None)
        if angles is None:
            angs = [0.0] * n
        elif hasattr(angles, 'tolist'):
            angs = [float(v) for v in angles.tolist()]
        elif isinstance(angles, (int, float)):
            angs = [float(angles)] * n
        else:
            angs = [float(v) for v in angles]
            angs = angs if len(angs) == n else [angs[0]] * n

        face_seq, edge_seq, lw_seq, alpha_val = self._resolve_coll_colors(collection, n)
        # RegularPolyCollection：numsides 边正多边形 + sizes 面积→半径；
        # 其余集合：N_SEG=48 椭圆逼近（原行为不变）。
        _is_regpoly = isinstance(collection, RegularPolyCollection)
        _is_starpoly = isinstance(collection, (StarPolygonCollection,
                                           AsteriskPolygonCollection))
        # Star 为 Regular 子类：先判 Star（isinstance 对子类亦 True——
        # 顺序敏感：Star 分支必须先于 Regular 命中）。
        # Asterisk 为 Star 子类（Star 又为 Regular 子类）——isinstance 对
        # 子类亦 True；星形判定已含两者，Regular 独占路径须排除全部星形子类。
        _is_regpoly = _is_regpoly and not _is_starpoly
        if _is_starpoly:
            N_SEG = collection.numsides * 2
        elif _is_regpoly:
            N_SEG = collection.numsides
        else:
            N_SEG = 48
        _reg_radii = (collection._radius_list(n)
                     if (_is_regpoly or _is_starpoly) else None)
        _star_ratio = getattr(collection, 'ratio', 0.35) if _is_starpoly else 1.0
        for k in range(n):
            cx, cy = xs[k], ys[k]
            if _is_regpoly or _is_starpoly:
                rx = ry = _reg_radii[k]
                a = angs[k]  # rotation 已是弧度（collection.py 实证 np.pi/4）
            else:
                rx, ry = widths[k] / 2.0, heights[k] / 2.0
                a = _math.radians(angs[k])
            ca, sa = _math.cos(a), _math.sin(a)
            pts = []
            for i in range(N_SEG):
                if _is_starpoly:
                    # 星形：交替内外半径（偶数外/奇数内）+ 角步进 π/ns
                    r_i = rx if i % 2 == 0 else rx * _star_ratio
                    t = _math.pi * i / collection.numsides
                else:
                    r_i = rx
                    t = 2 * _math.pi * i / N_SEG
                px, py = r_i * _math.cos(t), (ry if not _is_starpoly else r_i) * _math.sin(t)
                pts.append((cx + px * ca - py * sa, cy + px * sa + py * ca))
            self.add_patch_data(
                pts, True,
                face_seq[k] if face_seq else None,
                edge_seq[k] if edge_seq else None,
                True,
                float(lw_seq[k]) if lw_seq else (float(lw_seq[0]) if lw_seq else 0.0),
                alpha_val if alpha_val is not None else 1.0,
                None, None,
            )
        return collection

    def _resolve_mesh_colors(self, collection):
        """mesh 集合颜色（C 值经 norm/cmap 映射 → hex 列表）。"""
        C = collection.C
        cmap = getattr(collection, 'cmap', None)
        alpha_val = (float(collection.alpha)
                     if collection.alpha is not None else None)
        if cmap is None:
            return None, None, None, alpha_val
        vals = _flatten_numeric(C)
        if not vals:
            return None, None, None, alpha_val
        norm = getattr(collection, 'norm', None)
        lo, hi = _norm_vminmax(norm, None, None)
        if lo is None:
            lo = min(vals)
        if hi is None:
            hi = max(vals)
        rng = (hi - lo) or 1.0
        t_vals = [max(0.0, min(1.0, (v - lo) / rng)) for v in vals]
        cmap_name = get_cmap(cmap).name
        return list(_rs.colormap_hex(t_vals, cmap_name, 0.0, 1.0)), None, None, alpha_val

    _rs.Axes.add_collection = _add_collection_extended
    # 辅助方法须显式挂载：self 为 Rust Axes 对象，未挂载则
    # Poly/QuadMesh/Ellipse/Circle 集合渲染路径 AttributeError
    _rs.Axes._add_mesh_collection = _add_mesh_collection
    _rs.Axes._add_shape_collection = _add_shape_collection
    _rs.Axes._add_poly_collection = _add_poly_collection
    _rs.Axes._resolve_coll_colors = _resolve_coll_colors
    _rs.Axes._resolve_mesh_colors = _resolve_mesh_colors

    def _update_datalim(self, xydata, update_datalim=True):
        pass

    _rs.Axes.update_datalim = _update_datalim

    def _autoscale_view(self, tight=None, scalex=True, scaley=True):
        pass
    _rs.Axes.autoscale_view = _autoscale_view

    def _add_artist(self, artist):
        # Edge label text rendering from CurvedArrowTextBase
        is_edge_label = hasattr(artist, '_update_text_pos_angle') and hasattr(artist, 'arrow')
        if is_edge_label:
            text_str = artist.text if hasattr(artist, 'text') else ''
            family = getattr(artist, 'family', None)
            fontsize = artist.fontsize
            color = artist.color
            ha = artist.horizontalalignment
            va = artist.verticalalignment
            x, y = artist.x, artist.y

            lines = text_str.split('\n')
            if len(lines) <= 1:
                self.text(x, y, text_str, fontsize=fontsize, color=color, rotation=0,
                          family=family, horizontalalignment=ha, verticalalignment=va,
                          bbox=dict(facecolor='white', edgecolor='none', pad=1, alpha=1.0))
                return

            # 多行文本：全部水平显示（rotation=0），上下排列
            # 编号在上，阻抗在下
            line_height = fontsize * 0.002
            
            n = len(lines)
            
            # 绘制文字（使用 bbox 参数添加白色背景）
            for i, line in enumerate(lines):
                # idx 越小的行越靠上（y_offset为正 = 向上偏移，因为数据坐标y越大越靠上）
                y_offset = - (i - (n - 1) / 2.0) * line_height
                self.text(x, y + y_offset, line, fontsize=fontsize, color=color, rotation=0,
                          family=family, horizontalalignment='center', verticalalignment='center',
                          bbox=dict(facecolor='white', edgecolor='none', pad=0.5, alpha=1.0))
    _rs.Axes.add_artist = _add_artist

    def _add_patch(self, patch):
        from rsplotlib.patches import _Path
        if isinstance(patch, FancyArrowPatch):
            posA = patch.posA
            posB = patch.posB
            color = _to_color_string(patch.color) if patch.color else 'black'
            linewidth = patch.linewidth if patch.linewidth else 1.0
            
            # Apply shrinkA/shrinkB to adjust endpoints
            shrinkA = patch.shrinkA if patch.shrinkA else 0.0
            shrinkB = patch.shrinkB if patch.shrinkB else 0.0
            
            x1, y1 = posA
            x2, y2 = posB
            
            # Calculate direction vector
            dx = x2 - x1
            dy = y2 - y1
            length = math.sqrt(dx*dx + dy*dy)
            
            # 标记是否需要在标签位置断开线
            need_break = False
            break_x1, break_y1 = x1, y1
            break_x2, break_y2 = x2, y2
            
            if length > 0:
                # Apply shrink
                if shrinkA > 0 or shrinkB > 0:
                    ux, uy = dx / length, dy / length
                    x1 += ux * shrinkA
                    y1 += uy * shrinkA
                    x2 -= ux * shrinkB
                    y2 -= uy * shrinkB
                
                # 如果边有标签，在标签位置断开线
                # 标签位于边的中间位置，留出约 15% 的边长度作为标签区域
                if hasattr(patch, 'arrow') or hasattr(patch, '_update_text_pos_angle'):
                    need_break = True
                    label_region = length * 0.15
                    ux, uy = dx / length, dy / length
                    # 第一段终点 = 起点 + (总长度 - 标签区域) / 2
                    break_x1 = x1 + ux * (length - label_region) / 2
                    break_y1 = y1 + uy * (length - label_region) / 2
                    # 第二段起点 = 终点 - (总长度 - 标签区域) / 2
                    break_x2 = x2 - ux * (length - label_region) / 2
                    break_y2 = y2 - uy * (length - label_region) / 2
            
            # Use connectionstyle to get the curve path
            conn = patch.get_connectionstyle()
            if conn is not None:
                path = conn((x1, y1), (x2, y2))
                if isinstance(path, _Path) and len(path.vertices) >= 3:
                    if need_break:
                        # 断开绘制：第一段从起点到标签区域起点
                        path1 = conn((x1, y1), (break_x1, break_y1))
                        if isinstance(path1, _Path) and len(path1.vertices) >= 3:
                            vertices = path1.vertices
                            xs, ys = [], []
                            for i in range(21):
                                t = i / 20
                                tt = 1 - t
                                px = tt*tt * vertices[0][0] + 2*tt*t * vertices[1][0] + t*t * vertices[2][0]
                                py = tt*tt * vertices[0][1] + 2*tt*t * vertices[1][1] + t*t * vertices[2][1]
                                xs.append(px)
                                ys.append(py)
                            self.plot(xs, ys, color=color, linewidth=linewidth)
                        else:
                            self.plot([x1, break_x1], [y1, break_y1], color=color, linewidth=linewidth)
                        # 第二段从标签区域终点到终点
                        path2 = conn((break_x2, break_y2), (x2, y2))
                        if isinstance(path2, _Path) and len(path2.vertices) >= 3:
                            vertices = path2.vertices
                            xs, ys = [], []
                            for i in range(21):
                                t = i / 20
                                tt = 1 - t
                                px = tt*tt * vertices[0][0] + 2*tt*t * vertices[1][0] + t*t * vertices[2][0]
                                py = tt*tt * vertices[0][1] + 2*tt*t * vertices[1][1] + t*t * vertices[2][1]
                                xs.append(px)
                                ys.append(py)
                            self.plot(xs, ys, color=color, linewidth=linewidth)
                        else:
                            self.plot([break_x2, x2], [break_y2, y2], color=color, linewidth=linewidth)
                    else:
                        vertices = path.vertices
                        xs, ys = [], []
                        for i in range(21):
                            t = i / 20
                            tt = 1 - t
                            px = tt*tt * vertices[0][0] + 2*tt*t * vertices[1][0] + t*t * vertices[2][0]
                            py = tt*tt * vertices[0][1] + 2*tt*t * vertices[1][1] + t*t * vertices[2][1]
                            xs.append(px)
                            ys.append(py)
                        self.plot(xs, ys, color=color, linewidth=linewidth)
                else:
                    if need_break:
                        self.plot([x1, break_x1], [y1, break_y1], color=color, linewidth=linewidth)
                        self.plot([break_x2, x2], [break_y2, y2], color=color, linewidth=linewidth)
                    else:
                        self.plot([x1, x2], [y1, y2], color=color, linewidth=linewidth)
            else:
                self.plot([x1, x2], [y1, y2], color=color, linewidth=linewidth)
            
            arrowstyle = patch.arrowstyle
            if arrowstyle and arrowstyle != '-':
                self.annotate('', xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(color=color, arrowstyle=arrowstyle, linewidth=linewidth))
        elif hasattr(patch, "_patch_payload"):
            # P0-12（2026-12-05）：数据 Patch（Rectangle/Circle/Ellipse/Polygon
            # 及鸭型协议对象）——Python 侧预计算顶点，Rust 侧渲染填充/描边多边形
            # 2026-12-19 item 5：linestyle 透传（此前不传——描边恒实线，
            # Circle(linestyle='--') 被忽略）
            # 2026-12-30 P2.9：hatch 透传（mpl Patch hatch——填充图案平行线族）
            vertices, closed = patch._patch_payload()
            self.add_patch_data(
                [(float(v[0]), float(v[1])) for v in vertices],
                bool(closed),
                getattr(patch, "facecolor", None),
                getattr(patch, "edgecolor", None),
                bool(getattr(patch, "fill", True)),
                1.0 if getattr(patch, "linewidth", None) is None else float(patch.linewidth),
                1.0 if getattr(patch, "alpha", None) is None else float(patch.alpha),
                getattr(patch, "linestyle", None),
                getattr(patch, "hatch", None),
            )
        else:
            # 停止静默丢弃（quick win 12，2026-12-05）：未知补丁类型必须显式报错
            raise NotImplementedError(
                f"add_patch 不支持 {type(patch).__name__}"
                "（支持：FancyArrowPatch 与带 _patch_payload 协议的数据 Patch"
                "（Rectangle/Circle/Ellipse/Polygon）；mpl 原生补丁类不识别）"
            )

    _rs.Axes.add_patch = _add_patch

    # docstring 回填：补丁函数自身无 doc 时，继承被遮蔽的 Rust 方法 docstring
    # （含 mpl 一致签名与用法示例），保持 help(ax.plot) 等 introspection 可用。
    for _name, _doc in _rust_method_docs.items():
        _patched = _rs.Axes.__dict__.get(_name)
        if callable(_patched) and not getattr(_patched, "__doc__", None):
            _patched.__doc__ = _doc


_patch_figure_add_subplot()
_patch_axes()
_patch_axes_get_gridspec()
_patch_axes_remove()
_patch_figure_extras()


def _patch_line2d():
    """Line2D 句柄类补丁：set_data/set_xdata/set_ydata/figure 等动画交互
    方法（radial-maze.py:74-104 实证——交互式迷宫：line.set_data(xs, ys)
    + line.figure.canvas.draw() + mpl_connect 事件驱动）。

    pyclass 无 __dict__（实例属性赋值 AttributeError 实证）——id() 键
    类级字典记录数据（Text/Spine 补丁先例）；figure 返回 _FigureCanvasStub
    宿主（draw/mpl_connect 已在 v9 补丁落地——事件连接 no-op 语义）。
    渲染端子集：set_data 记录不重绘（Agg 静态渲染无动画通道——执行不崩
    即目标）。
    """
    try:
        _probe_fig = _rsplotlib.gcf()
        _probe_ax = _probe_fig.add_subplot(111)
        _probe_line = _probe_ax.plot([0.0, 1.0], [0.0, 1.0])[0]
        _line_cls = type(_probe_line)
        if getattr(_line_cls, '_rsplt_line2d_patched', False):
            return
        _line_data_store = {}
        _line_figure_store = {}

        def _line_set_data(self, xdata, ydata=None):
            # mpl Line2D.set_data(x, y)：xy 联合更新（动画帧驱动消费）
            _line_data_store[id(self)] = (list(xdata), list(ydata) if ydata is not None else None)
            return None

        def _line_set_xdata(self, xdata):
            _prev = _line_data_store.get(id(self))
            _line_data_store[id(self)] = (list(xdata), _prev[1] if _prev else None)
            return None

        def _line_set_ydata(self, ydata):
            _prev = _line_data_store.get(id(self))
            _line_data_store[id(self)] = (_prev[0] if _prev else None, list(ydata))
            return None

        def _line_get_data(self):
            return _line_data_store.get(id(self), (None, None))

        def _line_get_xdata(self):
            _d = _line_data_store.get(id(self))
            return _d[0] if _d else None

        def _line_get_ydata(self):
            _d = _line_data_store.get(id(self))
            return _d[1] if _d else None

        def _line_figure_prop(self):
            # mpl Line2D.figure：宿主 Figure（radial-maze line.figure.canvas.draw()
            # 消费）。子集：经全局当前 figure 返回（pyclass 无宿主引用暴露——
            # gcf 语义近似；多 figure 场景记录为子集限制）。
            try:
                return _rsplotlib.gcf()
            except Exception:
                return None

        _line_cls.set_data = _line_set_data
        _line_cls.set_xdata = _line_set_xdata
        _line_cls.set_ydata = _line_set_ydata
        _line_cls.get_data = _line_get_data
        _line_cls.get_xdata = _line_get_xdata
        _line_cls.get_ydata = _line_get_ydata
        _line_cls.figure = property(_line_figure_prop)
        _line_cls._rsplt_line2d_patched = True
    except Exception:
        pass


_patch_line2d()


def _patch_spine_dict():
    """SpineDict values()/keys()/__iter__/__len__ 补丁（polygon-clipping.py:110
    实证 plt.setp(ax.spines.values(), linewidth=1.5)——Rust SpineDict 仅
    items()/__getitem__，values/keys 缺失致 AttributeError）。

    pyclass 无 __dict__——类级方法 setattr（Spine/Text 补丁先例）；实现
    复用既有 items()（Rust 侧返回 (name, Spine) 对列表）。"""
    try:
        _probe_fig = _rsplotlib.gcf()
        _probe_ax = _probe_fig.add_subplot(111)
        _sd = _probe_ax.spines
        _sd_cls = type(_sd)
        if getattr(_sd_cls, '_rsplt_spine_dict_patched', False):
            return

        def _sd_values(self):
            return [s for (_n, s) in self.items()]

        def _sd_keys(self):
            return [n for (n, _s) in self.items()]

        def _sd_iter(self):
            return iter([n for (n, _s) in self.items()])

        def _sd_len(self):
            return len(self.items())

        def _sd_contains(self, key):
            return any(n == key for (n, _s) in self.items())

        _sd_cls.values = _sd_values
        _sd_cls.keys = _sd_keys
        _sd_cls.__iter__ = _sd_iter
        _sd_cls.__len__ = _sd_len
        if not hasattr(_sd_cls, '__contains__'):
            _sd_cls.__contains__ = _sd_contains
        _sd_cls._rsplt_spine_dict_patched = True
    except Exception:
        pass


_patch_spine_dict()


style = _style_module.style
