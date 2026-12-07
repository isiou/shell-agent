"""系统提示测试：通用准则、各模式约定与项目约定注入"""

import pytest

from shell_agent.agent.context import CONTEXT_DIR, CONTEXT_FILE
from shell_agent.agent.prompts import BASE_PROMPT, MODE_PROMPTS, build_system_prompt
from shell_agent.config import MODE_AUTO_EDIT, MODE_DEFAULT, MODE_PLAN, MODE_YOLO, MODES, settings
from shell_agent.tools import ALL_TOOLS


@pytest.fixture
def work_dir(tmp_path, monkeypatch):
    """把工作目录指向临时路径"""
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "agents_file", "")
    return tmp_path


def test_base_prompt_covers_work_rules():
    assert "## 工作准则" in BASE_PROMPT
    assert "## 输出风格" in BASE_PROMPT
    assert "edit_file" in BASE_PROMPT or "专用工具优先" in BASE_PROMPT


def test_every_mode_has_prompt():
    assert set(MODE_PROMPTS) == set(MODES)
    for mode in MODES:
        assert f"## 当前模式：{mode}" in MODE_PROMPTS[mode]


def test_prompt_lists_all_tools(work_dir):
    prompt = build_system_prompt(MODE_DEFAULT)
    for tool in ALL_TOOLS:
        assert tool.name in prompt


def test_prompt_includes_work_dir(work_dir):
    assert str(work_dir) in build_system_prompt(MODE_DEFAULT)


def test_default_mode_requires_explanation(work_dir):
    prompt = build_system_prompt(MODE_DEFAULT)
    assert "人工确认" in prompt
    assert "说明将要做什么" in prompt


def test_auto_edit_mode_splits_write_and_exec(work_dir):
    prompt = build_system_prompt(MODE_AUTO_EDIT)
    assert "文件写入免确认" in prompt
    assert "等待用户确认后再执行" in prompt


def test_plan_mode_forbids_claiming_changes(work_dir):
    prompt = build_system_prompt(MODE_PLAN)
    assert "只读调研" in prompt
    assert "不得声称已经修改" in prompt
    assert "等待你确认或切换模式后再执行" in prompt


def test_yolo_mode_keeps_safety_bottom_line(work_dir):
    prompt = build_system_prompt(MODE_YOLO)
    assert "完全权限" in prompt
    assert "可回滚" in prompt
    assert "凭据" in prompt


def test_prompt_injects_agents_md(work_dir):
    path = work_dir / CONTEXT_DIR / CONTEXT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("规则一", encoding="utf-8")
    prompt = build_system_prompt(MODE_DEFAULT)
    assert "<project_instructions>" in prompt
    assert "规则一" in prompt


def test_prompt_without_agents_md(work_dir):
    assert "project_instructions" not in build_system_prompt(MODE_DEFAULT)
