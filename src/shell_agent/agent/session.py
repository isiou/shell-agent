"""
会话管理：线程 id 生成、历史会话列举、checkpoint 裁剪与 checkpointer 构建
"""

import logging
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from ..config import settings

logger = logging.getLogger(__name__)

# 每个会话保留最新 N 条 checkpoint 其余删除
PRUNE_SQL = """
delete from checkpoints
where rowid not in (
    select rowid from (
        select rowid,
               row_number() over (
                   partition by thread_id order by checkpoint_id desc
               ) as rn
        from checkpoints
    )
    where rn <= ?
)
"""

# 清理失去 checkpoint 归属的 writes
PRUNE_WRITES_SQL = """
delete from writes
where thread_id || '|' || checkpoint_id not in (
    select thread_id || '|' || checkpoint_id from checkpoints
)
"""


@dataclass
class Session:
    """当前会话状态：线程 id、轮次与 token 用量"""

    thread_id: str
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def config(self) -> dict[str, Any]:
        """LangGraph 运行配置"""
        return {"configurable": {"thread_id": self.thread_id}}

    def track_usage(self, message: Any) -> None:
        """用模型消息的用量更新上下文占用"""
        usage = getattr(message, "usage_metadata", None)
        if not usage:
            return
        self.input_tokens = usage.get("input_tokens", 0)
        self.output_tokens += usage.get("output_tokens", 0)

    def context_text(self) -> str:
        """上下文占用文案"""
        ratio = min(self.input_tokens / settings.context_window, 1.0)
        return f"{self.input_tokens} / {settings.context_window} ({ratio:.0%})"

    def context_left(self) -> int:
        """上下文剩余百分比"""
        used = min(self.input_tokens / settings.context_window, 1.0)
        return round((1 - used) * 100)

    def reset(self, thread_id: str) -> None:
        """切换到指定线程并清零用量"""
        self.thread_id = thread_id
        self.turns = 0
        self.input_tokens = 0
        self.output_tokens = 0


def db_path() -> Path | None:
    """会话库路径，未配置时返回 None"""
    raw = (settings.session_db or "").strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else settings.work_dir / path


def new_thread_id() -> str:
    """生成新的会话线程 id"""
    return f"session-{uuid.uuid4().hex[:12]}"


def list_threads() -> list[tuple[str, int]]:
    """列出持久化会话，按最近更新排序，返回 (thread_id, checkpoint 数)"""
    path = db_path()
    if not path or not path.exists():
        return []
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(
            "select thread_id, count(*) from checkpoints"
            " group by thread_id order by max(checkpoint_id) desc"
        ).fetchall()
    except sqlite3.OperationalError as e:
        logger.warning("读取会话列表失败: %s", e)
        return []
    finally:
        conn.close()
    return rows


def latest_thread() -> str | None:
    """最近一次会话的线程 id"""
    threads = list_threads()
    return threads[0][0] if threads else None


def prune_sessions() -> None:
    """裁剪会话库，每个 thread 只保留最新 session_keep 条 checkpoint"""
    path = db_path()
    if not path or settings.session_keep <= 0 or not path.exists():
        return
    conn = sqlite3.connect(path)
    tables = {row[0] for row in conn.execute("select name from sqlite_master where type = 'table'")}
    if not {"checkpoints", "writes"} <= tables:
        conn.close()
        return
    before = conn.execute("select count(*) from checkpoints").fetchone()[0]
    conn.execute(PRUNE_SQL, (settings.session_keep,))
    conn.execute(PRUNE_WRITES_SQL)
    conn.commit()
    after = conn.execute("select count(*) from checkpoints").fetchone()[0]
    conn.execute("vacuum")
    conn.close()
    if before != after:
        logger.info("裁剪会话库: %d -> %d 条 checkpoint", before, after)


async def build_checkpointer() -> Any:
    """构建 checkpointer，配置了会话库则用 SQLite 持久化"""
    path = db_path()
    if path:
        conn: aiosqlite.Connection | None = None
        try:
            prune_sessions()
            conn = await aiosqlite.connect(str(path))
            saver = AsyncSqliteSaver(conn)
            await saver.setup()
            logger.info("已启用 SQLite checkpointer: %s", path)
            return saver
        except Exception as e:
            if conn is not None:
                await conn.close()
            logger.warning("初始化 SQLite checkpointer 失败，退回内存: %s", e)
    from langgraph.checkpoint.memory import InMemorySaver

    return InMemorySaver()


async def close_checkpointer(saver: Any) -> None:
    """关闭 checkpointer 持有的数据库连接"""
    if isinstance(saver, AsyncSqliteSaver):
        await saver.conn.close()
