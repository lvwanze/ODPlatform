"""odp trash：查看和管理回收区（ADR 0012）。

和 odp reset 调用同一个功能模块 odplatform.reset，但它是另一个顶层命令，所以单独一个文件：
每个顶层命令一个文件，看文件名就知道命令在哪里（AGENTS.md 第 8 条）。
"""

import click

from odplatform.cli.table import format_table, human_size
from odplatform.reset.empty import empty_trash, plan_empty
from odplatform.reset.plan import describe_scope
from odplatform.reset.restore import restore
from odplatform.reset.trash import BatchStatus, TrashBatch, list_trash

STATUS_TEXT = {  # 清单里的状态写成人话
    BatchStatus.MOVING: "未完成",
    BatchStatus.DONE: "已移入",
    BatchStatus.PARTIAL: "部分恢复",
}


def _batch_table(batches: list[TrashBatch]) -> list[str]:
    """回收区批次的表格：编号、时间、范围、项数、文件数、大小、状态。"""
    header = ["编号", "时间", "范围", "项数", "文件数", "大小", "状态"]
    rows = [
        [
            b.id,
            b.created_at[:19].replace("T", " "),  # 2026-12-14T10:30:12+08:00 -> 2026-12-14 10:30:12
            describe_scope(b.scope),
            str(len(b.items)),
            f"{b.files:,}",
            human_size(b.size),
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
    total = human_size(sum(b.size for b in batches))
    if not yes:
        click.echo(f"dry-run（演练模式，没有删除任何文件）：以下 {len(batches)} 批将被永久删除")
        for line in _batch_table(batches):
            click.echo(f"  {line}")
        click.echo(f"共 {total}。确认无误后加 --yes 执行；永久删除之后不能恢复。")
        return
    freed = empty_trash(batches, command=f"odp trash empty --older-than {older_than} --yes")
    click.echo(f"已永久删除 {len(batches)} 批，释放 {human_size(freed)}。")
