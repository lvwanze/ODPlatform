"""命令行的基本行为。"""

import subprocess
import sys

from click.testing import CliRunner

from odplatform import __version__
from odplatform.cli import cli


def test_version():
    """odp --version 输出“odp 版本号”。"""
    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == f"odp {__version__}"


def test_short_version_flag():
    """-V 是 --version 的简写。"""
    result = CliRunner().invoke(cli, ["-V"])
    assert result.output.strip() == f"odp {__version__}"


def test_python_m_is_equivalent():
    """python -m odplatform 与 odp 等价。"""
    result = subprocess.run(
        [sys.executable, "-m", "odplatform", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == f"odp {__version__}"
