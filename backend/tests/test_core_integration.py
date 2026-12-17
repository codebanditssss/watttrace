"""End-to-end flow on the demo preset against the real ML and reporting modules.

Skipped while any of those modules is still missing from the tree.
"""
import time

import pytest
from fastapi.testclient import TestClient

from app import config, main, store

for _name in ("app.ml", "app.fixcards", "app.cbam", "app.passport"):
    pytest.importorskip(_name)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("core-integration")
    saved = config.DB_PATH, config.UPLOADS_DIR
    config.DB_PATH, config.UPLOADS_DIR = tmp / "carbontrace.db", tmp / "uploads"
    store.clear()
    try:
        with TestClient(main.app) as test_client:
            yield test_client
    finally:
        store.clear()
        config.DB_PATH, config.UPLOADS_DIR = saved


def test_demo_flow_end_to_end(client):
    assert client.get("/api/health").json() == {"status": "ok", "demo_model_ready": True}

    started = time.perf_counter()
    upload = client.post("/api/upload", data={"preset": "uci_demo"})
    assert upload.status_code == 200 and time.perf_counter() - started < 1.0
    upload_id = upload.json()["upload_id"]

    analysis = client.post("/api/analyze/" + upload_id)
    assert analysis.status_code == 200, analysis.text
    analysis = analysis.json()
    assert analysis["cached"] is True and analysis["trained_live"] is False
    assert analysis["model"]["type"] == "XGBoost" and len(analysis["series"]["actual"]) == 8760
    assert analysis["kpis"]["waste_windows"] == len(analysis["windows"]) > 0
    starts = [w["start"] for w in analysis["windows"]]
    assert starts == sorted(starts)
    for window in analysis["windows"]:
        assert window["tod_zone"] in ("solar", "peak", "normal", "night")
        assert window["excess_inr"] > 0 and window["excess_kgco2"] > 0

    top = max(analysis["windows"], key=lambda w: w["excess_inr"])
    explained = client.get("/api/explain/%s/%d" % (upload_id, top["window_id"]))
    assert explained.status_code == 200, explained.text
    explained = explained.json()
    assert explained["window"] == top
    assert explained["disclaimer"] == "Model attribution, not proven physical cause."
    assert 1 <= len(explained["contributions"]) <= 8
    assert explained["modelled_kwh"] == pytest.approx(
        explained["base_kwh"] + sum(c["shap_kwh"] for c in explained["contributions"]), abs=0.2)

    simulated = client.post("/api/simulate/" + upload_id, json={
        "state": "MH", "shift_pct": 0, "pf_target": 0.97, "dg_cut_pct": 40, "waste_recovery_pct": 50,
        "save": True, "label": "Integration scenario"})
    assert simulated.status_code == 200, simulated.text
    simulated = simulated.json()
    assert simulated["simulation_id"]
    assert simulated["delta"]["monthly_saving_inr"] > 0
    assert simulated["delta"]["kwh_per_tonne"] < 0 and simulated["delta"]["tco2_per_tonne"] < 0
    cards = simulated["fix_cards"]
    assert {card["id"] for card in cards} >= {"pf_correction", "dg_cut", "waste_window"}
    assert [c["monthly_saving_inr"] for c in cards] == sorted((c["monthly_saving_inr"] for c in cards), reverse=True)
    for card in cards:
        assert card["monthly_saving_inr"] > 0 and card["source_pill"] == "Model estimate"
        assert "Rs " in card["body_en"] and "Rs " in card["body_hi"]
    cbam = simulated["cbam"]
    assert cbam["label"] == "Illustrative" and cbam["year"] == 2026
    assert cbam["actual_breakdown"]["own_direct_tco2_per_t"] == simulated["after"]["scope1_tco2_per_tonne"]
    assert cbam["own_indirect_tco2_per_t"] == simulated["after"]["scope2_tco2_per_tonne"]

    # The waste KPI and the waste lever reconcile on the energy lines; only the demand charge can differ.
    full = client.post("/api/simulate/" + upload_id, json={"state": "MH", "waste_recovery_pct": 100}).json()
    lines = ("energy_inr", "tod_adjustment_inr", "pf_or_kvah_inr")
    energy_line_saving = sum(full["before"]["cost_breakdown"][k] - full["after"]["cost_breakdown"][k] for k in lines)
    assert abs(energy_line_saving - analysis["kpis"]["monthly_waste_inr"]) <= 3
    assert full["before"]["monthly_kwh"] - full["after"]["monthly_kwh"] == pytest.approx(
        analysis["kpis"]["monthly_waste_kwh"], abs=0.11)
    demand_change = full["after"]["cost_breakdown"]["demand_inr"] - full["before"]["cost_breakdown"]["demand_inr"]
    assert full["delta"]["monthly_saving_inr"] == energy_line_saving - demand_change
    assert any("change in demand charge" in a for a in full["assumptions"]) == (demand_change != 0)

    # Load shift fills the solar-window valley first, so total kWh is unchanged and it pays on the demo.
    shifted = client.post("/api/simulate/" + upload_id, json={"state": "MH", "shift_pct": 30}).json()
    assert shifted["after"]["monthly_kwh"] == shifted["before"]["monthly_kwh"]
    assert shifted["delta"]["monthly_saving_inr"] > 0
    assert "load_shift" in {card["id"] for card in shifted["fix_cards"]}

    passport = client.get("/api/passport/" + upload_id, params={"simulation_id": simulated["simulation_id"]})
    assert passport.status_code == 200, passport.text
    passport = passport.json()
    assert passport["simulation"]["label"] == "Integration scenario"
    assert passport["totals"]["after"]["tco2_per_tonne"] == simulated["after"]["tco2_per_tonne"]
    assert passport["sdg"]["target"] == "SDG 9.4"

    for params in ({"simulation_id": simulated["simulation_id"]}, {}):
        pdf = client.get("/api/passport/%s/pdf" % upload_id, params=params)
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF")


def test_csv_flow_trains_live(client):
    with open(str(config.DATA_DIR / "carbontrace_template.csv"), "rb") as handle:
        upload = client.post("/api/upload", data={"value_added_lakh_per_month": "12", "state": "GJ"},
                             files={"file": ("plant.csv", handle, "text/csv")})
    assert upload.status_code == 200, upload.text
    upload_id = upload.json()["upload_id"]
    analysis = client.post("/api/analyze/" + upload_id)
    assert analysis.status_code == 200, analysis.text
    analysis = analysis.json()
    assert analysis["cached"] is False and analysis["trained_live"] is True
    assert analysis["kpis"]["pf"]["billing_basis"] == "kWh"
    simulated = client.post("/api/simulate/" + upload_id, json={"state": "GJ", "pf_target": 0.99, "dg_cut_pct": 50})
    assert simulated.status_code == 200, simulated.text
    assert client.get("/api/passport/%s/pdf" % upload_id).content.startswith(b"%PDF")
