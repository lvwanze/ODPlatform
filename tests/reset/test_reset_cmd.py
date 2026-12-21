"""odp reset 命令：默认 dry-run，范围必须明确。"""

from click.testing import CliRunner

from odplatform.cli import cli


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
