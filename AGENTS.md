# AGENTS.md：ODPlatform 开发规则

本文件写给在这个仓库里工作的所有人，包括 AI 编程助手（Claude Code、Codex、Cursor 等）。
AI 助手开始工作前会读取本文件，所以规则要写得具体、可执行，并说明理由。
每完成一步，把新形成的约定补进对应章节。

## 1. 项目概况

- ODPlatform 是通用视觉平台，第一个任务是目标检测。
- 项目名、包名 `odplatform`，代码在 `src/odplatform/`，测试在 `tests/`。
- 每个阶段的任务需求在 `docs/requirements/`，重要设计决定在 `docs/adr/`。动手前先读对应的需求文档。

## 2. 环境与命令：只用 uv

| 做什么 | 命令 |
| --- | --- |
| 安装、同步依赖 | `uv sync` |
| 运行测试 | `uv run pytest` |
| 代码检查 | `uv run ruff check` |
| 格式化 | `uv run ruff format` |
| 添加运行依赖 | `uv add <包名>` |
| 添加开发依赖 | `uv add --dev <包名>` |
| 删除依赖 | `uv remove <包名>` |

禁止：

- `pip install`、`uv pip install`、`python -m pip`：它们不更新 `pyproject.toml` 和 `uv.lock`，别人的电脑上装不出同样的环境。
- 手动编辑 `uv.lock`，或手动编辑 `pyproject.toml` 里的依赖列表。
- 生成 `requirements.txt`。本项目以 `pyproject.toml` 加 `uv.lock` 为准。

## 3. 代码规则

1. 业务代码只放在 `src/odplatform/` 下；测试放在 `tests/` 下，文件名以 `test_` 开头。
2. 代码里直接 import 的第三方包，必须是用 `uv add` 声明过的依赖；不能因为“某个依赖顺带装了它”就直接用。
3. 公开的函数和类要写类型标注和中文文档字符串（Google 风格）。
4. 标识符（变量名、函数名、类名）用英文；注释、文档字符串和面向用户的提示用中文。
5. 不加文件头注释（作者、日期、修改记录、文件路径）：这些信息由 git 记录，手写的很快会过时。文件开头只写一段模块文档字符串，说明这个文件负责什么。
6. 唯一的命令入口是 `odp`，新功能以子命令形式加在它下面，不另建命令。命令行代码只负责接收参数、调用功能、输出结果，不写业务逻辑。
7. 用户能自己处理的错误，抛 `OdpError` 的子类，写清说明（发生了什么）和提示（怎么改）。业务代码里不调用 `sys.exit`，失败一律用异常表达。
8. 路径一律通过 `odplatform.common.paths` 取得（`get_workspace()`、`area_dir()`、`runs_dir()` 等），不写 `Path("runs/...")` 这样的相对路径，也不自己拼工作区里的目录。新子命令写在 `src/odplatform/cli/` 下，一个顶层命令一个文件 `<命令>_cmd.py`（几个命令调用同一个功能模块时也分开写），在 `cli/app.py` 的 `LAZY_COMMANDS` 中登记（按需导入）。
9. 依赖方向：命令行 → 功能模块 → 基础层 `odplatform.common`。基础层只依赖自己（和根包 `odplatform`），不依赖命令行；只有命令行自己可以导入命令行。`tests/test_architecture.py` 会检查。导入一律写绝对导入（`from odplatform.common.errors import ...`），不写 `from . import`、`from .. import`：架构测试按模块的完整名字判断方向，相对导入由 ruff 拦下。
   - 功能模块（如 `odplatform.reset`）是 `odplatform` 下的子包，只依赖基础层，不依赖命令行。面向用户、有自己命令和规则的功能放进功能模块；只有“不含视觉知识、并且现在就有别的模块要用”的工具才放进基础层。
   - 功能模块自己的错误类型定义在功能模块里（继承 `OdpError`），不放进 `common/errors.py`：基础层不能知道上层有哪些功能。
   - 功能模块里按职责分文件：一个文件对应一个说得出名字的概念（例如清理计划、回收区、恢复），文件名就是这个概念。拆不拆看“会因为什么而改它”，不看函数个数：总是一起改的代码放在同一个文件里；一个文件开始回答第二个问题时，就把它分成两个文件；不为一两行的工具函数单独建文件。属于整个模块的错误类型放 `errors.py`，只属于某个文件的就定义在那个文件里。测试放在 `tests/<模块名>/` 下，与源文件一一对应。
10. 会变成目录名的名称（数据集名、阶段名等）一律先用 `odplatform.common.naming.check_name` 检查；不合法就报错，不悄悄改名。运行编号只用 `new_run_id()` 生成，不自己拼时间字符串。
11. 读写文件一律通过 `odplatform.common.fileio`：整文件写入用原子写入（`atomic_write_text`、`write_json`、`write_yaml`），增长型记录用 JSON Lines（`append_jsonl`），表格用 `append_csv_row`，人写的配置用 `read_yaml`。不直接 `open(...).write(...)`。程序不改写人写的配置文件。
12. 不写 `print`。命令的结果用 `click.echo` 写标准输出；过程信息用日志：模块开头写 `logger = logging.getLogger(__name__)`，不在业务代码里配置日志（配置只在命令行入口调用 `setup_logging` 一次）。
13. 每一次“运行”（数据处理、训练、评估、推理……）都放在 `with start_run(...) as run:` 中执行：产物路径用 `run.path()` 获取，关键结果写进 `run.summary`，用到的其他运行或数据用 `run.add_input()` 记录。不要自己在 `runs/` 下建目录。
   - 例外：维护工作区本身的操作（清理、恢复回收区）不是运行，不放进 `start_run`。它们会移动 `runs/` 里的内容，把自己的记录放在那里等于自己清理自己。它们的记录写进 `.odp/history.jsonl`（`paths.history_file()`）。
14. 计时一律用 `odplatform.common.perf` 的 `timer` / `timed` / `benchmark`，不手写 `time.perf_counter()` 相减。
15. 工作区里的每个区域都登记在 `odplatform.common.paths.AREAS`。需要新的位置存放生成物时：先在 `AREAS` 登记一行（能否清理、是否按数据集分目录、用途），再在 `.gitignore` 加一行 `/区域名/`，然后用 `area_dir()` 取得路径。不登记不许写入；不能重新生成的东西（原始数据、人写的配置）不许登记为可清理。
16. 任何删除或移动工作区内容的代码，动手前都要用 `paths.is_protected()` 检查，受保护的一律拒绝。不能重新生成的东西除了在区域表里登记为不可清理，还要加进 `paths.PROTECTED`：两道检查分开维护，一处写错另一处还能挡住。
17. 会删除或移动用户文件的命令：默认 dry-run，只列出将要做什么；加 `--yes` 才执行；执行时移入回收区（`odplatform.reset.clean.move_to_trash`），不直接删除。移动之前先把清单写到磁盘。只有 `odp trash empty --yes` 会永久删除，它同样默认 dry-run。

## 4. 完成一项改动之前

按顺序执行，三项全部通过才算完成：

```bash
uv run ruff format
uv run ruff check
uv run pytest
```

- 不许为了让检查通过而删除测试、跳过测试或关闭检查规则。确实需要时，先说明原因，等人确认。
- **给定的验收测试文件不许修改**：教学约定中，测试就是接口规格。实现必须让测试通过，而不是改测试迁就实现。
- 新功能必须带测试，功能代码和它的测试放在同一次提交里。
- 测试永远不碰真实工作区：需要工作区时使用 `workspace` 夹具（见 `tests/conftest.py`），它在临时目录创建工作区并设置 `ODP_HOME`。

## 5. 提交信息

- 格式：`类型(范围): 说明`，例如 `feat(paths): 工作区定位`。
- 类型：`feat` 新功能、`fix` 修复、`refactor` 重构、`test` 测试、`docs` 文档、`build` 构建与依赖、`chore` 杂项。
- 一次提交只做一件事。
