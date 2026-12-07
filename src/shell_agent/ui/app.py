"""
全屏界面：上方会话输出，底部输入框与状态栏
"""

import asyncio
import io
import threading
from collections.abc import Awaitable, Callable
from typing import Any

from prompt_toolkit.application import Application
from prompt_toolkit.document import Document
from prompt_toolkit.filters import has_focus
from prompt_toolkit.formatted_text import ANSI, FormattedText, to_formatted_text
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import Float, FloatContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.lexers import Lexer
from prompt_toolkit.styles import Style
from prompt_toolkit.widgets import TextArea
from rich.console import Console
from rich.markdown import Markdown

from . import render
from .complete import SlashCompleter, key_bindings

# 界面配色
STYLE = Style.from_dict(
    {
        "output": "bg:#0b1220 #e6edf7",
        "rule": f"fg:{render.ACCENT_DEEP}",
        "input": "bg:#0f1a2e #e6edf7",
        "prompt": f"fg:{render.ACCENT} bold",
        "status": "bg:#111c33 #9fb3d1",
        "status.mark": f"bg:#111c33 fg:{render.ACCENT} bold",
        "status.right": f"bg:#111c33 fg:{render.ACCENT_SOFT}",
        "status.confirm": f"bg:{render.ACCENT_DEEP} #ffffff bold",
        "completion-menu": "bg:#0f1a2e",
        "completion-menu.completion": "bg:#0f1a2e #c7d7f0",
        "completion-menu.completion.current": f"bg:{render.ACCENT_DEEP} #ffffff bold",
        "completion-menu.meta.completion": "bg:#0f1a2e #6f84a8",
        "completion-menu.meta.completion.current": f"bg:{render.ACCENT_DEEP} #d6e4ff",
        "scrollbar.background": "bg:#0b1220",
        "scrollbar.button": f"bg:{render.ACCENT_DEEP}",
    }
)

# 状态栏左侧提示
HINT = "  / 查看命令 · ↑↓ 选择 · → 补齐 · Ctrl+L 清屏"

# 补全菜单最多展示的行数
MENU_MAX_HEIGHT = 10

# 翻页键每次滚动的行数
SCROLL_PAGE = 10

# 滚轮每次滚动的行数
SCROLL_WHEEL = 3


class TranscriptLexer(Lexer):
    """把会话输出按 ANSI 逐行渲染"""

    def __init__(self, lines: Callable[[], list[str]]) -> None:
        self._lines = lines

    def lex_document(self, document: Document) -> Callable[[int], Any]:
        lines = self._lines()

        def get_line(lineno: int) -> Any:
            if lineno < len(lines):
                return to_formatted_text(ANSI(lines[lineno]))
            return []

        return get_line


class ConfirmRequest:
    """等待用户按键的确认请求"""

    def __init__(self, action: str, detail: str) -> None:
        self.action = action
        self.detail = detail
        self.answer = False
        self.event = threading.Event()


class TerminalApp:
    """全屏界面：会话输出区 + 置底输入框 + 状态栏"""

    def __init__(self, status: Callable[[], list[tuple[str, str]]]) -> None:
        self._status = status
        self._chunks: list[str] = []
        self._stream_text = ""
        self._thinking = False
        self._follow = True
        self._confirm: ConfirmRequest | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: list[Callable[[], None]] = []

        self._output = TextArea(
            read_only=True,
            focusable=False,
            wrap_lines=True,
            scrollbar=True,
            lexer=TranscriptLexer(self._lines),
            style="class:output",
        )
        self._input = TextArea(
            multiline=False,
            wrap_lines=False,
            completer=SlashCompleter(),
            complete_while_typing=True,
            prompt=FormattedText([("class:prompt", f"{render.PROMPT} ")]),
            style="class:input",
            accept_handler=self._on_accept,
        )
        # complete_while_typing 只在插入文本时触发，删除走 _text_changed 会清空候选
        # 这里补一次触发，保证删到一半时菜单仍然跟随前缀
        self._input.buffer.on_text_changed += self._recomplete
        self._status_bar = Window(
            content=FormattedTextControl(self._status_text),
            height=1,
            style="class:status",
        )
        self._app: Application[None] = Application(
            layout=Layout(
                FloatContainer(
                    content=HSplit(
                        [
                            self._output,
                            Window(height=1, char="─", style="class:rule"),
                            self._input,
                            Window(height=1, char="─", style="class:rule"),
                            self._status_bar,
                        ]
                    ),
                    floats=[
                        Float(
                            xcursor=True,
                            ycursor=True,
                            content=CompletionsMenu(
                                max_height=MENU_MAX_HEIGHT,
                                scroll_offset=1,
                                extra_filter=has_focus(self._input),
                            ),
                        )
                    ],
                ),
                focused_element=self._input,
            ),
            key_bindings=self._bindings(),
            style=STYLE,
            full_screen=True,
            mouse_support=True,
        )

    # 输出通道

    def emit(self, renderable: Any) -> None:
        """追加一段渲染内容"""
        self._post(lambda: self._append(self._ansi(renderable)))

    def begin_stream(self) -> None:
        """开始一段流式正文"""
        self._post(self._open_stream)

    def stream(self, text: str) -> None:
        """更新流式正文"""
        self._post(lambda: self._update_stream(text))

    def end_stream(self) -> None:
        """结束流式正文并定型"""
        self._post(self._close_stream)

    def set_thinking(self, active: bool) -> None:
        """切换思考指示"""
        self._post(lambda: self._set_thinking(active))

    def clear(self) -> None:
        """清空会话输出"""
        self._post(self._clear)

    def request_confirm(self, action: str, detail: str) -> bool:
        """展示确认请求并阻塞等待按键，供工具线程调用"""
        request = ConfirmRequest(action, detail)
        self._post(lambda: self._open_confirm(request))
        request.event.wait()
        return request.answer

    # 运行

    async def run(self, on_input: Callable[[str], Awaitable[bool]]) -> None:
        """运行界面，逐行把输入交给处理器，返回 False 时退出"""
        self._loop = asyncio.get_running_loop()
        self._handler = on_input
        self._flush()
        await self._app.run_async()

    # 内部实现

    def _bindings(self) -> KeyBindings:
        """全局按键：清屏、翻页、补齐与退出"""
        bindings = key_bindings()

        @bindings.add("c-l")
        def _clear(event) -> None:
            self._clear()

        @bindings.add("pageup")
        def _page_up(event) -> None:
            self.scroll_output(-SCROLL_PAGE)

        @bindings.add("pagedown")
        def _page_down(event) -> None:
            self.scroll_output(SCROLL_PAGE)

        @bindings.add(Keys.ScrollUp)
        def _wheel_up(event) -> None:
            self.scroll_output(-SCROLL_WHEEL)

        @bindings.add(Keys.ScrollDown)
        def _wheel_down(event) -> None:
            self.scroll_output(SCROLL_WHEEL)

        @bindings.add("c-c")
        @bindings.add("c-d")
        def _exit(event) -> None:
            self._app.exit()

        return bindings

    def _on_accept(self, buffer) -> bool:
        """回车提交：确认期间作为应答，其余情况交给处理器"""
        text = buffer.text.strip()
        buffer.reset()
        if self._confirm is not None:
            self._resolve_confirm(text.lower() in {"y", "yes"})
            return False
        if not text:
            return False
        self._echo(text)
        self._submit(text)
        return False

    def _echo(self, text: str) -> None:
        """把用户输入回显到会话输出区"""
        from rich.text import Text

        line = Text.assemble((f"{render.PROMPT} ", render.ACCENT), (text, "bold"))
        self._append(self._ansi(line))

    def _recomplete(self, buffer: Any) -> None:
        """文本变化后重新补全，覆盖删除字符的场景"""
        if self._loop is not None and buffer.text.startswith("/"):
            buffer.start_completion()

    def _submit(self, text: str) -> None:
        """在事件循环中执行输入处理"""
        assert self._loop is not None
        self._loop.create_task(self._dispatch(text))

    async def _dispatch(self, text: str) -> None:
        """处理一行输入，处理器返回 False 时退出界面"""
        keep = await self._handler(text)
        self._flush()
        if not keep:
            self._app.exit()

    def _post(self, action: Callable[[], None]) -> None:
        """把界面更新投递到事件循环线程"""
        if self._loop is None:
            self._pending.append(action)
            return
        self._loop.call_soon_threadsafe(action)

    def _flush(self) -> None:
        """执行启动前累积的界面更新"""
        pending, self._pending = self._pending, []
        for action in pending:
            action()

    def _ansi(self, renderable: Any) -> str:
        """把渲染内容转成 ANSI 文本"""
        width = self._app.output.get_size().columns
        buffer = io.StringIO()
        Console(
            file=buffer,
            force_terminal=True,
            color_system="truecolor",
            width=width,
            soft_wrap=True,
        ).print(renderable)
        return buffer.getvalue()

    def _lines(self) -> list[str]:
        """当前会话输出的行"""
        text = "".join(self._chunks)
        if self._stream_text:
            text += self._ansi(Markdown(f"{render.BULLET} {self._stream_text}"))
        return text.splitlines() or [""]

    def _append(self, text: str) -> None:
        """追加内容并滚动到底部"""
        self._chunks.append(text)
        self._sync()

    def _open_stream(self) -> None:
        """开启流式段"""
        self._stream_text = ""
        self._sync()

    def _update_stream(self, text: str) -> None:
        """刷新流式段内容"""
        self._stream_text = text
        self._sync()

    def _close_stream(self) -> None:
        """把流式段定型为普通内容"""
        text = self._stream_text
        self._stream_text = ""
        if text:
            self._chunks.append(self._ansi(Markdown(f"{render.BULLET} {text}")))
        self._sync()

    def _set_thinking(self, active: bool) -> None:
        """更新思考指示状态"""
        self._thinking = active
        self._app.invalidate()

    def _clear(self) -> None:
        """清空会话输出"""
        self._chunks.clear()
        self._stream_text = ""
        self._sync()

    def _open_confirm(self, request: ConfirmRequest) -> None:
        """展示确认请求并把输入区切到应答模式"""
        self._confirm = request
        self._append(self._ansi(_confirm_panel(request)))
        self._app.invalidate()

    def _resolve_confirm(self, answer: bool) -> None:
        """应答确认请求"""
        request = self._confirm
        if request is None:
            return
        self._confirm = None
        request.answer = answer
        request.event.set()
        self._app.invalidate()

    def _sync(self) -> None:
        """把输出行数同步到缓冲区，跟随底部时滚动到末尾"""
        lines = self._lines()
        text = "\n" * max(len(lines) - 1, 0)
        self._output.buffer.set_document(Document(text, len(text)), bypass_readonly=True)
        if self._follow:
            self._scroll_to_bottom()
        self._app.invalidate()

    def _scroll_to_bottom(self) -> None:
        """把输出区滚到末尾，尚未渲染时跳过"""
        window = self._output.window
        info = window.render_info
        if info is not None:
            window.vertical_scroll = max(info.content_height - info.window_height, 0)

    def scroll_output(self, delta: int) -> None:
        """按行滚动输出区，delta 为负向上，向上滚动后停止跟随底部"""
        window = self._output.window
        info = window.render_info
        if info is None:
            return
        limit = max(info.content_height - info.window_height, 0)
        window.vertical_scroll = min(max(window.vertical_scroll + delta, 0), limit)
        self._follow = window.vertical_scroll >= limit
        self._app.invalidate()

    def _status_text(self) -> FormattedText:
        """状态栏：左侧提示或确认请求，右侧运行状态"""
        if self._confirm is not None:
            left: list[tuple[str, str]] = [
                (
                    "class:status.confirm",
                    f"  需要确认 {self._confirm.action} · 输入 y 回车继续 · n 回车取消",
                )
            ]
        elif self._thinking:
            left = [("class:status.mark", "  ✽ 思考中…")]
        else:
            left = [("class:status", HINT)]
        right = "".join(text for _, text in self._status()).strip()
        width = self._app.output.get_size().columns
        gap = max(width - _plain(left) - len(right) - 2, 1)
        return FormattedText([*left, ("class:status", " " * gap), ("class:status.right", right)])


def _plain(fragments: list[tuple[str, str]]) -> int:
    """片段的可见宽度"""
    return sum(len(text) for _, text in fragments)


def _confirm_panel(request: ConfirmRequest) -> Any:
    """确认面板内容"""
    from rich.panel import Panel
    from rich.text import Text

    body = Text.assemble(
        (f"{request.action}\n", "bold"),
        (f"{request.detail}\n\n", render.MUTED),
        (f"{render.PROMPT} ", render.ACCENT),
        ("输入 y 回车继续    n 回车取消", ""),
    )
    return Panel(
        body,
        title="需要确认",
        title_align="left",
        border_style=render.ACCENT,
        expand=False,
    )
