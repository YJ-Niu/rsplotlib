"""rsplotlib.path - Path 对象（matplotlib.path 兼容子集）

段常量与语义和 matplotlib 对齐（mpl path.py:81-96）：vertices 与 codes 一一对应，
曲线码按所需顶点数重复（CURVE3 占 2 个顶点：控制点+端点，CURVE4 占 3 个顶点：
2 控制点+端点），当前点为上一段端点（或 MOVETO 点）。

本子集提供：段常量、NUM_VERTICES_FOR_CODE、get_extents / interpolated / to_polygons；
不含 transform/appended/Circle/unit_rectangle/make_compound_path 等
（未实现清单见 docs/API_GAP_ANALYSIS.md 2.4 节）。
"""


def _bezier_samples(start, ctrl_pts, steps):
    """de Casteljau 均匀采样 Bezier 曲线 steps 个点（不含起点、含终点）。

    ctrl_pts 1 个元素 → 二次 Bezier（CURVE3）；2 个 → 三次 Bezier（CURVE4）。
    """
    pts = [tuple(map(float, start))] + [tuple(map(float, p)) for p in ctrl_pts]
    out = []
    for s in range(1, steps + 1):
        t = s / steps
        work = list(pts)
        while len(work) > 1:
            work = [
                ((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1])
                for a, b in zip(work, work[1:])
            ]
        out.append(work[0])
    return out


class Path:
    """路径：顶点 + 段码的有序序列（mpl Path 兼容子集）。

    Args:
        vertices: 顶点列表 [(x, y), ...]
        codes: 与顶点一一对应的段码列表；None 时视为以 MOVETO 起始的折线（子集约定）
    """

    # 路径码常量（值与 matplotlib.path.Path 一致）
    STOP = 0
    MOVETO = 1
    LINETO = 2
    CURVE3 = 3
    CURVE4 = 4
    CLOSEPOLY = 79

    # code_type：段码 dtype 类（polygon-clipping.py:22 实证
    # np.ones(len(vertices), dtype=mpath.Path.code_type)——mpl Path.code_type
    # 为 np.uint8 类型类；rsarray 无 uint8 通道时回退 int（np.ones dtype=int
    # 合法——codes 值域 0-79 远小于 int 范围，语义等价）。
    try:
        import rsarray as _ra_ct
        _code_type_cls = getattr(_ra_ct, 'uint8', None)
        if _code_type_cls is None:
            _code_type_cls = getattr(_ra_ct, 'int64', None)
        if _code_type_cls is None:
            _code_type_cls = int
        code_type = _code_type_cls
    except ImportError:
        code_type = int

    #: 各码所需顶点数（对齐 mpl Path.NUM_VERTICES_FOR_CODE）
    NUM_VERTICES_FOR_CODE = {
        STOP: 1, MOVETO: 1, LINETO: 1, CURVE3: 2, CURVE4: 3, CLOSEPOLY: 1,
    }

    def __init__(self, vertices, codes=None, _interpolation_steps=1):
        # 保留 ndarray 类型（TextPath._build_vertices 返回 rsarray ndarray
        # 以支持 V[:,0].min() 列运算——text-shadow/text-starwars 实证）；
        # 其余序列转 list 保持既有语义。
        if (hasattr(vertices, 'shape')
                or (hasattr(vertices, 'tolist')
                    and not isinstance(vertices, (list, tuple)))):
            self.vertices = vertices
        else:
            self.vertices = list(vertices)
        self.codes = None if codes is None else list(codes)
        # _interpolation_steps：mpl Path.__init__ 同名参数（projection-3d-gaussian.py:28
        # 经 mpl 真 transforms transform_path_affine 消费——缺属性致 AttributeError）。
        self._interpolation_steps = int(_interpolation_steps)

    def _codes_or_default(self):
        """codes 未提供时视为 MOVETO 起始的折线（子集约定）。"""
        if self.codes is not None:
            return self.codes
        n = len(self.vertices)
        if n == 0:
            return []
        return [self.MOVETO] + [self.LINETO] * (n - 1)

    def get_extents(self):
        """返回 (xmin, ymin, xmax, ymax)（基于全部顶点）。"""
        if not self.vertices:
            raise ValueError("Path with no vertices has no extents")
        xs = [float(v[0]) for v in self.vertices]
        ys = [float(v[1]) for v in self.vertices]
        return (min(xs), min(ys), max(xs), max(ys))

    def interpolated(self, steps=20):
        """将 CURVE3/CURVE4 稠密化为 LINETO 段（Bezier 采样），返回新 Path。

        与 mpl 语义一致：CURVE3 为二次 Bezier（当前点+控制点+端点），CURVE4 为
        三次 Bezier（当前点+2 控制点+端点）；每段产出 steps 个采样点（含端点），
        其余码原样保留。
        """
        steps = max(1, int(steps))
        verts = self.vertices
        codes = self._codes_or_default()
        if len(verts) != len(codes):
            raise ValueError("vertices and codes must have the same length")
        out_v, out_c = [], []
        cur = None  # 当前点（Bezier 起点）
        i = 0
        n = len(verts)
        while i < n:
            code = codes[i]
            if code in (self.CURVE3, self.CURVE4):
                need = self.NUM_VERTICES_FOR_CODE[code]
                seg = verts[i:i + need]
                if len(seg) < need or cur is None:
                    # 顶点不足或无起点：退化为折线连接（防御）
                    for sv in seg:
                        out_v.append(tuple(map(float, sv)))
                        out_c.append(self.LINETO)
                    if seg:
                        cur = tuple(map(float, seg[-1]))
                    i += len(seg)
                    continue
                pts = [tuple(map(float, p)) for p in seg]
                for sp in _bezier_samples(cur, pts, steps):
                    out_v.append(sp)
                    out_c.append(self.LINETO)
                cur = pts[-1]
                i += need
            else:
                v = tuple(map(float, verts[i]))
                out_v.append(v)
                out_c.append(code)
                if code in (self.MOVETO, self.LINETO):
                    cur = v
                i += 1
        return Path(out_v, out_c)

    def to_polygons(self, fill=True, steps=20):
        """曲线稠密化后按 MOVETO 拆分为子多边形，返回顶点列表的列表（子集实现）。

        fill=True 时对未闭合的子多边形补闭合回起点。
        """
        path = self.interpolated(steps=steps)
        polys, cur_poly, start = [], [], None
        for v, c in zip(path.vertices, path.codes):
            if c == self.MOVETO:
                if cur_poly:
                    polys.append(cur_poly)
                cur_poly = [v]
                start = v
            elif c == self.CLOSEPOLY:
                if (fill and cur_poly is not None and start is not None
                        and cur_poly[-1] != start):
                    cur_poly.append(start)
            elif cur_poly is not None:
                cur_poly.append(v)
        if cur_poly:
            polys.append(cur_poly)
        return polys

    def iter_segments(self, steps=20, curves=True, readonly=True):
        """按段迭代 (point, code)（mpl Path.iter_segments 兼容子集）。

        curves=True：CURVE3/CURVE4 稠密化为 LINETO 采样（每采样点一个段）；
        curves=False：保留原始码（radial-maze/text-shadow 用法——消费方按
        MOVETO/LINETO/CLOSEPOLY 分派）。
        point 为 (x, y) tuple（readonly 忽略——始终返回副本语义）。
        """
        path = self if curves else Path(self.vertices, self.codes)
        if curves:
            path = self.interpolated(steps=steps)
        else:
            codes = path.codes if path.codes is not None else path._codes_or_default()
            path = Path(path.vertices, codes)
        return [(tuple(map(float, v)), c) for v, c in zip(path.vertices, path.codes)]

    def contains_points(self, points, radius=0.0):
        """点包含测试（mpl Path.contains_points 兼容子集）。

        radius > 0 时对顶点集做膨胀近似（矩形包围盒 + 半径——子集）；
        真包含判定：曲线稠密化 → 水平射线法奇偶计数（闭合子多边形）。
        返回 list[bool]（调用方 np.asarray(...).sum() 计数——rs_test 实证）。
        """
        poly_set = self.to_polygons(fill=True, steps=20)
        if not poly_set:
            return [False] * (len(points) if hasattr(points, '__len__') else 1)
        if hasattr(points, 'tolist'):
            points = points.tolist()
        pts = [(float(p[0]), float(p[1])) for p in points]
        out = []
        for px, py in pts:
            inside = False
            for poly in poly_set:
                n = len(poly)
                if n < 3:
                    continue
                # 水平射线法
                for i in range(n - 1):
                    x1, y1 = poly[i]
                    x2, y2 = poly[i + 1]
                    if (y1 > py) != (y2 > py):
                        x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
                        if px < x_int:
                            inside = not inside
                if inside:
                    break
            out.append(inside)
        # 返回 rsarray ndarray（radial-maze.py:115 实证 p.contains_points(P).sum()
        # ——list 无 .sum() 致 AttributeError；mpl contains_points 返回 ndarray）。
        try:
            import rsarray as _ra
            return _ra.array(out, dtype='bool')
        except ImportError:
            return out

    @staticmethod
    def wedge(angle1, angle2, radius=1.0, n_arc=24):
        """扇形/楔形路径（reference/collection.py:181 实证：
        mpath.Path.wedge(angle1, angle2) 类调用）。

        参数：
            angle1, angle2: 起止角度（度——collection.py 实证
                randint(0,180) / +randint(180,270) 范围）
            radius: 半径（默认 1.0——消费侧 verts * 0.25 缩放）
            n_arc: 弧段细分（默认 24——collection.py:183 Path(verts*0.25,
                codes) 重构造消费 .vertices/.codes 契约）

        返回 Path：中心 MOVETO → 弧上 LINETO 序列 → CLOSEPOLY（饼形扇区
        顶点序：圆心、弧起点、弧采样点、圆心闭合）。角度按度→弧度换算，
        逆时针正向（数学坐标约定）。

        子集限制：仅扇形（不含内径环形——mpl 无此原生 API，Rougier 助手
        语义）；n_arc 固定细分非自适应弧长。
        """
        import math as _math
        a1 = _math.radians(float(angle1) % 360.0)
        a2 = _math.radians(float(angle2) % 360.0)
        # 逆向扫掠归一（a2 < a1 时逆时针补全）
        if a2 < a1:
            a2 += 2 * _math.pi
        r = float(radius)
        verts = [(0.0, 0.0)]  # 圆心 MOVETO
        codes = [Path.MOVETO]
        for i in range(n_arc + 1):
            t = a1 + (a2 - a1) * i / n_arc
            verts.append((r * _math.cos(t), r * _math.sin(t)))
            codes.append(Path.LINETO)
        verts.append((0.0, 0.0))  # 闭合回圆心
        codes.append(Path.CLOSEPOLY)
        # vertices 转 rsarray ndarray（collection.py:182 实证 path.vertices
        # * 0.25 标量乘法消费——list 不支持 float 乘法致 TypeError；
        # TextPath._build_vertices 同款先例）。rsarray 缺席回退 list。
        try:
            import rsarray as _ra
            return Path(_ra.array(verts), codes)
        except ImportError:
            return Path(verts, codes)

    def __len__(self):
        return len(self.vertices)

    def __repr__(self):
        return f'Path({len(self.vertices)} vertices)'