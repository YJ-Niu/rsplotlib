"""rsplotlib.transforms - 坐标变换（matplotlib.transforms 兼容）。

实现策略（2026-12-31 重构）：matplotlib 在环境中时**直接委托其真实现**
（Transform/Affine2D/ScaledTranslation/blended_transform_factory/Bbox 全部
re-export）——mpl_toolkits 等第三方 kit 的 isinstance(aux_trans, Transform)
检查天然通过（axisartist/grid_finder.py:236 实证），变换代数（组合/求逆/
点列变换/ndarray 输入输出）与 mpl 完全一致；matplotlib 缺席时回退纯 Python
仿射矩阵子集（链式 scale/translate/rotate_deg + __add__/inverted，矩阵
约定 [[a,b,x],[c,d,y]] 与 mpl 相同）。

纯 Python 回退的子集限制：
- transform 返回 rsarray (N,2) ndarray（消费方 .mean(axis=0)/P[:, 0] 列
  运算实证需求）；单点 tuple 输入 → tuple 输出；
- 无真渲染坐标换算（与 pyplot._Transform 占位同语义）。
"""

import math

try:
    from matplotlib.transforms import (  # noqa: F401
        Transform,
        Affine2D,
        AffineBase,
        ScaledTranslation,
        blended_transform_factory,
        Bbox,
        BboxBase,
        TransformNode,
        IdentityTransform,
    )
    Identity = IdentityTransform()
    _HAS_MPL = True

    # rsarray 兼容子类：与 matplotlib Affine2D 完全一致（isinstance 检查
    # 通过——mpl_toolkits axisartist 依赖），但 transform() 返回 rsarray
    # ndarray，使 rsarray 的 cov/eig/.mean(axis=0)/P[:,0] 列运算原生可用
    #（transforms-hist.py/transforms-polar.py 实证）。
    class _Affine2DRS(Affine2D):
        def transform(self, points, *args, **kwargs):
            # 不调用 mpl Affine2D.transform：其内部 np.asarray(rsarray) 会提取
            # rsarray 内部的 PyCapsule，导致下游 rsarray.cov/eig 对 'ndarray object
            # is not an instance of ndarray'  panic。改为纯 Python 矩阵乘法，
            # 输出包装回 rsarray（与 fallback 分支行为一致）。
            m = self.get_matrix()
            if hasattr(points, 'tolist'):
                pts = points.tolist()
            elif isinstance(points, tuple) and len(points) == 2 \
                    and all(isinstance(v, (int, float)) for v in points):
                pts = [points]
            else:
                pts = [tuple(p) for p in points]
            # 矩阵元素 float 归一（transforms-hist 实证：get_matrix() 返回的
            # 元素为 rsarray 标量——m[i][j] * x 中 rsarray 标量 __mul__ 对
            # float 操作数返回 NotImplemented（"operand type(s) all returned
            # NotImplemented from __array_ufunc__"）。显式 float() 转换保证
            # 纯 Python 乘法路径；points 的 x/y 同步归一（rsarray 标量点）。
            def _fv(v):
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return v
            m00, m01, m02 = (_fv(m[0][0]), _fv(m[0][1]), _fv(m[0][2]))
            m10, m11, m12 = (_fv(m[1][0]), _fv(m[1][1]), _fv(m[1][2]))
            out = [[m00 * _fv(x) + m01 * _fv(y) + m02,
                    m10 * _fv(x) + m11 * _fv(y) + m12] for x, y in pts]
            import rsarray as _rsarray
            try:
                return _rsarray.asarray(out)
            except Exception:
                return out

    Affine2D = _Affine2DRS

except ImportError:  # pragma: no cover - matplotlib 缺席时的纯 Python 回退
    _HAS_MPL = False

    def _as_matrix(mat):
        """任意 (2,3) 序列 → [[a,b,x],[c,d,y]] float 列表。"""
        if hasattr(mat, 'tolist'):
            mat = mat.tolist()
        rows = [[float(v) for v in row] for row in mat]
        if len(rows) != 2 or any(len(r) != 3 for r in rows):
            raise ValueError('matrix must be (2, 3): [[a, b, x], [c, d, y]]')
        return rows

    def _matmul(A, B):
        """(2,3) @ (2,3) 仿射组合（mpl Affine2D.__add__ 语义）。"""
        return [
            [A[0][0] * B[0][0] + A[0][1] * B[1][0],
             A[0][0] * B[0][1] + A[0][1] * B[1][1],
             A[0][0] * B[0][2] + A[0][1] * B[1][2] + A[0][2]],
            [A[1][0] * B[0][0] + A[1][1] * B[1][0],
             A[1][0] * B[0][1] + A[1][1] * B[1][1],
             A[1][0] * B[0][2] + A[1][1] * B[1][2] + A[1][2]],
        ]

    class TransformNode:
        """变换节点基类（占位——无渲染树接线）。"""
        input_terms = None
        output_terms = None

        def _as_affine(self):
            return Affine2D()

    class BboxBase:
        """边界框基类（(x0, y0, x1, y1) 语义，与 mpl Bbox 一致）。"""

        __slots__ = ('x0', 'y0', 'x1', 'y1')

        def __init__(self, x0, y0, x1, y1):
            self.x0, self.y0 = float(x0), float(y0)
            self.x1, self.y1 = float(x1), float(y1)

        @classmethod
        def from_extents(cls, x0, y0, x1, y1):
            return cls(x0, y0, x1, y1)

        @property
        def width(self):
            return self.x1 - self.x0

        @property
        def height(self):
            return self.y1 - self.y0

        @property
        def extents(self):
            return self.x0, self.y0, self.x1, self.y1

        def min(self):
            return self.x0, self.y0

        def max(self):
            return self.x1, self.y1

        def center(self):
            return (self.x0 + self.width / 2, self.y0 + self.height / 2)

        def __eq__(self, other):
            return (isinstance(other, BboxBase)
                    and (self.x0, self.y0, self.x1, self.y1)
                    == (other.x0, other.y0, other.x1, other.y1))

        def __repr__(self):
            return (f'Bbox({self.x0}, {self.y0}, {self.x1}, {self.y1}) '
                    f'; width={self.width}, height={self.height}')

    class Bbox(BboxBase):
        """Bbox（mpl transforms.Bbox 兼容子集）。"""

        def transformed(self, transform):
            """变换后的 Bbox（顶点集外包框——近似）。"""
            pts = [(self.x0, self.y0), (self.x1, self.y0),
                   (self.x1, self.y1), (self.x0, self.y1)]
            tpts = transform.transform(pts)
            xs = [p[0] for p in tpts]
            ys = [p[1] for p in tpts]
            return Bbox(min(xs), min(ys), max(xs), max(ys))

        def contains_box(self, bbox):
            return (bbox.x0 >= self.x0 and bbox.y0 >= self.y0
                    and bbox.x1 <= self.x1 and bbox.y1 <= self.y1)

    class Affine2D(TransformNode):
        """仿射变换：2D 变换矩阵 [[a,b,x],[c,d,y]]（mpl 同款链式 API）。

        用法：
            t = Affine2D().scale(2, 3).translate(1, 2).rotate_deg(45)
            pts = t.transform([(0, 0), (1, 1)])   # → (N,2) ndarray
            t.get_matrix()                        # → [[a,b,x],[c,d,y]]
            t.inverted()                          # 逆矩阵
            combined = ax.transData + offset     # __add__/__radd__ 组合
        """

        def __init__(self, mat=None):
            self._matrix = _as_matrix(mat) if mat is not None else [
                [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]

        @classmethod
        def from_steps(cls, steps):
            """从变换步骤列表构建（mpl 同款）。"""
            t = cls()
            for step in steps or []:
                op = step[0] if isinstance(step, (tuple, list)) else getattr(step, 'name', None)
                args = tuple(step[1:]) if isinstance(step, (tuple, list)) else ()
                if op == 'scale':
                    t.scale(*args)
                elif op == 'translate':
                    t.translate(*args)
                elif op in ('rotate', 'rotate_deg'):
                    (t.rotate if op == 'rotate' else t.rotate_deg)(*args)
                elif op == 'skew':
                    t.skew(*args)
            return t

        def _mutate(self, m):
            self._matrix = _matmul(m, self._matrix)
            return self

        def scale(self, sx, sy=None):
            if sy is None:
                sy = sx
            return self._mutate([[float(sx), 0.0, 0.0], [0.0, float(sy), 0.0]])

        def translate(self, tx, ty=None):
            if ty is None:
                ty = tx
            return self._mutate([[1.0, 0.0, float(tx)], [0.0, 1.0, float(ty)]])

        def rotate(self, angle, origin=None):
            """旋转（弧度制——mpl rotate 语义）。"""
            rad = float(angle)
            ca, sa = math.cos(rad), math.sin(rad)
            m = [[ca, -sa, 0.0], [sa, ca, 0.0]]
            if origin is not None:
                ox, oy = float(origin[0]), float(origin[1])
                m = _matmul([[1, 0, ox], [0, 1, oy]],
                            _matmul(m, [[1, 0, -ox], [0, 1, -oy]]))
            return self._mutate(m)

        def rotate_deg(self, angle, origin=None):
            """旋转（度制——mpl rotate_deg 语义）。"""
            return self.rotate(math.radians(float(angle)), origin)

        def skew(self, ax_angle, sy_angle=None):
            if sy_angle is None:
                sy_angle = ax_angle
            a, b = math.radians(float(ax_angle)), math.radians(float(sy_angle))
            return self._mutate([[1.0, math.tan(b), 0.0],
                                 [math.tan(a), 1.0, 0.0]])

        def get_matrix(self):
            return [row[:] for row in self._matrix]

        def set_matrix(self, mat):
            self._matrix = _as_matrix(mat)
            return self

        def transformed(self, points):
            """别名（mpl Bbox/Affine2D 通用命名）。"""
            return self.transform(points)

        def transform(self, points, non_standard_type=False):
            """(N,2) 序列/ndarray → 变换后 (N,2) ndarray（单点 tuple → tuple）。

            返回 ndarray 保持链式运算能力（.mean(axis=0)/P[:, 0] 列运算——
            transforms-hist.py/transforms-polar.py 实证消费面）。
            """
            m = self._matrix
            if hasattr(points, 'tolist'):
                points = points.tolist()
            if (isinstance(points, (list, tuple)) and len(points) == 2
                    and not hasattr(points[0], '__len__')
                    and all(isinstance(v, (int, float)) for v in points)):
                return self.transform_point(points)
            pts = [(float(p[0]), float(p[1])) for p in points]
            out = [(m[0][0] * x + m[0][1] * y + m[0][2],
                    m[1][0] * x + m[1][1] * y + m[1][2]) for x, y in pts]
            return self._to_ndarray(out)

        def transform_point(self, point):
            m = self._matrix
            x, y = float(point[0]), float(point[1])
            return (m[0][0] * x + m[0][1] * y + m[0][2],
                    m[1][0] * x + m[1][1] * y + m[1][2])

        def transformed_point(self, point):
            return self.transform_point(point)

        def _to_ndarray(self, pts):
            """[(x, y), ...] → rsarray (N,2) ndarray（列运算实证需求；
            rsarray 缺席时回退嵌套列表）。"""
            rows = [[float(p[0]), float(p[1])] for p in pts]
            try:
                import rsarray as _np
                return _np.array(rows)
            except ImportError:
                return rows

        def inverted(self):
            """逆仿射（行列式非零时解析逆；否则占位恒等）。"""
            a, b, x = self._matrix[0]
            c, d, y = self._matrix[1]
            det = a * d - b * c
            if abs(det) < 1e-12:
                return Affine2D()
            ia, ib = d / det, -b / det
            ic, id_ = -c / det, a / det
            return Affine2D([[ia, ib, -(ia * x + ib * y)],
                             [ic, id_, -(ic * x + id_ * y)]])

        def __add__(self, other):
            if isinstance(other, Affine2D):
                return Affine2D(_matmul(other._matrix, self._matrix))
            if hasattr(other, '_as_affine'):
                return self.__add__(other._as_affine())
            return NotImplemented

        def __radd__(self, other):
            if isinstance(other, Affine2D):
                return Affine2D(_matmul(self._matrix, other._matrix))
            if other == 0:  # sum() 起点
                return self
            return NotImplemented

        def __eq__(self, other):
            return (isinstance(other, Affine2D)
                    and self._matrix == other._matrix)

        def __repr__(self):
            m = self._matrix
            return (f'Affine2D(matrix=[[{m[0][0]}, {m[0][1]}, {m[0][2]}], '
                    f'[{m[1][0]}, {m[1][1]}, {m[1][2]}]])')

    class ScaledTranslation(TransformNode):
        """dpi 缩放平移：offset 点值经 dpi_scale 换算后平移（mpl 同款签名）。"""

        def __init__(self, dx, dy, dpi_scale):
            self.dx = float(dx)
            self.dy = float(dy)
            self.dpi_scale = dpi_scale

        def _as_affine(self):
            scale = getattr(self.dpi_scale, 'transform', None)
            factor = 1.0
            if callable(scale):
                try:
                    sx, _ = scale((1.0, 0.0))
                    factor = float(sx)
                except Exception:
                    factor = 1.0
            return Affine2D().translate(self.dx * factor, self.dy * factor)

        def transformed(self, points):
            return self._as_affine().transform(points)

        transform = transformed

        def transformed_point(self, point):
            return self._as_affine().transform_point(point)

        def inverted(self):
            return ScaledTranslation(-self.dx, -self.dy, self.dpi_scale)

        def __add__(self, other):
            """a + b：b 先应用（mpl 语义）——other 为仿射/矩阵载体时组合。"""
            return self._compose(other, left=False)

        def __radd__(self, other):
            return self._compose(other, left=True)

        def _compose(self, other, left):
            get_matrix = getattr(other, 'get_matrix', None)
            if callable(get_matrix):
                try:
                    om = [[float(v) for v in row] for row in get_matrix()]
                except Exception:
                    return NotImplemented
            else:
                m = getattr(other, '_m', None)  # pyplot._Transform 私有矩阵
                if not (isinstance(m, list) and len(m) == 2):
                    return NotImplemented
                try:
                    om = [[float(v) for v in row] for row in m]
                except Exception:
                    return NotImplemented
            mine = self._as_affine().get_matrix()
            return Affine2D(_matmul(om, mine) if not left
                            else _matmul(mine, om))

    class blended_transform_factory:
        """x/y 方向使用不同变换的混合变换工厂（mpl 同款）。"""

        def __init__(self, x_trans, y_trans):
            self.x_trans = x_trans
            self.y_trans = y_trans

        @staticmethod
        def _apply_one(t, axis_value, is_x):
            """单轴变换应用：t.transform([(v, 0)]) 取对应分量。"""
            f = getattr(t, 'transform', None)
            if f is None:
                return axis_value
            try:
                res = f([(axis_value, 0.0)] if is_x else [(0.0, axis_value)])
                pt = res[0] if isinstance(res, (list, tuple)) and res else res
                if hasattr(pt, '__len__') and len(pt) == 2:
                    return float(pt[0] if is_x else pt[1])
                if isinstance(pt, (int, float)):
                    return float(pt)
            except Exception:
                pass
            return axis_value

        def transform(self, points):
            if hasattr(points, 'tolist'):
                points = points.tolist()
            if (isinstance(points, (list, tuple)) and len(points) == 2
                    and not hasattr(points[0], '__len__')
                    and all(isinstance(v, (int, float)) for v in points)):
                return (self._apply_one(self.x_trans, float(points[0], True), True),
                        self._apply_one(self.y_trans, float(points[1], False)))
            pts = [(float(p[0]), float(p[1])) for p in points]
            return [(self._apply_one(self.x_trans, x, True),
                     self._apply_one(self.y_trans, y, False)) for x, y in pts]

        def transform_point(self, point):
            return self.transform(list(point))

        def inverted(self):
            return blended_transform_factory(
                self.x_trans.inverted() if hasattr(self.x_trans, 'inverted') else self.x_trans,
                self.y_trans.inverted() if hasattr(self.y_trans, 'inverted') else self.y_trans)

        def __repr__(self):
            return (f'blended_transform_factory({self.x_trans!r}, '
                    f'{self.y_trans!r})')

    Identity = Affine2D()

__all__ = [
    'Transform', 'TransformNode', 'Affine2D', 'AffineBase',
    'ScaledTranslation', 'blended_transform_factory',
    'Bbox', 'BboxBase', 'Identity', 'IdentityTransform',
]
