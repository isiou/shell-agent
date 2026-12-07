"""工具层：内置工具与权限护栏"""

from .changes import take_changes
from .files import grep_files, list_dir, read_file, search_files
from .guard import guard_external
from .shell import run_shell
from .todo import todo_write
from .web import web_fetch
from .write import edit_file, write_file

ALL_TOOLS = [
    list_dir,
    read_file,
    search_files,
    grep_files,
    web_fetch,
    todo_write,
    write_file,
    edit_file,
    run_shell,
]

__all__ = [
    "ALL_TOOLS",
    "guard_external",
    "take_changes",
    "list_dir",
    "read_file",
    "search_files",
    "grep_files",
    "web_fetch",
    "todo_write",
    "write_file",
    "edit_file",
    "run_shell",
]
