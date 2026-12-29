"""Batch split must follow canonical acquire on placeholder ids.

Defect, 24 Dec 2026: the run-folder split script excluded every
sr:match:11111111-prefixed fixture on the stale assumption that
acquire drops them. Canonical acquire keeps a placeholder fixture
when its listing markets are priced and bindable (the shared probe
in board_presentation), so five Israel State Cup fixtures reached
story picks with no analysis verdict and the envelope held 51
verdicts against a 56 fixture universe. The split script had no
repository source, so this pins the repository script that replaces
it: priced bindable placeholders are batched, unpriced or
unbindable placeholders are excluded by name, simulated fixtures
stay excluded, early fixtures stay excluded for merge to add back,
and every fixture is accounted for exactly once.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp  # noqa: E402
import main_split_batches as msb  # noqa: E402


def fixture(event_id, ko="2026-12-24T18:00:00+01:00", **kw):
    row = {"eventId": event_id, "home": "Home FC", "away": "Away FC",
           "league": "State Cup", "ko": ko}
    row.update(kw)
    return row


PRICED = [{"name": "1X2", "outcomes": {"1": 2.10, "X": 3.20, "2": 3.40}}]
UNPRICED = [{"name": "1X2", "outcomes": {"1": 1.0, "X": 1.0, "2": 1.0}}]
INACTIVE_ONLY = [{"name": "1X2", "outcomes": {"1": 2.10},
                  "inactive_outcomes": ["1"]}]
LIST_PRICED = [{"name": "1X2", "outcomes": [
    {"desc": "1", "odds": 2.10, "isActive": 1}]}]
LIST_INACTIVE = [{"name": "1X2", "outcomes": [
    {"desc": "1", "odds": 2.10, "isActive": 0}]}]


def placeholder(suffix, markets, **kw):
    return fixture("sr:match:11111111" + suffix,
                   listing_markets=markets, **kw)


class PlaceholderSplitTest(unittest.TestCase):
    def test_five_priced_placeholders_are_batched(self):
        fixtures = [placeholder(str(4634667 + i), PRICED)
                    for i in range(5)]
        fixtures.append(fixture("sr:match:9001"))
        batches, excluded = msb.split_batches(fixtures)
        batched = [f["eventId"] for batch in batches for f in batch]
        self.assertEqual(len(batches), 6)
        self.assertEqual(sorted(batched),
                         sorted(f["eventId"] for f in fixtures))
        self.assertEqual(excluded, [])

    def test_unpriced_placeholder_excluded_named(self):
        fixtures = [placeholder("1", UNPRICED),
                    placeholder("2", INACTIVE_ONLY),
                    placeholder("3", []),
                    fixture("sr:match:9002")]
        batches, excluded = msb.split_batches(fixtures)
        batched = [f["eventId"] for batch in batches for f in batch]
        self.assertEqual(batched, ["sr:match:9002"])
        self.assertEqual(
            [(e["eventId"], e["reason_code"]) for e in excluded],
            [("sr:match:111111111", "phantom_11111111"),
             ("sr:match:111111112", "phantom_11111111"),
             ("sr:match:111111113", "phantom_11111111")])
        for record in excluded:
            self.assertTrue(record["home"])
            self.assertTrue(record["away"])

    def test_simulated_excluded_named(self):
        fixtures = [
            fixture("sr:match:9101", league="SRL International"),
            fixture("sr:match:9102", home="Arsenal Srl"),
            fixture("sr:match:9103", away="Chelsea Srl"),
            placeholder("9", PRICED, league="SRL Cup"),
            fixture("sr:match:9104"),
        ]
        batches, excluded = msb.split_batches(fixtures)
        batched = [f["eventId"] for batch in batches for f in batch]
        self.assertEqual(batched, ["sr:match:9104"])
        self.assertEqual([e["reason_code"] for e in excluded],
                         ["srl_simulated"] * 4)

    def test_early_excluded_and_counts_reconcile_universe(self):
        fixtures = [fixture("sr:match:920%d" % i,
                            ko="2026-12-24T%02d:00:00+01:00" % (9 + i))
                    for i in range(7)]
        fixtures.append(placeholder("7", PRICED,
                                    ko="2026-12-24T18:00:00+01:00"))
        fixtures.append(placeholder("8", UNPRICED))
        fixtures.append(fixture("sr:match:9299", league="SRL League"))
        early_ids = {"sr:match:9200", "sr:match:9201",
                     "sr:match:not-in-universe"}
        batches, excluded = msb.split_batches(fixtures, early_ids)
        batched = [f["eventId"] for batch in batches for f in batch]
        excluded_ids = [e["eventId"] for e in excluded]
        self.assertEqual(len(batched) + len(excluded_ids),
                         len(fixtures))
        self.assertEqual(sorted(batched + excluded_ids),
                         sorted(f["eventId"] for f in fixtures))
        self.assertEqual(
            {e["eventId"]: e["reason_code"] for e in excluded},
            {"sr:match:9200": "early_pass",
             "sr:match:9201": "early_pass",
             "sr:match:111111118": "phantom_11111111",
             "sr:match:9299": "srl_simulated"})
        self.assertIn("sr:match:111111117", batched)

    def test_sorted_kickoff_then_event_id_chunked_six(self):
        fixtures = [
            fixture("sr:match:9303", ko="2026-12-24T20:00:00+01:00"),
            fixture("sr:match:9302", ko="2026-12-24T18:00:00+01:00"),
            fixture("sr:match:9301", ko="2026-12-24T18:00:00+01:00"),
        ] + [fixture("sr:match:94%02d" % i,
                     ko="2026-12-24T21:00:00+01:00")
             for i in range(9)]
        batches, excluded = msb.split_batches(fixtures)
        self.assertEqual(excluded, [])
        self.assertEqual([len(b) for b in batches], [2, 2, 2, 2, 2, 2])
        flat = [f["eventId"] for batch in batches for f in batch]
        self.assertEqual(flat[:3], ["sr:match:9301", "sr:match:9302",
                                    "sr:match:9303"])

    def test_placeholder_rule_agrees_with_canonical_probe(self):
        shapes = [PRICED, UNPRICED, INACTIVE_ONLY, LIST_PRICED,
                  LIST_INACTIVE, [], None]
        for markets in shapes:
            row = placeholder("5", markets)
            self.assertEqual(msb.placeholder_bindable(row),
                             bp.placeholder_markets_bind(row),
                             repr(markets))
            self.assertEqual(msb._fallback_bindable_count(row),
                             bp.bindable_market_count(row),
                             repr(markets))
        stamped = placeholder("6", [], placeholder_markets_bind=True,
                              placeholder_bindable_markets=4)
        self.assertTrue(msb.placeholder_bindable(stamped))
        self.assertEqual(msb._fallback_bindable_count(stamped),
                         bp.bindable_market_count(stamped))

    def test_main_writes_batch_files_and_reconciles(self):
        fixtures = [placeholder(str(4634667 + i), PRICED)
                    for i in range(5)]
        fixtures += [fixture("sr:match:95%02d" % i) for i in range(49)]
        fixtures += [fixture("sr:match:9601"), fixture("sr:match:9602")]
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "fixtures.json"), "w") as fh:
                json.dump({"fixtures": fixtures}, fh)
            with open(os.path.join(run, "early_verdicts.json"),
                      "w") as fh:
                json.dump({"verdicts": [
                    {"eventId": "sr:match:9601"},
                    {"eventId": "sr:match:9602"}]}, fh)
            provenance = {
                "basis":
                    "empty_pack_provenance_zero_acquired_fixtures",
                "proven_empty": True,
                "board_date": "2026-12-24",
                "generation_id": "gen1", "fixture_count": 0,
                "total_queries": 0, "task_count": 0}
            with open(os.path.join(
                    run, "aimode_enrichment_census.json"),
                    "w") as fh:
                json.dump({
                    "board_date": "2026-12-24",
                    "generation_id": "gen1", "queried": 0,
                    "consumed": 0, "unavailable": 0,
                    "expired": 0, "pending": 0,
                    "stop_reason": None,
                    "structured_present": [],
                    "acquired_fixture_count": 0,
                    "acquired_fixture_coverage": dict(provenance),
                    "empty_pack_provenance": dict(provenance)}, fh)
            with open(os.path.join(
                    run, "aimode_owner_job.json"), "w") as fh:
                json.dump({"board_date": "2026-12-24",
                           "generation_id": "gen1",
                           "tasks": []}, fh)
            with open(os.path.join(
                    run, "aimode_owner_answers.json"), "w") as fh:
                json.dump({}, fh)
            summary = msb.main(run)
            self.assertEqual(summary["fixtures"], 56)
            self.assertEqual(summary["early_excluded"], 2)
            self.assertEqual(summary["main_batched"], 54)
            self.assertEqual(summary["excluded_named"], 0)
            sizes = []
            seen = []
            for i in range(1, 7):
                path = os.path.join(run, "analysis_batches",
                                    "batch_%d.json" % i)
                with open(path) as fh:
                    payload = json.load(fh)
                self.assertEqual(payload["batch"], i)
                self.assertEqual(payload["eventIds"],
                                 [r["eventId"]
                                  for r in payload["fixtures"]])
                sizes.append(len(payload["eventIds"]))
                seen += payload["eventIds"]
            self.assertEqual(sizes, [9, 9, 9, 9, 9, 9])
            self.assertEqual(len(seen), len(set(seen)))
            for i in range(5):
                self.assertIn("sr:match:11111111%d" % (4634667 + i),
                              seen)

    def test_manifest_carries_split_script_and_probe(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..",
                               "gate_modules_manifest.json")) as fh:
            manifest = json.load(fh)
        carried = set(manifest.get("modules", [])) | set(
            manifest.get("import_closure", []))
        self.assertIn("main_split_batches.py", carried)
        self.assertIn("board_presentation.py", carried)
        self.assertEqual(len(carried),
                         len(manifest.get("modules", []))
                         + len(manifest.get("import_closure", [])))


if __name__ == "__main__":
    unittest.main()
