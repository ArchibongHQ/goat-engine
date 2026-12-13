"""Audit fixes 8-9 (13 Dec 2026 data audit): coverage honesty +
known-not-called endpoint decisions.

Fix 8: file-count coverage overstates usable data (averagesquad
911/1250 empty shells, funfacts 390/625, topgoals 262/334,
topassists 303/334, injuries 273/334 on 13 Dec). Coverage must
report the NON-EMPTY payload share per family in coverage.json,
the acquisition report, the board report and the run checklist,
without weakening the existing odds-coverage gate.

Fix 9: KE/GH/ZM sister odds, flexiblebet getOddsKey and the
livescore statistics-tab API get a recorded decision
(reference-only / unavailable) with rationale; the independent
cross-book reference that already exists (MSport) stays the wired
comparison and sister prices are never an independent book.

Run: python3 -m unittest tests.test_audit_8_9_coverage_endpoints
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import coverage_honesty as ch


def doc(data):
    """Gismo doc envelope as stored in events.json stats.*."""
    return [{"event": "x", "data": data}]


def event(season_id=111, home_uid=1, away_uid=2, **stats):
    base = {"ids": {"season_id": season_id, "home_uid": home_uid,
                    "away_uid": away_uid}}
    base.update(stats)
    return {"eventId": "sr:match:1", "stats": base}


class TestPayloadNonempty(unittest.TestCase):
    def test_empty_shells_are_not_nonempty(self):
        # Shapes verified against the 13 Dec 2026 raw gismo cache.
        self.assertFalse(ch.payload_nonempty("avg_squad", doc([])))
        self.assertFalse(ch.payload_nonempty(
            "funfacts", doc({"funfacts": [], "facts": []})))
        self.assertFalse(ch.payload_nonempty(
            "stats_season_topgoals", doc({"players": [], "teams": {}})))
        self.assertFalse(ch.payload_nonempty(
            "stats_season_topassists", doc({"players": []})))
        self.assertFalse(ch.payload_nonempty(
            "stats_season_injuries", doc([])))
        self.assertFalse(ch.payload_nonempty(
            "stats_season_goals", doc({"teams": []})))
        self.assertFalse(ch.payload_nonempty(
            "stats_season_tables", doc([])))
        self.assertFalse(ch.payload_nonempty("h2h", doc({"matches": []})))
        self.assertFalse(ch.payload_nonempty("match_info", doc(
            {"message": "no data", "code": 404})))

    def test_real_payloads_are_nonempty(self):
        self.assertTrue(ch.payload_nonempty(
            "avg_squad", doc({"players": [{"name": "A"}],
                              "formation": "4-4-2"})))
        self.assertTrue(ch.payload_nonempty(
            "funfacts", doc({"funfacts": ["x"], "facts": []})))
        self.assertTrue(ch.payload_nonempty(
            "funfacts", doc({"funfacts": [],
                             "facts": [{"sentence": "x"}]})))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_topgoals", doc({"players": [{"player": {}}]})))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_injuries", doc([{"player": {}}])))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_goals", doc({"teams": [{"team": {"uid": 1}}]})))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_tables", doc({"tables": [{"tablerows": []}]})))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_fixtures", doc({"matches": [{"_id": 1}]})))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_overunder", doc({"stats": {"1": {}}})))
        self.assertTrue(ch.payload_nonempty(
            "stats_season_uniqueteamstats",
            doc({"stats": {"uniqueteams": {"1": {}}}})))
        self.assertTrue(ch.payload_nonempty(
            "match_info", doc({"match": {"_id": 1}})))
        self.assertTrue(ch.payload_nonempty(
            "form", doc({"teams": {"home": {"form": [{"type": "win"}]},
                                   "away": {"form": []}}})))
        self.assertTrue(ch.payload_nonempty(
            "next5", doc({"matches": [{"_id": 1}]})))
        self.assertTrue(ch.payload_nonempty(
            "team_info", doc({"team": {"name": "A"}})))

    def test_missing_and_garbage_are_empty_not_errors(self):
        for bad in (None, [], {}, "x", 0, [{}], [{"data": None}]):
            self.assertFalse(ch.payload_nonempty("funfacts", bad))
        self.assertFalse(ch.payload_nonempty("no_such_family", doc({})))


class TestFamilyCoverage(unittest.TestCase):
    def _events(self):
        # 2 fixtures, same season (season payload duplicated per
        # fixture in events.json), 4 distinct teams.
        e1 = event(home_uid=1, away_uid=2,
                   match_info=doc({"match": {"_id": 1}}),
                   funfacts=doc({"funfacts": ["x"]}),
                   avg_squad_home=doc({"players": [{"name": "A"}]}),
                   avg_squad_away=doc([]),
                   stats_season_topgoals=doc({"players": []}),
                   stats_season_injuries=doc([{"player": {}}]))
        e2 = event(home_uid=3, away_uid=4,
                   match_info=doc({"match": {"_id": 2}}),
                   funfacts=doc({"funfacts": [], "facts": []}),
                   avg_squad_home=doc([]),
                   avg_squad_away=doc([]),
                   stats_season_topgoals=doc({"players": []}),
                   stats_season_injuries=doc([{"player": {}}]))
        return [e1, e2]

    def test_nonempty_share_below_present_share_for_shells(self):
        cov = ch.family_coverage(self._events())
        ff = cov["funfacts"]
        self.assertEqual((ff["total"], ff["present"], ff["nonempty"]),
                         (2, 2, 1))
        self.assertEqual(ff["present_share"], 1.0)
        self.assertEqual(ff["nonempty_share"], 0.5)
        self.assertEqual(ff["empty_shell"], 1)

    def test_team_families_count_team_slots(self):
        cov = ch.family_coverage(self._events())
        aq = cov["avg_squad"]
        self.assertEqual(aq["unit"], "team")
        self.assertEqual((aq["total"], aq["present"], aq["nonempty"]),
                         (4, 4, 1))
        self.assertEqual(aq["nonempty_share"], 0.25)

    def test_season_families_dedupe_by_season(self):
        cov = ch.family_coverage(self._events())
        tg = cov["stats_season_topgoals"]
        self.assertEqual(tg["unit"], "season")
        # One distinct season, not two fixture copies.
        self.assertEqual((tg["total"], tg["present"], tg["nonempty"]),
                         (1, 1, 0))
        self.assertEqual(tg["nonempty_share"], 0.0)
        inj = cov["stats_season_injuries"]
        self.assertEqual((inj["total"], inj["nonempty"]), (1, 1))

    def test_all_acquired_families_reported(self):
        cov = ch.family_coverage(self._events())
        for fam in ("match_info", "form", "funfacts", "h2h", "next5",
                    "team_info", "avg_squad", "stats_season_tables",
                    "stats_season_goals", "stats_season_overunder",
                    "stats_season_fixtures",
                    "stats_season_uniqueteamstats",
                    "stats_season_topgoals", "stats_season_topassists",
                    "stats_season_injuries"):
            self.assertIn(fam, cov)
            row = cov[fam]
            self.assertLessEqual(row["nonempty"], row["present"])
            self.assertLessEqual(row["present"], row["total"])

    def test_empty_input_is_zero_not_crash(self):
        cov = ch.family_coverage([])
        self.assertEqual(cov["funfacts"]["total"], 0)
        self.assertEqual(cov["funfacts"]["nonempty_share"], 0.0)

    def test_summary_lines_name_nonempty_share(self):
        lines = ch.summary_lines(ch.family_coverage(self._events()))
        text = "\n".join(lines)
        self.assertIn("avg_squad", text)
        self.assertIn("non-empty", text)
        self.assertIn("25", text)  # 1/4 teams usable, not 100% present


class TestEndpointDecisions(unittest.TestCase):
    def test_decisions_recorded_with_rationale(self):
        by_id = {d["id"]: d for d in ch.ENDPOINT_DECISIONS}
        for eid in ("sister_country_odds_ke_gh_zm",
                    "flexiblebet_get_odds_key",
                    "livescore_statistics_tab_api"):
            self.assertIn(eid, by_id)
            d = by_id[eid]
            self.assertIn(d["status"], ("reference-only", "unavailable"))
            self.assertTrue(d["rationale"])
            self.assertTrue(d["revisit_trigger"])
            # Never a pick input / never an independent book.
            self.assertFalse(d["pick_input"])
            self.assertFalse(d["independent_book"])

    def test_cross_book_reference_is_msport_already_wired(self):
        ref = ch.CROSS_BOOK_REFERENCE
        self.assertIn("msport", ref["source"].lower())
        self.assertTrue(ref["independent_book"])
        self.assertFalse(ref["pick_input"])


class TestWiring(unittest.TestCase):
    """The shares must reach coverage.json/report/checklist/board,
    and the odds gate must not be weakened."""

    FILES = os.path.join(os.path.dirname(__file__), "..")

    def _src(self, name):
        with open(os.path.join(self.FILES, name), encoding="utf-8") as f:
            return f.read()

    def test_acquire_writes_payload_coverage_and_decisions(self):
        src = self._src("acquire.py")
        self.assertIn("payload_coverage", src)
        self.assertIn("known_not_called_endpoints", src)
        self.assertIn("coverage_honesty", src)
        # Odds gate unchanged: threshold and PASS rule intact.
        self.assertIn("ODDS_COVERAGE_GATE_THRESHOLD = 0.80", src)
        self.assertIn("coverage >= threshold", src)

    def test_checklist_uses_nonempty_share(self):
        src = self._src("run_checklist.py")
        self.assertIn("payload_coverage", src)
        self.assertIn("non-empty", src)

    def test_board_report_renders_payload_coverage(self):
        src = self._src("build_report.py")
        self.assertIn("payload_coverage", src)


if __name__ == "__main__":
    unittest.main()
