"""Download documented NYC Open Data fields and atomically publish a checked snapshot."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from .locations import coordinate_conflicts, coordinates, location_key, reported_pair
from .seed import restore_seed
from .storage import (RUNTIME, SCHEMA_VERSION, SNAPSHOT_INDEXES, SNAPSHOT_SCHEMA, manifest,
                      readonly, temp_path, utc_now)

BASE = "https://data.cityofnewyork.us"
ARCHIVE_END = date(2020, 1, 1)
FIRST_DAY = date(2012, 7, 1)
PAGE_SIZE = 8_000
TRACKED = ("status", "descriptor", "resolution_description", "closed_date",
           "resolution_action_updated_date")
COMPLAINT_FIELDS = (
    "unique_key", "created_date", "complaint_type", "descriptor", "borough", "location_type",
    "incident_address", "street_name", "cross_street_1", "cross_street_2",
    "intersection_street_1", "intersection_street_2", "status", "resolution_description",
    "resolution_action_updated_date", "closed_date", "latitude", "longitude",
)
COLLISION_FIELDS = (
    "collision_id", "crash_date", "crash_time", "borough", "on_street_name", "cross_street_name",
    "off_street_name", "number_of_persons_injured", "number_of_persons_killed",
    "number_of_pedestrians_injured", "number_of_pedestrians_killed", "number_of_cyclist_injured",
    "number_of_cyclist_killed", "number_of_motorist_injured", "number_of_motorist_killed",
    "latitude", "longitude",
)


@dataclass(frozen=True)
class Source:
    dataset: str
    title: str
    kind: str
    fields: tuple
    id_column: str
    date_column: str

    @property
    def portal(self):
        return f"{BASE}/d/{self.dataset}"

    @property
    def resource(self):
        return f"{BASE}/resource/{self.dataset}.json"


SOURCES = (
    Source("76ig-c548", "NYC 311 Service Requests, 2010–2019", "complaint",
           COMPLAINT_FIELDS, "unique_key", "created_date"),
    Source("erm2-nwe9", "NYC 311 Service Requests, 2020–present", "complaint",
           COMPLAINT_FIELDS, "unique_key", "created_date"),
    Source("h9gi-nx95", "NYPD Motor Vehicle Collisions — Crashes", "collision",
           COLLISION_FIELDS, "collision_id", "crash_date"),
)
BY_DATASET = {source.dataset: source for source in SOURCES}
SAFE_ID = re.compile(r"[a-zA-Z0-9_-]{1,100}")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def source_link(dataset, identifier):
    source = BY_DATASET[dataset]
    if not SAFE_ID.fullmatch(identifier):
        raise ValueError("Invalid source ID")
    query = urlencode({"$where": f"{source.id_column}='{identifier}'", "$limit": 1})
    return f"{source.resource}?{query}"


def get_json(url):
    command = ["curl", "--disable", "--silent", "--show-error", "--fail", "--location",
               "--proto", "=https", "--proto-redir", "=https", "--retry", "3",
               "--retry-max-time", "120", "--connect-timeout", "15", "--max-time", "75",
               "--user-agent", "nyc-signal-review/1 (public-data refresh)",
               "--header", "Accept: application/json"]
    header = b""
    if token := os.environ.get("NYC_OPEN_DATA_APP_TOKEN"):
        if not re.fullmatch(r"[A-Za-z0-9]+", token):
            raise ValueError("NYC_OPEN_DATA_APP_TOKEN contains unexpected characters.")
        command.extend(("--header", "@-"))
        header = f"X-App-Token: {token}\n".encode()
    try:
        result = subprocess.run([*command, "--url", url], input=header,
                                capture_output=True, timeout=210, check=True)
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        reason = exc.stderr.decode(errors="replace").strip() if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        raise RuntimeError(f"NYC Open Data request failed: {url}: {reason}") from exc


def publication(source, request=get_json):
    metadata = request(f"{BASE}/api/views/{source.dataset}.json")
    columns = {column["fieldName"] for column in metadata["columns"]}
    if missing := set(source.fields) - columns:
        raise ValueError(f"{source.dataset} no longer provides: {', '.join(sorted(missing))}")
    edited = metadata.get("rowsUpdatedAt")
    if not isinstance(edited, int) or edited <= 0:
        raise ValueError(f"{source.dataset} did not report a valid publication time")
    return datetime.fromtimestamp(edited, timezone.utc).isoformat()


def where_clause(source, start, end):
    scope = "borough='MANHATTAN'"
    if source.kind == "complaint":
        scope += " AND complaint_type='Traffic Signal Condition'"
    return (f"{scope} AND {source.date_column}>='{start}T00:00:00'"
            f" AND {source.date_column}<'{end}T00:00:00'")


def fetch_period(source, start, end, request=get_json):
    where = where_clause(source, start, end)

    def query(**params):
        return request(f"{source.resource}?{urlencode({'$where': where, **params})}")

    expected = int(query(**{"$select": "count(*) AS n"})[0]["n"])
    if not expected:
        raise ValueError(f"Empty expected {source.dataset} slice {start} through {end}")
    records = []
    previous_key = ("", "")
    for offset in range(0, expected, PAGE_SIZE):
        page = query(**{"$select": ",".join(source.fields),
                        "$order": f"{source.date_column},{source.id_column}",
                        "$limit": PAGE_SIZE, "$offset": offset})
        if not isinstance(page, list) or len(page) != min(PAGE_SIZE, expected - offset):
            raise ValueError(f"Incomplete or changed page for {source.dataset} from {start}, offset {offset}")
        for record in page:
            key = (record[source.date_column], record[source.id_column])
            if key <= previous_key:
                raise ValueError(f"Duplicate or unordered API rows for {source.dataset} from {start}")
            if (not SAFE_ID.fullmatch(key[1]) or not start <= date.fromisoformat(key[0][:10]) < end
                    or record.get("borough") != "MANHATTAN"
                    or (source.kind == "complaint" and record.get("complaint_type") != "Traffic Signal Condition")):
                raise ValueError(f"Invalid or out-of-scope API row for {source.dataset}: {key}")
            previous_key = key
            records.append(record)
    print(f"{source.dataset} {start}–{end} · {len(records):,} rows", flush=True)
    return records


def periods(source, start, end):
    if source.dataset == "76ig-c548":
        end = min(end, ARCHIVE_END)
    elif source.dataset == "erm2-nwe9":
        start = max(start, ARCHIVE_END)
    while start < end:
        stop = min(end, date(start.year + 1, 1, 1))
        yield start, stop
        start = stop


def download(start, end):
    work = [(source, first, last) for source in SOURCES for first, last in periods(source, start, end)]
    active = [source for source in SOURCES if any(item[0] == source for item in work)]
    before = {source.dataset: publication(source) for source in active}
    collected = defaultdict(list)
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [pool.submit(fetch_period, *item) for item in work]
        for (source, _, _), job in zip(work, jobs, strict=True):
            collected[source.dataset].extend(job.result())
    for source in active:
        if publication(source) != before[source.dataset]:
            raise ValueError(f"{source.dataset} publication changed during extraction. Repeat the refresh.")
    return [(source, collected[source.dataset], before[source.dataset]) for source in active]


def occurred(source, record):
    raw = record[source.date_column]
    if source.kind == "complaint":
        return datetime.fromisoformat(raw).isoformat(timespec="seconds")
    day = date.fromisoformat(raw[:10])
    clock = record.get("crash_time", "")
    if re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?", clock):
        hour, minute, *_ = clock.split(":")
        seconds = clock.split(":")[2] if clock.count(":") == 2 else "00"
        return f"{day}T{int(hour):02d}:{minute}:{seconds}"
    return day.isoformat()


@dataclass
class Event:
    source: Source
    identifier: str
    timestamp: str
    record: dict
    state: str
    pair: tuple
    label: str
    reason: str
    point: tuple | None
    location_id: str = ""


def prepare(inputs, start, end):
    events, evidence, source_summaries, ids = [], defaultdict(set), [], set()
    quality = Counter()
    for source, records, published in inputs:
        payload_hash = hashlib.sha256()
        for record in records:
            identifier = record[source.id_column]
            key = (source.kind, identifier)
            if key in ids:
                raise ValueError(f"Duplicate official record: {key}")
            ids.add(key)
            point = coordinates(record)
            if not point:
                quality[f"{source.kind}_missing_or_out_of_range_coordinates"] += 1
            if source.kind == "collision":
                for field in COLLISION_FIELDS[7:15]:
                    if record.get(field) is not None and not re.fullmatch(r"\d+", str(record[field])):
                        raise ValueError(f"Invalid severity value for collision {identifier}: {field}")
                if not all(field in record for field in COLLISION_FIELDS[7:9]):
                    quality["collision_missing_severity"] += 1
            state, pair, label, reason = reported_pair(record, source.kind)
            if point and pair:
                evidence[pair].add(point)
            payload_hash.update((json_text(record) + "\n").encode())
            events.append(Event(source, identifier, occurred(source, record), record, state, pair,
                                label, reason, point))
        source_summaries.append({
            "dataset": source.dataset, "title": source.title, "kind": source.kind,
            "portal": source.portal, "resource": source.resource, "published_at": published,
            "record_count": len(records), "sha256": payload_hash.hexdigest(),
            "first_record": min(record[source.date_column][:10] for record in records),
            "last_record": max(record[source.date_column][:10] for record in records),
            "queries": [{"where": where_clause(source, first, last), "fields": list(source.fields),
                         "order": [source.date_column, source.id_column]}
                        for first, last in periods(source, start, end)],
        })
    conflict = {pair for pair, points in evidence.items() if coordinate_conflicts(sorted(points))}
    grouped = defaultdict(list)
    for event in events:
        if event.pair in conflict:
            event.state = "ambiguous"
            event.reason = "Records with this normalized pair have coordinates more than 220 meters apart."
        key = (location_key(event.pair) if event.state == "matched"
               else f"{event.source.kind}-{event.identifier}")
        event.location_id = key
        grouped[key].append(event)
        quality[f"{event.source.kind}_{event.state}"] += 1
    quality["conflicting_pairs"] = len(conflict)
    return events, grouped, source_summaries, dict(quality)


def location_rows(grouped):
    for identifier, events in grouped.items():
        counts = Counter(event.source.kind for event in events)
        labels = Counter(event.label for event in events if event.label)
        representative = events[0]
        if labels:
            label = min(labels, key=lambda value: (-labels[value], value))
        else:
            raw = representative.record
            label = next((raw[key] for key in
                          ("incident_address", "off_street_name", "street_name", "on_street_name",
                           "intersection_street_1", "intersection_street_2", "cross_street_name")
                          if raw.get(key)), f"Record {representative.identifier}")
        yield (identifier, label, " & ".join(representative.pair), representative.state,
               representative.reason, counts["complaint"], counts["collision"],
               max(event.timestamp for event in events))


def preserve_changes(database, previous, events, capture):
    if previous is None:
        return 0
    database.executemany("INSERT INTO complaint_change VALUES (?,?,?,?,?,?,?)",
                         previous.execute("SELECT * FROM complaint_change"))
    old = {row["source_id"]: row for row in previous.execute("SELECT * FROM event WHERE kind='complaint'")}
    differences = []
    for event in events:
        if event.source.kind != "complaint" or event.identifier not in old:
            continue
        prior = old.pop(event.identifier)
        before = json.loads(prior["data"])
        differences.extend((capture, event.identifier, event.source.dataset, event.location_id, field,
                            before.get(field), event.record.get(field))
                           for field in TRACKED if before.get(field) != event.record.get(field))
    differences.extend((capture, row["source_id"], row["dataset"], row["location_id"],
                        "record availability", "Present in previous capture", "Absent from current capture")
                       for row in old.values())
    database.executemany("INSERT INTO complaint_change VALUES (?,?,?,?,?,?,?)", differences)
    return len(differences)


def build_snapshot(target, inputs, start, end):
    events, grouped, sources, quality = prepare(inputs, start, end)
    if {event.source.kind for event in events} != {"complaint", "collision"}:
        raise ValueError("Both complaint and collision inputs are required.")
    captured = utc_now()
    temporary = temp_path(target)
    try:
        with closing(sqlite3.connect(temporary)) as database, database:
            database.execute("PRAGMA foreign_keys=ON")
            database.executescript(SNAPSHOT_SCHEMA)
            database.executemany("INSERT INTO location VALUES (?,?,?,?,?,?,?,?)", location_rows(grouped))
            database.executemany("INSERT INTO event VALUES (?,?,?,?,?,?)",
                                 ((event.source.kind, event.identifier, event.source.dataset, event.timestamp,
                                   event.location_id, json_text(event.record)) for event in events))
            if target.is_file():
                with closing(readonly(target)) as previous:
                    prior = manifest(previous)
                    if str(start) > prior["start"] or str(end) < prior["end_exclusive"]:
                        raise ValueError("Refresh would shorten the existing snapshot coverage.")
                    matched = {source["dataset"]: source for source in sources}
                    for source in prior["sources"]:
                        if matched.get(source["dataset"], {}).get("record_count", 0) < 0.9 * source["record_count"]:
                            raise ValueError(f"Refresh would remove over 10% of {source['dataset']} rows.")
                    changes = preserve_changes(database, previous, events, captured)
            else:
                changes = 0
            result = {"schema": SCHEMA_VERSION, "captured_at": captured, "borough": "Manhattan",
                      "start": str(start), "end_exclusive": str(end), "sources": sources,
                      "quality": quality, "locations": len(grouped), "events": len(events),
                      "new_complaint_field_changes": changes}
            database.execute("INSERT INTO manifest VALUES (?)", (json_text(result),))
            database.executescript(SNAPSHOT_INDEXES)
            if (database.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                    or database.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise ValueError("Snapshot integrity check failed.")
        os.replace(temporary, target)
        return result
    finally:
        temporary.unlink(missing_ok=True)


def write_attempt(path, attempt):
    temporary = temp_path(path)
    try:
        temporary.write_text(json_text(attempt) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def refresh(folder, start, end):
    folder.mkdir(parents=True, exist_ok=True)
    # A separate SQLite write lock serializes refreshes and releases on process exit.
    with closing(sqlite3.connect(folder / "refresh-lock.sqlite", timeout=0)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        target = folder / "snapshot.sqlite"
        attempt = folder / "refresh-attempt.json"
        started = utc_now()
        try:
            restore_seed(target)
            result = build_snapshot(target, download(start, end), start, end)
        except Exception as exc:
            write_attempt(attempt, {"started_at": started, "finished_at": utc_now(),
                                    "state": "failed", "message": str(exc)})
            raise
        write_attempt(attempt, {"started_at": started, "finished_at": utc_now(), "state": "published"})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=RUNTIME)
    parser.add_argument("--start", type=date.fromisoformat, default=FIRST_DAY)
    today = datetime.now(ZoneInfo("America/New_York")).date()
    parser.add_argument("--end", type=date.fromisoformat, default=today.replace(day=1),
                        help="Exclusive NYC date; defaults to the start of the current month.")
    args = parser.parse_args()
    if not FIRST_DAY <= args.start < args.end <= today:
        parser.error("Choose a non-empty interval between 2012-07-01 and today.")
    try:
        result = refresh(args.directory, args.start, args.end)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"Refresh failed. Existing snapshot was retained. {exc}", file=sys.stderr)
        return 1
    print(f"Published {result['events']:,} source records in {result['locations']:,} review entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
