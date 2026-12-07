"""模型能力查询测试：接口解析、上下文窗口回填与思考参数生成"""

import pytest

from shell_agent.config import (
    THINKING_HIGH,
    THINKING_LOW,
    THINKING_OFF,
    THINKING_PARAM_AUTO,
    THINKING_PARAM_EFFORT,
    THINKING_PARAM_THINKING,
    settings,
)
from shell_agent.model import provider

OPENROUTER_ENTRY = {
    "id": "deepseek-chat",
    "context_length": 200000,
    "supported_parameters": ["temperature", "reasoning_effort"],
}

# 提供商实际返回的结构：context_window + effort 等级声明
EFFORT_ENTRY = {
    "id": "deepseek-chat",
    "context_window": 1048576,
    "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"},
}

PLAIN_ENTRY = {"id": "deepseek-chat", "object": "model"}


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    """每次用例前清空已查询到的模型能力，并固定模型名"""
    monkeypatch.setattr(provider, "_info", None)
    monkeypatch.setattr(provider, "_configured", None)
    monkeypatch.setattr(provider, "_models", None)
    monkeypatch.setattr(settings, "model_name", "deepseek-chat")
    monkeypatch.setattr(settings, "context_window", 0)
    monkeypatch.setattr(settings, "thinking_level", THINKING_OFF)
    monkeypatch.setattr(settings, "thinking_param", THINKING_PARAM_AUTO)


def _stub_get(monkeypatch, responses):
    """用预设响应替换接口请求"""
    monkeypatch.setattr(provider, "_get", lambda path: responses.get(path))


def test_parse_context_and_reasoning(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": OPENROUTER_ENTRY})

    info = provider.query_model_info()

    assert info is not None
    assert info.context_window == 200000
    assert info.reasoning_param == THINKING_PARAM_EFFORT


def test_parse_without_capabilities(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": PLAIN_ENTRY})

    info = provider.query_model_info()

    assert info is not None
    assert info.context_window is None
    assert info.reasoning_param is None
    assert info.effort_levels == ()


def test_parse_effort_levels(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": EFFORT_ENTRY})

    info = provider.query_model_info()

    assert info is not None
    assert info.context_window == 1048576
    assert info.reasoning_param == THINKING_PARAM_EFFORT
    assert info.effort_levels == ("low", "high", "max")
    assert info.default_level == "high"


def test_query_falls_back_to_model_list(monkeypatch):
    _stub_get(
        monkeypatch,
        {
            "/models/deepseek-chat": None,
            "/models": {"data": [{"id": "other"}, OPENROUTER_ENTRY]},
        },
    )

    info = provider.query_model_info()

    assert info is not None
    assert info.context_window == 200000


def test_query_returns_none_when_unreachable(monkeypatch):
    _stub_get(monkeypatch, {})

    assert provider.query_model_info() is None


def test_refresh_fills_context_window(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": OPENROUTER_ENTRY})

    provider.refresh()

    assert settings.context_window == 200000


def test_refresh_falls_back_to_default(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": PLAIN_ENTRY})

    provider.refresh()

    assert settings.context_window == provider.DEFAULT_CONTEXT_WINDOW


def test_explicit_context_window_wins(monkeypatch):
    monkeypatch.setattr(settings, "context_window", 64000)
    _stub_get(monkeypatch, {"/models/deepseek-chat": OPENROUTER_ENTRY})

    provider.refresh()

    assert settings.context_window == 64000


def test_thinking_off_sends_nothing(monkeypatch):
    monkeypatch.setattr(provider, "_info", provider.ModelInfo(200000, THINKING_PARAM_EFFORT))

    assert provider.thinking_kwargs() == {}


def test_thinking_uses_reasoning_effort(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", THINKING_LOW)
    monkeypatch.setattr(provider, "_info", provider.ModelInfo(200000, THINKING_PARAM_EFFORT))

    assert provider.thinking_kwargs() == {"reasoning_effort": THINKING_LOW}


def test_thinking_uses_budget(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", THINKING_HIGH)
    monkeypatch.setattr(provider, "_info", provider.ModelInfo(200000, THINKING_PARAM_THINKING))

    kwargs = provider.thinking_kwargs()

    assert kwargs["extra_body"]["thinking"]["type"] == "enabled"
    assert kwargs["extra_body"]["thinking"]["budget_tokens"] == 16384


def test_explicit_param_overrides_provider(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", THINKING_LOW)
    monkeypatch.setattr(settings, "thinking_param", THINKING_PARAM_EFFORT)
    monkeypatch.setattr(provider, "_info", provider.ModelInfo(200000, THINKING_PARAM_THINKING))

    assert provider.reasoning_param() == THINKING_PARAM_EFFORT
    assert provider.thinking_kwargs() == {"reasoning_effort": THINKING_LOW}


def test_unknown_param_sends_nothing(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", THINKING_LOW)
    monkeypatch.setattr(provider, "_info", provider.ModelInfo(200000, None))

    assert provider.reasoning_param() is None
    assert provider.thinking_kwargs() == {}


def test_supported_level_passes_through(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", THINKING_HIGH)
    monkeypatch.setattr(
        provider,
        "_info",
        provider.ModelInfo(1048576, THINKING_PARAM_EFFORT, ("low", "high", "max"), "high"),
    )

    assert provider.resolve_level() == THINKING_HIGH
    assert provider.thinking_kwargs() == {"reasoning_effort": THINKING_HIGH}


def test_unsupported_level_falls_back_to_default(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", "medium")
    monkeypatch.setattr(
        provider,
        "_info",
        provider.ModelInfo(1048576, THINKING_PARAM_EFFORT, ("low", "high", "max"), "high"),
    )

    assert provider.resolve_level() == "high"
    assert provider.thinking_kwargs() == {"reasoning_effort": "high"}


def test_unsupported_level_without_default_disables(monkeypatch):
    monkeypatch.setattr(settings, "thinking_level", "medium")
    monkeypatch.setattr(
        provider,
        "_info",
        provider.ModelInfo(1048576, THINKING_PARAM_EFFORT, ("low", "high"), None),
    )

    assert provider.resolve_level() is None
    assert provider.thinking_kwargs() == {}


def test_list_models(monkeypatch):
    _stub_get(
        monkeypatch,
        {"/models": {"data": [EFFORT_ENTRY, {"id": "b"}, {"noid": 1}]}},
    )

    assert provider.list_models() == [
        ("deepseek-chat", "1048576 上下文 · 思考 low/high/max"),
        ("b", ""),
    ]


def test_list_models_without_response(monkeypatch):
    _stub_get(monkeypatch, {})

    assert provider.list_models() == []


def test_context_source_reports_origin(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": EFFORT_ENTRY})

    provider.refresh()

    assert provider.context_source() == "提供商"

    provider.set_context_window(64000)

    assert provider.context_source() == "手动指定"
    assert settings.context_window == 64000


def test_context_source_default_when_unknown(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": PLAIN_ENTRY})

    provider.refresh()

    assert provider.context_source() == "默认值"


def test_model_switch_reresolves_context(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": EFFORT_ENTRY})
    provider.refresh()
    assert settings.context_window == 1048576

    monkeypatch.setattr(settings, "model_name", "other")
    _stub_get(monkeypatch, {"/models/other": OPENROUTER_ENTRY})
    provider.refresh()

    assert settings.context_window == 200000


def test_manual_context_survives_model_switch(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": EFFORT_ENTRY})
    provider.refresh()
    provider.set_context_window(64000)

    monkeypatch.setattr(settings, "model_name", "other")
    _stub_get(monkeypatch, {"/models/other": OPENROUTER_ENTRY})
    provider.refresh()

    assert settings.context_window == 64000


def test_reset_to_auto_reresolves(monkeypatch):
    _stub_get(monkeypatch, {"/models/deepseek-chat": EFFORT_ENTRY})
    provider.refresh()
    provider.set_context_window(64000)

    provider.set_context_window(0)
    provider.refresh()

    assert settings.context_window == 1048576
