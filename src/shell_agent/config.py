"""
集中配置：读取环境变量并在启动时进行校验
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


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
    # 写与执行类工具是否需要人工确认
    require_confirmation: bool = field(
        default_factory=lambda: _get_bool("AGENT_REQUIRE_CONFIRMATION", True)
    )
    # 完全权限则跳过人工确认、危险命令黑名单与工作目录沙箱
    full_access: bool = field(default_factory=lambda: _get_bool("AGENT_FULL_ACCESS", False))
    # 项目约定文件，启动时注入系统提示
    agents_file: str = field(default_factory=lambda: os.getenv("AGENT_AGENTS_FILE", "AGENTS.md"))
    # 约定文件重新注入的轮次间隔
    agents_inject_interval: int = field(
        default_factory=lambda: int(os.getenv("AGENT_AGENTS_INJECT_INTERVAL", "5"))
    )
    # 会话持久化数据库路径
    session_db: str = field(default_factory=lambda: os.getenv("AGENT_SESSION_DB", ""))
    # 每个会话保留的 checkpoint 条数，0 表示不裁剪
    session_keep: int = field(default_factory=lambda: int(os.getenv("AGENT_SESSION_KEEP", "5")))
    # 日志文件路径
    log_file: str = field(default_factory=lambda: os.getenv("AGENT_LOG_FILE", ""))

    def validate(self) -> None:
        if not self.api_key:
            raise RuntimeError("未获取 Key 请在 .env 中设置 DEEPSEEK_API_KEY 或 OPENAI_API_KEY")
        if not self.work_dir.exists():
            raise RuntimeError(f"工作目录不存在: {self.work_dir}")
        if self.agents_inject_interval < 0:
            raise RuntimeError("AGENT_AGENTS_INJECT_INTERVAL 不能为负数")
        if self.session_keep < 0:
            raise RuntimeError("AGENT_SESSION_KEEP 不能为负数")


settings = Settings()
