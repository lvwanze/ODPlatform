"""回收区的一批：目录怎么布置、清单怎么写、内容怎么搬，以及查看、查找回收区。"""

import logging

import pytest

from odplatform.common.fileio import read_json
from odplatform.common.naming import is_run_id
from odplatform.reset import trash
from odplatform.reset.clean import move_to_trash
from odplatform.reset.plan import build_plan


def test_create_batch_writes_manifest_before_anything_moves(workspace, make_run):
    """建批次时清单就写到了磁盘：状态 moving，每一项 pending，原位置的内容一点没动。"""
    make_run("helmet")
    plan = build_plan(dataset="helmet")
    batch = trash.create_batch(plan, command="odp reset --dataset helmet --yes")
    assert batch.dir.parent == workspace / ".odp" / "trash"
    info = read_json(batch.dir / trash.MANIFEST)
    assert info["id"] == batch.id
    assert info["status"] == "moving"
    assert info["scope"] == "dataset:helmet"
    assert info["command"] == "odp reset --dataset helmet --yes"
    assert [(i["rel"], i["state"]) for i in info["items"]] == [("runs/helmet", "pending")]
    assert info["items"][0]["files"] == plan.files
    assert (workspace / "runs" / "helmet").is_dir()


def test_batch_id_uses_run_id_format(workspace, make_run):
    """批次编号与运行编号同一格式：按名字排序就是按时间排序。"""
    make_run("helmet")
    batch = trash.create_batch(build_plan(dataset="helmet"), command="test")
    assert is_run_id(batch.id)
    assert batch.dir.name == batch.id


def test_stored_keeps_the_relative_path(workspace, make_run):
    """每一项在回收区里保持原来的相对路径：<这一批>/files/<原来的路径>。"""
    make_run("helmet")
    batch = trash.create_batch(build_plan(dataset="helmet"), command="test")
    assert batch.stored("runs/helmet") == batch.dir / trash.FILES / "runs" / "helmet"


def test_move_entry_renames_and_never_overwrites(workspace, make_run):
    """搬动只是改名：还是原来那个文件（编号不变），没有复制数据；目标已经存在时报错，两边都不动。"""
    weights = make_run("helmet") / "weights" / "best.pt"
    inode = weights.stat().st_ino
    target = workspace / ".odp" / "moved.pt"
    trash.move_entry(weights, target)
    assert not weights.exists()
    assert target.stat().st_ino == inode
    other = workspace / ".odp" / "other.pt"
    other.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        trash.move_entry(other, target)
    assert other.read_bytes() == b"x"
    assert target.stat().st_ino == inode


# ---------------------------------------------------------------- 第 7 步：删掉放空的批次
def test_discard_removes_an_emptied_batch(workspace, make_run):
    """内容都放回去之后，只剩清单和空目录：discard 把这一批删干净。"""
    make_run("helmet")
    batch = trash.create_batch(build_plan(dataset="helmet"), command="test")
    batch.stored("runs/helmet").parent.mkdir(parents=True)  # 移动时建出的空目录 files/runs/
    batch.discard()
    assert not batch.dir.exists()


def test_discard_refuses_when_content_remains(workspace, make_run):
    """还有内容没放回去：discard 报错，内容和清单都还在，这一批仍然认得出来。"""
    make_run("helmet")
    batch = trash.create_batch(build_plan(dataset="helmet"), command="test")
    left = batch.stored("runs/helmet/notes.txt")
    left.parent.mkdir(parents=True)
    left.write_text("还在", encoding="utf-8")
    with pytest.raises(OSError):
        batch.discard()
    assert left.read_text(encoding="utf-8") == "还在"
    assert (batch.dir / trash.MANIFEST).is_file()


# ---------------------------------------------------------------- 第 9 步：查看回收区
def test_list_trash_newest_first(workspace, make_run, fixed_ids):
    """回收区里的批次按时间倒序列出，带范围、文件数、大小和状态。"""
    make_run("helmet")
    make_run("vest")
    move_to_trash(build_plan(dataset="helmet"), command="test")
    move_to_trash(build_plan(dataset="vest"), command="test")
    batches = trash.list_trash()
    assert [b.id for b in batches] == ["20261214-110000-bbbb", "20261214-100000-aaaa"]
    assert batches[0].scope == "dataset:vest"
    assert batches[0].status == "done"
    assert batches[0].files > 0 and batches[0].size > 0
    assert batches[0].created_at


def test_list_trash_when_empty(workspace):
    """还没有清理过：回收区不存在，返回空列表。"""
    assert trash.list_trash() == []


def test_list_trash_skips_unreadable_and_foreign_entries(workspace, make_run, fixed_ids, caplog):
    """清单写坏了的批次跳过并警告；名字不是编号的目录不认。"""
    make_run("helmet")
    good = move_to_trash(build_plan(dataset="helmet"), command="test")
    broken = workspace / ".odp" / "trash" / "20261214-090000-dead"
    broken.mkdir()
    (broken / trash.MANIFEST).write_text("{ 写坏了", encoding="utf-8")
    (workspace / ".odp" / "trash" / "notes").mkdir()
    with caplog.at_level(logging.WARNING):
        batches = trash.list_trash()
    assert [b.id for b in batches] == [good.id]
    assert "20261214-090000-dead" in caplog.text


# ---------------------------------------------------------------- 第 10 步：按编号查找
def test_find_batch_by_prefix(workspace, make_run, fixed_ids):
    """编号可以只写前几位；前缀匹配到多批、或者找不到，都报错并给出提示。"""
    make_run("helmet")
    make_run("vest")
    move_to_trash(build_plan(dataset="helmet"), command="test")
    move_to_trash(build_plan(dataset="vest"), command="test")
    with pytest.raises(trash.TrashNotFoundError, match="匹配到 2 批"):
        trash.find_batch("20261214")
    with pytest.raises(trash.TrashNotFoundError, match="没有编号为"):
        trash.find_batch("20990101")
    assert trash.find_batch("20261214-10").id == "20261214-100000-aaaa"
    assert trash.find_batch("20261214-110000-bbbb").id == "20261214-110000-bbbb"
