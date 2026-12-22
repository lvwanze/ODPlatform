"""odp reset 与 odp trash：清理工作区里的生成物，管理回收区（ADR 0012）。

默认 dry-run（演练模式）：只列出将要处理的内容，不改动任何文件；加 --yes 才执行，
执行时移入回收区，不直接删除。
命令行只负责解析参数和输出，范围怎么算、哪些能动、怎么移动，都在 odplatform.reset 里。
"""

import click

from odplatform.cli.table import format_table
from odplatform.reset.clean import move_to_trash
from odplatform.reset.empty import empty_trash, plan_empty
from odplatform.reset.plan import Plan, build_plan
from odplatform.reset.restore import restore
from odplatform.reset.trash import BatchStatus, TrashBatch, list_trash

STATUS_TEXT = {  # 状态写成人话
    BatchStatus.MOVING: "未完成",
    BatchStatus.DONE: "已移入",
    BatchStatus.PARTIAL: "部分恢复",
}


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
    return "全部生成区"


def _plan_lines(plan: Plan) -> list[str]:
    """计划的每一项一行：路径、文件数、大小，三列对齐。"""
    width = max(len(item.rel) for item in plan.items)  # 路径都是英文，按字符数对齐即可
    return [
        f"  {item.rel:<{width}}  {item.files:>8,} 个文件  {_size(item.size):>9}"
        for item in plan.items
    ]


def _total(plan: Plan) -> str:
    """合计一行。"""
    return f"共 {len(plan.items)} 项，{plan.files:,} 个文件，{_size(plan.size)}。"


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
        click.echo(f"没有需要清理的内容（范围：{_scope_text(plan.scope)}）。")
        return
    if not yes:
        click.echo(f"dry-run（演练模式，没有改动任何文件），范围：{_scope_text(plan.scope)}")
        for line in _plan_lines(plan):
            click.echo(line)
        click.echo(_total(plan))
        click.echo("确认无误后加 --yes 执行：内容会移入回收区，可以用 odp trash restore 恢复。")
        return
    batch = move_to_trash(plan, command=_command(dataset, all_areas))
    click.echo(f"已移入回收区，编号 {batch.id}：")
    for line in _plan_lines(plan):
        click.echo(line)
    click.echo(_total(plan))
    click.echo(f"需要恢复时执行：odp trash restore {batch.id}")


def _batch_table(batches: list[TrashBatch]) -> list[str]:
    """回收区批次的表格：编号、时间、范围、项数、文件数、大小、状态。"""
    header = ["编号", "时间", "范围", "项数", "文件数", "大小", "状态"]
    rows = [
        [
            b.id,
            b.created_at[:19].replace("T", " "),  # 2026-12-14T10:30:12+08:00 -> 2026-12-14 10:30:12
            _scope_text(b.scope),
            str(len(b.items)),
            f"{b.files:,}",
            _size(b.size),
            STATUS_TEXT.get(b.status, b.status),
        ]
        for b in batches
    ]
    return format_table(header, rows)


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
    for line in _batch_table(batches):
        click.echo(line)
    if any(b.status == BatchStatus.MOVING for b in batches):
        click.echo(
            "“未完成”表示那次清理的进程被强制结束了：用 odp trash restore <编号> 放回已移走的部分。"
        )


@trash_group.command("restore")
@click.argument("key", metavar="编号")
def trash_restore_cmd(key: str) -> None:
    """把回收区里的一批放回原处。编号可以只写前几位；原位置已有的同名内容不会被覆盖。"""
    result = restore(key, command=f"odp trash restore {key}")
    click.echo(f"已从回收区恢复 {result.batch_id}：")
    for rel in result.restored:
        click.echo(f"  放回 {rel}")
    for rel in result.merged:
        click.echo(f"  合并 {rel}（有同名内容，没有覆盖）")
    if result.conflicts:
        click.echo(f"以下 {len(result.conflicts)} 项的原位置已有同名内容，没有覆盖，仍留在回收区：")
        for rel in result.conflicts:
            click.echo(f"  {rel}")
        click.echo(f"它们在 .odp/trash/{result.batch_id}/files/ 下，请对比后手动处理。")


@trash_group.command("empty")
@click.option(
    "--older-than",
    "older_than",
    type=click.IntRange(min=0),
    default=30,
    show_default=True,
    metavar="天数",
    help="只删除这么多天以前的批次；0 表示全部。",
)
@click.option("--yes", is_flag=True, help="确认执行：永久删除，不能恢复。")
def trash_empty_cmd(older_than: int, yes: bool) -> None:
    """永久删除回收区里较早的批次。默认 dry-run：只列出将要删除的内容。"""
    batches = plan_empty(older_than)
    if not batches:
        click.echo(f"回收区里没有 {older_than} 天以前的批次。" if older_than else "回收区是空的。")
        return
    total = _size(sum(b.size for b in batches))
    if not yes:
        click.echo(f"dry-run（演练模式，没有删除任何文件）：以下 {len(batches)} 批将被永久删除")
        for line in _batch_table(batches):
            click.echo(f"  {line}")
        click.echo(f"共 {total}。确认无误后加 --yes 执行；永久删除之后不能恢复。")
        return
    freed = empty_trash(batches, command=f"odp trash empty --older-than {older_than} --yes")
    click.echo(f"已永久删除 {len(batches)} 批，释放 {_size(freed)}。")
