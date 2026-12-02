"""Chromium smoke test for the real workbench and its bundled official snapshot."""

import argparse
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from workbench.serve import make_server


def check(browser, url, screenshots):
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.get_by_role("heading", name="Location review")).to_be_visible()
    expect(page.get_by_text("Recent evidence window").or_(page.get_by_text("Older evidence window"))).to_be_visible()
    expect(page.locator(".case-head h2")).to_be_visible(timeout=30_000)
    expect(page.get_by_role("heading", name="Monthly activity")).to_be_visible()
    case_title = page.locator(".case-head h2").inner_text()
    case_id = parse_qs(urlsplit(page.url).query)["case"][0]
    if screenshots:
        page.screenshot(path=screenshots / "workbench-desktop.png")
    page.get_by_label("Timeline event type").select_option("complaint")
    expect(page.locator(".event .type").first).to_have_text("311 complaint")
    page.locator(".event summary").first.click()
    expect(page.get_by_text("Public ticket status", exact=True).first).to_be_visible()
    source = page.get_by_role("link", name="View source record").first
    expect(source).to_be_visible()
    assert urlsplit(source.get_attribute("href")).hostname == "data.cityofnewyork.us"
    page.get_by_label("Timeline event type").select_option("collision")
    expect(page.locator(".event .type").first).to_have_text("NYPD collision")
    page.locator(".event summary").first.click()
    expect(page.get_by_text("Persons injured", exact=True).first).to_be_visible()
    if page.get_by_role("button", name="Next timeline page").count():
        page.get_by_role("button", name="Next timeline page").click()
        expect(page.get_by_role("button", name="Previous timeline page")).to_be_enabled()
    page.get_by_role("button", name="Complaint changes").click()
    expect(page.get_by_role("heading", name="Changes between 311 snapshots")).to_be_visible()
    page.get_by_role("button", name="Review notes").click()
    for state, note in (("In review", "Browser check: review the source street fields."),
                        ("Deferred", "<b>Browser check</b> Follow-up remains open.")):
        page.get_by_label("Analyst review status").select_option(label=state)
        page.get_by_label("Review note").fill(note)
        page.get_by_role("button", name="Save review").click()
        expect(page.get_by_text("Review saved.", exact=True)).to_be_visible()
    expect(page.locator(".history-item")).to_have_count(2)
    expect(page.get_by_text("<b>Browser check</b> Follow-up remains open.", exact=True)).to_be_visible()
    with page.expect_download() as event:
        page.get_by_role("link", name="Download case summary").click()
    download = event.value
    assert download.suggested_filename == f"{case_id}-case.md"
    report = download.path().read_text(encoding="utf-8")
    assert "## Local analyst review history" in report and "## Public evidence timeline" in report
    assert "Public ticket status" in report and "Follow-up remains open." in report
    assert "NYPD" in report or "Collision" in report
    page.reload()
    expect(page.locator(".case-head h2")).to_have_text(case_title)
    page.get_by_role("button", name="Review notes").click()
    expect(page.locator(".history-item")).to_have_count(2)
    page.get_by_label("Location evidence").select_option("saved")
    expect(page.locator(".queue-row")).to_have_count(1)
    expect(page.locator(".queue-row strong")).to_have_text(case_title)
    page.get_by_label("Location evidence").select_option("ambiguous")
    expect(page.locator(".queue-row .badge").first).to_have_text("Ambiguous location")
    page.locator(".queue-row").first.click()
    expect(page.locator(".case-head .badge").first).to_have_text("Ambiguous location")
    page.get_by_label("Location evidence").select_option("unmatched")
    expect(page.locator(".queue-row .badge").first).to_have_text("Unmatched location")
    page.get_by_label("Street, case ID, or source ID").fill("NONEXISTENT_7163")
    expect(page.get_by_text("No entries match this view.")).to_be_visible()
    page.get_by_role("button", name="Data & methods").click()
    expect(page.get_by_role("heading", name="Official sources")).to_be_visible()
    expect(page.get_by_role("heading", name="Retrospective shortlist comparison")).to_be_visible()
    expect(page.get_by_text("Eight-week collision history", exact=True)).to_be_visible()
    with page.expect_download() as event:
        page.get_by_role("link", name="Download snapshot provenance").click()
    provenance = json.loads(event.value.path().read_text(encoding="utf-8"))
    assert {item["dataset"] for item in provenance["sources"]} == {"76ig-c548", "erm2-nwe9", "h9gi-nx95"}
    if screenshots:
        page.screenshot(path=screenshots / "workbench-methods.png")
    mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    mobile.on("pageerror", lambda error: errors.append(str(error)))
    mobile.goto(url + "?case=" + case_id)
    expect(mobile.locator(".case-head h2")).to_have_text(case_title)
    assert mobile.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(mobile.get_by_role("link", name="Download case summary")).to_be_visible()
    if screenshots:
        mobile.locator(".case-head").scroll_into_view_if_needed()
        mobile.screenshot(path=screenshots / "workbench-mobile.png")
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Use an existing official snapshot in the isolated server.")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--channel", default="chrome", help="Installed Playwright browser channel.")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        path = Path(folder)
        if args.snapshot:
            os.link(args.snapshot, path / "snapshot.sqlite")
        with make_server(path, 0) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                browser = playwright.chromium.launch(channel=args.channel)
                try:
                    check(browser, f"http://127.0.0.1:{server.server_port}/", args.screenshots)
                finally:
                    browser.close()
            finally:
                server.shutdown()
                thread.join()
    print("Chromium checks passed for desktop, mobile, source evidence, reviews, and downloads.")


if __name__ == "__main__":
    main()
