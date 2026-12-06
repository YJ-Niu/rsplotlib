"""SVG Line alpha injection 回归（第十九批，2026-12-06）—— P0-10 gap 修复。

对照 P0-10 行（gap 表）："SVG 输出忽略线 alpha（plotters SVG 无
stroke-opacity 通道）"——探针实证：alpha=0.5 Line → SVG 全 opacity="1"。
修复 = 后处理注入镜像 dash injection：render_polyline SVG 分支 alpha<1
时记录 (stroke_hex, x0, y0, alpha)（SVG_ALPHA_INJECTS thread-local 三件套
clear/take/push——独立 thread_local! 块）→ render_svg_string 注入
stroke-opacity（"{:.3}" 格式——幂等：已注入跳过）——stroke-opacity 对
opacity 优先（SVG 语义——fill="none" 仅影响描边）。
- 钩子覆盖 = render_polyline 全部调用点（Line 臂 1745/1754/1772——dash
  bitmap/dash SVG/非 dash——Line 族专属——P0-10 主路径）。
- 顺延（记录）：imshow alpha（render_image_smooth RGBAColor——像素缓冲
  机制）、annotate 箭头 alpha（mix style——plotters SVG mix 行为另探针）、
  scatter marker alpha（draw_marker mix 机制）。
- PNG 路径零变化（bitmap = draw_thick_polyline_aa——AA coverage × alpha
  完整——injection 不参与）。
"""
import pytest

import rsplotlib.pyplot as plt


def _svg(fig, path):
    fig.savefig(str(path))
    return path.read_text()


class TestSvgAlphaInjection:
    def test_alpha_line_svg_stroke_opacity(self, tmp_path):
        # alpha=0.5 Line → SVG 含 stroke-opacity="0.500"（值断言）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], alpha=0.5, color='red')
        svg = _svg(fig, tmp_path / "a.svg")
        assert 'stroke-opacity="0.500"' in svg

    def test_alpha_1_no_injection_guard(self, tmp_path):
        # alpha=1（默认）→ 无 stroke-opacity（字节守卫——零变化）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], color='red')
        svg = _svg(fig, tmp_path / "d.svg")
        assert 'stroke-opacity' not in svg

    def test_multiple_alpha_lines(self, tmp_path):
        # 多 alpha 线 → 各自注入（0.5 + 0.3——锚点可区分：色/首点）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], alpha=0.5, color='red')
        ax.plot([0, 1], [1, 0], alpha=0.3, color='blue')
        svg = _svg(fig, tmp_path / "m.svg")
        assert 'stroke-opacity="0.500"' in svg
        assert 'stroke-opacity="0.300"' in svg

    def test_dash_plus_alpha_combined(self, tmp_path):
        # dash + alpha → stroke-dasharray + stroke-opacity 双注入（同 tag
        # 锚点兼容——插入点同但属性异）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], alpha=0.5, linestyle='--', color='red')
        svg = _svg(fig, tmp_path / "da.svg")
        assert 'stroke-dasharray' in svg
        assert 'stroke-opacity="0.500"' in svg

    def test_alpha_png_path_zero_change(self, tmp_path):
        # PNG 路径零变化（bitmap AA 完整——injection 不参与——smoke）
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], alpha=0.5, color='red')
        p = tmp_path / "a.png"
        fig.savefig(str(p), dpi=60)
        assert p.exists() and p.stat().st_size > 0

    def test_alpha_fine_value(self, tmp_path):
        # 精细值 alpha=0.05 → stroke-opacity="0.050"
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], alpha=0.05, color='red')
        svg = _svg(fig, tmp_path / "f.svg")
        assert 'stroke-opacity="0.050"' in svg

    def test_grid_no_contamination_guard(self, tmp_path):
        # 网格线不经 render_polyline → 无 stroke-opacity 污染（plot
        # alpha=1 无注入——全图守卫）
        fig, ax = plt.subplots()
        ax.grid(True)
        ax.plot([0, 1], [0, 1], color='red')
        svg = _svg(fig, tmp_path / "g.svg")
        assert 'stroke-opacity' not in svg

    def test_semilog_alpha_line(self, tmp_path):
        # semilogx + alpha → 注入（变换路径仍走 Line 族——tx log——plt 层
        # （ax.semilogx OO 方法不存在——既有子集 gap——另记录；plt.semilogx
        # 第二批全 kwargs 直通 plot——alpha 透传确定））
        fig, ax = plt.subplots()
        plt.semilogx([1, 10], [1, 10], alpha=0.4, color='red')
        svg = _svg(fig, tmp_path / "s.svg")
        assert 'stroke-opacity="0.400"' in svg