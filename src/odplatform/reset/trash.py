"""回收区：清理时把内容移进来，而不是直接删除（ADR 0012）。

一次清理在回收区里占一个以编号命名的目录：

    .odp/trash/<编号>/
    ├── manifest.json        清单：每一项原来在哪、移到了哪一步
    └── files/               移进来的内容，保持原来的相对路径，例如 files/runs/helmet/

两条关键规则：

1. 清单先行：移动任何东西之前，先把完整的清单写到磁盘上。中途出了什么事，都能按清单查清哪些已经移走。
2. 只移动、不删除：在同一块磁盘上，移动只是改个名字，瞬间完成、不复制数据，也随时可以移回去。

中途出错或按了 Ctrl+C，已经移走的内容按清单放回原处（回滚），清理要么全部完成，要么像没发生过。
进程被强制结束时来不及回滚，清单会停在 "moving" 状态，事后用 restore 按清单放回。

恢复（restore）时与原位置的新内容合并：原位置没有的放回去，同名的不覆盖，留在回收区里报告给用户。
只有清空（empty_trash）会真正删除，而且只删除用户确认过的、足够旧的批次。
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from odplatform.common.errors import FileFormatError, OdpError
from odplatform.common.fileio import read_json, write_json
from odplatform.common.naming import is_run_id, new_run_id
from odplatform.common.paths import get_workspace, protected_reason, trash_dir
from odplatform.reset import history
from odplatform.reset.errors import ProtectedPathError, TrashError
from odplatform.reset.plan import Plan

logger = logging.getLogger(__name__)

MANIFEST = "manifest.json"  # 每一批的清单
FILES = "files"  # 每一批里存放移入内容的子目录
DELETING = ".deleting"  # 正在永久删除的批次，目录名先加上这个后缀


class TrashNotFoundError(OdpError):
    """按编号找不到回收区里的批次，或者编号前缀匹配到了多批。"""


class BatchStatus(StrEnum):
    """一批的状态，记在清单的 status 里。StrEnum 的成员就是字符串，写进 JSON 还是原来的写法。"""

    MOVING = "moving"  # 正在移入；停在这里，说明那次清理的进程被强制结束了
    DONE = "done"  # 已全部移入
    PARTIAL = "partial"  # 恢复过，有内容因原位置已有同名内容而留在回收区


class ItemState(StrEnum):
    """清单里每一项的状态，记在 state 里。"""

    PENDING = "pending"  # 待移动
    MOVED = "moved"  # 已移入回收区
    RESTORED = "restored"  # 已放回原处
    CONFLICT = "conflict"  # 有内容因原位置已有同名内容，没有放回


@dataclass
class TrashBatch:
    """回收区里的一批：一次清理移进来的全部内容。

    Attributes:
        id: 编号，格式与运行编号相同，例如 "20261214-103012-a7c1"。
        dir: 这一批的目录 .odp/trash/<编号>/。
        info: manifest.json 的全部内容。
    """

    id: str
    dir: Path
    info: dict[str, Any]

    @property
    def status(self) -> str:
        """清单状态。"moving"：正在移入（停在这里说明中途被强制结束）；"done"：已全部移入。"""
        return self.info["status"]

    @property
    def items(self) -> list[dict[str, Any]]:
        """清单里的各项：area、rel、files、size、state。

        state："pending" 待移动、"moved" 已移入、"restored" 已放回、"conflict" 有内容因同名没有放回。
        """
        return self.info["items"]

    @property
    def created_at(self) -> str:
        """清理的时间，例如 "2026-12-14T10:30:12+08:00"。"""
        return self.info["created_at"]

    @property
    def scope(self) -> str:
        """清理范围，"dataset:<名称>" 或 "all"。"""
        return self.info["scope"]

    @property
    def files(self) -> int:
        """这一批的文件数。"""
        return sum(item["files"] for item in self.items)

    @property
    def size(self) -> int:
        """这一批的字节数。"""
        return sum(item["size"] for item in self.items)

    def stored(self, rel: str) -> Path:
        """某一项在回收区里的位置：<这一批>/files/<原来的相对路径>。"""
        return self.dir / FILES / rel

    def mark(self, rel: str, state: ItemState) -> None:
        """把清单里 rel 这一项的状态改为 state。只改内存里的清单，什么时候保存由调用方决定。

        清单的字段和取值只在这个文件里出现：别的文件不直接改 info 里的字典，而是调用这里的方法。

        Raises:
            KeyError: 清单里没有这一项。这是程序缺陷。
        """
        for item in self.items:
            if item["rel"] == rel:
                item["state"] = state
                return
        raise KeyError(rel)

    def set_status(self, status: BatchStatus) -> None:
        """把这一批的状态改为 status。只改内存里的清单，什么时候保存由调用方决定。"""
        self.info["status"] = status

    def save(self) -> None:
        """把清单写回磁盘。走原子写入：断电也不会留下半份清单。"""
        write_json(self.dir / MANIFEST, self.info)

    def discard(self) -> None:
        """内容都已放回原处之后，删掉这一批剩下的空目录和清单。

        目录用 rmdir 自下而上逐层删除：rmdir 只能删空目录，万一还有内容没放回去，它会报错，
        而不是把内容一起删掉。Path.walk 不进入软链接指向的目录，链接本身留在原地，同样会让 rmdir 报错。
        清单最后才删：中途报错时，这一批仍然认得出来。

        Raises:
            OSError: 这一批里还有内容。
        """
        for folder, _dirs, _files in (self.dir / FILES).walk(top_down=False):
            folder.rmdir()
        (self.dir / MANIFEST).unlink()
        self.dir.rmdir()


def create_batch(plan: Plan, *, command: str) -> TrashBatch:
    """为一次清理在回收区里建一批，并把清单写到磁盘。

    清单先行：返回时清单已经在磁盘上，状态为 "moving"，每一项都是 "pending"，而一个文件都还没有动。

    Args:
        plan: 要执行的清理计划。
        command: 触发这次清理的命令，记进清单，例如 "odp reset --dataset helmet --yes"。

    Returns:
        新建的批次。
    """
    batch_id = new_run_id()  # 编号与运行编号同一格式：按名字排序就是按时间排序
    batch = TrashBatch(
        id=batch_id,
        dir=trash_dir() / batch_id,
        info={
            "id": batch_id,
            "command": command,
            "scope": plan.scope,
            "created_at": history.timestamp(),  # 和操作历史同一种写法，两边可以直接对照
            "status": BatchStatus.MOVING,
            "items": [
                {
                    "area": i.area,
                    "rel": i.rel,
                    "files": i.files,
                    "size": i.size,
                    "state": ItemState.PENDING,
                }
                for i in plan.items
            ],
        },
    )
    batch.dir.mkdir(parents=True)  # 不加 exist_ok：万一编号撞上已有的批次，报错而不是混在一起
    batch.save()
    return batch


def move_to_trash(plan: Plan, *, command: str) -> TrashBatch:
    """执行清理计划：先写清单，再把每一项移入回收区。

    Args:
        plan: build_plan 得到的计划，不能为空。
        command: 触发这次清理的命令，记进清单和操作历史，例如 "odp reset --dataset helmet --yes"。

    Returns:
        新建的回收区批次，状态为 "done"。

    Raises:
        ValueError: 计划为空。这是程序缺陷：调用前应当先判断。
        ProtectedPathError: 执行前复查时发现了受保护的路径，一项都没有移动。
        TrashError: 移动时出错（比如文件正被别的程序占用）。已经移走的内容都放回了原处；
            如果连放回都失败了，错误提示会说明内容在哪、怎么处理。
        KeyboardInterrupt: 用户按了 Ctrl+C。已经移走的内容放回原处后，继续向外抛出。
    """
    if not plan.items:
        raise ValueError("计划为空，没有可以移入回收区的内容")
    root = get_workspace()
    for item in plan.items:  # 执行前再查一遍：计划生成之后，磁盘上的情况可能已经变了
        reason = protected_reason(root / item.rel)
        if reason is not None:
            raise ProtectedPathError(
                f"{item.rel} 受保护：{reason}", hint="清理已停止，没有移动任何内容"
            )

    batch = create_batch(plan, command=command)  # 清单先行：一个文件都还没动
    current = ""
    try:
        for item in batch.items:
            current = item["rel"]
            target = batch.stored(item["rel"])
            target.parent.mkdir(parents=True, exist_ok=True)
            logger.info("移入回收区：%s", item["rel"])
            move_entry(root / item["rel"], target)
            batch.mark(item["rel"], ItemState.MOVED)
            batch.save()  # 每移完一项就更新清单，清单始终反映真实进度
    except BaseException as exc:  # 用 BaseException：Ctrl+C（KeyboardInterrupt）也要回滚
        all_back = _roll_back(batch, root)
        history.record(
            "reset",
            command=command,
            scope=plan.scope,
            trash_id=batch.id,
            result="rolled_back" if all_back else "partial",
            error=f"{type(exc).__name__}: {exc}",
        )
        if not all_back:
            raise TrashError(
                f"移动 {current} 时出错（{exc}），回滚时也有内容没能放回",
                hint=f"已移走的内容留在回收区 {batch.id}（{MANIFEST} 记着每一项原来的位置），"
                f"排除故障后执行 odp trash restore {batch.id} 放回",
            ) from exc
        if isinstance(exc, OSError):  # 文件被占用、没有权限、跨磁盘……用户能处理的问题
            raise TrashError(
                f"移动 {current} 时出错：{exc}",
                hint="可能有程序正在使用其中的文件（比如训练还没结束），关闭后重试；"
                "已经移走的内容都放回了原处",
            ) from exc
        raise  # Ctrl+C 和程序缺陷：回滚之后原样抛出

    batch.set_status(BatchStatus.DONE)
    batch.save()
    history.record(
        "reset",
        command=command,
        scope=plan.scope,
        trash_id=batch.id,
        items=len(plan.items),
        files=plan.files,
        size=plan.size,
        result="ok",
    )
    return batch


def list_trash() -> list[TrashBatch]:
    """列出回收区里的每一批，新的在前。

    只认名字是编号格式的目录。某一批的清单读不出来时跳过它并记一条警告：
    一批坏了，不应该影响查看其他批。

    Returns:
        回收区里的各批；回收区不存在或为空时返回空列表。
    """
    folder = trash_dir()
    if not folder.is_dir():
        return []
    batches: list[TrashBatch] = []
    for entry in sorted(folder.iterdir(), reverse=True):  # 编号以时间开头：倒序就是新的在前
        if not entry.is_dir() or not is_run_id(entry.name):
            continue
        try:
            info = read_json(entry / MANIFEST)
        except (OSError, FileFormatError):  # 清单不存在，或者写坏了
            logger.warning("回收区里的 %s 没有可读的清单，已跳过", entry.name)
            continue
        batches.append(TrashBatch(id=entry.name, dir=entry, info=info))
    return batches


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


def find_batch(key: str) -> TrashBatch:
    """按编号或编号的前几位找到回收区里的一批。

    Args:
        key: 完整编号，或者编号的前几位（只要能唯一确定一批）。

    Raises:
        TrashNotFoundError: 找不到，或者前缀匹配到了多批。
    """
    batches = list_trash()
    for batch in batches:
        if batch.id == key:
            return batch
    matches = [b for b in batches if key and b.id.startswith(key)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise TrashNotFoundError(
            f"回收区里没有编号为 {key} 的批次", hint="用 odp trash list 查看回收区里有哪些批次"
        )
    raise TrashNotFoundError(
        f"编号前缀 {key} 匹配到 {len(matches)} 批：{'、'.join(b.id for b in matches)}",
        hint="多写几位编号",
    )


def restore(key: str, *, command: str) -> RestoreResult:
    """把回收区里的一批放回原处。

    每一项：原位置不存在，就整体放回；原位置已经有了新内容（比如清理之后又训练了一次），就逐项合并：
    目录和目录继续往里合并，原位置没有的放回去，同名的文件不覆盖，留在回收区里算作冲突。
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
    batch = find_batch(key)
    root = get_workspace()
    for item in batch.items:  # 先全部检查，再动手：清单只是一个文件，可能被改坏
        reason = protected_reason(root / item["rel"])
        if reason is not None:
            raise ProtectedPathError(
                f"清单里的原位置 {item['rel']} 受保护：{reason}",
                hint=f"检查 .odp/trash/{batch.id}/{MANIFEST} 是否被改坏；这次没有恢复任何内容",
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
            batch.mark(item["rel"], ItemState.RESTORED)
            restored.append(item["rel"])
            logger.info("已放回：%s", item["rel"])
        else:
            batch.mark(item["rel"], ItemState.CONFLICT)
            merged.append(item["rel"])

    if conflicts:
        batch.set_status(BatchStatus.PARTIAL)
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

    - target 不存在：整体移回去，一次改名。
    - 两边都是真正的目录（不是软链接）：逐个子项继续合并，合并完删掉回收区里变空的目录。
    - 其他情况（同名的文件、文件和目录同名）：不覆盖，stored 留在回收区，记为冲突。
    """
    if not os.path.lexists(target):
        target.parent.mkdir(parents=True, exist_ok=True)
        move_entry(stored, target)
        return
    if _real_dir(stored) and _real_dir(target):
        for child in sorted(stored.iterdir()):
            _merge_back(child, target / child.name, root, conflicts)
        if not any(stored.iterdir()):
            stored.rmdir()  # rmdir 只能删空目录：万一里面还有东西，它会报错而不是删掉
        return
    conflicts.append(Path(os.path.relpath(target, root)).as_posix())


def _real_dir(path: Path) -> bool:
    """是真正的目录，而不是指向目录的软链接：软链接不往里合并，免得把东西放进链接指向的地方。"""
    return path.is_dir() and not path.is_symlink()


def plan_empty(older_than_days: float, *, now: datetime | None = None) -> list[TrashBatch]:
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
    return [b for b in list_trash() if datetime.fromisoformat(b.created_at) <= cutoff]


def empty_trash(batches: list[TrashBatch], *, command: str) -> int:
    """永久删除这些批次，返回释放的字节数。删除之后不能恢复。

    每一批先改名为 <编号>.deleting，再删除：改名一瞬间就完成，删除可能要很久。万一删到一半被中断，
    留下的是名字带 .deleting 的目录，list_trash 不会再把它当成一批（不会出现“清单还在、内容少了一半”
    的批次），下次清空时一并删掉。上次没删完的残留，这次也一起删除。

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
        batch.dir.replace(doomed)  # 先改名：从这一刻起它不再是回收区里的一批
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


def _roll_back(batch: TrashBatch, root: Path) -> bool:
    """把已经移入回收区的项按相反的顺序放回原处。

    判断“哪些已经移走”看的是磁盘，而不是清单里的 state：进程可能恰好在“移完”和“更新清单”
    之间出事，清单落后于磁盘一步。清单告诉我们去哪里找，磁盘告诉我们实际在哪。

    Returns:
        全部放回时为 True，并删掉这一批（里面只剩清单和空目录）；有放不回去的为 False，
        保留这一批，清单状态停在 "moving"，留待人工处理。
    """
    all_back = True
    for item in reversed(batch.items):  # 倒着放回：后移走的先放回
        stored = batch.stored(item["rel"])
        if not os.path.lexists(stored):  # 这一项还没移走，或者正是移动失败的那一项
            continue
        try:
            move_entry(stored, root / item["rel"])
            batch.mark(item["rel"], ItemState.PENDING)
            logger.info("已放回：%s", item["rel"])
        except OSError:
            all_back = False
            logger.warning("放回失败：%s", item["rel"], exc_info=True)
    if all_back:
        batch.discard()
    else:
        batch.save()
    return all_back


def move_entry(source: Path, target: Path) -> None:
    """把一个文件或目录搬到另一个位置；在同一块磁盘上就是改名，耗时与数据量无关。

    内容在工作区和回收区之间的每一次搬动都走这个函数：整个模块只有这一处真正搬动用户的文件，
    审查时一眼就能看清，测试也靠替换它来模拟“移动到一半失败”。调用方要写 ``trash.move_entry(...)``，
    通过模块取函数，测试替换才生效。

    目标已经存在时报错，绝不覆盖：Path.replace 遇到同名文件会直接把它替换掉，而回收区的规矩是
    “不丢用户的东西”。这条守在唯一的出口上，移入、回滚、恢复都受它保护。

    用 Path.replace（底层是 os.replace），不用 shutil.move：跨磁盘时 shutil.move 会悄悄变成
    “复制再删除”，又慢又可能写满磁盘；Path.replace 会直接报错，由调用方收拾。

    Args:
        source: 要搬的文件或目录。
        target: 搬到哪里，它的上级目录必须已经存在，它本身必须不存在。

    Raises:
        FileExistsError: 目标已经存在（包括断掉的软链接）。
        OSError: 文件被占用、没有权限、跨磁盘等。
    """
    if os.path.lexists(target):  # lexists：断掉的软链接也算存在，同样不能覆盖
        raise FileExistsError(f"{target} 已经存在，不覆盖")
    source.replace(target)
