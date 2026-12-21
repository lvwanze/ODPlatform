"""工作区定位与 odp init。"""

import os
import subprocess
import sys
from pathlib import Path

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
    assert created == [paths.MARKER, "runs/", ".odp/"]  # D1：区域表新增了 .odp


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


# ---------------------------------------------------------------- D1：区域表
REPO = Path(__file__).resolve().parents[2]  # 仓库根目录：tests/common/ 往上两级


def test_init_upgrades_an_old_workspace(workspace):
    """旧工作区（缺少新登记的区域）再执行一次 init：只补缺少的，已有内容不动。"""
    (workspace / ".odp").rmdir()  # 模拟 D0 时建立的工作区：还没有 .odp/
    keep = workspace / "runs" / "helmet" / "note.txt"
    keep.parent.mkdir(parents=True)
    keep.write_text("旧内容", encoding="utf-8")
    _, created = paths.init_workspace(workspace)
    assert created == [".odp/"]
    assert keep.read_text(encoding="utf-8") == "旧内容"


def test_area_dir_returns_registered_area(workspace):
    """area_dir 返回登记过的区域目录；runs_dir 就是 area_dir("runs")。"""
    assert paths.area_dir("runs") == workspace / "runs"
    assert paths.area_dir(".odp") == workspace / ".odp"
    assert paths.runs_dir() == paths.area_dir("runs")


def test_unregistered_area_is_rejected(workspace):
    """没有登记的区域取不到：新位置必须先登记，不能自己拼目录。"""
    with pytest.raises(ValueError, match=r"没有在 paths\.AREAS 中登记"):
        paths.area_dir("cache")


def test_area_table_is_well_formed():
    """区域表的每一行：键与路径一致；路径是工作区内的相对路径；标记文件不是区域。"""
    for key, area in paths.AREAS.items():
        assert key == area.name
        parts = area.name.split("/")
        assert area.name and not area.name.startswith("/") and "\\" not in area.name
        assert ".." not in parts and "" not in parts and "." not in parts
        assert area.name != paths.MARKER
        assert area.note


def test_cleanable_areas_are_gitignored():
    """可清理的区域（生成区）必须写进 .gitignore：生成物永远不进仓库。"""
    lines = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    ignored = {line.strip() for line in lines if line.strip() and not line.startswith("#")}
    for area in paths.AREAS.values():
        if area.cleanable:
            assert f"/{area.name}/" in ignored, f"可清理区域 {area.name} 没有写进 .gitignore"


# ---------------------------------------------------------------- D1：受保护路径
def test_workspace_root_and_outside_are_protected(workspace, tmp_path):
    """工作区根目录、工作区之外都受保护；用 .. 绕出去也一样。"""
    assert paths.protected_reason(workspace) == "是工作区根目录"
    assert paths.protected_reason(tmp_path / "elsewhere") == "不在工作区里面"
    assert paths.protected_reason(workspace / "runs" / ".." / "..") == "不在工作区里面"


def test_marker_and_meta_are_protected(workspace):
    """标记文件、平台元数据目录 .odp 及其内部都受保护。"""
    assert (
        paths.protected_reason(workspace / paths.MARKER) == f"是受保护的 {paths.MARKER}，或在它里面"
    )
    assert paths.is_protected(workspace / ".odp")
    assert paths.is_protected(workspace / ".odp" / "trash" / "something")


def test_git_repository_is_protected(workspace):
    """.git 及其内部受保护；直接包含 .git 的目录（一个代码仓库）也受保护。"""
    (workspace / ".git").mkdir()
    assert paths.is_protected(workspace / ".git" / "config")
    repo = workspace / "runs" / "helmet" / "some-repo"
    (repo / ".git").mkdir(parents=True)
    assert paths.protected_reason(repo) == "属于代码仓库（.git）"


def test_generated_content_is_not_protected(workspace):
    """生成区里的内容不受保护，可以清理。"""
    assert not paths.is_protected(workspace / "runs" / "helmet")
    assert not paths.is_protected(workspace / "runs" / "_workspace" / "init")


def test_parent_of_protected_entry_is_protected(workspace, monkeypatch):
    """受保护条目的上级目录也受保护：移动上级目录会把它一起带走。"""
    monkeypatch.setattr(paths, "PROTECTED", (*paths.PROTECTED, "keep/raw"))
    assert paths.protected_reason(workspace / "keep") == "包含受保护的 keep/raw"
    assert paths.is_protected(workspace / "keep" / "raw" / "a.jpg")


@pytest.mark.skipif(os.name == "nt", reason="Windows 上创建软链接需要额外权限")
def test_symlink_is_judged_by_its_own_location(workspace, tmp_path):
    """软链接按它自己所在的位置判断，不跟随：移动链接不会影响它指向的东西。"""
    outside = tmp_path / "precious"
    outside.mkdir()
    link = workspace / "runs" / "link"
    link.symlink_to(outside, target_is_directory=True)
    assert not paths.is_protected(link)  # 链接本身在生成区里：可以移动
    assert paths.is_protected(outside)  # 链接指向的地方在工作区之外：不许碰
