# rsplotlib 与 matplotlib 差距分析与完善计划

> 生成日期：2026-12-08
> 对比基线：`/Users/user/Desktop/rust_project/matplotlib-main`（3.11 dev）vs rsplotlib 0.3.6
> 审计方法：pyplot 模块级函数按 `^def` 提取差集；Axes 方法按 `_axes.py` 公共 `def` 与 `rsplotlib.pyi` 类方法差集（已去除 `_` 私有项）。

## 一、统计总览

| 维度 | matplotlib | rsplotlib | 缺口 |
|---|---|---|---|
| pyplot 模块级函数 | 163 | ~125 | ~38 个面向用户项 + 交互/GUI 内部项 |
| Axes 公共方法 | ~200 | .pyi 32 类已全量导出 | 按下表分类 |
| 悬停类型可见性 | — | .pyi + py.typed 已闭合 | 返回类型映射可迭代补充 |

## 二、缺口分类

### A. colormap 快捷函数族（纯 Python 轻量，第一批）

`autumn / bone / cool / copper / hot / hsv / jet / magma / pink / plasma / prism / spring / summer / winter / inferno / nipy_spectral`

- mpl：`def autumn(): return colormaps["autumn"]` 形式的快捷函数；
- rsplotlib：`plt.get_cmap("autumn")` 底层可用（返回 `Colormap`），只缺快捷函数与 `mpl.colormaps` 注册表；
- **修复方式**：pyplot.py 补 16 个快捷函数（`return get_cmap("名")`）。

### B. 统计/频谱族（纯 Python 可实现，第二批）

`xcorr / acorr / psd / csd / cohere / specgram / angle_spectrum / magnitude_spectrum / phase_spectrum`

- 均为「FFT/相关计算 + plot 组合」，mpl 用 numpy FFT；rsplotlib 环境无 numpy；
- **修复方式**：纯 Python DFT/自相关实现（小数据集可用；大批量性能记录为子集）；
- `ecdf`（本批已做）同属此类。

### C. 需要新渲染通道（Rust，第三批起）

| 方法 | 说明 |
|---|---|
| `contour`（线式等高线） | 需 marching squares 算法；`contourf` 已有 imshow 近似 |
| `quiver / quiverkey` | 箭头场：需新 PlotElement + 渲染 |
| `hexbin` | 六边形 bin：算法 + 渲染 |
| `streamplot` | 流线积分 + 渲染 |
| `barbs` | 风羽 |
| `pcolor / pcolorfast` | 可由 pcolormesh 近似路由（第一批可加） |
| `clabel` | 等高线标注（依赖线式 contour） |
| `arrow` | 可经 annotation 箭头通道路由（轻量） |
| `figlegend` | Figure 级图例（draw_legend 复用评估中） |
| `broken_barh` | 横向断续条形（broken_barh 可纯 Python 组合 Polygon） |

### D. Axes 别名与子集（轻量）

- `bxp` = boxplot 的 mpl 底层名（可加别名转发）；
- `violin`（旧名）→ `violinplot` 别名转发；
- `matshow / spy / stairs / eventplot / bar_label / ecdf / fill / setp` 已补（补丁层）；
- `get_legend_handles_labels`：需图例句柄收集，轻量可补。

### E. pyplot 工具/管理函数（轻量）

- 已补：`sca / setp / figtext / clim / set_cmap / eventplot`；
- 待补（纯 Python）：`delaxes / fignum_exists / ticklabel_format / draw / locator_params / rc_context / rcdefaults / gci`；
- 交互/GUI 类（`ion / ioff / ginput / pause / connect / disconnect / switch_backend / get_current_fig_manager / new_figure_manager / install_repl_displayhook` 等）与 mpl 深度绑定 GUI 后端，**明确不做**（记录）。

### F. 参数不全清单（对齐 mpl 签名，持续项）

| 方法 | 缺失参数（mpl 有） |
|---|---|
| `plot` | `drawstyle / zorder / dash_capstyle`（markevery 已支持） |
| `scatter` | `cmap / norm / vmin / vmax`（pyplot 层有签名，Rust 层部分） |
| `legend` | `handles+ncol` 已修；`draggable` 未接线 |
| `annotate` | `xycoords='axes fraction'` 等坐标系子集 |
| `hist` | `histtype='barstacked'` 等 |
| `imshow` | `extent / filternorm` 等 |

## 三、批次计划

| 批次 | 内容 | 状态 |
|---|---|---|
| 1 | A 类 colormap 族 16 个 + `pcolormesh` 别名路由补 `pcolor`（近似）+ `broken_barh` | 本批 |
| 2 | B 类统计/频谱族（纯 Python FFT） | 待做 |
| 3 | `get_legend_handles_labels` / `bxp` / `violin` 别名 / **`figlegend`（Figure 级图例——自动收集各轴条目 + root 渲染，样例线仅实线）** | 已做 |
| 4+ | C 类 Rust 渲染新通道（按使用频率：contour → quiver → hexbin → streamplot） | 待做 |

## 四、已确认的实现子集（记录项）

- `eventplot`：返回 `None`（无 EventCollection 容器模型）；`sticky_edges` 未接线；
- `stairs`：`baseline` 仅标量；返回 `None`（无 StepPatch 模型）；
- `spy`：仅 imshow 路径（`marker/markersize` 抛 NotImplementedError）；
- `setp`：仅 kwargs 与属性名/值对批量设置（getter 打印已实现）；
- `figtext`：返回 `None`（无 figure 级 Text 句柄）；`fontdict` 接受不生效；
- `contourf/pcolormesh/matshow`：imshow 近似路径。

## 五、验证

- 每批次完成后：`.venv/bin/python -m pytest testing/… -q`（按文件小批量）+ 实绘冒烟；
- `.pyi` 重生成（`debug/gen_stubs.py`）保证 VSCode 悬停覆盖新方法；
- site-packages 同步（`cp python/rsplotlib/*.pyi …`）。
