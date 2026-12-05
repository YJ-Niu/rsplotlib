# rsplotlib API 差距审计报告（对照 matplotlib）

> 审计日期：2026-12-05 · 方式：三个并行只读代码审计（接口层 / Axes+text+ticks / 支撑模块），关键结论均附 file:line 证据
> 参考实现：matplotlib-main（本地 `/Users/user/Desktop/rust_project/matplotlib-main`，源码在 `lib/matplotlib/`）
> 架构事实：`Figure`/`Axes` 是 Rust PyO3 类（src/lib.rs 注册，Axes 共 78 个 pymethods）；Python 层 `pyplot.py`（3888 行）通过导入期 monkey-patch 扩展 Rust 类（38 处赋值）；`core/api.py`（58 个函数）是旧版薄封装，与 pyplot 并存形成"双轨"
>
> **实证校验注（2026-12-05）**：P0 各项已在 dev@f7651c9 的构建产物（cp314 wheel + .venv）上逐一做运行时探针核对。确认：P0-3（`ax.text()` 返回 None）、P0-5（`_ColorConverter` 连 `to_rgba` 方法都没有，直接 AttributeError）、P0-6（`get_cmap` 返回 str）、P0-9（`plt.legend` 双参形式直接 TypeError，非静默丢弃）、P0-10（plot 静默丢弃 alpha）、P0-13（plt.margins no-op）、P0-15（close(fig) 忽略参数，**且 get_fignums() 恒返回 []——比审计描述更严重，注册表完全未接通**）、set_aspect(数值) 抛 TypeError。**修正：P0-4——`ax.xaxis`/`ax.yaxis` 属性实际存在**（Rust Axis pyclass，含 set/get_major_locator、set/get_major_formatter、set_minor_locator、grid），详见下方划线标注。另实证发现审计未覆盖的缺失：Axes 级 get_patch/get_spines/get_facecolor/add_line/get_children/savefig/margins 等（已补入 2.2/2.3 相关行）；顶层 `rsplotlib.violinplot/hexbin/contour/contourf` 亦不存在（core/api 定义了但未进 `__all__`）。

## 落地状态更新（2026-12-05，审计后实施）

Quick Win 与决策项 D1-D5 已全部落地；P0 关闭 7 项（其中 P0-8 为部分实现，其余未支持参数改为显式告警）。测试套件 11 → **80 项**（testing/，CI main 分支构建 wheel 后自动运行）；debug/ 17 个脚本分诊，3 个迁移为正式回归。性能基线与脚手架见 `benchmarks/`。提交链见 dev 分支 git log。

### 已关闭项

| 审计项 | 落地内容 | 提交 |
|---|---|---|
| P0-1/P0-2 顶层 hlines/vlines 必 TypeError、plot 不支持 fmt（双轨分叉） | core/api.py 顶层导出重绑定到 pyplot 实现，约 20 处分叉一次性消除（双轨统一） | 1c02055 |
| P0-5 color_to_rgba 缺失、colorConverter 静默黑回退 | Rust `color_to_rgba` 严格解析导出（未知色 ValueError）+ colors.py to_rgba/to_rgb/to_hex/is_color_like 全套接线 | 6b466e5 |
| P0-6 get_cmap 返回 str、ScalarMappable.to_rgba 恒黑 | Colormap 对象（\_\_call\_\_/.colors/.resampled）+ get_cmap 返回对象（未知名 UserWarning 回退 viridis）+ to_rgba 接线 colormap | 3005b38 |
| P0-8 savefig 参数差距（部分实现） | facecolor（仅本次保存临时覆盖）/bbox_inches='tight' 落地；pad_inches/edgecolor/orientation/transparent 与未知参数显式告警不再静默丢弃；**附带修复 Figure facecolor 渲染未接线（set_facecolor 静默 no-op，画布背景硬编码 WHITE）** | 1afe7d6 |
| P0-9 plt.legend 双参形式 TypeError | legend 支持 handles/labels 位置与关键字形式；**附带修复 Axes 级 handles 路径既有越界 bug**（位置 17 参 vs Rust 16 参签名必 TypeError） | 1c02055 |
| P0-13 margins no-op 空壳 | Axes xmargin/ymargin 字段 + `margins(x, y)`（pyclass 与模块级双入口）；负值向内收缩、显式 set_xlim/set_ylim 优先；默认保持既有外观 x=5%/y=10%（视觉零变化） | eb2fa27 |
| Quick Win 2/3/4/12 | legend 双参 / 双轨统一 / plt.polar 入口 / add_patch 未知类型显式报错 | 1c02055 |
| Quick Win 6/7/8/9/10 | ticker 三类（PercentFormatter/EngFormatter/SymmetricalLogLocator）、Path 常量+get_extents/interpolated/to_polygons、rcParams 扩表 18 键+未知键 KeyError+find/reset、date2num+8 个日期定位器、Colormap 对象 | 3005b38 |
| D1/D2/D3/D5 + set_aspect | 画布 6.4×4.8、scatter 默认 s=36、默认字号 10、set_aspect 数值签名、13 个分类 colormap（tab10/tab20*/Set*/Paired/Pastel*/Dark2/Accent/okabe_ito） | 1d1aaaf |
| D4 | PYPI.md 撤下未实现的 scikit-rf 集成宣称 | 1c02055 |
| 性能（方向三） | scatter 快分支优化：100k 点逐点着色 115ms→4.6ms（**25×**）；benchmarks/ 脚手架（11 工作负载）+ 首次基线与评估 | 1df5d39、e00a869 |

### 实证修正（审计口误）

- `SingleIntervalTicker`/`SingleIntervalLocator`/`LogTicker` 经与 matplotlib-main 核对**并不存在**于 mpl.ticker（系任务点名、子代理未独立核实）；已从 2.3 清单移除，未实现。
- P0-4 修正见头部实证校验注：`ax.xaxis`/`ax.yaxis` 属性实际存在。

### 新发现（实施过程中暴露，尚未处理）

1. ~~Axes.facecolor 渲染未接线~~ **误报修正（2026-12-05，#20）**：精确复查 + 像素探针证实 axes 区域背景填充**一直已接线**（axes.rs render 的 fill_bg 分支：`parse_color(&self.facecolor)` → `plotting_area().fill()`，规则完整：主轴填充 / twin 不填充避免覆盖主轴 / `axis_off` 透明）——原判断源自宽 grep 在 30 条上限截断、未见消费点（axes.rs:4031），不成立。真实偏差已修复：Axes 默认 facecolor `"#FEFEFE"` → mpl rcsetup 的 `"white"`（rcsetup axes.facecolor default）。**教训：capped grep 结果不构成不存在性证据，关键结论须像素级/运行时探针复核。**
2. ~~y 轴默认边距 0.10 不对称~~ **已解决（#18，2026-12-05 用户决策：与 matplotlib 源码一致）**：y 边距默认对齐 mpl 0.05（rcParams axes.xmargin/ymargin）；margins 语义同步完整对齐（getter 模式返回 (x,y) / 单位置参数双轴 / 位置+关键字混用 TypeError / `> -0.5` 校验 ValueError）。
3. ~~get_fignums() 恒返回 []~~ **已解决（#21，2026-12-05）**：Rust `FIGURE_REGISTRY` 注册表接通——单一事实来源，覆盖全部创建路径（figure()/subplots()/模块函数惰性创建）；`close(fig/'all'/编号)` 全形态分发（对象身份/编号匹配、关闭当前图时清当前态）；`figure(num)` get-or-create + 激活；`fig.number` 属性（#[pyo3(get)]，mpl 语义）。Python 侧半接通的 _FIGURES 已移除，conftest 清场循环降级为防御兜底。
4. ~~hist 字符串 bins 崩溃~~ **已解决（#19，2026-12-05）**：'auto'/'sturges'/'fd'/'scott' 经 `_hist_string_bins` 纯函数按 numpy.histogram_bin_edges 对齐公式计算箱边界；其余 numpy 策略（doane/rice/sqrt/stone）显式 ValueError——不静默错误分箱。
5. **savefig transparent 位图格式需 RGBA 渲染管线**（#22 评估，2026-12-05）：渲染缓冲为 3 字节 RGB（`RgbBufferBackend`/`BitMapBackend<RGBPixel>`，热路径按 stride×3 直接 blit、八叉树量化器、png/jpeg 编码器均建于其上）——transparent 需全链路 4 字节化 + PNG Rgba8/tRNS，属阶段 3 工程。已对齐：SVG 输出 transparent（SVG 本无背景矩形、天然透明，与 mpl 一致）；orientation（mpl 仅对 PostScript 打印生效——backend_bases.py 原文，栅格输出静默接受，对齐不告警）。

### 剩余大项（阶段 2/3 路线图，详见下文各节）

Text 句柄对象模型（P0-3）、数据 Patch 渲染通道（P0-12）、symlog 轴尺度（P0-14）、Axes.facecolor 接线、savefig orientation/transparent/pad_inches 完整实现、colorbar API、Annotation 对象化、get_fignums 注册表、hist bins 字符串语义等。

## 0. 总体判断

差距按危害分四类（严重度降序）：

1. **静默错误 / no-op 空壳**（最危险——不报错但产生错误结果或无声失效）：约 15 处
2. **结构性对象模型缺失**（标准 matplotlib OO 代码直接 AttributeError）：Text 句柄、`ax.xaxis`/`ax.yaxis` 属性、Annotation、Axis API 残缺
3. **参数贫瘠 / 签名不兼容**：约 20 处（bar/pie/boxplot/errorbar/legend/colorbar/figure/subplots…）
4. **确认损坏**：顶层 `hlines`/`vlines` 必 TypeError；`core/api` ↔ `pyplot` 双轨分叉约 20 处

量化汇总：确认缺失类 ≥30（Patch 族 8、Colormap 族 3、Norm 族 5、Collection 族 5、日期定位/格式化 12+）；缺失模块级函数约 25 个；空壳 ≥5 处（`get_cmap`、`ScalarMappable.to_rgba`、`colorConverter`、`Style.use_`、`margins`/`box`/`autoscale`）；Rust 层已有但未暴露的能力 ≥3 项（`parse_color` 颜色解析、`colormap_hex` 查表、Axis pyclass）。

**好消息**：核心绘图/标注/刻度渲染链路（Rust）质量较高；Locator/Formatter 反射接入真实可用（src/figure/axes_mesh.rs:178-207 渲染时反射调用 Python 对象的 `tick_values`/`format_ticks`），意味着大量 ticker 类可以纯 Python 补齐、无需动 Rust。

## 1. P0 清单（破坏标准 matplotlib 代码，或静默产生错误结果）

| # | 问题 | 位置 | 影响 | 修法 | 改动面 |
|---|---|---|---|---|---|
| P0-1 | 顶层 `rsplotlib.hlines/vlines` 传 6 个位置参数，Rust 签名只有 4 参 → 必 TypeError | core/api.py:440-465 ↔ src/utils/pyfuncs.rs:885-901 | 顶层调用即崩溃 | 双轨统一（见 P0-2） | Python |
| P0-2 | `core/api.py` 与 `pyplot.py` 双轨分叉约 20 处：plot 无 fmt 位置参、scatter 默认 s=20 vs pyplot 100 互相矛盾、imshow 默认 cmap gray vs viridis… | core/api.py 全文件 vs pyplot.py | `rsplotlib.plot(x,y,'ro')` 崩溃；行为取决于导入路径 | `__init__` 直接从 pyplot re-export，或 core/api 函数体转发 pyplot | Python |
| P0-3 | `ax.text()` 返回 None；text.py 的 Text 类是死代码（仅 3 方法、未接入） | src/figure/axes.rs:2380；python/rsplotlib/text.py:1-18 | `t=ax.text(); t.set_fontsize()` → AttributeError；文本无法后处理 | Rust 返回 Text 句柄（存元素索引），text.py 实现 ≥15 个常用 setter | Rust+Python |
| ~~P0-4~~ | **实证修正（2026-12-05）**：`ax.xaxis`/`ax.yaxis` 属性**存在**（Rust Axis pyclass 直接暴露为属性，含 set/get_major_locator、set/get_major_formatter、set_minor_locator、grid 共 7 个成员）；真实差距是 Axis 方法覆盖度——缺约 25 个方法（set_minor_formatter/set_ticklabels/set_tick_params/set_label_text 等，见 2.3，维持 P1） | src/figure/axis.rs:34-207 | `ax.xaxis.set_major_locator(...)` 等 OO 代码**可用**（已实证） | 按 2.3 补齐 Axis 方法族 | Rust |
| P0-5 | `colorConverter.to_rgba_array` 只识别 9 个颜色名 + tuple，其余（含 `'#ff0000'`、`'0.5'`）一律静默返回黑色 | colors.py:150-183 | 静默错色：图能出但颜色全错 | 包装 Rust `parse_color`/`parse_hex`（colors.rs:29-216，含 140 CSS 色）导出 `#[pyfunction] color_to_rgba` | Rust 小改 + Python |
| P0-6 | `cm.ScalarMappable.to_rgba` 恒返黑色；`plt.get_cmap` 原样返回字符串 | cm.py:12-15；pyplot.py:2907-2909 | colormap 生态整体不可用 | 用已导出的 `colormap_hex`（pyfuncs.rs:316-351）实现 Colormap 对象（`.colors`/`.resampled(N)`/`__call__`），`get_cmap` 返回对象 | Python 为主 |
| P0-7 | `style.use()` 空壳：Rust 只记名字，不改任何渲染参数；README 宣称 style 接口 | src/utils/style.rs:35-37；utils/style.py:86-93 | 样式切换零效果 | 为 10 个宣称样式建 rcParams 覆盖表并接入渲染端 | Rust+Python |
| P0-8 | `savefig` 忽略 `bbox_inches='tight'`/`format`/`transparent`/`pad_inches`（只认 dpi） | pyplot.py:2697；src/figure/figure.rs:382 | 最常用的保存参数静默丢弃 | Rust savefig 扩签名；`bbox_inches='tight'` 先映射到已有 tight_layout+保存 | Rust+Python |
| P0-9 | `plt.legend(handles, labels)` 双参形式被丢弃（ax.legend 补丁已支持，模块级不支持） | pyplot.py:2002 vs 3411 | 模块级 legend 静默画错 | 把 ax.legend 补丁逻辑上提到模块级 | Python（quick win） |
| P0-10 | `plot` 静默丢弃 `alpha`/`drawstyle`/`scalex`/`scaley` | pyplot.py:3226；Rust 签名 axes.rs:1214 无此参数 | `alpha=0.5` 无声无效 | alpha 折入 RGBA 颜色（已有 `_rgba_to_hex`）；不支持的 kwarg 应抛 TypeError 而非静默 | Python+Rust |
| P0-11 | `add_patch` 只识别 FancyArrowPatch，其他类型静默丢弃（无 else 分支） | pyplot.py:3772-3879 | Rectangle/Polygon 等补丁无声消失 | 未知类型 raise；先落地补丁类族（P0-12） | Python |
| P0-12 | 数据 Patch 类族全缺：Rectangle/Circle/Ellipse/Polygon/Wedge/FancyBboxPatch/PathPatch（patches.py 仅 54 行，只有 FancyArrowPatch） | patches.py:1-54 | 所有 `ax.add_patch(Rectangle(...))` 代码失败 | 补丁类实现为参数容器 + get_path()，渲染复用 Rust 多边形/填充通道 | Python+Rust |
| P0-13 | `margins`/`box`/`autoscale`/`autoscale_view` 均为静默 no-op | pyfuncs.rs:1484,1489；pyplot.py:3542-3545,3729-3736 | 边距控制完全无效且不报错 | Axes 存 margin 字段并纳入 bounds 计算，或抛 NotImplementedError | Rust+Python |
| P0-14 | `xscale('symlog'/'logit')` 文档承诺支持，src/ 全库零实现，静默按线性渲染 | core/api.py:778 | 文档与实现不符，数据静默失真 | 实现 log 分支或撤下文档承诺 | Rust+Python |
| P0-15 | `close(fig)` 忽略参数恒关当前图；`_FIGURES` 注册表与 Rust 状态不同步（get_fignums 可能返回已关图号） | pyplot.py:2775；pyfuncs.rs:952 | 图管理状态错乱 | close 按 num/Figure/'all' 分派；figure/close/clf 三处统一读写 _FIGURES+CURRENT_FIGURE | Python |
| P0-16 | PYPI.md 宣称 "scikit-rf Integration: Full support"，全库无任何实现 | PYPI.md:8,42-57 | 宣称失实 | 补最小 skrf 适配层，或撤下宣称 | 文档/Python |

## 2. P1 清单（常用功能差距）

### 2.1 pyplot / figure 层

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| `bar`/`barh` 参数贫瘠：缺 bottom/edgecolor/align/tick_label/error_kw/log/hatch/orientation/逐柱颜色数组 | pyplot.py:1218,1245；Rust axes.rs:1353 同 5 参 | pyplot.py:3133-3162 | Rust 需真实现 |
| `pie`：缺 wedgeprops/center/radius/labeldistance/pctdistance/frame/shadow/normalize；autopct 不支持 callable；返回 None（mpl 返回 (texts, wedges, autotexts)） | pyplot.py:1373；axes.rs:2592 | pyplot.py:3972 | |
| `boxplot`：缺 notch/sym/patch_artist/meanline/showfliers/positions；返回 None（mpl 返回 dict of lines/dicts） | pyplot.py:1399；axes.rs:803 | pyplot.py:3206 | |
| `errorbar`：缺 ecolor/elinelinewidth/capthick/ebarfmt 等；默认 fmt='o' vs mpl fmt=None | pyplot.py:1460；pyfuncs.rs:463 | pyplot.py:3421 | |
| `hist`：字符串 bins（'auto'/'stone'）→ `int('auto')` 崩溃；不支持显式 bin 边界序列 | pyplot.py:1268；pyfuncs.rs:369 | pyplot.py:3642 | |
| `hist2d`/`quiver`/`fill`/`pcolor` 模块级缺失 | 全库无 | pyplot.py:3712/4102/3495/3885 | Rust 无对应引擎 |
| `polar` 入口缺失——**Rust 已有 polar 投影与渲染**，`subplots(subplot_kw={'projection':'polar'})` 可用，仅未暴露 `plt.polar` | pyplot.py:2339 docstring 亦宣称 | pyplot.py:2839 | quick win |
| 模块级 `pcolormesh`/`contour`/`contourf` 缺失；ax 版把 Z **近似成 imshow**，无坐标网格/levels 语义 | pyplot.py:3343-3368 | pyplot.py:3915/3337/3348 | 近似路径应 warn 或抛错 |
| `figure(num,...)`：缺 facecolor/frameon/tight_layout/sharex/sharey 等；num 复用已存在图时**不设为当前图**（后续 plot 画到旧图）；num 不支持 str | pyplot.py:2651；pyfuncs.rs:1324 | pyplot.py:904 | 状态 bug |
| `subplots`：sharex/sharey/num/facecolor/constrained_layout 被 **kwargs 静默吞掉 | pyplot.py:2332-2377 | pyplot.py:1730 | 至少应显式抛 NotImplementedError |
| `colorbar`：返回 None（mpl 返回 Colorbar）；cax 忽略；format 不接受 Formatter 实例；**Rust `enable_colorbar_ex` 已存在** | pyplot.py:2890；axes.rs:1952 | pyplot.py:2674 | |
| `tight_layout` 无 rect/pad/h_pad/w_pad | pyfuncs.rs:974 无参 | pyplot.py:2969 | |
| 色图快捷函数 `jet()/autumn()/gray()...` 全缺 | 无 | pyplot.py:4637-4838 | colormap.rs 有色图数据 |
| `text`（模块级）无 fontdict；`stem` 无 basefmt；`step` 缺 fmt 形式；`stackplot` 无 baseline/data | pyplot.py:1654 等 | pyplot.py:4398/4263/4287/4249 | |

### 2.2 Axes 方法

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| `set_title` 缺 fontdict、y= | axes.rs:2067 | _axes.py:139 | |
| `grid` 缺 which='minor' | axes.rs:2289 | _base.py:3405 | |
| `set_xlim/set_ylim` 的 auto/emit 参数被忽略（`let _ = (emit, auto)`） | axes.rs:2325 | _base.py:3855/4104 | |
| `twinx/twiny` 仅复制 xlim，非真共享轴；缺 axes_class/delta_zorder | axes.rs:3198/3210 | _base.py:4795/4849 | |
| `xticks/yticks` 缺 minor= 参数 | axes.rs:3114-3166 | 委托 xaxis | |
| `set_xticklabels` 须先 set_xticks（mpl 无此顺序要求）；kwargs 被 Python 层吞掉 | axes.rs:3187；pyplot.py:3501 | axis.py:2257 | |
| `annotate` 无 connectionstyle 曲线箭头（parse_arrowprops 明确忽略逗号后参数）；返回 None 非 Annotation | axes.rs:2891,461-522 | _axes.py:733 | |
| `set_aspect` 仅接受 &str，**数值 `ax.set_aspect(1.0)` 抛 TypeError**——Rust parse_aspect 已支持数值串，仅签名限死 | axes.rs:3405 | _base.py:1648 | quick win：放宽签名为 PyAny |
| `axis()` 缺 'tight'/'scaled' | axes.rs:2266（off/on）+ pyplot.py:3516（equal/序列） | _base.py:2086 | |
| `get_position/set_position/reset_position` 缺失 | 仅 fig 级 subplots_adjust（axes.rs:3479） | _base.py:1152/1176/1229 | |
| 批量缺失：sharex/sharey、inset_axes、get_window_extent/get_tightbbox、get_children/get_texts/get_images/get_collections/get_patches/get_tables、add_line、set_zorder、label_outer | 无 | _base.py 多处 | get_window_extent 类需渲染期度量，Rust 无对外 bbox API |
| `axhline/axvline` 缺 xmin/xmax/ymin/ymax；`hlines/vlines` Python 补丁**接受但静默丢弃**这些参数 | axes.rs:2495/2516；pyplot.py:3268-3274 | _axes.py:749/832/1117/1209 | 至少应透传或抛错 |
| `tick_params` 缺 direction/length/width/pad/size/colors/reset；which='minor' 被忽略（源码注释自认"当前只支持主刻度"） | axes.rs:3275,3299 | _base.py:3566 | minor 渲染开关已有（axes.rs:3391） |
| `legend` 缺 bbox_to_anchor/mode/alignment/prop/fancybox/markerscale/scatterpoints；无 get_legend() | axes.rs:2099 | _axes.py:235 | Rust legend 渲染（axes_legend.rs）扩展参数未知 |
| `axline` 不支持 slope= 关键字（要求两点） | axes.rs:3089；pyfuncs.rs:1542 | _axes.py:923 | |
| `cla` 缺别名 clear()；`set_xlabel/ylabel` 缺 fontdict/labelpad/rotation/wrap，且**无 get_xlabel/get_ylabel** | axes.rs:3254,2095 | _base.py:1483/3677/3945 | labelpad 在 title 已有先例（title_pad） |

### 2.3 Axis 对象、Text、Ticker、日期

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| Axis pyclass 仅 11 个方法；缺约 25 个常用：set_ticklabels/set_minor_formatter/set_tick_params/set_label_text/set_units/set_converter/get_ticklabels/get_majorticklocs/get/set_view_interval/set_pad/get_scale、locator/formatter property | axis.rs:34-207 | axis.py:1072/1654/1751/2055/2082/2106/2160/2257/287/334/549/560/831/1252 | |
| **无 minor formatter 通道**（minor 刻度标签无法定制）；major formatter 通道真实可用（渲染时反射调用 Python `format_ticks`） | axes.rs:873-880,4295-4307 | axis.py:2160 | |
| Text 对象模型缺失（依赖 P0-3）；Annotation 类完全不存在 | text.py:1-18 为死代码 | text.py:179（Text ~90 方法）、:1910 | |
| `ax.text` 第 3 参名为 `text`，关键字 `s=` 调用失败；缺 fontdict/alpha/style/variant/linespacing | axes.rs:2380 | _axes.py:654 | |
| ScalarFormatter 无 set_powerlimits/useOffset/get_offset（不支持 offset text "1e³"，仅 `__call__`） | ticker.rs:350 | ticker.py:457 | |
| MaxNLocator 仅 (nbins=10, integer=False)；mpl 为 nbins='auto'/steps/prune/symmetric/monotonicity/min_n_ticks | ticks/ticker.py:60；ticker.rs:74 | ticker.py:2134 | |
| LogLocator 缺 subs 参数 | ticks/ticker.py:136 | ticker.py:2439 | |
| Locator `__call__` 恒返回 []；缺 set_bounds/tick_locs 协议 | ticks/ticker.py:26-27 | ticker.py:1734 | |
| 缺失类：~~SingleIntervalTicker/SingleIntervalLocator、LogTicker~~（**实证修正 2026-12-05：mpl.ticker 中不存在这三个类，系任务口误，移出清单**）、LogFormatter 族（基类/Exponent/Mathtext/Logit）、Fixed/MultipleFrequencyLocator、IndexLocator/IndexFormatter、Ticker 基类；**批次 2 已实现（2026-12-05）：PercentFormatter、EngFormatter、SymmetricalLogLocator**（纯 Python，反射协议） | ticks/ticker.py 与 src/ticks/ticker.rs 双侧均无 | ticker.py:1617/1404/2676（已实现三类）；Log 族等仍缺 | 渲染端 `format_ticks` 反射已支持任意 Python 对象（axes_mesh.rs:178-207），无需动 Rust |
| ~~日期定位器全缺~~ **批次 2 已实现（2026-12-05）：date2num + DateLocator 基类 + Year/Month/Weekday/Day/Hour/Minute/Second/AutoDateLocator（纯 Python）**；仍缺：MicrosecondLocator、rrule/rruleLocator、datestr2num、DateConverter | dates.py | dates.py:1064-1657、:403/377 | tick 计算为纯算术，Python 实现 ✓ |
| ConciseDateFormatter 的 tz/formats/zero_formats/offset_formats/show_offset 全部接受但不生效，`__call__` 恒 '%b %d'；num2date 返回 naive（mpl 返回 UTC-aware）；DateConverter 缺失 | dates.py:28-30,81-82,17 | dates.py:824/565/595/1728 | |

### 2.4 patches / colors / cm / collections / path

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| FancyArrowPatch 缺 arrowheads/mutation_aspect/label 及 set_* 全套；ConnectionStyle.Angle3/Arc3/Angle/Bar 均为同一空类占位 | patches.py:50-54 | patches.py:4282 | 连接曲线由 Python 二次贝塞尔 21 点模拟（pyplot.py:3830-3834） |
| connectionstyle 字符串 'arc3,rad=0.3' 无解析：get_connectionstyle() 返回原始入参，对字符串调用会 TypeError | pyplot.py:3820-3822 | patches.py parse_connectionstyle | |
| to_rgba/to_rgb/to_hex/to_rgba_array/is_color_like 全缺 | colors.py:1-186 | colors.py:314/554/563/446 | Rust `parse_color`/`parse_hex` 已有（colors.rs:29-216，140 CSS 色）未暴露 → 见 P0-5 |
| Colormap/ListedColormap/LinearSegmentedColormap 类缺失；register_cmap/unregister_cmap 缺失 | colors.py；cm.py:12-15 | colors.py:713/1087/1299；cm.py:66 | 已导出的 `colormap_hex`（pyfuncs.rs:316-351）可支撑对象语义 |
| named colormap ~50 个：**缺 tab10/tab20(b/c)、Set1/2/3、Paired、Pastel1/2、Dark2、Accent**——matplotlib 默认属性循环即 tab10；未知名**静默回退 viridis**（mpl 至少告警） | colormap.rs:497-557 | _cm_listed.py（250+） | 纯数据移植；回退应改 UserWarning |
| SymLogNorm/PowerNorm/BoundaryNorm/NoNorm/TwoSlopeNorm 缺失；Normalize.__call__ 返回 list 非 ndarray（无 .mask/autoscale 协议） | colors.py:1-186 | colors.py:3055/3121/3209/3339/2628/2405 | 纯 Python 可补 |
| PathCollection 仅纯容器（无 draw/set_offsets/set_sizes）；LineCollection 的 set_cmap/set_clim 只写字段不参与渲染 | collections.py:1-30 | collections.py:1134/1716 | |
| `add_collection` 用 Python for 循环逐段 plot——**违背项目"零 Python 循环"设计目标** | pyplot.py:3718-3725 | — | 应仿 scatter_multi（pyfuncs.rs:290）加 Rust 批量入口 |
| Path 仅 3 行容器：缺 MOVETO/LINETO/CURVE3/CURVE4/CLOSEPOLY/STOP/PATH_CODES 常量；缺 transformed/interpolated/to_polygons/get_extents/circle/unit_rectangle/make_compound_path/contains_point；codes 不校验 | path.py:1-3 | path.py:24 | 常量与几何方法可先纯 Python |

### 2.5 gridspec / rcParams / style / 字体

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| GridSpecFromSubplotSpec 忽略传入 spec 的几何（仅透传 kwargs）→ **嵌套网格定位会错**；Rust `gridspec_from_subplotspec` 签名收了参数但 Python 侧未传 | layout/gridspec.py:131-160 | gridspec.py | Rust gridspec.rs:235-260 已有能力 |
| SubplotSpec._from_rust 把 gridspec 置 None，`spec.gridspec` 链断 | layout/gridspec.py:115 | gridspec.py SubplotSpec | |
| GridSpec.get_subplot_params 返回原始 kwargs（未解析 None→rcParams 默认）；Rust 实现被绕过 | layout/gridspec.py:56-65 | gridspec.py:190 SubplotParams | Rust gridspec.rs:90-102 已有能力 |
| gridspec_kw 仅识别 width_ratios/height_ratios/wspace/hspace；left/right/bottom/top 不生效 | pyplot.py:2355-2377 | figure.py subplots | |
| rcParams 仅 5 键 vs mpl 数百；**未知键 `__getitem__` 返回 None 而非 KeyError**（掩盖拼写错误）；rc_params/rc_params_from_file/validate/find/find_all/reset/copy/rc_context 缺 | _rcparams.py:11-21,38-42 | __init__.py:854、RCPARAMS_DEFAULT | 应扩常用键默认表（lines/axes/figure/xtick/ytick/font） |
| style.available 是方法非 list 属性（`'seaborn' in plt.style.available` 恒 False/TypeError）；style.use 不接受样式名列表；仅 10 个样式名硬编码；无 .mplstyle 用户样式支持 | style.py:11-22,42-44 | style/core.py available() | |
| font_manager 接口全缺（findfont/FontProperties/fontManager/get_font_names）；Rust `resolve_font_path` 已有等价能力（系统字体索引 + 磁盘缓存），`register_sans_serif_font` 已导出 | 无 font_manager 模块；font_resolver.rs:497-525；pyfuncs.rs:33 | font_manager.py:695/1411/1801 | 薄包装即可映射 |
| 中文回退可行但仅限 sans-serif 槽位；serif/monospace 槽位与 `font.family='serif'` 切换无用户接口（Rust font_stack 已支持多 family 注册） | _rcparams.py:62-93；lib.rs:151-171 | font_manager 全家族链 | |
| **两套 _font_resolver 并存且行为不一致**：根目录纯 Python 版（固定 13 家族表、无系统扫描、register 单参）vs utils/ Rust 委托版（钩子双参）——解析结果可能不同 | _font_resolver.py:13-69,163 ↔ utils/_font_resolver.py；_rcparams.py:88 | — | 建议删根版、统一走 Rust 版 |

## 3. P2 摘要（边缘差距，不逐项展开）

- **状态管理/后端**：`pause`/`ion`/`ioff`/`switch_backend`/`waitforbuttonpress`/`connect`/`disconnect`/`draw_if_interactive`/`sca`/`delaxes` 等全缺（`pause`/`sca`/`delaxes` 可升 P1）；`isinteractive` 恒 False、`draw` 空操作；`xkcd` 上下文管理器缺失；`use()` 对未知后端静默通过
- **pylab**：仅 3 个符号（mpl 的 pylab 是 pyplot 全命名空间 + matlab 兼容层）；README 只承诺 `mpl.rcParams`，已兑现
- **Figure 门面**：缺 `set_size_inches`/`figsize` property/`dpi` property/`canvas`/`add_text`/`convert_xunits`；`subfigures`/SubplotSpec 作 subplot 参数未接通；`savefig` 返回 None
- **__init__**：docstring 指向不存在的 `rsplotlib.api`；`cm` 不在 `__all__`；`plt.colors`/`plt.colormaps()` 不存在
- **imshow**：`extent` 接受但忽略（README 已披露）；返回 Figure 而非 AxesImage
- **默认值**（见第 5 节决策项）：DEFAULT_FIGSIZE (12,9)、scatter s=100、text fontsize 13.2
- **gridspec**：SubplotParams/SubplotProperties 缺；`gs[key]` 负索引/-1 语义未验证
- **字体**：无按 rcParams 选择内置 DejaVuSans.ttf 的接口

## 4. Quick Win 清单（纯 Python 或极小改动，建议实施顺序）

| 序 | 事项 | 对应差距 | 改动面 |
|---|---|---|---|
| ~~1~~ | ~~`Axes.xaxis`/`yaxis` property~~ **实证：属性已存在**（修正审计误判）；本项改为 Axis 方法补齐（set_minor_formatter/set_ticklabels/set_tick_params 等，见 2.3） | P0-4→2.3 | Rust 小改 |
| 2 | `plt.legend(handles, labels)` 上提到模块级（ax.legend 补丁已支持） | P0-9 | 纯 Python |
| 3 | 双轨统一：core/api 转发 pyplot（或 __init__ 直接 re-export） | P0-1/2 | 纯 Python，消除 ~20 处分叉 |
| 4 | `plt.polar` 入口 → 已有 Rust render_polar | 2.1 | 纯 Python |
| 5 | `set_aspect` 签名放宽为 PyAny → 走已有 parse_aspect | 2.2 | Rust 1 行 + Python |
| 6 | ~~ticker 纯 Python 补齐：PercentFormatter/SingleIntervalTicker/LogTicker/SymmetricalLogLocator/EngFormatter~~ **已实现（批次 2）：PercentFormatter/EngFormatter/SymmetricalLogLocator**；SingleIntervalTicker/LogTicker 经核对 mpl 中不存在（口误，移出） | 2.3 | 纯 Python ✓ |
| 7 | Path 常量（MOVETO/LINETO/…）+ get_extents/interpolated/to_polygons | 2.4 | 纯 Python |
| 8 | rcParams 常用键扩表 + 未知键 KeyError + find/validate/reset | 2.5 | 纯 Python |
| 9 | 日期定位器纯 Python（Year/Month/Day/Hour/Minute/Second/Auto）+ date2num | 2.3 | 纯 Python |
| 10 | Colormap 对象包装已有 `colormap_hex`（get_cmap 返对象/.resampled/.colors/__call__） | P0-6 | 纯 Python |
| 11 | colormap 未知名回退改 UserWarning；补 tab10/tab20 数据表 | 2.4 | Rust 小改（数据表）+ Python |
| 12 | `add_patch` 未知类型 raise NotImplementedError（停止静默丢弃） | P0-11 前半 | 纯 Python |

**Rust 小改批次**（阶段 2）：`color_to_rgba` 导出（P0-5）· savefig 扩签名（P0-8）· margins/box 字段 + bounds 接入（P0-13）· LineCollection Rust 批量入口 · Axis 方法补齐 + minor formatter 通道（2.3）· hlines/vlines xmin/xmax 透传（2.2）· GridSpecFromSubplotSpec spec 几何透传（2.5）· bar/pie/boxplot/errorbar 扩参与返回句柄（2.1）

**大工程**（阶段 3）：Text 句柄对象模型 + Annotation（P0-3）· 数据 Patch 渲染通道（P0-12）· contour/pcolormesh 真引擎 · symlog/logit 标度（P0-14）· style.use_ 实实现（P0-7）

## 5. 需用户决策项

| # | 决策项 | 现状 | mpl 基准 | 影响 |
|---|---|---|---|---|
| D1 | DEFAULT_FIGSIZE | (12.0, 9.0)——figure.rs:14 注释声称"与 matplotlib 一致"**有误** | (6.4, 4.8) | 改后所有现有输出图尺寸/版式预期系统性变化 |
| D2 | scatter 默认点大小 | s=100（且 pyplot 与顶层 20 互相矛盾） | s=None → rcParams 20 | 默认点面积差约 3.5 倍 |
| D3 | text 默认 fontsize | 13.2（12×1.1，疑似 v0.3.5 有意为之） | 10.0（font.size） | 字号偏差 +32% |
| D4 | scikit-rf 宣称 | 全库零实现 | — | 补最小适配层或撤下 PYPI.md 宣称 |
| D5 | 分类 colormap 补齐 | ~50 个，缺 tab10 等 | 250+ | mpl 默认属性循环兼容所需，建议补（纯数据） |

## 6. 建议实施路线图

- **阶段 1 · 纯 Python Quick Wins**：按第 4 节表 1→12 实施——标准 OO 代码兼容性大幅提升、零 Rust 风险；每项配套 testing/ 回归测试
- **阶段 2 · Rust 小改**：color_to_rgba、savefig、margins、LineCollection 批量、Axis 补齐等，每项独立可构建可测
- **阶段 3 · 对象模型与引擎**：Text/Annotation 句柄、Patch 渲染通道、contour 引擎、symlog——大改动，先设计后实施
- **阶段 4 · 生态完善**：ticker/日期全类族、rcParams/style 实实现、font_manager 接口、双轨统一收尾
- 贯穿：每阶段前建性能基线（benchmarks/）；CI（main 分支 ci.yml）自动跑 testing/ 全量

---
*本报告由三个并行只读审计（接口层 / Axes+text+ticks / 支撑模块）汇总而成，单项结论均可按表中 file:line 回溯。审计对象版本：dev@f7651c9。*