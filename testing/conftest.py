"""pytest 共享配置：图状态隔离。

rsplotlib 的图状态是全局的（Rust 侧 CURRENT_FIGURE + Python 侧 _FIGURES 注册表），
每个用例结束后必须关闭其创建的图，避免用例间状态串扰。

已知缺陷（docs/API_GAP_ANALYSIS.md P0-15，2026-12-05 实证）：plt.close(fig)
忽略参数恒关当前图，且 plt.get_fignums() 恒返回 []（_FIGURES 注册表未接通）。
这里用"按图号循环关当前图"尽力清场（P0-15 修复后循环将自动生效），并设防御上限。
"""

import pytest

import rsplotlib.pyplot as plt


def _close_all_figures() -> None:
    """尽力关闭所有图：先 close('all')，再按图号循环关当前图。"""
    try:
        plt.close("all")
    except Exception:
        pass
    for _ in range(64):  # 防御上限，避免异常状态下死循环
        try:
            nums = plt.get_fignums()
            if not nums:
                break
            plt.close(nums[-1])
        except Exception:
            break


@pytest.fixture(autouse=True)
def isolate_figures():
    """每个用例前后自动执行，保证图状态隔离。"""
    _close_all_figures()
    yield
    _close_all_figures()