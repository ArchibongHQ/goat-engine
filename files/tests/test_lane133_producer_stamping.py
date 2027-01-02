"""Lane 133 producer stamping wiring.

Proves the producer side of the lane 120 agreement assessor.
The quality control artefact and report generation marker are
built by their producers, every governing record is recorded
at its gate in the chained stamp ledger and bound to the
frozen artefacts, and a forged after the fact record with
hash agreement but no producer record is refused, a record
that judged another board cannot bind, and a gate rerun
supersession stays visible. Fixture
bytes only. No live board, run folder, booking or delivery
is touched.
"""
import copy
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_acceptance_gate
import board_generation
import board_generation_agreement as agreement
import build_report
import generation_producers as producers
import withheld_page
import worker_sequencer


def _load_lane120():
    path = os.path.join(
        os.path.dirname(__file__),
        "test_lane120_board_regeneration_rehearsal.py")
    spec = importlib.util.spec_from_file_location(
        "lane120_rehearsal", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LANE120 = _load_lane120()
GENERATION = LANE120.GENERATION
RUN_DATE = LANE120.RUN_DATE
CODE_HEAD = "0123456789abcdef0123456789abcdef01234567"
STAMP_TIME = "2026-12-25T12:05:00+01:00"


def raw_rehearsal(folder):
    """Real gate record shapes, before any stamping.

    The lane 120 builder stamps records at the end. Patching
    the stamp to identity for this call returns the raw
    records each gate produced, which is exactly what the
    producer route must record and bind.
    """
    original = agreement.stamp_record
    agreement.stamp_record = lambda record, **kwargs: record
    try:
        return LANE120.build_rehearsal(folder)
    finally:
        agreement.stamp_record = original


def fresh_raw(folder, ledger=None):
    """Fresh artefacts and raw gate records, producer shaped.

    The merged acceptance gate requires generation identity on
    every artefact and a full exact suite head, stricter than
    the lane 120 fixture assumed on its older base. This
    helper meets the stricter merged rule instead of weakening
    it: marker producer report, quality control producer
    bytes, generation identity on booking, codes, checklist,
    release, suite and enrichment, a sequencer record
    rebuilt against the producer quality control bytes, and
    the real signed final proof the acceptance gate requires.
    """
    artefacts, records = raw_rehearsal(folder)
    records = dict(records)
    report = producers.ensure_report_generation_marker(
        artefacts["report"], GENERATION)
    quality = producers.build_quality_control_artefact(
        artefacts["verdicts"], artefacts["slips"], report,
        generation_id=GENERATION, code_head=CODE_HEAD,
        run_date=RUN_DATE, failures=[], ledger_path=ledger,
        recorded_at=STAMP_TIME)
    artefacts = dict(artefacts, report=report,
                     quality_control=quality)
    quality_path = os.path.join(folder, "quality_control.json")
    with open(quality_path, "wb") as handle:
        handle.write(quality)
    state_dir = os.path.join(folder, "sequencer-state-133")
    os.makedirs(state_dir, exist_ok=True)
    gate_code, receipt = worker_sequencer.gate_before_booking(
        state_dir, RUN_DATE, quality_path, now=LANE120.FIXED_NOW)
    require_code, required = worker_sequencer.require_gate_receipt(
        state_dir, RUN_DATE)
    records["sequencer"] = producers.build_sequencer_record(
        receipt, required, run_date=RUN_DATE,
        gate_exit_code=gate_code, require_exit_code=require_code,
        counts=records["sequencer"].get("counts"))
    for name in ("checklist", "release"):
        records[name] = dict(records[name],
                             generation_id=GENERATION)
    board_rows = LANE120.rows()
    slips = LANE120.slips_document(board_rows)
    booking, codes = LANE120.booking_document(slips)
    booking = dict(booking, generation_id=GENERATION)
    codes = dict(codes, generation_id=GENERATION)
    verdicts = json.loads(artefacts["verdicts"].decode("utf-8"))
    arbiter = LANE120.arbiter_record(board_rows)
    acceptance = board_acceptance_gate.assess_final_board(
        verdicts=verdicts,
        slips=slips, booking=booking, codes=codes,
        report_html=report.decode("utf-8"),
        checklist=records["checklist"],
        release_gate=records["release"],
        arbiter=arbiter,
        suite={"status": "PASS", "exit_code": 0,
               "head": CODE_HEAD, "repo_head": CODE_HEAD,
               "generation_id": GENERATION},
        enrichment={"generation_id": GENERATION,
                    "coverage": {"xg": [4, 4], "weather": [4, 4],
                                 "football_data": [4, 4]}},
        file_times={"booking": 100, "report": 101},
        expected_head=CODE_HEAD,
        **LANE120.signed_final_acceptance_kwargs(
            board_rows, verdicts, arbiter, slips, booking, codes,
            report.decode("utf-8")))
    acceptance = producers.normalise_acceptance_record(acceptance)
    acceptance["counts"] = records["acceptance"].get("counts")
    acceptance["fixture_assumptions"] = (
        "Dry-run booking codes, suite pass, enrichment coverage "
        "and file times are fixture assumptions used to exercise "
        "the acceptance gate. They are not booking, suite, "
        "enrichment or delivery proof.")
    records["acceptance"] = acceptance
    return artefacts, records


def judged_fingerprint(artefacts):
    return producers.judged_board_fingerprint(
        json.loads(artefacts["verdicts"].decode("utf-8")),
        json.loads(artefacts["slips"].decode("utf-8")))


def gate_record(name, record, artefacts, ledger):
    return producers.record_gate_at_source(
        name, record, generation_id=GENERATION,
        ledger_path=ledger, producer=producers.PRODUCERS[name],
        recorded_at=STAMP_TIME,
        variant="final" if name == "checklist" else "main",
        judged_board_fingerprint_sha256=judged_fingerprint(
            artefacts),
        judged_artefact_sha256={
            k: hashlib.sha256(artefacts[k]).hexdigest()
            for k in ("verdicts", "slips")})


def producer_generation(folder):
    """One fresh generation built only through producers."""
    ledger = os.path.join(folder, producers.LEDGER_NAME)
    artefacts, records = fresh_raw(folder, ledger=ledger)
    stamped = {}
    for name in agreement.REQUIRED_RECORDS:
        gated = gate_record(name, records[name], artefacts, ledger)
        stamped[name] = producers.stamp_at_source(
            name, gated, artefacts=artefacts,
            generation_id=GENERATION, code_head=CODE_HEAD,
            run_date=RUN_DATE, ledger_path=ledger,
            recorded_at=STAMP_TIME)
    return artefacts, stamped, producers.load_ledger(ledger)


def _write_hard_gate_ready(folder):
    """Ready hard gate record, lane 6035 positive fixture."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from hard_gate_fixture import write_ready_gate
    write_ready_gate(folder, board_date="2026-12-01",
                     generation_id="gen1")


class ProducerStampingTests(unittest.TestCase):
    def test_fresh_fixture_generation_agreement_with_producers(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records, entries = producer_generation(folder)
        result = producers.assess_fresh_generation(
            generation_id=GENERATION, artefacts=artefacts,
            records=records, expected_head=CODE_HEAD,
            run_date=RUN_DATE, ledger_entries=entries)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["producer_failures"], [])
        # One quality control entry plus a gate and a binding
        # entry for each of the eight governing records.
        self.assertEqual(result["ledger_entry_count"], 17)
        for name, record in records.items():
            self.assertEqual(
                record["producer_gate_stamp"]["producer"],
                producers.PRODUCERS[name])
            self.assertEqual(
                record["producer_stamp"]["producer"],
                producers.PRODUCERS[name])

    def test_forged_after_fact_hash_agreement_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records = fresh_raw(folder)
        # The lane 120 limit in test form: stamp every forged
        # record after the fact so hash agreement passes, with
        # no producer ledger at all.
        forged = {
            name: agreement.stamp_record(
                record, generation_id=GENERATION,
                artefacts=artefacts, code_head=CODE_HEAD,
                run_date=RUN_DATE)
            for name, record in records.items()}
        plain = agreement.assess_generation_agreement(
            generation_id=GENERATION, artefacts=artefacts,
            records=forged, expected_head=CODE_HEAD,
            run_date=RUN_DATE)
        self.assertTrue(plain["passed"], plain)
        result = producers.assess_fresh_generation(
            generation_id=GENERATION, artefacts=artefacts,
            records=forged, expected_head=CODE_HEAD,
            run_date=RUN_DATE, ledger_entries=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any(
            "no producer stamps" in failure
            for failure in result["producer_failures"]))
        self.assertTrue(any(
            "quality control artefact has no latest producer "
            in failure
            for failure in result["producer_failures"]))

    def test_record_altered_after_gate_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records, entries = producer_generation(folder)
        altered = copy.deepcopy(records)
        altered["validator"]["warnings"] = ["planted later"]
        result = producers.assess_fresh_generation(
            generation_id=GENERATION, artefacts=artefacts,
            records=altered, expected_head=CODE_HEAD,
            run_date=RUN_DATE, ledger_entries=entries)
        self.assertFalse(result["passed"])
        self.assertTrue(any(
            "validator" in failure
            for failure in result["producer_failures"]))

    def test_ledger_tamper_breaks_chain_and_refuses(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records, entries = producer_generation(folder)
        tampered = copy.deepcopy(entries)
        tampered[1]["producer"] = "forged.producer"
        result = producers.assess_fresh_generation(
            generation_id=GENERATION, artefacts=artefacts,
            records=records, expected_head=CODE_HEAD,
            run_date=RUN_DATE, ledger_entries=tampered)
        self.assertFalse(result["passed"])
        self.assertTrue(any(
            "altered after it was recorded" in failure
            for failure in result["producer_failures"]))

    def test_restamp_and_wrong_producer_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records, _entries = producer_generation(
                folder)
            ledger = os.path.join(folder, producers.LEDGER_NAME)
            with self.assertRaises(ValueError):
                producers.record_gate_at_source(
                    "validator", records["validator"],
                    generation_id=GENERATION, ledger_path=ledger,
                    producer=producers.PRODUCERS["validator"])
            with self.assertRaises(ValueError):
                producers.stamp_at_source(
                    "validator", records["validator"],
                    artefacts=artefacts, generation_id=GENERATION,
                    code_head=CODE_HEAD, run_date=RUN_DATE,
                    ledger_path=ledger)
            with self.assertRaises(ValueError):
                producers.record_gate_at_source(
                    "validator", {"status": "pass"},
                    generation_id=GENERATION, ledger_path=ledger,
                    producer="someone.else")
            with self.assertRaises(ValueError):
                producers.stamp_at_source(
                    "validator", {"status": "pass"},
                    artefacts=artefacts, generation_id=GENERATION,
                    code_head=CODE_HEAD, run_date=RUN_DATE,
                    ledger_path=ledger)

    def test_quality_control_producer_derives_counts_and_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, _records = raw_rehearsal(folder)
        encoded = producers.build_quality_control_artefact(
            artefacts["verdicts"], artefacts["slips"],
            artefacts["report"], generation_id=GENERATION,
            code_head=CODE_HEAD, run_date=RUN_DATE, failures=[])
        document = json.loads(encoded.decode("utf-8"))
        self.assertEqual(document["status"], "pass")
        self.assertEqual(document["counts"]["fixture_count"], 4)
        self.assertEqual(document["counts"]["selection_count"], 4)
        # Test-change-reason: five Best 40 categories added
        # 28 Dec 2026, so a fresh board carries twenty-six
        # slip category rows, not twenty-one.
        self.assertEqual(
            document["counts"]["slip_category_count"], 26)
        failing = json.loads(producers.build_quality_control_artefact(
            artefacts["verdicts"], artefacts["slips"],
            artefacts["report"], generation_id=GENERATION,
            code_head=CODE_HEAD, run_date=RUN_DATE,
            failures=["validator failed"]).decode("utf-8"))
        self.assertEqual(failing["status"], "fail")
        self.assertTrue(failing["withheld"])
        self.assertTrue(failing["blocked"])

    def test_report_marker_producer_both_spellings_and_conflict(self):
        html = ("<html><head><title>Report</title></head>"
                "<body><main>Board</main></body></html>")
        marked = producers.ensure_report_generation_marker(
            html, GENERATION)
        self.assertIn(
            'name="board-generation" content="%s"' % GENERATION,
            marked)
        self.assertIn(
            'name="board-generation-id" content="%s"' % GENERATION,
            marked)
        self.assertEqual(
            producers.ensure_report_generation_marker(
                marked, GENERATION), marked)
        with self.assertRaises(ValueError):
            producers.ensure_report_generation_marker(
                marked, "another-generation")

    def test_report_producer_writes_both_generation_markers(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "verdicts.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"date": RUN_DATE,
                           "generation_id": GENERATION,
                           "verdicts": []}, handle)
            with open(os.path.join(folder, "events.json"), "w",
                      encoding="utf-8") as handle:
                json.dump([], handle)
            _write_hard_gate_ready(folder)
            with mock.patch.object(build_report, "BASE", folder), \
                    mock.patch.object(
                        build_report, "_run_release_gate",
                        return_value={"passed": True,
                                      "withheld": False}):
                build_report.main([])
            with open(os.path.join(folder, "report.html"),
                      encoding="utf-8") as handle:
                page = handle.read()
        self.assertIn(
            'name="board-generation" content="%s"' % GENERATION,
            page)
        self.assertIn(
            'name="board-generation-id" content="%s"' % GENERATION,
            page)

    def test_withheld_page_carries_both_generation_markers(self):
        page = withheld_page.build_withheld_html(
            run_date=RUN_DATE, run_dir_name=RUN_DATE,
            artifact="report.html",
            failing=[{"id": "suite", "blocking": True,
                      "title": "Suite failed", "rule": "Green suite",
                      "evidence": "Three failures recorded."}],
            generation_id=GENERATION)
        self.assertIn(
            'name="board-generation" content="%s"' % GENERATION,
            page)
        self.assertIn(
            'name="board-generation-id" content="%s"' % GENERATION,
            page)

    def test_stamp_record_file_not_ready_refused_then_stamped(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records, _entries = producer_generation(
                folder)
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            for artefact, filename in \
                    producers.ARTEFACT_FILES.items():
                with open(os.path.join(run_dir, filename),
                          "wb") as handle:
                    handle.write(artefacts[artefact])
            raw_folder = os.path.join(folder, "raw-again")
            os.makedirs(raw_folder)
            _raw_artefacts, raw_records = raw_rehearsal(raw_folder)
            checklist_path = os.path.join(
                run_dir, "checklist_prebooking.json")
            with open(checklist_path, "w", encoding="utf-8") as fh:
                json.dump(raw_records["checklist"], fh)
            # No gate entry in this run folder ledger yet.
            refused = producers.stamp_record_file(
                "checklist", checklist_path, run_dir,
                code_head=CODE_HEAD)
            self.assertEqual(refused["status"], "refused")
            recorded = producers.record_gate_file(
                "checklist", checklist_path, run_dir)
            self.assertEqual(recorded["status"], "recorded")
            stamped = producers.stamp_record_file(
                "checklist", checklist_path, run_dir,
                code_head=CODE_HEAD)
            self.assertEqual(stamped["status"], "stamped")
            with open(checklist_path, encoding="utf-8") as fh:
                document = json.load(fh)
            self.assertIn("producer_stamp", document)
            os.remove(os.path.join(run_dir, "report.html"))
            not_ready = producers.stamp_record_file(
                "checklist", checklist_path, run_dir,
                code_head=CODE_HEAD)
            self.assertEqual(not_ready["status"], "not_ready")
            self.assertEqual(not_ready["missing"], ["report.html"])

    def test_absent_slips_release_gate_stamp_refuses_then_records_after_write(self):
        # Staged lawful render shape: verdicts.json is present but
        # slips.json has not been written yet when the release gate
        # record is stamped. The absent slips file must defer by
        # name with no ledger entry (2 Jan 2027: coverage and
        # other gate records are produced before canonical slips
        # exist on a withheld board, and calling that staged
        # shape a refusal failed the manifest), and the same
        # stamp must record the real board fingerprint once
        # slips.json is written in the same run. A present but
        # empty slips file still refuses below.
        leg = {
            "eventId": "sr:match:1", "home": "Home FC",
            "away": "Away FC", "kickoff_wat": "2026-12-25T18:00",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_id": "18",
            "bookAs": {"market_name": "Over/Under",
                       "specifier": "total=2.5",
                       "selection_desc": "Over 2.5"},
            "odds": 1.9}
        verdicts = {"date": RUN_DATE, "generation_id": GENERATION,
                    "verdicts": [dict(leg, verdict="SELECTION")]}
        slips = {"date": RUN_DATE, "generation_id": GENERATION,
                 "slips": [{"category": "three_odds",
                            "legs": [dict(leg)]}]}
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            record_path = os.path.join(run_dir, "release_gate.json")
            with open(record_path, "w", encoding="utf-8") as handle:
                json.dump({"status": "pass",
                           "generation_id": GENERATION}, handle)
            with open(os.path.join(run_dir, "verdicts.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(verdicts, handle)
            refused = producers.record_gate_file(
                "release", record_path, run_dir,
                generation_id=GENERATION)
            self.assertEqual(refused["status"], "deferred")
            self.assertIn("slips.json", refused["reason"])
            self.assertEqual(
                producers.load_ledger(os.path.join(
                    run_dir, producers.LEDGER_NAME)), [])
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "codes.json")))
            with open(os.path.join(run_dir, "slips.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"slips": []}, handle)
            empty_refused = producers.record_gate_file(
                "release", record_path, run_dir,
                generation_id=GENERATION)
            self.assertEqual(empty_refused["status"], "refused")
            self.assertIn("judged board fingerprint",
                          empty_refused["reason"])
            self.assertEqual(
                producers.load_ledger(os.path.join(
                    run_dir, producers.LEDGER_NAME)), [])
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "codes.json")))
            with open(os.path.join(run_dir, "slips.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(slips, handle)
            recorded = producers.record_gate_file(
                "release", record_path, run_dir,
                generation_id=GENERATION)
            self.assertEqual(recorded["status"], "recorded")
            with open(record_path, encoding="utf-8") as handle:
                gate = json.load(handle)["producer_gate_stamp"]
            expected = board_generation.board_content_fingerprint(
                verdicts, slips)["sha256"]
            self.assertEqual(
                gate["judged_board_fingerprint_sha256"],
                expected)
            self.assertEqual(
                gate["judged_board_fingerprint_sha256"],
                producers.judged_board_fingerprint(
                    verdicts, slips))
            for key, filename in (("verdicts", "verdicts.json"),
                                  ("slips", "slips.json")):
                with open(os.path.join(run_dir, filename), "rb") as handle:
                    digest = hashlib.sha256(handle.read()).hexdigest()
                self.assertEqual(
                    gate["judged_artefact_sha256"][key], digest)

    def test_zero_leg_judged_board_stamp_is_real_and_content_stays_strict(self):
        # A lawful late rebuild can leave every slip honestly
        # zero-leg after the bookable cutoff. The judged stamp binds
        # the real verdict and slip row identities with its own
        # schema, while booking board_content_fingerprint stays
        # strictly None and empty or malformed boards still refuse.
        leg = {
            "eventId": "sr:match:1", "home": "Home FC",
            "away": "Away FC", "kickoff_wat": "2026-12-25T18:00",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_id": "18",
            "bookAs": {"market_name": "Over/Under",
                       "specifier": "total=2.5",
                       "selection_desc": "Over 2.5"},
            "odds": 1.9}
        verdicts = {"date": RUN_DATE, "generation_id": GENERATION,
                    "verdicts": [dict(leg, verdict="SELECTION")]}
        slips = {"date": RUN_DATE, "generation_id": GENERATION,
                 "slips": [{"category": "three_odds", "legs": []},
                           {"category": "lottery_ticket", "legs": []}]}
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                verdicts, slips))
        fingerprint = producers.judged_board_fingerprint(
            verdicts, slips)
        self.assertTrue(fingerprint)
        changed_verdicts = copy.deepcopy(verdicts)
        changed_verdicts["verdicts"][0]["outcome"] = "Under 2.5"
        changed_verdicts["verdicts"][0]["bookAs"][
            "selection_desc"] = "Under 2.5"
        self.assertNotEqual(
            fingerprint,
            producers.judged_board_fingerprint(
                changed_verdicts, slips))
        self.assertIsNone(producers.judged_board_fingerprint(
            {"verdicts": []}, slips))
        self.assertIsNone(producers.judged_board_fingerprint(
            verdicts, {"slips": []}))
        self.assertIsNone(producers.judged_board_fingerprint(
            verdicts, {"slips": [{"category": "three_odds",
                                  "legs": [{"bad": 1}]}]}))
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            record_path = os.path.join(run_dir, "release_gate.json")
            with open(record_path, "w", encoding="utf-8") as handle:
                json.dump({"status": "pass",
                           "generation_id": GENERATION}, handle)
            with open(os.path.join(run_dir, "verdicts.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(verdicts, handle)
            with open(os.path.join(run_dir, "slips.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(slips, handle)
            recorded = producers.record_gate_file(
                "release", record_path, run_dir,
                generation_id=GENERATION)
            self.assertEqual(recorded["status"], "recorded")
            with open(record_path, encoding="utf-8") as handle:
                gate = json.load(handle)["producer_gate_stamp"]
            self.assertEqual(
                gate["judged_board_fingerprint_sha256"],
                fingerprint)
            self.assertEqual(len(producers.load_ledger(
                os.path.join(run_dir, producers.LEDGER_NAME))), 1)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "codes.json")))

    def test_release_stamp_after_binding_hashes_final_record(self):
        # Full build order: bind the release record to the final
        # nonzero-leg board first, then record its phase one stamp.
        # The stamp content hash must cover the bound record, so
        # verify_producer_stamps later recomputes the same hash.
        leg = {
            "eventId": "sr:match:1", "home": "Home FC",
            "away": "Away FC", "kickoff_wat": "2026-12-25T18:00",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_id": "18",
            "bookAs": {"market_name": "Over/Under",
                       "specifier": "total=2.5",
                       "selection_desc": "Over 2.5"},
            "odds": 1.9}
        verdicts = {"date": RUN_DATE, "generation_id": GENERATION,
                    "verdicts": [dict(leg, verdict="SELECTION")]}
        slips = {"date": RUN_DATE, "generation_id": GENERATION,
                 "slips": [{"category": "three_odds",
                            "legs": [dict(leg)]}]}
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            for name, doc in (
                    ("verdicts.json", verdicts),
                    ("slips.json", slips),
                    ("release_gate.json", {
                        "passed": True, "withheld": False,
                        "generation_id": GENERATION})):
                with open(os.path.join(run_dir, name), "w",
                          encoding="utf-8") as handle:
                    json.dump(doc, handle)
            bound = build_report._bind_governing_records_after_build(
                run_dir, False, {"passed": True, "withheld": False})
            self.assertTrue(bound["release_gate.json"])
            build_report._record_release_producer_stamp(
                run_dir, GENERATION,
                {"passed": True, "withheld": False})
            with open(os.path.join(run_dir, "release_gate.json"),
                      encoding="utf-8") as handle:
                record = json.load(handle)
            expected = board_generation.board_content_fingerprint(
                verdicts, slips)["sha256"]
            self.assertEqual(
                record["board_content_fingerprint"]["sha256"], expected)
            stamp = record["producer_gate_stamp"]
            self.assertEqual(
                stamp["judged_board_fingerprint_sha256"], expected)
            entries = producers.load_ledger(
                os.path.join(run_dir, producers.LEDGER_NAME))
            gate_entries = [
                entry for entry in entries
                if entry.get("kind") == "gate"
                and entry.get("record_name") == "release"]
            self.assertEqual(len(gate_entries), 1)
            self.assertEqual(
                gate_entries[0]["record_content_sha256"],
                producers.record_content_sha256(record))

    def test_manifest_carries_producer_modules(self):
        manifest_path = os.path.join(
            os.path.dirname(__file__), "..",
            "gate_modules_manifest.json")
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertIn("board_generation_agreement.py",
                      manifest["import_closure"])
        self.assertIn("generation_producers.py",
                      manifest["import_closure"])
        self.assertEqual(
            len(manifest["import_closure"]),
            len(set(manifest["import_closure"])))

    def test_bind_and_assess_run_dir_with_nested_verifier(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            ledger = os.path.join(run_dir, producers.LEDGER_NAME)
            artefacts, records = fresh_raw(run_dir, ledger=ledger)
            for artefact, filename in \
                    producers.ARTEFACT_FILES.items():
                with open(os.path.join(run_dir, filename),
                          "wb") as handle:
                    handle.write(artefacts[artefact])
            filenames = {
                "validator": "validator_record.json",
                "self_check":
                    "engine_selfcheck_result_%s.json" % RUN_DATE,
                "checklist": "checklist.json",
                "release": "release_gate.json",
                "coverage": "coverage_manifest.json",
                "acceptance": "acceptance_record.json",
                "sequencer": "sequencer_record.json",
            }
            for name, filename in filenames.items():
                gated = gate_record(
                    name, records[name], artefacts, ledger)
                with open(os.path.join(run_dir, filename), "w",
                          encoding="utf-8") as handle:
                    json.dump(gated, handle)
            gated_verifier = gate_record(
                "arbiter_verifier", records["arbiter_verifier"],
                artefacts, ledger)
            with open(os.path.join(run_dir, "arbiter_record.json"),
                      "w", encoding="utf-8") as handle:
                json.dump(
                    {"generation_id": GENERATION,
                     "board_verification": gated_verifier}, handle)
            bound = producers.bind_run_dir(
                run_dir, code_head=CODE_HEAD, run_date=RUN_DATE)
            self.assertEqual(
                {name: result["status"]
                 for name, result in bound.items()},
                {name: "stamped"
                 for name in agreement.REQUIRED_RECORDS})
            result = producers.assess_run_dir(
                run_dir, code_head=CODE_HEAD, run_date=RUN_DATE)
            self.assertTrue(result["passed"], result)
            self.assertEqual(result["producer_failures"], [])
            # A recovery bind run is idempotent, never a
            # permanent refusal after a partial success.
            rebound = producers.bind_run_dir(
                run_dir, code_head=CODE_HEAD, run_date=RUN_DATE)
            self.assertEqual(
                {name: row["status"]
                 for name, row in rebound.items()},
                {name: "already_stamped"
                 for name in agreement.REQUIRED_RECORDS})

    def test_changed_board_cannot_bind_older_validator_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records = fresh_raw(folder)
            ledger = os.path.join(folder, producers.LEDGER_NAME)
            gated = gate_record(
                "validator", records["validator"], artefacts,
                ledger)
            changed = dict(artefacts)
            verdicts = json.loads(
                artefacts["verdicts"].decode("utf-8"))
            verdicts["verdicts"][0]["market"] = "Changed Market"
            changed["verdicts"] = json.dumps(
                verdicts, sort_keys=True).encode("utf-8")
            with self.assertRaises(ValueError) as caught:
                producers.stamp_at_source(
                    "validator", gated, artefacts=changed,
                    generation_id=GENERATION, code_head=CODE_HEAD,
                    run_date=RUN_DATE, ledger_path=ledger)
            self.assertIn("judged another board",
                          str(caught.exception))

    def test_gate_rerun_supersession_stays_visible(self):
        # A hand with code and folder access can invoke the
        # producer functions. The ledger cannot prevent that
        # inside its trust boundary, so it must make the
        # supersession visible and never clean.
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records, entries = producer_generation(
                folder)
            ledger = os.path.join(folder, producers.LEDGER_NAME)
            forged = dict(records["validator"])
            for key in ("producer_gate_stamp", "producer_stamp",
                        "generation_fingerprint", "artefact_sha256",
                        "code_head", "run_date"):
                forged.pop(key, None)
            gated = gate_record(
                "validator", forged, artefacts, ledger)
            # The second binding is refused outright, and the
            # superseding gate entry stays in the ledger where
            # assessment names it instead of passing clean.
            with self.assertRaises(ValueError) as caught:
                producers.stamp_at_source(
                    "validator", gated, artefacts=artefacts,
                    generation_id=GENERATION, code_head=CODE_HEAD,
                    run_date=RUN_DATE, ledger_path=ledger,
                    recorded_at=STAMP_TIME)
            self.assertIn("already has a binding entry",
                          str(caught.exception))
            entries = producers.load_ledger(ledger)
        result = producers.assess_fresh_generation(
            generation_id=GENERATION, artefacts=artefacts,
            records=records, expected_head=CODE_HEAD,
            run_date=RUN_DATE, ledger_entries=entries)
        self.assertFalse(result["passed"], result)
        self.assertEqual(result["superseded_entry_count"], 1)
        self.assertTrue(any(
            "superseded by a later rerun" in warning
            for warning in result["warnings"]))
        self.assertTrue(any(
            "latest matching gate entry" in failure
            for failure in result["producer_failures"]))

    def test_real_self_check_and_acceptance_shapes_normalise(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records = fresh_raw(folder)
        verdicts = json.loads(artefacts["verdicts"].decode("utf-8"))
        slips = json.loads(artefacts["slips"].decode("utf-8"))
        real_self_check = {
            "verdict": records["self_check"]["verdict"],
            "exit_code": 0, "would_block": False,
            "generation_id": GENERATION,
            "summary": {
                "swaps_proposed": 0, "swaps_shipped": 0,
                "swaps_reverted": 0,
                "corrections": records["self_check"]["counts"]
                ["corrections"],
                "labels": records["self_check"]["counts"]["labels"],
                "keep": 4},
            "verifier_counts": records["self_check"]["counts"],
            "legs": []}
        normalised = producers.normalise_self_check_record(
            real_self_check, slips, verdicts["verdicts"])
        self.assertEqual(
            normalised["counts"]["swaps_shipped"], 0)
        self.assertEqual(
            set(normalised["support_composition"]),
            set(records["self_check"]["support_composition"]))
        self.assertFalse(normalised["withheld"])
        real_acceptance = {
            "passed": True, "failures": [], "warnings": [],
            "metrics": {"generation_ids": {"verdicts": GENERATION},
                        "generation_identity_proven": True},
            "matrix": {}}
        accepted = producers.normalise_acceptance_record(
            real_acceptance)
        self.assertFalse(accepted["withheld"])
        self.assertEqual(accepted["generation_id"], GENERATION)

    def test_marker_conflict_any_attribute_order_or_spelling(self):
        for html in (
                '<meta content="other" name="board-generation">',
                '<meta name = "board-generation-id" '
                'content = "other">',
                '<meta data-board-generation-id="other">'):
            with self.assertRaises(ValueError):
                producers.ensure_report_generation_marker(
                    html, GENERATION)

    def test_prebooking_checklist_is_not_agreement_checklist(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            with open(os.path.join(
                    run_dir, "checklist_prebooking.json"), "w",
                    encoding="utf-8") as handle:
                json.dump({"final_gate": False}, handle)
            bound = producers.bind_run_dir(
                run_dir, code_head=CODE_HEAD, run_date=RUN_DATE)
        self.assertEqual(bound["checklist"]["status"], "missing")


    def test_quality_control_run_dir_builder_and_command_shape(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, RUN_DATE)
            os.makedirs(run_dir)
            artefacts, records = fresh_raw(run_dir)
            for artefact, filename in \
                    producers.ARTEFACT_FILES.items():
                if artefact == "quality_control":
                    continue
                with open(os.path.join(run_dir, filename),
                          "wb") as handle:
                    handle.write(artefacts[artefact])
            with open(os.path.join(run_dir, "checklist.json"),
                      "w", encoding="utf-8") as handle:
                json.dump(
                    {"final_gate": {"pass": False},
                     "checklist_pass": False,
                     "failures": ["final checklist failed"]},
                    handle)
            result = producers.build_quality_control_from_run_dir(
                run_dir, code_head=CODE_HEAD, run_date=RUN_DATE)
            self.assertEqual(result["status"], "fail")
            self.assertTrue(result["withheld"])
            self.assertTrue(any(
                "final checklist failed" in failure
                for failure in result["failures"]))
            self.assertTrue(os.path.exists(os.path.join(
                run_dir, "quality_control.json")))

    def test_prebooking_variant_cannot_bind_as_final(self):
        with tempfile.TemporaryDirectory() as folder:
            artefacts, records = fresh_raw(folder)
            ledger = os.path.join(folder, producers.LEDGER_NAME)
            gated = producers.record_gate_at_source(
                "checklist", records["checklist"],
                generation_id=GENERATION, ledger_path=ledger,
                producer=producers.PRODUCERS["checklist"],
                recorded_at=STAMP_TIME, variant="prebooking",
                judged_board_fingerprint_sha256=
                judged_fingerprint(artefacts),
                judged_artefact_sha256={
                    k: hashlib.sha256(artefacts[k]).hexdigest()
                    for k in ("verdicts", "slips")})
            stamped = producers.stamp_at_source(
                "checklist", gated, artefacts=artefacts,
                generation_id=GENERATION, code_head=CODE_HEAD,
                run_date=RUN_DATE, ledger_path=ledger,
                recorded_at=STAMP_TIME)
            failures = producers.verify_producer_stamps(
                {"checklist": stamped}, artefacts,
                producers.load_ledger(ledger),
                generation_id=GENERATION, expected_head=CODE_HEAD,
                run_date=RUN_DATE)
        self.assertTrue(any(
            "variant 'prebooking' is not the 'final' pass"
            in failure for failure in failures))


    def test_concurrent_gate_entries_keep_one_chain(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = os.path.join(folder, producers.LEDGER_NAME)
            errors = []

            def record(name):
                try:
                    producers.record_gate_at_source(
                        name, {"status": "pass"},
                        generation_id=GENERATION,
                        ledger_path=ledger,
                        producer=producers.PRODUCERS[name],
                        recorded_at=STAMP_TIME,
                        judged_board_fingerprint_sha256="f" * 64,
                        judged_artefact_sha256={
                            "verdicts": "a" * 64,
                            "slips": "b" * 64})
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=record, args=(name,))
                       for name in agreement.REQUIRED_RECORDS]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            entries = producers.load_ledger(ledger)
            self.assertEqual(len(entries), 8)
            self.assertEqual(
                producers.verify_ledger_chain(entries), [])
            self.assertEqual(
                sorted(entry["sequence"] for entry in entries),
                list(range(1, 9)))


if __name__ == "__main__":
    unittest.main()
