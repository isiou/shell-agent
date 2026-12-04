"""冒烟测试：验证包可导入、工具行为、危险命令拦截、路径约束、约定文件注入"""

import json
import sqlite3

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from shell_agent import __version__
from shell_agent.agents_md import (
    UNCHANGED_HINT,
    AgentsInjector,
    load_agents_md,
    wrap_agents_md,
)
from shell_agent.config import settings
from shell_agent.main import _prune_sessions, _result_summary, _stream_agent
from shell_agent.tools import _is_dangerous, list_dir, read_file, run_shell, write_file


@pytest.fixture(autouse=True)
def _safe_defaults(monkeypatch):
    """隔离外部环境变量，保证测试不受 .env 或 shell 残留影响"""
    monkeypatch.setattr(settings, "full_access", False)
    monkeypatch.setattr(settings, "require_confirmation", True)


def test_version():
    assert __version__ == "0.1.0"


def test_dangerous_detection():
    assert _is_dangerous("rm -rf /") is not None
    assert _is_dangerous("format c:") is not None
    assert _is_dangerous("echo hello") is None


def test_run_shell_blocks_dangerous():
    result = json.loads(run_shell.invoke({"command": "rm -rf /"}))
    assert result["ok"] is False
    assert "拦截" in result["error"]


def test_run_shell_safe_command(monkeypatch):
    monkeypatch.setattr(settings, "require_confirmation", False)
    result = json.loads(run_shell.invoke({"command": "echo hello"}))
    assert result["ok"] is True
    assert "hello" in result["stdout"]


def test_list_dir():
    result = json.loads(list_dir.invoke({"path": "."}))
    assert result["ok"] is True
    assert result["count"] >= 1


def test_write_and_read_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "require_confirmation", False)
    w = json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))
    assert w["ok"] is True
    r = json.loads(read_file.invoke({"path": "a.txt"}))
    assert r["ok"] is True
    assert r["content"] == "hi"
    assert r["chars"] == 2


def test_path_escape_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    result = json.loads(read_file.invoke({"path": "../../etc/passwd"}))
    assert result["ok"] is False


# 约定文件注入


def test_load_agents_md(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "AGENTS.md")
    (tmp_path / "AGENTS.md").write_text("规则一", encoding="utf-8")
    assert load_agents_md() == "规则一"


def test_load_agents_md_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "AGENTS.md")
    assert load_agents_md() == ""


def test_wrap_agents_md():
    assert wrap_agents_md("") == ""
    wrapped = wrap_agents_md("规则")
    assert "<project_instructions>" in wrapped
    assert "规则" in wrapped


def test_injector_first_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "AGENTS.md")
    (tmp_path / "AGENTS.md").write_text("规则", encoding="utf-8")
    injector = AgentsInjector(interval=5)
    assert "规则" in injector.next()


def test_injector_interval(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "AGENTS.md")
    (tmp_path / "AGENTS.md").write_text("规则", encoding="utf-8")
    injector = AgentsInjector(interval=2)
    assert "规则" in injector.next()
    assert injector.next() == ""
    assert injector.next() == UNCHANGED_HINT


def test_injector_interval_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "AGENTS.md")
    (tmp_path / "AGENTS.md").write_text("规则", encoding="utf-8")
    injector = AgentsInjector(interval=0)
    assert injector.next() != ""
    assert injector.next() == ""
    assert injector.next() == ""


def test_injector_reinjects_on_change(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "AGENTS.md")
    path = tmp_path / "AGENTS.md"
    path.write_text("规则一", encoding="utf-8")
    injector = AgentsInjector(interval=1)
    assert "规则一" in injector.next()
    path.write_text("规则二", encoding="utf-8")
    assert "规则二" in injector.next()


# 会话库裁剪
def _make_session_db(path, rows):
    """构造最小会话库，rows 为 (thread_id, checkpoint_id) 序列"""
    conn = sqlite3.connect(path)
    conn.execute("create table checkpoints (thread_id text, checkpoint_id text, checkpoint blob)")
    conn.execute("create table writes (thread_id text, checkpoint_id text, value blob)")
    conn.executemany(
        "insert into checkpoints values (?, ?, ?)",
        [(t, c, b"x") for t, c in rows],
    )
    conn.executemany(
        "insert into writes values (?, ?, ?)",
        [(t, c, b"y") for t, c in rows],
    )
    conn.commit()
    conn.close()


def _count(path, table):
    conn = sqlite3.connect(path)
    total = conn.execute(f"select count(*) from {table}").fetchone()[0]
    conn.close()
    return total


def test_prune_sessions_keeps_latest(tmp_path, monkeypatch):
    db = tmp_path / "s.sqlite"
    _make_session_db(
        db,
        [("t1", "a"), ("t1", "b"), ("t1", "c"), ("t2", "d"), ("t2", "e")],
    )
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 2)

    _prune_sessions()

    assert _count(db, "checkpoints") == 4
    assert _count(db, "writes") == 4
    conn = sqlite3.connect(db)
    kept = {r[0] for r in conn.execute("select checkpoint_id from checkpoints")}
    conn.close()
    assert kept == {"b", "c", "d", "e"}


def test_prune_sessions_skips_when_disabled(tmp_path, monkeypatch):
    db = tmp_path / "s.sqlite"
    _make_session_db(db, [("t1", "a"), ("t1", "b")])
    monkeypatch.setattr(settings, "session_db", str(db))
    monkeypatch.setattr(settings, "session_keep", 0)

    _prune_sessions()

    assert _count(db, "checkpoints") == 2


def test_prune_sessions_skips_without_db(monkeypatch):
    monkeypatch.setattr(settings, "session_db", "")
    monkeypatch.setattr(settings, "session_keep", 1)
    _prune_sessions()


# 工具结果摘要
def test_result_summary():
    assert _result_summary(ToolMessage(content='{"ok": true, "count": 2}', tool_call_id="t")) == (
        "2 项",
        False,
    )
    assert _result_summary(ToolMessage(content='{"ok": true, "chars": 120}', tool_call_id="t")) == (
        "120 字符",
        False,
    )
    assert _result_summary(ToolMessage(content='{"ok": true}', tool_call_id="t")) == (
        "完成",
        False,
    )
    assert _result_summary(
        ToolMessage(content='{"ok": false, "error": "拒绝"}', tool_call_id="t")
    ) == ("失败 · 拒绝", True)


# 流式展示
def test_stream_agent_shows_tools_and_answer(capsys):
    class FakeAgent:
        def stream(self, payload, config, stream_mode):
            assert stream_mode == ["messages", "updates"]
            return iter(
                [
                    (
                        "updates",
                        {
                            "model": {
                                "messages": [
                                    AIMessage(
                                        content="",
                                        tool_calls=[
                                            {
                                                "name": "read_file",
                                                "args": {"path": "a.txt"},
                                                "id": "t1",
                                            }
                                        ],
                                    )
                                ]
                            }
                        },
                    ),
                    (
                        "updates",
                        {
                            "tools": {
                                "messages": [
                                    ToolMessage(
                                        content='{"ok": true, "chars": 1}',
                                        tool_call_id="t1",
                                        name="read_file",
                                    )
                                ]
                            }
                        },
                    ),
                    (
                        "messages",
                        (AIMessageChunk(content="你"), {"langgraph_node": "model"}),
                    ),
                    (
                        "messages",
                        (AIMessageChunk(content="好"), {"langgraph_node": "model"}),
                    ),
                    (
                        "updates",
                        {"model": {"messages": [AIMessage(content="你好")]}},
                    ),
                ]
            )

    answer = _stream_agent(FakeAgent(), {"messages": []}, {})
    out = capsys.readouterr().out
    assert answer == "你好"
    assert "● read_file" in out
    assert "a.txt" not in out
    assert "⎿ 1 字符" in out
    assert out.index("● read_file") < out.index("● 你好")


def test_stream_agent_pairs_results_by_call_id(capsys):
    """并行工具调用的结果乱序返回时，仍按调用顺序输出"""

    class FakeAgent:
        def stream(self, payload, config, stream_mode):
            return iter(
                [
                    (
                        "updates",
                        {
                            "model": {
                                "messages": [
                                    AIMessage(
                                        content="",
                                        tool_calls=[
                                            {
                                                "name": "list_dir",
                                                "args": {},
                                                "id": "c0",
                                            },
                                            {
                                                "name": "read_file",
                                                "args": {},
                                                "id": "c1",
                                            },
                                        ],
                                    )
                                ]
                            }
                        },
                    ),
                    (
                        "updates",
                        {
                            "tools": {
                                "messages": [
                                    ToolMessage(
                                        content='{"ok": true, "chars": 829}',
                                        tool_call_id="c1",
                                    ),
                                    ToolMessage(
                                        content='{"ok": true, "count": 21}',
                                        tool_call_id="c0",
                                    ),
                                ]
                            }
                        },
                    ),
                ]
            )

    _stream_agent(FakeAgent(), {"messages": []}, {})
    out = capsys.readouterr().out
    assert out.index("● list_dir") < out.index("● read_file")
    assert out.index("⎿ 21 项") < out.index("⎿ 829 字符")


def test_stream_agent_separates_blocks(capsys):
    """正文与工具调用各自成块，块间空行分隔"""

    class FakeAgent:
        def stream(self, payload, config, stream_mode):
            return iter(
                [
                    (
                        "messages",
                        (AIMessageChunk(content="先看看"), {"langgraph_node": "model"}),
                    ),
                    (
                        "updates",
                        {
                            "model": {
                                "messages": [
                                    AIMessage(
                                        content="",
                                        tool_calls=[{"name": "list_dir", "args": {}, "id": "t1"}],
                                    )
                                ]
                            }
                        },
                    ),
                ]
            )

    _stream_agent(FakeAgent(), {"messages": []}, {})
    out = capsys.readouterr().out
    assert "\n● 先看看\n" in out
    assert "\n● list_dir\n" in out


def test_stream_agent_falls_back_to_final_message(capsys):
    class FakeAgent:
        def stream(self, payload, config, stream_mode):
            return iter([("updates", {"model": {"messages": [AIMessage(content="兜底")]}})])

    answer = _stream_agent(FakeAgent(), {"messages": []}, {})
    assert answer == "兜底"
    assert "● 兜底" in capsys.readouterr().out
