"""
集中配置：读取环境变量并在启动时进行校验
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# 权限模式
MODE_DEFAULT = "default"
MODE_AUTO_EDIT = "auto-edit"
MODE_PLAN = "plan"
MODE_YOLO = "yolo"
MODES = (MODE_DEFAULT, MODE_AUTO_EDIT, MODE_PLAN, MODE_YOLO)

# 思考等级
THINKING_OFF = "off"
THINKING_LOW = "low"
THINKING_MEDIUM = "medium"
THINKING_HIGH = "high"
THINKING_LEVELS = (THINKING_OFF, THINKING_LOW, THINKING_MEDIUM, THINKING_HIGH)

# 思考参数：auto 表示向提供商查询
THINKING_PARAM_AUTO = "auto"
THINKING_PARAM_EFFORT = "reasoning_effort"
THINKING_PARAM_THINKING = "thinking"
THINKING_PARAMS = (THINKING_PARAM_AUTO, THINKING_PARAM_EFFORT, THINKING_PARAM_THINKING)


@dataclass
class Settings:
    """运行期配置"""

    model_name: str = field(default_factory=lambda: os.getenv("MODEL_NAME", "deepseek-chat"))
    api_key: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    )
    base_url: str = field(
        default_factory=lambda: (
            os.getenv("DEEPSEEK_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or "https://api.deepseek.com"
        )
    )
    # 命令执行的工作目录约束
    work_dir: Path = field(
        default_factory=lambda: Path(os.getenv("AGENT_WORK_DIR", os.getcwd())).resolve()
    )
    # 单条命令超时
    shell_timeout: int = field(default_factory=lambda: int(os.getenv("AGENT_SHELL_TIMEOUT", "20")))
    # 工具输出最大字符数
    max_output_chars: int = field(
        default_factory=lambda: int(os.getenv("AGENT_MAX_OUTPUT_CHARS", "12000"))
    )
    # 网页抓取超时
    http_timeout: int = field(default_factory=lambda: int(os.getenv("AGENT_HTTP_TIMEOUT", "15")))
    # 模型上下文窗口，0 表示向提供商查询
    context_window: int = field(default_factory=lambda: int(os.getenv("AGENT_CONTEXT_WINDOW", "0")))
    # 思考等级，off 表示不启用
    thinking_level: str = field(
        default_factory=lambda: os.getenv("AGENT_THINKING_LEVEL", THINKING_OFF)
    )
    # 思考参数，auto 表示向提供商查询
    thinking_param: str = field(
        default_factory=lambda: os.getenv("AGENT_THINKING_PARAM", THINKING_PARAM_AUTO)
    )
    # 权限模式：default 全部确认 / auto-edit 写入免确认 / plan 只读 / yolo 全放开
    mode: str = field(default_factory=lambda: os.getenv("AGENT_MODE", MODE_DEFAULT))
    # 工作区约定文件，留空则取 .shell-agent/AGENTS.md
    agents_file: str = field(default_factory=lambda: os.getenv("AGENT_AGENTS_FILE", ""))
    # 扩展配置文件，承载 MCP、钩子与插件
    config_file: str = field(default_factory=lambda: os.getenv("AGENT_CONFIG_FILE", ""))
    # 会话持久化数据库路径
    session_db: str = field(default_factory=lambda: os.getenv("AGENT_SESSION_DB", ""))
    # 每个会话保留的 checkpoint 条数，0 表示不裁剪
    session_keep: int = field(default_factory=lambda: int(os.getenv("AGENT_SESSION_KEEP", "5")))
    # 日志文件路径
    log_file: str = field(default_factory=lambda: os.getenv("AGENT_LOG_FILE", ""))

    @property
    def full_access(self) -> bool:
        """yolo 模式下跳过人工确认、危险命令黑名单与工作目录沙箱"""
        return self.mode == MODE_YOLO

    @property
    def read_only(self) -> bool:
        """plan 模式下拒绝一切写与执行"""
        return self.mode == MODE_PLAN

    def validate(self) -> None:
        if not self.api_key:
            raise RuntimeError("未获取 Key 请在 .env 中设置 DEEPSEEK_API_KEY 或 OPENAI_API_KEY")
        if not self.work_dir.exists():
            raise RuntimeError(f"工作目录不存在: {self.work_dir}")
        if self.mode not in MODES:
            raise RuntimeError(f"AGENT_MODE 只能是 {' / '.join(MODES)}: {self.mode}")
        if self.shell_timeout <= 0:
            raise RuntimeError("AGENT_SHELL_TIMEOUT 必须为正数")
        if self.http_timeout <= 0:
            raise RuntimeError("AGENT_HTTP_TIMEOUT 必须为正数")
        if self.context_window < 0:
            raise RuntimeError("AGENT_CONTEXT_WINDOW 不能为负数")
        if self.thinking_level not in THINKING_LEVELS:
            raise RuntimeError(f"AGENT_THINKING_LEVEL 只能是 {' / '.join(THINKING_LEVELS)}")
        if self.thinking_param not in THINKING_PARAMS:
            raise RuntimeError(f"AGENT_THINKING_PARAM 只能是 {' / '.join(THINKING_PARAMS)}")
        if self.session_keep < 0:
            raise RuntimeError("AGENT_SESSION_KEEP 不能为负数")


settings = Settings()
