"""Arbiter promotion regressions from the 2 Jan 2027 board.

The judge gate already promoted the deterministic Arbiter in
degraded form with no judge claim, as Peter ordered on
31 Dec 2026. The board still withheld because every Best 40
leg was excluded as audit_missing, one lawful early carryover
row poisoned the fresh census generation binding, and the
census recount judged the Lottery fence exception from a
clean synthetic probe instead of the applied verdict row the
producer and verifier judged. These tests pin the plumbing
fixes. No gate is weakened and no leg borrows another leg
audit.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_board_verifier as verifier  # noqa: E402
import arbiter_census_recount as acr  # noqa: E402
import arbiter_live  # noqa: E402
import arbiter_producer as producer  # noqa: E402
import best40_builder  # noqa: E402
import board_emit63  # noqa: E402
import oracle_native_slips as native  # noqa: E402
import release_gates  # noqa: E402
import slip_builder  # noqa: E402

EVENT = "sr:match:1"
EARLY_EVENT = "sr:match:72897492"
MAIN_GEN = "2027-01-02-main-051339-6eb873e4"
EARLY_GEN = "2027-01-02-early-221151-c22053b3"


def fixture():
    return {
        "event_id": EVENT, "home": "Home FC", "away": "Away FC",
        "kickoff": "2027-01-02T18:00:00+01:00",
        "raw_markets": [{
            "market_name": "Over/Under", "specifier": "total=1.5",
            "id": "mkt-18",
            "outcomes": [{"outcome": "Over 1.5", "odds": 1.5},
                         {"outcome": "Under 1.5", "odds": 2.5}]}]}


def clean_card():
    return {"engine": "goat", "event_id": EVENT,
            "decision": "pick",
            "leg": {"market_name": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5"},
            "odds": 1.5, "probability": 0.80}


def core(status="SUPPORTED", faults=None):
    return {
        "fair_probability": 0.75, "lower_bound_ev": -0.05,
        "lb_basis": "push_included_v2", "p_push": 0.0,
        "odds_age_s": 3600.0,
        "audit": {
            "status": status, "faults": faults or [],
            "leg": {"market": "Over/Under",
                    "market_name": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5"},
            "odds": 1.5, "ts": 1798860000.0,
            "evidence_ids": ["ev-1"],
            "method": "rederived_from_bucket_evidence"}}


def persisted(**core_kw):
    legs = arbiter_live.engine_legs(
        clean_card(), core(**core_kw), None, {}, fixture(), {})
    return legs["goat"]


class Best40AuditCarryTest(unittest.TestCase):
    def test_supported_audit_and_odds_age_carry_to_contract(self):
        leg = persisted()
        audit = leg["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "SUPPORTED")
        self.assertEqual(audit["audited_eventId"], EVENT)
        self.assertEqual(audit["audited_market"], "Over/Under")
        self.assertEqual(audit["audited_specifier"], "total=1.5")
        self.assertEqual(audit["audited_outcome"], "Over 1.5")
        self.assertEqual(audit["audited_odds"], 1.5)
        self.assertEqual(leg["odds_age_hours"], 1.0)
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        self.assertIsNotNone(cleaned)
        generic = slip_builder._best40_generic_leg(cleaned, {})
        self.assertEqual(
            generic["goal_verifier"]["evidence_audit"]["verdict"],
            "SUPPORTED")
        self.assertEqual(generic["odds_age_hours"], 1.0)
        violations = release_gates.slip_leg_violations(
            "goat_best_40", generic)
        self.assertNotIn("audit_missing", violations)
        self.assertNotIn("odds_age_missing", violations)
        self.assertNotIn("audit_stale", violations)

    def test_failed_audit_stays_excluded_under_its_fault(self):
        leg = persisted(status="MISMATCH",
                        faults=["evidence_missing"])
        audit = leg["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertEqual(audit["faults"], ["evidence_missing"])
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        generic = slip_builder._best40_generic_leg(cleaned, {})
        violations = release_gates.slip_leg_violations(
            "goat_best_40", generic)
        self.assertIn("audit_not_supported", violations)

    def test_missing_audit_never_borrows_signed_final(self):
        leg = persisted()
        del leg["goal_verifier"]
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        verdict = {"eventId": EVENT, "market": "Over/Under",
                   "specifier": "total=1.5",
                   "outcome": "Over 1.5", "odds": 1.5,
                   "evidence_verdict": "SUPPORTED",
                   "odds_age_hours": 0.5}
        generic = slip_builder._best40_generic_leg(
            cleaned, {EVENT: verdict})
        self.assertNotIn("goal_verifier", generic)
        violations = release_gates.slip_leg_violations(
            "goat_best_40", generic)
        self.assertIn("audit_missing", violations)


class Best40AltProofTest(unittest.TestCase):
    def test_non_chosen_engine_leg_carries_alt_proof(self):
        leg = persisted()
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        verdict = {"eventId": EVENT, "home": "Home FC",
                   "away": "Away FC", "verdict": "SELECTION",
                   "market": "Both Teams To Score",
                   "specifier": "", "outcome": "Yes",
                   "odds": 1.9, "slip_eligible": True,
                   "arbiter": {"mode": "live"}}
        generic = slip_builder._best40_generic_leg(
            cleaned, {EVENT: verdict})
        self.assertTrue(generic["is_alt"])
        self.assertEqual(generic["board_pick"]["market"],
                         "Both Teams To Score")
        self.assertEqual(generic["slip_leg"]["market"],
                         "Over/Under")
        self.assertEqual(generic["slip_leg"]["odds"], 1.5)
        self.assertIn("Best 40", generic["alt_reason"])
        record = {"final_picks": [{
            "event_id": EVENT, "market": "Both Teams To Score",
            "specifier": "", "outcome": "Yes", "odds": 1.9}]}
        slips = {"categories": {"goat_best_40": {
            "legs": [generic]}}}
        result = verifier.verify_board(
            [verdict], arbiter_record=record, slips=slips)
        codes = [f["code"] for f in result["failures"]]
        self.assertNotIn("booked_leg_alt_proof_missing", codes)


def producer_result(run_dir):
    return {
        "fixtures": [{"event_id": EVENT, "final_pick": {
            "event_id": EVENT, "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.40, "chosen_engine": "goat"}}],
        "reconciliation": {"category_population": {
            "fixture_covered_event_ids": [EVENT],
            "exact_covered_event_ids": [EVENT],
            "synthetic_only_event_ids": [],
            "exact_named_exceptions": []}},
        "repository_slips": {"categories": {"steady_5": {
            "legs": [{"eventId": EVENT, "market": "Over/Under",
                      "specifier": "total=1.5",
                      "outcome": "Over 1.5"}]}}},
        "_canonical_slips_document": {"generation_id": MAIN_GEN},
        "generation_id": MAIN_GEN,
        "run_dir": run_dir,
        "booking_allowed": True, "withheld": False}


def write_manifest(run_dir, name, generation, pass_name):
    with open(os.path.join(run_dir, name), "w",
              encoding="utf-8") as fh:
        json.dump({"schema": "board-generation-v1",
                   "generation_id": generation,
                   "pass": pass_name}, fh)


class EarlyCarryoverGenerationTest(unittest.TestCase):
    def _census(self, applied):
        with tempfile.TemporaryDirectory() as run_dir:
            write_manifest(run_dir, "board_generation.json",
                           MAIN_GEN, "main")
            write_manifest(run_dir,
                           "early_board_generation.json",
                           EARLY_GEN, "early")
            return producer.fresh_census_from_result(
                producer_result(run_dir), applied=applied)

    def _applied(self, early_row):
        return [
            {"eventId": EVENT, "verdict": "SELECTION",
             "market": "Over/Under", "specifier": "total=1.5",
             "outcome": "Over 1.5", "generation_id": MAIN_GEN},
            early_row]

    def test_lawful_early_carryover_does_not_poison_main(self):
        census = self._census(self._applied({
            "eventId": EARLY_EVENT, "verdict": "SELECTION",
            "early_pass_done": True, "arbiter_final": False,
            "generation_id": EARLY_GEN}))
        self.assertEqual(census["generation_id"], MAIN_GEN)
        self.assertEqual(census["withholding_reasons"], [],
                         census["withholding_reasons"])

    def test_wrong_early_generation_still_mismatches(self):
        census = self._census(self._applied({
            "eventId": EARLY_EVENT, "verdict": "SELECTION",
            "early_pass_done": True, "arbiter_final": False,
            "generation_id": "2027-01-02-early-999999-deadbeef"}))
        self.assertTrue(any(
            r.startswith("generation_mismatch:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])

    def test_early_flagged_main_fixture_still_mismatches(self):
        census = self._census([
            {"eventId": EVENT, "verdict": "SELECTION",
             "market": "Over/Under", "specifier": "total=1.5",
             "outcome": "Over 1.5", "early_pass_done": True,
             "generation_id": EARLY_GEN}])
        self.assertTrue(any(
            r.startswith("generation_mismatch:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])

    def test_stale_non_early_row_still_mismatches(self):
        census = self._census(self._applied({
            "eventId": EARLY_EVENT, "verdict": "SELECTION",
            "generation_id": EARLY_GEN}))
        self.assertTrue(any(
            r.startswith("generation_mismatch:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])


class ExceptionProbeMirrorTest(unittest.TestCase):
    """The 77277838 shape from 2 Jan 2027, numbers as recorded."""

    EVENT_ID = "sr:match:77277838"
    REASONS = ["lottery_odds_out_of_band",
               "lottery_confidence_below_50",
               "lottery_lb_ev_below_floor"]

    def _result(self, reasons):
        final = {"event_id": self.EVENT_ID,
                 "market": "2nd Half Away Clean Sheet",
                 "specifier": "", "outcome": "Yes",
                 "odds": 2.8, "probability": 0.355,
                 "lower_bound_ev": -0.3381,
                 "chosen_engine": "goat"}
        applied = [{
            "eventId": self.EVENT_ID, "verdict": "SELECTION",
            "market": "2nd Half Away Clean Sheet",
            "specifier": "", "outcome": "Yes", "odds": 2.8,
            "confidence": 35.5, "c_hat": 63.4,
            "lower_bound_ev": 0.1818, "lb_ev": 0.1818,
            "implied_prob": 29.4, "xg_bucket": "xg_fallback",
            "arbiter_final": True,
            "arbiter": {"final_pick": dict(final)}}]
        result = {
            "fixtures": [{"event_id": self.EVENT_ID,
                          "final_pick": dict(final)}],
            "reconciliation": {"category_population": {
                "fixture_covered_event_ids": [],
                "exact_covered_event_ids": [],
                "synthetic_only_event_ids": [],
                "exact_named_exceptions": [{
                    "event_id": self.EVENT_ID,
                    "exception_code":
                        "signed_final_lottery_fence_exception",
                    "exact_identity": {
                        "event_id": self.EVENT_ID,
                        "market": "2nd Half Away Clean Sheet",
                        "specifier": "", "outcome": "Yes"},
                    "reasons": list(reasons)}]}},
            "repository_slips": {"categories": {}},
            "_canonical_slips_document": {
                "generation_id": MAIN_GEN},
            "generation_id": MAIN_GEN,
            "booking_allowed": True, "withheld": False}
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(applied))
        result["arbiter_fresh_census"] = census
        result["applied_verdicts"] = applied
        return result

    def test_recorded_exception_recomputes_at_gate(self):
        result = self._result(self.REASONS)
        reasons = acr.fresh_census_result_reasons(result)
        self.assertNotIn(
            "exception_unproven:%s" % self.EVENT_ID, reasons)

    def test_forged_exception_still_refuses_at_gate(self):
        result = self._result(["lottery_odds_out_of_band"])
        reasons = acr.fresh_census_result_reasons(result)
        self.assertIn(
            "exception_unproven:%s" % self.EVENT_ID, reasons)


def native_leg(event=EVENT, market="GG/NG", outcome="Yes",
               specifier="", odds=1.9):
    return {"eventId": event, "home": "Home FC",
            "away": "Away FC", "league": "League",
            "ko": "2027-01-02T18:00:00+01:00", "odds": odds,
            "p_stats": 0.62, "p_stats_win": 0.62,
            "story": "BTTS",
            "chance_provenance":
                native.NATIVE_CHANCE_PROVENANCE,
            "book_as": {"market_name": market,
                        "specifier": specifier,
                        "selection_desc": outcome}}


class NativeWiringTest(unittest.TestCase):
    def _entries(self):
        return [
            {"category": "STATS_BTTS", "state": "bookable",
             "legs": [native_leg()], "booking_eligible": True},
            {"category": "STATS_GOALS", "state": "lawful_empty",
             "legs": [], "empty_reason": "no qualified goals leg"},
            {"category": "STATS_CARDS",
             "state": "named_exception",
             "legs": [native_leg(market="Cards",
                                 outcome="Over 3.5",
                                 specifier="total=3.5")],
             "reason": "mapped exception stays named"},
            {"category": "STATS_PLAYER_SHOTS",
             "state": "bookable",
             "legs": [native_leg(market="Player Shots",
                                 outcome="Over 0.5",
                                 specifier="total=0.5")]}]

    def test_projection_binds_book_as_identity(self):
        projected = native.project_native_entries(
            self._entries())
        by_key = {e["key"]: e for e in projected}
        leg = by_key["STATS_BTTS"]["legs"][0]
        self.assertEqual(
            (leg["eventId"], leg["market"], leg["specifier"],
             leg["outcome"]), (EVENT, "GG/NG", "", "Yes"))
        self.assertEqual(by_key["STATS_GOALS"]["legs"], [])
        self.assertEqual(by_key["STATS_GOALS"]["empty_reason"],
                         "no qualified goals leg")
        self.assertTrue(by_key["STATS_CARDS"]["named_exception"])

    def test_emit63_native_rows_claim_empty_exception(self):
        projected = native.project_native_entries(
            self._entries())
        doc = board_emit63.emit_board(native_slips=projected)
        rows = {r["source_key"]: r for r in doc["rows"]}
        self.assertEqual(len(doc["rows"]), 63)
        self.assertEqual(rows["STATS_BTTS"]["state"], "claim")
        self.assertEqual(rows["STATS_GOALS"]["state"],
                         "lawful_empty")
        self.assertEqual(rows["STATS_CARDS"]["state"],
                         "named_exception")
        self.assertEqual(rows["STATS_PLAYER_SHOTS"]["state"],
                         "named_exception")

    def test_native_claim_covers_exact_final_everywhere(self):
        projected = native.project_native_entries(
            self._entries())
        emit = board_emit63.emit_board(native_slips=projected)
        slips = {"categories": {}, "emit63": emit,
                 "native_categories": projected}
        verdict = {"eventId": EVENT, "home": "Home FC",
                   "away": "Away FC", "verdict": "SELECTION",
                   "market": "GG/NG", "specifier": "",
                   "outcome": "Yes", "odds": 1.9,
                   "slip_eligible": True,
                   "arbiter": {"mode": "live"}}
        record = {"final_picks": [{
            "event_id": EVENT, "market": "GG/NG",
            "specifier": "", "outcome": "Yes", "odds": 1.9}]}
        result = verifier.verify_board(
            [verdict], arbiter_record=record, slips=slips)
        codes = [f["code"] for f in result["failures"]]
        self.assertNotIn("exact_final_uncovered", codes)
        self.assertEqual(
            result["counts"]["exact_covered_finals"], 1)
        rows = acr.derive_rows(record["final_picks"], slips)
        self.assertTrue(rows[0]["exact_covered"], rows)
        self.assertIn("STATS_BTTS",
                      rows[0]["claiming_categories"])


class NativeUnlawfulLegFilterTest(unittest.TestCase):
    def test_unlawful_leg_excluded_row_still_bookable(self):
        def chosen(event, market, outcome, specifier=""):
            leg = native_leg(event=event, market=market,
                             outcome=outcome,
                             specifier=specifier)
            leg.update({
                "fixture": "Home FC v Away FC", "story": "BTTS",
                "p_stats_win": 0.62, "p_stats_push": 0.0,
                "data_tier": 0, "story_strength": 0.62,
                "played_min": 10, "senior": True,
                "thin": False, "mid": "58",
                "key": "%s|%s|%s" % (market, specifier, outcome)})
            return leg
        entries = native.build_native_categories(
            [chosen("e1", "GG/NG", "Yes"),
             chosen("e2", "Both Halves Over X.5", "No",
                    "total=1.5")],
            legs_all=[], nonsenior_chosen=[],
            population_provenance=
            native.NATIVE_CHANCE_PROVENANCE)
        btts = {e["category"]: e for e in entries}["STATS_BTTS"]
        self.assertIn(btts["state"], ("bookable", "alias"),
                      btts)
        self.assertEqual(
            [leg["eventId"] for leg in btts["legs"]], ["e1"])
        # The unlawful leg now leaves the pool before
        # builders select, so the row itself records no
        # post builder exclusion.
        self.assertEqual(btts["excluded_unlawful_legs"], 0)

    def test_all_unlawful_row_ships_empty_and_claims_nothing(self):
        # Fresh and security review, 2 Jan 2027: the filter
        # only removed legs when a lawful leg remained, so a
        # row whose legs all failed the recheck kept them and
        # claimed exact coverage. Every unlawful leg leaves,
        # and an emptied row ships lawful empty, named.
        leg = native_leg(event="e9")
        leg.update({
            "fixture": "Home FC v Away FC", "story": "BTTS",
            "p_stats_win": 0.62, "p_stats_push": 0.0,
            "data_tier": 0, "story_strength": 0.62,
            "played_min": 10, "senior": False,
            "thin": False, "mid": "58",
            "key": "GG/NG||Yes",
            # Duplicate market field disagrees with book_as,
            # so the identity recheck refuses this leg.
            "market": "Cards"})
        entries = native.build_native_categories(
            [], legs_all=[], nonsenior_chosen=[leg],
            population_provenance=
            native.NATIVE_CHANCE_PROVENANCE)
        by_kind = {e["category"]: e for e in entries}
        nonsenior = by_kind["NONSENIOR"]
        self.assertEqual(nonsenior["legs"], [], nonsenior)
        self.assertEqual(
            nonsenior.get("primary_state"), "lawful_empty",
            nonsenior)
        # Pool pre filtering removes the unlawful leg
        # before selection, so the row ships empty with
        # the builder reason and no post builder count.
        self.assertEqual(
            nonsenior["excluded_unlawful_legs"], 0)
        self.assertTrue(nonsenior["empty_reason"])
        # No native row anywhere keeps the unlawful leg, so
        # neither the verifier nor the census can count it.
        for entry in entries:
            for shipped in entry["legs"]:
                self.assertNotEqual(
                    shipped.get("eventId"), "e9", entry)
        projected = native.project_native_entries(entries)
        for row in projected:
            self.assertNotEqual(
                row.get("state"), "bookable", row)

    def test_non_claim_state_label_never_carries_legs(self):
        # Security review, 2 Jan 2027: only bookable and
        # alias entries may carry claim legs out of the
        # projection. A banned leg under a lawful empty,
        # held, mapped or blank label claimed exact
        # coverage because the emit never read the state.
        banned = native_leg(event="e9", outcome="No")
        for label in ("lawful_empty", "held", "mapped", "",
                      "named_exception"):
            entry = {"category": "STATS_BTTS",
                     "state": label, "legs": [dict(banned)],
                     "empty_reason": "label test"}
            projected = native.project_native_entries([entry])
            self.assertEqual(projected[0]["legs"], [],
                             (label, projected))
            board = board_emit63.emit_board(
                native_slips=projected)
            row = [r for r in board["rows"]
                   if r["source_key"] == "STATS_BTTS"][0]
            self.assertNotEqual(row["state"], "claim",
                                (label, row))
            self.assertEqual(row["legs"], [], (label, row))
            slips = {"emit63": board, "categories": {}}
            claimed = list(acr._slip_legs(slips))
            self.assertEqual(claimed, [], (label, claimed))

    def test_booking_resolver_never_books_refused_leg(self):
        # Fresh review, 2 Jan 2027: the native booking
        # resolver never read the entry state and never
        # ran the lawful recheck, so a refused leg in a
        # stored artefact resolved ready to book under a
        # lawful empty or named exception label, and under
        # a bookable label outside the family table.
        import oracle_native_booking as booking
        refused = native_leg(event="e9")
        refused["market"] = "Cards"  # disagrees with book_as
        for category, label in (
                ("NONSENIOR", "lawful_empty"),
                ("STATS_BTTS", "named_exception"),
                ("NONSENIOR", "bookable"),
                ("STATS_BTTS", "held"),
                ("STATS_BTTS", "")):
            entry = {"category": category, "state": label,
                     "legs": [dict(refused)]}
            rows = booking.resolve_native_booking(
                [entry], {"slips": {}})
            self.assertNotEqual(rows[0]["state"],
                                "ready_to_book",
                                (category, label, rows))
            self.assertFalse(rows[0].get("code"),
                             (category, label, rows))
        # An honest bookable row still resolves ready.
        honest = {"category": "NONSENIOR",
                  "state": "bookable",
                  "legs": [native_leg(event="e10")]}
        rows = booking.resolve_native_booking(
            [honest], {"slips": {}})
        self.assertEqual(rows[0]["state"], "ready_to_book",
                         rows)

    def test_conflicting_labels_most_restrictive_wins(self):
        # Security review, 2 Jan 2027: state bookable beside
        # primary_state lawful_empty or named_exception, or
        # beside census_only, print_only or a held status,
        # still claimed because the projection kept only
        # the most permissive label and dropped the flags.
        import oracle_native_booking as booking
        conflicts = [
            {"primary_state": "lawful_empty"},
            {"primary_state": "named_exception"},
            {"census_only": True},
            {"print_only": True},
            {"named_exception": True},
            {"status": "held"},
            {"status": "named_exception"},
        ]
        for extra in conflicts:
            entry = {"category": "STATS_BTTS",
                     "state": "bookable",
                     "legs": [native_leg(event="e9")]}
            entry.update(extra)
            projected = native.project_native_entries([entry])
            self.assertEqual(projected[0]["legs"], [],
                             (extra, projected))
            board = board_emit63.emit_board(
                native_slips=projected)
            row = [r for r in board["rows"]
                   if r["source_key"] == "STATS_BTTS"][0]
            self.assertNotEqual(row["state"], "claim",
                                (extra, row))
            rows = booking.resolve_native_booking(
                [dict(entry)], {"slips": {}})
            self.assertNotEqual(rows[0]["state"],
                                "ready_to_book",
                                (extra, rows))

    def test_counter_fallback_never_resurrects_refused_claim(self):
        # Security review, 2 Jan 2027: the verifier and
        # census fell back to native_categories whenever
        # the emit yielded no native claim, resurrecting a
        # claim the emit had already refused.
        leg = {"eventId": "e9", "event_id": "e9",
               "market": "GG/NG", "specifier": "",
               "outcome": "Yes", "odds": 1.9}
        board = board_emit63.emit_board(native_slips=[{
            "key": "STATS_BTTS", "category": "STATS_BTTS",
            "source_key": "STATS_BTTS",
            "state": "lawful_empty", "legs": [],
            "empty_reason": "refused by emit"}])
        slips = {"emit63": board, "categories": {},
                 "native_categories": [{
                     "key": "STATS_BTTS",
                     "category": "STATS_BTTS",
                     "state": "bookable", "legs": [leg]}]}
        self.assertEqual(
            verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])
        # With no emit document at all, the projected
        # native categories still claim, as before.
        no_emit = {"categories": {},
                   "native_categories":
                       slips["native_categories"]}
        self.assertEqual(
            len(verifier._native_claim_legs(no_emit)), 1)
        self.assertEqual(
            len(list(acr._slip_legs(no_emit))), 1)


class NativeProducerWiringTest(unittest.TestCase):
    def test_native_failure_names_reason_and_claims_nothing(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2027, 1, 2, 6, 0,
                       tzinfo=timezone(timedelta(hours=1)))
        projected, status = producer._native_projection(
            {}, [], None, now)
        self.assertEqual(projected, [])
        self.assertIn("native_events_absent", status)

    def test_native_success_projects_artefact_categories(self):
        from datetime import datetime, timedelta, timezone
        from unittest import mock
        import arbiter_producers
        import oracle_native_chosen
        now = datetime(2027, 1, 2, 6, 0,
                       tzinfo=timezone(timedelta(hours=1)))
        artefact = {"categories": [{
            "category": "STATS_BTTS", "state": "bookable",
            "legs": [native_leg()], "booking_eligible": True}]}
        result = {}
        with mock.patch.object(
                arbiter_producers, "build_bucket",
                return_value={"fixtures": [{"event_id": EVENT}]}), \
                mock.patch.object(
                    oracle_native_chosen, "produce",
                    return_value={"chosen": []}), \
                mock.patch.object(
                    oracle_native_chosen, "build_artefact",
                    return_value=artefact):
            projected, status = producer._native_projection(
                result, [{"eventId": EVENT}],
                [{"eventId": EVENT}], now)
        self.assertEqual(projected[0]["key"], "STATS_BTTS")
        self.assertEqual(projected[0]["legs"][0]["market"],
                         "GG/NG")
        self.assertIs(result["oracle_native_artefact"],
                      artefact)
        self.assertIn("native_categories_built", status)


if __name__ == "__main__":
    unittest.main()


class ReviewRoundFourTest(unittest.TestCase):
    """Reachable findings from the e6f615c05 reviews."""

    def _chosen(self, event, market, outcome, specifier="",
                odds=1.9, story="BTTS"):
        leg = native_leg(event=event, market=market,
                         outcome=outcome, specifier=specifier,
                         odds=odds)
        leg.update({
            "fixture": "Home FC v Away FC", "story": story,
            "p_stats_win": 0.62, "p_stats_push": 0.0,
            "data_tier": 0, "story_strength": 0.62,
            "played_min": 10, "senior": True, "thin": False,
            "mid": "58",
            "key": "%s|%s|%s" % (market, specifier, outcome)})
        return leg

    def test_stats_best_step_never_steps_to_unproven_basis(self):
        chosen = self._chosen("e1", "GG/NG", "Yes", odds=1.10)
        cards = self._chosen(
            "e1", "Cards", "Over 3.5", "total=3.5",
            odds=1.90, story="CARDS")
        entries = native.build_native_categories(
            [chosen], legs_all=[cards], nonsenior_chosen=[],
            population_provenance=
            native.NATIVE_CHANCE_PROVENANCE)
        best = {e["category"]: e for e in entries}["STATS_BEST"]
        self.assertEqual(best["legs"], [], best)

    def test_counters_never_count_player_shots_claim(self):
        leg = {"eventId": "e9", "event_id": "e9",
               "market": "GG/NG", "specifier": "",
               "outcome": "No", "odds": 1.9}
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_PLAYER_SHOTS",
            "state": "claim", "legs": [leg]}]}}
        self.assertEqual(
            verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])

    def test_projection_refuses_duplicate_identity_row(self):
        entry = {"category": "STATS_BTTS",
                 "state": "bookable",
                 "legs": [native_leg(event="e9"),
                          native_leg(event="e9")]}
        projected = native.project_native_entries([entry])
        self.assertEqual(projected[0]["legs"], [], projected)
        self.assertEqual(projected[0]["state"],
                         "named_exception", projected)

    def test_best40_stamp_must_bind_to_the_leg(self):
        for audited_event in ("", None, "sr:match:other"):
            leg = persisted()
            leg["goal_verifier"]["evidence_audit"][
                "audited_eventId"] = audited_event
            cleaned = best40_builder._clean_leg(
                leg, "goat",
                {"unknown_origin": 0, "identity_fault": 0,
                 "malformed": 0})
            self.assertNotIn("goal_verifier", cleaned,
                             audited_event)
        leg = persisted()
        leg["goal_verifier"]["evidence_audit"]["faults"] = 7
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        self.assertIsNotNone(cleaned)

    def test_booking_refuses_inconsistent_line_identity(self):
        import oracle_native_booking as booking
        entry = {"category": "STATS_GOALS",
                 "state": "bookable",
                 "legs": [{"eventId": "e9",
                           "market": "Over/Under",
                           "specifier": "total=2.5",
                           "outcome": "Over 1.5",
                           "odds": 1.9}]}
        rows = booking.resolve_native_booking(
            [entry], {"slips": {}})
        self.assertNotEqual(rows[0]["state"],
                            "ready_to_book", rows)
        long_label = {"category": "STATS_BTTS",
                      "state": "x" * 5000,
                      "legs": [native_leg(event="e9")]}
        rows = booking.resolve_native_booking(
            [long_label], {"slips": {}})
        self.assertLess(len(rows[0]["reason"]), 300, rows)

    def test_projection_caps_entries_legs_and_text(self):
        entries = [{
            "category": "STATS_BTTS", "state": "bookable",
            "display": "d" * 5000,
            "legs": [native_leg(event="e%d" % i)
                     for i in range(80)]}
            for _ in range(40)]
        projected = native.project_native_entries(entries)
        self.assertLessEqual(len(projected), 25)
        for row in projected:
            self.assertLessEqual(len(row["legs"]), 50)
            self.assertLessEqual(len(row["display"]), 512)


class ReviewRoundFiveTest(unittest.TestCase):
    def test_audit_faults_stale_downgrade_never_supported(self):
        for extra in ({"faults": ["evidence_missing"]},
                      {"stale": True},
                      {"evidence_stale": True},
                      {"verdict_before_downgrade":
                       "NOT_SUPPORTED"}):
            leg = persisted()
            leg["goal_verifier"]["evidence_audit"].update(extra)
            cleaned = best40_builder._clean_leg(
                leg, "goat",
                {"unknown_origin": 0, "identity_fault": 0,
                 "malformed": 0})
            stamp = (cleaned.get("goal_verifier") or {}).get(
                "evidence_audit") or {}
            self.assertNotEqual(stamp.get("verdict"),
                                "SUPPORTED", extra)

    def test_counter_fallback_requires_emit_absent(self):
        leg = {"eventId": "e9", "event_id": "e9",
               "market": "GG/NG", "specifier": "",
               "outcome": "No", "odds": 1.9}
        native_cats = [{"key": "STATS_BTTS",
                        "category": "STATS_BTTS",
                        "state": "bookable", "legs": [leg]}]
        for emit in ({"rows": None}, {"rows": 7}, "text",
                     {"rows": []}):
            slips = {"categories": {}, "emit63": emit,
                     "native_categories": native_cats}
            self.assertEqual(
                verifier._native_claim_legs(slips), [], emit)
            self.assertEqual(
                list(acr._slip_legs(slips)), [], emit)

    def test_unlabelled_native_entry_never_claims_or_books(self):
        import oracle_native_booking as booking
        entry = {"category": "STATS_BTTS",
                 "legs": [native_leg(event="e9")]}
        board = board_emit63.emit_board(
            native_slips=[dict(entry, key="STATS_BTTS",
                               source_key="STATS_BTTS")])
        row = [r for r in board["rows"]
               if r["source_key"] == "STATS_BTTS"][0]
        self.assertNotEqual(row["state"], "claim", row)
        rows = booking.resolve_native_booking(
            [entry], {"slips": {}})
        self.assertNotEqual(rows[0]["state"],
                            "ready_to_book", rows)
        with self.assertRaises(ValueError):
            booking.journal_record_for(entry, "ABC123")

    def test_mapped_provenance_never_claims_or_books(self):
        import oracle_native_booking as booking
        leg = native_leg(event="e9")
        leg["chance_provenance"] = (
            "arbiter_final_confidence_mapped")
        entry = {"category": "STATS_BTTS",
                 "state": "bookable", "legs": [leg]}
        projected = native.project_native_entries([entry])
        self.assertEqual(projected[0]["legs"], [], projected)
        rows = booking.resolve_native_booking(
            [entry], {"slips": {}})
        self.assertNotEqual(rows[0]["state"],
                            "ready_to_book", rows)
        spaced = {"category": "STATS_BTTS",
                  "state": "bookable", "status": "held ",
                  "legs": [native_leg(event="e9")]}
        projected = native.project_native_entries([spaced])
        self.assertEqual(projected[0]["legs"], [], projected)

    def test_duplicate_native_entries_refuse(self):
        entries = [
            {"category": "STATS_BTTS",
             "state": "named_exception",
             "legs": [native_leg(event="e9")]},
            {"category": "STATS_BTTS", "state": "bookable",
             "legs": [native_leg(event="e9")]}]
        projected = native.project_native_entries(entries)
        for row in projected:
            self.assertEqual(row["legs"], [], row)
        board = board_emit63.emit_board(
            native_slips=projected)
        row = [r for r in board["rows"]
               if r["source_key"] == "STATS_BTTS"][0]
        self.assertNotEqual(row["state"], "claim", row)

    def test_hostile_shapes_refuse_never_crash(self):
        self.assertEqual(
            native.project_native_entries(
                [{"category": "STATS_BTTS",
                  "state": "bookable", "legs": 7}])[0]["legs"],
            [])
        slips = {"categories": {}, "emit63": {"rows": 7},
                 "native_categories": []}
        self.assertEqual(verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])

    def test_target_figures_match_shipped_legs(self):
        def chosen(event, outcome):
            leg = native_leg(event=event, outcome=outcome,
                             odds=2.0)
            leg.update({
                "fixture": "Home FC v Away FC",
                "story": "BTTS", "p_stats_win": 0.62,
                "p_stats_push": 0.0, "data_tier": 0,
                "story_strength": 0.62, "played_min": 10,
                "senior": True, "thin": False, "mid": "58",
                "key": "GG/NG||" + outcome})
            return leg
        pool = [chosen("e0", "Maybe")] + [
            chosen("e%d" % i, "Yes") for i in range(1, 9)]
        entries = native.build_native_categories(
            pool, legs_all=[], nonsenior_chosen=[],
            population_provenance=
            native.NATIVE_CHANCE_PROVENANCE)
        by_kind = {e["category"]: e for e in entries}
        for kind in ("STATS_ODDS100", "STATS_ODDS1000"):
            entry = by_kind[kind]
            if entry["legs"]:
                self.assertEqual(
                    entry["achieved_odds"],
                    entry["combined_odds"], entry)
                self.assertIn(
                    str(entry["achieved_odds"]),
                    entry["target_odds_explanation"], entry)
        best = by_kind["STATS_BEST"]
        self.assertEqual(
            best["stats_best_census"]["printed_count"],
            len(best["legs"]), best)
        btts = by_kind["STATS_BTTS"]
        # Alias rows stamp census bookable zero by design;
        # a claim row census matches its shipped legs.
        if btts["state"] != "alias":
            self.assertEqual(btts["census"]["bookable"],
                             len(btts["legs"]), btts)


class ReviewRoundSixTest(unittest.TestCase):
    def test_counters_refuse_marked_unlawful_legs(self):
        base = {"eventId": "e9", "event_id": "e9",
                "market": "GG/NG", "specifier": "",
                "outcome": "Yes", "odds": 1.9}
        marked = [
            dict(base, chance_provenance="mapped"),
            dict(base, gate_fail=True),
            dict(base, market="Both Halves Under 1.5",
                 specifier="total=1.5", outcome="Yes"),
            dict(base, outcome="NG"),
            dict(base, market="Correct Score",
                 outcome="0:0"),
            dict(base, story="PLAYER_SHOTS"),
        ]
        for leg in marked:
            slips = {"categories": {}, "emit63": {"rows": [{
                "section": "oracle_native",
                "source_key": "STATS_BTTS",
                "state": "claim", "legs": [leg]}]}}
            self.assertEqual(
                verifier._native_claim_legs(slips), [], leg)
            self.assertEqual(
                list(acr._slip_legs(slips)), [], leg)
            fallback = {"categories": {},
                        "native_categories": [{
                            "key": "STATS_BTTS",
                            "category": "STATS_BTTS",
                            "state": "bookable",
                            "legs": [leg]}]}
            self.assertEqual(
                verifier._native_claim_legs(fallback), [], leg)
            self.assertEqual(
                list(acr._slip_legs(fallback)), [], leg)
        # The one lawful exception still counts.
        lawful = dict(base, market="Both Halves Under 1.5",
                      specifier="total=1.5", outcome="No")
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_HALVES",
            "state": "claim", "legs": [lawful]}]}}
        self.assertEqual(
            len(verifier._native_claim_legs(slips)), 1)
        self.assertEqual(len(list(acr._slip_legs(slips))), 1)

    def test_audit_malformed_restrictive_fields_fail_closed(self):
        for extra in ({"faults": "evidence_missing"},
                      {"faults": {"a": 1}},
                      {"faults": [7]},
                      {"faults": ["x" * 500]},
                      {"verdict_before_downgrade": "unknown"},
                      {"verdict_before_downgrade":
                       "not_supported"},
                      {"stale": "true"}, {"stale": 1}):
            leg = persisted()
            leg["goal_verifier"]["evidence_audit"].update(extra)
            cleaned = best40_builder._clean_leg(
                leg, "goat",
                {"unknown_origin": 0, "identity_fault": 0,
                 "malformed": 0})
            stamp = (cleaned.get("goal_verifier") or {}).get(
                "evidence_audit") or {}
            self.assertNotEqual(stamp.get("verdict"),
                                "SUPPORTED", extra)
        leg = persisted()
        leg["evidence_verdict"] = "NOT_SUPPORTED"
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        stamp = (cleaned.get("goal_verifier") or {}).get(
            "evidence_audit") or {}
        self.assertNotEqual(stamp.get("verdict"), "SUPPORTED")

    def test_conflicting_entry_labels_refuse(self):
        import oracle_native_booking as booking
        cases = [
            {"category": "STATS_BTTS", "state": "bookable",
             "status": "lawful_empty",
             "legs": [native_leg(event="e9")]},
            {"category": "STATS_BTTS", "state": "bookable",
             "chance_provenance": "mapped",
             "legs": [native_leg(event="e9")]},
            {"key": "STATS_BTTS", "state": "bookable",
             "legs": [native_leg(event="e9")]},
            {"category": "STATS_BTTS", "state": "bookable",
             "legs": [native_leg(event="e%d" % i)
                      for i in range(51)]},
        ]
        for entry in cases:
            projected = native.project_native_entries([entry])
            self.assertEqual(projected[0]["legs"], [],
                             (entry.get("status"), projected))
            rows = booking.resolve_native_booking(
                [dict(entry)], {"slips": {}})
            self.assertNotEqual(rows[0]["state"],
                                "ready_to_book", entry)


class MixedRowAgreementTest(unittest.TestCase):
    def test_mixed_row_claims_nothing_and_books_nothing(self):
        import oracle_native_booking as booking
        entry = {"category": "STATS_BTTS", "state": "bookable",
                 "legs": [native_leg(event="e9"),
                          native_leg(event="e10", outcome="No")]}
        projected = native.project_native_entries([dict(entry)])
        self.assertEqual(projected[0]["legs"], [])
        self.assertNotEqual(projected[0]["state"], "bookable")
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertNotEqual(rows[0]["state"], "ready_to_book")

    def test_category_story_mismatch_claims_nothing(self):
        import oracle_native_booking as booking
        entry = {"category": "STATS_CARDS", "state": "bookable",
                 "legs": [native_leg(event="e9")]}
        projected = native.project_native_entries([dict(entry)])
        self.assertEqual(projected[0]["legs"], [])
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertNotEqual(rows[0]["state"], "ready_to_book")


class ReviewRoundEightTest(unittest.TestCase):
    def test_counters_refuse_basis_and_simulated_legs(self):
        cards = {"eventId": "e9", "event_id": "e9",
                 "market": "Cards", "specifier": "total=3.5",
                 "outcome": "Over 3.5", "odds": 1.9,
                 "story": "CARDS"}
        simulated = {"eventId": "e9", "event_id": "e9",
                     "market": "GG/NG", "specifier": "",
                     "outcome": "Yes", "odds": 1.9,
                     "story": "BTTS",
                     "league": "Simulated Reality League"}
        for leg in (cards, simulated):
            slips = {"categories": {}, "emit63": {"rows": [{
                "section": "oracle_native",
                "source_key": "STATS_BTTS",
                "state": "claim", "legs": [leg]}]}}
            self.assertEqual(
                verifier._native_claim_legs(slips), [], leg)
            self.assertEqual(
                list(acr._slip_legs(slips)), [], leg)

    def test_booking_eligible_false_bookable_refuses(self):
        import oracle_native_booking as booking
        entry = {"category": "STATS_BTTS", "state": "bookable",
                 "booking_eligible": False,
                 "legs": [native_leg(event="e9")]}
        projected = native.project_native_entries([dict(entry)])
        self.assertEqual(projected[0]["legs"], [])
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertNotEqual(rows[0]["state"], "ready_to_book")
        alias = dict(entry, state="alias",
                     alias_of="STATS_GOALS")
        projected = native.project_native_entries([alias])
        self.assertEqual(len(projected[0]["legs"]), 1)

    def test_projection_bounds_non_text_echo(self):
        entry = {"category": "STATS_BTTS", "state": "bookable",
                 "display": {"x": "y" * 1000},
                 "reason": ["z" * 1000],
                 "notes": {"a": 1},
                 "legs": [native_leg(event="e9")]}
        projected = native.project_native_entries([entry])
        self.assertIsInstance(projected[0]["display"], str)
        self.assertLessEqual(len(projected[0]["display"]), 512)
        self.assertTrue(projected[0]["reason"] is None
                        or isinstance(projected[0]["reason"],
                                      str))
        self.assertTrue(projected[0]["notes"] is None
                        or isinstance(projected[0]["notes"],
                                      str))


class CounterMixedRowTest(unittest.TestCase):
    def test_counter_mixed_row_claims_nothing(self):
        lawful = {"eventId": "e9", "event_id": "e9",
                  "market": "GG/NG", "specifier": "",
                  "outcome": "Yes", "odds": 1.9,
                  "story": "BTTS"}
        banned = dict(lawful, eventId="e10", event_id="e10",
                      outcome="No")
        shapes = [[lawful, banned], [lawful, "junk"],
                  [dict(lawful, eventId="e%d" % i,
                        event_id="e%d" % i)
                   for i in range(51)]]
        for legs in shapes:
            slips = {"categories": {}, "emit63": {"rows": [{
                "section": "oracle_native",
                "source_key": "STATS_BTTS",
                "state": "claim", "legs": legs}]}}
            self.assertEqual(
                verifier._native_claim_legs(slips), [])
            self.assertEqual(list(acr._slip_legs(slips)), [])
            fallback = {"categories": {},
                        "native_categories": [{
                            "category": "STATS_BTTS",
                            "state": "bookable",
                            "legs": legs}]}
            self.assertEqual(
                verifier._native_claim_legs(fallback), [])
            self.assertEqual(
                list(acr._slip_legs(fallback)), [])
        cards_row = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_CARDS",
            "state": "claim", "legs": [lawful]}]}}
        self.assertEqual(
            verifier._native_claim_legs(cards_row), [])
        self.assertEqual(list(acr._slip_legs(cards_row)), [])


class RestrictiveEmitRowTest(unittest.TestCase):
    def test_counter_emit_row_restrictive_fields_refuse(self):
        lawful = {"eventId": "e9", "event_id": "e9",
                  "market": "GG/NG", "specifier": "",
                  "outcome": "Yes", "odds": 1.9,
                  "story": "BTTS"}
        for extra in ({"named_exception": True},
                      {"census_only": True},
                      {"print_only": True},
                      {"status": "lawful_empty"},
                      {"status": "held"},
                      {"primary_state": "lawful_empty"},
                      {"chance_provenance": "mapped"}):
            row = {"section": "oracle_native",
                   "source_key": "STATS_BTTS",
                   "state": "claim", "legs": [lawful]}
            row.update(extra)
            slips = {"categories": {},
                     "emit63": {"rows": [row]}}
            self.assertEqual(
                verifier._native_claim_legs(slips), [], extra)
            self.assertEqual(
                list(acr._slip_legs(slips)), [], extra)
        line = dict(lawful, market="Cards",
                    specifier="total=3.5",
                    outcome="Over 2.5", story="BTTS")
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_BTTS",
            "state": "claim", "legs": [line]}]}}
        self.assertEqual(verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])

    def test_emit_guard_restrictive_status_and_provenance(self):
        import board_emit63
        reg = {"section": "oracle_native"}
        for extra in ({"status": "lawful_empty"},
                      {"chance_provenance": "mapped"},
                      {"booking_eligible": False}):
            slip = {"category": "STATS_BTTS",
                    "state": "bookable",
                    "legs": [native_leg(event="e9")]}
            slip.update(extra)
            guarded = board_emit63._native_state_guard(
                reg, slip)
            self.assertEqual(guarded["legs"], [], extra)


class CounterBookingEligibleTest(unittest.TestCase):
    def test_counter_booking_eligible_false_refuses(self):
        lawful = {"eventId": "e9", "event_id": "e9",
                  "market": "GG/NG", "specifier": "",
                  "outcome": "Yes", "odds": 1.9,
                  "story": "BTTS"}
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_BTTS", "state": "claim",
            "booking_eligible": False, "legs": [lawful]}]}}
        self.assertEqual(verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])
        fallback = {"categories": {}, "native_categories": [{
            "category": "STATS_BTTS", "state": "bookable",
            "booking_eligible": False, "legs": [lawful]}]}
        self.assertEqual(
            verifier._native_claim_legs(fallback), [])
        self.assertEqual(list(acr._slip_legs(fallback)), [])
        alias = {"categories": {}, "native_categories": [{
            "category": "STATS_BTTS", "state": "alias",
            "booking_eligible": False, "legs": [lawful]}]}
        self.assertEqual(
            len(verifier._native_claim_legs(alias)), 1)
        self.assertEqual(len(list(acr._slip_legs(alias))), 1)


class HonestRowRefusalTest(unittest.TestCase):
    def test_family345_primary_bookable_row_claims(self):
        import oracle_native_booking as booking
        entry = {"category": "NONSENIOR",
                 "primary_state": "bookable",
                 "booking_eligible": False,
                 "legs": [native_leg(event="e9")]}
        projected = native.project_native_entries([dict(entry)])
        self.assertEqual(projected[0]["state"], "bookable")
        self.assertEqual(len(projected[0]["legs"]), 1)
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertEqual(rows[0]["state"], "ready_to_book")

    def test_basis_proven_cards_leg_counts_after_projection(self):
        leg = native_leg(event="e9", market="Cards",
                         outcome="Over 3.5",
                         specifier="total=3.5")
        leg["story"] = "CARDS"
        leg["pricing_basis"] = {
            "proven": True, "sample_home": 20,
            "sample_away": 18, "rate_home": 2.1,
            "rate_away": 1.9, "opponent_adjusted": True,
            "story": "CARDS", "eventId": "e9",
            "provenance_home": "home cards sample source",
            "provenance_away": "away cards sample source",
            "referee_basis": "referee cards record source"}
        entry = {"category": "STATS_CARDS",
                 "state": "bookable",
                 "booking_eligible": True, "legs": [leg]}
        projected = native.project_native_entries([entry])
        self.assertEqual(len(projected[0]["legs"]), 1)
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_CARDS", "state": "claim",
            "legs": projected[0]["legs"]}]}}
        self.assertEqual(
            len(verifier._native_claim_legs(slips)), 1)
        self.assertEqual(len(list(acr._slip_legs(slips))), 1)


class CounterIdentityChanceTest(unittest.TestCase):
    def test_counter_refuses_identity_chance_odds_faults(self):
        base = native_leg(event="e9")
        projected = native.project_native_entries([{
            "category": "STATS_BTTS", "state": "bookable",
            "booking_eligible": True, "legs": [dict(base)]}])
        honest = projected[0]["legs"][0]
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_BTTS", "state": "claim",
            "legs": [honest]}]}}
        self.assertEqual(
            len(verifier._native_claim_legs(slips)), 1)
        faults = []
        leg = dict(honest)
        leg["bookAs"] = {"market_name": "Over/Under",
                         "specifier": "total=2.5",
                         "selection_desc": "Over 2.5"}
        faults.append(leg)
        faults.append(dict(honest, p_stats=9, p_stats_win=9))
        faults.append(dict(honest, odds=0.5))
        faults.append(dict(honest, p_stats=None,
                           p_stats_win=None))
        leg = dict(honest)
        leg["bookAs"] = {"market_name": "GG/NG",
                         "specifier": "",
                         "selection_desc": "No"}
        faults.append(leg)
        for leg in faults:
            slips = {"categories": {}, "emit63": {"rows": [{
                "section": "oracle_native",
                "source_key": "STATS_BTTS", "state": "claim",
                "legs": [leg]}]}}
            self.assertEqual(
                verifier._native_claim_legs(slips), [], leg)
            self.assertEqual(
                list(acr._slip_legs(slips)), [], leg)


class BookingEligibleShapeTest(unittest.TestCase):
    def test_non_boolean_false_stamp_refuses(self):
        import oracle_native_booking as booking
        for value in (0, "false", "False", "no"):
            entry = {"category": "STATS_BTTS",
                     "state": "bookable",
                     "booking_eligible": value,
                     "legs": [native_leg(event="e9")]}
            projected = native.project_native_entries(
                [dict(entry)])
            self.assertEqual(projected[0]["legs"], [], value)
            rows = booking.resolve_native_booking(
                [dict(entry)], {"slips": {}})
            self.assertNotEqual(rows[0]["state"],
                                "ready_to_book", value)
            fallback = {"categories": {},
                        "native_categories": [dict(entry)]}
            self.assertEqual(
                verifier._native_claim_legs(fallback), [],
                value)


class IdentityBoundTest(unittest.TestCase):
    def test_long_identity_and_unlawful_identity_refuse(self):
        long_market = "Total Goals " + "goals " * 100
        leg = native_leg(event="e9", market=long_market,
                         outcome="Over 2.5",
                         specifier="total=2.5")
        leg["story"] = "GOALS"
        projected = native.project_native_entries([{
            "category": "STATS_GOALS", "state": "bookable",
            "booking_eligible": True, "legs": [leg]}])
        self.assertEqual(projected[0]["legs"], [])
        bad = {"eventId": "e9", "event_id": "e9",
               "market": "Total Goals", "specifier": "total=2.5",
               "outcome": "Yes", "odds": 2.0, "story": "GOALS",
               "chance_provenance":
                   native.NATIVE_CHANCE_PROVENANCE}
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_GOALS", "state": "claim",
            "legs": [bad]}]}}
        self.assertEqual(verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])

    def test_referee_not_used_basis_travels(self):
        leg = native_leg(event="e9", market="Cards",
                         outcome="Over 3.5",
                         specifier="total=3.5")
        leg["story"] = "CARDS"
        leg["pricing_basis"] = {
            "proven": True, "sample_home": 20,
            "sample_away": 18, "rate_home": 2.1,
            "rate_away": 1.9, "opponent_adjusted": True,
            "story": "CARDS", "eventId": "e9",
            "provenance_home": "home cards sample source",
            "provenance_away": "away cards sample source",
            "referee_not_used": True}
        projected = native.project_native_entries([{
            "category": "STATS_CARDS", "state": "bookable",
            "booking_eligible": True, "legs": [leg]}])
        self.assertEqual(len(projected[0]["legs"]), 1)
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_CARDS", "state": "claim",
            "legs": projected[0]["legs"]}]}}
        self.assertEqual(
            len(verifier._native_claim_legs(slips)), 1)


class NativeMarkerAllowlistTest(unittest.TestCase):
    def test_story_only_unlawful_identity_refuses(self):
        import oracle_native_booking as booking
        leg = {"eventId": "sr:match:1", "event_id": "sr:match:1",
               "market": "Exact Goals", "specifier": "",
               "outcome": "0-1", "odds": 2.0, "story": "GOALS"}
        entry = {"category": "STATS_GOALS", "state": "bookable",
                 "booking_eligible": True, "legs": [leg]}
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertNotEqual(rows[0]["state"], "ready_to_book")
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_GOALS", "state": "claim",
            "legs": [leg]}]}}
        self.assertEqual(verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])
        prov = dict(leg)
        del prov["story"]
        prov["chance_provenance"] = \
            native.NATIVE_CHANCE_PROVENANCE
        slips["emit63"]["rows"][0]["legs"] = [prov]
        self.assertEqual(verifier._native_claim_legs(slips), [])
        book_only = dict(prov)
        del book_only["chance_provenance"]
        book_only["book_as"] = {
            "market_name": "Exact Goals", "specifier": "",
            "selection_desc": "0-1"}
        entry["legs"] = [book_only]
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertNotEqual(rows[0]["state"], "ready_to_book")


class AliasRestrictiveStampTest(unittest.TestCase):
    def test_alias_label_does_not_forgive_restrictive_stamp(self):
        import oracle_native_booking as booking
        entry = {"category": "STATS_BTTS", "state": "bookable",
                 "primary_state": "alias",
                 "booking_eligible": False,
                 "legs": [native_leg(event="e9")]}
        self.assertEqual(
            native.restrictive_native_state(entry),
            "named_exception")
        rows = booking.resolve_native_booking(
            [dict(entry)], {"slips": {}})
        self.assertNotEqual(rows[0]["state"], "ready_to_book")
        pure_alias = {"category": "STATS_BTTS",
                      "state": "alias",
                      "booking_eligible": False,
                      "legs": [native_leg(event="e9")]}
        self.assertEqual(
            native.restrictive_native_state(pure_alias),
            "alias")


class OddsBoundTest(unittest.TestCase):
    def test_odds_bound_and_huge_values_refuse(self):
        import math
        for odds in (2000000, math.inf, 10 ** 400):
            leg = native_leg(event="e9", odds=odds)
            projected = native.project_native_entries([{
                "category": "STATS_BTTS", "state": "bookable",
                "booking_eligible": True, "legs": [leg]}])
            self.assertEqual(projected[0]["legs"], [], odds)
            slips = {"categories": {}, "emit63": {"rows": [{
                "section": "oracle_native",
                "source_key": "STATS_BTTS", "state": "claim",
                "legs": [dict(leg, market="GG/NG",
                              outcome="Yes",
                              specifier="")]}]}}
            self.assertEqual(
                verifier._native_claim_legs(slips), [], odds)
            self.assertEqual(
                list(acr._slip_legs(slips)), [], odds)
        huge_chance = dict(native_leg(event="e9"),
                           market="GG/NG", outcome="Yes",
                           specifier="", p_stats=10 ** 400)
        slips = {"categories": {}, "emit63": {"rows": [{
            "section": "oracle_native",
            "source_key": "STATS_BTTS", "state": "claim",
            "legs": [huge_chance]}]}}
        self.assertEqual(verifier._native_claim_legs(slips), [])
        self.assertEqual(list(acr._slip_legs(slips)), [])
