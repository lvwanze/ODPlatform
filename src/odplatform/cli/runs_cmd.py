"""odp runs：查看运行记录。"""

import json
import unicodedata

import click

from odplatform.common.runs import find_run, list_runs

STATUS_TEXT = {"running": "运行中", "succeeded": "成功", "failed": "失败", "interrupted": "已中断"}


def _width(text: str) -> int:
    """字符串在终端里占几格：汉字等全角字符占 2 格。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _pad(text: str, width: int) -> str:
    """按显示宽度补空格左对齐，中文表头也能对齐。"""
    return text + " " * max(width - _width(text), 0)


def _time(info: dict) -> str:
    """2026-12-14T10:15:00+08:00 -> 2026-12-14 10:15:00"""
    return (info.get("started_at") or "")[:19].replace("T", " ")


def _duration(info: dict) -> str:
    seconds = info.get("duration_s")
    return "-" if seconds is None else f"{seconds:.2f} 秒"


@click.group("runs")
def runs() -> None:
    """查看运行记录。"""


@runs.command("list")
@click.option("--dataset", help="只看这个数据集的运行（不属于数据集的用 _workspace）。")
@click.option("--stage", help="只看这个阶段的运行。")
@click.option(
    "--status",
    type=click.Choice(["running", "succeeded", "failed", "interrupted"]),
    help="只看这个状态的运行。",
)
@click.option("--json", "as_json", is_flag=True, help="输出 JSON，便于脚本处理。")
def list_cmd(dataset: str | None, stage: str | None, status: str | None, as_json: bool) -> None:
    """列出运行，新的在前。"""
    items = list_runs(dataset=dataset, stage=stage, status=status)
    if as_json:
        click.echo(json.dumps(items, ensure_ascii=False, indent=2))
        return
    if not items:
        click.echo("还没有运行记录。")
        return
    header = ["运行引用", "状态", "开始时间", "耗时"]
    rows = [
        [i["ref"], STATUS_TEXT.get(i["status"], i["status"]), _time(i), _duration(i)] for i in items
    ]
    widths = [max(_width(row[c]) for row in [header, *rows]) for c in range(len(header))]
    for row in [header, *rows]:
        click.echo("  ".join(_pad(cell, w) for cell, w in zip(row, widths, strict=True)).rstrip())


@runs.command("show")
@click.argument("key")
@click.option("--json", "as_json", is_flag=True, help="输出完整的 run.json。")
def show_cmd(key: str, as_json: bool) -> None:
    """查看一次运行的详情。KEY 可以是完整引用、运行编号或编号的前几位。"""
    info = find_run(key)
    if as_json:
        click.echo(json.dumps(info, ensure_ascii=False, indent=2))
        return
    code = info.get("code") or {}
    dirty = {True: "，有未提交的改动", False: "，无未提交的改动"}.get(code.get("dirty"), "")
    env = info.get("env") or {}
    lines = [
        ("引用", info["ref"]),
        ("命令", info.get("command", "")),
        ("状态", STATUS_TEXT.get(info["status"], info["status"])),
        ("开始", _time(info)),
        ("耗时", _duration(info)),
        ("代码", f"{code.get('git_commit') or '未知'}{dirty}"),
        ("环境", f"Python {env.get('python', '?')}，{env.get('os', '?')}"),
        ("目录", info.get("dir", "")),
    ]
    if info.get("inputs"):
        lines.append(("输入", json.dumps(info["inputs"], ensure_ascii=False)))
    if info.get("summary"):
        lines.append(("摘要", json.dumps(info["summary"], ensure_ascii=False)))
    if info.get("error"):
        lines.append(("错误", f"{info['error']['type']}：{info['error']['message']}"))
    for label, value in lines:
        click.echo(f"{label}    {value}")
