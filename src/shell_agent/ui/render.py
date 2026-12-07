"""
终端渲染：欢迎头、动作块、差异预览与改动汇总，可直接输出或投递给界面
"""

import difflib
from typing import Any, NamedTuple

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

# 视觉符号
BULLET = "●"
RESULT = "⎿"
PROMPT = "❯"
SPARK = "✻"
NOTICE = "▎"
MODE_MARK = "⏵⏵"
TODO_DONE = "☒"
TODO_ACTIVE = "▸"
TODO_PENDING = "☐"

# 思考指示的动画帧
THINKING_FRAMES = ["·", "✢", "✳", "✶", "✻", "✽"]
THINKING_INTERVAL = 150

# 任务状态
STATUS_PENDING = "pending"
STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"
STATUSES = (STATUS_PENDING, STATUS_IN_PROGRESS, STATUS_COMPLETED)

# 蓝色主题：主色、浅色与深色，用于渐变
ACCENT = "#4F9DFF"
ACCENT_SOFT = "#8EC5FF"
ACCENT_DEEP = "#2B6BE0"
GRADIENT = (ACCENT_DEEP, ACCENT, ACCENT_SOFT)
MUTED = "bright_black"
OK = "green"
ERROR = "red"

# 差异预览最多展示的行数
MAX_DIFF_LINES = 60

console = Console(soft_wrap=True)
error_console = Console(stderr=True, soft_wrap=True)

# 已绑定的界面对象，None 表示直接输出到终端
_ui: Any = None


class FileChange(NamedTuple):
    """单个文件的净改动：路径与改动前后的内容"""

    path: str
    old: str
    new: str


def bind(ui: Any) -> None:
    """把渲染结果投递给界面对象，None 恢复直接输出"""
    global _ui

    _ui = ui


def emit(renderable: Any, error: bool = False) -> None:
    """输出一段渲染内容，绑定界面时投递给界面"""
    if _ui is not None:
        _ui.emit(renderable)
        return
    (error_console if error else console).print(renderable)


def _diff_lines(path: str, old: str, new: str) -> list[str]:
    """生成 unified diff 行，含文件头"""
    return list(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            lineterm="",
        )
    )


def _diff_style(line: str) -> str:
    """按增删决定差异行样式"""
    return OK if line.startswith("+") else ERROR if line.startswith("-") else MUTED


def print_welcome(name: str, version: str, model: str, mode: str, work_dir: str) -> None:
    """打印启动欢迎头：左侧渐变图标，右侧名称、模型与工作目录"""
    logo = Text()
    for index, line in enumerate(("╭───╮", "│ > │", "╰───╯")):
        logo.append(line, style=GRADIENT[index])
        if index < 2:
            logo.append("\n")
    info = Text.assemble(
        (f"{name} v{version}\n", "bold"),
        (f"{model} · {mode} 模式\n", ACCENT_SOFT),
        (work_dir, MUTED),
    )
    grid = Table.grid(padding=(0, 2))
    grid.add_row(logo, info)
    emit(grid)
    emit(Text(f"{NOTICE} /help 查看命令 · /status 查看状态 · /exit 退出", style=MUTED))


def print_rule() -> None:
    """打印输入框分隔线"""
    emit(Text("─" * console.width, style=ACCENT_DEEP))


def print_answer(text: str) -> None:
    """打印带圆点的正文段落，按 Markdown 渲染"""
    emit(Text(""))
    emit(Markdown(f"{BULLET} {text}"))


def print_tool(name: str, args: str = "") -> None:
    """打印工具调用行，args 为参数摘要"""
    label = f"{name}({args})" if args else name
    emit(Text.assemble((f"{BULLET} ", ACCENT), (label, "bold")))


def print_result(text: str, failed: bool = False) -> None:
    """打印工具或命令结果行"""
    style = ERROR if failed else MUTED
    emit(Text(f"  {RESULT}  {text}", style=style))


def print_command_list(items: list[tuple[str, str]], selected: str = "") -> None:
    """打印命令或工具列表，selected 项带光标标记"""
    width = max(len(name) for name, _ in items) + 2
    for name, description in items:
        mark = PROMPT if name == selected else " "
        emit(
            Text.assemble(
                (f"  {mark} {name:<{width}}", ACCENT_SOFT if name == selected else ""),
                (description, MUTED),
            )
        )


def print_panel(title: str, lines: list[str]) -> None:
    """打印带标题的信息面板"""
    body = Text("\n".join(lines))
    emit(Panel(body, title=title, title_align="left", border_style=ACCENT, expand=False))


def print_todos(tasks: list[dict[str, str]]) -> None:
    """打印任务清单"""
    for task in tasks:
        status = task.get("status", STATUS_PENDING)
        mark, style = {
            STATUS_COMPLETED: (TODO_DONE, MUTED),
            STATUS_IN_PROGRESS: (TODO_ACTIVE, ACCENT),
        }.get(status, (TODO_PENDING, ""))
        emit(Text(f"  {mark} {task.get('content', '')}", style=style))


def print_turn_end(seconds: float, clock: str) -> None:
    """打印本轮结束标记"""
    emit(Text(""))
    emit(Text(f"{SPARK} 用时 {seconds:.1f}s · 完成 {clock}", style=MUTED))


def print_diff(path: str, old: str, new: str) -> None:
    """打印写入前的差异预览"""
    lines = _diff_lines(path, old, new)
    for line in lines[:MAX_DIFF_LINES]:
        emit(Text(line, style=_diff_style(line)), error=True)
    if len(lines) > MAX_DIFF_LINES:
        emit(Text(f"… 其余 {len(lines) - MAX_DIFF_LINES} 行已省略", style=MUTED), error=True)


def print_changes(changes: list[FileChange]) -> None:
    """打印本轮文件改动：每个文件一段差异与增删行数"""
    if not changes:
        return
    emit(Text(""))
    emit(Text(f"{BULLET} 本轮改动 {len(changes)} 个文件", style="bold"))
    for change in changes:
        body = _diff_lines(change.path, change.old, change.new)[2:]
        added = sum(1 for line in body if line.startswith("+"))
        removed = sum(1 for line in body if line.startswith("-"))
        emit(
            Text.assemble(
                (f"  {change.path}  ", "bold"),
                (f"+{added} ", OK),
                (f"-{removed}", ERROR),
            )
        )
        for line in body[:MAX_DIFF_LINES]:
            emit(Text(f"    {line}", style=_diff_style(line)))
        if len(body) > MAX_DIFF_LINES:
            emit(Text(f"    … 其余 {len(body) - MAX_DIFF_LINES} 行已省略", style=MUTED))


def print_info(text: str) -> None:
    """打印次要信息行"""
    emit(Text(text, style=MUTED))


def print_warn(text: str) -> None:
    """打印警告行"""
    emit(Text(text, style=ERROR), error=True)


def print_confirm(action: str, detail: str) -> None:
    """打印确认面板"""
    body = Text.assemble(
        (f"{action}\n", "bold"),
        (f"{detail}\n\n", MUTED),
        (f"{PROMPT} ", ACCENT),
        ("y 继续    n 取消", ""),
    )
    emit(
        Panel(body, title="需要确认", title_align="left", border_style=ACCENT, expand=False),
        error=True,
    )


def clear_screen() -> None:
    """清屏"""
    if _ui is not None:
        _ui.clear()
        return
    console.clear()


class Thinking:
    """等待模型响应时的思考指示"""

    def __init__(self) -> None:
        self._live: Live | None = None

    def start(self) -> None:
        """开始展示思考指示"""
        if _ui is not None:
            _ui.set_thinking(True)
            return
        if console.is_terminal:
            spinner = Spinner("dots", text="思考中…", style=ACCENT)
            spinner.frames = THINKING_FRAMES
            spinner.interval = THINKING_INTERVAL
            self._live = Live(spinner, console=console, transient=True, refresh_per_second=12.5)
            self._live.start()

    def stop(self) -> None:
        """停止思考指示"""
        if _ui is not None:
            _ui.set_thinking(False)
            return
        if self._live:
            self._live.stop()
            self._live = None


class StreamPrinter:
    """流式正文渲染：界面下增量刷新，直接输出时用 Live 或收尾一次性输出"""

    def __init__(self) -> None:
        self._buffer = ""
        self._live: Live | None = None

    def start(self) -> None:
        """开始接收正文片段"""
        self._buffer = ""
        if _ui is not None:
            _ui.begin_stream()
            return
        console.print()
        if console.is_terminal:
            self._live = Live(console=console, refresh_per_second=12)
            self._live.start()

    def feed(self, text: str) -> None:
        """追加正文片段"""
        self._buffer += text
        if _ui is not None:
            _ui.stream(self._buffer)
            return
        self._refresh()

    def stop(self) -> None:
        """结束流式输出并定型"""
        if not self._buffer:
            return
        if _ui is not None:
            _ui.end_stream()
            self._buffer = ""
            return
        self._refresh()
        if self._live:
            self._live.stop()
            self._live = None
        else:
            print_answer(self._buffer)
        self._buffer = ""

    def _refresh(self) -> None:
        if self._live:
            self._live.update(Markdown(f"{BULLET} {self._buffer}"))
