"""根命令 odp。

命令行只负责三件事：解析参数、调用功能、输出结果（ADR 0003）。业务逻辑写在各自的模块里，
这样同一个功能既能被命令行调用，也能被测试和将来的其他界面直接调用。

错误与退出码在这里统一处理（ADR 0004）：
- OdpError：只显示“错误：……”和“提示：……”，退出码 1；
- 命令用法错误：由 click 显示用法说明，退出码 2；
- Ctrl+C：退出码 130；
- 其他异常是程序缺陷，原样抛出，保留完整堆栈。
"""

import sys

import click

from odplatform import __version__
from odplatform.common.errors import ExitCode, OdpError


class OdpGroup(click.Group):
    """odp的命令组：我在click的基础上统一处理错误和推出码"""

    def main(self, *args, **kwargs):
        """运行命令，把各类错误转换成统一的输出和推出码"""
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


def show_error(exc: OdpError) -> None:
    """把用户能处理的错误写到标准错误：一行说明，一行提示"""
    click.echo(click.style("错误：", fg="red", bold=True) + exc.message, err=True)
    if exc.hint:
        click.echo(click.style("提示：", fg="cyan") + exc.hint, err=True)


# 定义一个命令组，所有的子命令都挂在它的下面
# 自动提供--version，我们给他一个短名字-V.这里的help_option_names让-h --help生效
@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(
    __version__, "-V", "--version", prog_name="odp", message="%(prog)s %(version)s"
)
def cli() -> None:
    """ODPlatform 命令行：通用视觉平台。"""
