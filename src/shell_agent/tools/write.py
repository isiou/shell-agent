"""
写入工具：整文件写入与精确字符串替换
"""

import logging

from langchain.tools import tool

from .changes import record_change
from .guard import confirm_change, mode_block, resolve
from .result import err, ok

logger = logging.getLogger(__name__)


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
        blocked = mode_block("写入文件")
        if blocked:
            return err(blocked)
        target = resolve(path)
        if target.exists() and not overwrite:
            return err(f"文件已存在，如需覆盖请设置 overwrite=True: {target}")
        old = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        if not confirm_change("写入文件", target, old, content):
            return err("用户取消了写入操作")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        record_change(target, old, content)
        logger.info("写入文件: %s (%d 字符)", target, len(content))
        return ok(path=str(target), bytes=len(content.encode("utf-8")))
    except PermissionError as e:
        logger.warning("写入被拒绝: %s", e)
        return err(str(e))
    except Exception as e:
        logger.warning("写入失败: %s", e)
        return err(f"写入失败: {e}")


@tool
def edit_file(path: str, old_string: str, new_string: str, replace_all: bool = False) -> str:
    """
    在已有文件中做精确字符串替换，改动前会预览差异并需确认

    old_string 必须与文件内容完全一致（含缩进与空行），唯一命中才替换；
    命中多处时需补充上下文使其唯一，或显式 replace_all=True

    Args:
        path: 目标文件路径
        old_string: 被替换的原文片段
        new_string: 替换后的新片段
        replace_all: 是否替换全部命中，默认 False
    """
    try:
        blocked = mode_block("编辑文件")
        if blocked:
            return err(blocked)
        target = resolve(path)
        if not target.is_file():
            return err(f"文件不存在: {target}")
        text = target.read_text(encoding="utf-8", errors="replace")
        hits = text.count(old_string)
        if hits == 0:
            return err("未找到 old_string，请确认与文件内容完全一致（含缩进与空行）")
        if hits > 1 and not replace_all:
            return err(
                f"old_string 命中 {hits} 处，请补充上下文使其唯一，或设置 replace_all=True",
                matches=hits,
            )
        new_text = text.replace(old_string, new_string)
        if not confirm_change("编辑文件", target, text, new_text):
            return err("用户取消了编辑操作")
        target.write_text(new_text, encoding="utf-8")
        record_change(target, text, new_text)
        logger.info("编辑文件: %s (%d 处替换)", target, hits)
        return ok(path=str(target), replacements=hits, chars=len(new_text))
    except PermissionError as e:
        logger.warning("编辑被拒绝: %s", e)
        return err(str(e))
    except Exception as e:
        logger.warning("编辑失败: %s", e)
        return err(f"编辑失败: {e}")
