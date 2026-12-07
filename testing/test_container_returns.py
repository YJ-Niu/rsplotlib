"""容器返回回归（第二十一批，2026-12-06）—— mpl ErrorbarContainer/
StemContainer 契约。

对照 mpl container.py：Container = tuple 子类（container.py:5——
__new__(cls,*args,**kwargs)→tuple.__new__(cls,args[0]——容器即 artists 元组
本身）+ _label 存储（19-22）+ get_label/set_label = Artist 契约（35-36）+
__repr__）；ErrorbarContainer（139-168——lines=(data_line, caplines,
barlinecols) + has_xerr/has_yerr）；StemContainer（254-286——(markerline,
stemlines, baseline) namedtuple 样）。
rsplotlib errorbar/stem 单元素渲染（无独立艺术家——全忠实 = 元素分解——重
——子集：parts 空/None + has_xerr/has_yerr 原生检测（Rust yerr/xerr is_some）
+ label——BoxPlotHandle 空列表先例——记录）。_route_to_ax OO 直通（plt 带
current ax → ax.method → 直接返结果——boxplot dict 同款流先例——plt 级同步
返容器）；pyfuncs fallback 丢弃结果（既有行为——记录）。
- Rust 侧工厂：container.py _make_errorbar_container/_make_stem_container
  （Rust 避 py.None()/元组组装——pyo3 call1 tuple 转换）。
- 既有更新：test_bar_errorbar_params.py test_errorbar_returns_none →
  test_errorbar_returns_container（合法——mpl-faithful 行为变化）。
- 顺延（记录）：stemlines LineCollection 合成（parts None 子集）、container
  .set_label legend 同步、PieContainer 移植（3.11 provisional——pie 三元组
  = 旧契约兼容）、_callbacks/remove Artist 机制。
"""
import pytest

import rsplotlib.pyplot as plt
from rsplotlib.container import (
    Container, ErrorbarContainer, StemContainer,
)


def _bytes(fig, path):
    fig.savefig(str(path), dpi=60)
    return path.read_bytes()


class TestErrorbarContainer:
    def test_errorbar_returns_container(self):
        # errorbar 返容器（非 None——mpl 契约）+ tuple 语义
        fig, ax = plt.subplots()
        container = ax.errorbar([0, 1], [1, 2], yerr=0.1)
        assert container is not None
        assert isinstance(container, Container)
        assert len(container) == 3  # (data_line, caplines, barlinecols)

    def test_has_xerr_has_yerr(self):
        # has_xerr/has_yerr 原生检测（yerr/xerr 给出 → True）
        fig, ax = plt.subplots()
        c1 = ax.errorbar([0, 1], [1, 2], yerr=0.1)
        assert c1.has_yerr and not c1.has_xerr
        fig2, ax2 = plt.subplots()
        c2 = ax2.errorbar([0, 1], [1, 2], yerr=0.1, xerr=0.2)
        assert c2.has_yerr and c2.has_xerr
        fig3, ax3 = plt.subplots()
        c3 = ax3.errorbar([0, 1], [1, 2])
        assert not c3.has_yerr and not c3.has_xerr

    def test_label_get_set(self):
        # label + get_label（mpl Artist 契约）+ set_label（字段存储）
        fig, ax = plt.subplots()
        c = ax.errorbar([0, 1], [1, 2], yerr=0.1, label="err")
        assert c.get_label() == "err"
        c.set_label("err2")
        assert c.get_label() == "err2"

    def test_label_none(self):
        # label 未给 → get_label() None
        fig, ax = plt.subplots()
        c = ax.errorbar([0, 1], [1, 2], yerr=0.1)
        assert c.get_label() is None

    def test_parts_subset(self):
        # parts 子集：lines=(None, (), ())（单元素无独立艺术家——记录）
        fig, ax = plt.subplots()
        c = ax.errorbar([0, 1], [1, 2], yerr=0.1)
        assert c.lines == (None, (), ())
        assert c[0] is None and c[1] == () and c[2] == ()

    def test_repr_mpl_format(self):
        # __repr__ mpl 格式 "<ErrorbarContainer object of 3 artists>"
        fig, ax = plt.subplots()
        c = ax.errorbar([0, 1], [1, 2], yerr=0.1)
        assert repr(c) == "<ErrorbarContainer object of 3 artists>"

    def test_plt_errorbar_returns_container(self):
        # plt 级同步返容器（_route_to_ax OO 直通——boxplot 同款流）
        fig, ax = plt.subplots()
        c = plt.errorbar([0, 1], [1, 2], yerr=0.1)
        assert isinstance(c, ErrorbarContainer)

    def test_rendering_unchanged_guard(self, tmp_path):
        # 渲染不变（容器返回不影响绘制——smoke）
        fig, ax = plt.subplots()
        ax.errorbar([0, 1, 2], [1, 2, 3], yerr=[0.1, 0.2, 0.1], fmt="o")
        p = tmp_path / "eb.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0


class TestStemContainer:
    def test_stem_returns_container(self):
        # stem 返 StemContainer + tuple 语义
        fig, ax = plt.subplots()
        c = ax.stem([1, 2, 3], [1, 4, 2])
        assert isinstance(c, StemContainer)
        assert len(c) == 3

    def test_stem_parts_none_subset(self):
        # parts None 子集（无独立艺术家——stemlines 合成顺延——记录）
        fig, ax = plt.subplots()
        c = ax.stem([1, 2, 3], [1, 4, 2])
        assert c.markerline is None
        assert c.stemlines is None
        assert c.baseline is None

    def test_stem_label(self):
        # stem label + get_label
        fig, ax = plt.subplots()
        c = ax.stem([1, 2, 3], [1, 4, 2], label="s")
        assert c.get_label() == "s"

    def test_stem_repr(self):
        # __repr__ "<StemContainer object of 3 artists>"
        fig, ax = plt.subplots()
        c = ax.stem([1, 2, 3], [1, 4, 2])
        assert repr(c) == "<StemContainer object of 3 artists>"


class TestContainerUnit:
    def test_container_direct_subclass(self):
        # Container 直接：tuple 子类 + label
        c = Container((1, 2, 3), label="L")
        assert tuple(c) == (1, 2, 3)
        assert len(c) == 3
        assert c.get_label() == "L"

    def test_stemcontainer_direct_unpack(self):
        # StemContainer 直接：namedtuple 样解包
        sc = StemContainer((None, None, None), label="S")
        m, s, b = sc
        assert (m, s, b) == (None, None, None)
        assert sc.get_label() == "S"