"""
工作区约定文件（.shell-agent/AGENTS.md）的创建、加载与注入
"""

import logging
from pathlib import Path

from ..config import settings

logger = logging.getLogger(__name__)

TAG_OPEN = "<project_instructions>"
TAG_CLOSE = "</project_instructions>"

# 工作区约定目录与文件名
CONTEXT_DIR = ".shell-agent"
CONTEXT_FILE = "AGENTS.md"


def context_path() -> Path:
    """约定文件路径：显式配置优先，否则取工作目录下的 .shell-agent/AGENTS.md"""
    raw = (settings.agents_file or "").strip()
    if not raw:
        return settings.work_dir / CONTEXT_DIR / CONTEXT_FILE
    path = Path(raw)
    return path if path.is_absolute() else settings.work_dir / path


def ensure_context_file() -> Path:
    """确保约定文件存在，缺失时创建空文件"""
    path = context_path()
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    logger.info("创建约定文件: %s", path)
    return path


def load_agents_md() -> str:
    """读取约定文件内容，不存在或为空时返回空串"""
    path = context_path()
    if not path.is_file():
        logger.debug("约定文件不存在: %s", path)
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        logger.debug("约定文件为空: %s", path)
        return ""
    logger.info("加载约定文件: %s (%d 字符)", path, len(text))
    return text


def wrap_agents_md(text: str) -> str:
    """将约定内容包裹为系统提示片段"""
    if not text:
        return ""
    return f"{TAG_OPEN}\n{text}\n{TAG_CLOSE}"


class AgentsInjector:
    """每轮检查约定文件，仅在内容变化时重新注入"""

    def __init__(self, initial: str = "") -> None:
        self._last_text = initial

    def next(self) -> str:
        """返回本轮需注入的约定内容，未变化或为空时返回空串"""
        text = load_agents_md()
        if not text or text == self._last_text:
            return ""
        self._last_text = text
        logger.info("重新注入约定文件 (%d 字符)", len(text))
        return wrap_agents_md(text)
