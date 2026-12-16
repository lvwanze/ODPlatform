"""包的基本约定：版本号只有一个来源，代码只能从 src 导入。"""

import tomllib
from pathlib import Path

import odplatform

ROOT = Path(__file__).resolve().parents[1]  # tests/ 的上一级就是仓库根目录


def test_version_matches_pyproject():
    """代码里的版本号来自安装信息，必须与 pyproject.toml 一致。"""
    with (ROOT / "pyproject.toml").open("rb") as f:
        expected = tomllib.load(f)["project"]["version"]
    assert odplatform.__version__ == expected


def test_package_is_imported_from_src():
    """src 布局：导入的必须是 src/odplatform，而不是别处的同名目录。"""
    package_dir = Path(odplatform.__file__).resolve().parent
    assert package_dir == ROOT / "src" / "odplatform"
