"""rsplotlib 包顶层导出。建议通过导入自 `rsplotlib.api` 使用公开 API。"""

from .core.api import *  # noqa: F403, F401
from .core.api import __all__ as _api_all
from .rsplotlib import register_sans_serif_font
from . import pyplot, pylab  # noqa: F401
from .utils import _font_resolver, style  # noqa: F401
from .layout import gridspec  # noqa: F401
from .ticks import ticker  # noqa: F401
from . import offsetbox  # noqa: F401
import rsplotlib.text as text
from .utils._rcparams import rcParams  # noqa: F401

# 新增模块导出
from . import transforms  # noqa: F401
from . import patheffects  # noqa: F401
from . import animation  # noqa: F401
from . import textpath  # noqa: F401
from . import font_manager  # noqa: F401
from . import image  # noqa: F401
from . import cm as _cm_module  # noqa: F401

# rs_test 实证用法：`import rsplotlib as mpl` 后 `mpl.cm.get_cmap("Spectral")`
# （zorder-plots.py）——cm 命名空间挂到顶层（Rust 侧无此属性，Python 赋值即可）。
# get_cmap 从 pyplot 延迟解析（避免 __init__ ↔ pyplot 循环导入）。


def _cm_get_cmap(name=None, lut=None):
    from .pyplot import get_cmap
    return get_cmap(name, lut)


_cm_module.get_cmap = _cm_get_cmap
cm = _cm_module

# rs_test 实证用法：`mpl.rcParams["font.serif"] = ...`（inch-cm.py）——与
# pyplot.rcParams 同一 _rcparams 单例（pylab 链路同源——避免双实例失步）。

GridSpec = gridspec.GridSpec
MaxNLocator = ticker.MaxNLocator
MultipleLocator = ticker.MultipleLocator
AutoMinorLocator = ticker.AutoMinorLocator

__version__ = "0.3.8"


def _round_float_for_display(value):
    if isinstance(value, float):
        rounded = round(value, 15)
        rounded_int = round(rounded)
        if abs(rounded - rounded_int) < 1e-10:
            return rounded_int
        return rounded
    return value


def _patch_rsarray_repr():
    """优化 rsarray.ndarray 的显示格式，使其输出更简洁易读。"""
    try:
        import rsarray as np
        ndarray_cls = np.ndarray
        
        original_repr = ndarray_cls.__repr__
        original_str = ndarray_cls.__str__
        
        def _convert_value(obj):
            """递归转换并四舍五入值。"""
            if hasattr(obj, 'tolist'):
                return _convert_value(obj.tolist())
            if isinstance(obj, list):
                return [_convert_value(item) for item in obj]
            if isinstance(obj, complex):
                return complex(
                    _round_float_for_display(obj.real),
                    _round_float_for_display(obj.imag),
                )
            return _round_float_for_display(obj)
        
        def _format_list(lst):
            """格式化嵌套列表为紧凑字符串表示。"""
            if not lst:
                return "[]"
            first = lst[0]
            if isinstance(first, list):
                inner = ", ".join(_format_list(item) for item in lst)
                return f"[{inner}]"
            if isinstance(first, complex):
                parts = [f"({x.real}+{x.imag}j)" for x in lst]
                return f"[{', '.join(parts)}]"
            return str(lst)
        
        def patched_repr(self):
            try:
                data = _convert_value(self.tolist())
                if isinstance(data, list) and len(data) == 1:
                    data = data[0]
                return _format_list(data) if isinstance(data, list) else str(data)
            except Exception:
                ndarray_cls.__str__ = original_str
                result = original_repr(self)
                ndarray_cls.__str__ = patched_str
                return result
        
        def patched_str(self):
            try:
                return patched_repr(self)
            except Exception:
                return original_str(self)
        
        ndarray_cls.__repr__ = patched_repr
        ndarray_cls.__str__ = patched_str
    except ImportError:
        pass


_patch_rsarray_repr()


__all__ = list(_api_all) + [
    'pyplot', 'style', 'gridspec', 'ticker', 'text', 'offsetbox',
    'GridSpec', 'MaxNLocator', 'MultipleLocator',
    'AutoMinorLocator', 'register_sans_serif_font',
    'transforms', 'patheffects', 'animation', 'textpath', 'font_manager', 'image',
]
