"""钩子测试：事件与工具名匹配、阻断语义与超时"""

import asyncio

from shell_agent.extensions.hooks import HookRunner

# 各平台 shell 都能识别的命令
ALLOW = "echo ok"
BLOCK = "exit 2"


def _run(hooks, event, payload, name=""):
    runner = HookRunner(hooks)
    return asyncio.run(runner.run(event, payload, name))


def test_entries_match_tool_name():
    runner = HookRunner({"PreToolUse": [{"matcher": "write_file|edit_file", "command": ALLOW}]})

    assert len(runner.entries("PreToolUse", "write_file")) == 1
    assert runner.entries("PreToolUse", "read_file") == []


def test_entries_without_matcher_match_all():
    runner = HookRunner({"PreToolUse": [{"command": ALLOW}]})

    assert len(runner.entries("PreToolUse", "read_file")) == 1


def test_unknown_event_has_no_entries():
    assert HookRunner({}).entries("PreToolUse", "read_file") == []


def test_allow_hook_collects_output():
    result = _run({"PreToolUse": [{"command": ALLOW}]}, "PreToolUse", {}, "read_file")

    assert result.blocked is False
    assert "ok" in result.output


def test_block_hook_reports_reason():
    result = _run({"PreToolUse": [{"command": BLOCK}]}, "PreToolUse", {}, "write_file")

    assert result.blocked is True
    assert result.reason


def test_block_stops_remaining_hooks():
    hooks = {
        "PreToolUse": [
            {"command": BLOCK},
            {"command": ALLOW},
        ]
    }

    result = _run(hooks, "PreToolUse", {}, "write_file")

    assert result.blocked is True
    assert "ok" not in result.output


def test_entry_without_command_is_skipped():
    result = _run({"SessionStart": [{"matcher": "*"}]}, "SessionStart", {})

    assert result.blocked is False
    assert result.output == ""
