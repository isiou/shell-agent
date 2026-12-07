"""
流式消费：解析模型与工具事件，逐 token 输出并展示调用与改动
"""

import json
import logging
import time
from collections.abc import Iterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage

from ..tools import take_changes
from ..ui import render
from .session import Session

logger = logging.getLogger(__name__)

# 工具结果摘要：字段名 -> 展示文案
RESULT_LABELS = {
    "count": "项",
    "chars": "字符",
    "bytes": "字节",
    "hits": "处命中",
    "replacements": "处替换",
    "returncode": "退出码",
    "status": "状态码",
}

# 工具参数摘要：按优先级取第一个存在的参数
ARG_KEYS = ("path", "pattern", "command", "url", "old_string", "tasks", "content")

# 参数摘要长度上限
ARG_LIMIT = 60

# 错误摘要长度上限
ERROR_LIMIT = 80


def message_text(content: Any) -> str:
    """提取消息中的文本内容"""
    if isinstance(content, str):
        return content
    return "".join(
        block if isinstance(block, str) else str(block.get("text", "")) for block in content
    )


def short(text: str, limit: int = ARG_LIMIT) -> str:
    """压缩空白并截断过长文本"""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else f"{flat[:limit]}…"


def tool_label(call: ToolCall) -> str:
    """工具调用行的参数摘要"""
    args = call.get("args") or {}
    for key in ARG_KEYS:
        value = args.get(key)
        if not value:
            continue
        if isinstance(value, list):
            return f"{len(value)} 项"
        return short(str(value))
    return ""


def result_summary(message: ToolMessage) -> tuple[str, bool]:
    """解析工具结果，返回摘要文本与是否失败"""
    text = message_text(message.content)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return f"失败 · {short(text, ERROR_LIMIT)}", True
    if not data.get("ok"):
        return f"失败 · {short(str(data['error']), ERROR_LIMIT)}", True
    parts = [f"{data[key]} {label}" for key, label in RESULT_LABELS.items() if key in data]
    return " · ".join(parts) or "完成", False


def iter_messages(update: Any) -> Iterator[BaseMessage]:
    """从节点更新中提取消息对象"""
    for node in update.values():
        yield from node["messages"]


def show_changes() -> None:
    """展示本轮记录的文件改动"""
    render.print_changes(take_changes())


async def stream_agent(
    agent: Any, payload: dict[str, Any], config: dict[str, Any], sess: Session
) -> str:
    """消费流式事件，逐 token 输出回复并展示工具调用"""
    streamed: list[str] = []
    final_text = ""
    streaming = False
    order: list[str] = []
    results: dict[str, tuple[str, bool]] = {}
    printer = render.StreamPrinter()
    thinking = render.Thinking()
    started = time.monotonic()

    def flush_results() -> None:
        """按调用顺序输出已就绪的结果"""
        while order and order[0] in results:
            summary, failed = results.pop(order.pop(0))
            render.print_result(summary, failed=failed)

    thinking.start()
    events = agent.astream(payload, config=config, stream_mode=["messages", "updates"])
    async for mode, chunk in events:
        thinking.stop()
        if mode == "messages":
            message, metadata = chunk
            if metadata.get("langgraph_node") != "model":
                continue
            text = message_text(message.content)
            if text:
                if not streaming:
                    printer.start()
                    streaming = True
                printer.feed(text)
                streamed.append(text)
            continue

        for message in iter_messages(chunk):
            if isinstance(message, AIMessage) and message.tool_calls:
                if streaming:
                    printer.stop()
                    streaming = False
                for call in message.tool_calls:
                    if call["id"] is None:
                        continue
                    order.append(call["id"])
                    render.print_tool(call["name"], tool_label(call))
            elif isinstance(message, AIMessage):
                sess.track_usage(message)
                final_text = message_text(message.content)
            elif isinstance(message, ToolMessage):
                results[message.tool_call_id] = result_summary(message)
                flush_results()

    thinking.stop()
    if streaming:
        printer.stop()
    answer = "".join(streamed) or final_text
    if not streamed and answer:
        render.print_answer(answer)
    show_changes()
    render.print_turn_end(time.monotonic() - started, time.strftime("%H:%M"))
    return answer
