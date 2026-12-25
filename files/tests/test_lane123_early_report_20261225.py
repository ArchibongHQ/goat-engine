"""Lane 123 early report producer (25 Dec 2026).

Lane 112 made the early pre-booking checklist a governing record,
but the early pass built no report file, so the blocking report
item read not applicable and composition refused every early
booking by that name. These tests pin the small producer that
builds early_report.html from the final early verdicts and slips,
so the item passes on evidence. No exemption is introduced: a
missing, malformed or generation-mismatched board removes any
stale report and fails by name, leaving the checklist and the
composition to refuse exactly as before.
"""
import json
import os
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import early_artifacts  # noqa: E402
import run_checklist  # noqa: E402

GEN = "gen-early-1"
LEG = {"eventId": "sr:match:1", "home": "Home <FC>",
       "away": "Away & FC", "league": "Test League",
       "kickoff_wat": "2026-12-26 01:00 Nigerian time",
       "market": "Over/Under", "specifier": "total=2.5",
       "outcome": "Over 2.5", "odds": 1.9, "confidence": 70,
       "rationale": "Both teams score freely at home.",
       "bookAs": {"market_name": "Over/Under",
                  "specifier": "total=2.5",
                  "selection_desc": "Over 2.5"}}
NO_BET = {"eventId": "sr:match:2", "home": "Quiet FC",
          "away": "Calm FC", "league": "Test League",
          "kickoff_wat": "2026-12-26 02:00 Nigerian time",
          "verdict": "NO_BET",
          "no_bet_reason": "No story-supported market."}


def _write(run, name, doc):
    with open(os.path.join(run, name), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _board(run, generation=GEN, slips_generation=None):
    _write(run, "early_verdicts.json", {
        "date": "2026-12-26", "run": "early_pass",
        "generation_id": generation,
        "verdicts": [dict(LEG, verdict="SELECTION"), dict(NO_BET)]})
    _write(run, "early_slips.json", {
        "date": "2026-12-26", "run": "early_pass",
        "generation_id": slips_generation or generation,
        "slips": [{"category": "Overnight", "name": "Overnight",
                   "combined_odds": 1.9, "legs": [dict(LEG)]}]})


class EarlyReportProducer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = self.tmp.name
        _board(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def _html(self):
        with open(os.path.join(self.run, "early_report.html"),
                  encoding="utf-8") as fh:
            return fh.read()

    def test_report_satisfies_checklist_counts(self):
        result = early_artifacts.build_early_report(
            self.run, "2026-12-26")
        self.assertEqual(result["status"], "ok", result)
        html = self._html()
        # The exact counts run_checklist rep-build judges.
        self.assertEqual(
            run_checklist.report_fixture_card_count(html), 2)
        self.assertEqual(html.count("class='badge pick'"), 1)
        self.assertEqual(html.count("class='badge nobet'"), 1)
        self.assertIn("Board honesty, eligibility and coverage",
                      html)
        self.assertEqual(html.count("class='story-line'"), 2)
        # Recorded names are escaped, never markup.
        self.assertIn("Home &lt;FC&gt;", html)
        self.assertNotIn("Home <FC>", html)
        self.assertIn(GEN, html)

    def test_booked_and_cancelled_codes_render_honestly(self):
        # The real early booker shapes: a booking slips record
        # whose booked entry carries verified false while reload
        # verification is pending, and a codes document whose
        # slips list carries category, code, status, load link
        # and generation identity. Ambiguous and stale
        # generation entries sit beside them and must never
        # render as booked codes for this board.
        _write(self.run, "early_booking.json", {
            "generation_id": GEN,
            "slips": {
                "Overnight": {
                    "category": "Overnight", "status": "booked",
                    "code": "ABC123", "verified": False,
                    "error": "reload verification pending",
                    "generation_id": GEN},
                "Ambiguous": {
                    "category": "Ambiguous",
                    "status": "ambiguous", "code": "AMB111",
                    "generation_id": GEN},
                "Stale": {
                    "category": "Stale", "status": "booked",
                    "code": "STA222", "verified": True,
                    "generation_id": "gen-old"}}})
        _write(self.run, "early_codes.json", {
            "date": "2026-12-26", "run": "early_pass",
            "generation_id": GEN,
            "slips": [
                {"category": "Overnight", "code": "ABC123",
                 "status": "booked",
                 "loadUrl": "https://www.sportybet.com/ng/"
                            "?shareCode=ABC123",
                 "generation_id": GEN},
                {"category": "Old", "code": "OLD999",
                 "status": "superseded",
                 "generation_id": GEN}],
            "superseded_codes": [
                {"name": "Old", "code": "OLD999"}],
            "cancelled_codes": [
                {"name": "Gone", "code": "GON888"}]})
        early_artifacts.build_early_report(self.run, "2026-12-26")
        html = self._html()
        self.assertIn("Support composition:", html)
        self.assertIn("shareCode=ABC123", html)
        self.assertIn("Reload verification is still pending",
                      html)
        # Ambiguous and stale generation codes never render.
        self.assertNotIn("AMB111", html)
        self.assertNotIn("STA222", html)
        # A cancelled or superseded code is named so the
        # checklist can reconcile it, but it never carries a
        # load link.
        self.assertIn("OLD999", html)
        self.assertNotIn("shareCode=OLD999", html)
        self.assertIn("GON888", html)
        self.assertNotIn("shareCode=GON888", html)
        self.assertIn("cancelled", html.lower())

    def test_every_cancelled_field_shape_wins_over_booked(self):
        # The established cancelled code reader honours more
        # fields than the top-level cancelled and superseded
        # lists. Each shape below names code SUP111 while the
        # booking document records the same code as booked.
        # The cancelled naming must always win: the code is
        # named do not use and never carries a load link.
        entry = {"category": "Overnight", "code": "ABC123",
                 "status": "booked", "generation_id": GEN}
        shapes = (
            ("supersedes sentence",
             {"supersedes": "This board supersedes code "
                            "SUP111 from the morning board."}),
            ("supersedes record list",
             {"supersedes": [{"category": "Old",
                              "old_code": "SUP111"}]}),
            ("entry superseded entry",
             {"slips": [dict(entry, superseded_entry={
                 "code": "SUP111"})]}),
            ("entry superseded string",
             {"slips": [dict(entry, superseded="SUP111")]}),
            ("entry superseded entries",
             {"slips": [dict(entry,
                             superseded_entries=["SUP111"])]}),
            ("entry cancelled codes comma joined",
             {"slips": [dict(entry,
                             cancelled_codes="SUP111, OTH222")]}),
            ("category map record value",
             {"cancelled_codes": {"Old": {
                 "old_code": "SUP111"}}}),
            ("code as key row",
             {"cancelled_codes": {"SUP111": "cancelled"}}),
        )
        for name, extra in shapes:
            with self.subTest(shape=name):
                _write(self.run, "early_booking.json", {
                    "generation_id": GEN,
                    "slips": {"Overnight": {
                        "category": "Overnight",
                        "status": "booked", "code": "SUP111",
                        "verified": True,
                        "generation_id": GEN}}})
                codes = {"generation_id": GEN}
                codes.update(extra)
                _write(self.run, "early_codes.json", codes)
                early_artifacts.build_early_report(
                    self.run, "2026-12-26")
                html = self._html()
                self.assertIn("SUP111", html)
                self.assertNotIn("shareCode=SUP111", html)
                self.assertIn("Do not use it", html)

    def test_stale_codes_document_never_renders_booked(self):
        _write(self.run, "early_codes.json", {
            "generation_id": "gen-old",
            "slips": [{"category": "Overnight",
                       "code": "STA333", "status": "booked",
                       "generation_id": "gen-old"}]})
        early_artifacts.build_early_report(self.run, "2026-12-26")
        html = self._html()
        self.assertNotIn("STA333", html)
        self.assertIn("No booked code yet", html)

    def test_generation_mismatch_removes_stale_report(self):
        with open(os.path.join(self.run, "early_report.html"),
                  "w", encoding="utf-8") as fh:
            fh.write("<html>stale report from another board</html>")
        _board(self.run, slips_generation="gen-other")
        with self.assertRaises(ValueError) as caught:
            early_artifacts.build_early_report(
                self.run, "2026-12-26")
        self.assertIn("generation", str(caught.exception))
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_report.html")))

    def test_unknown_verdict_removes_stale_report(self):
        with open(os.path.join(self.run, "early_report.html"),
                  "w", encoding="utf-8") as fh:
            fh.write("<html>stale report</html>")
        _write(self.run, "early_verdicts.json", {
            "generation_id": GEN,
            "verdicts": [dict(LEG, verdict="MAYBE")]})
        with self.assertRaises(ValueError):
            early_artifacts.build_early_report(
                self.run, "2026-12-26")
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_report.html")))

    def test_missing_slips_fails_by_name(self):
        os.unlink(os.path.join(self.run, "early_slips.json"))
        with self.assertRaises((OSError, ValueError)):
            early_artifacts.build_early_report(
                self.run, "2026-12-26")
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_report.html")))

    def test_artifacts_stage_builds_report_last(self):
        # The stage order matters: the expected goals join mutates
        # early_verdicts.json, so the report must render after it
        # from the final board bytes the checklist fingerprints.
        with open(os.path.join(FILES, "early_artifacts.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        stage = source[source.index("for key, step in"):]
        self.assertLess(stage.index('"xg_join"'),
                        stage.index('"early_report"'))
        self.assertLess(stage.index('"all_fixtures"'),
                        stage.index('"early_report"'))

    def test_early_cron_names_producer_not_exemption(self):
        path = os.path.join(
            ROOT, "crons", "daily",
            "daily-oracle-early-pass__daily@22:00:00.md")
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
        self.assertIn("early_report.html", body)
        self.assertNotIn("builds no report file today", body)
        self.assertIn("--early-report-only", body)


if __name__ == "__main__":
    unittest.main()
