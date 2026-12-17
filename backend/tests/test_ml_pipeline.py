import time

import numpy as np
import pandas as pd
import pytest

from app import config, ml
from app.demo_data import load_demo_frame

EXPLAIN_KEYS = {
    "window", "expected_kwh", "actual_kwh", "excess_kwh", "base_kwh", "modelled_kwh",
    "contributions", "summary_en", "method", "disclaimer",
}
WINDOW_KEYS = {
    "window_id", "start", "end", "duration_hours", "actual_kwh", "expected_kwh", "excess_kwh",
    "excess_pct", "peak_z", "load_type", "shift", "headline",
}
METRIC_KEYS = {"r2", "mae_kwh", "mape_pct", "n_train", "n_test", "features", "z_threshold", "isolation_forest", "train_seconds"}


@pytest.fixture(scope="module")
def demo():
    return load_demo_frame()


@pytest.fixture(scope="module")
def artifacts(demo):
    return ml.analyze(demo)


def _window_mask(df, window):
    ts = pd.to_datetime(df["timestamp"]).to_numpy()
    return (ts >= np.datetime64(window["start"])) & (ts < np.datetime64(window["end"]))


def _check_windows(df, art):
    previous_end = None
    mask = np.zeros(len(df), dtype=bool)
    for i, w in enumerate(art.windows):
        assert WINDOW_KEYS <= set(w)
        assert w["window_id"] == i
        assert w["start"] < w["end"]
        if previous_end is not None:
            assert w["start"] >= previous_end, "windows overlap or are out of order"
        previous_end = w["end"]
        assert w["excess_kwh"] > 0
        assert w["actual_kwh"] > w["expected_kwh"]
        assert abs(w["actual_kwh"] - w["expected_kwh"] - w["excess_kwh"]) <= 0.11
        assert w["headline"]
        rows = _window_mask(df, w)
        assert rows.any()
        assert abs(float(df["kwh"].to_numpy()[rows].sum()) - w["actual_kwh"]) <= 0.06
        assert abs(float(art.expected_kwh[rows].sum()) - w["expected_kwh"]) <= 0.06
        mask |= rows
    assert np.array_equal(mask, np.asarray(art.is_waste, dtype=bool))


def _check_explain(result):
    assert EXPLAIN_KEYS == set(result)
    assert result["disclaimer"] == "Model attribution, not proven physical cause."
    rows = result["contributions"]
    assert 1 <= len(rows) <= 8
    total = sum(r["shap_kwh"] for r in rows)
    assert abs(result["base_kwh"] + total - result["modelled_kwh"]) <= 0.051
    assert result["base_kwh"] == result["expected_kwh"]
    named = [r for r in rows if r["feature"] != "other"]
    assert [abs(r["shap_kwh"]) for r in named] == sorted((abs(r["shap_kwh"]) for r in named), reverse=True)
    assert all(r["feature"] != "other" for r in rows[:-1])
    for r in rows:
        assert set(r) == {"feature", "label", "value", "typical", "shap_kwh", "direction"}
        assert r["direction"] == ("up" if r["shap_kwh"] > 0 else "down")
        assert isinstance(r["value"], str) and isinstance(r["typical"], str) and r["label"]
    assert result["summary_en"] and result["method"]


def test_artifact_shapes_and_metrics(demo, artifacts):
    n = len(demo)
    for arr in (artifacts.expected_kwh, artifacts.residual, artifacts.z, artifacts.is_waste):
        assert len(arr) == n
    assert artifacts.is_waste.dtype == bool
    assert np.allclose(artifacts.residual, demo["kwh"].to_numpy() - artifacts.expected_kwh)
    assert (artifacts.expected_kwh >= 0).all()
    m = artifacts.metrics
    assert METRIC_KEYS <= set(m)
    assert m["n_train"] + m["n_test"] == n
    assert m["z_threshold"] == 3.0 and m["isolation_forest"] is False
    assert m["interval_minutes"] == 15
    assert 0.5 < m["r2"] < 1.0
    assert 0 < m["mae_kwh"] < 20
    assert all(isinstance(f, str) for f in m["features"])
    # Nothing measured in the same interval may leak into the baseline's features.
    assert not {"kwh", "kvarh_lag", "kvarh_lead", "power_factor", "diesel_litres"} & set(m["features"])


def test_windows_are_ordered_disjoint_and_match_mask(demo, artifacts):
    _check_windows(demo, artifacts)


def test_demo_window_volume_is_believable(demo, artifacts):
    assert 20 <= len(artifacts.windows) <= 300
    share = sum(w["excess_kwh"] for w in artifacts.windows) / float(demo["kwh"].sum())
    assert 0.005 <= share <= 0.08


def test_expected_is_out_of_fold_not_memorised(demo, artifacts):
    # An in-sample fit of this model reaches R2 well above 0.9; out-of-fold must stay near the holdout score.
    assert artifacts.metrics["r2_oof"] < artifacts.metrics["r2"] + 0.1


def test_explain_waterfall_adds_up(demo, artifacts):
    by_excess = sorted(artifacts.windows, key=lambda w: -w["excess_kwh"])
    ids = {w["window_id"] for w in by_excess[:5]} | {0, len(artifacts.windows) - 1, len(artifacts.windows) // 2}
    for wid in sorted(ids):
        result = ml.explain_window(demo, artifacts, wid)
        _check_explain(result)
        assert result["window"] == artifacts.windows[wid]
        assert result["actual_kwh"] == artifacts.windows[wid]["actual_kwh"]


def test_explain_covers_most_of_the_excess(demo, artifacts):
    coverage = []
    for w in artifacts.windows:
        result = ml.explain_window(demo, artifacts, w["window_id"])
        coverage.append((result["modelled_kwh"] - result["base_kwh"]) / result["excess_kwh"])
    assert np.median(coverage) > 0.6


def test_explain_is_fast(demo, artifacts):
    ml.explain_window(demo, artifacts, 0)
    t0 = time.perf_counter()
    for w in artifacts.windows[:20]:
        ml.explain_window(demo, artifacts, w["window_id"])
    assert (time.perf_counter() - t0) / 20 < 0.5


def test_explain_unknown_window_raises_key_error(demo, artifacts):
    with pytest.raises(KeyError):
        ml.explain_window(demo, artifacts, len(artifacts.windows))
    with pytest.raises(KeyError):
        ml.explain_window(demo, artifacts, -1)


def test_treeshap_matches_shap_library(demo, artifacts):
    shap = pytest.importorskip("shap")
    import xgboost as xgb

    state = artifacts.state
    rows = demo.loc[_window_mask(demo, artifacts.windows[0])]
    cond = ml._condition_features(rows, state["encoders"])[state["diag_features"]]
    booster = ml._booster(state)
    native = booster.predict(xgb.DMatrix(cond, feature_names=state["diag_features"]), pred_contribs=True)
    explainer = shap.TreeExplainer(booster)
    values = explainer.shap_values(cond)
    assert np.allclose(native[:, :-1], values, atol=1e-3)
    assert abs(float(np.ravel(explainer.expected_value)[0]) - float(native[0, -1])) < 1e-3


def test_save_load_round_trip(demo, artifacts, tmp_path):
    path = tmp_path / "artifacts.joblib"
    before = ml.explain_window(demo, artifacts, 3)
    ml.save_artifacts(artifacts, path)
    t0 = time.perf_counter()
    loaded = ml.load_artifacts(path)
    assert time.perf_counter() - t0 < 1.0
    assert loaded.windows == artifacts.windows
    assert loaded.metrics == artifacts.metrics
    for name in ("expected_kwh", "residual", "z", "is_waste"):
        assert np.array_equal(getattr(loaded, name), getattr(artifacts, name))
    assert "_booster" not in loaded.state
    assert ml.explain_window(demo, loaded, 3) == before


def test_analyze_is_deterministic(demo, artifacts):
    again = ml.analyze(demo)
    assert again.windows == artifacts.windows
    assert np.array_equal(again.expected_kwh, artifacts.expected_kwh)
    assert ml.explain_window(demo, again, 0) == ml.explain_window(demo, artifacts, 0)


def test_load_or_train_demo_trains_then_loads(demo, artifacts, tmp_path, monkeypatch):
    path = tmp_path / "models" / "demo.joblib"
    monkeypatch.setattr(config, "DEMO_ARTIFACTS_PATH", path)
    trained = ml.load_or_train_demo()
    assert path.exists()
    t0 = time.perf_counter()
    loaded = ml.load_or_train_demo()
    assert time.perf_counter() - t0 < 1.0
    assert loaded.windows == trained.windows == artifacts.windows
    _check_explain(ml.explain_window(demo, loaded, 0))


def _quiet_block(demo, artifacts, hour, weekday_only=True, min_level=None, max_level=None, steps=12):
    """Start row of a 3-hour block with no waste nearby whose residual is closest to zero."""
    ts = demo["timestamp"]
    kwh = demo["kwh"].to_numpy()
    starts = np.flatnonzero((ts.dt.hour == hour) & (ts.dt.minute == 0) & ((ts.dt.dayofweek < 5) | (not weekday_only)))
    best, best_gap = None, None
    for s in starts:
        if s < 96 * 30 or s + steps + 8 > len(demo) or artifacts.is_waste[s - 8:s + steps + 8].any():
            continue
        level = kwh[s:s + steps].mean()
        if (min_level is not None and level < min_level) or (max_level is not None and level > max_level):
            continue
        gap = abs(artifacts.residual[s:s + steps].mean())
        if best_gap is None or gap < best_gap:
            best, best_gap = s, gap
    assert best is not None
    return best


def _covering_window(art, df, start_row, steps=12):
    """Window covering at least half of the block (intervals that started below expected may stay unflagged)."""
    rows = np.zeros(len(df), dtype=bool)
    rows[start_row:start_row + steps] = True
    for w in art.windows:
        if (_window_mask(df, w) & rows).sum() >= steps * 0.5:
            return w
    return None


def test_injected_production_spike_is_detected(demo, artifacts):
    working = artifacts.metrics["working_level_kwh"]
    start = _quiet_block(demo, artifacts, hour=13, min_level=0.8 * working)
    assert _covering_window(artifacts, demo, start) is None
    spiked = demo.copy()
    spiked.loc[spiked.index[start:start + 12], "kwh"] *= 2.5
    art = ml.analyze(spiked)
    window = _covering_window(art, spiked, start)
    assert window is not None, "a +150% three-hour spike on a working afternoon was not flagged"
    assert window["excess_kwh"] > 0.4 * 1.5 * float(demo["kwh"].to_numpy()[start:start + 12].sum())
    _check_windows(spiked, art)
    _check_explain(ml.explain_window(spiked, art, window["window_id"]))


def test_injected_idle_night_load_is_detected(demo, artifacts):
    working = artifacts.metrics["working_level_kwh"]
    start = _quiet_block(demo, artifacts, hour=1, max_level=0.15 * working)
    spiked = demo.copy()
    rows = spiked.index[start:start + 12]
    spiked.loc[rows, "kwh"] += 0.4 * working
    spiked.loc[rows, "kvarh_lag"] += 0.3 * working
    kvah = np.sqrt(spiked.loc[rows, "kwh"] ** 2 + spiked.loc[rows, "kvarh_lag"] ** 2)
    spiked.loc[rows, "power_factor"] = spiked.loc[rows, "kwh"] / kvah
    art = ml.analyze(spiked)
    window = _covering_window(art, spiked, start)
    assert window is not None, "equipment left running for three hours at night was not flagged"
    assert "idle" in window["headline"]
    result = ml.explain_window(spiked, art, window["window_id"])
    _check_explain(result)
    assert result["modelled_kwh"] > result["base_kwh"]


def _hourly(df):
    hourly = df.set_index("timestamp").resample("60min").agg({
        "kwh": "sum", "kvarh_lag": "sum", "kvarh_lead": "sum", "diesel_litres": "sum",
        "tonnes_produced": "sum", "shift": "first", "load_type": "first",
    }).reset_index()
    kvah = np.sqrt(hourly["kwh"] ** 2 + hourly["kvarh_lag"] ** 2)
    hourly["power_factor"] = np.where(kvah > 0, hourly["kwh"] / kvah, 1.0)
    return hourly[config.CANONICAL_COLUMNS]


def test_hourly_data_runs_end_to_end(demo):
    hourly = _hourly(demo)
    # pandas carries the 15-minute attr through the resample; the interval must come from the timestamps.
    hourly.attrs["interval_minutes"] = 15
    art = ml.analyze(hourly)
    assert art.metrics["interval_minutes"] == 60
    assert len(art.expected_kwh) == len(hourly) == 8760
    assert len(art.windows) > 5
    _check_windows(hourly, art)
    assert all(w["duration_hours"] >= 1.0 for w in art.windows)
    for w in art.windows[:3]:
        _check_explain(ml.explain_window(hourly, art, w["window_id"]))


def _template_frame():
    raw = pd.read_csv(config.DATA_DIR / "carbontrace_template.csv")
    frame = raw.rename(columns={"kvarh": "kvarh_lag"})
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    frame["kvarh_lead"] = 0.0
    return frame[config.CANONICAL_COLUMNS]


def test_short_template_upload(demo):
    frame = _template_frame()
    art = ml.analyze(frame)
    assert len(art.expected_kwh) == len(frame)
    assert np.isfinite(art.expected_kwh).all() and np.isfinite(art.z).all()
    assert art.metrics["interval_minutes"] == 15
    _check_windows(frame, art)
    for w in art.windows[:3]:
        _check_explain(ml.explain_window(frame, art, w["window_id"]))


def test_very_short_upload_drops_unavailable_lags():
    frame = _template_frame()
    three_days = frame.iloc[:96 * 3].reset_index(drop=True)
    art = ml.analyze(three_days)
    assert "kwh_same_time_7d_ago" in art.metrics["dropped_features"]
    assert "kwh_same_time_7d_ago" not in art.metrics["features"]
    assert "hour" in art.metrics["features"]
    assert len(art.expected_kwh) == len(three_days)
    _check_windows(three_days, art)

    one_day = frame.iloc[:96].reset_index(drop=True)
    art = ml.analyze(one_day)
    assert not set(ml.LAG_FEATURES) & set(art.metrics["features"])
    assert np.isfinite(art.expected_kwh).all()

    with pytest.raises(ValueError):
        ml.analyze(frame.iloc[:10])


def test_row_order_and_gaps_do_not_break_alignment():
    frame = _template_frame()
    frame = frame.drop(index=range(300, 340)).reset_index(drop=True)
    reference = ml.analyze(frame)
    shuffled = frame.sample(frac=1.0, random_state=7).reset_index(drop=True)
    art = ml.analyze(shuffled)
    assert art.windows == reference.windows
    order = np.argsort(shuffled["timestamp"].to_numpy(), kind="stable")
    assert np.allclose(art.expected_kwh[order], reference.expected_kwh)
    assert np.array_equal(art.is_waste[order], reference.is_waste)
    for w in art.windows[:2]:
        assert ml.explain_window(shuffled, art, w["window_id"]) == ml.explain_window(frame, reference, w["window_id"])


def test_isolation_forest_and_threshold_options(demo, artifacts):
    forest = ml.analyze(demo, use_isolation_forest=True)
    assert forest.metrics["isolation_forest"] is True
    _check_windows(demo, forest)
    # The forest only ever adds borderline intervals to the z-score flags.
    assert forest.is_waste.sum() >= artifacts.is_waste.sum()
    assert np.array_equal(forest.expected_kwh, artifacts.expected_kwh)

    strict = ml.analyze(demo, z_threshold=4.0)
    assert strict.metrics["z_threshold"] == 4.0
    assert 0 < len(strict.windows) < len(artifacts.windows)
    _check_windows(demo, strict)
