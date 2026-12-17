"""State tariff presets modelled on the verified FY2026-27 tariff orders, plus the bill maths.

Sources (see research/real_data.md for the quoted lines):
- MH: MERC tariff order Case 75 of 2025 (25 Mar 2026), MSEDCL HT-I(A) industry.
- TN: TNERC Tariff Order No. 7 of 2026 (07 Dec 2026, effective 01 Jul 2026), TNPDCL HT-I.
- GJ: GERC tariff schedule of the four DISCOMs, effective 01 Apr 2026, HTP-I.
Each preset's note lists the parts of the order the model does not represent.
"""
import copy
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import config

TARIFF_NOTE = "Verify against the current SERC tariff order before relying on a figure"
ZONES = ("solar", "peak", "normal", "night")
BILLING_BASES = ("kVAh", "kWh")
DEFAULT_STATE = "MH"


def _slot(zone: str, label: str, start_hour: int, end_hour: int, adj_pct: float) -> dict:
    return {"zone": zone, "label": label, "start_hour": start_hour, "end_hour": end_hour, "adj_pct": adj_pct}


TARIFF_PRESETS: Dict[str, dict] = {
    "MH": {
        "state": "MH",
        "name": "Maharashtra HT Industrial",
        "discom": "MSEDCL",
        "billing_basis": "kVAh",
        "energy_rate_inr": 8.44,
        "demand_charge_inr_per_kva": 650.0,
        "tod": [
            _slot("normal", "Normal hours", 0, 9, 0.0),
            _slot("solar", "Solar hours", 9, 17, -15.0),
            _slot("peak", "Peak hours", 17, 24, 25.0),
        ],
        "pf": {"penalty_below": None, "penalty_pct_per_point": 0.0,
               "incentive_above": None, "incentive_pct_per_point": 0.0},
        "note": "MERC order Case 75 of 2025 (25 Mar 2026), MSEDCL HT-I(A). Billed on kVAh, so reactive "
                "energy is priced directly and there is no separate PF penalty. Not modelled: the "
                "Rs 0.81/kVAh wheeling charge and the deeper solar rebate of -25% for October-March "
                "(-15% for April-September is used all year). " + TARIFF_NOTE,
    },
    "TN": {
        "state": "TN",
        "name": "Tamil Nadu HT Industrial",
        "discom": "TNPDCL (TANGEDCO)",
        "billing_basis": "kWh",
        "energy_rate_inr": 7.50,
        "demand_charge_inr_per_kva": 608.0,
        "tod": [
            _slot("night", "Night hours", 0, 5, -5.0),
            _slot("normal", "Normal hours", 5, 6, 0.0),
            _slot("peak", "Morning peak", 6, 10, 25.0),
            _slot("normal", "Normal hours", 10, 18, 0.0),
            _slot("peak", "Evening peak", 18, 22, 25.0),
            _slot("night", "Night hours", 22, 24, -5.0),
        ],
        "pf": {"penalty_below": 0.90, "penalty_pct_per_point": 1.0,
               "incentive_above": None, "incentive_pct_per_point": 0.0},
        "note": "TNERC Tariff Order No. 7 of 2026 (07 Dec 2026, effective 01 Jul 2026), TNPDCL HT-I. "
                "This tariff has no solar-hour rebate; the day hours are charged at the base rate. "
                "Not modelled: the tiered PF penalty (1.5%/2% per 0.01 below 0.85/0.75; the 1% tier "
                "below 0.90 is used) and the billable-demand floor of 90% of contract demand. " + TARIFF_NOTE,
    },
    "GJ": {
        "state": "GJ",
        "name": "Gujarat HTP-I Industrial",
        "discom": "Gujarat DISCOM (DGVCL/MGVCL/PGVCL/UGVCL)",
        "billing_basis": "kWh",
        "energy_rate_inr": 4.20,
        "demand_charge_inr_per_kva": 175.4,
        "demand_slabs": [
            {"upto_kva": 500, "rate": 150.0},
            {"upto_kva": 1000, "rate": 260.0},
            {"upto_kva": None, "rate": 475.0},
        ],
        "tod": [
            _slot("normal", "Normal hours", 0, 7, 0.0),
            _slot("peak", "Morning peak", 7, 11, 20.2),
            _slot("solar", "Day concession", 11, 17, -14.3),
            _slot("normal", "Normal hours", 17, 18, 0.0),
            _slot("peak", "Evening peak", 18, 22, 20.2),
            _slot("normal", "Normal hours", 22, 24, 0.0),
        ],
        "pf": {"penalty_below": 0.90, "penalty_pct_per_point": 1.0,
               "incentive_above": 0.95, "incentive_pct_per_point": 0.5},
        "note": "GERC tariff schedule of the four DISCOMs, effective 01 Apr 2026, HTP-I (energy slab for "
                "billing demand above 500 up to 2500 kVA). The order states ToD charges per unit: +85 "
                "paise in the peak hours and -60 paise for 11:00-17:00; they are shown here as percentages "
                "of the Rs 4.20/kWh energy charge (+20.2% / -14.3%). Demand charges are slabbed (Rs 150 per "
                "kVA for the first 500 kVA, Rs 260 for the next 500, Rs 475 beyond 1000). There is no night "
                "rebate in HTP-I. Not modelled: FPPAS (about Rs 2.45/unit + 3.99%), the 1-2% voltage rebate, "
                "and the Rs 555/kVA rate for demand above contract. " + TARIFF_NOTE,
    },
}

_OVERRIDABLE = {"name", "discom", "billing_basis", "energy_rate_inr", "demand_charge_inr_per_kva", "tod", "pf"}
_IGNORED_OVERRIDES = {"state", "note"}
_PF_KEYS = ("penalty_below", "penalty_pct_per_point", "incentive_above", "incentive_pct_per_point")


def _number(value, name: str, lo: float, hi: float, errors: List[str], allow_none: bool = False) -> Optional[float]:
    if value is None:
        if not allow_none:
            errors.append("%s must be a number" % name)
        return None
    if isinstance(value, bool):
        errors.append("%s must be a number" % name)
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        errors.append("%s must be a number" % name)
        return None
    if not np.isfinite(number) or number < lo or number > hi:
        errors.append("%s must be between %g and %g" % (name, lo, hi))
        return None
    return number


def _validate_tod(tod, errors: List[str]) -> List[dict]:
    if not isinstance(tod, list):
        errors.append("tod must be a list of time-of-day slots")
        return []
    slots = []
    covered = np.zeros(24, dtype=int)
    for i, raw in enumerate(tod):
        if not isinstance(raw, dict):
            errors.append("tod[%d] must be an object" % i)
            continue
        zone = raw.get("zone")
        if zone not in ZONES:
            errors.append("tod[%d].zone must be one of %s" % (i, ", ".join(ZONES)))
            continue
        start = _number(raw.get("start_hour"), "tod[%d].start_hour" % i, 0, 23, errors)
        end = _number(raw.get("end_hour"), "tod[%d].end_hour" % i, 1, 24, errors)
        adj = _number(raw.get("adj_pct"), "tod[%d].adj_pct" % i, -50, 50, errors)
        if start is None or end is None or adj is None:
            continue
        if start != int(start) or end != int(end) or int(start) >= int(end):
            errors.append("tod[%d] needs whole hours with start_hour < end_hour (end exclusive, 24 = midnight)" % i)
            continue
        start, end = int(start), int(end)
        covered[start:end] += 1
        label = str(raw.get("label") or zone.capitalize() + " hours")
        slots.append(_slot(zone, label, start, end, adj))
    if (covered > 1).any():
        errors.append("tod slots overlap at hour %d" % int(np.argmax(covered > 1)))
    return sorted(slots, key=lambda s: s["start_hour"])


def get_tariff(state: str, overrides: Optional[dict] = None) -> dict:
    """Return a copy of a preset with optional user edits applied. Raises ValueError on bad input."""
    key = str(state or "").strip().upper()
    if key not in TARIFF_PRESETS:
        raise ValueError("Unknown state '%s'. Available tariff presets: %s" % (state, ", ".join(TARIFF_PRESETS)))
    tariff = copy.deepcopy(TARIFF_PRESETS[key])
    if not overrides:
        return tariff
    if not isinstance(overrides, dict):
        raise ValueError("tariff_overrides must be an object")

    errors: List[str] = []
    for name, value in overrides.items():
        if name in _IGNORED_OVERRIDES:
            continue
        if name not in _OVERRIDABLE:
            errors.append("tariff_overrides.%s is not an editable tariff field" % name)
            continue
        if name in ("name", "discom"):
            tariff[name] = str(value)
        elif name == "billing_basis":
            if value not in BILLING_BASES:
                errors.append("billing_basis must be 'kVAh' or 'kWh'")
            else:
                tariff[name] = value
        elif name == "energy_rate_inr":
            number = _number(value, name, 0.01, 100, errors)
            if number is not None:
                tariff[name] = number
        elif name == "demand_charge_inr_per_kva":
            number = _number(value, name, 0, 5000, errors)
            if number is not None:
                tariff[name] = number
                # A flat-rate override replaces the preset's slabs, or the edit would be a no-op.
                tariff.pop("demand_slabs", None)
        elif name == "tod":
            slots = _validate_tod(value, errors)
            tariff["tod"] = slots
        elif name == "pf":
            if not isinstance(value, dict):
                errors.append("pf must be an object")
                continue
            for pf_key, pf_value in value.items():
                if pf_key not in _PF_KEYS:
                    errors.append("pf.%s is not a tariff field" % pf_key)
                elif pf_key in ("penalty_below", "incentive_above"):
                    number = _number(pf_value, "pf." + pf_key, 0.5, 1.0, errors, allow_none=True)
                    if pf_value is None or number is not None:
                        tariff["pf"][pf_key] = number
                else:
                    number = _number(pf_value, "pf." + pf_key, 0, 10, errors)
                    if number is not None:
                        tariff["pf"][pf_key] = number
    if errors:
        raise ValueError("; ".join(errors))
    return tariff


def hour_tables(tariff: dict) -> Tuple[np.ndarray, List[str]]:
    """Per-hour ToD adjustment (as a fraction) and zone name; hours not covered are 'normal' at 0."""
    adj = np.zeros(24)
    zones = ["normal"] * 24
    for slot in tariff.get("tod", []):
        for hour in range(int(slot["start_hour"]), int(slot["end_hour"])):
            adj[hour % 24] = float(slot["adj_pct"]) / 100.0
            zones[hour % 24] = slot["zone"]
    return adj, zones


def tod_zone(hour: int, tariff: dict) -> str:
    return hour_tables(tariff)[1][int(hour) % 24]


def _hours_of(timestamps) -> np.ndarray:
    return np.asarray(pd.DatetimeIndex(pd.to_datetime(timestamps)).hour, dtype=int)


def price_kwh(timestamps, kwh, tariff: dict, power_factor=None) -> np.ndarray:
    """Marginal INR of energy used at the given times: energy rate including the ToD adjustment.

    In a kVAh-billed state the rate applies to kVAh, so pass the interval power factor to convert
    (kWh / PF); without it the kWh are priced as if at unity power factor, which understates the cost.
    """
    energy = np.asarray(kwh, dtype=float)
    adj, _ = hour_tables(tariff)
    rate = float(tariff["energy_rate_inr"]) * (1.0 + adj[_hours_of(timestamps)])
    if tariff["billing_basis"] == "kVAh" and power_factor is not None:
        pf = np.clip(np.asarray(power_factor, dtype=float), 0.2, 1.0)
        energy = energy / pf
    return energy * rate


def month_groups(timestamps) -> Tuple[np.ndarray, np.ndarray]:
    """Start index and row share of each calendar month in a frame sorted by timestamp."""
    idx = pd.DatetimeIndex(pd.to_datetime(timestamps))
    key = np.asarray(idx.year, dtype=np.int64) * 12 + np.asarray(idx.month, dtype=np.int64)
    if len(key) == 0:
        return np.zeros(0, dtype=int), np.zeros(0)
    starts = np.flatnonzero(np.diff(key, prepend=key[0] - 1))
    counts = np.diff(np.append(starts, len(key)))
    return starts, counts / float(len(key))


def bill_from_arrays(kwh: np.ndarray, kvarh_lag: np.ndarray, *, adj: np.ndarray, month_starts: np.ndarray,
                     month_weights: np.ndarray, tariff: dict, interval_minutes: int, months: float,
                     diesel_litres_total: float) -> dict:
    """Unrounded monthly-average bill. `adj` is the per-interval ToD adjustment fraction.

    The demand charge is levied once per calendar month on that month's highest interval kVA. For data
    that covers partial months the monthly demand is the row-weighted average of those monthly maxima.
    """
    rate = float(tariff["energy_rate_inr"])
    kvah = np.sqrt(kwh * kwh + kvarh_lag * kvarh_lag)
    total_kwh = float(kwh.sum())
    total_kvah = float(kvah.sum())

    energy = total_kwh * rate
    if tariff["billing_basis"] == "kVAh":
        tod = rate * float(np.dot(kvah, adj))
        pf_line = (total_kvah - total_kwh) * rate
    else:
        tod = rate * float(np.dot(kwh, adj))
        pf_line = 0.0
        pf_rules = tariff.get("pf") or {}
        penalty_below = pf_rules.get("penalty_below")
        incentive_above = pf_rules.get("incentive_above")
        if penalty_below is not None or incentive_above is not None:
            month_kwh = np.add.reduceat(kwh, month_starts)
            month_kvah = np.add.reduceat(kvah, month_starts)
            month_pf = np.divide(month_kwh, month_kvah, out=np.ones_like(month_kwh), where=month_kvah > 0)
            pct = np.zeros_like(month_pf)
            if penalty_below is not None:
                pct += float(pf_rules.get("penalty_pct_per_point") or 0.0) * np.clip(penalty_below - month_pf, 0, None) * 100.0
            if incentive_above is not None:
                pct -= float(pf_rules.get("incentive_pct_per_point") or 0.0) * np.clip(month_pf - incentive_above, 0, None) * 100.0
            pf_line = float(np.dot(pct / 100.0, month_kwh)) * rate

    month_max_kva = np.maximum.reduceat(kvah, month_starts) * (60.0 / interval_minutes)
    billing_kva = float(np.dot(month_max_kva, month_weights))

    demand_slabs = tariff.get("demand_slabs")
    if demand_slabs:
        demand_inr = _slabbed_demand_charge(billing_kva, demand_slabs)
    else:
        demand_inr = float(tariff["demand_charge_inr_per_kva"]) * billing_kva

    return {
        "energy_inr": energy / months,
        "tod_adjustment_inr": tod / months,
        "pf_or_kvah_inr": pf_line / months,
        "demand_inr": demand_inr,
        "diesel_inr": diesel_litres_total * config.DIESEL_PRICE_INR_PER_L / months,
        "monthly_kwh": total_kwh / months,
        "monthly_kvah": total_kvah / months,
        "avg_power_factor": total_kwh / total_kvah if total_kvah > 0 else 1.0,
        "peak_kva": billing_kva,
        "monthly_diesel_litres": diesel_litres_total / months,
    }


def _slabbed_demand_charge(billing_kva: float, slabs: List[dict]) -> float:
    """Demand charge from progressive kVA slabs: [{"upto_kva": 500, "rate": 150}, ..., {"upto_kva": None, "rate": 475}]."""
    cost = 0.0
    lower = 0.0
    remaining = max(float(billing_kva), 0.0)
    for slab in slabs:
        if remaining <= 0:
            break
        upto = slab.get("upto_kva")
        width = remaining if upto is None else min(remaining, float(upto) - lower)
        if width <= 0:
            break
        cost += width * float(slab["rate"])
        remaining -= width
        if upto is not None:
            lower = float(upto)
    return cost


def round_bill(raw: dict) -> dict:
    breakdown = {key: int(round(raw[key])) for key in
                 ("energy_inr", "tod_adjustment_inr", "pf_or_kvah_inr", "demand_inr", "diesel_inr")}
    return {
        "monthly_cost_inr": int(sum(breakdown.values())),
        "cost_breakdown": breakdown,
        "monthly_kwh": round(raw["monthly_kwh"], 1),
        "monthly_kvah": round(raw["monthly_kvah"], 1),
        "avg_power_factor": round(raw["avg_power_factor"], 4),
        "peak_kva": round(raw["peak_kva"], 1),
        "monthly_diesel_litres": round(raw["monthly_diesel_litres"], 1),
    }


def format_inr(value: float) -> str:
    """'Rs 1,24,500' with Indian digit grouping."""
    n = int(round(value))
    digits = str(abs(n))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ("-" if n < 0 else "") + "Rs " + ",".join(groups + [tail])


def months_in(rows: int, interval_minutes: int) -> float:
    return rows * interval_minutes / 1440.0 / config.DAYS_PER_MONTH


def compute_bill(df: pd.DataFrame, tariff: dict, *, interval_minutes: int) -> dict:
    """Monthly-average cost breakdown for a canonical frame under a tariff."""
    if len(df) == 0:
        raise ValueError("Cannot compute a bill for an empty frame")
    if not df["timestamp"].is_monotonic_increasing:
        df = df.sort_values("timestamp")
    adj_by_hour, _ = hour_tables(tariff)
    starts, weights = month_groups(df["timestamp"])
    raw = bill_from_arrays(
        df["kwh"].to_numpy(dtype=float),
        df["kvarh_lag"].to_numpy(dtype=float),
        adj=adj_by_hour[_hours_of(df["timestamp"])],
        month_starts=starts,
        month_weights=weights,
        tariff=tariff,
        interval_minutes=interval_minutes,
        months=months_in(len(df), interval_minutes),
        diesel_litres_total=float(df["diesel_litres"].sum()),
    )
    return round_bill(raw)
