# 0001 用 uv 管理 Python 版本、虚拟环境和依赖

- 状态：已采纳
- 关联阶段：D0（第 2 步）

## 背景
项目要在每个人的电脑、持续集成服务器上得到完全一致的环境。依赖只写下限时，今天和半年后装到的版本不同；
Python 版本本身也需要统一。

## 决定
- `.python-version` 固定 3.12；`pyproject.toml` 只声明直接依赖；`uv.lock` 记录全部依赖的精确版本与校验值，必须提交。
- 加依赖用 `uv add`，删依赖用 `uv remove`，运行用 `uv run`。禁止 `pip install`。

## 备选方案
- pip + requirements.txt：没有锁定间接依赖，也不管理 Python 版本。
- conda：环境笨重，锁文件跨平台支持不完整。

## 后果
- 新电脑只需安装 uv 和 git；升级依赖是一次有记录的提交（`uv lock --upgrade-package 包名`）。
- 国内需要配置用户级镜像（写在用户配置里，不写进项目）。
