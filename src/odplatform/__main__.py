"""
支持 python -m odplatform 与 odp 命令等价

在 odp命令找不到时，会调用 python -m odplatform 作为备用入口
"""

from odplatform.cli import cli

if __name__ == "__main__":
    cli(prog_name="odp")
