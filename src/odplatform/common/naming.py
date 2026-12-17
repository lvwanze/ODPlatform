"""名称规则与运行编号（ADR 0007）。

会变成目录名的名称（数据集名、阶段名等）必须在 Windows、macOS、Linux 上都安全，
所以只允许小写字母、数字、- 和 _。不合法就报错并说明原因，绝不悄悄改名：
悄悄改名会让用户找不到自己的东西。
"""

import re
import secrets
from datetime import datetime

from odplatform.common.errors import InvalidNameError

# 以小写字母或数字开头，后面跟 0～63 个小写字母、数字、- 或 _，总长 1～64
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

# Windows 的保留设备名：即使加了扩展名也无法作为文件或目录名
WINDOWS_RESERVED = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)

# 运行编号：年月日-时分秒-4 位十六进制，例如 20261214-103012-a7c1
RUN_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")


def check_name(name: str, what: str = "名称") -> str:
    """检查名称是否合法，合法时原样返回，便于写成 ``name = check_name(name)``。

    Args:
        name: 要检查的名称。
        what: 这个名称是什么，用在错误信息里，例如“数据集名”“阶段名”。

    Returns:
        原样返回 name。

    Raises:
        InvalidNameError: 名称不合法，错误信息说明原因，提示说明规则。
    """
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise InvalidNameError(
            f"{what}“{name}”不合法",
            hint="只能用小写字母、数字、- 和 _，以字母或数字开头，长度 1～64",
        )
    if name in WINDOWS_RESERVED:
        raise InvalidNameError(
            f"{what}“{name}”是 Windows 的保留设备名，无法作为目录名",
            hint="换一个名字，例如在后面加上 -data",
        )
    return name


def new_run_id(now: datetime | None = None) -> str:
    """生成运行编号：年月日-时分秒-4 位随机十六进制。

    时间放在前面，按名字排序就是按时间排序；随机码让同一秒启动的两次运行几乎不会撞名。

    Args:
        now: 用于生成编号的时间；不传时用当前时间。测试里传固定时间，结果可预期。

    Returns:
        例如 ``"20261214-103012-a7c1"``。
    """
    now = now or datetime.now()
    return f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"  # token_hex(2)：2 字节 = 4 位十六进制


def is_run_id(text: str) -> bool:
    """text 是不是一个格式正确的运行编号。"""
    return RUN_ID_RE.fullmatch(text) is not None
