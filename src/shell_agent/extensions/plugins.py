"""
插件加载：读取 plugin.json 清单并导入插件工具
"""

import importlib.util
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)

# 插件清单文件名
MANIFEST = "plugin.json"


@dataclass
class Plugin:
    """插件内容：命令、钩子、MCP 服务器与工具"""

    name: str
    path: Path
    commands: dict[str, dict[str, str]] = field(default_factory=dict)
    hooks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    mcp_servers: dict[str, Any] = field(default_factory=dict)
    tools: list[BaseTool] = field(default_factory=list)


def _load_manifest(path: Path) -> dict[str, Any]:
    """读取插件清单"""
    manifest = path / MANIFEST
    if not manifest.is_file():
        raise FileNotFoundError(f"插件缺少 {MANIFEST}: {path}")
    return json.loads(manifest.read_text(encoding="utf-8"))


def _load_tools(path: Path, module_file: str) -> list[BaseTool]:
    """导入插件工具模块，取其 TOOLS 列表"""
    target = (path / module_file).resolve()
    spec = importlib.util.spec_from_file_location(f"shell_agent_plugin_{path.name}", target)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载插件工具模块: {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tools = getattr(module, "TOOLS", None)
    if not isinstance(tools, list):
        raise AttributeError(f"插件工具模块需提供 TOOLS 列表: {target}")
    return tools


def load_plugin(path: Path) -> Plugin:
    """加载单个插件目录"""
    data = _load_manifest(path)
    name = data.get("name") or path.name
    module_file = data.get("tools")
    tools = _load_tools(path, module_file) if module_file else []
    commands = data.get("commands") or {}
    logger.info("加载插件: %s (%d 命令, %d 工具)", name, len(commands), len(tools))
    return Plugin(
        name=name,
        path=path,
        commands=commands,
        hooks=data.get("hooks") or {},
        mcp_servers=data.get("mcpServers") or {},
        tools=tools,
    )
