"""清空回收区：永久删除较早的批次。整个清理模块里，只有这里真正删除用户的内容（ADR 0012）。

和清理一样分两步：plan_empty 只列出将被删除的批次，不改动任何文件；用户确认之后，
empty_trash 才删除。删除之后不能恢复，所以只删用户确认过的、足够旧的批次。
"""

import logging
import shutil
import stat
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from odplatform.common.paths import trash_dir
from odplatform.reset import history, trash
from odplatform.reset.errors import TrashError

logger = logging.getLogger(__name__)

DELETING = ".deleting"  # 正在永久删除的批次，目录名先加上这个后缀


def plan_empty(older_than_days: float, *, now: datetime | None = None) -> list[trash.TrashBatch]:
    """列出清空回收区时将被永久删除的批次，不改动任何文件。

    Args:
        older_than_days: 只选清理时间在这么多天以前的批次；0 表示全部。
        now: 计算时间差用的“现在”，必须带时区；不传时用当前时间。测试里传固定时间。

    Returns:
        将被删除的批次，新的在前。

    Raises:
        ValueError: 天数为负。
    """
    if older_than_days < 0:
        raise ValueError("天数不能为负")
    cutoff = (now or datetime.now().astimezone()) - timedelta(days=older_than_days)
    return [b for b in trash.list_trash() if datetime.fromisoformat(b.created_at) <= cutoff]


def empty_trash(batches: list[trash.TrashBatch], *, command: str) -> int:
    """永久删除这些批次，返回释放的字节数。删除之后不能恢复。

    每一批先改名为 <编号>.deleting，再删除：改名一瞬间就完成，删除可能要很久。万一删到一半被中断，
    留下的是名字带 .deleting 的目录，list_trash 只认名字是编号的目录，不会再把它当成一批
    （不会出现“清单还在、内容少了一半”的批次），下次清空时一并删掉。上次没删完的残留，这次也一起删除。

    Args:
        batches: plan_empty 选出、并经用户确认的批次。
        command: 触发这次清空的命令，记进操作历史。

    Returns:
        释放的字节数（按清单统计）。

    Raises:
        TrashError: 删除时出错，比如文件正被别的程序占用。
    """
    freed = 0
    for batch in batches:
        doomed = batch.dir.with_name(batch.dir.name + DELETING)
        batch.dir.replace(doomed)  # 回收区内部的改名：从这一刻起它不再是回收区里的一批
        _delete_tree(doomed)
        freed += batch.size
        logger.info("已永久删除：%s", batch.id)
    for leftover in sorted(trash_dir().glob(f"*{DELETING}")):  # 上次删到一半留下的
        _delete_tree(leftover)
        logger.info("已删除上次没删完的残留：%s", leftover.name)
    history.record(
        "empty",
        command=command,
        trash_ids=[b.id for b in batches],
        size=freed,
        result="ok",
    )
    return freed


def _delete_tree(folder: Path) -> None:
    """删除整个目录；只读的文件和目录先改成可写再删。"""
    try:
        shutil.rmtree(folder, onexc=_make_writable_and_retry)
    except OSError as exc:
        raise TrashError(
            f"删除 {folder.name} 时出错：{exc}",
            hint="可能有程序正在使用其中的文件，关闭后再执行一次清空，没删完的部分会一并删除",
        ) from exc


def _make_writable_and_retry(
    function: Callable[[str], object], path: str, exc: BaseException
) -> None:
    """shutil.rmtree 删除失败时调用（参数由 rmtree 规定）：去掉只读属性后再试一次。

    Windows 上只读文件删不掉；Linux、macOS 上只读目录里的东西删不掉。所以把出错的路径
    和它的上级目录都加上写权限。软链接不改：chmod 会跟随软链接，改到它指向的东西身上。
    """
    if not isinstance(exc, PermissionError):  # 不是权限问题，加写权限也没用，原样抛出
        raise exc
    target = Path(path)
    for item in (target.parent, target):
        if not item.is_symlink():
            item.chmod(item.stat().st_mode | stat.S_IWUSR)
    function(path)  # 再试一次；还失败就让异常抛出去
