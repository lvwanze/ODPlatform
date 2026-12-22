"""执行清理：按计划把每一项移入回收区，中途出错就按清单放回（ADR 0012）。

两条规则：

1. 清单先行：移动任何东西之前，先把完整的清单写到磁盘上。中途出了什么事，都能按清单查清哪些已经移走。
2. 只移动、不删除：在同一块磁盘上，移动只是改个名字，瞬间完成、不复制数据，也随时可以移回去。

中途出错或按了 Ctrl+C，已经移走的内容按清单放回原处（回滚），清理要么全部完成，要么像没发生过。
进程被强制结束时来不及回滚，清单会停在 "moving" 状态，事后用 odp trash restore 按清单放回。

回收区里一批的样子（目录、清单、怎么搬）在 trash.py；这里只管按什么顺序做、出了错怎么收拾。
"""

import logging
import os
from pathlib import Path

from odplatform.common.paths import get_workspace, protected_reason
from odplatform.reset import history, trash
from odplatform.reset.errors import ProtectedPathError, TrashError
from odplatform.reset.plan import Plan

logger = logging.getLogger(__name__)


def move_to_trash(plan: Plan, *, command: str) -> trash.TrashBatch:
    """执行清理计划：先写清单，再把每一项移入回收区，最后写操作历史。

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

    batch = trash.create_batch(plan, command=command)  # 清单先行：一个文件都还没动
    current = ""
    try:
        for item in batch.items:
            current = item["rel"]
            target = batch.stored(item["rel"])
            target.parent.mkdir(parents=True, exist_ok=True)
            logger.info("移入回收区：%s", item["rel"])
            trash.move_entry(root / item["rel"], target)
            batch.mark(item["rel"], trash.ItemState.MOVED)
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
                hint=f"已移走的内容留在回收区 {batch.id}（{trash.MANIFEST} 记着每一项原来的位置），"
                f"排除故障后执行 odp trash restore {batch.id} 放回",
            ) from exc
        if isinstance(exc, OSError):  # 文件被占用、没有权限、跨磁盘……用户能处理的问题
            raise TrashError(
                f"移动 {current} 时出错：{exc}",
                hint="可能有程序正在使用其中的文件（比如训练还没结束），关闭后重试；"
                "已经移走的内容都放回了原处",
            ) from exc
        raise  # Ctrl+C 和程序缺陷：回滚之后原样抛出

    batch.set_status(trash.BatchStatus.DONE)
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


def _roll_back(batch: trash.TrashBatch, root: Path) -> bool:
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
            trash.move_entry(stored, root / item["rel"])
            batch.mark(item["rel"], trash.ItemState.PENDING)
            logger.info("已放回：%s", item["rel"])
        except OSError:
            all_back = False
            logger.warning("放回失败：%s", item["rel"], exc_info=True)
    if all_back:
        batch.discard()
    else:
        batch.save()
    return all_back
