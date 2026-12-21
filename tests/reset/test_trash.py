"""回收区：清单先行，只移动不删除，每次操作都留下记录。"""

import os

import pytest

from odplatform.common import paths
from odplatform.common.fileio import read_json, read_jsonl
from odplatform.reset import trash
from odplatform.reset.plan import ProtectedPathError, build_plan
from odplatform.reset.trash import move_to_trash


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
    real_move = trash._move

    def spy(source, target):
        [manifest] = (workspace / ".odp" / "trash").glob(f"*/{trash.MANIFEST}")
        seen.append(read_json(manifest)["items"][0]["state"])
        real_move(source, target)

    monkeypatch.setattr(trash, "_move", spy)
    move_to_trash(build_plan(dataset="helmet"), command="test")
    assert seen == ["pending"]


def test_moving_is_a_rename_not_a_copy(workspace, make_run):
    """同一块磁盘上，移动只是改名：还是原来那个文件（编号不变），没有复制数据。"""
    weights = make_run("helmet") / "weights" / "best.pt"
    inode = weights.stat().st_ino
    batch = move_to_trash(build_plan(dataset="helmet"), command="test")
    assert batch.stored(weights.relative_to(workspace).as_posix()).stat().st_ino == inode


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
