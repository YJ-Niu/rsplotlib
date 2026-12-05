"""pytest 共享配置：图状态隔离。

rsplotlib 的图状态是全局的（Rust 侧 CURRENT_FIGURE + FIGURE_REGISTRY 注册表），
每个用例结束后必须关闭其创建的图，避免用例间状态串扰。

P0-15/#21 已修复（2026-12-05）：Rust figure 注册表接通——close(fig/'all'/编号)
真实移除注册、get_fignums() 覆盖全部创建路径（figure/subplots/惰性创建）。
下方的按图号循环清场保留为防御兜底（防御上限），正常情况 close('all') 一步完成。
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