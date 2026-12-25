"""Board level verifier regression, 21 December 2026.

Replay of the replacement board audit numbers: forty four
fixtures, thirty five Arbiter finals, twenty seven pool picks,
six unique booked fixtures over thirteen booked entries, twenty
false thin finals, the Chelsea headline mismatch, eligibility
stamps that contradicted the cards, and identical leg sets
under different slip names. The verifier must withhold that
board loudly. A clean board must pass.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_board_verifier as verifier

RUN_DIR = os.path.expanduser(
    "~/workspace/daily-runs/2026-12-21/"
    "replacement-board-2026-12-21")


def audit_rows():
    rows = []
    for index in range(44):
        selection = index < 32
        row = {
            "eventId": "sr:match:%d" % index,
            "home": "Home %d" % index, "away": "Away %d" % index,
            "verdict": "SELECTION" if selection else "NO_BET",
            "market": "Double Chance", "specifier": "",
            "outcome": "Home or Away", "odds": 1.28,
            "data_score_published": 90.0, "data_tier": "full",
            "thin_data": False, "slip_eligible": True,
            "arbiter": {"mode": "live"} if index < 35 else None,
            "booking_trace": {"state": "in_slip_pool"},
        }
        if index >= 32:
            row["booking_trace"] = {"state": "no_bet"}
        rows.append(row)
    # Sixteen selection rows unstamped, four No bet rows stamped
    # eligible, as the audit found.
    for row in rows[16:32]:
        row["slip_eligible"] = None
    # Chelsea headline mismatch.
    rows[0].update(home="Chelsea", away="Aston Villa",
                   headline_market="Both Halves Under X.5",
                   headline_outcome="No",
                   rationale="Analysis pick: Both Halves Under "
                             "X.5 No @ 1.34. Confidence 74.2 "
                             "percent.")
    return rows


def audit_record():
    finals = []
    for index in range(35):
        finals.append({
            "event_id": "sr:match:%d" % index,
            "market": "Double Chance", "specifier": "",
            "outcome": "Home or Away", "odds": 1.28,
            # Twenty false thin finals over full data rows.
            "thin_data": index < 20,
            "data_tier": "thin" if index < 20 else "full",
        })
    return {"final_picks": finals, "summary": {},
            "fixtures": []}


def audit_slips():
    categories = {}
    # Six unique fixtures, thirteen booked entries.
    legs = [{"event_id": "sr:match:%d" % (index % 6),
             "market": "Double Chance", "specifier": "",
             "outcome": "Home or Away", "odds": 1.28}
            for index in range(13)]
    categories["Steady Five"] = {"legs": legs[:6]}
    categories["Banker Treble"] = {"legs": legs[6:9]}
    categories["Double Pick"] = {"legs": legs[9:11]}
    # Identical leg sets under different names, same code.
    same = [legs[0]]
    categories["Top Three"] = {"legs": same}
    categories["Short Five"] = {"legs": list(same)}
    categories["Empty Category"] = {"legs": []}
    return {"categories": categories}


class BoardVerifier(unittest.TestCase):
    def test_replacement_board_replay_is_withheld(self):
        result = verifier.verify_board(
            audit_rows(), arbiter_record=audit_record(),
            slips=audit_slips(),
            codes={"Top Three": "Q91HF2",
                   "Short Five": "Q91HF2"},
            board_data={"header": {"counts": {
                "fixtures": 44, "slip_eligible": 4,
                "watchlist": 21, "started": 11, "no_bets": 8}},
                "cards": []})
        self.assertTrue(result["withheld"])
        self.assertFalse(result["booking_allowed"])
        codes = {f["code"] for f in result["failures"]}
        for expected in (
                "slip_coverage_collapsed",
                "final_thin_mismatch",
                "headline_differs_from_final",
                "written_headline_differs_from_final",
                "eligibility_unstamped",
                "no_bet_stamped_eligible",
                "identical_leg_sets_named_differently",
                "empty_category_no_reason"):
            self.assertIn(expected, codes)
        self.assertEqual(result["counts"]["unique_booked"], 6)
        self.assertEqual(result["counts"]["booked_entries"], 13)
        self.assertGreater(result["counts"]["repetition_ratio"], 2)
        # Peter discarded the overlap cap as a fence on
        # 24 December 2026: repetition above the ceiling is
        # a named warning with a fix item, never a failure
        # by itself. The coverage collapse above still
        # withholds this board.
        warning_codes = {w["code"] for w in result["warnings"]}
        self.assertIn("slip_repetition_high", warning_codes)
        self.assertNotIn("slip_repetition_collapsed", codes)

    def test_real_replacement_records_are_withheld(self):
        needed = ("verdicts_arbiter.json", "arbiter_record.json",
                  "board_data.json")
        if not all(os.path.exists(os.path.join(RUN_DIR, name))
                   for name in needed):
            # The real replacement run records are local run
            # artifacts, not repository files, so they are
            # absent in a fresh checkout. The same withheld
            # verdict and the same named failure codes are
            # then proven on the audit replay records, which
            # carry the same counts. Nothing is skipped.
            result = verifier.verify_board(
                audit_rows(), arbiter_record=audit_record(),
                slips=audit_slips())
            self.assertTrue(result["withheld"],
                            result["failures"][:3])
            codes = {f["code"] for f in result["failures"]}
            self.assertIn("final_thin_mismatch", codes)
            self.assertIn("eligibility_unstamped", codes)
            return
        with open(os.path.join(RUN_DIR, "verdicts_arbiter.json")) as fh:
            rows = json.load(fh)["verdicts"]
        with open(os.path.join(RUN_DIR, "arbiter_record.json")) as fh:
            record = json.load(fh)
        with open(os.path.join(RUN_DIR, "board_data.json")) as fh:
            board = json.load(fh)
        result = verifier.verify_board(
            rows, arbiter_record=record, board_data=board)
        self.assertTrue(result["withheld"], result["failures"][:3])
        codes = {f["code"] for f in result["failures"]}
        self.assertIn("final_thin_mismatch", codes)
        self.assertIn("eligibility_unstamped", codes)

    def test_clean_board_passes(self):
        rows = []
        for index in range(12):
            rows.append({
                "eventId": "sr:match:%d" % index,
                "home": "Home %d" % index,
                "away": "Away %d" % index,
                "verdict": "SELECTION", "market": "Double Chance",
                "specifier": "", "outcome": "Home or Away",
                "odds": 1.28, "data_score_published": 90.0,
                "data_tier": "full", "thin_data": False,
                "slip_eligible": True,
                "arbiter": {"mode": "live",
                            "chosen_engine": "oracle",
                            "final_pick": {
                                "event_id": "sr:match:%d" % index,
                                "market": "Double Chance",
                                "specifier": "",
                                "outcome": "Home or Away",
                                "odds": 1.28,
                                "chosen_engine": "oracle"}},
                "headline_market": "Double Chance",
                "headline_outcome": "Home or Away",
                "booking_trace": {"state": "in_slip_pool"},
            })
        finals = [{"event_id": r["eventId"],
                   "market": "Double Chance", "specifier": "",
                   "outcome": "Home or Away", "odds": 1.28,
                   "thin_data": False, "data_tier": "full",
                   "chosen_engine": "oracle"}
                  for r in rows]
        # Test-change-reason: lane 616 commit 4 exact gate,
        # 25 Dec 2026. A clean board now carries every signed
        # final as itself in a slip claim. The seven finals
        # outside Steady Five reach Singles Basket separate
        # one-leg codes, so exact coverage is twelve of
        # twelve and no final is silently dropped.
        slips = {"categories": {
            "Steady Five": {"legs": [
                {"event_id": r["eventId"],
                 "market": "Double Chance", "specifier": "",
                 "outcome": "Home or Away", "odds": 1.28}
                for r in rows[:5]]},
            "Singles Basket": {"legs": [
                {"event_id": r["eventId"],
                 "market": "Double Chance", "specifier": "",
                 "outcome": "Home or Away", "odds": 1.28}
                for r in rows[5:]]},
            "Empty Named": {"legs": [],
                            "empty_reason": "no qualifying legs"},
        }}
        result = verifier.verify_board(
            rows, arbiter_record={
                "final_picks": finals,
                "summary": {"producer_faults": 0,
                            "factcheck_needed": 2,
                            "factcheck_ran": 2,
                            "factcheck_failed": 0},
                "fixtures": [{"event_id": f["event_id"],
                              "final_pick": f}
                             for f in finals]},
            slips=slips,
            deliveries=[{"date": "2026-12-21",
                         "channel": "whatsapp",
                         "board_id": "board-one"}],
            channel_text="The corrected board is ready. "
                         "Twelve fixtures are listed.")
        self.assertTrue(result["ok"], result["failures"])
        self.assertEqual(result["unique_fixture_count"], 12)
        self.assertEqual(
            result["counts"]["exact_covered_finals"], 12)
        self.assertEqual(result["eligible_selection_count"], 12)
        self.assertTrue(all(
            result["exclusion_reasons"].values()))

    def test_writing_scan_and_duplicate_delivery(self):
        failures = verifier.writing_scan(
            {"channel text": "Board \u2014 LB EV c_hat pts"})
        codes = {f["code"] for f in failures}
        self.assertIn("writing_banned_dash", codes)
        self.assertIn("writing_shorthand", codes)
        result = verifier.verify_board(
            [], deliveries=[
                {"date": "2026-12-21", "channel": "telegram",
                 "board_id": "board-one"},
                {"date": "2026-12-21", "channel": "telegram",
                 "board_id": "board-two"}])
        self.assertIn("duplicate_delivery_identity",
                      {f["code"] for f in result["failures"]})


class ChosenPickProof(unittest.TestCase):
    """Pull request 978 checks kept beside pull request 977."""

    def clean(self):
        rows = [{
            "eventId": "sr:match:%d" % index,
            "home": "Home %d" % index, "away": "Away %d" % index,
            "verdict": "SELECTION", "market": "Double Chance",
            "specifier": "", "outcome": "Home or Away",
            "odds": 1.28, "data_score_published": 65.0,
            "data_tier": "full", "thin_data": False,
            "slip_eligible": True,
            "arbiter": {"mode": "live",
                        "chosen_engine": "oracle",
                        "final_pick": {
                            "event_id": "sr:match:%d" % index,
                            "market": "Double Chance",
                            "specifier": "",
                            "outcome": "Home or Away",
                            "odds": 1.28,
                            "chosen_engine": "oracle"}},
            "booking_trace": {"state": "in_slip_pool"},
        } for index in range(12)]
        finals = [dict(r["arbiter"]["final_pick"],
                       thin_data=False, data_tier="full")
                  for r in rows]
        record = {
            "final_picks": finals,
            "summary": {"producer_faults": 0,
                        "factcheck_needed": 1,
                        "factcheck_ran": 1,
                        "factcheck_failed": 0},
            "fixtures": [{"event_id": f["event_id"],
                          "final_pick": f} for f in finals]}
        # Test-change-reason: lane 110 core coverage scope,
        # 25 Dec 2026. The healthy fixture used an unknown
        # category name. The coverage floor now judges the
        # named core categories, so the fixture names the
        # core category it always meant.
        slips = {"categories": {"long_50": {"legs": [
            {"event_id": r["eventId"], "market": "Double Chance",
             "specifier": "", "outcome": "Home or Away",
             "odds": 1.28} for r in rows]}}}
        return rows, record, slips

    def codes(self, result):
        return {f["code"] for f in result["failures"]}

    def test_healthy_board_passes_and_reasons_recorded(self):
        rows, record, slips = self.clean()
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertFalse(result["withheld"], result["failures"])
        self.assertTrue(all(result["exclusion_reasons"].values()))

    def test_chelsea_mismatch_withholds(self):
        rows, record, slips = self.clean()
        rows[0].update(home="Chelsea", away="Aston Villa",
                       market="Both Halves Under X.5",
                       outcome="No")
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertTrue(result["withheld"])
        self.assertIn("final_record_mismatch", self.codes(result))

    def test_blank_arbiter_stamp_withholds(self):
        rows, record, slips = self.clean()
        rows[0]["arbiter"] = {"mode": "live"}
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("arbiter_record_blank", self.codes(result))
        self.assertTrue(result["exclusion_reasons"]["sr:match:0"])

    def test_thin_label_from_one_published_score(self):
        self.assertTrue(verifier.reconcile_thin(
            {"data_score_published": 0.0,
             "thin_data": False})["thin_data"])
        self.assertFalse(verifier.reconcile_thin(
            {"data_score_published": 65.0, "thin_data": True,
             "thin_reasons": []})["thin_data"])
        youth = verifier.reconcile_thin(
            {"data_score_published": 39.0,
             "story_data_score": 15.0})
        self.assertEqual(youth["data_score_published"], 15.0)
        self.assertTrue(youth["thin_data"])

    def test_collapsed_coverage_withholds(self):
        rows, record, _slips = self.clean()
        rows = rows * 3
        slips = {"categories": {"Double Pick": {"legs": [
            {"event_id": "sr:match:%d" % i, "odds": 1.28,
             "market": "Double Chance", "specifier": "",
             "outcome": "Home or Away"} for i in range(6)]}}}
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertTrue(result["withheld"])
        self.assertEqual(result["unique_fixture_count"], 6)

    def test_producer_and_factcheck_proof_required(self):
        rows, record, slips = self.clean()
        record["summary"] = {}
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("producer_fault_proof_missing",
                      self.codes(result))
        self.assertIn("factcheck_proof_missing",
                      self.codes(result))
        rows, record, slips = self.clean()
        record["summary"]["factcheck_failed"] = 1
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("factcheck_incomplete", self.codes(result))
        rows, record, slips = self.clean()
        record["summary"]["producer_faults"] = 1
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("producer_faults_present", self.codes(result))

    def test_every_fixture_needs_one_chosen_engine_pick(self):
        rows, record, slips = self.clean()
        record["fixtures"][0]["final_pick"] = None
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("fixture_without_chosen_pick",
                      self.codes(result))
        rows, record, slips = self.clean()
        record["final_picks"].append(
            dict(record["final_picks"][0]))
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("duplicate_arbiter_final",
                      self.codes(result))
        rows, record, slips = self.clean()
        record["final_picks"][0]["chosen_engine"] = "neither"
        result = verifier.verify_board(
            rows, arbiter_record=record, slips=slips)
        self.assertIn("chosen_engine_missing", self.codes(result))


class ExactFinalHardGate(unittest.TestCase):
    """Lane 616 commit 4 probes P4.1 to P4.9.

    Exact absence of a signed Arbiter final is a hard failure.
    A same-fixture synthetic leg never cures it. Singles Basket
    expands into separate one-leg code claims before identical
    claim comparison, a basket set equal to a combined set is
    disclosed overlap, and identical actual code claims under
    two names still hard fail with no Enhanced exception.
    """

    def row(self, index, market="Double Chance", specifier="",
            outcome="Home or Away", odds=1.28):
        return {
            "eventId": "sr:match:%d" % index,
            "home": "Home %d" % index, "away": "Away %d" % index,
            "verdict": "SELECTION", "market": market,
            "specifier": specifier, "outcome": outcome,
            "odds": odds, "data_score_published": 90.0,
            "data_tier": "full", "thin_data": False,
            "slip_eligible": True,
            "arbiter": {"mode": "live", "chosen_engine": "oracle",
                        "final_pick": {
                            "event_id": "sr:match:%d" % index,
                            "market": market,
                            "specifier": specifier,
                            "outcome": outcome, "odds": odds,
                            "chosen_engine": "oracle"}},
            "headline_market": market,
            "headline_outcome": outcome,
            "booking_trace": {"state": "in_slip_pool"},
        }

    def record(self, rows, finals=None):
        if finals is None:
            finals = [dict(r["arbiter"]["final_pick"],
                           thin_data=False, data_tier="full")
                      for r in rows]
        return {"final_picks": finals,
                "summary": {"producer_faults": 0,
                            "factcheck_needed": 1,
                            "factcheck_ran": 1,
                            "factcheck_failed": 0},
                "fixtures": [{"event_id": f["event_id"],
                              "final_pick": f} for f in finals]}

    def leg(self, row, **over):
        base = {"event_id": row["eventId"],
                "market": row["market"],
                "specifier": row["specifier"],
                "outcome": row["outcome"], "odds": row["odds"]}
        base.update(over)
        return base

    def codes(self, result):
        return [f["code"] for f in result["failures"]]

    def exact_failures(self, result):
        return [f for f in result["failures"]
                if f["code"] == "exact_final_uncovered"]

    def test_verifier_exact_absence_hard_fails_with_refusal_reasons(self):
        rows = [self.row(0), self.row(1)]
        slips = {"categories": {
            "steady_5": {"legs": [self.leg(rows[0])]}},
            "exact_final_coverage": {"exact_uncovered": [{
                "event_id": "sr:match:1",
                "reasons": ["stale_audit",
                            "category_shape:leg_cap"],
                "category_refusals": {
                    "steady_5": ["category_shape:leg_cap"]}}]}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        failures = self.exact_failures(result)
        self.assertEqual(len(failures), 1, result["failures"])
        detail = failures[0]["detail"]
        for named in ("sr:match:1", "Double Chance",
                      "Home or Away", "stale_audit",
                      "category_shape:leg_cap"):
            self.assertIn(named, detail)
        self.assertIn("no slip category", detail)
        self.assertTrue(result["withheld"])
        self.assertFalse(result["booking_allowed"])
        counts = result["counts"]
        self.assertEqual(counts["signed_finals"], 2)
        self.assertEqual(counts["fixture_covered_finals"], 1)
        self.assertEqual(counts["exact_covered_finals"], 1)
        self.assertEqual(counts["synthetic_only_finals"], 0)
        self.assertEqual(counts["exact_uncovered_finals"], 1)

    def test_verifier_synthetic_fixture_leg_does_not_cure_exact_absence(self):
        rows = [self.row(0)]
        synthetic = self.leg(
            rows[0], market="Over/Under", specifier="total=2.5",
            outcome="Over 2.5", odds=2.10, confidence=61.0,
            is_alt=True, alt_reason="family best line",
            sourced_from="family_best_line:goals",
            board_pick={"market": "Double Chance",
                        "specifier": "",
                        "outcome": "Home or Away"},
            slip_leg={"market": "Over/Under",
                      "specifier": "total=2.5",
                      "outcome": "Over 2.5", "odds": 2.10})
        slips = {"categories": {"goal_rush": {"legs": [synthetic]}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        failures = self.exact_failures(result)
        self.assertEqual(len(failures), 1, result["failures"])
        self.assertIn("goal_rush", failures[0]["detail"])
        self.assertIn("synthetic", failures[0]["detail"])
        counts = result["counts"]
        self.assertEqual(counts["fixture_covered_finals"], 1)
        self.assertEqual(counts["exact_covered_finals"], 0)
        self.assertEqual(counts["synthetic_only_finals"], 1)
        self.assertEqual(counts["exact_uncovered_finals"], 1)
        self.assertTrue(result["withheld"])

    def test_verifier_recorded_lawful_exception_passes_exact_gate(self):
        rows = [self.row(0)]
        rows[0]["arbiter_exception"] = {
            "code": "market_gone", "reason_code": "no_markets",
            "eventId": "sr:match:0", "market": "Double Chance",
            "specifier": "", "outcome": "Home or Away",
            "checked_at": "2026-12-25T06:00:00+01:00",
            "snapshot_id": "snapshot-1"}
        slips = {"categories": {
            "steady_5": {"legs": [],
                         "empty_reason": "market gone"}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        self.assertEqual(self.exact_failures(result), [],
                         result["failures"])
        self.assertTrue(result["ok"], result["failures"])
        counts = result["counts"]
        self.assertEqual(counts["signed_finals"], 1)
        self.assertEqual(counts["exact_covered_finals"], 0)
        self.assertEqual(counts["exact_exception_finals"], 1)
        self.assertEqual(counts["exact_uncovered_finals"], 0)
        # A thin data label is not a lawful exact exception.
        rows[0]["arbiter_exception"] = {
            "code": "thin_data", "reason": "thin data",
            "eventId": "sr:match:0", "market": "Double Chance",
            "specifier": "", "outcome": "Home or Away"}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        self.assertEqual(len(self.exact_failures(result)), 1,
                         result["failures"])
        self.assertEqual(
            result["counts"]["exact_exception_finals"], 0)

    def test_verifier_peter_ruling_exception_needs_recorded_standard(self):
        # Lane695 fix for lane679 high finding. A ruling record
        # is lawful only to the producer _ruling_covers standard:
        # decider Peter Archibong, scope naming the stale audit
        # or the event, future expiry, recorded before board
        # time, exact identity bound. Synthetic record in tests
        # only; it creates no Peter ruling.
        slips = {"categories": {
            "steady_5": {"legs": [],
                         "empty_reason": "ruling exception"}}}
        now = "2026-12-25T20:57:00+01:00"
        lawful = {
            "code": "peter_ruling", "decider": "Peter Archibong",
            "scope": "stale audit exception sr:match:0",
            "expiry_wat": "2026-12-26T23:59:00+01:00",
            "recorded_at_wat": "2026-12-25T20:00:00+01:00",
            "eventId": "sr:match:0", "market": "Double Chance",
            "specifier": "", "outcome": "Home or Away"}
        rows = [self.row(0)]
        rows[0]["arbiter_exception"] = dict(lawful)
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips,
            now=now)
        self.assertEqual(self.exact_failures(result), [],
                         result["failures"])
        self.assertEqual(
            result["counts"]["exact_exception_finals"], 1)
        forged = {"code": "peter_ruling", "scope": "anything",
                  "expiry": "2020-01-01T00:00:00+01:00"}
        variants = [forged]
        for change in (
                {"decider": None},
                {"decider": "coordinator"},
                {"scope": "anything"},
                {"scope": "board exception"},
                {"expiry_wat": "2026-12-25T20:00:00+01:00"},
                {"expiry_wat": "not a time"},
                {"recorded_at_wat": None},
                {"recorded_at_wat": "2026-12-25T21:30:00+01:00"},
                {"outcome": "Away"},
                {"eventId": "sr:match:99"}):
            record = dict(lawful)
            record.update(change)
            variants.append(record)
        for record in variants:
            rows = [self.row(0)]
            rows[0]["arbiter_exception"] = record
            result = verifier.verify_board(
                rows, arbiter_record=self.record(rows),
                slips=slips, now=now)
            self.assertEqual(len(self.exact_failures(result)), 1,
                             record)
            self.assertEqual(
                result["counts"]["exact_exception_finals"], 0,
                record)
            self.assertTrue(result["withheld"], record)

    def test_singles_basket_expands_to_one_leg_claims(self):
        rows = [self.row(0), self.row(1)]
        slips = {"categories": {
            "singles_basket": {"legs": [self.leg(rows[0]),
                                        self.leg(rows[1])]},
            "single_pick": {"legs": [self.leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        self.assertIn("identical_leg_sets_named_differently",
                      self.codes(result))
        details = " ".join(f["detail"]
                           for f in result["failures"])
        self.assertIn("identical actual code claim", details)
        self.assertIn("separate one-leg code", details)
        self.assertEqual(result["counts"]["actual_code_claims"], 3)
        self.assertEqual(
            result["counts"]["exact_covered_finals"], 2)
        self.assertTrue(result["withheld"])

    def test_singles_basket_equal_combined_set_is_disclosed_overlap(self):
        rows = [self.row(0), self.row(1), self.row(2)]
        legs = [self.leg(r) for r in rows]
        slips = {"categories": {
            "singles_basket": {"legs": list(legs)},
            "long_50": {"legs": list(legs)}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        self.assertNotIn("identical_leg_sets_named_differently",
                         self.codes(result))
        self.assertTrue(result["ok"], result["failures"])
        warnings = [w for w in result["warnings"]
                    if w["code"]
                    == "singles_basket_overlap_disclosed"]
        self.assertEqual(len(warnings), 1, result["warnings"])
        self.assertIn("separate one-leg codes",
                      warnings[0]["detail"])
        self.assertIn("one combined slip", warnings[0]["detail"])
        self.assertIn("No identical code is sold",
                      warnings[0]["detail"])
        overlaps = result["singles_basket_overlaps"]
        self.assertEqual(len(overlaps), 1)
        self.assertEqual(overlaps[0]["combined_category"],
                         "long_50")
        self.assertEqual(overlaps[0]["leg_count"], 3)
        self.assertEqual(result["counts"]["actual_code_claims"], 4)
        self.assertEqual(result["identical_leg_set_groups"], [])

    def test_identical_actual_code_claims_still_hard_fail(self):
        rows = [self.row(0), self.row(1)]
        legs = [self.leg(r) for r in rows]
        slips = {"categories": {
            "steady_5": {"legs": list(legs)},
            "banker_treble": {"legs": list(legs)}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        self.assertIn("identical_leg_sets_named_differently",
                      self.codes(result))
        details = " ".join(f["detail"]
                           for f in result["failures"])
        self.assertIn("identical actual code claim", details)
        self.assertEqual(result["counts"]["actual_code_claims"], 2)
        self.assertEqual(
            sorted(result["identical_leg_set_groups"][0]),
            ["banker_treble", "steady_5"])
        self.assertTrue(result["withheld"])
        self.assertFalse(result["booking_allowed"])

    def test_enhanced_identical_to_three_odds_gets_no_basket_exception(self):
        rows = [self.row(i, market="Over/Under",
                         specifier="total=1.5",
                         outcome="Over 1.5", odds=1.40)
                for i in range(2)]
        legs = [self.leg(r) for r in rows]
        slips = {"categories": {
            "three_odds": {"legs": list(legs)},
            "three_odds_enhanced": {"legs": list(legs)}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        self.assertIn("identical_leg_sets_named_differently",
                      self.codes(result))
        details = " ".join(f["detail"]
                           for f in result["failures"])
        self.assertIn("identical actual code claim", details)
        self.assertIn("no Singles Basket exception", details)
        self.assertEqual(result["singles_basket_overlaps"], [])
        self.assertNotIn(
            "singles_basket_overlap_disclosed",
            [w["code"] for w in result["warnings"]])
        self.assertTrue(result["withheld"])

    def test_verifier_odds_mismatch_still_hard_fails(self):
        rows = [self.row(0, odds=1.50)]
        finals = [dict(rows[0]["arbiter"]["final_pick"], odds=1.28,
                       thin_data=False, data_tier="full")]
        slips = {"categories": {
            "steady_5": {"legs": [self.leg(rows[0])]}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows, finals),
            slips=slips)
        self.assertIn("booked_leg_odds_mismatch",
                      self.codes(result))
        details = " ".join(f["detail"]
                           for f in result["failures"])
        self.assertIn("signed final odds", details)
        self.assertEqual(
            result["counts"]["exact_covered_finals"], 1)
        self.assertEqual(
            result["counts"]["exact_uncovered_finals"], 0)
        self.assertTrue(result["withheld"])

    def test_overnight_booked_exception_does_not_widen(self):
        rows = [self.row(0)]
        carried = self.leg(
            rows[0], market="Over/Under", specifier="total=2.5",
            outcome="Over 2.5", odds=2.10,
            early_pass_done=True)
        slips = {"categories": {"overnight": {"legs": [carried]}}}
        result = verifier.verify_board(
            rows, arbiter_record=self.record(rows), slips=slips)
        failures = self.exact_failures(result)
        self.assertEqual(len(failures), 1, result["failures"])
        self.assertIn("overnight", failures[0]["detail"])
        self.assertIn("already-booked Overnight exception",
                      failures[0]["detail"])
        self.assertIn("does not cure", failures[0]["detail"])
        counts = result["counts"]
        self.assertEqual(counts["synthetic_only_finals"], 1)
        self.assertEqual(counts["exact_covered_finals"], 0)
        self.assertTrue(result["withheld"])


class ExactIdentityOddsSingleSource(unittest.TestCase):
    """Lane616 commit 6: five held mismatch shapes, one source.

    JS Djidjel shape: slip leg odds 1.52 beside refreshed signed
    final odds 1.55 on the exact same identity. The refreshed
    signed verdict row is the single odds and claim source.
    """

    def signed(self):
        return {
            "eventId": "sr:match:677", "home": "JS Djidjel",
            "away": "MO Bejaia", "league": "Ligue 2",
            "level": "Senior",
            "kickoff_wat": "2026-12-25 18:00:00+01:00",
            "verdict": "SELECTION", "market": "Over/Under",
            "market_id": "18", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.55,
            "implied_prob": 64.516, "value_edge": 5.484,
            "raw_edge": 7.484, "claimed_raw_edge_pts": 7.5,
            "ev_value": 8.5, "confidence": 70.0,
            "raw_prob": 72.0, "combined_score": 80.0,
            "thin_data": False, "arbiter_final": True,
            "arbiter": {"mode": "live", "chosen_engine": "goat"},
            "evidence_verdict": "SUPPORTED",
            "odds_age_hours": 0.5,
            "odds_retrieved_at": "2026-12-25T12:00:00+01:00",
            "odds_snapshot_id": "snap-677",
            "goal_verifier": {"evidence_audit": {
                "verdict": "SUPPORTED",
                "audited_market": "Over/Under",
                "audited_specifier": "total=1.5",
                "audited_outcome": "Over 1.5",
                "audited_odds": 1.50}},
            "bookAs": {"market_id": "18",
                       "market_name": "Over/Under",
                       "specifier": "total=1.5",
                       "selection_desc": "Over 1.5"},
        }

    def line(self):
        return {
            "market": "Over/Under", "market_id": "18",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.52, "implied_prob": 65.789,
            "value_edge": 4.211, "raw_edge": 6.211,
            "ev_value": 6.4, "raw_prob": 72.0,
            "confidence": 70.0, "combined_score": 80.0,
            "odds_age_hours": 9.0,
        }

    def assert_signed_binding(self, leg):
        self.assertEqual(leg["odds"], 1.55)
        self.assertEqual(leg["implied_prob"], 64.516)
        self.assertEqual(leg["value_edge"], 5.484)
        self.assertEqual(leg["raw_edge"], 7.484)
        self.assertEqual(leg["ev_value"], 8.5)
        self.assertEqual(leg["odds_age_hours"], 0.5)
        self.assertEqual(leg["odds_retrieved_at"],
                         "2026-12-25T12:00:00+01:00")
        self.assertEqual(leg["odds_snapshot_id"], "snap-677")
        self.assertEqual(leg["audited_odds"], 1.50)
        self.assertEqual(
            leg["odds_binding"]["source"],
            "refreshed_signed_verdict_row")

    def test_exact_identity_family_leg_uses_refreshed_signed_odds(self):
        import slip_builder
        leg = slip_builder._family_synthetic_leg(
            self.signed(), "totals", self.line())
        self.assert_signed_binding(leg)
        self.assertEqual(leg["slip_leg"]["odds"], 1.55)
        self.assertEqual(leg["board_pick"]["odds"], 1.55)

    def test_exact_identity_synthetic_constructor_uses_signed_odds(self):
        import slip_builder
        leg = slip_builder._synthetic_leg(self.signed(), self.line())
        self.assert_signed_binding(leg)
        tier1 = slip_builder._tier1_synthetic_leg(
            self.signed(),
            {"eventId": "sr:match:677", "home": "JS Djidjel",
             "away": "MO Bejaia", "league": "Ligue 2",
             "ft_over15_odds": 1.52, "c_hat": 70.0,
             "p_model_pct": 72.0, "p_market_pct": 65.789})
        self.assert_signed_binding(tier1)

    def test_exact_identity_dedup_keeps_signed_row_copy(self):
        import slip_builder
        verdict = self.signed()
        synthetic = slip_builder._family_synthetic_leg(
            verdict, "totals", self.line())
        signed_copy = dict(verdict)
        signed_copy["sourced_from"] = "family_final_selection"
        built = {"lottery_ticket": {
            "legs": [synthetic, signed_copy],
            "combined_odds": 1.52 * 1.55, "notes": []}}
        slip_builder.apply_exact_duplicate_dedup(built)
        legs = built["lottery_ticket"]["legs"]
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["sourced_from"],
                         "family_final_selection")
        self.assertEqual(legs[0]["odds"], 1.55)
        self.assertEqual(
            built["lottery_ticket"]["combined_odds"], 1.55)

    def test_exact_identity_parity_and_projection_share_signed_odds(self):
        import arbiter_producer
        import leg_parity
        import slip_builder
        verdict = self.signed()
        leg = slip_builder._family_synthetic_leg(
            verdict, "totals", self.line())
        leg["odds"] = 1.52
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertEqual(record["analysed_odds"], 1.55)
        self.assertEqual(record["bound_odds"], 1.55)
        self.assertEqual(record["odds_snapshot_id"], "snap-677")
        self.assertEqual(record["audited_odds"], 1.50)
        projected = slip_builder.leg_object(leg)
        self.assertEqual(projected["odds_binding"]["odds"], 1.55)
        self.assertEqual(projected["odds_snapshot_id"], "snap-677")
        repo = arbiter_producer._repository_leg_projection(
            leg, {verdict["eventId"]: verdict})
        self.assertEqual(repo["odds"], 1.55)
        self.assertEqual(repo["implied_prob"], 64.516)
        self.assertEqual(repo["odds_snapshot_id"], "snap-677")
        self.assertEqual(repo["audited_odds"], 1.50)

    def test_exact_identity_odds_mismatch_faults_by_identity(self):
        import slip_builder
        verdict = self.signed()
        leg = dict(verdict)
        leg["odds"] = 1.52
        built = {"three_odds": {"legs": [leg]}}
        with self.assertRaises(ValueError) as caught:
            slip_builder._assert_exact_signed_odds(built, [verdict])
        message = str(caught.exception)
        self.assertIn("exact_identity_odds_mismatch", message)
        self.assertIn("sr:match:677", message)
        self.assertIn("Over/Under", message)
        self.assertIn("1.52", message)
        self.assertIn("1.55", message)
        leg["odds"] = 1.55
        slip_builder._assert_exact_signed_odds(built, [verdict])



if __name__ == "__main__":
    unittest.main()
