"""插件测试：清单解析与工具模块导入"""

import json

import pytest
from langchain.tools import tool

from shell_agent.extensions import plugins


def _plugin_dir(tmp_path, manifest, tools_source=None):
    directory = tmp_path / "demo"
    directory.mkdir()
    (directory / "plugin.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    if tools_source:
        (directory / "tools.py").write_text(tools_source, encoding="utf-8")
    return directory


def test_loads_manifest(tmp_path):
    directory = _plugin_dir(
        tmp_path,
        {
            "name": "demo",
            "commands": {"/demo": {"command": "echo hi", "description": "示例"}},
            "hooks": {"SessionStart": [{"command": "echo start"}]},
            "mcpServers": {"demo": {"url": "https://example.com/mcp"}},
        },
    )

    plugin = plugins.load_plugin(directory)

    assert plugin.name == "demo"
    assert plugin.commands["/demo"]["command"] == "echo hi"
    assert plugin.hooks["SessionStart"][0]["command"] == "echo start"
    assert plugin.mcp_servers["demo"]["url"] == "https://example.com/mcp"
    assert plugin.tools == []


def test_name_defaults_to_directory(tmp_path):
    plugin = plugins.load_plugin(_plugin_dir(tmp_path, {}))

    assert plugin.name == "demo"


def test_loads_tools_module(tmp_path):
    source = (
        "from langchain.tools import tool\n\n"
        "@tool\n"
        "def echo(text: str) -> str:\n"
        '    """回显文本\n\n'
        "    Args:\n"
        "        text: 文本\n"
        '    """\n'
        "    return text\n\n"
        "TOOLS = [echo]\n"
    )
    directory = _plugin_dir(tmp_path, {"tools": "tools.py"}, source)

    plugin = plugins.load_plugin(directory)

    assert [item.name for item in plugin.tools] == ["echo"]


def test_missing_manifest(tmp_path):
    directory = tmp_path / "empty"
    directory.mkdir()

    with pytest.raises(FileNotFoundError):
        plugins.load_plugin(directory)


def test_tools_module_without_tools_list(tmp_path):
    directory = _plugin_dir(tmp_path, {"tools": "tools.py"}, "VALUE = 1\n")

    with pytest.raises(AttributeError):
        plugins.load_plugin(directory)


def test_tool_decorator_is_available():
    assert callable(tool)
