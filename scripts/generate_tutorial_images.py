#!/usr/bin/env python3
"""批量生成教程图片——运行全部 examples/ 脚本，输出到 docs/public/images/。

用法（仓库根目录）：
    .venv/bin/python scripts/generate_tutorial_images.py          # 全部
    .venv/bin/python scripts/generate_tutorial_images.py ch03     # 单章前缀
    .venv/bin/python scripts/generate_tutorial_images.py --list   # 仅列清单

约定：
- 每个示例脚本自包含（固定 random.seed(42) + 完整 import + savefig 绝对路径）
- 图片输出到 docs/public/images/chXX/<name>.png（dpi=150）
- 生成后 Markdown 中 ![图注](/images/chXX/<name>.png) 即可引用（VitePress public 目录）
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES_DIR = os.path.join(ROOT, 'examples')
IMAGES_DIR = os.path.join(ROOT, 'docs', 'public', 'images')
PY = sys.executable

# 脚本 → 输出图片映射表（与教程 Markdown 引用一致）
MAPPING = [
    # (脚本, 图片相对路径, 说明)
    ('ch02_install_verify.py', 'ch02/install_verify.png', '安装验证最小示例'),
    ('ch03_quick_start.py', 'ch03/quick_start.png', '最小折线图'),
    ('ch04_basic_flow.py', 'ch04/basic_flow.png', '完整绘图流程'),
    ('ch05_line.py', 'ch05/line.png', '折线多序列'),
    ('ch05_scatter_perpoint.py', 'ch05/scatter_perpoint.png', '逐点颜色/大小散点'),
    ('ch05_bar_compare.py', 'ch05/bar_compare.png', 'bar/barh 对比'),
    ('ch06_hist.py', 'ch06/hist.png', '直方图 bins 变体'),
    ('ch06_box_violin.py', 'ch06/box_violin.png', '箱线+小提琴'),
    ('ch06_pie.py', 'ch06/pie.png', '饼图 explode/autopct'),
    ('ch07_imshow_cmap.py', 'ch07/imshow_cmap.png', 'imshow colormap 对比'),
    ('ch07_contour.py', 'ch07/contour.png', 'contour/contourf+clabel'),
    ('ch07_colorbar.py', 'ch07/colorbar.png', 'colorbar 配置'),
    ('ch08_style_compare.py', 'ch08/style_compare.png', '三种样式对比'),
    ('ch08_rcparams.py', 'ch08/rcparams.png', 'rcParams 全局配置'),
    ('ch08_subplots_grid.py', 'ch08/subplots_grid.png', '2×2 子图网格'),
    ('ch09_mathtext.py', 'ch09/mathtext.png', '数学公式渲染'),
    ('ch09_annotate.py', 'ch09/annotate.png', 'annotate+mathtext 标注'),
    ('ch10_cjk_fonts.py', 'ch10/cjk_fonts.png', '中文标题/标签渲染'),
    ('ch11_batch_render.py', 'ch11/batch_render.png', '5 万点批量渲染'),
    ('ch11_hlines_vlines.py', 'ch11/hlines_vlines.png', '批量参考线'),
    ('ch11_zero_copy.py', 'ch11/zero_copy.png', 'rsarray 零拷贝散点'),
    ('ch14_case_vswr.py', 'ch14/case_vswr.png', 'VSWR 扫描分析报告'),
    ('ch14_case_finance.py', 'ch14/case_finance.png', '价格+双均线+波动带'),
    ('ch14_case_dashboard.py', 'ch14/case_dashboard.png', '多子图数据仪表盘'),
]


def main():
    args = sys.argv[1:]
    if not args or args[0] == '--list':
        print(f'映射表（{len(MAPPING)} 项）：')
        for script, img, desc in MAPPING:
            exists = '✓' if os.path.exists(os.path.join(IMAGES_DIR, img)) else '待生成'
            print(f'  [{exists}] examples/{script} → /images/{img}  # {desc}')
        return

    prefix = args[0]
    selected = [(s, i, d) for s, i, d in MAPPING if prefix in s or prefix in i]
    if not selected:
        print(f'无匹配 "{prefix}" 的条目（--list 查看全表）')
        return

    ok, fail = 0, []
    for script, img, desc in selected:
        src = os.path.join(EXAMPLES_DIR, script)
        if not os.path.exists(src):
            fail.append((script, '脚本不存在'))
            continue
        r = subprocess.run([PY, src], capture_output=True, text=True, cwd=ROOT)
        if r.returncode == 0 and os.path.exists(os.path.join(IMAGES_DIR, img)):
            ok += 1
            print(f'  ✓ {script} → {img}')
        else:
            err = (r.stderr or r.stdout or '').strip().split('\n')[-1][:80] if (r.stderr or r.stdout) else 'unknown'
            fail.append((script, err))
            print(f'  ✗ {script}: {err}')

    print(f'\n完成: {ok}/{len(selected)} 成功' + (f', {len(fail)} 失败' if fail else ''))
    if fail:
        sys.exit(1)


if __name__ == '__main__':
    main()