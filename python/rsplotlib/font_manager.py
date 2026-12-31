"""rsplotlib.font_manager - 字体管理（matplotlib.font_manager 兼容子集）。

提供 FontProperties、findfont、fontManager 等类和函数，用于字体查找和管理。

子集限制：
- 仅支持基本字体查找，复杂字体匹配未实现；
- 系统字体扫描有限。
"""

import os


class FontProperties:
    """字体属性：封装字体名称、大小、样式等。

    参数：
        family: 字体系列（如 'sans-serif', 'serif', 'monospace'）
        size: 字体大小（点数）
        weight: 字体粗细（'light', 'normal', 'bold', 'black' 或数值）
        style: 字体样式（'normal', 'italic', 'oblique'）
        variant: 字体变体（'normal', 'small-caps'）
        stretch: 字体拉伸（'normal', 'ultra-condensed', ... 'ultra-expanded'）
        file: 字体文件路径
        fname: 字体文件路径（别名）

    用法：
        prop = FontProperties(family='serif', size=14, weight='bold')
        text.set_fontproperties(prop)
    """

    # 默认字体属性
    _default_family = 'sans-serif'
    _default_size = 10.0

    def __init__(self, family=None, size=None, weight=None, style=None,
                 variant=None, stretch=None, file=None, fname=None,
                 **kwargs):
        self._family = family or self._default_family
        self._size = size if size is not None else self._default_size
        self._weight = weight or 'normal'
        self._style = style or 'normal'
        self._variant = variant or 'normal'
        self._stretch = stretch or 'normal'
        self._file = file or fname

        # 支持列表形式的 family（取第一个）
        if isinstance(self._family, (list, tuple)):
            self._family = self._family[0] if self._family else self._default_family

    def get_name(self):
        """返回字体名称。"""
        return self._family

    def get_size(self):
        """返回字体大小。"""
        return self._size

    def get_weight(self):
        """返回字体粗细。"""
        return self._weight

    def get_style(self):
        """返回字体样式。"""
        return self._style

    def get_file(self):
        """返回字体文件路径。"""
        return self._file

    def set_name(self, name):
        """设置字体名称。"""
        self._family = name

    def set_size(self, size):
        """设置字体大小。"""
        self._size = size

    def set_weight(self, weight):
        """设置字体粗细。"""
        self._weight = weight

    def set_style(self, style):
        """设置字体样式。"""
        self._style = style

    def set_file(self, filename):
        """设置字体文件。"""
        self._file = filename

    def copy(self, **kwargs):
        """复制字体属性（可覆盖部分参数）。"""
        new_prop = FontProperties(
            family=kwargs.get('family', self._family),
            size=kwargs.get('size', self._size),
            weight=kwargs.get('weight', self._weight),
            style=kwargs.get('style', self._style),
            variant=kwargs.get('variant', self._variant),
            stretch=kwargs.get('stretch', self._stretch),
            file=kwargs.get('file', self._file),
        )
        return new_prop

    def __repr__(self):
        return (f"FontProperties(family={self._family!r}, size={self._size}, "
                f"weight={self._weight!r})")

    def __eq__(self, other):
        if not isinstance(other, FontProperties):
            return NotImplemented
        return (self._family == other._family and
                self._size == other._size and
                self._weight == other._weight and
                self._style == other._style)


class fontManager:
    """字体管理器（单例模式）。

    负责字体扫描、查找和缓存。
    """

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._font_list = []
        self._font_cache = {}
        self._default_font = None

        # 尝试加载默认字体
        self._load_default_font()

    def _load_default_font(self):
        """加载默认字体（DejaVuSans）。"""
        default_font_path = os.path.join(
            os.path.dirname(__file__), "fonts", "ttf", "DejaVuSans.ttf"
        )
        if os.path.exists(default_font_path):
            self._default_font = default_font_path
            self._font_list.append(default_font_path)

    def addfont(self, filename):
        """添加字体文件。"""
        if os.path.exists(filename):
            self._font_list.append(filename)
            self._font_cache.clear()

    def findfont(self, prop):
        """查找字体文件。

        参数：
            prop: FontProperties 实例或字体名称字符串

        返回：
            字体文件路径（字符串）
        """
        if isinstance(prop, str):
            prop = FontProperties(family=prop)
        elif prop is None:
            prop = FontProperties()

        # 简化实现：返回默认字体
        return self._default_font

    def findSystemFonts(self, fontext=None, directory=None):
        """查找系统字体（简化实现）。"""
        return self._font_list.copy()

    def get_font_names(self):
        """返回所有字体名称列表。"""
        # 简化：从文件名推断
        names = []
        for f in self._font_list:
            basename = os.path.basename(f)
            name = os.path.splitext(basename)[0]
            names.append(name)
        return names


# 全局字体管理器实例
fm = fontManager()


def findfont(prop):
    """查找字体文件的便捷函数。

    参数：
        prop: FontProperties 实例或字体名称字符串

    返回：
        字体文件路径
    """
    return fm.findfont(prop)


def findSystemFonts(fontext=None, directory=None):
    """查找系统字体的便捷函数。"""
    return fm.findSystemFonts(fontext, directory)


def fontManager_addfont(filename):
    """添加字体的便捷函数。"""
    fm.addfont(filename)


def get_font_names():
    """获取字体名称列表的便捷函数。"""
    return fm.get_font_names()
