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
| `contour`（线式等高线） | **已做**：marching squares 纯 Python（pyplot 补丁层）+ add_line_collection 通道；返回轻量 `_ContourSet`（levels + 每级线段） |
| `quiver / quiverkey` | **均已完成**：五边形箭头多边形 + 参考箭（quiverkey：axes 分数坐标 + 标签文本，scale 需与 quiver 一致——子集记录） |
| `hexbin` | **已做**：错列网格最近中心分箱（pyplot 补丁层）+ 六边形多边形 + cmap 计数映射；gridsize 默认 20（mpl 100，性能子集）、mincnt/extents 记录 |
| `streamplot` | **已做并 Rust 化**：RK2 双向积分 + 单元占用掩码密度控制全部在 Rust 端 `streamplot_lines` 完成（2026-12-09——消除纯 Python 积分性能子集，30x30 密度 ~1.6 ms/次含保存）；start_points/linewidth 数组/积分方向子集记录 |
| `barbs` | 风羽 |
| `pcolor / pcolorfast` | 可由 pcolormesh 近似路由（第一批可加） |
| `clabel` | **已做**（2026-12-09）：轻量 `_ContourSet` 数据源 + 每级取一条线段中点标注 level 文本（简化——不做线内嵌字）；返回 None（mpl 返回列表）记录 |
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
| `plot` | **drawstyle 已做**（steps-pre/mid/post 阶梯点展开——plt 与 OO 双路径，纯 Python）；`zorder`（无渲染顺序基础设施）与 `dash_capstyle` 记录不做 |
| `scatter` | **c 数组 cmap 着色已做**（pyplot 补丁层）：数值 c 数组量化 16 档 cmap 颜色按色分组调用底层单色 scatter，`vmin/vmax` 归一化接线；真逐点 RGBA 数组记录（量化近似） |
| `annotate` | **坐标系已确认无缺口**（2026-12-09 复核）：Rust 层支持 `data` / `axes fraction` / `xaxis_transform` / `yaxis_transform`（get_x/yaxis_transform 标记字符串接线）——此前记录过时 |
| `legend` | `handles+ncol` 已修；`draggable` 为鼠标交互基础设施——**明确不做**（记录） |
| `hist` | **已确认无缺口**（2026-12-09 复核）：Rust 层已实现全部四种 histtype（`bar/step/stepfilled` 轮廓路径、`barstacked` 堆叠映射），四形态实绘通过——此前记录过时 |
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
