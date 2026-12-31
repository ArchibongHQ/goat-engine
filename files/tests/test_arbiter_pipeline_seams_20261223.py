"""23 Dec 2026 admission seams after pull request 1070.

The producer promoted Arbiter finals when a human ran it, but the
automatic main and early pipeline bodies never named the step, so
the next automatic board could again ship the pre-Arbiter pool.
The slip rebuild cutoff also allowed legs ten minutes out while
the delivered board booker refuses legs inside thirty minutes, so
rebuilt slips lost legs at booking instead of filling from later
fixtures. These tests pin the step, its order, its fail closed
wording, the early file names, and one thirty minute buffer.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer  # noqa: E402
import arbiter_producers  # noqa: E402
import board_presentation  # noqa: E402
import book_slips_api  # noqa: E402
import oracle_adapter  # noqa: E402
import postbooking_quality  # noqa: E402
import release_gates  # noqa: E402
import slip_builder  # noqa: E402
import slip_contract  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CRONS = os.path.join(REPO, "crons", "daily")
MAIN = "daily-oracle-pipeline__daily@01:00:00.md"
EARLY = "daily-oracle-early-pass__daily@22:00:00.md"
WAT = timezone(timedelta(hours=1))


def body(name):
    with open(os.path.join(CRONS, name), encoding="utf-8") as fh:
        return fh.read()


class CronArbiterStep(unittest.TestCase):
    def test_main_runs_producer_after_merge_before_slips_report(self):
        text = body(MAIN)
        step = "ARBITER PRODUCER STEP"
        self.assertIn(step, text)
        self.assertIn(
            "arbiter_producer.py --run-dir <run folder>", text)
        self.assertIn("after merge_main.py", text)
        self.assertIn("before any slip build", text)
        self.assertIn("canonical_promoted", text)
        self.assertIn("exit 0", text)
        self.assertIn("WITHHELD", text[text.index(step):])
        self.assertIn("never book", text[text.index(step):])
        # The binding step sits before the report and booking steps.
        self.assertLess(text.index(step),
                        text.index("7B. Report build"))
        self.assertLess(text.index(step),
                        text.index("8. Booking"))

    def test_early_runs_producer_after_merge_before_slips_report(self):
        text = body(EARLY)
        step = "ARBITER PRODUCER STEP"
        self.assertIn(step, text)
        self.assertIn(
            "arbiter_producer.py --run-dir <tomorrow's run folder> "
            "--early", text)
        self.assertIn("after merge_early.py", text)
        self.assertIn("before any early slip rebuild", text)
        self.assertIn("canonical_promoted", text)
        self.assertIn("WITHHELD", text[text.index(step):])
        self.assertIn("never book", text[text.index(step):])
        self.assertLess(text.index(step),
                        text.index("BOARD VALIDATION"))
        self.assertLess(text.index(step),
                        text.index("GOAL VERIFIER"))


class EarlyPromotionNames(unittest.TestCase):
    def test_early_main_promotes_early_canonical_files(self):
        # Stated board time and kickoff keep the frozen bucket seed
        # deterministic, so audit sampling cannot flake the run.
        board_time = datetime(2027, 6, 15, 10, 0, tzinfo=WAT)
        kickoff = board_time + timedelta(hours=3)
        row = {
            "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_wat": kickoff.isoformat(),
            "verdict": "SELECTION", "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.40, "confidence": 72.0,
            "slip_eligible": True, "gate_labels": ["clean"],
            "thin_data": False, "implied_prob": 64.0,
            "odds_age_hours": 0.1,
            "ev_value": -2.0, "data_score_published": 65,
            "story_pick": {"family": "totals",
                           "market": "Over/Under",
                           "outcome": "Over 1.5", "odds": 1.40,
                           "confidence": 72.0, "story": "GOALS"},
            "evaluated_families": {"totals": {"best_line": {
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.40,
                "confidence": 72.0, "combined_score": 50,
                "implied_prob": 68.0}}},
        }
        # Oracle agrees with the GOAT leg so no judge class is
        # present; with one fixture and a disagreement present the
        # minimum of three distinct decided fixtures correctly
        # refuses promotion.
        oracle = [{
            "status": "pick",
            "chosen": {
                "book_as": {"market_name": "Over/Under",
                            "specifier": "total=1.5",
                            "selection_desc": "Over 1.5"},
                "odds": 1.40, "p_stats": 0.72, "ev": 0.008,
                "story": "GOALS", "story_strength": 0.8,
                "chosen_by": "imported story selection",
                "rationale": "Agrees with GOAT on the same leg.",
                "evidence_lines": [], "caveats": [],
            },
            "no_bet_reason": None, "story_scores": {"GOALS": 0.8},
            "story_unscored": {}, "coverage": {"stats": 1.0},
            "stats_src": "sidecar", "fixture_class": "senior",
            "priced_market_keys": [["Over/Under", "total=1.5"]],
            "missing_features": [], "warnings": [],
            "oracle_version": oracle_adapter.ORACLE_VERSION}]
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(
                    tmp, "early_verdicts.json"), "w") as fh:
                json.dump({"date": "2026-12-24",
                           "verdicts": [row]}, fh)
            with mock.patch.dict(os.environ, {
                    "GOAT_REGEN_TIME_WAT": board_time.isoformat()}), \
                    mock.patch.object(
                        arbiter_producers.oracle_adapter,
                        "run_oracle_many", return_value=oracle), \
                    mock.patch.object(
                        producer.arbiter_judge,
                        "default_judge_checker",
                        return_value=producer.arbiter_judge._stamp_production_metadata(lambda packet, feedback=None, route=None: {"verdict": "A_stands", "killed_premises": [], "unsupported_claims": [], "checker_confidence": 0.9, "reason": "packet evidence stands"})):
                code = producer.main(
                    ["--run-dir", tmp, "--early"])
            self.assertEqual(code, 0)
            with open(os.path.join(
                    tmp, "early_verdicts.json")) as fh:
                canonical = json.load(fh)
            self.assertTrue(canonical["arbiter_promoted"])
            self.assertEqual(
                canonical["arbiter_source"],
                "early_verdicts_pre_arbiter.json")
            for name in ("early_verdicts_pre_arbiter.json",
                         "early_slips.json",
                         "early_arbiter_record.json",
                         "early_verdicts_arbiter.json",
                         "early_slips_arbiter.json"):
                self.assertTrue(
                    os.path.exists(os.path.join(tmp, name)), name)
            # Early promotion never writes the main canonical pair.
            self.assertFalse(
                os.path.exists(os.path.join(tmp, "verdicts.json")))
            self.assertFalse(
                os.path.exists(os.path.join(tmp, "slips.json")))


class BufferAlignment(unittest.TestCase):
    def test_every_slip_cutoff_matches_booker_thirty(self):
        self.assertEqual(book_slips_api.KICKOFF_BUFFER_MIN, 30)
        self.assertEqual(slip_builder.BOOKABLE_BUFFER_MIN, 30)
        self.assertEqual(slip_contract.KICKOFF_BUFFER_MIN, 30)
        self.assertEqual(
            board_presentation.BOOKABLE_BUFFER_MINUTES, 30)
        cfg = release_gates.load_config()
        self.assertEqual(
            cfg["thresholds"]["bookable_buffer_minutes"],
            board_presentation.BOOKABLE_BUFFER_MINUTES)
        # One shared definition, not equal copies: the allocation
        # denominator reads board_presentation directly.
        self.assertEqual(
            postbooking_quality.BOOKABLE_BUFFER_MINUTES,
            board_presentation.BOOKABLE_BUFFER_MINUTES)
        self.assertEqual(
            slip_builder.BOOKABLE_BUFFER_MIN,
            board_presentation.BOOKABLE_BUFFER_MINUTES)
        self.assertEqual(
            slip_contract.KICKOFF_BUFFER_MIN,
            board_presentation.BOOKABLE_BUFFER_MINUTES)

    def test_allocation_denominator_uses_shared_buffer(self):
        booked = {"booked_at_utc": "2026-12-23T11:00:00+00:00"}
        rows = [
            {"verdict": "SELECTION", "slip_eligible": True,
             "kickoff_wat": "2026-12-23T12:20:00+01:00"},
            {"verdict": "SELECTION", "slip_eligible": True,
             "kickoff_wat": "2026-12-23T12:30:00+01:00"},
            {"verdict": "SELECTION", "slip_eligible": True,
             "kickoff_wat": "2026-12-23T12:31:00+01:00"},
        ]
        # Booking at 12:00 WAT: twenty minutes out and the exact
        # thirty minute boundary cannot reach a slip and must not
        # raise the coverage floor. Thirty one minutes counts.
        self.assertEqual(
            postbooking_quality._eligible_count(rows, booked), 1)

    def test_rebuild_excludes_leg_twenty_minutes_out(self):
        regen = "2026-12-23T12:04:00+01:00"
        items = [
            {"eventId": "twenty",
             "kickoff_wat": "2026-12-23 12:24:00+01:00"},
            {"eventId": "boundary",
             "kickoff_wat": "2026-12-23 12:34:00+01:00"},
            {"eventId": "outside",
             "kickoff_wat": "2026-12-23 12:34:01+01:00"},
        ]
        included, excluded = slip_builder.split_by_kickoff(
            items, regen)
        self.assertEqual(
            [x["eventId"] for x in included], ["outside"])
        self.assertEqual(
            [x["eventId"] for x in excluded],
            ["twenty", "boundary"])


if __name__ == "__main__":
    unittest.main()
