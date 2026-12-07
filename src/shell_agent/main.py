"""命令行入口：参数解析、输入处理与界面驱动"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from . import __version__, commands
from .agent import context, runtime, session
from .agent.context import AgentsInjector, load_agents_md
from .agent.session import Session
from .agent.stream import show_changes, stream_agent
from .config import MODES, settings
from .logging_setup import setup_logging
from .model import provider
from .tools.guard import set_confirm_hook
from .ui import render
from .ui.app import TerminalApp

logger = logging.getLogger(__name__)


def status_segments(sess: Session) -> list[tuple[str, str]]:
    """底部状态栏片段：权限模式、模型、思考等级、会话与上下文"""
    return [
        (f"bold {render.ACCENT}", f"  {render.MODE_MARK} "),
        (
            "",
            f"{settings.mode} 模式 · {settings.model_name} · "
            f"思考 {provider.resolve_level() or 'off'} · "
            f"会话 {sess.thread_id} · 上下文剩余 {sess.context_left()}%",
        ),
    ]


def status_text(sess: Session) -> str:
    """非终端场景下打印的状态行文本"""
    return "".join(text for _, text in status_segments(sess)).strip()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(prog="shell-agent", description="本地多轮 Shell Agent")
    parser.add_argument(
        "-c",
        "--continue",
        dest="continue_session",
        action="store_true",
        help="恢复最近一次会话",
    )
    parser.add_argument("-m", "--mode", choices=MODES, help="启动时的权限模式")
    return parser.parse_args(argv)


async def handle_query(
    rt: runtime.Runtime, sess: Session, injector: AgentsInjector, text: str
) -> bool:
    """处理一行输入，返回是否继续会话"""
    if not text:
        return True
    if text.startswith("/"):
        signature = runtime.agent_signature()
        if not commands.run(text, sess, rt.project):
            return False
        if runtime.agent_signature() != signature:
            runtime.rebuild_agents(rt)
        return True

    logger.info("用户输入: %s", text)
    content = text
    reminder = injector.next()
    if reminder:
        content = f"{text}\n\n{reminder}"

    try:
        sess.turns += 1
        answer = await stream_agent(
            rt.agents[settings.mode],
            {"messages": [{"role": "user", "content": content}]},
            sess.config(),
            sess,
        )
    except Exception:
        logger.exception("Agent 调用失败")
        render.print_warn("\nAgent 调用失败，详情见日志文件")
        show_changes()
        return True

    logger.info("Agent 回复: %s", answer)
    return True


def main(argv: list[str] | None = None) -> None:
    """命令行入口"""
    asyncio.run(_main(argv))


async def _main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    log_path = setup_logging()
    if args.mode:
        settings.mode = args.mode
    logger.info("shell-agent 启动，工作目录: %s，模式: %s", settings.work_dir, settings.mode)

    if settings.full_access:
        logger.warning("已开启 yolo 模式：跳过人工确认、危险命令黑名单与目录沙箱")
        render.print_warn("[!] 已开启 yolo 模式，请谨慎操作")

    try:
        rt = await runtime.create_runtime()
    except Exception as e:
        logger.exception("启动失败")
        render.print_warn(f"启动失败: {e}（详情见日志 {log_path}）")
        sys.exit(1)

    try:
        await _run_session(rt, args, log_path)
    finally:
        await runtime.close_runtime(rt)


async def _run_session(rt: runtime.Runtime, args: argparse.Namespace, log_path: Path) -> None:
    """驱动会话：恢复或新建线程，处理输入直至退出"""
    thread_id = session.latest_thread() if args.continue_session else None
    sess = Session(thread_id or session.new_thread_id())
    context.ensure_context_file()
    injector = AgentsInjector(load_agents_md())

    interactive = sys.stdin.isatty()
    app = TerminalApp(lambda: status_segments(sess)) if interactive else None
    render.bind(app)
    set_confirm_hook(app.request_confirm if app else None)

    render.print_welcome(
        "shell-agent",
        __version__,
        settings.model_name,
        settings.mode,
        str(settings.work_dir),
    )
    render.print_info(f"日志文件: {log_path}")
    await runtime.run_session_hook(rt, "SessionStart", sess.thread_id)

    if app is not None:
        await app.run(lambda text: handle_query(rt, sess, injector, text))
    else:
        while True:
            render.print_rule()
            try:
                text = (await asyncio.to_thread(input, f"{render.PROMPT} ")).strip()
            except (KeyboardInterrupt, EOFError):
                render.print_info("\n已退出会话")
                logger.info("用户中断，退出会话")
                break
            render.print_rule()
            render.print_info(status_text(sess))
            if not await handle_query(rt, sess, injector, text):
                render.print_info("已退出会话")
                logger.info("用户退出会话")
                break

    await runtime.run_session_hook(rt, "SessionEnd", sess.thread_id)
    logger.info("shell-agent 退出")


if __name__ == "__main__":
    main()
