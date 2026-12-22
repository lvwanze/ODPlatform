"""odp trash 命令：查看、恢复、清空回收区。"""

from click.testing import CliRunner

from odplatform.cli import cli


def trash_cmd(*args):
    """执行 odp trash，返回结果。"""
    return CliRunner().invoke(cli, ["trash", *args])


def reset(*args):
    """执行 odp reset，返回结果：先清理，回收区里才有东西。"""
    return CliRunner().invoke(cli, ["reset", *args])


def test_trash_list_shows_batches(workspace, make_run):
    """清理之后，odp trash list 能看到这一批：编号、范围、状态。"""
    make_run("helmet")
    reset("--dataset", "helmet", "--yes")
    result = trash_cmd("list")
    assert result.exit_code == 0
    [batch_dir] = (workspace / ".odp" / "trash").iterdir()
    assert batch_dir.name in result.stdout
    assert "数据集 helmet" in result.stdout
    assert "已移入" in result.stdout


def test_trash_list_when_empty(workspace):
    """回收区是空的：说一声。"""
    result = trash_cmd("list")
    assert result.exit_code == 0
    assert "回收区是空的" in result.stdout


# ---------------------------------------------------------------- 第 10 步：odp trash restore
def test_trash_restore_command(workspace, make_run):
    """odp reset --yes 的输出里给出恢复命令；照着执行，内容回到原处。"""
    make_run("helmet")
    result = reset("--dataset", "helmet", "--yes")
    [batch_dir] = (workspace / ".odp" / "trash").iterdir()
    assert f"odp trash restore {batch_dir.name}" in result.stdout
    result = trash_cmd("restore", batch_dir.name)
    assert result.exit_code == 0
    assert "放回 runs/helmet" in result.stdout
    assert (workspace / "runs" / "helmet").is_dir()


def test_trash_restore_unknown_id(workspace):
    """编号不存在：显示错误与提示，退出码 1。"""
    result = trash_cmd("restore", "20990101-000000-0000")
    assert result.exit_code == 1
    assert "odp trash list" in result.stderr


# ---------------------------------------------------------------- 第 11 步：odp trash empty
def test_trash_empty_defaults_to_dry_run(workspace, make_run):
    """odp trash empty 默认 dry-run：只列出，不删除；加 --yes 才永久删除。"""
    make_run("helmet")
    reset("--dataset", "helmet", "--yes")
    result = trash_cmd("empty", "--older-than", "0")
    assert result.exit_code == 0
    assert "dry-run" in result.stdout
    assert len(list((workspace / ".odp" / "trash").iterdir())) == 1
    result = trash_cmd("empty", "--older-than", "0", "--yes")
    assert result.exit_code == 0
    assert "已永久删除 1 批" in result.stdout
    assert list((workspace / ".odp" / "trash").iterdir()) == []


def test_trash_empty_keeps_recent_batches_by_default(workspace, make_run):
    """默认只删 30 天以前的：刚清理的批次不受影响。"""
    make_run("helmet")
    reset("--dataset", "helmet", "--yes")
    result = trash_cmd("empty", "--yes")
    assert result.exit_code == 0
    assert "没有 30 天以前的批次" in result.stdout
    assert len(list((workspace / ".odp" / "trash").iterdir())) == 1
