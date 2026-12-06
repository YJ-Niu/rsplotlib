"""外部 .mplstyle 样式加载回归（第十一批，2026-12-06）。

对照 mpl style/__init__.py：use 体@101-144（alias → default → library 查找
→ dotted → str/Path 文件解析 fallback → 黑名单 → rcParams.update）+
_read_style_directory@204（glob *.mplstyle → {stem: parsed}）+
USER_LIBRARY_PATHS@32（mpl.get_configdir/stylelib）+ available@250（sorted
除 _ 前缀）。
- 路径形态：use('/path/x.mplstyle') / use(Path(...))——.mplstyle 后缀/现存
  文件 → 解析 → dict 语义应用（外部未知键过滤 = dict 分支同源告警）。
- 名称形态用户库扫描：$MPLCONFIGDIR/stylelib（mpl 兼容——默认
  ~/.config/matplotlib/stylelib）+ cwd（rsplotlib 实用扩展——mpl 不扫描
  cwd——记录）——按需无预计算。
- 解析器：整行 # 注释/空行/冒号前空格/首 ':' 分割/int·float·True·False
  推断/hex 色不内联剥/坏行宽松跳过。
- available = 内置 + 用户扫描合并排序（列表属性——_ 前缀私有不列）。
- 别名：mpl15→classic / mpl20→default。
- 不支持（记录）：URL / dotted 包名（importlib.resources）。
"""
import pathlib

import pytest

import rsplotlib.pyplot as plt
from rsplotlib.utils import style as style_mod
from rsplotlib.utils._rcparams import rcParams
from rsplotlib.utils.style import _parse_mplstyle, _infer_value


@pytest.fixture(autouse=True)
def _style_reset():
    """测试后恢复默认样式（use 修改全局 rcParams + 注册表——防污染）。"""
    yield
    style_mod.use('default')


def _write(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding='utf-8')
    return p


SAMPLE = """# sample style
figure.facecolor: #ffe0b0
axes.labelcolor : #333333
lines.linewidth: 2.5
"""

SAMPLE_RC = "figure.facecolor: #ffe0b0\n"


class TestParser:
    def test_parse_basic(self, tmp_path):
        p = _write(tmp_path, "s.mplstyle", SAMPLE)
        data = _parse_mplstyle(str(p))
        assert data["figure.facecolor"] == "#ffe0b0"
        # 冒号前空格兼容
        assert data["axes.labelcolor"] == "#333333"
        # 类型推断
        assert data["lines.linewidth"] == 2.5
        # 注释/空行跳过
        assert len(data) == 3

    def test_infer_value_types(self):
        assert _infer_value("True") is True
        assert _infer_value("False") is False
        assert _infer_value("3") == 3
        assert _infer_value("2.5") == 2.5
        assert _infer_value("#fff") == "#fff"

    def test_malformed_lines_lenient(self, tmp_path):
        p = _write(tmp_path, "m.mplstyle",
                   "garbage line no colon\n\nfigure.facecolor: #ffe0b0\n"
                   ": orphan value\n")
        data = _parse_mplstyle(str(p))
        assert data == {"figure.facecolor": "#ffe0b0"}


class TestPathForm:
    def test_path_form_str(self, tmp_path):
        p = _write(tmp_path, "s.mplstyle", SAMPLE_RC)
        style_mod.use(str(p))
        assert dict(rcParams)["figure.facecolor"] == "#ffe0b0"

    def test_path_form_object(self, tmp_path):
        p = _write(tmp_path, "s.mplstyle", SAMPLE_RC)
        style_mod.use(pathlib.Path(str(p)))
        assert dict(rcParams)["figure.facecolor"] == "#ffe0b0"

    def test_path_form_bytes_effect(self, tmp_path):
        # 端到端渲染效果（figure.facecolor 可见 → 字节差异）
        p = _write(tmp_path, "s.mplstyle", SAMPLE_RC)
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        p0 = tmp_path / "d.png"
        fig.savefig(str(p0), dpi=60)
        style_mod.use(str(p))
        fig2, ax2 = plt.subplots()
        ax2.plot([0, 1], [0, 1])
        p1 = tmp_path / "s.png"
        fig2.savefig(str(p1), dpi=60)
        assert p0.read_bytes() != p1.read_bytes()

    def test_path_form_unknown_key_warning(self, tmp_path):
        p = _write(tmp_path, "u.mplstyle",
                   "totally.unknown.key: 1\nfigure.facecolor: #ffe0b0\n")
        with pytest.warns(UserWarning):
            style_mod.use(str(p))
        assert dict(rcParams)["figure.facecolor"] == "#ffe0b0"

    def test_url_not_supported_oserror(self):
        with pytest.raises(OSError):
            style_mod.use("http://example.com/x.mplstyle")

    def test_dotted_not_supported_oserror(self):
        with pytest.raises(OSError):
            style_mod.use("some.pkg.style")


class TestUserLibraryScan:
    def test_name_form_mplconfigdir(self, tmp_path, monkeypatch):
        lib = tmp_path / "stylelib"
        lib.mkdir()
        (lib / "mystyle.mplstyle").write_text(SAMPLE_RC, encoding="utf-8")
        monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path))
        style_mod.use("mystyle")
        assert dict(rcParams)["figure.facecolor"] == "#ffe0b0"

    def test_name_form_cwd(self, tmp_path, monkeypatch):
        (tmp_path / "cwdstyle.mplstyle").write_text(SAMPLE_RC,
                                                      encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        style_mod.use("cwdstyle")
        assert dict(rcParams)["figure.facecolor"] == "#ffe0b0"

    def test_unknown_name_oserror(self):
        with pytest.raises(OSError):
            style_mod.use("nonexistent_style_xyz_12345")

    def test_available_merged_and_sorted(self, tmp_path, monkeypatch):
        (tmp_path / "avstyle.mplstyle").write_text(SAMPLE_RC,
                                                    encoding="utf-8")
        (tmp_path / "_private.mplstyle").write_text(SAMPLE_RC,
                                                    encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        avail = style_mod.available  # 列表属性（mpl 语义——第十一批 #6——不可调用）
        assert "avstyle" in avail  # 用户样式列入
        assert "_private" not in avail  # _ 前缀私有不列（mpl 语义）
        assert "classic" in avail  # 内置仍在
        assert avail == sorted(avail)  # 排序


class TestAliasAndFlow:
    def test_alias_mpl15(self):
        style_mod.use("mpl15")  # → classic
        assert style_mod.style.current == "classic"

    def test_alias_mpl20(self):
        style_mod.use("ggplot")
        style_mod.use("mpl20")  # → default（恢复）
        assert style_mod.style.current == "default"

    def test_list_with_path_and_dict(self, tmp_path):
        p = _write(tmp_path, "l.mplstyle", SAMPLE_RC)
        style_mod.use([str(p), {"figure.facecolor": "#000000"}])
        assert dict(rcParams)["figure.facecolor"] == "#000000"

    def test_context_with_path_restores(self, tmp_path):
        p = _write(tmp_path, "c.mplstyle", SAMPLE_RC)
        before = dict(rcParams).get("figure.facecolor")
        with style_mod.context(str(p)):
            assert dict(rcParams)["figure.facecolor"] == "#ffe0b0"
        assert dict(rcParams).get("figure.facecolor") == before


class TestStyleExposure:
    def test_plt_style_available_membership(self):
        # mpl 语义：plt.style.available 是列表属性（非函数）——
        # 'x' in plt.style.available 成员判定可用（第十一批 #6——mpl
        # pyplot.py:67 镜像暴露）
        assert 'classic' in plt.style.available
        assert isinstance(plt.style.available, list)
        assert plt.style.available == sorted(plt.style.available)

    def test_plt_style_use_via_attribute(self):
        # plt.style.use 直接调用（mpl 用法——plt.style = 模块暴露）
        plt.style.use("classic")  # 不崩溃——模块 use 直通

    def test_rsplotlib_style_attribute(self):
        # rsplotlib.style（包 __init__ 再导出）同语义——列表属性
        import rsplotlib
        assert 'classic' in rsplotlib.style.available