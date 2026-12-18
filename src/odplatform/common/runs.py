"""运行查询：直接扫描运行目录，不维护索引（ADR 0010）。

运行目录本身就是唯一的事实来源。目前规模下扫描几百个 run.json 只要几毫秒，
不值得为此维护一份可能和实际目录不一致的索引。
"""

import logging
from typing import Any

from odplatform.common.errors import FileFormatError, RunNotFoundError
from odplatform.common.fileio import read_json
from odplatform.common.paths import get_workspace, runs_dir
from odplatform.common.run import RUN_FILE

logger = logging.getLogger(__name__)


def list_runs(
    *, dataset: str | None = None, stage: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    """列出运行，新的在前。

    Args:
        dataset: 只看这个数据集的运行；不属于任何数据集的运行用 "_workspace"。
        stage: 只看这个阶段的运行。
        status: 只看这个状态的运行：running、succeeded、failed、interrupted。

    Returns:
        每次运行的 run.json 内容，另外加一个 "dir" 字段：运行目录相对工作区的路径。
    """
    base = runs_dir()
    if not base.is_dir():
        return []
    root = get_workspace()
    runs: list[dict[str, Any]] = []
    for path in base.glob(f"*/*/*/{RUN_FILE}"):  # runs/<数据集>/<阶段>/<运行编号>/run.json
        try:
            info = read_json(path)
        except FileFormatError as exc:  # 一个坏文件不影响列出其他运行
            logger.warning("跳过损坏的运行记录：%s", exc.message)
            continue
        if dataset is not None and path.parts[-4] != dataset:
            continue
        if stage is not None and info.get("stage") != stage:
            continue
        if status is not None and info.get("status") != status:
            continue
        info["dir"] = path.parent.relative_to(root).as_posix()
        runs.append(info)
    runs.sort(key=lambda r: r.get("run_id", ""), reverse=True)  # 编号以时间开头：倒序即新的在前
    return runs


def find_run(key: str) -> dict[str, Any]:
    """按完整引用、运行编号或编号前缀找到唯一的一次运行。

    Args:
        key: 例如 "_workspace/init/20261214-101500-9b2e"、"20261214-101500-9b2e" 或 "20261214-1015"。

    Raises:
        RunNotFoundError: 一个都找不到，或者前缀匹配到了多个。
    """
    runs = list_runs()
    exact = [r for r in runs if key in (r.get("ref"), r.get("run_id"))]
    if len(exact) == 1:
        return exact[0]
    matches = exact or [
        r for r in runs if r.get("run_id", "").startswith(key) or r.get("ref", "").startswith(key)
    ]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise RunNotFoundError(
            f"找不到运行“{key}”",
            hint="用 odp runs list 查看全部运行；可以写完整引用、运行编号或编号的前几位",
        )
    examples = "、".join(r["ref"] for r in matches[:3])
    raise RunNotFoundError(
        f"“{key}”匹配到 {len(matches)} 次运行", hint=f"多写几位编号，或写完整引用，例如 {examples}"
    )
