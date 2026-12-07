"""
本轮文件改动记录：同一文件多次修改只保留首尾内容
"""

from pathlib import Path

from ..ui.render import FileChange
from .guard import display

# 本轮尚未展示的文件改动，按展示路径去重
_changes: dict[str, FileChange] = {}


def record_change(target: Path, old: str, new: str) -> None:
    """记录文件改动"""
    key = display(target)
    change = _changes.get(key)
    if change:
        _changes[key] = FileChange(key, change.old, new)
    else:
        _changes[key] = FileChange(key, old, new)


def take_changes() -> list[FileChange]:
    """取走本轮记录的文件改动"""
    changes = list(_changes.values())
    _changes.clear()
    return changes
