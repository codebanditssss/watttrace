"""Emvera HTTP API (CONTRACT section 6)."""
import importlib
import json
import logging
import math
import uuid
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, List, Optional

import numpy as np
import pandas as pd
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config, copilot, db, demo_data, emissions, ingest, simulate, store
from . import tariff as tariff_mod
from .schemas import AnalyzeRequest, CopilotChatRequest, SimulateRequest

log = logging.getLogger("carbontrace")

DEMO_PRESET = "uci_demo"
DEMO_FILENAME = "Steel_industry_data.csv (UCI id 851)"
DEFAULT_Z_THRESHOLD = 3.0
DISCLAIMER = "Model attribution, not proven physical cause."
CSV_DATA_NOTES = [
    "All figures are computed from the uploaded interval CSV as supplied; the readings have not been independently verified.",
]
SAMPLE_FILES = {
    "diesel_log": "sample_diesel_log.csv",
    "production_sheet": "sample_production_sheet.csv",
    "tonnetrace_sample": "tonnetrace_sample_upload.csv",
}
TEMPLATE_FILE = "carbontrace_template.csv"
MAX_DERIVED_VALUES = 16


# --------------------------------------------------------------------------------------------
# Plumbing
# --------------------------------------------------------------------------------------------

def api_error(status: int, message: str, errors: Optional[List[str]] = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"message": message, "errors": list(errors) if errors else [message]})


def _module(name: str):
    """Modules owned by other workers (ml, fixcards, cbam, passport) are imported on first use."""
    return importlib.import_module("app." + name)


def _require(name: str):
    try:
        return _module(name)
    except Exception as exc:  # the module is missing or fails to import
        log.exception("Module app.%s is not available", name)
        raise api_error(503, "The server module 'app.%s' is not available." % name, ["%s: %s" % (type(exc).__name__, exc)])


def to_native(value: Any) -> Any:
    """Plain JSON types; numpy scalars unwrapped and NaN/inf replaced by null."""
    if isinstance(value, dict):
        return {str(k): to_native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_native(v) for v in value]
    if isinstance(value, np.ndarray):
        return to_native(value.tolist())
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return emissions.iso(value)
    return value


inr = tariff_mod.format_inr


def warm_up() -> None:
    config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    db.init_db()
    try:
        expected = [config.DATA_DIR / TEMPLATE_FILE] + [config.DATA_DIR / name for name in SAMPLE_FILES.values()]
        if not all(path.is_file() for path in expected):
            demo_data.write_sample_files()
        demo_data.load_demo_frame()
    except Exception:
        log.exception("Could not prepare the demo data")
    try:
        store.demo_artifacts = _module("ml").load_or_train_demo()
    except Exception:
        store.demo_artifacts = None
        log.exception("Demo model is not ready; the demo will train on first analysis")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    warm_up()
    yield


app = FastAPI(title="Emvera API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(RequestValidationError)
async def _validation_handler(_request: Request, exc: RequestValidationError):
    errors = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path"))
        errors.append(("%s: %s" % (where, err.get("msg"))) if where else str(err.get("msg")))
    return JSONResponse(status_code=422, content={"detail": {"message": "The request is not valid.", "errors": errors}})


@app.exception_handler(StarletteHTTPException)
async def _http_handler(_request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if not (isinstance(detail, dict) and "message" in detail and "errors" in detail):
        detail = {"message": str(detail), "errors": [str(detail)]}
    return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=getattr(exc, "headers", None))


def _tariff(state: str, overrides: Optional[dict] = None) -> dict:
    try:
        return tariff_mod.get_tariff(state, overrides)
    except ValueError as exc:
        raise api_error(422, "The tariff selection is not valid.", str(exc).split("; "))


def _entry(upload_id: str) -> store.Entry:
    try:
        entry = store.get(upload_id)
    except store.UploadNotFound as exc:
        raise api_error(404, exc.reason)
    _restore_artifacts(entry)
    return entry


def _settings_match(a: Optional[dict], b: Optional[dict]) -> bool:
    if not a or not b:
        return False
    return (abs(float(a["z_threshold"]) - float(b["z_threshold"])) < 1e-9
            and bool(a["use_isolation_forest"]) == bool(b["use_isolation_forest"]))


def _artifact_settings(artifacts: Any) -> dict:
    metrics = getattr(artifacts, "metrics", None) or {}
    return {
        "z_threshold": float(metrics.get("z_threshold", DEFAULT_Z_THRESHOLD)),
        "use_isolation_forest": bool(metrics.get("isolation_forest", False)),
    }


def _restore_artifacts(entry: store.Entry) -> None:
    """After a restart, bring back the analysis of a previously analysed upload."""
    if entry.artifacts is not None or entry.restore_attempted:
        return
    with entry.lock:
        if entry.artifacts is not None or entry.restore_attempted:
            return
        entry.restore_attempted = True
        run = db.latest_analysis_run(entry.upload_id)
        if run is None:
            return
        settings = run["settings"]
        pretrained = store.demo_artifacts if entry.meta["source"] == store.SOURCE_DEMO else None
        if pretrained is not None and _settings_match(settings, _artifact_settings(pretrained)):
            entry.set_artifacts(pretrained, settings, trained_live=False)
            return
        path = store.artifacts_path_for(entry.upload_id)
        if not path.is_file():
            return
        try:
            artifacts = _module("ml").load_artifacts(path)
            if len(artifacts.expected_kwh) == len(entry.df):
                entry.set_artifacts(artifacts, settings, trained_live=True)
        except Exception:
            log.exception("Could not restore the saved analysis for upload %s", entry.upload_id)


# --------------------------------------------------------------------------------------------
# Response builders
# --------------------------------------------------------------------------------------------

def _grid_factor(value: float = config.GRID_EF_TCO2_PER_MWH) -> dict:
    if abs(value - config.GRID_EF_TCO2_PER_MWH) < 1e-9:
        return {"value": config.GRID_EF_TCO2_PER_MWH, "unit": "tCO2/MWh",
                "source": config.GRID_EF_SOURCE, "pill": config.GRID_EF_PILL}
    for option in config.GRID_EF_OPTIONS:
        if abs(value - option["value"]) < 1e-9:
            return {"value": option["value"], "unit": "tCO2/MWh",
                    "source": "CEA CO2 Baseline Database v22.0 (%s)" % option["label"], "pill": config.GRID_EF_PILL}
    return {"value": value, "unit": "tCO2/MWh", "source": "User-supplied grid emission factor", "pill": "User input"}


def _diesel_factor() -> dict:
    return {"value": config.DIESEL_EF_KGCO2_PER_L, "unit": "kg CO2/litre", "source": config.DIESEL_EF_SOURCE}


def _data_notes(meta: dict) -> List[str]:
    return list(config.DEMO_DATA_NOTES) if meta["source"] == store.SOURCE_DEMO else list(CSV_DATA_NOTES)


def _upload_response(entry: store.Entry) -> dict:
    meta = entry.meta
    return {
        "upload_id": meta["id"],
        "source": meta["source"],
        "filename": meta["filename"],
        "plant": meta["plant"],
        "rows": meta["rows"],
        "interval_minutes": meta["interval_minutes"],
        "period": meta["period"],
        "value_added_lakh_per_month": meta["value_added_lakh_per_month"],
        "grid_ef": _grid_factor(),
        "diesel_ef": _diesel_factor(),
        "baseline": meta["baseline"],
        "warnings": list(entry.warnings),
        "data_notes": _data_notes(meta),
    }


def _derived(entry: store.Entry, key: str, build):
    """Per-entry cache of values derived from the current analysis.

    Each value is stored with the artifacts it was built from, so a request that overlaps a
    re-analysis can never leave a value from the old analysis behind.
    """
    artifacts, cache = entry.artifacts, entry.derived
    hit = cache.get(key)
    if hit is not None and hit[0] is artifacts:
        return hit[1]
    value = build(artifacts)
    if len(cache) >= MAX_DERIVED_VALUES:
        cache.clear()
    cache[key] = (artifacts, value)
    return value


def _sim_context(entry: store.Entry) -> simulate.SimContext:
    return _derived(entry, "sim_context", lambda artifacts: simulate.build_context(
        entry.df, interval_minutes=entry.interval_minutes,
        expected_kwh=artifacts.expected_kwh if artifacts is not None else None,
        is_waste=artifacts.is_waste if artifacts is not None else None))


def _enriched_windows(entry: store.Entry, tariff: dict, grid_ef: float) -> List[dict]:
    """ML windows plus tod_zone, excess_inr and excess_kgco2 for one tariff."""
    key = "windows:%s:%r" % (json.dumps(tariff, sort_keys=True), grid_ef)
    return _derived(entry, key, lambda artifacts: _build_enriched_windows(entry, artifacts, tariff, grid_ef))


def _build_enriched_windows(entry: store.Entry, artifacts: Any, tariff: dict, grid_ef: float) -> List[dict]:
    df = entry.df
    ts = df["timestamp"].to_numpy()
    hours = df["timestamp"].dt.hour.to_numpy()
    positive = np.clip(np.asarray(artifacts.residual, dtype=float), 0.0, None)
    cost = tariff_mod.price_kwh(ts, positive, tariff, power_factor=df["power_factor"].to_numpy(dtype=float))
    cum_kwh = np.concatenate([[0.0], np.cumsum(positive)])
    cum_cost = np.concatenate([[0.0], np.cumsum(cost)])
    _, zones = tariff_mod.hour_tables(tariff)
    zone_codes = np.array([tariff_mod.ZONES.index(z) for z in zones])[hours]

    windows = []
    for raw in artifacts.windows:
        window = to_native(dict(raw))
        start = np.datetime64(pd.Timestamp(window["start"]))
        first = int(np.searchsorted(ts, start, side="left"))
        last = int(np.searchsorted(ts, np.datetime64(pd.Timestamp(window["end"])), side="left"))
        last = max(last, min(first + 1, len(ts)))
        excess_kwh = float(window.get("excess_kwh") or 0.0)
        interval_excess = cum_kwh[last] - cum_kwh[first]
        if interval_excess > 0:
            # Spread the window's net excess over its intervals in proportion to each interval's excess.
            excess_inr = (cum_cost[last] - cum_cost[first]) * excess_kwh / interval_excess
            weights = np.bincount(zone_codes[first:last], weights=positive[first:last], minlength=len(tariff_mod.ZONES))
            zone = tariff_mod.ZONES[int(np.argmax(weights))]
        else:
            excess_inr = float(tariff_mod.price_kwh([start], [excess_kwh], tariff)[0])
            zone = tariff_mod.tod_zone(pd.Timestamp(start).hour, tariff)
        window["tod_zone"] = zone
        window["excess_inr"] = int(round(max(excess_inr, 0.0)))
        window["excess_kgco2"] = round(max(excess_kwh, 0.0) * grid_ef, 1)
        windows.append(window)
    windows.sort(key=lambda w: w["start"])
    return windows


def _series_and_daily(entry: store.Entry) -> dict:
    return _derived(entry, "series_daily", lambda artifacts: _build_series_and_daily(entry, artifacts))


def _build_series_and_daily(entry: store.Entry, artifacts: Any) -> dict:
    frame = pd.DataFrame({
        "actual": entry.df["kwh"].to_numpy(dtype=float),
        "expected": np.asarray(artifacts.expected_kwh, dtype=float),
    }, index=pd.DatetimeIndex(entry.df["timestamp"]))
    frame["excess"] = np.clip(frame["actual"] - frame["expected"], 0.0, None) * np.asarray(artifacts.is_waste, dtype=bool)
    hourly = frame[["actual", "expected"]].resample("60min").sum()
    daily = frame.resample("1D").sum()
    return {
        "series": {
            "start": emissions.iso(hourly.index[0]),
            "step_minutes": 60,
            "actual": np.round(hourly["actual"].to_numpy(), 2).tolist(),
            "expected": np.round(hourly["expected"].to_numpy(), 2).tolist(),
        },
        "daily": [
            {"d": day.strftime("%Y-%m-%d"), "actual": round(float(a), 1), "expected": round(float(e), 1), "excess": round(float(x), 1)}
            for day, a, e, x in zip(daily.index, daily["actual"], daily["expected"], daily["excess"])
        ],
    }


def _pf_kpi(tariff: dict, before: dict, saving_at_099: float) -> dict:
    avg_pf = before["avg_power_factor"]
    basis = tariff["billing_basis"]
    pf_line = before["cost_breakdown"]["pf_or_kvah_inr"]
    if basis == "kVAh":
        penalty = max(int(saving_at_099), 0)
        detail = ("Billed on kVAh: at an average power factor of %.2f the bill is about %s/month higher than the same "
                  "load at 0.99." % (avg_pf, inr(penalty))) if penalty > 0 else (
                  "Billed on kVAh: the average power factor of %.2f adds no meaningful cost versus 0.99." % avg_pf)
    else:
        penalty = max(int(pf_line), 0)
        below = (tariff.get("pf") or {}).get("penalty_below")
        if penalty > 0:
            detail = "Billed on kWh: average power factor %.2f is below %.2f, so a penalty of about %s/month applies." % (
                avg_pf, below, inr(penalty))
        elif pf_line < 0:
            detail = "Billed on kWh: average power factor %.2f earns a rebate of about %s/month." % (avg_pf, inr(-pf_line))
        elif below is not None:
            detail = "Billed on kWh: average power factor %.2f is at or above %.2f, so no penalty applies." % (avg_pf, below)
        else:
            detail = "Billed on kWh: this tariff has no power factor penalty."
    if penalty > 0 and avg_pf < 0.90:
        status = "penalty"
    elif avg_pf < 0.95:
        status = "warning"
    else:
        status = "ok"
    return {"avg_power_factor": avg_pf, "status": status, "monthly_penalty_inr": penalty,
            "billing_basis": basis, "detail": detail}


def _analysis_response(entry: store.Entry, tariff: dict, cached: bool) -> dict:
    artifacts = entry.artifacts
    metrics = to_native(dict(artifacts.metrics or {}))
    grid_ef = config.GRID_EF_TCO2_PER_MWH
    windows = _enriched_windows(entry, tariff, grid_ef)
    sim = simulate.run_simulation(
        entry.df, interval_minutes=entry.interval_minutes, tariff=tariff,
        value_added_lakh_per_month=entry.meta["value_added_lakh_per_month"],
        pf_target=simulate.RECOMMENDED_SETTINGS["pf_target"], context=_sim_context(entry))
    before = sim["before"]
    waste = simulate.flagged_waste(_sim_context(entry), tariff)
    static = _series_and_daily(entry)
    return {
        "upload_id": entry.upload_id,
        "cached": cached,
        "trained_live": entry.trained_live,
        "train_seconds": float(metrics.get("train_seconds") or 0.0),
        "model": {
            "type": "XGBoost",
            "r2": metrics.get("r2"),
            "mae_kwh": metrics.get("mae_kwh"),
            "mape_pct": metrics.get("mape_pct"),
            "n_train": metrics.get("n_train"),
            "n_test": metrics.get("n_test"),
            "features": list(metrics.get("features") or []),
            "z_threshold": float(metrics.get("z_threshold", entry.analysis_settings["z_threshold"])),
            "isolation_forest": bool(metrics.get("isolation_forest", entry.analysis_settings["use_isolation_forest"])),
        },
        "kpis": {
            "monthly_waste_inr": waste["monthly_waste_inr"],
            "monthly_waste_kwh": waste["monthly_waste_kwh"],
            "waste_hours": round(sum(float(w.get("duration_hours") or 0.0) for w in windows), 2),
            "waste_windows": len(windows),
            "monthly_bill_inr": before["monthly_cost_inr"],
            "tco2_per_tonne": before["tco2_per_tonne"],
            "kwh_per_tonne": before["kwh_per_tonne"],
            "kgco2_per_lakh_va": before["kgco2_per_lakh_va"],
            "pf": _pf_kpi(tariff, before, sim["lever_savings"]["pf_correction_inr"]),
        },
        "series": static["series"],
        "daily": static["daily"],
        "windows": windows,
    }


def _top_features(entry: store.Entry, windows: List[dict]) -> List[dict]:
    """SHAP summary of the largest waste window, stored with the analysis run."""
    if not windows:
        return []
    top = max(windows, key=lambda w: w["excess_kwh"])
    try:
        explained = _module("ml").explain_window(entry.df, entry.artifacts, top["window_id"])
        return [{"window_id": top["window_id"], "feature": c.get("feature"), "label": c.get("label"),
                 "shap_kwh": c.get("shap_kwh")} for c in to_native(explained.get("contributions") or [])]
    except Exception:
        log.exception("Could not summarise SHAP features for upload %s", entry.upload_id)
        return []


# --------------------------------------------------------------------------------------------
# Reference endpoints
# --------------------------------------------------------------------------------------------

@app.get("/api/health")
def health():
    return {"status": "ok", "demo_model_ready": store.demo_artifacts is not None}


@app.get("/api/tariffs")
def tariffs():
    return {
        "default_state": tariff_mod.DEFAULT_STATE,
        "presets": [tariff_mod.get_tariff(state) for state in tariff_mod.TARIFF_PRESETS],
        "grid_ef_options": list(config.GRID_EF_OPTIONS),
    }


def _data_file(filename: str, download_name: str) -> FileResponse:
    path = config.DATA_DIR / filename
    if not path.is_file():
        try:
            demo_data.write_sample_files()
        except Exception:
            log.exception("Could not write the sample files")
    if not path.is_file():
        raise api_error(404, "The file '%s' is not available on this server." % download_name)
    return FileResponse(str(path), media_type="text/csv", filename=download_name)


@app.get("/api/template.csv")
def template_csv():
    return _data_file(TEMPLATE_FILE, TEMPLATE_FILE)


@app.get("/api/samples/{name}")
def sample_file(name: str):
    if name not in SAMPLE_FILES:
        raise api_error(404, "Unknown sample '%s'. Available samples: %s." % (name, ", ".join(SAMPLE_FILES)))
    return _data_file(SAMPLE_FILES[name], SAMPLE_FILES[name])


# --------------------------------------------------------------------------------------------
# Upload
# --------------------------------------------------------------------------------------------

def _value_added(text: Optional[str], default: Optional[float]) -> float:
    if text is None or not str(text).strip():
        if default is None:
            raise api_error(422, "Monthly value added is required.",
                            ["value_added_lakh_per_month is required for CSV uploads (INR lakh per month)."])
        return default
    try:
        value = float(str(text).strip().replace(",", ""))
    except ValueError:
        value = float("nan")
    if not math.isfinite(value) or value <= 0:
        raise api_error(422, "Monthly value added is not valid.",
                        ["value_added_lakh_per_month must be a number greater than 0 (INR lakh per month)."])
    return value


def _clean(text: Optional[str], default: str) -> str:
    text = (text or "").strip()
    return text[:120] if text else default


@app.post("/api/upload")
def upload(
    preset: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    plant_name: Optional[str] = Form(None),
    location: Optional[str] = Form(None),
    product: Optional[str] = Form(None),
    state: Optional[str] = Form(None),
    value_added_lakh_per_month: Optional[str] = Form(None),
):
    preset = (preset or "").strip()
    has_file = file is not None and bool(file.filename)
    if not preset and not has_file:
        raise api_error(422, "Nothing to upload.", ["Send either preset=uci_demo or a CSV in the 'file' field."])
    if preset and preset != DEMO_PRESET:
        raise api_error(422, "Unknown preset '%s'." % preset, ["The only preset is '%s'." % DEMO_PRESET])

    is_demo = bool(preset)
    defaults = config.DEMO_PLANT if is_demo else {"name": "My plant", "location": "", "product": "", "state": tariff_mod.DEFAULT_STATE}
    state_code = _clean(state, defaults["state"]).upper()
    if state_code not in tariff_mod.TARIFF_PRESETS:
        raise api_error(422, "Unknown state '%s'." % state, ["state must be one of: %s." % ", ".join(tariff_mod.TARIFF_PRESETS)])
    value_added = _value_added(value_added_lakh_per_month, config.DEMO_VALUE_ADDED_LAKH_PER_MONTH if is_demo else None)

    upload_id = uuid.uuid4().hex[:12]
    csv_path = None
    if is_demo:
        frame, warnings = ingest.load_demo()
        filename = DEMO_FILENAME
    else:
        content = file.file.read()
        try:
            frame, warnings = ingest.parse_csv(content)
        except ingest.IngestError as exc:
            raise api_error(422, exc.message, exc.errors)
        config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        csv_path = store.csv_path_for(upload_id)
        csv_path.write_bytes(content)
        filename = _clean(file.filename, "upload.csv")

    interval = int(frame.attrs["interval_minutes"])
    meta = {
        "id": upload_id,
        "created_at": db.now(),
        "source": store.SOURCE_DEMO if is_demo else store.SOURCE_CSV,
        "filename": filename,
        "plant": {
            "name": _clean(plant_name, defaults["name"]),
            "location": _clean(location, defaults["location"]),
            "product": _clean(product, defaults["product"]),
            "state": state_code,
        },
        "state": state_code,
        "value_added_lakh_per_month": value_added,
        "rows": int(len(frame)),
        "interval_minutes": interval,
        "period": emissions.period_info(frame, interval),
        "baseline": emissions.compute_baseline(frame, interval_minutes=interval, value_added_lakh_per_month=value_added),
        "csv_path": str(csv_path) if csv_path else None,
    }
    db.insert_upload(meta)
    entry = store.put(store.Entry(upload_id=upload_id, meta=meta, df=frame, interval_minutes=interval,
                                  warnings=list(warnings), restore_attempted=True))
    return _upload_response(entry)


@app.get("/api/uploads/{upload_id}")
def get_upload(upload_id: str):
    return _upload_response(_entry(upload_id))


# --------------------------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------------------------

@app.post("/api/analyze/{upload_id}")
def analyze(upload_id: str, body: Optional[AnalyzeRequest] = Body(default=None)):
    entry = _entry(upload_id)
    request = body or AnalyzeRequest()
    state = (request.state or entry.meta["state"]).upper()
    tariff = _tariff(state)
    ml = _require("ml")

    pretrained = store.demo_artifacts if entry.meta["source"] == store.SOURCE_DEMO else None
    pretrained_settings = _artifact_settings(pretrained) if pretrained is not None else None
    settings = {
        "z_threshold": request.z_threshold if request.z_threshold is not None
        else (pretrained_settings or {}).get("z_threshold", DEFAULT_Z_THRESHOLD),
        "use_isolation_forest": request.use_isolation_forest if request.use_isolation_forest is not None
        else (pretrained_settings or {}).get("use_isolation_forest", False),
    }

    with entry.lock:
        new_run = False
        if entry.artifacts is not None and not request.force and _settings_match(entry.analysis_settings, settings):
            cached = True
        elif pretrained is not None and not request.force and _settings_match(pretrained_settings, settings):
            entry.set_artifacts(pretrained, settings, trained_live=False)
            cached, new_run = True, True
        else:
            try:
                artifacts = ml.analyze(entry.df, z_threshold=settings["z_threshold"],
                                       use_isolation_forest=settings["use_isolation_forest"])
            except ValueError as exc:
                raise api_error(422, "This upload cannot be analysed.", [str(exc)])
            entry.set_artifacts(artifacts, settings, trained_live=True)
            cached, new_run = False, True
            try:
                config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
                ml.save_artifacts(artifacts, store.artifacts_path_for(upload_id))
            except Exception:
                log.exception("Could not save the analysis artifacts for upload %s", upload_id)
        entry.analysis_settings["state"] = state
        response = _analysis_response(entry, tariff, cached)
        if new_run:
            db.insert_analysis_run({
                "id": uuid.uuid4().hex[:12],
                "upload_id": upload_id,
                "created_at": db.now(),
                "settings": dict(entry.analysis_settings, trained_live=entry.trained_live),
                "kpis": response["kpis"],
                "windows": response["windows"],
                "shap_top_features": _top_features(entry, response["windows"]),
                "model_metrics": to_native(dict(entry.artifacts.metrics or {})),
            })
    return response


@app.get("/api/explain/{upload_id}/{window_id}")
def explain(upload_id: str, window_id: int, state: Optional[str] = Query(default=None)):
    entry = _entry(upload_id)
    if entry.artifacts is None:
        raise api_error(409, "Run the analysis first.", ["POST /api/analyze/%s before asking for an explanation." % upload_id])
    tariff = _tariff((state or entry.analysis_settings.get("state") or entry.meta["state"]).upper())
    windows = _enriched_windows(entry, tariff, config.GRID_EF_TCO2_PER_MWH)
    window = next((w for w in windows if w["window_id"] == window_id), None)
    if window is None:
        raise api_error(404, "No waste window with id %d for this upload." % window_id)
    ml = _require("ml")
    try:
        explained = to_native(ml.explain_window(entry.df, entry.artifacts, window_id))
    except KeyError:
        raise api_error(404, "No waste window with id %d for this upload." % window_id)

    contributions = explained.get("contributions") or []
    base_kwh = explained.get("base_kwh", window["expected_kwh"])
    return {
        "window": window,
        "expected_kwh": explained.get("expected_kwh", window["expected_kwh"]),
        "actual_kwh": explained.get("actual_kwh", window["actual_kwh"]),
        "excess_kwh": explained.get("excess_kwh", window["excess_kwh"]),
        "base_kwh": base_kwh,
        "modelled_kwh": explained.get("modelled_kwh", round(base_kwh + sum(c.get("shap_kwh") or 0.0 for c in contributions), 1)),
        "contributions": contributions,
        "summary_en": explained.get("summary_en", ""),
        "method": explained.get("method", ""),
        "disclaimer": DISCLAIMER,
    }


# --------------------------------------------------------------------------------------------
# Simulator
# --------------------------------------------------------------------------------------------

def _cbam_card(scenario: dict, inputs: dict, year: Optional[int] = None) -> dict:
    cbam = _require("cbam")
    return to_native(cbam.build_cbam_card(
        own_direct_tco2_per_t=scenario["scope1_tco2_per_tonne"],
        own_indirect_tco2_per_t=scenario["scope2_tco2_per_tonne"],
        year=int(year or inputs.get("year") or 2026),
        default_tco2_per_t=inputs.get("default_tco2_per_t"),
        precursor_tco2_per_t=inputs.get("precursor_tco2_per_t"),
        ets_price_eur=inputs.get("ets_price_eur"),
        eur_inr=inputs.get("eur_inr"),
    ))


def _auto_label(params: dict) -> str:
    parts = []
    if params["shift_pct"]:
        parts.append("Load shift %g%%" % params["shift_pct"])
    if params["pf_target"]:
        parts.append("PF %.2f" % params["pf_target"])
    if params["dg_cut_pct"]:
        parts.append("DG cut %g%%" % params["dg_cut_pct"])
    if params["waste_recovery_pct"]:
        parts.append("Waste recovery %g%%" % params["waste_recovery_pct"])
    return ", ".join(parts) if parts else "Baseline (no levers)"


@app.post("/api/simulate/{upload_id}")
def run_simulate(upload_id: str, body: Optional[SimulateRequest] = Body(default=None)):
    entry = _entry(upload_id)
    request = body or SimulateRequest()
    state = (request.state or entry.meta["state"]).upper()
    tariff = _tariff(state, request.tariff_overrides)
    grid_ef = request.grid_ef if request.grid_ef is not None else config.GRID_EF_TCO2_PER_MWH
    fixcards = _require("fixcards")
    cbam_inputs = request.cbam.model_dump() if request.cbam is not None else {}

    try:
        result = simulate.run_simulation(
            entry.df, interval_minutes=entry.interval_minutes, tariff=tariff,
            value_added_lakh_per_month=entry.meta["value_added_lakh_per_month"],
            shift_pct=request.shift_pct, pf_target=request.pf_target, dg_cut_pct=request.dg_cut_pct,
            waste_recovery_pct=request.waste_recovery_pct, grid_ef=grid_ef,
            context=_sim_context(entry), with_card_settings=True)
    except ValueError as exc:
        raise api_error(422, "The simulator settings are not valid.", str(exc).split("; "))

    analysed = entry.artifacts is not None
    params = {
        "state": state,
        "shift_pct": request.shift_pct,
        "pf_target": request.pf_target,
        "dg_cut_pct": request.dg_cut_pct,
        "waste_recovery_pct": request.waste_recovery_pct if analysed else 0.0,
    }
    top_window = None
    if analysed:
        windows = _enriched_windows(entry, tariff, grid_ef)
        if windows:
            top_window = max(windows, key=lambda w: w["excess_inr"])
    cards = to_native(fixcards.build_fix_cards({
        "params": params,
        "lever_savings": result["card_lever_savings"],
        "card_settings": result["card_settings"],
        "tariff": tariff,
        "before": result["before"],
        "after": result["after"],
        "top_window": top_window,
    }))

    response = {
        "simulation_id": None,
        "params": params,
        "tariff": tariff,
        "before": result["before"],
        "after": result["after"],
        "delta": result["delta"],
        "lever_savings": result["lever_savings"],
        "fix_cards": cards,
        "cbam": _cbam_card(result["after"], cbam_inputs),
        "assumptions": result["assumptions"],
    }
    if request.save:
        simulation_id = uuid.uuid4().hex[:12]
        response["simulation_id"] = simulation_id
        label = (request.label or "").strip() or _auto_label(params)
        db.insert_simulation({
            "id": simulation_id,
            "upload_id": upload_id,
            "created_at": db.now(),
            "label": label,
            "params": dict(params, grid_ef=grid_ef, tariff_overrides=request.tariff_overrides, cbam=cbam_inputs,
                           card_settings=result["card_settings"]),
            "result": response,
        })
    return response


# --------------------------------------------------------------------------------------------
# Carbon passport
# --------------------------------------------------------------------------------------------

def _passport_data(upload_id: str, simulation_id: Optional[str], cbam_year: Optional[int]) -> dict:
    entry = _entry(upload_id)
    meta = entry.meta
    baseline = meta["baseline"]
    monthly = baseline["monthly"]
    is_demo = meta["source"] == store.SOURCE_DEMO

    sim_row = None
    if simulation_id:
        sim_row = db.get_simulation(simulation_id)
        if sim_row is None or sim_row["upload_id"] != upload_id:
            raise api_error(404, "No saved simulation '%s' for this upload." % simulation_id)

    if sim_row is not None:
        result = sim_row["result"]
        before, after = result["before"], result["after"]
        grid_ef = float(sim_row["params"].get("grid_ef") or config.GRID_EF_TCO2_PER_MWH)
        cbam_inputs = sim_row["params"].get("cbam") or {}
        cbam_scenario = after
        before_view = {
            "scope1_monthly": before["monthly_scope1_tco2"], "scope1_per_t": before["scope1_tco2_per_tonne"],
            "scope2_monthly": before["monthly_scope2_tco2"], "scope2_per_t": before["scope2_tco2_per_tonne"],
            "monthly_tco2": before["monthly_tco2"], "tco2_per_tonne": before["tco2_per_tonne"],
            "kwh_per_tonne": before["kwh_per_tonne"], "kgco2_per_lakh_va": before["kgco2_per_lakh_va"],
            "monthly_kwh": before["monthly_kwh"], "monthly_diesel": before["monthly_diesel_litres"],
        }
    else:
        after = None
        grid_ef = config.GRID_EF_TCO2_PER_MWH
        cbam_inputs = {}
        cbam_scenario = baseline
        before_view = {
            "scope1_monthly": monthly["scope1_tco2"], "scope1_per_t": baseline["scope1_tco2_per_tonne"],
            "scope2_monthly": monthly["scope2_tco2"], "scope2_per_t": baseline["scope2_tco2_per_tonne"],
            "monthly_tco2": monthly["total_tco2"], "tco2_per_tonne": baseline["tco2_per_tonne"],
            "kwh_per_tonne": baseline["kwh_per_tonne"], "kgco2_per_lakh_va": baseline["kgco2_per_lakh_va"],
            "monthly_kwh": monthly["kwh"], "monthly_diesel": monthly["diesel_litres"],
        }

    grid = _grid_factor(grid_ef)
    scope_table = [
        {
            "scope": "Scope 1",
            "source": "Diesel burned in DG sets (direct)",
            "activity": "{:,.1f} litres of diesel per month x {:.2f} kg CO2/litre".format(
                before_view["monthly_diesel"], config.DIESEL_EF_KGCO2_PER_L),
            "monthly_tco2": before_view["scope1_monthly"],
            "tco2_per_tonne": before_view["scope1_per_t"],
            "after_monthly_tco2": after["monthly_scope1_tco2"] if after else None,
            "after_tco2_per_tonne": after["scope1_tco2_per_tonne"] if after else None,
        },
        {
            "scope": "Scope 2",
            "source": "Purchased grid electricity (indirect, location-based)",
            "activity": "{:,.1f} kWh per month x {:.3f} tCO2/MWh".format(before_view["monthly_kwh"], grid_ef),
            "monthly_tco2": before_view["scope2_monthly"],
            "tco2_per_tonne": before_view["scope2_per_t"],
            "after_monthly_tco2": after["monthly_scope2_tco2"] if after else None,
            "after_tco2_per_tonne": after["scope2_tco2_per_tonne"] if after else None,
        },
    ]

    methodology = [
        "Scope 1 = DG diesel litres x %.2f kg CO2 per litre (%s)." % (config.DIESEL_EF_KGCO2_PER_L, config.DIESEL_EF_SOURCE),
        "Scope 2 = grid kWh x %.3f tCO2/MWh (%s), location-based." % (grid_ef, grid["source"]),
        "tCO2 per tonne = (Scope 1 + Scope 2) / tonnes produced in the period. Monthly figures are period totals "
        "divided by the number of months (%.4f days per month)." % config.DAYS_PER_MONTH,
        "kWh per tonne counts grid kWh plus DG electricity, taken as %.1f kWh per litre of diesel (assumption)."
        % config.DG_KWH_PER_LITRE,
        "kg CO2 per lakh INR of value added = monthly kg CO2 / monthly value added in lakh INR. Value added is entered by the user.",
    ]
    if sim_row is not None:
        methodology.append(
            "'After' figures are simulator outputs (Model estimate) for the saved scenario under the state tariff preset.")
    disclaimers = [
        "These figures are model estimates on the supplied data, not a certified or verified statement.",
        "Tariff presets are modelled on the cited SERC tariff orders (MERC Case 75 of 2025, TNERC T.O. 7 of 2026, GERC schedule effective 01 Apr 2026) with simplifications listed in each preset's note; verify against the current order.",
        "The CBAM comparison is illustrative and not a compliance calculation; the shipped CN 7326 and qualifying rolled/continuous-cast CN 7207 defaults are primary-verified against Regulation (EU) 2025/2621 as corrected by (EU) 2026/1740. Confirm the exact CN subheading and supplier values before use.",
    ]
    if is_demo:
        disclaimers.append(
            "Demo data: a Korean steel plant's load profile with an Indian tariff and grid-factor overlay; "
            "the diesel log and production sheet are synthetic samples.")

    passport_id = "CT-" + upload_id[:8].upper() + ("-" + simulation_id[:4].upper() if sim_row is not None else "")
    return {
        "passport_id": passport_id,
        "issued_on": date.today().isoformat(),
        "plant": meta["plant"],
        "period": meta["period"],
        "data_source": ("Demo preset: UCI Steel Industry Energy Consumption dataset (id 851) with synthetic diesel "
                        "and production samples") if is_demo else "Uploaded interval CSV: %s" % meta["filename"],
        "data_notes": _data_notes(meta) + list(entry.warnings),
        "factors": {"grid": grid, "diesel": _diesel_factor()},
        "scope_table": scope_table,
        "totals": {
            "before": {
                "tco2_per_tonne": before_view["tco2_per_tonne"],
                "kwh_per_tonne": before_view["kwh_per_tonne"],
                "monthly_tco2": before_view["monthly_tco2"],
                "monthly_tonnes": monthly["tonnes"],
            },
            "after": {
                "tco2_per_tonne": after["tco2_per_tonne"],
                "kwh_per_tonne": after["kwh_per_tonne"],
                "monthly_tco2": after["monthly_tco2"],
                "monthly_tonnes": monthly["tonnes"],
            } if after else None,
        },
        "sdg": {
            "target": "SDG 9.4",
            "indicator": "9.4.1 CO2 emission per unit of value added (proxy: kg CO2 per lakh INR of value added)",
            "value_added_lakh_per_month": meta["value_added_lakh_per_month"],
            "before_kgco2_per_lakh_va": before_view["kgco2_per_lakh_va"],
            "after_kgco2_per_lakh_va": after["kgco2_per_lakh_va"] if after else None,
        },
        "simulation": {
            "label": sim_row["label"],
            "params": sim_row["result"]["params"],
            "monthly_saving_inr": sim_row["result"]["delta"]["monthly_saving_inr"],
            "tariff_name": sim_row["result"]["tariff"]["name"],
        } if sim_row is not None else None,
        "cbam": _cbam_card(cbam_scenario, cbam_inputs, year=cbam_year),
        "methodology": methodology,
        "disclaimers": disclaimers,
    }


@app.get("/api/passport/{upload_id}")
def passport(upload_id: str, simulation_id: Optional[str] = Query(default=None),
             cbam_year: Optional[int] = Query(default=None, ge=2020, le=2100)):
    return _passport_data(upload_id, simulation_id, cbam_year)


# --------------------------------------------------------------------------------------------
# AI copilot
# --------------------------------------------------------------------------------------------

def _tod_summary(tariff: dict) -> str:
    parts = ["%s %02d:00-%02d:00 at %+g%%" % (slot["zone"], slot["start_hour"], slot["end_hour"], slot["adj_pct"])
             for slot in tariff.get("tod", []) if slot.get("adj_pct")]
    return "; ".join(parts) if parts else "a flat rate all day"


_COPILOT_LEVERS = (("pf", "pf_correction"), ("shift", "load_shift"), ("dg", "dg_cut"), ("waste", "waste_recovery"))


def _copilot_analysis_facts(entry: store.Entry, run: Optional[dict], tariff: dict, grid_ef: float,
                            use_stored_run: bool) -> dict:
    """Waste facts priced under the tariff and grid factor the rest of the facts use."""
    facts = {"analysed": False}  # type: dict
    windows = None
    if entry.artifacts is not None:
        windows = _enriched_windows(entry, tariff, grid_ef)
        waste = simulate.flagged_waste(_sim_context(entry), tariff)
        facts.update({
            "analysed": True,
            "waste_kwh_month": waste["monthly_waste_kwh"],
            "waste_inr_month": waste["monthly_waste_inr"],
            "waste_windows": len(windows),
            "waste_hours": round(sum(float(w.get("duration_hours") or 0.0) for w in windows), 2),
        })
    elif run and use_stored_run:
        # The analysis could not be restored into memory; its stored figures were priced on the state preset.
        kpis, windows = run["kpis"], run["windows"]
        facts.update({
            "analysed": True,
            "waste_kwh_month": kpis["monthly_waste_kwh"],
            "waste_inr_month": kpis["monthly_waste_inr"],
            "waste_windows": kpis["waste_windows"],
            "waste_hours": kpis["waste_hours"],
        })
    for i, window in enumerate(sorted(windows or [], key=lambda w: -(w.get("excess_inr") or 0))[:5], 1):
        facts["top_window_%d" % i] = {
            "window_id": window["window_id"], "start": window["start"], "headline": window["headline"],
            "excess_kwh": window["excess_kwh"], "excess_inr": window["excess_inr"],
            "excess_kgco2": window["excess_kgco2"], "tod_zone": window["tod_zone"],
            "shift": window.get("shift"), "load_type": window.get("load_type"),
        }
    if run:
        metrics = run["model_metrics"]
        facts.update({
            "model_r2": round(float(metrics.get("r2") or 0.0), 3),
            "model_mape_pct": round(float(metrics.get("mape_pct") or 0.0), 1),
            "model_z": run["settings"].get("z_threshold"),
        })
        shap = run.get("shap_top_features") or []
        if shap:
            top = sorted(shap, key=lambda c: -abs(c.get("shap_kwh") or 0.0))[:2]
            facts["window_shap"] = ", ".join(
                "%s %+.1f kWh" % (c.get("label") or c.get("feature"), c.get("shap_kwh") or 0.0) for c in top)
            facts["window_shap_window_id"] = shap[0].get("window_id")
    return facts


def _copilot_facts(entry: store.Entry) -> dict:
    """Compact, stable-id facts dict for the copilot: only values already computed elsewhere.

    With a saved simulation, the tariff, bill, lever settings, lever savings, grid factor and CBAM card
    are all read from that saved result, so an amount is never paired with a setting or a tariff it was
    not computed under. Without one, each lever is evaluated alone at its recommended setting on the
    state preset.
    """
    meta = entry.meta
    sim_row = db.latest_simulation(entry.upload_id)
    run = db.latest_analysis_run(entry.upload_id)
    if sim_row:
        result, saved = sim_row["result"], sim_row["params"]
        tariff = result["tariff"]
        state = str(result["params"]["state"]).upper()
        grid_ef = float(saved.get("grid_ef") or config.GRID_EF_TCO2_PER_MWH)
        before = result["before"]
        levers, settings = result["lever_savings"], result["params"]
        levers_total = int(result["delta"]["monthly_saving_inr"])
        levers_share = result["delta"]["saving_pct"]
        tariff_edited = bool(saved.get("tariff_overrides"))
        cbam_card = result.get("cbam")
    else:
        state = str((entry.analysis_settings or {}).get("state")
                    or (run or {}).get("settings", {}).get("state") or meta["state"]).upper()
        tariff = _tariff(state)
        grid_ef = config.GRID_EF_TCO2_PER_MWH
        card_sim = simulate.run_simulation(
            entry.df, interval_minutes=entry.interval_minutes, tariff=tariff,
            value_added_lakh_per_month=meta["value_added_lakh_per_month"],
            context=_sim_context(entry), with_card_settings=True)
        before = card_sim["before"]
        levers, settings = card_sim["card_lever_savings"], card_sim["card_settings"]
        levers_total = int(sum(levers[name + "_inr"] for _short, name in _COPILOT_LEVERS))
        levers_share = (round(100.0 * levers_total / before["monthly_cost_inr"], 1)
                        if before["monthly_cost_inr"] else 0.0)
        tariff_edited = False
        try:
            cbam_card = _cbam_card(before, {})
        except Exception:
            cbam_card = None
            log.exception("CBAM facts unavailable for upload %s", entry.upload_id)
    breakdown = before["cost_breakdown"]

    facts = {
        "plant_name": meta["plant"]["name"],
        "plant_state": state,
        "period_days": meta["period"]["days"],
        "value_added_lakh": meta["value_added_lakh_per_month"],
        "monthly_kwh": before["monthly_kwh"],
        "monthly_tonnes": meta["baseline"]["monthly"]["tonnes"],
        "monthly_diesel_l": before["monthly_diesel_litres"],
        "monthly_tco2": before["monthly_tco2"],
        "scope1_tco2_month": before["monthly_scope1_tco2"],
        "scope2_tco2_month": before["monthly_scope2_tco2"],
        "scope1_share_pct": (round(100.0 * before["monthly_scope1_tco2"] / before["monthly_tco2"], 1)
                             if before["monthly_tco2"] else 0.0),
        "tco2_per_t": before["tco2_per_tonne"],
        "kwh_per_t": before["kwh_per_tonne"],
        "scope1_per_t": before["scope1_tco2_per_tonne"],
        "scope2_per_t": before["scope2_tco2_per_tonne"],
        "kgco2_per_lakh_va": before["kgco2_per_lakh_va"],
        "avg_pf": before["avg_power_factor"],
        "grid_ef": grid_ef,
        "bill_month_inr": before["monthly_cost_inr"],
        "bill_energy_inr": breakdown["energy_inr"],
        "bill_tod_inr": breakdown["tod_adjustment_inr"],
        "bill_pf_kvah_inr": breakdown["pf_or_kvah_inr"],
        "bill_demand_inr": breakdown["demand_inr"],
        "bill_diesel_inr": breakdown["diesel_inr"],
        "savings_basis": "saved_plan" if sim_row else "recommended_settings",
        "lever_dg_tco2": round(float(levers["dg_cut_tco2"]), 2),
        "lever_pf_target": settings["pf_target"],
        "lever_shift_pct": settings["shift_pct"],
        "lever_dg_pct": settings["dg_cut_pct"],
        "lever_waste_pct": settings["waste_recovery_pct"],
        "levers_total_inr": levers_total,
        "levers_share_pct": levers_share,
        "shift_window": "%02d:00-%02d:00" % tuple(config.SOLAR_WINDOW_HOURS),
        "tariff_name": tariff["name"],
        "tariff_basis": tariff["billing_basis"],
        "tariff_energy_rate": tariff["energy_rate_inr"],
        "tariff_tod_summary": _tod_summary(tariff),
        "tariff_edited": tariff_edited,
    }
    for short, name in _COPILOT_LEVERS:
        facts["lever_%s_inr" % short] = int(levers[name + "_inr"])

    # The kVAh wording of the PF detail compares against 0.99, so it only fits a lever run at 0.99.
    pf_target = settings["pf_target"]
    if tariff["billing_basis"] != "kVAh" or (pf_target is not None and abs(float(pf_target) - 0.99) < 1e-9):
        pf = _pf_kpi(tariff, before, levers["pf_correction_inr"])
        facts.update({"pf_status": pf["status"], "pf_penalty_inr": pf["monthly_penalty_inr"], "pf_detail": pf["detail"]})

    if sim_row:
        facts.update({
            "sim_label": sim_row["label"],
            "sim_saving_inr": result["delta"]["monthly_saving_inr"],
            "sim_saving_pct": result["delta"]["saving_pct"],
            "sim_after_cost_inr": result["after"]["monthly_cost_inr"],
            "sim_tco2_after": result["after"]["tco2_per_tonne"],
            "sim_kgco2_lakh_after": result["after"]["kgco2_per_lakh_va"],
            "sim_params": result["params"],
        })

    facts.update(_copilot_analysis_facts(entry, run, tariff, grid_ef, use_stored_run=sim_row is None))

    if cbam_card:
        breakdown_t = cbam_card.get("actual_breakdown") or {}
        facts.update({
            "cbam_label": cbam_card.get("label"),
            "cbam_year": cbam_card.get("year"),
            "cbam_markup_pct": cbam_card.get("markup_pct"),
            "cbam_default_t": cbam_card.get("default_tco2_per_t"),
            "cbam_default_marked_t": cbam_card.get("default_with_markup_tco2_per_t"),
            "cbam_actual_t": cbam_card.get("actual_tco2_per_t"),
            "cbam_precursor_t": breakdown_t.get("precursor_tco2_per_t"),
            "cbam_own_direct_t": breakdown_t.get("own_direct_tco2_per_t"),
            "cbam_own_indirect_t": cbam_card.get("own_indirect_tco2_per_t"),
            "cbam_saving_inr_per_t": cbam_card.get("illustrative_saving_inr_per_tonne"),
            "cbam_ets_eur": cbam_card.get("ets_price_eur"),
        })
    return facts


@app.get("/api/copilot/status")
def copilot_status():
    return copilot.status()


@app.get("/api/copilot/{upload_id}/brief")
def copilot_brief(upload_id: str):
    return copilot.brief(_copilot_facts(_entry(upload_id)))


@app.post("/api/copilot/{upload_id}/chat")
def copilot_chat(upload_id: str, body: CopilotChatRequest):
    return copilot.chat(_copilot_facts(_entry(upload_id)), body.message, body.language)


@app.get("/api/report/{upload_id}/pdf")
def consumption_report_pdf(upload_id: str, state: str = Query(default="MH")):
    entry = _entry(upload_id)
    state = state.upper()
    tariff = _tariff(state)
    # Reuse the same baseline and billing functions as upload/simulation, without
    # applying any saved what-if plan or making an LLM/network call.
    with entry.lock:
        data = {
            "plant": entry.meta["plant"],
            "period": entry.meta["period"],
            "interval_minutes": entry.interval_minutes,
            "state": state,
            "baseline": entry.meta["baseline"],
            "bill": tariff_mod.compute_bill(entry.df, tariff, interval_minutes=entry.interval_minutes),
            "tariff": tariff,
            "daily": _series_and_daily(entry)["daily"] if entry.artifacts is not None else [],
            "data_notes": _data_notes(entry.meta),
        }
    renderer = _require("report")
    try:
        pdf = renderer.render_consumption_pdf(data)
    except Exception:
        log.exception("Consumption report rendering failed for upload %s", upload_id)
        raise api_error(500, "The consumption report PDF could not be generated.")
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="TonneTrace_Consumption_Report.pdf"; '
                               "filename*=UTF-8''Emvera_Consumption_Report.pdf",
    })


@app.get("/api/passport/{upload_id}/pdf")
def passport_pdf(upload_id: str, simulation_id: Optional[str] = Query(default=None),
                 cbam_year: Optional[int] = Query(default=None, ge=2020, le=2100)):
    data = _passport_data(upload_id, simulation_id, cbam_year)
    renderer = _require("passport")
    try:
        pdf = renderer.render_passport_pdf(data)
    except Exception as exc:
        log.exception("Passport PDF rendering failed for upload %s", upload_id)
        raise api_error(500, "The passport PDF could not be generated.", ["%s: %s" % (type(exc).__name__, exc)])
    filename = "carbon-passport-%s.pdf" % data["passport_id"].lower()
    return Response(content=bytes(pdf), media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="%s"' % filename})
