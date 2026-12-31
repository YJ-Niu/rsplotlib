#!/usr/bin/env bash
set -euo pipefail

# Build Rust lib into Python wheel using maturin
# Usage: ./build_wheel.sh [--release|--debug] [--out-dir DIR] [--python PYTHON_EXEC]
#
# 跨平台：macOS / Linux 直接运行；Windows 请在 Git Bash 或 WSL 中运行
# （venv 布局会自动切换为 Scripts/python.exe）。

# ========== 从 Cargo.toml 读取元信息 ==========
NAME=$(grep -m1 '^name = ' Cargo.toml | sed 's/name = "\(.*\)"/\1/')
VERSION=$(grep -m1 '^version = ' Cargo.toml | sed 's/version = "\(.*\)"/\1/')

echo "Project: $NAME, Version: $VERSION"

# ========== 同步版本到 pyproject.toml ==========
sed -i.bak "s/^version = \".*\"/version = \"$VERSION\"/" pyproject.toml
rm -f pyproject.toml.bak
echo "  -> pyproject.toml version updated to $VERSION"

# ========== 同步版本到 python/rsplotlib/__init__.py ==========
sed -i.bak "s/^__version__ = \".*\"/__version__ = \"$VERSION\"/" python/rsplotlib/__init__.py 2>/dev/null || true
rm -f python/rsplotlib/__init__.py.bak
echo "  -> python/rsplotlib/__init__.py __version__ updated to $VERSION"

# ========== 检查 cargo 是否可用（maturin 构建需要） ==========
if ! command -v cargo >/dev/null 2>&1; then
  echo "Error: 'cargo' not found in PATH." >&2
  echo "Please install Rust and Cargo from https://rustup.rs/" >&2
  echo "After installation, run: source \$HOME/.cargo/env" >&2
  exit 1
fi

# ========== 依据 rust-toolchain.toml 准备工具链与 clippy 组件 ==========
# 项目用 rust-toolchain.toml 固定了 Rust channel；rustup 会自动据此选择工具链，
# 但构建前的 clippy 检查依赖 clippy 组件，全新环境未必已安装，这里显式补齐。
if [[ -f rust-toolchain.toml ]]; then
  RUST_CHANNEL=$(grep -m1 '^channel *= *' rust-toolchain.toml | sed -E 's/.*"([^"]+)".*/\1/')
  if [[ -n "${RUST_CHANNEL:-}" ]]; then
    echo "Pinned Rust toolchain (rust-toolchain.toml): $RUST_CHANNEL"
    if command -v rustup >/dev/null 2>&1; then
      # 幂等：已安装则为空操作；离线且缺失时失败被忽略，交由后续 clippy 步骤明确报错。
      rustup toolchain install "$RUST_CHANNEL" >/dev/null 2>&1 || true
      rustup component add clippy --toolchain "$RUST_CHANNEL" >/dev/null 2>&1 || true
    else
      echo "  -> rustup not found; using the cargo/clippy already on PATH." >&2
    fi
  fi
fi

RELEASE=true
OUT_DIR="wheelhouse"
SKIP_SMOKE=""
SKIP_TESTS=""

# 如果 wheelhouse 目录存在, 则删除
if [[ -d "$OUT_DIR" ]]; then
  rm -rf "$OUT_DIR"
fi

# Default python executable; may be overridden by --python or positional arg
PYTHON_EXEC="python"
# Flag set when the user explicitly provided a Python executable
PYTHON_EXEC_SET=""

# ========== 平台探测：Windows(Git Bash/MSYS/Cygwin) 的 venv 是 Scripts/ 且解释器带 .exe ==========
case "$(uname -s 2>/dev/null || echo unknown)" in
  MINGW*|MSYS*|CYGWIN*) VENV_BIN=".venv/Scripts"; VENV_PY=".venv/Scripts/python.exe" ;;
  *)                    VENV_BIN=".venv/bin";     VENV_PY=".venv/bin/python" ;;
esac

# 若存在本地 venv 则激活（让其中的 maturin 进入 PATH）；不存在也不报错。
if [[ -f "$VENV_BIN/activate" ]]; then
  # shellcheck source=/dev/null
  source "$VENV_BIN/activate"
fi
while [[ $# -gt 0 ]]; do
  case $1 in
    --release) RELEASE=true; shift ;;
    --debug) RELEASE=false; shift ;;
    --skip-smoke) SKIP_SMOKE=1; shift ;;
    --skip-tests) SKIP_TESTS=1; shift ;;
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    --python) PYTHON_EXEC="$2"; PYTHON_EXEC_SET=1; shift 2 ;;
    *) PYTHON_EXEC="$1"; PYTHON_EXEC_SET=1; shift ;;
  esac
done

# If a local .venv exists and user didn't explicitly set Python, prefer it
if [[ -f "$VENV_PY" && -z "$PYTHON_EXEC_SET" ]]; then
  PYTHON_EXEC="$VENV_PY"
fi

# Ensure chosen Python executable exists or is runnable
if ! command -v "$PYTHON_EXEC" >/dev/null 2>&1 && [[ ! -x "$PYTHON_EXEC" && ! -f "$PYTHON_EXEC" ]]; then
  echo "Error: Python executable '$PYTHON_EXEC' not found or not executable." >&2
  exit 1
fi

# Prefer a maturin on PATH, otherwise try running maturin via the chosen Python
if command -v maturin >/dev/null 2>&1; then
  MATURIN_MODE="path"
elif "$PYTHON_EXEC" -c "import maturin" >/dev/null 2>&1; then
  MATURIN_MODE="python-module"
else
  echo "Error: maturin not found. Install it in your chosen Python (e.g. '$PYTHON_EXEC -m pip install maturin')." >&2
  exit 1
fi

# ========== 构建前的 Fmt 静态检查（-check：任何错误都当作错误） ==========
echo "Running fmt checks (cargo fmt --all -- --check) ..."
if ! cargo fmt --all -- --check; then
  echo "Error: fmt checks failed. Fix the warnings above before building." >&2
  exit 1
fi
echo "  -> fmt checks passed."

# ========== 构建前的 Clippy 静态检查（-D warnings：任何告警都当作错误） ==========
echo "Running clippy checks (cargo clippy --all-targets -- -D warnings) ..."
if ! cargo clippy --all-targets -- -D warnings; then
  echo "Error: clippy checks failed. Fix the warnings above before building." >&2
  exit 1
fi
echo "  -> clippy checks passed."

BUILD_ARGS=()
# maturin build 默认就是 debug profile，只有 release 时才传 --release
if $RELEASE; then BUILD_ARGS+=(--release); fi

mkdir -p "$OUT_DIR"
echo "Building wheel into $OUT_DIR using $PYTHON_EXEC (release=$RELEASE)"
if [[ "$MATURIN_MODE" == "path" ]]; then
  # set -u 下空数组展开会触发 unbound variable；用 +"${arr[@]}" 语法兼容空数组
  if [[ ${#BUILD_ARGS[@]} -gt 0 ]]; then
    maturin build "${BUILD_ARGS[@]}" -o "$OUT_DIR" -i "$PYTHON_EXEC"
  else
    maturin build -o "$OUT_DIR" -i "$PYTHON_EXEC"
  fi
else
  # run maturin as a module under the chosen Python
  if [[ ${#BUILD_ARGS[@]} -gt 0 ]]; then
    "$PYTHON_EXEC" -m maturin build "${BUILD_ARGS[@]}" -o "$OUT_DIR" -i "$PYTHON_EXEC"
  else
    "$PYTHON_EXEC" -m maturin build -o "$OUT_DIR" -i "$PYTHON_EXEC"
  fi
fi

# Locate the built wheel and install it into the local venv
WHEEL=$(ls -t "$OUT_DIR"/*.whl 2>/dev/null | head -n1 || true)
if [[ -n "$WHEEL" && -f "$WHEEL" ]]; then
  echo "Wheel built: $WHEEL"
  if [[ -f "$VENV_PY" ]]; then
    echo "Installing into .venv ..."
    # --no-deps：本地 wheel 已含全部绑定代码，无需重新解析依赖。
    # 优先用 uv（显式 --python 指向本 venv，避免依赖是否已 activate）；无 uv 时回退到 pip。
    if command -v uv >/dev/null 2>&1; then
      uv pip install --python "$VENV_PY" --reinstall --no-deps "$WHEEL"
    else
      "$VENV_PY" -m pip install --force-reinstall --no-deps "$WHEEL"
    fi
    echo "Installed into .venv successfully."
  else
    echo "Warning: .venv not found; skip install. Wheels available in $OUT_DIR" >&2
  fi
else
  echo "Warning: no .whl file found in $OUT_DIR; skip install." >&2
fi

# ========== Smoke test：验证新 wheel 的导入与最小绘图闭环 ==========
# 条件：未指定 --skip-smoke、本地 venv 存在且 wheel 已构建。
# 内容：版本一致性检查 + plot/scatter/legend → PNG 与 SVG 输出（临时文件，跑完即删）。
if [[ -z "$SKIP_SMOKE" && -f "$VENV_PY" && -n "${WHEEL:-}" && -f "$WHEEL" ]]; then
  echo "Running smoke test ..."
  # 注意：macOS 的 mktemp 不支持后缀参数（随机串会追加在扩展名之后），
  # 所以用临时目录 + 固定文件名，保证 savefig 能从扩展名识别格式。
  SMOKE_DIR=$(mktemp -d -t rsplotlib_smoke_XXXXXX)
  SMOKE_PNG="$SMOKE_DIR/smoke.png"
  SMOKE_SVG="$SMOKE_DIR/smoke.svg"
  SMOKE_OK=false
  if "$VENV_PY" - "$VERSION" "$SMOKE_PNG" <<'PYEOF'
"""构建后 smoke test：导入新 wheel 并跑最小绘图闭环。"""
import os
import sys

version, out_png = sys.argv[1], sys.argv[2]

import rsplotlib

assert rsplotlib.__version__ == version, (
    f"version mismatch: installed={rsplotlib.__version__}, expected={version}"
)

from rsplotlib import pyplot as plt

fig, ax = plt.subplots(figsize=(4, 3))
ax.plot([1, 2, 3], [2, 4, 6], label="line")
ax.scatter([1, 2, 3], [1, 2, 1])
ax.set_title("smoke test")
ax.legend()
fig.savefig(out_png, dpi=100)
assert os.path.getsize(out_png) > 0, "empty png output"

out_svg = os.path.splitext(out_png)[0] + ".svg"
fig.savefig(out_svg, dpi=100)
assert os.path.getsize(out_svg) > 0, "empty svg output"

print(f"  -> import/plot/savefig(png,svg) OK (v{rsplotlib.__version__})")
PYEOF
  then
    SMOKE_OK=true
  fi
  rm -rf "$SMOKE_DIR"
  if ! $SMOKE_OK; then
    echo "Error: smoke test failed. The freshly built wheel is broken." >&2
    exit 1
  fi
  echo "  -> smoke test passed."
elif [[ -z "$SKIP_SMOKE" && -n "${WHEEL:-}" && -f "$WHEEL" ]]; then
  echo "Warning: .venv not found; skip smoke test." >&2
fi

# ========== 测试套件：testing/ 全量 pytest ==========
# 条件：未指定 --skip-tests、本地 venv 存在且 venv 内有 pytest。
# pytest 缺失时给出警告跳过（纯构建场景不因缺测试依赖而失败）。
if [[ -z "$SKIP_TESTS" && -f "$VENV_PY" ]]; then
  if "$VENV_PY" -c "import pytest" >/dev/null 2>&1; then
    echo "Running test suite (pytest testing/) ..."
    if ! "$VENV_PY" -m pytest testing/ -q; then
      echo "Error: test suite failed. See pytest output above." >&2
      exit 1
    fi
  else
    echo "Warning: pytest not installed in venv; skip test suite." >&2
  fi
fi

echo "Done."