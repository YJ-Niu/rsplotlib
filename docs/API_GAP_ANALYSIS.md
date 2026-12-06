# rsplotlib API 差距审计报告（对照 matplotlib）

> 审计日期：2026-12-05 · 方式：三个并行只读代码审计（接口层 / Axes+text+ticks / 支撑模块），关键结论均附 file:line 证据
> 参考实现：matplotlib-main（本地 `/Users/user/Desktop/rust_project/matplotlib-main`，源码在 `lib/matplotlib/`）
> 架构事实：`Figure`/`Axes` 是 Rust PyO3 类（src/lib.rs 注册，Axes 共 78 个 pymethods）；Python 层 `pyplot.py`（3888 行）通过导入期 monkey-patch 扩展 Rust 类（38 处赋值）；`core/api.py`（58 个函数）是旧版薄封装，与 pyplot 并存形成"双轨"
>
> **实证校验注（2026-12-05）**：P0 各项已在 dev@f7651c9 的构建产物（cp314 wheel + .venv）上逐一做运行时探针核对。确认：P0-3（`ax.text()` 返回 None）、P0-5（`_ColorConverter` 连 `to_rgba` 方法都没有，直接 AttributeError）、P0-6（`get_cmap` 返回 str）、P0-9（`plt.legend` 双参形式直接 TypeError，非静默丢弃）、P0-10（plot 静默丢弃 alpha）、P0-13（plt.margins no-op）、P0-15（close(fig) 忽略参数，**且 get_fignums() 恒返回 []——比审计描述更严重，注册表完全未接通**）、set_aspect(数值) 抛 TypeError。**修正：P0-4——`ax.xaxis`/`ax.yaxis` 属性实际存在**（Rust Axis pyclass，含 set/get_major_locator、set/get_major_formatter、set_minor_locator、grid），详见下方划线标注。另实证发现审计未覆盖的缺失：Axes 级 get_patch/get_spines/get_facecolor/add_line/get_children/savefig/margins 等（已补入 2.2/2.3 相关行）；顶层 `rsplotlib.violinplot/hexbin/contour/contourf` 亦不存在（core/api 定义了但未进 `__all__`）。

## 落地状态更新（2026-12-05，审计后实施）

Quick Win 与决策项 D1-D5 已全部落地；**P0 关闭 13 项——P0-7 style.use 已实实现（最后未关闭 P0；其中 P0-8 为部分实现，架构受限项见各行与「新发现」）**。测试套件 11 → **399 项**（testing/，CI main 分支构建 wheel 后自动运行；第二批 +76 项：semilogx 族 16 / hlines-vlines 线段 15 / axline 8 / cla-clear+标签 7 / style.use 30；第三批 +38 项：Axis OO 方法补齐 38；第四批 +33 项：bar/errorbar 扩参与 BarHandle 句柄 33；第五批 +29 项：pie 扩参与三元组句柄 29；第六批 +20 项：boxplot 扩参与 dict 句柄 20；第七批 +13 项：colorbar 句柄对象化 13；第八批 +16 项：Annotation 句柄对象化 16；第九批 +15 项：LineCollection Rust 批量入口 15；第十批 +22 项：快速收益包（axhline fraction/set_title fontdict·y/grid which）22）；debug/ 17 个脚本分诊，3 个迁移为正式回归。性能基线与脚手架见 `benchmarks/`。提交链见 dev branch git log（#18-#27 与第二批已提交 a6514a4 → 397f35d docs → bad5bae 合并 origin/main 并推送；第三批已提交 beb138a；第四批已提交 47dbbc9；第五批已提交 af38a4b；第六批已提交 a262def；第七批已提交 e9176f3；第八批已提交 46a22fb；第九批已提交 d604c24；第十批 quickwin 待提交）。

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
| P0-3 ax.text/plt.text 恒返回 None（OO 代码 `t.set_*` 直接 AttributeError） | Rust `Text` pyclass 句柄（Line2D 同款 parent+index）：text/fontsize/color/family/ha/va/position/rotation 的 get/set、mpl 别名（set_horizontalalignment 等）、remove() 失效安全；text.py 死存根 → 重导出；plt.text 默认 fontsize 12→10 对齐 mpl font.size。子集缺口补齐（#27）：set_visible/get_visible（Text+Line2D——元素加 visible 字段，渲染三站点跳过：Cartesian Text pass/polar arm/Line 主循环预检；仅影响渲染，范围/图例不变）+ set_bbox（parse_bbox_props helper 与 text() 创建路径共用；None=移除背景框，比 mpl 宽松）。set_fontweight/set_fontstyle 未实现——字体基础设施限制（全链路仅注册 FontStyle::Normal，plotters 无合成 bold/italic），诚实文档化。同批含 #18-#27 | a6514a4（原用户指示暂缓） |
| P0-12 数据 Patch 渲染通道（add_patch 仅支持 FancyArrowPatch，Rectangle/Circle 等数据补丁恒 NotImplementedError） | `PlotElement::Patch` 通用填充/描边多边形：plotters Polygon 填充 + 逐边描边 + 对数轴变换 + 顶点参与 autoscale；patches.py 新增 Rectangle/Circle/Ellipse/Polygon（mpl 构造签名；样式语义对齐：color 同设填充与描边 / 'auto' 默认循环色填充 / 'none' 显式不填充 / fill=False / Circle·Ellipse 100 段 N 边形逼近）；add_patch 鸭型协议 `_patch_payload` 接线；子集限制（快照语义、hatch/PathPatch/zorder 未实现）记录于模块 docstring | a6514a4（原用户指示暂缓；#18-#24 同批） |
| P0-10 plot/Line alpha 静默丢弃（ax.plot 路径：Python 补丁以 unsupported_args 显式过滤；plt.plot 路径：Rust 签名缺参恒 TypeError——两条路径行为还不一致） | Line 元素加 alpha 字段（AA coverage × 线 alpha 同一次乘法合成，位图路径完整支持）；Axes.plot/pyfuncs.plot 签名加 alpha=1.0；Line2D.set_alpha/get_alpha（clamp [0,1]）；图例色块 alpha 槽传实际值（legend 元组末位 alpha 槽本已存在、此前恒传 1.0）；markevery 路径的 scatter 标记点同步 alpha；semilogx/semilogy/loglog 当时为固定子集签名传默认 1.0（第二批已改为全 kwargs 直通 plot，见下表）；SVG 输出忽略线 alpha（plotters SVG 无 stroke-opacity 通道） | a6514a4（原用户指示暂缓；#18-#25 同批） |
| P0-14 symlog 轴尺度（set_xscale('symlog') 仅存字符串、消费方全只认 "log" → symlog 静默按 linear 渲染——含 0/负值数据映射错误，静默错误类） | 新增 `figure/scale.rs`：AxisScale 枚举（Linear/Log/SymLog{base,linthresh,linscale}）单一事实来源——forward/inverse（mpl SymmetricalLogTransform 分段连续变换 scale.py:507-520 原文，0/负值天然可表示）+ format_tick_value 供 render/bounds/legend/刻度标签共用；xscale/yscale 字段 String→枚举、6 个消费函数签名 bool→AxisScale（render_elements/compute_bounds/compute_ticks/thin_x_ticks/draw_legend/Bar 基线）；set_xscale/set_yscale 加 linthresh/base/linscale kwargs + mpl 校验（默认 base=10/linthresh=2/linscale=1 scale.py:613；未知尺度→ValueError 此前静默）；get_xscale/get_yscale 补齐（mpl 标准 API 此前缺失）；plt.xscale/yscale kwargs 不再丢弃；symlog 柱保留 0 粘附基线（仅 log 禁用）。顺手修复：ylog=false 时 else 分支把 x 轴 log 格式覆盖回 linear 的 mesh 刻度标签缺陷（重构为逐轴独立 formatter）。子集限制：刻度 v1 = 变换空间 nice_ticks + inverse 标签（mpl 精确 SymmetricalLogLocator 数据空间算法为阶段 2）；asinh/logit 未实现 | a6514a4（原用户指示暂缓；#18-#26 同批） |
| semilogx/semilogy/loglog kwargs 静默丢弃 + 第 3 位置参数被当 label（mpl 视为 fmt）+ Rust 分叉固定子集签名不转发 plot（原列「剩余大项」） | pyplot 按 mpl axes/_axes.py 原文语义重写：xscale/yscale('log') + plot 全 kwargs 直通（fmt 字符串/alpha/markersize/多线不再丢弃）；scale kwargs 中 base 转发——**附带新发现：AxisScale::Log 原硬编码 log10、set_xscale('log', base=...) 被静默忽略**，现 Log{base} 参与数据变换（对齐 mpl LogTransform(base)：2/10 快路径 + 'The log base cannot be <= 0 or == 1' 校验，scale.py:323-341；base=2 vs base=10 输出字节级差异已回归）；linear/log 拒收 symlog 专属参数 → TypeError（此前静默）；subs/nonpositive 及轴后缀变体未支持 → 显式 TypeError（不静默丢弃）；Rust 模块级分叉函数删除（make_fig_ax! 会向已有 figure 追加多余 axes）、core/api 死代码定义删除（经 _rebind_to_pyplot 统一）；附带 pyo3 0.30 skip_from_py_object 弃用属性迁移（18 处移除，行为不变——该行为已成默认） | a6514a4（2026-12-05 第二批） |
| 2.2 axline 不支持 slope= 关键字（要求两点）+ 渲染为两点间有限段 | mpl Axes.axline 原文语义：axline(xy1, xy2=None, \*, slope=None)——xy2/slope 恰一其一（TypeError "Exactly one of 'xy2' and 'slope' must be given"，lines.py:1540-1543）；slope 仅线性尺度（非线性 → TypeError "'slope' cannot be used with non-linear scales"，校验顺序同 mpl：先前者再恰一）；datalim 仅贡献用户给定点（slope 形式只贡献 xy1）；**附带无限延伸修复**：渲染 Liang-Barsky 图表空间无限延伸后裁剪到绘图区（原两点有限段在数据范围宽于定义点时是偏差；两点形式在非线性尺度下仍 "on the screen" 为直线，与 mpl 一致）；pyplot 模块级签名同步（slope 仅关键字）；无限延伸回归用「同几何 → 同输出」字节对比（定义点比例取 2 的幂倍数 → 裁剪端点浮点位级一致） | a6514a4（2026-12-05 第二批） |
| 2.2 hlines/vlines Python 补丁接受 xmin/xmax(ymin/ymax) 但告警并忽略；axhline/axvline 缺 xmin/xmax/ymin/ymax | hlines/vlines 落地 mpl 线段语义：每个 y/x 一条从 xmin 到 xmax 的线段（数据坐标）；标量或序列（广播——长度须 len(y) 或 1，否则 ValueError numpy 语义）；未指定 → mpl 经典默认 0/1；端点参与 autoscale（mpl LineCollection datalim）；axhline/axvline 全幅参考线（axes-fraction 参数当时未接线——**第十批已接线**：xmin/xmax/ymin/ymax → x_frac/y_frac 渲染期解析）；mpl 复数规范名 colors/linestyles 同时接线（单数名兼容，并存时规范名优先）；**附带两根因修复**：① monkey-patch 层 Axes.hlines/vlines 转发与新 Rust 签名位置错位（color 串流入端点参数 → TypeError）改为全量转发 ② bounds 逐元素即时 [-1,1] 回退有顺序依赖污染（axhline 先行设 [-1,1] 后线段端点只能单侧扩展 → [-1,8]）——改延迟标志 + 循环后统一判定（数值不变；HSpan/VSpan 同机制） | a6514a4（2026-12-05 第二批） |
| 2.2 cla 缺 clear() 别名；无 get_xlabel/get_ylabel（set_xlabel/ylabel 的 fontdict/labelpad/rotation/wrap 仍余未接线） | clear() 别名（mpl _base.py:1483 clear/cla 互为别名，_subclass_uses_cla 分发）；get_xlabel/get_ylabel 返回标签字符串（mpl 返回 Text 对象——子集记录，get_title 同款模式）；**附带发现并修复 cla 重置范围窄于 mpl**：mpl __clear（:1341）重置 children/title/轴标签/scale（回 linear）/ticks/grid/spine/margins/显式 limits 全部回默认、stash 保留 patch 与轴可见性；旧 cla 仅清 elements+legend（title/xlabel/xlim/scale 跨 clear 残留——意外行为）；现镜像 Axes::new 默认值（单一事实来源，新增字段自动覆盖），保留结构性链接（self_py Python 对象链接 / twin_axes / projection / facecolor）；**轴 off 状态是分布式的**（_axis_off 设 axis_off + spine/刻度标签/grid 隐藏）→ 重置后 _axis_off() 整份重施（实证：仅保标志会恢复 spine/刻度标签，off+clear 与 on 渲染字节相同——白底白canvas 使背景差异不可见） | a6514a4（2026-12-05 第二批） |
| P0-7 style.use() 空壳（Rust Style.use_ 只记名字不改任何渲染参数——最后未关闭 P0） | 实实现（mpl style.use 子集兼容）：新增 `utils/stylelib.py`（10 个 mplstyle 移植 → 可消费键子集；STYLELIB ⊆ rcParams 表不变量测试守卫）+ Rust **样式 override 注册表**（style.rs 静态表 set/clear/get_style_overrides + str/f64/bool/color_list/pair 访问器——Python 推入字符串化值、渲染路径读取无 GIL 依赖）+ 双写应用（rcParams.update + 注册表合并——mpl 累积语义「样式未定义的键保持」）+ 消费点接线：**Axes::new 种子**（facecolor/edgecolor→spine 色/linewidth→spine 宽/grid×4/margins×2/labelcolor→xlabel·ylabel 色/tickcolor×4（mpl 单色→marks·labels 分字段）/titlecolor←text.color 回退）、**Figure::new + pyfuncs figure·subplots 解析**（显式参数 > override > mpl 默认）、**colors default_color(_str) prop_cycle 循环**、plot linewidth / text fontsize·color 默认；**Python 侧消费**：imshow/imsave/pcolormesh/contourf/scatter（_normalize_scatter 单汇点覆盖模块+OO 双路径）/get_cmap(None) → rcParams['image.cmap']（mpl colorizer.py:855 _val_or_rc 实证）、plt.text color None 透传；rcParams 扩表 11 键；style.py 重写（use：str/dict/list + 未知名→OSError mpl 文案 + 'default' 恢复（rcParams.reset+清注册表）+ 'fast' 无接线键→UserWarning + context 完整恢复 rcParams/注册表/名）。子集诚实文档化（STYLELIB 逐样式注释）：patch.*（'auto' 语义不同）/刻度·标题字号（rsplotlib 自有缩放机制，font.size 仅影响 text()）/axisbelow（网格恒在数据下=mpl 默认）/legend.* 等未接线。此前担心的「暗背景+黑刻度」半接线破坏未发生：dark_background 的 tick/label 色全在接线键集内（逐样式渲染验证 8/8 有可见差异） | a6514a4（2026-12-05 第二批） |
| 2.3/P0-4 Axis 方法覆盖度差距（缺约 25 个——ax.xaxis OO 刻度/标签/视图 API 全 AttributeError） | **第三批补齐（2026-12-06，19 方法 + 7 纯 Rust helper）**：`get_scale`/`get_view_interval`/`set_view_interval`/`get_inverted`/`set_inverted`（bounds 模型同源——get_view_interval ≡ get_xlim）；`get_label_text`/`set_label_text`（fontdict+命名 kwargs 子集 fontsize/color/family，dict.get 协议，转发 set_xlabel/ylabel）；`set_minor_formatter`/`get_minor_formatter`（+Axes x/yaxis_minor_formatter 字段——往返可用、渲染 no-op：minor 标签不渲染，mpl 默认亦隐藏）；`get_majorticklocs`/`get_minorticklocs`/`get_ticklocs`（compute_ticks 主路径紧凑镜像：locator > xticks_val > nice_ticks——不含像素稀释（渲染期优化，近 mpl 语义）；minor = minor locator 或主刻度四等分（AutoMinorLocator 语义））；`get_majorticklabels`/`get_minorticklabels`/`get_ticklabels`（字符串子集——mpl 返回 Text 对象；优先级镜像手动绘制路径：formatter 反射 > 非线性尺度 > 类别位置匹配（容差 1e-6）> 尺度格式；**附带 2.2 顺序依赖修复**：labels 未配固定刻度与自动刻度按序对齐——渲染 xtick/ytick_label_map 增 (None,Some) 臂）；`set_ticks`/`set_ticklabels`（minor → NotImplementedError 显式；转发 Axes.xticks/yticks）；`set_tick_params`/`get_tick_params`（子集映射：pad→labelpad、color/colors→刻度线+标签色 belt-and-suspenders、labelcolor→标签色；reset 恢复样式+可见性标志为默认；不支持键（direction/length 等）→ pyo3 签名 TypeError——P0-10 先例一致）。**审计误归属修正 3 处**：locator/formatter property = Ticker 类（axis.py:530-590 内部件）、set_pad/get_pad/get_view_interval@334 = Tick 类（39-407 tick 艺术家族）——均非 Axis API。未接线（无对应基础设施）：units/converter 族、tick 艺术家族、transform/clip/draw/contains、get_children、label/ticks_position、data_interval、minorticks_on/off 等。38 项回归（testing/test_axis_methods.py——含渲染顺序修复字节确认 + minor formatter no-op 确认）；构建门禁全绿 | beb138a（2026-12-06 第三批） |
| 2.1 bar/barh 参数贫瘠且无返回句柄（plt.bar 恒返 figure）；errorbar 缺 ecolor 族 | **第四批（2026-12-06）**：bar/barh 扩参——bottom/left（标量或逐柱序列广播——numpy 语义长度须 n 或 1 否则 ValueError；显式 → sticky 基线解除 + bounds 参与；默认隐含 0 零视觉变化）、edgecolor/linewidth（逐柱描边——填充层+描边叠加两遍；默认空串=不描边）；**BarHandle 句柄**（mpl BarContainer 子集——Python list：len/index/迭代 + 逐柱 get/set；Text/Line2D 同款 parent+index+bar_idx；mpl Rectangle 语义——get_x/get_y = 左下角、set_x 反推中心；set_color = 同设填充与描边 belt-and-suspenders；get_facecolor/get_edgecolor 有效色 hex（空/未解析回退 default_color——与渲染臂一致；get_edgecolor 未设回退填充色——mpl 默认 ec≈fc）；set_visible（渲染跳过——bounds/legend 不受影响，Text 同款子集）；cla 后句柄失效）；errorbar 扩参——ecolor/elinelinewidth/capthick（渲染样式通道 err_rgb/err_style/cap_style；默认随 color/1.0/1.0 零变化）；**_route_to_ax 返回语义修复**——模块级 plt.bar/barh 返回句柄列表（此前恒返 figure 丢弃 artist——mpl 方向）；**附带根因修复**——colors vec None 臂恒满长度空串（此前空 vec 致句柄 set_color 写入静默落空——回归实测捕获；渲染空串→默认色臂不变、legend 色路实证零变化——parse_color('') 回退 default_color(idx) 与改前 None 臂同结果）；BarH 渲染起点 0.0 raw → tx(lefts[i]) 变换一致（linear 恒等、log 基线修正）；plotters stroke_width 为 u32 整数像素（linewidth/capthick round cast——spine 先例）。子集记录：align/tick_label/error_kw/log/hatch/orientation（bar）、barsabove/lolims/errorevery/elinestyle/ebarfmt（errorbar）、容器级方法、mpl Rectangle get_xy/set_xy/set_bounds 未接线；pie/boxplot 顺延下一批（几何/渲染扩展为另一量级）。33 项回归（testing/test_bar_errorbar_params.py）；构建门禁 3 轮修复（绑定遮蔽/E0308 u32/clone_on_copy） | 47dbbc9（2026-12-06 第四批） |
| 2.1 pie 参数贫瘠且返回 None（无句柄）；autopct callable 被 pyplot 层搅成默认格式串 | **第五批（2026-12-06）**：pie 扩参——radius/center/counterclock/pctdistance/labeldistance（默认保持 rsplotlib 现值 0.7/1.3——mpl 0.6/≈1.1 偏差记录；mpl 3.12+ 新 API shadow/wedgeprops/textprops/frame/rotatelabels/normalize/hatch/wedge_labels 未接线 → TypeError 显式）；**autopct callable**（创建期预计算 mpl autopct(100*frac) 语义——**pyplot 层 callable 直通修复**：此前被 elif autopct 分支搅成 '%1.1f%%'；格式串 = 启发式复刻历史渲染输出逐字节一致）；**返回 (wedges, texts, autotexts) 三元组句柄列表**（mpl 经典契约——现代版返回 pc 容器——子集记录）：**WedgeHandle**（set_color/get_facecolor 有效色 hex 空串回退与渲染一致/set_visible 多边形跳过——label·autopct 独立艺术家仍绘制/set_explode rsplotlib 扩展便捷件）；**PieTextHandle**（role 分派 label/autotext——get_text/set_text）；colors/explode **恒满长度 vec**（第四批约定——空串/零=未设置，句柄写入必落）；bounds = center±extent 公式（**默认 radius=1/无 explode/labeldistance 1.3 → max(1.0,1.3)+0.2 = ±1.5 精确保持现状**——零视觉变化）；**附带第四批潜在 bug 修复**：BarHandle/PieTextHandle 句柄索引 element_count → elements.len()-1（element_count 不含 pie 等非增量元素——pie 先于 bar 的混合图 bar 句柄漂移至 pie 元素——test_handles_bar_after_pie_no_drift 回归锁定）；29 项回归（testing/test_pie_params.py）；构建门禁 2 轮修复（autopct 缺 ) / pyfuncs 缺 py 参）+ bounds min 侧比较方向（>→<——x_min 初始化 +inf，候选永不胜出 → 退化 fallback——探针实证 ±2.2 恒定） | af38a4b（2026-12-06 第五批） |
| 2.1 boxplot 参数贫瘠且返回 None（无句柄）；vert=False 静默忽略恒竖直；whisker = clamp min/max；fliers 完全缺失 | **第六批（2026-12-06）**：boxplot 扩参——positions/widths（广播——默认 1..n / 0.6 零视觉变化）、whis（标量须栏因子——tuple 形式未接线 → TypeError）、showfliers；**vert=False 真实接线**（hist swap 先例：值轴→x、位置轴→y——此前参数接受但渲染恒竖直（静默偏差——修复））；**whisker 语义修复** = fence 内最远数据点（mpl——此前 clamp min/max 可致须线落在无数据位置）；**fliers 渲染补全**（'o' marker 箱循环色 size 3.0——mpl showfliers 默认 true——此前完全缺失）；**返回 bxp dict**（mpl 5079 契约：'boxes'/'medians' = **BoxPlotHandle** 句柄列表——boxes：set_color（填充+描边单色通道）/set_linewidth/set_visible（箱组跳过——whiskers/caps/median/fliers 独立艺术家（mpl showbox 语义）；medians：仅颜色——linewidth/visible set → NotImplementedError 显式（P0-10 先例）；'fliers'/'whiskers'/'caps'/'means' = 空列表（无对应存储——记录）；box_colors/box_linewidths/box_visible/median_colors **恒满长度 vec**（第四批约定）；bounds = horizontal 轴互换 + positions±widths/2 覆盖（默认并集精确保持现状——min 侧 `<` 方向教训）；**句柄索引漂移回归扩展**：boxplot-then-bar 同型场景锁定（test_handles_bar_after_boxplot_no_drift——boxplot 亦不增 element_count）；20 项回归（testing/test_boxplot_params.py）；构建门禁 1 轮修复（PyNotImplementedError 导入）。子集未接线（记录）：notch/patch_artist/meanline/showmeans/bootstrap/usermedians/conf_intervals/capwidths/boxprops 族/orientation/tick_labels/manage_ticks/autorange/zorder/label/sym；2D 输入取向偏差（rsplotlib 按行箱、mpl 按列箱）；mpl boxplot = boxplot_stats→bxp 两级（rsplotlib 单级统计——输出契约一致）。 | a262def（2026-12-06 第六批） |
| colorbar 返回 None（mpl 返回 Colorbar 对象）；cax 忽略；format 不接受 Formatter 实例 | **第七批（2026-12-06）**：**colorbar 句柄对象化**——**ColorbarHandle**（parent=Axes 引用——colorbar 每 Axes 单一故无需索引，比 BarHandle 族更简）：set_label/get_label（空串=未设置 → None——Option 语义）/set_ticks/get_ticks（子集 = 仅显式设置的 ticks——自动刻度渲染期计算 → None；labels/minor kwargs → TypeError 显式——P0-10 先例）/remove（Axes.colorbar=None——渲染/布局自动跳过（cb_layout Some(spec) 守卫）；remove 后读 None/写 no-op）；**enable_colorbar/enable_colorbar_ex 改返句柄**（mpl 方向——调用点核查：无 Rust 内部调用者，仅 Python getattr——返回类型变更零风险）；**pyplot.colorbar 返回句柄**（_apply_colorbar 尾部死代码 return None 清理——mpl Figure.colorbar 返回 Colorbar 契约）；单一 colorbar 语义：同 Axes 两次 colorbar 共享 ColorbarSpec（后创建覆盖配置——句柄同引用——现状记录）；cla 不清 colorbar/mappable（现状——句柄仍可用，与 mpl 独立轴保持语义一致——记录）。顺延（记录）：format Formatter 实例/callable（draw_colorbar 纯渲染函数无 py 管道——axes_colorbar.rs:118 + figure.rs:1202 两调用点需接线）；cax 仍忽略（colorbar 无独立轴模型）；Figure.colorbar 入口（pyplot.colorbar 覆盖常用）；set_alpha/set_ticklabels/minorticks_on·off/locator·formatter property；几何 setter（本 mpl 版本 Colorbar API 面无 set_size·set_anchor·set_padding 方法——几何参数在创建期 kwargs）；label loc 参数。13 项回归（testing/test_colorbar_handle.py）；构建门禁首轮全绿（零编译错误）。 | e9176f3（2026-12-06 第七批） |
| ax.annotate 恒返 None（mpl 返回 Annotation）；plt.annotate 恒返 _get_figure()（bar「恒返 figure」同型 gap）；Annotation 类完全不存在 | **第八批（2026-12-06）**：**Annotation 句柄对象化**——**AnnotationHandle**（parent+index——TextHandle 同款模式；Annotate 元素索引 = elements.len()-1（annotate 不增 element_count））：**17 方法**——Text 族 get/set_text（Bound+str 回退——绑定 `text: t` 改名避免遮蔽——第四批教训）/get/set_color（有效 hex——宽松解析回退黑色与渲染臂一致；Annotate.color 存原始串——渲染逐帧解析）/get/set_fontsize/get/set_ha/get/set_family（None=未设置（或失效——TextHandle 同款歧义，记录））；位置 get/set_position（mpl Text.set_position@1373——xytext 语义：None=与 xy 同）；get/set_xy（**rsplotlib 扩展收录**——经典 mpl+野生惯例——本 mpl 版本 API 面未见——记录，WedgeHandle.set_explode 同处理）；get/set_visible（**Annotate +visible 新字段**——渲染 early-continue 跳过文本+箭头——bounds/legend 不受影响——Text P0-3 同款子集）；remove（&mut self + parent.take 失效——防陈旧索引误改他元素 + elements.remove(index)——后续句柄索引漂移——TextHandle 同约束记录）；**pyplot.annotate 返回修复**——恒返 _get_figure() → 返句柄（mpl 方向——current-ax 路径 + fallback subplots 路径双修复）；**patch 零改动验证**——py 参 pyo3 注入（Python 侧不可见）+ _orig_annotate return 透传（patch 位置 10 参转发与 Rust Python 可见签名完全一致）。16 项回归（testing/test_annotation_handle.py）；构建门禁全绿（2 处括号 glitch 预检捕获修复——嵌套闭括号丢失——编译一次过）。未接线（记录）：set_arrowprops（本 mpl 版本 Annotation API 面未见——arrowprops 创建期固定）、va（patch 层已丢弃——无字段）、annotation_clip/draggable（交互基础设施）；connectionstyle 曲线箭头（另行仍开放）。 | 46a22fb（2026-12-06 第八批） |
| ax.add_collection(LineCollection) = 逐段 Python plot() 循环 + except pass 静默吞 + colors 列表恒黑 + linewidths 列表静默不绘 + 返回恒 None（mpl 返回 collection）；LineCollection 渲染完全缺失 | **第九批（2026-12-06）**：**LineCollection Rust 批量入口**——**N Line 元素复用设计**（elements/render/bounds 零改动——复用 Line 全链：AA 渲染/linestyle 解码/alpha 合成/bounds autoscale——外观与旧逐段 plot() 路径一致；性能：单次 Python 调用替代 N 次调用开销）：**add_line_collection** Rust 方法（segments 嵌套序列 + colors/linewidths 广播严格 n-or-1——否则 ValueError——numpy 语义——bar 先例；默认 black/1.0/'-' 与旧一致——零外观变化；element_count 递增镜像 plot——后续循环色槽不漂移；len<2 段跳过——旧判定一致；**预校验 all-or-nothing**——点 len=2 先验——避免错误时已 push 部分元素的不一致态）；**_add_collection patch 重写**——segments 归一化（numpy tolist / list-of-arrays 逐元素 tolist）+ colors 三形态转换（颜色串序列/RGB 序列/单色——**旧 bug 修复：列表恒黑**（_to_color_string n≠3/4 → 'black'））+ **except pass 静默吞修复**（malformed → pyo3 TypeError 传播）+ **返回 collection**（mpl _base.py:2337 契约 "return the collection"——旧恒 None——修复）+ PathCollection 仍丢弃（旧行为——记录）；**pyo3 元组提取陷阱修复**：(f64,f64) 严格拒 list（"'list' object is not an instance of 'tuple"）——segments 改 Vec<Vec<Vec<f64>>>（list/tuple 均兼容）——13/15 测试失败捕获——memory 固化。15 项回归（testing/test_linecollection_batch.py）；构建门禁全绿。未接线（记录）：cmap/vmin/vmax（无数组数据源——set_cmap/set_clim 写字段仍不参与渲染——gap 行 168 余量）、antialiaseds/zorder（无 zorder 基础设施）、label（旧亦忽略——图例不含 collection）、autolim（忽略——bounds 恒参与——Line 机制）；PathCollection 纯容器（gap 行 168 余量仍开放）。 | d604c24（2026-12-06 第九批） |
| axhline/axvline 缺 axes-fraction xmin/xmax/ymin/ymax；set_title 缺 fontdict/y（plt.title y 静默吞）；grid 缺 which='minor'；set_title family 无条件赋值（family=None 清除 fontdict/默认族） | **第十批（2026-12-06）快速收益包（3 小项）**：① **axhline/axvline axes-fraction**——HLine/VLine +x_frac/y_frac: Option<(f64,f64)>（mpl axhline@749 get_yaxis_transform 语义——x 取 axes 分数/y 取数据——**渲染期 against bounds 解析**（draw-time——limits 未定亦正确）；任一端给定 → 缺端补 mpl 默认 0.0/1.0；两 None → 全幅现状零变化；bounds 不变（fraction 与全幅同语义——不参与范围）；4 构造点全补（axhline/axvline/hlines/vlines——hlines/vlines 填 None 数据端点零变化）；pyplot/pyfuncs 镜像；② **set_title fontdict+y**——fontdict: Option<Bound>（dict 键提取 fontsize/color/family——**update 次序从 mpl**（default < fontdict < kwargs——fontdict 块先、平铺块后——平铺 None 保留 fontdict 值）；fontweight/fontstyle 忽略（字体基础设施限制——P0-3 同记录）；y: Option<f64>（mpl axes fraction 默认 1.0——Axes +title_y 字段（struct/clone/default 三处）——draw_title +title_y_frac 参数（_y_min→y_min 改名 + draw_math_chart 传参同步——E0425 残留修复）——title_y = y_min + frac×(y_max-y_min)（None → y_max 现状零变化——y=1.0 ≡ 默认字节级守卫）；返回仍 ()——mpl 返回 Text——title 无元素模型不能返 TextHandle（记录）；**family 清除偏差修复**——此前无条件赋值（family=None 会清除 fontdict/默认族——mpl 语义：未给定不触碰）改 if-let；plt.title +y 直通（此前 kwargs 静默吞——模块 title 函数 +y + Axes::set_title 10 参同步）；③ **grid which**——mpl grid@_base.py:3405 默认 'major'——'minor'/'both' → minor_grid_visible=true（镜像 minorticks_on@5458——mesh per-axis 派生 axes_mesh:213/225 双向；minor 刻度默认 = 主刻度四等分（AutoMinorLocator 语义——第三批））；None/'major' → 不触碰（零变化默认——which='major' ≡ 默认字节级守卫）；major 抑制/minor 样式字段未接线（子集记录）；无效值静默忽略（宽松——记录）；pyplot/pyfuncs grid +which 镜像。22 项回归（testing/test_quickwin_pack.py——含 3 个字节级零变化守卫）；构建门禁全绿（3 轮修复：_y_min 传参残留 / pyo3 cast API（非 downcast）/ E0277 级联）。 | 待提交（2026-12-06 第十批） |

### 实证修正（审计口误）

- `SingleIntervalTicker`/`SingleIntervalLocator`/`LogTicker` 经与 matplotlib-main 核对**并不存在**于 mpl.ticker（系任务点名、子代理未独立核实）；已从 2.3 清单移除，未实现。
- P0-4 修正见头部实证校验注：`ax.xaxis`/`ax.yaxis` 属性实际存在。
- **2.3 审计误归属修正（2026-12-06 第三批）**：2.3 所引 `locator`/`formatter` property 实属 **Ticker 类**（axis.py:530-590，内部件）；`set_pad`/`get_pad`/`get_view_interval@334` 属 **Tick 类**（39-407，tick 艺术家族）——均非 Axis 公开 API。Axis 方法差距按修正后清单复核（Axis 基类实际区间 625-2616），见已关闭项表第三批行。
- **现代 mpl pie 实证观察（2026-12-06 第五批）**：本地 matplotlib-main 的 pie（_axes.py:3543-3845）经 3.12+ 重构——返回值为 **pc 容器对象**（非经典 (wedges, texts, autotexts) 元组；gap 文档原行「(texts, wedges, autotexts)」顺序亦与经典契约不符）；另设**固定 xlim/ylim = center±1.25 + 隐藏刻度**（frame=False 分支）；labels 楔上放置**已弃用**（→ wedge_labels/pie_label 新 API）；autopct 格式串为**真 Python % 格式化**（`autopct % (100.*frac)`）。rsplotlib 第五批子集应对（记录）：返回经典三元组元组；保持 bounds 贡献模型（center±extent——默认 ±1.5 与现状一致）+ 刻度可见；labels 保持楔上；autopct = 启发式（覆盖常见 %%/%d%% 形式，输出与历史渲染逐字节一致）。
- **mpl boxplot 实证观察（2026-12-06 第六批）**：本地 matplotlib-main boxplot = **boxplot_stats→bxp 两级**（4605/4692/4706——统计与绘制分离；bxp 返回 `dict(whiskers=..., caps=..., boxes=..., ...)` @5079——键即经典契约）；现代签名含大量 props-dict 参数（boxprops/flierprops/medianprops…——4374-4377）与 manage_ticks/autorange/zorder；**2D 输入取向：mpl 按列箱**（4403-4405 docstring——rsplotlib 按行箱（py_to_vec_vec_f64）——偏差记录）；whisker 语义 = fence 内最远数据点（4384-4386 docstring——rsplotlib 此前 clamp min/max——第六批修复）；fliers = fence 外数据点（4386/4719——rsplotlib 此前完全缺失——第六批补全）。
- **mpl Colorbar API 面实证观察（2026-12-06 第七批）**：本地 matplotlib-main Colorbar 类公开 API（colorbar.py，25 个 def 全列）：set_label@981/set_alpha@1008/set_ticks@895（labels/minor kwargs）/get_ticks@920/set_ticklabels@934/minorticks_on·off@969·976/remove@1046 + locator·minorlocator·formatter·minorformatter property（470-505）+ update_normal/add_lines/update_ticks——**无 set_size·set_anchor·set_padding·set_fraction 几何 setter 方法**（几何参数经创建期 kwargs——rsplotlib 句柄不接线几何 setter 与此一致）；Colorbar 为独立轴艺术家（cb.ax/自有 figure——rsplotlib colorbar 为父轴窃取空间绘制——cb.ax 不适用，记录）；figure.colorbar 签名 @figure.py:1282。
- **mpl Annotation API 面实证观察（2026-12-06 第八批）**：本地 matplotlib-main 的 Annotation = **text.py:1910 `class Annotation(Text, _AnnotationBase)`**（无独立 annotations.py——本版本并入 text.py）；_AnnotationBase@1739 仅 set_annotation_clip@1835/get_annotation_clip@1850/draggable@1873——**set_xy/set_xytext/set_arrowprops 未见**（本版本重组——rsplotlib get/set_xy 按记录扩展收录、set_arrowprops 跳过：arrowprops 创建期固定）；位置 API = Text.get_position@1033/set_position@1373（Annotation 继承）；remove/get_visible 继承自 Artist 基类（artist.py——不在 text.py）。
- **mpl LineCollection/add_collection 实证观察（2026-12-06 第九批）**：add_collection@_base.py:2335 docstring = "Add a .Collection to the Axes; **return the collection**"（autolim 参数 3.11 versionchanged——rsplotlib 忽略并记录——bounds 恒参与）；LineCollection@collections.py:1716（Collection 子类）方法面：set_segments@1780/get_segments@1792/set_alpha@1828/set_color@1834/get_color@1849/set_gapcolor@1854/get_gapcolor@1881 + Collection 基类（set_cmap/set_clim/set_array 等）；**无独立 add_line_collection 方法**（mpl 统一经 add_collection——rsplotlib patch 点位正确）。
- **mpl axhline/set_title/grid 实证观察（2026-12-06 第十批）**：axhline@749 体 = `Line2D([xmin,xmax],[y,y],transform=get_yaxis_transform(which='grid'))`——**x 取 axes 分数/y 取数据**（axvline@832 对称 get_xaxis_transform）+ scaley → autoscale 请求；set_title@139 体：`y=_val_or_rc(y,'axes.titley')` → None→1.0/显式→_autotitlepos=False + kwargs['y']=y（Text y=axes fraction）+ fontdict→title.update（次序 default < fontdict < kwargs）+ 返回 Text；grid@_base.py:3405 签名（visible=None, which='major', axis='both', **kwargs）。rsplotlib 第十批子集：fraction 渲染期解析（transform 等效）；title_y 字段 + draw_title 解析（_autotitlepos 机制无对应——忽略记录）；grid which 镜像 minorticks_on。

### 新发现（实施过程中暴露，尚未处理）

1. ~~Axes.facecolor 渲染未接线~~ **误报修正（2026-12-05，#20）**：精确复查 + 像素探针证实 axes 区域背景填充**一直已接线**（axes.rs render 的 fill_bg 分支：`parse_color(&self.facecolor)` → `plotting_area().fill()`，规则完整：主轴填充 / twin 不填充避免覆盖主轴 / `axis_off` 透明）——原判断源自宽 grep 在 30 条上限截断、未见消费点（axes.rs:4031），不成立。真实偏差已修复：Axes 默认 facecolor `"#FEFEFE"` → mpl rcsetup 的 `"white"`（rcsetup axes.facecolor default）。**教训：capped grep 结果不构成不存在性证据，关键结论须像素级/运行时探针复核。**
2. ~~y 轴默认边距 0.10 不对称~~ **已解决（#18，2026-12-05 用户决策：与 matplotlib 源码一致）**：y 边距默认对齐 mpl 0.05（rcParams axes.xmargin/ymargin）；margins 语义同步完整对齐（getter 模式返回 (x,y) / 单位置参数双轴 / 位置+关键字混用 TypeError / `> -0.5` 校验 ValueError）。
3. ~~get_fignums() 恒返回 []~~ **已解决（#21，2026-12-05）**：Rust `FIGURE_REGISTRY` 注册表接通——单一事实来源，覆盖全部创建路径（figure()/subplots()/模块函数惰性创建）；`close(fig/'all'/编号)` 全形态分发（对象身份/编号匹配、关闭当前图时清当前态）；`figure(num)` get-or-create + 激活；`fig.number` 属性（#[pyo3(get)]，mpl 语义）。Python 侧半接通的 _FIGURES 已移除，conftest 清场循环降级为防御兜底。
4. ~~hist 字符串 bins 崩溃~~ **已解决（#19，2026-12-05）**：'auto'/'sturges'/'fd'/'scott' 经 `_hist_string_bins` 纯函数按 numpy.histogram_bin_edges 对齐公式计算箱边界；其余 numpy 策略（doane/rice/sqrt/stone）显式 ValueError——不静默错误分箱。
5. **savefig transparent 位图格式需 RGBA 渲染管线**（#22 评估，2026-12-05）：渲染缓冲为 3 字节 RGB（`RgbBufferBackend`/`BitMapBackend<RGBPixel>`，热路径按 stride×3 直接 blit、八叉树量化器、png/jpeg 编码器均建于其上）——transparent 需全链路 4 字节化 + PNG Rgba8/tRNS，属阶段 3 工程。已对齐：SVG 输出 transparent（SVG 本无背景矩形、天然透明，与 mpl 一致）；orientation（mpl 仅对 PostScript 打印生效——backend_bases.py 原文，栅格输出静默接受，对齐不告警）。

### 剩余大项（阶段 2/3 路线图，详见下文各节）

savefig pad_inches 与 transparent 位图格式（RGBA 渲染管线，阶段 3）、Text 字体 weight/style（set_fontweight/set_fontstyle——字体基础设施限制：全链路仅注册 FontStyle::Normal，无合成 bold/italic）、colorbar 余量（format Formatter/callable——draw_colorbar py 管道、cax、Figure.colorbar 入口——句柄子集已第七批）、Annotation 句柄子集（第八批——余 connectionstyle 曲线箭头/va/set_arrowprops）、PathPatch/hatch/zorder 渲染排序、symlog 刻度的 mpl 精确 SymmetricalLogLocator（阶段 2——现为变换空间 nice_ticks 近似）、SVG 输出的线 alpha（无 stroke-opacity 通道）、asinh/logit 尺度等。**P0 清单已全部关闭**（P0-7 style.use 以「注册表 + 精选子集 + 告警/文档化」方案实实现——见已关闭表；曾担心的半接线样式破坏未发生：dark_background 等深色样式的关键键全在接线集内）。剩余为 P1/P2。（Text 句柄 + visible/bbox、数据 Patch 通道、plot alpha、symlog、get_fignums 注册表、hist bins、Axes.facecolor、orientation/transparent-SVG、semilogx 族 mpl 语义 + log base、hlines/vlines 线段语义、axline slope + 无限延伸、cla/clear + get_xlabel/get_ylabel、P0-7 style.use 均已关闭——见上表与「新发现」各行）

## 0. 总体判断

差距按危害分四类（严重度降序）：

1. **静默错误 / no-op 空壳**（最危险——不报错但产生错误结果或无声失效）：约 15 处
2. **结构性对象模型缺失**（标准 matplotlib OO 代码直接 AttributeError）：Text 句柄（P0-3）、Annotation（第八批）、Axis API（第三批）已关闭；`ax.xaxis`/`ax.yaxis` 属性待核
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
| ~~`bar`/`barh` 参数贫瘠~~ **第四批已接线：bottom/left（标量或逐柱序列广播 + 显式参与 bounds + sticky 解除）、edgecolor/linewidth（逐柱描边）+ BarHandle 句柄（mpl BarContainer 子集——list；见已关闭表）**；仍缺：align/tick_label/error_kw/log/hatch/orientation；逐柱颜色数组实际已支持（parse_color_list——审计过时） | axes.rs bar/barh | pyplot.py:3133-3162 | 余键无对应基础设施 |
| ~~`pie`：缺 wedgeprops/center/radius/labeldistance/pctdistance/frame/shadow/normalize；autopct 不支持 callable；返回 None（mpl 返回 (texts, wedges, autotexts)）~~ **第五批已接线：radius/center/counterclock/pctdistance/labeldistance + autopct callable（创建期预计算——pyplot 层 callable 直通修复）+ 返回 (wedges, texts, autotexts) 三元组句柄（WedgeHandle/PieTextHandle——见已关闭表）**；未接线：wedgeprops/textprops/frame/rotatelabels/normalize/hatch/shadow/wedge_labels（无对应基础设施 → TypeError 显式）；审计行返回顺序与经典契约不符 + 现代版返回 pc 容器（见实证修正） | axes.rs pie | pyplot.py:3972 | 29 回归项 |
| ~~`boxplot`：缺 notch/sym/patch_artist/meanline/showfliers/positions；返回 None（mpl 返回 dict of lines/dicts）~~ **第六批已接线：positions/widths/whis/showfliers + vert=False 真实接线 + whisker 语义修复（fence 内最远数据点）+ fliers 渲染补全 + 返回 bxp dict（BoxPlotHandle——见已关闭表）**；未接线：notch/sym/patch_artist/meanline/bootstrap/usermedians/conf_intervals/capwidths/boxprops 族/orientation 等（→ TypeError 显式）；2D 输入取向偏差（行箱 vs mpl 列箱——记录） | axes.rs boxplot | pyplot.py:3206 | 20 回归项 |
| ~~`errorbar`：缺 ecolor/elinelinewidth/capthick~~ **第四批已接线（ecolor/elinelinewidth/capthick——渲染样式通道；默认随 color/1.0/1.0 零变化）**；仍缺：ebarfmt/barsabove/lolims/errorevery/elinestyle；默认 fmt='o' vs mpl fmt=''（偏差仍存）；mpl 返回 errorbar 容器——rsplotlib 返回 None（子集记录） | axes.rs errorbar | pyplot.py:3421 | 见已关闭表第四批 |
| `hist`：字符串 bins（'auto'/'stone'）→ `int('auto')` 崩溃；不支持显式 bin 边界序列 | pyplot.py:1268；pyfuncs.rs:369 | pyplot.py:3642 | |
| `hist2d`/`quiver`/`fill`/`pcolor` 模块级缺失 | 全库无 | pyplot.py:3712/4102/3495/3885 | Rust 无对应引擎 |
| `polar` 入口缺失——**Rust 已有 polar 投影与渲染**，`subplots(subplot_kw={'projection':'polar'})` 可用，仅未暴露 `plt.polar` | pyplot.py:2339 docstring 亦宣称 | pyplot.py:2839 | quick win |
| 模块级 `pcolormesh`/`contour`/`contourf` 缺失；ax 版把 Z **近似成 imshow**，无坐标网格/levels 语义 | pyplot.py:3343-3368 | pyplot.py:3915/3337/3348 | 近似路径应 warn 或抛错 |
| `figure(num,...)`：缺 facecolor/frameon/tight_layout/sharex/sharey 等；num 复用已存在图时**不设为当前图**（后续 plot 画到旧图）；num 不支持 str | pyplot.py:2651；pyfuncs.rs:1324 | pyplot.py:904 | 状态 bug |
| `subplots`：sharex/sharey/num/facecolor/constrained_layout 被 **kwargs 静默吞掉 | pyplot.py:2332-2377 | pyplot.py:1730 | 至少应显式抛 NotImplementedError |
| ~~`colorbar`：返回 None（mpl 返回 Colorbar）；cax 忽略；format 不接受 Formatter 实例；**Rust `enable_colorbar_ex` 已存在**~~ **第七批已接线：返回 ColorbarHandle（set_label/get_label/set_ticks/get_ticks/remove——mpl 方向——见已关闭表）**；顺延：cax（仍忽略——无独立轴模型）、format Formatter/callable（无 py 管道）、Figure.colorbar 入口、set_alpha/set_ticklabels/几何 setter（本 mpl 版本无对应方法） | axes.rs ColorbarHandle/enable_colorbar_ex | pyplot.py:2674 | 13 回归项 |
| `tight_layout` 无 rect/pad/h_pad/w_pad | pyfuncs.rs:974 无参 | pyplot.py:2969 | |
| 色图快捷函数 `jet()/autumn()/gray()...` 全缺 | 无 | pyplot.py:4637-4838 | colormap.rs 有色图数据 |
| `text`（模块级）无 fontdict；`stem` 无 basefmt；`step` 缺 fmt 形式；`stackplot` 无 baseline/data | pyplot.py:1654 等 | pyplot.py:4398/4263/4287/4249 | |

### 2.2 Axes 方法

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| ~~`set_title` 缺 fontdict、y=~~ **第十批已接线：fontdict（fontsize/color/family 提取——平铺优先——update 次序从 mpl）+ y（axes fraction——y=1.0 ≡ 默认字节级一致）；family 清除偏差修复（if-let——未给定不触碰）；返回仍 ()——title 无元素模型不能返 TextHandle（记录）——详见已关闭表** | axes.rs set_title | _axes.py:139 | 22 回归项 |
| ~~`grid` 缺 which='minor'~~ **第十批已接线：which='minor'/'both' → minor_grid_visible（镜像 minorticks_on——mesh 派生双向）；None/'major' 零变化默认；major 抑制/minor 样式字段未接线（记录）——详见已关闭表** | axes.rs grid | _base.py:3405 | 22 回归项 |
| `set_xlim/set_ylim` 的 auto/emit 参数被忽略（`let _ = (emit, auto)`） | axes.rs:2325 | _base.py:3855/4104 | |
| `twinx/twiny` 仅复制 xlim，非真共享轴；缺 axes_class/delta_zorder | axes.rs:3198/3210 | _base.py:4795/4849 | |
| `xticks/yticks` 缺 minor= 参数 | axes.rs:3114-3166 | 委托 xaxis | |
| ~~`set_xticklabels` 须先 set_xticks（mpl 无此顺序要求）~~ **第三批已修复：labels 未配固定刻度时与自动刻度按序对齐（渲染 xtick/ytick_label_map 增 (None,Some) 臂——Axes.set_xticklabels 与 Axis.set_ticklabels 双受益）**；kwargs 仍被 Python 层吞掉（未接线） | axes.rs:3187；pyplot.py:3501 | axis.py:2257 | 第三批 38 回归项 |
| `annotate` 无 connectionstyle 曲线箭头（parse_arrowprops 明确忽略逗号后参数——**仍开放**，记录）；~~返回 None 非 Annotation~~ **第八批已接线：返回 AnnotationHandle（17 方法——见已关闭表）** | axes.rs annotate | _axes.py:733 | 16 回归项 |
| `set_aspect` 仅接受 &str，**数值 `ax.set_aspect(1.0)` 抛 TypeError**——Rust parse_aspect 已支持数值串，仅签名限死 | axes.rs:3405 | _base.py:1648 | quick win：放宽签名为 PyAny |
| `axis()` 缺 'tight'/'scaled' | axes.rs:2266（off/on）+ pyplot.py:3516（equal/序列） | _base.py:2086 | |
| `get_position/set_position/reset_position` 缺失 | 仅 fig 级 subplots_adjust（axes.rs:3479） | _base.py:1152/1176/1229 | |
| 批量缺失：sharex/sharey、inset_axes、get_window_extent/get_tightbbox、get_children/get_texts/get_images/get_collections/get_patches/get_tables、add_line、set_zorder、label_outer | 无 | _base.py 多处 | get_window_extent 类需渲染期度量，Rust 无对外 bbox API |
| `axhline/axvline` 缺 xmin/xmax/ymin/ymax；`hlines/vlines` Python 补丁**接受但静默丢弃**这些参数 | axes.rs:2495/2516；pyplot.py:3268-3274 | _axes.py:749/832/1117/1209 | 至少应透传或抛错 |
| `tick_params` 缺 direction/length/width/pad/size/colors/reset；which='minor' 被忽略（源码注释自认"当前只支持主刻度"） | axes.rs:3275,3299 | _base.py:3566 | minor 渲染开关已有（axes.rs:3391）；**第三批：Axis.set_tick_params 已接线子集（pad→labelpad、colors/reset；direction/length/width/size 仍无字段 → TypeError 显式）** |
| `legend` 缺 bbox_to_anchor/mode/alignment/prop/fancybox/markerscale/scatterpoints；无 get_legend() | axes.rs:2099 | _axes.py:235 | Rust legend 渲染（axes_legend.rs）扩展参数未知 |
| `axline` 不支持 slope= 关键字（要求两点） | axes.rs:3089；pyfuncs.rs:1542 | _axes.py:923 | |
| `cla` 缺别名 clear()；`set_xlabel/ylabel` 缺 fontdict/labelpad/rotation/wrap，且**无 get_xlabel/get_ylabel** | axes.rs:3254,2095 | _base.py:1483/3677/3945 | labelpad 在 title 已有先例（title_pad） |

### 2.3 Axis 对象、Text、Ticker、日期

| 问题 | 位置 | matplotlib 对应 | 备注 |
|---|---|---|---|
| ~~Axis pyclass 仅 11 个方法；缺约 25 个常用~~ **第三批已补齐 19 方法（scale/view_interval/inverted/label_text/minor_formatter/ticklocs×3/ticklabels×3/set_ticks/set_ticklabels/tick_params×2——见已关闭项表）**；仍余未接线：set_units/set_converter 族（无单位模型）、tick 艺术家族（get_major_ticks 等——无 tick 艺术模型；误归属修正：set_pad/locator property 非 Axis API） | axis.rs:34-207 | axis.py:1072/1654/1751/2106/2160/2257/2414/831/1252 | 38 回归项 |
| ~~无 minor formatter 通道~~ **第三批：set/get_minor_formatter 已接线（+Axes x/yaxis_minor_formatter 字段）——往返/内省可用；渲染 no-op（minor 刻度标签不渲染，mpl 默认亦隐藏——实际零差异）**；major formatter 通道原本已可用（渲染时反射调用 Python `format_ticks`） | axes.rs:873-880,4295-4307 | axis.py:2160 | |
| ~~Text 对象模型缺失（依赖 P0-3）；Annotation 类完全不存在~~ **Text 句柄（P0-3）+ Annotation 句柄（第八批——17 方法子集）已关闭；Text ~90 方法全量/Annotation 完整类仍缺——余量记录** | axes.rs Text/AnnotationHandle | text.py:179（Text ~90 方法）、:1910 | |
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
| PathCollection 仅纯容器（无 draw/set_offsets/set_sizes——**仍开放——记录**）；~~LineCollection 的 set_cmap/set_clim 只写字段不参与渲染~~ **LineCollection 渲染第九批已关闭：add_collection → N Line 元素批量入口（外观与旧一致）——set_cmap/set_clim 仍只写字段（无数组数据源——余量记录）** | collections.py:1-30 | collections.py:1134/1716 | 15 回归项 |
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
| ~~1~~ | ~~`Axes.xaxis`/`yaxis` property~~ **实证：属性已存在**（修正审计误判）；本项改为 Axis 方法补齐——**已实现（第三批：19 方法 + minor formatter 通道，38 回归项）** | P0-4→2.3 | Rust 小改 ✓ |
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

**Rust 小改批次**（阶段 2）：`color_to_rgba` 导出（P0-5）· savefig 扩签名（P0-8）· margins/box 字段 + bounds 接入（P0-13）· ~~LineCollection Rust 批量入口~~ **✓第九批** · ~~Axis 方法补齐 + minor formatter 通道（2.3）~~ **✓第三批** · hlines/vlines xmin/xmax 透传（2.2）· GridSpecFromSubplotSpec spec 几何透传（2.5）· ~~bar/barh/errorbar 扩参与返回句柄~~ **✓第四批** · ~~pie 扩参与返回句柄~~ **✓第五批** · ~~boxplot 扩参与返回句柄~~ **✓第六批**（2.1 全关闭——bar/pie/errorbar/boxplot 四族齐）

**大工程**（阶段 3）：~~Text 句柄对象模型 + Annotation（P0-3）~~ **✓P0-3/第八批** · 数据 Patch 渲染通道（P0-12）· contour/pcolormesh 真引擎 · symlog/logit 标度（P0-14）· style.use_ 实实现（P0-7）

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
- **阶段 2 · Rust 小改**：color_to_rgba、savefig、margins、~~LineCollection 批量~~ **✓第九批**、Axis 补齐等，每项独立可构建可测
- **阶段 3 · 对象模型与引擎**：~~Text/Annotation 句柄~~ **✓P0-3/第八批**、Patch 渲染通道、contour 引擎、symlog——大改动，先设计后实施
- **阶段 4 · 生态完善**：ticker/日期全类族、rcParams/style 实实现、font_manager 接口、双轨统一收尾
- 贯穿：每阶段前建性能基线（benchmarks/）；CI（main 分支 ci.yml）自动跑 testing/ 全量

---
*本报告由三个并行只读审计（接口层 / Axes+text+ticks / 支撑模块）汇总而成，单项结论均可按表中 file:line 回溯。审计对象版本：dev@f7651c9。*