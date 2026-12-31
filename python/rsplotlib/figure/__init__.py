"""rsplotlib.figure - 图形相关模块"""
from ._defaults import DEFAULT_DPI, DEFAULT_FIGSIZE  # noqa: F401

# Figure 类 re-export（rs_test 6 脚本实证：from rsplotlib.figure import Figure——
# raster-vector / interactive-loupe / multithread / alpha-scatter /
# contour-dropshadow / metropolis）
from ..rsplotlib import Figure, Axes  # noqa: F401
