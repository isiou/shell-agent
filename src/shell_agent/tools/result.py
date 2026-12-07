"""
工具结果封装：统一 JSON 输出
"""

import json


def ok(**kwargs) -> str:
    """成功结果"""
    return json.dumps({"ok": True, **kwargs}, ensure_ascii=False)


def err(message: str, **kwargs) -> str:
    """失败结果"""
    return json.dumps({"ok": False, "error": message, **kwargs}, ensure_ascii=False)
