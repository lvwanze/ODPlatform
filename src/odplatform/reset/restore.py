"""恢复：把回收区里的一批放回原处，与原位置的新内容合并，同名的不覆盖（ADR 0012）。

清理之后，原位置常常又有了新内容（比如又训练了一次）。恢复时不能拿回收区里的旧东西覆盖它：
原位置没有的放回去；目录和目录继续往里合并；同名的文件留在回收区里，报告给用户自己处理。
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from odplatform.common.paths import get_workspace, protected_reason
from odplatform.reset import history, trash
from odplatform.reset.errors import ProtectedPathError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RestoreResult:
    """一次恢复的结果。

    Attributes:
        batch_id: 恢复的是哪一批。
        restored: 完整放回原处的项（相对工作区的路径）。
        merged: 和原位置的新内容合并、但有同名内容没有放回的项。
        conflicts: 没有放回的具体路径（原位置已有同名内容），它们仍留在回收区里。
    """

    batch_id: str
    restored: list[str]
    merged: list[str]
    conflicts: list[str]


def restore(key: str, *, command: str) -> RestoreResult:
    """把回收区里的一批放回原处。

    每一项：原位置不存在，就整体放回；原位置已经有了新内容，就逐项合并（见 _merge_back）。
    全部放回后删除这一批；有冲突时保留这一批（里面只剩冲突的内容），状态改为 "partial"。
    那次清理如果中途被强制结束（状态 "moving"），只放回已经移进来的项。

    Args:
        key: 编号或编号的前几位。
        command: 触发这次恢复的命令，记进操作历史。

    Returns:
        恢复结果：完整放回了哪些项、哪些项是合并的、哪些路径因同名留在回收区。

    Raises:
        TrashNotFoundError: 找不到这一批。
        ProtectedPathError: 清单里某一项的原位置受保护（清单被改坏了），一项都没有恢复。
    """
    batch = trash.find_batch(key)
    root = get_workspace()
    for item in batch.items:  # 先全部检查，再动手：清单只是一个文件，可能被改坏
        reason = protected_reason(root / item["rel"])
        if reason is not None:
            raise ProtectedPathError(
                f"清单里的原位置 {item['rel']} 受保护：{reason}",
                hint=f"检查 .odp/trash/{batch.id}/{trash.MANIFEST} 是否被改坏；这次没有恢复任何内容",
            )

    restored: list[str] = []
    merged: list[str] = []
    conflicts: list[str] = []
    for item in batch.items:
        stored = batch.stored(item["rel"])
        if not os.path.lexists(stored):  # 看磁盘：这一项没有移进来，或者已经放回过
            continue
        before = len(conflicts)
        _merge_back(stored, root / item["rel"], root, conflicts)
        if len(conflicts) == before:
            batch.mark(item["rel"], trash.ItemState.RESTORED)
            restored.append(item["rel"])
            logger.info("已放回：%s", item["rel"])
        else:
            batch.mark(item["rel"], trash.ItemState.CONFLICT)
            merged.append(item["rel"])

    if conflicts:
        batch.set_status(trash.BatchStatus.PARTIAL)
        batch.save()
    else:
        batch.discard()  # 内容都放回去了，只剩清单和空目录
    history.record(
        "restore",
        command=command,
        trash_id=batch.id,
        restored=len(restored),
        conflicts=len(conflicts),
        result="partial" if conflicts else "ok",
    )
    return RestoreResult(batch_id=batch.id, restored=restored, merged=merged, conflicts=conflicts)


def _merge_back(stored: Path, target: Path, root: Path, conflicts: list[str]) -> None:
    """把回收区里的 stored 放回 target，绝不覆盖 target 已有的内容。

    - target 不存在：整体搬回去，一次改名。
    - 两边都是真正的目录（不是软链接）：逐个子项继续合并，合并完删掉回收区里变空的目录。
    - 其他情况（同名的文件、文件和目录同名）：不覆盖，stored 留在回收区，记为冲突。
    """
    if not os.path.lexists(target):
        target.parent.mkdir(parents=True, exist_ok=True)
        trash.move_entry(stored, target)
        return
    if _real_dir(stored) and _real_dir(target):
        for child in sorted(stored.iterdir()):
            _merge_back(child, target / child.name, root, conflicts)
        if not any(stored.iterdir()):
            stored.rmdir()  # rmdir 只能删空目录：万一里面还有东西，它会报错而不是删掉
        return
    conflicts.append(target.relative_to(root).as_posix())


def _real_dir(path: Path) -> bool:
    """是真正的目录，而不是指向目录的软链接：软链接不往里合并，免得把东西放进链接指向的地方。"""
    return path.is_dir() and not path.is_symlink()
