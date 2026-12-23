"""23 Dec 2026 recurrence suite: one failing-before test per family.

Fresh board withheld 11:04 WAT: slip ranking wrong order, scored
share missing, all fixtures file missing under the fresh folder
name. Acceptance red: producer denominator, expected goals test
cleanup, singles cap and honesty timing. Each test here failed on
main 5b495474 before the fix in this change. No gate weakened.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import producer_health  # noqa: E402
import run_date  # noqa: E402
import run_manifest  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder as sb  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))


def leg(eid, conf=80.0, family="totals", odds=1.3):
    return {"eventId": eid, "home": "H" + eid, "away": "A" + eid,
            "league": "L", "level": "senior", "market": "Over/Under",
            "outcome": "Over 1.5", "specifier": "total=1.5",
            "market_id": "18", "market_family": family,
            "odds": odds, "confidence": conf, "raw_prob": conf,
            "c_hat": conf, "value_edge": 5.0, "ev_value": 5.0,
            "lb_ev": 0.05, "implied_prob": 70.0, "thin_data": False,
            "combined_score": conf, "ranking_edge": 5.0,
            "ranking_penalty_pts": 0.0, "story_disagrees": False,
            "kickoff_wat": "2099-01-01T00:00:00Z"}


class RankingNoRemoval(unittest.TestCase):
    def test_overlap_no_removal_keeps_confidence_order(self):
        # Reserve allocation sorts lowest appearance count first.
        # When nothing is removed that count order shipped, so
        # Steady 5 was not in confidence order on the fresh board.
        legs = [leg("a", 70), leg("b", 90), leg("c", 80),
                leg("d", 85), leg("e", 75)]
        built = {"steady_5": {"legs": list(legs), "notes": []},
                 "steady_2": {"legs": [legs[1], legs[3]],
                              "notes": []}}
        sb.apply_overlap_cap(built, CFG)
        confs = [l["confidence"]
                 for l in built["steady_5"]["legs"]]
        self.assertEqual(confs, sorted(confs, reverse=True))


class SinglesAndHonesty(unittest.TestCase):
    def test_singles_basket_not_cap_trimmed_as_one_slip(self):
        legs = [leg("s%d" % i, 90 - i, family="totals")
                for i in range(10)]
        out, _notes = sb.apply_booking_cap_reserve(
            "singles_basket", legs, list(legs), CFG)
        self.assertEqual(len(out), 10)

    def test_honesty_restamped_after_final_composition(self):
        built = {"steady_5": {
            "legs": [leg("a"), leg("b")], "notes": [],
            "combined_odds": 1.69,
            "honesty": {"slip": "steady_5", "n_legs": 4}}}
        sb.restamp_final_honesty(built, CFG)
        self.assertEqual(built["steady_5"]["honesty"]["n_legs"], 2)


class ProducerDenominator(unittest.TestCase):
    def test_excluded_fixtures_not_in_denominator(self):
        with tempfile.TemporaryDirectory() as td:
            fixtures = [{"eventId": "sr:match:%d" % i}
                        for i in range(4)]
            verdicts = [{"eventId": "sr:match:0",
                         "xg_kind": "real", "xg_source": "fd"},
                        {"eventId": "sr:match:1",
                         "xg_kind": "none", "xg_source": "none"}]
            events = [
                {"eventId": "sr:match:0", "external": {"weather": {
                    "value": {"temp_c": 20}}}},
                {"eventId": "sr:match:1", "external": {"weather": {
                    "value": None, "error": "no stadium coords"}}}]
            for name, doc in (("fixtures.json", fixtures),
                              ("verdicts.json",
                               {"verdicts": verdicts}),
                              ("events.json", events),
                              ("excluded_fixtures.json",
                               {"excluded_fixtures": [
                                   {"eventId": "sr:match:2", "reason_code": "kicked_off"},
                                   {"eventId": "sr:match:3", "reason_code": "kicked_off"}]}),
                              ("football_data.json", {"blocks": {
                                  "sr:match:0": {"covered": True},
                                  "sr:match:1": {
                                      "covered": False,
                                      "reason": "league not in "
                                                "the 21 divisions"}}})):
                with open(os.path.join(td, name), "w") as fh:
                    json.dump(doc, fh)
            report = producer_health.build_report(td, "2026-12-23")
            by_name = {s["name"]: s for s in report["sources"]}
            self.assertEqual(
                by_name["Real expected goals"]["eligible_total"], 2)
            self.assertEqual(by_name["Weather"]["eligible_total"], 2)
            self.assertNotEqual(
                by_name["Weather"]["status"], "dead")
            self.assertNotEqual(
                by_name["Football data"]["status"], "dead")


class FreshFolderNames(unittest.TestCase):
    def test_run_date_from_parent_date_folder(self):
        run = os.path.join(tempfile.gettempdir(), "2026-12-23",
                           "fresh-1104")
        self.assertEqual(run_checklist.run_date_for(run),
                         "2026-12-23")

    def test_scored_share_derived_when_census_missing(self):
        # Slips-only build skips the report census, so the
        # checklist must derive and write it, not fail missing.
        with tempfile.TemporaryDirectory() as td:
            status, evidence = run_checklist.scored_share_for_run(
                td, board_fixtures=1,
                verdicts=[{"eventId": "sr:match:1"}],
                events=[{"eventId": "sr:match:1", "markets": []}])
            self.assertNotIn("missing or corrupt", evidence)
            # An unavailable census is never written, or it would
            # poison every later run.
            self.assertFalse(os.path.exists(
                os.path.join(td, "scored_share.json")))


class FreshSuffixNaming(unittest.TestCase):
    """23 Dec 2026: the fresh run folder is 2026-12-23-fresh.

    The report crashed parsing that label as a date, the booker
    wrote booking_2026-12-23-fresh.json and a suffixed journal,
    and the checklist looked for all_fixtures under the suffixed
    name. One calendar date must come out of every suffixed label,
    in every entrypoint, or the seam reopens at the next suffix.
    """

    def test_calendar_date_strips_any_suffix(self):
        self.assertEqual(run_date.calendar_date("2026-12-23-fresh"),
                         "2026-12-23")
        self.assertEqual(run_date.calendar_date("2026-12-23-revised-1254"),
                         "2026-12-23")
        self.assertEqual(run_date.calendar_date("2026-12-23"),
                         "2026-12-23")
        self.assertIsNone(run_date.calendar_date("fresh-1104"))
        self.assertIsNone(run_date.calendar_date("2026-13-40-fresh"))

    def test_checklist_run_date_from_suffixed_folder(self):
        run = os.path.join(tempfile.gettempdir(), "daily-runs",
                           "2026-12-23-fresh")
        self.assertEqual(run_checklist.run_date_for(run), "2026-12-23")
        self.assertEqual(run_date.run_date(run), "2026-12-23")

    def test_booking_names_use_calendar_date(self):
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-23-fresh")
            os.makedirs(run)
            self.assertEqual(
                os.path.basename(run_date.default_journal_path(run)),
                "booking_2026-12-23_journal.json")
            self.assertEqual(
                os.path.basename(run_date.discover_booking_file(run)),
                "booking_2026-12-23.json")

    def test_legacy_suffixed_journal_still_guards_rebooking(self):
        # A journal written before the fix holds live codes. The
        # plain name must not orphan it and mint duplicates.
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-23-fresh")
            os.makedirs(run)
            legacy = os.path.join(
                run, "booking_2026-12-23-fresh_journal.json")
            with open(legacy, "w") as fh:
                json.dump({"slips": {}}, fh)
            self.assertEqual(run_date.default_journal_path(run), legacy)
            booking = os.path.join(run, "booking_2026-12-23-fresh.json")
            with open(booking, "w") as fh:
                json.dump({"slips": {}}, fh)
            self.assertEqual(run_date.discover_booking_file(run), booking)

    def test_manifest_run_date_from_suffixed_folder(self):
        manifest = run_manifest.build_manifest(
            "/tmp/daily-runs/2026-12-23-fresh", [], [], None,
            cost={"total_usd": 0}, on_cap_breach="record")
        self.assertEqual(manifest["run_date"], "2026-12-23")


class XgRecorderCleanup(unittest.TestCase):
    def test_hybrid_test_restores_recorder(self):
        src = open(os.path.join(
            HERE, "test_hybrid_review_gaps_slim.py")).read()
        self.assertIn("_orig_recorder", src)


class GateWiring(unittest.TestCase):
    def test_recurrence_suite_in_pr_gate(self):
        gate = open(os.path.join(
            os.path.dirname(FILES), "scripts",
            "local-ci-gate.sh")).read()
        self.assertIn("test_recurrence_20261223", gate)
        self.assertIn("test_backup_to_r2", gate)


if __name__ == "__main__":
    unittest.main()


class ArchivedRunMaterialize(unittest.TestCase):
    def test_gz_only_run_reads_by_plain_name(self):
        # Acceptance 23 Dec: guards counted events.json.gz present,
        # then plain-path drivers and tests errored on events.json.
        import gzip
        sys.path.insert(0, HERE)
        from ci_skip import materialize_archived_run
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "2026-12-02")
            dst = os.path.join(td, "copy")
            os.makedirs(src)
            with gzip.open(os.path.join(src, "events.json.gz"),
                           "wt", encoding="utf-8") as f:
                json.dump([{"eventId": "sr:match:1"}], f)
            with open(os.path.join(src, "verdicts.json"), "w") as f:
                json.dump([], f)
            materialize_archived_run(src, dst)
            with open(os.path.join(dst, "events.json")) as f:
                self.assertEqual(json.load(f)[0]["eventId"],
                                 "sr:match:1")
            self.assertFalse(os.path.exists(
                os.path.join(src, "events.json")))
