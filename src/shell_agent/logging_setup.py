"""
统一日志配置：日志只写文件，控制台不打印
"""

import logging
import logging.handlers
import sys
from pathlib import Path

from .config import settings

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# 需要降噪的第三方 logger
NOISY_LOGGERS = ("httpx", "httpcore", "openai", "urllib3", "asyncio")

_configured = False


def _resolve_log_path() -> Path:
    """解析日志文件路径，未配置时落到工作目录下的 logs/shell_agent.log"""
    raw = (settings.log_file or "").strip()
    path = Path(raw) if raw else settings.work_dir / "logs" / "shell_agent.log"
    if not path.is_absolute():
        path = settings.work_dir / path
    return path


def setup_logging(level: int = logging.INFO) -> Path:
    """
    初始化全局日志，仅输出到文件，返回日志文件路径
    """
    global _configured

    log_path = _resolve_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    if _configured:
        return log_path

    root = logging.getLogger()
    root.setLevel(level)

    # 清理可能存在的控制台 handler
    for handler in list(root.handlers):
        if isinstance(handler, logging.StreamHandler) and not isinstance(
            handler, logging.FileHandler
        ):
            root.removeHandler(handler)

    file_handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    root.addHandler(file_handler)

    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    # 未捕获异常也写入日志
    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logging.getLogger("shell_agent").critical(
            "未捕获异常", exc_info=(exc_type, exc_value, exc_tb)
        )

    sys.excepthook = _excepthook

    _configured = True
    logging.getLogger(__name__).info("日志已初始化: %s", log_path)
    return log_path


def get_logger(name: str) -> logging.Logger:
    """获取 logger，确保日志系统已初始化"""
    if not _configured:
        setup_logging()
    return logging.getLogger(name)
