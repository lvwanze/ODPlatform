# 架构说明

本文件描述 ODPlatform 的整体结构，随阶段推进持续更新。具体决定的来龙去脉见 [adr/](adr/)。

## 1. 分层与依赖方向

```
odplatform.cli      命令行：解析参数、调用功能、输出结果
   │
   ▼
功能模块            odplatform.reset（D1：清理与回收区）；以后的阶段陆续加入数据、训练、评估、推理……
   │
   ▼
odplatform.common   基础层：错误、路径、命名、读写、日志、运行记录、查询、计时
```

- 依赖只能向下：命令行可以依赖一切；功能模块不能依赖命令行；基础层只依赖自己。
- 由 `tests/test_architecture.py` 自动检查。
- 功能模块自己的错误类型定义在功能模块里（继承 `OdpError`），基础层不知道上层有哪些功能。

基础层内部的依赖（箭头表示“依赖于”）：

```
errors  ←  naming  ←  paths  ←  run  ←  runs
   ↑          ↑         ↑        ↑  ↖
fileio ───────┴─────────┘        │   perf
   ↑                             │
logs  ───────────────────────────┘
```

## 2. 工作区

工作区是平台所有文件的根，以标记文件 `odp-workspace.yaml` 识别（[ADR 0005](adr/0005-workspace-marker.md)）。
仓库根目录就是工作区。工作区里的每个区域都登记在区域表 `paths.AREAS` 里（[ADR 0012](adr/0012-reset-and-trash.md)），
`odp init` 按这张表补齐，`odp reset` 只清理登记为可清理的区域：

| 区域 | 内容 | 可清理 | 按数据集分目录 | 进 git |
| --- | --- | --- | --- | --- |
| `odp-workspace.yaml` | 标记文件兼工作区配置（受保护，不是区域） | 否 | — | 是 |
| `runs/` | 运行记录与产物：`runs/<数据集>/<阶段>/<运行编号>/` | 是 | 是 | 否 |
| `.odp/` | 平台元数据：操作历史 `history.jsonl`、回收区 `trash/`（受保护） | 否 | 否 | 否 |

代码中一律通过 `odplatform.common.paths` 取得路径（`area_dir()`、`runs_dir()` 等），不自己拼接。
新的生成区：先在 `AREAS` 登记，再加进 `.gitignore`，然后才能写入。

## 3. 错误与退出码

| 退出码 | 含义 |
| --- | --- |
| 0 | 成功 |
| 1 | 用户能处理的错误（`OdpError`），只显示“错误：……”“提示：……” |
| 2 | 命令用法错误 |
| 130 | 用户中断（Ctrl+C） |

## 4. 运行记录

| 文件 | 内容 |
| --- | --- |
| `run.json` | 身份与结局：引用、阶段、数据集、命令、状态、时间、代码版本、环境、输入、摘要、错误 |
| `run.log` | 本次运行的完整日志 |
| `config.yaml` | 实际生效的配置（有配置时） |
| `perf.jsonl` | 计时记录（有计时时），结束时汇总进 `run.json` 的 `summary.perf` |

## 5. 清理与回收区

```
odp reset --dataset helmet          dry-run：列出将要处理的每一项、文件数、大小
        │  加 --yes
        ▼
build_plan        候选项只来自可清理区域（白名单），逐项检查受保护路径（第二道防线）
        │
        ▼
move_to_trash     ① 写清单 manifest.json   ② 逐项改名移入 .odp/trash/<编号>/files/
        │         出错或 Ctrl+C：按清单放回原处（回滚）
        ▼
odp trash list / restore / empty    查看；恢复（合并，同名不覆盖）；永久删除（默认 dry-run）
```

模块 `odplatform.reset` 里按职责分文件（[ADR 0012](adr/0012-reset-and-trash.md)）：

| 文件 | 回答的问题 | 依赖 |
| --- | --- | --- |
| `plan.py` | 清理会动哪些东西（dry-run，只读不写） | `errors` |
| `trash.py` | 回收区里的一批是什么样子：目录布局、清单读写、查看、查找、搬动 | `plan`、`history` |
| `clean.py` | 怎样按计划移入回收区，出错时怎样回滚 | `plan`、`trash`、`history`、`errors` |
| `restore.py` | 怎样放回原处、与新内容合并 | `trash`、`history`、`errors` |
| `empty.py` | 怎样永久删除较早的批次（整个模块里唯一真正删除用户内容的地方） | `trash`、`history`、`errors` |
| `history.py` | 操作历史怎么记 | 基础层 |
| `errors.py` | 属于整个模块的错误 | 基础层 |

三种操作 `clean`、`restore`、`empty` 互不依赖；内容在工作区和回收区之间的每一次搬动都走 `trash.move_entry`。
命令行 `cli/reset_cmd.py`（`odp reset`）与 `cli/trash_cmd.py`（`odp trash`）各占一个文件。

- 清理、恢复、清空不是运行，记录追加到 `.odp/history.jsonl`，每行包含时间、用户、动作、命令、范围、结果。
- 回收区批次的状态：`moving`（正在移入；停在这里说明进程被强制结束）、`done`（已移入）、`partial`（恢复过，有冲突项留下）。
