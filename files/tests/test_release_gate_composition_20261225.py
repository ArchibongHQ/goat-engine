"""Release gate composition (lane 107, 25 Dec 2026).

Incident shape: release_gate.json passed at 01:45 Nigerian time
while the Arbiter record withheld the board, the post-refresh
validator failed, no checklist record existed, and the exact-head
suite was red. A release pass alone must never authorise booking.
Booking authority is the composition of the final validator, the
Arbiter board verification, the checklist, the exact-head suite
record and the release gate, all present, all passing, and all
stamped with the same board generation identity. Missing, stale,
mismatched or failing records fail closed and are named
superseded until a fresh same-generation record replaces them.
Diagnostic assessment is explicit and never grants booking.
"""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)

import board_generation  # noqa: E402
import release_gate_composition as comp  # noqa: E402
import run_manifest  # noqa: E402

GEN = "board-2026-12-25-gen107"
NOW = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)
HEAD = "d" * 40


def _write(run, name, doc):
    with open(os.path.join(run, name), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _template_items():
    with open(os.path.join(FILES, "run_checklist.json"),
              encoding="utf-8") as fh:
        template = json.load(fh)
    return [{
        "id": item["id"], "blocking": item["blocking"],
        "status": ("PENDING"
                   if item["id"] in comp.PREBOOKING_PENDING
                   else "PASS"),
        "evidence": "fixture evidence",
    } for item in template["items"]]


def _summary(items):
    counts = {"PASS": 0, "FAIL": 0, "WARN": 0,
              "N/A": 0, "PENDING": 0}
    for item in items:
        counts[item["status"]] += 1
    return counts


def _passing_records(run):
    leg = {"eventId": "sr:match:1", "home": "Home FC",
           "away": "Away FC", "kickoff_wat": "2026-12-25T18:00",
           "market": "Over/Under", "specifier": "total=2.5",
           "outcome": "Over 2.5", "market_id": "18",
           "bookAs": {"market_name": "Over/Under",
                      "specifier": "total=2.5",
                      "selection_desc": "Over 2.5"},
           "odds": 1.9}
    verdicts = {"date": "2026-12-25", "generation_id": GEN,
                "verdicts": [dict(leg, verdict="SELECTION")]}
    slips = {"date": "2026-12-25", "generation_id": GEN,
             "slips": [{"category": "three_odds",
                        "name": "3.15 odds", "legs": [leg]}]}
    _write(run, "verdicts.json", verdicts)
    _write(run, "slips.json", slips)
    fingerprint = board_generation.board_content_fingerprint(
        verdicts, slips)

    def sha(name):
        with open(os.path.join(run, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    _write(run, "release_gate.json",
           {"passed": True, "withheld": False,
            "generation_id": GEN,
            "board_content_fingerprint": fingerprint,
            "checks": {"board_content": {"passed": True,
                                          "failures": []}}})
    items = _template_items()
    _write(run, "checklist_prebooking.json", {
        "generation_id": GEN,
        "board_content_fingerprint": fingerprint,
        "validator_exit": 0,
        "verifier_exit": 0,
        "verifier_result": "PASS",
        "checklist_pass": "pre-booking",
        "final_gate": {"final": True, "pass": "pre-booking",
                       "blocked": False,
                       "nonblocking_fails": [],
                       "ship_with_fail_reason": None},
        "summary": _summary(items),
        "board_fingerprint": {
            "verdicts": {"file": "verdicts.json",
                         "sha256": sha("verdicts.json")},
            "slips": {"file": "slips.json",
                      "sha256": sha("slips.json")},
            "verdicts_count": 1, "slips_count": 0},
        "items": items})
    _write(run, "arbiter_record.json", {
        "generation_id": GEN, "withheld": False,
        "board_content_fingerprint": fingerprint,
        "booking_allowed": True,
        "board_verification": {"ok": True, "withheld": False,
                               "booking_allowed": True,
                               "failures": []},
        "summary": {
            "chosen": 1, "reject_both": 0,
            "judge_present_class_census": {
                "schema": "arbiter-judge-present-class-census-v2",
                "present_classes": [],
                "distinct_decided_fixtures": 0,
                "model_decided": 0, "minimum_three_met": False,
                "degraded": 0, "uncovered_names": [],
                "gap_class": "no_present_classes",
                "ruling_coverable": False,
                "non_audit_present_class_proof_met": False}},
        "final_picks": [{"event_id": "sr:match:1"}]})
    _write(run, "suite_result.json", {
        "generation_id": GEN, "status": "PASS", "exit_code": 0,
        "board_content_fingerprint": fingerprint,
        "repo_head": HEAD, "run_date": "2026-12-25",
        "result_line": "OK (skipped=33)",
        "ran_line": "Ran 8909 tests in 4240.273s",
        "log_completed_at_utc": "2026-12-25T00:48:00+00:00",
        "recorded_at_utc": "2026-12-25T00:48:00+00:00"})
    # Lane 269: manifest.json is a governing record bound to the
    # exact slips object; a stale one refuses booking by name.
    manifest = run_manifest.build_manifest(
        run, verdicts, slips, None, on_cap_breach="record")
    run_manifest.write_manifest_atomic(
        os.path.join(run, "manifest.json"), manifest)


class ReleaseGateComposition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)
        _passing_records(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def assess(self, **kw):
        kw.setdefault("expected_head", HEAD)
        kw.setdefault("now", NOW)
        return comp.assess_release_composition(self.run, **kw)

    def test_all_records_passing_same_generation_allows(self):
        result = self.assess()
        self.assertTrue(result["passed"], result["failures"])
        self.assertTrue(result["booking_allowed"])
        self.assertFalse(result["withheld"])
        self.assertEqual(result["generation_id"], GEN)
        self.assertEqual(result["mode"], "authoritative")

    def test_incident_shape_release_pass_alone_never_books(self):
        # 25 Dec 2026, 01:45 Nigerian time: release passed while
        # Arbiter withheld, validator failed, checklist and suite
        # records absent or red.
        _write(self.run, "arbiter_record.json", {
            "generation_id": GEN, "withheld": True,
            "booking_allowed": False,
            "board_verification": {
                "ok": False, "withheld": True,
                "booking_allowed": False,
                "failures": ["repetition collapse"]}})
        os.remove(os.path.join(self.run, "checklist_prebooking.json"))
        _write(self.run, "suite_result.json", {
            "generation_id": GEN, "status": "FAIL",
            "exit_code": 1, "repo_head": HEAD,
            "run_date": "2026-12-25",
            "result_line": "FAILED (failures=1, skipped=33)",
            "log_completed_at_utc": "2026-12-25T00:48:00+00:00",
        "recorded_at_utc": "2026-12-25T00:48:00+00:00"})
        result = self.assess()
        self.assertFalse(result["passed"])
        self.assertFalse(result["booking_allowed"])
        self.assertTrue(result["withheld"])
        text = "\n".join(result["failures"]).lower()
        self.assertIn("arbiter", text)
        self.assertIn("checklist", text)
        self.assertIn("suite", text)
        self.assertIn("superseded", text)

    def test_missing_each_required_record_fails_closed(self):
        for name in ("release_gate.json", "checklist_prebooking.json",
                     "arbiter_record.json", "suite_result.json"):
            with self.subTest(record=name):
                path = os.path.join(self.run, name)
                with open(path, encoding="utf-8") as fh:
                    saved = fh.read()
                os.remove(path)
                try:
                    result = self.assess()
                finally:
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(saved)
                self.assertFalse(result["booking_allowed"])
                self.assertIn(name, "\n".join(result["failures"]))

    def test_validator_failure_blocks_despite_release_pass(self):
        with open(os.path.join(self.run, "checklist_prebooking.json"),
                  encoding="utf-8") as fh:
            checklist = json.load(fh)
        checklist["validator_exit"] = 1
        _write(self.run, "checklist_prebooking.json", checklist)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("validator", "\n".join(result["failures"]))

    def test_checklist_blocked_and_blocking_fail_block(self):
        with open(os.path.join(self.run, "checklist_prebooking.json"),
                  encoding="utf-8") as fh:
            checklist = json.load(fh)
        checklist["final_gate"]["blocked"] = True
        checklist["items"].append(
            {"id": "slip-validate", "blocking": True,
             "status": "FAIL", "evidence": "do not book"})
        _write(self.run, "checklist_prebooking.json", checklist)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("checklist", "\n".join(result["failures"]))

    def test_generation_mismatch_named_superseded(self):
        with open(os.path.join(self.run, "arbiter_record.json"),
                  encoding="utf-8") as fh:
            arbiter = json.load(fh)
        arbiter["generation_id"] = "board-2026-12-25-older"
        _write(self.run, "arbiter_record.json", arbiter)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        text = "\n".join(result["failures"])
        self.assertIn("generation", text)
        self.assertIn("superseded", text)

    def test_missing_generation_stamp_fails_closed(self):
        with open(os.path.join(self.run, "release_gate.json"),
                  encoding="utf-8") as fh:
            gate = json.load(fh)
        del gate["generation_id"]
        _write(self.run, "release_gate.json", gate)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("generation", "\n".join(result["failures"]))

    def test_stale_checklist_fingerprint_fails_closed(self):
        # Slips rebuilt after the checklist ran: the checklist
        # judged other bytes and is superseded.
        _write(self.run, "slips.json",
               {"date": "2026-12-25", "generation_id": GEN,
                "slips": [{"name": "lottery_ticket", "legs": []}]})
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        text = "\n".join(result["failures"])
        self.assertIn("fingerprint", text)
        self.assertIn("superseded", text)

    def test_suite_wrong_head_and_red_result_block(self):
        with open(os.path.join(self.run, "suite_result.json"),
                  encoding="utf-8") as fh:
            suite = json.load(fh)
        suite["repo_head"] = "a" * 40
        _write(self.run, "suite_result.json", suite)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("suite", "\n".join(result["failures"]))

    def test_corrupt_record_fails_closed(self):
        with open(os.path.join(self.run, "checklist_prebooking.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{broken")
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("checklist_prebooking.json", "\n".join(result["failures"]))

    def _rewrite(self, name, mutate):
        path = os.path.join(self.run, name)
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        mutate(doc)
        _write(self.run, name, doc)

    def test_hollow_checklist_empty_items_refused(self):
        def hollow(doc):
            doc["items"] = []
            doc["summary"] = {"PASS": 0, "FAIL": 0, "WARN": 0,
                              "N/A": 0, "PENDING": 0}
        self._rewrite("checklist_prebooking.json", hollow)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("checklist_prebooking.json", result["superseded"])

    def test_blocking_pending_before_booking_refused(self):
        def pending(doc):
            for item in doc["items"]:
                if item["id"] == "slip-validate":
                    item["status"] = "PENDING"
                    item["evidence"] = "not run"
            doc["summary"] = _summary(doc["items"])
        self._rewrite("checklist_prebooking.json", pending)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("slip-validate",
                      "\n".join(result["failures"]))

    def test_named_prebooking_pending_items_allowed(self):
        def pending(doc):
            for item in doc["items"]:
                if item["id"] in comp.PREBOOKING_PENDING:
                    item["status"] = "PENDING"
                    item["evidence"] = "codes do not exist yet"
            doc["summary"] = _summary(doc["items"])
        self._rewrite("checklist_prebooking.json", pending)
        result = self.assess()
        self.assertTrue(result["booking_allowed"],
                        result["failures"])

    def test_release_failed_check_beside_pass_refused(self):
        def failed(doc):
            doc["checks"]["board_content"]["passed"] = False
        self._rewrite("release_gate.json", failed)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertEqual(result["superseded"],
                         ["release_gate.json"])

    def test_verifier_refusal_text_containing_pass_refused(self):
        def refused(doc):
            doc["verifier_result"] = "NOT PASS_LABELLED"
        self._rewrite("checklist_prebooking.json", refused)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])

    def test_suite_result_word_beginning_ok_refused(self):
        def nonsense(doc):
            doc["result_line"] = "OKAY"
        self._rewrite("suite_result.json", nonsense)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertEqual(result["superseded"],
                         ["suite_result.json"])

    def test_summary_disagreeing_with_items_refused(self):
        def lying(doc):
            doc["summary"]["PASS"] = 20
        self._rewrite("checklist_prebooking.json", lying)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])

    def test_diagnostic_mode_never_grants_booking(self):
        result = self.assess(diagnostic=True)
        self.assertEqual(result["mode"], "diagnostic")
        self.assertFalse(result["booking_allowed"])
        self.assertIn("diagnostic", "\n".join(result["failures"]))

    def test_booker_refuses_release_pass_without_composition(self):
        import book_slips_api
        os.remove(os.path.join(self.run, "checklist_prebooking.json"))
        with self.assertRaises(SystemExit) as ctx:
            book_slips_api.refuse_if_withheld(
                self.run, expected_head=HEAD, now=NOW)
        self.assertEqual(ctx.exception.code, 2)

    def test_booker_allows_only_full_composition(self):
        import book_slips_api
        self.assertIsNone(
            book_slips_api.refuse_if_withheld(
                self.run, expected_head=HEAD, now=NOW))


WRONG_HEAD = "b" * 40


def _live_passing_records(run, early=False):
    """Passing records whose suite head is the real executing
    repo head, so the shared suite gate passes and composition
    is the gate that must refuse a wrong expected head.
    Returns the suite record head."""
    import suite_gate
    today = os.path.basename(run)
    now = datetime.now(timezone.utc) - timedelta(seconds=60)
    leg = {"eventId": "sr:match:1", "home": "Home FC",
           "away": "Away FC", "kickoff_wat": today + "T18:00",
           "market": "Over/Under", "specifier": "total=2.5",
           "outcome": "Over 2.5", "market_id": "18",
           "bookAs": {"market_name": "Over/Under",
                      "specifier": "total=2.5",
                      "selection_desc": "Over 2.5"},
           "odds": 1.9}
    verdicts_name = "early_verdicts.json" if early else "verdicts.json"
    slips_name = "early_slips.json" if early else "slips.json"
    _write(run, verdicts_name,
           {"date": today, "generation_id": GEN,
            "verdicts": [dict(leg, verdict="SELECTION")]})
    _write(run, slips_name,
           {"date": today, "generation_id": GEN,
            "slips": [{"category": "three_odds",
                       "name": "3.15 odds",
                       "combined_odds": 1.9, "legs": [leg]}]})
    fingerprint = board_generation.board_content_fingerprint_files(
        run, early=early)

    def sha(name):
        with open(os.path.join(run, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    if not early:
        _write(run, "release_gate.json",
               {"passed": True, "withheld": False,
                "generation_id": GEN,
                "board_content_fingerprint": fingerprint,
                "checks": {"board_content": {"passed": True,
                                              "failures": []}}})
    items = _template_items()
    _write(run, "early_checklist_prebooking.json" if early
           else "checklist_prebooking.json", {
        "generation_id": GEN,
        "board_content_fingerprint": fingerprint,
        "validator_exit": 0, "verifier_exit": 0,
        "verifier_result": "PASS",
        "checklist_pass": "pre-booking",
        "final_gate": {"final": True, "pass": "pre-booking",
                       "blocked": False,
                       "nonblocking_fails": [],
                       "ship_with_fail_reason": None},
        "summary": _summary(items),
        "board_fingerprint": {
            "verdicts": {"file": verdicts_name,
                         "sha256": sha(verdicts_name)},
            "slips": {"file": slips_name,
                      "sha256": sha(slips_name)},
            "verdicts_count": 1, "slips_count": 0},
        "items": items})
    _write(run, "early_arbiter_record.json" if early
           else "arbiter_record.json", {
        "generation_id": GEN, "withheld": False,
        "board_content_fingerprint": fingerprint,
        "booking_allowed": True,
        "board_verification": {"ok": True, "withheld": False,
                               "booking_allowed": True,
                               "failures": []},
        "summary": {
            "chosen": 1, "reject_both": 0,
            "judge_present_class_census": {
                "schema": "arbiter-judge-present-class-census-v2",
                "present_classes": [],
                "distinct_decided_fixtures": 0,
                "model_decided": 0, "minimum_three_met": False,
                "degraded": 0, "uncovered_names": [],
                "gap_class": "no_present_classes",
                "ruling_coverable": False,
                "non_audit_present_class_proof_met": False}},
        "final_picks": [{"event_id": "sr:match:1"}]})
    log_text = "Ran 10 tests in 1s\nOK (skipped=33)\n"
    log_path = os.path.join(run, "main_suite.log")
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(log_text)
    os.utime(log_path, (now.timestamp(), now.timestamp()))
    provenance = suite_gate.suite_provenance(FILES)
    _write(run, "suite_result.json", {
        "generation_id": GEN, "status": "PASS", "exit_code": 0,
        "board_content_fingerprint": fingerprint,
        "suite_dir": FILES,
        "repo_head": provenance["repo_head"],
        "manifest_digest": provenance["manifest_digest"],
        "suite_log_sha256": hashlib.sha256(
            log_text.encode()).hexdigest(),
        "log": "main_suite.log", "run_date": today,
        "result_line": "OK (skipped=33)",
        "ran_line": "Ran 10 tests in 1s",
        "log_completed_at_utc": now.isoformat(),
        "recorded_at_utc": now.isoformat()})
    return provenance["repo_head"]


class TestExpectedHeadRule(unittest.TestCase):
    # Lane702 c4: authoritative composition needs the
    # executing head. The sentinel stays None in the
    # signature; omission, None and empty all refuse by name
    # in authoritative mode, diagnostic mode is unchanged,
    # and no required Python signature is claimed here.

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)
        _passing_records(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def assess(self, **kw):
        kw.setdefault("expected_head", HEAD)
        kw.setdefault("now", NOW)
        return comp.assess_release_composition(self.run, **kw)

    def test_composition_authoritative_missing_head_refuses(self):
        for label, kw in (("omitted", {}),
                          ("none", {"expected_head": None}),
                          ("empty", {"expected_head": ""})):
            with self.subTest(shape=label):
                result = comp.assess_release_composition(
                    self.run, now=NOW, **kw)
                self.assertFalse(result["booking_allowed"])
                self.assertIn("missing executing head",
                              "\n".join(result["failures"]))

    def test_composition_wrong_head_names_both(self):
        result = self.assess(expected_head=WRONG_HEAD)
        self.assertFalse(result["booking_allowed"])
        text = "\n".join(result["failures"])
        self.assertIn(HEAD[:12], text)
        self.assertIn(WRONG_HEAD[:12], text)
        self.assertIn("executing head", text)

    def test_composition_matching_head_passes_suite_arm(self):
        result = self.assess(expected_head=HEAD)
        self.assertTrue(result["booking_allowed"],
                        result["failures"])
        self.assertEqual(result["expected_head"], HEAD)
        self.assertEqual(result["suite_head"], HEAD)

    def test_composition_diagnostic_unchanged(self):
        result = comp.assess_release_composition(
            self.run, now=NOW, diagnostic=True)
        self.assertFalse(result["booking_allowed"])
        text = "\n".join(result["failures"])
        self.assertIn("diagnostic assessment only", text)
        self.assertNotIn("missing executing head", text)

    def test_refuse_if_withheld_requires_expected_head(self):
        import book_slips_api
        with self.assertRaises(TypeError):
            book_slips_api.refuse_if_withheld(self.run, now=NOW)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                book_slips_api.refuse_if_withheld(
                    self.run, expected_head=None, now=NOW)
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("missing executing head", buf.getvalue())

    def test_expected_head_source_shape(self):
        # Shape only; the behaviour probes carry the proof.
        def source(name):
            with open(os.path.join(FILES, name),
                      encoding="utf-8") as fh:
                return fh.read()
        composition = source("release_gate_composition.py")
        self.assertIn("expected_head=None", composition)
        pipeline = source("book_slips_api.py")
        self.assertIn(
            "def refuse_if_withheld(run_dir, expected_head, "
            "now=None):", pipeline)
        self.assertIn("expected_head=expected_head", pipeline)
        for name in ("book_early_slips.py",
                     "book_feeling_lucky.py",
                     "book_main_slips.py", "book_slips_api.py"):
            text = source(name)
            with self.subTest(booker=name):
                self.assertIn("executing_head(", text)
                self.assertIn("expected_head=", text)
                self.assertNotIn("GOAT_RELEASE_SHA", text)
                self.assertNotIn("--expected-head", text)


class TestFourBookersWrongHead(unittest.TestCase):
    """Lane702 c4 probes 6 and 7: green suite record on the
    real head passes the shared suite gate, then composition
    refuses a wrong executing head, and a stale release record
    helper None prints its reason before the composition
    missing-head failure. Counting fakes stay at zero and the
    run inventory is unchanged apart from named lock files.
    The helper is bound in each booker namespace; the shared
    suite gate is never stubbed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.fake_calls = []

    def _fake_create(self, *args, **kwargs):
        self.fake_calls.append(args)
        return {"code": "FAKECODE", "loadUrl": "https://x.invalid"}, None

    def _inventory(self, folder):
        snap = {}
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    snap[name] = hashlib.sha256(fh.read()).hexdigest()
        return snap

    def _run_booker(self, booker, helper):
        run = os.path.join(self.tmp.name, booker, self.today)
        os.makedirs(run)
        head_a = _live_passing_records(
            run, early=(booker == "early"))
        if booker == "feeling":
            _write(run, "feeling_lucky.json",
                   {"generation_id": GEN, "date": self.today,
                    "legs": []})
        before = self._inventory(run)
        self.fake_calls = []
        saved = []
        old_argv = sys.argv

        def patch(module, name, value):
            saved.append((module, name, getattr(module, name, None),
                          hasattr(module, name)))
            setattr(module, name, value)

        buf = io.StringIO()
        code = None
        try:
            if booker == "early":
                import book_early_slips as mod
                patch(mod, "RUN", run)
                patch(mod, "JOURNAL", os.path.join(
                    run, "early_booking_journal.json"))
                patch(mod, "DATE", self.today)
                patch(mod, "executing_head", helper)
                patch(mod, "post_share", self._fake_create)
                patch(mod, "bind_live",
                      lambda leg, cache: (self.fake_calls.append(leg),
                                          (None, "fake"))[1])
                sys.argv = ["book_early_slips.py", "--book"]
            elif booker == "feeling":
                import book_feeling_lucky as mod
                patch(mod, "executing_head", helper)
                patch(mod.bms, "create_code", self._fake_create)
                sys.argv = ["book_feeling_lucky.py",
                            "--run-dir", run]
            elif booker == "main":
                import book_main_slips as mod
                patch(mod, "executing_head", helper)
                patch(mod, "create_code", self._fake_create)
                patch(mod, "bind_live",
                      lambda leg, cache: (self.fake_calls.append(leg),
                                          (None, "fake"))[1])
                sys.argv = ["book_main_slips.py", "--book",
                            "--fallback", "--run-dir", run,
                            "--out-dir",
                            os.path.join(self.tmp.name, "main-out")]
            else:
                import book_slips_api as mod
                patch(mod, "executing_head", helper)
                patch(mod, "create_code", self._fake_create)
                def _fake_listing():
                    self.fake_calls.append("listing")
                    raise RuntimeError("fake listing refusal")
                patch(mod, "fetch_listing", _fake_listing)
                sys.argv = ["book_slips_api.py", "--run-dir", run,
                            "--out-dir",
                            os.path.join(self.tmp.name,
                                         "pipeline-out"),
                            "--book"]
            with contextlib.redirect_stdout(buf):
                try:
                    code = mod.main()
                except SystemExit as exc:
                    code = exc.code
        finally:
            sys.argv = old_argv
            for module, name, value, existed in reversed(saved):
                if existed:
                    setattr(module, name, value)
                elif hasattr(module, name):
                    delattr(module, name)
        after = self._inventory(run)
        for name in list(after):
            if name.endswith(".lock") and name not in before:
                del after[name]
        return head_a, code, buf.getvalue(), before, after

    def test_four_bookers_wrong_head_refuse(self):
        helper = lambda *a, **k: (  # noqa: E731
            WRONG_HEAD,
            "executing head %s from release record "
            "release_sha.json; manifest digest matches"
            % WRONG_HEAD[:12])
        for booker in ("early", "feeling", "main", "pipeline"):
            with self.subTest(booker=booker):
                head_a, code, out, before, after = \
                    self._run_booker(booker, helper)
                self.assertEqual(code, 2, out)
                self.assertEqual(self.fake_calls, [])
                self.assertEqual(after, before)
                self.assertIn("suite gate: PASS", out)
                self.assertNotIn("suite gate: STOP", out)
                self.assertIn(head_a[:12], out)
                self.assertIn(WRONG_HEAD[:12], out)
                self.assertIn("release gate composition", out)

    def test_stale_release_record_refuses_before_binding(self):
        reason = ("executing head refused: release record "
                  "manifest digest mismatch, recorded "
                  "aaaaaaaaaaaa != recomputed bbbbbbbbbbbb; "
                  "the executing files drifted from the "
                  "recorded release, so its sha is not accepted")
        helper = lambda *a, **k: (None, reason)  # noqa: E731
        for booker in ("early", "feeling", "main", "pipeline"):
            with self.subTest(booker=booker):
                _head, code, out, before, after = \
                    self._run_booker(booker, helper)
                self.assertEqual(code, 2, out)
                self.assertEqual(self.fake_calls, [])
                self.assertEqual(after, before)
                self.assertIn("suite gate: PASS", out)
                self.assertNotIn("suite gate: STOP", out)
                self.assertLess(out.index("digest mismatch"),
                                out.index("missing executing head"))



if __name__ == "__main__":
    unittest.main()
