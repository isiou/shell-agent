"""工具测试：正常路径、异常路径、安全拦截与权限模式"""

import json

import pytest

from shell_agent.config import MODE_AUTO_EDIT, MODE_PLAN, MODE_YOLO, settings
from shell_agent.tools import (
    edit_file,
    grep_files,
    list_dir,
    read_file,
    run_shell,
    search_files,
    take_changes,
    todo_write,
    web_fetch,
    write_file,
)
from shell_agent.tools.guard import is_dangerous


@pytest.fixture
def work_dir(tmp_path, monkeypatch):
    """把工作目录指向临时路径"""
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    return tmp_path


@pytest.fixture
def allow(monkeypatch):
    """人工确认一律通过"""
    monkeypatch.setattr("builtins.input", lambda *_: "y")


def _no_input(*_):
    raise AssertionError("该模式下不应请求人工确认")


def test_dangerous_detection():
    assert is_dangerous("rm -rf /") is not None
    assert is_dangerous("format c:") is not None
    assert is_dangerous("echo hello") is None


def test_run_shell_blocks_dangerous(work_dir):
    result = json.loads(run_shell.invoke({"command": "rm -rf /"}))
    assert result["ok"] is False
    assert "拦截" in result["error"]


def test_run_shell_safe_command(work_dir, allow):
    result = json.loads(run_shell.invoke({"command": "echo hello"}))
    assert result["ok"] is True
    assert "hello" in result["stdout"]


def test_run_shell_respects_denial(work_dir, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    result = json.loads(run_shell.invoke({"command": "echo hello"}))
    assert result["ok"] is False
    assert "取消" in result["error"]


def test_list_dir(work_dir):
    (work_dir / "sub").mkdir()
    (work_dir / "a.txt").write_text("hi", encoding="utf-8")
    result = json.loads(list_dir.invoke({"path": "."}))
    assert result["ok"] is True
    assert result["count"] == 2
    assert [entry["name"] for entry in result["entries"]] == ["sub", "a.txt"]


def test_write_and_read_file(work_dir, allow, capsys):
    written = json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))
    assert written["ok"] is True
    assert written["bytes"] == 2
    read = json.loads(read_file.invoke({"path": "a.txt"}))
    assert read["ok"] is True
    assert read["content"] == "hi"
    assert read["chars"] == 2
    assert "需要确认" in capsys.readouterr().err


def test_write_file_previews_diff(work_dir, allow, capsys):
    json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))
    assert "+hi" in capsys.readouterr().err


def test_write_file_requires_overwrite(work_dir, allow):
    write_file.invoke({"path": "a.txt", "content": "hi"})
    result = json.loads(write_file.invoke({"path": "a.txt", "content": "again"}))
    assert result["ok"] is False
    assert "overwrite" in result["error"]


def test_write_file_denied_by_user(work_dir, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    result = json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))
    assert result["ok"] is False
    assert not (work_dir / "a.txt").exists()


def test_edit_file_replaces_once(work_dir, allow):
    (work_dir / "a.py").write_text("x = 1\ny = 1\n", encoding="utf-8")
    result = json.loads(
        edit_file.invoke({"path": "a.py", "old_string": "x = 1", "new_string": "x = 2"})
    )
    assert result["ok"] is True
    assert result["replacements"] == 1
    assert (work_dir / "a.py").read_text(encoding="utf-8") == "x = 2\ny = 1\n"


def test_edit_file_without_match(work_dir, allow):
    (work_dir / "a.py").write_text("x = 1\n", encoding="utf-8")
    result = json.loads(
        edit_file.invoke({"path": "a.py", "old_string": "z = 1", "new_string": "z = 2"})
    )
    assert result["ok"] is False
    assert "未找到" in result["error"]


def test_edit_file_rejects_ambiguous_match(work_dir, allow):
    (work_dir / "a.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
    result = json.loads(
        edit_file.invoke({"path": "a.py", "old_string": "x = 1", "new_string": "x = 2"})
    )
    assert result["ok"] is False
    assert result["matches"] == 2


def test_edit_file_replace_all(work_dir, allow):
    (work_dir / "a.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
    result = json.loads(
        edit_file.invoke(
            {"path": "a.py", "old_string": "x = 1", "new_string": "x = 2", "replace_all": True}
        )
    )
    assert result["ok"] is True
    assert result["replacements"] == 2


def test_edit_file_missing_target(work_dir, allow):
    result = json.loads(edit_file.invoke({"path": "none.py", "old_string": "a", "new_string": "b"}))
    assert result["ok"] is False
    assert "不存在" in result["error"]


def test_grep_files_finds_matches(work_dir):
    (work_dir / "a.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
    result = json.loads(grep_files.invoke({"pattern": "def \\w+", "glob": "*.py"}))
    assert result["ok"] is True
    assert result["hits"] == 1
    assert result["matches"][0]["file"] == "a.py"
    assert result["matches"][0]["line"] == 1


def test_grep_files_invalid_pattern(work_dir):
    result = json.loads(grep_files.invoke({"pattern": "def ("}))
    assert result["ok"] is False
    assert "正则" in result["error"]


def test_grep_files_skips_ignored_dirs(work_dir):
    (work_dir / ".git").mkdir()
    (work_dir / ".git" / "config").write_text("secret\n", encoding="utf-8")
    result = json.loads(grep_files.invoke({"pattern": "secret"}))
    assert result["hits"] == 0


def test_search_files_skips_ignored_dirs(work_dir):
    (work_dir / "__pycache__").mkdir()
    (work_dir / "__pycache__" / "a.pyc").write_text("x", encoding="utf-8")
    (work_dir / "b.py").write_text("x", encoding="utf-8")
    result = json.loads(search_files.invoke({"pattern": "*.py*"}))
    assert result["matches"] == ["b.py"]


def test_write_records_change(work_dir, allow):
    write_file.invoke({"path": "a.txt", "content": "hi"})

    changes = take_changes()

    assert len(changes) == 1
    assert changes[0].path == "a.txt"
    assert changes[0].old == ""
    assert changes[0].new == "hi"


def test_edit_records_net_change(work_dir, allow):
    (work_dir / "a.py").write_text("x = 1\ny = 1\n", encoding="utf-8")

    edit_file.invoke({"path": "a.py", "old_string": "x = 1", "new_string": "x = 2"})
    edit_file.invoke({"path": "a.py", "old_string": "y = 1", "new_string": "y = 2"})

    changes = take_changes()

    assert len(changes) == 1
    assert changes[0].old == "x = 1\ny = 1\n"
    assert changes[0].new == "x = 2\ny = 2\n"


def test_changes_are_taken_once(work_dir, allow):
    write_file.invoke({"path": "a.txt", "content": "hi"})

    assert len(take_changes()) == 1
    assert take_changes() == []


def test_denied_write_records_nothing(work_dir, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "n")

    write_file.invoke({"path": "a.txt", "content": "hi"})

    assert take_changes() == []


def test_path_escape_blocked(work_dir):
    result = json.loads(read_file.invoke({"path": "../../etc/passwd"}))
    assert result["ok"] is False


def test_web_fetch_rejects_unsupported_scheme():
    result = json.loads(web_fetch.invoke({"url": "ftp://example.com"}))
    assert result["ok"] is False
    assert "http" in result["error"]


def test_web_fetch_blocks_loopback():
    result = json.loads(web_fetch.invoke({"url": "http://127.0.0.1:8000/"}))
    assert result["ok"] is False
    assert "拦截" in result["error"]


def test_todo_write_lists_tasks(capsys):
    result = json.loads(
        todo_write.invoke(
            {
                "tasks": [
                    {"content": "第一步", "status": "in_progress"},
                    {"content": "第二步", "status": "pending"},
                ]
            }
        )
    )
    assert result["ok"] is True
    assert result["count"] == 2
    assert result["in_progress"] == 1
    out = capsys.readouterr().out
    assert "▸ 第一步" in out
    assert "☐ 第二步" in out


def test_todo_write_rejects_unknown_status():
    result = json.loads(todo_write.invoke({"tasks": [{"content": "任务", "status": "doing"}]}))
    assert result["ok"] is False
    assert "非法状态" in result["error"]


def test_todo_write_rejects_multiple_active():
    result = json.loads(
        todo_write.invoke(
            {
                "tasks": [
                    {"content": "一", "status": "in_progress"},
                    {"content": "二", "status": "in_progress"},
                ]
            }
        )
    )
    assert result["ok"] is False
    assert "in_progress" in result["error"]


def test_plan_mode_blocks_write(work_dir, monkeypatch):
    monkeypatch.setattr(settings, "mode", MODE_PLAN)
    monkeypatch.setattr("builtins.input", _no_input)
    result = json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))
    assert result["ok"] is False
    assert "plan" in result["error"]


def test_plan_mode_blocks_edit_and_exec(work_dir, monkeypatch):
    monkeypatch.setattr(settings, "mode", MODE_PLAN)
    (work_dir / "a.py").write_text("x = 1\n", encoding="utf-8")
    edited = json.loads(
        edit_file.invoke({"path": "a.py", "old_string": "x = 1", "new_string": "x = 2"})
    )
    executed = json.loads(run_shell.invoke({"command": "echo hello"}))
    assert edited["ok"] is False
    assert executed["ok"] is False


def test_auto_edit_skips_write_confirm(work_dir, monkeypatch):
    monkeypatch.setattr(settings, "mode", MODE_AUTO_EDIT)
    monkeypatch.setattr("builtins.input", _no_input)
    assert json.loads(write_file.invoke({"path": "a.txt", "content": "hi"}))["ok"] is True


def test_auto_edit_still_confirms_exec(work_dir, monkeypatch):
    monkeypatch.setattr(settings, "mode", MODE_AUTO_EDIT)
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    assert json.loads(run_shell.invoke({"command": "echo hello"}))["ok"] is False


def test_yolo_mode_bypasses_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path / "inner")
    (tmp_path / "inner").mkdir()
    monkeypatch.setattr(settings, "mode", MODE_YOLO)
    (tmp_path / "outside.txt").write_text("hi", encoding="utf-8")
    result = json.loads(read_file.invoke({"path": str(tmp_path / "outside.txt")}))
    assert result["ok"] is True
    assert result["content"] == "hi"
