"""Serve the single-user NYC Signal Review workbench on loopback."""

import argparse
import hmac
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, datetime
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from . import pages
from .cases import case, find_reference, queue, save_review
from .seed import restore_seed
from .storage import ROOT, RUNTIME, manifest, readonly, utc_now

CSS = Path(__file__).with_name("static") / "styles.css"
EVALUATION = ROOT / "data" / "workbench" / "evaluation.json"
CASE_ID = r"[A-Za-z0-9_-]{1,112}"
CASE_DOWNLOAD = re.compile(rf"/case/({CASE_ID})\.md|/api/cases/({CASE_ID})/export")


def window_label(meta):
    today = datetime.now(ZoneInfo("America/New_York")).date()
    days = (today - date.fromisoformat(meta["end_exclusive"])).days
    stale = " · older snapshot" if days > 62 else ""
    through = pages.day(meta["end_exclusive"], inclusive_end=True)
    return f'<span class="window">Records through {through}{stale}</span>'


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

    def send_body(self, status, body, mime="text/html", filename=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; "
                         "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def local_request(self):
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") in hosts:
            return True
        self.problem(HTTPStatus.FORBIDDEN, "Open the workbench using its loopback URL.")
        return False

    def problem(self, status, message):
        self.send_body(status, pages.layout("NYC Signal Review", "Cases", f"<p>{escape(message)}</p>"))

    def read_path(self):
        target = urlsplit(self.path)
        self.query = parse_qs(target.query)
        return target.path

    def first(self, key, default=""):
        return self.query.get(key, [default])[0]

    def browse_params(self):
        params = {"scope": self.first("scope", "overlap"), "q": self.first("q")[:120].strip()}
        for key, choices in (("scope", pages.SCOPES), ("view", pages.CASE_VIEWS), ("kind", pages.EVENT_FILTERS)):
            value = self.first(key)
            if value:
                if value not in choices:
                    raise ValueError(f"Unknown {key} filter.")
                params[key] = value
        for key in ("page", "events"):
            if value := self.first(key):
                number = int(value)
                if not 1 <= number <= 100_000:
                    raise ValueError("Page number is outside the supported range.")
                params[key] = number
        if identifier := self.first("case"):
            if not re.fullmatch(CASE_ID, identifier):
                raise ValueError("Invalid case ID.")
            params["case"] = identifier
        return params

    def warning(self):
        if self.server.attempt.is_file():
            attempt = json.loads(self.server.attempt.read_text(encoding="utf-8"))
            if attempt.get("state") == "failed":
                return "The last refresh failed. The previous snapshot is still available."
        return ""

    def do_GET(self):
        if not self.local_request():
            return
        path = self.read_path()
        try:
            if path == "/styles.css":
                self.send_body(HTTPStatus.OK, CSS.read_bytes(), "text/css")
            elif path == "/evaluation.json" and EVALUATION.is_file():
                self.send_body(HTTPStatus.OK, EVALUATION.read_bytes(), "application/json", "weekly-results.json")
            elif path in {"/", "/data", "/provenance.json"} or CASE_DOWNLOAD.fullmatch(path):
                self.read_evidence(path)
            else:
                self.problem(HTTPStatus.NOT_FOUND, "Page not found.")
        except ValueError as exc:
            self.problem(HTTPStatus.BAD_REQUEST, str(exc))
        except (OSError, sqlite3.Error) as exc:
            self.log_error("%s", exc)
            self.problem(HTTPStatus.SERVICE_UNAVAILABLE, "The local snapshot could not be read.")

    def read_evidence(self, path):
        if not self.server.snapshot.is_file():
            self.problem(HTTPStatus.SERVICE_UNAVAILABLE,
                         "Run python -m workbench.refresh to download evidence, then reload.")
            return
        with closing(readonly(self.server.snapshot)) as database:
            if path == "/":
                self.show_workbench(database, self.browse_params())
            elif path == "/data":
                meta = manifest(database)
                evaluation = json.loads(EVALUATION.read_text(encoding="utf-8")) if EVALUATION.is_file() else None
                body = pages.data_page(meta, evaluation, window_label(meta), self.warning())
                self.send_body(HTTPStatus.OK, body)
            elif path == "/provenance.json":
                report = json.dumps(manifest(database), indent=2, ensure_ascii=False) + "\n"
                self.send_body(HTTPStatus.OK, report, "application/json", "nyc-snapshot-provenance.json")
            else:
                identifier = next(group for group in CASE_DOWNLOAD.fullmatch(path).groups() if group)
                data = case(database, self.server.notes, identifier, full=True)
                if data:
                    self.send_body(HTTPStatus.OK, summary(data), "text/markdown", f"{identifier}-case.md")
                else:
                    self.problem(HTTPStatus.NOT_FOUND, "Case not found.")

    def show_workbench(self, database, params, status=HTTPStatus.OK, message="", draft=None):
        identifier = params.get("case")
        if not identifier and params["scope"] in {"overlap", "all"}:
            identifier = find_reference(database, params["q"])
            if identifier:
                params = params | {"scope": "all", "case": identifier}
        entries = queue(database, self.server.notes, params["scope"], params["q"], params.get("page", 1))
        if not identifier and entries["items"]:
            identifier = entries["items"][0]["id"]
        data = case(database, self.server.notes, identifier, params.get("kind", "all"),
                    params.get("events", 1)) if identifier else None
        if identifier and data is None:
            message = "This case is unavailable in the current snapshot."
            status = HTTPStatus.NOT_FOUND
        if not message and self.first("saved") == "1" and data and data["reviews"]:
            message = "Review saved."
        body = pages.workbench(entries, data, params | {"case": identifier}, self.server.token,
                               window_label(manifest(database)), self.warning(), message, draft)
        self.send_body(status, body)

    def do_POST(self):
        if not self.local_request():
            return
        if self.read_path() != "/review":
            self.problem(HTTPStatus.NOT_FOUND, "Page not found.")
            return
        try:
            self.submit_review()
        except ValueError as exc:
            self.problem(HTTPStatus.BAD_REQUEST, str(exc))
        except (OSError, sqlite3.Error) as exc:
            self.log_error("%s", exc)
            self.problem(HTTPStatus.SERVICE_UNAVAILABLE, "The review could not be saved.")

    def submit_review(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 64_000 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
            raise ValueError("Invalid review form.")
        form = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=5)
        if not hmac.compare_digest(form.get("token", [""])[0], self.server.token):
            self.problem(HTTPStatus.FORBIDDEN, "Reload the case before submitting a review.")
            return
        params = self.browse_params() | {"view": "notes"}
        identifier = params.get("case")
        if not identifier:
            raise ValueError("Choose a case before submitting a review.")
        draft = {key: form.get(key, [""])[0] for key in ("state", "note")}
        with closing(readonly(self.server.snapshot)) as database:
            data = case(database, self.server.notes, identifier)
            if data is None:
                self.problem(HTTPStatus.NOT_FOUND, "Case not found.")
                return
            try:
                save_review(self.server.notes, identifier, data["location"]["label"], **draft)
            except ValueError as exc:
                self.show_workbench(database, params, HTTPStatus.BAD_REQUEST, str(exc), draft)
                return
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", pages.href(params, saved=1) + "#evidence")
        self.send_header("Content-Length", "0")
        self.end_headers()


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
