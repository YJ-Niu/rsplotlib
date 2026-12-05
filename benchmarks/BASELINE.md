# 性能基线记录

对比规则：**同机器、同 Python、同构建配置**；中位数回退 >10% 应调查原因；显著优化则更新基线并注明收益。
运行：`.venv/bin/python benchmarks/bench_core.py`（工作负载与原理详见 `README.md`）。

## 2026-12-05 — 首次基线（dev@4980e0a · rsplotlib 0.3.6 · Python 3.14.8 · Darwin arm64 · release wheel）

| workload | median(ms) | min(ms) | iters |
|---|---:|---:|---:|
| import_overhead | 29.244 | 29.244 | 1 |
| plot_1k | 0.050 | 0.050 | 50 |
| plot_10k | 0.477 | 0.467 | 20 |
| plot_100k | 4.965 | 4.898 | 5 |
| savefig_1k_png | 1.089 | 1.034 | 20 |
| savefig_1k_legend | 1.066 | 1.025 | 20 |
| savefig_1k_mathtext | 1.360 | 1.305 | 10 |
| savefig_100k_png | 4.989 | 4.902 | 3 |
| scatter_perpoint_10k | 11.160 | 11.108 | 10 |
| scatter_perpoint_100k | 115.330 | 114.356 | 3 |
| colormap_hex_100k | 8.519 | 8.005 | 10 |

### 基线评估（2026-12-05）

- **数据与渲染路径高效**：plot_100k ≈ 5ms（≈50ns/点的 Python→Rust 转换）；savefig_100k_png ≈ 5ms——渲染 + SSAA 超采样 + PNG 编码随点数扩展良好；图例与 mathtext 增量成本可忽略（≤0.3ms/次）。
- **头号优化候选：scatter 逐点路径的 Python 归一化开销**。scatter_perpoint_100k = 115ms，而同规模纯 Rust colormap 查表仅 8.5ms（colormap_hex_100k），差额主要在 `_normalize_scatter` 慢路径对**普通 Python list** 的逐元素循环（`is_flat_numeric` 的逐元素 isinstance 检查 + `_resolve_scatter_colors` 的 `[float(v) for v in ...]`，约 1ms/千点）。现有零拷贝快路径（`_numeric_buffer_1d_len`）只覆盖带 buffer 协议的数组（如 rsnumpy），不覆盖普通 list。
  **优化方向**：为"纯数值 list"增加快分支——单遍 `float()` 映射（try/except 失败回退慢路径），预计 100k 场景从 ~115ms 压到 ~20-30ms。
- import_overhead ≈ 29ms（子进程法，含解释器启动噪声），可接受。

*本节为评估快照；落地 scatter 快路径等优化后应重跑并追加新小节对比。*

## 2026-12-05 #2 — scatter 快分支优化后复测（同首次基线环境：Darwin arm64 · Python 3.14.8 · release）

| workload | 首次基线 (ms) | 优化后 (ms) | 变化 |
|---|---:|---:|---|
| scatter_perpoint_10k | 11.160 | 0.452 | **24.7× 提速** |
| scatter_perpoint_100k | 115.330 | 4.559 | **25.3× 提速** |
| savefig_1k_mathtext | 1.360 | 1.119 | 噪声级波动 |
| 其余各项 | — | — | 不变（噪声内） |

**实现**（纯 Python，pyplot.py）：① `_to_seq` 对普通 list/tuple 原样直通——跳过 `_to_list` 的逐元素 `_round_float` 全遍历（x/y/bar/fill_between/errorbar 等坐标路径全部受益）；② `_normalize_scatter` 增加纯数值 list 快分支——单遍 float 转换替代 `_to_list(c)` + `is_flat_numeric` 逐元素检查 + `_resolve_scatter_colors` 三遍扫描；混合内容（字符串/RGB 行/None）自动回退慢路径。行为等价由 `testing/test_scatter_fastpath.py` 7 项回归锁定（全量 63 项通过）。

**为何收益超预期**（目标 20-40ms，实际 4.6ms）：首次评估把 115ms 的大头误归因于 colormap 查表——实际 `colormap_hex_100k`（8.3ms）主要耗在 10 万个 hex 字符串分配上，而 scatter_multi 的 Rust 侧直接预算 RgbColor（跳过 hex 往返，axes.rs:2955-2990），100k 点着色仅 ~2ms；`float()` 对 float 序列也近乎零开销（CPython 对已是 float 的元素返回原对象）。真正的大头是 5 遍 Python 扫描，现已降为 1 遍。