"""
斜杠命令：本地指令，不经过模型
"""

import logging
import platform
import subprocess
from collections.abc import Callable

from .agent import session
from .agent.session import Session
from .config import (
    MODE_AUTO_EDIT,
    MODE_DEFAULT,
    MODE_PLAN,
    MODE_YOLO,
    MODES,
    THINKING_HIGH,
    THINKING_LEVELS,
    THINKING_LOW,
    THINKING_MEDIUM,
    THINKING_OFF,
    settings,
)
from .extensions.hooks import EVENTS
from .extensions.project import Project
from .logging_setup import resolve_log_path
from .model import provider
from .tools import ALL_TOOLS
from .ui import render

logger = logging.getLogger(__name__)

# 命令名 -> 说明
COMMANDS = {
    "/help": "显示命令列表",
    "/tools": "列出可用工具及用途",
    "/mode": "查看或切换权限模式（default / auto-edit / plan / yolo）",
    "/model": "查看或切换模型（/model <名称>）",
    "/thinking": "查看或切换思考等级（off / low / medium / high）",
    "/context": "查看上下文占用，/context <长度> 手动指定，/context auto 恢复自动",
    "/usage": "查看本会话 token 用量",
    "/mcp": "列出 MCP 服务器与已加载工具",
    "/hooks": "列出各事件已配置的钩子",
    "/plugins": "列出已加载插件及其命令",
    "/new": "新建会话",
    "/resume": "列出历史会话，或用 /resume <线程 id> 恢复",
    "/clear": "清屏并新建会话",
    "/status": "显示运行状态",
    "/exit": "退出会话",
}

# 模式 -> 说明
MODE_HINTS = {
    MODE_DEFAULT: "写与执行均需确认",
    MODE_AUTO_EDIT: "写入免确认，执行命令仍需确认",
    MODE_PLAN: "只读，拒绝一切写与执行",
    MODE_YOLO: "跳过确认、黑名单与目录沙箱",
}

# 思考等级 -> 说明
THINKING_HINTS = {
    THINKING_OFF: "不启用思考",
    THINKING_LOW: "轻量思考，响应快",
    THINKING_MEDIUM: "均衡",
    THINKING_HIGH: "深度思考，耗时更长",
}

Handler = Callable[[Session, str, Project], bool]


def arg_candidates(name: str) -> list[tuple[str, str]]:
    """命令的二级候选：参数值与说明，供输入补全使用"""
    if name == "/mode":
        return [(mode, MODE_HINTS[mode]) for mode in MODES]
    if name == "/thinking":
        return [(level, THINKING_HINTS[level]) for level in THINKING_LEVELS]
    if name == "/model":
        return provider.list_models()
    if name == "/context":
        return [("auto", "恢复由提供商决定")]
    if name == "/resume":
        return [
            (thread_id, f"{count} 条 checkpoint") for thread_id, count in session.list_threads()
        ]
    return []


def _help(sess: Session, arg: str, project: Project) -> bool:
    render.print_command_list(list(COMMANDS.items()))
    if project.commands:
        render.print_command_list(
            [(name, entry.get("description", "")) for name, entry in project.commands.items()]
        )
    return True


def _tools(sess: Session, arg: str, project: Project) -> bool:
    render.print_command_list(
        [(tool.name, (tool.description or "").strip().splitlines()[0]) for tool in ALL_TOOLS]
    )
    external = project.external_tools
    if external:
        render.print_command_list(
            [(tool.name, (tool.description or "").strip().splitlines()[0]) for tool in external]
        )
    return True


def _mcp(sess: Session, arg: str, project: Project) -> bool:
    if not project.mcp_servers:
        render.print_result("未配置 MCP 服务器")
        return True
    render.print_result(
        f"已配置 {len(project.mcp_servers)} 个 MCP 服务器，{len(project.mcp_tools)} 个工具"
    )
    render.print_command_list(
        [
            (name, config.get("url") or config.get("command", ""))
            for name, config in project.mcp_servers.items()
        ]
    )
    return True


def _hooks(sess: Session, arg: str, project: Project) -> bool:
    if not project.hooks:
        render.print_result("未配置钩子")
        return True
    for event in EVENTS:
        entries = project.hooks.get(event) or []
        if not entries:
            continue
        render.print_result(f"{event}（{len(entries)} 条）")
        render.print_command_list(
            [(entry.get("matcher") or "*", entry.get("command", "")) for entry in entries]
        )
    return True


def _plugins(sess: Session, arg: str, project: Project) -> bool:
    if not project.plugins:
        render.print_result("未加载插件")
        return True
    render.print_command_list(
        [
            (
                plugin.name,
                f"{len(plugin.commands)} 命令 · {len(plugin.tools)} 工具 · {str(plugin.path)}",
            )
            for plugin in project.plugins
        ]
    )
    return True


def _mode(sess: Session, arg: str, project: Project) -> bool:
    if not arg:
        render.print_result(f"当前模式: {settings.mode}（{MODE_HINTS[settings.mode]}）")
        render.print_command_list(
            [(mode, MODE_HINTS[mode]) for mode in MODES], selected=settings.mode
        )
        return True
    if arg not in MODES:
        render.print_warn(f"未知模式: {arg}，可选 {' / '.join(MODES)}")
        return True
    settings.mode = arg
    logger.info("切换权限模式: %s", arg)
    render.print_result(f"已切换为 {arg} 模式（{MODE_HINTS[arg]}）")
    return True


def _model(sess: Session, arg: str, project: Project) -> bool:
    if not arg:
        render.print_result(f"当前模型: {settings.model_name}")
        models = provider.list_models(refresh=True)
        if models:
            render.print_command_list(models, selected=settings.model_name)
        else:
            render.print_info("提供商未返回模型列表")
        return True
    settings.model_name = arg
    logger.info("切换模型: %s", arg)
    render.print_result(f"已切换模型: {arg}（下一轮生效）")
    return True


def _thinking(sess: Session, arg: str, project: Project) -> bool:
    if not arg:
        render.print_result(
            f"当前思考等级: {settings.thinking_level}"
            f"（生效 {provider.resolve_level() or '关闭'}，"
            f"参数 {provider.reasoning_param() or '未启用'}）"
        )
        render.print_command_list(
            [(level, THINKING_HINTS[level]) for level in THINKING_LEVELS],
            selected=settings.thinking_level,
        )
        return True
    if arg not in THINKING_LEVELS:
        render.print_warn(f"未知思考等级: {arg}，可选 {' / '.join(THINKING_LEVELS)}")
        return True
    settings.thinking_level = arg
    logger.info("切换思考等级: %s", arg)
    render.print_result(f"已切换思考等级: {arg}（下一轮生效）")
    return True


def _context(sess: Session, arg: str, project: Project) -> bool:
    if not arg:
        render.print_result(f"上下文: {sess.context_text()}（剩余 {sess.context_left()}%）")
        render.print_info(
            f"窗口来源: {provider.context_source()}"
            "（/context <长度> 手动指定，/context auto 恢复自动）"
        )
        return True
    if arg == "auto":
        provider.set_context_window(0)
        provider.refresh()
        render.print_result(f"已恢复自动上下文窗口: {settings.context_window}")
        return True
    try:
        value = int(arg)
    except ValueError:
        render.print_warn(f"上下文窗口需为整数或 auto: {arg}")
        return True
    if value <= 0:
        render.print_warn(f"上下文窗口需为正整数: {arg}")
        return True
    provider.set_context_window(value)
    logger.info("手动指定上下文窗口: %d", value)
    render.print_result(f"已设置上下文窗口: {value}")
    return True


def _usage(sess: Session, arg: str, project: Project) -> bool:
    render.print_panel(
        "用量",
        [
            f"会话: {sess.thread_id}",
            f"轮次: {sess.turns}",
            f"模型: {settings.model_name}",
            f"思考等级: {settings.thinking_level}（生效 {provider.resolve_level() or '关闭'}）",
            f"上下文: {sess.context_text()}（剩余 {sess.context_left()}%）",
            f"最近一轮输入: {sess.input_tokens} token",
            f"累计输出: {sess.output_tokens} token",
        ],
    )
    return True


def _new(sess: Session, arg: str, project: Project) -> bool:
    sess.reset(session.new_thread_id())
    render.print_result(f"已新建会话: {sess.thread_id}")
    return True


def _resume(sess: Session, arg: str, project: Project) -> bool:
    threads = session.list_threads()
    if not arg:
        if not threads:
            render.print_result("暂无历史会话（未配置 AGENT_SESSION_DB 或尚无记录）")
            return True
        render.print_command_list(
            [(thread_id, f"{count} 条 checkpoint") for thread_id, count in threads],
            selected=sess.thread_id,
        )
        render.print_info("用 /resume <线程 id> 恢复会话")
        return True
    if arg not in {thread_id for thread_id, _ in threads}:
        render.print_warn(f"未找到会话: {arg}")
        return True
    sess.reset(arg)
    logger.info("恢复会话: %s", arg)
    render.print_result(f"已恢复会话: {arg}")
    return True


def _clear(sess: Session, arg: str, project: Project) -> bool:
    render.clear_screen()
    sess.reset(session.new_thread_id())
    render.print_result(f"已清屏并新建会话: {sess.thread_id}")
    return True


def _status(sess: Session, arg: str, project: Project) -> bool:
    render.print_panel(
        "状态",
        [
            f"模型: {settings.model_name}（{settings.base_url}）",
            f"思考等级: {settings.thinking_level}（生效 {provider.resolve_level() or '关闭'}，"
            f"参数 {provider.reasoning_param() or '未启用'}）",
            f"工作目录: {settings.work_dir}",
            f"权限模式: {settings.mode}（{MODE_HINTS[settings.mode]}）",
            f"会话: {sess.thread_id}",
            f"上下文: {sess.context_text()}，累计输出 {sess.output_tokens} token",
            f"会话库: {session.db_path() or '未配置（仅内存）'}",
            f"日志文件: {resolve_log_path()}",
        ],
    )
    return True


def _exit(sess: Session, arg: str, project: Project) -> bool:
    return False


def _run_plugin_command(entry: dict[str, str], arg: str) -> bool:
    """执行插件斜杠命令并展示输出"""
    command = entry["command"]
    if arg:
        command = f"{command} {arg}"
    logger.info("执行插件命令: %s", command)
    if platform.system().lower() == "windows":
        shell_cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        shell_cmd = ["bash", "-c", command]
    try:
        completed = subprocess.run(
            shell_cmd,
            capture_output=True,
            text=True,
            timeout=settings.shell_timeout,
            encoding="utf-8",
            errors="replace",
            cwd=str(settings.work_dir),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("插件命令执行失败: %s", e)
        render.print_warn(f"插件命令执行失败: {e}")
        return True
    output = (completed.stdout + completed.stderr).strip()
    failed = completed.returncode != 0
    render.print_result(output or f"退出码 {completed.returncode}", failed=failed)
    return True


_HANDLERS: dict[str, Handler] = {
    "/help": _help,
    "/tools": _tools,
    "/mode": _mode,
    "/model": _model,
    "/thinking": _thinking,
    "/context": _context,
    "/usage": _usage,
    "/mcp": _mcp,
    "/hooks": _hooks,
    "/plugins": _plugins,
    "/new": _new,
    "/resume": _resume,
    "/clear": _clear,
    "/status": _status,
    "/exit": _exit,
}


def run(text: str, sess: Session, project: Project) -> bool:
    """执行斜杠命令，返回是否继续会话"""
    name, _, arg = text.partition(" ")
    arg = arg.strip()
    plugin_command = project.commands.get(name)
    if plugin_command:
        return _run_plugin_command(plugin_command, arg)
    handler = _HANDLERS.get(name)
    if not handler:
        render.print_warn(f"未知命令: {name}，输入 /help 查看可用命令")
        return True
    logger.info("执行命令: %s", name)
    return handler(sess, arg, project)
