"""项目扩展测试：配置文件解析、插件合并与空配置"""

import json

from shell_agent.config import settings
from shell_agent.extensions import project


def _write_config(tmp_path, monkeypatch, data):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "config_file", "")
    (tmp_path / project.CONFIG_FILE).write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def test_missing_config_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "config_file", "")

    loaded = project.load_project()

    assert loaded.mcp_servers == {}
    assert loaded.hooks == {}
    assert loaded.commands == {}
    assert loaded.tools == []
    assert loaded.plugins == []


def test_config_path_defaults_to_work_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "config_file", "")

    assert project.config_path() == tmp_path / project.CONFIG_FILE


def test_config_path_honors_override(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "work_dir", tmp_path)
    monkeypatch.setattr(settings, "config_file", "custom.json")

    assert project.config_path() == tmp_path / "custom.json"


def test_reads_mcp_and_hooks(tmp_path, monkeypatch):
    _write_config(
        tmp_path,
        monkeypatch,
        {
            "mcpServers": {"fs": {"command": "npx", "args": ["-y", "server"]}},
            "hooks": {"PreToolUse": [{"matcher": "write_file", "command": "echo pre"}]},
        },
    )

    loaded = project.load_project()

    assert loaded.mcp_servers["fs"]["command"] == "npx"
    assert loaded.hooks["PreToolUse"][0]["command"] == "echo pre"


def test_merges_plugin(tmp_path, monkeypatch):
    plugin_dir = tmp_path / "plugins" / "demo"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "commands": {"/demo": {"command": "echo hi", "description": "示例"}},
                "hooks": {"SessionStart": [{"command": "echo start"}]},
                "mcpServers": {"demo": {"url": "https://example.com/mcp"}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _write_config(tmp_path, monkeypatch, {"plugins": ["./plugins/demo"]})

    loaded = project.load_project()

    assert [plugin.name for plugin in loaded.plugins] == ["demo"]
    assert loaded.commands["/demo"]["command"] == "echo hi"
    assert loaded.hooks["SessionStart"][0]["command"] == "echo start"
    assert loaded.mcp_servers["demo"]["url"] == "https://example.com/mcp"


def test_external_tools_combines_sources(tmp_path, monkeypatch):
    _write_config(tmp_path, monkeypatch, {})

    loaded = project.load_project()
    loaded.tools = ["plugin-tool"]
    loaded.mcp_tools = ["mcp-tool"]

    assert loaded.external_tools == ["plugin-tool", "mcp-tool"]
