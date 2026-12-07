"""
执行工具：在本地终端运行 Shell 命令
"""

import logging
import platform
import subprocess

from langchain.tools import tool

from ..config import settings
from .guard import KIND_EXEC, confirm, is_dangerous, mode_block
from .result import err, ok

logger = logging.getLogger(__name__)


@tool
def run_shell(command: str) -> str:
    """
    在本地终端执行一条 Shell 命令并返回标准输出、标准错误和退出码

    Windows 下使用 PowerShell，Linux/macOS 下使用 Bash，请传入非交互式、简洁明确的命令
    命令在工作目录内执行，受超时与危险命令黑名单约束

    Args:
        command: 要在终端执行的命令字符串
    """
    blocked = mode_block("命令执行")
    if blocked:
        return err(blocked)

    dangerous = is_dangerous(command)
    if dangerous:
        logger.warning("拦截危险命令: %s (模式 %s)", command, dangerous)
        return err(f"命令被安全策略拦截（命中危险模式: {dangerous}），已拒绝执行")

    if not confirm("执行命令", command, KIND_EXEC):
        return err("用户取消了命令执行")

    system = platform.system().lower()
    if system == "windows":
        shell_cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        shell_cmd = ["bash", "-c", command]

    logger.info("执行命令: %s", command)
    try:
        completed = subprocess.run(
            shell_cmd,
            capture_output=True,
            text=True,
            timeout=settings.shell_timeout,
            encoding="utf-8",
            errors="replace",
            cwd=str(settings.work_dir),
        )
        logger.info("命令结束: returncode=%d", completed.returncode)
        return ok(
            returncode=completed.returncode,
            stdout=completed.stdout[-settings.max_output_chars :],
            stderr=completed.stderr[-settings.max_output_chars :],
        )
    except subprocess.TimeoutExpired:
        logger.warning("命令执行超时: %s", command)
        return err("命令执行超时，可能存在交互式输入或长时间阻塞", returncode=-1)
    except Exception as e:
        logger.warning("执行异常: %s", e)
        return err(f"执行异常: {e}", returncode=-1)
