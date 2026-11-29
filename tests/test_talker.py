import pytest

from backend.talker import chat_url, list_models, ready, resolve_base


def test_presets():
    assert resolve_base("ollama") == "http://127.0.0.1:11434/v1"
    assert resolve_base("lmstudio", "http://10.0.0.2:1234/v1/") == "http://10.0.0.2:1234/v1"
    assert chat_url(resolve_base("ollama")).endswith("/chat/completions")


def test_cloud_needs_url():
    with pytest.raises(ValueError):
        resolve_base("cloud", "  ")
    assert resolve_base("cloud", "https://example.test/v1/") == "https://example.test/v1"


def test_ready_flags():
    assert ready({"kind": "ollama", "model": "qwen", "api_key": ""}) is True
    assert ready({"kind": "cloud", "model": "m", "api_key": ""}) is False
    assert ready({"kind": "cloud", "model": "m", "api_key": "k"}) is True
    assert ready({"kind": "ollama", "model": "", "api_key": ""}) is False
    assert ready({"kind": "nope", "model": "m"}) is False
    assert ready({"kind": "none", "model": "qwen", "api_key": ""}) is False


class _Body:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"data":[{"id":"qwen2.5:0.5b"},{"id":"llama3"}]}'


def test_list_models(monkeypatch):
    monkeypatch.setattr("backend.talker.urllib.request.urlopen", lambda *a, **k: _Body())
    assert list_models("none") == []
    assert list_models("ollama") == ["qwen2.5:0.5b", "llama3"]
