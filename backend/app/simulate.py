"""What-if simulator: load shift, PF correction, DG cut and waste recovery on the interval frame.

All levers are vectorised over the whole frame; one scenario costs well under a millisecond per
ten thousand rows, so the API can evaluate each lever alone on every slider move.
"""
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import config, emissions
from . import tariff as tariff_mod

RECOMMENDED_SETTINGS = {"shift_pct": 30, "pf_target": 0.99, "dg_cut_pct": 50, "waste_recovery_pct": 50}
PF_TARGET_RANGE = (0.90, 0.99)
_LEVERS = (
    ("load_shift", "shift_pct"),
    ("pf_correction", "pf_target"),
    ("dg_cut", "dg_cut_pct"),
    ("waste_recovery", "waste_recovery_pct"),
)


class SimContext:
    """Arrays derived once per frame (and per analysis) so each scenario is only a few numpy passes."""

    def __init__(self, df: pd.DataFrame, *, interval_minutes: int, expected_kwh=None, is_waste=None):
        if len(df) == 0:
            raise ValueError("Cannot simulate an empty frame")
        if not df["timestamp"].is_monotonic_increasing:
            raise ValueError("The interval frame must be sorted by timestamp")
        ts = pd.DatetimeIndex(df["timestamp"])
        self.n = len(df)
        self.interval_minutes = int(interval_minutes)
        self.months = tariff_mod.months_in(self.n, self.interval_minutes)
        self.kwh = df["kwh"].to_numpy(dtype=float)
        self.kvarh = df["kvarh_lag"].to_numpy(dtype=float)
        self.diesel = df["diesel_litres"].to_numpy(dtype=float)
        self.diesel_total = float(self.diesel.sum())
        self.tonnes_total = float(df["tonnes_produced"].sum())
        self.hour = np.asarray(ts.hour, dtype=int)
        self.month_starts, self.month_weights = tariff_mod.month_groups(ts)

        day = ts.normalize().asi8
        self.day_codes = np.cumsum(np.diff(day, prepend=day[0]) != 0)
        n_days = int(self.day_codes[-1]) + 1
        lo, hi = config.SOLAR_WINDOW_HOURS
        solar = (self.hour >= lo) & (self.hour < hi)
        solar_count = np.bincount(self.day_codes, weights=solar, minlength=n_days).astype(int)
        self.n_days = n_days
        # Solar-window intervals laid out as a (day, position-in-window) grid for the water-filling step.
        self.solar_idx = np.flatnonzero(solar)
        self.solar_day = self.day_codes[self.solar_idx]
        first_of_day = np.concatenate([[0], np.cumsum(solar_count)[:-1]])
        self.solar_pos = np.arange(len(self.solar_idx)) - first_of_day[self.solar_day]
        self.solar_width = max(int(solar_count.max()), 1)
        self.solar_rank = np.arange(1, self.solar_width + 1, dtype=float)
        # Energy can only move on days that have at least one 10:00-16:00 interval to receive it.
        movable = (df["load_type"].to_numpy() == "Maximum") & ~solar & (solar_count[self.day_codes] > 0)
        self.movable = movable.astype(float)

        total_kwh = float(self.kwh.sum())
        overall_tan = float(self.kvarh.sum()) / total_kwh if total_kwh > 0 else 0.0
        self.tanphi = np.divide(self.kvarh, self.kwh, out=np.full(self.n, overall_tan), where=self.kwh > 0)

        self.excess = None  # type: Optional[np.ndarray]
        if expected_kwh is not None and is_waste is not None:
            expected = np.asarray(expected_kwh, dtype=float)
            mask = np.asarray(is_waste, dtype=bool)
            if len(expected) != self.n or len(mask) != self.n:
                raise ValueError("expected_kwh and is_waste must have one value per interval")
            # Capped at the interval's own kWh so a negative model expectation cannot remove more than was used.
            self.excess = np.minimum(np.clip(self.kwh - expected, 0.0, None), self.kwh) * mask


def build_context(df: pd.DataFrame, *, interval_minutes: int, expected_kwh=None, is_waste=None) -> SimContext:
    return SimContext(df, interval_minutes=interval_minutes, expected_kwh=expected_kwh, is_waste=is_waste)


def _water_fill(ctx: SimContext, load: np.ndarray, moved: np.ndarray) -> np.ndarray:
    """kWh to add to each solar-window interval so each day's `moved` kWh lands lowest-loaded first.

    Per day, the lowest intervals are raised to a common level L with sum(max(L - load, 0)) == moved.
    With the window's loads sorted ascending, raising the lowest k to the k-th load needs
    k * load_k - sum(lowest k), which never decreases with k, so the number of intervals that take
    energy is simply how many of those needs fit inside `moved`.
    """
    grid = np.full((ctx.n_days, ctx.solar_width), np.inf)
    grid[ctx.solar_day, ctx.solar_pos] = load[ctx.solar_idx]
    ordered = np.sort(grid, axis=1)
    present = np.isfinite(ordered)
    ordered = np.where(present, ordered, 0.0)
    below = np.cumsum(ordered, axis=1)
    need = np.where(present, ordered * ctx.solar_rank - below, np.inf)
    filled = np.maximum((need <= moved[:, None]).sum(axis=1), 1)
    level = (moved + below[np.arange(ctx.n_days), filled - 1]) / filled
    return np.clip(level[ctx.solar_day] - load[ctx.solar_idx], 0.0, None)


def _apply_levers(ctx: SimContext, shift_pct: float, pf_target: Optional[float], dg_cut_pct: float,
                  waste_recovery_pct: float) -> Tuple[np.ndarray, np.ndarray, float]:
    kwh, kvarh, diesel_total = ctx.kwh, ctx.kvarh, ctx.diesel_total

    if waste_recovery_pct > 0 and ctx.excess is not None:
        trimmed = kwh - ctx.excess * (waste_recovery_pct / 100.0)
        # Reactive energy falls in proportion, so the interval power factor is unchanged.
        kvarh = kvarh * np.divide(trimmed, kwh, out=np.ones(ctx.n), where=kwh > 0)
        kwh = trimmed

    if dg_cut_pct > 0 and diesel_total > 0:
        from_grid = ctx.diesel * (dg_cut_pct / 100.0 * config.DG_KWH_PER_LITRE)
        kwh = kwh + from_grid
        kvarh = kvarh + from_grid * ctx.tanphi
        diesel_total = diesel_total * (1.0 - dg_cut_pct / 100.0)

    if shift_pct > 0:
        out_kwh = kwh * ctx.movable * (shift_pct / 100.0)
        out_kvarh = kvarh * ctx.movable * (shift_pct / 100.0)
        moved_kwh = np.bincount(ctx.day_codes, weights=out_kwh, minlength=ctx.n_days)
        moved_kvarh = np.bincount(ctx.day_codes, weights=out_kvarh, minlength=ctx.n_days)
        # Valley filling on kWh per interval; the moved kVArh follows the placed kWh in proportion.
        placed = _water_fill(ctx, kwh, moved_kwh)
        kvarh_per_kwh = np.divide(moved_kvarh, moved_kwh, out=np.zeros(ctx.n_days), where=moved_kwh > 0)
        kwh = kwh - out_kwh
        kwh[ctx.solar_idx] += placed
        kvarh = kvarh - out_kvarh
        kvarh[ctx.solar_idx] += placed * kvarh_per_kwh[ctx.solar_day]

    if pf_target is not None:
        kvarh = np.minimum(kvarh, kwh * math.tan(math.acos(pf_target)))

    return kwh, kvarh, diesel_total


def _scenario(ctx: SimContext, kwh: np.ndarray, kvarh: np.ndarray, diesel_total: float, *, tariff: dict,
              adj: np.ndarray, value_added_lakh_per_month: float, grid_ef: float) -> dict:
    bill = tariff_mod.round_bill(tariff_mod.bill_from_arrays(
        kwh, kvarh, adj=adj, month_starts=ctx.month_starts, month_weights=ctx.month_weights, tariff=tariff,
        interval_minutes=ctx.interval_minutes, months=ctx.months, diesel_litres_total=diesel_total))
    m = emissions.emission_metrics(
        grid_kwh=float(kwh.sum()), diesel_litres=diesel_total, tonnes=ctx.tonnes_total, months=ctx.months,
        value_added_lakh_per_month=value_added_lakh_per_month, grid_ef=grid_ef)
    bill.update({
        "kwh_per_tonne": round(m["kwh_per_tonne"], 4),
        "scope1_tco2_per_tonne": round(m["scope1_tco2_per_tonne"], 4),
        "scope2_tco2_per_tonne": round(m["scope2_tco2_per_tonne"], 4),
        "tco2_per_tonne": round(m["tco2_per_tonne"], 4),
        "monthly_scope1_tco2": round(m["monthly_scope1_tco2"], 4),
        "monthly_scope2_tco2": round(m["monthly_scope2_tco2"], 4),
        "monthly_tco2": round(m["monthly_tco2"], 4),
        "kgco2_per_lakh_va": round(m["kgco2_per_lakh_va"], 2),
    })
    return bill


def _validate(shift_pct, pf_target, dg_cut_pct, waste_recovery_pct, grid_ef) -> List[str]:
    errors = []
    for name, value in (("shift_pct", shift_pct), ("dg_cut_pct", dg_cut_pct), ("waste_recovery_pct", waste_recovery_pct)):
        if value is None or not math.isfinite(value) or value < 0 or value > 100:
            errors.append("%s must be between 0 and 100" % name)
    if pf_target is not None and (not math.isfinite(pf_target) or pf_target < PF_TARGET_RANGE[0] or pf_target > PF_TARGET_RANGE[1]):
        errors.append("pf_target must be between %.2f and %.2f, or null for no correction" % PF_TARGET_RANGE)
    if grid_ef is None or not math.isfinite(grid_ef) or grid_ef <= 0 or grid_ef > 2:
        errors.append("grid_ef must be between 0 and 2 tCO2/MWh")
    return errors


def _assumptions(tariff: dict, grid_ef: float, waste_requested: bool, has_analysis: bool) -> List[str]:
    lo, hi = config.SOLAR_WINDOW_HOURS
    grid_source = config.GRID_EF_PILL if abs(grid_ef - config.GRID_EF_TCO2_PER_MWH) < 1e-9 else "user-selected factor"
    notes = [
        "Model estimate: every 'after' number is a simulation on the supplied interval data, not a measurement.",
        "%s (%s, billed on %s): %s." % (tariff["name"], tariff["discom"], tariff["billing_basis"], tariff["note"]),
        "Grid emission factor %.3f tCO2/MWh (%s); diesel %.2f kg CO2 per litre (IPCC 2006 defaults)."
        % (grid_ef, grid_source, config.DIESEL_EF_KGCO2_PER_L),
        "Load shift moves the chosen share of each day's 'Maximum' load outside %02d:00-%02d:00 into that day's "
        "%02d:00-%02d:00 window; moved load is scheduled into the lowest-loaded solar-window intervals first "
        "(levelled on kWh per interval). Total kWh and tonnes do not change; peak kVA and the demand charge are recomputed."
        % (lo, hi, lo, hi),
        "PF correction caps lagging kVArh in every interval at the level implied by the target power factor.",
        "DG cut: each avoided litre of diesel is replaced by %.1f kWh of grid power in the same interval, at that "
        "interval's power factor; diesel is priced at Rs %.0f per litre."
        % (config.DG_KWH_PER_LITRE, config.DIESEL_PRICE_INR_PER_L),
        "Demand charge uses each calendar month's highest interval kVA (averaged over the months in the data); "
        "contract-demand minimums are not modelled.",
        "Power-factor penalty and incentive are applied pro rata to each month's average power factor.",
    ]
    if has_analysis:
        notes.append("Waste recovery trims the chosen share of the excess over the model's expected kWh, only inside "
                     "flagged waste windows, at each interval's own power factor.")
    elif waste_requested:
        notes.append("Waste recovery was ignored because this upload has not been analysed yet; run the analysis to enable it.")
    else:
        notes.append("Waste recovery is available after the analysis has been run.")
    return notes


def run_simulation(df: pd.DataFrame, *, interval_minutes: int, tariff: dict, value_added_lakh_per_month: float,
                   shift_pct: float = 0.0, pf_target: Optional[float] = None, dg_cut_pct: float = 0.0,
                   waste_recovery_pct: float = 0.0, expected_kwh=None, is_waste=None,
                   grid_ef: float = config.GRID_EF_TCO2_PER_MWH, context: Optional[SimContext] = None,
                   with_card_settings: bool = False) -> dict:
    """Before/after scenarios plus the saving of each lever applied alone.

    `context` lets a caller reuse the arrays from `build_context` across calls. With
    `with_card_settings=True` the result also carries `card_lever_savings` and `card_settings`: every
    lever left at 0/null is evaluated alone at its recommended setting so each fix card has a number.
    """
    shift_pct = float(shift_pct or 0.0)
    dg_cut_pct = float(dg_cut_pct or 0.0)
    waste_recovery_pct = float(waste_recovery_pct or 0.0)
    pf_target = None if pf_target is None else float(pf_target)
    grid_ef = float(grid_ef)
    errors = _validate(shift_pct, pf_target, dg_cut_pct, waste_recovery_pct, grid_ef)
    if errors:
        raise ValueError("; ".join(errors))

    ctx = context or build_context(df, interval_minutes=interval_minutes, expected_kwh=expected_kwh, is_waste=is_waste)
    has_analysis = ctx.excess is not None
    adj = tariff_mod.hour_tables(tariff)[0][ctx.hour]

    def scenario(**levers) -> dict:
        args = {"shift_pct": 0.0, "pf_target": None, "dg_cut_pct": 0.0, "waste_recovery_pct": 0.0}
        args.update(levers)
        kwh, kvarh, diesel_total = _apply_levers(ctx, **args)
        return _scenario(ctx, kwh, kvarh, diesel_total, tariff=tariff, adj=adj,
                         value_added_lakh_per_month=value_added_lakh_per_month, grid_ef=grid_ef)

    before = scenario()
    requested = {
        "shift_pct": shift_pct,
        "pf_target": pf_target,
        "dg_cut_pct": dg_cut_pct,
        "waste_recovery_pct": waste_recovery_pct if has_analysis else 0.0,
    }
    active = [name for name, value in requested.items() if value]

    alone = {}  # type: Dict[str, dict]

    def saving_of(param: str, value) -> Tuple[int, float]:
        if not value:
            return 0, 0.0
        result = scenario(**{param: value})
        alone[param] = result
        return (before["monthly_cost_inr"] - result["monthly_cost_inr"],
                round(before["monthly_tco2"] - result["monthly_tco2"], 4))

    lever_savings = {}
    for lever, param in _LEVERS:
        inr, tco2 = saving_of(param, requested[param])
        lever_savings[lever + "_inr"] = inr
        lever_savings[lever + "_tco2"] = tco2

    if not active:
        after = dict(before, cost_breakdown=dict(before["cost_breakdown"]))
    elif len(active) == 1:
        after = alone[active[0]]
    else:
        after = scenario(**requested)

    saving = before["monthly_cost_inr"] - after["monthly_cost_inr"]
    result = {
        "before": before,
        "after": after,
        "delta": {
            "monthly_saving_inr": saving,
            "saving_pct": round(100.0 * saving / before["monthly_cost_inr"], 2) if before["monthly_cost_inr"] else 0.0,
            "kwh_per_tonne": round(after["kwh_per_tonne"] - before["kwh_per_tonne"], 4),
            "tco2_per_tonne": round(after["tco2_per_tonne"] - before["tco2_per_tonne"], 4),
            "kgco2_per_lakh_va": round(after["kgco2_per_lakh_va"] - before["kgco2_per_lakh_va"], 2),
            "monthly_tco2": round(after["monthly_tco2"] - before["monthly_tco2"], 4),
        },
        "lever_savings": lever_savings,
    }

    if with_card_settings:
        card_savings = dict(lever_savings)
        card_settings = {}
        for lever, param in _LEVERS:
            value = requested[param]
            if not value and (param != "waste_recovery_pct" or has_analysis):
                value = RECOMMENDED_SETTINGS[param]
                inr, tco2 = saving_of(param, value)
                card_savings[lever + "_inr"] = inr
                card_savings[lever + "_tco2"] = tco2
            card_settings[param] = value
        result["card_lever_savings"] = card_savings
        result["card_settings"] = card_settings

    assumptions = _assumptions(tariff, grid_ef, waste_recovery_pct > 0, has_analysis)
    waste_alone = alone.get("waste_recovery_pct")
    if waste_alone is not None:
        demand_change = waste_alone["cost_breakdown"]["demand_inr"] - before["cost_breakdown"]["demand_inr"]
        if demand_change != 0:
            assumptions.append(
                "The waste recovery saving also includes the change in demand charge (%s/month %s here), so it is not "
                "the same as the flagged-waste rupee figure, which covers the energy lines only."
                % (tariff_mod.format_inr(abs(demand_change)), "lower" if demand_change < 0 else "higher"))
    result["assumptions"] = assumptions
    return result


def flagged_waste(context: SimContext, tariff: dict) -> dict:
    """Monthly flagged waste on exactly the basis the waste-recovery lever removes.

    kWh is the sum of max(actual - expected, 0) over flagged intervals. Rupees are what those kWh cost on
    the energy lines of the bill (energy, ToD adjustment and the PF or kVAh line), i.e. the energy-line
    saving of recovering 100% of them; the demand charge is left out.
    """
    if context.excess is None:
        return {"monthly_waste_kwh": 0.0, "monthly_waste_inr": 0}
    adj = tariff_mod.hour_tables(tariff)[0][context.hour]

    def energy_lines(kwh: np.ndarray, kvarh: np.ndarray) -> float:
        raw = tariff_mod.bill_from_arrays(
            kwh, kvarh, adj=adj, month_starts=context.month_starts, month_weights=context.month_weights,
            tariff=tariff, interval_minutes=context.interval_minutes, months=context.months, diesel_litres_total=0.0)
        return raw["energy_inr"] + raw["tod_adjustment_inr"] + raw["pf_or_kvah_inr"]

    kwh, kvarh, _ = _apply_levers(context, 0.0, None, 0.0, 100.0)
    return {
        "monthly_waste_kwh": round(float(context.excess.sum()) / context.months, 1),
        "monthly_waste_inr": int(round(energy_lines(context.kwh, context.kvarh) - energy_lines(kwh, kvarh))),
    }
