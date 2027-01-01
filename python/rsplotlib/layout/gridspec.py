"""rsplotlib.gridspec - Matplotlib GridSpec 兼容接口

提供子图网格布局管理。
底层实现已迁移至 Rust 层，此模块为保持完整 Python 接口的薄包装层。
"""

from .. import rsplotlib as _rs


class GridSpec:
    """GridSpec 布局管理器

    用于在 Figure 中创建子图网格布局。
    底层实现: Rust GridSpec

    Args:
        nrows: 行数
        ncols: 列数
        left: 左边界 (0-1)
        bottom: 下边界 (0-1)
        right: 右边界 (0-1)
        top: 上边界 (0-1)
        wspace: 列间距
        hspace: 行间距
        width_ratios: 列宽比例
        height_ratios: 行高比例
    """

    def __init__(self, nrows=1, ncols=1, left=None, bottom=None, right=None,
                 top=None, wspace=None, hspace=None, width_ratios=None,
                 height_ratios=None, **kwargs):
        # layout 系列实证（complex-layout 等 8+ 脚本）：GridSpec(figure=fig)
        # ——figure 直通记录（Rust GridSpec 无 figure 字段——子图放置经
        # fig.add_subplot(spec) 通道消费，此处吸收避免 TypeError）。
        # 其余未支持 kwargs（minimum_height 等）同样吸收。
        self.figure = kwargs.pop('figure', None)
        if kwargs:
            import warnings as _warnings
            _warnings.warn(
                f"GridSpec: unsupported keyword arguments "
                f"{sorted(kwargs)} ignored (rsplotlib 子集)", stacklevel=2)
        self.nrows = nrows
        self.ncols = ncols
        self.left = left
        self.bottom = bottom
        self.right = right
        self.top = top
        self.wspace = wspace
        self.hspace = hspace
        self.width_ratios = width_ratios or [1] * ncols
        self.height_ratios = height_ratios or [1] * nrows
        self._impl = _rs.GridSpec(nrows, ncols, left, bottom, right, top, wspace, hspace, width_ratios, height_ratios)

    def __getitem__(self, key):
        """支持 gs[row, col] 和 gs[row_start:row_end, col_start:col_end] 语法

        底层实现: Rust GridSpec.__getitem__

        Returns:
            SubplotSpec: 子图定位器

        mpl 索引形态补全（transforms-hist 系列实证：真 mpl 3.11.2 的
        SubplotSpec._from_subplot_args 调 gs[i-1:j]（int:slice 混合）与
        gs[i, j]（tuple）——Rust GridSpec.__getitem__ 仅收 (row, col) tuple
        致 "GridSpec indices must be tuples"。Python 层归一：int → (int, 0)
        占位、slice → 起止解析、tuple 内混合形态逐项归一后再走 Rust。
        """
        def _norm_part(p, is_row, n):
            # slice/int 归一为 (start, stop) 整数对（负索引/None 解析）
            if isinstance(p, slice):
                start, stop, step = p.indices(n)
                if step != 1 or stop - start != 1:
                    # 多格/反向切片：Rust 不支持——取首格占位（子集）
                    pass
                return start, stop
            if isinstance(p, int):
                if p < 0:
                    p += n
                return p, p + 1
            raise TypeError(f"GridSpec index part {p!r} not int/slice")

        if isinstance(key, tuple):
            nr, nc = self.nrows, self.ncols
            parts = []
            for idx, p in enumerate(key):
                parts.append(_norm_part(p, idx == 0, nr if idx == 0 else nc))
            if len(parts) == 1:
                key = (parts[0][0], 0, parts[0][1], 0) if False else (parts[0][0], parts[0][1])
            elif len(parts) == 2:
                key = (parts[0][0], parts[1][0])
            else:
                key = tuple(p[0] for p in parts)
        elif isinstance(key, int):
            if key < 0:
                key += self.nrows
            key = (key, key + 1)
        elif isinstance(key, slice):
            start, stop, _ = key.indices(self.nrows)
            key = (start, stop)
        result = self._impl.__getitem__(key)
        # 将 Rust SubplotSpec 包装为 Python SubplotSpec
        return SubplotSpec._from_rust(result)

    def get_subplot_params(self, figure=None):
        """获取子图布局参数"""
        return {
            'left': self.left,
            'bottom': self.bottom,
            'right': self.right,
            'top': self.top,
            'wspace': self.wspace,
            'hspace': self.hspace,
        }

    # ---- mpl GridSpec 接口补全（transforms-hist 系列实证：真 mpl 3.11.2 的
    # gridspec.GridSpec._check_gridspec_exists 调 ax.get_gridspec().get_geometry()
    # 与 .get_topmost_subplotspec()——rsplotytest GridSpec 此前无这些方法致
    # AttributeError，mpl_toolkits.axisartist/floating_axes 链全断）。
    # 语义对齐真 mpl：get_geometry 返回 (nrows, ncols)；get_topmost_subplotspec
    # 返回最顶层 SubplotSpec（无嵌套时即自身占位 spec）。
    def get_geometry(self):
        """返回网格维度 (nrows, ncols)（mpl GridSpec.get_geometry 同款）。"""
        return (self.nrows, self.ncols)

    def get_topmost_subplotspec(self):
        """返回最顶层 SubplotSpec（mpl 同款；rsplotytest 无嵌套 subgridspec——
        返回 (0,0) 占位 spec，其 get_gridspec() 回本对象）。"""
        return SubplotSpec(self, 0, 1, 0, 1)

    def get_subplotspec_list(self):
        """行主序返回全部 SubplotSpec（mpl GridSpec.get_subplotspec_list）。"""
        return [SubplotSpec(self, i, i + 1, j, j + 1)
                for i in range(self.nrows) for j in range(self.ncols)]

    def get_gridshape(self):
        """返回 (nrows, ncols)（mpl 同 get_geometry 别名）。"""
        return (self.nrows, self.ncols)

    def get_width_ratios(self):
        """列宽比例列表（mpl GridSpec.get_width_ratios）。"""
        return list(self.width_ratios)

    def get_height_ratios(self):
        """行高比例列表（mpl GridSpec.get_height_ratios）。"""
        return list(self.height_ratios)

    @staticmethod
    def _from_subplot_args(fig, args):
        """mpl SubplotSpec._from_subplot_args 同款（gridspec.py:588 实证
        _check_gridspec_exists 调用链）：解析 add_subplot 位置参为 (gs, spec)。
        子集：仅处理 int/int 与 int 形态（rs_test shim 消费面）。"""
        if len(args) == 1 and isinstance(args[0], int):
            # add_subplot(N)：N 网格自动
            side = int(args[0] ** 0.5)
            while side * (side + 1) < args[0]:
                side += 1
            nrows = side
            ncols = args[0] // side if args[0] % side == 0 else side + 1
            gs = GridSpec(nrows, ncols, figure=fig)
            idx = args[0] - 1
            return gs, SubplotSpec(gs, idx // ncols, idx // ncols + 1,
                                   idx % ncols, idx % ncols + 1)
        if len(args) >= 2:
            num1, num2 = int(args[0]), int(args[1])
            gs = GridSpec(num1, num2, figure=fig)
            if len(args) == 3:
                return gs, SubplotSpec(gs, int(args[2] if len(args) > 2 else 0),
                                       1, 0, 1)
            return gs, SubplotSpec(gs, 0, 1, 0, 1)
        gs = GridSpec(1, 1, figure=fig)
        return gs, SubplotSpec(gs, 0, 1, 0, 1)

    def tight_layout(self, figure=None, renderer=None, pad=1.08, h_pad=None, w_pad=None, rect=None):
        """自动调整布局"""
        self._impl.tight_layout(figure, renderer)


class SubplotSpec:
    """子图定位器

    底层实现: Rust SubplotSpec
    """

    def __init__(self, gridspec, row_start=0, row_end=1, col_start=0, col_end=1):
        self.gridspec = gridspec
        self.row_start = row_start
        self.row_end = row_end
        self.col_start = col_start
        self.col_end = col_end
        # 2026-12-20 修复（irregular_layout 位置重叠）：兼容 Rust GridSpec 与 Python
        # GridSpec 两种形态——Rust 侧 nrows/ncols 是 #[pyo3(get)] 字段（小写），
        # Python 包装类也是小写 self.nrows/self.ncols。此前 getattr(Rust spec, 'nrows')
        # 失败（Rust 字段名是 nrows 但 pyo3 get 暴露为小写——实际可访问；真正问题是
        # gridspec=None 分支 num_rows=row_end.max(1) 丢正确维度）。统一 getattr 容错。
        if gridspec is not None:
            self.numRows = getattr(gridspec, 'nrows', max(row_end, 1))
            self.numCols = getattr(gridspec, 'ncols', max(col_end, 1))
        else:
            self.numRows = max(row_end, 1)
            self.numCols = max(col_end, 1)
        self.rowStart = row_start
        self.rowStop = row_end
        self.colStart = col_start
        self.colStop = col_end
        # 创建 Rust 实现
        if gridspec is not None:
            self._impl = _rs.SubplotSpec(gridspec._impl, row_start, row_end, col_start, col_end)
        else:
            self._impl = _rs.SubplotSpec(None, row_start, row_end, col_start, col_end)

    @classmethod
    def _from_rust(cls, rust_spec):
        """从 Rust SubplotSpec 创建 Python 包装"""
        instance = cls.__new__(cls)
        instance._impl = rust_spec
        instance.numRows = rust_spec.numRows
        instance.numCols = rust_spec.numCols
        instance.rowStart = rust_spec.rowStart
        instance.rowStop = rust_spec.rowStop
        instance.colStart = rust_spec.colStart
        instance.colStop = rust_spec.colStop
        instance.row_start = rust_spec.rowStart
        instance.row_end = rust_spec.rowStop
        instance.col_start = rust_spec.colStart
        instance.col_end = rust_spec.colStop
        instance.gridspec = None  # 简化处理
        return instance

    def get_position(self, figure):
        """返回子图位置 (left, bottom, width, height)

        底层实现: Rust SubplotSpec.get_position
        """
        return self._impl.get_position(figure)

    def get_grid_span(self):
        """返回网格跨度"""
        return (self.rowStart, self.rowStop, self.colStart, self.colStop)

    # ---- mpl SubplotSpec 接口补全（transforms-hist 系列实证：真 mpl 3.11.2 的
    # gridspec._check_gridspec_exists 在 get_topmost_subplotspec() 后调
    # .get_gridspec()——rsplotytest SubplotSpec 此前无 get_gridspec 致
    # AttributeError，mpl_toolkits.axisartist/floating_axes 链全断）。
    def get_gridspec(self):
        """返回所属 GridSpec（mpl SubplotSpec.get_gridspec 同款）。"""
        return self.gridspec

    def get_topmost_subplotspec(self):
        """返回最顶层 SubplotSpec（无嵌套 subgridspec——即自身；mpl 同款）。"""
        return self

    def get_row_span(self):
        """返回 (row_start, row_stop)（mpl SubplotSpec.get_row_span）。"""
        return (self.rowStart, self.rowStop)

    def get_col_span(self):
        """返回 (col_start, col_stop)（mpl SubplotSpec.get_col_span）。"""
        return (self.colStart, self.colStop)

    def get_rows(self):
        """返回占据的行索引元组（mpl SubplotSpec.get_rows）。"""
        return tuple(range(self.rowStart, self.rowStop))

    def get_cols(self):
        """返回占据的列索引元组（mpl SubplotSpec.get_cols）。"""
        return tuple(range(self.colStart, self.colStop))


# 便利函数
def GridSpecFromSubplotSpec(nrows, ncols, subplot_spec, **kwargs):
    """从 SubplotSpec 创建 GridSpec"""
    from ..rsplotlib import gridspec_from_subplotspec
    # 参数提取
    left = kwargs.get('left')
    bottom = kwargs.get('bottom')
    right = kwargs.get('right')
    top = kwargs.get('top')
    wspace = kwargs.get('wspace')
    hspace = kwargs.get('hspace')
    width_ratios = kwargs.get('width_ratios')
    height_ratios = kwargs.get('height_ratios')
    rust_gs = gridspec_from_subplotspec(
        nrows, ncols, left=left, bottom=bottom, right=right, top=top,
        wspace=wspace, hspace=hspace, width_ratios=width_ratios,
        height_ratios=height_ratios,
    )
    # 包装为 Python GridSpec
    gs = GridSpec.__new__(GridSpec)
    gs.nrows = nrows
    gs.ncols = ncols
    gs.left = left
    gs.bottom = bottom
    gs.right = right
    gs.top = top
    gs.wspace = wspace
    gs.hspace = hspace
    gs.width_ratios = width_ratios or [1] * ncols
    gs.height_ratios = height_ratios or [1] * nrows
    gs._impl = rust_gs
    return gs
