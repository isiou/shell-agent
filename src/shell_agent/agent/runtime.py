"""
运行期：加载扩展、连接 MCP 并按权限模式构建与重建 Agent
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from langchain.agents import create_agent
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from ..config import MODES, settings
from ..extensions import mcp
from ..extensions.hooks import HookRunner
from ..extensions.middleware import ExtensionMiddleware
from ..extensions.project import Project, load_project
from ..model import provider
from ..tools import ALL_TOOLS
from ..ui import render
from . import session
from .prompts import build_system_prompt

logger = logging.getLogger(__name__)


@dataclass
class Runtime:
    """运行期对象：项目扩展、钩子、checkpointer 与各模式 Agent"""

    project: Project
    hooks: HookRunner
    checkpointer: Any
    agents: dict[str, Any] = field(default_factory=dict)


def build_agents(runtime: Runtime) -> dict[str, Any]:
    """按权限模式各构建一个 Agent，共用模型、checkpointer 与中间件"""
    provider.refresh()

    model = ChatOpenAI(
        model=settings.model_name,
        api_key=SecretStr(settings.api_key),
        base_url=settings.base_url,
        temperature=0,
        **provider.thinking_kwargs(),
    )
    external = runtime.project.external_tools
    middleware = ExtensionMiddleware(runtime.hooks, {tool.name for tool in external})
    tool_list: list[BaseTool] = [*ALL_TOOLS, *external]

    return {
        mode: create_agent(
            model=model,
            tools=tool_list,
            checkpointer=runtime.checkpointer,
            system_prompt=build_system_prompt(mode, external),
            middleware=[middleware],
        )
        for mode in MODES
    }


async def create_runtime() -> Runtime:
    """加载项目扩展、连接 MCP 并构建各模式 Agent"""
    settings.validate()
    project = load_project()
    project.mcp_tools = await mcp.load_tools(project.mcp_servers)
    checkpointer = await session.build_checkpointer()
    runtime = Runtime(project, HookRunner(project.hooks), checkpointer)
    runtime.agents = build_agents(runtime)
    return runtime


async def close_runtime(runtime: Runtime) -> None:
    """关闭运行期持有的 checkpointer 连接"""
    await session.close_checkpointer(runtime.checkpointer)


async def build_agent() -> Any:
    """按当前权限模式构建单个 Agent"""
    runtime = await create_runtime()
    return runtime.agents[settings.mode]


def agent_signature() -> tuple[str, str, str]:
    """影响 Agent 构建的配置项，用于判断是否需要重建"""
    return (settings.model_name, settings.thinking_level, settings.thinking_param)


def rebuild_agents(runtime: Runtime) -> None:
    """模型或思考等级变更后重建各模式 Agent，并回显生效的模型能力"""
    try:
        runtime.agents = build_agents(runtime)
    except Exception:
        logger.exception("重建 Agent 失败")
        render.print_warn("切换失败，详情见日志文件")
        return
    render.print_result(
        f"模型能力: 上下文窗口 {settings.context_window}，"
        f"思考参数 {provider.reasoning_param() or '未声明'}"
    )


async def run_session_hook(runtime: Runtime, event: str, thread_id: str) -> None:
    """触发会话级钩子并回显其输出"""
    result = await runtime.hooks.run(
        event,
        {"work_dir": str(settings.work_dir), "mode": settings.mode, "session": thread_id},
    )
    if result.output.strip():
        render.print_info(result.output.strip())
