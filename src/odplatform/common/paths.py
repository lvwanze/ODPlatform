"""工作区定位与路径：全项目唯一知道目录结构的地方（ADR 0005）。

工作区是平台所有文件的根，根目录放一个标记文件 odp-workspace.yaml。定位顺序：

1. 环境变量 ODP_HOME：显式指定，用于测试和部署。指向的目录没有标记文件时直接报错，
   不再继续查找，避免“以为在用 A，实际在用 B”。
2. 从本文件所在位置逐级向上，第一个含有标记文件的目录。

导入本模块时不查找，第一次调用 get_workspace() 时才查找。这样即使找不到工作区，
``odp --help`` 这类不需要工作区的命令也能正常运行。
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from odplatform.common.errors import WorkspaceError
from odplatform.common.fileio import atomic_write_text
from odplatform.common.naming import check_name

MARKER = "odp-workspace.yaml"  # 标记文件名
ENV_HOME = "ODP_HOME"  # 显式指定工作区的环境变量
NO_DATASET = "_workspace"  # 不属于任何数据集的运行放在 runs/_workspace/ 下


@dataclass(frozen=True)
class Area:
    """工作区里的一个区域：一个目录，以及平台对它的规则。

    Attributes:
        name: 相对工作区根目录的路径，用正斜杠分隔，例如 "runs"、".odp"。
        cleanable: 能不能清理。只有能从原始数据和代码重新生成的内容（生成区）才能清理。
        note: 用途说明，写给人看。
    """

    name: str
    cleanable: bool
    note: str


# 区域表（ADR 0012）：工作区里每一个区域都在这里登记一行，初始化和清理都只读这张表。
# 规矩：以后任何阶段需要新的位置存放生成物，先在这里登记，再加进 .gitignore，然后才能写入。
AREAS: dict[str, Area] = {
    "runs": Area("runs", cleanable=True, note="运行记录与产物"),
    ".odp": Area(".odp", cleanable=False, note="平台元数据：操作历史、回收区"),
}

MARKER_TEMPLATE = """\
# ODPlatform 工作区标记文件。
# 这个文件所在的目录就是工作区根目录，平台的所有路径都相对它计算。
# 不要删除或移动它；需要换位置时，把整个工作区目录一起移动。
version: 1
"""


def find_workspace(start: Path) -> Path | None:
    """从 start 开始逐级向上查找标记文件。

    Args:
        start: 起点，可以是目录，也可以是文件（从它所在的目录开始找）。

    Returns:
        第一个含有标记文件的目录（绝对路径）；一直找到根目录都没有时返回 None。
    """
    start = Path(start).resolve()
    folder = start if start.is_dir() else start.parent
    for candidate in (folder, *folder.parents):  # 先看自己，再一层层往上
        if (candidate / MARKER).is_file():
            return candidate
    return None


def get_workspace() -> Path:
    """返回工作区根目录（绝对路径）。

    Raises:
        WorkspaceError: ODP_HOME 指向的目录没有标记文件，或者从代码位置向上找不到工作区。
    """
    return _locate(os.environ.get(ENV_HOME))


@lru_cache(maxsize=8)
def _locate(home: str | None) -> Path:
    """真正的查找逻辑。按 ODP_HOME 的值缓存：测试里换了 ODP_HOME，缓存的键也随之改变。"""
    if home:
        root = Path(home).expanduser().resolve()
        if not (root / MARKER).is_file():
            raise WorkspaceError(
                f"环境变量 {ENV_HOME} 指向 {root}，但那里没有 {MARKER}",
                hint=f"先执行 odp init {root} 创建工作区，或把 {ENV_HOME} 改成正确的目录",
            )
        return root
    found = find_workspace(Path(__file__))
    if found is None:
        raise WorkspaceError(
            f"找不到工作区：从代码所在位置向上没有找到 {MARKER}",
            hint=f"在仓库根目录执行 odp init，或设置环境变量 {ENV_HOME} 指向工作区",
        )
    return found


def clear_cache() -> None:
    """清空查找结果的缓存。创建了新工作区之后、测试切换工作区时调用。"""
    _locate.cache_clear()


def area_dir(name: str) -> Path:
    """一个已登记区域的目录：<工作区>/<区域路径>。

    Args:
        name: 区域名，必须是 AREAS 里的键，例如 "runs"。

    Raises:
        ValueError: 区域没有登记。这是程序缺陷：新位置要先登记再使用，不能自己拼目录。
    """
    if name not in AREAS:
        raise ValueError(f"区域 {name!r} 没有在 paths.AREAS 中登记，已登记的有：{', '.join(AREAS)}")
    return get_workspace() / AREAS[name].name


def runs_dir() -> Path:
    """运行记录的根目录：<工作区>/runs。"""
    return area_dir("runs")


def run_dir(stage: str, run_id: str, dataset: str | None = None) -> Path:
    """一次运行的目录：<工作区>/runs/<数据集>/<阶段>/<运行编号>。

    Args:
        stage: 阶段名，例如 "train"。
        run_id: 运行编号。
        dataset: 数据集名；不属于任何数据集时不传，放在 _workspace 下。

    Raises:
        InvalidNameError: 阶段名或数据集名不合法。
    """
    check_name(stage, "阶段名")
    if dataset is not None:
        check_name(dataset, "数据集名")
    return runs_dir() / (dataset or NO_DATASET) / stage / run_id


def init_workspace(root: Path | None = None) -> tuple[Path, list[str]]:
    """在 root 创建或补齐工作区：标记文件，加上区域表里登记的每一个区域。已经存在的东西一律不修改。

    区域表里新登记了区域之后，对旧工作区再执行一次，就会补上缺少的目录。

    Args:
        root: 工作区根目录。不传时依次使用环境变量 ODP_HOME、当前目录。

    Returns:
        (工作区根目录的绝对路径, 本次新建的条目列表)，例如
        ``(Path("/home/me/ODPlatform"), ["odp-workspace.yaml", "runs/", ".odp/"])``。
    """
    if root is None:
        root = Path(os.environ.get(ENV_HOME) or Path.cwd())
    root = Path(root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    marker = root / MARKER
    if not marker.exists():
        atomic_write_text(marker, MARKER_TEMPLATE)  # 落盘只走 fileio
        created.append(MARKER)
    for area in AREAS.values():  # 区域表是唯一的来源：这里不写任何具体的目录名
        folder = root / area.name
        if not folder.exists():
            folder.mkdir(parents=True)
            created.append(f"{area.name}/")
    clear_cache()  # 刚创建了标记文件，之前缓存的查找结果作废
    return root, created


def is_active_workspace(root: Path) -> bool:
    """root 是不是 get_workspace() 当前会找到的那个工作区。"""
    try:
        return get_workspace() == Path(root).resolve()
    except WorkspaceError:
        return False
