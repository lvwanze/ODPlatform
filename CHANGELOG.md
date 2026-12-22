# 变更日志

本文件记录每个版本对使用者可见的变化，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。

## [0.1.0] - 未发布

### 新增
- D0 底层工具：
  - uv 管理的项目骨架（src 布局，Python 3.12）；命令入口 `odp`，支持 `-V/--version` 与 `python -m odplatform`。
  - 统一错误输出与退出码（0 / 1 / 2 / 130）。
  - 工作区（标记文件 `odp-workspace.yaml`，`ODP_HOME` 优先、否则从代码位置向上查找）与 `odp init`。
  - 名称规则与运行编号；原子写入、JSON Lines、带 BOM 的 CSV、严格 YAML。
  - 统一日志（终端走标准错误，`-v` / `-q`）；运行记录（`runs/<数据集>/<阶段>/<运行编号>/`）。
  - `odp runs list / show`；计时工具 `timer`、`timed`、`benchmark`。
  - 架构测试、AGENTS.md、ADR 0001～0011。
- D1 项目重置：
  - 区域表 `paths.AREAS` 与受保护路径；`odp init` 按区域表补齐工作区，新增平台元数据目录 `.odp/`。
  - `odp reset --dataset <名称> | --all`：默认 dry-run，加 `--yes` 才执行，执行时移入回收区，出错时回滚。
  - `odp trash list / restore / empty`：查看、恢复（合并，同名不覆盖）、永久删除较早的批次。
  - 操作历史 `.odp/history.jsonl`；第一个功能模块 `odplatform.reset`，按职责分文件；ADR 0012。

### 变更
- `odp init` 新建的条目多了 `.odp/`；已有工作区再执行一次即可补齐。
- `odp runs list` 的表格输出改用公共的 `cli/table.py`，输出不变。
