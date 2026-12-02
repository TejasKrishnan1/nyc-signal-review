"""Markdown exports for case handoff and full source review."""

import re
from datetime import date, timedelta

from .storage import utc_now


def plain(value):
    return re.sub(r"([\\`*_{}\[\]<>#|])", r"\\\1", str(value)).replace("\r", " ").replace("\n", " ")


def full_report(data):
    location = data["location"]
    change = data["week_change"]
    lines = [f"# Case summary · {plain(location['label'])}", "",
             f"- Case ID: {location['id']}", f"- Location evidence: {location['state'].title()}",
             f"- Scope: Manhattan, snapshot captured {data['capture']}",
             f"- Source event window ends before {data['end_exclusive']} (NYC time)",
             f"- Compiled: {utc_now()}", ""]
    if location["reason"]:
        lines.extend((plain(location["reason"]), ""))
    lines.extend(("Published street evidence is for review. Signal assets require independent verification.",
                  "", "## Complaint volume and observed changes", ""))
    if change:
        lines.extend((f"{change['recent']} complaints in the week starting {change['recent_start']}, "
                      f"compared with {change['previous']} in the week starting {change['previous_start']} "
                      f"({change['delta']:+d} change).", ""))
    else:
        lines.extend(("The snapshot covers fewer than two complete weeks.", ""))
    if data["complaint_changes"]:
        for change in data["complaint_changes"]:
            lines.append(f"- {change['capture']} · [{change['source_id']}]({change['source']}) · "
                         f"{plain(change['field'])}: {plain(change['before'] or 'Unavailable')} → "
                         f"{plain(change['after'] or 'Unavailable')}")
    else:
        lines.append("No differences between captured 311 records are available for this case.")
    lines.extend(("", "## Public evidence timeline", ""))
    if not data["timeline"]["items"]:
        lines.append("No public evidence is available in this snapshot for this case ID.")
    for event in data["timeline"]["items"]:
        lines.extend((f"### {event['date']} · {event['kind'].title()} · {plain(event['description'])}", "",
                      f"- [NYC Open Data {event['id']}]({event['source']}) · {event['dataset']}",
                      f"- Severity: {plain(event['severity'])}"))
        lines.extend(f"- {field['label']}: {plain(field['value'])}" for field in event["fields"])
        lines.append("")
    lines.extend(("", "## Local analyst review history", "",
                  "These entries were saved in the local workbench. Public ticket status comes from 311.", ""))
    lines.extend(f"- {item['created']} · {item['state']} · {plain(item['note'])}" for item in data["reviews"])
    if not data["reviews"]:
        lines.append("No analyst review notes have been saved.")
    return "\n".join(lines) + "\n"



RECENT_PER_SOURCE = 3


def recent_evidence(lines, events, kind, heading):
    matching = [event for event in events if event["kind"] == kind]
    lines.extend(("", f"### {heading}", ""))
    if not matching:
        lines.append("No records in this snapshot.")
        return
    for event in matching[:RECENT_PER_SOURCE]:
        details = [plain(event["description"])]
        if event["status"]:
            details.append(f"Public ticket status: {plain(event['status'])}")
        fields = {field["label"]: field["value"] for field in event["fields"]}
        count_names = {"Persons injured": "injured", "Persons killed": "killed"}
        if kind == "collision":
            details.extend(f"{plain(fields[label])} {name}" for label, name in count_names.items() if label in fields)
        details.append(f"[{event['id']}]({event['source']})")
        lines.append("- " + " · ".join([event["date"].replace("T", " ", 1), *details]))


def case_summary(data):
    location = data["location"]
    cutoff = date.fromisoformat(data["end_exclusive"]) - timedelta(days=1)
    lines = [f"# {plain(location['label'])}", "",
             f"Manhattan · {location['state'].capitalize()} · {location['id']}", "",
             f"Evidence through {cutoff} · {location['complaints']:,} 311 complaints · "
             f"{location['collisions']:,} NYPD collisions", "",
             f"Snapshot captured {data['capture']}", ""]
    if location["reason"]:
        lines.extend((plain(location["reason"]), ""))
    lines.append("Published records guide follow-up. Confirm suspected signal issues in the field.")
    lines.extend(("", "## Local analyst review history", ""))
    notes = data["reviews"]
    if notes:
        if len(notes) > 3:
            lines.extend((f"Latest three of {len(notes)} reviews. The full evidence export includes every note.", ""))
        lines.extend(f"- {item['created']} · {item['state']} · {plain(item['note'])}" for item in notes[:3])
    else:
        lines.append("No reviews saved.")
    if change := data["week_change"]:
        lines.extend(("", "## Recent complaint volume", "",
                      f"{change['recent']} in the week starting {change['recent_start']}, "
                      f"{change['previous']} in the week starting {change['previous_start']} "
                      f"({change['delta']:+d})."))
    lines.extend(("", "## Public evidence timeline", "",
                  f"Up to {RECENT_PER_SOURCE} recent records per source. The full evidence export contains "
                  "the complete timeline and recorded 311 field changes."))
    events = data["timeline"]["items"]
    recent_evidence(lines, events, "complaint", "311 signal complaints")
    recent_evidence(lines, events, "collision", "NYPD collisions")
    return "\n".join(lines) + "\n"
