"""rsplotlib.image - 图像读写（matplotlib.image 兼容子集）。

提供 imread、imsave、imread 等函数，用于图像文件的读写。

子集限制：
- 依赖 Pillow 进行实际图像解码；
- 支持的格式取决于 Pillow 安装情况；
- 复杂图像操作（如 Alpha 合成）未实现。
"""

import rsarray as np


def imread(fname, cmap=None, format=None, origin='upper', vmin=None, vmax=None, **kwargs):
    """读取图像文件。

    参数：
        fname: 文件路径或 URL
        cmap: 颜色映射（用于灰度图像）
        format: 强制图像格式（如 'png', 'jpg'）
        origin: 图像原点（'upper' 或 'lower'）
        vmin, vmax: 值范围裁剪（可选）

    返回：
        rsarray array，形状为 (H, W) 或 (H, W, C)

    用法：
        img = imread('photo.png')
        plt.imshow(img)
    """
    try:
        from PIL import Image
        img = Image.open(fname)

        # 转换为 RGBA 再转 rsarray（统一处理）
        if img.mode not in ('RGB', 'RGBA', 'L'):
            img = img.convert('RGB')

        arr = np.array(img)

        # 处理 origin='lower'（翻转垂直轴）
        if origin == 'lower':
            arr = np.flipud(arr)

        # 应用 vmin/vmax 裁剪
        if vmin is not None or vmax is not None:
            if vmin is None:
                vmin = 0
            if vmax is None:
                vmax = 255
            arr = np.clip(arr, vmin, vmax)
            arr = ((arr - vmin) / (vmax - vmin) * 255).astype(np.uint8)

        return arr

    except ImportError:
        raise ImportError(
            "imread requires Pillow. Install with: pip install Pillow"
        )
    except Exception as e:
        raise RuntimeError(f"Failed to read image {fname}: {e}")


def imsave(fname, arr, format=None, **kwargs):
    """保存数组为图像文件。

    参数：
        fname: 输出文件路径
        arr: rsarray array，形状为 (H, W) 或 (H, W, C)
        format: 强制图像格式

    用法：
        imsave('output.png', img_array)
    """
    try:
        from PIL import Image

        # 处理数据类型
        if arr.dtype != np.uint8:
            # 归一化到 0-255
            amin, amax = arr.min(), arr.max()
            if amax > amin:
                arr = ((arr - amin) / (amax - amin) * 255).astype(np.uint8)
            else:
                arr = arr.astype(np.uint8)

        img = Image.fromarray(arr)
        img.save(fname, format=format)

    except ImportError:
        raise ImportError(
            "imsave requires Pillow. Install with: pip install Pillow"
        )
    except Exception as e:
        raise RuntimeError(f"Failed to save image {fname}: {e}")


def iconread(fname):
    """读取图标文件（简化实现，等同于 imread）。"""
    return imread(fname)


def iconsave(fname, arr):
    """保存图标文件（简化实现，等同于 imsave）。"""
    imsave(fname, arr)


# 常用图像操作辅助函数
def array_max_value(arr):
    """返回数组最大值（用于自动范围）。"""
    return arr.max()


def array_min_value(arr):
    """返回数组最小值（用于自动范围）。"""
    return arr.min()


def normalize_array(arr, vmin=None, vmax=None):
    """归一化数组到 0-1 范围。"""
    if vmin is None:
        vmin = arr.min()
    if vmax is None:
        vmax = arr.max()
    if vmax > vmin:
        return (arr - vmin) / (vmax - vmin)
    return arr - vmin
