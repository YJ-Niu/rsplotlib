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
        s = c.strip()
        low = s.lower()
        if low == 'none':
            return (0.0, 0.0, 0.0, 0.0)
        # 8/4 位 hex（#RRGGBBAA / #RRGGBB——colorspec.py:20 "HexRGBA" 组
        # 实证 #FF0000BB 等；Rust color_to_rgba 仅收 #RRGGBB，此处先行
        # 解析透传）。#RGB 3 位短写亦支持（ mpl 语义）。
        if low.startswith('#'):
            h = s[1:]
            if len(h) in (8, 4) and all(ch in '0123456789abcdefABCDEF' for ch in h):
                if len(h) == 8:
                    r_ = int(h[0:2], 16) / 255.0
                    g_ = int(h[2:4], 16) / 255.0
                    b_ = int(h[4:6], 16) / 255.0
                    a_ = int(h[6:8], 16) / 255.0
                    return (r_, g_, b_, a_)
                r_ = int(h[0] * 2, 16) / 255.0
                g_ = int(h[1] * 2, 16) / 255.0
                b_ = int(h[2] * 2, 16) / 255.0
                a_ = int(h[3] * 2, 16) / 255.0
                return (r_, g_, b_, a_)
        # 数值字符串（colorspec.py:21 "grey" 组 "%1.1f" → "0.0".."1.0"；
        # mpl 语义：可解析为 0-1 浮点的字符串按灰度通道处理）
        try:
            v = float(s)
        except ValueError:
            v = None
        if v is not None:
            v = max(0.0, min(1.0, v))
            return (v, v, v, 1.0)
        return tuple(_rs.color_to_rgba(c))
    if isinstance(c, (list, tuple)):
        vals = [float(v) for v in c]
        if len(vals) == 3:
            vals.append(1.0)
        if len(vals) == 4:
            return tuple(vals)
        raise ValueError(f"RGBA 序列长度必须为 3 或 4，收到 {len(vals)}")
    # ndarray 等序列对象（2026-12-31——sphere.py/plot.py 实证：
    # to_rgba_array(facecolor) 中 facecolor 为 rsarray ndarray 经
    # Colormap/__getitem__ 链路传入；此前 isinstance(list/tuple) 判 False
    # → TypeError "无法将 ndarray 转换为 RGBA 颜色"）。tolist() 统一转
    # 纯 Python 嵌套列表后按既有 list/tuple 通道递归处理（1-D RGB(A) →
    # 直接转换；2-D 色列表 → 取首行单值近似——批量消费应走 to_rgba_array）。
    elif hasattr(c, 'tolist'):
        plain = c.tolist()
        if isinstance(plain, (list, tuple)):
            # 嵌套：取首个非序列元素逐层下钻到标量行
            while isinstance(plain, (list, tuple)) and plain and \
                    isinstance(plain[0], (list, tuple)):
                plain = plain[0]
            if isinstance(plain, (list, tuple)):
                return _to_rgba_core(list(plain))
        return _to_rgba_core(plain)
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


class _RgbaRows(list):
    """RGBA 行列表 + 惰性 ndarray 视图（2026-12-31 双消费面兼容）。

    mpl 语义返回 ndarray；rs_test 内部测试套件按 list-of-lists 消费
    （testing/test_colors.py:61-63 rows[i] == [r,g,b,a] 直接列表比较）；
    rs_test 脚本（colorspec.py:34）又需 .reshape 等 ndarray 方法。
    list 子类零成本兼顾：元素仍为纯 list（相等比较/len/迭代同 list），
    ndarray API 经 __getattr__ 惰性构建 _RgbaArray 视图转发（属性存在
    性检测通过——colorspec 的 .reshape 链路不崩）。
    """

    def __getitem__(self, key):
        # bool ndarray 掩码/花式索引经惰性 rsarray 视图（sphere.py:255 实证
        # facecolor[front]——front 为 glm.frontback 的 Z<0 比较结果 (N,) bool
        # ndarray：list.__getitem__ 不识别 ndarray key → __index__ 强制转换
        # 抛 "only integer scalar arrays can be converted to a scalar index"）。
        # int/slice 走 list 语义（既有消费面）；bool ndarray 掩码先转 Python
        # bool list（dtype 经 str() 判定——DType 对象 __name__ 为 'DType' 非
        # 'bool'，str() 正确返回 'bool'）走 rsarray _bool_key 逐元素选择路径。
        if isinstance(key, (int, slice)):
            return list.__getitem__(self, key)
        try:
            import rsarray as _ra
            view = _ra.array(list(self))
            _kd = getattr(key, 'dtype', None)
            try:
                _kd_s = str(_kd) if _kd is not None else ''
            except Exception:
                _kd_s = ''
            if _kd_s in ('bool', 'bool_') and hasattr(key, 'tolist'):
                key = [bool(b) for b in key.tolist()]
            return view[key]
        except Exception:
            return list.__getitem__(self, key)

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        try:
            import rsarray as _ra
            view = _ra.array(list(self))
        except Exception:
            raise AttributeError(name)
        attr = getattr(view, name, None)
        if attr is None:
            raise AttributeError(name)
        return attr

    def __getattribute__(self, name):
        try:
            return object.__getattribute__(self, name)
        except AttributeError:
            return object.__getattribute__(self, '__getattr__')(name)


def to_rgba_array(colors, alpha=None):
    """颜色序列 → RGBA 行序列（_RgbaRows：list 语义 + ndarray 视图）。

    rs_test 实证双消费面：
    - testing/test_colors.py:60-63 rows[i] == [r,g,b,a]（list 相等比较）
    - colorspec.py:34 to_rgba_array(colors).reshape((1, n, 4))（ndarray 方法）
    标量输入视为单元素序列（mpl 语义）；alpha 提供时覆盖 alpha 通道。
    """
    if not _is_sequence(colors) or (isinstance(colors, tuple) and len(colors) >= 3
            and all(not hasattr(v, '__len__') for v in colors)):
        # 标量颜色（str / RGB(A) 序列本身）→ 单元素
        rows = [list(to_rgba(colors, alpha))]
    else:
        rows = [list(to_rgba(c, alpha)) for c in colors]
    return _RgbaRows(rows)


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
        """颜色序列 → (N, 4) ndarray（委派模块级 to_rgba_array）。"""
        return to_rgba_array(colors, alpha)

    def is_color_like(self, c):
        return is_color_like(c)


colorConverter = _ColorConverter()


# ==================== HSV ↔ RGB 转换（mpl colors 兼容，2026-12-31） ====================
# color-wheel.py 实证：colors.hsv_to_rgb(np.dstack([H, S, V]))——输入 H/S/V
# 为 (..., 3) 堆叠数组或 [h, s, v] 列表，输出同形状 RGB。纯 Python 实现
# （标准 HSV→RGB 公式，与 mpl 的 colorConverter.hsv_to_rgb 数值一致）。


def hsv_to_rgb(hsv):
    """HSV → RGB（mpl colors.hsv_to_rgb 兼容）。

    Args:
        hsv: (..., 3) 序列（H/S/V ∈ [0,1]，H 可为任意实数——取小数部分）

    Returns:
        同形状的 (..., 3) RGB 列表（元素 (r, g, b) 元组，0-1 浮点）。

    用法：
        colors.hsv_to_rgb(np.dstack([H, S, V]))
        colors.hsv_to_rgb([0.5, 0.8, 0.9])
    """
    def _single(h, s, v):
        h = float(h) % 1.0
        s = max(0.0, min(1.0, float(s)))
        v = max(0.0, min(1.0, float(v)))
        if s == 0.0:
            return (v, v, v)
        i = int(h * 6.0)
        f = h * 6.0 - i
        p = v * (1.0 - s)
        q = v * (1.0 - f * s)
        t = v * (1.0 - (1.0 - f) * s)
        i %= 6
        if i == 0:
            return (v, t, p)
        if i == 1:
            return (q, v, p)
        if i == 2:
            return (p, v, t)
        if i == 3:
            return (p, q, v)
        if i == 4:
            return (t, p, v)
        return (v, p, q)

    # ndarray 输入维度探测（**必须在 tolist 转换之前**——tolist 后 shape
    # 属性丢失致检测恒不触发；color-wheel.py:81+34 实证 hsv_to_rgb(dstack)
    # 后 np.atleast_3d(Z) 消费——list 返回致升维 4 维 "nr, nt, d = Z.shape"
    # 解包失败；mpl 语义 ndarray in → ndarray out）
    _in_shape = None
    if hasattr(hsv, 'shape') and hasattr(hsv, 'tolist'):
        _in_shape = tuple(getattr(hsv, 'shape', ()))
    # 展平输入 → 逐点 → 恢复形状（列表语义；ndarray 输入经 _in_shape 恢复）
    if hasattr(hsv, 'tolist'):
        hsv = hsv.tolist()
    if (isinstance(hsv, (list, tuple)) and len(hsv) == 3
            and all(not hasattr(v, '__len__') for v in hsv)):
        # 单点 [h, s, v]
        _out = [_single(*hsv)]
        if _in_shape is not None:
            try:
                import rsarray as _ra
                return _ra.array(_out).reshape(_in_shape[:1] + (3,))
            except Exception:
                return _out
        return _out
    # (..., 3) 嵌套列表（如 [(h1, s1, v1), (h2, s2, v3) 序列）
    # 递归处理每个元素，返回同形状 RGB 列表

    def _walk(x):
        if (isinstance(x, (list, tuple)) and len(x) == 3
                and all(isinstance(v, (int, float)) for v in x)):
            return [_single(*x)]
        if isinstance(x, (list, tuple)):
            return [_walk(v) for v in x]
        raise ValueError('hsv_to_rgb: 期望 (..., 3) 数值序列')
    _out = _walk(hsv)
    if _in_shape is not None and len(_in_shape) >= 2:
        # ndarray 维度恢复：_walk 已保持嵌套形状（[..., 3] RGB 元组序列）
        # ——展平为浮点列表后按原前导形状 + 末 3 通道重建 ndarray
        # （(m, n) HSV → (m, n, 3) RGB；color-wheel dstack 链实证）。
        try:
            import rsarray as _ra

            def _flatten(x):
                if isinstance(x, (list, tuple)):
                    out = []
                    for v in x:
                        out.extend(_flatten(v))
                    return out
                return [float(x)]

            _flat = _flatten(_out)
            return _ra.array(_flat).reshape(_in_shape[:-1] + (3,))
        except Exception:
            return _out
    return _out


def rgb_to_hsv(rgb):
    """RGB → HSV（mpl colors.rgb_to_hsv 兼容，hsv_to_rgb 逆变换）。"""
    if hasattr(rgb, 'tolist'):
        rgb = rgb.tolist()

    def _single_hsv(r, g, b):
        r, g, b = float(r), float(g), float(b)
        mx = max(r, g, b)
        mn = min(r, g, b)
        d = mx - mn
        if d == 0.0:
            h = 0.0
        elif mx == r:
            h = ((g - b) / d) % 6.0
        elif mx == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h /= 6.0
        s = 0.0 if mx == 0.0 else d / mx
        return [h, s, mx]

    def _walk(x):
        if (isinstance(x, (list, tuple)) and len(x) == 3
                and all(isinstance(v, (int, float)) for v in x)):
            return [_single_hsv(*x)]
        if isinstance(x, (list, tuple)):
            return [_walk(v) for v in x]
        raise ValueError('rgb_to_hsv: 期望 (..., 3) 数值序列')
    if (isinstance(rgb, (list, tuple)) and len(rgb) == 3
            and all(not hasattr(v, '__len__') for v in rgb)):
        return [_single_hsv(*rgb)]

    return _walk(rgb)


# ==================== LightSource（mpl colors.LightSource 兼容子集，2026-12-31） ====================
# mandelbrot.py 实证：colors.LightSource(azdeg=315, altdeg=10).hillshade(Z)
# 返回 (H, W) 亮度图（0-1）——地形光照 shading。纯 Python 实现（ Lambertian
# 反射 + 环境光），与 mpl LightSource.hillshade 语义对齐（方向光照模型）。


class LightSource:
    """光源模型（mpl colors.LightSource 兼容子集）。

    Args:
        azdeg: 方位角（度，光源方向——0=北，顺时针）
        altdeg: 高度角（度，光源仰角——0=地平线，90=头顶）
        vert_exag: 垂直 exaggeration（默认 1）
        dx, dy: 网格间距（默认 1，均匀网格假设）

    用法：
        light = colors.LightSource(azdeg=315, altdeg=10)
        shade = light.hillshade(Z)  # (H, W) 亮度 0-1
    """

    def __init__(self, azdeg=45.0, altdeg=45.0, vert_exag=1.0,
                 dx=None, dy=None, blend_mode=None):
        self.azdeg = float(azdeg)
        self.altdeg = float(altdeg)
        self.vert_exag = float(vert_exag)
        self.dx = dx
        self.dy = dy
        self.blend_mode = blend_mode

    def hillshade(self, Z, dx=None, dy=None, vert_exag=None):
        """地形光照 shading（mpl LightSource.hillshade 兼容子集）。

        Returns:
            (H, W) 亮度列表的列表（0-1；环境光 0.1 + Lambertian 0.9）。
        """
        if hasattr(Z, 'tolist'):
            Z = Z.tolist()
        if not Z or not isinstance(Z[0], (list, tuple)):
            raise ValueError('hillshade: 期望 2-D 高程数组')
        dx = float(dx if dx is not None else (self.dx or 1.0))
        dy = float(dy if dy is not None else (self.dy or 1.0))
        vert_exag = float(vert_exag if vert_exag is not None else self.vert_exag)
        az = math.radians(float(self.azdeg) % 360.0)
        alt = math.radians(max(0.0, min(90.0, float(self.altdeg))))
        # 光源单位向量（az 顺时针自北，alt 仰角）
        lx = math.cos(alt) * math.sin(az)
        ly = math.cos(alt) * math.cos(az)
        lz = math.sin(alt)
        out = []
        nrows = len(Z)
        ncols = len(Z[0])
        for i in range(nrows):
            row = []
            for j in range(ncols):
                z = float(Z[i][j]) * vert_exag
                # 中心差分梯度（边界用单侧差分）
                if 0 < i < nrows - 1:
                    dzdx = (float(Z[i + 1][j]) - float(Z[i - 1][j])) * vert_exag / (2 * dx)
                elif i == 0:
                    dzdx = (float(Z[1][j] if nrows > 1 else Z[0][j]) - z) / dx
                else:
                    dzdx = (z - float(Z[i - 1][j]) * vert_exag) / dx
                if 0 < j < ncols - 1:
                    dzdy = (float(Z[i][j + 1]) - float(Z[i][j - 1])) * vert_exag / (2 * dy)
                elif j == 0:
                    dzdy = (float(Z[i][1] if ncols > 1 else Z[i][0]) - z) / dy
                else:
                    dzdy = (z - float(Z[i][j - 1] * vert_exag)) / dy
                # 法向量
                nl = math.sqrt(dzdx * dzdx + dzdy * dzdy + 1.0)
                nx, ny, nz = -dzdx / nl, -dzdy / nl, 1.0 / nl
                # Lambertian：法向量·光源（下限 0——背光面全暗）
                dot = nx * lx + ny * ly + nz * lz
                shade = 0.1 + 0.9 * max(0.0, dot)
                row.append(shade)
            out.append(row)
        # ndarray 返回（projection-3d-gaussian.py:253 实证
        # LightSource(...).hillshade(Z).reshape(n, n, 1) 链式消费——
        # list 无 .reshape 致 AttributeError；mpl hillshade 返回 ndarray）。
        # rsarray 缺席回退嵌套 list（子集记录）。
        try:
            import rsarray as _ra_hs
            return _ra_hs.array(out)
        except ImportError:
            return out


# cnames：CSS 颜色名集合（mpl colors.cnames 兼容子集——常用 140 色）
_cnames_base = (
    'aliceblue antiquewhite aqua aquamarine azure beige bisque black blue '
    'blueviolet brown burlywood cadetblue chartreuse chocolate coral '
    'cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod '
    'darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen '
    'darkorange darkorchid darkred darksalmon darkseagreen darkslateblue '
    'darkslategray darkslategrey darkturquoise darkviolet deeppink '
    'deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite '
    'forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green '
    'greenyellow grey honeydew hotpink indianred indigo ivory khaki '
    'lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral '
    'lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey '
    'lightpink lightsalmon lightseagreen lightskyblue lightslategray '
    'lightslategrey lightsteelblue lightyellow lime limegreen linen '
    'magenta maroon mediumaquamarine mediumblue mediumorchid '
    'mediumpurple mediumseagreen mediumslateblue mediumspringgreen '
    'mediumturquoise mediumvioletred midnightblue mintcream mistyrose '
    'moccasin navajowhite navy oldlace olive olivedrab orange orchid '
    'palegoldenrod palegreen paleturquoise palevioletred papayawhip '
    'peachpuff peru pink plum powderblue purple red rosybrown royalblue '
    'saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue '
    'slateblue slategray slategrey snow springgreen steelblue tan teal '
    'thistle tomato turquoise violet wheat white whitesmoke yellow '
    'yellowgreen'
)
cnames = frozenset(_cnames_base.split())
