"""
终端渲染与流式输出
"""

import ctypes
import os
import sys

# ANSI 颜色
RESET = "\033[0m"
BOLD = "\033[1m"
RED = "\033[31m"
CYAN = "\033[36m"
GRAY = "\033[90m"

# 视觉符号
BULLET = "●"
RESULT = "⎿"

_configured = False


def _enable_windows_vt() -> None:
    """Windows 控制台启用 ANSI 转义序列"""
    kernel32 = vars(ctypes)["windll"].kernel32
    handle = kernel32.GetStdHandle(-11)
    mode = ctypes.c_uint32()
    if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel32.SetConsoleMode(handle, mode.value | 0x0004)


def _supports_color() -> bool:
    global _configured
    if not _configured:
        if os.name == "nt":
            _enable_windows_vt()
        _configured = True
    return sys.stdout.isatty()


def _paint(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if _supports_color() else text


def print_bullet(text: str) -> None:
    """打印带圆点的正文段落"""
    print(f"\n{_paint(BULLET, CYAN)} {text}", flush=True)


def print_tool(name: str) -> None:
    """打印工具调用行"""
    print(f"{_paint(BULLET, CYAN)} {_paint(name, BOLD)}", flush=True)


def print_result(text: str, failed: bool = False) -> None:
    """打印工具结果行"""
    color = RED if failed else GRAY
    print(f"  {_paint(RESULT, color)} {_paint(text, color)}", flush=True)


def print_stream(text: str) -> None:
    """流式输出正文片段"""
    print(text, end="", flush=True)


def print_stream_start() -> None:
    """流式正文开始，输出圆点前缀"""
    print(f"\n{_paint(BULLET, CYAN)} ", end="", flush=True)


def print_stream_end() -> None:
    """流式正文结束，补换行"""
    print(flush=True)
