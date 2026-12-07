"""MCP 测试：连接参数整理与工具加载"""

import asyncio

from shell_agent.extensions import mcp


def test_stdio_connection():
    connection = mcp._connection({"command": "npx", "args": ["-y", "server"], "env": {"A": "1"}})

    assert connection["transport"] == "stdio"
    assert connection["command"] == "npx"
    assert connection["args"] == ["-y", "server"]
    assert connection["env"] == {"A": "1"}


def test_http_connection_defaults_to_streamable():
    connection = mcp._connection({"url": "https://example.com/mcp", "headers": {"X": "1"}})

    assert connection["transport"] == "streamable_http"
    assert connection["headers"] == {"X": "1"}


def test_sse_url_uses_sse_transport():
    assert mcp._connection({"url": "https://example.com/sse"})["transport"] == "sse"


def test_explicit_transport_wins():
    connection = mcp._connection({"url": "https://example.com/mcp", "transport": "sse"})

    assert connection["transport"] == "sse"


def test_load_tools_without_servers():
    assert asyncio.run(mcp.load_tools({})) == []
