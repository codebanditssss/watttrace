import copy
import json
import re
from pathlib import Path

import pytest

from app import config
from app.passport import FOOTER_RULE_Y, _build, render_passport_pdf

FIXTURE = Path(__file__).parent / "fixtures" / "passport_sample.json"
LONG_NAME = (
    "Shree Mahalakshmi Precision Forgings, Castings and Industrial Fasteners Manufacturing "
    "Company Private Limited (Unit II, Chakan Phase 3)"
)


def page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf))


@pytest.fixture
def full():
    return json.loads(FIXTURE.read_text())


@pytest.fixture
def baseline_only(full):
    data = copy.deepcopy(full)
    data["simulation"] = None
    data["totals"]["after"] = None
    data["sdg"]["after_kgco2_per_lakh_va"] = None
    for row in data["scope_table"]:
        row["after_monthly_tco2"] = None
        row["after_tco2_per_tonne"] = None
    return data


@pytest.fixture
def stress(full):
    data = copy.deepcopy(full)
    data["plant"]["name"] = LONG_NAME
    data["plant"]["location"] = "Plot 114-B, MIDC Industrial Area Phase III, Chakan, Pune District, Maharashtra"
    data["data_source"] = "Uploaded CSV " + "very_long_file_name_" * 12 + ".csv"
    data["methodology"] = data["methodology"] * 6
    data["disclaimers"] = data["disclaimers"] * 12
    data["data_notes"] = data["data_notes"] * 4 + ["unbroken" * 200]
    data["simulation"]["label"] = "Scenario " + "with a very long label " * 10
    return data


def test_full_passport_is_one_page_pdf(full):
    pdf = render_passport_pdf(full)
    assert isinstance(pdf, bytes) and pdf.startswith(b"%PDF")
    assert page_count(pdf) == 1
    raw, info = _build(full, compress=False)
    assert page_count(raw) == 1
    assert info["notes_omitted"] == 0
    assert info["notes_bottom"] >= info["notes_floor"] > FOOTER_RULE_Y


def test_key_strings_present(full):
    raw = render_passport_pdf(full, compress=False).decode("latin-1")
    for needle in (
        "CARBON PASSPORT", "TonneTrace Carbon Passport", "Sample Forgings Pvt Ltd", "CT-2018-DEMO-0001", "2025-12-17",
        "Scope 1", "Scope 2", "CEA CO2 Baseline Database v22.0", "CEA V22.0", "IPCC 2006",
        "0.675 tCO2/MWh", "2.68 kg CO2/litre", "SDG 9.4.1 proxy", "INR 30.00 lakh/month",
        "1,882.0", "1,823.2", "ILLUSTRATIVE CBAM", "AFTER SIMULATED FIX", "MODEL ESTIMATE",
        "Rs 1,24,500/month saved", "load shift 30%", "PF target 0.99",
        "Not a certified or verified statement", "0.5535", "0.5362", "815.8", "Page 1 of 1",
    ):
        assert needle in raw, needle
    assert config.GRID_EF_SOURCE.replace("(", "\\(").replace(")", "\\)") in raw
    for banned in ("SDG 7", "SDG 12", "SDG 13"):
        assert banned not in raw


def test_scope_rows_are_separate(full):
    raw = render_passport_pdf(full, compress=False).decode("latin-1")
    assert "2.4442" in raw and "54.0162" in raw and "56.4604" in raw
    assert "1.2221" in raw and "53.4735" in raw


def test_baseline_only_passport(baseline_only):
    pdf = render_passport_pdf(baseline_only)
    assert pdf.startswith(b"%PDF") and page_count(pdf) == 1
    raw = render_passport_pdf(baseline_only, compress=False).decode("latin-1")
    assert page_count(raw.encode("latin-1")) == 1
    assert "Scope 1" in raw and "Scope 2" in raw and "CEA" in raw
    assert "AFTER SIMULATED FIX" not in raw
    assert "(After simulated fix) Tj" not in raw
    assert "Simulated fix:" not in raw
    assert "month saved" not in raw


def test_stress_case_stays_on_one_page(stress):
    pdf = render_passport_pdf(stress)
    assert pdf.startswith(b"%PDF") and page_count(pdf) == 1
    raw, info = _build(stress, compress=False)
    assert page_count(raw) == 1
    assert info["notes_omitted"] > 0
    assert info["notes_bottom"] >= info["notes_floor"]
    text = raw.decode("latin-1")
    assert "Shree Mahalakshmi Precision Forgings" in text
    assert "omitted for space" in text
    assert "Not a certified or verified statement" in text
    assert "Scope 1" in text and "Scope 2" in text and "CEA" in text


def test_sparse_and_odd_input_does_not_crash():
    assert page_count(render_passport_pdf({})) == 1
    odd = {
        "plant": {"name": "Kaveri Castings \u20b9 \u0915\u093e\u0930\u094d\u092c\u0928 CO\u2082"},
        "cbam": {"default_tco2_per_t": 0, "default_with_markup_tco2_per_t": 0, "actual_tco2_per_t": 0},
        "scope_table": [], "methodology": None, "disclaimers": [None, 3],
    }
    pdf = render_passport_pdf(odd, compress=False)
    assert page_count(pdf) == 1
    assert b"Kaveri Castings Rs" in pdf
