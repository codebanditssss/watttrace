"""Tests for the AI copilot: deterministic engine, LLM fallback behaviour and endpoint shapes."""
import types

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, copilot, demo_data, main, simulate, store, tariff

inr = tariff.format_inr


class FakeArtifacts:
    def __init__(self, df, z_threshold, use_isolation_forest):
        kwh = df["kwh"].to_numpy(dtype=float)
        ts = df["timestamp"]
        step = ts.iloc[1] - ts.iloc[0]
        expected = kwh.copy()
        is_waste = np.zeros(len(df), dtype=bool)
        windows = []
        for first, last, over in ((40, 48, 2.0), (400, 412, 1.0)):
            expected[first:last] = kwh[first:last] - over
            is_waste[first:last] = True
            actual, exp = float(kwh[first:last].sum()), float(expected[first:last].sum())
            windows.append({
                "window_id": len(windows), "start": ts.iloc[first].strftime("%Y-%m-%dT%H:%M:%S"),
                "end": (ts.iloc[last - 1] + step).strftime("%Y-%m-%dT%H:%M:%S"),
                "duration_hours": (last - first) * step.total_seconds() / 3600.0,
                "actual_kwh": np.float64(round(actual, 1)), "expected_kwh": round(exp, 1),
                "excess_kwh": round(actual - exp, 1), "excess_pct": round(100 * (actual - exp) / exp, 1) if exp else 0.0,
                "peak_z": 4.2, "load_type": "Light", "shift": "C", "headline": "Fake window %d" % len(windows)})
        self.expected_kwh = expected
        self.residual = kwh - expected
        self.z = np.where(is_waste, 4.2, 0.0)
        self.is_waste = is_waste
        self.windows = windows
        self.metrics = {"r2": 0.91, "mae_kwh": 1.5, "mape_pct": 8.0, "n_train": np.int64(len(df) - 100),
                        "n_test": 100, "features": ["hour", "load_type"], "z_threshold": float(z_threshold),
                        "isolation_forest": bool(use_isolation_forest), "train_seconds": 0.01}
        self.state = {}


class FakeMl:
    def analyze(self, df, *, z_threshold=3.0, use_isolation_forest=False):
        return FakeArtifacts(df, z_threshold, use_isolation_forest)

    def explain_window(self, df, artifacts, window_id):
        window = artifacts.windows[window_id]
        return {"window": dict(window), "expected_kwh": window["expected_kwh"], "actual_kwh": window["actual_kwh"],
                "excess_kwh": window["excess_kwh"], "base_kwh": window["expected_kwh"],
                "modelled_kwh": window["expected_kwh"] + 3.0,
                "contributions": [
                    {"feature": "kvarh_lag", "label": "Reactive energy", "value": "9.0", "typical": "4.0",
                     "shap_kwh": np.float64(5.0), "direction": "up"},
                    {"feature": "other", "label": "Other", "value": "-", "typical": "-",
                     "shap_kwh": -2.0, "direction": "down"}],
                "summary_en": "Fake summary.", "method": "Fake method.",
                "disclaimer": "Model attribution, not proven physical cause."}

    def save_artifacts(self, artifacts, path):
        with open(str(path), "wb") as handle:
            handle.write(b"fake")

    def load_artifacts(self, path):
        raise KeyError(path)

    def load_or_train_demo(self):
        return FakeArtifacts(demo_data.load_demo_frame(), 3.0, False)


class FakeFixcards:
    def build_fix_cards(self, ctx):
        return []


class FakeCbam:
    def build_cbam_card(self, **kwargs):
        return {
            "label": "Illustrative", "year": kwargs["year"], "markup_pct": 10,
            "default_tco2_per_t": 4.91, "default_with_markup_tco2_per_t": 5.401,
            "markups": [{"year": 2026, "pct": 10, "value_tco2_per_t": 5.401}],
            "actual_tco2_per_t": round(4.27 + kwargs["own_direct_tco2_per_t"], 4),
            "actual_breakdown": {"precursor_tco2_per_t": 4.27,
                                 "own_direct_tco2_per_t": kwargs["own_direct_tco2_per_t"]},
            "own_indirect_tco2_per_t": kwargs["own_indirect_tco2_per_t"],
            "gap_tco2_per_t": 1.08, "ets_price_eur": 82.32, "eur_inr": 98.58,
            "illustrative_saving_inr_per_tonne": 8765, "notes": ["placeholder"]}


class FakePassport:
    def render_passport_pdf(self, data):
        return b"%PDF-1.4 fake"


@pytest.fixture(autouse=True)
def no_llm_env(monkeypatch):
    for var in ("CARBONTRACE_LLM_API_KEY", "CARBONTRACE_LLM_BASE_URL", "CARBONTRACE_LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def fakes():
    return types.SimpleNamespace(ml=FakeMl(), fixcards=FakeFixcards(), cbam=FakeCbam(), passport=FakePassport())


@pytest.fixture
def client(tmp_path, monkeypatch, fakes):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "copilot-test.db")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "_module", lambda name: getattr(fakes, name))
    store.clear()
    with TestClient(main.app) as test_client:
        yield test_client
    store.clear()


def demo_id(client) -> str:
    return client.post("/api/upload", data={"preset": "uci_demo"}).json()["upload_id"]


def analysed_demo(client) -> str:
    upload_id = demo_id(client)
    assert client.post("/api/analyze/" + upload_id).status_code == 200
    return upload_id


def chat(client, upload_id, message, **extra):
    body = {"message": message}
    body.update(extra)
    response = client.post("/api/copilot/%s/chat" % upload_id, json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert set(result) == {"answer", "facts_used", "llm_used", "model"}
    return result


# ------------------------------------------------------------------------------------------
# Status
# ------------------------------------------------------------------------------------------

def test_status_shape_without_llm(client):
    assert client.get("/api/copilot/status").json() == {"llm_configured": False, "provider": None}


def test_status_with_llm_configured(client, monkeypatch):
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "sk-test")
    assert client.get("/api/copilot/status").json() == {"llm_configured": True, "provider": "openai"}
    monkeypatch.setenv("CARBONTRACE_LLM_BASE_URL", "https://api.groq.com/openai/v1")
    assert client.get("/api/copilot/status").json() == {"llm_configured": True, "provider": "groq"}
    monkeypatch.setenv("CARBONTRACE_LLM_BASE_URL", "http://localhost:11434/v1")
    assert client.get("/api/copilot/status").json() == {"llm_configured": True, "provider": "ollama"}


# ------------------------------------------------------------------------------------------
# Deterministic engine on the demo upload
# ------------------------------------------------------------------------------------------

def test_bill_answer_has_the_real_bill_figure(client):
    upload_id = analysed_demo(client)
    kpis = client.post("/api/analyze/" + upload_id).json()["kpis"]
    result = chat(client, upload_id, "why is my bill so high")
    assert result["llm_used"] is False and result["model"] is None
    assert inr(kpis["monthly_bill_inr"]) in result["answer"]          # the exact computed bill
    assert "bill_month_inr" in result["facts_used"]
    assert len(result["answer"].split()) <= 130


def test_priority_answer_ranks_real_savings(client):
    upload_id = analysed_demo(client)
    kpis = client.post("/api/analyze/" + upload_id).json()["kpis"]
    result = chat(client, upload_id, "what should I fix first")
    assert inr(kpis["monthly_bill_inr"]) in result["answer"]
    assert sum(1 for f in result["facts_used"] if f.startswith("lever_") and f.endswith("_inr")) >= 2
    assert "Rs " in result["answer"]


def test_power_factor_answer(client):
    upload_id = analysed_demo(client)
    avg_pf = client.post("/api/analyze/" + upload_id).json()["kpis"]["pf"]["avg_power_factor"]
    result = chat(client, upload_id, "power factor")
    assert "%.2f" % avg_pf in result["answer"]
    assert "APFC" in result["answer"]
    assert "avg_pf" in result["facts_used"]


def test_waste_answer_has_real_window_numbers(client):
    upload_id = analysed_demo(client)
    kpis = client.post("/api/analyze/" + upload_id).json()["kpis"]
    result = chat(client, upload_id, "tell me about the waste windows")
    assert inr(kpis["monthly_waste_inr"]) in result["answer"]          # exact computed waste cost
    assert "Fake window" in result["answer"]                           # a real window headline
    assert "top_window_1" in result["facts_used"] and "waste_kwh_month" in result["facts_used"]


def test_dg_answer_has_real_diesel_figures(client):
    upload_id = analysed_demo(client)
    monthly = client.get("/api/uploads/" + upload_id).json()["baseline"]["monthly"]
    result = chat(client, upload_id, "should I cut diesel use?")
    assert "%.0f" % monthly["diesel_litres"] in result["answer"]       # real litres/month
    assert "scope1_tco2_month" in result["facts_used"]


def test_cbam_answer_uses_card_numbers(client):
    upload_id = analysed_demo(client)
    result = chat(client, upload_id, "what does CBAM mean for my exports?")
    assert "4.91" in result["answer"]                                  # the EU default from the card
    assert "llustrative" in result["answer"]
    assert "cbam_default_t" in result["facts_used"]


def test_hinglish_question_gets_hinglish_answer(client):
    upload_id = analysed_demo(client)
    kpis = client.post("/api/analyze/" + upload_id).json()["kpis"]
    result = chat(client, upload_id, "bill itna zyada kyun hai")
    assert "bachega" in result["answer"]
    assert inr(kpis["monthly_bill_inr"]) in result["answer"]           # same real figure, Hinglish words
    assert "SDG" not in result["answer"]


def test_gibberish_gets_a_graceful_fallback(client):
    upload_id = demo_id(client)
    result = chat(client, upload_id, "zqxwv plorp fnord")
    assert result["llm_used"] is False
    assert "Why is my bill so high" in result["answer"]
    assert "power factor" in result["answer"] and "CBAM" in result["answer"]


def test_chat_works_before_analysis(client):
    upload_id = demo_id(client)
    result = chat(client, upload_id, "why is my bill so high")
    assert result["llm_used"] is False
    assert "Rs " in result["answer"]                                   # baseline + simulator facts only
    waste = chat(client, upload_id, "any waste in my plant?")
    assert "analysis" in waste["answer"].lower()


def test_explicit_language_parameter(client):
    upload_id = demo_id(client)
    result = chat(client, upload_id, "why is my bill so high", language="hinglish")
    assert "bachega" in result["answer"]
    assert client.post("/api/copilot/%s/chat" % upload_id,
                       json={"message": "hi", "language": "hinglish"}).json()["answer"]
    detail = client.post("/api/copilot/%s/chat" % upload_id, json={"message": "hi", "language": "fr"})
    assert detail.status_code == 422


def test_unknown_upload_is_404(client):
    for call in (lambda: client.get("/api/copilot/nope/brief"),
                 lambda: client.post("/api/copilot/nope/chat", json={"message": "hi"})):
        response = call()
        assert response.status_code == 404
        assert set(response.json()["detail"]) == {"message", "errors"}


# ------------------------------------------------------------------------------------------
# Brief
# ------------------------------------------------------------------------------------------

def test_brief_shape_and_real_numbers(client):
    upload_id = analysed_demo(client)
    kpis = client.post("/api/analyze/" + upload_id).json()["kpis"]
    response = client.get("/api/copilot/%s/brief" % upload_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"brief_en", "brief_hi", "llm_used"}
    assert body["llm_used"] is False
    assert inr(kpis["monthly_bill_inr"]) in body["brief_en"]
    assert "bachega" in body["brief_hi"]
    assert "SDG" not in body["brief_en"] and "SDG" not in body["brief_hi"]


# ------------------------------------------------------------------------------------------
# LLM path
# ------------------------------------------------------------------------------------------

def test_no_http_call_without_a_key(client, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("httpx must not be called without an API key")
    monkeypatch.setattr(copilot.httpx, "post", boom)
    upload_id = demo_id(client)
    assert chat(client, upload_id, "why is my bill so high")["llm_used"] is False
    assert client.get("/api/copilot/%s/brief" % upload_id).json()["llm_used"] is False


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def test_llm_path_returns_the_model_text(client, monkeypatch):
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "sk-test")
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return _FakeResponse(200, {"choices": [{"message": {"content": "Mocked LLM answer."}}]})

    monkeypatch.setattr(copilot.httpx, "post", fake_post)
    upload_id = analysed_demo(client)
    result = chat(client, upload_id, "why is my bill so high")
    assert result == {"answer": "Mocked LLM answer.", "facts_used": result["facts_used"],
                      "llm_used": True, "model": "gpt-4o-mini"}
    assert result["facts_used"]                                        # the facts sent to the model
    url, kwargs = calls[0]
    assert url == "https://api.openai.com/v1/chat/completions"
    assert kwargs["timeout"] <= 20
    assert "bill_month_inr" in kwargs["json"]["messages"][0]["content"]


def test_llm_error_falls_back_to_deterministic(client, monkeypatch):
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "sk-test")
    monkeypatch.setattr(copilot.httpx, "post", lambda *a, **k: _FakeResponse(500))
    upload_id = analysed_demo(client)
    result = chat(client, upload_id, "why is my bill so high")
    assert result["llm_used"] is False and result["model"] is None
    assert "Rs " in result["answer"]                                   # deterministic answer still works

    def timeout(*args, **kwargs):
        raise copilot.httpx.TimeoutException("slow")
    monkeypatch.setattr(copilot.httpx, "post", timeout)
    assert chat(client, upload_id, "power factor")["llm_used"] is False


def test_llm_brief_parses_the_two_lines(client, monkeypatch):
    monkeypatch.setenv("CARBONTRACE_LLM_API_KEY", "sk-test")
    payload = {"choices": [{"message": {"content": "EN: LLM English brief.\nHI: LLM Hinglish brief."}}]}
    monkeypatch.setattr(copilot.httpx, "post", lambda *a, **k: _FakeResponse(200, payload))
    upload_id = demo_id(client)
    body = client.get("/api/copilot/%s/brief" % upload_id).json()
    assert body == {"brief_en": "LLM English brief.", "brief_hi": "LLM Hinglish brief.", "llm_used": True}

# ------------------------------------------------------------------------------------------
# Regression: saved custom simulation grounds every fact (QA bug 1)
# ------------------------------------------------------------------------------------------

CUSTOM_PLAN = {
    "state": "GJ", "shift_pct": 10, "pf_target": 0.95, "dg_cut_pct": 20, "waste_recovery_pct": 10,
    "tariff_overrides": {"energy_rate_inr": 1, "demand_charge_inr_per_kva": 0},
    "save": True, "label": "Custom QA grounding",
}
# Values that only exist on the upload's MH preset / at recommended settings: they must never
# leak into answers once the custom GJ plan is saved.
STALE_MARKERS = ["Maharashtra", "kVAh", "Rs 4.2", "Rs 8.44", "0.99", "50%", "30%"]


def save_custom_plan(client, upload_id):
    response = client.post("/api/simulate/" + upload_id, json=CUSTOM_PLAN)
    assert response.status_code == 200, response.text
    assert response.json()["simulation_id"]
    return response.json()


def test_saved_custom_plan_grounds_the_bill_answer(client):
    upload_id = analysed_demo(client)
    sim = save_custom_plan(client, upload_id)
    answer = chat(client, upload_id, "why is my bill so high")["answer"]
    assert inr(sim["before"]["monthly_cost_inr"]) in answer            # the saved bill, not the MH one
    assert "Gujarat HTP-I Industrial" in answer and "Rs 1/unit" in answer
    assert inr(sim["lever_savings"]["dg_cut_inr"]) in answer and "20%" in answer
    assert "Custom QA grounding" in answer
    for marker in STALE_MARKERS:
        assert marker not in answer


def test_saved_custom_plan_ranks_its_own_levers(client):
    upload_id = analysed_demo(client)
    sim = save_custom_plan(client, upload_id)
    answer = chat(client, upload_id, "what should I fix first")["answer"]
    assert "Custom QA grounding" in answer
    assert inr(sim["lever_savings"]["dg_cut_inr"]) in answer and "DG use by 20%" in answer
    assert inr(sim["lever_savings"]["pf_correction_inr"]) in answer and "0.95" in answer
    assert inr(sim["lever_savings"]["load_shift_inr"]) in answer and "10%" in answer
    assert inr(sim["delta"]["monthly_saving_inr"]) in answer           # the saved combined saving
    for marker in STALE_MARKERS:
        assert marker not in answer


def test_saved_custom_plan_dg_and_pf_answers_use_its_own_settings(client):
    upload_id = analysed_demo(client)
    sim = save_custom_plan(client, upload_id)
    dg = chat(client, upload_id, "should I cut diesel use?")["answer"]
    assert "20%" in dg and inr(sim["lever_savings"]["dg_cut_inr"]) in dg
    assert "50%" not in dg
    pf = chat(client, upload_id, "power factor")["answer"]
    assert "0.95" in pf and inr(sim["lever_savings"]["pf_correction_inr"]) in pf
    assert "0.99" not in pf and "kVAh" not in pf                       # no MH kVAh wording


def test_saved_custom_plan_reprices_waste_on_its_own_tariff(client):
    upload_id = analysed_demo(client)
    mh_kpis = client.post("/api/analyze/" + upload_id).json()["kpis"]  # stored under MH rates
    save_custom_plan(client, upload_id)
    gj = tariff.get_tariff("GJ", CUSTOM_PLAN["tariff_overrides"])
    waste = simulate.flagged_waste(main._sim_context(store.get(upload_id)), gj)
    assert abs(waste["monthly_waste_inr"] - mh_kpis["monthly_waste_inr"]) > 1
    answer = chat(client, upload_id, "tell me about the waste windows")["answer"]
    assert inr(waste["monthly_waste_inr"]) in answer                   # re-priced at Rs 1/unit
    assert inr(mh_kpis["monthly_waste_inr"]) not in answer             # not the stored MH figure
    assert "Recovering 10%" in answer and "50%" not in answer


def test_brief_follows_the_saved_custom_plan(client):
    upload_id = analysed_demo(client)
    sim = save_custom_plan(client, upload_id)
    body = client.get("/api/copilot/%s/brief" % upload_id).json()
    en, hi = body["brief_en"], body["brief_hi"]
    assert inr(sim["before"]["monthly_cost_inr"]) in en
    assert "Gujarat HTP-I Industrial" in en and "Rs 1/unit" in en
    assert "Custom QA grounding" in en and inr(sim["delta"]["monthly_saving_inr"]) in en
    assert "20%" in en and "0.95" in en and "bachega" in hi
    for marker in STALE_MARKERS:
        assert marker not in en and marker not in hi


def test_deleting_nothing_recommended_settings_still_work_without_a_plan(client):
    upload_id = analysed_demo(client)                                  # no simulation saved
    result = chat(client, upload_id, "what should I fix first")
    assert "saved plan" not in result["answer"]
    assert "Fix these first" in result["answer"]


# ------------------------------------------------------------------------------------------
# Regression: load-shift intent (QA bug 2)
# ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "How much can I save by shifting load?",
    "Is load shifting worth it?",
    "What about the solar hours?",
    "what is the solar window",
])
def test_load_shift_phrasings_answer_with_the_saving(client, message):
    upload_id = analysed_demo(client)
    sim = client.post("/api/simulate/" + upload_id, json={"state": "MH", "shift_pct": 30}).json()
    result = chat(client, upload_id, message)
    assert "lever_shift_inr" in result["facts_used"]
    assert inr(sim["lever_savings"]["load_shift_inr"]) in result["answer"]
    assert "solar window" in result["answer"]


def test_shift_keywords_do_not_steal_other_intents(client):
    upload_id = analysed_demo(client)
    assert chat(client, upload_id, "what should I fix first")["answer"].startswith("Fix these first")
    assert chat(client, upload_id, "what tariff am I on")["answer"].startswith("You are on")
    assert chat(client, upload_id, "why is my bill so high")["answer"].startswith("Your bill is about")
    assert "power factor" in chat(client, upload_id, "how is my power factor")["answer"].lower()
