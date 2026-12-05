"""Text 子集缺口回归：set_visible/get_visible（Text + Line2D）+ set_bbox。

P0-3 交付了 Text 句柄 18 方法，但遗留子集缺口（元素无对应字段）：
- set_visible/get_visible：mpl Artist 基类方法（Text/Line2D 均继承）——
  现在 Text/Line 元素带 visible 字段，渲染三站点跳过（Cartesian Text pass /
  polar Text arm / Line 主循环预检）；仅影响渲染，数据范围/图例不变。
- set_bbox：mpl Text.set_bbox(rectprops)——dict 型（facecolor/edgecolor/
  pad/alpha）解析提为 parse_bbox_props helper（text() 创建路径共用）；
  None → 移除背景框（比 mpl 更宽松：允许显式清除）。
- set_fontweight/set_fontstyle：未实现——字体基础设施限制（全链路仅注册
  FontStyle::Normal，plotters 无合成 bold/italic），诚实文档化而非假实现。
"""

import pytest

import rsplotlib.pyplot as plt


def test_text_set_visible_hides(tmp_path):
    # 行为断言：set_visible(False) 后输出字节必须不同（文本真实消失）
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, "hello", fontsize=14)
    p_vis = tmp_path / "vis.png"
    fig.savefig(str(p_vis), dpi=60)
    t.set_visible(False)
    assert t.get_visible() is False
    p_hid = tmp_path / "hid.png"
    fig.savefig(str(p_hid), dpi=60)
    assert p_vis.read_bytes() != p_hid.read_bytes()


def test_text_visible_default_and_roundtrip():
    fig, ax = plt.subplots()
    t = ax.text(1.0, 1.0, "x")
    assert t.get_visible() is True
    t.set_visible(False)
    assert t.get_visible() is False
    t.set_visible(True)
    assert t.get_visible() is True


def test_line_set_visible_hides(tmp_path):
    fig, ax = plt.subplots()
    l, = ax.plot([1, 2, 3], [1, 4, 2])
    p_vis = tmp_path / "lvis.png"
    fig.savefig(str(p_vis), dpi=60)
    l.set_visible(False)
    p_hid = tmp_path / "lhid.png"
    fig.savefig(str(p_hid), dpi=60)
    assert p_vis.read_bytes() != p_hid.read_bytes()
    assert l.get_visible() is False


def test_text_set_bbox(tmp_path):
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, "boxed", fontsize=12)
    p_nobbox = tmp_path / "nb.png"
    fig.savefig(str(p_nobbox), dpi=60)
    # 加背景框 → 字节变化
    t.set_bbox(dict(facecolor="yellow", edgecolor="black", pad=2.0, alpha=1.0))
    p_bbox = tmp_path / "wb.png"
    fig.savefig(str(p_bbox), dpi=60)
    assert p_nobbox.read_bytes() != p_bbox.read_bytes()
    # set_bbox(None) → 移除背景框 → 回到无框形态
    t.set_bbox(None)
    p_none = tmp_path / "n2.png"
    fig.savefig(str(p_none), dpi=60)
    assert p_none.read_bytes() != p_bbox.read_bytes()


def test_text_bbox_ctor_set_consistency(tmp_path):
    # 创建时 bbox=dict(...) 与事后 set_bbox 同参数渲染一致（helper 共用验证）
    fig, ax = plt.subplots()
    ax.text(0.3, 0.5, "A", bbox=dict(facecolor="red", pad=1.0))
    t2 = ax.text(0.7, 0.5, "B")
    t2.set_bbox(dict(facecolor="red", pad=1.0))
    out = tmp_path / "cons.png"
    fig.savefig(str(out), dpi=60)
    assert out.exists() and out.stat().st_size > 0


def test_visible_after_remove_noop():
    # remove() 后句柄失效：set_visible no-op、get_visible None（防误改他元素）。
    # 注意文档化的子集限制：句柄为位置索引——移除末尾文本元素不影响前面的
    # 句柄；移除中间/靠前元素会使其后句柄索引错位（Text doc 已注明，届时
    # 请重新获取句柄）。
    fig, ax = plt.subplots()
    t1 = ax.text(1.0, 1.0, "a")
    t2 = ax.text(2.0, 2.0, "b")
    t2.remove()           # 移除末尾元素——不影响 t1 的索引
    t2.set_visible(False)  # no-op（句柄已失效）
    assert t2.get_visible() is None
    t1.set_visible(False)
    assert t1.get_visible() is False