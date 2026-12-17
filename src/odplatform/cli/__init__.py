"""
命令行入口层

pyproject.toml 里面的 odp = 'odplatform.cli:cli' 指向这里导出的cli
"""

from odplatform.cli.app import cli

__all__ = ["cli"]
