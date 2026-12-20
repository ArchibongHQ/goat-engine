"""Cron-body wiring guards (14 Dec 2026 audit refill).

The SHA gate (preflight.py) existed but no cron body called it, the
midday body had no WITHHELD never-silent clause, and the Win Either
Half No / goals-rich Goal Rush rules lived only in code/config, not in
the cron prose the run agent reads. These grep-based tests pin the
wiring in the repo copies under crons/ so a future cron-body rewrite
cannot silently drop it again.
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CRONS = os.path.join(REPO, "crons", "daily")

EARLY = "daily-oracle-early-pass__daily@22:00:00.md"
MAIN = "daily-oracle-pipeline__daily@01:00:00.md"
MIDDAY = "daily-oracle-midday-refresh__daily@12:00:00.md"


def body(name):
    with open(os.path.join(CRONS, name), encoding="utf-8") as fh:
        return fh.read()


class ShaGateWiring(unittest.TestCase):
    def test_early_and_main_run_preflight_refuse_first(self):
        for name in (EARLY, MAIN):
            with self.subTest(cron=name):
                text = body(name)
                self.assertIn("GOAT_SHA_GATE=refuse", text)
                self.assertIn("preflight.py", text)
                # At the start: before the C-PLUS block / any pipeline step.
                self.assertLess(text.index("GOAT_SHA_GATE=refuse"),
                                text.index("C-PLUS SUPERSEDES"))

    def test_sync_runs_before_preflight(self):
        # Ordering fix (14 Dec 2026): fresh run folder has no gate
        # modules, so sync_run_folder.py must precede preflight.
        for name in (EARLY, MAIN):
            with self.subTest(cron=name):
                text = body(name)
                self.assertIn("sync_run_folder.py", text)
                self.assertLess(text.index("sync_run_folder.py"),
                                text.index("GOAT_SHA_GATE=refuse"))

    def test_sha_gate_fail_stops_and_is_never_silent(self):
        for name in (EARLY, MAIN):
            with self.subTest(cron=name):
                text = body(name)
                self.assertIn("PREFLIGHT: FAIL", text)
                self.assertIn("NEVER silent", text)
                self.assertIn("WITHHELD", text)
                # No self-service bypass of the gate.
                self.assertIn("GOAT_SHA_GATE=off/warn", text)


class MiddayWithheld(unittest.TestCase):
    def test_midday_has_withheld_never_silent_clause(self):
        text = body(MIDDAY)
        self.assertIn("WITHHELD policy", text)
        self.assertIn("NEVER silent", text)
        self.assertIn("emit_withheld.py", text)
        self.assertIn("NO re-issue and NO new booking", text)


class ProseRules(unittest.TestCase):
    def test_all_three_carry_win_either_half_no_rule(self):
        for name in (EARLY, MAIN, MIDDAY):
            with self.subTest(cron=name):
                text = body(name)
                self.assertIn("Win Either Half No", text)
                self.assertIn("Under-direction", text)
                self.assertIn("never select, book or ship it", text)
                self.assertIn("Asian Handicap preferred when it is that market", text)

    def test_all_three_carry_goals_rich_goal_rush_rule(self):
        for name in (EARLY, MAIN, MIDDAY):
            with self.subTest(cron=name):
                text = body(name)
                self.assertIn("Goal Rush", text)
                # Test-change-reason: strategy prose (17 Dec 2026)
                # scopes goals-rich to Goal Rush only; three_odds
                # is retired and must not be named as promoted.
                self.assertIn(
                    "Goals-rich priority is ACTIVE on Goal Rush only",
                    text)
                self.assertIn("max 50 legs", text)


class MainTailParagraphs(unittest.TestCase):
    # 18 Dec 2026 drift audit: the 3.0 Odds Enhanced paragraph lived
    # only in the goal-folder copy, in neither the repo copy nor the
    # saved job, so a whole-body sync from the repo would have deleted
    # it. Pin it, and the Report Access paragraph beside it, in the
    # repo copy so the repo stays the safe sync source.
    def test_main_carries_3_odds_enhanced_paragraph(self):
        text = body(MAIN)
        self.assertIn("3.0 ODDS ENHANCED (Peter, 18 Dec 2026)", text)
        self.assertIn('"3.0 Odds Enhanced"', text)
        self.assertIn("three_odds_enhanced.py", text)
        self.assertIn("three_odds_enhanced_paired_pending.jsonl", text)
        self.assertIn("Live three_odds parameters unchanged.", text)

    def test_main_carries_report_access_paragraph(self):
        text = body(MAIN)
        self.assertIn("REPORT ACCESS (Peter, 18 Dec 2026", text)
        self.assertIn("never published to a public link", text)


if __name__ == "__main__":
    unittest.main()
