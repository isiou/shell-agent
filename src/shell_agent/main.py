"""Agent 构建与命令行入口"""

import atexit
import json
import logging
import platform
import sqlite3
import sys
from collections.abc import Iterator
from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite import SqliteSaver

from . import render
from .agents_md import AgentsInjector, load_agents_md, wrap_agents_md
from .config import settings
from .logging_setup import setup_logging
from .tools import ALL_TOOLS

logger = logging.getLogger(__name__)

# 工具结果摘要：字段名 -> 展示文案
RESULT_LABELS = {
    "count": "项",
    "chars": "字符",
    "bytes": "字节",
    "returncode": "退出码",
}

# 每个会话保留最新 N 条 checkpoint 其余删除
PRUNE_SQL = """
delete from checkpoints
where rowid not in (
    select rowid from (
        select rowid,
               row_number() over (
                   partition by thread_id order by checkpoint_id desc
               ) as rn
        from checkpoints
    )
    where rn <= ?
)
"""

# 清理失去 checkpoint 归属的 writes
PRUNE_WRITES_SQL = """
delete from writes
where thread_id || '|' || checkpoint_id not in (
    select thread_id || '|' || checkpoint_id from checkpoints
)
"""


def _prune_sessions() -> None:
    """裁剪会话库，每个 thread 只保留最新 session_keep 条 checkpoint"""
    if not settings.session_db or settings.session_keep <= 0:
        return
    conn = sqlite3.connect(settings.session_db)
    before = conn.execute("select count(*) from checkpoints").fetchone()[0]
    conn.execute(PRUNE_SQL, (settings.session_keep,))
    conn.execute(PRUNE_WRITES_SQL)
    conn.commit()
    after = conn.execute("select count(*) from checkpoints").fetchone()[0]
    conn.execute("vacuum")
    conn.close()
    if before != after:
        logger.info("裁剪会话库: %d -> %d 条 checkpoint", before, after)


def _build_checkpointer():
    if settings.session_db:
        try:
            _prune_sessions()
            cm = SqliteSaver.from_conn_string(settings.session_db)
            saver = cm.__enter__()
            atexit.register(cm.__exit__, None, None, None)
            logger.info("已启用 SQLite checkpointer: %s", settings.session_db)
            return saver
        except Exception as e:
            logger.warning("初始化 SQLite checkpointer 失败，退回内存: %s", e)
    from langgraph.checkpoint.memory import InMemorySaver

    return InMemorySaver()


def _build_system_prompt() -> str:
    """基础系统提示，末尾追加项目约定文件内容"""
    os_name = platform.system()
    prompt = (
        f"你是一个运行在 {os_name} 上的本地助手。你可以使用以下工具：\n"
        "- list_dir：列出目录内容\n"
        "- read_file：读取文本文件\n"
        "- search_files：按 glob 模式搜索文件\n"
        "- write_file：写入文件（需确认）\n"
        "- run_shell：执行 Shell 命令（需确认，作为兜底手段）\n"
        f"优先使用专用文件工具而非 shell 命令。所有路径均相对于工作目录 {settings.work_dir}。"
        "避免执行删除系统文件、格式化磁盘或读取敏感凭据的命令。拿到工具结果后，用清晰中文总结。"
    )
    agents_md = wrap_agents_md(load_agents_md())
    if agents_md:
        prompt += f"\n\n以下是本项目的约定，请严格遵守：\n{agents_md}"
    return prompt


def _message_text(content: Any) -> str:
    """提取消息中的文本内容"""
    if isinstance(content, str):
        return content
    return "".join(
        block if isinstance(block, str) else str(block.get("text", "")) for block in content
    )


def _result_summary(message: ToolMessage) -> tuple[str, bool]:
    """解析工具结果，返回摘要文本与是否失败"""
    data = json.loads(_message_text(message.content))
    if not data.get("ok"):
        return f"失败 · {data['error']}", True
    parts = [f"{data[key]} {label}" for key, label in RESULT_LABELS.items() if key in data]
    return " · ".join(parts) or "完成", False


def _iter_messages(update: Any) -> Iterator[BaseMessage]:
    """从节点更新中提取消息对象"""
    for node in update.values():
        yield from node["messages"]


def _stream_agent(agent: Any, payload: dict[str, Any], config: dict[str, Any]) -> str:
    """消费流式事件，逐 token 输出回复并展示工具调用"""
    streamed: list[str] = []
    final_text = ""
    streaming = False
    order: list[str] = []
    results: dict[str, tuple[str, bool]] = {}

    def flush_results() -> None:
        """按调用顺序输出已就绪的结果"""
        while order and order[0] in results:
            summary, failed = results.pop(order.pop(0))
            render.print_result(summary, failed=failed)

    events = agent.stream(payload, config=config, stream_mode=["messages", "updates"])
    for mode, chunk in events:
        if mode == "messages":
            message, metadata = chunk
            if metadata.get("langgraph_node") != "model":
                continue
            text = _message_text(message.content)
            if text:
                if not streaming:
                    render.print_stream_start()
                    streaming = True
                render.print_stream(text)
                streamed.append(text)
            continue

        for message in _iter_messages(chunk):
            if isinstance(message, AIMessage) and message.tool_calls:
                if streaming:
                    render.print_stream_end()
                    streaming = False
                for call in message.tool_calls:
                    if call["id"] is None:
                        continue
                    order.append(call["id"])
                    render.print_tool(call["name"])
            elif isinstance(message, AIMessage):
                final_text = _message_text(message.content)
            elif isinstance(message, ToolMessage):
                results[message.tool_call_id] = _result_summary(message)
                flush_results()

    if streaming:
        render.print_stream_end()
    answer = "".join(streamed) or final_text
    if not streamed and answer:
        render.print_bullet(answer)
    return answer


def build_agent():
    settings.validate()

    model = ChatOpenAI(
        model=settings.model_name,
        api_key=settings.api_key,
        base_url=settings.base_url,
        temperature=0,
    )

    agent = create_agent(
        model=model,
        tools=ALL_TOOLS,
        checkpointer=_build_checkpointer(),
        system_prompt=_build_system_prompt(),
    )
    return agent


def main() -> None:
    log_path = setup_logging()
    logger.info("shell-agent 启动，工作目录: %s", settings.work_dir)

    if settings.full_access:
        logger.warning("已开启完全权限：跳过人工确认、危险命令黑名单与目录沙箱")
        print("[!] 已开启完全权限（AGENT_FULL_ACCESS=true），请谨慎操作", file=sys.stderr)

    try:
        agent = build_agent()
    except Exception as e:
        logger.exception("启动失败")
        print(f"启动失败: {e}（详情见日志 {log_path}）", file=sys.stderr)
        sys.exit(1)

    config = {"configurable": {"thread_id": "cli-session-1"}}
    injector = AgentsInjector()
    print(f"多轮 Shell Agent 已启动（工作目录: {settings.work_dir}）")
    print(f"日志文件: {log_path}")

    while True:
        try:
            user_query = input("\nUser: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n已退出会话")
            logger.info("用户中断，退出会话")
            break

        if not user_query:
            continue
        if user_query.lower() in {"exit", "quit"}:
            print("已退出会话")
            logger.info("用户退出会话")
            break

        logger.info("用户输入: %s", user_query)
        content = user_query
        reminder = injector.next()
        if reminder:
            content = f"{user_query}\n\n{reminder}"

        try:
            answer = _stream_agent(
                agent,
                {"messages": [{"role": "user", "content": content}]},
                config,
            )
        except Exception:
            logger.exception("Agent 调用失败")
            print("\nAgent 调用失败，详情见日志文件", file=sys.stderr)
            continue

        logger.info("Agent 回复: %s", answer)

    logger.info("shell-agent 退出")


if __name__ == "__main__":
    main()
