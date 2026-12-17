"""Parse and validate an uploaded interval CSV into the canonical frame (CONTRACT section 3)."""
import io
import warnings as py_warnings
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from . import config, demo_data

MIN_DAYS = 7
MAX_BYTES = 30 * 1024 * 1024
MAX_GAP_SHARE = 0.10
MIN_WORKING_SHARE = 0.20   # below this share of producing time slots, production is treated as logged in lumps
ALLOWED_INTERVALS = (15, 60)

_ALIASES = {
    "kvarh": "kvarh_lag",
    "kvarh_lagging": "kvarh_lag",
    "kvarh_leading": "kvarh_lead",
    "pf": "power_factor",
    "datetime": "timestamp",
    "date_time": "timestamp",
    "tonnes": "tonnes_produced",
    "production_tonnes": "tonnes_produced",
    "diesel": "diesel_litres",
    "diesel_liters": "diesel_litres",
}
_LOAD_TYPE_ALIASES = {
    "light": "Light", "light_load": "Light", "low": "Light", "idle": "Light",
    "medium": "Medium", "medium_load": "Medium", "med": "Medium",
    "maximum": "Maximum", "maximum_load": "Maximum", "max": "Maximum", "high": "Maximum",
}


class IngestError(ValueError):
    """A CSV that cannot be used. `errors` lists every problem found, in plain language."""

    def __init__(self, message: str, errors: Optional[List[str]] = None):
        super().__init__(message)
        self.message = message
        self.errors = list(errors) if errors else [message]


def _rows(mask: pd.Series, limit: int = 5) -> str:
    """CSV line numbers (header is line 1) of the first few flagged rows."""
    lines = [str(int(i) + 2) for i in mask[mask].index[:limit]]
    extra = int(mask.sum()) - len(lines)
    return ", ".join(lines) + (" and %d more" % extra if extra > 0 else "")


def _is_regular(parsed: pd.Series) -> bool:
    ts = parsed.dropna().drop_duplicates().sort_values()
    if len(ts) < 3:
        return True
    minutes = ts.diff().dropna().dt.total_seconds() / 60.0
    step = minutes.mode().iloc[0]
    return step in ALLOWED_INTERVALS and bool((minutes % step == 0).all())


def _parse_timestamps(raw: pd.Series) -> pd.Series:
    """Try ISO/month-first, then day-first; prefer the first reading that is complete and regular."""
    text = raw.astype(str).str.strip()
    best = None
    best_bad = None
    for kwargs in ({}, {"dayfirst": True}, {"format": "mixed"}, {"format": "mixed", "dayfirst": True}):
        try:
            with py_warnings.catch_warnings():
                py_warnings.simplefilter("ignore")
                parsed = pd.to_datetime(text, errors="coerce", **kwargs)
        except (ValueError, TypeError):
            continue
        if not pd.api.types.is_datetime64_any_dtype(parsed):
            continue
        if getattr(parsed.dt, "tz", None) is not None:
            parsed = parsed.dt.tz_localize(None)
        try:
            parsed = parsed.astype("datetime64[ns]")
        except (ValueError, OverflowError):
            continue
        bad = int(parsed.isna().sum())
        if bad == 0 and _is_regular(parsed):
            return parsed
        if best is None or bad < best_bad:
            best, best_bad = parsed, bad
    if best is None:
        return pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    return best


def derive_load_type(timestamps: pd.Series, kwh: pd.Series, tonnes: pd.Series) -> pd.Series:
    """Load type inferred from the typical schedule, never from an interval's own reading.

    Each interval takes the label of its time slot (weekday or weekend, time of day). A slot's level is
    the median kWh of all intervals in that slot across the upload; slots that normally produce nothing
    are Light, and the producing slots are split into Light / Medium / Maximum by terciles of that
    level. Labelling an interval from its own kWh would hand the actual reading to the expected-load
    model through this column and hide real spikes.
    """
    weekend = (timestamps.dt.dayofweek >= 5).rename("weekend")
    time_of_day = (timestamps.dt.hour * 60 + timestamps.dt.minute).rename("time_of_day")
    slot = [weekend, time_of_day]
    typical_kwh = kwh.groupby(slot).transform("median")
    working = tonnes.groupby(slot).transform("median") > 0
    if working.mean() < MIN_WORKING_SHARE:
        # Production is logged in lumps (for example once per shift or per day), so the tonnes column
        # cannot tell working slots from idle ones: rank every slot by its typical kWh instead.
        working = pd.Series(True, index=kwh.index)
    per_slot = pd.DataFrame({"weekend": weekend, "time_of_day": time_of_day, "kwh": typical_kwh})[working]
    levels = per_slot.drop_duplicates(["weekend", "time_of_day"])["kwh"]
    q1, q2 = levels.quantile([1 / 3.0, 2 / 3.0])
    result = pd.Series("Light", index=kwh.index, dtype=object)
    result[working & (typical_kwh > q1)] = "Medium"
    result[working & (typical_kwh > q2)] = "Maximum"
    return result


def _read_csv(content: bytes) -> pd.DataFrame:
    if not content or not content.strip():
        raise IngestError("The uploaded file is empty.")
    if len(content) > MAX_BYTES:
        raise IngestError("The file is larger than %d MB." % (MAX_BYTES // (1024 * 1024)))
    last_error = None
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=encoding, skip_blank_lines=True)
        except UnicodeDecodeError as exc:
            last_error = exc
        except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
            raise IngestError("The file could not be read as a CSV.", ["Could not read the file as a CSV: %s" % exc])
    raise IngestError("The file could not be read as a CSV.", ["Unsupported text encoding: %s" % last_error])


def parse_csv(content: bytes) -> Tuple[pd.DataFrame, List[str]]:
    """Return (canonical frame, warnings). Raises IngestError listing every blocking problem."""
    raw = _read_csv(content)
    raw.columns = [str(c).strip().lower().replace(" ", "_") for c in raw.columns]
    raw = raw.rename(columns=_ALIASES)
    raw = raw.loc[:, ~raw.columns.duplicated()]
    raw = raw.dropna(how="all").reset_index(drop=True)
    warnings: List[str] = []

    errors: List[str] = []
    for column in ("timestamp", "kwh", "tonnes_produced"):
        if column not in raw.columns:
            errors.append("Missing required column '%s'." % column)
    has_kvarh = "kvarh_lag" in raw.columns
    has_pf = "power_factor" in raw.columns
    if not has_kvarh and not has_pf:
        errors.append("Missing reactive data: include a 'kvarh' column or a 'power_factor' column (at least one).")
    if errors:
        raise IngestError(
            "The CSV does not match the CarbonTrace template.",
            errors + ["Expected columns: %s." % ", ".join(config.UPLOAD_TEMPLATE_COLUMNS)],
        )
    if len(raw) == 0:
        raise IngestError("The CSV has a header but no data rows.")

    # --- value checks: collect everything before rejecting ---
    ts = _parse_timestamps(raw["timestamp"])
    bad_ts = ts.isna()
    if bad_ts.any():
        errors.append(
            "%d timestamp(s) could not be parsed (CSV line %s). Use a format like 2025-04-01 00:15."
            % (int(bad_ts.sum()), _rows(bad_ts)))

    numeric = {}
    for column in ("kwh", "kvarh_lag", "kvarh_lead", "power_factor", "diesel_litres", "tonnes_produced"):
        if column not in raw.columns:
            continue
        values = pd.to_numeric(raw[column], errors="coerce")
        blank = raw[column].isna() | (raw[column].astype(str).str.strip() == "")
        not_number = values.isna() & ~blank
        label = "kvarh" if column == "kvarh_lag" else column
        if not_number.any():
            errors.append("Column '%s' has %d non-numeric value(s) (CSV line %s)."
                          % (label, int(not_number.sum()), _rows(not_number)))
        negative = values < 0
        if negative.any():
            errors.append("Column '%s' has %d negative value(s) (CSV line %s); readings must be zero or more."
                          % (label, int(negative.sum()), _rows(negative)))
        numeric[column] = values

    kwh = numeric["kwh"]
    if kwh.isna().any() and not any("'kwh' has" in e and "non-numeric" in e for e in errors):
        errors.append("Column 'kwh' has %d blank value(s) (CSV line %s)." % (int(kwh.isna().sum()), _rows(kwh.isna())))

    pf = numeric.get("power_factor")
    if pf is not None:
        if pf.notna().any() and float(pf.max()) > 1.0 and float(pf.max()) <= 100.0 and float(pf.dropna().median()) > 1.0:
            pf = pf / 100.0
            warnings.append("power_factor looked like a percentage and was divided by 100.")
        too_high = pf > 1.0
        if too_high.any():
            errors.append("Column 'power_factor' has %d value(s) above 1 (CSV line %s); it must be between 0 and 1."
                          % (int(too_high.sum()), _rows(too_high)))

    kvarh = numeric.get("kvarh_lag")
    if kvarh is None:
        unusable = pf.isna() | ((pf <= 0) & (kwh > 0))
        if unusable.any():
            errors.append("Column 'power_factor' is blank or zero in %d row(s) with no 'kvarh' to fall back on (CSV line %s)."
                          % (int(unusable.sum()), _rows(unusable)))
    elif kvarh.isna().any():
        fillable = pf is not None and bool((pf[kvarh.isna()] > 0).all())
        if not fillable:
            errors.append("Column 'kvarh' is blank in %d row(s) and cannot be derived from power_factor (CSV line %s)."
                          % (int(kvarh.isna().sum()), _rows(kvarh.isna())))

    if errors:
        raise IngestError("The CSV has values that cannot be used.", errors)

    # --- build the frame ---
    frame = pd.DataFrame({"timestamp": ts, "kwh": kwh.astype(float)})
    if kvarh is None:
        safe_pf = pf.clip(lower=1e-6, upper=1.0)
        frame["kvarh_lag"] = np.where(kwh > 0, kwh * np.tan(np.arccos(safe_pf)), 0.0)
    else:
        derived = None
        if kvarh.isna().any():
            derived = kwh * np.tan(np.arccos(pf.clip(lower=1e-6, upper=1.0)))
            warnings.append("%d blank kvarh value(s) were derived from power_factor." % int(kvarh.isna().sum()))
        frame["kvarh_lag"] = kvarh.where(kvarh.notna(), derived).astype(float)
    lead = numeric.get("kvarh_lead")
    frame["kvarh_lead"] = lead.fillna(0.0).astype(float) if lead is not None else 0.0

    diesel = numeric.get("diesel_litres")
    if diesel is None:
        frame["diesel_litres"] = 0.0
        warnings.append("No diesel_litres column: DG diesel was taken as 0, so Scope 1 will be zero.")
    else:
        frame["diesel_litres"] = diesel.fillna(0.0).astype(float)
    tonnes = numeric["tonnes_produced"]
    if tonnes.isna().any():
        warnings.append("%d blank tonnes_produced value(s) were taken as 0." % int(tonnes.isna().sum()))
    frame["tonnes_produced"] = tonnes.fillna(0.0).astype(float)

    for column in ("shift", "load_type"):
        if column in raw.columns:
            text = raw[column].astype(object).where(raw[column].notna(), None)
            frame[column] = text.map(lambda v: str(v).strip() if v is not None and str(v).strip() else None)
        else:
            frame[column] = None

    duplicates = int(frame["timestamp"].duplicated().sum())
    if duplicates:
        frame = frame.drop_duplicates("timestamp", keep="first")
        warnings.append("%d duplicate timestamp(s) were dropped (the first reading was kept)." % duplicates)
    frame = frame.sort_values("timestamp").reset_index(drop=True)

    # --- interval grid ---
    if len(frame) < 2:
        raise IngestError("The CSV needs at least %d days of interval readings; only one row was found." % MIN_DAYS)
    minutes = frame["timestamp"].diff().dropna().dt.total_seconds() / 60.0
    step = float(minutes.mode().iloc[0])
    if step not in ALLOWED_INTERVALS:
        raise IngestError(
            "Readings must be at a regular 15-minute or 60-minute interval.",
            ["The most common gap between rows is %g minutes; CarbonTrace needs 15-minute or hourly readings." % step])
    interval = int(step)
    off_grid = (minutes % interval) != 0
    if off_grid.any():
        examples = frame["timestamp"][off_grid[off_grid].index[:3]].dt.strftime("%Y-%m-%d %H:%M").tolist()
        raise IngestError(
            "Timestamps are not on a regular %d-minute grid." % interval,
            ["%d row(s) are off the %d-minute grid, for example %s." % (int(off_grid.sum()), interval, ", ".join(examples))])

    full_index = pd.date_range(frame["timestamp"].iloc[0], frame["timestamp"].iloc[-1], freq="%dmin" % interval)
    missing = len(full_index) - len(frame)
    if missing > 0:
        if missing / float(len(full_index)) > MAX_GAP_SHARE:
            raise IngestError(
                "Too many missing readings.",
                ["%d of %d expected intervals are missing (more than %d%%). Export a complete meter log and try again."
                 % (missing, len(full_index), int(MAX_GAP_SHARE * 100))])
        frame = frame.set_index("timestamp").reindex(full_index)
        frame.index.name = "timestamp"
        for column in ("kwh", "kvarh_lag", "kvarh_lead"):
            frame[column] = frame[column].interpolate(method="linear", limit_direction="both")
        for column in ("diesel_litres", "tonnes_produced"):
            frame[column] = frame[column].fillna(0.0)
        frame = frame.reset_index()
        warnings.append(
            "%d missing interval(s) were filled: kWh and kVArh by linear interpolation, diesel and production as 0."
            % missing)

    days = len(frame) * interval / 1440.0
    if days < MIN_DAYS:
        raise IngestError(
            "Not enough data to learn a baseline.",
            ["The file covers %.1f day(s); at least %d days of readings are needed." % (days, MIN_DAYS)])
    if float(frame["kwh"].sum()) <= 0:
        raise IngestError("The file has no energy use.", ["Total kwh is zero."])
    if float(frame["tonnes_produced"].sum()) <= 0:
        raise IngestError(
            "The file has no production.",
            ["Total tonnes_produced is zero, so per-tonne figures cannot be computed. Fill in the production column."])

    # --- derived columns ---
    kva = np.sqrt(frame["kwh"] ** 2 + frame["kvarh_lag"] ** 2)
    computed_pf = np.where(kva > 0, frame["kwh"] / kva, 1.0)
    if has_kvarh and has_pf and missing == 0 and duplicates == 0:
        supplied = pf.to_numpy(dtype=float)
        if len(supplied) == len(computed_pf):
            both = ~np.isnan(supplied) & (frame["kwh"].to_numpy() > 0)
            if both.any() and float(np.mean(np.abs(supplied[both] - computed_pf[both]))) > 0.02:
                warnings.append("power_factor differs from the value implied by kwh and kvarh; the kvarh-based value was used.")
    frame["power_factor"] = np.round(computed_pf, 4)

    hours = frame["timestamp"].dt.hour
    derived_shift = hours.map(demo_data.shift_for_hour)
    if frame["shift"].isna().all():
        if "shift" not in raw.columns:
            warnings.append("No shift column: shifts were derived from the hour (A 06-14, B 14-22, C 22-06).")
        frame["shift"] = derived_shift
    else:
        frame["shift"] = frame["shift"].where(frame["shift"].notna(), derived_shift)

    derived_load = derive_load_type(frame["timestamp"], frame["kwh"], frame["tonnes_produced"])
    if frame["load_type"].isna().all():
        warnings.append(
            "No load_type column: load type (Light/Medium/Maximum) was inferred from the typical schedule, "
            "using the median kWh of each weekday/weekend time slot rather than each interval's own reading.")
        frame["load_type"] = derived_load
    else:
        normalised = frame["load_type"].map(
            lambda v: _LOAD_TYPE_ALIASES.get(str(v).lower().replace(" ", "_")) if v is not None else None)
        unknown = frame["load_type"].notna() & normalised.isna()
        if unknown.any():
            values = sorted(set(frame["load_type"][unknown].astype(str)))[:5]
            raise IngestError(
                "The load_type column has values that are not recognised.",
                ["load_type must be Light, Medium or Maximum; found %s." % ", ".join(repr(v) for v in values)])
        frame["load_type"] = normalised.where(normalised.notna(), derived_load)

    frame["shift"] = frame["shift"].astype(str)
    frame["load_type"] = frame["load_type"].astype(str)
    frame = frame[config.CANONICAL_COLUMNS].reset_index(drop=True)
    frame.attrs["interval_minutes"] = interval
    return frame, warnings


def load_demo() -> Tuple[pd.DataFrame, List[str]]:
    """The one-click demo preset as a canonical frame."""
    frame = demo_data.load_demo_frame()
    frame.attrs["interval_minutes"] = 15
    return frame, []
