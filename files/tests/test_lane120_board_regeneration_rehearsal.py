"""Lane 120 board regeneration agreement rehearsal.

This is a dry run on fixture bytes only. It proves that the
validator, Arbiter verifier, self-check, checklist, release,
coverage, acceptance and sequencer records can all judge one
fresh generation and agree on the exact same artefact bytes.
It also proves that old Double Chance rows missing the explicit
Arbiter final flag, the generation binding words or the reader
rationale sentence fail and must regenerate, and that the
withheld page fallback still prints when wording proof fails.
No live board, run folder, booking or delivery is touched.
"""
import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import arbiter_board_verifier
import arbiter_signed_final_proof
import board_acceptance_gate
import board_generation_agreement as agreement
import coverage_manifest
import empty_majority_gate
import engine_selfcheck
import leg_parity
import reader_wording
import release_gates
import run_checklist
import validate_board
import withheld_page
import worker_sequencer


GENERATION = "2026-12-25-generation-rehearsal-1"
RUN_DATE = "2026-12-25"
# Full exact head shape: the merged acceptance gate refuses
# a short rehearsal label as suite proof.
CODE_HEAD = "0123456789abcdef0123456789abcdef01234567"
SNAPSHOT = "snapshot-rehearsal-1"
MISSING_SPLIT_NOTE = (
    "The win and draw split is missing for this Double Chance "
    "selection. Only the combined cover chance is recorded, "
    "and the producer repair to record the split is queued.")
WAT = timezone(timedelta(hours=1))
# Fixture clock on the run date. The rehearsal must pass on any
# real calendar date, while agreement still refuses a receipt
# written on a different date.
FIXED_NOW = datetime(2026, 12, 25, 12, 0, tzinfo=WAT)


def canonical_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode(
        "utf-8")


def audit(market, specifier, outcome, odds):
    return {"action": "KEEP", "evidence_audit": {
        "verdict": "SUPPORTED",
        "audited_market": market,
        "audited_specifier": specifier,
        "audited_outcome": outcome,
        "audited_odds": odds}}


def final_pick(row, engine, probability):
    return {
        "event_id": row["eventId"],
        "market": row["market"],
        "specifier": row["specifier"],
        "outcome": row["outcome"],
        "odds": row["odds"],
        "probability": probability,
        "chosen_engine": engine,
        "thin_data": False,
        "odds_snapshot_id": SNAPSHOT,
        "odds_source": "frozen_bucket",
        "odds_retrieved_at": "2026-12-25T11:55:00+01:00",
        "generation_id": GENERATION,
    }


def rows():
    double_chance = {
        "eventId": "e1", "home": "Home One", "away": "Away One",
        "league": "Rehearsal League",
        "kickoff_wat": "2026-12-25T20:00:00+01:00",
        "verdict": "SELECTION", "arbiter_final": True,
        "generation_id": GENERATION,
        "market": "Double Chance", "specifier": "",
        "outcome": "Home or Draw", "odds": 1.12,
        "confidence": 85.7, "c_hat": 85.7, "raw_prob": 85.7,
        "implied_prob": 89.29,
        "ev_value": round(85.7 * 1.12 - 100.0, 4),
        "lb_ev": -0.12, "p_push": 0.0,
        "rationale": "Oracle cover story. " + MISSING_SPLIT_NOTE,
        "slip_eligible": True, "thin_data": False,
        "data_score_published": 90.0, "data_tier": "full",
        "odds_age_hours": 0.1, "odds_snapshot_id": SNAPSHOT,
        "odds_check": {"snapshot_id": SNAPSHOT,
                       "checked_at": "2026-12-25T11:55:00+01:00"},
        "booking_trace": {"state": "in_slip_pool"},
        "expected_goals_home": 1.4, "expected_goals_away": 0.9,
        "weather": "recorded", "football_data": "recorded",
        "goal_verifier": audit("Double Chance", "", "Home or Draw", 1.12),
    }
    double_chance["arbiter"] = {
        "mode": "live", "chosen_engine": "oracle",
        "odds_snapshot_id": SNAPSHOT, "odds_source": "frozen_bucket",
        "generation_id": GENERATION,
        "final_pick": final_pick(double_chance, "oracle", 0.857),
    }
    double_chance["double_chance_cover"] = {
        "event_id": "e1", "market": "Double Chance", "specifier": "",
        "outcome": "Home or Draw", "chosen_engine": "oracle",
        "source": "frozen_bucket", "snapshot_id": SNAPSHOT,
        "binding": "board_generation_and_snapshot",
        "generation_id": GENERATION,
        "cover_pct": 85.7, "odds": 1.12, "split_status": "missing",
        "missing_split_note": MISSING_SPLIT_NOTE,
        "producer_split_repair": "queued",
    }
    result = [double_chance]
    for index in range(2, 5):
        row = {
            "eventId": "e%d" % index,
            "home": "Home %d" % index, "away": "Away %d" % index,
            "league": "Rehearsal League",
            "kickoff_wat": "2026-12-25T20:00:00+01:00",
            "verdict": "SELECTION", "arbiter_final": True,
            "generation_id": GENERATION,
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "odds": 1.8,
            "confidence": 60.0, "c_hat": 60.0, "raw_prob": 62.0,
            "implied_prob": 55.6, "ev_value": 8.0,
            "lb_ev": 0.02, "p_push": 0.0,
            "rationale": "The goals story supports Over 2.5.",
            "slip_eligible": True, "thin_data": False,
            "data_score_published": 90.0, "data_tier": "full",
            "odds_age_hours": 0.1, "odds_snapshot_id": SNAPSHOT,
            "odds_check": {"snapshot_id": SNAPSHOT,
                           "checked_at": "2026-12-25T11:55:00+01:00"},
            "booking_trace": {"state": "in_slip_pool"},
            "expected_goals_home": 1.6, "expected_goals_away": 1.1,
            "weather": "recorded", "football_data": "recorded",
            "goal_verifier": audit(
                "Over/Under", "total=2.5", "Over 2.5", 1.8),
        }
        row["arbiter"] = {
            "mode": "live", "chosen_engine": "goat",
            "odds_snapshot_id": SNAPSHOT,
            "odds_source": "frozen_bucket",
            "generation_id": GENERATION,
            "final_pick": final_pick(row, "goat", 0.60),
        }
        result.append(row)
    return result


def leg(row):
    return {
        "eventId": row["eventId"], "event_id": row["eventId"],
        "home": row["home"], "away": row["away"],
        "market": row["market"], "specifier": row["specifier"],
        "outcome": row["outcome"], "odds": row["odds"],
        "confidence": row["confidence"], "c_hat": row["c_hat"],
        "raw_prob": row["raw_prob"],
        "implied_prob": row["implied_prob"],
        "lb_ev": row["lb_ev"], "p_push": row["p_push"],
        "kickoff_wat": row["kickoff_wat"],
        "odds_age_hours": row["odds_age_hours"],
        "thin_data": row["thin_data"],
        "goal_verifier": copy.deepcopy(row["goal_verifier"]),
        "gate_labels": [],
        "rationale": row["rationale"],
    }


def slips_document(board_rows):
    by_id = {row["eventId"]: row for row in board_rows}
    filled = {
        "three_odds": ["e2", "e3"],
        "lottery_ticket": ["e1", "e2", "e3", "e4"],
        "steady_2": ["e2", "e4"],
        "banker_treble": ["e2", "e3", "e4"],
    }
    slips = []
    for category in empty_majority_gate.ACTIVE_CATEGORIES:
        event_ids = filled.get(category, [])
        slips.append({
            "name": category, "category": category,
            "legs": [leg(by_id[event_id]) for event_id in event_ids],
            "empty_reason": ("" if event_ids else
                             "The lawful rehearsal pool cannot fill "
                             "this slip honestly."),
            "note": "Rehearsal slip built from one fresh generation.",
        })
    return {"generation_id": GENERATION, "slips": slips}


def arbiter_record(board_rows):
    return {
        "generation_id": GENERATION,
        "booking_allowed": True, "withheld": False,
        "summary": {
            "chosen": 4, "chosen_goat": 3, "chosen_oracle": 1,
            "reject_both": 0, "producer_faults": 0,
            "factcheck_needed": 4, "factcheck_ran": 4,
            "factcheck_failed": 0, "deterministic_fallbacks": 0,
        },
        "final_picks": [copy.deepcopy(row["arbiter"]["final_pick"])
                        for row in board_rows],
        "fixtures": [{
            "event_id": row["eventId"],
            "final_pick": copy.deepcopy(row["arbiter"]["final_pick"]),
            "record": {"gate_failures": {}},
        } for row in board_rows],
    }


def booking_document(slips):
    booking = {"slips": {}}
    codes = []
    filled = [row for row in slips["slips"] if row["legs"]]
    for index, slip in enumerate(filled):
        code = "CODE%02d" % index
        codes.append(code)
        booked_legs = [{
            "eventId": item["eventId"],
            "bound_market": item["market"],
            "bound_specifier": item["specifier"],
            "bound_outcome": item["outcome"],
            "bound_odds": item["odds"],
        } for item in slip["legs"]]
        product = 1.0
        for item in slip["legs"]:
            product *= item["odds"]
        booking["slips"][slip["category"]] = {
            "category": slip["category"], "code": code,
            "verified": True, "booked_count": len(booked_legs),
            "totalOdds": round(product, 6),
            "booked_legs": booked_legs,
        }
    booking["generation_id"] = GENERATION
    return booking, {"codes": codes, "drops": [],
                     "generation_id": GENERATION}


def signed_final_acceptance_kwargs(board_rows, verdicts, arbiter,
                                   slips, booking, codes,
                                   report_html):
    """Real signed final proof inputs for the acceptance gate.

    The production run folder path requires this proof and
    recomputes it from the final artefacts, so the rehearsal
    must carry the same proof instead of leaving the stage
    not checked beside an otherwise passing board.
    """
    board_data = {"cards": copy.deepcopy(board_rows)}
    proof = arbiter_signed_final_proof.prove_signed_finals(
        verdicts=verdicts, arbiter=arbiter, slips=slips,
        booking=booking, codes=codes, board_data=board_data,
        report_html=report_html, board_date=RUN_DATE,
        generation_id=GENERATION)
    return {
        "signed_final_proof": proof,
        "require_signed_final_proof": True,
        "board_data": board_data,
        "expected_board_date": RUN_DATE,
        "expected_generation_id": GENERATION,
    }


def build_rehearsal(folder):
    board_rows = rows()
    verdicts = {
        "generation_id": GENERATION,
        "fixture_universe_event_ids": [row["eventId"]
                                       for row in board_rows],
        "arbiter_promoted": True,
        "verdicts": board_rows,
    }
    slips = slips_document(board_rows)
    arbiter = arbiter_record(board_rows)
    booking, codes = booking_document(slips)
    report_html = reader_wording.clean_and_scan(
        "<!DOCTYPE html><html lang='en'><head>"
        "<meta name='viewport' content='width=device-width, "
        "initial-scale=1'>"
        "<meta name='board-generation' content='" + GENERATION + "'>"
        "<meta name='board-generation-id' content='" + GENERATION + "'>"
        "<title>Daily report, Nigerian time</title>"
        "</head><body><main><h1>Daily report</h1>"
        "<p>Support composition: supported legs are counted. "
        "Codes " + " ".join(codes["codes"]) + ".</p>"
        "<p>" + MISSING_SPLIT_NOTE + "</p>"
        "</main></body></html>", "report")

    artefacts = {
        "verdicts": canonical_bytes(verdicts),
        "slips": canonical_bytes(slips),
        "report": report_html.encode("utf-8"),
    }
    counts = {
        "fixture_count": len(board_rows),
        "selection_count": sum(
            1 for row in board_rows
            if row.get("verdict") == "SELECTION"),
        "slip_category_count": len(slips["slips"]),
        "leg_entries": sum(
            len(slip["legs"]) for slip in slips["slips"]),
    }
    quality_control = {
        "status": "pass", "generation_id": GENERATION,
        "run_date": RUN_DATE, "code_head": CODE_HEAD,
        "counts": counts, "failures": [],
        "withheld": False, "blocked": False,
        "artefact_sha256": {
            name: hashlib.sha256(value).hexdigest()
            for name, value in artefacts.items()},
    }
    artefacts["quality_control"] = canonical_bytes(quality_control)

    validator_failures = []
    validate_board._check_dc(
        board_rows[0], "Home One against Away One", True,
        lambda message, in_slip: validator_failures.append(message))
    validator_failures.extend(
        validate_board.snapshot_coherence_violations(board_rows))
    validator_failures.extend(
        validate_board.evidence_floor_failures(board_rows))
    validator = {
        "status": "pass" if not validator_failures else "fail",
        "exit_code": 0 if not validator_failures else 1,
        "failures": validator_failures, "withheld": False,
        "warnings": [], "counts": counts,
    }

    verifier_categories = {
        row["category"]: {
            "legs": row["legs"],
            "empty_reason": row["empty_reason"],
            "note": row["note"],
        } for row in slips["slips"]}
    verifier = arbiter_board_verifier.verify_board(
        board_rows, arbiter_record=arbiter,
        slips=verifier_categories)
    verifier["counts"] = dict(verifier.get("counts") or {})
    verifier["counts"].update(counts)

    composition = engine_selfcheck.support_composition(
        slips, board_rows)
    label_count = sum(
        slip_counts["weakly_supported"]
        + slip_counts["unverifiable"]
        + slip_counts["not_supported"]
        for slip_counts in composition.values())
    self_check_counts = engine_selfcheck.verifier_reporting_counts({
        "summary": {"swaps_proposed": 0, "swaps_shipped": 0,
                    "swaps_reverted": 0, "corrections": 0,
                    "labels": label_count,
                    "keep": counts["leg_entries"]},
        "legs": []})
    verdict_word, label = engine_selfcheck.verifier_verdict_word(
        swaps_proposed=0, swaps_shipped=0, corrections=0,
        labels=label_count)
    self_check = {
        "status": "pass",
        "verdict": verdict_word, "label": label, "exit_code": 0,
        "failures": [],
        "counts": dict(self_check_counts, **counts),
        "support_composition": composition,
    }

    release_board = {
        "cards": board_rows, "arbiter_promoted": True,
        "booking_time": "2026-12-25T12:00:00+01:00",
        "slips": slips["slips"],
    }
    release = release_gates.release_gate(release_board)
    release["counts"] = counts
    release["generation_id"] = GENERATION

    coverage = coverage_manifest.build_manifest([
        {"name": "SportyBet Nigeria fixtures and odds",
         "rows": sum(1 for row in board_rows
                     if row.get("odds_snapshot_id")),
         "fixtures_covered": sum(
             1 for row in board_rows
             if row.get("odds_snapshot_id")),
         "fetched_at": "2026-12-25T11:55:00+01:00"},
        {"name": "Real expected goals",
         "rows": sum(1 for row in board_rows
                     if row.get("expected_goals_home") is not None
                     and row.get("expected_goals_away") is not None),
         "fixtures_covered": sum(
             1 for row in board_rows
             if row.get("expected_goals_home") is not None
             and row.get("expected_goals_away") is not None),
         "fetched_at": "2026-12-25T11:55:00+01:00"},
    ], len(board_rows),
        now=datetime(2026, 12, 25, 12, 0, tzinfo=WAT))
    coverage_manifest.validate_manifest(coverage)
    coverage["counts"] = counts

    checklist_items = [
        {"id": "validator", "blocking": True,
         "status": "PASS" if validator["exit_code"] == 0 else "FAIL",
         "evidence": "Validator judged the rehearsal rows."},
        {"id": "arbiter-verifier", "blocking": True,
         "status": "PASS" if verifier.get("ok") else "FAIL",
         "evidence": "Arbiter verifier judged the rehearsal slips."},
        {"id": "self-check", "blocking": True,
         "status": "PASS" if self_check["exit_code"] == 0 else "FAIL",
         "evidence": "Self-check judged the rehearsal legs."},
        {"id": "coverage", "blocking": True,
         "status": "PASS" if not coverage["dead_sources"]
         and not coverage["stale_sources"] else "WARN",
         "evidence": coverage["header"]},
        {"id": "release", "blocking": True,
         "status": "PASS" if release.get("passed") else "FAIL",
         "evidence": "Release gate judged the rehearsal slips."},
    ]
    blocked, nonblocking = run_checklist.final_gate(
        checklist_items, final=True)
    summary = {status: sum(
        1 for item in checklist_items if item["status"] == status)
        for status in ("PASS", "FAIL", "WARN", "N/A", "PENDING")}
    checklist = {
        "validator_exit": validator["exit_code"],
        "verifier_exit": 0,
        "verifier_result": verdict_word,
        "final_gate": {
            "final": True, "blocked": blocked,
            "nonblocking_fails": nonblocking,
            "ship_with_fail_reason": None,
            "shipped_with_fail_disclosure": bool(
                nonblocking and not blocked)},
        "summary": summary,
        "board_fingerprint": {
            "verdicts": {
                "file": "verdicts.json",
                "sha256": hashlib.sha256(
                    artefacts["verdicts"]).hexdigest()},
            "slips": {
                "file": "slips.json",
                "sha256": hashlib.sha256(
                    artefacts["slips"]).hexdigest()},
            "verdicts_count": counts["fixture_count"],
            "slips_count": counts["leg_entries"]},
        "items": checklist_items, "counts": counts,
        "generation_id": GENERATION,
    }

    acceptance = board_acceptance_gate.assess_final_board(
        verdicts=verdicts, slips=slips, booking=booking, codes=codes,
        report_html=report_html, checklist=checklist,
        release_gate=release, arbiter=arbiter,
        suite={"status": "PASS", "exit_code": 0, "head": CODE_HEAD,
               "repo_head": CODE_HEAD,
               "generation_id": GENERATION},
        enrichment={"generation_id": GENERATION,
                    "coverage": {"xg": [4, 4], "weather": [4, 4],
                                 "football_data": [4, 4]}},
        file_times={"booking": 100, "report": 101},
        expected_head=CODE_HEAD,
        **signed_final_acceptance_kwargs(
            board_rows, verdicts, arbiter, slips, booking, codes,
            report_html))
    acceptance["counts"] = counts
    acceptance["withheld"] = False
    acceptance["fixture_assumptions"] = (
        "Dry-run booking codes, suite pass, enrichment coverage "
        "and file times are fixture assumptions used to exercise "
        "the acceptance gate. They are not booking, suite, "
        "enrichment or delivery proof.")

    quality_path = os.path.join(folder, "quality_control.json")
    with open(quality_path, "wb") as handle:
        handle.write(artefacts["quality_control"])
    state_dir = os.path.join(folder, "sequencer-state")
    os.makedirs(state_dir)
    gate_code, receipt = worker_sequencer.gate_before_booking(
        state_dir, RUN_DATE, quality_path, now=FIXED_NOW)
    require_code, required = worker_sequencer.require_gate_receipt(
        state_dir, RUN_DATE)
    sequencer = {
        "status": "pass" if gate_code == 0 and require_code == 0
        else "fail",
        "exit_code": gate_code, "require_exit_code": require_code,
        "run_date": RUN_DATE, "withheld": False,
        "failures": [], "qc_sha256": receipt.get("qc_sha256"),
        "receipt": receipt, "required_receipt": required,
        "counts": counts,
    }

    records = {
        "validator": validator,
        "arbiter_verifier": verifier,
        "self_check": self_check,
        "checklist": checklist,
        "release": release,
        "coverage": coverage,
        "acceptance": acceptance,
        "sequencer": sequencer,
    }
    records = {
        name: agreement.stamp_record(
            record, generation_id=GENERATION, artefacts=artefacts,
            code_head=CODE_HEAD, run_date=RUN_DATE, counts=counts)
        for name, record in records.items()}
    return artefacts, records


class BoardRegenerationAgreementTests(unittest.TestCase):
    def assess(self, artefacts=None, records=None):
        with tempfile.TemporaryDirectory() as folder:
            built_artefacts, built_records = build_rehearsal(folder)
        return agreement.assess_generation_agreement(
            generation_id=GENERATION,
            artefacts=artefacts or built_artefacts,
            records=records or built_records,
            expected_head=CODE_HEAD, run_date=RUN_DATE)

    def built(self):
        with tempfile.TemporaryDirectory() as folder:
            return build_rehearsal(folder)

    def test_fresh_generation_records_agree_on_same_bytes(self):
        artefacts, records = self.built()
        result = self.assess(artefacts, records)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["failures"], [])
        self.assertEqual(
            set(result["records"]),
            {"validator", "arbiter_verifier", "self_check",
             "checklist", "release", "coverage", "acceptance",
             "sequencer"})
        for record in records.values():
            self.assertEqual(record["generation_id"], GENERATION)
            self.assertEqual(record["generation_fingerprint"],
                             result["generation_fingerprint"])
            self.assertEqual(record["artefact_sha256"],
                             result["artefact_sha256"])
            self.assertEqual(record["code_head"], CODE_HEAD)

    def test_fixture_clock_passes_and_next_day_receipt_refuses(self):
        artefacts, records = self.built()
        receipt = records["sequencer"]["receipt"]
        self.assertEqual(receipt["written_wat"],
                         FIXED_NOW.isoformat())
        result = self.assess(artefacts, records)
        self.assertTrue(result["passed"], result)

        changed = copy.deepcopy(records)
        changed["sequencer"]["receipt"]["written_wat"] = (
            "2026-12-26T12:00:00+01:00")
        changed["sequencer"]["required_receipt"] = copy.deepcopy(
            changed["sequencer"]["receipt"])
        result = self.assess(artefacts, changed)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "sequencer receipt" in failure
            for failure in result["failures"]), result["failures"])

    def test_stamp_record_does_not_mutate_source_record(self):
        artefacts, _records = self.built()
        source = {"status": "pass"}
        stamped = agreement.stamp_record(
            source, generation_id=GENERATION, artefacts=artefacts,
            code_head=CODE_HEAD, run_date=RUN_DATE)
        self.assertEqual(source, {"status": "pass"})
        self.assertEqual(stamped["generation_id"], GENERATION)

    def test_stale_or_mismatched_records_fail_closed(self):
        artefacts, records = self.built()
        cases = []

        missing = copy.deepcopy(records)
        del missing["coverage"]
        cases.append((missing, "coverage record is missing"))

        stale_generation = copy.deepcopy(records)
        stale_generation["validator"]["generation_id"] = "old-generation"
        cases.append((stale_generation, "validator generation identity"))

        stale_fingerprint = copy.deepcopy(records)
        stale_fingerprint["release"][
            "generation_fingerprint"] = "0" * 64
        cases.append((stale_fingerprint,
                      "release generation fingerprint"))

        stale_hash = copy.deepcopy(records)
        stale_hash["checklist"]["artefact_sha256"]["slips"] = "0" * 64
        cases.append((stale_hash, "checklist artefact hashes"))

        stale_head = copy.deepcopy(records)
        stale_head["acceptance"]["code_head"] = "old-head"
        cases.append((stale_head, "acceptance code head"))

        wrong_counts = copy.deepcopy(records)
        wrong_counts["arbiter_verifier"]["counts"]["leg_entries"] = 10
        cases.append((wrong_counts, "arbiter_verifier counts"))

        for changed, text in cases:
            with self.subTest(text=text):
                result = self.assess(artefacts, changed)
                self.assertFalse(result["passed"], result)
                self.assertTrue(
                    any(text in failure
                        for failure in result["failures"]),
                    result["failures"])

    def test_changed_report_bytes_invalidate_every_record(self):
        artefacts, records = self.built()
        changed = dict(artefacts)
        changed["report"] = artefacts["report"] + b"<!-- stale -->"
        result = self.assess(changed, records)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "validator artefact hashes" in failure
            for failure in result["failures"]), result["failures"])

    def test_restamped_old_envelope_and_quality_bytes_fail(self):
        artefacts, records = self.built()

        verdicts = json.loads(artefacts["verdicts"].decode("utf-8"))
        verdicts["generation_id"] = "old-generation"
        old_artefacts = dict(artefacts)
        old_artefacts["verdicts"] = canonical_bytes(verdicts)
        with self.assertRaisesRegex(
                ValueError, "verdict envelope generation identity"):
            agreement.stamp_record(
                {"status": "pass"}, generation_id=GENERATION,
                artefacts=old_artefacts, code_head=CODE_HEAD,
                run_date=RUN_DATE)
        result = self.assess(old_artefacts, records)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "verdict envelope generation identity" in failure
            for failure in result["failures"]), result["failures"])

        quality = json.loads(
            artefacts["quality_control"].decode("utf-8"))
        quality["artefact_sha256"]["report"] = "0" * 64
        stale_quality = dict(artefacts)
        stale_quality["quality_control"] = canonical_bytes(quality)
        with self.assertRaisesRegex(
                ValueError, "quality control content"):
            agreement.stamp_record(
                {"status": "pass"}, generation_id=GENERATION,
                artefacts=stale_quality, code_head=CODE_HEAD,
                run_date=RUN_DATE)
        result = self.assess(stale_quality, records)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "quality control content" in failure
            for failure in result["failures"]), result["failures"])

        old_record = copy.deepcopy(records["validator"])
        old_record["generation_id"] = "old-generation"
        with self.assertRaisesRegex(
                ValueError, "already carries a different"):
            agreement.stamp_record(
                old_record, generation_id=GENERATION,
                artefacts=artefacts, code_head=CODE_HEAD,
                run_date=RUN_DATE)

    def test_each_record_pass_meaning_is_checked(self):
        artefacts, records = self.built()
        mutations = [
            ("validator", {"exit_code": 1}, "validator did not pass"),
            ("arbiter_verifier", {"ok": False, "withheld": True},
             "arbiter_verifier did not pass"),
            ("self_check", {"verdict": "WITHHELD"},
             "self_check verdict word"),
            ("checklist", {"final_gate": {
                "final": True, "blocked": True,
                "nonblocking_fails": [],
                "ship_with_fail_reason": None,
                "shipped_with_fail_disclosure": False}},
             "checklist did not pass"),
            ("release", {"passed": False, "withheld": True},
             "release did not pass"),
            ("coverage", {"status": "fail"}, "coverage did not pass"),
            ("acceptance", {"passed": False},
             "acceptance did not pass"),
            ("sequencer", {"qc_sha256": "0" * 64},
             "sequencer quality control hash"),
        ]
        for name, changes, text in mutations:
            changed = copy.deepcopy(records)
            changed[name].update(changes)
            with self.subTest(name=name):
                result = self.assess(artefacts, changed)
                self.assertFalse(result["passed"], result)
                self.assertTrue(
                    any(text in failure
                        for failure in result["failures"]),
                    result["failures"])

    def test_coverage_dead_source_must_stay_named(self):
        artefacts, records = self.built()
        changed = copy.deepcopy(records)
        changed["coverage"]["sources"][1].update(
            rows=0, fixtures_covered=0, coverage_percent=0.0,
            status="dead")
        changed["coverage"]["dead_sources"] = []
        changed["coverage"]["header"] = "Coverage: 4 fixtures"
        result = self.assess(artefacts, changed)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "coverage dead sources" in failure
            for failure in result["failures"]), result["failures"])

    def test_false_pass_paths_fail_closed(self):
        artefacts, records = self.built()
        with self.assertRaises(TypeError):
            agreement.assess_generation_agreement(
                generation_id=GENERATION, artefacts=artefacts,
                records=records, run_date=RUN_DATE)
        blank = agreement.assess_generation_agreement(
            generation_id=GENERATION, artefacts=artefacts,
            records=records, expected_head="", run_date="2026-02-30")
        self.assertFalse(blank["passed"], blank)
        self.assertFalse(blank["clean_passed"], blank)

        mutations = []
        changed = copy.deepcopy(records)
        changed["validator"]["exit_code"] = False
        mutations.append((changed, "validator did not pass"))
        changed = copy.deepcopy(records)
        changed["arbiter_verifier"]["booking_allowed"] = False
        mutations.append((changed, "arbiter_verifier did not pass"))
        changed = copy.deepcopy(records)
        changed["arbiter_verifier"]["counts"]["booked_entries"] = 10
        mutations.append((changed, "arbiter_verifier internal count"))
        changed = copy.deepcopy(records)
        first = next(iter(
            changed["self_check"]["support_composition"].values()))
        first["missing_verdict"] = 1
        mutations.append((changed, "support composition"))
        changed = copy.deepcopy(records)
        changed["checklist"]["items"][0]["status"] = "MAYBE"
        mutations.append((changed, "checklist"))
        changed = copy.deepcopy(records)
        del changed["release"]["checks"]["funnel_census"]
        mutations.append((changed, "ten named release checks"))
        changed = copy.deepcopy(records)
        changed["coverage"]["sources"][0]["status"] = "stale"
        mutations.append((changed, "recomputed from rows"))
        changed = copy.deepcopy(records)
        changed["acceptance"]["matrix"]["release"] = "FAIL"
        mutations.append((changed, "failed stages"))
        changed = copy.deepcopy(records)
        changed["acceptance"]["metrics"]["selections"] = 3
        mutations.append((changed, "acceptance metrics"))
        changed = copy.deepcopy(records)
        del changed["sequencer"]["required_receipt"]
        mutations.append((changed, "receipts are missing"))
        changed = copy.deepcopy(records)
        changed["checklist"]["final_gate"]["final"] = False
        mutations.append((changed, "checklist did not pass"))
        changed = copy.deepcopy(records)
        changed["checklist"]["summary"]["FAIL"] = 9
        mutations.append((changed, "summary tally"))
        changed = copy.deepcopy(records)
        changed["self_check"]["status"] = "fail"
        mutations.append((changed, "self_check did not pass"))
        changed = copy.deepcopy(records)
        changed["release"]["diagnostics"]["exclusions"] = ["hidden"]
        mutations.append((changed, "release diagnostics"))
        changed = copy.deepcopy(records)
        changed["acceptance"]["metrics"]["arbiter_finals"] = 0
        mutations.append((changed, "Arbiter final metrics"))
        changed = copy.deepcopy(records)
        changed["arbiter_verifier"]["counts"]["arbiter_finals"] = 0
        mutations.append((changed, "arbiter_verifier internal count"))
        changed = copy.deepcopy(records)
        changed["coverage"]["stale_after_hours"] = 10000
        mutations.append((changed, "coverage record is malformed"))
        changed = copy.deepcopy(records)
        changed["sequencer"]["receipt"]["written_wat"] = (
            "2026-12-24T12:00:00+01:00")
        changed["sequencer"]["required_receipt"] = copy.deepcopy(
            changed["sequencer"]["receipt"])
        mutations.append((changed, "sequencer receipt"))
        for changed, text in mutations:
            with self.subTest(text=text):
                result = self.assess(artefacts, changed)
                self.assertFalse(result["passed"], result)
                self.assertTrue(any(
                    text in failure
                    for failure in result["failures"]),
                    result["failures"])

        verdicts = json.loads(artefacts["verdicts"].decode("utf-8"))
        verdicts["verdicts"][0].pop("generation_id")
        verdicts["verdicts"][0]["double_chance_cover"]["binding"] = (
            "snapshot_interim_no_generation_identity")
        verdicts["verdicts"][0]["double_chance_cover"].pop(
            "generation_id")
        stripped = dict(artefacts)
        stripped["verdicts"] = canonical_bytes(verdicts)
        result = self.assess(stripped, records)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "bound generation cover stamp" in failure
            for failure in result["failures"]), result["failures"])

        slips = json.loads(artefacts["slips"].decode("utf-8"))
        slips["slips"][1]["category"] = slips["slips"][0]["category"]
        slips["slips"][0]["legs"][0]["eventId"] = "unknown-fixture"
        malformed = dict(artefacts)
        malformed["slips"] = canonical_bytes(slips)
        result = self.assess(malformed, records)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "slip categories are duplicated" in failure
            for failure in result["failures"]), result["failures"])
        self.assertTrue(any(
            "does not name a selection row" in failure
            for failure in result["failures"]), result["failures"])

    def test_old_double_chance_rows_must_regenerate(self):
        fresh = rows()[0]
        fresh_reports = []
        validate_board._check_dc(
            fresh, "Home One against Away One", True,
            lambda message, in_slip: fresh_reports.append(message))
        self.assertEqual(fresh_reports, [])
        self.assertTrue(leg_parity.verdict_r25_ok(fresh))

        mutations = []
        no_flag = copy.deepcopy(fresh)
        del no_flag["arbiter_final"]
        mutations.append((no_flag, "explicit Arbiter final flag"))

        interim_binding = copy.deepcopy(fresh)
        interim_binding["double_chance_cover"]["binding"] = (
            "snapshot_interim_no_generation_identity")
        del interim_binding["double_chance_cover"]["generation_id"]
        mutations.append((interim_binding, "generation identity"))

        no_rationale = copy.deepcopy(fresh)
        no_rationale["rationale"] = "Oracle cover story."
        mutations.append((no_rationale, "reader-facing rationale"))

        generic_source = copy.deepcopy(fresh)
        generic_source["arbiter"]["final_pick"]["odds_source"] = "oracle"
        generic_source["double_chance_cover"]["source"] = "oracle"
        mutations.append((generic_source, "real source"))

        for old_row, text in mutations:
            with self.subTest(text=text):
                reports = []
                validate_board._check_dc(
                    old_row, "Home One against Away One", True,
                    lambda message, in_slip: reports.append(message))
                self.assertTrue(reports)
                self.assertIn(text, " ".join(reports))
                self.assertFalse(leg_parity.verdict_r25_ok(old_row))

    def test_withheld_fallback_prints_when_wording_proof_fails(self):
        original = reader_wording.clean_and_scan

        def refuse(document, surface="report"):
            raise ValueError("wording proof failed")

        reader_wording.clean_and_scan = refuse
        try:
            page = withheld_page.build_withheld_html(
                run_date=RUN_DATE, run_dir_name=RUN_DATE,
                artifact="report.html",
                failing=[{
                    "id": "generation-agreement",
                    "rule": "Board generation agreement",
                    "status": "FAIL",
                    "evidence": "Governing records judged different "
                                "board bytes, so the board must "
                                "regenerate before booking.",
                }])
        finally:
            reader_wording.clean_and_scan = original
        self.assertIn("Board withheld for 2026-12-25", page)
        self.assertIn("no selections and no slip codes", page)
        self.assertEqual(
            reader_wording.scan_reader_html(page, "withheld"), [])

        reader_wording.clean_and_scan = refuse
        try:
            page = withheld_page.build_withheld_html(
                run_date=RUN_DATE, run_dir_name=RUN_DATE,
                artifact="report.html", failing=[])
        finally:
            reader_wording.clean_and_scan = original
        self.assertIn("Nothing withheld for 2026-12-25", page)
        self.assertNotIn("Board withheld for", page)
        self.assertEqual(
            reader_wording.scan_reader_html(page, "withheld"), [])


if __name__ == "__main__":
    unittest.main()
