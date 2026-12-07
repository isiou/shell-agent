"""
输入补全：斜杠命令两级候选与右方向键补齐
"""

from collections.abc import Iterator

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.key_binding import KeyBindings

from ..commands import COMMANDS, arg_candidates


class SlashCompleter(Completer):
    """斜杠命令补全：一级为命令名，带参数的命令再给二级候选"""

    def get_completions(self, document: Document, complete_event: object) -> Iterator[Completion]:
        text = document.text_before_cursor
        if not text.startswith("/"):
            return
        name, _, arg = text.partition(" ")
        if " " not in text:
            for command, description in COMMANDS.items():
                if command.startswith(text):
                    yield Completion(command, start_position=-len(text), display_meta=description)
            return
        for candidate, description in arg_candidates(name):
            if candidate.startswith(arg):
                yield Completion(candidate, start_position=-len(arg), display_meta=description)


def complete_on_right(buffer: Buffer) -> None:
    """右方向键补齐当前候选，未选中时补第一个，无候选时保持光标右移"""
    state = buffer.complete_state
    completion = None
    if state:
        completion = state.current_completion or next(iter(state.completions), None)
    if completion:
        buffer.apply_completion(completion)
    else:
        buffer.cursor_right()


def key_bindings() -> KeyBindings:
    """输入区按键绑定"""
    bindings = KeyBindings()

    @bindings.add("right")
    def _complete(event) -> None:
        complete_on_right(event.current_buffer)

    return bindings
