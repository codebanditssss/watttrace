import copy

import pytest

from app.fixcards import ADEETIE_LABEL, build_fix_cards, format_indian_number, format_inr

MH_TARIFF = {
    "state": "MH", "name": "Maharashtra (MSEDCL HT Industrial)", "discom": "MSEDCL",
    "billing_basis": "kVAh", "energy_rate_inr": 8.60, "demand_charge_inr_per_kva": 583,
    "tod": [
        {"zone": "solar", "label": "Solar hours", "start_hour": 9, "end_hour": 17, "adj_pct": -15},
        {"zone": "peak", "label": "Peak hours", "start_hour": 17, "end_hour": 24, "adj_pct": 20},
        {"zone": "normal", "label": "Normal", "start_hour": 0, "end_hour": 9, "adj_pct": 0},
    ],
    "pf": {"penalty_below": None, "penalty_pct_per_point": 0, "incentive_above": None,
           "incentive_pct_per_point": 0},
    "note": "Illustrative tariff preset, verify against the current SERC tariff order",
}
TN_TARIFF = {
    "state": "TN", "name": "Tamil Nadu (TANGEDCO HT Industrial)", "discom": "TANGEDCO",
    "billing_basis": "kWh", "energy_rate_inr": 7.25, "demand_charge_inr_per_kva": 608,
    "tod": [{"zone": "solar", "label": "Solar hours", "start_hour": 10, "end_hour": 16, "adj_pct": -10}],
    "pf": {"penalty_below": 0.90, "penalty_pct_per_point": 1.0, "incentive_above": None,
           "incentive_pct_per_point": 0},
    "note": "Illustrative tariff preset, verify against the current SERC tariff order",
}


def scenario(cost, pf, diesel, s1, s2):
    return {
        "monthly_cost_inr": cost,
        "cost_breakdown": {"energy_inr": 0, "tod_adjustment_inr": 0, "pf_or_kvah_inr": 0,
                           "demand_inr": 0, "diesel_inr": 0},
        "monthly_kwh": 80024.0, "monthly_kvah": 99285.0, "avg_power_factor": pf, "peak_kva": 190.0,
        "monthly_diesel_litres": diesel, "kwh_per_tonne": 815.84,
        "scope1_tco2_per_tonne": round(s1 / 102, 4), "scope2_tco2_per_tonne": round(s2 / 102, 4),
        "tco2_per_tonne": round((s1 + s2) / 102, 4), "monthly_scope1_tco2": s1,
        "monthly_scope2_tco2": s2, "monthly_tco2": s1 + s2,
        "kgco2_per_lakh_va": round((s1 + s2) * 1000 / 30, 4),
    }


@pytest.fixture
def ctx():
    return {
        "params": {"shift_pct": 0, "pf_target": None, "dg_cut_pct": 0, "waste_recovery_pct": 0,
                   "state": "MH"},
        "card_settings": {"shift_pct": 30, "pf_target": 0.99, "dg_cut_pct": 50, "waste_recovery_pct": 50},
        "lever_savings": {
            "load_shift_inr": 41250, "pf_correction_inr": 124500, "dg_cut_inr": 30720,
            "waste_recovery_inr": 18400,
            "load_shift_tco2": 0.0, "pf_correction_tco2": 0.0, "dg_cut_tco2": 0.1448,
            "waste_recovery_tco2": 1.62,
        },
        "tariff": copy.deepcopy(MH_TARIFF),
        "before": scenario(1012000, 0.806, 912.0, 2.4442, 54.0162),
        "after": scenario(887500, 0.99, 456.0, 1.2221, 53.4735),
        "top_window": {
            "window_id": 7, "start": "2018-03-04T22:00:00", "end": "2018-03-05T04:00:00",
            "duration_hours": 6.0, "actual_kwh": 900.0, "expected_kwh": 480.0, "excess_kwh": 420.0,
            "excess_pct": 87.5, "peak_z": 4.8, "load_type": "Light", "shift": "C",
            "headline": "Sunday night idle load", "tod_zone": "normal", "excess_inr": 3612,
            "excess_kgco2": 283.5,
        },
    }


@pytest.mark.parametrize("value,expected", [
    (0, "Rs 0"), (999, "Rs 999"), (1000, "Rs 1,000"), (124500, "Rs 1,24,500"),
    (12345678, "Rs 1,23,45,678"), (99999.6, "Rs 1,00,000"), (-124500, "-Rs 1,24,500"),
    (None, "Rs 0"),
])
def test_format_inr(value, expected):
    assert format_inr(value) == expected


def test_format_indian_number_boundaries():
    assert format_indian_number(100000) == "1,00,000"
    assert format_indian_number(10000000) == "1,00,00,000"
    assert format_indian_number(12) == "12"


def test_cards_ordered_by_saving_desc(ctx):
    cards = build_fix_cards(ctx)
    assert [c["id"] for c in cards] == ["pf_correction", "load_shift", "dg_cut", "waste_window"]
    savings = [c["monthly_saving_inr"] for c in cards]
    assert savings == sorted(savings, reverse=True) == [124500, 41250, 30720, 18400]


def test_card_shape_and_languages(ctx):
    keys = {"id", "title_en", "title_hi", "body_en", "body_hi", "monthly_saving_inr",
            "monthly_tco2_saving", "effort", "adeetie_eligible", "adeetie_label", "source_pill"}
    for card in build_fix_cards(ctx):
        assert set(card) == keys
        rupees = format_inr(card["monthly_saving_inr"]) + "/month"
        assert rupees in card["body_en"]
        assert rupees in card["body_hi"]
        assert rupees in card["title_hi"]
        for field in ("title_en", "title_hi", "body_en", "body_hi"):
            assert card[field].strip()
            assert card[field].isascii(), "cards stay ASCII so they also print in the PDF fonts"
        assert card["title_en"] != card["title_hi"] and card["body_en"] != card["body_hi"]
        assert card["source_pill"] == "Model estimate"
        assert card["effort"] in ("No capex", "Low capex", "Capex")


def test_zero_and_negative_savings_are_skipped(ctx):
    ctx["lever_savings"]["load_shift_inr"] = 0
    ctx["lever_savings"]["dg_cut_inr"] = -500
    ctx["lever_savings"]["waste_recovery_inr"] = 0.3
    assert [c["id"] for c in build_fix_cards(ctx)] == ["pf_correction"]
    ctx["lever_savings"] = {}
    assert build_fix_cards(ctx) == []


def test_adeetie_only_for_equipment_fix(ctx):
    cards = {c["id"]: c for c in build_fix_cards(ctx)}
    pf = cards["pf_correction"]
    assert pf["adeetie_eligible"] is True
    assert pf["adeetie_label"] == ADEETIE_LABEL == "Potentially ADEETIE-eligible (BEE interest subvention)"
    assert pf["effort"] == "Low capex"
    for card_id in ("load_shift", "dg_cut", "waste_window"):
        assert cards[card_id]["adeetie_eligible"] is False
        assert cards[card_id]["adeetie_label"] == "No-capex operational fix"
        assert cards[card_id]["effort"] == "No capex"


def test_settings_come_from_card_settings_then_params(ctx):
    cards = {c["id"]: c for c in build_fix_cards(ctx)}
    assert "30% of Maximum-load" in cards["load_shift"]["title_en"]
    assert "10 am-4 pm" in cards["load_shift"]["title_en"]
    assert "10am-4pm" in cards["load_shift"]["title_hi"]
    assert "0.99" in cards["pf_correction"]["title_en"]
    assert "50%" in cards["dg_cut"]["title_en"]
    assert "50%" in cards["waste_window"]["body_en"]

    del ctx["card_settings"]
    ctx["params"].update({"shift_pct": 20, "pf_target": 0.95, "dg_cut_pct": 75})
    cards = {c["id"]: c for c in build_fix_cards(ctx)}
    assert "20% of Maximum-load" in cards["load_shift"]["title_en"]
    assert "0.95" in cards["pf_correction"]["title_en"]
    assert "75%" in cards["dg_cut"]["title_en"]


def test_pf_card_follows_billing_basis(ctx):
    kvah = {c["id"]: c for c in build_fix_cards(ctx)}["pf_correction"]
    assert "kVAh" in kvah["body_en"] and "kVAh" in kvah["body_hi"]
    assert "penalty" not in kvah["body_en"].lower()
    assert "0.81" in kvah["body_en"]

    ctx["tariff"] = copy.deepcopy(TN_TARIFF)
    kwh = {c["id"]: c for c in build_fix_cards(ctx)}["pf_correction"]
    assert "PF penalty below 0.90" in kwh["body_en"]
    assert "penalty" in kwh["body_hi"].lower()
    assert "kVAh" not in kwh["body_en"]


def test_waste_card_uses_top_window_and_falls_back(ctx):
    card = {c["id"]: c for c in build_fix_cards(ctx)}["waste_window"]
    assert card["title_en"] == "Switch off the Sunday night idle load"
    assert "Sunday raat" in card["title_hi"]
    assert "420 kWh" in card["body_en"] and "Rs 3,612" in card["body_en"]

    ctx["top_window"] = None
    card = {c["id"]: c for c in build_fix_cards(ctx)}["waste_window"]
    assert "flagged waste windows" in card["title_en"]
    assert "Rs 18,400/month" in card["body_en"] and "Rs 18,400/month" in card["body_hi"]


def test_carbon_figures_are_passed_through_not_computed(ctx):
    cards = {c["id"]: c for c in build_fix_cards(ctx)}
    assert cards["dg_cut"]["monthly_tco2_saving"] == 0.1448
    assert "0.14 tCO2/month" in cards["dg_cut"]["body_en"]
    assert cards["waste_window"]["monthly_tco2_saving"] == 1.62
    assert "1.62 tCO2/month" in cards["waste_window"]["body_hi"]
    assert cards["load_shift"]["monthly_tco2_saving"] == 0.0


def test_no_certain_eligibility_claims_and_single_sdg(ctx):
    for card in build_fix_cards(ctx):
        blob = " ".join(str(v) for v in card.values())
        assert "ADEETIE-eligible" not in blob.replace("Potentially ADEETIE-eligible", "")
        for banned in ("SDG 7", "SDG 12", "SDG 13"):
            assert banned not in blob
