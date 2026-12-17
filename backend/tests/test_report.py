"""Consumption report endpoint and renderer, isolated from the working database."""
import re
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, db, main, report, store, tariff


def page_count(pdf):
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "report.db")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "warm_up", db.init_db)
    store.clear()
    with TestClient(main.app) as client:
        yield client
    store.clear()


def demo_id(client):
    response = client.post("/api/upload", data={"preset": "uci_demo"})
    assert response.status_code == 200, response.text
    return response.json()["upload_id"]


def data_for(upload_id, daily=None, state="MH"):
    entry = store.get(upload_id)
    selected = tariff.get_tariff(state)
    return {
        "plant": entry.meta["plant"], "period": entry.meta["period"],
        "interval_minutes": entry.interval_minutes, "baseline": entry.meta["baseline"],
        "bill": tariff.compute_bill(entry.df, selected, interval_minutes=entry.interval_minutes),
        "state": state, "tariff": selected, "daily": daily,
        "data_notes": main._data_notes(entry.meta),
    }


def test_baseline_endpoint_magic_page_count_and_content(client):
    upload_id = demo_id(client)
    response = client.get("/api/report/%s/pdf" % upload_id)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "TonneTrace_Consumption_Report.pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF") and page_count(response.content) == 1
    data = data_for(upload_id)
    raw = report.render_consumption_pdf(data, compress=False)
    for text in ("TonneTrace", "Consumption report", "Sample Forgings", "Scope 1", "Scope 2",
                 "Production", "Energy intensity", "Monthly cost breakdown", "Demand",
                 "Time-of-day", "Diesel", "tCO2/tonne", "0.675 tCO2/MWh", "IPCC 2006",
                 "not a certified", "synthetic", "Baseline report"):
        assert text.encode() in raw, text
    assert "{:,.1f}".format(data["baseline"]["monthly"]["kwh"]).encode() in raw
    assert tariff.format_inr(data["bill"]["monthly_cost_inr"]).encode() in raw
    assert "%.4f" % data["baseline"]["monthly"]["scope1_tco2"] in raw.decode("latin1")
    assert "%.4f" % data["baseline"]["monthly"]["scope2_tco2"] in raw.decode("latin1")


def test_analysed_endpoint_uses_saved_artifacts_for_daily_data(client):
    upload_id = demo_id(client)
    entry = store.get(upload_id)
    entry.set_artifacts(SimpleNamespace(
        expected_kwh=entry.df["kwh"].to_numpy() * .9,
        is_waste=np.zeros(len(entry.df), dtype=bool)), {}, True)
    response = client.get("/api/report/%s/pdf?state=GJ" % upload_id)
    assert response.status_code == 200 and page_count(response.content) == 2
    daily = main._series_and_daily(entry)["daily"]
    raw = report.render_consumption_pdf(data_for(upload_id, daily, "GJ"), compress=False)
    assert page_count(raw) == 2
    for text in ("Daily grid consumption", "Expected kWh", "Showing 31 of", "GJ"):
        assert text.encode() in raw
    assert daily[-1]["d"].encode() in raw
    assert "{:,.1f}".format(daily[-1]["expected"]).encode() in raw


def test_report_errors(client):
    assert client.get("/api/report/not-real/pdf").status_code == 404
    upload_id = demo_id(client)
    assert client.get("/api/report/%s/pdf?state=XX" % upload_id).status_code == 422


def test_long_labels_do_not_expand_baseline_beyond_two_pages(client):
    data = data_for(demo_id(client))
    data["plant"]["name"] = "<unsafe & name> " * 100
    data["plant"]["location"] = "Long location " * 100
    assert 1 <= page_count(report.render_consumption_pdf(data)) <= 2


def test_sample_download_is_mapped(client):
    response = client.get("/api/samples/tonnetrace_sample")
    assert main.SAMPLE_FILES["tonnetrace_sample"] == "tonnetrace_sample_upload.csv"
    # Worker D supplies this file independently.
    if (config.DATA_DIR / main.SAMPLE_FILES["tonnetrace_sample"]).is_file():
        assert response.status_code == 200
        assert response.content.startswith(b"timestamp,kwh,kvarh,power_factor,")
