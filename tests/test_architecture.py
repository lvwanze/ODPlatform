"""架构约束：模块之间谁能依赖谁（ADR 0006）。

依赖方向只能是：命令行（odplatform.cli）→ 功能模块 → 基础层（odplatform.common）。
反方向的依赖会让基础层没法单独复用、没法单独测试，所以写成测试自动检查。
这类“检查架构规则的测试”叫架构适应度函数（architecture fitness function）。
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def odp_imports(path: Path) -> set[str]:
    """找出一个源文件里导入的所有 odplatform 模块名（只看绝对导入）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):  # 遍历语法树里的每一个节点
        if isinstance(node, ast.Import):  # import odplatform.xxx
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)  # from odplatform.xxx import yyy
    return {name for name in found if name == "odplatform" or name.startswith("odplatform.")}


def module_name(path: Path) -> str:
    """src/odplatform/common/paths.py -> odplatform.common.paths"""
    return ".".join(path.relative_to(SRC).with_suffix("").parts)


def all_modules() -> dict[str, set[str]]:
    """{模块名: 它导入的 odplatform 模块集合}"""
    return {module_name(p): odp_imports(p) for p in (SRC / "odplatform").rglob("*.py")}


def test_common_depends_only_on_itself():
    """基础层只能依赖根包 odplatform（读版本号）和基础层自己。"""
    for module, imports in all_modules().items():
        if not module.startswith("odplatform.common"):
            continue
        bad = {i for i in imports if i != "odplatform" and not i.startswith("odplatform.common")}
        assert not bad, f"{module} 不应依赖 {sorted(bad)}：基础层不许依赖命令行和功能模块"


def test_only_cli_depends_on_cli():
    """命令行是最外层：只有命令行自己（和 __main__）可以导入它。"""
    for module, imports in all_modules().items():
        if module.startswith("odplatform.cli") or module == "odplatform.__main__":
            continue
        bad = {i for i in imports if i.startswith("odplatform.cli")}
        assert not bad, f"{module} 不应依赖命令行 {sorted(bad)}"
