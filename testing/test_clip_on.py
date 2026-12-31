"""clip_on 裁剪开关回归测试（2026-12-31）。

对应路线图 clip_on/clip_path：mpl Artist.set_clip_on 语义子集——Text/Line
句柄 set_clip_on/get_clip_on + plot/text 创建期 clip_on= 透传。核心不变量：
- 默认 clip_on=True（数据裁剪到轴范围——plotters 天然行为）
- set_clip_on(False/True) 往返
- 创建期 clip_on= 透传（text/plot）
- 渲染不崩（clip_on=False 文本/线）
- 句柄失效防御（remove 后 get_clip_on 返回 None）
"""

import pytest

import rsplotlib.pyplot as plt


class TestClipOnText:
    """Text 句柄 clip_on（set_clip_on/get_clip_on + 创建期透传）。"""

    def test_text_default_clip_on_true(self):
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "default")
        assert t.get_clip_on() is True
        plt.close("all")

    def test_text_set_clip_on_roundtrip(self):
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "rt")
        t.set_clip_on(False)
        assert t.get_clip_on() is False
        t.set_clip_on(True)
        assert t.get_clip_on() is True
        plt.close("all")

    def test_text_creation_clip_on_false(self):
        fig, ax = plt.subplots()
        t = ax.text(2, 2, "clipoff", clip_on=False)
        assert t.get_clip_on() is False
        plt.close("all")

    def test_text_creation_clip_on_true_explicit(self):
        fig, ax = plt.subplots()
        t = ax.text(3, 3, "clipon", clip_on=True)
        assert t.get_clip_on() is True
        plt.close("all")

    def test_text_clip_on_false_renders(self, tmp_path):
        """clip_on=False 文本渲染不崩。"""
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.text(5, 5, "unclipped", clip_on=False, fontsize=12)
        out = tmp_path / "clipoff.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.read_bytes()[:4] == b"\x89PNG"


class TestClipOnLine:
    """Line2D 句柄 clip_on（plot 创建期透传 + set_clip_on）。"""

    def test_plot_default_clip_on_true(self):
        fig, ax = plt.subplots()
        line = ax.plot([1, 2, 3], [1, 4, 9])[0]
        assert line.get_clip_on() is True
        plt.close("all")

    def test_plot_creation_clip_on_false(self):
        fig, ax = plt.subplots()
        line = ax.plot([1, 2, 3], [2, 3, 4], clip_on=False)[0]
        assert line.get_clip_on() is False
        plt.close("all")

    def test_plot_creation_clip_on_true_explicit(self):
        fig, ax = plt.subplots()
        line = ax.plot([1, 2, 3], [3, 2, 1], clip_on=True)[0]
        assert line.get_clip_on() is True
        plt.close("all")

    def test_line_set_clip_on_roundtrip(self):
        fig, ax = plt.subplots()
        line = ax.plot([1, 2, 3], [1, 4, 9])[0]
        line.set_clip_on(False)
        assert line.get_clip_on() is False
        line.set_clip_on(True)
        assert line.get_clip_on() is True
        plt.close("all")

    def test_plot_clip_on_false_renders(self, tmp_path):
        """clip_on=False 线渲染不崩。"""
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.plot([1, 5, 9], [1, 5, 9], clip_on=False)
        out = tmp_path / "line_clipoff.png"
        fig.savefig(str(out))
        plt.close("all")
        assert out.exists()
        assert out.read_bytes()[:4] == b"\x89PNG"

    def test_plot_multiple_lines_clip_on(self):
        """plot 多序列（逗号分隔）clip_on 应用到全部句柄。"""
        fig, ax = plt.subplots()
        lines = ax.plot([1, 2], [1, 2], [3, 4], [3, 4], clip_on=False)
        assert len(lines) >= 2
        for line in lines:
            assert line.get_clip_on() is False
        plt.close("all")


class TestClipOnHandleInvalidation:
    """句柄失效防御（remove 后 get_clip_on 返回 None）。"""

    def test_text_clip_on_after_remove(self):
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "rm")
        t.remove()
        # remove 后句柄失效——get_clip_on 返回 None（parent.take 语义）
        assert t.get_clip_on() is None
        plt.close("all")