"""回收区：一次清理移进来的全部内容（一批），以及描述这一批的清单（ADR 0012）。

一次清理在回收区里占一个以编号命名的目录：

    .odp/trash/<编号>/
    ├── manifest.json        清单：每一项原来在哪、移到了哪一步
    └── files/               移进来的内容，保持原来的相对路径，例如 files/runs/helmet/

这个文件只回答“回收区里的一批是什么样子”：目录怎么布置、清单怎么写、内容怎么搬进搬出。
什么时候搬、出了错怎么收拾，由调用它的文件决定。清单只在这里读写：别的文件不自己解析 manifest.json，
也不直接改里面的字段，状态通过 mark、set_status 修改。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from odplatform.common.errors import FileFormatError, OdpError
from odplatform.common.fileio import read_json, write_json
from odplatform.common.naming import is_run_id, new_run_id
from odplatform.common.paths import trash_dir
from odplatform.reset.history import timestamp
from odplatform.reset.plan import Plan

logger = logging.getLogger(__name__)

MANIFEST = "manifest.json"  # 每一批的清单
FILES = "files"  # 每一批里存放移入内容的子目录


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
        """清单状态。

        "moving"：正在移入（停在这里说明中途被强制结束）；"done"：已全部移入；
        "partial"：恢复过，有内容因原位置已有同名内容而留在回收区。
        """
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
            "created_at": timestamp(),  # 和操作历史同一种写法，两边可以直接对照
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
