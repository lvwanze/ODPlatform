"""
ODPlatform：通用视觉平台。

版本号只在 pyproject.toml 中写一次（ADR 0002）。这里从“安装信息”里读取，
两处永远一致：改版本只改 pyproject.toml，不用记得同步改代码。
"""

from importlib.metadata import version

__version__ = version("odplatform")
