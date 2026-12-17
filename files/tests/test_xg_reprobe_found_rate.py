"""Gap 3 (17 Dec 2026): weekly xG endpoint re-probe + per-board
xG found-rate. Real xG, proxy/mirrored and APWin shadow are counted
separately and never pooled. Unavailable stays "Not publicly
available"; nothing here invents an xG value.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_honesty as bh
import run_checklist as rc
import xg_join
import xg_reprobe as xr

SAMPLE = {"event_id": "sr:match:123", "match_no": "123",
          "home_uid": "11", "away_uid": "22", "season_id": "99"}


class InventoryTest(unittest.TestCase):
    def test_inventory_is_the_reachable_free_surface_only(self):
        inv = xr.endpoint_inventory(SAMPLE)
        names = [e["name"] for e in inv]
        self.assertEqual(len(names), len(set(names)))
        for expected in ("match_info", "stats_match_form",
                         "stats_season_tables", "factscenter_event",
                         "factscenter_sport_list"):
            self.assertIn(expected, names)
        for e in inv:
            self.assertTrue(e["url"].startswith(
                ("https://stats.fn.sportradar.com/sportybet/",
                 "https://www.sportybet.com/api/ng/factsCenter/")), e)
        # deterministic: same sample, same inventory, byte for byte
        self.assertEqual(inv, xr.endpoint_inventory(SAMPLE))

    def test_missing_sample_ids_fail_closed(self):
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory({"event_id": "sr:match:1"})

    def test_crafted_sample_ids_cannot_escape_the_fixed_hosts(self):
        bad = dict(SAMPLE, match_no="../../etc/passwd")
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory(bad)
        bad = dict(SAMPLE, event_id="x&productId=99")
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory(bad)

    def test_pick_sample_is_deterministic(self):
        events = [
            {"eventId": "sr:match:9", "_match_no": 9,
             "stats": {"ids": {"season_id": 5, "home_uid": 1,
                               "away_uid": 2}}},
            {"eventId": "sr:match:3", "_match_no": 3,
             "stats": {"ids": {"season_id": 5, "home_uid": 3,
                               "away_uid": 4}}},
            {"eventId": "sr:match:1"},
        ]
        self.assertEqual(xr.pick_sample(events)["event_id"],
                         "sr:match:3")
        # events.json drops _match_no; derive it from the eventId.
        stripped = [{"eventId": "sr:match:76196436",
                     "stats": {"ids": {"season_id": 5, "home_uid": 1,
                                       "away_uid": 2}}}]
        self.assertEqual(xr.pick_sample(stripped)["match_no"],
                         "76196436")
        with self.assertRaises(xr.ProbeError):
            xr.pick_sample([{"eventId": "sr:match:1"}])


class FindXgKeysTest(unittest.TestCase):
    def test_nested_numeric_expected_goals_found(self):
        doc = {"doc": [{"data": {"match": {
            "expectedGoals": {"home": 1.4, "away": 0.8},
            "xg": 1.4, "name": "xG Stadium",
            "expected_goals_note": "not a number",
            "shots": 12}}}]}
        keys = xr.find_xg_keys(doc)
        self.assertIn("doc.data.match.expectedGoals.home", keys)
        self.assertIn("doc.data.match.xg", keys)
        self.assertFalse(any("note" in k or k.endswith(".name")
                             for k in keys))

    def test_no_xg_is_empty_not_invented(self):
        self.assertEqual(xr.find_xg_keys({"a": {"goals": 2}}), [])


class ProbeTest(unittest.TestCase):
    def test_probe_records_date_counts_rate_and_source(self):
        calls = []

        def fetch(url, timeout):
            calls.append(url)
            if "match_info" in url:
                return 200, {"doc": [{"data": {"xg": 1.2}}]}
            return 200, {"doc": [{"data": {"goals": 1}}]}

        sleeps = []
        rec = xr.probe(SAMPLE, fetch=fetch, pace_seconds=1.0,
                       sleep=sleeps.append, date="2026-12-20")
        n = len(xr.endpoint_inventory(SAMPLE))
        self.assertEqual(rec["date"], "2026-12-20")
        self.assertEqual(rec["endpoints_probed"], n)
        self.assertEqual(rec["xg_found_count"], 1)
        self.assertAlmostEqual(rec["xg_found_rate"], 1 / n, places=4)
        self.assertEqual(rec["status"], "ok")
        self.assertTrue(rec["complete"])
        self.assertIn("Sportradar", rec["source"])
        self.assertEqual(len(calls), n)
        self.assertEqual(len(sleeps), n - 1)  # paced, sequential

    def test_rate_limit_stops_and_fails_closed(self):
        calls = []

        def fetch(url, timeout):
            calls.append(url)
            return (429, None) if len(calls) == 3 else (200, {})

        rec = xr.probe(SAMPLE, fetch=fetch, pace_seconds=0,
                       sleep=lambda s: None, date="2026-12-20")
        self.assertEqual(len(calls), 3)  # no hammering past the limit
        self.assertEqual(rec["status"], "rate_limited")
        self.assertFalse(rec["complete"])

    def test_all_failures_rate_is_none_not_zero(self):
        rec = xr.probe(SAMPLE, fetch=lambda u, t: (None, None),
                       pace_seconds=0, sleep=lambda s: None,
                       date="2026-12-20")
        self.assertEqual(rec["status"], "failed")
        self.assertIsNone(rec["xg_found_rate"])
        self.assertEqual(rec["xg_found_count"], 0)

    def test_dry_run_makes_no_requests_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "rec.json")
            hist = os.path.join(d, "hist.jsonl")
            code = xr.main(["--events", _write_events(d),
                            "--out", out, "--history", hist,
                            "--dry-run"])
            self.assertEqual(code, 0)
            self.assertFalse(os.path.exists(out))
            self.assertFalse(os.path.exists(hist))

    def test_missing_events_fails_closed_no_record(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "rec.json")
            code = xr.main(["--events", os.path.join(d, "nope.json"),
                            "--out", out])
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(out))


def _write_events(folder):
    path = os.path.join(folder, "events.json")
    with open(path, "w") as f:
        json.dump([{"eventId": "sr:match:123", "_match_no": 123,
                    "stats": {"ids": {"season_id": 99, "home_uid": 11,
                                      "away_uid": 22}}}], f)
    return path


def verdict(**kw):
    base = {"eventId": "sr:match:1", "home": "A", "away": "B",
            "verdict": "SELECTION", "previews_found": 3,
            "score_breakdown": {"data": 80}}
    base.update(kw)
    return base


class FoundRateTest(unittest.TestCase):
    def board(self):
        return [
            verdict(xg={"home": 1.8, "away": 0.9, "source": "fotmob"}),
            verdict(eventId="sr:match:2",
                    xg={"home": 1.0, "away": 1.0,
                        "source": "shots proxy"}),
            verdict(eventId="sr:match:3", xg_shadow_source="APWin",
                    apwin_xg={"home": 1.1, "away": 0.7}),
            verdict(eventId="sr:match:4", xg_shadow_source="APWin"),
        ]

    def test_real_proxy_and_apwin_shadow_never_pooled(self):
        r = bh.xg_found_rate(self.board())
        self.assertEqual(r["fixtures"], 4)
        self.assertEqual(r["real"], {"found": 1, "fixtures": 4,
                                     "rate": 0.25})
        self.assertEqual(r["proxy_or_mirrored"]["found"], 1)
        self.assertEqual(r["apwin_shadow"]["found"], 2)
        self.assertEqual(r["apwin_shadow"]["label"],
                         "shadow_only_unpromoted")
        self.assertEqual(r["none"]["found"], 2)

    def test_empty_board_rate_is_none(self):
        r = bh.xg_found_rate([])
        self.assertIsNone(r["real"]["rate"])

    def test_completeness_and_text_carry_found_rate(self):
        comp = bh.data_line_completeness(self.board())
        self.assertEqual(comp["xg_found_rate"]["real"]["found"], 1)
        text = bh.render_text(bh.board_honesty_report(self.board()))
        self.assertIn("xG found 1/4 fixtures (25.0%)", text)
        self.assertIn("APWin shadow 2/4", text)
        self.assertIn("not pooled", text)


class ChecklistEvidenceTest(unittest.TestCase):
    def test_ok_evidence_quotes_percent_and_shadow_separately(self):
        xj = {"status": "ok", "coverage": {
            "verdicts": 152, "verdicts_with_xg": 0,
            "selections": 100, "selections_with_xg": 0,
            "teams_with_rows": 0, "teams_requested": 10,
            "fotmob": {"verdicts_with_xg": 0},
            "apwin_shadow": {"label": "shadow_only_unpromoted",
                             "fixtures": 152,
                             "fixtures_both_teams": 20}}}
        # 0 real xG with ok status is the existing FAIL; use 38 real.
        xj["coverage"]["verdicts_with_xg"] = 38
        status, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
        self.assertEqual(status, "PASS")
        self.assertIn("xG found 38/152 fixtures (25.0%)", ev)
        self.assertIn("APWin shadow 20/152", ev)
        self.assertIn("not pooled", ev)

    def test_failed_evidence_quotes_shadow_separately(self):
        xj = {"status": "failed",
              "freshness": {"failures": ["stale"]},
              "coverage": {"apwin_shadow": {
                  "label": "shadow_only_unpromoted", "fixtures": 152,
                  "fixtures_both_teams": 20}}}
        status, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
        self.assertEqual(status, "WARN")
        self.assertIn("xG found 0/152 fixtures (0.0%)", ev)
        self.assertIn("APWin shadow 20/152", ev)


class JoinCoverageRateTest(unittest.TestCase):
    def test_join_xg_reports_found_rate(self):
        verdicts = [{"verdict": "SELECTION"}, {"verdict": "NO_BET"}]
        cov = xg_join.join_xg(verdicts, [], source="footystats")
        self.assertEqual(cov["verdicts_with_xg_rate"], 0.0)
        self.assertEqual(cov["selections_with_xg_rate"], 0.0)

    def test_failed_coverage_apwin_shadow_rate(self):
        with tempfile.TemporaryDirectory() as d:
            vp = os.path.join(d, "verdicts.json")
            with open(vp, "w") as f:
                json.dump([{}] * 152, f)
            with open(os.path.join(d, "apwin_xg_shadow.json"),
                      "w") as f:
                json.dump({"coverage": {"fixtures": 152,
                                        "fixtures_both_teams": 20,
                                        "fixtures_any_team": 31}}, f)
            cov = xg_join._failed_coverage(d, vp)
        self.assertEqual(cov["verdicts_with_xg_rate"], 0.0)
        self.assertAlmostEqual(
            cov["apwin_shadow"]["fixtures_both_teams_rate"],
            20 / 152, places=4)


if __name__ == "__main__":
    unittest.main()
