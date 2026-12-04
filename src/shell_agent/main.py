"""Agent 构建与命令行入口。"""

import logging
import platform
import sys

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

from .config import settings
from .tools import ALL_TOOLS

logger = logging.getLogger(__name__)


def _build_checkpointer():
    """优先使用 SQLite 持久化会话，未配置则退回内存。"""
    if settings.session_db:
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver

            return SqliteSaver.from_conn_string(settings.session_db)
        except Exception as e:  # noqa: BLE001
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
            "优先使用专用文件工具而非 shell 命令。所有路径均相对于工作目录 "
            f"{settings.work_dir}。避免执行删除系统文件、格式化磁盘或读取敏感凭据的命令。"
            "拿到工具结果后，用清晰中文总结。"
        ),
    )
    return agent


def main() -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if settings.log_file:
        handlers.append(logging.FileHandler(settings.log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )
    try:
        agent = build_agent()
    except RuntimeError as e:
        print(f"启动失败: {e}", file=sys.stderr)
        sys.exit(1)

    config = {"configurable": {"thread_id": "cli-session-1"}}
    print(f"多轮 Shell Agent 已启动（工作目录: {settings.work_dir}），输入 exit / quit 退出。")

    while True:
        try:
            user_query = input("\n你: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n已退出会话。")
            break

        if not user_query:
            continue
        if user_query.lower() in {"exit", "quit"}:
            print("已退出会话。")
            break

        result = agent.invoke(
            {"messages": [{"role": "user", "content": user_query}]},
            config=config,
        )
        final_message = result["messages"][-1]
        print("\n助手:\n" + str(final_message.content))


if __name__ == "__main__":
    main()


