"""操作历史：维护工作区的每一次操作，都往 .odp/history.jsonl 追加一行（ADR 0012）。

清理不是一次“运行”：它维护的是工作区本身，会移动 runs/ 里的东西。如果把它的记录也放在 runs/ 里，
清理 runs/ 时就会把自己的记录一起移走。所以记录写进平台元数据目录 .odp/：那里永不清理，记录只追加、不改写。
"""

import getpass
from datetime import datetime
from typing import Any

from odplatform.common.fileio import append_jsonl
from odplatform.common.paths import history_file


def record(action: str, **fields: Any) -> None:
    """往操作历史追加一行：什么时间、谁、做了什么。

    Args:
        action: 做了什么，例如 "reset"。
        **fields: 这次操作的其他信息，例如 command、scope、trash_id、result。
    """
    append_jsonl(history_file(), {"time": timestamp(), "user": _user(), "action": action, **fields})


def timestamp() -> str:
    """带时区的当前时间，精确到秒，例如 2026-12-14T10:30:12+08:00。

    操作历史和回收区清单里的时间都用它：同一种写法，两边可以直接对照。
    """
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _user() -> str:
    """当前操作系统的用户名；取不到时（比如某些容器里）记为 "unknown"。"""
    try:
        return getpass.getuser()
    except (OSError, KeyError):  # 没有用户名环境变量、用户数据库里也查不到
        return "unknown"
