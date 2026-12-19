# rsplotlib 性能审计与优化计划

> 日期：2026-12-09
> 方法：基准脚本实测各高频 API（含渲染保存），3 次取均值。
> 环境：macOS arm64，Python 3.14，release wheel。

## 一、基准数据（N=50000 点）

| API | 耗时 | 评级 |
|---|---|---|
| `plot` 100 点（管道开销） | ~0.0 ms | ✅ |
| `plot` 5 万点（数据通道） | 2.6 ms | ✅ |
| `scatter` 5 万点 | 0.3 ms | ✅ |
| `plot` 5000 分类点（`_categorical`） | 1.3 ms | ✅ |
| **`hexbin` 5 万点 gridsize=20** | **62.4 ms** | 🔴 唯一显著热点 |
| `streamplot` density=1（Rust 化后） | 0.7 ms | ✅ |

## 二、热点分析

### P1：`hexbin` 分箱循环（pyplot 补丁层纯 Python）—— 62.4 ms
- 归属计算（每点两次 round + 距离比较）与计数 dict 全在 Python 循环内，O(N) 常数大；
- `streamplot` 同类问题此前已用 `streamplot_lines` Rust 化解决（100+ms → 1.6ms）——**同款方案复用**；
- **修复**：Rust 端 `hexbin_bins(x, y, xmin, xmax, gridsize)` 返回（中心 + 计数）列表，Python 层仅保留 cmap 映色与 `add_patch_batch`（已批量）。

### P2：`plot` 5 万点 2.6 ms —— 可接受（观察项）
- 已是 Rust 通道；开销在数据提取与渲染，无低成本改进空间，暂不动。

### P3：`_categorical` 5000 点 1.3 ms —— 可接受（观察项）
- 字符串键映射的高频查找，量级小，暂不动。

## 三、优化批次

| 批次 | 内容 | 状态 |
|---|---|---|
| 1 | P1：Rust `hexbin_bins` 分箱 + Python 层接入 | ✅ 完成（2026-12-09） |
| 2 | （视测量）`contour` marching squares Rust 化评估 | ✅ 已评估（2026-12-09）：40×40×7 级 0.7ms、200×200×15 级 16.5ms——量级可接受，Rust 化收益不足，**维持纯 Python 实现** |

### P1 结果（2026-12-09）

| 项 | 前 | 后 |
|---|---|---|
| 分箱（Rust `hexbin_bins`，50000 点） | ~60 ms（Python 循环） | **0.82 ms**（~70×） |
| 完整 `hexbin`（分箱 + 渲染管线） | 62.4 ms | 46.1 ms（Rust 化分箱）→ **45.3 ms**（fill 聚合后） |

- 剩余 ~44 ms 为 400 个六边形在 plotters 位图管线的 AA 填充固有成本（`Polygon::filled` 逐像素扫描）——与分箱/调用方式无关；
- 渲染端已尝试 `draw_series` 聚合（相邻 fill-only Patch 合并调用）：**收益仅 ~0.8 ms**——证实瓶颈在 plotters 填充实现本身，非调用开销。聚合代码保留（正确、无回归），但渲染端进一步优化需替换/定制填充后端（风险/收益不划算，**到此为止**）。

## 四、验证

- 每批：基准重跑（同参数对比）+ `testing/` 小批量回归；
- Rust 改动：`cargo fmt` + clippy + wheel 重建。

### P1 验证记录
- 功能回归：`gridsize=20/8` 渲染、等长守卫 OK；46 项回归测试全绿；
- wheel 重建安装；`hexbin_bins` 已进 `.pyi`（悬停覆盖）。
