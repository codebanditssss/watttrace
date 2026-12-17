"""Train the demo models and write config.DEMO_ARTIFACTS_PATH.

Run from backend/:  .venv/bin/python -m app.pretrain
"""
import statistics
import time

from . import config, ml
from .demo_data import load_demo_frame


def main() -> None:
    df = load_demo_frame()

    t0 = time.perf_counter()
    artifacts = ml.analyze(df)
    train_seconds = time.perf_counter() - t0
    ml.save_artifacts(artifacts, config.DEMO_ARTIFACTS_PATH)

    t0 = time.perf_counter()
    loaded = ml.load_artifacts(config.DEMO_ARTIFACTS_PATH)
    load_seconds = time.perf_counter() - t0

    latencies = []
    for window in loaded.windows:
        t0 = time.perf_counter()
        ml.explain_window(df, loaded, window["window_id"])
        latencies.append(time.perf_counter() - t0)

    m = loaded.metrics
    size_kb = config.DEMO_ARTIFACTS_PATH.stat().st_size / 1024.0
    print("wrote {} ({:.0f} KB)".format(config.DEMO_ARTIFACTS_PATH, size_kb))
    print("train {:.2f} s | load {:.3f} s | explain first call {:.1f} ms, median {:.1f} ms, max {:.1f} ms".format(
        train_seconds, load_seconds,
        1000 * latencies[0] if latencies else 0.0,
        1000 * statistics.median(latencies) if latencies else 0.0,
        1000 * max(latencies) if latencies else 0.0))
    print("holdout (last 20%): R2 {r2:.3f} | MAE {mae_kwh:.2f} kWh | MAPE {mape_pct:.1f}% (intervals >= {mape_min_kwh:.1f} kWh) | "
          "n_train {n_train} | n_test {n_test}".format(**m))
    print("out-of-fold over all rows: R2 {r2_oof:.3f} | MAE {mae_kwh_oof:.2f} kWh | folds {n_folds}".format(**m))
    print("z scales by expected-load band: {}".format(m["z_scales"]))
    print("windows {} | waste hours {:.1f} | flagged excess {:,.0f} kWh = {:.2f}% of {:,.0f} kWh".format(
        m["n_windows"], float(loaded.is_waste.sum()) * m["interval_minutes"] / 60.0,
        m["flagged_excess_kwh"], m["flagged_excess_pct_of_kwh"], float(df["kwh"].sum())))
    print("diagnostic model R2 on the residual (in-sample): {:.3f}".format(m["diagnostic_r2"]))

    print("\nTop 5 windows by excess kWh:")
    for window in sorted(loaded.windows, key=lambda w: -w["excess_kwh"])[:5]:
        explained = ml.explain_window(df, loaded, window["window_id"])
        print("  #{window_id} {start} -> {end} | {headline} | actual {actual_kwh} expected {expected_kwh} "
              "excess {excess_kwh} kWh | peak z {peak_z}".format(**window))
        print("     waterfall {} -> {} kWh (actual {})".format(
            explained["base_kwh"], explained["modelled_kwh"], explained["actual_kwh"]))
        for c in explained["contributions"][:4]:
            print("     {:+9.1f} kWh  {} [{} | typical {}]".format(c["shap_kwh"], c["label"], c["value"], c["typical"]))


if __name__ == "__main__":
    main()
