"""清空回收区：只删用户确认过的、足够旧的批次，删到一半也收拾得干净。"""

import os
import stat
from datetime import datetime, timedelta

import pytest

from odplatform.common import paths
from odplatform.common.fileio import read_json, read_jsonl, write_json
from odplatform.reset import trash
from odplatform.reset.clean import move_to_trash
from odplatform.reset.empty import DELETING, empty_trash, plan_empty
from odplatform.reset.plan import build_plan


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
    leftover = workspace / ".odp" / "trash" / f"20261214-090000-dead{DELETING}"
    (leftover / "files").mkdir(parents=True)
    (leftover / "files" / "half.bin").write_bytes(b"0" * 10)
    assert trash.list_trash() == []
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
