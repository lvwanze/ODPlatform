"""操作历史：只追加、不改写，每一行都有时间、用户和动作。"""

import getpass
from datetime import datetime

from odplatform.common import paths
from odplatform.common.fileio import read_jsonl
from odplatform.reset import history


def test_record_appends_one_line_each_time(workspace):
    """每记一次就追加一行：时间、用户、动作，加上调用方给的字段；前面的行原样保留。"""
    history.record("reset", command="odp reset --all --yes", result="ok")
    history.record("reset", command="odp reset --dataset helmet --yes", result="ok")
    first, second = read_jsonl(paths.history_file())
    assert first["action"] == "reset"
    assert first["command"] == "odp reset --all --yes"
    assert second["command"] == "odp reset --dataset helmet --yes"
    assert first["time"] and first["user"]


def test_timestamp_carries_time_zone(workspace):
    """时间带时区、精确到秒：换了时区的电脑上看，也知道是什么时候。"""
    when = datetime.fromisoformat(history.timestamp())
    assert when.tzinfo is not None
    assert when.microsecond == 0


def test_unknown_user_is_recorded_as_unknown(workspace, monkeypatch):
    """取不到用户名（某些容器里）：记为 unknown，记录照样写下。"""

    def no_user():
        raise OSError("没有用户名")

    monkeypatch.setattr(getpass, "getuser", no_user)
    history.record("reset", result="ok")
    [line] = read_jsonl(paths.history_file())
    assert line["user"] == "unknown"
