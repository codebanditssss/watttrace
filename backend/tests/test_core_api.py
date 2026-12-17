"""HTTP tests for every endpoint, with small fakes standing in for the ML and reporting modules."""
import io
import time
import types

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import config, db, demo_data, main, store, tariff

TEMPLATE = config.DATA_DIR / "carbontrace_template.csv"
SCENARIO_KEYS = {
    "monthly_cost_inr", "cost_breakdown", "monthly_kwh", "monthly_kvah", "avg_power_factor", "peak_kva",
    "monthly_diesel_litres", "kwh_per_tonne", "scope1_tco2_per_tonne", "scope2_tco2_per_tonne", "tco2_per_tonne",
    "monthly_scope1_tco2", "monthly_scope2_tco2", "monthly_tco2", "kgco2_per_lakh_va"}
BASELINE_KEYS = {
    "total_kwh", "total_tonnes", "total_diesel_litres", "monthly", "kwh_per_tonne", "scope1_tco2_per_tonne",
    "scope2_tco2_per_tonne", "tco2_per_tonne", "kgco2_per_lakh_va", "avg_power_factor"}
UPLOAD_KEYS = {
    "upload_id", "source", "filename", "plant", "rows", "interval_minutes", "period", "value_added_lakh_per_month",
    "grid_ef", "diesel_ef", "baseline", "warnings", "data_notes"}
WINDOW_KEYS = {
    "window_id", "start", "end", "duration_hours", "actual_kwh", "expected_kwh", "excess_kwh", "excess_pct", "peak_z",
    "load_type", "shift", "headline", "tod_zone", "excess_inr", "excess_kgco2"}


# ------------------------------------------------------------------------------------------
# Fakes for the modules owned by other workers
# ------------------------------------------------------------------------------------------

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
        self.metrics = {"r2": 0.9, "mae_kwh": 1.5, "mape_pct": 8.0, "n_train": np.int64(len(df) - 100), "n_test": 100,
                        "features": ["hour", "load_type"], "z_threshold": float(z_threshold),
                        "isolation_forest": bool(use_isolation_forest), "train_seconds": 0.01}
        self.state = {}


class FakeMl:
    def __init__(self):
        self.analyze_calls = 0
        self.saved = {}

    def analyze(self, df, *, z_threshold=3.0, use_isolation_forest=False):
        self.analyze_calls += 1
        return FakeArtifacts(df, z_threshold, use_isolation_forest)

    def explain_window(self, df, artifacts, window_id):
        window = next((w for w in artifacts.windows if w["window_id"] == window_id), None)
        if window is None:
            raise KeyError(window_id)
        return {
            "window": dict(window), "expected_kwh": window["expected_kwh"], "actual_kwh": window["actual_kwh"],
            "excess_kwh": window["excess_kwh"], "base_kwh": window["expected_kwh"],
            "modelled_kwh": window["expected_kwh"] + 3.0,
            "contributions": [
                {"feature": "kvarh_lag", "label": "Reactive energy", "value": "9.0", "typical": "4.0", "shap_kwh": np.float64(5.0), "direction": "up"},
                {"feature": "other", "label": "Other", "value": "-", "typical": "-", "shap_kwh": -2.0, "direction": "down"}],
            "summary_en": "Fake summary.", "method": "Fake method.", "disclaimer": "Model attribution, not proven physical cause."}

    def save_artifacts(self, artifacts, path):
        self.saved[str(path)] = artifacts
        with open(str(path), "wb") as handle:
            handle.write(b"fake")

    def load_artifacts(self, path):
        return self.saved[str(path)]

    def load_or_train_demo(self):
        return FakeArtifacts(demo_data.load_demo_frame(), 3.0, False)


class FakeFixcards:
    def __init__(self):
        self.contexts = []

    def build_fix_cards(self, ctx):
        self.contexts.append(ctx)
        cards = []
        for lever, card_id in (("load_shift", "load_shift"), ("pf_correction", "pf_correction"),
                               ("dg_cut", "dg_cut"), ("waste_recovery", "waste_window")):
            saving = ctx["lever_savings"][lever + "_inr"]
            if saving > 0:
                cards.append({"id": card_id, "title_en": card_id, "title_hi": card_id, "body_en": "Rs %d/month" % saving,
                              "body_hi": "Rs %d/month" % saving, "monthly_saving_inr": saving,
                              "monthly_tco2_saving": ctx["lever_savings"][lever + "_tco2"], "effort": "No capex",
                              "adeetie_eligible": False, "adeetie_label": "", "source_pill": "Model estimate"})
        return sorted(cards, key=lambda c: -c["monthly_saving_inr"])


class FakeCbam:
    def __init__(self):
        self.calls = []

    def build_cbam_card(self, **kwargs):
        self.calls.append(kwargs)
        return {"label": "Illustrative", "year": kwargs["year"], "markup_pct": 10,
                "actual_breakdown": {"precursor_tco2_per_t": kwargs.get("precursor_tco2_per_t") or 2.1,
                                     "own_direct_tco2_per_t": kwargs["own_direct_tco2_per_t"]},
                "own_indirect_tco2_per_t": kwargs["own_indirect_tco2_per_t"], "notes": ["placeholder"]}


class FakePassport:
    def __init__(self):
        self.data = []

    def render_passport_pdf(self, data):
        self.data.append(data)
        return b"%PDF-1.4 fake passport"


@pytest.fixture
def fakes():
    return types.SimpleNamespace(ml=FakeMl(), fixcards=FakeFixcards(), cbam=FakeCbam(), passport=FakePassport())


@pytest.fixture
def client(tmp_path, monkeypatch, fakes):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "carbontrace-test.db")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "_module", lambda name: getattr(fakes, name))
    store.clear()
    with TestClient(main.app) as test_client:
        yield test_client
    store.clear()


def template_bytes() -> bytes:
    if not TEMPLATE.is_file():
        demo_data.write_sample_files()
    return TEMPLATE.read_bytes()


def upload_csv(client, content=None, **fields):
    data = {"value_added_lakh_per_month": "12.5", "state": "TN", "plant_name": "Acme Forge",
            "location": "Coimbatore", "product": "Flanges"}
    data.update(fields)
    data = {k: v for k, v in data.items() if v is not None}
    return client.post("/api/upload", data=data,
                       files={"file": ("meter.csv", content if content is not None else template_bytes(), "text/csv")})


def upload_demo(client, **fields):
    return client.post("/api/upload", data=dict({"preset": "uci_demo"}, **fields))


def assert_error(response, status):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert set(detail) == {"message", "errors"}
    assert isinstance(detail["message"], str) and detail["message"]
    assert isinstance(detail["errors"], list) and all(isinstance(e, str) for e in detail["errors"])
    return detail


# ------------------------------------------------------------------------------------------
# Reference endpoints
# ------------------------------------------------------------------------------------------

def test_health_and_startup(client):
    assert client.get("/api/health").json() == {"status": "ok", "demo_model_ready": True}
    assert db.table_names() == ["analysis_runs", "simulations", "uploads"]
    assert config.UPLOADS_DIR.is_dir()


def test_health_reports_missing_demo_model(tmp_path, monkeypatch):
    def broken(name):
        raise ImportError("no module named app.%s" % name)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "_module", broken)
    store.clear()
    with TestClient(main.app) as c:
        assert c.get("/api/health").json() == {"status": "ok", "demo_model_ready": False}
        upload_id = upload_demo(c).json()["upload_id"]
        assert_error(c.post("/api/analyze/" + upload_id), 503)
        assert_error(c.post("/api/simulate/" + upload_id, json={"state": "MH"}), 503)
    store.clear()


def test_tariffs(client):
    body = client.get("/api/tariffs").json()
    assert set(body) == {"default_state", "presets", "grid_ef_options"}
    assert body["default_state"] == "MH"
    assert [p["state"] for p in body["presets"]] == ["MH", "TN", "GJ"]
    expected_keys = {"state", "name", "discom", "billing_basis", "energy_rate_inr",
                     "demand_charge_inr_per_kva", "tod", "pf", "note"}
    for preset in body["presets"]:
        assert expected_keys <= set(preset) <= expected_keys | {"demand_slabs"}   # GJ adds slabbed demand rates
        assert preset["note"].endswith(tariff.TARIFF_NOTE)
    assert next(p for p in body["presets"] if p["state"] == "GJ")["demand_slabs"][-1] == {"upto_kva": None, "rate": 475.0}
    assert body["grid_ef_options"] == config.GRID_EF_OPTIONS


def test_template_and_samples(client):
    template = client.get("/api/template.csv")
    assert template.status_code == 200 and template.headers["content-type"].startswith("text/csv")
    assert template.text.splitlines()[0] == ",".join(config.UPLOAD_TEMPLATE_COLUMNS)
    for name in ("diesel_log", "production_sheet"):
        sample = client.get("/api/samples/" + name)
        assert sample.status_code == 200 and "SYNTHETIC SAMPLE" in sample.text
    assert_error(client.get("/api/samples/secrets"), 404)


def test_cors_allows_the_dev_frontend(client):
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        response = client.get("/api/health", headers={"Origin": origin})
        assert response.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-origin" not in client.get("/api/health", headers={"Origin": "http://evil.example"}).headers


def test_unknown_route_uses_the_error_shape(client):
    assert_error(client.get("/api/nope"), 404)


# ------------------------------------------------------------------------------------------
# Upload
# ------------------------------------------------------------------------------------------

def test_template_csv_round_trip(client):
    response = upload_csv(client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == UPLOAD_KEYS
    assert body["source"] == "csv" and body["filename"] == "meter.csv"
    assert body["plant"] == {"name": "Acme Forge", "location": "Coimbatore", "product": "Flanges", "state": "TN"}
    assert body["rows"] == 1344 and body["interval_minutes"] == 15
    assert body["period"] == {"start": "2018-01-01T00:00:00", "end": "2018-01-14T23:45:00", "days": 14.0, "months": 0.46}
    assert body["value_added_lakh_per_month"] == 12.5
    assert body["grid_ef"] == {"value": 0.675, "unit": "tCO2/MWh", "source": config.GRID_EF_SOURCE, "pill": "CEA v22.0"}
    assert body["diesel_ef"] == {"value": 2.68, "unit": "kg CO2/litre", "source": config.DIESEL_EF_SOURCE}
    assert set(body["baseline"]) == BASELINE_KEYS
    assert set(body["baseline"]["monthly"]) == {"kwh", "tonnes", "diesel_litres", "scope1_tco2", "scope2_tco2", "total_tco2"}
    assert body["warnings"] == [] and len(body["data_notes"]) == 1

    source = pd.read_csv(io.BytesIO(template_bytes()))
    assert body["baseline"]["total_kwh"] == pytest.approx(source["kwh"].sum(), abs=0.06)
    assert body["baseline"]["total_tonnes"] == pytest.approx(source["tonnes_produced"].sum(), abs=1e-3)
    scope2 = source["kwh"].sum() / 1000 * 0.675
    scope1 = source["diesel_litres"].sum() * 2.68 / 1000
    assert body["baseline"]["tco2_per_tonne"] == pytest.approx((scope1 + scope2) / source["tonnes_produced"].sum(), abs=1e-4)

    saved = config.UPLOADS_DIR / (body["upload_id"] + ".csv")
    assert saved.read_bytes() == template_bytes()
    assert client.get("/api/uploads/" + body["upload_id"]).json() == body


def test_upload_survives_a_restart(client):
    holed = pd.read_csv(io.BytesIO(template_bytes())).drop(index=[300]).to_csv(index=False).encode()
    body = upload_csv(client, holed).json()
    assert len(body["warnings"]) == 1
    demo = upload_demo(client).json()
    store.clear()   # what a process restart does to the in-memory cache
    assert store.cached_ids() == []
    assert client.get("/api/uploads/" + body["upload_id"]).json() == body
    assert client.get("/api/uploads/" + demo["upload_id"]).json() == demo
    assert client.post("/api/simulate/" + body["upload_id"], json={"state": "TN", "pf_target": 0.95}).status_code == 200


def test_demo_upload_is_fast_and_labelled(client):
    upload_demo(client)
    started = time.perf_counter()
    response = upload_demo(client)
    elapsed = time.perf_counter() - started
    assert response.status_code == 200 and elapsed < 1.0
    body = response.json()
    assert set(body) == UPLOAD_KEYS
    assert body["source"] == "uci_demo" and body["rows"] == 35040 and body["interval_minutes"] == 15
    assert body["plant"] == config.DEMO_PLANT
    assert body["value_added_lakh_per_month"] == 30.0
    assert body["period"]["start"] == "2018-01-01T00:00:00" and body["period"]["end"] == "2018-12-31T23:45:00"
    assert body["period"]["days"] == 365.0
    assert body["data_notes"] == config.DEMO_DATA_NOTES
    assert body["baseline"]["monthly"]["kwh"] == pytest.approx(80024, abs=2)
    assert body["baseline"]["monthly"]["tonnes"] == pytest.approx(102, abs=0.5)

    custom = upload_demo(client, state="gj", value_added_lakh_per_month="60", plant_name="Demo Two").json()
    assert custom["plant"]["state"] == "GJ" and custom["plant"]["name"] == "Demo Two"
    assert custom["baseline"]["kgco2_per_lakh_va"] == pytest.approx(body["baseline"]["kgco2_per_lakh_va"] / 2, abs=0.01)
    assert custom["upload_id"] != body["upload_id"]


@pytest.mark.parametrize("mutate, expected", [
    (lambda f: f.drop(columns=["kwh"]), "Missing required column 'kwh'"),
    (lambda f: f.drop(columns=["timestamp"]), "Missing required column 'timestamp'"),
    (lambda f: f.drop(columns=["kvarh", "power_factor"]), "Missing reactive data"),
    (lambda f: f.assign(kwh=-f["kwh"]), "negative"),
    (lambda f: f.assign(timestamp="yesterday"), "could not be parsed"),
    (lambda f: f.head(96 * 3), "at least 7 days"),
    (lambda f: f.assign(tonnes_produced=0), "tonnes_produced is zero"),
    (lambda f: f.iloc[::2], "30 minutes"),
])
def test_csv_validation_errors(client, mutate, expected):
    frame = mutate(pd.read_csv(io.BytesIO(template_bytes())))
    detail = assert_error(upload_csv(client, frame.to_csv(index=False).encode()), 422)
    assert any(expected in e for e in detail["errors"]), detail
    assert list(config.UPLOADS_DIR.glob("*.csv")) == []


def test_upload_request_validation(client):
    assert_error(client.post("/api/upload", data={"plant_name": "x"}), 422)
    assert_error(client.post("/api/upload", data={"preset": "other_demo"}), 422)
    assert_error(upload_demo(client, state="KA"), 422)
    detail = assert_error(upload_csv(client, value_added_lakh_per_month=None), 422)
    assert "value_added_lakh_per_month" in detail["errors"][0]
    assert_error(upload_csv(client, value_added_lakh_per_month="lots"), 422)
    assert_error(upload_csv(client, value_added_lakh_per_month="0"), 422)
    assert_error(upload_csv(client, b""), 422)


def test_unknown_upload_is_404_everywhere(client):
    for call in (
        lambda: client.get("/api/uploads/nope"),
        lambda: client.post("/api/analyze/nope"),
        lambda: client.get("/api/explain/nope/0"),
        lambda: client.post("/api/simulate/nope", json={"state": "MH"}),
        lambda: client.get("/api/passport/nope"),
        lambda: client.get("/api/passport/nope/pdf"),
    ):
        assert_error(call(), 404)


# ------------------------------------------------------------------------------------------
# Analyze and explain
# ------------------------------------------------------------------------------------------

def test_demo_analysis_uses_pretrained_artifacts(client, fakes):
    upload_id = upload_demo(client).json()["upload_id"]
    response = client.post("/api/analyze/" + upload_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert fakes.ml.analyze_calls == 0
    assert body["cached"] is True and body["trained_live"] is False
    assert set(body) == {"upload_id", "cached", "trained_live", "train_seconds", "model", "kpis", "series", "daily", "windows"}
    assert set(body["model"]) == {"type", "r2", "mae_kwh", "mape_pct", "n_train", "n_test", "features", "z_threshold", "isolation_forest"}
    assert body["model"]["type"] == "XGBoost" and body["model"]["z_threshold"] == 3.0
    assert set(body["kpis"]) == {"monthly_waste_inr", "monthly_waste_kwh", "waste_hours", "waste_windows", "monthly_bill_inr",
                                 "tco2_per_tonne", "kwh_per_tonne", "kgco2_per_lakh_va", "pf"}
    assert set(body["kpis"]["pf"]) == {"avg_power_factor", "status", "monthly_penalty_inr", "billing_basis", "detail"}

    assert body["series"]["start"] == "2018-01-01T00:00:00" and body["series"]["step_minutes"] == 60
    assert len(body["series"]["actual"]) == len(body["series"]["expected"]) == 8760
    frame = demo_data.load_demo_frame()
    assert body["series"]["actual"][0] == pytest.approx(frame["kwh"].iloc[:4].sum(), abs=0.01)
    assert sum(body["series"]["actual"]) == pytest.approx(frame["kwh"].sum(), abs=1)
    assert len(body["daily"]) == 365 and set(body["daily"][0]) == {"d", "actual", "expected", "excess"}
    assert body["daily"][0]["d"] == "2018-01-01" and body["daily"][0]["excess"] == 16.0   # 8 intervals x 2 kWh
    assert body["daily"][4]["excess"] == 12.0 and body["daily"][1]["excess"] == 0.0

    assert [w["window_id"] for w in body["windows"]] == [0, 1]
    first = body["windows"][0]
    assert set(first) == WINDOW_KEYS
    assert first["start"] == "2018-01-01T10:00:00" and first["end"] == "2018-01-01T12:00:00"
    assert first["tod_zone"] == "solar"                          # MH solar hours 09-17
    assert first["excess_kgco2"] == pytest.approx(16.0 * 0.675, abs=0.05)
    pf = frame["power_factor"].iloc[40:48].to_numpy()
    assert first["excess_inr"] == round(float(np.sum(2.0 / pf * 8.44 * 0.85)))   # kVAh billing: kWh / PF x rate x ToD
    months = 365 / 30.4375
    assert body["kpis"]["monthly_waste_kwh"] == pytest.approx((16.0 + 12.0) / months, abs=0.05)
    # Priced per flagged interval: kWh / PF x rate x ToD (window 0 in solar hours, window 1 at 04:00-07:00).
    exact_pf = (frame["kwh"] / np.hypot(frame["kwh"], frame["kvarh_lag"])).to_numpy()
    by_hand = (np.sum(2.0 / exact_pf[40:48] * 8.44 * 0.85) + np.sum(1.0 / exact_pf[400:412] * 8.44)) / months
    assert body["kpis"]["monthly_waste_inr"] == pytest.approx(by_hand, abs=1)
    assert body["kpis"]["waste_windows"] == 2 and body["kpis"]["waste_hours"] == 5.0

    sim = client.post("/api/simulate/" + upload_id, json={"state": "MH", "pf_target": 0.99}).json()
    assert body["kpis"]["monthly_bill_inr"] == sim["before"]["monthly_cost_inr"]
    assert body["kpis"]["pf"]["billing_basis"] == "kVAh"
    assert body["kpis"]["pf"]["monthly_penalty_inr"] == sim["lever_savings"]["pf_correction_inr"] > 0
    assert body["kpis"]["pf"]["status"] == "penalty"             # demo PF 0.88 < 0.90 with a cost
    assert body["kpis"]["tco2_per_tonne"] == sim["before"]["tco2_per_tonne"]


def test_analysis_tariff_follows_the_requested_state(client):
    upload_id = upload_demo(client).json()["upload_id"]
    tn = client.post("/api/analyze/" + upload_id, json={"state": "TN"}).json()
    assert tn["kpis"]["pf"]["billing_basis"] == "kWh"
    assert tn["windows"][0]["tod_zone"] == "normal" and tn["windows"][0]["excess_inr"] == round(16.0 * 7.50)   # TN has no solar slot
    sim = client.post("/api/simulate/" + upload_id, json={"state": "TN"}).json()
    assert tn["kpis"]["pf"]["monthly_penalty_inr"] == sim["before"]["cost_breakdown"]["pf_or_kvah_inr"] > 0
    assert_error(client.post("/api/analyze/" + upload_id, json={"state": "ZZ"}), 422)
    assert_error(client.post("/api/analyze/" + upload_id, json={"z_threshold": -1}), 422)


def test_csv_analysis_trains_live_then_caches(client, fakes):
    upload_id = upload_csv(client).json()["upload_id"]
    first = client.post("/api/analyze/" + upload_id).json()
    assert first["cached"] is False and first["trained_live"] is True and fakes.ml.analyze_calls == 1
    assert first["kpis"]["pf"]["billing_basis"] == "kWh"        # the upload's state is TN
    assert len(first["series"]["actual"]) == 14 * 24 and len(first["daily"]) == 14
    again = client.post("/api/analyze/" + upload_id, json={}).json()
    assert again["cached"] is True and again["trained_live"] is True and fakes.ml.analyze_calls == 1
    assert again["windows"] == first["windows"]

    changed = client.post("/api/analyze/" + upload_id, json={"z_threshold": 2.5, "use_isolation_forest": True}).json()
    assert changed["cached"] is False and fakes.ml.analyze_calls == 2
    assert changed["model"]["z_threshold"] == 2.5 and changed["model"]["isolation_forest"] is True
    forced = client.post("/api/analyze/" + upload_id, json={"z_threshold": 2.5, "use_isolation_forest": True, "force": True}).json()
    assert forced["cached"] is False and fakes.ml.analyze_calls == 3

    run = db.latest_analysis_run(upload_id)
    assert run["settings"]["z_threshold"] == 2.5 and run["settings"]["state"] == "TN"
    assert run["kpis"] == forced["kpis"] and run["windows"] == forced["windows"]
    assert run["model_metrics"]["r2"] == 0.9
    assert run["shap_top_features"][0]["feature"] == "kvarh_lag"


def test_demo_analysis_with_other_settings_trains_live(client, fakes):
    upload_id = upload_demo(client).json()["upload_id"]
    body = client.post("/api/analyze/" + upload_id, json={"z_threshold": 2.0}).json()
    assert body["cached"] is False and body["trained_live"] is True and fakes.ml.analyze_calls == 1
    back = client.post("/api/analyze/" + upload_id, json={"z_threshold": 3.0}).json()
    assert back["cached"] is True and back["trained_live"] is False and fakes.ml.analyze_calls == 1


def test_analysis_is_restored_after_a_restart(client, fakes):
    csv_id = upload_csv(client).json()["upload_id"]
    demo_id = upload_demo(client).json()["upload_id"]
    client.post("/api/analyze/" + csv_id)
    client.post("/api/analyze/" + demo_id)
    pretrained = store.demo_artifacts
    store.clear()
    store.demo_artifacts = pretrained
    assert client.get("/api/explain/%s/0" % csv_id).status_code == 200
    assert client.get("/api/explain/%s/1" % demo_id).status_code == 200
    again = client.post("/api/analyze/" + csv_id).json()
    assert again["cached"] is True and fakes.ml.analyze_calls == 1


def test_explain(client):
    upload_id = upload_demo(client).json()["upload_id"]
    detail = assert_error(client.get("/api/explain/%s/0" % upload_id), 409)
    assert "analysis" in detail["message"].lower()
    windows = client.post("/api/analyze/" + upload_id).json()["windows"]

    response = client.get("/api/explain/%s/1" % upload_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"window", "expected_kwh", "actual_kwh", "excess_kwh", "base_kwh", "modelled_kwh",
                         "contributions", "summary_en", "method", "disclaimer"}
    assert body["window"] == windows[1] and set(body["window"]) == WINDOW_KEYS
    assert body["disclaimer"] == "Model attribution, not proven physical cause."
    assert body["modelled_kwh"] == pytest.approx(body["base_kwh"] + sum(c["shap_kwh"] for c in body["contributions"]))
    assert set(body["contributions"][0]) == {"feature", "label", "value", "typical", "shap_kwh", "direction"}

    assert_error(client.get("/api/explain/%s/99" % upload_id), 404)
    assert_error(client.get("/api/explain/%s/abc" % upload_id), 422)
    tn = client.get("/api/explain/%s/0" % upload_id, params={"state": "TN"}).json()
    assert tn["window"]["excess_inr"] == round(16.0 * 7.50)


# ------------------------------------------------------------------------------------------
# Simulate
# ------------------------------------------------------------------------------------------

def test_simulate_shape_and_fix_card_context(client, fakes):
    upload_id = upload_demo(client).json()["upload_id"]
    request = {"state": "MH", "shift_pct": 0, "pf_target": None, "dg_cut_pct": 40}
    response = client.post("/api/simulate/" + upload_id, json=request)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"simulation_id", "params", "tariff", "before", "after", "delta", "lever_savings", "fix_cards",
                         "cbam", "assumptions"}
    assert body["simulation_id"] is None
    assert body["params"] == {"state": "MH", "shift_pct": 0.0, "pf_target": None, "dg_cut_pct": 40.0, "waste_recovery_pct": 0.0}
    assert body["tariff"]["state"] == "MH" and body["tariff"]["billing_basis"] == "kVAh"
    assert set(body["before"]) == SCENARIO_KEYS and set(body["after"]) == SCENARIO_KEYS
    assert set(body["before"]["cost_breakdown"]) == {"energy_inr", "tod_adjustment_inr", "pf_or_kvah_inr", "demand_inr", "diesel_inr"}
    assert set(body["delta"]) == {"monthly_saving_inr", "saving_pct", "kwh_per_tonne", "tco2_per_tonne", "kgco2_per_lakh_va", "monthly_tco2"}
    assert body["delta"]["monthly_saving_inr"] == body["before"]["monthly_cost_inr"] - body["after"]["monthly_cost_inr"]
    assert body["lever_savings"]["dg_cut_inr"] == body["delta"]["monthly_saving_inr"]
    assert body["lever_savings"]["pf_correction_inr"] == 0 and body["lever_savings"]["load_shift_inr"] == 0
    assert any(tariff.TARIFF_NOTE in a for a in body["assumptions"])
    assert any("Model estimate" in a for a in body["assumptions"])

    # Levers left at 0/null are re-run at the recommended setting so every card has a number.
    ctx = fakes.fixcards.contexts[-1]
    assert set(ctx) == {"params", "lever_savings", "card_settings", "tariff", "before", "after", "top_window"}
    assert ctx["params"] == dict(body["params"])
    assert ctx["card_settings"] == {"shift_pct": 30, "pf_target": 0.99, "dg_cut_pct": 40.0, "waste_recovery_pct": 0.0}
    assert ctx["lever_savings"]["dg_cut_inr"] == body["lever_savings"]["dg_cut_inr"]
    pf_alone = client.post("/api/simulate/" + upload_id, json={"state": "MH", "pf_target": 0.99}).json()
    assert ctx["lever_savings"]["pf_correction_inr"] == pf_alone["delta"]["monthly_saving_inr"] > 0
    assert ctx["top_window"] is None and ctx["before"] == body["before"] and ctx["after"] == body["after"]
    assert {c["id"] for c in body["fix_cards"]} >= {"pf_correction", "dg_cut"}
    assert body["fix_cards"][0]["monthly_saving_inr"] >= body["fix_cards"][-1]["monthly_saving_inr"]

    # CBAM uses the simulated scenario: direct = Scope 1, indirect = Scope 2 shown separately.
    call = fakes.cbam.calls[0]
    assert call["own_direct_tco2_per_t"] == body["after"]["scope1_tco2_per_tonne"]
    assert call["own_indirect_tco2_per_t"] == body["after"]["scope2_tco2_per_tonne"]
    assert call["year"] == 2026 and call["default_tco2_per_t"] is None


def test_simulate_defaults_and_zero_sliders(client):
    upload_id = upload_csv(client).json()["upload_id"]
    body = client.post("/api/simulate/" + upload_id).json()
    assert body["params"]["state"] == "TN"                       # falls back to the upload's state
    assert body["after"] == body["before"]
    assert all(v == 0 for v in body["delta"].values()) and all(v == 0 for v in body["lever_savings"].values())


def test_simulate_waste_recovery_after_analysis(client, fakes):
    upload_id = upload_demo(client).json()["upload_id"]
    before_analysis = client.post("/api/simulate/" + upload_id, json={"state": "MH", "waste_recovery_pct": 100}).json()
    assert before_analysis["params"]["waste_recovery_pct"] == 0.0
    assert before_analysis["after"] == before_analysis["before"]
    assert any("ignored" in a for a in before_analysis["assumptions"])

    windows = client.post("/api/analyze/" + upload_id).json()["windows"]
    body = client.post("/api/simulate/" + upload_id, json={"state": "MH", "waste_recovery_pct": 100}).json()
    months = 365 / 30.4375
    assert body["params"]["waste_recovery_pct"] == 100.0
    assert body["after"]["monthly_kwh"] == pytest.approx(body["before"]["monthly_kwh"] - 28.0 / months, abs=0.11)
    assert body["lever_savings"]["waste_recovery_inr"] > 0
    assert body["after"]["kwh_per_tonne"] < body["before"]["kwh_per_tonne"]
    # The KPI and the lever share one basis: full recovery saves the KPI amount on the energy lines.
    for state in ("MH", "TN", "GJ"):
        kpis = client.post("/api/analyze/" + upload_id, json={"state": state}).json()["kpis"]
        full = client.post("/api/simulate/" + upload_id, json={"state": state, "waste_recovery_pct": 100}).json()
        energy_lines = sum(full["before"]["cost_breakdown"][k] - full["after"]["cost_breakdown"][k]
                           for k in ("energy_inr", "tod_adjustment_inr", "pf_or_kvah_inr"))
        assert abs(energy_lines - kpis["monthly_waste_inr"]) <= 3
        assert full["before"]["monthly_kwh"] - full["after"]["monthly_kwh"] == pytest.approx(kpis["monthly_waste_kwh"], abs=0.11)
    client.post("/api/analyze/" + upload_id, json={"state": "MH"})
    body = client.post("/api/simulate/" + upload_id, json={"state": "MH", "waste_recovery_pct": 100}).json()
    ctx = fakes.fixcards.contexts[-1]
    assert ctx["top_window"] == max(windows, key=lambda w: w["excess_inr"])   # the costliest window
    unused = client.post("/api/simulate/" + upload_id, json={"state": "MH"}).json()
    assert fakes.fixcards.contexts[-1]["card_settings"]["waste_recovery_pct"] == 50
    assert fakes.fixcards.contexts[-1]["lever_savings"]["waste_recovery_inr"] > 0
    assert unused["lever_savings"]["waste_recovery_inr"] == 0


def test_simulate_overrides_grid_factor_and_cbam_inputs(client, fakes):
    upload_id = upload_demo(client).json()["upload_id"]
    base = client.post("/api/simulate/" + upload_id, json={"state": "GJ"}).json()
    edited = client.post("/api/simulate/" + upload_id, json={
        "state": "GJ", "grid_ef": 0.727, "tariff_overrides": {"energy_rate_inr": 8.0, "demand_charge_inr_per_kva": 0},
        "cbam": {"year": 2028, "precursor_tco2_per_t": 1.9, "ets_price_eur": 80}}).json()
    assert edited["tariff"]["energy_rate_inr"] == 8.0 and edited["tariff"]["state"] == "GJ"
    assert edited["before"]["cost_breakdown"]["demand_inr"] == 0
    assert edited["before"]["cost_breakdown"]["energy_inr"] == pytest.approx(base["before"]["cost_breakdown"]["energy_inr"] * 8.0 / 4.2, abs=2)
    assert edited["before"]["monthly_scope2_tco2"] == pytest.approx(base["before"]["monthly_scope2_tco2"] * 0.727 / 0.675, rel=1e-3)
    call = fakes.cbam.calls[-1]
    assert call["year"] == 2028 and call["precursor_tco2_per_t"] == 1.9 and call["ets_price_eur"] == 80 and call["eur_inr"] is None


@pytest.mark.parametrize("request_body", [
    {"state": "MH", "pf_target": 0.5},
    {"state": "MH", "pf_target": 1.0},
    {"state": "MH", "shift_pct": 150},
    {"state": "MH", "dg_cut_pct": -5},
    {"state": "KA"},
    {"state": "MH", "grid_ef": 0},
    {"state": "MH", "tariff_overrides": {"energy_rate_inr": -3}},
    {"state": "MH", "tariff_overrides": {"billing_basis": "kW"}},
    {"state": "MH", "shift_pct": "a lot"},
])
def test_simulate_validation(client, request_body):
    upload_id = upload_csv(client).json()["upload_id"]
    assert_error(client.post("/api/simulate/" + upload_id, json=request_body), 422)


def test_simulate_endpoint_latency_on_demo(client):
    upload_id = upload_demo(client).json()["upload_id"]
    client.post("/api/analyze/" + upload_id)
    request = {"state": "MH", "shift_pct": 25, "pf_target": 0.97, "dg_cut_pct": 40, "waste_recovery_pct": 50}
    client.post("/api/simulate/" + upload_id, json=request)
    started = time.perf_counter()
    for i in range(5):
        assert client.post("/api/simulate/" + upload_id, json=dict(request, shift_pct=20 + i)).status_code == 200
    assert (time.perf_counter() - started) / 5 < 0.3


# ------------------------------------------------------------------------------------------
# Passport
# ------------------------------------------------------------------------------------------

def test_passport_baseline_only(client, fakes):
    upload = upload_demo(client).json()
    response = client.get("/api/passport/" + upload["upload_id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"passport_id", "issued_on", "plant", "period", "data_source", "data_notes", "factors",
                         "scope_table", "totals", "sdg", "simulation", "cbam", "methodology", "disclaimers"}
    assert body["plant"] == upload["plant"] and body["period"] == upload["period"]
    assert body["data_notes"] == config.DEMO_DATA_NOTES
    assert body["factors"] == {"grid": upload["grid_ef"], "diesel": upload["diesel_ef"]}
    assert len(body["issued_on"]) == 10 and body["passport_id"].startswith("CT-")
    baseline = upload["baseline"]
    assert [row["scope"] for row in body["scope_table"]] == ["Scope 1", "Scope 2"]
    for row, scope in zip(body["scope_table"], ("scope1", "scope2")):
        assert set(row) == {"scope", "source", "activity", "monthly_tco2", "tco2_per_tonne", "after_monthly_tco2", "after_tco2_per_tonne"}
        assert row["monthly_tco2"] == baseline["monthly"][scope + "_tco2"]
        assert row["tco2_per_tonne"] == baseline[scope + "_tco2_per_tonne"]
        assert row["after_monthly_tco2"] is None and row["after_tco2_per_tonne"] is None
    assert body["totals"] == {"before": {"tco2_per_tonne": baseline["tco2_per_tonne"], "kwh_per_tonne": baseline["kwh_per_tonne"],
                                         "monthly_tco2": baseline["monthly"]["total_tco2"], "monthly_tonnes": baseline["monthly"]["tonnes"]},
                              "after": None}
    assert body["sdg"]["target"] == "SDG 9.4" and body["sdg"]["after_kgco2_per_lakh_va"] is None
    assert body["sdg"]["before_kgco2_per_lakh_va"] == baseline["kgco2_per_lakh_va"]
    assert body["sdg"]["value_added_lakh_per_month"] == 30.0
    assert body["simulation"] is None
    assert any("not a certified or verified statement" in d for d in body["disclaimers"])
    assert fakes.cbam.calls[-1]["own_direct_tco2_per_t"] == baseline["scope1_tco2_per_tonne"]
    text = str(body)
    for banned in ("SDG 7", "SDG 12", "SDG 13"):
        assert banned not in text

    assert client.get("/api/passport/" + upload["upload_id"], params={"cbam_year": 2027}).json()["cbam"]["year"] == 2027
    assert_error(client.get("/api/passport/" + upload["upload_id"], params={"simulation_id": "missing"}), 404)


def test_passport_with_saved_simulation_and_pdf(client, fakes):
    upload_id = upload_demo(client).json()["upload_id"]
    sim = client.post("/api/simulate/" + upload_id, json={
        "state": "MH", "pf_target": 0.98, "dg_cut_pct": 50, "save": True, "label": "APFC plus DG plan",
        "cbam": {"year": 2027}}).json()
    assert isinstance(sim["simulation_id"], str) and sim["simulation_id"]
    row = db.get_simulation(sim["simulation_id"])
    assert row["upload_id"] == upload_id and row["label"] == "APFC plus DG plan" and row["result"] == sim
    assert row["params"]["pf_target"] == 0.98 and row["params"]["grid_ef"] == 0.675

    body = client.get("/api/passport/" + upload_id, params={"simulation_id": sim["simulation_id"]}).json()
    assert body["simulation"] == {"label": "APFC plus DG plan", "params": sim["params"],
                                  "monthly_saving_inr": sim["delta"]["monthly_saving_inr"], "tariff_name": sim["tariff"]["name"]}
    assert body["totals"]["after"]["tco2_per_tonne"] == sim["after"]["tco2_per_tonne"]
    assert body["totals"]["after"]["kwh_per_tonne"] == sim["after"]["kwh_per_tonne"]
    assert body["totals"]["before"]["monthly_tco2"] == sim["before"]["monthly_tco2"]
    assert body["scope_table"][0]["after_monthly_tco2"] == sim["after"]["monthly_scope1_tco2"]
    assert body["scope_table"][1]["after_tco2_per_tonne"] == sim["after"]["scope2_tco2_per_tonne"]
    assert body["sdg"]["after_kgco2_per_lakh_va"] == sim["after"]["kgco2_per_lakh_va"]
    assert body["cbam"]["year"] == 2027
    assert fakes.cbam.calls[-1]["own_direct_tco2_per_t"] == sim["after"]["scope1_tco2_per_tonne"]

    unlabelled = client.post("/api/simulate/" + upload_id, json={"state": "MH", "dg_cut_pct": 50, "save": True}).json()
    assert db.get_simulation(unlabelled["simulation_id"])["label"] == "DG cut 50%"

    pdf = client.get("/api/passport/%s/pdf" % upload_id, params={"simulation_id": sim["simulation_id"]})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert fakes.passport.data[-1] == body

    other = upload_csv(client).json()["upload_id"]
    assert_error(client.get("/api/passport/" + other, params={"simulation_id": sim["simulation_id"]}), 404)
    assert client.get("/api/passport/%s/pdf" % other).content.startswith(b"%PDF")
