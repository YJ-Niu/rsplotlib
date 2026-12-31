"""P1.3 set_transform/get_transform 回归测试（2026-12-31）。

对应路线图 Artist.set_transform 通用变换接线：Text 元素 transform 字段 +
渲染臂 TransformNode::transform_point 应用 + Text 句柄 set/get_transform
API（2×3 仿射矩阵 [[a,b,d],[c,e,f]]）。核心不变量：
- 平移变换真实移动文本（像素级——x' = x + dx）
- 缩放变换真实缩放文本位置（x' = sx·x）
- get_transform 往返（set 后 get 返回同矩阵）
- None 清除变换（恢复恒等——get_transform 返回 None）
- 非法矩阵 ValueError（非 2×3 / 非数值——显式不静默）
- 默认无变换（get_transform None——渲染恒等）
"""

import pytest
from PIL import Image

import rsplotlib.pyplot as plt


def _text_x_center(apply_transform=None):
    """渲染文本并返回其像素 x 中心（变换生效度量）。"""
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    t = ax.text(2, 2, "MOVE", fontsize=16)
    if apply_transform is not None:
        t.set_transform(apply_transform)
    fig.savefig("/tmp/_set_transform_test.png", dpi=50)
    plt.close("all")
    img = Image.open("/tmp/_set_transform_test.png").convert("L")
    w, h = img.size
    px = img.load()
    cols = [x for x in range(w) for y in range(h) if px[x, y] < 128]
    return sum(cols) / len(cols) if cols else w / 2


class TestSetTransformRendering:
    """set_transform 渲染生效（像素级位置移动）。"""

    def test_translate_shifts_text_right(self):
        """平移 (1, 0)：文本 x 位置右移（x' = x + 1）。"""
        x_base = _text_x_center()
        x_shift = _text_x_center([[1, 0, 1], [0, 1, 0]])
        assert x_shift > x_base + 5, f"平移未生效: {x_shift} vs {x_base}"

    def test_translate_shifts_text_up(self):
        """平移 (0, 1)：文本 y 位置上移（数据坐标 y+1 → 像素上移）。"""
        # y 方向验证：文本中心 y 像素应上移（值变小——y-up 像素坐标）
        fig, ax = plt.subplots(figsize=(5, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        t = ax.text(2, 2, "UP", fontsize=16)
        t.set_transform([[1, 0, 0], [0, 1, 1]])
        fig.savefig("/tmp/_set_transform_y.png", dpi=50)
        plt.close("all")
        img = Image.open("/tmp/_set_transform_y.png").convert("L")
        w, h = img.size
        px = img.load()
        rows = [y for y in range(h) for x in range(w) if px[x, y] < 128]
        y_center = sum(rows) / len(rows) if rows else h / 2
        # 无变换基线对比
        fig, ax = plt.subplots(figsize=(5, 4))
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.text(2, 2, "UP", fontsize=16)
        fig.savefig("/tmp/_set_transform_ybase.png", dpi=50)
        plt.close("all")
        img_b = Image.open("/tmp/_set_transform_ybase.png").convert("L")
        px_b = img_b.load()
        rows_b = [y for y in range(img_b.size[1]) for x in range(img_b.size[0])
                  if px_b[x, y] < 128]
        y_base = sum(rows_b) / len(rows_b) if rows_b else h / 2
        # y+1（数据坐标上移）→ 像素 y 中心变小（上移）
        assert y_center < y_base - 3, f"y 平移未生效: {y_center} vs {y_base}"

    def test_scale_transform(self):
        """缩放 (2, 1)：文本 x 位置 ×2（x' = 2x → 从 2 到 4——右移）。"""
        x_base = _text_x_center()
        x_scale = _text_x_center([[2, 0, 0], [0, 1, 0]])
        assert x_scale > x_base + 5, f"缩放未生效: {x_scale} vs {x_base}"


class TestGetTransformRoundtrip:
    """get_transform 往返与清除语义。"""

    def test_get_transform_roundtrip(self):
        """set 后 get 返回同矩阵（2×3 往返）。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "rt", fontsize=10)
        t.set_transform([[2, 0, 5], [0, 3, -2]])
        gt = t.get_transform()
        assert gt == ((2.0, 0.0, 5.0), (0.0, 3.0, -2.0)), f"往返错误: {gt}"
        plt.close("all")

    def test_set_none_clears_transform(self):
        """None 清除变换（get_transform 返回 None——恢复恒等）。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "clr", fontsize=10)
        t.set_transform([[1, 0, 3], [0, 1, 4]])
        assert t.get_transform() is not None
        t.set_transform(None)
        assert t.get_transform() is None, "None 清除失败"
        plt.close("all")

    def test_default_no_transform(self):
        """默认无变换（get_transform None——渲染恒等）。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "def", fontsize=10)
        assert t.get_transform() is None
        plt.close("all")

    def test_set_transform_none_arg_clears(self):
        """set_transform(None) 显式清除（与缺省一致）。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "n", fontsize=10)
        t.set_transform(None)
        assert t.get_transform() is None
        plt.close("all")


class TestSetTransformValidation:
    """非法矩阵显式 ValueError（不静默丢弃）。"""

    def test_wrong_row_count_raises(self):
        """非 2 行矩阵 → ValueError。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "v", fontsize=10)
        with pytest.raises(ValueError):
            t.set_transform([[1, 0, 0]])  # 1 行
        with pytest.raises(ValueError):
            t.set_transform([[1, 0, 0], [0, 1, 0], [0, 0, 1]])  # 3 行
        plt.close("all")

    def test_wrong_col_count_raises(self):
        """行非 3 元素 → ValueError。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "v", fontsize=10)
        with pytest.raises(ValueError):
            t.set_transform([[1, 0], [0, 1]])  # 行 2 元素
        with pytest.raises(ValueError):
            t.set_transform([[1, 0, 0, 0], [0, 1, 0, 0]])  # 行 4 元素
        plt.close("all")

    def test_non_numeric_raises(self):
        """非数值矩阵元素 → ValueError/TypeError。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "v", fontsize=10)
        with pytest.raises((ValueError, TypeError)):
            t.set_transform([["a", "b", "c"], ["d", "e", "f"]])
        plt.close("all")


class TestTransformChaining:
    """变换组合语义（mpl Blended 等价——多 set_transform 覆盖）。"""

    def test_sequential_set_overrides(self):
        """连续 set_transform 覆盖（后者生效——mpl set_transform 语义）。"""
        fig, ax = plt.subplots()
        t = ax.text(1, 1, "ov", fontsize=10)
        t.set_transform([[1, 0, 5], [0, 1, 5]])  # 先平移 (5,5)
        t.set_transform([[1, 0, 10], [0, 1, 10]])  # 后覆盖为 (10,10)
        gt = t.get_transform()
        assert gt == ((1.0, 0.0, 10.0), (0.0, 1.0, 10.0)), f"覆盖失败: {gt}"
        plt.close("all")

    def test_identity_transform_no_shift(self):
        """单位矩阵变换 = 恒等（文本位置不变）。"""
        x_base = _text_x_center()
        x_ident = _text_x_center([[1, 0, 0], [0, 1, 0]])
        assert abs(x_ident - x_base) < 3, f"单位矩阵应恒等: {x_ident} vs {x_base}"

    def test_negative_translate_shifts_left(self):
        """负平移 (-2, 0)：文本左移（x' = x - 2）。"""
        x_base = _text_x_center()
        x_neg = _text_x_center([[1, 0, -2], [0, 1, 0]])
        assert x_neg < x_base - 5, f"负平移未生效: {x_neg} vs {x_base}"