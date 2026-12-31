"""rsplotlib.patheffects - 路径效果（matplotlib.patheffects 兼容子集）。

提供 Stroke、Normal、withStroke 等效果类，用于给文本、线条等添加描边、阴影等视觉效果。

子集限制：
- 仅实现常用效果，复杂效果（如路径裁剪）未实现；
- 效果为标记类，实际渲染由后端处理（当前后端可能忽略部分效果）。
"""


class _PathEffect:
    """路径效果基类。"""

    def __init__(self, *args, **kwargs):
        self._args = args
        self._kwargs = kwargs

    def __call__(self, path, gx, gy, gfx, gfy):
        """应用效果（占位，返回原路径）。"""
        return path

    def set_render_filter(self, filter):
        """设置渲染过滤器。"""
        self._filter = filter

    def set_path(self, path):
        """设置路径。"""
        self._path = path

    def set_mutation_scale(self, scale):
        """设置变异尺度。"""
        self._scale = scale


class Normal(_PathEffect):
    """普通效果（无变换，用于重置效果列表）。"""

    def __init__(self):
        super().__init__()

    def __repr__(self):
        return "Normal()"


class Stroke(_PathEffect):
    """描边效果：给路径添加轮廓线。

    用法：
        path_effects = [withStroke(linewidth=3, foreground='white')]
        text.set_path_effects(path_effects)

    参数：
        linewidth: 描边宽度（默认 2）
        foreground: 描边颜色（默认 'black'）
        join_style: 连接样式（'miter'/'round'/'bevel'）
        cap_style: 端点样式（'butt'/'round'/'projecting'）
    """

    def __init__(self, linewidth=2, foreground='black',
                 join_style='miter', cap_style='butt', *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.linewidth = linewidth
        self.foreground = foreground
        self.join_style = join_style
        self.cap_style = cap_style

    def __repr__(self):
        return (f"Stroke(linewidth={self.linewidth}, "
                f"foreground={self.foreground!r})")


def withStroke(linewidth=2, foreground='black', **kwargs):
    """创建 Stroke 效果的便捷函数。"""
    return Stroke(linewidth=linewidth, foreground=foreground, **kwargs)


class Simplify(_PathEffect):
    """简化效果：减少路径点数。

    参数：
        tolerance: 简化容差（默认 0.5）
    """

    def __init__(self, tolerance=0.5, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tolerance = tolerance

    def __repr__(self):
        return f"Simplify(tolerance={self.tolerance})"


def withSimplify(tolerance=0.5, **kwargs):
    """创建 Simplify 效果的便捷函数。"""
    return Simplify(tolerance=tolerance, **kwargs)


class Dagger(_PathEffect):
    """刃边效果：给路径添加尖锐边缘（用于文本阴影）。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def __repr__(self):
        return "Dagger()"


def withDagger(**kwargs):
    """创建 Dagger 效果的便捷函数。"""
    return Dagger(**kwargs)


# 常用效果列表常量
default = [Normal()]
