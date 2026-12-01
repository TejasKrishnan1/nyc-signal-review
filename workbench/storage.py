"""Read-only published evidence and a separate append-only analyst database."""

import gzip
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "data" / "workbench" / "local"
SEED = ROOT / "data" / "workbench" / "manhattan.sqlite.gz"
SCHEMA_VERSION = 1
REVIEW_STATES = ("Needs investigation", "In review", "Review complete", "Deferred")
SNAPSHOT_SCHEMA = """
CREATE TABLE manifest (data TEXT NOT NULL);
CREATE TABLE location (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, pair TEXT NOT NULL, state TEXT NOT NULL,
    reason TEXT NOT NULL, complaints INTEGER NOT NULL, collisions INTEGER NOT NULL,
    latest TEXT NOT NULL
);
CREATE INDEX location_queue ON location (state, latest DESC, label, id);
CREATE TABLE event (
    kind TEXT NOT NULL, source_id TEXT NOT NULL, dataset TEXT NOT NULL, occurred TEXT NOT NULL,
    location_id TEXT NOT NULL REFERENCES location(id), data TEXT NOT NULL,
    PRIMARY KEY(kind, source_id)
);
CREATE INDEX event_case ON event (location_id, occurred DESC, source_id DESC);
CREATE INDEX event_kind_date ON event (kind, occurred, location_id);
CREATE TABLE complaint_change (
    capture TEXT NOT NULL, source_id TEXT NOT NULL, dataset TEXT NOT NULL, location_id TEXT NOT NULL,
    field TEXT NOT NULL, before TEXT, after TEXT,
    PRIMARY KEY(capture, source_id, field)
);
CREATE INDEX change_case ON complaint_change(location_id, capture DESC, source_id);
"""
NOTES_SCHEMA = """
CREATE TABLE IF NOT EXISTS review (
    id INTEGER PRIMARY KEY, location_id TEXT NOT NULL, label TEXT NOT NULL,
    created TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS review_case ON review (location_id, id DESC);
"""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def readonly(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def manifest(connection):
    (raw,) = connection.execute("SELECT data FROM manifest").fetchone()
    result = json.loads(raw)
    if result.get("schema") != SCHEMA_VERSION:
        raise ValueError("Unsupported snapshot schema. Rebuild the workbench snapshot.")
    return result


def temp_path(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    os.close(descriptor)
    return Path(name)


def restore_seed(target):
    if target.exists() or not SEED.is_file():
        return
    temporary = temp_path(target)
    try:
        with gzip.open(SEED, "rb") as source, temporary.open("wb") as destination:
            shutil.copyfileobj(source, destination)
        with closing(readonly(temporary)) as database:
            manifest(database)
            if database.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Bundled snapshot failed its integrity check.")
        try:
            # Avoid overwriting a snapshot published concurrently by refresh.
            os.link(temporary, target)
        except FileExistsError:
            pass
    finally:
        temporary.unlink(missing_ok=True)


def review_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.executescript(NOTES_SCHEMA)
    return connection
