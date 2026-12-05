"""rsplotlib.colors - Matplotlib colors 兼容接口 (子集)。

提供归一化类 Normalize / LogNorm，用于将数据映射到 [0, 1] 供 colormap 上色。
当前 imshow/pcolormesh 等接受 norm 参数，Normalize/LogNorm 在此处提供兼容 API。

颜色转换（2026-12-05 接线，审计报告 P0-5）：to_rgba/to_rgb/to_hex/is_color_like
与 colorConverter 由 Rust 严格解析（core::colors::color_to_rgba，支持 140 CSS
命名色 / #RRGGBB / C0-C9 循环记号）承载。行为修正：未知颜色此前静默回退黑色，
现按 mpl 语义抛 ValueError——静默错色是最危险的问题类别之一。
注意：渲染路径仍用 parse_color 的宽容回退（未知名回落循环色），既有渲染行为不变。
"""

import math

from . import rsplotlib as _rs


class Normalize:
    """将数据线性归一化到 [0, 1]，兼容 matplotlib.colors.Normalize。

    Args:
        vmin, vmax: 归一化值域端点，缺省时在首次调用时按数据自动推断。
        clip: 是否将越界值裁剪到 [0, 1]。
    """

    # 归一化类型标记：供 pyplot 把归一化方式（线性/对数）下沉给 Rust 上色与颜色条。
    _norm_kind = 'linear'

    def __init__(self, vmin=None, vmax=None, clip=False):
        self.vmin = vmin
        self.vmax = vmax
        self.clip = clip

    def autoscale_None(self, values):
        """当 vmin/vmax 未设置时，根据数据填充。"""
        seq = _flatten(values)
        if seq:
            if self.vmin is None:
                self.vmin = min(seq)
            if self.vmax is None:
                self.vmax = max(seq)

    def _normalize_scalar(self, value):
        vmin = 0.0 if self.vmin is None else float(self.vmin)
        vmax = 1.0 if self.vmax is None else float(self.vmax)
        if vmax == vmin:
            return 0.0
        t = (float(value) - vmin) / (vmax - vmin)
        if self.clip:
            t = max(0.0, min(1.0, t))
        return t

    def __call__(self, value, clip=None):
        if clip is not None:
            saved = self.clip
            self.clip = clip
            try:
                return self._apply(value)
            finally:
                self.clip = saved
        return self._apply(value)

    def _apply(self, value):
        if not _is_sequence(value):
            return self._normalize_scalar(value)
        # 循环不变量外提：vmin/vmax 的 float 转换与除数只算一次，再逐元素映射。
        seq = _flatten(value)
        vmin = 0.0 if self.vmin is None else float(self.vmin)
        vmax = 1.0 if self.vmax is None else float(self.vmax)
        if vmax == vmin:
            return [0.0] * len(seq)
        inv = 1.0 / (vmax - vmin)
        if self.clip:
            return [max(0.0, min(1.0, (v - vmin) * inv)) for v in seq]
        return [(v - vmin) * inv for v in seq]

    def __repr__(self):
        return f'Normalize(vmin={self.vmin}, vmax={self.vmax})'


class LogNorm(Normalize):
    """对数归一化，兼容 matplotlib.colors.LogNorm。

    将数据按对数刻度映射到 [0, 1]；非正值被视为越界。
    """

    _norm_kind = 'log'

    def autoscale_None(self, values):
        """当 vmin/vmax 未设置时，用数据的最小正值 / 最大值填充（对数刻度要求正值）。"""
        seq = [v for v in _flatten(values) if v > 0]
        if seq:
            if self.vmin is None:
                self.vmin = min(seq)
            if self.vmax is None:
                self.vmax = max(seq)

    def _normalize_scalar(self, value):
        vmin = self.vmin
        vmax = self.vmax
        if vmin is None or vmax is None or vmin <= 0 or vmax <= 0:
            return 0.0
        v = float(value)
        if v <= 0:
            return 0.0
        t = (math.log(v) - math.log(vmin)) / (math.log(vmax) - math.log(vmin))
        if self.clip:
            t = max(0.0, min(1.0, t))
        return t

    def _apply(self, value):
        if not _is_sequence(value):
            return self._normalize_scalar(value)
        # 循环不变量外提：log(vmin) 与对数跨度只算一次，避免逐元素重复求 log。
        seq = _flatten(value)
        vmin = self.vmin
        vmax = self.vmax
        if vmin is None or vmax is None or vmin <= 0 or vmax <= 0:
            return [0.0] * len(seq)
        log_vmin = math.log(vmin)
        span = math.log(vmax) - log_vmin
        if span == 0.0:
            return [0.0] * len(seq)
        inv = 1.0 / span
        if self.clip:
            return [max(0.0, min(1.0, (math.log(v) - log_vmin) * inv)) if v > 0 else 0.0
                    for v in seq]
        return [(math.log(v) - log_vmin) * inv if v > 0 else 0.0 for v in seq]

    def __repr__(self):
        return f'LogNorm(vmin={self.vmin}, vmax={self.vmax})'


def _is_sequence(obj):
    if obj is None or isinstance(obj, str):
        return False
    return hasattr(obj, 'tolist') or hasattr(obj, '__iter__')


def _flatten(values):
    """递归展开嵌套序列 / 数组对象为一维浮点列表。"""
    if values is None:
        return []
    if hasattr(values, 'tolist'):
        values = values.tolist()
    out = []
    if isinstance(values, (list, tuple)):
        for item in values:
            if isinstance(item, (list, tuple)):
                out.extend(_flatten(item))
            else:
                out.append(float(item))
    else:
        out.append(float(values))
    return out


# ==================== 颜色转换（P0-5，2026-12-05） ====================

def _to_rgba_core(c):
    """颜色 → (r, g, b, a) 浮点元组。支持的输入形式：

    - 颜色字符串：#RRGGBB / 命名颜色（140 CSS 色，大小写不敏感）/ C0-C9 循环记号
    - RGB(A) 序列（list/tuple，0-1 浮点；长度 3 自动补 a=1）
    - None 或 'none'：透明黑 (0, 0, 0, 0)

    未知颜色抛 ValueError，非颜色输入抛 TypeError（mpl 语义）。
    """
    if c is None:
        return (0.0, 0.0, 0.0, 0.0)
    if isinstance(c, str):
        if c.strip().lower() == 'none':
            return (0.0, 0.0, 0.0, 0.0)
        return tuple(_rs.color_to_rgba(c))
    if isinstance(c, (list, tuple)):
        vals = [float(v) for v in c]
        if len(vals) == 3:
            vals.append(1.0)
        if len(vals) == 4:
            return tuple(vals)
        raise ValueError(f"RGBA 序列长度必须为 3 或 4，收到 {len(vals)}")
    raise TypeError(f"无法将 {type(c).__name__} 转换为 RGBA 颜色")


def to_rgba(c, alpha=None):
    """颜色 → (r, g, b, a) 浮点（0-1），兼容 matplotlib.colors.to_rgba。

    Args:
        c: 颜色字符串 / RGB(A) 序列 / None（支持形式见 _to_rgba_core）
        alpha: 提供时覆盖结果的 alpha 通道（mpl 兼容）

    Raises:
        ValueError: 未知颜色名 / 非法 hex / 序列长度非法
        TypeError: 输入不是可转换颜色的类型
    """
    rgba = _to_rgba_core(c)
    if alpha is not None:
        rgba = (rgba[0], rgba[1], rgba[2], float(alpha))
    return rgba


def to_rgb(c, alpha=None):
    """颜色 → (r, g, b) 浮点（0-1），兼容 matplotlib.colors.to_rgb。"""
    r, g, b, _ = to_rgba(c, alpha)
    return (r, g, b)


def to_hex(c):
    """颜色 → '#rrggbb'，兼容 matplotlib.colors.to_hex（不含 alpha）。"""
    r, g, b = to_rgb(c)

    def _ch(v):
        return max(0, min(255, int(round(v * 255))))

    return '#{:02x}{:02x}{:02x}'.format(_ch(r), _ch(g), _ch(b))


def is_color_like(c):
    """输入是否为后端可识别的颜色，兼容 matplotlib.colors.is_color_like。

    返回 True/False 而不抛异常（None/'none' 与 RGB(A) 序列均视为颜色）。
    """
    try:
        _to_rgba_core(c)
        return True
    except (ValueError, TypeError):
        return False


class _ColorConverter:
    """mpl colors.colorConverter 兼容子集，由 Rust 严格解析承载（P0-5，2026-12-05）。

    行为修正：未知颜色此前静默返回黑色，现按 mpl 语义抛 ValueError。
    """

    def to_rgba(self, c, alpha=None):
        return to_rgba(c, alpha)

    def to_rgb(self, c, alpha=None):
        return to_rgb(c, alpha)

    def to_hex(self, c):
        return to_hex(c)

    def to_rgba_array(self, colors, alpha=None):
        """颜色序列 → RGBA 列表的列表。（mpl 返回 ndarray；本子集返回列表）"""
        if not isinstance(colors, (list, tuple)):
            colors = [colors]
        return [list(to_rgba(c, alpha)) for c in colors]

    def is_color_like(self, c):
        return is_color_like(c)


colorConverter = _ColorConverter()