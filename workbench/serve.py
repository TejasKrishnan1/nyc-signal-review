"""Serve the single-user NYC Signal Review workbench on loopback."""

import argparse
import hmac
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from .cases import case, queue, save_review
from .seed import restore_seed
from .storage import ROOT, RUNTIME, REVIEW_STATES, manifest, readonly, utc_now

STATIC = Path(__file__).with_name("static")
ASSETS = {"/": ("index.html", "text/html"), "/styles.css": ("styles.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
CASE_URL = re.compile(r"/api/cases/([A-Za-z0-9_-]{1,112})(/export|/review)?")
EVALUATION = ROOT / "data" / "workbench" / "evaluation.json"


def freshness(meta):
    today = datetime.now(ZoneInfo("America/New_York")).date()
    days = (today - date.fromisoformat(meta["end_exclusive"])).days
    return {"days_since_window_end": days, "state": "stale" if days > 62 else "recent"}


def summary(data):
    def plain(value):
        return re.sub(r"([\\`*_{}\[\]<>#|])", r"\\\1", str(value)).replace("\r", " ").replace("\n", " ")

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


class Handler(BaseHTTPRequestHandler):
    server_version = "NYCSignalReview"

    def send_body(self, status, body, mime="application/json", filename=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def one(self, key, default):
        return self.query.get(key, [default])[0]

    def page(self):
        page = int(self.one("page", "1"))
        if not 1 <= page <= 100_000:
            raise ValueError("Page is outside the supported range.")
        return page

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch(write=True)

    def dispatch(self, write=False):
        # Reject non-loopback Host values to prevent DNS rebinding against the local review store.
        expected = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") not in {expected, f"localhost:{self.server.server_port}"}:
            self.send_body(HTTPStatus.FORBIDDEN, {"error": "Open the workbench using its loopback URL."})
            return
        target = urlsplit(self.path)
        self.query = parse_qs(target.query)
        try:
            if not write and target.path in ASSETS:
                file, mime = ASSETS[target.path]
                self.send_body(HTTPStatus.OK, (STATIC / file).read_bytes(), mime)
            elif target.path == "/api/info" and not write:
                self.info()
            elif target.path == "/api/manifest" and not write:
                with closing(readonly(self.server.snapshot)) as database:
                    data = manifest(database)
                self.send_body(HTTPStatus.OK, data, filename="nyc-snapshot-provenance.json")
            elif target.path == "/api/locations" and not write:
                with closing(readonly(self.server.snapshot)) as database:
                    result = queue(database, self.server.notes, self.one("scope", "overlap"),
                                   self.one("q", "")[:120], self.page())
                self.send_body(HTTPStatus.OK, result)
            elif match := CASE_URL.fullmatch(target.path):
                self.case_route(*match.groups(), write=write)
            else:
                self.send_body(HTTPStatus.NOT_FOUND, {"error": "Page or endpoint not found."})
        except (ValueError, UnicodeError) as exc:
            self.send_body(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except (OSError, sqlite3.Error) as exc:
            self.log_error("%s", exc)
            self.send_body(HTTPStatus.SERVICE_UNAVAILABLE,
                           {"error": "Evidence is unavailable. Check the local snapshot or run the refresh."})

    def info(self):
        result = {"states": REVIEW_STATES, "review_token": self.server.token, "snapshot": None,
                  "attempt": None, "evaluation": None}
        if self.server.snapshot.is_file():
            with closing(readonly(self.server.snapshot)) as database:
                result["snapshot"] = manifest(database)
            result["freshness"] = freshness(result["snapshot"])
        if self.server.attempt.is_file():
            result["attempt"] = json.loads(self.server.attempt.read_text(encoding="utf-8"))
        if EVALUATION.is_file():
            result["evaluation"] = json.loads(EVALUATION.read_text(encoding="utf-8"))
            result["evaluation"].pop("weekly")
        self.send_body(HTTPStatus.OK, result)

    def case_route(self, identifier, action, write):
        if (write and action != "/review") or (not write and action == "/review"):
            self.send_body(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Unsupported case operation."})
            return
        with closing(readonly(self.server.snapshot)) as database:
            if action == "/export":
                data = case(database, self.server.notes, identifier, full=True)
            else:
                data = case(database, self.server.notes, identifier, self.one("kind", "all"), self.page())
        if data is None:
            self.send_body(HTTPStatus.NOT_FOUND, {"error": "This case ID does not exist in the current snapshot."})
        elif write:
            self.write_review(identifier, data["location"]["label"])
        elif action == "/export":
            self.send_body(HTTPStatus.OK, summary(data), "text/markdown", f"{identifier}-case.md")
        else:
            self.send_body(HTTPStatus.OK, data)

    def write_review(self, identifier, label):
        if not hmac.compare_digest(self.headers.get("X-Review-Token", ""), self.server.token):
            self.send_body(HTTPStatus.FORBIDDEN, {"error": "Reload the workbench before saving the note."})
            return
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 32_000 or self.headers.get_content_type() != "application/json":
            raise ValueError("Invalid review request.")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Invalid review request.")
        history = save_review(self.server.notes, identifier, label, body.get("state"), body.get("note"))
        self.send_body(HTTPStatus.CREATED, {"reviews": history})


def make_server(folder, port):
    snapshot = folder / "snapshot.sqlite"
    restore_seed(snapshot)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.snapshot = snapshot
    server.notes = folder / "analyst.sqlite"
    server.attempt = folder / "refresh-attempt.json"
    server.token = secrets.token_urlsafe(32)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=RUNTIME)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with make_server(args.directory, args.port) as server:
        print(f"NYC Signal Review · http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
