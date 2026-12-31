"""rsplotlib.backends.backend_agg - Agg 画布（matplotlib.backends.backend_agg 兼容子集）。

rs_test 实证需求（raster-vector / interactive-loupe / alpha-scatter /
multithread / contour-dropshadow 等 5+ 脚本）：
- ``FigureCanvas(fig)`` / ``FigureCanvasAgg(fig)`` 构造；
- ``canvas.draw()`` 标脏；``canvas.renderer.buffer_rgba()`` 经数组接口协议
  被 np.array(...)（rsarray/numpy 均可）解码为 (H, W, 4) uint8；
- ``canvas.tostring_argb()`` 遗留 ARGB 字节串（np.frombuffer 消费，
  rsarray.frombuffer(bytes, uint8) 实证可用）；
- ``copy_from_bbox`` / ``restore_region`` / ``blit``（interactive-loupe）；
- ``print_figure`` 委派 fig.savefig。

像素管线子集：Rust Figure 无对外像素缓冲接口——渲染经 savefig→临时 PNG→
Pillow 解码取得 RGBA 字节（Pillow 为 rsplotlib.image 既有可选依赖，不在
项目禁引清单 matplotlib/numpy/pandas/scipy 之内）。draw() 仅标脏，
buffer_rgba/tostring_argb 在脏时重渲并缓存；copy_from_bbox 捕获快照元组
（LRU 上限 4 帧防泄漏），restore_region/blit 为 no-op（Rust 渲染管线无
blit 通道——子集限制记录）。
"""

import os
import tempfile


def _render_fig_rgba(fig):
    """渲染 figure → (w, h, RGBA bytes)。savefig→临时 PNG→Pillow 解码。"""
    from PIL import Image
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    # 显式传 figure 自身 dpi：杜绝 savefig 内部回落 rcParams/默认 DPI 导致
    # 输出像素尺寸与 fig.get_size_inches()×dpi 不一致（raster-vector.py:20
    # reshape(dpi, dpi, 4) 实证错位：期望 75×75 实得 100×100）。dpi 属性
    # 不可读时退回裸 savefig（行为同前）。
    _dpi_kwargs = {}
    try:
        _dpi_kwargs["dpi"] = float(fig.dpi)
    except Exception:
        pass
    # 目标像素尺寸 = get_size_inches() × dpi（与消费侧 reshape(dpi, dpi, 4)
    # 期望一致）。Rust Figure 构造对宽高有最小 100px 钳制（pyfuncs::figure
    # .max(100)）——figsize=(1,1)@dpi75 实得 100×100（raster-vector.py:20
    # reshape 错位实证）。LANCZOS 降采样回目标尺寸作近似替代（版式比例
    # 不变、边缘略软化——子集限制记录；不触碰 Rust 构造语义）。
    tgt = None
    try:
        _wi, _hi = fig.get_size_inches()
        _dp = float(_dpi_kwargs.get("dpi", 100.0))
        tgt = (max(1, int(round(float(_wi) * _dp))),
               max(1, int(round(float(_hi) * _dp))))
    except Exception:
        tgt = None
    try:
        fig.savefig(path, **_dpi_kwargs)
        with Image.open(path) as im:
            im = im.convert("RGBA")
            if tgt is not None and (im.width, im.height) != tgt:
                im = im.resize(tgt, Image.LANCZOS)
            return im.width, im.height, im.tobytes()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


class _BufferRGBA:
    """RGBA 缓冲句柄：暴露 __array_interface__（(H, W, 4) '|u1'）。

    数据字段采用整数内存地址（ctypes）而非裸 bytes——探针实证 rsarray
    对 bytes 形式接口解码输出全零（shape 正确、数值丢失；alpha-scatter
    的 NaN 链根源即此）。整数地址对齐主流消费方指针优先路径；bytearray
    后备存储随实例持有，杜绝 GC 悬垂指针。tobytes() 仍返回不可变副本。
    """

    __slots__ = ("_data", "_shape", "_backing", "_addr")

    def __init__(self, data, shape):
        self._data = bytes(data)
        self._shape = tuple(shape)
        self._backing = bytearray(self._data)  # 地址有效性锚定
        try:
            import ctypes as _ct
            self._addr = _ct.addressof(_ct.c_char.from_buffer(self._backing))
        except Exception:
            self._addr = 0  # 空缓冲兜底（正常路径不触发）

    @property
    def __array_interface__(self):
        return {
            "data": self._addr,
            "shape": self._shape,
            "typestr": "|u1",
            "version": 3,
        }

    def tobytes(self):
        return self._data

    def __len__(self):
        return self._shape[0] if self._shape else 0

    def __repr__(self):
        return f"<buffer_rgba shape={self._shape}>"


class RendererAgg:
    """Agg 渲染器句柄（子集）：像素缓冲 + 栅格化/滤镜控制 + 文本度量。"""

    def __init__(self, canvas):
        self._canvas = canvas

    # ---- 像素缓冲 ----
    def buffer_rgba(self):
        """返回 RGBA 缓冲句柄。

        优先构造真实 rsarray ndarray（frombuffer(uint8)+reshape——探针实证
        可用通道）：rsarray 的 __array_interface__ 解码路径对 bytes 与整数
        地址两种 data 形式均静默输出全零（shape 正确数值丢失——alpha-
        scatter NaN 链根源），故绕开该协议直接交付原生数组；消费侧
        np.array(...) 命中 _array 快径零开销透传。rsarray 缺席时回退
        _BufferRGBA 包装句柄（接口协议子集保留）。
        """
        w, h, rgba = self._canvas._ensure_render()
        try:
            import rsarray as _ra
            return _ra.frombuffer(rgba, 'uint8').reshape(h, w, 4)
        except Exception:
            return _BufferRGBA(rgba, (h, w, 4))

    def buffer_rgba_base(self):
        return self.buffer_rgba()

    # ---- 栅格化/滤镜控制（less-is-more FilteredArtistList.draw 调用面）----
    def start_rasterizing(self):
        self._canvas._rasterizing = True

    def stop_rasterizing(self):
        self._canvas._rasterizing = False

    def start_filter(self):
        return None

    def stop_filter(self, filter):
        return None

    # ---- 文本度量（显示像素近似：字符数 × fontsize × 0.6 × dpi/72）----
    def get_text_width_height_descent(self, s, prop, ismath=False):
        try:
            fontsize = float(prop.get_size()) if hasattr(prop, "get_size") else 10.0
        except Exception:
            fontsize = 10.0
        try:
            dpi = float(self._canvas.figure.dpi)
        except Exception:
            dpi = 100.0
        scale = dpi / 72.0
        w = len(str(s)) * fontsize * 0.6 * scale
        h = fontsize * 1.2 * scale
        return (w, h, fontsize * 0.25 * scale)

    def get_text_width_height(self, s, prop, ismath=False):
        w, h, _ = self.get_text_width_height_descent(s, prop, ismath)
        return (w, h)

    def get_width_height(self, s, prop, ismath=False):
        return self.get_text_width_height(s, prop, ismath)


class FigureCanvas:
    """Figure 画布（matplotlib.backends.backend_agg.FigureCanvas 兼容子集）。"""

    def __init__(self, figure):
        self.figure = figure
        self._renderer = RendererAgg(self)
        self._render_cache = None  # (w, h, rgba)
        self._dirty = True
        self._rasterizing = False
        self._snapshots = {}

    # ---- 尺寸 ----
    def _fig_px_size(self):
        try:
            w_in, h_in = self.figure.get_size_inches()
            dpi = float(self.figure.dpi)
        except Exception:
            w_in, h_in, dpi = 6.4, 4.8, 100.0
        return (max(1, int(round(float(w_in) * dpi))),
                max(1, int(round(float(h_in) * dpi))))

    @property
    def width(self):
        return self._fig_px_size()[0]

    @property
    def height(self):
        return self._fig_px_size()[1]

    def get_width_height(self):
        return self._fig_px_size()

    def get_default_filesize(self):
        return self.figure.get_size_inches()

    # ---- 渲染 ----
    def draw(self):
        self._dirty = True
        return None

    def _ensure_render(self):
        if self._dirty or self._render_cache is None:
            self._render_cache = _render_fig_rgba(self.figure)
            self._dirty = False
        return self._render_cache

    @property
    def renderer(self):
        return self._renderer

    def buffer_rgba(self):
        return self._renderer.buffer_rgba()

    def tostring_argb(self):
        """遗留 ARGB 字节串（逐像素 a, r, g, b 序——子集置换自 RGBA）。"""
        _w, _h, rgba = self._ensure_render()
        out = bytearray(len(rgba))
        src = memoryview(rgba)
        dst = memoryview(out)
        dst[0::4] = src[3::4]  # A
        dst[1::4] = src[0::4]  # R
        dst[2::4] = src[1::4]  # G
        dst[3::4] = src[2::4]  # B
        return bytes(out)

    def tostring_rgb(self):
        """遗留 RGB 字节串（逐像素 r, g, b 序）。"""
        w, h, rgba = self._ensure_render()
        n = w * h
        out = bytearray(n * 3)
        src = memoryview(rgba)
        dst = memoryview(out)
        dst[0::3] = src[0::4][:n]
        dst[1::3] = src[1::4][:n]
        dst[2::3] = src[2::4][:n]
        return bytes(out)

    # ---- 区域快照/恢复（interactive-loupe 实证）----
    def copy_from_bbox(self, bbox=None):
        try:
            w, h, rgba = self._ensure_render()
            key = id(bbox) if bbox is not None else 0
            self._snapshots[key] = (w, h, rgba)
            if len(self._snapshots) > 4:
                # 防无限增长：淘汰最早插入键（dict 序 = 插入序）
                old_key = next(iter(self._snapshots))
                del self._snapshots[old_key]
            return ("rsplot_snapshot", key, w, h)
        except Exception:
            return None

    def restore_region(self, region, bbox=None):
        # Rust 渲染管线无 blit 通道——no-op（快照数据保留在 _snapshots）
        return None

    def blit(self, bbox=None):
        return None

    def blit_flush(self):
        return None

    def flush_events(self):
        return None

    def start_event_loop(self):
        return None

    # ---- 输出 ----
    def print_figure(self, fname, **kwargs):
        return self.figure.savefig(fname, **kwargs)


# mpl 命名约定：FigureCanvasAgg 是 Agg 后端的具体画布类；此处同一实现
FigureCanvasAgg = FigureCanvas