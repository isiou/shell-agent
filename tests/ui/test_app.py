"""界面测试：补全菜单挂载、清屏按键与输入提交"""

import asyncio

import pytest
from prompt_toolkit.application.current import create_app_session, set_app
from prompt_toolkit.input import DummyInput
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout.containers import FloatContainer
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.output import DummyOutput

from shell_agent.ui.app import TerminalApp


@pytest.fixture
def app():
    """在无终端会话中构造界面并绑定为当前应用"""
    with create_app_session(input=DummyInput(), output=DummyOutput()):
        instance = TerminalApp(lambda: [("", "状态")])
        with set_app(instance._app):
            yield instance


def _in_loop(action):
    """在事件循环内执行，补全需要 create_background_task"""

    async def _run():
        result = action()
        if asyncio.iscoroutine(result):
            await result
        await asyncio.sleep(0.05)
        return result

    return asyncio.run(_run())


def _floats(app: TerminalApp) -> list:
    """根容器上的浮层列表"""
    root = app._app.layout.container
    assert isinstance(root, FloatContainer)
    return root.floats


def test_completion_menu_is_mounted(app):
    """补全候选必须挂到浮层上，否则界面上看不到任何提示"""
    floats = _floats(app)

    assert len(floats) == 1
    assert isinstance(floats[0].content, CompletionsMenu)
    assert floats[0].xcursor and floats[0].ycursor


def test_completion_menu_shows_candidates(app):
    """输入 / 后菜单可见且候选来自斜杠命令"""
    _in_loop(lambda: app._input.buffer.insert_text("/"))
    state = app._input.buffer.complete_state

    assert state is not None
    assert len(state.completions) > 0
    assert _floats(app)[0].content.filter()


def test_completion_menu_hidden_without_candidates(app):
    """无候选时菜单不应显示"""
    assert not _floats(app)[0].content.filter()


def test_ctrl_l_clears_output(app):
    """Ctrl+L 清空会话输出，而不是只重绘"""
    app._append("第一条历史\n")
    app._append("第二条历史\n")
    assert len(app._lines()) == 2

    app._clear()

    assert app._lines() == [""]


def test_ctrl_l_overrides_default_binding(app):
    """应用级 c-l 绑定必须覆盖 prompt_toolkit 默认的 clear-screen"""
    bindings = list(app._app.key_bindings.get_bindings_for_keys((Keys.ControlL,)))

    assert [getattr(b.handler, "__name__", "") for b in bindings] == ["_clear"]


def test_selecting_candidate_fills_buffer(app):
    """上下键选中候选后回车提交的是完整命令"""
    _in_loop(lambda: app._input.buffer.insert_text("/m"))
    _in_loop(lambda: app._input.buffer.complete_next())

    assert app._input.buffer.text == "/mode"


def test_deleting_reopens_completion(app):
    """删除字符后应重新补全，而不是让菜单消失"""

    def _act():
        app._input.buffer.insert_text("/clear")
        app._input.buffer.delete_before_cursor(1)

    _in_loop(_act)
    state = app._input.buffer.complete_state

    assert app._input.buffer.text == "/clea"
    assert state is not None
    assert [item.text for item in state.completions] == ["/clear"]


def test_deleting_to_non_slash_hides_menu(app):
    """删到不再是斜杠命令时不应再给候选"""

    def _act():
        app._input.buffer.insert_text("/clear")
        for _ in range(6):
            app._input.buffer.delete_before_cursor(1)

    _in_loop(_act)

    assert app._input.buffer.text == ""
    assert app._input.buffer.complete_state is None


def test_submitted_input_is_echoed(app):
    """用户输入需要回显到会话输出区"""
    app._echo("帮我看看这个文件")

    assert "帮我看看这个文件" in app._lines()[0]


def test_mouse_support_enabled(app):
    """滚轮翻页依赖终端鼠标报告，必须开启"""
    assert app._app.mouse_support()


def test_wheel_and_page_bindings_override_defaults(app):
    """滚轮与翻页键须绑到输出区滚动，而非默认的上下键"""
    expected = {
        Keys.ScrollUp: "_wheel_up",
        Keys.ScrollDown: "_wheel_down",
        Keys.PageUp: "_page_up",
        Keys.PageDown: "_page_down",
    }
    for key, handler in expected.items():
        bindings = [b for b in app._app.key_bindings.get_bindings_for_keys((key,)) if b.filter()]
        assert [getattr(b.handler, "__name__", "") for b in bindings] == [handler]


def _render(app: TerminalApp) -> None:
    """强制渲染一次，让输出区拿到 render_info"""
    _in_loop(lambda: app._app.renderer.render(app._app, app._app.layout))


def test_scrolling_up_stops_following(app):
    """向上滚动后停止跟随底部，新内容不打断阅读"""
    for index in range(60):
        app._append(f"第 {index} 行\n")
    _render(app)
    window = app._output.window

    app.scroll_output(-10)

    assert window.vertical_scroll < window.render_info.content_height
    assert app._follow is False

    app._append("新内容\n")

    assert window.vertical_scroll == 14
    assert app._follow is False


def test_scrolling_to_bottom_resumes_follow(app):
    """滚回底部后恢复跟随"""
    for index in range(60):
        app._append(f"第 {index} 行\n")
    _render(app)
    window = app._output.window
    app.scroll_output(-100)
    assert app._follow is False

    app.scroll_output(1000)
    info = window.render_info

    assert window.vertical_scroll == info.content_height - info.window_height
    assert app._follow is True


def test_scrolling_is_clamped_to_content(app):
    """滚动位置不得越界"""
    app._append("只有一行\n")
    _render(app)

    app.scroll_output(-100)
    assert app._output.window.vertical_scroll == 0

    app.scroll_output(1000)
    assert app._output.window.vertical_scroll == 0
