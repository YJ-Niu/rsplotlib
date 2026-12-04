"""冒烟测试：基础渲染管线（移植自 ci/smoke_test.py，补充断言）。

前置：先 ./build_wheel.sh 构建并安装 wheel 到 .venv。
运行：.venv/bin/python -m pytest testing/ -v
"""

import rsplotlib
import rsplotlib.pyplot as plt

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def test_version():
    assert isinstance(rsplotlib.__version__, str) and rsplotlib.__version__


def test_subplots_plot_mathtext_savefig(tmp_path):
    """基础管线：subplots → plot(mathtext) → legend → 数学标注 → tight_layout → savefig。"""
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], label=r"$\sqrt{x^2}$")
    ax.legend()
    ax.plot([0, 2, 3], label=r"$\sqrt{x^2}$")
    ax.set_xlabel(r"$\Delta_i^j$", fontsize=20)
    ax.set_ylabel(r"$\Delta_{i+1}^j$", fontsize=20)
    ax.set_title(
        r"$\Delta_i^j \hspace{0.4} \mathrm{versus} \hspace{0.4} "
        r"\Delta_{i+1}^j$",
        fontsize=20,
    )
    tex = r"$\mathcal{R}\prod_{i=\alpha_{i+1}}^\infty a_i\sin(2 \pi f x_i)$"
    ax.text(1, 1.6, tex, fontsize=20, va="bottom")
    ax.text(0.5, 2, r"$\sqrt{x^2}$", fontsize=20, va="bottom")
    fig.tight_layout()
    out = tmp_path / "smoke.png"
    fig.savefig(str(out), dpi=80)
    assert out.exists()
    assert out.stat().st_size > 0
    assert out.read_bytes()[:8] == _PNG_MAGIC


def test_pyplot_state_flow(tmp_path):
    """pyplot 状态流：figure → plot → savefig。"""
    plt.figure()
    plt.plot([1, 2, 3], [2, 4, 1])
    out = tmp_path / "state.png"
    plt.savefig(str(out), dpi=80)
    assert out.exists()
    assert out.stat().st_size > 0
    assert out.read_bytes()[:8] == _PNG_MAGIC