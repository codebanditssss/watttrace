"""SQLite persistence: exactly three tables (uploads, analysis_runs, simulations)."""
import json
import sqlite3
import threading
from datetime import datetime
from typing import Any, List, Optional

import numpy as np

from . import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    filename TEXT NOT NULL,
    plant TEXT NOT NULL,
    state TEXT NOT NULL,
    value_added_lakh_per_month REAL NOT NULL,
    "rows" INTEGER NOT NULL,
    interval_minutes INTEGER NOT NULL,
    period TEXT NOT NULL,
    baseline TEXT NOT NULL,
    csv_path TEXT
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    id TEXT PRIMARY KEY,
    upload_id TEXT NOT NULL REFERENCES uploads(id),
    created_at TEXT NOT NULL,
    settings TEXT NOT NULL,
    kpis TEXT NOT NULL,
    windows TEXT NOT NULL,
    shap_top_features TEXT NOT NULL,
    model_metrics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS simulations (
    id TEXT PRIMARY KEY,
    upload_id TEXT NOT NULL REFERENCES uploads(id),
    created_at TEXT NOT NULL,
    label TEXT NOT NULL,
    params TEXT NOT NULL,
    result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_runs_upload ON analysis_runs(upload_id, created_at);
CREATE INDEX IF NOT EXISTS idx_simulations_upload ON simulations(upload_id, created_at);
"""

_JSON_COLUMNS = {
    "uploads": ("plant", "period", "baseline"),
    "analysis_runs": ("settings", "kpis", "windows", "shap_top_features", "model_metrics"),
    "simulations": ("params", "result"),
}
_init_lock = threading.Lock()
_initialised_path = None  # type: Optional[str]


def _json_default(value: Any):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError("Not JSON serialisable: %r" % type(value))


def dumps(value: Any) -> str:
    return json.dumps(value, default=_json_default)


def now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S.%f")


def _connect() -> sqlite3.Connection:
    global _initialised_path
    path = str(config.DB_PATH)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    if _initialised_path != path:
        with _init_lock:
            conn.executescript(_SCHEMA)
            conn.commit()
            _initialised_path = path
    return conn


def init_db() -> None:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _connect().close()


def _insert(table: str, record: dict) -> None:
    columns = list(record)
    values = [dumps(record[c]) if c in _JSON_COLUMNS[table] else record[c] for c in columns]
    sql = "INSERT INTO %s (%s) VALUES (%s)" % (
        table, ", ".join('"%s"' % c for c in columns), ", ".join("?" for _ in columns))
    conn = _connect()
    try:
        with conn:
            conn.execute(sql, values)
    finally:
        conn.close()


def _decode(table: str, row: Optional[sqlite3.Row]) -> Optional[dict]:
    if row is None:
        return None
    record = dict(row)
    for column in _JSON_COLUMNS[table]:
        record[column] = json.loads(record[column])
    return record


def _fetch_one(table: str, sql: str, args: tuple) -> Optional[dict]:
    conn = _connect()
    try:
        return _decode(table, conn.execute(sql, args).fetchone())
    finally:
        conn.close()


def insert_upload(record: dict) -> None:
    _insert("uploads", record)


def get_upload(upload_id: str) -> Optional[dict]:
    return _fetch_one("uploads", "SELECT * FROM uploads WHERE id = ?", (upload_id,))


def insert_analysis_run(record: dict) -> None:
    _insert("analysis_runs", record)


def latest_analysis_run(upload_id: str) -> Optional[dict]:
    return _fetch_one(
        "analysis_runs",
        "SELECT * FROM analysis_runs WHERE upload_id = ? ORDER BY created_at DESC LIMIT 1", (upload_id,))


def insert_simulation(record: dict) -> None:
    _insert("simulations", record)


def get_simulation(simulation_id: str) -> Optional[dict]:
    return _fetch_one("simulations", "SELECT * FROM simulations WHERE id = ?", (simulation_id,))


def latest_simulation(upload_id: str) -> Optional[dict]:
    return _fetch_one(
        "simulations",
        "SELECT * FROM simulations WHERE upload_id = ? ORDER BY created_at DESC LIMIT 1", (upload_id,))


def table_names() -> List[str]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall()
        return [r["name"] for r in rows]
    finally:
        conn.close()
