class PathCollection:
    def __init__(self, paths, sizes=None, linewidths=None, linewidth=None,
                 facecolors=None, facecolor=None, edgecolors=None,
                 edgecolor=None, ec=None, fc=None, alpha=None,
                 antialiased=True, zorder=None, offsets=None,
                 transOffset=None, array=None, cmap=None, **kwargs):
        self.paths = paths
        # scatter style attribute recording (written by module-level scatter
        # handle fallback path; consumed by legend_elements subset --
        # elegant-scatter.py:45,67 usage evidence).
        # mpl 风格构造 kwargs 吸收（reference/collection.py:193-200 实证：
        # PathCollection(paths, sizes=None, linewidths=1.0, facecolors=...,
        # edgecolor="black", offsets=..., transOffset=ax.transData)——此前
        # 仅 paths 位置参致 "unexpected keyword argument 'sizes'" TypeError）。
        self.sizes = sizes
        self.offsets = offsets
        self.transOffset = transOffset  # 吸收忽略（子集：无变换通道）
        self.cmap = cmap
        self.array = array
        self.facecolors = (facecolors if facecolors is not None
                           else facecolor or fc if fc is not None else kwargs.get('fc'))
        self.edgecolors = (edgecolors if edgecolors is not None
                           else edgecolor or ec if ec is not None else kwargs.get('ec'))
        self.linewidths = (linewidths if linewidths is not None
                           else linewidth if linewidth is not None else kwargs.get('lw'))
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_zorder(self, zorder):
        self.zorder = zorder

    # ---- mpl 集合通用 API（与 Line/Poly/Circle 对齐——渲染接线与样式
    # 更新消费面；collection.py 后续批次可能调用）----
    def set_sizes(self, sizes):
        self.sizes = sizes
        return None

    def get_sizes(self):
        return getattr(self, 'sizes', None)

    def set_offsets(self, offsets, transform=None):
        self.offsets = offsets
        if transform is not None:
            self.transOffset = transform
        return None

    def get_offsets(self):
        return getattr(self, 'offsets', None)

    def set_array(self, A):
        self.array = A
        return None

    def get_array(self):
        return getattr(self, 'array', None)

    def set_cmap(self, cmap):
        self.cmap = cmap
        return None

    def get_cmap(self):
        return getattr(self, 'cmap', None)

    def set_facecolors(self, colors):
        self.facecolors = colors
        return None

    def set_edgecolors(self, colors):
        self.edgecolors = colors
        return None

    def set_linewidths(self, lw):
        self.linewidths = lw
        return None

    def set_alpha(self, alpha):
        self.alpha = alpha
        return None

    # ---- clip_path 接线（layout-weird.py:70 / polygon-clipping / dungeon /
    # stamp 等实证：scatter 返回的 PathCollection 需 set_clip_path(patch)
    # 与 get_clip_path()）——记录到实例属性，Rust 渲染管线 clip 通道未
    # 接线（子集：不崩即可，clip 语义由消费方布局自保证）。
    def set_clip_path(self, path, transform=None):
        self._clip_path = (path, transform)
        return None

    def get_clip_path(self):
        return getattr(self, '_clip_path', None)

    def set_clip_on(self, clip_on):
        self._clip_on = bool(clip_on)
        return None

    def get_clip_on(self):
        return getattr(self, '_clip_on', True)

    def get_offset(self):
        return getattr(self, 'offsets', None)

    def set_offsets(self, offsets, transform=None):
        self.offsets = offsets
        return None

    def set_array(self, A):
        self.array = A
        return None

    def get_array(self):
        return getattr(self, 'array', None)

    def set_sizes(self, sizes):
        self.sizes = sizes
        return None

    def get_sizes(self):
        return getattr(self, 'sizes', None)

    def legend_elements(self, prop=None, num=None, alpha=None, **kwargs):
        """mpl PathCollection.legend_elements compatible subset.

        elegant-scatter.py:45,67 evidence, two call shapes:
        - legend_elements(num=3, prop="sizes", alpha=1, markeredgewidth=...,
          markeredgecolor=..., markerfacecolor=...)   # size legend
        - legend_elements(markeredgewidth=0.0, markeredgecolor="black")  # color legend

        Returns (handles, labels) tuple:
        - prop="sizes": num size legend handles (Line2D-style stubs carrying
          marker attributes for plt.legend), labels are size value strings
          (sampled evenly from the sizes sequence).
        - prop=None/other: single-element color legend handle (cmap/facecolor
          channel), labels are generic placeholder class labels ("0", "1").

        Subset limitation: handles are Line2D-style stubs (markersize/
        facecolor/edgecolor attribute recording), not real render primitives;
        labels carry no data-driven class values (data classes not wired).
        """
        def _stub_handle(**style):
            class _LegendStub:
                pass
            h = _LegendStub()
            h.markersize = float(style.get('markersize', 6.0))
            h.markeredgecolor = style.get('markeredgecolor', 'black')
            h.markeredgewidth = float(style.get('markeredgewidth', 0.0))
            h.markerfacecolor = style.get('markerfacecolor', 'white')
            h.alpha = alpha if alpha is not None else 1.0
            h._legend_handle = True
            return h

        if prop in ('sizes', 's'):
            n = int(num) if num else 3
            sizes = getattr(self, 'sizes', None)
            if sizes is not None:
                try:
                    if hasattr(sizes, 'tolist'):
                        sizes = sizes.tolist()
                    sv = sorted(set(float(v) for v in sizes))
                    if len(sv) < n:
                        sv = sv + [sv[-1] + (sv[-1] - sv[-2] if len(sv) > 1 else 1.0) * i
                                  for i in range(1, n - len(sv) + 1)]
                    picks = [sv[round(i * (len(sv) - 1) / max(1, n - 1))] for i in range(n)]
                except Exception:
                    picks = [6.0, 12.0, 24.0][:n]
            else:
                picks = [6.0, 12.0, 24.0][:n]
            handles = []
            labels = []
            for v in picks:
                h = _stub_handle(markersize=v,
                               markeredgewidth=kwargs.get('markeredgewidth', 0.0),
                               markeredgecolor=kwargs.get('markeredgecolor', 'black'),
                               markerfacecolor=kwargs.get('markerfacecolor', 'white'))
                handles.append(h)
                labels.append(f"{v:g}")
            return handles, labels

        handles = [_stub_handle(
            markeredgewidth=kwargs.get('markeredgewidth', 0.0),
            markeredgecolor=kwargs.get('markeredgecolor', 'black'),
            markerfacecolor=kwargs.get('markerfacecolor', 'white'))]
        labels = ['0', '1'][:max(1, int(num or 2))]
        return handles, labels


class LineCollection:
    def __init__(self, segments, colors=None, color=None, edgecolor=None,
                 ec=None, facecolor=None, fc=None, linewidths=None,
                 linewidth=None, linestyle=None, alpha=None, antialiaseds=None,
                 zorder=None, **kwargs):
        self.segments = segments
        # mpl 别名族（windmap 实证 color=/linewidth=；collection.py:42 实证
        # edgecolor=）：复数形式未指定时以单数/别名形式为源。LineCollection
        # 渲染走描边通道——edgecolor/ec → colors 语义对齐；facecolor/fc 对
        # 线段无意义但吸收不崩（子集记录）。
        if color is not None and colors is None:
            colors = color
        _ec_alias = edgecolor if edgecolor is not None else ec
        if _ec_alias is not None and colors is None:
            colors = _ec_alias
        if linewidth is not None and linewidths is None:
            linewidths = linewidth
        self.colors = colors
        self.linewidths = linewidths
        self.linestyle = linestyle
        self.alpha = alpha
        self.antialiaseds = antialiaseds
        self.zorder = zorder
        self.cmap = None
        self.vmin = None
        self.vmax = None
        # 第十六批：数组数据源（mpl set_array@2362——标量序列 → cmap 查色；
        # add-time 解析——见 pyplot _add_collection 钩子）。
        self.array = None
        # 第二十七批：活更新 plumbing——owner（Axes 引用——_add_collection
        # 赋值）+ start（首 push 元素索引）+ n（push 数——set_colors/
        # set_linewidths 的 n-or-1 broadcast 校验——mpl live 语义）。
        self._owner = None
        self._start = None
        self._n = None

    def set_array(self, A):
        """设置数据值（mpl LineCollection.set_array 契约——标量序列；长度
        校验在 add 时（既有 colors 通道 n-or-1 严格——ValueError）；
        (N,3)/(N,4) 三元组直接色 = colors 通道已覆盖（子集记录））。"""
        self.array = A

    def set_cmap(self, cmap):
        self.cmap = cmap

    def set_clim(self, vmin, vmax):
        self.vmin = vmin
        self.vmax = vmax

    def set_zorder(self, zorder):
        self.zorder = zorder

    def set_label(self, label):
        self.label = label

    def set_colors(self, colors):
        """mpl LineCollection.set_colors（live——第二十七批）——色串序列或
        单色串；add 后 → _owner.set_line_colors 实时更新 N 个 Line 元素
        （mpl live 语义——collections 为 live artist）；add 前 → 存
        self.colors（_add_collection 消费——既有路径）。长度校验 n-or-1
        rsarray 语义——第九批先例）；array+cmap 数值色
        路径顺延（set_array 复杂——记录）。"""
        self.colors = colors
        if self._owner is None:
            return
        n = self._n
        if isinstance(colors, str):
            seq = [colors] * n
        else:
            seq = [str(c) for c in colors]
            if len(seq) not in (n, 1):
                raise ValueError(
                    f"colors has wrong length — expected {n} or 1, got {len(seq)}")
            if len(seq) == 1:
                seq = seq * n
        self._owner.set_line_colors(self._start, seq)

    def set_linewidths(self, lw):
        """mpl LineCollection.set_linewidths（live——第二十七批）——标量或
        序列；add 后 → _owner.set_line_linewidths 实时更新；add 前 → 存。
        长度校验 n-or-1 严格（ValueError）。"""
        self.linewidths = lw
        if self._owner is None:
            return
        n = self._n
        if isinstance(lw, (int, float)):
            seq = [float(lw)] * n
        else:
            seq = [float(v) for v in lw]
            if len(seq) not in (n, 1):
                raise ValueError(
                    f"linewidths has wrong length — expected {n} or 1, got {len(seq)}")
            if len(seq) == 1:
                seq = seq * n
        self._owner.set_line_linewidths(self._start, seq)


class PolyCollection:
    """mpl PolyCollection 兼容：多边形集合。

    参数：
        verts: 多边形顶点列表（每个元素是一个顶点列表）
        closed: 是否闭合（默认 True）
        array: 颜色映射数组（可选）
        cmap: 颜色映射（可选）
        **kwargs: 样式参数（facecolors, edgecolors, linewidths, alpha 等）

    用法：
        verts = [
            [(0, 0), (1, 0), (1, 1)],  # 三角形 1
            [(2, 2), (3, 2), (3, 3)],  # 三角形 2
        ]
        coll = PolyCollection(verts, facecolors='red', edgecolors='black')
        ax.add_collection(coll)
    """

    def __init__(self, verts, closed=True, array=None, cmap=None,
                 facecolors=None, edgecolors=None, linewidths=None,
                 alpha=None, antialiased=True, zorder=None, **kwargs):
        self.verts = verts
        self.closed = closed
        self.array = array
        self.cmap = cmap
        self.facecolors = facecolors if facecolors is not None else kwargs.get('fc')
        self.edgecolors = edgecolors if edgecolors is not None else kwargs.get('ec')
        self.linewidths = linewidths if linewidths is not None else kwargs.get('lw')
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_offsets(self, offsets):
        """设置多边形位置偏移。"""
        self.offsets = offsets

    def get_offsets(self):
        """获取多边形位置偏移。"""
        return getattr(self, 'offsets', None)

    def set_array(self, A):
        """设置颜色映射数组。"""
        self.array = A

    def set_cmap(self, cmap):
        """设置颜色映射。"""
        self.cmap = cmap

    def set_facecolors(self, colors):
        """设置填充颜色。"""
        self.facecolors = colors

    def set_edgecolors(self, colors):
        """设置边缘颜色。"""
        self.edgecolors = colors

    def set_linewidths(self, lw):
        """设置线宽。"""
        self.linewidths = lw

    def set_alpha(self, alpha):
        """设置透明度。"""
        self.alpha = alpha

    def set_zorder(self, zorder):
        """设置 z-order。"""
        self.zorder = zorder

    def get_deltas(self):
        """返回 None（PolyCollection 不支持 deltas）。"""
        return None

    def get_path(self):
        """返回 Path 对象（简化：仅第一个多边形）。"""
        if self.verts:
            from .path import Path
            return Path(self.verts[0], None)
        return None

    def _patch_payload(self):
        """鸭型协议：返回第一个多边形（供 add_patch 兼容）。"""
        if self.verts:
            return list(self.verts[0]), self.closed
        return [], self.closed


class QuadMesh:
    """mpl QuadMesh 兼容：四边形网格集合（pcolormesh 底层容器）。

    参数：
        X, Y: 网格节点坐标（(m+1, n+1) 或广播形状；X 可为标量/一维）
        C: 着色的标量数组（(m, n)——经 cmap 映射）
        cmap: 颜色映射名或 Colormap 对象
        norm: Normalize 实例（vmin/vmax 归一——colors.Normalize 兼容）
        shading: 'flat'（默认——节点网格）/'gouraud'（子集：同 flat）
        **kwargs: alpha/zorder 等

    用法（color-wheel.py 实证）：
        coll = QuadMesh(X, Y, C, cmap='viridis')
        ax.add_collection(coll)
    """

    def __init__(self, X, Y, C=None, cmap=None, norm=None, shading='flat',
                 alpha=None, zorder=None, array=None, **kwargs):
        self.X = X
        self.Y = Y
        self.C = C if C is not None else array
        self.cmap = cmap
        self.norm = norm
        self.shading = shading
        self.alpha = alpha
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_array(self, A):
        self.C = A

    def get_array(self):
        return self.C

    def set_cmap(self, cmap):
        self.cmap = cmap

    def get_cmap(self):
        return self.cmap

    def set_norm(self, norm):
        self.norm = norm

    def get_norm(self):
        return self.norm

    def set_offsets(self, offsets):
        self.offsets = offsets

    def get_offset(self):
        return getattr(self, 'offsets', None)

    def set_alpha(self, alpha):
        self.alpha = alpha

    def set_zorder(self, zorder):
        self.zorder = zorder


class EllipseCollection:
    """mpl EllipseCollection 兼容：椭圆集合（CircleCollection 姊妹类）。

    参数：
        X, Y: 中心坐标序列
        widths, heights: 椭圆轴长序列（或标量广播）
        angles: 旋转角度序列（度；默认 0）
        units: 'xy'/'data'/'pixels'（子集：仅记录）
        **kwargs: 样式参数（facecolors/edgecolors/linewidths/alpha/cmap...）

    用法（reference/collection.py 实证）：
        coll = EllipseCollection(widths, heights, angles,
                               units='x', offsets=offsets, transOffset=trans)
    """

    def __init__(self, widths, heights, angles=None, X=None, Y=None,
                 units='x', offsets=None, transOffset=None, array=None,
                 cmap=None, facecolors=None, edgecolors=None,
                 linewidths=None, alpha=None, antialiased=True,
                 zorder=None, **kwargs):
        self.widths = widths
        self.heights = heights
        self.angles = angles if angles is not None else 0.0
        self.X = X
        self.Y = Y
        self.units = units
        self.offsets = offsets
        self.transOffset = transOffset
        self.array = array
        self.cmap = cmap
        self.facecolors = facecolors if facecolors is not None else kwargs.get('fc')
        self.edgecolors = edgecolors if edgecolors is not None else kwargs.get('ec')
        self.linewidths = linewidths if linewidths is not None else kwargs.get('lw')
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def set_offsets(self, offsets, transOffset=None):
        self.offsets = offsets
        if transOffset is not None:
            self.transOffset = transOffset

    def get_offsets(self):
        return self.offsets

    def set_array(self, A):
        self.array = A

    def set_cmap(self, cmap):
        self.cmap = cmap

    def set_facecolors(self, colors):
        self.facecolors = colors

    def set_edgecolors(self, colors):
        self.edgecolors = colors

    def set_linewidths(self, lw):
        self.linewidths = lw

    def set_alpha(self, alpha):
        self.alpha = alpha

    def set_zorder(self, zorder):
        self.zorder = zorder


class CircleCollection:
    """mpl CircleCollection 兼容：圆形集合（PathCollection 子类）。

    参数：
        X, Y: 圆心坐标数组
        radii: 半径数组（可选，默认 1）
        array: 颜色映射数组（可选）
        cmap: 颜色映射（可选）
        **kwargs: 样式参数

    用法：
        coll = CircleCollection([0, 1, 2], [0, 1, 0], radii=0.3)
        coll.set_array(values)
        coll.set_cmap('viridis')
        ax.add_collection(coll)
    """

    N_SEGMENTS = 100  # 用正多边形逼近圆

    def __init__(self, *args, radii=None, array=None, cmap=None,
                 facecolors=None, edgecolors=None, edgecolor=None,
                 linewidths=None, alpha=None, antialiased=True, zorder=None,
                 offsets=None, transOffset=None, sizes=None, **kwargs):
        # 双签名分派（2026-12-31——reference/collection.py:68-74 实证 mpl
        # 风格调用：CircleCollection(sizes, offsets=..., ...)——首位置参为
        # sizes 而非 X，原 (X, Y, radii) 签名致 "missing Y" TypeError）。
        # 判定：offsets/sizes kwarg 或首位置参非坐标序列（数值标量序列）→
        # mpl 风格；否则传统 (X, Y) 风格。
        mpl_style = (offsets is not None or sizes is not None
                     or (len(args) == 1))
        if mpl_style:
            # mpl 风格：sizes/radii 为尺寸序列（面积语义 radius=sqrt(size/π)
            # ——与 RegularPolyCollection._radius_list 一致的子集启发；radii
            # 显式给出时按半径直通）
            X = Y = None
            self.offsets = offsets
            self.transOffset = transOffset  # 吸收忽略（子集：无变换通道）
            if sizes is not None:
                self.radii = sizes
            elif radii is not None:
                self.radii = radii
            elif args:
                self.radii = args[0]
            else:
                self.radii = 1.0
            # offsets 缺省时 radii 视为标量半径（单圆语义）
        else:
            # 传统风格：X, Y 位置参（原行为不变）
            X = args[0] if len(args) > 0 else None
            Y = args[1] if len(args) > 1 else None
            self.offsets = None
            self.transOffset = None
            self.radii = radii if radii is not None else 1.0
        self.X = X
        self.Y = Y
        self.array = array
        self.cmap = cmap
        self.facecolors = (facecolors if facecolors is not None
                           else kwargs.get("fc"))
        # edgecolor/ec 别名（collection.py:71 实证 edgecolor="black"）
        self.edgecolors = (edgecolors if edgecolors is not None
                           else edgecolor if edgecolor is not None else kwargs.get('ec'))
        self.linewidths = linewidths if linewidths is not None else kwargs.get('lw')
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self._owner = None
        self._start = None
        self._n = None

    def _generate_circle(self, cx, cy, r):
        """生成圆形的顶点列表（N 边形逼近）。"""
        import math
        n = self.N_SEGMENTS
        return [(cx + r * math.cos(2 * math.pi * i / n),
                 cy + r * math.sin(2 * math.pi * i / n))
                for i in range(n)]

    def get_paths(self):
        """返回所有圆形 Path 列表。"""
        from .path import Path
        paths = []
        radii = self.radii if hasattr(self.radii, '__iter__') else [self.radii] * len(self.X)
        for (cx, cy, r) in zip(self.X, self.Y, radii):
            verts = self._generate_circle(cx, cy, r)
            paths.append(Path(verts, None))
        return paths

    def set_offsets(self, offsets):
        """设置位置偏移（更新 X, Y）。"""
        # 简化：偏移应用于所有圆
        self.X = [x + offsets[0] for x in self.X]
        self.Y = [y + offsets[1] for y in self.Y]

    def get_offsets(self):
        """获取位置偏移。"""
        return getattr(self, 'offsets', (0, 0))

    def set_array(self, A):
        """设置颜色映射数组。"""
        self.array = A

    def set_cmap(self, cmap):
        """设置颜色映射。"""
        self.cmap = cmap

    def set_facecolors(self, colors):
        """设置填充颜色。"""
        self.facecolors = colors

    def set_edgecolors(self, colors):
        """设置边缘颜色。"""
        self.edgecolors = colors

    def set_linewidths(self, lw):
        """设置线宽。"""
        self.linewidths = lw

    def set_alpha(self, alpha):
        """设置透明度。"""
        self.alpha = alpha

    def set_zorder(self, zorder):
        """设置 z-order。"""
        self.zorder = zorder


class RegularPolyCollection:
    """mpl RegularPolyCollection 兼容：正多边形集合（reference/collection.py:228 实证）。

    参数：
        numsides: 每形边数（int；3=三角形，5=五边形——collection.py 实证 5）
        rotation: 旋转角（弧度或弧度序列，默认 0）
        sizes: 每形面积数组（radius = sqrt(size/π)——mpl 面积语义；
               标量广播或 None）
        **kwargs: 样式参数（facecolors/facecolor/edgecolor(s)/linewidths/
                  alpha/zorder/offsets/transOffset——offsets (N,2) 中心序列，
                  transOffset 吸收忽略——Rust 渲染端无变换通道，中心即数据坐标）

    用法（collection.py:228-237 实证）：
        coll = RegularPolyCollection(5, np.pi/4, sizes=sizes,
                                   facecolors=fc_list, edgecolor="black",
                                   offsets=offsets, transOffset=ax.transData)
        ax.add_collection(coll)

    渲染接线：pyplot._add_shape_collection 按 isinstance 分派——正多边形
    顶点生成（numsides 边 + rotation 旋转 + 面积→半径）；facecolors 支持
    数值字符串灰度（"%.1f" → 灰度值，collection.py 实证）与标准颜色名/hex。
    """

    def __init__(self, numsides, rotation=0.0, sizes=None,
                 facecolors=None, facecolor=None, edgecolors=None,
                 edgecolor=None, linewidths=None, alpha=None,
                 antialiased=True, zorder=None, offsets=None,
                 transOffset=None, array=None, cmap=None, **kwargs):
        self.numsides = int(numsides)
        self.rotation = rotation
        self.sizes = sizes
        # facecolors/facecolor 双名吸收（collection.py 实证 facecolors=）
        self.facecolors = (facecolors if facecolors is not None
                           else facecolor if facecolor is not None else kwargs.get('fc'))
        self.edgecolors = (edgecolors if edgecolors is not None
                           else edgecolor if edgecolor is not None else kwargs.get('ec'))
        self.linewidths = linewidths if linewidths is not None else kwargs.get('lw')
        self.alpha = alpha
        self.antialiased = antialiased
        self.zorder = zorder
        self.offsets = offsets
        self.transOffset = transOffset  # 吸收忽略（子集：无变换通道）
        self.array = array
        self.cmap = cmap
        self._owner = None
        self._start = None
        self._n = None

    def _radius_list(self, n):
        """sizes → 半径列表（面积语义 radius=sqrt(size/π)；标量广播；
        None → 默认半径 1）。"""
        import math as _math
        sizes = self.sizes
        if sizes is None:
            return [1.0] * n
        if hasattr(sizes, 'tolist'):
            sizes = sizes.tolist()
        if isinstance(sizes, (int, float)):
            return [max(1e-9, _math.sqrt(float(sizes) / _math.pi))] * n
        return [max(1e-9, _math.sqrt(float(v) / _math.pi)) for v in sizes]

    def _rotation_list(self, n):
        """rotation → 弧度列表（标量广播）。"""
        rotation = self.rotation
        if rotation is None:
            return [0.0] * n
        if hasattr(rotation, 'tolist'):
            rotation = rotation.tolist()
        if isinstance(rotation, (int, float)):
            return [float(rotation)] * n
        vals = [float(v) for v in rotation]
        return vals if len(vals) == n else [vals[0] if vals else 0.0] * n

    def get_paths(self):
        """返回所有正多边形 Path 列表（渲染接线备查；实际绘制走
        _add_shape_collection 的 add_patch_data 通道）。"""
        import math as _math
        from .path import Path
        paths = []
        offsets = self.offsets
        if offsets is None:
            return paths
        if hasattr(offsets, 'tolist'):
            offsets = offsets.tolist()
        radii = self._radius_list(len(offsets))
        rots = self._rotation_list(len(offsets))
        ns = self.numsides
        for (cx, cy), r, rot in zip(offsets, radii, rots):
            verts = []
            for i in range(ns):
                t = rot + 2 * _math.pi * i / ns
                verts.append((float(cx) + r * _math.cos(t),
                              float(cy) + r * _math.sin(t)))
            paths.append(Path(verts, None))
        return paths

    # ---- 通用集合 API（与 Circle/Ellipse/Poly 对齐）----
    def set_offsets(self, offsets, transOffset=None):
        self.offsets = offsets
        if transOffset is not None:
            self.transOffset = transOffset
        return None

    def get_offsets(self):
        return self.offsets

    def set_array(self, A):
        self.array = A
        return None

    def get_array(self):
        return self.array

    def set_cmap(self, cmap):
        self.cmap = cmap
        return None

    def get_cmap(self):
        return self.cmap

    def set_facecolors(self, colors):
        self.facecolors = colors
        return None

    def set_edgecolors(self, colors):
        self.edgecolors = colors
        return None

    def set_linewidths(self, lw):
        self.linewidths = lw
        return None

    def set_alpha(self, alpha):
        self.alpha = alpha
        return None

    def set_zorder(self, zorder):
        self.zorder = zorder
        return None


class StarPolygonCollection(RegularPolyCollection):
    """mpl StarPolygonCollection 兼容：星形多边形集合（reference/collection.py:272 实证）。

    与 RegularPolyCollection 同构（继承复用 offsets/sizes/facecolors 等全部
    属性与 API），差异仅在顶点生成：2*numsides 个顶点交替内外半径——
    外半径 r_outer = sqrt(size/π)，内半径 r_inner = r_outer * ratio（mpl
    默认 ratio=0.35——StarPolygonCollection 的星形凹陷深度参数；collection.py
    实证未显式传 ratio，用默认值）。

    参数（与 RegularPolyCollection 一致 + ratio）：
        numsides: 星角数（int——collection.py 实证 5 → 五角星 10 顶点）
        rotation: 旋转角（弧度或序列）
        sizes: 每形面积数组（radius=sqrt(size/π）外半径）
        ratio: 内/外半径比（默认 0.35——mpl StarPolygonCollection 语义）
        **kwargs: 样式参数（facecolors/edgecolor/offsets/transOffset 等）

    用法（collection.py:272-280 实证）：
        coll = StarPolygonCollection(5, np.pi/4, sizes=sizes,
                                   facecolors=fc_list, edgecolor="black",
                                   offsets=offsets, transOffset=ax.transData)
        ax.add_collection(coll)
    """

    def __init__(self, numsides, rotation=0.0, sizes=None, ratio=0.35,
                 **kwargs):
        super().__init__(numsides, rotation=rotation, sizes=sizes, **kwargs)
        self.ratio = float(ratio)

    def get_paths(self):
        """返回所有星形多边形 Path 列表（渲染接线备查）。"""
        import math as _math
        from .path import Path
        paths = []
        offsets = self.offsets
        if offsets is None:
            return paths
        if hasattr(offsets, 'tolist'):
            offsets = offsets.tolist()
        radii = self._radius_list(len(offsets))
        rots = self._rotation_list(len(offsets))
        ns = self.numsides
        r_inner_factor = self.ratio
        for (cx, cy), r, rot in zip(offsets, radii, rots):
            verts = []
            for i in range(2 * ns):
                # 交替内外半径：偶数索引外半径，奇数索引内半径
                r_i = r if i % 2 == 0 else r * r_inner_factor
                t = rot + _math.pi * i / ns
                verts.append((float(cx) + r_i * _math.cos(t),
                              float(cy) + r_i * _math.sin(t)))
            paths.append(Path(verts, None))
        return paths


class AsteriskPolygonCollection(StarPolygonCollection):
    """mpl AsteriskPolygonCollection 兼容：星号形多边形集合
    （reference/collection.py:310 实证）。

    与 StarPolygonCollection 完全同构（继承复用星形顶点生成——2*numsides
    顶点交替内外半径；collection.py 实证 numsides=8 → 八芒星 16 顶点）；
    差异仅在 mpl 语义的默认 ratio（Asterisk 星形更尖锐——内径比更小；
    mpl 源码 AsteriskPolygonCollection 默认 ratio=0.35 与 Star 同值，
    此处保持默认一致，渲染差异由 sizes/linewidths 驱动）。

    参数（与 StarPolygonCollection 一致）：
        numsides: 星角数（int——collection.py 实证 8）
        rotation: 旋转角（弧度或序列）
        sizes: 每形面积数组（radius=sqrt(size/π）外半径）
        ratio: 内/外半径比（默认 0.35）
        **kwargs: 样式参数（linewidths= 序列/edgecolor= 列表/offsets= 等
                  ——collection.py:310-317 实证形态）
    """

    def __init__(self, numsides, rotation=0.0, sizes=None, ratio=0.35,
                 **kwargs):
        super().__init__(numsides, rotation=rotation, sizes=sizes, ratio=ratio,
                         **kwargs)
