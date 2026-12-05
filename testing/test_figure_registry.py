"""#21 回归：figure 注册表（get_fignums / close(fig|'all'|编号) / figure(num) / fig.number）。

旧缺陷（审计 P0-15 实证）：get_fignums() 恒返回 []（Python 侧 _FIGURES 只登记
plt.figure() 路径，subplots/模块函数惰性创建等主路径不覆盖，且过滤无 axes 的图）；
close(fig) 忽略参数恒关当前图；fig.number 不存在；figure(num) 已存在编号不激活当前。
现 Rust FIGURE_REGISTRY 为单一事实来源，全部创建路径入册。
"""

import pytest

import rsplotlib.pyplot as plt


def test_figure_number_and_get_fignums():
    fig = plt.figure()
    num = fig.number
    assert num > 0
    nums = plt.get_fignums()
    assert num in nums
    assert nums == sorted(nums)  # 升序
    plt.close(fig)
    assert num not in plt.get_fignums()


def test_figure_get_or_create_by_num():
    fig1 = plt.figure()
    n1 = fig1.number
    fig2 = plt.figure(n1)  # 已存在编号 → 返回同一对象并激活
    assert fig2 is fig1
    plt.close(fig1)
    fig3 = plt.figure(n1)  # 关闭后 → 以同号重建
    assert fig3 is not fig1
    assert fig3.number == n1
    plt.close(fig3)


def test_close_all_and_by_number():
    f1 = plt.figure()
    f2 = plt.figure()
    n1, n2 = f1.number, f2.number
    plt.close(n1)  # 按编号关（n1 非当前图，当前仍是 f2）
    assert n1 not in plt.get_fignums()
    assert n2 in plt.get_fignums()
    plt.close('all')
    remaining = set(plt.get_fignums())
    assert n2 not in remaining


def test_subplots_figure_registered():
    # subplots 创建路径入册（旧 bug 核心：主路径的图对 get_fignums 不可见）
    fig, ax = plt.subplots()
    assert fig.number in plt.get_fignums()
    plt.close(fig)
    assert fig.number not in plt.get_fignums()


def test_lazy_created_figure_registered():
    # 模块函数惰性创建路径（无当前图直接绘图）也入册
    plt.plot([1, 2], [1, 2])
    nums = plt.get_fignums()
    assert len(nums) >= 1
    fig = plt.gcf()
    assert fig.number in nums


def test_close_invalid_arg_raises():
    with pytest.raises(TypeError):
        plt.close(object())
    with pytest.raises(ValueError):
        plt.close('not-a-mode')