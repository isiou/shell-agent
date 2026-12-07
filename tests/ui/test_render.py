"""渲染测试：欢迎头、输入框、动作块、思考指示与差异预览"""

import io
import re

from rich.console import Console

from shell_agent.ui import render


def _plain(text: str) -> str:
    """去掉 ANSI 转义序列"""
    return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)


def test_print_welcome(capsys):
    render.print_welcome("shell-agent", "0.2.0", "deepseek-chat", "default", "/work")
    out = _plain(capsys.readouterr().out)
    assert "shell-agent v0.2.0" in out
    assert "deepseek-chat · default 模式" in out
    assert "/work" in out
    assert "/help 查看命令" in out
    assert "/status 查看状态" in out
    assert "/exit 退出" in out


def test_print_tool_shows_args(capsys):
    render.print_tool("read_file", "a.txt")
    assert "● read_file(a.txt)" in capsys.readouterr().out


def test_print_tool_without_args(capsys):
    render.print_tool("list_dir")
    assert "● list_dir\n" in capsys.readouterr().out


def test_print_result_marks_failure(capsys):
    render.print_result("失败 · 拒绝", failed=True)
    assert "⎿  失败 · 拒绝" in capsys.readouterr().out


def test_print_command_list_marks_selected(capsys):
    render.print_command_list([("default", "全部确认"), ("plan", "只读")], selected="plan")
    out = capsys.readouterr().out
    assert "❯ plan" in out
    assert "  default" in out


def test_print_panel(capsys):
    render.print_panel("状态", ["模型: deepseek-chat", "会话: t1"])
    out = capsys.readouterr().out
    assert "状态" in out
    assert "模型: deepseek-chat" in out


def test_print_turn_end(capsys):
    render.print_turn_end(3.24, "16:17")
    assert "✻ 用时 3.2s · 完成 16:17" in capsys.readouterr().out


def test_print_confirm_panel(capsys):
    render.print_confirm("编辑文件", "/work/a.txt")
    err = capsys.readouterr().err
    assert "需要确认" in err
    assert "编辑文件" in err
    assert "y 继续" in err


def test_print_todos(capsys):
    render.print_todos(
        [
            {"content": "已完成", "status": render.STATUS_COMPLETED},
            {"content": "进行中", "status": render.STATUS_IN_PROGRESS},
            {"content": "待办", "status": render.STATUS_PENDING},
        ]
    )
    out = capsys.readouterr().out
    assert "☒ 已完成" in out
    assert "▸ 进行中" in out
    assert "☐ 待办" in out


def test_print_diff_goes_to_stderr(capsys):
    render.print_diff("a.txt", "old\n", "new\n")
    err = capsys.readouterr().err
    assert "--- a/a.txt" in err
    assert "+++ b/a.txt" in err
    assert "-old" in err
    assert "+new" in err


def test_print_diff_truncates_long_diff(capsys):
    old = "\n".join(str(i) for i in range(200))
    render.print_diff("a.txt", old, "")
    err = capsys.readouterr().err
    assert "已省略" in err


def test_print_changes_summarizes_files(capsys):
    render.print_changes(
        [
            render.FileChange("a.txt", "old\n", "new\n"),
            render.FileChange("b.txt", "", "added\n"),
        ]
    )
    out = capsys.readouterr().out
    assert "本轮改动 2 个文件" in out
    assert "a.txt  +1 -1" in out
    assert "b.txt  +1 -0" in out
    assert "-old" in out
    assert "+new" in out


def test_print_changes_truncates_long_diff(capsys):
    old = "\n".join(str(i) for i in range(200))
    render.print_changes([render.FileChange("a.txt", old, "")])
    assert "已省略" in capsys.readouterr().out


def test_print_changes_without_changes(capsys):
    render.print_changes([])
    assert capsys.readouterr().out == ""


def test_stream_printer_falls_back_without_terminal(capsys):
    printer = render.StreamPrinter()
    printer.start()
    printer.feed("你好")
    printer.stop()
    assert "● 你好" in capsys.readouterr().out


def test_stream_printer_renders_markdown_in_terminal(monkeypatch):
    buffer = io.StringIO()
    monkeypatch.setattr(render, "console", Console(file=buffer, force_terminal=True, width=80))
    printer = render.StreamPrinter()

    printer.start()
    printer.feed("这是**加粗**文本\n\n")
    printer.feed("- 列表项\n")
    printer.stop()

    plain = _plain(buffer.getvalue())
    assert "● 这是加粗文本" in plain
    assert "列表项" in plain


def test_stream_printer_ignores_empty_stream(capsys):
    printer = render.StreamPrinter()
    printer.start()
    printer.stop()
    assert capsys.readouterr().out.strip() == ""


def test_thinking_silent_without_terminal(capsys):
    thinking = render.Thinking()
    thinking.start()
    thinking.stop()
    assert capsys.readouterr().out == ""


def test_thinking_animates_in_terminal(monkeypatch):
    """终端下应启动 spinner，停止后因 transient 擦除输出"""
    buffer = io.StringIO()
    monkeypatch.setattr(render, "console", Console(file=buffer, force_terminal=True, width=60))
    thinking = render.Thinking()

    thinking.start()
    live = thinking._live
    assert live is not None
    assert live.transient is True
    spinner = live.renderable.renderables[0]
    assert str(spinner.text) == "思考中…"
    assert list(spinner.frames) == render.THINKING_FRAMES

    thinking.stop()

    assert thinking._live is None
    assert buffer.getvalue() == ""
