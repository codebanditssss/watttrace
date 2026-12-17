"""Demo preset: UCI id 851 load profile plus labelled synthetic diesel and production samples.

Owned by the lead. `load_demo_frame()` returns the canonical interval frame every module works on.
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from . import config

SEED = 851
# Tonnes per 15-minute interval by load type (about 650 kWh/t at typical load).
TONNES_PER_INTERVAL = {"Light": 0.0, "Medium": 0.058, "Maximum": 0.091}
DG_LITRES_PER_INTERVAL = 7.0


def shift_for_hour(hour: int) -> str:
    if 6 <= hour < 14:
        return "A"
    if 14 <= hour < 22:
        return "B"
    return "C"


def load_uci_raw() -> pd.DataFrame:
    raw = pd.read_csv(config.UCI_RAW_CSV)
    raw.columns = [c.strip() for c in raw.columns]
    return raw


def build_demo_frame(seed: int = SEED) -> pd.DataFrame:
    raw = load_uci_raw()
    ts = pd.to_datetime(raw["date"], format="%d/%m/%Y %H:%M")
    # The source labels each day's last reading (interval ending at midnight) with that same day.
    midnight = (ts.dt.hour == 0) & (ts.dt.minute == 0)
    ts = ts.where(~midnight, ts + pd.Timedelta(days=1))
    # Canonical timestamps mark the interval start.
    ts = ts - pd.Timedelta(minutes=15)

    df = pd.DataFrame({
        "timestamp": ts,
        "kwh": raw["Usage_kWh"].astype(float),
        "kvarh_lag": raw["Lagging_Current_Reactive.Power_kVarh"].astype(float),
        "kvarh_lead": raw["Leading_Current_Reactive_Power_kVarh"].astype(float),
        "load_type": raw["Load_Type"].str.replace("_Load", "", regex=False),
    }).sort_values("timestamp").reset_index(drop=True)

    kva = np.sqrt(df["kwh"] ** 2 + df["kvarh_lag"] ** 2)
    df["power_factor"] = np.where(kva > 0, df["kwh"] / kva, 1.0).round(4)

    rng = np.random.default_rng(seed)
    day = df["timestamp"].dt.normalize()
    days = pd.Index(day.unique())

    # Synthetic production sheet: output follows the scheduled load type, with day-to-day variation.
    day_factor = pd.Series(rng.lognormal(mean=0.0, sigma=0.08, size=len(days)), index=days)
    rate = df["load_type"].map(TONNES_PER_INTERVAL).astype(float)
    noise = 1.0 + rng.normal(0.0, 0.03, size=len(df))
    df["tonnes_produced"] = (rate * day.map(day_factor).to_numpy() * noise).clip(lower=0).round(4)

    # Synthetic DG log: grid outages on some working days, DG covers 1-4 hours.
    diesel = np.zeros(len(df))
    hour_of_day = df["timestamp"].dt.hour.to_numpy()
    minute_of_day = hour_of_day * 60 + df["timestamp"].dt.minute.to_numpy()
    day_values = day.to_numpy()
    for d in days:
        weekend = d.dayofweek >= 5
        if rng.random() >= (0.10 if weekend else 0.55):
            continue
        start = int(rng.integers(9, 19)) * 60
        duration = int(rng.integers(4, 17)) * 15
        mask = (day_values == d.to_datetime64()) & (minute_of_day >= start) & (minute_of_day < start + duration)
        diesel[mask] = DG_LITRES_PER_INTERVAL * (1.0 + rng.normal(0.0, 0.08, size=int(mask.sum())))
    df["diesel_litres"] = np.round(np.clip(diesel, 0, None), 3)

    df["shift"] = [shift_for_hour(h) for h in hour_of_day]
    df = df[config.CANONICAL_COLUMNS]
    df.attrs["interval_minutes"] = 15
    return df


@lru_cache(maxsize=1)
def _cached_demo_frame() -> pd.DataFrame:
    return build_demo_frame()


def load_demo_frame() -> pd.DataFrame:
    """Canonical demo frame (copy; safe to mutate)."""
    df = _cached_demo_frame().copy()
    df.attrs["interval_minutes"] = 15
    return df


def write_sample_files() -> dict:
    """Write the labelled sample diesel log, production sheet and upload template into data/."""
    df = load_demo_frame()
    day = df["timestamp"].dt.strftime("%Y-%m-%d")

    dg = df[df["diesel_litres"] > 0]
    diesel_log = dg.groupby(dg["timestamp"].dt.strftime("%Y-%m-%d")).agg(
        dg_start=("timestamp", lambda s: s.min().strftime("%H:%M")),
        dg_hours=("timestamp", lambda s: round(len(s) * 0.25, 2)),
        diesel_litres=("diesel_litres", lambda s: round(float(s.sum()), 1)),
    ).reset_index().rename(columns={"timestamp": "date"})
    diesel_log.insert(0, "note", "SYNTHETIC SAMPLE")

    production = df.groupby([day.rename("date"), "shift"], sort=True)["tonnes_produced"].sum().round(3).reset_index()
    production.insert(0, "note", "SYNTHETIC SAMPLE")

    template = df.head(96 * 14).copy()
    template["timestamp"] = template["timestamp"].dt.strftime("%Y-%m-%d %H:%M")
    template = template.rename(columns={"kvarh_lag": "kvarh"})[config.UPLOAD_TEMPLATE_COLUMNS]

    paths = {
        "diesel_log": config.DATA_DIR / "sample_diesel_log.csv",
        "production_sheet": config.DATA_DIR / "sample_production_sheet.csv",
        "template": config.DATA_DIR / "carbontrace_template.csv",
    }
    diesel_log.to_csv(paths["diesel_log"], index=False)
    production.to_csv(paths["production_sheet"], index=False)
    template.to_csv(paths["template"], index=False)
    return {k: str(v) for k, v in paths.items()}


if __name__ == "__main__":
    frame = load_demo_frame()
    months = len(frame) * 15 / 60 / 24 / config.DAYS_PER_MONTH
    print(frame.head(3).to_string())
    print("rows", len(frame), "range", frame["timestamp"].min(), "->", frame["timestamp"].max())
    print("unique ts", frame["timestamp"].is_unique, "monotonic", frame["timestamp"].is_monotonic_increasing)
    print("kwh/month", round(frame["kwh"].sum() / months), "tonnes/month", round(frame["tonnes_produced"].sum() / months, 1),
          "diesel L/month", round(frame["diesel_litres"].sum() / months), "avg PF", round(frame["power_factor"].mean(), 3))
    print(frame.groupby("load_type")["kwh"].agg(["count", "mean"]).round(2).to_string())
    print(write_sample_files())
