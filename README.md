# shell-agent

基于 [LangChain](https://python.langchain.com/) + DeepSeek 的本地多轮 Agent。

通过自然语言驱动，让模型调用专用工具完成文件浏览、读写、搜索与命令执行，并自动总结结果。

## 特性

- **分层工具集**：只读工具（`list_dir` / `read_file` / `search_files`）可自由使用；写与执行工具（`write_file` / `run_shell`）受人工确认与目录约束保护。
- **安全护栏**：危险命令黑名单 + 工作目录沙箱（路径越界即拒绝）。
- **人工确认**：写文件、执行命令前默认需用户确认（可配置关闭）。
- **多轮对话**：基于 checkpointer 保留上下文，可选 SQLite 持久化。
- **跨平台**：Windows 使用 PowerShell，Linux/macOS 使用 Bash。
- **可配置**：超时、输出截断、工作目录、确认开关均通过环境变量控制。
- **日志只落文件**：所有运行日志写入日志文件（默认 `logs/shell_agent.log`，5MB 轮转保留 3 份），控制台不打印日志。

## 工具一览

| 工具           | 类型 | 说明                           |
| -------------- | ---- | ------------------------------ |
| `list_dir`     | 只读 | 列出目录内容                   |
| `read_file`    | 只读 | 读取文本文件（可截断）         |
| `search_files` | 只读 | 按 glob 模式搜索文件           |
| `write_file`   | 写入 | 写文件，默认不覆盖，需确认     |
| `run_shell`    | 执行 | 执行命令，需确认，作为兜底手段 |

## 环境要求

- Python >= 3.12
- [uv](https://github.com/astral-sh/uv)（推荐）

## 安装

```bash
uv sync
```

## 配置

```bash
cp .env.example .env
```

`.env` 关键变量：

| 变量                         | 说明                                | 默认                       |
| ---------------------------- | ----------------------------------- | -------------------------- |
| `MODEL_NAME`                 | 模型名称                            | `deepseek-chat`            |
| `DEEPSEEK_API_KEY`           | API Key（或 `OPENAI_API_KEY`）      | 必填                       |
| `DEEPSEEK_BASE_URL`          | API 地址                            | `https://api.deepseek.com` |
| `AGENT_WORK_DIR`             | 工具可访问的工作目录                | 当前目录                   |
| `AGENT_SHELL_TIMEOUT`        | 命令超时（秒）                      | `20`                       |
| `AGENT_MAX_OUTPUT_CHARS`     | 输出截断字符数                      | `12000`                    |
| `AGENT_REQUIRE_CONFIRMATION` | 写/执行是否需确认                   | `true`                     |
| `AGENT_FULL_ACCESS`          | 完全权限（跳过确认/黑名单/沙箱）    | `false`                    |
| `AGENT_SESSION_DB`           | SQLite 会话库路径（留空则默认内存） | `./.agent_sessions.sqlite` |
| `AGENT_LOG_FILE`             | 日志文件路径（留空则默认 logs/）    | `logs/shell_agent.log`     |

## 运行

```bash
uv run shell-agent
# 或
uv run python -m shell_agent.main
```

输入自然语言指令，`exit` / `quit` 退出。

## 目录结构

```
shell-agent/
├── src/shell_agent/
│   ├── __init__.py       # 包导出
│   ├── config.py         # 集中配置与校验
│   ├── logging_setup.py  # 统一日志配置（仅文件输出）
│   ├── tools.py          # 工具集（读写/搜索/执行）
│   └── main.py           # Agent 构建 + CLI
├── tests/test_smoke.py
├── .env.example
├── pyproject.toml
└── README.md
```

## 开发与质量

```bash
uv run ruff check src tests   # 代码风格与静态检查
uv run mypy src               # 类型检查
uv run pytest                 # 单元测试
```

CI 配置见 `.github/workflows/ci.yml`，在 push / PR 时自动执行上述三项。

## 安全说明

- `run_shell` 执行前检查危险模式（`rm -rf`、`format`、`diskpart` 等），命中即拒绝。
- 所有文件工具限制在 `AGENT_WORK_DIR` 内，越界路径直接拒绝。
- 黑名单为尽力而为的兜底，请勿在生产或含敏感数据的机器上放任模型自由执行命令。
