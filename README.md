# ODPlatform

通用视觉平台：把“数据接入 → 质检 → 划分 → 训练 → 评估 → 推理”这条链路做成可复现、可追溯、可扩展的工程。
第一个落地的任务是目标检测。

## 环境要求

- [uv](https://docs.astral.sh/uv/)：管理 Python 版本、虚拟环境和依赖。不需要手动安装 Python，uv 会按 `.python-version` 准备 3.12。
- git

## 快速开始

```bash
git clone <仓库地址> ODPlatform
cd ODPlatform
uv sync                      # 按 uv.lock 创建 .venv 并安装全部依赖（含开发依赖）
uv run odp --version         # 输出：odp 0.1.0
uv run odp init              # 补齐工作区（创建 runs/、.odp/），并记录一次运行
uv run odp runs list         # 查看运行记录
```

## 日常命令

| 做什么 | 命令 |
| --- | --- |
| 查看命令帮助 | `uv run odp --help` |
| 创建或补齐工作区 | `uv run odp init [目录]` |
| 查看运行记录 | `uv run odp runs list`、`uv run odp runs show <运行编号>` |
| 清理生成物（默认只演练） | `uv run odp reset --dataset <名称>`、`uv run odp reset --all`；确认后加 `--yes` |
| 回收区 | `uv run odp trash list`、`uv run odp trash restore <编号>`、`uv run odp trash empty [--older-than 天数] [--yes]` |
| 显示更多 / 更少过程信息 | `uv run odp -v ...` / `uv run odp -q ...` |
| 运行测试 | `uv run pytest` |
| 代码检查 / 格式化 | `uv run ruff check` / `uv run ruff format` |
| 添加依赖 | `uv add <包名>`（开发依赖加 `--dev`） |

不要用 `pip install` 或 `uv pip install` 装依赖：它们只改当前电脑上的 `.venv`，不会写进 `pyproject.toml` 和 `uv.lock`。

## 目录结构

```
ODPlatform/
├── odp-workspace.yaml   工作区标记文件：仓库根目录就是工作区
├── src/odplatform/      平台代码
│   ├── cli/             命令行：根命令与子命令
│   ├── reset/           功能模块：清理与回收区
│   └── common/          基础层：错误、路径、命名、读写、日志、运行记录、查询、计时
├── tests/               测试（tests/common/ 对应基础层，tests/reset/ 对应清理功能）
├── docs/                需求、架构说明、架构决策记录（ADR）
├── pyproject.toml       项目配置：依赖、命令入口、ruff 与 pytest 设置
├── uv.lock              依赖的精确版本，必须提交
├── AGENTS.md            开发规则（人和 AI 编程助手都要遵守）
└── CHANGELOG.md         变更日志
```

运行时生成、不进 git：`runs/`（运行记录，可清理）、`.odp/`（操作历史与回收区，永不清理）。
工作区里的区域登记在 `src/odplatform/common/paths.py` 的 `AREAS` 中。

## 开发规则

见 [AGENTS.md](AGENTS.md)：常用命令、代码规则、提交前检查和提交信息格式都写在那里。
