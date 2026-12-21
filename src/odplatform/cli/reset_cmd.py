"""odp reset：清理工作区里的生成物（ADR 0012）。

默认 dry-run（演练模式）：只列出将要处理的内容，不改动任何文件。
命令行只负责解析参数和输出，范围怎么算、哪些能动，都在 odplatform.reset 里。
"""

import click

from odplatform.reset.plan import Plan, build_plan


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


@click.command("reset")
@click.option("--dataset", metavar="名称", help="只清理这个数据集的生成物。")
@click.option(
    "--all", "all_areas", is_flag=True, help="清理全部生成区，工作区回到刚初始化时的样子。"
)
def reset_cmd(dataset: str | None, all_areas: bool) -> None:
    """清理工作区里的生成物。默认 dry-run：只列出将要处理的内容，不改动任何文件。"""
    if (dataset is not None) == all_areas:  # 范围必须明确：不给默认值，免得手滑清掉全部
        raise click.UsageError("请指定 --dataset 名称 或 --all，二者选一")
    plan = build_plan(dataset=dataset, all_areas=all_areas)
    if not plan.items:
        click.echo(f"没有需要清理的内容（范围：{_scope_text(plan.scope)}）。")
        return
    click.echo(f"dry-run（演练模式，没有改动任何文件），范围：{_scope_text(plan.scope)}")
    for line in _plan_lines(plan):
        click.echo(line)
    click.echo(_total(plan))
