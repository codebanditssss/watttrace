"""Expected-energy baseline, waste-window finder and TreeSHAP attribution.

Three stages, all deterministic (fixed seeds):

1. Baseline: an XGBoost regressor predicts each interval's kWh from "plan" features only
   (calendar, shift, load type, tonnes, and kWh history that ends at least one day earlier).
   `expected_kwh` is out-of-fold: the period is cut into contiguous time blocks and every block
   (weeks, dealt round-robin into folds) is predicted by a model that never saw it, so a
   spike cannot be memorised into its own expectation. The reported metrics come from a
   separate chronological split (train on the first 80%, test on the last 20%).
2. Waste windows: residual = actual - expected, robust z (median/MAD) within expected-load
   bands, flagged intervals merged into windows, trivial windows dropped.
3. Attribution: a second "diagnostic" XGBoost model predicts the residual from what was
   measured in the interval (reactive energy, power factor, kWh per tonne, DG) and when it
   happened (time of day, weekday or weekend, load type, shift). TreeSHAP on that model
   splits a window's modelled excess by condition.
"""
import os
import time
import warnings
from dataclasses import dataclass
from typing import Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

from . import config

ARTIFACT_VERSION = 4
SEED = 851
MIN_ROWS = 48

# --- Baseline -----------------------------------------------------------------------------
N_FOLDS = 5
HOLDOUT_FRACTION = 0.20
BASELINE_PARAMS = dict(
    n_estimators=300, learning_rate=0.05, max_depth=6, min_child_weight=5,
    subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0,
    tree_method="hist", n_jobs=min(4, os.cpu_count() or 1), random_state=SEED,
)
CALENDAR_FEATURES = ["hour", "minute_of_day", "day_of_week", "is_weekend"]
PLAN_FEATURES = ["shift", "load_type", "tonnes_produced"]
LAG_FEATURES = [
    "kwh_same_time_1d_ago", "kwh_same_time_7d_ago", "kwh_same_slot_4wk_median",
    "kwh_mean_prev_day", "kwh_mean_prev_week",
]
# A lag feature is dropped when fewer than this share of rows has a value for it.
MIN_LAG_COVERAGE = 0.30
# MAPE is only meaningful away from near-zero idle readings.
MAPE_MIN_LOAD_FRAC_OF_P95 = 0.10

# --- Flagging (defaults tuned on the demo year, see pretrain output) -----------------------
DEFAULT_Z_THRESHOLD = 3.0
# Expected-load bands, as fractions of the plant's working level, used to group the robust z.
BAND_EDGES_FRAC = (0.25, 0.75)
BAND_NAMES = ("idle", "partial", "full")
# Floor on the robust scale so a very quiet idle band does not flag a few stray kWh.
SCALE_FLOOR_FRAC_OF_WORKING = 0.05
MAX_GAP_MINUTES = 30
MIN_WINDOW_MINUTES = 60
# A window must waste at least this share of an average day's kWh, and this much over expected.
MIN_WINDOW_EXCESS_FRAC_OF_DAY = 0.02
MIN_WINDOW_EXCESS_PCT = 15.0
ISO_FOREST_CONTAMINATION = 0.02
ISO_FOREST_Z_RELAX = 2.0 / 3.0

# --- Diagnostic (attribution) model --------------------------------------------------------
DIAG_PARAMS = dict(
    n_estimators=300, learning_rate=0.08, max_depth=6, min_child_weight=20,
    subsample=0.8, colsample_bytree=0.9, reg_lambda=1.0,
    tree_method="hist", n_jobs=min(4, os.cpu_count() or 1), random_state=SEED,
)
DIAG_FEATURES = [
    "kvarh_lag", "power_factor", "kvarh_lead", "kwh_per_tonne", "diesel_litres",
    "hour_of_day", "is_weekend", "load_type", "shift",
]
# Bars shown in the drawer. Lagging reactive energy and power factor are two readings of the
# same load (together they pin down kWh), so their SHAP values are added into one bar; split
# apart, the two bars trade off against each other and their signs stop being readable.
DIAG_GROUPS = [
    ("reactive_load", ["kvarh_lag", "power_factor"]),
    ("kwh_per_tonne", ["kwh_per_tonne"]),
    ("kvarh_lead", ["kvarh_lead"]),
    ("diesel_litres", ["diesel_litres"]),
    ("hour_of_day", ["hour_of_day"]),
    ("is_weekend", ["is_weekend"]),
    ("load_type", ["load_type"]),
    ("shift", ["shift"]),
]
SLOT_TYPICAL_FEATURES = ("reactive_load", "kvarh_lead", "kwh_per_tonne", "diesel_litres")
DIAG_LABELS = {
    "reactive_load": "Reactive energy and power factor (motors, furnaces, compressors)",
    "kvarh_lead": "Leading reactive energy (capacitor bank)",
    "kwh_per_tonne": "Energy used per tonne of output",
    "diesel_litres": "DG set running (diesel)",
    "hour_of_day": "Time of day",
    "is_weekend": "Weekday or weekend",
    "load_type": "Scheduled load type",
    "shift": "Shift",
    "other": "Other conditions and model offset",
}
DIAG_SHORT = {
    "reactive_load": "lagging reactive energy and power factor",
    "kvarh_lead": "leading reactive energy",
    "kwh_per_tonne": "energy per tonne of output",
    "diesel_litres": "the DG set",
    "hour_of_day": "time of day",
    "is_weekend": "day type",
    "load_type": "scheduled load type",
    "shift": "shift",
}
HOUR_ZONES = [
    "night (22:00-06:00)", "morning (06:00-10:00)", "solar hours (10:00-16:00)",
    "late afternoon (16:00-18:00)", "evening peak (18:00-22:00)",
]
MAX_NAMED_CONTRIBUTIONS = 7

DISCLAIMER = "Model attribution, not proven physical cause."
EXPECTED_METHOD = (
    "Out-of-fold XGBoost: the period is cut into {block} blocks dealt round-robin into {k} folds, "
    "and every block is predicted by a model that was not trained on it. r2, mae_kwh and mape_pct "
    "come from a separate chronological split (train on the first 80%, test on the last 20%)."
)
METHOD_TEXT = (
    "Two XGBoost models. The baseline predicts expected kWh from the plan only (calendar, shift, "
    "load type, tonnes, and kWh history ending at least a day earlier); each week is predicted "
    "by a model that was not trained on it. A second, diagnostic model is fitted on every "
    "interval of this upload to predict the gap (actual minus expected kWh) from what was "
    "measured during the interval (lagging and leading reactive energy, power factor, kWh per "
    "tonne, DG running) and when it happened (time of day, weekday or weekend, load type, "
    "shift). TreeSHAP (exact, tree-path-dependent, computed by XGBoost) splits the diagnostic "
    "model's output for each interval; each bar is those values summed over the window, so the "
    "bars run from the baseline expected kWh to the modelled kWh. Lagging reactive energy and "
    "power factor are added into one bar because together they describe the same load. "
    "'Typical' is the median for the same hours and day type outside waste windows. Reactive "
    "energy, power factor and kWh per tonne come from the same meter and the same interval as "
    "kWh, so they rise with it by construction: read those bars as what the extra load looked "
    "like (inductive equipment running, energy without matching output), and the 'when' bars as "
    "how unusual that draw is for the time, not as independently proven causes. Any difference "
    "between modelled and actual kWh is the part the diagnostic model does not explain."
)


@dataclass
class AnalysisArtifacts:
    expected_kwh: np.ndarray
    residual: np.ndarray
    z: np.ndarray
    is_waste: np.ndarray
    windows: List[dict]
    metrics: dict
    state: dict


# ============================================================================================
# Helpers
# ============================================================================================

def infer_interval_minutes(timestamps) -> int:
    ts = pd.Series(pd.to_datetime(timestamps)).sort_values()
    diffs = ts.diff().dropna()
    diffs = diffs[diffs > pd.Timedelta(0)]
    if diffs.empty:
        return 15
    return max(1, int(round(diffs.median().total_seconds() / 60.0)))


def _iso(ts) -> str:
    return pd.Timestamp(ts).strftime("%Y-%m-%dT%H:%M:%S")


def _fingerprint(df: pd.DataFrame) -> dict:
    ts = pd.to_datetime(df["timestamp"])
    return {
        "rows": int(len(df)),
        "start": _iso(ts.min()),
        "end": _iso(ts.max()),
        "kwh_sum": round(float(df["kwh"].sum()), 3),
    }


def _encode(values: pd.Series, mapping: Dict[str, int]) -> np.ndarray:
    return values.astype(str).map(mapping).astype(float).to_numpy()


def _build_encoders(df: pd.DataFrame) -> dict:
    load_labels = list(config.LOAD_TYPES)
    for label in sorted(set(df["load_type"].astype(str)) - set(load_labels)):
        load_labels.append(label)
    shift_labels = sorted(set(df["shift"].astype(str)))
    return {
        "load_type": {label: i for i, label in enumerate(load_labels)},
        "shift": {label: i for i, label in enumerate(shift_labels)},
    }


def _hour_zone(hour: np.ndarray) -> np.ndarray:
    zone = np.zeros(len(hour), dtype=float)
    zone[(hour >= 6) & (hour < 10)] = 1
    zone[(hour >= 10) & (hour < 16)] = 2
    zone[(hour >= 16) & (hour < 18)] = 3
    zone[(hour >= 18) & (hour < 22)] = 4
    return zone


def _working_level(kwh: np.ndarray) -> float:
    """Typical kWh per interval while the plant is running (median of above-average intervals)."""
    kwh = kwh[np.isfinite(kwh)]
    if kwh.size == 0:
        return 0.0
    above = kwh[kwh > kwh.mean()]
    return float(np.median(above)) if above.size else float(np.median(kwh))


# ============================================================================================
# Baseline features
# ============================================================================================

def _baseline_features(d: pd.DataFrame, interval_minutes: int, encoders: dict) -> pd.DataFrame:
    """Plan features for a frame sorted by timestamp. History features end >= 1 day back."""
    ts = pd.to_datetime(d["timestamp"])
    kwh = d["kwh"].astype(float)
    out = pd.DataFrame(index=d.index)
    out["hour"] = ts.dt.hour.to_numpy()
    out["minute_of_day"] = (ts.dt.hour * 60 + ts.dt.minute).to_numpy()
    out["day_of_week"] = ts.dt.dayofweek.to_numpy()
    out["is_weekend"] = (ts.dt.dayofweek >= 5).astype(int).to_numpy()
    out["shift"] = _encode(d["shift"], encoders["shift"])
    out["load_type"] = _encode(d["load_type"], encoders["load_type"])
    out["tonnes_produced"] = d["tonnes_produced"].astype(float).to_numpy()

    # History is looked up by timestamp, not by row offset, so gaps in an upload stay gaps.
    series = pd.Series(kwh.to_numpy(), index=ts.to_numpy())
    series = series[~series.index.duplicated(keep="first")]

    def lag(days: int) -> np.ndarray:
        return series.reindex(ts.to_numpy() - np.timedelta64(days, "D")).to_numpy()

    out["kwh_same_time_1d_ago"] = lag(1)
    out["kwh_same_time_7d_ago"] = lag(7)
    weekly = np.vstack([lag(7 * k) for k in (1, 2, 3, 4)])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        out["kwh_same_slot_4wk_median"] = np.nanmedian(weekly, axis=0)

    steps_per_day = max(1, int(round(1440 / interval_minutes)))
    span_steps = int((ts.max() - ts.min()) / pd.Timedelta(minutes=interval_minutes)) + 1
    if span_steps <= 20 * len(d):
        grid = pd.date_range(ts.min(), ts.max(), freq="{}min".format(interval_minutes))
        regular = series.reindex(grid)
        prev_day = regular.rolling(steps_per_day, min_periods=max(1, steps_per_day // 2)).mean().shift(steps_per_day)
        prev_week = regular.rolling(7 * steps_per_day, min_periods=steps_per_day).mean().shift(steps_per_day)
        out["kwh_mean_prev_day"] = prev_day.reindex(ts.to_numpy()).to_numpy()
        out["kwh_mean_prev_week"] = prev_week.reindex(ts.to_numpy()).to_numpy()
    else:
        out["kwh_mean_prev_day"] = np.nan
        out["kwh_mean_prev_week"] = np.nan
    return out


def _fold_ids(ts: pd.Series, interval_minutes: int) -> Tuple[np.ndarray, int, str]:
    """Assign each row to a fold by whole time blocks (weeks when there is enough data).

    Blocks go to folds round-robin, so every block is predicted by a model that never saw
    it but did see neighbouring blocks from the same season.
    """
    n = len(ts)
    n_days = n * interval_minutes / 1440.0
    elapsed = (ts - ts.min().normalize()).dt.total_seconds().to_numpy() / 86400.0
    if n_days >= 7 * 2 * N_FOLDS:
        block, block_name = np.floor(elapsed / 7.0).astype(int), "week"
    elif n_days >= 2 * N_FOLDS:
        block, block_name = np.floor(elapsed).astype(int), "day"
    else:
        block, block_name = (np.arange(n) * 2 * N_FOLDS // n), "equal time slice"
    _, block = np.unique(block, return_inverse=True)
    k = int(min(N_FOLDS, block.max() + 1))
    return block % k, k, block_name


def _fit_baseline(X: pd.DataFrame, y: np.ndarray, ts: pd.Series, interval_minutes: int) -> Tuple[np.ndarray, dict]:
    """Out-of-fold expected kWh over time-blocked folds, plus chronological holdout metrics."""
    n = len(y)
    fold, k, block_name = _fold_ids(ts, interval_minutes)
    expected = np.zeros(n)
    for f in range(k):
        test = fold == f
        model = xgb.XGBRegressor(**BASELINE_PARAMS)
        model.fit(X[~test], y[~test])
        expected[test] = model.predict(X[test])
    expected = np.clip(expected, 0.0, None)

    # Reported accuracy: train on the first 80% of the period, test on the last 20%.
    cut = int(n * (1.0 - HOLDOUT_FRACTION))
    holdout_model = xgb.XGBRegressor(**BASELINE_PARAMS)
    holdout_model.fit(X.iloc[:cut], y[:cut])
    y_hold = y[cut:]
    p_hold = np.clip(holdout_model.predict(X.iloc[cut:]), 0.0, None)
    min_load = MAPE_MIN_LOAD_FRAC_OF_P95 * float(np.percentile(y, 95))
    meaningful = y_hold >= max(min_load, 1e-9)
    info = {
        "r2": _r2(y_hold, p_hold),
        "mae_kwh": float(np.mean(np.abs(y_hold - p_hold))),
        "mape_pct": float(100.0 * np.mean(np.abs(y_hold[meaningful] - p_hold[meaningful]) / y_hold[meaningful])) if meaningful.any() else 0.0,
        "n_train": int(cut),
        "n_test": int(n - cut),
        "r2_oof": _r2(y, expected),
        "mae_kwh_oof": float(np.mean(np.abs(y - expected))),
        "mape_min_kwh": float(min_load),
        "n_folds": k,
        "fold_block": block_name,
    }
    return expected, info


def _r2(y: np.ndarray, pred: np.ndarray) -> float:
    if len(y) < 2:
        return 0.0
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    if ss_tot <= 0:
        return 0.0
    return float(1.0 - np.sum((y - pred) ** 2) / ss_tot)


# ============================================================================================
# Flagging and windows
# ============================================================================================

def _robust_z(residual: np.ndarray, expected: np.ndarray, working: float) -> Tuple[np.ndarray, np.ndarray, dict]:
    """Median/MAD z-score of the residual within expected-load bands (idle / partial / full)."""
    edges = [f * working for f in BAND_EDGES_FRAC]
    band = np.digitize(expected, edges)
    floor = max(SCALE_FLOOR_FRAC_OF_WORKING * working, 1e-6)
    overall_med = float(np.median(residual))
    overall_scale = max(1.4826 * float(np.median(np.abs(residual - overall_med))), floor)
    z = np.zeros(len(residual))
    scales = {}
    for b, name in enumerate(BAND_NAMES):
        mask = band == b
        if not mask.any():
            continue
        if mask.sum() < 30:
            med, scale = overall_med, overall_scale
        else:
            med = float(np.median(residual[mask]))
            scale = max(1.4826 * float(np.median(np.abs(residual[mask] - med))), floor)
        z[mask] = (residual[mask] - med) / scale
        scales[name] = {"n": int(mask.sum()), "median_kwh": round(med, 3), "scale_kwh": round(scale, 3)}
    return z, band, scales


def _isolation_forest_flags(kwh, expected, residual, kvarh_lag, power_factor, hour) -> np.ndarray:
    from sklearn.ensemble import IsolationForest

    features = np.column_stack([
        residual, residual / np.maximum(expected, 1.0), kwh,
        np.nan_to_num(kvarh_lag), np.nan_to_num(power_factor, nan=1.0), hour,
    ])
    forest = IsolationForest(n_estimators=100, contamination=ISO_FOREST_CONTAMINATION, random_state=SEED, n_jobs=1)
    return forest.fit_predict(features) == -1


def _daypart(hour: int) -> str:
    if hour >= 22 or hour < 6:
        return "night"
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    return "evening"


def _mode(values) -> str:
    counts = pd.Series(values).astype(str).value_counts()
    return str(min(counts[counts == counts.max()].index)) if len(counts) else ""


def _headline(start, end, actual: float, expected: float, load_type: str, idle: bool) -> str:
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    mid = start + (end - start) / 2
    what = "idle load" if idle else "{} load".format(load_type) if load_type else "load"
    ratio = actual / expected if expected > 0 else float("inf")
    if not np.isfinite(ratio):
        size = "with almost none expected"
    elif ratio >= 1.5:
        size = "{:.1f}x expected".format(ratio)
    else:
        size = "{:.0f}% above expected".format((ratio - 1.0) * 100.0)
    return "{} {} {} {}".format(start.day_name(), _daypart(mid.hour), what, size)


def _build_windows(d: pd.DataFrame, expected, residual, z, flagged, interval_minutes: int, working: float) -> Tuple[List[dict], np.ndarray]:
    ts = pd.to_datetime(d["timestamp"]).to_numpy()
    kwh = d["kwh"].to_numpy(dtype=float)
    step = np.timedelta64(interval_minutes, "m")
    gap_steps = max(1, int(round(MAX_GAP_MINUTES / interval_minutes)))
    min_minutes = max(MIN_WINDOW_MINUTES, interval_minutes)
    n_days = len(d) * interval_minutes / 1440.0
    min_excess = MIN_WINDOW_EXCESS_FRAC_OF_DAY * float(kwh.sum()) / max(n_days, 1e-9)
    idle_level = BAND_EDGES_FRAC[0] * working

    idx = np.flatnonzero(flagged)
    spans = []
    if idx.size:
        breaks = np.flatnonzero((ts[idx][1:] - ts[idx][:-1]) > (gap_steps + 1) * step)
        starts = np.concatenate([[0], breaks + 1])
        ends = np.concatenate([breaks, [idx.size - 1]])
        spans = [(int(idx[s]), int(idx[e])) for s, e in zip(starts, ends)]

    windows = []
    is_waste = np.zeros(len(d), dtype=bool)
    load_type = d["load_type"].astype(str).to_numpy()
    shift = d["shift"].astype(str).to_numpy()
    for first, last in spans:
        rows = slice(first, last + 1)
        n_rows = last - first + 1
        actual = float(kwh[rows].sum())
        exp = float(expected[rows].sum())
        excess = actual - exp
        excess_pct = 100.0 * excess / exp if exp > 0 else 0.0
        if n_rows * interval_minutes < min_minutes or excess < min_excess or (exp > 0 and excess_pct < MIN_WINDOW_EXCESS_PCT):
            continue
        start, end = ts[first], ts[last] + step
        lt = _mode(load_type[rows])
        windows.append({
            "window_id": len(windows),
            "start": _iso(start),
            "end": _iso(end),
            "duration_hours": round(n_rows * interval_minutes / 60.0, 2),
            "actual_kwh": round(actual, 1),
            "expected_kwh": round(exp, 1),
            "excess_kwh": round(actual - exp, 1),
            "excess_pct": round(excess_pct, 1),
            "peak_z": round(float(z[rows].max()), 2),
            "load_type": lt,
            "shift": _mode(shift[rows]),
            "headline": _headline(start, end, actual, exp, lt, idle=(exp / n_rows) < idle_level),
        })
        is_waste[rows] = True
    return windows, is_waste


# ============================================================================================
# Diagnostic model
# ============================================================================================

def _condition_features(d: pd.DataFrame, encoders: dict) -> pd.DataFrame:
    """Same-interval conditions the baseline does not see. Row-local, so it works on a slice."""
    ts = pd.to_datetime(d["timestamp"])
    kwh = d["kwh"].to_numpy(dtype=float)
    tonnes = d["tonnes_produced"].to_numpy(dtype=float)
    out = pd.DataFrame(index=d.index)
    out["kvarh_lag"] = d["kvarh_lag"].to_numpy(dtype=float)
    out["power_factor"] = d["power_factor"].to_numpy(dtype=float)
    out["kvarh_lead"] = d["kvarh_lead"].to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out["kwh_per_tonne"] = np.where(tonnes > 0, kwh / tonnes, np.nan)
    out["diesel_litres"] = d["diesel_litres"].to_numpy(dtype=float)
    out["hour_of_day"] = ts.dt.hour.to_numpy().astype(float)
    out["is_weekend"] = (ts.dt.dayofweek >= 5).astype(float).to_numpy()
    out["load_type"] = _encode(d["load_type"], encoders["load_type"])
    out["shift"] = _encode(d["shift"], encoders["shift"])
    return out[DIAG_FEATURES]


def _typical_table(d: pd.DataFrame, cond: pd.DataFrame, normal: np.ndarray) -> dict:
    """Medians per (weekend, hour) slot over intervals outside waste windows, for display."""
    ts = pd.to_datetime(d["timestamp"])
    weekend = (ts.dt.dayofweek >= 5).astype(int).to_numpy()
    hour = ts.dt.hour.to_numpy()
    use = normal if normal.sum() >= 0.5 * len(d) else np.ones(len(d), dtype=bool)
    numeric = ["kvarh_lag", "power_factor", "kvarh_lead", "kwh_per_tonne"]
    frame = cond.loc[use, numeric].copy()
    frame["dg_on"] = (cond.loc[use, "diesel_litres"] > 0).astype(float)
    frame["weekend"] = weekend[use]
    frame["hour"] = hour[use]
    slots = {}
    for col in numeric + ["dg_on"]:
        table = np.full((2, 24), np.nan)
        agg = frame.groupby(["weekend", "hour"])[col]
        values = agg.mean() if col == "dg_on" else agg.median()
        for (w, h), v in values.items():
            table[int(w), int(h)] = v
        fallback = float(frame[col].mean() if col == "dg_on" else frame[col].median()) if frame[col].notna().any() else np.nan
        slots[col] = {"table": table, "fallback": fallback}
    shares = {
        "is_weekend": pd.Series(cond["is_weekend"]).value_counts(normalize=True).to_dict(),
        "load_type": d["load_type"].astype(str).value_counts(normalize=True).to_dict(),
        "shift": d["shift"].astype(str).value_counts(normalize=True).to_dict(),
    }
    return {"slots": slots, "shares": shares}


def _booster(state: dict) -> xgb.Booster:
    booster = state.get("_booster")
    if booster is None:
        booster = xgb.Booster()
        booster.load_model(bytearray(state["diag_model"]))
        state["_booster"] = booster
    return booster


# ============================================================================================
# Public API
# ============================================================================================

def analyze(df: pd.DataFrame, *, z_threshold: float = DEFAULT_Z_THRESHOLD, use_isolation_forest: bool = False) -> AnalysisArtifacts:
    t0 = time.perf_counter()
    missing = [c for c in config.CANONICAL_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError("missing canonical columns: {}".format(", ".join(missing)))
    if len(df) < MIN_ROWS:
        raise ValueError("need at least {} intervals to analyse, got {}".format(MIN_ROWS, len(df)))

    # Work on a time-sorted copy and map every per-row output back to the caller's row order.
    ts_all = pd.to_datetime(df["timestamp"])
    order = np.argsort(ts_all.to_numpy(), kind="stable")
    d = df.iloc[order].reset_index(drop=True).copy()
    d["timestamp"] = pd.to_datetime(d["timestamp"])
    for col in ("kwh", "kvarh_lag", "kvarh_lead", "power_factor", "diesel_litres", "tonnes_produced"):
        d[col] = pd.to_numeric(d[col], errors="coerce")
    d["kwh"] = d["kwh"].fillna(0.0)
    d["tonnes_produced"] = d["tonnes_produced"].fillna(0.0)
    d["diesel_litres"] = d["diesel_litres"].fillna(0.0)
    d["kvarh_lead"] = d["kvarh_lead"].fillna(0.0)

    interval_minutes = infer_interval_minutes(d["timestamp"])
    encoders = _build_encoders(d)
    kwh = d["kwh"].to_numpy(dtype=float)

    X_all = _baseline_features(d, interval_minutes, encoders)
    dropped = [c for c in LAG_FEATURES if X_all[c].notna().mean() < MIN_LAG_COVERAGE]
    features = [c for c in CALENDAR_FEATURES + PLAN_FEATURES + LAG_FEATURES if c not in dropped]
    expected, fit_info = _fit_baseline(X_all[features], kwh, d["timestamp"], interval_minutes)
    residual = kwh - expected

    working = _working_level(kwh)
    z, band, scales = _robust_z(residual, expected, working)
    flagged = (z >= z_threshold) & (residual > 0)
    if use_isolation_forest:
        outlier = _isolation_forest_flags(
            kwh, expected, residual, d["kvarh_lag"].to_numpy(dtype=float),
            d["power_factor"].to_numpy(dtype=float), pd.to_datetime(d["timestamp"]).dt.hour.to_numpy(),
        )
        flagged = flagged | (outlier & (residual > 0) & (z >= ISO_FOREST_Z_RELAX * z_threshold))
    windows, is_waste = _build_windows(d, expected, residual, z, flagged, interval_minutes, working)

    cond = _condition_features(d, encoders)
    diag = xgb.XGBRegressor(**DIAG_PARAMS)
    diag.fit(cond, residual)
    diag_pred = diag.predict(cond)
    typical = _typical_table(d, cond, ~is_waste)

    excess_total = float(sum(w["excess_kwh"] for w in windows))
    metrics = {
        "r2": round(fit_info["r2"], 4),
        "mae_kwh": round(fit_info["mae_kwh"], 3),
        "mape_pct": round(fit_info["mape_pct"], 2),
        "n_train": fit_info["n_train"],
        "n_test": fit_info["n_test"],
        "features": features,
        "z_threshold": float(z_threshold),
        "isolation_forest": bool(use_isolation_forest),
        "train_seconds": 0.0,
        # Extras beyond the contract, for the model card and the report.
        "r2_oof": round(fit_info["r2_oof"], 4),
        "mae_kwh_oof": round(fit_info["mae_kwh_oof"], 3),
        "mape_min_kwh": round(fit_info["mape_min_kwh"], 2),
        "n_folds": fit_info["n_folds"],
        "expected_method": EXPECTED_METHOD.format(k=fit_info["n_folds"], block=fit_info["fold_block"]),
        "dropped_features": dropped,
        "interval_minutes": int(interval_minutes),
        "z_grouping": "expected-load band (idle / partial / full)",
        "z_scales": scales,
        "working_level_kwh": round(working, 2),
        "diagnostic_r2": round(_r2(residual, diag_pred), 4),
        "diagnostic_features": list(DIAG_FEATURES),
        "n_windows": len(windows),
        "flagged_excess_kwh": round(excess_total, 1),
        "flagged_excess_pct_of_kwh": round(float(100.0 * excess_total / kwh.sum()), 2) if kwh.sum() > 0 else 0.0,
    }
    state = {
        "version": ARTIFACT_VERSION,
        "fingerprint": _fingerprint(d),
        "interval_minutes": int(interval_minutes),
        "encoders": encoders,
        "diag_model": bytes(diag.get_booster().save_raw("ubj")),
        "diag_features": list(DIAG_FEATURES),
        "typical": typical,
        "settings": {"z_threshold": float(z_threshold), "use_isolation_forest": bool(use_isolation_forest)},
    }

    inverse = np.empty(len(order), dtype=int)
    inverse[order] = np.arange(len(order))
    metrics["train_seconds"] = round(time.perf_counter() - t0, 3)
    return AnalysisArtifacts(
        expected_kwh=expected[inverse],
        residual=residual[inverse],
        z=z[inverse],
        is_waste=is_waste[inverse],
        windows=windows,
        metrics=metrics,
        state=state,
    )


def _slot_typical(typical: dict, col: str, weekend: np.ndarray, hour: np.ndarray, use_fallback: bool = True) -> float:
    entry = typical["slots"][col]
    values = entry["table"][weekend, hour]
    if use_fallback:
        values = np.where(np.isnan(values), entry["fallback"], values)
    values = values[np.isfinite(values)]
    return float(values.mean()) if values.size else float("nan")


def _share_text(shares: dict, key, what: str) -> str:
    share = shares.get(key)
    if share is None:
        return "not seen in the rest of the data"
    return "{:.0f}% of all intervals {}".format(100.0 * share, what)


def _describe(feature: str, window: dict, rows: pd.DataFrame, cond: pd.DataFrame, typical: dict) -> Tuple[str, str]:
    """Display strings (window value, typical value) for one diagnostic feature."""
    ts = pd.to_datetime(rows["timestamp"])
    weekend = (ts.dt.dayofweek >= 5).astype(int).to_numpy()
    hour = ts.dt.hour.to_numpy()
    shares = typical["shares"]
    if feature == "reactive_load":
        typ_kvarh = _slot_typical(typical, "kvarh_lag", weekend, hour)
        typ_pf = _slot_typical(typical, "power_factor", weekend, hour)
        value = "{:.1f} kVArh per interval at PF {:.2f}".format(
            float(np.nanmean(cond["kvarh_lag"])), float(np.nanmean(cond["power_factor"])))
        if not (np.isfinite(typ_kvarh) and np.isfinite(typ_pf)):
            return value, "n/a"
        return value, "{:.1f} kVArh per interval at PF {:.2f}".format(typ_kvarh, typ_pf)
    if feature == "kvarh_lead":
        typ = _slot_typical(typical, feature, weekend, hour)
        return ("{:.1f} kVArh per interval".format(float(np.nanmean(cond[feature]))),
                "{:.1f} kVArh per interval".format(typ) if np.isfinite(typ) else "n/a")
    if feature == "kwh_per_tonne":
        producing = rows["tonnes_produced"].to_numpy(dtype=float) > 0
        tonnes = float(rows["tonnes_produced"].to_numpy(dtype=float)[producing].sum())
        typ = _slot_typical(typical, feature, weekend, hour, use_fallback=False)
        value = "no output recorded"
        if tonnes > 0:
            value = "{:,.0f} kWh/t".format(float(rows["kwh"].to_numpy(dtype=float)[producing].sum()) / tonnes)
        return value, "{:,.0f} kWh/t".format(typ) if np.isfinite(typ) else "no output usual at these hours"
    if feature == "diesel_litres":
        litres = float(rows["diesel_litres"].sum())
        typ = _slot_typical(typical, "dg_on", weekend, hour)
        value = "DG ran, {:.0f} L".format(litres) if litres > 0 else "DG not running"
        return value, "DG runs in {:.0f}% of intervals at these hours".format(100.0 * typ) if np.isfinite(typ) else "n/a"
    if feature == "hour_of_day":
        zone = int(pd.Series(_hour_zone(hour)).mode().iloc[0])
        span = "{}-{}".format(window["start"][11:16], window["end"][11:16])
        return "{}, mostly {}".format(span, HOUR_ZONES[zone]), "-"
    if feature == "is_weekend":
        flag = float(pd.Series(cond["is_weekend"]).mode().iloc[0])
        return ("Weekend" if flag else "Weekday"), _share_text(
            shares["is_weekend"], flag, "fall on weekends" if flag else "fall on weekdays")
    label = _mode(rows[feature])
    what = "are {} load".format(label) if feature == "load_type" else "are in shift {}".format(label)
    return label, _share_text(shares[feature], label, what)


def explain_window(df: pd.DataFrame, artifacts: AnalysisArtifacts, window_id: int) -> dict:
    try:
        wid = int(window_id)
    except (TypeError, ValueError):
        raise KeyError(window_id)
    window = next((w for w in artifacts.windows if w["window_id"] == wid), None)
    if window is None:
        raise KeyError(window_id)
    if len(df) != len(artifacts.expected_kwh):
        raise ValueError("frame does not match the analysed data ({} rows vs {})".format(len(df), len(artifacts.expected_kwh)))

    state = artifacts.state
    ts = pd.to_datetime(df["timestamp"]).to_numpy()
    mask = (ts >= np.datetime64(window["start"])) & (ts < np.datetime64(window["end"]))
    rows = df.loc[mask]
    cond = _condition_features(rows, state["encoders"])
    features = state["diag_features"]
    contribs = _booster(state).predict(xgb.DMatrix(cond[features], feature_names=features), pred_contribs=True)
    per_feature = contribs[:, :-1].sum(axis=0)
    offset = float(contribs[:, -1].sum())

    base = float(window["expected_kwh"])
    exact_expected = float(np.asarray(artifacts.expected_kwh)[mask].sum())
    modelled = round(exact_expected + float(per_feature.sum()) + offset, 1)

    column = {name: i for i, name in enumerate(features)}
    bars = [(name, sum(float(per_feature[column[m]]) for m in members if m in column)) for name, members in DIAG_GROUPS]
    bars.sort(key=lambda bar: -abs(bar[1]))
    named = []
    for name, total in bars[:MAX_NAMED_CONTRIBUTIONS]:
        shap_kwh = round(total, 1)
        if shap_kwh == 0.0:
            continue
        value, typ = _describe(name, window, rows, cond, state["typical"])
        named.append({
            "feature": name, "label": DIAG_LABELS[name], "value": value, "typical": typ,
            "shap_kwh": shap_kwh, "direction": "up" if shap_kwh > 0 else "down",
        })
    # "other" carries the remaining features, the diagnostic model's constant offset and the
    # rounding remainder, so the displayed bars add up exactly to modelled_kwh.
    other = round(modelled - base - sum(c["shap_kwh"] for c in named), 1)
    contributions = list(named)
    if other != 0.0 or not named:
        contributions.append({
            "feature": "other", "label": DIAG_LABELS["other"], "value": "-", "typical": "-",
            "shap_kwh": other, "direction": "up" if other > 0 else "down",
        })
    modelled = round(base + sum(c["shap_kwh"] for c in contributions), 1)

    return {
        "window": dict(window),
        "expected_kwh": window["expected_kwh"],
        "actual_kwh": window["actual_kwh"],
        "excess_kwh": window["excess_kwh"],
        "base_kwh": round(base, 1),
        "modelled_kwh": modelled,
        "contributions": contributions,
        "summary_en": _summary(window, named, modelled),
        "method": METHOD_TEXT,
        "disclaimer": DISCLAIMER,
    }


def _summary(window: dict, named: List[dict], modelled: float) -> str:
    first = "This window used {:,.0f} kWh against {:,.0f} kWh expected ({:+.0f}%).".format(
        window["actual_kwh"], window["expected_kwh"], window["excess_pct"])
    drivers = [c for c in named if c["direction"] == "up"][:2]
    if not drivers:
        return first + " The diagnostic model does not link the excess to any of the conditions it tracks."
    parts = []
    for c in drivers:
        if c["feature"] in SLOT_TYPICAL_FEATURES:
            detail = "{} vs typical {}".format(c["value"], c["typical"])
        else:
            detail = c["value"]
        parts.append("{} ({}, {:+,.0f} kWh)".format(DIAG_SHORT[c["feature"]], detail, c["shap_kwh"]))
    return first + " The model links the excess mainly to {}.".format(" and ".join(parts))


def save_artifacts(artifacts: AnalysisArtifacts, path) -> None:
    path = str(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    state = {k: v for k, v in artifacts.state.items() if not k.startswith("_")}
    payload = {
        "version": ARTIFACT_VERSION,
        "expected_kwh": np.asarray(artifacts.expected_kwh, dtype=float),
        "residual": np.asarray(artifacts.residual, dtype=float),
        "z": np.asarray(artifacts.z, dtype=float),
        "is_waste": np.asarray(artifacts.is_waste, dtype=bool),
        "windows": artifacts.windows,
        "metrics": artifacts.metrics,
        "state": state,
    }
    tmp = path + ".tmp"
    joblib.dump(payload, tmp, compress=0)
    os.replace(tmp, path)


def load_artifacts(path) -> AnalysisArtifacts:
    payload = joblib.load(str(path))
    if not isinstance(payload, dict) or payload.get("version") != ARTIFACT_VERSION:
        raise ValueError("artifact file {} has an unsupported version".format(path))
    return AnalysisArtifacts(
        expected_kwh=payload["expected_kwh"], residual=payload["residual"], z=payload["z"],
        is_waste=payload["is_waste"], windows=payload["windows"], metrics=payload["metrics"],
        state=payload["state"],
    )


def _valid_for(artifacts: AnalysisArtifacts, df: pd.DataFrame) -> bool:
    state = artifacts.state
    return (
        state.get("version") == ARTIFACT_VERSION
        and len(artifacts.expected_kwh) == len(df)
        and state.get("fingerprint") == _fingerprint(df)
        and state.get("settings") == {"z_threshold": DEFAULT_Z_THRESHOLD, "use_isolation_forest": False}
    )


def load_or_train_demo() -> AnalysisArtifacts:
    from .demo_data import load_demo_frame

    df = load_demo_frame()
    path = config.DEMO_ARTIFACTS_PATH
    if os.path.exists(str(path)):
        try:
            artifacts = load_artifacts(path)
            if _valid_for(artifacts, df):
                return artifacts
        except Exception:
            pass
    artifacts = analyze(df)
    save_artifacts(artifacts, path)
    return artifacts
