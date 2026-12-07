"""
工具调用中间件：外部工具权限护栏与调用前后钩子
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolCall, ToolMessage

from ..tools import guard_external
from ..ui import render
from .hooks import HookRunner

logger = logging.getLogger(__name__)


class ExtensionMiddleware(AgentMiddleware):
    """统一拦截工具调用：PreToolUse 钩子、外部工具护栏、PostToolUse 钩子"""

    def __init__(self, hooks: HookRunner, external: set[str]) -> None:
        self.hooks = hooks
        self.external = external

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Any],
    ) -> ToolMessage:
        call = request.tool_call
        name = call["name"]
        payload = {"tool": name, "args": call.get("args") or {}}

        pre = await self.hooks.run("PreToolUse", payload, name)
        if pre.blocked:
            return self._reject(call, pre.reason)

        if name in self.external:
            reason = await asyncio.to_thread(guard_external, name)
            if reason:
                return self._reject(call, reason)

        result = await handler(request)
        post = await self.hooks.run("PostToolUse", payload, name)
        if post.output.strip():
            render.print_info(post.output.strip())
        return result

    def _reject(self, call: ToolCall, reason: str) -> ToolMessage:
        """构造拒绝结果，交回模型自行纠正"""
        return ToolMessage(
            content=reason,
            tool_call_id=call["id"],
            name=call["name"],
            status="error",
        )
