"""测试公共夹具。

测试永远不碰真实工作区（ADR 0005）：需要工作区时使用 workspace 夹具。
它在临时目录里创建工作区，并把环境变量 ODP_HOME 指过去；测试结束后环境变量自动恢复。
"""

import logging
from pathlib import Path

import pytest

from odplatform.common import paths
from odplatform.common.run import start_run


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """一个临时工作区，返回它的根目录。"""
    root = tmp_path / "ws"
    monkeypatch.setenv(paths.ENV_HOME, str(root))
    paths.init_workspace(root)
    yield root
    paths.clear_cache()


@pytest.fixture(autouse=True)
def _restore_logging():
    """每个测试结束后恢复日志配置，避免一个测试装上的处理器影响下一个测试。"""
    root = logging.getLogger()
    pkg = logging.getLogger("odplatform")
    saved = (list(root.handlers), root.level, pkg.level)
    yield
    for handler in list(root.handlers):
        if handler not in saved[0]:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(saved[1])
    pkg.setLevel(saved[2])


"""清理功能测试的公共夹具。"""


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
