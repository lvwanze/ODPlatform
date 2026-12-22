"""根命令 odp。

命令行只负责三件事：解析参数、调用功能、输出结果（ADR 0003）。业务逻辑写在各自的模块里，
这样同一个功能既能被命令行调用，也能被测试和将来的其他界面直接调用。

错误与退出码在这里统一处理（ADR 0004）：
- OdpError：只显示“错误：……”和“提示：……”，退出码 1；
- 命令用法错误：由 click 显示用法说明，退出码 2；
- Ctrl+C：退出码 130；
- 其他异常是程序缺陷，原样抛出，保留完整堆栈。
"""

import importlib
import sys

import click

from odplatform import __version__
from odplatform.common.errors import ExitCode, OdpError
from odplatform.common.logs import setup_logging

# 子命令登记表：命令名 -> "模块:对象"。
# 子命令用到时才导入（按需导入）：启动更快，而且某个子命令的模块坏了，只有它不可用。
LAZY_COMMANDS: dict[str, str] = {
    "init": "odplatform.cli.init_cmd:init_cmd",
    "runs": "odplatform.cli.runs_cmd:runs",
    "reset": "odplatform.cli.reset_cmd:reset_cmd",
    "trash": "odplatform.cli.trash_cmd:trash_group",
}


class OdpGroup(click.Group):
    """odp 的命令组：按需导入子命令，统一处理错误和退出码。"""

    def list_commands(self, ctx: click.Context) -> list[str]:
        """列出全部子命令：直接注册的，加上登记表里的。"""
        return sorted({*super().list_commands(ctx), *LAZY_COMMANDS})

    def get_command(self, ctx: click.Context, name: str) -> click.Command | None:
        """按名字取子命令；登记表里的子命令在这里才真正导入。"""
        command = super().get_command(ctx, name)
        if command is not None or name not in LAZY_COMMANDS:
            return command
        module_name, attr = LAZY_COMMANDS[name].split(":")
        try:
            return getattr(importlib.import_module(module_name), attr)
        except Exception as exc:  # 隔离：坏掉的子命令只影响它自己
            return _broken_command(name, exc)

    def main(self, *args, **kwargs):
        """运行命令，并把各类错误转换成统一的输出和退出码。"""
        # standalone_mode=False：让 click 把异常交给我们处理，而不是自己打印后退出
        kwargs.pop("standalone_mode", None)
        try:
            result = super().main(*args, standalone_mode=False, **kwargs)
        except OdpError as exc:
            show_error(exc)
            sys.exit(exc.exit_code)
        except click.ClickException as exc:  # 用法错误：参数写错、命令不存在……
            exc.show()
            sys.exit(exc.exit_code)
        except click.Abort:  # click 把 Ctrl+C 转换成了 Abort
            click.echo("已中断", err=True)
            sys.exit(ExitCode.INTERRUPTED)
        # 正常结束：--help、--version 返回 0；子命令一般返回 None，也算成功
        sys.exit(result if isinstance(result, int) else ExitCode.OK)


def _broken_command(name: str, exc: Exception) -> click.Command:
    """子命令导入失败时的替身：列表里照常显示，执行时报告原因。"""

    @click.command(name=name, help=f"（不可用：{exc}）")
    def broken() -> None:
        raise OdpError(
            f"子命令 {name} 加载失败：{exc}", hint="这是程序缺陷，请把这条信息反馈给开发者"
        )

    return broken


def show_error(exc: OdpError) -> None:
    """把用户能处理的错误写到标准错误：一行说明，一行提示。"""
    click.echo(click.style("错误：", fg="red", bold=True) + exc.message, err=True)
    if exc.hint:
        click.echo(click.style("提示：", fg="cyan") + exc.hint, err=True)


@click.group(cls=OdpGroup, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(
    __version__, "-V", "--version", prog_name="odp", message="%(prog)s %(version)s"
)
@click.option("-v", "--verbose", count=True, help="显示更多过程信息（可叠加，如 -vv）。")
@click.option("-q", "--quiet", is_flag=True, help="只显示警告和错误。")
def cli(verbose: int, quiet: bool) -> None:
    """ODPlatform 命令行：通用视觉平台。"""
    setup_logging(-1 if quiet else verbose)  # 日志只在这里配置一次
