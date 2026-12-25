"""Lane 191: board recovery checklist failures, 25 Dec 2026.

Generation 2026-12-25-main-114418-daa545f6 listed 59 fixtures and
reported 58. The 12:30 Nigerian time fixture inside the thirty
minute buffer after the stated 12:15 regeneration time was deleted
with no named exclusion, the 12:00 fixture was labelled kicked off
while the wall clock read 11:53, three Oracle Double Chance finals
carried a cover stamp bound only to a snapshot and not to the board
generation, and the non-blocking expected goals and football-data
pi-ratings failures blocked the final gate with no lawful
ship-with-fail disclosure even though the gap was fully named and
no pick consumed the missing data.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import arbiter_producer
import board_gate
import refresh_selection_odds as refresh
import regenerate_board
import run_checklist
import validate_board
import verify_football_data_uses as fd_verify

WAT = timezone(timedelta(hours=1))
REGEN = datetime(2026, 12, 25, 12, 15, tzinfo=WAT)
WALL = datetime(2026, 12, 25, 11, 53, tzinfo=WAT)


def _listed(event_id, home, away, kickoff):
    return {"eventId": event_id, "home": home, "away": away,
            "league": "League", "level": "Senior",
            "kickoff_wat": kickoff}


class ExcludedFixtureAccountingTests(unittest.TestCase):
    def test_buffer_fixture_restored_as_named_no_bet(self):
        listed = [
            _listed("sr:match:1", "Nassaji Mazandaran FC",
                    "Sanat Naft Abadan FC",
                    "2026-12-25T12:30:00+01:00"),
            _listed("sr:match:2", "Al Shorta SC",
                    "Al Quwa Al Jawiya",
                    "2026-12-25T12:00:00+01:00"),
            _listed("sr:match:3", "Early Home", "Early Away",
                    "2026-12-25T11:00:00+01:00"),
            _listed("sr:match:4", "Later Home", "Later Away",
                    "2026-12-25T20:00:00+01:00"),
        ]
        restored = arbiter_producer.restore_missing_kicked_off(
            [], listed, REGEN, wall_now=WALL)
        by_id = {row["eventId"]: row for row in restored}
        # Every excluded fixture is accounted exactly once. The
        # later fixture is not restored, because its analysis
        # cannot be invented.
        self.assertEqual(
            sorted(by_id),
            ["sr:match:1", "sr:match:2", "sr:match:3"])
        for row in restored:
            self.assertEqual(row["verdict"], "NO_BET")
            self.assertFalse(row["slip_eligible"])
            self.assertIn("Nigerian time", row["no_bet_reason"])
            self.assertEqual(
                row["excluded_at_regen_time_wat"],
                REGEN.isoformat())
        # Future at the wall clock but inside the regeneration
        # cutoff is buffer, never kicked off.
        self.assertEqual(
            by_id["sr:match:1"]["no_bet_reason_code"], "buffer")
        self.assertEqual(
            by_id["sr:match:2"]["no_bet_reason_code"], "buffer")
        # Actually kicked off at the wall clock stays kicked off.
        self.assertEqual(
            by_id["sr:match:3"]["no_bet_reason_code"],
            "kicked_off")

    def test_regen_post_merge_retains_excluded_rows(self):
        verdicts = [
            {"eventId": "sr:match:1", "home": "A", "away": "B",
             "kickoff_wat": "2026-12-25T12:30:00+01:00",
             "verdict": "SELECTION", "market": "Over 1.5",
             "outcome": "Over", "odds": 1.50,
             "slip_eligible": True},
            {"eventId": "sr:match:2", "home": "C", "away": "D",
             "kickoff_wat": "2026-12-25T15:00:00+01:00",
             "verdict": "SELECTION", "market": "Over 1.5",
             "outcome": "Over", "odds": 1.50,
             "slip_eligible": True},
        ]
        rows, excluded = regenerate_board.retain_excluded_as_no_bet(
            verdicts, REGEN, wall_now=WALL)
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["eventId"] for row in excluded],
                         ["sr:match:1"])
        row = rows[0]
        self.assertEqual(row["verdict"], "NO_BET")
        self.assertEqual(row["no_bet_reason_code"], "buffer")
        self.assertIsNone(row["market"])
        self.assertFalse(row["slip_eligible"])
        self.assertEqual(
            row["gated_original_pick"]["market"], "Over 1.5")
        self.assertEqual(rows[1]["verdict"], "SELECTION")


class ClockSemanticsTests(unittest.TestCase):
    def test_refresh_labels_by_wall_clock_not_regen_cutoff(self):
        verdicts = [
            {"eventId": "sr:match:%d" % n, "verdict": "SELECTION",
             "market": "Over 1.5", "outcome": "Over", "odds": 1.5,
             "kickoff_wat": kickoff}
            for n, kickoff in enumerate((
                "2026-12-25T12:00:00+01:00",
                "2026-12-25T12:30:00+01:00",
                "2026-12-25T11:00:00+01:00",
                "2026-12-25T13:00:00+01:00"), start=1)]
        converted = refresh.convert_dead_to_no_bet(
            verdicts, now=WALL, cutoff_now=REGEN,
            buffer_minutes=30)
        self.assertEqual(len(converted), 3)
        codes = [row.get("no_bet_reason_code")
                 for row in verdicts]
        self.assertEqual(
            codes, ["buffer", "buffer", "kicked_off", None])
        self.assertEqual(verdicts[3]["verdict"], "SELECTION")
        for row in verdicts[:3]:
            self.assertEqual(
                row["excluded_at_regen_time_wat"],
                REGEN.isoformat())

    def test_validator_judges_buffer_against_named_regen_time(self):
        def check(code, kickoff):
            fails = []
            row = {"eventId": "sr:match:1",
                   "kickoff_wat": kickoff,
                   "excluded_at_regen_time_wat": REGEN.isoformat()}
            validate_board._r21_cross_check(
                code, row,
                {"sr:match:1": {"kickoff_wat": kickoff}},
                "Home v Away", fails.append,
                now=datetime(2026, 12, 25, 11, 0, tzinfo=WAT))
            return fails

        # Inside the named regeneration buffer: lawful buffer
        # even though kickoff is ninety minutes after the wall
        # clock reading used for this check.
        self.assertEqual(
            check("buffer", "2026-12-25T12:30:00+01:00"), [])
        # The same fixture labelled kicked off while its kickoff
        # is in the future still fails.
        self.assertTrue(
            check("kicked_off", "2026-12-25T12:30:00+01:00"))
        # A buffer claim outside the named regeneration buffer
        # still fails. The validator is not weakened.
        self.assertTrue(
            check("buffer", "2026-12-25T14:00:00+01:00"))

    def test_board_gate_labels_buffer_on_wall_clock(self):
        row = {"eventId": "sr:match:2",
               "kickoff_wat": "2026-12-25T12:00:00+01:00",
               "excluded_at_regen_time_wat": REGEN.isoformat(),
               "no_bet_reason_code": "kicked_off"}
        self.assertEqual(
            board_gate._exclusion_code(row, wall_now=WALL),
            "buffer")
        self.assertEqual(
            board_gate._exclusion_code(
                row,
                wall_now=datetime(
                    2026, 12, 25, 12, 30, tzinfo=WAT)),
            "kicked_off")
        later = dict(
            row, kickoff_wat="2026-12-25T14:00:00+01:00")
        self.assertIsNone(
            board_gate._exclusion_code(later, wall_now=WALL))


def _dc_row(event_id="sr:match:9", odds=1.03):
    note = validate_board.DC_MISSING_SPLIT_NOTE
    return {
        "eventId": event_id, "home": "USM Blida",
        "away": "El Bayadh", "verdict": "SELECTION",
        "market": "Double Chance", "specifier": "",
        "outcome": "Home or Draw", "odds": odds,
        "confidence": 87.4513, "c_hat": 87.4513,
        "ev_value": 2.0, "arbiter_final": True,
        "generation_id": "2026-12-25-main-114418-daa545f6",
        "odds_snapshot_id": "snap-new",
        "rationale": "Arbiter final. " + note,
        "arbiter": {
            "mode": "live", "chosen_engine": "oracle",
            "odds_snapshot_id": "snap-new",
            "final_pick": {
                "event_id": event_id, "market": "Double Chance",
                "specifier": "", "outcome": "Home or Draw",
                "chosen_engine": "oracle", "odds": odds,
                "probability": 0.874513,
                "odds_snapshot_id": "snap-new",
                "odds_source": "book_fresh_2026-12-25"}},
        "double_chance_cover": {
            "event_id": event_id, "market": "Double Chance",
            "specifier": "", "outcome": "Home or Draw",
            "chosen_engine": "oracle",
            "source": "book_fresh_2026-12-25",
            "snapshot_id": "snap-new",
            "binding": "snapshot_interim_no_generation_identity",
            "cover_pct": 87.4513, "odds": odds,
            "split_status": "missing",
            "missing_split_note": note,
            "producer_split_repair": "queued"},
    }


class DoubleChanceGenerationBindingTests(unittest.TestCase):
    def test_promotion_binds_every_cover_stamp_to_generation(self):
        rows = [_dc_row("sr:match:9"), _dc_row("sr:match:10"),
                {"eventId": "sr:match:11", "verdict": "SELECTION",
                 "market": "Over 1.5"}]
        bound = arbiter_producer.bind_double_chance_cover_generation(
            rows, "2026-12-25-main-114418-daa545f6")
        self.assertEqual(bound, 2)
        for row in rows[:2]:
            stamp = row["double_chance_cover"]
            self.assertEqual(
                stamp["generation_id"],
                "2026-12-25-main-114418-daa545f6")
            self.assertEqual(
                stamp["binding"], "board_generation_and_snapshot")
            errors, _cover = validate_board._dc_bound_cover_errors(
                row)
            self.assertEqual(errors, [])
            # No split is invented and the missing split stays
            # printed in full words.
            self.assertNotIn("p_win", row)
            self.assertNotIn("p_draw", row)
            self.assertIn(
                validate_board.DC_MISSING_SPLIT_NOTE,
                row["rationale"])

    def test_refresh_rebinds_cover_to_row_generation(self):
        row = _dc_row()
        row["odds"] = 1.06
        row["odds_retrieved_at"] = "2026-12-25T11:47:09+01:00"
        row["odds_snapshot_id"] = "snap-refresh"
        row["arbiter"]["odds_snapshot_id"] = "snap-refresh"
        row["arbiter"]["final_pick"]["odds_snapshot_id"] = (
            "snap-refresh")
        refresh._stamp_arbiter_refresh(
            row, 1.03, "book_fresh_2026-12-25")
        stamp = row["double_chance_cover"]
        self.assertEqual(stamp["odds"], 1.06)
        self.assertEqual(stamp["snapshot_id"], "snap-refresh")
        self.assertEqual(
            stamp["generation_id"],
            "2026-12-25-main-114418-daa545f6")
        self.assertEqual(
            stamp["binding"], "board_generation_and_snapshot")
        row["arbiter"]["final_pick"]["odds"] = 1.06
        errors, _cover = validate_board._dc_bound_cover_errors(row)
        self.assertEqual(errors, [])


def _producer_report(dead=True):
    return {
        "fixtures_total": 59,
        "dead_sources": ["Real expected goals"] if dead else [],
        "sources": [
            {"name": "Real expected goals",
             "status": "dead" if dead else "named_unavailable",
             "fixtures_covered": 0, "fixtures_total": 59,
             "eligible_total": 59, "unavailable_named": 59,
             "error": "producer produced no lawful rows",
             "unavailable_reason": (
                 "lawful real expected goals consumed from no "
                 "live source on 0 of 59 fixtures")},
            {"name": "Weather", "status": "named_unavailable",
             "fixtures_covered": 35, "fixtures_total": 59,
             "unavailable_named": 24,
             "unavailable_reason": "no stadium coordinates"},
            {"name": "Football data",
             "status": "named_unavailable",
             "fixtures_covered": 0, "fixtures_total": 59,
             "eligible_total": 0, "unavailable_named": 59,
             "unavailable_reason": (
                 "league not in the 21 divisions")}],
        "consumption_proof": {
            "missing_verdict_rows": 0,
            "missing_event_rows": 0,
            "verdicts_xg_source": {"none": 59},
            "verdicts_proxy_or_mirrored_xg": 0,
            "football_data_eligible_failed": 0,
            "football_data_ineligible_named": 59},
        "data_consumption": {
            "expected_goals": {"measured": 0, "total": 59,
                               "unavailable": 59},
            "pi_ratings": {"attached": 0, "covered": 0,
                           "total": 59}},
    }


def _fd_proof(use7_status="FAIL"):
    uses = {}
    for number in range(1, 6):
        uses["use%d" % number] = {
            "status": "UNAVAILABLE",
            "detail": "0 of 59 fixtures are in the 21 divisions",
            "counts": {"eligible": 0, "eligible_failed": 0,
                       "named_ineligible": 59, "unnamed": 0}}
    uses["use6"] = {"status": "PASS", "detail": "corpus proved",
                    "counts": {}}
    uses["use7"] = {
        "status": use7_status,
        "detail": "only 0/59 events carry a pi_ratings block",
        "counts": {"fixtures_covered": 0, "fixtures_total": 59,
                   "events_with_pi_block": 0,
                   "events_pi_covered": 0,
                   "matches_replayed": 3210,
                   "load_stats": {
                       "files_missing": ["2122/E0.csv"]}}}
    return {"run_date": "2026-12-25", "uses": uses}


def _aimode_census():
    return {"fields": [{
        "field": "expected_goals", "label": "Expected goals",
        "denominator": 118, "denominator_type": "teams",
        "gap_before": 118, "consumed": 0, "still_missing": 118,
        "defect_missing": 0}], "alarms": []}


def _items():
    return {
        "acq-enrich": {
            "id": "acq-enrich", "status": "FAIL",
            "blocking": False,
            "producer_health": _producer_report()},
        "acq-fd-proof": {
            "id": "acq-fd-proof", "status": "FAIL",
            "blocking": False},
        "acq-xg-fresh": {
            "id": "acq-xg-fresh", "status": "WARN",
            "blocking": False,
            "evidence": (
                "xG unavailable, disclosed: step failed loudly "
                "and the board shipped goals-only (no stale "
                "reuse, no pick carries an xG input)")},
        "funnel-aimode-consumption": {
            "id": "funnel-aimode-consumption", "status": "PASS",
            "blocking": False},
        "rep-fixtures": {
            "id": "rep-fixtures", "status": "FAIL",
            "blocking": False},
    }


def _verdicts():
    return [{"eventId": "sr:match:%d" % n,
             "verdict": "SELECTION", "xg_source": "none",
             "xg_kind": "none"} for n in range(1, 60)]


class DegradedDisclosureTests(unittest.TestCase):
    def test_disclosed_dead_producers_ship_with_reason(self):
        disclosure = run_checklist.degraded_data_disclosure(
            _items(), _verdicts(), fd_proof=_fd_proof(),
            aimode_census=_aimode_census())
        self.assertIsNotNone(disclosure)
        reason = disclosure["ship_with_fail_reason"]
        self.assertIn("Google AI Mode expected goals consumed 0",
                      reason)
        self.assertIn("118 teams", reason)
        self.assertIn("data gap, never coverage", reason)
        self.assertIn("Pi-ratings covered 0 of 59", reason)
        self.assertIn("named ineligible", reason)
        # Recovery shape: football-data covered 0 of 59 with
        # all 59 named ineligible, and Google consumed 0
        # with all 118 teams still missing.
        self.assertIn(
            "Football-data covered 0 of 59 fixtures with 59 "
            "named ineligible", reason)
        self.assertEqual(
            disclosure["football_data_named_ineligible"], 59)
        self.assertEqual(
            disclosure["expected_goals_missing_teams"], 118)
        self.assertEqual(
            disclosure["covered_nonblocking_fails"],
            ["acq-enrich", "acq-fd-proof"])

    def test_false_degraded_counts_fail_closed(self):
        # Football-data covered 58 of 59 with only 1 named
        # ineligible must not ship a reason claiming it
        # covered 0.
        items = _items()
        report = items["acq-enrich"]["producer_health"]
        for source in report["sources"]:
            if source["name"] == "Football data":
                source["fixtures_covered"] = 58
        report["consumption_proof"][
            "football_data_ineligible_named"] = 1
        self.assertIsNone(
            run_checklist.degraded_data_disclosure(
                items, _verdicts(), fd_proof=_fd_proof(),
                aimode_census=_aimode_census()))
        # A Google denominator of 20 teams on a 59 fixture
        # board understates the 118 team gap.
        census = _aimode_census()
        census["fields"][0].update({
            "denominator": 20, "denominator_type": "teams",
            "gap_before": 20, "still_missing": 20})
        self.assertIsNone(
            run_checklist.degraded_data_disclosure(
                _items(), _verdicts(), fd_proof=_fd_proof(),
                aimode_census=census))
        # A Google denominator counted in fixtures, 59 of
        # them, is not the whole board team count either.
        census = _aimode_census()
        census["fields"][0].update({
            "denominator": 59, "denominator_type": "fixtures",
            "gap_before": 59, "still_missing": 59})
        self.assertIsNone(
            run_checklist.degraded_data_disclosure(
                _items(), _verdicts(), fd_proof=_fd_proof(),
                aimode_census=census))
        # The same whole board count named as sides, 118
        # of them with none consumed, still passes.
        census = _aimode_census()
        census["fields"][0]["denominator_type"] = "sides"
        self.assertIsNotNone(
            run_checklist.degraded_data_disclosure(
                _items(), _verdicts(), fd_proof=_fd_proof(),
                aimode_census=census))

    def test_undisclosed_or_consumed_missing_data_fails_closed(self):
        cases = []
        items = _items()
        items["acq-xg-fresh"]["status"] = "FAIL"
        cases.append((items, _verdicts(), _fd_proof()))
        verdicts = _verdicts()
        verdicts[0]["xg_source"] = "fotmob"
        verdicts[0]["xg_kind"] = "real"
        cases.append((_items(), verdicts, _fd_proof()))
        verdicts = _verdicts()
        verdicts[0]["pi_ratings"] = {"covered": True}
        cases.append((_items(), verdicts, _fd_proof()))
        items = _items()
        report = items["acq-enrich"]["producer_health"]
        report["consumption_proof"][
            "verdicts_proxy_or_mirrored_xg"] = 3
        cases.append((items, _verdicts(), _fd_proof()))
        proof = _fd_proof()
        proof["uses"]["use2"]["status"] = "FAIL"
        cases.append((_items(), _verdicts(), proof))
        items = _items()
        items["other-fail"] = {
            "id": "other-fail", "status": "FAIL",
            "blocking": False}
        cases.append((items, _verdicts(), _fd_proof()))
        for items, verdicts, proof in cases:
            self.assertIsNone(
                run_checklist.degraded_data_disclosure(
                    items, verdicts, fd_proof=proof,
                    aimode_census=_aimode_census()))

    def test_use7_named_ineligible_is_unavailable_not_fail(self):
        with tempfile.TemporaryDirectory() as run:
            ratings = {"E0": {"Team %d" % i: {}
                              for i in range(120)}}
            with open(os.path.join(run, "pi_ratings.json"),
                      "w") as fh:
                json.dump({
                    "as_of": "2026-12-25", "seasons": ["2627"],
                    "matches_replayed": 3210, "ratings": ratings,
                    "load_stats": {
                        "files_read": 21,
                        "files_missing": ["2122/E0.csv"]}}, fh)
            with open(os.path.join(
                    run, "pi_ratings_coverage.json"), "w") as fh:
                json.dump({"coverage": {
                    "teams_rated": 120,
                    "fixtures": {"total": 59, "covered": 0,
                                 "covered_one_thin": 0,
                                 "uncovered": 59}}}, fh)
            status, detail, counts = fd_verify.check_use7(
                run, "2026-12-25", [{} for _ in range(59)])
        self.assertEqual(status, "UNAVAILABLE", detail)
        self.assertIn("named ineligible", detail)
        self.assertIn("0 of 59", detail)
        self.assertEqual(counts["fixtures_covered"], 0)


if __name__ == "__main__":
    unittest.main()
