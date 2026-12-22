"""清理计划：只读不写，范围准确，受保护的路径一律拒绝。"""

import os

import pytest

from odplatform.common import paths
from odplatform.common.errors import InvalidNameError
from odplatform.reset.errors import ProtectedPathError
from odplatform.reset.plan import build_plan, describe_scope


def snapshot(root):
    """工作区里每个文件和目录的（相对路径, 大小），用来证明“什么都没改”。"""
    return sorted((p.relative_to(root).as_posix(), p.lstat().st_size) for p in root.rglob("*"))


def test_dataset_scope_selects_only_that_dataset(workspace, make_run):
    """--dataset helmet 只选 runs/helmet，别的数据集不在计划里。"""
    make_run("helmet")
    make_run("helmet", files={"a.bin": 10})
    make_run("vest")
    plan = build_plan(dataset="helmet")
    assert plan.scope == "dataset:helmet"
    assert [item.rel for item in plan.items] == ["runs/helmet"]
    assert plan.items[0].area == "runs"


def test_plan_counts_files_and_bytes(workspace, make_run):
    """文件数和字节数与磁盘上的实际情况一致。"""
    make_run("helmet", files={"weights/best.pt": 2048, "metrics.csv": 100})
    plan = build_plan(dataset="helmet")
    files = [p for p in (workspace / "runs" / "helmet").rglob("*") if p.is_file()]
    assert plan.files == len(files) == 4  # run.json、run.log，加上两个产物
    assert plan.size == sum(p.stat().st_size for p in files)


def test_all_scope_takes_every_child_but_keeps_area_dirs(workspace, make_run):
    """--all 选中可清理区域里的每一项；区域目录本身和 .odp 不在计划里。"""
    make_run("helmet")
    make_run(None, stage="check")
    plan = build_plan(all_areas=True)
    assert plan.scope == "all"
    assert [item.rel for item in plan.items] == ["runs/_workspace", "runs/helmet"]


def test_missing_dataset_gives_empty_plan(workspace):
    """数据集没有任何内容：计划为空，不报错。"""
    plan = build_plan(dataset="nothing")
    assert plan.items == ()
    assert (plan.files, plan.size) == (0, 0)


def test_invalid_dataset_name_is_rejected(workspace):
    """数据集名会拼进路径，不合法的直接拒绝。"""
    with pytest.raises(InvalidNameError):
        build_plan(dataset="../runs")


def test_scope_must_be_exactly_one(workspace):
    """dataset 和 all_areas 必须恰好指定一个。"""
    with pytest.raises(ValueError):
        build_plan()
    with pytest.raises(ValueError):
        build_plan(dataset="helmet", all_areas=True)


def test_building_a_plan_changes_nothing(workspace, make_run):
    """生成计划不改动任何文件：这就是 dry-run 的含义。"""
    make_run("helmet")
    before = snapshot(workspace)
    build_plan(all_areas=True)
    assert snapshot(workspace) == before


@pytest.mark.skipif(os.name == "nt", reason="Windows 上创建软链接需要额外权限")
def test_symlink_counts_as_one_file_and_is_not_followed(workspace, tmp_path):
    """软链接算一个文件，大小是链接本身的大小，不把它指向的数据算进来。"""
    big = tmp_path / "big"
    big.mkdir()
    (big / "data.bin").write_bytes(b"0" * 100_000)
    (workspace / "runs" / "helmet").mkdir()
    link = workspace / "runs" / "helmet" / "raw"
    link.symlink_to(big, target_is_directory=True)
    plan = build_plan(dataset="helmet")
    assert plan.files == 1
    assert plan.size == link.lstat().st_size  # 只有几十字节，远小于 100000


def test_misregistered_area_is_refused(workspace, monkeypatch):
    """区域表写错（把工作区根目录登记成可清理）：第二道防线拒绝，什么都不动。"""
    wrong = paths.Area(".", cleanable=True, by_dataset=False, note="写错的登记")
    monkeypatch.setitem(paths.AREAS, ".", wrong)
    before = snapshot(workspace)
    with pytest.raises(ProtectedPathError, match="受保护"):
        build_plan(all_areas=True)
    assert snapshot(workspace) == before


def test_describe_scope_in_plain_words(workspace):
    """范围写成人话：按数据集清理写出数据集名，全部清理写“全部生成区”。"""
    assert describe_scope(build_plan(dataset="helmet").scope) == "数据集 helmet"
    assert describe_scope(build_plan(all_areas=True).scope) == "全部生成区"
