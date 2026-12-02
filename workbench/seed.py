"""Pack a validated snapshot into portable JSON lines and restore it on first launch."""

import argparse
import io
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .storage import (ROOT, RUNTIME, SNAPSHOT_INDEXES, SNAPSHOT_SCHEMA, manifest, readonly,
                      temp_path)

SEED = ROOT / "data" / "workbench" / "manhattan.zip"
# These names and columns are shared with SNAPSHOT_SCHEMA. The order keeps
# foreign keys valid on import and puts records from the same case together.
TABLES = (
    ("manifest", "", 1),
    ("location", "id", 8),
    ("event", "location_id, occurred DESC, source_id DESC, kind", 6),
    ("complaint_change", "capture, source_id, field", 7),
)


def pack(source, output):
    temporary = temp_path(output)
    try:
        with closing(readonly(source)) as database, ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
            manifest(database)
            for table, order, _ in TABLES:
                ordering = f" ORDER BY {order}" if order else ""
                with archive.open(f"{table}.jsonl", "w") as member:
                    for row in database.execute(f"SELECT * FROM {table}{ordering}"):
                        line = json.dumps(tuple(row), ensure_ascii=False, separators=(",", ":"))
                        member.write((line + "\n").encode())
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def unpack(source, output):
    with ZipFile(source) as archive, closing(sqlite3.connect(output)) as database, database:
        database.execute("PRAGMA foreign_keys=ON")
        database.executescript(SNAPSHOT_SCHEMA)
        for table, _, columns in TABLES:
            placeholders = ",".join("?" for _ in range(columns))
            with archive.open(f"{table}.jsonl") as member, io.TextIOWrapper(member, encoding="utf-8") as lines:
                database.executemany(f"INSERT INTO {table} VALUES ({placeholders})", map(json.loads, lines))
        database.executescript(SNAPSHOT_INDEXES)
        metadata = manifest(database)
        for table, count in (("manifest", 1), ("location", metadata["locations"]), ("event", metadata["events"])):
            if database.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != count:
                raise ValueError(f"Bundled snapshot has an unexpected number of {table} rows.")
        if database.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Bundled snapshot failed its integrity check.")


def restore_seed(target):
    if target.exists() or not SEED.is_file():
        return
    temporary = temp_path(target)
    try:
        unpack(SEED, temporary)
        try:
            os.link(temporary, target)
        except FileExistsError:
            # Another process already published a complete snapshot.
            pass
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=RUNTIME / "snapshot.sqlite")
    parser.add_argument("--output", type=Path, default=SEED)
    args = parser.parse_args()
    pack(args.snapshot, args.output)


if __name__ == "__main__":
    main()
