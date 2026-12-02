"""HTML for the review queue, case file, and data page."""

from datetime import datetime, timedelta
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from .storage import REVIEW_STATES

SCOPES = {
    "overlap": "Both 311 and NYPD records",
    "all": "All cases",
    "matched": "Grouped intersections",
    "ambiguous": "Ambiguous records",
    "unmatched": "Unmatched records",
    "saved": "Saved reviews",
}
LOCATION_STATES = {
    "matched": "Grouped intersection", "ambiguous": "Ambiguous location",
    "unmatched": "Unmatched location", "archived": "Archived case",
}
CASE_VIEWS = {
    "timeline": "Timeline", "changes": "Complaint changes", "notes": "Review notes",
}
EVENT_FILTERS = {"all": "All events", "complaint": "311 complaints", "collision": "NYPD collisions"}


def link(target, text, **attributes):
    attrs = "".join(f' {name.rstrip("_").replace("_", "-")}="{escape(str(value))}"'
                    for name, value in attributes.items() if value)
    return f'<a href="{escape(target)}"{attrs}>{escape(text)}</a>'


def href(params, **changes):
    query = urlencode({key: value for key, value in (params | changes).items() if value})
    return f"/?{query}" if query else "/"


def options(choices, current):
    return "".join(
        f'<option value="{escape(key)}"{" selected" if key == current else ""}>{escape(label)}</option>'
        for key, label in choices.items()
    )


def hidden(fields):
    return "".join(f'<input type="hidden" name="{escape(key)}" value="{escape(str(value))}">'
                   for key, value in fields.items() if value)


def local_time(value):
    parsed = datetime.fromisoformat(value)
    return parsed.astimezone(ZoneInfo("America/New_York")) if parsed.tzinfo else parsed


def day(value, inclusive_end=False):
    parsed = local_time(value).date()
    if inclusive_end:
        parsed -= timedelta(days=1)
    return f"{parsed:%b} {parsed.day}, {parsed.year}"


def layout(title, active, body, window=""):
    nav = " ".join(link(target, name, aria_current="page" if active == name else None)
                   for target, name in (("/", "Cases"), ("/data", "Data & results")))
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} | NYC Signal Review</title>
  <link rel="stylesheet" href="/styles.css">
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>
  <header class="site">
    <div class="frame">
      <a class="brand" href="/">NYC Signal Review</a>
      <nav aria-label="Pages">{nav}</nav>{window}
    </div>
  </header>
  <main class="frame" id="main" tabindex="-1">{body}</main>
</body>
</html>"""


def table(headers, rows):
    heading = "".join(f'<th scope="col">{escape(name)}</th>' for name in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table-wrap"><table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table></div>'


def pagination(data, params, page_key, name, fragment=""):
    page = data["page"]
    last = max(1, (data["total"] + data["page_size"] - 1) // data["page_size"])
    if page == last == 1:
        return ""
    previous = (link(href(params, **{page_key: page - 1}) + fragment, "Previous",
                     aria_label=f"Previous {name} page") if page > 1 else "")
    following = (link(href(params, **{page_key: page + 1}) + fragment, "Next",
                      aria_label=f"Next {name} page") if page < last else "")
    return (f'<nav class="pagination" aria-label="{name.title()} pages">'
            f'{previous}<span>Page {page:,} of {last:,}</span>{following}</nav>')


def queue_panel(queue, params):
    rows = []
    for item in queue["items"]:
        target = href(params, case=item["id"], view=None, kind=None, events=None) + "#case"
        state = item.get("review_state") or LOCATION_STATES[item["state"]]
        counts = (f'{item["complaints"]:,} complaints · {item["collisions"]:,} collisions'
                  if item["state"] != "archived" else "Saved notes available")
        current = ' aria-current="true"' if item["id"] == params.get("case") else ""
        rows.append(f'<li><a class="queue-row" href="{escape(target)}"{current}>'
                    f'<strong>{escape(item["label"])}</strong><span>{escape(state)}</span>'
                    f'<small>{counts}</small></a></li>')
    entries = "<ul>" + "".join(rows) + "</ul>" if rows else "<p>No cases match this search.</p>"
    return f"""<aside class="card queue" aria-labelledby="queue-heading">
  <h2 id="queue-heading">Find a case</h2>
  <form action="/" method="get" class="search">
    <label for="q">Street, case ID, or source ID</label>
    <input id="q" name="q" type="search" maxlength="120" placeholder="e.g. Spring Street" value="{escape(params.get('q', ''))}">
    <label for="scope">Location evidence</label>
    <select id="scope" name="scope">{options(SCOPES, params['scope'])}</select>
    <button>Search</button>
  </form>
  <p class="muted">{queue['total']:,} cases</p>
  {entries}
  {pagination(queue, params, 'page', 'queue')}
</aside>"""


def timeline(data, params):
    kind = params.get("kind", "all")
    links = " ".join(
        link(href(params, kind=None if key == "all" else key, events=None) + "#evidence", label,
             aria_current="true" if key == kind else None)
        for key, label in EVENT_FILTERS.items()
    )
    events = []
    for event in data["timeline"]["items"]:
        fields = "".join(f"<dt>{escape(field['label'])}</dt><dd>{escape(str(field['value']))}</dd>"
                         for field in event["fields"])
        event_type = "311 complaint" if event["kind"] == "complaint" else "NYPD collision"
        stamp = event["date"].replace("T", " ", 1)
        events.append(f"""<details class="event">
  <summary><span class="event-type">{event_type}</span> <strong>{escape(event['description'])}</strong>
    <time datetime="{escape(event['date'])}">{escape(stamp)}</time></summary>
  <p>{link(event['source'], 'View source record ' + event['id'])}</p>
  {f'<dl>{fields}</dl>' if fields else ''}
</details>""")
    entries = "".join(events) or "<p>No events match this filter.</p>"
    full_export = link(f'/case/{data["location"]["id"]}/evidence.md', "Download full evidence")
    return f"""<h3 id="evidence">Reported events</h3>
<p class="muted">Dates and times are as recorded in New York. {full_export}</p>
<nav aria-label="Timeline event type" class="filters">{links}</nav>
{entries}
{pagination(data['timeline'], params, 'events', 'timeline', '#evidence')}"""


def changes_panel(data):
    change = data["week_change"]
    period = (
        f'{change["recent"]} complaints in the week starting {day(change["recent_start"])}. '
        f'{change["previous"]} in the week starting {day(change["previous_start"])} '
        f'({change["delta"]:+d}).' if change else "The snapshot covers fewer than two complete weeks."
    )
    changes = data["complaint_changes"]
    history = table(("Observed", "311 record", "Field", "Previous", "Latest"), [
        (day(item["capture"]), link(item["source"], item["source_id"]), escape(item["field"]),
         escape(item["before"] or "Unavailable"), escape(item["after"] or "Unavailable"))
        for item in changes
    ]) if changes else "<p>No 311 field changes have been observed for this case across captures.</p>"
    return f"""<h3 id="evidence">Complaint changes</h3>
<p>{period}</p>
<h3>Changes between snapshots</h3>
<p>Dates show when the workbench observed each change. Public closure dates appear on the source tickets.</p>
{history}"""


def notes_panel(data, params, token, message, draft):
    entries = data["reviews"]
    selected = draft.get("state") or (entries[0]["state"] if entries else REVIEW_STATES[0])
    rows = "".join(
        f'<article class="history-item"><strong>{escape(entry["state"])}</strong>'
        f'<time datetime="{escape(entry["created"])}">{local_time(entry["created"]):%Y-%m-%d %H:%M %Z}</time>'
        f'<p>{escape(entry["note"])}</p></article>' for entry in entries
    ) or '<p class="muted">No notes yet.</p>'
    status = f'<p class="notice" role="status">{escape(message)}</p>' if message else ""
    action = "/review" + href(params, view="notes", kind=None, events=None)[1:]
    return f"""<h3 id="evidence">Review notes</h3>
<p>Notes and review statuses are stored on this computer.</p>
{status}
<form class="review" action="{escape(action)}" method="post">
  {hidden({'token': token})}
  <label for="state">Analyst review status</label>
  <select id="state" name="state">{options({state: state for state in REVIEW_STATES}, selected)}</select>
  <label for="note">Review note</label>
  <textarea id="note" name="note" rows="4" maxlength="4000" required>{escape(draft.get('note', ''))}</textarea>
  <button>Save review</button>
</form>
<h3>Review history</h3>
{rows}"""


def case_panel(data, params, token, message, draft):
    if not data:
        hint = message or "Choose a case to inspect its source records."
        return f'<section class="card case" id="case"><p>{escape(hint)}</p></section>'
    item = data["location"]
    state = LOCATION_STATES[item["state"]]
    latest_review = (
        f' <span class="analyst">Analyst status · {escape(data["reviews"][0]["state"])}</span>'
        if data["reviews"] else ""
    )
    evidence = f'<p class="muted">{escape(item["reason"])}</p>' if item["reason"] else ""
    download = link(f'/case/{item["id"]}.md', "Download case summary", class_="download")
    change = data["week_change"]
    delta = f'{change["delta"]:+d}' if change else "–"
    months = ""
    if data["activity"]:
        counts = table(("Month", "311 complaints", "NYPD collisions"), [
            (escape(month["month"]), str(month["complaints"]), str(month["collisions"]))
            for month in data["activity"]
        ])
        months = f"<details><summary>Monthly activity</summary>{counts}</details>"
    view = params.get("view", "timeline")
    nav = " ".join(
        link(href(params, view=None if key == "timeline" else key, kind=None, events=None) + "#evidence",
             name, aria_current="page" if key == view else None)
        for key, name in CASE_VIEWS.items()
    )
    if view == "notes":
        body = notes_panel(data, params, token, message, draft)
    elif view == "changes":
        body = changes_panel(data)
    else:
        body = timeline(data, params)
    return f"""<section class="card case" id="case" aria-labelledby="case-heading">
  <header><span class="case-status">{state}</span>{latest_review}
    <h2 id="case-heading">{escape(item['label'])}</h2>
    <p class="muted">Manhattan · {escape(item['id'])}</p>
    {evidence}
    {download}
  </header>
  <dl class="counts">
    <div><dt>311 complaints</dt><dd>{item['complaints']:,}</dd></div>
    <div><dt>NYPD collisions</dt><dd>{item['collisions']:,}</dd></div>
    <div><dt>Weekly complaint change</dt><dd>{delta}</dd></div>
  </dl>
  {months}
  <nav class="tabs" aria-label="Case sections">{nav}</nav>
  {body}
</section>"""


def workbench(queue, case, params, token, window, warning="", message="", draft=None):
    notice = f'<p class="notice" role="status">{escape(warning)}</p>' if warning else ""
    body = f"""<h1>Location review</h1>
<p class="intro">Review Manhattan traffic-signal complaints alongside NYPD collision reports.</p>
{notice}
<div class="workspace">
  {queue_panel(queue, params)}
  {case_panel(case, params, token, message, draft or {})}
</div>"""
    return layout("Location review", "Cases", body, window)


def data_page(meta, evaluation, window, warning=""):
    sources = table(("Source", "Records", "Latest included event", "Portal update"), [
        (link(source["portal"], source["title"]), f'{source["record_count"]:,}',
         day(source["last_record"]), day(source["published_at"])) for source in meta["sources"]
    ])
    quality = meta["quality"]
    matching = table(("Records", "Grouped", "Ambiguous", "Unmatched", "Unusable coordinates"), [
        (label, *(f'{quality.get(kind + "_" + part, 0):,}'
                  for part in ("matched", "ambiguous", "unmatched", "missing_or_out_of_range_coordinates")))
        for label, kind in (("311 complaints", "complaint"), ("NYPD collisions", "collision"))
    ])
    study = ""
    if evaluation:
        names = {"persistence": "Previous week", "rolling": "Eight-week collision history",
                 "complaint_change": "Collision history plus complaint change"}
        results = table(("Rule", "Collisions captured", "Eligible collision coverage", "All in-scope coverage"), [
            (names[key], f'{result["captured"]:,}', f'{result["eligible_coverage_pct"]:.2f}%',
             f'{result["all_coverage_pct"]:.2f}%') for key, result in evaluation["methods"].items()
        ])
        study = f"""<section class="card">
  <h2>Retrospective shortlist comparison</h2>
  <p>{evaluation['weeks']} test weeks from {day(evaluation['test_start'])} through
     {day(evaluation['test_end_exclusive'], inclusive_end=True)}. Each rule used the same
     {evaluation['matched_rows']:,} location-weeks and {evaluation['capacity']} locations per week.</p>
  {results}
  <p>The complaint-change rule captured fewer collisions than eight-week collision history.
     The study used the snapshot captured {day(evaluation['capture'])}.</p>
  <p>{link('/evaluation.json', 'Download weekly results')} ·
     {link('https://github.com/satviks05/datathon-2026', 'Original NYC in Motion study')}</p>
</section>"""
    notice = f'<p class="notice" role="status">{escape(warning)}</p>' if warning else ""
    body = f"""<h1>Data &amp; results</h1>
{notice}
<div class="data-sections">
<section class="card">
  <h2>Official sources</h2>
  <p>Manhattan-tagged records from {day(meta['start'])} through {day(meta['end_exclusive'], inclusive_end=True)}.
     Captured {day(meta['captured_at'])}.</p>
  {sources}
  <p>{link('/provenance.json', 'Download snapshot provenance')}</p>
</section>
<section class="card">
  <h2>Location quality</h2>
  <p>Street pairs come from the published records. A crash’s cross street can be nearby.
     Signal assets and repairs require independent verification.</p>
  {matching}
</section>
{study}
</div>"""
    return layout("Data & results", "Data & results", body, window)
