"""恢复：放回原处，与新内容合并，同名的不覆盖。"""

import json

import pytest

from odplatform.common import paths
from odplatform.common.fileio import read_json, read_jsonl
from odplatform.reset import trash
from odplatform.reset.clean import move_to_trash
from odplatform.reset.errors import ProtectedPathError, TrashError
from odplatform.reset.plan import build_plan
from odplatform.reset.restore import restore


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
    [batch] = trash.list_trash()
    result = restore(batch.id, command="test")
    assert result.restored == ["runs/_workspace"]
    assert (workspace / "runs" / "_workspace").is_dir()
    assert (workspace / "runs" / "helmet").is_dir()
    assert trash.list_trash() == []


def test_tampered_manifest_is_refused(workspace, make_run):
    """清单被改成指向工作区之外：恢复前检查，一项都不动。"""
    make_run("helmet")
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    info = read_json(batch.dir / trash.MANIFEST)
    info["items"][0]["rel"] = "../outside"
    (batch.dir / trash.MANIFEST).write_text(json.dumps(info), encoding="utf-8")
    with pytest.raises(ProtectedPathError, match="受保护"):
        restore(batch.id, command="test")
    assert batch.stored("runs/helmet").is_dir()
