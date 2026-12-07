"""
权限与安全护栏：路径沙箱、危险命令黑名单、人工确认与地址拦截
"""

import ipaddress
import logging
import re
import socket
from collections.abc import Callable
from pathlib import Path

from ..config import MODE_AUTO_EDIT, settings
from ..ui import render

logger = logging.getLogger(__name__)

# 危险命令黑名单
DANGEROUS_PATTERNS = [
    r"\brm\s+-rf\b",
    r"\brm\s+-fr\b",
    r"\bformat\s+[a-z]:",
    r"\bdel\s+/[sfq]\b",
    r"\brd\s+/s\b",
    r"\brmdir\s+/s\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r":\(\)\s*\{.*\};\s*:",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bdiskpart\b",
    r"\breg\s+delete\b",
    r"\bRemove-Item\b.*-Recurse.*-Force",
    r"\bClear-Disk\b",
    r"\bInitialize-Disk\b",
]

# 搜索时跳过的目录
SKIP_DIRS = {
    ".git",
    ".venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "node_modules",
    "build",
    "dist",
}

# 确认类型
KIND_WRITE = "write"
KIND_EXEC = "exec"

# 界面提供的确认入口，None 表示直接在终端询问
_confirm_hook: Callable[[str, str], bool] | None = None


def set_confirm_hook(hook: Callable[[str, str], bool] | None) -> None:
    """把人工确认交给界面处理，None 恢复终端询问"""
    global _confirm_hook

    _confirm_hook = hook


def resolve(path: str) -> Path:
    """将用户路径解析为绝对路径，并限制在工作目录内"""
    p = Path(path)
    if not p.is_absolute():
        p = settings.work_dir / p
    p = p.resolve()
    if settings.full_access:
        return p
    try:
        p.relative_to(settings.work_dir)
    except ValueError:
        raise PermissionError(f"路径超出允许的工作目录范围: {settings.work_dir}") from None
    return p


def display(path: Path) -> str:
    """展示用路径，工作目录内则取相对路径"""
    try:
        return str(path.relative_to(settings.work_dir))
    except ValueError:
        return str(path)


def mode_block(action: str) -> str | None:
    """plan 模式下拒绝写与执行类操作"""
    if settings.read_only:
        return (
            f"当前为 {settings.mode} 模式（只读），已拒绝{action}，请先给出方案并等待用户切换模式"
        )
    return None


def confirm(action: str, detail: str, kind: str) -> bool:
    """写或执行类操作的人工确认，提示走 stderr"""
    if settings.full_access or (kind == KIND_WRITE and settings.mode == MODE_AUTO_EDIT):
        return True
    if _confirm_hook is not None:
        granted = _confirm_hook(action, detail)
        logger.info("人工确认%s: %s", "通过" if granted else "拒绝", action)
        return granted
    render.print_confirm(action, detail)
    try:
        answer = input(f"{render.PROMPT} ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        logger.info("确认被中断，视为取消: %s", action)
        return False
    granted = answer in {"y", "yes"}
    logger.info("人工确认%s: %s", "通过" if granted else "拒绝", action)
    return granted


def confirm_change(action: str, target: Path, old: str, new: str) -> bool:
    """写入前预览差异并请求确认"""
    render.print_diff(display(target), old, new)
    return confirm(action, str(target), KIND_WRITE)


def guard_external(name: str) -> str | None:
    """外部工具调用前的护栏：plan 模式拒绝，其余模式一律需人工确认"""
    blocked = mode_block(f"调用 {name}")
    if blocked:
        return blocked
    if not confirm("调用外部工具", name, KIND_EXEC):
        return "用户取消了该操作"
    return None


def is_dangerous(command: str) -> str | None:
    """命中危险命令黑名单时返回命中模式"""
    if settings.full_access:
        return None
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command, flags=re.IGNORECASE):
            return pattern
    return None


def is_skipped(path: Path) -> bool:
    """路径落在忽略目录内则跳过"""
    return any(part in SKIP_DIRS for part in path.parts)


def blocked_host(host: str) -> str | None:
    """本机与内网地址拦截，避免借助抓取探测内网"""
    if settings.full_access:
        return None
    if not host:
        return "缺少主机名"
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return f"指向本机或内网地址 {ip}"
    return None
