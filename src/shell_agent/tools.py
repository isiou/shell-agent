"""
Agent 可用的工具集：文件读写、目录浏览、搜索、命令执行
"""

import json
import logging
import platform
import re
import subprocess
import sys
from pathlib import Path

from langchain.tools import tool

from .config import settings

logger = logging.getLogger(__name__)

# 命令黑名单
_DANGEROUS_PATTERNS = [
    r"\brm\s+-rf\b",
    r"\brm\s+-fr\b",
    r"\bformat\s+[a-z]:",
    r"\bdel\s+/[sfq]\b",
    r"\brd\s+/s\b",
    r"\brmdir\s+/s\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r":\(\)\s*\{.*\};\s*:",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bdiskpart\b",
    r"\breg\s+delete\b",
    r"\bRemove-Item\b.*-Recurse.*-Force",
    r"\bClear-Disk\b",
    r"\bInitialize-Disk\b",
]


def _ok(**kwargs) -> str:
    return json.dumps({"ok": True, **kwargs}, ensure_ascii=False)


def _err(message: str, **kwargs) -> str:
    return json.dumps({"ok": False, "error": message, **kwargs}, ensure_ascii=False)


def _resolve(path: str) -> Path:
    """将用户路径解析为绝对路径，并限制在工作目录内"""
    p = Path(path)
    if not p.is_absolute():
        p = settings.work_dir / p
    p = p.resolve()
    if settings.full_access:
        return p
    try:
        p.relative_to(settings.work_dir)
    except ValueError:
        raise PermissionError(
            f"路径超出允许的工作目录范围: {settings.work_dir}"
        ) from None
    return p


def _confirm(action: str, detail: str) -> bool:
    """写或执行类操作的人工确认，提示走 stderr"""
    if settings.full_access or not settings.require_confirmation:
        return True
    print(f"\n[需要确认] {action}: {detail}", file=sys.stderr)
    try:
        answer = input("是否继续？(y/N): ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        logger.info("确认被中断，视为取消: %s", action)
        return False
    granted = answer in {"y", "yes"}
    logger.info("人工确认%s: %s", "通过" if granted else "拒绝", action)
    return granted


def _is_dangerous(command: str) -> str | None:
    if settings.full_access:
        return None
    for pattern in _DANGEROUS_PATTERNS:
        if re.search(pattern, command, flags=re.IGNORECASE):
            return pattern
    return None


# 只读工具


@tool
def list_dir(path: str = ".") -> str:
    """
    列出指定目录下的文件与子目录

    Args:
        path: 目录路径，默认为工作目录根
    """
    try:
        target = _resolve(path)
        if not target.is_dir():
            return _err(f"不是目录: {target}")
        entries = []
        for item in sorted(
            target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())
        ):
            entries.append(
                {
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None,
                }
            )
        logger.info("列目录: %s (%d 项)", target, len(entries))
        return _ok(path=str(target), count=len(entries), entries=entries)
    except PermissionError as e:
        logger.warning("列目录被拒绝: %s", e)
        return _err(str(e))
    except Exception as e:
        logger.warning("列目录失败: %s", e)
        return _err(f"列目录失败: {e}")


@tool
def read_file(path: str, max_chars: int = 12000) -> str:
    """
    读取文本文件内容（超出 max_chars 会截断）

    Args:
        path: 文件路径
        max_chars: 最多返回的字符数，默认 12000
    """
    try:
        target = _resolve(path)
        if not target.is_file():
            return _err(f"文件不存在: {target}")
        text = target.read_text(encoding="utf-8", errors="replace")
        truncated = len(text) > max_chars
        logger.info("读取文件: %s (%d 字符)", target, len(text))
        return _ok(
            path=str(target),
            truncated=truncated,
            content=text[:max_chars],
        )
    except PermissionError as e:
        logger.warning("读取文件被拒绝: %s", e)
        return _err(str(e))
    except Exception as e:
        logger.warning("读取失败: %s", e)
        return _err(f"读取失败: {e}")


@tool
def search_files(pattern: str, path: str = ".", max_results: int = 50) -> str:
    """
    在工作目录内按文件名 glob 模式搜索文件（如 *.py、**/*.md）

    Args:
        pattern: glob 模式
        path: 搜索起始目录，默认工作目录根
        max_results: 最多返回结果数，默认 50
    """
    try:
        base = _resolve(path)
        matches = []
        for p in base.rglob(pattern):
            if p.is_file():
                matches.append(str(p.relative_to(settings.work_dir)))
                if len(matches) >= max_results:
                    break
        logger.info("搜索文件: %s (%d 个)", pattern, len(matches))
        return _ok(pattern=pattern, count=len(matches), matches=matches)
    except PermissionError as e:
        logger.warning("搜索被拒绝: %s", e)
        return _err(str(e))
    except Exception as e:  # noqa: BLE001
        logger.warning("搜索失败: %s", e)
        return _err(f"搜索失败: {e}")


# 可写工具


@tool
def write_file(path: str, content: str, overwrite: bool = False) -> str:
    """
    写入文本文件，默认不覆盖已存在文件，需显式 overwrite=True

    Args:
        path: 目标文件路径
        content: 要写入的文本内容
        overwrite: 是否允许覆盖已存在文件，默认 False
    """
    try:
        target = _resolve(path)
        if target.exists() and not overwrite:
            return _err(f"文件已存在，如需覆盖请设置 overwrite=True: {target}")
        if not _confirm("写入文件", str(target)):
            return _err("用户取消了写入操作")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        logger.info("写入文件: %s (%d 字符)", target, len(content))
        return _ok(path=str(target), bytes=len(content.encode("utf-8")))
    except PermissionError as e:
        logger.warning("写入被拒绝: %s", e)
        return _err(str(e))
    except Exception as e:
        logger.warning("写入失败: %s", e)
        return _err(f"写入失败: {e}")


# 执行工具


@tool
def run_shell(command: str) -> str:
    """
    在本地终端执行一条 Shell 命令并返回标准输出、标准错误和退出码

    Windows 下使用 PowerShell，Linux/macOS 下使用 Bash，请传入非交互式、简洁明确的命令
    命令在工作目录内执行，受超时与危险命令黑名单约束

    Args:
        command: 要在终端执行的命令字符串
    """
    blocked = _is_dangerous(command)
    if blocked:
        logger.warning("拦截危险命令: %s (模式 %s)", command, blocked)
        return _err(f"命令被安全策略拦截（命中危险模式: {blocked}），已拒绝执行")

    if not _confirm("执行命令", command):
        return _err("用户取消了命令执行")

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
        return _ok(
            returncode=completed.returncode,
            stdout=completed.stdout[-settings.max_output_chars :],
            stderr=completed.stderr[-settings.max_output_chars :],
        )
    except subprocess.TimeoutExpired:
        logger.warning("命令执行超时: %s", command)
        return _err("命令执行超时，可能存在交互式输入或长时间阻塞", returncode=-1)
    except Exception as e:
        logger.warning("执行异常: %s", e)
        return _err(f"执行异常: {e}", returncode=-1)


ALL_TOOLS = [list_dir, read_file, search_files, write_file, run_shell]
