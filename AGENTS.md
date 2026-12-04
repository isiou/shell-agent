# AGENTS.md

面向 AI 编码代理与贡献者的工程约定。任何与本文件冲突的临时指令，以本文件为准。

## 项目

LangChain + DeepSeek 的本地多轮 Agent，模型调用工具完成文件浏览、读写、搜索与命令执行。

- Python >= 3.12，包管理用 `uv`
- `src/` layout，包名 `shell_agent`
- 质量门禁：`ruff` + `mypy` + `pytest` + `CI`

```
src/shell_agent/
├── config.py         # 配置读取与校验（读 os.getenv）
├── logging_setup.py  # 日志初始化（仅文件输出）
├── tools.py          # 工具集 + 安全护栏（定义 @tool）
├── main.py           # Agent 构建 + CLI 循环
└── __init__.py       # 对外导出
```

## 红线

1. **禁止**提交 `.env` 或硬编码密钥
2. **禁止**在控制台打印日志（日志只写文件）
3. **禁止**绕过 `_resolve()` 直接访问文件路径
4. **禁止**在 `tools.py` 或 `tools` 模块之外定义工具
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
- 业务输出走 stdout，错误与确认提示走 stderr

## 安全

三层护栏，全部受 `settings.full_access` 统一控制：

| 护栏           | 位置              | 作用                                   |
| -------------- | ----------------- | -------------------------------------- |
| 路径沙箱       | `_resolve()`      | 路径必须落在 `work_dir` 内             |
| 危险命令黑名单 | `_is_dangerous()` | 拦截 `rm -rf`、`format`、`diskpart` 等 |
| 人工确认       | `_confirm()`      | 写 / 执行前需用户确认                  |

## 约定文件注入

`AGENTS.md` 在启动时注入 system prompt，之后每 `AGENT_AGENTS_INJECT_INTERVAL` 轮重新注入一次（内容未变则注入简短提醒）。

- 加载逻辑集中在 `agents_md.py`，不要在别处重复实现
- 注入内容用 `<project_instructions>` 标签包裹
- `interval=0` 表示仅启动时注入一次

## 配置

所有环境变量只能在 `config.py` 的 `Settings` 中读取，其他模块用 `from .config import settings`。

新增配置项：`Settings` 加字段、`.env.example` 加示例、`README.md` 配置表加一行。

## 测试

- 用 `monkeypatch.setattr(settings, "xxx", value)` 覆盖配置，不改环境变量
- 工具返回 JSON，用 `json.loads(...)` 断言
- 文件操作用 `tmp_path`，不写仓库目录
- 新增工具必须补：正常路径 + 异常路径 + 安全拦截

## 提交前

```bash
uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src && uv run pytest -q
```

commit 信息规范，采用 `feat: `、`docs: `、`style: ` 等进行说明。

## 新增工具清单

1. 在 `tools.py` 对应分组下加 `@tool` 函数，带类型标注和 `Args:` docstring
2. 路径经 `_resolve()`；写/执行类调 `_confirm()`；命令类调 `_is_dangerous()`
3. 异常全部捕获返回 `_err(...)`
4. 成功路径加一条 `logger.info`
5. 加入 `ALL_TOOLS`
6. 在 `main.py` 的 `system_prompt` 补说明
7. 在 `README.md` 工具表补一行
8. 增补测试
