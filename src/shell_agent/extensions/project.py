"""
项目扩展配置：读取 .shell-agent.json 并合并插件
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

from ..config import settings
from . import plugins
from .plugins import Plugin

logger = logging.getLogger(__name__)

# 扩展配置文件名
CONFIG_FILE = ".shell-agent.json"


@dataclass
class Project:
    """项目扩展配置：MCP 服务器、钩子、插件命令与外部工具"""

    mcp_servers: dict[str, Any] = field(default_factory=dict)
    hooks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    commands: dict[str, dict[str, str]] = field(default_factory=dict)
    tools: list[BaseTool] = field(default_factory=list)
    mcp_tools: list[BaseTool] = field(default_factory=list)
    plugins: list[Plugin] = field(default_factory=list)

    @property
    def external_tools(self) -> list[BaseTool]:
        """插件与 MCP 提供的外部工具"""
        return [*self.tools, *self.mcp_tools]


def config_path() -> Path:
    """扩展配置文件路径，未配置时取工作目录下的默认文件"""
    raw = (settings.config_file or "").strip()
    path = Path(raw) if raw else settings.work_dir / CONFIG_FILE
    return path if path.is_absolute() else settings.work_dir / path


def _merge_hooks(target: dict[str, list[dict[str, Any]]], extra: dict[str, Any]) -> None:
    """把插件钩子按事件追加到项目钩子"""
    for event, entries in extra.items():
        target.setdefault(event, []).extend(entries)


def load_project() -> Project:
    """读取扩展配置并合并插件，文件不存在时返回空配置"""
    project = Project()
    path = config_path()
    if not path.is_file():
        logger.debug("未找到扩展配置: %s", path)
        return project
    data = json.loads(path.read_text(encoding="utf-8"))
    project.mcp_servers = data.get("mcpServers") or {}
    project.hooks = data.get("hooks") or {}
    for entry in data.get("plugins") or []:
        plugin_path = Path(entry)
        if not plugin_path.is_absolute():
            plugin_path = settings.work_dir / plugin_path
        plugin = plugins.load_plugin(plugin_path)
        project.plugins.append(plugin)
        project.mcp_servers.update(plugin.mcp_servers)
        project.commands.update(plugin.commands)
        project.tools.extend(plugin.tools)
        _merge_hooks(project.hooks, plugin.hooks)
    logger.info(
        "加载扩展配置: %s (%d MCP 服务器, %d 钩子事件, %d 插件)",
        path,
        len(project.mcp_servers),
        len(project.hooks),
        len(project.plugins),
    )
    return project
