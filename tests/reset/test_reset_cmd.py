"""odp reset 命令：默认 dry-run，范围必须明确。"""

from click.testing import CliRunner

from odplatform.cli import cli
from odplatform.common.fileio import read_jsonl
from odplatform.reset import trash


def reset(*args):
    """执行 odp reset，返回结果。"""
    return CliRunner().invoke(cli, ["reset", *args])


def test_reset_defaults_to_dry_run(workspace, make_run):
    """不加任何确认参数：只列出将要处理的内容，文件原封不动。"""
    make_run("helmet")
    make_run("vest")
    result = reset("--dataset", "helmet")
    assert result.exit_code == 0
    assert "dry-run" in result.stdout
    assert "runs/helmet" in result.stdout
    assert "runs/vest" not in result.stdout
    assert (workspace / "runs" / "helmet").is_dir()


def test_reset_all_lists_every_item(workspace, make_run):
    """--all 列出全部生成区里的每一项，并给出合计。"""
    make_run("helmet")
    make_run("vest")
    result = reset("--all")
    assert result.exit_code == 0
    assert "范围：全部生成区" in result.stdout
    assert "runs/helmet" in result.stdout
    assert "runs/vest" in result.stdout
    assert "共 2 项" in result.stdout


def test_reset_shows_sizes_readably(workspace):
    """大小按 1024 进位，写成便于阅读的单位。"""
    folder = workspace / "runs" / "helmet"
    folder.mkdir()
    (folder / "a.bin").write_bytes(b"0" * 1536)
    result = reset("--dataset", "helmet")
    assert "1 个文件" in result.stdout
    assert "1.5 KB" in result.stdout


def test_reset_requires_exactly_one_scope(workspace):
    """--dataset 和 --all 必须二选一：都不给或都给，是用法错误，退出码 2。"""
    assert reset().exit_code == 2
    assert reset("--dataset", "helmet", "--all").exit_code == 2


def test_reset_with_nothing_to_clean(workspace):
    """没有需要清理的内容：说一声，正常结束。"""
    result = reset("--dataset", "helmet")
    assert result.exit_code == 0
    assert "没有需要清理的内容" in result.stdout


def test_reset_rejects_invalid_dataset_name(workspace):
    """数据集名不合法：显示错误与提示，退出码 1。"""
    result = reset("--dataset", "Helmet")
    assert result.exit_code == 1
    assert "错误：" in result.stderr


# ---------------------------------------------------------------- 第 6 步：--yes 才执行
def test_dry_run_tells_how_to_execute(workspace, make_run):
    """dry-run 的最后一行告诉用户怎么真正执行，以及执行会发生什么。"""
    make_run("helmet")
    result = reset("--dataset", "helmet")
    assert "加 --yes 执行" in result.stdout
    assert "回收区" in result.stdout


def test_reset_yes_moves_into_trash(workspace, make_run):
    """加 --yes：移入回收区，输出编号。"""
    make_run("helmet")
    result = reset("--dataset", "helmet", "--yes")
    assert result.exit_code == 0
    assert "已移入回收区" in result.stdout
    assert not (workspace / "runs" / "helmet").exists()
    assert len(list((workspace / ".odp" / "trash").iterdir())) == 1


def test_reset_is_not_a_run(workspace, make_run):
    """清理不是一次运行：执行后 runs/ 是空的（没有新的运行目录），记录只在操作历史里。"""
    make_run("helmet")
    make_run(None, stage="check")
    reset("--all", "--yes")
    assert list((workspace / "runs").iterdir()) == []
    [record] = read_jsonl(workspace / ".odp" / "history.jsonl")
    assert record["command"] == "odp reset --all --yes"


# ---------------------------------------------------------------- 第 7 步：失败时说人话
def test_reset_failure_shows_error_and_hint(workspace, make_run, monkeypatch):
    """移动失败：显示“错误：……”“提示：……”，退出码 1，内容仍在原处。"""
    make_run("helmet")

    def broken(source, target):
        raise PermissionError("文件正被另一个程序使用")

    monkeypatch.setattr(trash, "_move", broken)
    result = reset("--dataset", "helmet", "--yes")
    assert result.exit_code == 1
    assert "错误：" in result.stderr
    assert "提示：" in result.stderr
    assert (workspace / "runs" / "helmet").is_dir()


# ---------------------------------------------------------------- 第 9 步：odp trash list
def test_trash_list_shows_batches(workspace, make_run):
    """清理之后，odp trash list 能看到这一批：编号、范围、状态。"""
    make_run("helmet")
    reset("--dataset", "helmet", "--yes")
    result = CliRunner().invoke(cli, ["trash", "list"])
    assert result.exit_code == 0
    [batch_dir] = (workspace / ".odp" / "trash").iterdir()
    assert batch_dir.name in result.stdout
    assert "数据集 helmet" in result.stdout
    assert "已移入" in result.stdout


def test_trash_list_when_empty(workspace):
    """回收区是空的：说一声。"""
    result = CliRunner().invoke(cli, ["trash", "list"])
    assert result.exit_code == 0
    assert "回收区是空的" in result.stdout


# ---------------------------------------------------------------- 第 10 步：odp trash restore
def test_trash_restore_command(workspace, make_run):
    """odp reset --yes 的输出里给出恢复命令；照着执行，内容回到原处。"""
    make_run("helmet")
    result = reset("--dataset", "helmet", "--yes")
    [batch_dir] = (workspace / ".odp" / "trash").iterdir()
    assert f"odp trash restore {batch_dir.name}" in result.stdout
    result = CliRunner().invoke(cli, ["trash", "restore", batch_dir.name])
    assert result.exit_code == 0
    assert "放回 runs/helmet" in result.stdout
    assert (workspace / "runs" / "helmet").is_dir()


def test_trash_restore_unknown_id(workspace):
    """编号不存在：显示错误与提示，退出码 1。"""
    result = CliRunner().invoke(cli, ["trash", "restore", "20990101-000000-0000"])
    assert result.exit_code == 1
    assert "odp trash list" in result.stderr


# ---------------------------------------------------------------- 第 11 步：odp trash empty
def test_trash_empty_defaults_to_dry_run(workspace, make_run):
    """odp trash empty 默认 dry-run：只列出，不删除；加 --yes 才永久删除。"""
    make_run("helmet")
    reset("--dataset", "helmet", "--yes")
    runner = CliRunner()
    result = runner.invoke(cli, ["trash", "empty", "--older-than", "0"])
    assert result.exit_code == 0
    assert "dry-run" in result.stdout
    assert len(list((workspace / ".odp" / "trash").iterdir())) == 1
    result = runner.invoke(cli, ["trash", "empty", "--older-than", "0", "--yes"])
    assert result.exit_code == 0
    assert "已永久删除 1 批" in result.stdout
    assert list((workspace / ".odp" / "trash").iterdir()) == []


def test_trash_empty_keeps_recent_batches_by_default(workspace, make_run):
    """默认只删 30 天以前的：刚清理的批次不受影响。"""
    make_run("helmet")
    reset("--dataset", "helmet", "--yes")
    result = CliRunner().invoke(cli, ["trash", "empty", "--yes"])
    assert result.exit_code == 0
    assert "没有 30 天以前的批次" in result.stdout
    assert len(list((workspace / ".odp" / "trash").iterdir())) == 1
