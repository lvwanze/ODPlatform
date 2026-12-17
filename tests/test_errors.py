"""错误分两类：用户能处理的错误只显示说明与提示；程序缺陷保留堆栈。"""

import click
from click.testing import CliRunner

from odplatform.cli.app import OdpGroup
from odplatform.common.errors import ExitCode, OdpError


@click.group(cls=OdpGroup)
def demo() -> None:
    """测试用的命令组：和 odp 用同一个 OdpGroup。"""


@demo.command()
def user_error() -> None:
    """模拟用户能处理的错误。"""
    raise OdpError("配置文件第 7 行写错了", hint="把 clases 改成 classes")


@demo.command()
def bug() -> None:
    """模拟程序缺陷。"""
    raise ZeroDivisionError("division by zero")


@demo.command()
def interrupted() -> None:
    """模拟用户按了 Ctrl+C。"""
    raise KeyboardInterrupt


def test_user_error_shows_message_and_hint_without_traceback():
    """用户能处理的错误：只显示“错误：……”“提示：……”，退出码 1，没有堆栈。"""
    result = CliRunner().invoke(demo, ["user-error"])
    assert result.exit_code == ExitCode.USER_ERROR
    assert "错误：配置文件第 7 行写错了" in result.stderr
    assert "提示：把 clases 改成 classes" in result.stderr
    assert "Traceback" not in result.output


def test_program_bug_is_raised_as_is():
    """程序缺陷：原样抛出，保留堆栈。"""
    result = CliRunner().invoke(demo, ["bug"])
    assert result.exit_code == 1
    assert isinstance(result.exception, ZeroDivisionError)  # 原样抛出，堆栈保留


def test_usage_error_exit_code():
    """命令用法错误：退出码 2。"""
    result = CliRunner().invoke(demo, ["no-such-command"])
    assert result.exit_code == ExitCode.USAGE


def test_keyboard_interrupt_exit_code():
    """按 Ctrl+C：退出码 130。"""
    result = CliRunner().invoke(demo, ["interrupted"])
    assert result.exit_code == ExitCode.INTERRUPTED
