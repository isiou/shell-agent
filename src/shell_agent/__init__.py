"""shell-agent: 基于 LangChain 的本地多轮 Shell Agent。"""

from .config import settings
from .main import build_agent, main
from .tools import ALL_TOOLS, list_dir, read_file, run_shell, search_files, write_file

__all__ = [
    "settings",
    "build_agent",
    "main",
    "ALL_TOOLS",
    "list_dir",
    "read_file",
    "search_files",
    "write_file",
    "run_shell",
]
__version__ = "0.1.0"
