"""补全测试：斜杠命令两级候选与右方向键补齐"""

from types import SimpleNamespace

from prompt_toolkit.completion import Completion
from prompt_toolkit.document import Document

from shell_agent.commands import COMMANDS
from shell_agent.ui.complete import SlashCompleter, complete_on_right


def _completions(text: str) -> list[str]:
    """给定已输入文本，返回候选"""
    document = Document(text, len(text))
    return [item.text for item in SlashCompleter().get_completions(document, None)]


def test_slash_lists_all_commands():
    assert _completions("/") == list(COMMANDS)


def test_prefix_filters_candidates():
    assert _completions("/u") == ["/usage"]
    assert _completions("/m") == ["/mode", "/model", "/mcp"]


def test_unknown_prefix_has_no_candidate():
    assert _completions("/zzz") == []


def test_ignores_non_slash_input():
    assert _completions("hello") == []


def test_second_level_lists_mode_arguments():
    assert _completions("/mode ") == ["default", "auto-edit", "plan", "yolo"]


def test_second_level_filters_argument():
    assert _completions("/mode a") == ["auto-edit"]
    assert _completions("/thinking h") == ["high"]


def test_second_level_ignores_command_without_arguments():
    assert _completions("/help ") == []


class FakeBuffer:
    """记录补齐动作的假缓冲区"""

    def __init__(self, completions=None, current=None):
        self.complete_state = (
            SimpleNamespace(completions=completions or [], current_completion=current)
            if completions is not None or current is not None
            else None
        )
        self.applied = None
        self.moved = False

    def apply_completion(self, completion):
        self.applied = completion

    def cursor_right(self):
        self.moved = True


def test_right_applies_current_completion():
    buffer = FakeBuffer([Completion("/usage", 0)], Completion("/usage", 0))

    complete_on_right(buffer)

    assert buffer.applied.text == "/usage"
    assert buffer.moved is False


def test_right_applies_first_when_unselected():
    buffer = FakeBuffer([Completion("/mode", 0), Completion("/model", 0)])

    complete_on_right(buffer)

    assert buffer.applied.text == "/mode"


def test_right_moves_cursor_without_candidates():
    buffer = FakeBuffer()

    complete_on_right(buffer)

    assert buffer.applied is None
    assert buffer.moved is True
