#!/usr/bin/env python3
"""Unit tests for the xG morning join + freshness gate (files/xg_join.py).

No live calls: every test builds its run folder in a temp dir with
synthetic manifests, rows, and verdicts.

Run (from files/):  python3 tests/test_xg_join.py
or:  python3 -m unittest tests.test_xg_join
"""
import copy
import json
import os
import sys
import tempfile
import unittest

# xg_join.py lives in files/, one level up from this test file.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import xg_join

RUN_DATE = "2026-12-09"
FETCHED = "2026-12-08T23:10:00+00:00"


def rows_for(home_team="Arsenal", away_team="Chelsea"):
    """Team-mode rows: 5 recent matches per team, FootyStats source."""
    rows = []
    for team, side in ((home_team, "home"), (away_team, "away")):
        for i in range(5):
            rows.append({
                "home": team if side == "home" else "Opponent %d" % i,
                "away": "Opponent %d" % i if side == "home" else team,
                "fixture_date": "2026-12-0%d" % (i + 1),
                "score_home": 2, "score_away": 1,
                "home_xg": 1.8 if side == "home" else 0.9,
                "away_xg": 0.9 if side == "home" else 1.8,
                "source": "footystats",
                "url": "https://footystats.org/england/premier-league/x",
                "team": team,
                "fetched_at": FETCHED,
            })
    return rows


def fotmob_rows_for(home_team="Arsenal", away_team="Chelsea"):
    """Same shape, FotMob source — must never mix into a footystats join."""
    rows = copy.deepcopy(rows_for(home_team, away_team))
    for r in rows:
        r["source"] = "fotmob"
        r["home_xg"] = 9.9
        r["away_xg"] = 9.9
    return rows


def verdict(home="Arsenal", away="Chelsea", selection=True):
    return {"eventId": "sr:match:1", "home": home, "away": away,
            "verdict": "SELECTION" if selection else "NO_BET",
            "combined_score": 55.0}


def manifest(**over):
    m = {"date": RUN_DATE, "run_date": RUN_DATE,
         "generated_at_utc": "2026-12-08T22:30:00Z",
         "sources": ["footystats"], "recent_n": 5, "budget": 300,
         "status": "ok", "teams_requested": 2, "teams_with_rows": 2,
         "rows": 10, "dropped": 0, "stopped_early": None}
    m.update(over)
    return m


class JoinTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, RUN_DATE)
        os.makedirs(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        with open(os.path.join(self.run, name), "w") as f:
            json.dump(data, f)

    def read(self, name):
        with open(os.path.join(self.run, name)) as f:
            return json.load(f)


class TestFreshnessGate(JoinTestBase):
    def test_ok_manifest_joins(self):
        self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        self.write(f"xg_rows_{RUN_DATE}.json",
                   {"mode": "teams", "rows": rows_for()})
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "ok")
        vs = self.read("verdicts.json")["verdicts"]
        # Sample counts ride with the pair (atomic stamp): a
        # numeric xG pair without its sample never counts.
        self.assertEqual(vs[0]["xg"], {"home": 1.8, "away": 1.8,
                                       "source": "footystats",
                                       "home_n": 5, "away_n": 5})
        self.assertEqual(report["coverage"]["verdicts_with_xg"], 1)
        self.assertEqual(report["coverage"]["selections_with_xg"], 1)

    def test_started_prep_waits_for_terminal_status(self):
        # Regression 31 Dec 2026: join raced a running prep and
        # read started as failed data. Bounded wait must let
        # the prep finish, then join fresh rows.
        import threading, time
        self.write(f"xg_prep_{RUN_DATE}.json",
                   manifest(status="started"))
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        def finish():
            time.sleep(0.2)
            self.write(f"xg_rows_{RUN_DATE}.json",
                       {"mode": "teams", "rows": rows_for()})
            self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        threading.Thread(target=finish).start()
        code, report = xg_join.run(
            self.run, RUN_DATE, wait_prep_s=5)
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(
            report["coverage"]["verdicts_with_xg"], 1)

    def test_started_prep_timeout_still_fails_closed(self):
        self.write(f"xg_prep_{RUN_DATE}.json",
                   manifest(status="started"))
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(
            self.run, RUN_DATE, wait_prep_s=0.1)
        self.assertEqual(code, 1)
        self.assertIn("started",
                      " ".join(report["freshness"]["failures"]))

    def test_non_dictionary_manifest_fails_closed_by_name(self):
        # A manifest parsing to a list, string or number must
        # reach the freshness gate and fail closed by name,
        # never crash the wait or the report.
        for malformed in (["started"], "started", 7):
            self.write(f"xg_prep_{RUN_DATE}.json", malformed)
            self.write("verdicts.json",
                       {"date": RUN_DATE,
                        "verdicts": [verdict()]})
            code, report = xg_join.run(
                self.run, RUN_DATE, wait_prep_s=0.1)
            self.assertEqual(code, 1, repr(malformed))
            self.assertIn(
                "manifest missing or unparseable",
                " ".join(report["freshness"]["failures"]))

    def test_stale_run_date_fails_loudly_and_writes_nothing(self):
        self.write(f"xg_prep_{RUN_DATE}.json",
                   manifest(run_date="2026-12-08", date="2026-12-08"))
        self.write(f"xg_rows_{RUN_DATE}.json",
                   {"mode": "teams", "rows": rows_for()})
        before = {"date": RUN_DATE, "verdicts": [verdict()]}
        self.write("verdicts.json", before)
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "failed")
        self.assertIn("stale", report["freshness"]["failures"][0])
        # verdicts.json untouched — no stale xG joined.
        self.assertEqual(self.read("verdicts.json"), before)
        self.assertNotIn("xg", self.read("verdicts.json")["verdicts"][0])

    def test_missing_manifest_fails(self):
        self.write(f"xg_rows_{RUN_DATE}.json",
                   {"mode": "teams", "rows": rows_for()})
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)
        self.assertIn("manifest missing",
                      report["freshness"]["failures"][0])

    def test_stopped_early_fails(self):
        self.write(f"xg_prep_{RUN_DATE}.json",
                   manifest(stopped_early="OutOfCredits"))
        self.write(f"xg_rows_{RUN_DATE}.json",
                   {"mode": "teams", "rows": rows_for()})
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)
        self.assertIn("stopped early",
                      report["freshness"]["failures"][0])

    def test_refused_prep_fails(self):
        self.write(f"xg_prep_{RUN_DATE}.json",
                   manifest(status="refused", teams_with_rows=0, rows=0))
        self.write(f"xg_rows_{RUN_DATE}.json", {"mode": "teams", "rows": []})
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)

    def test_partial_prep_joins_covered_teams(self):
        self.write(f"xg_prep_{RUN_DATE}.json",
                   manifest(status="partial"))
        self.write(f"xg_rows_{RUN_DATE}.json",
                   {"mode": "teams", "rows": rows_for()})
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "ok")
        self.assertTrue(report["freshness"]["notes"])

    def test_missing_rows_file_fails(self):
        self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)
        self.assertIn("rows file missing",
                      report["freshness"]["failures"][0])

    def test_rows_without_provenance_fail(self):
        rows = rows_for()
        for r in rows:
            del r["fetched_at"]
        self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        self.write(f"xg_rows_{RUN_DATE}.json", {"mode": "teams", "rows": rows})
        self.write("verdicts.json", {"date": RUN_DATE,
                                     "verdicts": [verdict()]})
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 1)
        self.assertIn("fetched_at", report["freshness"]["failures"][0])


class TestJoinSemantics(JoinTestBase):
    def _ok_setup(self, vs, rows):
        self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        self.write(f"xg_rows_{RUN_DATE}.json", {"mode": "teams", "rows": rows})
        self.write("verdicts.json", {"date": RUN_DATE, "verdicts": vs})

    def test_no_mix_fotmob_rows_ignored_for_footystats_join(self):
        self._ok_setup([verdict()], fotmob_rows_for())
        code, _ = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        vs = self.read("verdicts.json")["verdicts"]
        # No footystats rows exist, so both sides are None — never 9.9.
        self.assertEqual(vs[0]["xg"], {"home": None, "away": None,
                                       "source": "footystats",
                                       "home_n": 0, "away_n": 0})

    def test_side_with_no_rows_gets_none_never_invented(self):
        self._ok_setup([verdict()], rows_for()[:5])  # home team only
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        vs = self.read("verdicts.json")["verdicts"]
        self.assertEqual(vs[0]["xg"]["home"], 1.8)
        self.assertIsNone(vs[0]["xg"]["away"])
        self.assertEqual(report["coverage"]["verdicts_with_xg"], 0)

    def test_other_verdict_keys_untouched_and_shape_preserved(self):
        v = verdict()
        v["combined_score"] = 71.25
        v["goal_verifier"] = {"verdict": "SUPPORTED"}
        self._ok_setup([v], rows_for())
        code, _ = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        out = self.read("verdicts.json")
        self.assertEqual(out["date"], RUN_DATE)
        self.assertEqual(out["verdicts"][0]["combined_score"], 71.25)
        self.assertEqual(out["verdicts"][0]["goal_verifier"],
                         {"verdict": "SUPPORTED"})
        self.assertIn("xg", out["verdicts"][0])

    def test_list_shaped_verdicts_file(self):
        self.write(f"xg_prep_{RUN_DATE}.json", manifest())
        self.write(f"xg_rows_{RUN_DATE}.json",
                   {"mode": "teams", "rows": rows_for()})
        self.write("verdicts.json", [verdict()])
        code, _ = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        vs = self.read("verdicts.json")
        self.assertIsInstance(vs, list)
        self.assertEqual(vs[0]["xg"]["home"], 1.8)

    def test_no_bet_verdicts_join_but_do_not_count_as_selections(self):
        # Distinct fixtures (B23: coverage denominator is unique
        # eventIds, so two rows for one fixture count once).
        vs = [verdict(selection=True),
              dict(verdict(selection=False),
                   eventId="sr:match:2")]
        self._ok_setup(vs, rows_for())
        code, report = xg_join.run(self.run, RUN_DATE)
        self.assertEqual(code, 0)
        self.assertEqual(report["coverage"]["verdicts_with_xg"], 2)
        self.assertEqual(report["coverage"]["selections"], 1)
        self.assertEqual(report["coverage"]["selections_with_xg"], 1)


if __name__ == "__main__":
    unittest.main()
