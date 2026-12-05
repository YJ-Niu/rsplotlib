#!/usr/bin/env python3
"""rsplotlib 性能基准 — 核心热路径绝对耗时测量，供跨版本回归对比。

用法:
    .venv/bin/python benchmarks/bench_core.py                 # 打印表格
    .venv/bin/python benchmarks/bench_core.py --json out.json # 另存 JSON（归档用）

设计说明:
- 不是 pytest 测试、不进 CI（耗时受机器/负载影响）；在固定机器上手动运行。
- 每项取 N 次运行的中位数（并报告最小值）以降低噪声；准备时间不计入计时段。
- 只测 rsplotlib 自身；matplotlib 对照为可选扩展（见 benchmarks/README.md）。
- 基线记录: benchmarks/BASELINE.md（改动后重跑，按日期追加新小节对比）。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

import rsplotlib
from rsplotlib import rsplotlib as _rs
import rsplotlib.pyplot as plt


def _stats(times_ms):
    return {
        "median_ms": round(statistics.median(times_ms), 3),
        "min_ms": round(min(times_ms), 3),
        "iters": len(times_ms),
    }


def _timed(fn, iters):
    times = []
    for _ in range(iters):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    return _stats(times)


def _line_data(n):
    x = [i * 0.01 for i in range(n)]
    y = [math.sin(i * 0.01) for i in range(n)]
    return x, y


def bench_import_overhead():
    """扩展模块加载开销 = 完整 import 时间 − 裸解释器启动（子进程法，各测一次）。"""

    def _run(code):
        t0 = time.perf_counter()
        subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
        return (time.perf_counter() - t0) * 1000.0

    bare = _run("pass")
    full = _run("import rsplotlib")
    return {
        "median_ms": round(full - bare, 3),
        "min_ms": round(full - bare, 3),
        "iters": 1,
        "note": f"bare={bare:.1f}ms full={full:.1f}ms（差值含解释器启动噪声）",
    }


def bench_plot(n, iters):
    """ax.plot 数据路径：Python 序列 → Rust Vec 转换 + 元素追加（渲染延迟到 savefig）。"""
    x, y = _line_data(n)
    fig, ax = plt.subplots()
    try:
        return _timed(lambda: ax.plot(x, y), iters)
    finally:
        plt.close()


def bench_savefig_png(n, iters, extras=None):
    """savefig 渲染路径：plot 等准备不计时，只计 savefig（同一 fig 重复保存）。

    extras: None=纯折线 | 'legend'=带图例 | 'mathtext'=带 mathtext 标题与文本
    """
    x, y = _line_data(n)
    tmpdir = tempfile.mkdtemp(prefix="rsbench_")
    path = os.path.join(tmpdir, f"fig_{n}.png")
    fig, ax = plt.subplots()
    ax.plot(x, y)
    if extras == "legend":
        ax.legend(["line"])
    elif extras == "mathtext":
        ax.set_title(r"$\Delta_i^j \; \sqrt{x^2}$", fontsize=16)
        ax.text(0.1, 0.9, r"$\mathcal{R}\prod a_i\sin(2\pi f x)$", fontsize=14)
    try:
        return _timed(lambda: fig.savefig(path, dpi=100), iters)
    finally:
        plt.close()
        shutil.rmtree(tmpdir, ignore_errors=True)


def bench_scatter_perpoint(n, iters):
    """逐点着色散点（scatter_multi 批量路径，"零 Python 循环"设计目标的主战场）。"""
    x, y = _line_data(n)
    colors = [(i % 1000) / 1000.0 for i in range(n)]
    fig, ax = plt.subplots()
    try:
        return _timed(lambda: ax.scatter(x, y, c=colors, cmap="viridis"), iters)
    finally:
        plt.close()


def bench_colormap_hex(n, iters):
    """纯 Rust colormap 查表吞吐（colormap_hex pyfunction）。"""
    vals = [(i % 1000) / 1000.0 for i in range(n)]
    return _timed(lambda: _rs.colormap_hex(vals, "viridis"), iters)


def main():
    ap = argparse.ArgumentParser(description="rsplotlib 性能基准")
    ap.add_argument("--json", metavar="PATH", help="把结果写入 JSON 文件")
    args = ap.parse_args()

    print(
        f"rsplotlib {rsplotlib.__version__} | Python {platform.python_version()}"
        f" | {platform.system()} {platform.machine()}"
    )
    print(f"{'workload':<26}{'median(ms)':>12}{'min(ms)':>10}{'iters':>7}")
    print("-" * 55)

    results = {}

    def record(name, stats):
        results[name] = stats
        print(f"{name:<26}{stats['median_ms']:>12}{stats['min_ms']:>10}{stats['iters']:>7}")

    record("import_overhead", bench_import_overhead())
    record("plot_1k", bench_plot(1_000, 50))
    record("plot_10k", bench_plot(10_000, 20))
    record("plot_100k", bench_plot(100_000, 5))
    record("savefig_1k_png", bench_savefig_png(1_000, 20))
    record("savefig_1k_legend", bench_savefig_png(1_000, 20, extras="legend"))
    record("savefig_1k_mathtext", bench_savefig_png(1_000, 10, extras="mathtext"))
    record("savefig_100k_png", bench_savefig_png(100_000, 3))
    record("scatter_perpoint_10k", bench_scatter_perpoint(10_000, 10))
    record("scatter_perpoint_100k", bench_scatter_perpoint(100_000, 3))
    record("colormap_hex_100k", bench_colormap_hex(100_000, 10))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rsplotlib": rsplotlib.__version__,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "results": results,
    }
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"\nJSON 已写入: {args.json}")


if __name__ == "__main__":
    main()