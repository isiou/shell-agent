"""中间件测试：钩子拦截与外部工具权限护栏"""

import asyncio

from langchain_core.messages import ToolMessage

from shell_agent.config import MODE_PLAN, settings
from shell_agent.extensions.hooks import HookRunner
from shell_agent.extensions.middleware import ExtensionMiddleware

BLOCK = "exit 2"
ALLOW = "echo ok"


def _call(name="echo", args=None):
    return {"name": name, "args": args or {}, "id": "t1", "type": "tool_call"}


def _request(call):
    class Request:
        tool_call = call

    return Request()


async def _handler(request):
    return ToolMessage(content="done", tool_call_id=request.tool_call["id"])


def test_middleware_runs_hooks_and_handler():
    hooks = HookRunner({"PreToolUse": [{"command": ALLOW}], "PostToolUse": [{"command": ALLOW}]})
    middleware = ExtensionMiddleware(hooks, set())

    result = asyncio.run(middleware.awrap_tool_call(_request(_call()), _handler))

    assert result.content == "done"


def test_middleware_blocks_on_pre_hook():
    hooks = HookRunner({"PreToolUse": [{"command": BLOCK}]})
    middleware = ExtensionMiddleware(hooks, set())

    result = asyncio.run(middleware.awrap_tool_call(_request(_call("write_file")), _handler))

    assert result.status == "error"
    assert result.tool_call_id == "t1"


def test_middleware_guards_external_tool(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    middleware = ExtensionMiddleware(HookRunner({}), {"echo"})

    result = asyncio.run(middleware.awrap_tool_call(_request(_call()), _handler))

    assert result.status == "error"
    assert "取消" in result.content


def test_middleware_allows_confirmed_external_tool(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "y")
    middleware = ExtensionMiddleware(HookRunner({}), {"echo"})

    result = asyncio.run(middleware.awrap_tool_call(_request(_call()), _handler))

    assert result.content == "done"


def test_middleware_skips_guard_for_builtin_tool(monkeypatch):
    def _no_input(*_):
        raise AssertionError("内置工具不应走外部护栏")

    monkeypatch.setattr("builtins.input", _no_input)
    middleware = ExtensionMiddleware(HookRunner({}), {"echo"})

    result = asyncio.run(middleware.awrap_tool_call(_request(_call("read_file")), _handler))

    assert result.content == "done"


def test_plan_mode_blocks_external_tool(monkeypatch):
    monkeypatch.setattr(settings, "mode", MODE_PLAN)
    middleware = ExtensionMiddleware(HookRunner({}), {"echo"})

    result = asyncio.run(middleware.awrap_tool_call(_request(_call()), _handler))

    assert result.status == "error"
    assert "plan" in result.content
