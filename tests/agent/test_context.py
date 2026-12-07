"""工作区约定文件测试：路径解析、自动创建、加载与按变化注入"""

from shell_agent.agent.context import (
    CONTEXT_DIR,
    CONTEXT_FILE,
    AgentsInjector,
    context_path,
    ensure_context_file,
    load_agents_md,
    wrap_agents_md,
)
from shell_agent.config import settings


def _write(tmp_path, monkeypatch, text):
    """在工作区约定文件中写入内容"""
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")
    path = tmp_path / CONTEXT_DIR / CONTEXT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_context_path_defaults_to_workspace_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")

    assert context_path() == tmp_path / CONTEXT_DIR / CONTEXT_FILE


def test_context_path_honors_override(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "docs/rules.md")

    assert context_path() == tmp_path / "docs" / "rules.md"


def test_ensure_creates_empty_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")

    path = ensure_context_file()

    assert path == tmp_path / CONTEXT_DIR / CONTEXT_FILE
    assert path.read_text(encoding="utf-8") == ""


def test_ensure_keeps_existing_content(tmp_path, monkeypatch):
    path = _write(tmp_path, monkeypatch, "规则一")

    assert ensure_context_file() == path
    assert path.read_text(encoding="utf-8") == "规则一"


def test_load_agents_md(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, "规则一")

    assert load_agents_md() == "规则一"


def test_load_agents_md_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")

    assert load_agents_md() == ""


def test_load_agents_md_empty(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, "   \n")

    assert load_agents_md() == ""


def test_load_ignores_root_agents_md(tmp_path, monkeypatch):
    """根目录 AGENTS.md 不再被读取"""
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")
    (tmp_path / "AGENTS.md").write_text("开发约定", encoding="utf-8")

    assert load_agents_md() == ""


def test_wrap_agents_md():
    assert wrap_agents_md("") == ""
    wrapped = wrap_agents_md("规则")
    assert "<project_instructions>" in wrapped
    assert "规则" in wrapped


def test_injector_skips_initial_content(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, "规则")
    injector = AgentsInjector(load_agents_md())

    assert injector.next() == ""


def test_injector_injects_on_change(tmp_path, monkeypatch):
    path = _write(tmp_path, monkeypatch, "规则一")
    injector = AgentsInjector(load_agents_md())

    path.write_text("规则二", encoding="utf-8")

    assert "规则二" in injector.next()
    assert injector.next() == ""


def test_injector_injects_new_content(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")
    injector = AgentsInjector()
    _write(tmp_path, monkeypatch, "规则")

    assert "规则" in injector.next()


def test_injector_ignores_empty_file(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, "")
    injector = AgentsInjector()

    assert injector.next() == ""
