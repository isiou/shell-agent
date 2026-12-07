"""会话测试：checkpoint 裁剪、历史会话列举与 checkpointer 构建"""

import asyncio
import sqlite3

from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from shell_agent.agent import session
from shell_agent.config import settings


def _make_session_db(path, rows):
    """构造最小会话库，rows 为 (thread_id, checkpoint_id) 序列"""
    conn = sqlite3.connect(path)
    conn.execute("create table checkpoints (thread_id text, checkpoint_id text, checkpoint blob)")
    conn.execute("create table writes (thread_id text, checkpoint_id text, value blob)")
    conn.executemany("insert into checkpoints values (?, ?, ?)", [(t, c, b"x") for t, c in rows])
    conn.executemany("insert into writes values (?, ?, ?)", [(t, c, b"y") for t, c in rows])
    conn.commit()
    conn.close()


def _count(path, table):
    conn = sqlite3.connect(path)
    total = conn.execute(f"select count(*) from {table}").fetchone()[0]
    conn.close()
    return total


def _tables(path):
    conn = sqlite3.connect(path)
    names = {row[0] for row in conn.execute("select name from sqlite_master where type = 'table'")}
    conn.close()
    return names


def test_prune_sessions_keeps_latest(tmp_path, monkeypatch):
    db = tmp_path / "s.sqlite"
    _make_session_db(db, [("t1", "a"), ("t1", "b"), ("t1", "c"), ("t2", "d"), ("t2", "e")])
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 2)

    session.prune_sessions()

    assert _count(db, "checkpoints") == 4
    assert _count(db, "writes") == 4
    conn = sqlite3.connect(db)
    kept = {row[0] for row in conn.execute("select checkpoint_id from checkpoints")}
    conn.close()
    assert kept == {"b", "c", "d", "e"}


def test_prune_sessions_skips_when_disabled(tmp_path, monkeypatch):
    db = tmp_path / "s.sqlite"
    _make_session_db(db, [("t1", "a"), ("t1", "b")])
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 0)

    session.prune_sessions()

    assert _count(db, "checkpoints") == 2


def test_prune_sessions_skips_without_db(monkeypatch):
    monkeypatch.setattr(settings, "session_db", "")
    monkeypatch.setattr(settings, "session_keep", 1)

    session.prune_sessions()


def test_prune_sessions_skips_missing_file(tmp_path, monkeypatch):
    """会话库尚未创建时不留下空库文件"""
    db = tmp_path / "missing.sqlite"
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 5)

    session.prune_sessions()

    assert not db.exists()


def test_prune_sessions_skips_missing_tables(tmp_path, monkeypatch):
    db = tmp_path / "s.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("create table unrelated (id integer)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 5)

    session.prune_sessions()

    assert _tables(db) == {"unrelated"}


def test_build_checkpointer_uses_sqlite_on_fresh_db(tmp_path, monkeypatch):
    """首次运行启用 SQLite 持久化"""
    db = tmp_path / "fresh.sqlite"
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 5)

    async def _build():
        saver = await session.build_checkpointer()
        await session.close_checkpointer(saver)
        return saver

    saver = asyncio.run(_build())

    assert isinstance(saver, AsyncSqliteSaver)


def test_build_checkpointer_supports_async_methods(tmp_path, monkeypatch):
    """异步 astream 路径"""
    db = tmp_path / "async.sqlite"
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 5)

    async def _roundtrip():
        saver = await session.build_checkpointer()
        try:
            return await saver.aget_tuple({"configurable": {"thread_id": "t1"}})
        finally:
            await session.close_checkpointer(saver)

    assert asyncio.run(_roundtrip()) is None


def test_build_checkpointer_falls_back_to_memory(monkeypatch):
    """未配置会话库时退回内存 checkpointer"""
    monkeypatch.setattr(settings, "session_db", "")

    saver = asyncio.run(session.build_checkpointer())

    assert not isinstance(saver, AsyncSqliteSaver)


def test_list_threads(tmp_path, monkeypatch):
    db = tmp_path / "s.sqlite"
    _make_session_db(db, [("t1", "a"), ("t1", "b"), ("t2", "c")])
    monkeypatch.setattr(settings, "session_db", str(db))

    assert session.list_threads() == [("t2", 1), ("t1", 2)]
    assert session.latest_thread() == "t2"


def test_list_threads_without_db(monkeypatch):
    monkeypatch.setattr(settings, "session_db", "")

    assert session.list_threads() == []
    assert session.latest_thread() is None


def test_db_path_resolves_against_work_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "session_db", "./sessions.sqlite")

    assert session.db_path() == tmp_path / "sessions.sqlite"


def test_new_thread_id_is_unique():
    assert session.new_thread_id() != session.new_thread_id()


def test_session_tracks_usage(monkeypatch):
    monkeypatch.setattr(settings, "context_window", 128000)
    sess = session.Session("t1")
    sess.track_usage(
        AIMessage(
            content="好",
            usage_metadata={
                "input_tokens": 64000,
                "output_tokens": 10,
                "total_tokens": 64010,
            },
        )
    )

    assert sess.config() == {"configurable": {"thread_id": "t1"}}
    assert sess.context_text() == "64000 / 128000 (50%)"


def test_session_reset_clears_usage():
    sess = session.Session("t1")
    sess.input_tokens = 100
    sess.output_tokens = 20

    sess.reset("t2")

    assert sess.thread_id == "t2"
    assert sess.input_tokens == 0
    assert sess.output_tokens == 0
