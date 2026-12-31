"""rsplotytest.pylab - Matplotlib pylab 兼容接口。

v12 批（rule-6.py:4 实证 `import rsplotytest.pylab as plt` 后 plt.figure/
plt.subplots 等完整 pyplot 函数面消费）：此前仅 mpl/rcParams 占位致
AttributeError。

循环导入破除（关键设计）：pyplot.py:55 `from .pylab import mpl` 与
`from .pyplot import *` 构成循环——pylab 先导入时 pyplot 仅部分初始化
（plot/figure/savefig 等函数定义于 pyplot.py 1306+ 行，星号导入仅捕获
早期名致 `plt.figure` AttributeError；探测实证：正常导入 35 名 vs 手动
exec 165 名）。改用 PEP 562 模块级 __getattr__ 惰性转发：pylab 模块级
不再导入 pyplot（mpl/rcParams 即时定义，无循环），属性访问缺失时经
__getattr__ 惰性导入已完全加载的 pyplot 并转发——`plt.figure` 等属性
访问正常解析，循环破除。

rs_test 消费面核查：仅 rule-6 用 `import rsplotytest.pylab as plt`（属性
访问——__getattr__ 覆盖）；rule-5-left/right 的 `from pylab import *` 为
stdlib/matplotlib 顶层 pylab（非本模块，不受影响）。无 `from
rsplotytest.pylab import *` 消费（__getattr__ 不覆盖星号——无需）。
"""

from .utils._rcparams import rcParams, rcParamsOrig

# mpl 模块可以从 pylab 导入


class MplModule:
    """兼容 matplotlib 的 mpl 模块"""

    def __init__(self):
        self.rcParams = rcParams
        self.rcParamsOrig = rcParamsOrig

    def get_backend(self):
        return 'Agg'

    def set_backend(self, backend):
        pass


mpl = MplModule()

# ---- PEP 562 模块级 __getattr__：pyplot 命名空间惰性转发 ----
# 循环导入破除（见模块 docstring）：pylab 模块级不导入 pyplot；属性访问
# 缺失时惰性导入 pyplot 并转发。mpl/rcParams/rcParamsOrig 已即时定义
# （模块 dict 命中，不经 __getattr__）。


def __getattr__(name):
    """惰性转发 pyplot 公开符号（figure/plot/savefig/subplots 等）。

    仅对模块 dict 未命中的名触发；pyplot 导入失败或名缺失时抛
    AttributeError（与 mpl pylab 行为一致——不静默）。
    """
    if name.startswith('__') and name.endswith('__'):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    try:
        import importlib
        _plt = importlib.import_module('.pyplot', __package__)
    except Exception as _e:
        raise AttributeError(
            f"module {__name__!r}: failed to import pyplot for {name!r}: {_e}"
        ) from _e
    try:
        return getattr(_plt, name)
    except AttributeError:
        raise AttributeError(
            f"module {__name__!r} has no attribute {name!r} "
            "(pyplot 亦无此名)"
        ) from None


def __dir__():
    """dir() 增强：pyplot 公开名并入（惰性——不强制导入 pyplot）。

    已加载的 pyplot 名并入；未加载时仅返回本模块即时名（避免 dir()
    触发重量级导入——子集：dir 完整性非必需）。
    """
    _base = [n for n in globals() if not n.startswith('_')]
    try:
        import sys as _sys
        _plt = _sys.modules.get(__package__ + '.pyplot')
        if _plt is not None:
            _base.extend(n for n in dir(_plt) if not n.startswith('_'))
    except Exception:
        pass
    # 去重保序
    return sorted(set(_base))
