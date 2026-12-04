"""冒烟测试：验证包可导入、工具行为、危险命令拦截、路径约束。"""

import json

from shell_agent import __version__
from shell_agent.config import settings
from shell_agent.tools import _is_dangerous, list_dir, read_file, run_shell, write_file


def test_version():
    assert __version__ == "0.1.0"


def test_dangerous_detection():
    assert _is_dangerous("rm -rf /") is not None
    assert _is_dangerous("format c:") is not None
    assert _is_dangerous("echo hello") is None


def test_run_shell_blocks_dangerous():
    result = json.loads(run_shell.invoke({"command": "rm -rf /"}))
    assert result["ok"] is False
    assert "拦截" in result["error"]


def test_run_shell_safe_command(monkeypatch):
    monkeypatch.setattr(settings, "require_confirmation", False)
    result = json.loads(run_shell.invoke({"command": "echo hello"}))
    assert result["ok"] is True
    assert "hello" in result["stdout"]


def test_list_dir():
    result = json.loads(list_dir.invoke({"path": "."}))
    assert result["ok"] is True
    assert result["count"] >= 1


def test_write_and_read_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "require_confirmation", False)
    w = json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))
    assert w["ok"] is True
    r = json.loads(read_file.invoke({"path": "a.txt"}))
    assert r["ok"] is True
    assert r["content"] == "hi"


def test_path_escape_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    result = json.loads(read_file.invoke({"path": "../../etc/passwd"}))
    assert result["ok"] is False

