"""测试公共夹具：隔离外部环境，保证测试不受 .env 或 shell 残留影响"""

import pytest

from shell_agent.config import MODE_DEFAULT, settings
from shell_agent.model import provider
from shell_agent.tools import take_changes


@pytest.fixture(autouse=True)
def _safe_defaults(monkeypatch):
    monkeypatch.setattr(settings, "mode", MODE_DEFAULT)
    monkeypatch.setattr(settings, "context_window", provider.DEFAULT_CONTEXT_WINDOW)
    monkeypatch.setattr(provider, "_info", None)
    monkeypatch.setattr(provider, "_configured", None)
    monkeypatch.setattr(provider, "_models", None)
    take_changes()
