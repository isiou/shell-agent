"""
事件钩子：在会话与工具调用前后执行外部命令
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# 支持的事件
EVENTS = ("SessionStart", "SessionEnd", "PreToolUse", "PostToolUse")

# 钩子默认超时（秒）
DEFAULT_TIMEOUT = 10

# 阻断工具调用的退出码
BLOCK_EXIT_CODE = 2


@dataclass
class HookResult:
    """钩子执行结果"""

    blocked: bool = False
    reason: str = ""
    output: str = ""


async def _run_command(command: str, payload: dict[str, Any], timeout: float) -> tuple[int, str]:
    """执行钩子命令，载荷以 JSON 写入 stdin，输出合并 stdout 与 stderr"""
    process = await asyncio.create_subprocess_shell(
        command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        stdout, _ = await asyncio.wait_for(
            process.communicate(json.dumps(payload, ensure_ascii=False).encode("utf-8")),
            timeout=timeout,
        )
    except TimeoutError:
        process.kill()
        await process.wait()
        logger.warning("钩子执行超时: %s", command)
        return 0, ""
    return process.returncode or 0, stdout.decode("utf-8", errors="replace")


class HookRunner:
    """按事件与工具名匹配并执行钩子命令"""

    def __init__(self, hooks: dict[str, list[dict[str, Any]]]) -> None:
        self.hooks = hooks

    def entries(self, event: str, name: str = "") -> list[dict[str, Any]]:
        """匹配事件与工具名的钩子条目"""
        matched = []
        for entry in self.hooks.get(event) or []:
            pattern = entry.get("matcher") or ""
            if name and pattern and not re.search(pattern, name):
                continue
            matched.append(entry)
        return matched

    async def run(self, event: str, payload: dict[str, Any], name: str = "") -> HookResult:
        """依次执行匹配的钩子，退出码 2 视为阻断"""
        result = HookResult()
        for entry in self.entries(event, name):
            command = entry.get("command")
            if not command:
                continue
            code, output = await _run_command(
                command,
                payload,
                entry.get("timeout") or DEFAULT_TIMEOUT,
            )
            result.output += output
            if code == BLOCK_EXIT_CODE:
                result.blocked = True
                result.reason = output.strip() or f"钩子阻断: {command}"
                logger.warning("钩子阻断: %s (%s)", event, command)
                break
        return result
