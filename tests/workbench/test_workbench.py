import hashlib
import json
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from workbench.cases import case, queue, record_view, save_review
from workbench.evaluate import evaluate
from workbench.locations import coordinate_conflicts, reported_pair, street_key
from workbench.pages import day
from workbench.refresh import build_snapshot, fetch_period, refresh
from workbench.sources import SOURCES, source_link
from workbench.seed import pack, restore_seed
from workbench.reports import case_summary, full_report
from workbench.storage import manifest, readonly

ARCHIVE, COMPLAINT, COLLISION = SOURCES
CAPTURE = "2026-01-01T00:00:00+00:00"
START = date(2022, 1, 3)
END = date(2023, 1, 23)


def complaint(key, day, first="BROADWAY", second="WEST 42 STREET", status="Open"):
    return {"unique_key": key, "created_date": day + "T13:45:00.000",
            "complaint_type": "Traffic Signal Condition", "borough": "MANHATTAN",
            "descriptor": "Pedestrian Signal", "status": status,
            "intersection_street_1": first, "intersection_street_2": second,
            "cross_street_1": "AVENUE OF THE AMERICAS", "latitude": "40.756", "longitude": "-73.986"}


def collision(key, day, first="W 42 ST", second="BROADWAY", harmed=1, coords=(40.756, -73.986)):
    return {"collision_id": key, "crash_date": day + "T00:00:00.000", "crash_time": "9:05",
            "borough": "MANHATTAN", "on_street_name": first, "cross_street_name": second,
            "number_of_persons_injured": str(harmed), "number_of_persons_killed": "0",
            "latitude": str(coords[0]), "longitude": str(coords[1])}


def inputs(complaints, collisions):
    return [(COMPLAINT, complaints, CAPTURE), (COLLISION, collisions, CAPTURE)]


class LocationChecks(unittest.TestCase):
    def test_dates_use_new_york_for_publisher_timestamps(self):
        self.assertEqual(day("2026-12-02T02:45:10+00:00"), "Dec 1, 2026")
        self.assertEqual(day("2026-12-01", inclusive_end=True), "Nov 30, 2026")

    def test_normalized_pair_uses_explicit_source_fields(self):
        one = reported_pair(complaint("1", "2022-01-03", second="42ND STREET WEST"), "complaint")
        two = reported_pair(collision("c", "2022-01-03"), "collision")
        self.assertEqual(one[1], two[1])
        self.assertEqual(one[2], "BROADWAY & 42ND STREET WEST")
        self.assertNotEqual(street_key("E 42 ST"), street_key("W 42 ST"))

    def test_ambiguity_and_unmatched_are_distinct(self):
        self.assertEqual(reported_pair(complaint("1", "2022-01-03", second=""), "complaint")[0], "ambiguous")
        address = {"off_street_name": "156 E 23 ST", "latitude": "40.7", "longitude": "-74"}
        self.assertEqual(reported_pair(address, "collision")[0], "unmatched")
        self.assertTrue(coordinate_conflicts([(40.75, -74.0), (40.76, -74.0)]))
        self.assertFalse(coordinate_conflicts([(40.75, -74.0), (40.7505, -74.0)]))

    def test_source_urls_keep_opaque_ids(self):
        url = urlsplit(source_link(COLLISION.dataset, "04ab"))
        self.assertEqual(url.hostname, "data.cityofnewyork.us")
        self.assertEqual(parse_qs(url.query)["$where"], ["collision_id='04ab'"])
        self.assertIn(ARCHIVE.dataset, source_link(ARCHIVE.dataset, "01"))
        with self.assertRaises(ValueError):
            source_link(COMPLAINT.dataset, "1' OR 1=1")


class DataChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.target = self.folder / "snapshot.sqlite"
        self.notes = self.folder / "analyst.sqlite"
        self.complaints = [complaint("1", "2022-12-26")]
        self.collisions = [collision("a", "2022-12-26"), collision("b", "2023-01-02")]

    def build(self):
        return build_snapshot(self.target, inputs(self.complaints, self.collisions), START, END)

    def test_pagination_count_mismatch_and_duplicate_validation(self):
        count = [{"n": "2"}]
        fake = (count, self.complaints, count, self.complaints)
        with patch("workbench.refresh.PAGE_SIZE", 2):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                fetch_period(COMPLAINT, START, END, side_effect_request(fake))
        duplicate_rows = self.complaints * 2
        duplicate = (count, duplicate_rows, count, duplicate_rows)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            fetch_period(COMPLAINT, START, END, side_effect_request(duplicate))
        out_of_scope = ([{"n": "1"}], [{**self.complaints[0], "borough": "QUEENS"}])
        with self.assertRaisesRegex(ValueError, "out-of-scope"):
            fetch_period(COMPLAINT, START, END, side_effect_request(out_of_scope))

    def test_fetch_restarts_period_when_a_cached_page_disagrees(self):
        rows = self.complaints + [complaint("2", "2022-12-27"), complaint("3", "2022-12-28")]
        count = [{"n": "3", "latest": rows[-1]["created_date"]}]
        responses = iter((count, rows[:2], [], count, rows[:2], rows[2:]))
        queries = []

        def request(url):
            queries.append(parse_qs(urlsplit(url).query))
            return next(responses)

        with patch("workbench.refresh.PAGE_SIZE", 2):
            self.assertEqual(fetch_period(COMPLAINT, START, END, request), rows)
        self.assertEqual([query["$offset"][0] for query in queries if "$offset" in query],
                         ["0", "2", "0", "2"])
        self.assertEqual(queries[-1]["$order"], ["created_date ASC,unique_key ASC"])

    def test_reconcile_rejects_coherently_stale_pages_for_the_latest_interval(self):
        rows = self.complaints + [complaint("2", "2022-12-27")]
        old = [{"n": "1", "latest": rows[0]["created_date"]}]
        new = [{"n": "2", "latest": rows[1]["created_date"]}]
        replies = (old, rows[:1], new, new, rows, new)
        self.assertEqual(fetch_period(COMPLAINT, START, END, side_effect_request(replies),
                                      reconcile=True), rows)

    def test_portable_bundle_restores_the_same_records_and_manifest(self):
        self.build()
        archive = self.folder / "source.zip"
        unpacked = self.folder / "restored.sqlite"
        pack(self.target, archive)
        with patch("workbench.seed.SEED", archive):
            restore_seed(unpacked)
        with closing(readonly(self.target)) as original, closing(readonly(unpacked)) as restored:
            self.assertEqual(manifest(original), manifest(restored))
            self.assertEqual(list(original.execute("SELECT * FROM event ORDER BY source_id")),
                             list(restored.execute("SELECT * FROM event ORDER BY source_id")))
        with patch("workbench.seed.SEED", archive):
            archive.write_bytes(b"invalid")
            restore_seed(unpacked)
        with closing(readonly(unpacked)) as restored:
            self.assertEqual(restored.execute("SELECT COUNT(*) FROM event").fetchone()[0], 3)

    def test_failed_refresh_preserves_exact_snapshot_and_notes(self):
        before = self.build()
        checksum = hashlib.sha256(self.target.read_bytes()).hexdigest()
        with patch("workbench.refresh.download", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                refresh(self.folder, START, END)
        self.assertEqual(checksum, hashlib.sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual(json.loads((self.folder / "refresh-attempt.json").read_text())["state"], "failed")
        with self.assertRaisesRegex(ValueError, "shorten"):
            build_snapshot(self.target, inputs(self.complaints, self.collisions), START, date(2023, 1, 9))
        with closing(readonly(self.target)) as database:
            self.assertEqual(manifest(database), before)
        save_review(self.notes, "mn-test", "Example", "In review", "Pending")
        self.assertNotIn(b"Pending", self.target.read_bytes())

    def test_review_history_source_differences_and_export(self):
        self.build()
        with closing(readonly(self.target)) as database:
            item = queue(database, self.notes, "overlap", "W 42 ST", 1)["items"][0]
            self.assertEqual(case(database, self.notes, item["id"])["reviews"], [])
            self.assertEqual(queue(database, self.notes, "overlap", "b", 1)["items"][0]["id"], item["id"])
        save_review(self.notes, item["id"], item["label"], "In review", "Check source A")
        save_review(self.notes, item["id"], item["label"], "Deferred", "Follow up")
        self.complaints[0]["status"] = "Closed"
        with patch("workbench.refresh.utc_now", return_value="2026-01-02T00:00:00+00:00"):
            self.assertEqual(self.build()["new_complaint_field_changes"], 1)
        with closing(readonly(self.target)) as database:
            evidence = case(database, self.notes, item["id"], full=True)
            self.assertEqual(queue(database, self.notes, "saved", "", 1)["total"], 1)
        self.assertEqual([entry["state"] for entry in evidence["reviews"]], ["Deferred", "In review"])
        change = evidence["complaint_changes"][0]
        self.assertEqual((change["before"], change["after"]), ("Open", "Closed"))
        public = [item for item in evidence["timeline"]["items"] if item["kind"] == "complaint"][0]
        self.assertEqual(public["status"], "Closed")
        self.assertIn("311 provides no severity field", public["severity"])
        self.assertIn("Injury recorded", evidence["timeline"]["items"][0]["severity"])
        output = full_report(evidence)
        for expected in ("Check source A", "Public ticket status: Closed", "NYC Open Data b",
                         "## Local analyst review history", "## Complaint volume and observed changes"):
            self.assertIn(expected, output)
        handoff = case_summary(evidence)
        for expected in ("Follow up", "Public ticket status: Closed", "1 injured", "Up to 3 recent records per source"):
            self.assertIn(expected, handoff)
        self.assertLess(len(handoff), len(output))

    def test_conflict_retains_individual_rows_and_labels(self):
        self.collisions += [collision("c", "2023-01-03", coords=(40.77, -74.0)),
                            collision("d", "2023-01-03", first="", second="")]
        self.assertEqual(self.build()["quality"]["conflicting_pairs"], 1)
        with closing(readonly(self.target)) as database:
            self.assertEqual(queue(database, self.notes, "ambiguous", "", 1)["total"], 4)
            self.assertEqual(queue(database, self.notes, "unmatched", "collision-d", 1)["total"], 1)

    def test_evaluation_freezes_geography_and_uses_only_past_counts(self):
        self.collisions += [
            collision("future-a", "2023-01-09", coords=(40.78, -74)),
            collision("new-pair", "2023-01-02", first="6 AVE", second="W 4 ST"),
        ]
        self.build()
        with closing(readonly(self.target)) as database:
            results = evaluate(database, capacity=1)
        self.assertEqual(results["locations"], 1)
        self.assertEqual(results["matched_rows"], 3)
        self.assertEqual(results["eligible_collisions"], 2)
        self.assertEqual(results["all_collisions"], 3)
        self.assertEqual(results["weekly"][0]["captured"], {key: 1 for key in results["methods"]})
        self.assertEqual(results["weekly"][1]["captured"], {key: 1 for key in results["methods"]})
        self.assertEqual(results["weekly"][2]["captured"], {key: 0 for key in results["methods"]})

    def test_shortlist_does_not_use_target_week_outcomes_as_inputs(self):
        other = {"first": "6 AVE", "second": "W 4 ST"}
        self.collisions += [
            collision("other-history", "2022-12-12", **other),
            *[collision(f"other-target-{n}", "2023-01-02", **other) for n in range(9)],
        ]
        self.build()
        with closing(readonly(self.target)) as database:
            results = evaluate(database, capacity=1)
        first = results["weekly"][0]
        self.assertEqual(first["eligible_collisions"], 10)
        self.assertEqual(first["matched_rows"], 2)
        self.assertEqual(first["captured"]["persistence"], 1)
        self.assertEqual(first["captured"]["complaint_change"], 1)

    def test_severity_null_and_zero_are_distinguished(self):
        row = {"kind": "collision", "source_id": "1", "dataset": COLLISION.dataset, "occurred": "2023-01-06"}
        self.assertEqual(record_view({**row, "data": '{"number_of_persons_injured":"0"}'})["severity"],
                         "Severity unavailable")
        self.assertIn("Zero persons", record_view({**row, "data": '{"number_of_persons_injured":"0",'
                                                 '"number_of_persons_killed":"0"}'})["severity"])


def side_effect_request(responses):
    answers = iter(responses)
    return lambda _: next(answers)


if __name__ == "__main__":
    unittest.main()
