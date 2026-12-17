"""Provider selection is tested without credentials or network access."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, copilot, main


@pytest.fixture(autouse=True)
def clear_provider_env(monkeypatch):
    for prefix in ("GMI_CLOUD", "CARBONTRACE_LLM"):
        for suffix in ("API_KEY", "BASE_URL", "MODEL"):
            monkeypatch.delenv(prefix + "_" + suffix, raising=False)


def _response(content="Grounded answer."):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_gmi_precedes_generic_and_status_never_exposes_key(monkeypatch, caplog):
    monkeypatch.setenv("GMI_CLOUD_API_KEY", "gmi-secret-test-only")
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "generic-secret-test-only")
    monkeypatch.setenv("CARBONTRACE_LLM_BASE_URL", "https://generic.invalid/v1")
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return _response()

    monkeypatch.setattr(copilot.httpx, "post", post)
    with TestClient(main.app) as client:
        result = client.get("/api/copilot/status").json()
    assert result == {"llm_configured": True, "provider": "gmi-cloud"}
    answer = copilot.chat({"plant_name": "Test plant"}, "hi")
    assert answer["llm_used"] is True
    assert answer["model"] == config.GMI_CLOUD_MODEL_DEFAULT
    url, options = calls[0]
    assert url == "https://api.gmi-serving.com/v1/chat/completions"
    assert options["headers"]["Authorization"] == "Bearer gmi-secret-test-only"
    assert options["json"]["model"] == "deepseek-ai/DeepSeek-V3.1-Terminus"
    assert options["timeout"] == copilot.LLM_TIMEOUT_SECONDS
    assert "gmi-secret-test-only" not in json.dumps([result, answer]) + caplog.text
    assert "generic-secret-test-only" not in json.dumps([result, answer]) + caplog.text


def test_gmi_custom_base_and_model_and_brief(monkeypatch):
    monkeypatch.setenv("GMI_CLOUD_API_KEY", "key")
    monkeypatch.setenv("GMI_CLOUD_BASE_URL", "https://gmi-proxy.invalid/v1/")
    monkeypatch.setenv("GMI_CLOUD_MODEL", "custom-model")
    assert copilot.llm_settings() == ("key", "https://gmi-proxy.invalid/v1", "custom-model")
    assert copilot.status()["provider"] == "gmi-cloud"
    monkeypatch.setattr(copilot.httpx, "post", lambda *a, **k: _response("EN: Saved facts.\nHI: Facts se."))
    facts = {"plant_name": "Plant", "tco2_per_t": .5, "kgco2_per_lakh_va": 100,
             "bill_month_inr": 1000}
    assert copilot.brief(facts) == {"brief_en": "Saved facts.", "brief_hi": "Facts se.", "llm_used": True}


@pytest.mark.parametrize("failure", ["timeout", "http", "malformed", "empty"])
def test_gmi_failure_is_offline_and_does_not_leak(monkeypatch, caplog, failure):
    secret = "never-echo-this-key"
    monkeypatch.setenv("GMI_CLOUD_API_KEY", secret)
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "do-not-use-secondary")
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        if failure == "timeout":
            raise httpx.TimeoutException(secret)
        if failure == "http":
            return httpx.Response(401, text=secret)
        if failure == "malformed":
            return httpx.Response(200, json={"error": secret})
        return _response("")

    monkeypatch.setattr(copilot.httpx, "post", post)
    answer = copilot.chat({"plant_name": "Plant"}, "hi")
    assert answer["llm_used"] is False and answer["model"] is None
    assert "Plant" in answer["answer"]
    assert calls == ["https://api.gmi-serving.com/v1/chat/completions"]
    assert secret not in json.dumps(answer) + caplog.text


def test_no_key_is_offline_and_generic_still_works(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return _response()

    monkeypatch.setattr(copilot.httpx, "post", post)
    monkeypatch.setenv("GMI_CLOUD_API_KEY", "   ")
    assert copilot.chat({"plant_name": "Plant"}, "hi")["llm_used"] is False
    assert not calls
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "generic")
    monkeypatch.setenv("CARBONTRACE_LLM_BASE_URL", "https://api.groq.com/openai/v1/")
    monkeypatch.setenv("CARBONTRACE_LLM_MODEL", "generic-model")
    assert copilot.status() == {"llm_configured": True, "provider": "groq"}
    assert copilot.chat({"plant_name": "Plant"}, "hi")["llm_used"] is True
    assert calls[0][0] == "https://api.groq.com/openai/v1/chat/completions"
    assert calls[0][1]["json"]["model"] == "generic-model"
