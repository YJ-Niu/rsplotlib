# testing/ — rsplotlib 正式测试目录

项目约定：**所有测试（含构建后测试）都放在本目录**。

## 运行方式

1. 构建 wheel 并安装进 `.venv`（会先跑 fmt/clippy 门禁）：

   ```bash
   ./build_wheel.sh            # release；调试构建用 ./build_wheel.sh --debug
   ```

2. 运行测试（在仓库根目录执行，确保 `import rsplotlib` 命中 .venv 中已安装的 wheel，而不是源码树）：

   ```bash
   .venv/bin/python -m pytest testing/ -v
   ```

pytest 需已安装在 `.venv` 中：`uv pip install --python .venv/bin/python pytest`。

CI（main 分支 `.github/workflows/ci.yml`）会自动构建 wheel、安装后运行本目录全量测试——这就是"构建后测试"的自动化形态。

## 目录内容

| 文件 | 作用 |
|---|---|
| `conftest.py` | 图状态隔离 fixture：每个用例前后尽力关闭所有 figure |
| `test_smoke.py` | 基础渲染管线冒烟（移植自 `ci/smoke_test.py`，补了断言） |
| `test_api_surface.py` | API 面回归守卫：审计确认已存在的能力不得被误删/改名 |
| `test_mpl_defaults.py` | matplotlib 基准对齐回归（D1 画布 / D2 scatter / D3 字号 / set_aspect / D5 分类 colormap） |
| `test_pyplot_api.py` | pyplot 接口回归（legend 双参 / 双轨统一 / plt.polar / add_patch 报错 / hlines-vlines 端点接线） |
| `test_python_batch2.py` | 批次 2 补齐回归（ticker 三类 / Path / rcParams 扩表 / 日期定位器 / Colormap 对象） |
| `test_legend_params.py` | 图例增强参数渲染回归（迁移自 `debug/test_legend_enhanced.py`） |
| `test_tick_text_params.py` | 刻度/文本参数渲染回归（迁移自 `debug/test_tick_text_fixes.py`） |
| `test_legend_layout.py` | 图例布局行为契约（迁移自 `debug/test_legend_orient.py`，锁定"legend 不改轴范围"的 mpl 兼容行为） |
| `test_scatter_fastpath.py` | scatter 快分支回归（#12 优化行为一致性：逐点颜色预计算与 hex 往返逐位相同） |
| `test_colors.py` | colors 严格解析回归（P0-5 color_to_rgba：非法色 ValueError / CSS 色表 / hex 解析） |
| `test_savefig_params.py` | savefig 扩参回归（P0-8/#22：dpi/facecolor/bbox_inches/orientation/transparent） |
| `test_margins.py` | margins mpl 语义回归（P0-13/#18：getter/varargs 双轴/-0.5 校验/混用 TypeError，默认 0.05） |
| `test_hist_bins.py` | hist 字符串 bins 回归（#19：auto/sturges/fd/scott，其余 ValueError） |
| `test_figure_registry.py` | figure 注册表回归（#21：get_fignums/close(fig/'all'/num)/figure(num) get-or-create） |
| `test_text_handle.py` | Text 句柄回归（P0-3/#23：ax.text 返回句柄/set_*/get_*/remove 失效安全） |
| `test_data_patches.py` | 数据 Patch 渲染通道回归（P0-12/#24：Rectangle/Circle/Ellipse/Polygon 渲染 + mpl 样式语义 + autoscale 参与） |
| `test_plot_alpha.py` | plot alpha 回归（P0-10/#25：AA 合成字节差异/marker+dash/Line2D 往返/markevery/clamp） |
| `test_symlog.py` | symlog 轴尺度回归（P0-14/#26：linthresh 变换/校验/零负值渲染/字节差异/log 回归） |
| `test_text_visible_bbox.py` | Text visible/bbox 回归（#27：set_visible 字节差异/Line2D 同机制/set_bbox 增删/remove no-op） |
| `test_semilog_plot.py` | semilogx/semilogy/loglog mpl 语义回归（第二批：fmt/kwargs 直通/尺度设置/base 变换与校验/显式 TypeError/双轨统一） |
| `test_hlines_vlines_segments.py` | hlines/vlines mpl 线段语义回归（第二批：端点 bounds/广播/默认 0→1/axhline 全幅不变/复数别名） |
| `test_axline_slope.py` | axline mpl 签名回归（第二批：恰一校验/非线性 TypeError/datalim 语义/同几何同输出无限延伸） |
| `test_axes_clear_labels.py` | cla/clear + get_xlabel/get_ylabel 回归（第二批：mpl __clear 重置范围/别名等价/axis_off 状态跨 clear 保留/标签往返） |
| `test_style_use.py` | P0-7 style.use 实实现回归（rcParams/注册表双写/累积语义/逐样式渲染 8 种/单键隔离字节差异/context 恢复/告警与报错路径） |
| `test_axis_methods.py` | Axis OO 方法补齐回归（第三批：scale/view_interval/inverted/label_text fontdict/minor_formatter 往返+渲染 no-op/ticklocs 四等分+locator 优先/ticklabels 优先级镜像/set_ticks minor 报错/tick_params 子集映射+reset/渲染顺序修复字节） |
| `test_bar_errorbar_params.py` | bar/barh/errorbar 扩参 + 句柄回归（第四批：bottom/left 广播+bounds 参与/edgecolor/linewidth 描边字节/set_color 族往返+Rectangle 语义/get_edgecolor 回退/visible 跳过/cla 失效/errorbar ecolor 族/模块级句柄返回） |
| `test_pie_params.py` | pie 扩参 + 三元组句柄回归（第五批：radius/center/counterclock/pctdistance/labeldistance bounds+字节/autopct callable 直通+预计算/启发式值/三元组结构/WedgeHandle 颜色·visible·explode/PieTextHandle 往返/cla 失效/bar-after-pie 索引漂移回归/模块级三元组返回） |
| `test_boxplot_params.py` | boxplot 扩参 + dict 句柄回归（第六批：positions/widths/whis/showfliers 字节+bounds/vert=False 水平 swap/默认零变化守卫/dict 键与长度/BoxPlotHandle 颜色·线宽·visible 往返/medians NotImplementedError/cla 失效/bar-after-boxplot 索引漂移回归/模块级 dict 返回） |
| `test_colorbar_handle.py` | colorbar 句柄对象化回归（第七批：plt.colorbar/enable_colorbar(_ex) 句柄返回/label·ticks 往返+字节/默认 None 语义/set_ticks labels TypeError/remove 失效+读 None/kwargs 流/共享 spec/单一 colorbar 语义/全链路 smoke） |
| `test_annotation_handle.py` | Annotation 句柄对象化回归（第八批：ax/plt 双路径句柄返回/Text 族往返+字节/position·xy 语义/visible 渲染跳过/remove 失效/cla 失效/patch kwargs 流/mathtext/arrow smoke） |
| `test_linecollection_batch.py` | LineCollection Rust 批量入口回归（第九批：返回 collection 契约/样式通道字节差异/colors 三形态+恒黑 bug 修复/广播 ValueError/静默吞修复 malformed→TypeError/短段跳过/bounds 参与/大批量 smoke/PathCollection 丢弃） |
| `test_quickwin_pack.py` | 快速收益包回归（第十批：axhline/axvline axes-fraction 字节+bounds 不变+单端默认补齐/hlines 数据端点回归/set_title fontdict·y 字节+y=1.0≡默认零变化守卫+family 修复 smoke+plt.title y 直通/grid which minor≠major≡默认+minorticks_on 接线一致+无效值忽略/模块层） |
| `test_style_mplstyle.py` | 外部 .mplstyle 加载回归（第十一批：解析器单元/路径形态 str·Path/MPLCONFIGDIR·cwd 双目录扫描/OSError/别名 mpl15·mpl20/available 合并+排序+_私有排除/plt.style 暴露成员/context 恢复/URL·dotted 不支持） |
| `test_colorbar_format_figure.py` | colorbar 余量回归（第十二批：format callable 字节差异/等价格式串字节一致证明/auto ticks/Formatter duck/非 str 非 callable TypeError/plt 直通 + Figure.colorbar 入口 basic/mappable.axes getattr/ax 参/kwarg 流/cax 吸收/不支持 kwarg TypeError/无轴 RuntimeError/handle remove） |
| `test_axes_position.py` | Axes.get/set_position 回归（第十三批：get_position 5 创建注入——单轴全幅/多轴网格边/add_axes 直接/twin 继承/add_subplot 宽松 + set_position both 双写/active-original 分离/ValueError×2/tuple/渲染字节级决定性/cla 保持 + add_axes 双形态（rect+四参兼容）） |
| `test_annotation_connectionstyle.py` | connectionstyle arc3 曲线箭头回归（第十四批：解析守卫×4（曲线差异/裸 arc3/rad=0/angle 忽略——对照组 arrowprops={}）/rad sign 两侧/双分支独立/fancy 9 样式×曲线/shrink·offset points·yaxis_transform 交互/plt 直通/混合多注） |
| `test_quickwin2_pack.py` | 快速收益包 #2 回归（第十五批：errorbar fmt 默认无标记/''≡默认/fmt 串路径 + linewidth 默认≠1.0/style override/显式优先 + axline dash≠实线/'-'≡默认守卫/dotted·dashdot/dashes= 编码/linewidth style + annotate 默认≠24/默认≡显式 10 字节级决定性守卫/默认色≡black/font.size·text.color style/显式>override/plt 直通——autouse style 复位防污染） |
| `test_linecollection_array.py` | LineCollection 数组数据源回归（第十六批：cmap 查色字节差异/默认 cmap（image.cmap）/clim 归一差异/clip 决定性守卫（超界≡边界字节一致）/span 0 渲染/长度 ValueError/array 优先于 colors/零变化守卫/viridis_r 反转/post-add setter 子集/折线线段+array） |
| `test_boxplot_2d.py` | boxplot 2D 列箱修正回归（第十七批：箱数决定性（2×3→3=cols 非 rows 2）/2D≡显式列 list 字节一致/≠行箱偏差证明/list 行箱守卫/1D 单箱/3D ValueError/positions·labels·vert=False/plt 直通——FakeArray 手工 __array_interface__（.venv 无 numpy）） |
| `test_quickwin3_pack.py` | 快速收益包 #3 回归（第十八批：markerfmt ''无标记/None≡'o'/linewidth style effect ×2（stem+step）/显式优先/默认≠1.0 证明/baseline smoke/stem smoke/legend smoke/plt step 直通——autouse style 复位防污染） |
| `test_svg_alpha_injection.py` | SVG Line alpha injection 回归（第十九批：stroke-opacity 值断言×4（0.500/0.300/0.050/0.400）/dash+alpha 双注入同 tag 锚点兼容/alpha=1 无注入守卫/grid 无污染/多线锚点可区分/PNG 零变化/semilogx 变换路径（plt 层——ax.semilogx OO 不存在）） |
| `test_semilog_oo.py` | ax.semilogx/semilogy/loglog OO 族回归（第二十批：渲染×3（log 刻度≠linear 字节）/OO≡plt 级字节一致×3 决定性/base=2 转发/kwargs 直通 color·alpha/多线 *args/scale 持久 smoke/subs TypeError/loglog base 双轴） |
| `test_container_returns.py` | 容器返回回归（第二十一批：OO errorbar×8（容器非 None/tuple 语义/has_xerr·has_yerr/label get·set/parts 子集/repr mpl 格式/plt 级/渲染守卫）+ OO stem×4（容器/三 None 子集/label/repr）+ Container 单元×2（tuple 子类/namedtuple 样解包——既有 test_errorbar_returns_none→container 更新） |
| `test_stem_step_dash.py` | stem/step linestyle dash 回归（第二十二批：stem dash×3（'--'/':'/'-.'≠solid）/色覆盖×2（'r--'≠'--'/'C0-'≠'r-'）/守卫×3（'-'≡默认/'z?'≠dash/'--o'≡'--' markerfmt 独立）+ step dash×3/'-'/≡默认/'--'+color 组合——parse_fmt_string 复用+per_pix 局部计算） |
| `test_boxplot_sym_mean.py` | boxplot sym/showmeans/meanline 回归（第二十三批：sym×6（默认 smoke/'b+'≠默认/'r.'≠'b+'/''≡showfliers=False 决定性守卫/'o'≡默认/plt 直通）+ mean×6（默认 smoke/点≠默认/meanline≠点模式/meanline 单独≡默认守卫/vert=False/plt 直通）——parse_fmt_string 复用（元组序 (marker,linestyle,color)）+ mean '^' C2/'--' C2 虚线） |
| `test_boxplot_notch.py` | boxplot notch + median 对齐回归（第二十四批：notch≠plain/notch=False≡默认守卫/vert=False/iqr=0 退化/notch+showmeans 组合/多箱/plt 直通/median 宽存储守卫——11 顶点多边形+CI=med±1.57×iqr/√N+median C1/1.0） |
| `test_colorbar_alpha_ticklabels.py` | colorbar 句柄补齐回归（第二十五批：ticklabels×4（渲染≠默认数字标签/get 往返/minor NotImplementedError/plt 句柄同方法）+ alpha×5（渲染≠默认不透明/get 往返/array→None mpl 语义/set_alpha(None)≡默认字节守卫/组合）——with_cb/read_cb 机制+replace_all 6 处填充 mix） |
| `test_errorbar_onesided.py` | errorbar 单侧极限回归（第二十六批：lolims/uplims/双True零棒/xlolims/xuplims/xy组合/显式False×4≡默认守卫/array TypeError/plt直通容器——mpl 4302 公式 low=dep-(1-lolims)×err/high=dep+(1-uplims)×err——caps 随端点） |
| `test_linecollection_live.py` | LineCollection 活更新回归（第二十七批：post-add set_colors/set_linewidths live≠字节/scalar broadcast/错长 ValueError/pre-add 存储/未 add no crash/add_collection 返 collection 契约/多 setters 组合——add_line_collection 返 (start,n_pushed)+_owner 接线+elements.get_mut 区间更新） |
| `test_boxplot_patch_artist.py` | boxplot patch_artist 回归（第二十八批：True≠默认不填充/False≡默认守卫/notch+True 组合/vert=False/多箱/box_colors+True/plt 直通——do_plot 不填充/do_patch 填充——默认不填充偏差修正+fill gate notch/plain 两分支） |

## 约定

- 测试产物一律写 pytest 的 `tmp_path`，不在仓库留文件（`*.png` 也被全局忽略）。
- `.gitignore` 的全局 `test_*.py` 忽略规则不适用于本目录（已在 .gitignore 末尾加 `!testing/test_*.py` 豁免）。
- 新增测试请更新上面的目录表。
- 涉及 API 面的变更，同步核对 `test_api_surface.py` 与 `docs/API_GAP_ANALYSIS.md`（2026-12-05 审计，含 P0-P2 差距清单与补齐路线图）。