"""In-memory cache of interval frames and ML artifacts keyed by upload_id.

SQLite holds only metadata and summaries. A frame missing from the cache (after a restart or an
eviction) is rebuilt from the demo preset or from the CSV saved under config.UPLOADS_DIR.
"""
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from . import config, db, ingest

MAX_ENTRIES = 24
SOURCE_DEMO = "uci_demo"
SOURCE_CSV = "csv"


class UploadNotFound(KeyError):
    def __init__(self, upload_id: str, reason: str = ""):
        super().__init__(upload_id)
        self.upload_id = upload_id
        self.reason = reason or "No upload with id '%s'." % upload_id


@dataclass
class Entry:
    upload_id: str
    meta: dict                       # the decoded `uploads` row
    df: pd.DataFrame
    interval_minutes: int
    warnings: List[str] = field(default_factory=list)
    artifacts: Any = None            # ml.AnalysisArtifacts once analysed
    analysis_settings: Optional[dict] = None   # {"z_threshold", "use_isolation_forest", "state"}
    trained_live: bool = False
    restore_attempted: bool = False  # artifacts are looked for on disk once after a rebuild
    derived: Dict[str, Any] = field(default_factory=dict)   # per-analysis caches (series, sim context, windows)
    lock: threading.RLock = field(default_factory=threading.RLock)

    def set_artifacts(self, artifacts: Any, settings: dict, trained_live: bool) -> None:
        self.artifacts = artifacts
        self.analysis_settings = dict(settings)
        self.trained_live = trained_live
        self.derived = {}


_cache = OrderedDict()  # type: OrderedDict
_lock = threading.RLock()
demo_artifacts = None  # type: Any


def csv_path_for(upload_id: str) -> Path:
    return config.UPLOADS_DIR / ("%s.csv" % upload_id)


def artifacts_path_for(upload_id: str) -> Path:
    return config.UPLOADS_DIR / ("%s.artifacts.joblib" % upload_id)


def put(entry: Entry) -> Entry:
    with _lock:
        _cache[entry.upload_id] = entry
        _cache.move_to_end(entry.upload_id)
        while len(_cache) > MAX_ENTRIES:
            _cache.popitem(last=False)
    return entry


def _rebuild(upload_id: str) -> Entry:
    meta = db.get_upload(upload_id)
    if meta is None:
        raise UploadNotFound(upload_id)
    if meta["source"] == SOURCE_DEMO:
        frame, warnings = ingest.load_demo()
    else:
        path = Path(meta["csv_path"] or "")
        if not meta["csv_path"] or not path.is_file():
            raise UploadNotFound(upload_id, "The data file for upload '%s' is no longer on disk; upload it again." % upload_id)
        try:
            frame, warnings = ingest.parse_csv(path.read_bytes())
        except ingest.IngestError as exc:
            raise UploadNotFound(upload_id, "The saved file for upload '%s' can no longer be read: %s" % (upload_id, exc.message))
    return Entry(upload_id=upload_id, meta=meta, df=frame, interval_minutes=int(meta["interval_minutes"]),
                 warnings=list(warnings))


def get(upload_id: str) -> Entry:
    """Cached entry, rebuilt from SQLite plus the demo preset or saved CSV when needed."""
    with _lock:
        entry = _cache.get(upload_id)
        if entry is not None:
            _cache.move_to_end(upload_id)
            return entry
        return put(_rebuild(upload_id))


def clear() -> None:
    global demo_artifacts
    with _lock:
        _cache.clear()
        demo_artifacts = None


def cached_ids() -> List[str]:
    with _lock:
        return list(_cache)
