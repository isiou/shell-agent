# AGENTS.md

面向 AI 编码代理与贡献者的工程约定。任何与本文件冲突的临时指令，以本文件为准。

## 项目

LangChain + DeepSeek 的本地多轮 Agent，模型调用工具完成文件浏览、读写、搜索、命令执行与网页抓取。

- Python >= 3.12，包管理用 `uv`
- `src/` layout，包名 `shell_agent`
- 质量门禁：`ruff` + `mypy` + `pytest` + `CI`

```
src/shell_agent/
├── __init__.py       # 对外导出
├── main.py           # 命令行入口：参数解析 + 输入循环 + 状态栏
├── commands.py       # 斜杠命令（本地指令）
├── config.py         # 配置读取与校验（读 os.getenv）
├── logging_setup.py  # 日志初始化（仅文件输出）
├── agent/            # Agent 层
│   ├── runtime.py    # 运行期：扩展加载、各模式 Agent 构建与重建
│   ├── stream.py     # 流式消费：事件解析与展示
│   ├── session.py    # 会话状态、线程管理与 checkpointer
│   ├── prompts.py    # 系统提示：通用准则 + 各权限模式约定
│   └── context.py    # 约定文件加载与注入
├── model/            # 模型层
│   └── provider.py   # 模型能力查询（上下文窗口与思考参数）
├── tools/            # 工具层
│   ├── __init__.py   # 汇总 ALL_TOOLS 并对外导出
│   ├── result.py     # 工具结果 JSON 封装
│   ├── guard.py      # 权限与安全护栏（沙箱 / 黑名单 / 确认 / 地址拦截）
│   ├── changes.py    # 本轮文件改动记录
│   ├── files.py      # 只读文件工具（列目录 / 读文件 / 搜索）
│   ├── write.py      # 写入工具（整文件写入 / 精确替换）
│   ├── shell.py      # 执行工具
│   ├── web.py        # 网页抓取
│   └── todo.py       # 任务清单
├── extensions/       # 扩展层
│   ├── project.py    # .shell-agent.json 与插件合并
│   ├── plugins.py    # 插件清单与工具导入
│   ├── hooks.py      # 事件钩子执行
│   ├── mcp.py        # MCP 服务器接入
│   └── middleware.py # 工具调用中间件（外部工具护栏 + 钩子）
└── ui/               # 终端交互层
    ├── app.py        # 全屏界面：会话输出区 + 置底输入框 + 状态栏
    ├── render.py     # 渲染内容（rich、diff、流式 Markdown）
    └── complete.py   # 斜杠命令两级候选与右方向键补齐
```

## 红线

1. **禁止**提交 `.env` 或硬编码密钥
2. **禁止**在控制台打印日志（日志只写文件）
3. **禁止**绕过 `guard.resolve()` 直接访问文件路径
4. **禁止**在 `tools/` 之外定义内置工具，工具只能落在 `files.py` / `write.py` / `shell.py` / `web.py` / `todo.py`；插件工具必须由 `plugin.json` 声明并统一经 `ExtensionMiddleware` 加装护栏
5. **禁止**提交未通过 `ruff` / `mypy` / `pytest` 的代码
6. **禁止**防御性编程，不得静默吞掉错误

## 代码风格

- 行宽 100，ruff 规则 `E,F,I,UP,B,SIM`
- 禁止出现为了兼容而兼容，若有更优替代不需要思考如何兼容而是果断采用更优替代
- 模块级常量 UPPER_SNAKE 不加下划线（`LOG_FORMAT`）；私有函数/状态加下划线（`_resolve`、`_configured`）
- 模块 docstring 单行中文；`@tool` 函数必须带 `Args:` 段落；不用 `Returns:` / `Raises:`
- 可选类型用 `str | None`，不用 `Optional[str]`
- 注释只写必要的短注释，分组用 `# 只读工具` 这类标记，禁止出现末尾句号
- 代码风格参考仓库内现有代码，禁止出现长篇、大段式的叙述式记录

## 日志

- 统一由 `setup_logging()` 初始化，只允许 `RotatingFileHandler`，禁止 `StreamHandler`
- 模块内用 `logger = logging.getLogger(__name__)`
- 文案格式 `"动作: 对象 (数量)"`，如 `logger.info("写入文件: %s (%d 字符)", target, len(content))`
- 必须用 `%s` 惰性格式化，禁止 f-string 拼日志
- 失败用 `logger.warning`，不用 `logger.exception`
- 业务输出走 stdout，错误与确认提示走 stderr；全屏界面下统一投递给会话输出区

## 安全

护栏由权限模式 `settings.mode` 统一控制，`settings.full_access`（`yolo`）时全部跳过，`settings.read_only`（`plan`）时写与执行直接拒绝：

| 护栏           | 位置               | 作用                                   |
| -------------- | ------------------ | -------------------------------------- |
| 路径沙箱       | `_resolve()`       | 路径必须落在 `work_dir` 内             |
| 危险命令黑名单 | `_is_dangerous()`  | 拦截 `rm -rf`、`format`、`diskpart` 等 |
| 人工确认       | `_confirm()`       | 写 / 执行前需用户确认                  |
| 只读拦截       | `_mode_block()`    | `plan` 模式拒绝写与执行                |
| 内网地址拦截   | `_blocked_host()`  | `web_fetch` 拒绝本机与内网地址         |

## 约定文件注入

工作区约定文件位于 `.shell-agent/AGENTS.md`，启动时缺失则自动创建空文件；内容为空则不注入。

- 启动时注入 system prompt，之后每轮重新读取，仅在内容变化时重新注入
- 加载逻辑集中在 `agent/context.py`，不要在别处重复实现
- 注入内容用 `<project_instructions>` 标签包裹
- 仓库根目录的 `AGENTS.md` 只用于开发本项目，不再被 shell-agent 读取；需要指定其他文件时用 `AGENT_AGENTS_FILE`

## 配置

所有环境变量只能在 `config.py` 的 `Settings` 中读取，其他模块用 `from .config import settings`。

新增配置项：`Settings` 加字段、`.env.example` 加示例、`README.md` 配置表加一行。

## 测试

- 用 `monkeypatch.setattr(settings, "xxx", value)` 覆盖配置，不改环境变量
- 权限模式用 `monkeypatch.setattr(settings, "mode", MODE_PLAN)` 覆盖，公共夹具在 `tests/conftest.py`
- 人工确认用 `monkeypatch.setattr("builtins.input", lambda *_: "y")` 模拟
- 工具返回 JSON，用 `json.loads(...)` 断言
- 文件操作用 `tmp_path`，不写仓库目录
- 不发真实网络请求，`web_fetch` 只测协议与地址拦截，模型能力查询用 `monkeypatch` 替换 `provider._get`
- 新增工具必须补：正常路径 + 异常路径 + 安全拦截

## 提交前

```bash
uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src && uv run pytest -q
```

commit 信息规范，采用 `feat: `、`docs: `、`style: ` 等进行说明。

## 新增工具清单

1. 在 `tools/` 对应领域模块加 `@tool` 函数，带类型标注和 `Args:` docstring
2. 路径经 `guard.resolve()`；写/执行类调 `guard.mode_block()` 与 `guard.confirm()`；命令类调 `guard.is_dangerous()`
3. 异常全部捕获返回 `result.err(...)`
4. 成功路径加一条 `logger.info`
5. 加入 `tools/__init__.py` 的 `ALL_TOOLS` 并导出，docstring 首行即 system prompt 与 `/tools` 的说明
6. 在 `README.md` 工具表补一行
7. 增补测试

## 新增斜杠命令清单

1. 在 `commands.py` 的 `COMMANDS` 加说明
2. 写 `_xxx(sess, arg) -> bool` 处理函数并注册到 `_HANDLERS`，返回是否继续会话
3. 在 `tests/test_commands.py` 增补测试
