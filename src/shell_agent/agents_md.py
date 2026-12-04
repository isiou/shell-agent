"""
项目约定文件（AGENTS.md）的加载与注入
"""

import logging
from pathlib import Path

from .config import settings

logger = logging.getLogger(__name__)

TAG_OPEN = "<project_instructions>"
TAG_CLOSE = "</project_instructions>"

# 内容未变化时的简短提醒
UNCHANGED_HINT = "（项目约定未变化，请继续遵守上述 project_instructions）"


def load_agents_md() -> str:
    """读取工作目录下的约定文件，不存在或为空时返回空串"""
    name = (settings.agents_file or "").strip()
    if not name:
        return ""
    path = Path(name)
    if not path.is_absolute():
        path = settings.work_dir / path
    if not path.is_file():
        logger.debug("约定文件不存在: %s", path)
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except Exception as e:
        logger.warning("读取约定文件失败: %s", e)
        return ""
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
    """按轮次间隔决定是否重新注入约定文件"""

    def __init__(self, interval: int | None = None) -> None:
        self.interval = settings.agents_inject_interval if interval is None else interval
        self._turn = 0
        self._last_text = ""

    def should_inject(self) -> bool:
        if self._turn == 0:
            return True
        if self.interval <= 0:
            return False
        return self._turn % self.interval == 0

    def next(self) -> str:
        inject = self.should_inject()
        self._turn += 1
        if not inject:
            return ""
        text = load_agents_md()
        if not text:
            return ""
        if text == self._last_text:
            logger.debug("约定文件未变化，注入简短提醒（第 %d 轮）", self._turn)
            return UNCHANGED_HINT
        self._last_text = text
        logger.info("注入约定文件（第 %d 轮）", self._turn)
        return wrap_agents_md(text)
