"""rsplotlib.text - Text 句柄（matplotlib.text 兼容子集，P0-3——2026-12-05）。

ax.text()/plt.text() 现在返回该句柄（Rust pyclass，parent+index 模式，与
Line2D 同款）：get_text/set_text、get_fontsize/set_fontsize、get_color/
set_color、get_family/set_family、get_ha/set_ha、get_va/set_va（含 mpl 别名
set_horizontalalignment/set_verticalalignment）、get_position/set_position、
get_rotation/set_rotation、remove()——修改直接作用于渲染元素，下次渲染生效。

子集限制：
- set_visible/set_weight/set_style/set_bbox 未实现（元素无对应字段）；
- remove() 后句柄失效（后续 set_*/get_* 均为 no-op，防止索引错位误改其他
  元素）；多个文本句柄并存时移除中间元素会使其后句柄索引错位（与 mpl 的
  artist 列表同约束，届时请重新获取句柄）；
- set_family 走与创建路径相同的字体解析/注册（不可解析的家族渲染时回退）。
"""

from .rsplotlib import Text

__all__ = ["Text"]