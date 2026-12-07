"""Agent 展示测试：结果摘要、参数摘要与流式输出"""

import asyncio

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from shell_agent.agent.session import Session
from shell_agent.agent.stream import result_summary, stream_agent, tool_label

USAGE = {"input_tokens": 1200, "output_tokens": 30, "total_tokens": 1230}


class FakeAgent:
    """按预设事件序列回放的假 Agent"""

    def __init__(self, events):
        self.events = events

    async def astream(self, payload, config, stream_mode):
        assert stream_mode == ["messages", "updates"]
        for event in self.events:
            yield event


def _run(agent, sess):
    """跑完一轮流式输出"""
    return asyncio.run(stream_agent(agent, {"messages": []}, sess.config(), sess))


def _tool_call(name, args, call_id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def testresult_summary():
    assert result_summary(ToolMessage(content='{"ok": true, "count": 2}', tool_call_id="t")) == (
        "2 项",
        False,
    )
    assert result_summary(ToolMessage(content='{"ok": true, "chars": 120}', tool_call_id="t")) == (
        "120 字符",
        False,
    )
    assert result_summary(ToolMessage(content='{"ok": true, "hits": 3}', tool_call_id="t")) == (
        "3 处命中",
        False,
    )
    assert result_summary(ToolMessage(content='{"ok": true}', tool_call_id="t")) == (
        "完成",
        False,
    )
    assert result_summary(
        ToolMessage(content='{"ok": false, "error": "拒绝"}', tool_call_id="t")
    ) == ("失败 · 拒绝", True)


def test_result_summary_handles_plain_text():
    """工具异常或参数校验失败时结果不是 JSON，仍要给出摘要而不是中断"""
    message = ToolMessage(content="Error: ValidationError: missing field path", tool_call_id="t")
    assert result_summary(message) == (
        "失败 · Error: ValidationError: missing field path",
        True,
    )


def testtool_label():
    assert tool_label({"args": {"path": "src/main.py"}}) == "src/main.py"
    assert tool_label({"args": {"command": "echo  hello\nworld"}}) == "echo hello world"
    assert tool_label({"args": {"tasks": [1, 2, 3]}}) == "3 项"
    assert tool_label({"args": {}}) == ""
    assert tool_label({"args": {"path": "a" * 100}}).endswith("…")


def test_stream_agent_shows_tools_and_answer(capsys):
    agent = FakeAgent(
        [
            (
                "updates",
                {"model": {"messages": [_tool_call("read_file", {"path": "a.txt"}, "t1")]}},
            ),
            (
                "updates",
                {
                    "tools": {
                        "messages": [
                            ToolMessage(content='{"ok": true, "chars": 1}', tool_call_id="t1")
                        ]
                    }
                },
            ),
            ("messages", (AIMessageChunk(content="你"), {"langgraph_node": "model"})),
            ("messages", (AIMessageChunk(content="好"), {"langgraph_node": "model"})),
            ("updates", {"model": {"messages": [AIMessage(content="你好")]}}),
        ]
    )

    answer = _run(agent, Session("t1"))
    out = capsys.readouterr().out
    assert answer == "你好"
    assert "● read_file(a.txt)" in out
    assert "⎿  1 字符" in out
    assert "✻ 用时" in out
    assert out.index("● read_file") < out.index("● 你好")


def test_stream_agent_pairs_results_by_call_id(capsys):
    """并行工具调用的结果乱序返回时，仍按调用顺序输出"""
    calls = AIMessage(
        content="",
        tool_calls=[
            {"name": "list_dir", "args": {}, "id": "c0"},
            {"name": "read_file", "args": {}, "id": "c1"},
        ],
    )
    agent = FakeAgent(
        [
            ("updates", {"model": {"messages": [calls]}}),
            (
                "updates",
                {
                    "tools": {
                        "messages": [
                            ToolMessage(content='{"ok": true, "chars": 829}', tool_call_id="c1"),
                            ToolMessage(content='{"ok": true, "count": 21}', tool_call_id="c0"),
                        ]
                    }
                },
            ),
        ]
    )

    _run(agent, Session("t1"))
    out = capsys.readouterr().out
    assert out.index("● list_dir") < out.index("● read_file")
    assert out.index("⎿  21 项") < out.index("⎿  829 字符")


def test_stream_agent_separates_blocks(capsys):
    """正文与工具调用各自成块，块间空行分隔"""
    agent = FakeAgent(
        [
            ("messages", (AIMessageChunk(content="先看看"), {"langgraph_node": "model"})),
            ("updates", {"model": {"messages": [_tool_call("list_dir", {}, "t1")]}}),
        ]
    )

    _run(agent, Session("t1"))
    out = capsys.readouterr().out
    assert "\n● 先看看\n" in out
    assert "\n● list_dir\n" in out


def test_stream_agent_falls_back_to_final_message(capsys):
    agent = FakeAgent([("updates", {"model": {"messages": [AIMessage(content="兜底")]}})])

    answer = _run(agent, Session("t1"))
    assert answer == "兜底"
    assert "● 兜底" in capsys.readouterr().out


def test_stream_agent_tracks_usage():
    agent = FakeAgent(
        [("updates", {"model": {"messages": [AIMessage(content="好", usage_metadata=USAGE)]}})]
    )
    sess = Session("t1")

    _run(agent, sess)

    assert sess.input_tokens == 1200
    assert sess.output_tokens == 30
