"""rsplotlib.offsetbox - OffsetBox/AnchoredText 通用偏移框类（P2.9 offsetbox 完整体系）。

mpl `offsetbox.py` 兼容子集（2026-12-31）：
- `OffsetBox`：通用偏移框基类——loc 九宫格/bbox_to_anchor 分数锚点定位，
  框体矩形经 Rust `offsetbox_resolve` 引擎解析（axes-fraction → 数据坐标
  矩形，越界 clamp）。
- `AnchoredText`：带框锚定文本（`Text` + `OffsetBox` 混合）——文本框由
  定位规格放置（九宫格/锚点），框体渲染为 BBox 背景 + 文本内容。

设计：Python 层组合既有原语（Rust offsetbox_resolve 定位引擎 +
Axes.add_patch_data 框体矩形 + Axes.text 文本内容）——零新 Rust 渲染
路径（复用已验证的 Patch/Text 渲染链）。子集限制（记录）：
- 框体尺寸为近似估算（文本度量 0.55em/字符 + pad——精确度量需 Rust
  mathtext 暴露，后续工程）；
- AnchoredText 非活对象（创建期快照——set_* 不传播渲染，与 add_patch
  数据 Patch 同约束）；
- 无 title/边框样式扩展（borderpad/fancybox——mpl 完整体系外）。

用法示例：
    >>> from rsplotlib.offsetbox import AnchoredText
    >>> fig, ax = plt.subplots()
    >>> at = AnchoredText("inset label", loc="upper right")
    >>> ax.add_artist(at)   # 或 at.draw(ax)
"""

from . import rsplotlib as _rs

__all__ = ["OffsetBox", "AnchoredText"]


def _estimate_text_size(text, fontsize=10.0, x_range=1.0, y_range=1.0,
                        x_pix=400, y_pix=300, dpi=100.0):
    """文本框尺寸估算（数据坐标）——0.55em/字符近似 + 1.2 倍行高。

    精确度量需 Rust mathtext box_size 暴露（pyfunction 工程）——此处
    Python 侧近似（与 Rust mathtext::measure_plain 回退分支同款公式：
    0.55 × size × char_count）。像素→数据换算经绘图区像素尺寸与轴范围。
    """
    chars = max(len(str(text)), 1)
    # 文本宽（像素）≈ 0.55 × fontsize(dpi 换算) × 字符数
    fs_px = fontsize * dpi / 72.0
    w_px = 0.55 * fs_px * chars
    h_px = 1.2 * fs_px
    # 像素 → 数据单位（绘图区像素尺寸近似——默认 figure 6×4 inch @ dpi）
    x_per_pix = x_range / max(x_pix, 1)
    y_per_pix = y_range / max(y_pix, 1)
    return w_px * x_per_pix, h_px * y_per_pix


class OffsetBox:
    """通用偏移框基类（mpl OffsetBox 语义子集）。

    定位规格：
    - `loc`：九宫格位置字符串（'upper right'/'lower left'/'center' 等——
      bbox_to_anchor=None 时消费）；
    - `bbox_to_anchor`：(fx, fy) axes-fraction 锚点（Some = 显式锚点定位——
      优先 loc）；
    - `box_anchor`：(h, v) 框体对齐到锚点的角（默认 ('left','bottom')——
      框体左下角对齐到锚点；如 ('right','top') = 右上角对齐）。

    `resolve(ax)` 返回框体数据坐标矩形 (x1, y1, x2, y2)——经 Rust
    offsetbox_resolve 引擎解析（越界 clamp 到轴内）。
    """

    def __init__(self, loc="upper right", bbox_to_anchor=None,
                 box_anchor=("left", "bottom"), pad_frac=0.02):
        self.loc = loc
        self.bbox_to_anchor = bbox_to_anchor
        self.box_anchor = box_anchor
        self.pad_frac = pad_frac

    def resolve(self, ax, box_w=0.1, box_h=0.1):
        """解析框体定位为数据坐标矩形 (x1, y1, x2, y2)。

        Args:
            ax: 目标 Axes（取 xlim/ylim 为轴范围）
            box_w/box_h: 框体尺寸（数据坐标——AnchoredText 从文本度量传入；
                基类默认 0.1×0.1 axes-fraction 近似）

        Returns:
            tuple: (x1, y1, x2, y2) 框体左下角 + 右上角（数据坐标）
        """
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        return _rs.offsetbox_resolve(
            loc=self.loc,
            bbox_to_anchor=self.bbox_to_anchor,
            box_anchor=self.box_anchor,
            x_min=xlim[0], x_max=xlim[1],
            y_min=ylim[0], y_max=ylim[1],
            box_w=box_w, box_h=box_h,
            pad_frac=self.pad_frac,
        )


class AnchoredText(OffsetBox):
    """带框锚定文本（mpl AnchoredText 语义子集——Text + OffsetBox 混合）。

    文本框由定位规格放置（九宫格/锚点），框体渲染为 BBox 背景矩形 +
    文本内容。创建期快照（set_* 不传播渲染——add_patch 同约束）。

    Args:
        txt: 文本内容
        loc: 九宫格位置（默认 'upper right'）
        bbox_to_anchor: axes-fraction 锚点（显式定位——优先 loc）
        prop: 文本样式 dict（fontsize/family/color/ha/va——mpl prop 子集）
        bbox_prop: 框体样式 dict（facecolor/edgecolor/alpha/pad——mpl
            bbox dict 子集；默认浅灰背景 + 黑边框）
        borderpad: 框体内边距（points——默认 0.4——mpl 同款）

    用法：
        >>> at = AnchoredText("label", loc="upper right",
        ...                  prop=dict(size=12), bbox_prop=dict(facecolor='yellow'))
        >>> at.draw(ax)
    """

    def __init__(self, txt, loc="upper right", bbox_to_anchor=None,
                 prop=None, bbox_prop=None, borderpad=0.4,
                 box_anchor=("left", "bottom")):
        super().__init__(loc=loc, bbox_to_anchor=bbox_to_anchor,
                         box_anchor=box_anchor)
        self.txt = str(txt)
        self.prop = dict(prop) if prop else {}
        self.bbox_prop = dict(bbox_prop) if bbox_prop else {}
        self.borderpad = borderpad
        # 默认框体样式（浅灰背景 + 黑边框——mpl AnchoredText 默认近似）
        self.bbox_prop.setdefault("facecolor", "#F0F0F0")
        self.bbox_prop.setdefault("edgecolor", "black")
        self.bbox_prop.setdefault("alpha", 1.0)

    def _text_metrics(self, ax):
        """文本框尺寸估算（数据坐标）——fontsize 从 prop 取。"""
        fontsize = float(self.prop.get("fontsize", self.prop.get("size", 10.0)))
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        # 绘图区像素尺寸近似（figure 默认 6×4 inch × dpi——与渲染端一致估算）
        dpi = 100.0
        x_pix, y_pix = 600, 400
        w, h = _estimate_text_size(
            self.txt, fontsize=fontsize,
            x_range=xlim[1] - xlim[0], y_range=ylim[1] - ylim[0],
            x_pix=x_pix, y_pix=y_pix, dpi=dpi)
        # borderpad 外扩（points → 数据单位——borderpad × dpi/72 像素换算）
        pad_data_x = self.borderpad * dpi / 72.0 * (xlim[1] - xlim[0]) / x_pix
        pad_data_y = self.borderpad * dpi / 72.0 * (ylim[1] - ylim[0]) / y_pix
        return w + 2 * pad_data_x, h + 2 * pad_data_y

    def draw(self, ax):
        """绘制锚定文本到目标 Axes（框体矩形 + 文本内容）。

        Returns:
            tuple: (frame_handle, text_handle)——框体 Patch 与文本句柄
                （供后续 remove/样式修改；子集：创建期快照）。
        """
        box_w, box_h = self._text_metrics(ax)
        x1, y1, x2, y2 = self.resolve(ax, box_w=box_w, box_h=box_h)

        # 框体矩形（add_patch_data——Rectangle 4 顶点闭合）
        frame = ax.add_patch_data(
            [(x1, y1), (x2, y1), (x2, y2), (x1, y2)],
            closed=True,
            face=self.bbox_prop.get("facecolor"),
            edge=self.bbox_prop.get("edgecolor"),
            fill=True,
            linewidth=float(self.bbox_prop.get("linewidth", 1.0)),
            alpha=float(self.bbox_prop.get("alpha", 1.0)),
        )

        # 文本内容（ax.text——框体中心放置；ha/va 从 prop 取）
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        text_handle = ax.text(
            cx, cy, self.txt,
            fontsize=float(self.prop.get("fontsize", self.prop.get("size", 10.0))),
            color=self.prop.get("color", self.prop.get("color")),
            family=self.prop.get("family", self.prop.get("fontfamily")),
            ha=self.prop.get("ha", self.prop.get("horizontalalignment", "center")),
            va=self.prop.get("va", self.prop.get("verticalalignment", "center")),
        )
        return frame, text_handle

    def set_text(self, txt):
        """设置文本内容（快照——需重新 draw 生效；mpl 活对象语义子集）。"""
        self.txt = str(txt)

    def get_text(self):
        """获取文本内容。"""
        return self.txt