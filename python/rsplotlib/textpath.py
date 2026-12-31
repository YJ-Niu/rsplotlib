"""rsplotlib.textpath - TextPath（matplotlib.textpath 兼容子集）。

TextPath 继承 Path：文本字符串 → 每字符一个子路径（MOVETO+4×LINETO+
CLOSEPOLY 的矩形块轮廓），顶点为 rsarray 友好的嵌套列表（调用方 np.array
转矩阵后做 V[:, 0].min() 等列运算——text-shadow/text-starwars/color-wheel
用法实证）。

字形渲染子集：字符以等宽矩形块近似（DejaVuSans.ttf 在场但无字形轮廓
解析——Rust 侧字体注册仅供 plotters 文本渲染）。视觉位置/尺度语义与
mpl 对齐（size 点 → 数据单位由调用方坐标系决定）。

Text 是 Path 子类（mpl 同款——path.vertices/codes/interpolated/
to_polygons/iter_segments 全继承）。
"""

from .path import Path


class TextPath(Path):
    """文本路径（mpl TextPath 兼容子集）。

    Args:
        pos: (x, y) 起始位置
        text: 文本字符串（可含 \\n——按行分块，行距 = size）
        prop: FontProperties（取 size/weight 近似——子集）
        size: 字体大小（点；prop.size 优先）
        angle: 旋转角度（度——子集：仅记录，几何不旋转）
        vertical_vertical_padding / vertical_horizontal_padding: 忽略（子集）

    用法（text-starwars.py 实证）：
        path = TextPath((0, 0), "Hello", size=6)
        V = np.array(path.vertices)   # (N, 2)
        xmin, xmax = V[:, 0].min(), V[:, 0].max()
        path_new = Path(np.array([Px, Py]).T, codes=path.codes)
    """

    #: 字符块宽/高相对 size 的系数（等宽近似）
    CHAR_WIDTH_RATIO = 0.6
    CHAR_HEIGHT_RATIO = 1.0

    def __init__(self, pos, text, prop=None, size=None, angle=0.0,
                 vertical_horizontal_padding=None, vertical_vertical_padding=None,
                 **kwargs):
        self.pos = (float(pos[0]), float(pos[1]))
        self.text = str(text)
        self.prop = prop
        if size is None:
            size = getattr(prop, 'get_size', lambda: 12.0)() if prop else 12.0
        self.size = float(size)
        self.angle = float(angle)
        self._path_obj = None
        super().__init__(self._build_vertices(), self._build_codes())

    # ---------- 几何生成 ----------
    def _build_vertices(self):
        """每字符一个矩形块子路径；'\\n' 换行（y 下移一行）。
        返回 rsarray (N,2) ndarray（支持 V[:,0].min() 等列运算——
        text-shadow/text-starwars/color-wheel 实证需求）。"""
        x0, y0 = self.pos
        cw = self.size * self.CHAR_WIDTH_RATIO
        ch = self.size * self.CHAR_HEIGHT_RATIO
        vertices = []
        for ch_char in self.text:
            if ch_char == '\n':
                y0 -= self.size  # mpl 文本 y 轴向上——换行下移
                continue
            if ch_char == ' ':
                x0 += cw
                continue
            # 单字符块：MOVETO 起点 + 3×LINETO + CLOSEPOLY（复用起点共 5 顶点）
            vertices.extend([
                (x0, y0),
                (x0 + cw * 0.8, y0),
                (x0 + cw * 0.8, y0 + ch),
                (x0, y0 + ch),
                (x0, y0),  # CLOSEPOLY 占位顶点（mpl 约定）
            ])
            x0 += cw
        # 返回 rsarray ndarray（列运算需求；rsarray 缺席回退 list）
        try:
            import rsarray as _np
            return _np.array(vertices)
        except ImportError:
            return vertices

    def _build_codes(self):
        n_chars = sum(1 for c in self.text if c not in ('\n', ' '))
        codes = []
        for _ in range(n_chars):
            codes.extend([
                Path.MOVETO,
                Path.LINETO,
                Path.LINETO,
                Path.LINETO,
                Path.CLOSEPOLY,
            ])
        return codes

    # ---------- mpl 兼容方法 ----------
    def get_path(self):
        """返回自身（mpl TextPath.get_path 语义——自身即 Path）。"""
        return self

    def get_extents(self):
        """文本外包框（数据单位）。"""
        if not self.vertices:
            return (0.0, 0.0, 0.0, 0.0)
        xs = [v[0] for v in self.vertices]
        ys = [v[1] for v in self.vertices]
        return (min(xs), min(ys), max(xs), max(ys))

    def get_window_extent(self, renderer=None, dpi=None):
        """窗口范围近似（renderer 忽略；dpi 缺省 72 点基准）。"""
        x0, y0, x1, y1 = self.get_extents()
        d = float(dpi) if dpi else 72.0
        s = d / 72.0
        return _Bbox(x0 * s, y0 * s, x1 * s, y1 * s)

    def get_tightbbox(self, renderer=None, **kwargs):
        return self.get_window_extent(renderer)

    def get_size(self):
        """(宽, 高) 数据单位尺寸。"""
        x0, y0, x1, y1 = self.get_extents()
        return (x1 - x0, y1 - y0)

    def get_transform(self):
        return None

    def set_text(self, text):
        self.text = str(text)
        self.vertices = self._build_vertices()
        self.codes = self._build_codes()
        self._path_obj = None

    def set_size(self, size):
        self.size = float(size)
        self.set_text(self.text)

    def set_pos(self, pos):
        self.pos = (float(pos[0]), float(pos[1]))
        self.set_text(self.text)

    def set_rotation(self, angle):
        self.angle = float(angle)

    def draw_path(self, renderer, gx=0, gy=0, gfx=None, gfy=None):
        """渲染钩子占位（mpl 内部 API——no-op 不崩）。"""
        pass


# Bbox 延迟导入避免循环（transforms 不依赖 textpath，此处直接导入安全）
from .transforms import Bbox as _Bbox  # noqa: E402

__all__ = ["TextPath"]
