# shell-agent

基于 [LangChain](https://python.langchain.com/) + DeepSeek 的本地多轮 Agent。

通过自然语言驱动，让模型调用专用工具完成文件浏览、读写、搜索、命令执行与网页抓取，并自动总结结果。

## 特性

- **分层工具集**：只读工具可自由使用；写与执行工具受权限模式、人工确认与目录约束保护。
- **权限模式**：`default` / `auto-edit` / `plan` / `yolo` 四档，运行期可用 `/mode` 切换。
- **精确编辑**：`edit_file` 做唯一命中的字符串替换，改动前预览彩色 diff。
- **内容搜索**：`grep_files` 按正则搜索文件内容，返回 `文件:行号:内容`。
- **斜杠命令**：`/help` `/tools` `/mode` `/status` `/new` `/resume` `/clear` `/exit`，本地执行不经过模型。
- **多会话**：会话持久化到 SQLite，`/resume` 列举与恢复历史会话，`--continue` 续接最近一次会话。
- **终端界面**：Claude Code 风格 —— 欢迎头、`❯` 输入框与状态行、`●` 动作块、`⎿` 结果行、`✻` 轮次尾标、`✽` 思考指示。
- **流式展示**：模型回复逐 token 输出并按 Markdown 渲染，工具调用实时展示名称、参数摘要与结果指标。
- **任务清单**：`todo_write` 维护多步任务进度，终端即时展示 `☐` / `▸` / `☒`。
- **上下文用量**：按模型返回的 token 用量展示上下文占用。
- **跨平台**：Windows 使用 PowerShell，Linux/macOS 使用 Bash。
- **日志只落文件**：所有运行日志写入日志文件（默认 `logs/shell_agent.log`，5MB 轮转保留 3 份），控制台不打印日志。

## 工具一览

| 工具           | 类型 | 说明                                 |
| -------------- | ---- | ------------------------------------ |
| `list_dir`     | 只读 | 列出目录内容                         |
| `read_file`    | 只读 | 读取文本文件（可截断）               |
| `search_files` | 只读 | 按 glob 模式搜索文件名               |
| `grep_files`   | 只读 | 按正则搜索文件内容                   |
| `web_fetch`    | 只读 | 抓取网页转纯文本，拒绝本机与内网地址 |
| `todo_write`   | 只读 | 更新任务清单并展示进度               |
| `write_file`   | 写入 | 写文件，默认不覆盖，需确认           |
| `edit_file`    | 写入 | 精确字符串替换，预览 diff 后需确认   |
| `run_shell`    | 执行 | 执行命令，需确认，作为兜底手段       |

## 斜杠命令

| 命令        | 说明                                                                     |
| ----------- | ------------------------------------------------------------------------ |
| `/help`     | 显示命令列表                                                             |
| `/tools`    | 列出可用工具及用途                                                       |
| `/mode`     | 查看当前模式，`/mode <名称>` 切换                                        |
| `/model`    | 列出提供商可用模型（含上下文与思考等级），`/model <名称>` 切换           |
| `/thinking` | 查看思考等级，`/thinking <off\|low\|medium\|high>` 切换                   |
| `/context`  | 查看上下文占用与窗口来源，`/context <长度>` 手动指定，`/context auto` 恢复自动 |
| `/usage`    | 查看本会话轮次与 token 用量                                              |
| `/mcp`      | 列出已配置的 MCP 服务器与加载到的工具                                   |
| `/hooks`    | 列出各事件已配置的钩子                                                   |
| `/plugins`  | 列出已加载插件及其命令、工具                                             |
| `/new`      | 新建会话                                                                 |
| `/resume`   | 列出历史会话，`/resume <线程 id>` 恢复                                   |
| `/clear`    | 清屏并新建会话                                                           |
| `/status`   | 显示模型、思考等级、工作目录、模式、会话与上下文占用                     |
| `/exit`     | 退出会话                                                                 |

`/model` 与 `/thinking` 切换后会重建各模式 Agent（共用同一 checkpointer），下一轮生效且会话历史不变；切换模型时重新向提供商查询上下文窗口与思考参数。

输入 `/` 即弹出候选命令列表并随输入实时过滤（如 `/u` 只剩 `/usage`），右侧显示命令说明；`↑` / `↓` 选择，`→` 或 `Tab` 补齐当前候选，`Enter` 提交。管道或重定向输入时自动回落到普通行读取。

## 权限模式

| 模式        | 写入确认 | 执行确认 | 危险命令黑名单 | 目录沙箱 |
| ----------- | -------- | -------- | -------------- | -------- |
| `default`   | 需要     | 需要     | 生效           | 生效     |
| `auto-edit` | 免除     | 需要     | 生效           | 生效     |
| `plan`      | 拒绝写入 | 拒绝执行 | 生效           | 生效     |
| `yolo`      | 免除     | 免除     | 跳过           | 跳过     |

`plan` 模式下写与执行类工具直接返回拒绝信息，模型只能调研并给出方案。

每个模式都有独立的系统提示（`src/shell_agent/prompts.py`）：通用准则（先看再改、专用工具优先、最小改动、失败即调整、任务跟踪、破坏性操作克制）之外，再叠加该模式的行为约定：

| 模式        | 提示词要点                                                     |
| ----------- | -------------------------------------------------------------- |
| `default`   | 写与执行前一句话说明意图；不绕开确认；一次确认对应一个动作     |
| `auto-edit` | 文件可直接改；命令执行前必须说明用途并等待确认；不扩大改动范围 |
| `plan`      | 只读调研，产出含目标、位置、步骤、风险、验证的方案；不得声称已改动 |
| `yolo`      | 自主执行、减少提问；优先可回滚做法；仍不碰凭据与不可逆系统操作 |

启动时为四种模式各构建一个 Agent（共用模型与 checkpointer），`/mode` 切换后下一轮即用对应提示词，历史上下文保持不变。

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

| 变量                           | 说明                                       | 默认                       |
| ------------------------------ | ------------------------------------------ | -------------------------- |
| `MODEL_NAME`                   | 模型名称                                   | `deepseek-chat`            |
| `DEEPSEEK_API_KEY`             | API Key（或 `OPENAI_API_KEY`）             | 必填                       |
| `DEEPSEEK_BASE_URL`            | API 地址                                   | `https://api.deepseek.com` |
| `AGENT_WORK_DIR`               | 工具可访问的工作目录                       | 当前目录                   |
| `AGENT_SHELL_TIMEOUT`          | 命令超时（秒）                             | `20`                       |
| `AGENT_MAX_OUTPUT_CHARS`       | 输出截断字符数                             | `12000`                    |
| `AGENT_HTTP_TIMEOUT`           | 网页抓取超时（秒）                         | `15`                       |
| `AGENT_CONTEXT_WINDOW`         | 上下文窗口，0 表示向提供商查询           | `0`（查询失败回落 `128000`）|
| `AGENT_THINKING_LEVEL`         | 思考等级：`off` / `low` / `medium` / `high` | `off`                    |
| `AGENT_THINKING_PARAM`         | 思考参数：`auto` / `reasoning_effort` / `thinking` | `auto`            |
| `AGENT_MODE`                   | 启动权限模式                               | `default`                  |
| `AGENT_AGENTS_FILE`            | 工作区约定文件（留空取 `.shell-agent/AGENTS.md`） | 空（自动创建）      |
| `AGENT_CONFIG_FILE`            | 扩展配置文件（MCP / 钩子 / 插件）          | `.shell-agent.json`        |
| `AGENT_SESSION_DB`             | SQLite 会话库路径（留空则默认内存）        | `./.agent_sessions.sqlite` |
| `AGENT_SESSION_KEEP`           | 每个会话保留的 checkpoint 条数（0=不裁剪） | `5`                        |
| `AGENT_LOG_FILE`               | 日志文件路径（留空则默认 logs/）           | `logs/shell_agent.log`     |

## 模型能力查询

启动时向 `{base_url}/models/{模型名}` 查询模型能力，单模型接口不可用时退回 `/models` 列表按 id 匹配：

- **上下文窗口**：读 `context_length` / `context_window` / `max_context_length` / `max_input_tokens`。仅当 `AGENT_CONTEXT_WINDOW` 为 0 时采用，查不到回落 `128000`。
- **思考参数**：读 `supported_parameters` 中的 `reasoning_effort` / `thinking`；提供商用 `effort.supported_levels` 声明等级时按 OpenAI 兼容约定取 `reasoning_effort`。
- **思考等级**：`AGENT_THINKING_LEVEL` 不在提供商声明的等级内时，自动回落到其 `default_level`，仍无则不发送思考参数；`thinking` 参数下各等级对应预算 `low=1024` / `medium=4096` / `high=16384`。
- 查询失败或模型不在列表中时只写日志警告，不影响启动；`/status` 可查看生效的等级与参数。

## 扩展配置（MCP / 钩子 / 插件）

扩展配置放在工作目录下的 `.shell-agent.json`，可用 `AGENT_CONFIG_FILE` 指定其他路径：

```json
{
  "mcpServers": {
    "fs": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "."] },
    "remote": { "url": "https://example.com/mcp", "headers": { "X-Key": "..." } }
  },
  "hooks": {
    "SessionStart": [{ "command": "echo 会话开始" }],
    "PreToolUse": [{ "matcher": "write_file|edit_file", "command": "python scripts/check.py" }],
    "PostToolUse": [{ "matcher": ".*", "command": "echo 工具调用完成" }]
  },
  "plugins": ["./plugins/demo"]
}
```

**MCP**：`command` + `args` + `env` 走 stdio，`url` 走 HTTP（`/sse` 结尾默认 SSE，其余默认 streamable HTTP）。单个服务器连接失败只写日志，不影响启动；`/mcp` 可查看已配置服务器与加载到的工具。

**钩子**：事件支持 `SessionStart`、`SessionEnd`、`PreToolUse`、`PostToolUse`。载荷以 JSON 写入 stdin，stdout 与 stderr 合并回显；`matcher` 为正则，匹配工具名；`PreToolUse` 退出码 `2` 视为阻断，阻断原因回传给模型。默认超时 10 秒，可用 `timeout` 字段覆盖。

**插件**：插件目录需包含 `plugin.json`：

```json
{
  "name": "demo",
  "commands": { "/demo": { "command": "git status --short", "description": "查看工作区状态" } },
  "hooks": { "SessionStart": [{ "command": "echo demo" }] },
  "mcpServers": {},
  "tools": "tools.py"
}
```

- `commands`：注册斜杠命令，直接执行 shell 命令并回显输出（用户主动输入，不经过模型）。
- `tools`：指向插件内的 Python 模块，模块需暴露 `TOOLS` 列表（用 `@tool` 装饰的函数）。
- 插件的 `hooks` 与 `mcpServers` 会并入项目配置。

**外部工具护栏**：MCP 与插件工具统一经中间件加装护栏 —— `plan` 模式直接拒绝，`default` / `auto-edit` 每次调用都弹确认面板，`yolo` 放行。钩子在护栏之前触发，因此 `PreToolUse` 可以先行阻断。

## 运行

```bash
uv run shell-agent
# 或
uv run python -m shell_agent.main
```

可选参数：

```bash
uv run shell-agent --continue      # 续接最近一次会话
uv run shell-agent --mode plan     # 以只读模式启动
```

输入自然语言指令，`/exit` 退出。

界面与工具调用在终端分段显示，例如：

```text
╭───╮  shell-agent v0.2.0
│ > │  deepseek-chat · default 模式
╰───╯  D:\03_Workspace\shell-agent
▎ /help 查看命令 · /status 查看状态 · /exit 退出
──────────────────────────────────────────────────────────────
❯ 把 config.py 里的命令超时默认值改成 30
──────────────────────────────────────────────────────────────
  ⏵⏵ default 模式 · 会话 session-7ab087cc14e3 · 上下文剩余 100%
● read_file(src/shell_agent/config.py)
  ⎿  2412 字符
● edit_file(src/shell_agent/config.py)
--- a/src/shell_agent/config.py
+++ b/src/shell_agent/config.py
@@ -40,3 +40,3 @@
-    shell_timeout: int = field(default_factory=lambda: int(os.getenv("AGENT_SHELL_TIMEOUT", "20")))
+    shell_timeout: int = field(default_factory=lambda: int(os.getenv("AGENT_SHELL_TIMEOUT", "30")))
┌─ 需要确认 ───────────────────────────────────────────────────┐
│ 编辑文件                                                    │
│ D:\03_Workspace\shell-agent\src\shell_agent\config.py       │
│                                                             │
│ ❯ y 继续    n 取消                                          │
└─────────────────────────────────────────────────────────────┘
  ⎿  1 处替换

● 已把默认超时改为 30 秒。

✻ 用时 3.2s · 完成 16:17
```

- 输入框：上下分隔线包裹 `❯` 输入，下沿是状态行（权限模式、会话、上下文剩余）。
- `●` 标记动作块（工具调用与正文段落），`⎿` 标记工具或命令结果。
- 工具行显示名称与参数摘要；结果行显示关键指标（项数 / 字符数 / 字节数 / 命中数 / 替换数 / 退出码 / 状态码），失败时显示错误原因。
- 等待模型响应时显示 `✽ 思考中…` 动画，每轮结束打印 `✻ 用时 · 完成`。
- 每轮结束汇总本轮通过 `write_file` / `edit_file` 产生的改动：文件数、每个文件的增删行数与差异内容；同一文件多次修改只展示首尾净差异。
- 写与编辑前预览彩色 unified diff，并在确认面板中等待 `y` / `n`。

终端为 TTY 时启用颜色（强调色橙、结果灰色、错误红色、diff 增删着色），重定向或管道输出时自动降级为纯文本，思考指示与流式刷新也随之关闭。

## 目录结构

```
shell-agent/
├── src/shell_agent/
│   ├── __init__.py       # 包导出
│   ├── main.py           # 命令行入口
│   ├── commands.py       # 斜杠命令
│   ├── config.py         # 集中配置、权限模式与校验
│   ├── logging_setup.py  # 统一日志配置（仅文件输出）
│   ├── agent/            # 运行期、流式消费、会话、提示词、约定文件
│   ├── model/            # 模型能力查询
│   ├── tools/            # 内置工具（按领域分模块）与安全护栏
│   ├── extensions/       # 项目配置、插件、钩子、MCP、中间件
│   └── ui/               # 全屏界面、渲染与输入补全
├── tests/                # 与 src 分层对应的测试
├── .env.example
├── pyproject.toml
└── README.md
```

## 开发与质量

```bash
uv run ruff check src tests          # 代码风格与静态检查
uv run ruff format --check src tests # 格式与换行符检查
uv run mypy src                      # 类型检查
uv run pytest                        # 单元测试
```

CI 配置见 `.github/workflows/ci.yml`，在 push / PR 时自动执行上述四项。

## 安全说明

- `run_shell` 执行前检查危险模式（`rm -rf`、`format`、`diskpart` 等），命中即拒绝。
- 所有文件工具限制在 `AGENT_WORK_DIR` 内，越界路径直接拒绝。
- `web_fetch` 仅支持 http/https，并拒绝解析到本机或内网地址的域名，避免借助抓取探测内网。
- `yolo` 模式会跳过上述全部护栏，仅建议在可丢弃的隔离环境中使用。
- 黑名单为尽力而为的兜底，请勿在生产或含敏感数据的机器上放任模型自由执行命令。
