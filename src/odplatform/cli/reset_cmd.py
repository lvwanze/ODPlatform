"""odp reset 与 odp trash：清理工作区里的生成物，管理回收区（ADR 0012）。

默认 dry-run（演练模式）：只列出将要处理的内容，不改动任何文件；加 --yes 才执行，
执行时移入回收区，不直接删除。
命令行只负责解析参数和输出，范围怎么算、哪些能动、怎么移动，都在 odplatform.reset 里。
"""

import click

from odplatform.cli.table import format_table
from odplatform.reset.plan import Plan, build_plan
from odplatform.reset.trash import move_to_trash, list_trash

STATUS_TEXT = {"moving": "未完成", "done": "已移入"}  # 清单里的状态写成人话


def _size(n: int) -> str:
    """字节数换成便于阅读的写法，按 1024 进位：1536 -> "1.5 KB"。"""
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{n} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def _scope_text(scope: str) -> str:
    """把计划里的范围写成人话："dataset:helmet" -> "数据集 helmet"，"all" -> "全部生成区"。"""
    if scope.startswith("dataset:"):
        return f"数据集 {scope.removeprefix('dataset:')}"
    return "全部生成区\n"


def _plan_lines(plan: Plan) -> list[str]:
    """计划的每一项一行：路径、文件数、大小，三列对齐。"""
    width = max(len(item.rel) for item in plan.items)  # 路径都是英文，按字符数对齐即可
    return [
        f"  {item.rel:<{width}}  {item.files:>8,} 个文件  {_size(item.size):>9}"
        for item in plan.items
    ]


def _total(plan: Plan) -> str:
    """合计一行。"""
    return f"\n共 {len(plan.items)} 项，{plan.files:,} 个文件，{_size(plan.size)}。"


def _command(dataset: str | None, all_areas: bool) -> str:
    """这次执行对应的完整命令，写进清单和操作历史。"""
    scope = "--all" if all_areas else f"--dataset {dataset}"
    return f"odp reset {scope} --yes"


@click.command("reset")
@click.option("--dataset", metavar="名称", help="只清理这个数据集的生成物。")
@click.option(
    "--all", "all_areas", is_flag=True, help="清理全部生成区，工作区回到刚初始化时的样子。"
)
@click.option("--yes", is_flag=True, help="确认执行：把列出的内容移入回收区。")
def reset_cmd(dataset: str | None, all_areas: bool, yes: bool) -> None:
    """清理工作区里的生成物。默认 dry-run：只列出将要处理的内容；加 --yes 才执行。"""
    if (dataset is not None) == all_areas:  # 范围必须明确：不给默认值，免得手滑清掉全部
        raise click.UsageError("请指定 --dataset 名称 或 --all，二者选一")
    plan = build_plan(dataset=dataset, all_areas=all_areas)
    if not plan.items:
        click.echo(f"没有需要清理的内容（范围：{_scope_text(plan.scope)}）。\n")
        return
    if not yes:
        click.echo(f"dry-run（演练模式，没有改动任何文件），范围：{_scope_text(plan.scope)} \n")
        for line in _plan_lines(plan):
            click.echo(line)
        click.echo(_total(plan))
        click.echo("确认无误后加 --yes 执行：内容会移入回收区 .odp/trash/，不会直接删除。\n")
        return
    batch = move_to_trash(plan, command=_command(dataset, all_areas))
    click.echo(f"已移入回收区，编号 {batch.id}：\n")
    for line in _plan_lines(plan):
        click.echo(line)
    click.echo(_total(plan))
    click.echo(f"回收区位置：.odp/trash/{batch.id}/")


@click.group("trash")
def trash_group() -> None:
    """查看和管理回收区。"""


@trash_group.command("list")
def trash_list_cmd() -> None:
    """列出回收区里的每一批，新的在前。"""
    batches = list_trash()
    if not batches:
        click.echo("回收区是空的。")
        return
    header = ["编号", "时间", "范围", "项数", "文件数", "大小", "状态"]
    rows = [
        [
            b.id,
            b.created_at[:19].replace("T", " "),
            # 2026-12-14T10:30:12+08:00 -> 2026-12-14 10:30:12
            _scope_text(b.scope),
            str(len(b.items)),
            f"{b.files:,}",
            _size(b.size),
            STATUS_TEXT.get(b.status, b.status),
        ]
        for b in batches
    ]
    for line in format_table(header, rows):
        click.echo(line)
    if any(b.status == "moving" for b in batches):
        click.echo("“未完成”表示那次清理的进程被强制结束了，清单里记着每一项原来的位置。")
