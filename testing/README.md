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
| `test_pyplot_api.py` | pyplot 接口回归（legend 双参 / 双轨统一 / plt.polar / add_patch 报错 / hlines-vlines 告警） |
| `test_python_batch2.py` | 批次 2 补齐回归（ticker 三类 / Path / rcParams 扩表 / 日期定位器 / Colormap 对象） |
| `test_legend_params.py` | 图例增强参数渲染回归（迁移自 `debug/test_legend_enhanced.py`） |
| `test_tick_text_params.py` | 刻度/文本参数渲染回归（迁移自 `debug/test_tick_text_fixes.py`） |
| `test_legend_layout.py` | 图例布局行为契约（迁移自 `debug/test_legend_orient.py`，锁定"legend 不改轴范围"的 mpl 兼容行为） |

## 约定

- 测试产物一律写 pytest 的 `tmp_path`，不在仓库留文件（`*.png` 也被全局忽略）。
- `.gitignore` 的全局 `test_*.py` 忽略规则不适用于本目录（已在 .gitignore 末尾加 `!testing/test_*.py` 豁免）。
- 新增测试请更新上面的目录表。
- 涉及 API 面的变更，同步核对 `test_api_surface.py` 与 `docs/API_GAP_ANALYSIS.md`（2026-12-05 审计，含 P0-P2 差距清单与补齐路线图）。