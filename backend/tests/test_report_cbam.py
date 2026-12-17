import pytest

from app import config
from app.cbam import build_cbam_card

SHAPE = {
    "label", "year", "markup_pct", "default_tco2_per_t", "default_with_markup_tco2_per_t", "markups",
    "actual_tco2_per_t", "actual_breakdown", "own_indirect_tco2_per_t", "gap_tco2_per_t",
    "ets_price_eur", "eur_inr", "illustrative_saving_inr_per_tonne", "notes",
}

ILL = config.CBAM_ILLUSTRATIVE
DEFAULT = ILL["default_tco2_per_t"]       # 4.91 (EU default for India, CN 7326)
PRECURSOR = ILL["precursor_tco2_per_t"]   # 4.27 (CN 7207 India)
PRICE = ILL["ets_price_eur"]              # 82.32 (CBAM certificate price, Q3 2026)
FX = ILL["eur_inr"]                       # 98.58 (ECB reference rate, 16 Dec 2026)
OWN_DIRECT = 0.024
ACTUAL = round(PRECURSOR + OWN_DIRECT, 4)  # 4.294


def card(**kwargs):
    base = {"own_direct_tco2_per_t": OWN_DIRECT, "own_indirect_tco2_per_t": 0.5296}
    base.update(kwargs)
    return build_cbam_card(**base)


def test_shape_and_config_defaults():
    c = card()
    assert set(c) == SHAPE
    assert c["label"] == "Illustrative"
    assert c["year"] == 2026 and c["markup_pct"] == 10
    assert c["default_tco2_per_t"] == DEFAULT
    assert c["actual_breakdown"]["precursor_tco2_per_t"] == PRECURSOR
    assert c["ets_price_eur"] == PRICE
    assert c["eur_inr"] == FX
    assert c["markups"] == [
        {"year": 2026, "pct": 10, "value_tco2_per_t": 5.401},
        {"year": 2027, "pct": 20, "value_tco2_per_t": 5.892},
        {"year": 2028, "pct": 30, "value_tco2_per_t": 6.383},
    ]


@pytest.mark.parametrize("year,pct,marked", [
    (2026, 10, 5.401), (2027, 20, 5.892), (2028, 30, 6.383), (2031, 30, 6.383), (2025, 10, 5.401),
])
def test_markup_arithmetic_by_year(year, pct, marked):
    c = card(year=year)
    assert c["year"] == year
    assert c["markup_pct"] == pct
    assert c["default_with_markup_tco2_per_t"] == pytest.approx(marked, abs=1e-4)
    assert c["actual_tco2_per_t"] == pytest.approx(ACTUAL, abs=1e-4)
    assert c["gap_tco2_per_t"] == pytest.approx(marked - ACTUAL, abs=1e-4)
    assert c["illustrative_saving_inr_per_tonne"] == pytest.approx((marked - ACTUAL) * PRICE * FX, abs=1)


def test_year_before_first_markup_adds_note():
    assert any("2025" in n and "before" in n for n in card(year=2025)["notes"])
    assert not any("before the first" in n for n in card(year=2026)["notes"])


def test_explicit_inputs_and_scope2_not_counted():
    c = card(own_direct_tco2_per_t=0.1, own_indirect_tco2_per_t=0.9, year=2027, default_tco2_per_t=2.0,
             precursor_tco2_per_t=1.5, ets_price_eur=80.0, eur_inr=90.0)
    assert c["default_with_markup_tco2_per_t"] == 2.4
    assert c["actual_tco2_per_t"] == 1.6
    assert c["actual_breakdown"] == {"precursor_tco2_per_t": 1.5, "own_direct_tco2_per_t": 0.1}
    assert c["own_indirect_tco2_per_t"] == 0.9
    assert c["gap_tco2_per_t"] == 0.8
    assert c["illustrative_saving_inr_per_tonne"] == 5760
    same = card(own_direct_tco2_per_t=0.1, own_indirect_tco2_per_t=5.0, year=2027, default_tco2_per_t=2.0,
                precursor_tco2_per_t=1.5, ets_price_eur=80.0, eur_inr=90.0)
    assert same["actual_tco2_per_t"] == 1.6 and same["gap_tco2_per_t"] == 0.8


def test_saving_floors_at_zero_when_actual_exceeds_default():
    c = card(own_direct_tco2_per_t=0.5, precursor_tco2_per_t=6.0)
    assert c["actual_tco2_per_t"] == 6.5
    assert c["gap_tco2_per_t"] == pytest.approx(5.401 - 6.5, abs=1e-4)
    assert c["illustrative_saving_inr_per_tonne"] == 0
    assert any("no saving" in n for n in c["notes"])


def test_zero_precursor_is_respected_not_replaced_by_default():
    assert card(precursor_tco2_per_t=0.0)["actual_tco2_per_t"] == OWN_DIRECT


def test_required_notes_present():
    notes = " ".join(card()["notes"])
    lower = notes.lower()
    assert "implementing regulation (eu) 2025/2621" in lower
    assert "cn 7326" in lower
    assert "cn code" in lower
    assert "cn 7207" in lower
    assert "q3 2026" in lower
    assert "ecb" in lower
    assert "iron, steel and aluminium" in lower and "direct emissions" in lower
    assert "scope 2" in lower and "not counted" in lower
    assert "verify" in lower
    assert "precursor" in lower and "user input" in lower
    assert "not a compliance calculation" in lower
    for banned in ("SDG 7", "SDG 12", "SDG 13"):
        assert banned not in notes
