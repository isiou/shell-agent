"""
Agent 构建与命令行入口
"""

import atexit
import logging
import platform
import sys

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite import SqliteSaver

from .config import settings
from .logging_setup import setup_logging
from .tools import ALL_TOOLS

logger = logging.getLogger(__name__)


def _build_checkpointer():
    if settings.session_db:
        try:
            cm = SqliteSaver.from_conn_string(settings.session_db)
            saver = cm.__enter__()
            atexit.register(cm.__exit__, None, None, None)
            logger.info("已启用 SQLite checkpointer: %s", settings.session_db)
            return saver
        except Exception as e:
            logger.warning("初始化 SQLite checkpointer 失败，退回内存: %s", e)
    from langgraph.checkpoint.memory import InMemorySaver

    return InMemorySaver()


def build_agent():
    settings.validate()
    os_name = platform.system()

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
        system_prompt=(
            f"你是一个运行在 {os_name} 上的本地助手。你可以使用以下工具：\n"
            "- list_dir：列出目录内容\n"
            "- read_file：读取文本文件\n"
            "- search_files：按 glob 模式搜索文件\n"
            "- write_file：写入文件（需确认）\n"
            "- run_shell：执行 Shell 命令（需确认，作为兜底手段）\n"
            f"优先使用专用文件工具而非 shell 命令。所有路径均相对于工作目录 {settings.work_dir}。"
            "避免执行删除系统文件、格式化磁盘或读取敏感凭据的命令。"
            "拿到工具结果后，用清晰中文总结。"
        ),
    )
    return agent


def main() -> None:
    log_path = setup_logging()
    logger.info("shell-agent 启动，工作目录: %s", settings.work_dir)

    if settings.full_access:
        logger.warning("已开启完全权限：跳过人工确认、危险命令黑名单与目录沙箱")
        print("⚠ 已开启完全权限（AGENT_FULL_ACCESS=true），请谨慎操作", file=sys.stderr)

    try:
        agent = build_agent()
    except Exception as e:
        logger.exception("启动失败")
        print(f"启动失败: {e}（详情见日志 {log_path}）", file=sys.stderr)
        sys.exit(1)

    config = {"configurable": {"thread_id": "cli-session-1"}}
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
        try:
            result = agent.invoke(
                {"messages": [{"role": "user", "content": user_query}]},
                config=config,
            )
        except Exception:
            logger.exception("Agent 调用失败")
            print("\nAgent 调用失败，详情见日志文件", file=sys.stderr)
            continue

        final_message = result["messages"][-1]
        logger.info("Agent 回复: %s", final_message.content)
        print("\nAgent: \n" + str(final_message.content))

    logger.info("shell-agent 退出")


if __name__ == "__main__":
    main()
