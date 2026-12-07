"""
模型能力查询：向 OpenAI 兼容接口获取上下文窗口与思考参数支持
"""

import json
import logging
from dataclasses import dataclass
from typing import Any
from urllib.request import Request, urlopen

from ..config import (
    THINKING_HIGH,
    THINKING_LOW,
    THINKING_MEDIUM,
    THINKING_OFF,
    THINKING_PARAM_AUTO,
    THINKING_PARAM_EFFORT,
    THINKING_PARAM_THINKING,
    settings,
)

logger = logging.getLogger(__name__)

# 上下文窗口兜底值
DEFAULT_CONTEXT_WINDOW = 128000

# 响应中可能出现的上下文字段，按可信度排序
CONTEXT_KEYS = ("context_length", "context_window", "max_context_length", "max_input_tokens")

# 响应中声明支持的思考参数
REASONING_PARAMS = (THINKING_PARAM_EFFORT, THINKING_PARAM_THINKING)

# thinking 参数下各等级的思考预算
THINKING_BUDGETS = {THINKING_LOW: 1024, THINKING_MEDIUM: 4096, THINKING_HIGH: 16384}

USER_AGENT = "shell-agent"


@dataclass
class ModelInfo:
    """模型能力：上下文窗口、支持的思考参数与思考等级"""

    context_window: int | None = None
    reasoning_param: str | None = None
    effort_levels: tuple[str, ...] = ()
    default_level: str | None = None


# 最近一次查询到的模型能力
_info: ModelInfo | None = None

# 显式配置的上下文窗口，None 表示尚未记录，0 表示交由提供商决定
_configured: int | None = None

# 最近一次查询到的模型列表
_models: list[tuple[str, str]] | None = None


def _get(path: str) -> dict[str, Any] | None:
    """请求接口并解析 JSON，失败返回 None"""
    url = f"{settings.base_url.rstrip('/')}{path}"
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {settings.api_key}",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urlopen(request, timeout=settings.http_timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except Exception as e:  # noqa: BLE001
        logger.warning("查询模型接口失败: %s (%s)", path, e)
        return None


def _parse(entry: dict[str, Any]) -> ModelInfo:
    """从模型条目中提取上下文窗口、思考参数与思考等级"""
    context = next(
        (entry[key] for key in CONTEXT_KEYS if isinstance(entry.get(key), int)),
        None,
    )
    params = entry.get("supported_parameters") or []
    effort = entry.get("effort") or {}
    levels = tuple(effort.get("supported_levels") or ())
    reasoning = next((param for param in REASONING_PARAMS if param in params), None)
    if not reasoning and levels:
        reasoning = THINKING_PARAM_EFFORT
    return ModelInfo(
        context_window=context,
        reasoning_param=reasoning,
        effort_levels=levels,
        default_level=effort.get("default_level"),
    )


def query_model_info() -> ModelInfo | None:
    """查询当前模型的能力，先取单模型接口，失败再从模型列表中匹配"""
    entry = _get(f"/models/{settings.model_name}")
    if not entry:
        listing = _get("/models") or {}
        items = listing.get("data") or []
        entry = next((item for item in items if item.get("id") == settings.model_name), None)
    if not entry:
        logger.warning("提供商未返回模型信息，请确认模型名称可用: %s", settings.model_name)
        return None
    return _parse(entry)


def _summary(entry: dict[str, Any]) -> str:
    """模型能力摘要：上下文窗口与支持的思考等级"""
    parts = []
    context = next(
        (entry[key] for key in CONTEXT_KEYS if isinstance(entry.get(key), int)),
        None,
    )
    if context:
        parts.append(f"{context} 上下文")
    levels = (entry.get("effort") or {}).get("supported_levels")
    if levels:
        parts.append(f"思考 {'/'.join(levels)}")
    return " · ".join(parts)


def list_models(refresh: bool = False) -> list[tuple[str, str]]:
    """提供商可用模型列表，默认复用上次结果，避免补全时反复请求"""
    global _models

    if _models is None or refresh:
        listing = _get("/models") or {}
        _models = [
            (item["id"], _summary(item)) for item in listing.get("data") or [] if item.get("id")
        ]
    return _models


def refresh() -> None:
    """查询模型能力，未显式配置上下文窗口时按提供商结果回填"""
    global _info, _configured

    if _configured is None:
        _configured = settings.context_window
    _info = query_model_info()
    if _configured <= 0:
        detected = _info.context_window if _info else None
        settings.context_window = detected or DEFAULT_CONTEXT_WINDOW
    logger.info(
        "模型能力: 上下文窗口 %d，思考参数 %s",
        settings.context_window,
        reasoning_param() or "未声明",
    )


def set_context_window(value: int) -> None:
    """手动指定上下文窗口，0 表示恢复由提供商决定"""
    global _configured

    _configured = value
    settings.context_window = value


def context_source() -> str:
    """当前上下文窗口的来源"""
    if _configured is None or _configured <= 0:
        return "提供商" if _info and _info.context_window else "默认值"
    return "手动指定"


def reasoning_param() -> str | None:
    """当前生效的思考参数名，未知时返回 None"""
    if settings.thinking_param != THINKING_PARAM_AUTO:
        return settings.thinking_param
    return _info.reasoning_param if _info else None


def resolve_level() -> str | None:
    """当前生效的思考等级，提供商不支持所配等级时回落到其默认等级"""
    level = settings.thinking_level
    if level == THINKING_OFF:
        return None
    if not _info or not _info.effort_levels or level in _info.effort_levels:
        return level
    logger.warning("提供商不支持思考等级 %s，改用 %s", level, _info.default_level or "关闭")
    return _info.default_level


def thinking_kwargs() -> dict[str, Any]:
    """按生效的思考等级生成模型参数，等级关闭或参数未知时不传"""
    level = resolve_level()
    if not level:
        return {}
    param = reasoning_param()
    if not param:
        logger.warning("提供商未声明思考参数支持，已忽略思考等级: %s", level)
        return {}
    if param == THINKING_PARAM_EFFORT:
        return {"reasoning_effort": level}
    budget = THINKING_BUDGETS.get(level, THINKING_BUDGETS[THINKING_MEDIUM])
    return {"extra_body": {"thinking": {"type": "enabled", "budget_tokens": budget}}}
