"""Compare fixed shortlist rules on the same historical Manhattan location-weeks."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from .locations import coordinate_conflicts, coordinates, location_key, reported_pair
from .seed import restore_seed
from .storage import ROOT, RUNTIME, manifest, readonly

WEEK = timedelta(days=7)
FREEZE = date(2023, 1, 2)
CAPACITY = 50
METHODS = {"persistence": "Previous week’s collision count",
           "rolling": "Mean collision count over the previous eight weeks",
           "complaint_change": "Eight-week collision mean plus 0.25 × positive weekly complaint change"}


def as_week(day):
    return day - timedelta(days=day.weekday())


def evaluate(connection, freeze=FREEZE, capacity=CAPACITY):
    source = manifest(connection)
    census_start = freeze - 52 * WEEK
    end = as_week(date.fromisoformat(source["end_exclusive"]))
    if (capacity <= 0 or freeze.weekday() != 0 or census_start < date.fromisoformat(source["start"])
            or freeze >= end):
        raise ValueError("Evaluation requires a Monday freeze after 52 weeks of history and a complete test week.")

    # Reconstruct pair eligibility from raw pre-freeze evidence. Current snapshot
    # matching may use later records, so the workbench's location IDs are not inputs.
    points = defaultdict(set)
    pairs_seen = set()
    counts = defaultdict(Counter)
    all_collisions = Counter()
    for kind, timestamp, raw in connection.execute(
        "SELECT kind, occurred, data FROM event WHERE occurred>=? AND occurred<? ORDER BY occurred",
        (str(census_start), str(end)),
    ):
        day = date.fromisoformat(timestamp[:10])
        week = as_week(day)
        if kind == "collision":
            all_collisions[week] += 1
        record = json.loads(raw)
        state, pair, _, _ = reported_pair(record, kind)
        if state != "matched":
            continue
        if day < freeze:
            pairs_seen.add(pair)
            if point := coordinates(record):
                points[pair].add(point)
        elif pair not in pairs_seen:
            continue
        counts[week, kind][pair] += 1

    eligible = sorted(pairs_seen - {pair for pair in pairs_seen if coordinate_conflicts(sorted(points[pair]))},
                      key=location_key)
    if len(eligible) < capacity:
        raise ValueError("Review capacity exceeds the frozen location universe.")
    weekly = []
    for offset in range((end - freeze).days // 7):
        week = freeze + offset * WEEK
        histories = [counts[week - prior * WEEK, "collision"] for prior in range(1, 9)]
        previous = counts[week - WEEK, "complaint"]
        earlier = counts[week - 2 * WEEK, "complaint"]
        actual = counts[week, "collision"]
        scores = {method: [] for method in METHODS}
        for rank, pair in enumerate(eligible):
            # Integer scores preserve exact ties; scale the two eight-week rules by 8.
            rolling = sum(history[pair] for history in histories)
            change = max(0, previous[pair] - earlier[pair])
            scores["persistence"].append((-histories[0][pair], rank))
            scores["rolling"].append((-rolling, rank))
            scores["complaint_change"].append((-rolling - 2 * change, rank))
        weekly.append({
            "week": str(week), "matched_rows": len(eligible), "all_collisions": all_collisions[week],
            "eligible_collisions": sum(actual[pair] for pair in eligible),
            "captured": {method: sum(actual[eligible[index]] for _, index in sorted(values)[:capacity])
                         for method, values in scores.items()},
        })
    all_count = sum(week["all_collisions"] for week in weekly)
    eligible_count = sum(week["eligible_collisions"] for week in weekly)
    if not all_count or not eligible_count:
        raise ValueError("Evaluation outcome is empty.")
    totals = {}
    for method, description in METHODS.items():
        captured = sum(week["captured"][method] for week in weekly)
        totals[method] = {"rule": description, "captured": captured,
                          "eligible_coverage_pct": round(100 * captured / eligible_count, 6),
                          "all_coverage_pct": round(100 * captured / all_count, 6)}
    return {"capture": source["captured_at"],
            "source_hashes": {item["dataset"]: item["sha256"] for item in source["sources"]},
            "census_start": str(census_start), "test_start": str(freeze), "test_end_exclusive": str(end),
            "capacity": capacity, "weeks": len(weekly), "locations": len(eligible),
            "matched_rows": len(eligible) * len(weekly), "eligible_collisions": eligible_count,
            "all_collisions": all_count, "methods": totals, "weekly": weekly,
            "eligible_location_sha256": hashlib.sha256(
                "\n".join(location_key(pair) for pair in eligible).encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=RUNTIME)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "workbench" / "evaluation.json")
    args = parser.parse_args()
    target = args.directory / "snapshot.sqlite"
    restore_seed(target)
    with closing(readonly(target)) as database:
        result = evaluate(database)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{result['weeks']} weeks · {result['matched_rows']:,} matched location-weeks")
    for method, metrics in result["methods"].items():
        print(f"{method}: {metrics['captured']:,} collisions, {metrics['all_coverage_pct']:.3f}% of all in scope")


if __name__ == "__main__":
    main()
