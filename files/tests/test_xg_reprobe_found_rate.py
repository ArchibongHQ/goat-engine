"""Gap 3 (17 Dec 2026): weekly xG endpoint re-probe + per-board
xG found-rate. Real xG, proxy/mirrored and APWin shadow are counted
separately and never pooled. Unavailable stays "Not publicly
available"; nothing here invents an xG value.
"""
import json
import math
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
        self.assertEqual(r["apwin_shadow"]["found"], 1)  # label-only v4 excluded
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
        self.assertIn("APWin shadow 1/4", text)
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
              "coverage": {"verdicts": 152, "verdicts_with_xg": 0,
                           "verdicts_with_real_xg": 0,
                           "apwin_shadow": {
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


class ReviewerBlockersTest(unittest.TestCase):
    """PR #542 review: six fail-closed blockers, red first."""

    # 1 partial failure must not claim complete
    def test_partial_http_failure_is_incomplete_rate_over_answered(self):
        calls = []
        def fetch(url, timeout):
            calls.append(url)
            if len(calls) == 2:
                return 500, None
            return 200, {"xg": 1.2} if len(calls) == 1 else {}
        rec = xr.probe(SAMPLE, fetch=fetch, pace_seconds=0,
                       sleep=lambda s: None, date="2026-12-20")
        n = len(xr.endpoint_inventory(SAMPLE))
        self.assertFalse(rec["complete"])
        self.assertEqual(rec["status"], "incomplete")
        self.assertEqual(rec["endpoints_answered"], n - 1)
        self.assertAlmostEqual(rec["xg_found_rate"], 1 / (n - 1), places=4)
        self.assertEqual(rec["xg_found_rate_denominator"],
                         "answered_endpoints")

    def test_non_json_200_is_incomplete_and_not_answered(self):
        calls = []
        def fetch(url, timeout):
            calls.append(url)
            return (200, None) if len(calls) == 1 else (200, {})
        rec = xr.probe(SAMPLE, fetch=fetch, pace_seconds=0,
                       sleep=lambda s: None, date="2026-12-20")
        n = len(xr.endpoint_inventory(SAMPLE))
        self.assertFalse(rec["complete"])
        self.assertEqual(rec["status"], "incomplete")
        self.assertEqual(rec["endpoints_answered"], n - 1)

    def test_main_exit_3_on_partial_probe(self):
        import unittest.mock as mock
        calls = []
        def fetch(url, timeout):
            calls.append(url)
            return (503, None) if len(calls) == 1 else (200, {})
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "rec.json")
            hist = os.path.join(d, "hist.jsonl")
            with mock.patch.object(xr, "_fetch", fetch):
                code = xr.main(["--events", _write_events(d),
                                "--out", out, "--history", hist,
                                "--pace-seconds", "0"])
            self.assertEqual(code, 3)
            with open(out) as f:
                self.assertFalse(json.load(f)["complete"])

    # 2 FotMob-only real xG must not quote 0%
    def test_checklist_fotmob_only_quotes_union_not_zero(self):
        xj = {"status": "ok", "coverage": {
            "verdicts": 152, "verdicts_with_xg": 0,
            "verdicts_with_real_xg": 38,
            "selections": 100, "selections_with_xg": 0,
            "teams_with_rows": 0, "teams_requested": 10,
            "fotmob": {"verdicts": 152, "verdicts_with_xg": 38}}}
        status, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
        self.assertEqual(status, "PASS")
        self.assertIn("xG found 38/152 fixtures (25.0%)", ev)
        self.assertNotIn("xG found 0/152", ev)

    def test_checklist_legacy_no_union_fotmob_only_not_zero(self):
        xj = {"status": "ok", "coverage": {
            "verdicts": 152, "verdicts_with_xg": 0,
            "selections": 100, "selections_with_xg": 0,
            "teams_with_rows": 0, "teams_requested": 10,
            "fotmob": {"verdicts": 152, "verdicts_with_xg": 38}}}
        status, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
        self.assertNotIn("xG found 0/152 fixtures (0.0%) real", ev)
        # FootyStats 0 makes the union exact: 38 real, not 0.
        self.assertIn("xG found 38/152 fixtures (25.0%) real", ev)

    def test_checklist_legacy_both_sources_source_labelled(self):
        xj = {"status": "ok", "coverage": {
            "verdicts": 152, "verdicts_with_xg": 10,
            "selections": 100, "selections_with_xg": 5,
            "teams_with_rows": 0, "teams_requested": 10,
            "fotmob": {"verdicts": 152, "verdicts_with_xg": 38}}}
        _status, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
        self.assertIn("FootyStats xG found 10/152", ev)
        self.assertIn("FotMob xG found 38/152", ev)
        self.assertNotIn("fixtures (31.6%) real", ev)  # never pooled

    def test_union_counts_both_sources_once(self):
        vs = [
            {"verdict": "SELECTION",
             "xg": {"home": 1.0, "away": 1.0, "source": "footystats"},
             "xg_fotmob": {"home": 1.1, "away": 0.9, "source": "fotmob"}},
            {"verdict": "SELECTION",
             "xg": {"home": None, "away": None, "source": "footystats"},
             "xg_fotmob": {"home": 1.1, "away": 0.9, "source": "fotmob"}},
            {"verdict": "NO_BET",
             "xg": {"home": 1.0, "away": 1.0, "source": "footystats"}},
        ]
        u = xg_join._real_xg_union(vs)
        self.assertEqual(u["verdicts_with_real_xg"], 3)
        self.assertEqual(u["selections_with_real_xg"], 2)

    def test_join_run_fotmob_only_writes_union(self):
        date = "2026-12-17"
        with tempfile.TemporaryDirectory() as d:
            run = os.path.join(d, date); os.makedirs(run)
            def write(name, data):
                with open(os.path.join(run, name), "w") as f:
                    json.dump(data, f)
            rows = []
            for team, side in (("Arsenal", "home"), ("Chelsea", "away")):
                rows.append({
                    "home": team if side == "home" else "Opp",
                    "away": "Opp" if side == "home" else team,
                    "fixture_date": "2026-12-16",
                    "home_xg": 1.8 if side == "home" else 0.9,
                    "away_xg": 0.9 if side == "home" else 1.8,
                    "source": "fotmob", "team": team,
                    "fetched_at": "2026-12-16T23:10:00+00:00"})
            write(f"xg_prep_{date}.json",
                  {"run_date": date, "status": "ok",
                   "teams_requested": 2, "teams_with_rows": 2,
                   "stopped_early": None})
            write(f"xg_rows_{date}.json", {"rows": rows})
            write("verdicts.json", [{"eventId": "sr:match:1",
                                     "home": "Arsenal", "away": "Chelsea",
                                     "verdict": "SELECTION"}])
            code, report = xg_join.run(run, date)
        self.assertEqual(code, 0)
        cov = report["coverage"]
        self.assertEqual(cov["verdicts_with_xg"], 0)
        self.assertEqual(cov["fotmob"]["verdicts_with_xg"], 1)
        self.assertEqual(cov["verdicts_with_real_xg"], 1)
        self.assertEqual(cov["verdicts_with_real_xg_rate"], 1.0)

    # 3 redirects are not followed off the fixed hosts
    def test_redirect_handler_refuses_and_fetch_rejects_other_hosts(self):
        handler = xr._NoRedirect()
        self.assertIsNone(handler.redirect_request(
            None, None, 302, "Found", {}, "https://evil.example/x"))
        self.assertEqual(xr._fetch("https://evil.example/x", 1),
                         (None, None))
        self.assertEqual(
            xr._fetch("http://stats.fn.sportradar.com/x", 1), (None, None))

    def test_fetch_302_is_status_not_followed_body(self):
        import unittest.mock as mock
        import urllib.error
        err = urllib.error.HTTPError(
            "https://www.sportybet.com/x", 302, "Found",
            {"Location": "https://evil.example/"}, None)
        opener = mock.Mock()
        opener.open.side_effect = err
        with mock.patch.object(xr, "_OPENER", opener):
            status, doc = xr._fetch(
                "https://www.sportybet.com/api/ng/factsCenter/x", 1)
        self.assertEqual((status, doc), (302, None))

    # 4 crafted id mismatch and non-ASCII digits refused
    def test_match_no_must_match_event_tail_ascii_only(self):
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory(dict(SAMPLE, match_no="999"))
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory(dict(SAMPLE, match_no="١٢٣",
                                       event_id="sr:match:١٢٣"))
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory(dict(SAMPLE, home_uid="١١"))
        with self.assertRaises(xr.ProbeError):
            xr.endpoint_inventory(dict(SAMPLE, home_uid=True))
        ev = [{"eventId": "sr:match:123", "_match_no": 999,
               "stats": {"ids": {"season_id": 5, "home_uid": 1,
                                 "away_uid": 2}}}]
        with self.assertRaises(xr.ProbeError):
            xr.pick_sample(ev)

    # 5 count range/type checks, shadow own denominator
    def _ok_xj(self, cov):
        base = {"verdicts": 152, "verdicts_with_xg": 38,
                "selections": 100, "selections_with_xg": 10,
                "teams_with_rows": 5, "teams_requested": 10,
                "fotmob": {"verdicts": 152, "verdicts_with_xg": 0}}
        base.update(cov)
        return {"status": "ok", "coverage": base}

    def test_shadow_quoted_over_its_own_denominator(self):
        xj = self._ok_xj({"apwin_shadow": {
            "label": "shadow_only_unpromoted", "fixtures": 100,
            "fixtures_both_teams": 20}})
        _s, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
        self.assertIn("APWin shadow 20/100 full fixtures (20.0%", ev)
        self.assertNotIn("APWin shadow 20/152", ev)

    def test_invalid_counts_omit_the_quote(self):
        for cov in ({"verdicts_with_real_xg": 200},
                    {"verdicts_with_real_xg": -1},
                    {"verdicts_with_real_xg": True},
                    {"verdicts_with_real_xg": 38.0},
                    {"verdicts_with_real_xg": float("nan")},
                    {"verdicts": True},
                    {"verdicts": 152.0},
                    {"verdicts": float("nan")}):
            _s, ev = rc.xg_fresh_status(self._ok_xj(cov), None,
                                        "2026-12-17")
            self.assertNotIn("fixtures (", ev, cov)
        for shadow in ({"fixtures": 100, "fixtures_both_teams": 101},
                       {"fixtures": 100, "fixtures_both_teams": -1},
                       {"fixtures": True, "fixtures_both_teams": 1},
                       {"fixtures": 100, "fixtures_both_teams": 20.0},
                       {"fixtures": float("nan"),
                        "fixtures_both_teams": 1}):
            xj = self._ok_xj({"apwin_shadow": dict(
                shadow, label="shadow_only_unpromoted")})
            _s, ev = rc.xg_fresh_status(xj, None, "2026-12-17")
            self.assertIn("xG found 38/152", ev)  # real quote survives
            self.assertNotIn("APWin shadow", ev, shadow)

    def test_shadow_block_invalid_counts_become_none(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "apwin_xg_shadow.json"), "w") as f:
                json.dump({"coverage": {"fixtures": 10,
                                        "fixtures_both_teams": 99,
                                        "fixtures_any_team": True}}, f)
            block = xg_join._apwin_shadow_block(d)
        self.assertIsNone(block["fixtures_both_teams_rate"])
        self.assertIsNone(block["fixtures_both_teams"])
        self.assertIsNone(block["fixtures_any_team"])

    # 6 junk values never count as found, real or shadow
    def test_junk_real_and_shadow_values_do_not_count(self):
        junk = [True, float("nan"), float("inf"), 0, 0.0, -1.0,
                "1.2", None]
        vs = [verdict(xg={"home": j, "away": 1.0, "source": "fotmob"})
              for j in junk]
        vs.append(verdict(xg_basis="real"))  # label only
        vs.append(verdict(xg={"home": 1.0, "source": "fotmob"}))
        r = bh.xg_found_rate(vs)
        self.assertEqual(r["real"]["found"], 0)
        vs = [verdict(apwin_xg={"home": j, "away": 1.0}) for j in junk]
        vs.append(verdict(xg_shadow_source="APWin"))  # label only
        vs.append(verdict(apwin_xg="yes"))
        vs.append(verdict(apwin_xg={"home": 1.0}))
        r = bh.xg_found_rate(vs)
        self.assertEqual(r["apwin_shadow"]["found"], 0)
        good = bh.xg_found_rate([verdict(
            shadow_lambda_home=1.2, shadow_lambda_away=0.8)])
        self.assertEqual(good["apwin_shadow"]["found"], 1)

    def test_probe_junk_xg_values_do_not_count(self):
        for j in (True, float("nan"), float("inf"), 0, -0.5, "1.2"):
            self.assertEqual(xr.find_xg_keys({"xg": j}), [], j)
        keys = xr.find_xg_keys(
            {"expectedGoals": {"home": float("nan"), "away": 0.8}})
        self.assertEqual(keys, ["expectedGoals.away"])

    def test_union_junk_values_do_not_count(self):
        vs = [{"verdict": "SELECTION",
               "xg": {"home": float("nan"), "away": 1.0,
                      "source": "footystats"},
               "xg_fotmob": {"home": 0, "away": 1.0,
                             "source": "fotmob"}}]
        self.assertEqual(
            xg_join._real_xg_union(vs)["verdicts_with_real_xg"], 0)


if __name__ == "__main__":
    unittest.main()
