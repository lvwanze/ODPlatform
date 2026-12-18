"""日志：终端走标准错误、按 -v / -q 过滤，文件记录完整信息。"""

import logging
import re

import pytest
from click.testing import CliRunner

from odplatform.cli import cli
from odplatform.common.logs import add_file_handler, remove_handler, setup_logging

log = logging.getLogger("odplatform.demo")  # 模拟平台里的某个模块
other = logging.getLogger("thirdparty.lib")  # 模拟第三方库


@pytest.fixture(autouse=True)
def _no_color_switches(monkeypatch):
    """这些测试检查不上色时的格式：先去掉运行环境里可能设置的上色开关。"""
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)


def test_info_goes_to_stderr_not_stdout(capsys):
    """过程信息写到标准错误，标准输出留给命令的结果。"""
    setup_logging(0)
    log.info("读取 3 个文件")
    out, err = capsys.readouterr()
    assert "读取 3 个文件" in err
    assert out == ""  # 标准输出留给命令的结果


def test_quiet_hides_info_but_shows_warning(capsys):
    """-q：不显示普通信息，警告照常显示。"""
    setup_logging(-1)
    log.info("普通信息")
    log.warning("有点问题")
    err = capsys.readouterr().err
    assert "普通信息" not in err
    assert re.search(
        r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| 警告 \| test_logs\.py:\d+ +\| 有点问题$",
        err,
        re.M,
    )


def test_verbose_shows_debug(capsys, monkeypatch):
    """-v：显示调试信息；只在交互式终端或设置了 FORCE_COLOR 时上色，NO_COLOR 优先。"""
    setup_logging(1)
    log.debug("坐标换算细节")
    err = capsys.readouterr().err
    assert "| 调试 | test_logs.py:" in err  # 日期时间 | 级别 | 文件名:行号 | 正文
    assert "| 坐标换算细节" in err
    assert "\033[" not in err  # 输出不是交互式终端：不上色
    monkeypatch.setenv("FORCE_COLOR", "1")
    setup_logging(1)
    log.debug("上色")
    assert "\033[" in capsys.readouterr().err
    monkeypatch.setenv("NO_COLOR", "1")
    setup_logging(1)
    log.debug("不上色")
    assert "\033[" not in capsys.readouterr().err


def test_third_party_only_warnings(capsys):
    """第三方库只放行警告及以上，即使它自己把级别调低了。"""
    setup_logging(1)
    other.setLevel(logging.INFO)  # 即使第三方库自己把级别调低了
    other.info("第三方的啰嗦信息")
    other.warning("第三方的警告")
    err = capsys.readouterr().err
    assert "第三方的啰嗦信息" not in err
    assert "第三方的警告" in err
    other.setLevel(logging.NOTSET)


def test_setup_twice_does_not_duplicate(capsys):
    """配置两次日志，同一条信息也只出现一次。"""
    setup_logging(0)
    setup_logging(0)
    log.info("只出现一次")
    assert capsys.readouterr().err.count("只出现一次") == 1


def test_file_handler_records_debug_with_location(tmp_path):
    """文件处理器记录调试信息，并带上文件名和行号；终端照样只显示警告。"""
    setup_logging(-1)  # 终端只显示警告，文件仍然记录调试信息
    handler = add_file_handler(tmp_path / "app.log")
    log.debug("写进文件的调试信息")
    remove_handler(handler)
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "写进文件的调试信息" in text
    assert "test_logs.py:" in text  # 带文件名和行号
    assert " test_file_handler_records_debug_with_location | " in text  # 还有函数名


def test_cli_accepts_verbose_and_quiet():
    """根命令接受 -v 和 -q。"""
    runner = CliRunner()
    assert runner.invoke(cli, ["-v", "--version"]).exit_code == 0
    assert runner.invoke(cli, ["-q", "--version"]).exit_code == 0
