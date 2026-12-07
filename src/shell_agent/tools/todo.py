"""
任务工具：维护多步任务清单
"""

import logging

from langchain.tools import tool

from ..ui import render
from ..ui.render import STATUS_COMPLETED, STATUS_IN_PROGRESS, STATUS_PENDING, STATUSES
from .result import err, ok

logger = logging.getLogger(__name__)

# 当前任务清单
_todos: list[dict[str, str]] = []


@tool
def todo_write(tasks: list[dict[str, str]]) -> str:
    """
    更新任务清单，用于多步任务的进度跟踪，调用后立即展示清单

    每项需含 content 与 status，status 取值 pending / in_progress / completed，
    同一时刻最多一项为 in_progress

    Args:
        tasks: 任务列表，每项形如 {"content": "任务描述", "status": "pending"}
    """
    try:
        active = 0
        for task in tasks:
            status = task.get("status", STATUS_PENDING)
            if status not in STATUSES:
                return err(f"非法状态 {status}，仅支持 {' / '.join(STATUSES)}")
            if not task.get("content", "").strip():
                return err("任务描述不能为空")
            if status == STATUS_IN_PROGRESS:
                active += 1
        if active > 1:
            return err(f"同时只能有一项 in_progress，当前 {active} 项")
        _todos.clear()
        for task in tasks:
            _todos.append(
                {"content": task["content"], "status": task.get("status", STATUS_PENDING)}
            )
        render.print_todos(_todos)
        logger.info("更新任务清单: %d 项", len(_todos))
        return ok(
            count=len(_todos),
            pending=sum(1 for task in _todos if task["status"] == STATUS_PENDING),
            in_progress=active,
            completed=sum(1 for task in _todos if task["status"] == STATUS_COMPLETED),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("更新任务清单失败: %s", e)
        return err(f"更新任务清单失败: {e}")
