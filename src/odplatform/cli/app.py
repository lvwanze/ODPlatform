"""根命令 odp。

命令行只负责三件事：解析参数、调用功能、输出结果（ADR 0003）。业务逻辑写在各自的模块里，
这样同一个功能既能被命令行调用，也能被测试和将来的其他界面直接调用。
"""

import click

from odplatform import __version__


# 定义一个命令组，所有的子命令都挂在它的下面
# 自动提供--version，我们给他一个短名字-V.这里的help_option_names让-h --help生效
@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(
    __version__, "-V", "--version", prog_name="odp", message="%(prog)s %(version)s"
)
def cli() -> None:
    """ODPlatform 命令行：通用视觉平台。"""
