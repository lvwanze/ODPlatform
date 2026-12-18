"""测试公共夹具。

测试永远不碰真实工作区（ADR 0005）：需要工作区时使用 workspace 夹具。
它在临时目录里创建工作区，并把环境变量 ODP_HOME 指过去；测试结束后环境变量自动恢复。
"""

import logging

import pytest

from odplatform.common import paths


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
