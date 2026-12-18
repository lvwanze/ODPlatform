"""运行记录：一次运行一个目录，run.json 记录身份与结局。"""

import logging

import pytest
from click.testing import CliRunner

from odplatform.cli import cli
from odplatform.common.errors import InvalidNameError
from odplatform.common.fileio import read_json, read_yaml
from odplatform.common.naming import is_run_id
from odplatform.common.run import current_run, start_run

log = logging.getLogger("odplatform.demo")


def test_successful_run_writes_identity_and_outcome(workspace):
    """成功的运行：开始时就写 run.json（running），结束时补全结局与摘要。"""
    with start_run("demo", command="odp demo") as run:
        assert read_json(run.dir / "run.json")["status"] == "running"  # 开始时就写入
        run.summary["count"] = 3
    info = read_json(run.dir / "run.json")
    assert info["status"] == "succeeded"
    assert info["ref"] == f"_workspace/demo/{run.run_id}"
    assert is_run_id(info["run_id"])
    assert info["command"] == "odp demo"
    assert info["summary"] == {"count": 3}
    assert info["duration_s"] >= 0
    assert info["env"]["python"]
    assert set(info["code"]) == {"git_commit", "dirty", "lock"}


def test_dataset_run_directory(workspace):
    """带数据集的运行放在 runs/<数据集>/<阶段>/<运行编号>/。"""
    with start_run("train", dataset="helmet") as run:
        pass
    assert run.dir == workspace.resolve() / "runs" / "helmet" / "train" / run.run_id
    assert run.ref == f"helmet/train/{run.run_id}"


def test_path_creates_parent_dirs(workspace):
    """run.path() 返回运行目录里的产物路径，并创建父目录。"""
    with start_run("demo") as run:
        target = run.path("weights", "best.pt")
        assert target.parent.is_dir()
        assert target == run.dir / "weights" / "best.pt"


def test_inputs_and_config_are_recorded(workspace):
    """输入立即写进 run.json，实际生效的配置写成 config.yaml。"""
    with start_run("demo", config={"lr": 0.001, "名称": "演示"}) as run:
        run.add_input("dataset", "helmet@3f9a1c2b7e4d")
    assert read_json(run.dir / "run.json")["inputs"] == {"dataset": "helmet@3f9a1c2b7e4d"}
    assert read_yaml(run.dir / "config.yaml") == {"lr": 0.001, "名称": "演示"}


def test_failed_run_records_error_and_reraises(workspace):
    """运行出错：记为 failed 并写明错误，异常照常抛出。"""
    with pytest.raises(ValueError), start_run("demo") as run:
        raise ValueError("出错了")
    info = read_json(run.dir / "run.json")
    assert info["status"] == "failed"
    assert info["error"] == {"type": "ValueError", "message": "出错了"}


def test_interrupted_run(workspace):
    """按 Ctrl+C：记为 interrupted。"""
    with pytest.raises(KeyboardInterrupt), start_run("demo") as run:
        raise KeyboardInterrupt
    assert read_json(run.dir / "run.json")["status"] == "interrupted"


def test_run_log_captures_platform_logs(workspace):
    """运行期间的日志（包括调试信息）都写进 run.log。"""
    with start_run("demo") as run:
        log.debug("调试细节也写进 run.log")
    text = (run.dir / "run.log").read_text(encoding="utf-8")
    assert "调试细节也写进 run.log" in text
    assert "开始运行" in text


def test_current_run(workspace):
    """current_run() 在运行之中返回当前运行，在运行之外返回 None。"""
    assert current_run() is None
    with start_run("demo") as run:
        assert current_run() is run
    assert current_run() is None


def test_runs_cannot_be_nested(workspace):
    """运行不能嵌套：在一次运行里再开始一次，报 RuntimeError。"""
    with start_run("outer"), pytest.raises(RuntimeError), start_run("inner"):
        pass


def test_invalid_stage_name(workspace):
    """阶段名不合法：拒绝，不建目录。"""
    with pytest.raises(InvalidNameError), start_run("Bad Stage"):
        pass


def test_close_callbacks_run_once(workspace):
    """结束回调在运行结束时调用，重复登记只算一次。"""
    calls = []

    def callback(run):
        calls.append(run.run_id)

    with start_run("demo") as run:
        run.on_close(callback)
        run.on_close(callback)  # 重复登记只算一次
    assert calls == [run.run_id]


def test_init_command_records_a_run(workspace):
    """odp init 记录为一次运行，状态为成功。"""
    result = CliRunner().invoke(cli, ["init"])
    assert result.exit_code == 0
    records = list((workspace / "runs" / "_workspace" / "init").glob("*/run.json"))
    assert len(records) == 1
    assert read_json(records[0])["status"] == "succeeded"
