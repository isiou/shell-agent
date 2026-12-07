"""
只读文件工具：目录浏览、文件读取与文件名 / 内容搜索
"""

import logging
import re

from langchain.tools import tool

from .guard import display, is_skipped, resolve
from .result import err, ok

logger = logging.getLogger(__name__)

# 单个文件参与内容搜索的大小上限
MAX_GREP_FILE_BYTES = 1_000_000
# 单条命中内容的长度上限
MAX_GREP_LINE = 200


@tool
def list_dir(path: str = ".") -> str:
    """
    列出指定目录下的文件与子目录

    Args:
        path: 目录路径，默认为工作目录根
    """
    try:
        target = resolve(path)
        if not target.is_dir():
            return err(f"不是目录: {target}")
        entries = []
        for item in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            entries.append(
                {
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None,
                }
            )
        logger.info("列目录: %s (%d 项)", target, len(entries))
        return ok(path=str(target), count=len(entries), entries=entries)
    except PermissionError as e:
        logger.warning("列目录被拒绝: %s", e)
        return err(str(e))
    except Exception as e:
        logger.warning("列目录失败: %s", e)
        return err(f"列目录失败: {e}")


@tool
def read_file(path: str, max_chars: int = 12000) -> str:
    """
    读取文本文件内容（超出 max_chars 会截断）

    Args:
        path: 文件路径
        max_chars: 最多返回的字符数，默认 12000
    """
    try:
        target = resolve(path)
        if not target.is_file():
            return err(f"文件不存在: {target}")
        text = target.read_text(encoding="utf-8", errors="replace")
        truncated = len(text) > max_chars
        logger.info("读取文件: %s (%d 字符)", target, len(text))
        return ok(
            path=str(target),
            chars=len(text),
            truncated=truncated,
            content=text[:max_chars],
        )
    except PermissionError as e:
        logger.warning("读取文件被拒绝: %s", e)
        return err(str(e))
    except Exception as e:
        logger.warning("读取失败: %s", e)
        return err(f"读取失败: {e}")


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
        base = resolve(path)
        matches = []
        for p in sorted(base.rglob(pattern)):
            if not p.is_file() or is_skipped(p):
                continue
            matches.append(display(p))
            if len(matches) >= max_results:
                break
        logger.info("搜索文件: %s (%d 个)", pattern, len(matches))
        return ok(pattern=pattern, count=len(matches), matches=matches)
    except PermissionError as e:
        logger.warning("搜索被拒绝: %s", e)
        return err(str(e))
    except Exception as e:  # noqa: BLE001
        logger.warning("搜索失败: %s", e)
        return err(f"搜索失败: {e}")


@tool
def grep_files(
    pattern: str,
    path: str = ".",
    glob: str = "*",
    max_results: int = 50,
    ignore_case: bool = False,
) -> str:
    """
    在工作目录内按正则搜索文件内容，返回命中位置与该行文本

    Args:
        pattern: 正则表达式
        path: 搜索起始目录，默认工作目录根
        glob: 文件名过滤模式，默认 *（如 *.py、*.md）
        max_results: 最多返回命中条数，默认 50
        ignore_case: 是否忽略大小写，默认 False
    """
    try:
        base = resolve(path)
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        matches: list[dict[str, object]] = []
        for file in sorted(base.rglob(glob)):
            if len(matches) >= max_results:
                break
            if not file.is_file() or is_skipped(file):
                continue
            if file.stat().st_size > MAX_GREP_FILE_BYTES:
                continue
            lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
            for lineno, line in enumerate(lines, start=1):
                if not regex.search(line):
                    continue
                matches.append(
                    {"file": display(file), "line": lineno, "text": line.strip()[:MAX_GREP_LINE]}
                )
                if len(matches) >= max_results:
                    break
        logger.info("搜索内容: %s (%d 处)", pattern, len(matches))
        return ok(pattern=pattern, hits=len(matches), matches=matches)
    except re.error as e:
        logger.warning("正则表达式无效: %s", e)
        return err(f"正则表达式无效: {e}")
    except PermissionError as e:
        logger.warning("搜索内容被拒绝: %s", e)
        return err(str(e))
    except Exception as e:  # noqa: BLE001
        logger.warning("搜索内容失败: %s", e)
        return err(f"搜索内容失败: {e}")
