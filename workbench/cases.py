"""Queries and summaries shared by the local interface and its downloads."""

import json
from collections import Counter
from contextlib import closing
from datetime import date, timedelta

from .refresh import SAFE_ID, source_link
from .storage import REVIEW_STATES, manifest, review_db, utc_now

QUEUE_SIZE = 12
TIMELINE_SIZE = 20
SCOPES = {"all": "1=1", "overlap": "state='matched' AND complaints>0 AND collisions>0",
          "matched": "state='matched'", "ambiguous": "state='ambiguous'",
          "unmatched": "state='unmatched'"}
EVENT_LABELS = {
    "descriptor": "Complaint description", "location_type": "Location type",
    "incident_address": "Incident address", "street_name": "Street",
    "cross_street_1": "Cross street 1", "cross_street_2": "Cross street 2",
    "intersection_street_1": "Intersection street 1", "intersection_street_2": "Intersection street 2",
    "status": "Public ticket status", "resolution_description": "Public resolution description",
    "resolution_action_updated_date": "Latest public resolution-action date",
    "closed_date": "Public closed date", "on_street_name": "On street",
    "cross_street_name": "Cross street", "off_street_name": "Off-street address",
    "number_of_persons_injured": "Persons injured", "number_of_persons_killed": "Persons killed",
    "number_of_pedestrians_injured": "Pedestrians injured",
    "number_of_pedestrians_killed": "Pedestrians killed",
    "number_of_cyclist_injured": "Cyclists injured", "number_of_cyclist_killed": "Cyclists killed",
    "number_of_motorist_injured": "Motorists injured", "number_of_motorist_killed": "Motorists killed",
    "latitude": "Reported latitude", "longitude": "Reported longitude",
}


def page_result(rows, page, size, count):
    return {"items": rows, "page": page, "page_size": size, "total": count}


def queue(database, notes_path, scope, query, page):
    limit = QUEUE_SIZE
    offset = (page - 1) * limit
    if scope == "saved":
        with closing(review_db(notes_path)) as notes:
            entries = [dict(row) for row in notes.execute(
                "SELECT r.* FROM review r JOIN (SELECT MAX(id) id FROM review GROUP BY location_id) latest"
                " ON r.id=latest.id ORDER BY r.id DESC")]
        found = []
        for entry in entries:
            row = database.execute("SELECT * FROM location WHERE id=?", (entry["location_id"],)).fetchone()
            case = (dict(row) if row else
                    {"id": entry["location_id"], "label": entry["label"], "state": "archived",
                     "complaints": 0, "collisions": 0, "latest": ""})
            if all(token.casefold() in (case["label"] + " " + case["id"]).casefold()
                   for token in query.split()):
                found.append({**case, "review_state": entry["state"]})
        return page_result(found[offset:offset + limit], page, limit, len(found))

    if scope not in SCOPES:
        raise ValueError("Unknown queue filter.")
    predicate = SCOPES[scope]
    query = query.strip()
    values, terms = [], []
    for token in query.split():
        like = "%" + token.upper().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        terms.append("(upper(label) LIKE ? ESCAPE '\\' OR pair LIKE ? ESCAPE '\\' OR id LIKE ? ESCAPE '\\')")
        values.extend([like] * 3)
    if terms:
        matches_text = " AND ".join(terms)
        if SAFE_ID.fullmatch(query):
            matches_source = ("id IN (SELECT location_id FROM event WHERE kind='complaint' AND source_id=?"
                              " UNION SELECT location_id FROM event WHERE kind='collision' AND source_id=?)")
            predicate += f" AND (({matches_text}) OR {matches_source})"
            values.extend([query] * 2)
        else:
            predicate += f" AND ({matches_text})"
    (count,) = database.execute(f"SELECT COUNT(*) FROM location WHERE {predicate}", values).fetchone()
    rows = database.execute(f"SELECT * FROM location WHERE {predicate}"
                            " ORDER BY latest DESC, label, id LIMIT ? OFFSET ?", (*values, limit, offset))
    return page_result([dict(row) for row in rows], page, limit, count)


def find_reference(database, value):
    if not SAFE_ID.fullmatch(value):
        return None
    location = database.execute("SELECT id FROM location WHERE id=?", (value,)).fetchone()
    if location:
        return location["id"]
    matches = database.execute(
        "SELECT location_id FROM event WHERE kind='complaint' AND source_id=?"
        " UNION SELECT location_id FROM event WHERE kind='collision' AND source_id=?", (value, value)
    ).fetchall()
    return matches[0]["location_id"] if len(matches) == 1 else None


def review_history(notes_path, identifier):
    with closing(review_db(notes_path)) as database:
        return [dict(row) for row in database.execute(
            "SELECT * FROM review WHERE location_id=? ORDER BY id DESC", (identifier,))]


def save_review(notes_path, identifier, label, state, note):
    if not isinstance(state, str) or state not in REVIEW_STATES:
        raise ValueError("Choose a valid analyst review status.")
    if not isinstance(note, str) or not note.strip() or len(note.strip()) > 4000:
        raise ValueError("Enter a review note between 1 and 4,000 characters.")
    with closing(review_db(notes_path)) as database, database:
        database.execute("INSERT INTO review(location_id,label,created,state,note) VALUES (?,?,?,?,?)",
                         (identifier, label, utc_now(), state, note.strip()))


def record_view(row):
    kind = row["kind"]
    data = json.loads(row["data"])
    if kind == "complaint":
        severity = "311 provides no severity field"
        description = data.get("descriptor") or "No complaint description published"
    else:
        killed, injured = data.get("number_of_persons_killed"), data.get("number_of_persons_injured")
        if killed is not None and int(killed):
            severity = "Fatality recorded"
        elif injured is not None and int(injured):
            severity = "Injury recorded" if killed is not None else "Injury recorded · fatalities unavailable"
        elif killed is None or injured is None:
            severity = "Severity unavailable"
        else:
            severity = "Zero persons injured or killed recorded"
        description = severity
    return {"kind": kind, "id": row["source_id"], "dataset": row["dataset"], "date": row["occurred"],
            "description": description, "severity": severity, "status": data.get("status"),
            "source": source_link(row["dataset"], row["source_id"]),
            "fields": [{"label": title, "value": data[key]} for key, title in EVENT_LABELS.items()
                       if data.get(key) not in (None, "")]}


def monthly_counts(database, identifier, start, end_exclusive):
    end = date.fromisoformat(end_exclusive)
    first_of_month = end.replace(day=1)
    months = []
    for _ in range(12):
        first_of_month = (first_of_month - timedelta(days=1)).replace(day=1)
        if first_of_month.isoformat() < start:
            break
        months.append(first_of_month.isoformat()[:7])
    if not months:
        return []
    by_month = {(row["month"], row["kind"]): row["n"] for row in database.execute(
        "SELECT substr(occurred,1,7) month,kind,count(*) n FROM event"
        " WHERE location_id=? AND occurred>=? AND occurred<? GROUP BY month,kind",
        (identifier, months[-1], end.replace(day=1).isoformat()))}
    return [{"month": month, "complaints": by_month.get((month, "complaint"), 0),
             "collisions": by_month.get((month, "collision"), 0)} for month in reversed(months)]


def changes(database, identifier):
    results = []
    for row in database.execute(
        "SELECT * FROM complaint_change WHERE location_id=? ORDER BY capture DESC, source_id, field", (identifier,)
    ):
        result = dict(row)
        result["source"] = source_link(row["dataset"], row["source_id"])
        result["field"] = EVENT_LABELS.get(row["field"], row["field"])
        results.append(result)
    return results


def case(database, notes_path, identifier, kind="all", page=1, full=False):
    if kind not in {"all", "complaint", "collision"}:
        raise ValueError("Unknown event filter.")
    history = review_history(notes_path, identifier)
    row = database.execute("SELECT * FROM location WHERE id=?", (identifier,)).fetchone()
    if not row and not history:
        return None
    location = (dict(row) if row else
                {"id": identifier, "label": history[0]["label"], "state": "archived", "latest": "",
                 "reason": "This case ID is absent from the current evidence snapshot.",
                 "complaints": 0, "collisions": 0, "pair": ""})
    meta = manifest(database)
    end = date.fromisoformat(meta["end_exclusive"])
    previous = end - timedelta(days=14)
    recent = end - timedelta(days=7)
    volumes = Counter()
    for (occurred,) in database.execute(
        "SELECT occurred FROM event WHERE location_id=? AND kind='complaint' AND occurred>=? AND occurred<?",
        (identifier, str(previous), str(end))
    ):
        volumes["recent" if occurred >= str(recent) else "previous"] += 1
    predicate = "location_id=?"
    values = (identifier,)
    if kind != "all":
        predicate += " AND kind=?"
        values += (kind,)
    (count,) = database.execute(f"SELECT COUNT(*) FROM event WHERE {predicate}", values).fetchone()
    pagination = "" if full else " LIMIT ? OFFSET ?"
    params = values if full else (*values, TIMELINE_SIZE, (page - 1) * TIMELINE_SIZE)
    rows = database.execute(f"SELECT * FROM event WHERE {predicate}"
                            f" ORDER BY occurred DESC, source_id DESC, kind{pagination}", params)
    return {"location": location, "capture": meta["captured_at"], "end_exclusive": str(end),
            "week_change": {"recent": volumes["recent"], "previous": volumes["previous"],
                            "delta": volumes["recent"] - volumes["previous"],
                            "recent_start": str(recent), "previous_start": str(previous)}
            if str(previous) >= meta["start"] else None,
            "activity": monthly_counts(database, identifier, meta["start"], str(end)),
            "timeline": page_result([record_view(row) for row in rows], page, TIMELINE_SIZE, count),
            "complaint_changes": changes(database, identifier), "reviews": history}
