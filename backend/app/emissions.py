"""Scope 1 / Scope 2 baseline maths shared by the upload, simulator and passport paths."""
from typing import Dict

import numpy as np
import pandas as pd

from . import config


def period_info(df: pd.DataFrame, interval_minutes: int) -> dict:
    days = len(df) * interval_minutes / 1440.0
    return {
        "start": iso(df["timestamp"].iloc[0]),
        "end": iso(df["timestamp"].iloc[-1]),
        "days": round(days, 2),
        "months": round(days / config.DAYS_PER_MONTH, 3),
    }


def iso(value) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%dT%H:%M:%S")


def emission_metrics(*, grid_kwh: float, diesel_litres: float, tonnes: float, months: float,
                     value_added_lakh_per_month: float, grid_ef: float) -> Dict[str, float]:
    """Unrounded monthly and per-tonne figures from period totals."""
    if tonnes <= 0:
        raise ValueError("Total production is zero, so per-tonne figures cannot be computed")
    if value_added_lakh_per_month <= 0:
        raise ValueError("value_added_lakh_per_month must be greater than 0")
    if months <= 0:
        raise ValueError("The data covers no time")
    scope1 = diesel_litres * config.DIESEL_EF_KGCO2_PER_L / 1000.0
    scope2 = grid_kwh / 1000.0 * grid_ef
    monthly_total = (scope1 + scope2) / months
    return {
        "monthly_scope1_tco2": scope1 / months,
        "monthly_scope2_tco2": scope2 / months,
        "monthly_tco2": monthly_total,
        "scope1_tco2_per_tonne": scope1 / tonnes,
        "scope2_tco2_per_tonne": scope2 / tonnes,
        "tco2_per_tonne": (scope1 + scope2) / tonnes,
        "kwh_per_tonne": (grid_kwh + diesel_litres * config.DG_KWH_PER_LITRE) / tonnes,
        "kgco2_per_lakh_va": monthly_total * 1000.0 / value_added_lakh_per_month,
    }


def compute_baseline(df: pd.DataFrame, *, interval_minutes: int, value_added_lakh_per_month: float,
                     grid_ef: float = config.GRID_EF_TCO2_PER_MWH) -> dict:
    kwh = df["kwh"].to_numpy(dtype=float)
    kvarh = df["kvarh_lag"].to_numpy(dtype=float)
    total_kwh = float(kwh.sum())
    total_kvah = float(np.sqrt(kwh * kwh + kvarh * kvarh).sum())
    total_tonnes = float(df["tonnes_produced"].sum())
    total_diesel = float(df["diesel_litres"].sum())
    months = len(df) * interval_minutes / 1440.0 / config.DAYS_PER_MONTH
    m = emission_metrics(grid_kwh=total_kwh, diesel_litres=total_diesel, tonnes=total_tonnes, months=months,
                         value_added_lakh_per_month=value_added_lakh_per_month, grid_ef=grid_ef)
    return {
        "total_kwh": round(total_kwh, 1),
        "total_tonnes": round(total_tonnes, 3),
        "total_diesel_litres": round(total_diesel, 1),
        "monthly": {
            "kwh": round(total_kwh / months, 1),
            "tonnes": round(total_tonnes / months, 3),
            "diesel_litres": round(total_diesel / months, 1),
            "scope1_tco2": round(m["monthly_scope1_tco2"], 4),
            "scope2_tco2": round(m["monthly_scope2_tco2"], 4),
            "total_tco2": round(m["monthly_tco2"], 4),
        },
        "kwh_per_tonne": round(m["kwh_per_tonne"], 4),
        "scope1_tco2_per_tonne": round(m["scope1_tco2_per_tonne"], 4),
        "scope2_tco2_per_tonne": round(m["scope2_tco2_per_tonne"], 4),
        "tco2_per_tonne": round(m["tco2_per_tonne"], 4),
        "kgco2_per_lakh_va": round(m["kgco2_per_lakh_va"], 2),
        "avg_power_factor": round(total_kwh / total_kvah, 4) if total_kvah > 0 else 1.0,
    }
