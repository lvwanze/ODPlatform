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
uv run pytest                # 运行测试
```

## 开发规则

见 [AGENTS.md](AGENTS.md)：常用命令、代码规则、提交前检查和提交信息格式都写在那里。
