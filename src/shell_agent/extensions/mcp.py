"""
MCP 服务器接入：按配置加载外部工具
"""

import logging
from typing import Any, cast

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import Connection

logger = logging.getLogger(__name__)


def _connection(config: dict[str, Any]) -> Connection:
    """把配置整理为 MCP 连接参数，url 走 HTTP 传输，其余走 stdio"""
    if config.get("url"):
        url = config["url"]
        default = "sse" if url.endswith("/sse") else "streamable_http"
        transport = config.get("transport") or default
        connection: dict[str, Any] = {"url": url, "transport": transport}
        if config.get("headers"):
            connection["headers"] = config["headers"]
        return cast(Connection, connection)
    connection = {
        "command": config["command"],
        "args": config.get("args") or [],
        "transport": "stdio",
    }
    if config.get("env"):
        connection["env"] = config["env"]
    return cast(Connection, connection)


async def load_tools(servers: dict[str, Any]) -> list[BaseTool]:
    """逐个连接 MCP 服务器并加载工具，单个服务器失败不影响其余"""
    tools: list[BaseTool] = []
    for name, config in servers.items():
        client = MultiServerMCPClient({name: _connection(config)})
        try:
            loaded = await client.get_tools()
        except Exception as e:  # noqa: BLE001
            logger.warning("加载 MCP 服务器失败: %s (%s)", name, e)
            continue
        logger.info("加载 MCP 服务器: %s (%d 工具)", name, len(loaded))
        tools.extend(loaded)
    return tools
