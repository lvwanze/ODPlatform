"""工作区定位与 odp init。"""

import os
import subprocess
import sys

import pytest

from odplatform.common import paths
from odplatform.common.errors import WorkspaceError


def test_odp_home_takes_priority(workspace):
    """设置了 ODP_HOME，就用它指向的目录。"""
    assert paths.get_workspace() == workspace.resolve()


def test_odp_home_without_marker_is_an_error(tmp_path, monkeypatch):
    """ODP_HOME 指向的目录没有标记文件：直接报错，并给出提示。"""
    monkeypatch.setenv(paths.ENV_HOME, str(tmp_path))
    with pytest.raises(WorkspaceError) as info:
        paths.get_workspace()
    assert paths.MARKER in info.value.message
    assert info.value.hint


def test_find_workspace_walks_up(tmp_path):
    """从深层目录或文件出发，逐级向上找到标记文件。"""
    (tmp_path / paths.MARKER).write_text("version: 1\n", encoding="utf-8")
    deep = tmp_path / "a" / "b" / "c"
    deep.mkdir(parents=True)
    assert paths.find_workspace(deep) == tmp_path.resolve()
    assert paths.find_workspace(deep / "some_file.py") == tmp_path.resolve()


def test_find_workspace_returns_none_when_missing(tmp_path):
    """一路向上都没有标记文件：返回 None。"""
    assert paths.find_workspace(tmp_path) is None


def test_runs_dir(workspace):
    """runs_dir() 是工作区下的 runs/。"""
    assert paths.runs_dir() == workspace.resolve() / "runs"


def test_init_creates_marker_and_dirs(tmp_path):
    """在新目录执行 init：创建标记文件和标准目录，并报告新建了哪些。"""
    root, created = paths.init_workspace(tmp_path / "new")
    assert (root / paths.MARKER).is_file()
    assert (root / "runs").is_dir()
    assert created == [paths.MARKER, "runs/"]


def test_init_does_not_touch_existing(workspace):
    """再次 init：已存在的内容一律不改。"""
    marker = workspace / paths.MARKER
    marker.write_text("version: 1\n# 我改过这个文件\n", encoding="utf-8")
    _, created = paths.init_workspace(workspace)
    assert created == []
    assert "我改过" in marker.read_text(encoding="utf-8")


def test_import_does_not_search(tmp_path):
    """导入时不查找：即使 ODP_HOME 指向无效目录，import 也不会报错。"""
    env = {**os.environ, paths.ENV_HOME: str(tmp_path / "nowhere")}
    subprocess.run([sys.executable, "-c", "import odplatform.common.paths"], env=env, check=True)
