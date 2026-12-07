"""斜杠命令测试：模式切换、会话切换与状态展示"""

import sqlite3

from rich.console import Console

from shell_agent import commands
from shell_agent.agent import session
from shell_agent.agent.session import Session
from shell_agent.config import MODE_PLAN, MODES, THINKING_LEVELS, settings
from shell_agent.extensions.project import Project
from shell_agent.model import provider
from shell_agent.tools import ALL_TOOLS
from shell_agent.ui import render

# 空项目扩展配置
PROJECT = Project()


def test_unknown_command_warns(capsys):
    assert commands.run("/nope", Session("t1"), PROJECT) is True
    assert "未知命令" in capsys.readouterr().err


def test_help_lists_commands(capsys):
    commands.run("/help", Session("t1"), PROJECT)
    out = capsys.readouterr().out
    for name in commands.COMMANDS:
        assert name in out


def test_tools_lists_every_tool(capsys):
    commands.run("/tools", Session("t1"), PROJECT)
    out = capsys.readouterr().out
    for tool in ALL_TOOLS:
        assert tool.name in out


def test_mode_shows_current(capsys):
    commands.run("/mode", Session("t1"), PROJECT)
    assert "当前模式: default" in capsys.readouterr().out


def test_mode_switches(capsys):
    assert commands.run("/mode plan", Session("t1"), PROJECT) is True
    assert settings.mode == MODE_PLAN
    assert "已切换为 plan 模式" in capsys.readouterr().out


def test_mode_rejects_unknown(capsys):
    commands.run("/mode turbo", Session("t1"), PROJECT)
    assert settings.mode == "default"
    assert "未知模式" in capsys.readouterr().err


def test_new_switches_thread(capsys):
    sess = Session("t1")
    commands.run("/new", sess, PROJECT)
    assert sess.thread_id != "t1"
    assert "已新建会话" in capsys.readouterr().out


def test_resume_without_history(capsys, monkeypatch):
    monkeypatch.setattr(settings, "session_db", "")
    commands.run("/resume", Session("t1"), PROJECT)
    assert "暂无历史会话" in capsys.readouterr().out


def test_resume_lists_and_restores(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("create table checkpoints (thread_id text, checkpoint_id text, checkpoint blob)")
    conn.execute("insert into checkpoints values ('old', 'a', x'00')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(settings, "session_db", str(db))
    sess = Session("t1")

    commands.run("/resume", sess, PROJECT)
    assert "old" in capsys.readouterr().out

    commands.run("/resume old", sess, PROJECT)
    assert sess.thread_id == "old"
    assert "已恢复会话" in capsys.readouterr().out


def test_resume_rejects_unknown_thread(tmp_path, monkeypatch, capsys):
    db = tmp_path / "s.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("create table checkpoints (thread_id text, checkpoint_id text, checkpoint blob)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(settings, "session_db", str(db))
    sess = Session("t1")

    commands.run("/resume ghost", sess, PROJECT)

    assert sess.thread_id == "t1"
    assert "未找到会话" in capsys.readouterr().err


def test_clear_starts_new_session(capsys):
    sess = Session("t1")
    commands.run("/clear", sess, PROJECT)
    assert sess.thread_id != "t1"
    assert "已清屏并新建会话" in capsys.readouterr().out


def test_status_shows_runtime(capsys):
    sess = Session("t1")
    commands.run("/status", sess, PROJECT)
    out = capsys.readouterr().out
    assert settings.model_name in out
    assert str(settings.work_dir) in out
    assert "t1" in out


def test_exit_stops_session():
    assert commands.run("/exit", Session("t1"), PROJECT) is False


def test_model_lists_provider_models(capsys, monkeypatch):
    monkeypatch.setattr(settings, "model_name", "deepseek-chat")
    monkeypatch.setattr(
        provider,
        "list_models",
        lambda refresh=False: [("deepseek-chat", "1048576 上下文"), ("deepseek-v4-pro", "")],
    )

    commands.run("/model", Session("t1"), PROJECT)

    out = capsys.readouterr().out
    assert "当前模型: deepseek-chat" in out
    assert "❯ deepseek-chat" in out
    assert "1048576 上下文" in out
    assert "deepseek-v4-pro" in out


def test_model_switches(capsys, monkeypatch):
    monkeypatch.setattr(settings, "model_name", "deepseek-chat")

    commands.run("/model deepseek-v4-pro", Session("t1"), PROJECT)

    assert settings.model_name == "deepseek-v4-pro"
    assert "已切换模型: deepseek-v4-pro" in capsys.readouterr().out


def test_thinking_lists_levels(capsys):
    commands.run("/thinking", Session("t1"), PROJECT)
    out = capsys.readouterr().out
    assert "当前思考等级: off" in out
    assert "❯ off" in out
    assert "high" in out


def test_thinking_switches(capsys):
    commands.run("/thinking high", Session("t1"), PROJECT)
    assert settings.thinking_level == "high"
    assert "已切换思考等级: high" in capsys.readouterr().out


def test_thinking_rejects_unknown(capsys):
    commands.run("/thinking turbo", Session("t1"), PROJECT)
    assert settings.thinking_level != "turbo"
    assert "未知思考等级" in capsys.readouterr().err


def test_context_shows_usage(capsys, monkeypatch):
    monkeypatch.setattr(settings, "context_window", 128000)

    commands.run("/context", Session("t1"), PROJECT)

    out = capsys.readouterr().out
    assert "上下文: 0 / 128000 (0%)" in out
    assert "窗口来源" in out


def test_context_sets_window(capsys):
    commands.run("/context 64000", Session("t1"), PROJECT)
    assert settings.context_window == 64000
    assert "已设置上下文窗口: 64000" in capsys.readouterr().out


def test_context_rejects_invalid(capsys):
    commands.run("/context abc", Session("t1"), PROJECT)
    assert "需为整数或 auto" in capsys.readouterr().err


def test_context_auto_refreshes(monkeypatch, capsys):
    monkeypatch.setattr(settings, "context_window", 64000)
    monkeypatch.setattr(provider, "_configured", 64000)
    monkeypatch.setattr(provider, "refresh", lambda: None)

    commands.run("/context auto", Session("t1"), PROJECT)

    assert provider.context_source() != "手动指定"
    assert "已恢复自动上下文窗口" in capsys.readouterr().out


def test_usage_shows_session_stats(capsys):
    sess = Session("t1", turns=3, input_tokens=1200, output_tokens=80)

    commands.run("/usage", sess, PROJECT)

    out = capsys.readouterr().out
    assert "用量" in out
    assert "轮次: 3" in out
    assert "最近一轮输入: 1200 token" in out
    assert "累计输出: 80 token" in out


def test_arg_candidates_for_mode():
    assert [name for name, _ in commands.arg_candidates("/mode")] == list(MODES)


def test_arg_candidates_for_thinking():
    assert [name for name, _ in commands.arg_candidates("/thinking")] == list(THINKING_LEVELS)


def test_arg_candidates_for_model(monkeypatch):
    monkeypatch.setattr(provider, "list_models", lambda refresh=False: [("a", "")])

    assert commands.arg_candidates("/model") == [("a", "")]


def test_arg_candidates_without_arguments():
    assert commands.arg_candidates("/help") == []


def test_commands_cover_help_entries():
    assert set(commands.COMMANDS) == set(commands._HANDLERS)


def test_session_db_listed_in_status(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "session_db", "s.sqlite")
    monkeypatch.setattr(render, "console", Console(width=200, soft_wrap=True))
    commands.run("/status", Session("t1"), PROJECT)
    assert str(session.db_path()) in capsys.readouterr().out
