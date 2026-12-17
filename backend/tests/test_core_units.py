"""Unit tests for ingest, emissions, tariff and the simulator (no HTTP, no ML)."""
import io
import math
import time

import numpy as np
import pandas as pd
import pytest

from app import config, demo_data, emissions, ingest, simulate, tariff

TEMPLATE = config.DATA_DIR / "carbontrace_template.csv"
MONTH_FACTOR = 30.4375 * 6.0  # a 4-hour frame is 1/6 day, so period totals x this = monthly


def csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")


@pytest.fixture(scope="module")
def template() -> pd.DataFrame:
    if not TEMPLATE.is_file():
        demo_data.write_sample_files()
    return pd.read_csv(TEMPLATE)


def tiny_frame(hours) -> pd.DataFrame:
    """Four hourly intervals, 1,000 kWh at PF 0.8 (1,250 kVAh), 20 L diesel, 2 t."""
    frame = pd.DataFrame({
        "timestamp": [pd.Timestamp(2024, 1, 1, h) for h in hours],
        "kwh": [100.0, 200.0, 300.0, 400.0],
        "kvarh_lag": [75.0, 150.0, 225.0, 300.0],
        "kvarh_lead": 0.0,
        "power_factor": 0.8,
        "diesel_litres": [0.0, 10.0, 0.0, 10.0],
        "tonnes_produced": 0.5,
        "shift": "A",
        "load_type": "Medium",
    })
    frame.attrs["interval_minutes"] = 60
    return frame


# ------------------------------------------------------------------------------------------
# ingest
# ------------------------------------------------------------------------------------------

def test_template_parses_to_canonical_frame(template):
    frame, warnings = ingest.parse_csv(csv_bytes(template))
    assert list(frame.columns) == config.CANONICAL_COLUMNS
    assert len(frame) == 96 * 14
    assert frame.attrs["interval_minutes"] == 15
    assert warnings == []
    assert frame["timestamp"].is_monotonic_increasing
    assert str(frame["timestamp"].dtype) == "datetime64[ns]"
    assert frame["kvarh_lag"].iloc[0] == pytest.approx(2.95)
    assert set(frame["load_type"]) <= set(config.LOAD_TYPES)
    demo = demo_data.load_demo_frame().head(len(frame))
    assert frame["kwh"].sum() == pytest.approx(demo["kwh"].sum())


def test_missing_required_columns_are_all_reported(template):
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(template.drop(columns=["kwh", "tonnes_produced"])))
    text = " ".join(err.value.errors)
    assert "'kwh'" in text and "'tonnes_produced'" in text


def test_needs_kvarh_or_power_factor(template):
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(template.drop(columns=["kvarh", "power_factor"])))
    assert any("kvarh" in e and "power_factor" in e for e in err.value.errors)


def test_negative_values_rejected(template):
    bad = template.copy()
    bad.loc[5, "kwh"] = -1.0
    bad.loc[7, "diesel_litres"] = -2.0
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(bad))
    text = " ".join(err.value.errors)
    assert "'kwh' has 1 negative" in text and "line 7" in text
    assert "'diesel_litres' has 1 negative" in text


def test_non_numeric_values_rejected(template):
    bad = template.copy()
    bad["kwh"] = bad["kwh"].astype(object)
    bad.loc[3, "kwh"] = "abc"
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(bad))
    assert any("non-numeric" in e for e in err.value.errors)


def test_unparseable_timestamps_rejected(template):
    bad = template.copy()
    bad.loc[10, "timestamp"] = "not a date"
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(bad))
    assert any("timestamp" in e and "could not be parsed" in e for e in err.value.errors)


def test_less_than_seven_days_rejected(template):
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(template.head(96 * 5)))
    assert any("at least 7 days" in e for e in err.value.errors)


def test_no_production_rejected(template):
    bad = template.copy()
    bad["tonnes_produced"] = 0.0
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(bad))
    assert "no production" in err.value.message


def test_unsupported_interval_rejected(template):
    half_hourly = template.iloc[::2].reset_index(drop=True)
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(half_hourly))
    assert any("30 minutes" in e for e in err.value.errors)


def test_empty_and_garbage_files_rejected():
    with pytest.raises(ingest.IngestError):
        ingest.parse_csv(b"")
    with pytest.raises(ingest.IngestError):
        ingest.parse_csv(b"timestamp,kwh,kvarh,tonnes_produced\n")


def test_power_factor_derived_from_kvarh(template):
    frame, _ = ingest.parse_csv(csv_bytes(template.drop(columns=["power_factor"])))
    kwh, kvarh = frame["kwh"].iloc[100], frame["kvarh_lag"].iloc[100]
    assert frame["power_factor"].iloc[100] == pytest.approx(kwh / math.hypot(kwh, kvarh), abs=1e-4)


def test_kvarh_derived_from_power_factor(template):
    frame, _ = ingest.parse_csv(csv_bytes(template.drop(columns=["kvarh"])))
    reference, _ = ingest.parse_csv(csv_bytes(template))
    # The template's power factor is rounded to 4 decimals, so the round trip is close but not exact.
    assert frame["kvarh_lag"].sum() == pytest.approx(reference["kvarh_lag"].sum(), rel=0.01)
    assert (frame["kvarh_lead"] == 0).all()


def test_optional_columns_get_defaults_and_warnings(template):
    slim = template.drop(columns=["diesel_litres", "shift", "load_type"])
    frame, warnings = ingest.parse_csv(csv_bytes(slim))
    assert (frame["diesel_litres"] == 0).all()
    assert set(frame["shift"]) == {"A", "B", "C"}
    assert frame.loc[frame["timestamp"].dt.hour == 7, "shift"].eq("A").all()
    assert frame.loc[frame["timestamp"].dt.hour == 23, "shift"].eq("C").all()
    assert set(frame["load_type"]) == {"Light", "Medium", "Maximum"}
    joined = " ".join(warnings)
    assert "diesel" in joined and "shift" in joined and "load_type" in joined
    assert "inferred from the typical schedule" in joined


def test_load_type_is_inferred_from_the_schedule_not_the_reading(template):
    slim = template.drop(columns=["load_type"])
    frame, _ = ingest.parse_csv(csv_bytes(slim))

    # One label per (weekday or weekend, time of day) slot: every interval in a slot shares it.
    stamps = frame["timestamp"]
    slot = [stamps.dt.dayofweek >= 5, stamps.dt.hour * 60 + stamps.dt.minute]
    assert frame["load_type"].groupby(slot).nunique().eq(1).all()
    # Slots that normally produce nothing are Light; the busiest weekday slots are Maximum.
    assert frame.loc[stamps.dt.hour == 3, "load_type"].eq("Light").all()
    typical = frame["kwh"].groupby(slot).transform("median")
    assert frame.loc[typical == typical.max(), "load_type"].eq("Maximum").all()

    # A spike in a single reading must not change that interval's label (no leak of the actual kWh).
    spiked = slim.copy()
    quiet = 96 * 2 + 12            # 03:00 on the third day
    spiked.loc[quiet, "kwh"] = 500.0
    spiked.loc[quiet, "tonnes_produced"] = 0.5
    after, _ = ingest.parse_csv(csv_bytes(spiked))
    assert after["kwh"].iloc[quiet] == 500.0
    assert after["load_type"].iloc[quiet] == "Light"
    assert after["load_type"].equals(frame["load_type"])


def test_blank_load_types_are_filled_from_the_schedule(template):
    partial = template.copy()
    partial.loc[100:199, "load_type"] = None
    frame, _ = ingest.parse_csv(csv_bytes(partial))
    inferred, _ = ingest.parse_csv(csv_bytes(template.drop(columns=["load_type"])))
    assert frame["load_type"].iloc[100:200].tolist() == inferred["load_type"].iloc[100:200].tolist()
    assert frame["load_type"].iloc[200:].tolist() == template["load_type"].iloc[200:].tolist()


def test_load_type_inference_without_per_interval_production(template):
    lumpy = template.drop(columns=["load_type"])
    lumpy["tonnes_produced"] = 0.0
    lumpy.loc[lumpy.index % 96 == 95, "tonnes_produced"] = 4.0     # one production entry per day
    frame, _ = ingest.parse_csv(csv_bytes(lumpy))
    assert set(frame["load_type"]) == {"Light", "Medium", "Maximum"}


def test_duplicates_dropped_with_warning(template):
    doubled = pd.concat([template, template.head(3)], ignore_index=True)
    frame, warnings = ingest.parse_csv(csv_bytes(doubled))
    assert len(frame) == len(template)
    assert any("3 duplicate" in w for w in warnings)


def test_small_gaps_filled_with_warning(template):
    holed = template.drop(index=[200, 201, 500]).reset_index(drop=True)
    frame, warnings = ingest.parse_csv(csv_bytes(holed))
    assert len(frame) == len(template)
    assert any("3 missing interval" in w for w in warnings)
    assert frame["timestamp"].diff().dropna().eq(pd.Timedelta(minutes=15)).all()
    assert frame["tonnes_produced"].iloc[200] == 0.0
    assert not frame.isna().any().any()


def test_large_gaps_rejected(template):
    holed = template.drop(index=range(200, 500)).reset_index(drop=True)
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(holed))
    assert "missing" in err.value.message.lower()


def test_hourly_data_and_day_first_timestamps(template):
    hourly = template.copy()
    hourly["timestamp"] = pd.to_datetime(hourly["timestamp"])
    hourly = hourly.groupby(hourly["timestamp"].dt.floor("60min")).agg(
        kwh=("kwh", "sum"), kvarh=("kvarh", "sum"), tonnes_produced=("tonnes_produced", "sum")).reset_index()
    hourly["timestamp"] = hourly["timestamp"].dt.strftime("%d/%m/%Y %H:%M")
    frame, _ = ingest.parse_csv(csv_bytes(hourly))
    assert frame.attrs["interval_minutes"] == 60
    assert len(frame) == 24 * 14
    assert frame["timestamp"].iloc[-1] == pd.Timestamp("2018-01-14 23:00")


def test_unknown_load_type_rejected(template):
    bad = template.copy()
    bad.loc[0, "load_type"] = "Turbo"
    with pytest.raises(ingest.IngestError) as err:
        ingest.parse_csv(csv_bytes(bad))
    assert any("Turbo" in e for e in err.value.errors)


def test_demo_loader():
    frame, warnings = ingest.load_demo()
    assert len(frame) == 35040 and frame.attrs["interval_minutes"] == 15 and warnings == []


# ------------------------------------------------------------------------------------------
# emissions
# ------------------------------------------------------------------------------------------

def test_baseline_against_hand_computed_numbers():
    base = emissions.compute_baseline(tiny_frame([8, 9, 10, 11]), interval_minutes=60, value_added_lakh_per_month=10.0)
    scope1 = 20 * 2.68 / 1000          # 0.0536 t
    scope2 = 1000 / 1000 * 0.675       # 0.675 t
    assert base["total_kwh"] == 1000.0 and base["total_tonnes"] == 2.0 and base["total_diesel_litres"] == 20.0
    assert base["monthly"]["kwh"] == pytest.approx(1000 * MONTH_FACTOR, abs=0.06)
    assert base["monthly"]["diesel_litres"] == pytest.approx(20 * MONTH_FACTOR, abs=0.06)
    assert base["monthly"]["scope1_tco2"] == pytest.approx(scope1 * MONTH_FACTOR, abs=1e-4)
    assert base["monthly"]["scope2_tco2"] == pytest.approx(scope2 * MONTH_FACTOR, abs=1e-4)
    assert base["monthly"]["total_tco2"] == pytest.approx((scope1 + scope2) * MONTH_FACTOR, abs=1e-4)
    assert base["scope1_tco2_per_tonne"] == 0.0268
    assert base["scope2_tco2_per_tonne"] == 0.3375
    assert base["tco2_per_tonne"] == 0.3643
    assert base["kwh_per_tonne"] == (1000 + 20 * 3.5) / 2          # 535.0
    assert base["kgco2_per_lakh_va"] == pytest.approx((scope1 + scope2) * MONTH_FACTOR * 1000 / 10.0, abs=0.01)
    assert base["avg_power_factor"] == 0.8


def test_baseline_uses_the_grid_factor_argument():
    frame = tiny_frame([8, 9, 10, 11])
    base = emissions.compute_baseline(frame, interval_minutes=60, value_added_lakh_per_month=10.0, grid_ef=0.727)
    assert base["scope2_tco2_per_tonne"] == 0.3635
    with pytest.raises(ValueError):
        emissions.compute_baseline(frame.assign(tonnes_produced=0.0), interval_minutes=60, value_added_lakh_per_month=10.0)


# ------------------------------------------------------------------------------------------
# tariff
# ------------------------------------------------------------------------------------------

def test_presets_have_the_contract_shape():
    assert set(tariff.TARIFF_PRESETS) == {"MH", "TN", "GJ"}
    for state, preset in tariff.TARIFF_PRESETS.items():
        assert preset["state"] == state
        assert preset["billing_basis"] in ("kVAh", "kWh")
        assert preset["note"].endswith(tariff.TARIFF_NOTE)   # notes cite the tariff order, then this caveat
        assert set(preset["pf"]) == {"penalty_below", "penalty_pct_per_point", "incentive_above", "incentive_pct_per_point"}
        covered = sorted(h for slot in preset["tod"] for h in range(slot["start_hour"], slot["end_hour"]))
        assert covered == list(range(24))
        for slot in preset["tod"]:
            assert set(slot) == {"zone", "label", "start_hour", "end_hour", "adj_pct"}
            if slot["zone"] in ("solar", "peak"):
                assert 10 <= abs(slot["adj_pct"]) <= 25
    gj_slabs = tariff.TARIFF_PRESETS["GJ"]["demand_slabs"]
    assert [s["upto_kva"] for s in gj_slabs] == [500, 1000, None]
    assert "demand_slabs" not in tariff.TARIFF_PRESETS["MH"] and "demand_slabs" not in tariff.TARIFF_PRESETS["TN"]
    assert tariff.TARIFF_PRESETS["MH"]["billing_basis"] == "kVAh"
    assert tariff.TARIFF_PRESETS["TN"]["billing_basis"] == "kWh"


def test_tod_zones():
    mh, tn, gj = (tariff.get_tariff(s) for s in ("MH", "TN", "GJ"))
    assert [tariff.tod_zone(h, mh) for h in (0, 8, 9, 16, 17, 23)] == ["normal", "normal", "solar", "solar", "peak", "peak"]
    assert [tariff.tod_zone(h, tn) for h in (4, 5, 6, 10, 16, 18, 22)] == ["night", "normal", "peak", "normal", "normal", "peak", "night"]
    assert [tariff.tod_zone(h, gj) for h in (5, 6, 7, 11, 16, 21, 23)] == ["normal", "normal", "peak", "solar", "solar", "peak", "normal"]


def test_get_tariff_overrides_and_validation():
    edited = tariff.get_tariff("mh", {"energy_rate_inr": 9.1, "pf": {"penalty_below": 0.92}, "state": "XX"})
    assert edited["energy_rate_inr"] == 9.1 and edited["pf"]["penalty_below"] == 0.92 and edited["state"] == "MH"
    assert tariff.TARIFF_PRESETS["MH"]["energy_rate_inr"] == 8.44
    with pytest.raises(ValueError):
        tariff.get_tariff("KA")
    with pytest.raises(ValueError):
        tariff.get_tariff("MH", {"energy_rate_inr": -1})
    with pytest.raises(ValueError):
        tariff.get_tariff("MH", {"billing_basis": "kW"})
    with pytest.raises(ValueError):
        tariff.get_tariff("MH", {"tod": [{"zone": "solar", "start_hour": 10, "end_hour": 9, "adj_pct": -10}]})
    with pytest.raises(ValueError):
        tariff.get_tariff("MH", {"surprise": 1})


def test_kvah_bill_against_hand_computed_numbers():
    # MH: 08:00 normal 0%, 10:00 and 12:00 solar -15%, 18:00 peak +25%; billed on kVAh at Rs 8.44.
    bill = tariff.compute_bill(tiny_frame([8, 10, 12, 18]), tariff.get_tariff("MH"), interval_minutes=60)
    parts = bill["cost_breakdown"]
    assert parts["energy_inr"] == round(1000 * 8.44 * MONTH_FACTOR)                       # kWh x rate
    assert parts["pf_or_kvah_inr"] == round((1250 - 1000) * 8.44 * MONTH_FACTOR)          # extra kVAh over kWh
    assert parts["tod_adjustment_inr"] == round(8.44 * (250 * -0.15 + 375 * -0.15 + 500 * 0.25) * MONTH_FACTOR)
    assert parts["demand_inr"] == 500 * 650                                               # 500 kVA peak, once a month
    assert parts["diesel_inr"] == round(20 * 98.55 * MONTH_FACTOR)
    assert bill["monthly_cost_inr"] == sum(parts.values())
    assert bill["avg_power_factor"] == 0.8 and bill["peak_kva"] == 500.0
    assert bill["monthly_kvah"] == pytest.approx(1250 * MONTH_FACTOR, abs=0.06)
    assert bill["monthly_diesel_litres"] == pytest.approx(20 * MONTH_FACTOR, abs=0.06)


def test_kwh_bill_with_pf_penalty_against_hand_computed_numbers():
    # TN: 08:00 peak +25% (06-10), 10:00 and 12:00 normal (no solar slot), 18:00 peak +25%; Rs 7.50/kWh.
    bill = tariff.compute_bill(tiny_frame([8, 10, 12, 18]), tariff.get_tariff("TN"), interval_minutes=60)
    parts = bill["cost_breakdown"]
    assert parts["energy_inr"] == round(1000 * 7.50 * MONTH_FACTOR)
    assert parts["tod_adjustment_inr"] == round(7.50 * (100 * 0.25 + 400 * 0.25) * MONTH_FACTOR)
    # PF 0.80 is 10 points below 0.90 -> 10% of energy charges.
    assert parts["pf_or_kvah_inr"] == pytest.approx(0.10 * 1000 * 7.50 * MONTH_FACTOR, abs=1)
    assert parts["demand_inr"] == 500 * 608
    assert bill["monthly_cost_inr"] == sum(parts.values())


def test_kwh_bill_pf_incentive_and_no_penalty_zone():
    frame = tiny_frame([8, 10, 12, 18])
    good = frame.assign(kvarh_lag=frame["kwh"] * math.tan(math.acos(0.97)))
    gj = tariff.compute_bill(good, tariff.get_tariff("GJ"), interval_minutes=60)["cost_breakdown"]
    # 2 points above 0.95 at 0.5% per point -> 1% rebate on energy charges.
    assert gj["pf_or_kvah_inr"] == pytest.approx(-0.01 * 1000 * 4.20 * MONTH_FACTOR, abs=2)
    tn = tariff.compute_bill(good, tariff.get_tariff("TN"), interval_minutes=60)["cost_breakdown"]
    assert tn["pf_or_kvah_inr"] == 0


def test_demand_charge_averages_calendar_month_peaks():
    frame = tiny_frame([8, 10, 12, 18])
    frame["timestamp"] = [pd.Timestamp("2024-01-31 22:00"), pd.Timestamp("2024-01-31 23:00"),
                          pd.Timestamp("2024-02-01 00:00"), pd.Timestamp("2024-02-01 01:00")]
    bill = tariff.compute_bill(frame, tariff.get_tariff("MH"), interval_minutes=60)
    # January peak 250 kVA, February peak 500 kVA, two rows each.
    assert bill["peak_kva"] == 375.0
    assert bill["cost_breakdown"]["demand_inr"] == 375 * 650


def test_slabbed_demand_charge_is_progressive():
    slabs = tariff.TARIFF_PRESETS["GJ"]["demand_slabs"]
    assert tariff._slabbed_demand_charge(0.0, slabs) == 0.0                       # zero demand
    assert tariff._slabbed_demand_charge(300.0, slabs) == 300 * 150             # below the first slab boundary
    assert tariff._slabbed_demand_charge(600.0, slabs) == 500 * 150 + 100 * 260                     # across 500
    assert tariff._slabbed_demand_charge(1200.0, slabs) == 500 * 150 + 500 * 260 + 200 * 475        # above 1000
    assert tariff._slabbed_demand_charge(642.2, slabs) == pytest.approx(500 * 150 + 142.2 * 260)


def test_gujarat_bill_uses_the_slabbed_demand_charge():
    # Billing demand 642.2 kVA: 500 x Rs 150 + 142.2 x Rs 260 = Rs 1,11,972, not 175.4 x kVA or 475 x kVA.
    frame = tiny_frame([8, 9, 10, 11])
    frame["kwh"] = [100.0, 200.0, 300.0, 642.2]
    frame["kvarh_lag"] = 0.0
    bill = tariff.compute_bill(frame, tariff.get_tariff("GJ"), interval_minutes=60)
    assert bill["peak_kva"] == 642.2
    assert bill["cost_breakdown"]["demand_inr"] == round(500 * 150 + 142.2 * 260)
    assert bill["cost_breakdown"]["demand_inr"] != round(175.4 * 642.2)
    assert bill["cost_breakdown"]["demand_inr"] != round(475 * 642.2)
    # A flat-rate override replaces the slabs instead of being silently ignored.
    flat = tariff.get_tariff("GJ", {"demand_charge_inr_per_kva": 200})
    assert tariff.compute_bill(frame, flat, interval_minutes=60)["cost_breakdown"]["demand_inr"] == round(200 * 642.2)


def test_price_kwh_follows_tod_and_billing_basis():
    stamps = pd.to_datetime(["2024-01-01 08:00", "2024-01-01 10:00", "2024-01-01 18:00"])
    tn = tariff.price_kwh(stamps, [10.0, 10.0, 10.0], tariff.get_tariff("TN"))
    assert tn == pytest.approx([10 * 7.50 * 1.25, 10 * 7.50, 10 * 7.50 * 1.25])   # 08:00 and 18:00 peak, 10:00 normal
    mh = tariff.price_kwh(stamps, [10.0, 10.0, 10.0], tariff.get_tariff("MH"), power_factor=[0.8, 0.8, 1.0])
    assert mh == pytest.approx([10 / 0.8 * 8.44, 10 / 0.8 * 8.44 * 0.85, 10 * 8.44 * 1.25])
    assert tariff.price_kwh(stamps, [10.0, 10.0, 10.0], tariff.get_tariff("TN"), power_factor=[0.8, 0.8, 0.8]) == pytest.approx(tn)


# ------------------------------------------------------------------------------------------
# simulator
# ------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def plant() -> pd.DataFrame:
    return demo_data.load_demo_frame().head(96 * 28).reset_index(drop=True)


def sim(frame, state="MH", **levers):
    return simulate.run_simulation(frame, interval_minutes=15, tariff=tariff.get_tariff(state),
                                   value_added_lakh_per_month=30.0, **levers)


def test_zero_sliders_change_nothing(plant):
    result = sim(plant)
    assert result["after"] == result["before"]
    assert all(v == 0 for v in result["delta"].values())
    assert all(v == 0 for v in result["lever_savings"].values())
    assert set(result) == {"before", "after", "delta", "lever_savings", "assumptions"}


def test_before_matches_bill_and_baseline(plant):
    before = sim(plant, "TN")["before"]
    bill = tariff.compute_bill(plant, tariff.get_tariff("TN"), interval_minutes=15)
    base = emissions.compute_baseline(plant, interval_minutes=15, value_added_lakh_per_month=30.0)
    for key, value in bill.items():
        assert before[key] == value
    assert before["tco2_per_tonne"] == base["tco2_per_tonne"]
    assert before["kwh_per_tonne"] == base["kwh_per_tonne"]
    assert before["monthly_scope1_tco2"] == base["monthly"]["scope1_tco2"]
    assert before["monthly_scope2_tco2"] == base["monthly"]["scope2_tco2"]
    assert before["kgco2_per_lakh_va"] == base["kgco2_per_lakh_va"]
    assert set(before) == {
        "monthly_cost_inr", "cost_breakdown", "monthly_kwh", "monthly_kvah", "avg_power_factor", "peak_kva",
        "monthly_diesel_litres", "kwh_per_tonne", "scope1_tco2_per_tonne", "scope2_tco2_per_tonne", "tco2_per_tonne",
        "monthly_scope1_tco2", "monthly_scope2_tco2", "monthly_tco2", "kgco2_per_lakh_va"}


def test_load_shift_conserves_kwh_and_tonnes(plant):
    ctx = simulate.build_context(plant, interval_minutes=15)
    kwh, kvarh, diesel = simulate._apply_levers(ctx, 40.0, None, 0.0, 0.0)
    assert kwh.sum() == pytest.approx(plant["kwh"].sum(), rel=1e-12)
    assert kvarh.sum() == pytest.approx(plant["kvarh_lag"].sum(), rel=1e-12)
    assert diesel == pytest.approx(plant["diesel_litres"].sum())
    assert (kwh >= -1e-9).all()

    hour = plant["timestamp"].dt.hour.to_numpy()
    solar = (hour >= 10) & (hour < 16)
    movable = (plant["load_type"].to_numpy() == "Maximum") & ~solar
    moved = 0.40 * plant["kwh"].to_numpy()[movable].sum()
    assert moved > 0
    original = plant["kwh"].to_numpy()
    assert kwh[solar].sum() == pytest.approx(original[solar].sum() + moved)
    assert kwh[movable] == pytest.approx(0.60 * original[movable])
    assert (kwh[solar] >= original[solar] - 1e-9).all()
    untouched = ~solar & ~movable
    assert kwh[untouched] == pytest.approx(original[untouched])

    # Each day's moved energy lands in that same day, lowest-loaded solar intervals first: every interval
    # that received energy ends at one common level, and no interval left alone sits below that level.
    day = plant["timestamp"].dt.normalize().to_numpy()
    checked = 0
    for value in np.unique(day):
        today = day == value
        assert kwh[today].sum() == pytest.approx(original[today].sum())
        window = today & solar
        added = kwh[window] - original[window]
        raised = added > 1e-9
        if not raised.any():
            continue
        level = kwh[window][raised]
        assert level == pytest.approx(np.full(level.size, level[0]))
        assert (original[window][~raised] >= level[0] - 1e-9).all()
        assert added.sum() == pytest.approx(0.40 * original[today & movable].sum())
        checked += 1
    assert checked >= 15

    result = sim(plant, shift_pct=40)
    assert result["after"]["monthly_kwh"] == result["before"]["monthly_kwh"]
    assert result["after"]["kwh_per_tonne"] == result["before"]["kwh_per_tonne"]
    assert result["after"]["tco2_per_tonne"] == result["before"]["tco2_per_tonne"]
    assert result["after"]["cost_breakdown"]["energy_inr"] == result["before"]["cost_breakdown"]["energy_inr"]
    assert result["after"]["cost_breakdown"]["tod_adjustment_inr"] < result["before"]["cost_breakdown"]["tod_adjustment_inr"]
    assert result["lever_savings"]["load_shift_tco2"] == 0.0
    assert result["lever_savings"]["load_shift_inr"] == result["delta"]["monthly_saving_inr"]


def test_load_shift_recomputes_the_demand_charge():
    # One day: a flat 10 kWh except a 'Maximum' evening block. Moving it into 10:00-16:00 raises the peak.
    stamps = pd.date_range("2024-03-04", periods=96, freq="15min")
    frame = pd.DataFrame({
        "timestamp": stamps, "kwh": 10.0, "kvarh_lag": 0.0, "kvarh_lead": 0.0, "power_factor": 1.0,
        "diesel_litres": 0.0, "tonnes_produced": 0.1, "shift": "A", "load_type": "Medium"})
    evening = (stamps.hour >= 18) & (stamps.hour < 20)
    frame.loc[evening, "kwh"] = 12.0
    frame.loc[evening, "load_type"] = "Maximum"
    result = sim(frame, shift_pct=100)
    # 8 intervals x 12 kWh = 96 kWh spread over 24 solar intervals = +4 kWh each -> 14 kWh = 56 kVA.
    assert result["before"]["peak_kva"] == 48.0
    assert result["after"]["peak_kva"] == 56.0
    assert result["after"]["cost_breakdown"]["demand_inr"] == 56 * 650
    assert result["after"]["monthly_kwh"] == result["before"]["monthly_kwh"]


def test_load_shift_fills_the_valley_before_touching_the_peak():
    # One day: a flat 10 kWh, a lunch dip to 2 kWh from 12:00 to 13:00, and a 'Maximum' evening block.
    stamps = pd.date_range("2024-03-04", periods=96, freq="15min")
    frame = pd.DataFrame({
        "timestamp": stamps, "kwh": 10.0, "kvarh_lag": 0.0, "kvarh_lead": 0.0, "power_factor": 1.0,
        "diesel_litres": 0.0, "tonnes_produced": 0.1, "shift": "A", "load_type": "Medium"})
    lunch = stamps.hour == 12
    evening = (stamps.hour >= 18) & (stamps.hour < 20)
    frame.loc[lunch, "kwh"] = 2.0
    frame.loc[evening, "kwh"] = 12.0
    frame.loc[evening, ["kvarh_lag", "load_type"]] = [5.0, "Maximum"]
    ctx = simulate.build_context(frame, interval_minutes=15)

    # 25% of 96 kWh = 24 kWh: all of it fits in the four lunch intervals (2 -> 8 kWh), below the 10 kWh plateau.
    kwh, kvarh, _ = simulate._apply_levers(ctx, 25.0, None, 0.0, 0.0)
    assert kwh[lunch] == pytest.approx([8.0] * 4)
    assert kwh[~lunch & ~evening] == pytest.approx(10.0)
    assert kwh[evening] == pytest.approx(9.0)
    assert kvarh[lunch] == pytest.approx([10.0 * 6.0 / 24.0] * 4)     # moved kVArh follows the placed kWh
    assert kvarh.sum() == pytest.approx(frame["kvarh_lag"].sum())
    quarter = sim(frame, shift_pct=25)
    assert quarter["after"]["peak_kva"] < quarter["before"]["peak_kva"]          # evening peak shrinks, valley absorbs it
    assert quarter["after"]["cost_breakdown"]["demand_inr"] < quarter["before"]["cost_breakdown"]["demand_inr"]

    # 100% = 96 kWh: 32 kWh fills the dip to 10, the other 64 kWh raises all 24 intervals to 10 + 64/24.
    kwh, _, _ = simulate._apply_levers(ctx, 100.0, None, 0.0, 0.0)
    solar = (stamps.hour >= 10) & (stamps.hour < 16)
    assert kwh[solar] == pytest.approx(10.0 + 64.0 / 24.0)
    assert kwh[evening] == pytest.approx(0.0)
    assert kwh.sum() == pytest.approx(frame["kwh"].sum())
    full = sim(frame, shift_pct=100)
    # The lunch intervals took 8 + 64/24 kWh and with it 40/96 kVArh per kWh, so they now set the peak kVA.
    lunch_kva = math.hypot(10.0 + 64.0 / 24.0, (8.0 + 64.0 / 24.0) * 40.0 / 96.0) * 4
    assert full["after"]["peak_kva"] == pytest.approx(lunch_kva, abs=0.05)
    assert full["after"]["cost_breakdown"]["demand_inr"] == pytest.approx(lunch_kva * 650, abs=1)
    assert any("lowest-loaded solar-window intervals first" in note for note in full["assumptions"])


def test_load_shift_handles_days_without_a_solar_window():
    # Starts at 17:00, so the first day has Maximum load but no 10:00-16:00 interval to receive it.
    stamps = pd.date_range("2024-03-04 17:00", periods=96 + 28, freq="15min")
    frame = pd.DataFrame({
        "timestamp": stamps, "kwh": 10.0, "kvarh_lag": 4.0, "kvarh_lead": 0.0, "power_factor": 0.93,
        "diesel_litres": 0.0, "tonnes_produced": 0.1, "shift": "A", "load_type": "Maximum"})
    ctx = simulate.build_context(frame, interval_minutes=15)
    kwh, kvarh, _ = simulate._apply_levers(ctx, 50.0, None, 0.0, 0.0)
    first_day = stamps.normalize() == stamps[0].normalize()
    assert kwh[first_day] == pytest.approx(10.0)
    assert kwh.sum() == pytest.approx(frame["kwh"].sum()) and kvarh.sum() == pytest.approx(frame["kvarh_lag"].sum())
    assert kwh[~first_day].max() > 10.0


def test_pf_correction_lowers_kvah_in_a_kvah_state(plant):
    result = sim(plant, "MH", pf_target=0.99)
    before, after = result["before"], result["after"]
    assert after["monthly_kvah"] < before["monthly_kvah"]
    assert after["monthly_kwh"] == before["monthly_kwh"]
    assert after["avg_power_factor"] >= 0.99
    assert after["cost_breakdown"]["pf_or_kvah_inr"] < before["cost_breakdown"]["pf_or_kvah_inr"]
    assert after["cost_breakdown"]["energy_inr"] == before["cost_breakdown"]["energy_inr"]
    assert after["peak_kva"] < before["peak_kva"]
    assert result["delta"]["monthly_saving_inr"] > 0
    assert result["lever_savings"]["pf_correction_inr"] == result["delta"]["monthly_saving_inr"]
    assert result["lever_savings"]["pf_correction_tco2"] == 0.0
    assert after["tco2_per_tonne"] == before["tco2_per_tonne"]


def test_pf_correction_removes_the_penalty_in_a_kwh_state(plant):
    worse = plant.assign(kvarh_lag=plant["kwh"] * math.tan(math.acos(0.80)))
    result = sim(worse, "TN", pf_target=0.95)
    assert result["before"]["cost_breakdown"]["pf_or_kvah_inr"] > 0
    assert result["after"]["cost_breakdown"]["pf_or_kvah_inr"] == 0
    assert result["after"]["cost_breakdown"]["energy_inr"] == result["before"]["cost_breakdown"]["energy_inr"]
    rebate = sim(worse, "GJ", pf_target=0.99)["after"]["cost_breakdown"]["pf_or_kvah_inr"]
    assert rebate < 0


def test_dg_cut_lowers_scope1_and_raises_grid_kwh(plant):
    result = sim(plant, dg_cut_pct=50)
    before, after = result["before"], result["after"]
    assert after["monthly_diesel_litres"] == pytest.approx(before["monthly_diesel_litres"] / 2, abs=0.11)
    assert after["monthly_scope1_tco2"] == pytest.approx(before["monthly_scope1_tco2"] / 2, abs=1e-3)
    assert after["scope1_tco2_per_tonne"] < before["scope1_tco2_per_tonne"]
    assert after["monthly_kwh"] == pytest.approx(
        before["monthly_kwh"] + 0.5 * before["monthly_diesel_litres"] * config.DG_KWH_PER_LITRE, abs=0.3)
    assert after["monthly_scope2_tco2"] > before["monthly_scope2_tco2"]
    assert after["kwh_per_tonne"] == pytest.approx(before["kwh_per_tonne"], abs=1e-3)
    assert after["cost_breakdown"]["diesel_inr"] == pytest.approx(before["cost_breakdown"]["diesel_inr"] / 2, abs=1)
    assert after["monthly_tco2"] < before["monthly_tco2"]
    assert after["cost_breakdown"]["energy_inr"] > before["cost_breakdown"]["energy_inr"]
    assert result["lever_savings"]["dg_cut_inr"] == result["delta"]["monthly_saving_inr"]
    assert result["lever_savings"]["dg_cut_tco2"] == pytest.approx(-result["delta"]["monthly_tco2"], abs=1e-4)

    # The extra grid load can raise the monthly peak kVA; with no demand charge the swap always pays.
    no_demand = simulate.run_simulation(
        plant, interval_minutes=15, tariff=tariff.get_tariff("MH", {"demand_charge_inr_per_kva": 0}),
        value_added_lakh_per_month=30.0, dg_cut_pct=50)
    assert no_demand["delta"]["monthly_saving_inr"] > 0
    assert after["peak_kva"] >= before["peak_kva"]


def test_waste_recovery_needs_an_analysis(plant):
    kwh = plant["kwh"].to_numpy()
    expected = kwh.copy()
    is_waste = np.zeros(len(plant), dtype=bool)
    expected[1000:1040] -= 5.0     # 40 intervals x 5 kWh over expectation, flagged
    is_waste[1000:1040] = True
    expected[1500:1520] -= 5.0     # over expectation but not flagged: must not count
    months = tariff.months_in(len(plant), 15)

    result = sim(plant, waste_recovery_pct=50, expected_kwh=expected, is_waste=is_waste)
    assert result["after"]["monthly_kwh"] == pytest.approx(result["before"]["monthly_kwh"] - 0.5 * 200 / months, abs=0.11)
    assert result["after"]["kwh_per_tonne"] < result["before"]["kwh_per_tonne"]
    assert result["after"]["avg_power_factor"] == pytest.approx(result["before"]["avg_power_factor"], abs=2e-4)
    assert result["lever_savings"]["waste_recovery_inr"] > 0
    assert result["lever_savings"]["waste_recovery_tco2"] == pytest.approx(0.5 * 200 / 1000 * 0.675 / months, abs=1e-3)

    ignored = sim(plant, waste_recovery_pct=50)
    assert ignored["after"] == ignored["before"]
    assert any("ignored" in note for note in ignored["assumptions"])


def waste_fixture(frame, at_peak=False):
    kwh = frame["kwh"].to_numpy()
    expected = kwh.copy()
    is_waste = np.zeros(len(frame), dtype=bool)
    for first, last, over in ((300, 340, 6.0), (1000, 1040, 5.0), (1900, 1930, 3.0)):
        expected[first:last] = np.maximum(kwh[first:last] - over, 0.0)
        is_waste[first:last] = True
    expected[1500:1520] -= 5.0     # over expectation but not flagged: must not count
    if at_peak:
        kva = np.hypot(kwh, frame["kvarh_lag"].to_numpy())
        top = np.argsort(kva)[-12:]
        expected[top] = kwh[top] * 0.5
        is_waste[top] = True
    return expected, is_waste


@pytest.mark.parametrize("state", ["MH", "TN", "GJ"])
def test_flagged_waste_reconciles_with_full_recovery(plant, state):
    expected, is_waste = waste_fixture(plant, at_peak=True)
    preset = tariff.get_tariff(state)
    ctx = simulate.build_context(plant, interval_minutes=15, expected_kwh=expected, is_waste=is_waste)
    waste = simulate.flagged_waste(ctx, preset)
    result = simulate.run_simulation(plant, interval_minutes=15, tariff=preset, value_added_lakh_per_month=30.0,
                                     waste_recovery_pct=100, context=ctx)
    before, after = result["before"], result["after"]

    flagged_kwh = float((np.clip(plant["kwh"].to_numpy() - expected, 0, None) * is_waste).sum())
    assert waste["monthly_waste_kwh"] == pytest.approx(flagged_kwh / ctx.months, abs=0.06)
    assert before["monthly_kwh"] - after["monthly_kwh"] == pytest.approx(waste["monthly_waste_kwh"], abs=0.11)

    lines = ("energy_inr", "tod_adjustment_inr", "pf_or_kvah_inr")
    energy_line_saving = sum(before["cost_breakdown"][k] - after["cost_breakdown"][k] for k in lines)
    assert waste["monthly_waste_inr"] > 0
    assert abs(energy_line_saving - waste["monthly_waste_inr"]) <= 3          # six whole-rupee roundings
    # The lever's total differs only by the demand charge, and says so.
    demand_change = after["cost_breakdown"]["demand_inr"] - before["cost_breakdown"]["demand_inr"]
    assert demand_change < 0
    assert result["delta"]["monthly_saving_inr"] == energy_line_saving - demand_change
    assert any("also includes the change in demand charge" in note for note in result["assumptions"])


def test_flagged_waste_is_priced_per_interval_in_a_kvah_state(plant):
    expected, is_waste = waste_fixture(plant)
    ctx = simulate.build_context(plant, interval_minutes=15, expected_kwh=expected, is_waste=is_waste)
    kwh, kvarh = plant["kwh"].to_numpy(), plant["kvarh_lag"].to_numpy()
    excess = np.clip(kwh - expected, 0, None) * is_waste
    hour = plant["timestamp"].dt.hour.to_numpy()
    tod = np.where((hour >= 9) & (hour < 17), 0.85, np.where(hour >= 17, 1.25, 1.0))   # MH: solar -15%, peak +25%
    pf = np.divide(kwh, np.hypot(kwh, kvarh), out=np.ones_like(kwh), where=kwh > 0)
    by_hand = float((excess / pf * 8.44 * tod).sum()) / ctx.months
    assert simulate.flagged_waste(ctx, tariff.get_tariff("MH"))["monthly_waste_inr"] == pytest.approx(by_hand, abs=1)

    # Away from the monthly peak there is no demand effect and no extra assumption line.
    result = simulate.run_simulation(plant, interval_minutes=15, tariff=tariff.get_tariff("MH"),
                                     value_added_lakh_per_month=30.0, waste_recovery_pct=100, context=ctx)
    assert result["after"]["cost_breakdown"]["demand_inr"] == result["before"]["cost_breakdown"]["demand_inr"]
    assert not any("change in demand charge" in note for note in result["assumptions"])
    assert abs(result["delta"]["monthly_saving_inr"] - simulate.flagged_waste(ctx, tariff.get_tariff("MH"))["monthly_waste_inr"]) <= 3


def test_flagged_waste_without_analysis_is_zero(plant):
    ctx = simulate.build_context(plant, interval_minutes=15)
    assert simulate.flagged_waste(ctx, tariff.get_tariff("MH")) == {"monthly_waste_kwh": 0.0, "monthly_waste_inr": 0}


def test_lever_savings_are_each_lever_alone(plant):
    combined = sim(plant, "GJ", shift_pct=25, pf_target=0.97, dg_cut_pct=30)
    for lever, kwargs in (("load_shift", {"shift_pct": 25}), ("pf_correction", {"pf_target": 0.97}), ("dg_cut", {"dg_cut_pct": 30})):
        alone = sim(plant, "GJ", **kwargs)
        assert combined["lever_savings"][lever + "_inr"] == alone["delta"]["monthly_saving_inr"]
        assert combined["lever_savings"][lever + "_tco2"] == pytest.approx(-alone["delta"]["monthly_tco2"], abs=1e-4)
    assert combined["lever_savings"]["waste_recovery_inr"] == 0
    assert combined["delta"]["monthly_saving_inr"] == combined["before"]["monthly_cost_inr"] - combined["after"]["monthly_cost_inr"]
    assert set(combined["lever_savings"]) == {
        "load_shift_inr", "pf_correction_inr", "dg_cut_inr", "waste_recovery_inr",
        "load_shift_tco2", "pf_correction_tco2", "dg_cut_tco2", "waste_recovery_tco2"}
    assert set(combined["delta"]) == {"monthly_saving_inr", "saving_pct", "kwh_per_tonne", "tco2_per_tonne",
                                      "kgco2_per_lakh_va", "monthly_tco2"}


def test_card_settings_fill_unused_levers(plant):
    result = simulate.run_simulation(plant, interval_minutes=15, tariff=tariff.get_tariff("MH"),
                                     value_added_lakh_per_month=30.0, dg_cut_pct=20, with_card_settings=True)
    assert result["card_settings"] == {"shift_pct": 30, "pf_target": 0.99, "dg_cut_pct": 20.0, "waste_recovery_pct": 0.0}
    assert result["lever_savings"]["pf_correction_inr"] == 0
    assert result["card_lever_savings"]["pf_correction_inr"] == sim(plant, pf_target=0.99)["delta"]["monthly_saving_inr"]
    assert result["card_lever_savings"]["load_shift_inr"] == sim(plant, shift_pct=30)["delta"]["monthly_saving_inr"]
    assert result["card_lever_savings"]["dg_cut_inr"] == result["lever_savings"]["dg_cut_inr"]


def test_invalid_lever_values_raise(plant):
    for kwargs in ({"pf_target": 0.5}, {"pf_target": 1.0}, {"shift_pct": 120}, {"dg_cut_pct": -1}, {"grid_ef": 0}):
        with pytest.raises(ValueError):
            sim(plant, **kwargs)


def test_grid_factor_changes_scope2_only(plant):
    low, high = sim(plant), sim(plant, grid_ef=0.727)
    assert high["before"]["monthly_scope2_tco2"] == pytest.approx(low["before"]["monthly_scope2_tco2"] * 0.727 / 0.675, rel=1e-3)
    assert high["before"]["monthly_scope1_tco2"] == low["before"]["monthly_scope1_tco2"]
    assert high["before"]["monthly_cost_inr"] == low["before"]["monthly_cost_inr"]


def test_simulation_is_fast_on_the_full_demo_frame():
    frame = demo_data.load_demo_frame()
    ctx = simulate.build_context(frame, interval_minutes=15)
    preset = tariff.get_tariff("MH")
    started = time.perf_counter()
    for _ in range(5):
        simulate.run_simulation(frame, interval_minutes=15, tariff=preset, value_added_lakh_per_month=30.0,
                                shift_pct=30, pf_target=0.97, dg_cut_pct=40, context=ctx, with_card_settings=True)
    per_call = (time.perf_counter() - started) / 5
    assert per_call < 0.1, "simulate took %.1f ms" % (per_call * 1000)
