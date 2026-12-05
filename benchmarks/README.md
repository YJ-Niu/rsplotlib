# benchmarks/ — rsplotlib 性能基线

测量核心热路径的绝对耗时，用于**回归对比**。本项目卖点是高性能（Rust 核心 + 零 Python 循环批量路径），任何触及渲染/数据转换/颜色查表的改动都应附带基线对比。

## 运行

```bash
.venv/bin/python benchmarks/bench_core.py                 # 打印表格
.venv/bin/python benchmarks/bench_core.py --json out.json # 另存 JSON 归档
```

- **不是 pytest 测试、不进 CI**（耗时受机器/负载影响）；在固定机器上手动运行。
- 每项取 N 次运行的中位数（并报告最小值）；准备时间（造数据、建图）不计入计时段。
- 对比必须在**同机器、同 Python、同构建配置**下进行；跨机器数字没有可比性。

## 基线记录

跑完后把结果追加到 `BASELINE.md`（新小节：日期 + commit + 环境 + 表格）。性能相关改动（Rust 渲染路径、py_to_vec 转换、colormap、legend 布局等）后重跑对比：**中位数回退 >10% 应调查原因**，显著优化则更新基线并注明收益。

## 工作负载说明

| 项 | 测的路径 |
|---|---|
| import_overhead | 扩展模块加载（完整 import − 裸解释器启动，子进程法，含启动噪声） |
| plot_Nk | `ax.plot` 数据转换（Python 序列 → Rust Vec）+ 元素追加（渲染延迟） |
| savefig_*_png | 渲染 + SSAA 超采样 + PNG 编码（同一 fig 重复保存；legend/mathtext 变体分别测图例与 mathtext 渲染成本） |
| scatter_perpoint_Nk | 逐点着色散点批量路径（scatter_multi，"零 Python 循环"设计目标） |
| colormap_hex_100k | 纯 Rust colormap 查表吞吐 |

## matplotlib 对照（可选，未来）

核心卖点是"高性能 vs matplotlib"。需要对照时：

```bash
uv pip install --python .venv/bin/python matplotlib
```

然后扩展 `bench_core.py` 增加同工作负载的 mpl 计时（`matplotlib.use("Agg")`、同 dpi、同数据），输出对比列。当前 `.venv` 未安装 matplotlib，基线只记录 rsplotlib 绝对值。