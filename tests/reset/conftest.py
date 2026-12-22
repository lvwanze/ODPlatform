"""清理功能测试的公共夹具。"""

from collections.abc import Iterable
from pathlib import Path

import pytest

from odplatform.common.paths import get_workspace
from odplatform.common.run import start_run
from odplatform.reset import trash


@pytest.fixture
def make_run(workspace):
    """造一次运行记录：用 start_run 真实地创建运行目录，再写入几个产物文件，返回运行目录。

    用法：``make_run("helmet")``、``make_run(None, stage="check")``、
    ``make_run("helmet", files={"weights/best.pt": 2048})``（文件名 -> 字节数）。
    """

    def make(
        dataset: str | None = "helmet",
        stage: str = "train",
        files: dict[str, int] | None = None,
    ) -> Path:
        with start_run(stage, dataset=dataset, command="pytest") as run:
            for name, size in (files or {"weights/best.pt": 2048}).items():
                run.path(*name.split("/")).write_bytes(b"0" * size)
        return run.dir

    return make


@pytest.fixture
def fail_moves(monkeypatch):
    """模拟“搬动到一半出错”：搬动指定的项时抛出给定的异常，其余照常搬。

    用法：``fail_moves(PermissionError("文件正被另一个程序使用"), into={"runs/helmet"})``：
    把 runs/helmet 移入回收区时出错。再加 ``back={"runs/_workspace"}``：
    把 runs/_workspace 放回原处时也出错。
    按路径指定，而不是按“第几次搬动”：搬动的次数和顺序以后可能会变，要模拟的始终是“这一项出了错”。
    返回真正的 move_entry：需要“故障排除”时，用 ``monkeypatch.setattr(trash, "move_entry", 它)`` 换回去。
    """
    real_move = trash.move_entry

    def arm(error: BaseException, *, into: Iterable[str] = (), back: Iterable[str] = ()):
        into, back = set(into), set(back)

        def flaky(source, target):
            root = get_workspace()
            if source.relative_to(root).as_posix() in into:  # 从工作区移入回收区
                raise error
            if target.relative_to(root).as_posix() in back:  # 从回收区放回工作区
                raise error
            real_move(source, target)

        monkeypatch.setattr(trash, "move_entry", flaky)
        return real_move

    return arm


@pytest.fixture
def fixed_ids(monkeypatch):
    """让回收区编号按给定的顺序生成（时间依次靠后），测试结果可预期。"""
    ids = iter(["20261214-100000-aaaa", "20261214-110000-bbbb", "20261214-120000-cccc"])
    monkeypatch.setattr(trash, "new_run_id", lambda: next(ids))
