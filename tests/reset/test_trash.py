"""回收区：清单先行，只移动不删除，每次操作都留下记录。"""

import logging
import os
import stat
from datetime import datetime, timedelta

import pytest

from odplatform.common import paths
from odplatform.common.fileio import read_json, read_jsonl, write_json
from odplatform.common.naming import is_run_id
from odplatform.reset import trash
from odplatform.reset.errors import ProtectedPathError, TrashError
from odplatform.reset.plan import build_plan
from odplatform.reset.trash import (
    TrashNotFoundError,
    empty_trash,
    list_trash,
    move_to_trash,
    plan_empty,
    restore,
)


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


def test_items_move_into_trash_keeping_relative_paths(workspace, make_run):
    """每一项移进 .odp/trash/<编号>/files/，保持原来的相对路径；其他数据集和区域目录不动。"""
    run = make_run("helmet")
    make_run("vest")
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    assert batch.dir.parent == workspace / ".odp" / "trash"
    assert not (workspace / "runs" / "helmet").exists()
    assert (workspace / "runs" / "vest").is_dir()
    assert (workspace / "runs").is_dir()  # 区域目录本身保留
    moved = batch.stored(run.relative_to(workspace).as_posix())
    assert (moved / "run.json").is_file()


def test_manifest_records_every_item(workspace, make_run):
    """清单写明命令、范围和每一项；全部移完后状态为 done。"""
    make_run("helmet")
    plan = build_plan(dataset="helmet")
    batch = move_to_trash(plan, command="odp reset --dataset helmet --yes")
    info = read_json(batch.dir / trash.MANIFEST)
    assert info["id"] == batch.id
    assert info["status"] == "done"
    assert info["scope"] == "dataset:helmet"
    assert info["command"] == "odp reset --dataset helmet --yes"
    assert [item["rel"] for item in info["items"]] == ["runs/helmet"]
    assert info["items"][0]["state"] == "moved"
    assert info["items"][0]["files"] == plan.files


def test_manifest_is_written_before_anything_moves(workspace, make_run, monkeypatch):
    """清单先行：第一次移动发生时，清单已经在磁盘上，记录的状态是“待移动”。"""
    make_run("helmet")
    seen = []
    real_move = trash.move_entry

    def spy(source, target):
        [manifest] = (workspace / ".odp" / "trash").glob(f"*/{trash.MANIFEST}")
        seen.append(read_json(manifest)["items"][0]["state"])
        real_move(source, target)

    monkeypatch.setattr(trash, "move_entry", spy)
    move_to_trash(build_plan(dataset="helmet"), command="test")
    assert seen == ["pending"]


def test_history_records_the_operation(workspace, make_run):
    """操作历史追加一行：时间、用户、动作、范围、回收区编号、结果。"""
    make_run("helmet")
    batch = move_to_trash(build_plan(dataset="helmet"), command="odp reset --dataset helmet --yes")
    [record] = read_jsonl(paths.history_file())
    assert record["action"] == "reset"
    assert record["trash_id"] == batch.id
    assert record["scope"] == "dataset:helmet"
    assert record["result"] == "ok"
    assert record["time"] and record["user"]


def test_empty_plan_is_rejected(workspace):
    """计划为空：调用方应当先判断，传进来就是程序缺陷。"""
    with pytest.raises(ValueError):
        move_to_trash(build_plan(dataset="helmet"), command="test")


def test_protected_item_is_refused_before_moving(workspace, make_run):
    """计划生成之后磁盘变了（runs/helmet 变成了一个代码仓库）：执行前复查，一项都不移动。"""
    make_run("helmet")
    plan = build_plan(dataset="helmet")
    (workspace / "runs" / "helmet" / ".git").mkdir()
    with pytest.raises(ProtectedPathError):
        move_to_trash(plan, command="test")
    assert (workspace / "runs" / "helmet").is_dir()
    assert not (workspace / ".odp" / "trash").exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows 上创建软链接需要额外权限")
def test_symlink_is_moved_but_its_target_is_untouched(workspace, tmp_path):
    """移动的是软链接本身，它指向的数据原地不动。"""
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "a.jpg").write_bytes(b"x")
    (workspace / "runs" / "helmet").mkdir()
    (workspace / "runs" / "helmet" / "raw").symlink_to(precious, target_is_directory=True)
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    assert batch.stored("runs/helmet/raw").is_symlink()
    assert (precious / "a.jpg").read_bytes() == b"x"


# ---------------------------------------------------------------- 第 7 步：中途失败与回滚
def test_failure_midway_rolls_everything_back(workspace, make_run, fail_moves):
    """第二项移动失败：第一项放回原处，回收区不留这一批，历史记下“已回滚”。"""
    make_run("helmet")
    make_run(None, stage="check")  # 计划有两项：runs/_workspace、runs/helmet
    fail_moves(PermissionError("文件正被另一个程序使用"), into={"runs/helmet"})
    with pytest.raises(TrashError) as caught:
        move_to_trash(build_plan(all_areas=True), command="test")
    assert "runs/helmet" in caught.value.message
    assert "放回了原处" in caught.value.hint
    assert (workspace / "runs" / "_workspace").is_dir()
    assert (workspace / "runs" / "helmet").is_dir()
    assert list((workspace / ".odp" / "trash").iterdir()) == []
    [record] = read_jsonl(paths.history_file())
    assert record["result"] == "rolled_back"
    assert "PermissionError" in record["error"]


def test_ctrl_c_midway_rolls_back_and_reraises(workspace, make_run, fail_moves):
    """移动中按 Ctrl+C：先放回，再把 KeyboardInterrupt 原样抛出（命令行据此返回退出码 130）。"""
    make_run("helmet")
    make_run(None, stage="check")
    fail_moves(KeyboardInterrupt(), into={"runs/helmet"})
    with pytest.raises(KeyboardInterrupt):
        move_to_trash(build_plan(all_areas=True), command="test")
    assert (workspace / "runs" / "_workspace").is_dir()
    assert (workspace / "runs" / "helmet").is_dir()


def test_failed_rollback_keeps_the_batch(workspace, make_run, fail_moves):
    """连放回都失败了：保留这一批和清单（状态停在 moving），提示说明内容在哪、怎么处理。"""
    make_run("helmet")
    make_run(None, stage="check")
    # 移入 helmet 时出错，回滚时放回 _workspace 也出错
    fail_moves(OSError("磁盘出错"), into={"runs/helmet"}, back={"runs/_workspace"})
    with pytest.raises(TrashError) as caught:
        move_to_trash(build_plan(all_areas=True), command="test")
    assert trash.MANIFEST in caught.value.hint
    [batch_dir] = (workspace / ".odp" / "trash").iterdir()
    assert read_json(batch_dir / trash.MANIFEST)["status"] == "moving"
    assert (batch_dir / "files" / "runs" / "_workspace").is_dir()
    assert read_jsonl(paths.history_file())[0]["result"] == "partial"


# ---------------------------------------------------------------- 第 9 步：查看回收区
def test_list_trash_newest_first(workspace, make_run, fixed_ids):
    """回收区里的批次按时间倒序列出，带范围、文件数、大小和状态。"""
    make_run("helmet")
    make_run("vest")
    move_to_trash(build_plan(dataset="helmet"), command="test")
    move_to_trash(build_plan(dataset="vest"), command="test")
    batches = list_trash()
    assert [b.id for b in batches] == ["20261214-110000-bbbb", "20261214-100000-aaaa"]
    assert batches[0].scope == "dataset:vest"
    assert batches[0].status == "done"
    assert batches[0].files > 0 and batches[0].size > 0
    assert batches[0].created_at


def test_list_trash_when_empty(workspace):
    """还没有清理过：回收区不存在，返回空列表。"""
    assert list_trash() == []


def test_list_trash_skips_unreadable_and_foreign_entries(workspace, make_run, fixed_ids, caplog):
    """清单写坏了的批次跳过并警告；名字不是编号的目录不认。"""
    make_run("helmet")
    good = move_to_trash(build_plan(dataset="helmet"), command="test")
    broken = workspace / ".odp" / "trash" / "20261214-090000-dead"
    broken.mkdir()
    (broken / trash.MANIFEST).write_text("{ 写坏了", encoding="utf-8")
    (workspace / ".odp" / "trash" / "notes").mkdir()
    with caplog.at_level(logging.WARNING):
        batches = list_trash()
    assert [b.id for b in batches] == [good.id]
    assert "20261214-090000-dead" in caplog.text


# ---------------------------------------------------------------- 第 10 步：恢复
def test_restore_puts_everything_back(workspace, make_run):
    """恢复：内容回到原处，回收区不再有这一批，历史记下一次恢复。"""
    run = make_run("helmet")
    before = sorted(p.relative_to(workspace) for p in run.rglob("*"))
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    result = restore(batch.id, command="test")
    assert result.restored == ["runs/helmet"]
    assert result.merged == []
    assert result.conflicts == []
    assert sorted(p.relative_to(workspace) for p in run.rglob("*")) == before
    assert not batch.dir.exists()
    assert read_jsonl(paths.history_file())[-1]["action"] == "restore"


def test_restore_merges_with_new_content(workspace, make_run):
    """清理之后又训练了一次，再恢复：新旧运行并存。运行编号不会重复，所以不会冲突。"""
    old = make_run("helmet")
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    new = make_run("helmet")
    result = restore(batch.id, command="test")
    assert result.conflicts == []
    assert old.is_dir() and new.is_dir()


def test_restore_never_overwrites(workspace, make_run):
    """原位置已有同名文件：不覆盖，旧文件留在回收区，报告冲突，这一批标为部分恢复。"""
    make_run("helmet")
    notes = workspace / "runs" / "helmet" / "notes.txt"
    notes.write_text("旧", encoding="utf-8")
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    notes.parent.mkdir(parents=True)
    notes.write_text("新", encoding="utf-8")
    result = restore(batch.id, command="test")
    assert result.restored == []
    assert result.merged == ["runs/helmet"]
    assert result.conflicts == ["runs/helmet/notes.txt"]
    assert notes.read_text(encoding="utf-8") == "新"
    assert batch.stored("runs/helmet/notes.txt").read_text(encoding="utf-8") == "旧"
    assert read_json(batch.dir / trash.MANIFEST)["status"] == "partial"
    assert (workspace / "runs" / "helmet" / "train").is_dir()  # 不冲突的部分照常放回


def test_restore_an_interrupted_batch(workspace, make_run, fail_moves, monkeypatch):
    """那次清理中途出了事、回滚也失败（清单停在 moving）：恢复时放回已经移进来的部分。"""
    make_run("helmet")
    make_run(None, stage="check")
    real_move = fail_moves(OSError("磁盘出错"), into={"runs/helmet"}, back={"runs/_workspace"})
    with pytest.raises(TrashError):
        move_to_trash(build_plan(all_areas=True), command="test")
    monkeypatch.setattr(trash, "move_entry", real_move)  # 故障排除了：换回真正的搬动
    [batch] = list_trash()
    result = restore(batch.id, command="test")
    assert result.restored == ["runs/_workspace"]
    assert (workspace / "runs" / "_workspace").is_dir()
    assert (workspace / "runs" / "helmet").is_dir()
    assert list_trash() == []


def test_find_batch_by_prefix(workspace, make_run, fixed_ids):
    """编号可以只写前几位；前缀匹配到多批、或者找不到，都报错并给出提示。"""
    make_run("helmet")
    make_run("vest")
    move_to_trash(build_plan(dataset="helmet"), command="test")
    move_to_trash(build_plan(dataset="vest"), command="test")
    with pytest.raises(TrashNotFoundError, match="匹配到 2 批"):
        restore("20261214", command="test")
    with pytest.raises(TrashNotFoundError, match="没有编号为"):
        restore("20990101", command="test")
    assert restore("20261214-10", command="test").batch_id == "20261214-100000-aaaa"


def test_tampered_manifest_is_refused(workspace, make_run):
    """清单被改成指向工作区之外：恢复前检查，一项都不动。"""
    make_run("helmet")
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    info = read_json(batch.dir / trash.MANIFEST)
    info["items"][0]["rel"] = "../outside"
    (batch.dir / trash.MANIFEST).write_text(__import__("json").dumps(info), encoding="utf-8")
    with pytest.raises(ProtectedPathError, match="受保护"):
        restore(batch.id, command="test")
    assert batch.stored("runs/helmet").is_dir()


# ---------------------------------------------------------------- 第 11 步：清空
def age(batch, days):
    """把一批的清理时间改成 days 天以前（直接改清单，模拟时间流逝）。"""
    info = read_json(batch.dir / trash.MANIFEST)
    when = datetime.now().astimezone() - timedelta(days=days)
    info["created_at"] = when.isoformat(timespec="seconds")
    write_json(batch.dir / trash.MANIFEST, info)


def test_plan_empty_selects_old_batches(workspace, make_run, fixed_ids):
    """只选清理时间早于给定天数的批次；0 表示全部。选择本身不删除任何东西。"""
    make_run("helmet")
    make_run("vest")
    old = move_to_trash(build_plan(dataset="helmet"), command="test")
    new = move_to_trash(build_plan(dataset="vest"), command="test")
    age(old, 40)
    age(new, 1)
    assert [b.id for b in plan_empty(30)] == [old.id]
    assert [b.id for b in plan_empty(0)] == [new.id, old.id]
    assert old.dir.is_dir() and new.dir.is_dir()


def test_plan_empty_rejects_negative_days(workspace):
    """天数不能为负。"""
    with pytest.raises(ValueError):
        plan_empty(-1)


def test_empty_trash_deletes_for_good(workspace, make_run):
    """清空：批次被永久删除，返回释放的字节数，历史记下删除了哪些批次。"""
    make_run("helmet")
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    freed = empty_trash(plan_empty(0), command="odp trash empty --older-than 0 --yes")
    assert freed == batch.size
    assert list((workspace / ".odp" / "trash").iterdir()) == []
    record = read_jsonl(paths.history_file())[-1]
    assert record["action"] == "empty"
    assert record["trash_ids"] == [batch.id]


def test_leftover_from_interrupted_empty_is_cleaned(workspace, make_run):
    """上次删到一半留下的 .deleting 目录：不算回收区里的一批，下次清空时一并删除。"""
    leftover = workspace / ".odp" / "trash" / f"20261214-090000-dead{trash.DELETING}"
    (leftover / "files").mkdir(parents=True)
    (leftover / "files" / "half.bin").write_bytes(b"0" * 10)
    assert list_trash() == []
    make_run("helmet")
    move_to_trash(build_plan(dataset="helmet"), command="test")
    empty_trash(plan_empty(0), command="test")
    assert not leftover.exists()


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root 不受文件权限限制，测不出效果"
)
def test_read_only_content_can_be_emptied(workspace, make_run):
    """只读文件、只读目录（训练框架有时会这样保存权重）也能被清空。"""
    folder = make_run("helmet") / "weights"
    (folder / "best.pt").chmod(stat.S_IREAD)  # Windows：只读文件删不掉
    folder.chmod(stat.S_IREAD | stat.S_IEXEC)  # Linux、macOS：只读目录里的文件删不掉
    move_to_trash(build_plan(dataset="helmet"), command="test")
    empty_trash(plan_empty(0), command="test")
    assert list((workspace / ".odp" / "trash").iterdir()) == []
