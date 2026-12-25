"""Tests for emit_withheld.py + the WITHHELD-policy generator changes
(Peter's decision, 1 Dec 2026 ~18:03 WAT: the page IS sent on a failed
gate, states a fix is underway, and a machine-readable event is written
for the watcher)."""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import emit_withheld  # noqa: E402
from withheld_page import (  # noqa: E402
    build_withheld_html, gate_failure_items)


def _checklist(items):
    # Slice 7: checklist must fingerprint the board it describes.
    fp = {k: {"file": k + ".json",
              "sha256": hashlib.sha256(b.encode()).hexdigest()}
          for k, b in (("verdicts", "[]"), ("slips", "{}"))}
    return {"run_dir": "2026-12-02", "version": "2",
            "validator_exit": 0,
            "board_fingerprint": fp,
            "summary": {"PASS": 1, "FAIL": 1, "WARN": 0, "N/A": 0,
                        "PENDING": 1},
            "items": items}


def _item(iid, status, blocking=True, evidence="some evidence"):
    return {"id": iid, "stage": "B", "title": "Title " + iid,
            "rule": "Plan §6", "blocking": blocking, "status": status,
            "evidence": evidence}


class TestGateFailureItems(unittest.TestCase):
    def test_blocking_fail_and_pending_included(self):
        items = [_item("an-dnb", "FAIL"), _item("slip-validate", "PENDING"),
                 _item("an-previews", "FAIL", blocking=False),
                 _item("acq-count", "PASS"),
                 _item("rep-deliver", "PENDING")]
        got = [it["id"] for it in gate_failure_items(items)]
        # rep-deliver is PENDING by design at checklist time and exempt
        # from the --final PENDING check, so it never withholds.
        # an-previews is cosmetic in the written classification.
        self.assertEqual(got, ["an-dnb", "slip-validate"])

    def test_empty_when_nothing_blocking_failed(self):
        items = [_item("an-previews", "FAIL", blocking=False),
                 _item("acq-count", "PASS")]
        self.assertEqual(gate_failure_items(items), [])


class TestWithheldPageFixNote(unittest.TestCase):
    def test_fix_note_rendered_when_failing(self):
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[_item("an-dnb", "FAIL")])
        self.assertIn("A fix is underway", page)
        # L3 (build review, 1 Dec 2026): the old "20 minutes after the
        # delivery time" was wrong -- the morning watcher runs 06:25
        # (25 min after 06:00) and the evening watcher 22:45 (45 min
        # after the 22:00 early pass).
        self.assertIn("next watcher window runs at 06:25", page)
        self.assertIn("an-dnb", page)
        self.assertIn("Delivery policy", page)
        self.assertIn("1 Dec 2026", page)

    def test_custom_fix_note_used(self):
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[_item("an-dnb", "FAIL")],
            fix_note="Custom ETA: fixed board by 07:00 WAT.")
        # Test-change-reason (lane 140): the recorded fix
        # note prints estimated arrival time and Nigerian
        # time in full words, at the same strength.
        self.assertIn(
            "Custom Estimated arrival time: fixed board by "
            "07:00 Nigerian time.",
            page)

    def test_no_fix_note_when_nothing_withheld(self):
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[])
        self.assertNotIn("A fix is underway", page)
        self.assertIn("Nothing withheld", page)


class TestEmitWithheld(unittest.TestCase):
    def _main(self, d, *extra):
        # Never the default ledger: writing it pollutes the live
        # ledger locally and breaks the live-ledger copy test in CI
        # shard order (16 Dec 2026 early withheld fix).
        return emit_withheld.main(
            [d, "--run-date", "2026-12-02", "--ledger",
             os.path.join(d, "ledger.json"), *extra])

    def _run_dir(self, items):
        d = tempfile.mkdtemp(prefix="emit_withheld_")
        for name, body in (("verdicts.json", "[]"),
                           ("slips.json", "{}")):
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(items), f)
        return d

    def test_no_gate_failure_exits_2_and_writes_nothing(self):
        d = self._run_dir([_item("acq-count", "PASS"),
                           _item("slip-validate", "WARN")])
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        self.assertEqual(self._main(d), 2)
        self.assertFalse(os.path.exists(
            os.path.join(d, "withheld_2026-12-02.json")))
        self.assertFalse(os.path.exists(os.path.join(d, "withheld.html")))

    def test_gate_failure_writes_event_and_page(self):
        d = self._run_dir([_item("an-dnb", "FAIL"),
                           _item("slip-validate", "PENDING"),
                           _item("an-previews", "FAIL", blocking=False)])
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        self.assertEqual(self._main(d), 0)
        ev = json.load(open(os.path.join(d, "withheld_2026-12-02.json")))
        self.assertEqual(ev["status"], "withheld")
        self.assertEqual(ev["run_date"], "2026-12-02")
        self.assertEqual([c["id"] for c in ev["failing_checks"]],
                         ["an-dnb", "slip-validate"])
        self.assertFalse(ev["fixed"])
        self.assertEqual(ev["fix_attempts"], [])
        page = open(os.path.join(d, "withheld.html")).read()
        self.assertIn("an-dnb", page)
        self.assertIn("slip-validate", page)
        self.assertNotIn("an-previews", page)
        self.assertIn("A fix is underway", page)

    def test_reemit_preserves_fix_attempts(self):
        d = self._run_dir([_item("an-dnb", "FAIL")])
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        self.assertEqual(self._main(d), 0)
        self.assertEqual(self._main(d, "--record-attempt",
             "fixed the DNB fields"), 0)
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        # Test-change-reason (23 Dec 2026): re-emitting the exact
        # same failure fails closed with exit 4 (already emitted,
        # do not send again) instead of exit 0 inviting a
        # duplicate send; the recorded attempts still stand.
        self.assertEqual(self._main(d), 4)
        ev = json.load(open(os.path.join(d, "withheld_2026-12-02.json")))
        self.assertEqual(len(ev["fix_attempts"]), 1)
        self.assertIn("fixed the DNB fields", ev["fix_attempts"][0]["note"])

    def test_resolve_marks_fixed(self):
        d = self._run_dir([_item("an-dnb", "FAIL")])
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        self.assertEqual(self._main(d), 0)
        # 20 Dec 2026: resolve is proof-gated. The corrected board
        # carries a passing fingerprinted checklist before resolve.
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist([_item("an-dnb", "PASS")]), f)
        self.assertEqual(self._main(d, "--resolve",
             "--superseded-by", "corrected board 06:40"), 0)
        ev = json.load(open(os.path.join(d, "withheld_2026-12-02.json")))
        self.assertEqual(ev["status"], "fixed")
        self.assertTrue(ev["fixed"])
        self.assertEqual(ev["superseded_by"], "corrected board 06:40")
        self.assertIsNotNone(ev["fixed_at_utc"])

    def test_resolve_without_event_exits_1(self):
        d = self._run_dir([_item("a", "PASS")])
        self.assertEqual(self._main(d, "--resolve"), 1)

    def test_missing_checklist_exits_1(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_no_checklist_")
        self.assertEqual(self._main(d), 1)

    def test_corrupt_checklist_exits_1(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_corrupt_")
        with open(os.path.join(d, "checklist.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(self._main(d), 1)


class TestWithheldCodeFree(unittest.TestCase):
    """Correction C2 (1 Dec 2026): the WITHHELD page must be provably
    code-free — ORACLE's retired page leaked 12 unchecked booking codes
    on 2026-11-22. Every dynamic field is stripped of code-like tokens
    and the finished page is asserted code-free before it is returned."""

    def test_code_in_evidence_is_stripped(self):
        item = _item("an-dnb", "FAIL",
                     evidence="FCSB DNB was recorded against code QV2EF0")
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[item])
        self.assertNotIn("QV2EF0", page)
        self.assertIn("[code removed]", page)
        self.assertIn("FCSB DNB was recorded against code", page)

    def test_code_in_title_and_fix_note_is_stripped(self):
        item = _item("an-dnb", "FAIL", evidence="ok")
        item["title"] = "Slip HQS04D failed the gate"
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[item],
            fix_note="Re-booked under HQS04D after the fix.")
        self.assertNotIn("HQS04D", page)
        self.assertIn("[code removed]", page)

    def test_normal_page_passes_the_assert(self):
        item = _item("an-dnb", "FAIL")
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[item])
        self.assertIn("Board withheld", page)
        # The page's own fixed prose carries no MIXED 6-char token
        # ("ORACLE" is letters-only, timestamp microseconds digits-only),
        # so the internal assert never fires on a clean page.
        from withheld_page import assert_code_free
        assert_code_free(page)

    def test_assert_code_free_raises_on_a_code(self):
        from withheld_page import assert_code_free
        with self.assertRaises(ValueError):
            assert_code_free("slip code QV2EF0 is on this page")


def _stamp_run_date(path):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if not os.path.exists(path):
        return
    ts = datetime(2026, 12, 18, 12, 0,
                  tzinfo=ZoneInfo("Africa/Lagos")).timestamp()
    os.utime(path, (ts, ts))


class TestEmitWithheldPreflightOnly(unittest.TestCase):
    """18 Dec 2026 early pass: preflight refuse failed before any
    checklist existed, so emit_withheld exited 1 and the WITHHELD
    page could not be produced. A preflight log naming FAIL checks
    is itself a gate failure and must emit."""

    def _main(self, d):
        return emit_withheld.main(
            [d, "--run-date", "2026-12-18", "--ledger",
             os.path.join(d, "ledger.json")])

    def test_preflight_fail_log_without_checklist_emits(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_preflight_")
        with open(os.path.join(
                d, "early_preflight_2026-12-18.log"), "w") as f:
            f.write(
                "PREFLIGHT: FAIL - 2 check(s) failed\n"
                "[FAIL] (b) live/repo drift (manifest set)\n"
                "    - drifted: run_checklist.py differs\n"
                "[PASS] (d) gate-module imports\n"
                "    - imports fine\n"
                "[FAIL] (h) immutable-release SHA gate\n"
                "    - immutable-release drift: live digest differs\n")
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        self.assertEqual(self._main(d), 0)
        ev = json.load(open(os.path.join(d, "withheld_2026-12-18.json")))
        self.assertEqual(ev["status"], "withheld")
        self.assertEqual(ev["verdict_file"],
                         "early_preflight_2026-12-18.log")
        self.assertEqual([c["id"] for c in ev["failing_checks"]],
                         ["preflight-b", "preflight-h"])
        page = open(os.path.join(d, "withheld.html")).read()
        self.assertIn("live/repo drift", page)
        self.assertIn("immutable-release SHA gate", page)
        self.assertIn("run_checklist.py differs", page)
        self.assertNotIn("gate-module imports", page)

    def test_stale_preflight_log_never_emits_withheld(self):
        # 18 Dec 2026: a withheld record was generated from a
        # preflight log written the previous evening, after the
        # drifts it named were already fixed. Stale evidence must
        # never create a current withheld event.
        d = tempfile.mkdtemp(prefix="emit_withheld_stale_")
        log = os.path.join(d, "preflight.log")
        with open(log, "w") as f:
            f.write("[FAIL] (b) live/repo drift (manifest set)\n"
                    "PREFLIGHT: FAIL - 1 check(s) failed\n")
        from datetime import datetime
        from zoneinfo import ZoneInfo
        old = datetime(2026, 12, 17, 22, 6,
                       tzinfo=ZoneInfo("Africa/Lagos")).timestamp()
        os.utime(log, (old, old))
        self.assertEqual(self._main(d), 1)
        self.assertFalse(os.path.exists(
            os.path.join(d, "withheld_2026-12-18.json")))

    def test_night_before_dated_early_log_emits(self):
        # 18 Dec 2026 22:00 WAT early pass for run date 2026-12-19:
        # the dated log is written the evening before the run date.
        # The stale guard must accept it, or no WITHHELD page can be
        # emitted for a night-before preflight stop.
        d = tempfile.mkdtemp(prefix="emit_withheld_night_before_")
        log = os.path.join(d, "early_preflight_2026-12-19.log")
        with open(log, "w") as f:
            f.write("[FAIL] (b) live/repo drift (manifest set)\n"
                    "    - drifted: goat_merge.py differs\n"
                    "PREFLIGHT: FAIL - 1 check(s) failed\n")
        from datetime import datetime
        from zoneinfo import ZoneInfo
        evening = datetime(2026, 12, 18, 22, 0,
                           tzinfo=ZoneInfo("Africa/Lagos")).timestamp()
        os.utime(log, (evening, evening))
        rc = emit_withheld.main(
            [d, "--run-date", "2026-12-19", "--ledger",
             os.path.join(d, "ledger.json")])
        self.assertEqual(rc, 0)
        ev = json.load(open(os.path.join(d, "withheld_2026-12-19.json")))
        self.assertEqual(ev["status"], "withheld")
        self.assertEqual(ev["verdict_file"],
                         "early_preflight_2026-12-19.log")

    def test_dated_log_older_than_night_before_never_emits(self):
        # A dated log written two evenings before the run date is
        # genuinely stale, even though its name carries the run date.
        d = tempfile.mkdtemp(prefix="emit_withheld_too_old_")
        log = os.path.join(d, "early_preflight_2026-12-19.log")
        with open(log, "w") as f:
            f.write("[FAIL] (b) live/repo drift (manifest set)\n"
                    "PREFLIGHT: FAIL - 1 check(s) failed\n")
        from datetime import datetime
        from zoneinfo import ZoneInfo
        old = datetime(2026, 12, 17, 22, 0,
                       tzinfo=ZoneInfo("Africa/Lagos")).timestamp()
        os.utime(log, (old, old))
        rc = emit_withheld.main(
            [d, "--run-date", "2026-12-19", "--ledger",
             os.path.join(d, "ledger.json")])
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(
            os.path.join(d, "withheld_2026-12-19.json")))

    def test_preflight_pass_log_without_checklist_exits_2(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_preflight_pass_")
        with open(os.path.join(
                d, "early_preflight_2026-12-18.log"), "w") as f:
            f.write("[PASS] (b) live/repo drift (manifest set)\n"
                    "PREFLIGHT: PASS (10 checks)\n")
        _stamp_run_date(os.path.join(
            d, "early_preflight_2026-12-18.log"))
        self.assertEqual(self._main(d), 2)
        self.assertFalse(os.path.exists(
            os.path.join(d, "withheld_2026-12-18.json")))


if __name__ == "__main__":
    unittest.main()


class TestEmitWithheldVerifierRecord(unittest.TestCase):
    """23 Dec 2026 early pass for 24 Dec: the verifier withheld
    (HARD_INTEGRITY_SYSTEMIC) before any checklist existed and emit
    errored with no page; a second self-check then passed labelled
    with both early slips honestly empty (0 eligible,
    no_goal_verifier), yet emit withheld on downstream booking
    PENDINGs. Withheld and honest no-code are different outcomes."""

    DATE = "2026-12-24"

    def _main(self, d):
        return emit_withheld.main(
            [d, "--run-date", self.DATE, "--ledger",
             os.path.join(d, "ledger.json")])

    def _write(self, d, name, obj):
        with open(os.path.join(d, name), "w") as f:
            json.dump(obj, f)

    def _verifier(self, verdict, hard, ts, reason=""):
        return {"verdict": verdict, "date": self.DATE,
                "hard_failures": hard, "failing_checks": hard,
                "reason": reason, "timestamp": ts,
                "would_block": bool(hard)}

    def _empty_slips(self, d):
        self._write(d, "early_slips.json", {"date": self.DATE, "slips": [
            {"name": "Overnight", "legs": [], "qualified": 0,
             "empty_reason": "0 qualified, 0 legs shipped: "
                             "ineligible: no_goal_verifier x2"},
            {"name": "NONSENIOR", "legs": [], "qualified": 0,
             "empty_reason": "0 qualified, 0 legs shipped: "
                             "ineligible: no_goal_verifier x2"}]})

    def test_missing_checklist_verifier_withheld_emits_and_dedupes(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_verifier_")
        import delivery_ledger as dl
        dl.init_ledger(os.path.join(d, "ledger.json"))
        self._write(d, "early_engine_selfcheck_result_%s.json" % self.DATE,
                    self._verifier(
                        "WITHHELD", ["HARD_INTEGRITY_SYSTEMIC"],
                        "2026-12-23T21:19:15+00:00",
                        "engine self-check: systemic failure "
                        "(sr:match:78100636 D8)"))
        self.assertEqual(self._main(d), 0)
        ev = json.load(open(os.path.join(
            d, "withheld_%s.json" % self.DATE)))
        self.assertEqual(ev["verdict_file"],
                         "early_engine_selfcheck_result_%s.json"
                         % self.DATE)
        self.assertEqual([c["id"] for c in ev["failing_checks"]],
                         ["HARD_INTEGRITY_SYSTEMIC"])
        self.assertNotIn("78100636", json.dumps(ev))
        page = open(os.path.join(d, "withheld.html")).read()
        # Test-change-reason (lane 114): the classification
        # label prints as separate full words on the page.
        self.assertIn("HARD INTEGRITY SYSTEMIC", page)
        # Duplicate guard fails closed: a second emit of the same
        # failure is already recorded, so the sender must not
        # send the page again and no second ledger notice appears.
        self.assertEqual(self._main(d), 4)
        ledger = json.load(open(os.path.join(d, "ledger.json")))
        self.assertEqual(len(ledger.get("notices", [])), 1)

    def _promoted(self, d, early=True):
        prefix = "early_" if early else ""
        self._write(d, prefix + "verdicts.json",
                    {"date": self.DATE, "verdicts": [],
                     "arbiter_promoted": True})
        self._write(d, prefix + "arbiter_record.json",
                    {"summary": {"producer_faults": 0},
                     "booking_allowed": True})

    def _suite_log(self, d, verdict_line, name="early_suite.log"):
        with open(os.path.join(d, name), "w") as f:
            f.write("Ran 7899 tests in 834.758s\n%s\n" % verdict_line)

    def _clean_empty_board(self, d, early=True):
        prefix = "early_" if early else ""
        self._write(
            d, prefix + "engine_selfcheck_result_%s.json" % self.DATE,
            self._verifier("PASS_LABELLED", [],
                           "2026-12-23T21:19:37+00:00"))
        if early:
            self._empty_slips(d)
        else:
            self._write(d, "slips.json", {"date": self.DATE, "slips": [
                {"name": "Steady 5", "legs": [],
                 "empty_reason": "0 qualified, 0 legs shipped"}]})

    def _event_ids(self, d):
        ev = json.load(open(os.path.join(
            d, "withheld_%s.json" % self.DATE)))
        return ev, [c["id"] for c in ev["failing_checks"]]

    def test_newer_clean_selfcheck_empty_slips_is_no_code(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_no_code_")
        # Stale unprefixed withheld record from the first pass...
        self._write(d, "verifier_result_%s.json" % self.DATE,
                    self._verifier("WITHHELD",
                                   ["HARD_INTEGRITY_SYSTEMIC"],
                                   "2026-12-23T21:19:15+00:00"))
        # ...superseded by the clean second self-check.
        self._write(d, "early_engine_selfcheck_result_%s.json" % self.DATE,
                    self._verifier("PASS_LABELLED", [],
                                   "2026-12-23T21:19:37+00:00"))
        self._empty_slips(d)
        self._promoted(d)
        self._suite_log(d, "OK (skipped=35)")
        self.assertEqual(self._main(d), 2)
        self.assertFalse(os.path.exists(
            os.path.join(d, "withheld_%s.json" % self.DATE)))
        self.assertFalse(os.path.exists(os.path.join(d, "withheld.html")))

    def test_checklist_booking_pending_only_empty_slips_is_no_code(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_booking_pending_")
        for name, body in (("verdicts.json", "[]"), ("slips.json", "{}")):
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        items = [_item(iid, "PENDING", evidence="no booking file yet")
                 for iid in ("slip-merge", "book-live", "book-buffer",
                             "book-verify", "postbook-quality")]
        items.append(_item("acq-count", "PASS"))
        checklist = _checklist(items)
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(checklist, f)
        self._write(d, "early_engine_selfcheck_result_%s.json" % self.DATE,
                    self._verifier("PASS_LABELLED", [],
                                   "2026-12-23T21:19:37+00:00"))
        self._empty_slips(d)
        self._promoted(d)
        self._suite_log(d, "OK (skipped=35)")
        self.assertEqual(self._main(d), 2)
        self.assertFalse(os.path.exists(
            os.path.join(d, "withheld_%s.json" % self.DATE)))
        self.assertFalse(os.path.exists(os.path.join(d, "withheld.html")))

    def test_red_suite_log_withholds_clean_empty_board(self):
        # 24 Dec 2026 early pass shape: clean second verifier, both
        # slips honestly empty, checklist holding only downstream
        # booking PENDINGs, but the suite log written that night is
        # red. A stale green suite_result.json copied into the run
        # folder earlier must not mask the newer red log, and the
        # booking PENDINGs must not be named as the cause.
        d = tempfile.mkdtemp(prefix="emit_withheld_suite_red_")
        for name, body in (("verdicts.json", "[]"), ("slips.json", "{}")):
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        items = [_item(iid, "PENDING", evidence="no booking file yet")
                 for iid in ("slip-merge", "book-live", "book-buffer",
                             "book-verify", "postbook-quality")]
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(items), f)
        self._clean_empty_board(d)
        self._promoted(d)
        self._write(d, "suite_result.json",
                    {"status": "PASS", "exit_code": 0,
                     "result_line": "OK (skipped=34)",
                     "recorded_at_utc": "2026-12-23T12:22:13+00:00"})
        self._suite_log(
            d, "FAILED (failures=27, errors=73, skipped=35)")
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["suite-red"])
        page = open(os.path.join(d, "withheld.html")).read()
        self.assertIn("27", page)
        self.assertIn("73", page)
        for booking_id in ("slip-merge", "book-live", "book-buffer",
                           "book-verify", "postbook-quality"):
            self.assertNotIn(booking_id, page)

    def test_missing_arbiter_promotion_withholds_clean_empty_board(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_no_arbiter_")
        self._clean_empty_board(d)
        # Canonical early board exists but was never promoted, and
        # no Arbiter record or sidecar artefact is present.
        self._write(d, "early_verdicts.json",
                    {"date": self.DATE, "verdicts": []})
        self._suite_log(d, "OK (skipped=35)")
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["arbiter-promotion-missing"])
        page = open(os.path.join(d, "withheld.html")).read()
        self.assertIn("Arbiter", page)

    def test_suite_red_and_arbiter_absent_supersede_stale_page(self):
        # The stale page already sent named only booking PENDINGs.
        # The true causes are the red suite and the missing Arbiter
        # promotion, so a fresh page naming both supersedes it; a
        # repeat emit of that same failure then exits 4.
        d = tempfile.mkdtemp(prefix="emit_withheld_both_blockers_")
        self._clean_empty_board(d)
        self._write(d, "early_verdicts.json",
                    {"date": self.DATE, "verdicts": []})
        self._suite_log(
            d, "FAILED (failures=27, errors=73, skipped=35)")
        self._write(d, "withheld_%s.json" % self.DATE, {
            "status": "withheld", "fixed": False, "fix_attempts": [],
            "failing_checks": [{"id": "book-live"}]})
        with open(os.path.join(d, "withheld.html"), "w") as f:
            f.write("<html>stale page naming book-live</html>")
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["suite-red", "arbiter-promotion-missing"])
        page = open(os.path.join(d, "withheld.html")).read()
        self.assertIn("suite-red", page)
        self.assertIn("arbiter-promotion-missing", page)
        self.assertNotIn("book-live", page)
        self.assertEqual(self._main(d), 4)

    def test_main_pass_promotion_gate(self):
        # Main pass: unpromoted verdicts.json withholds even with a
        # green suite; promoted verdicts plus its record is no-code.
        d = tempfile.mkdtemp(prefix="emit_withheld_main_arbiter_")
        self._clean_empty_board(d, early=False)
        self._write(d, "verdicts.json",
                    {"date": self.DATE, "verdicts": []})
        self._suite_log(d, "OK (skipped=35)", name="suite.log")
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["arbiter-promotion-missing"])

        d = tempfile.mkdtemp(prefix="emit_withheld_main_no_code_")
        self._clean_empty_board(d, early=False)
        self._promoted(d, early=False)
        self._suite_log(d, "OK (skipped=35)", name="suite.log")
        self.assertEqual(self._main(d), 2)
        self.assertFalse(os.path.exists(os.path.join(d, "withheld.html")))

    def test_corrupt_suite_record_fails_closed(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_suite_corrupt_")
        self._clean_empty_board(d)
        self._promoted(d)
        with open(os.path.join(d, "suite_result.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["suite-result-unknown"])

    def test_promotion_claim_without_record_fails_closed(self):
        # The board claims Arbiter promotion but the record that
        # proves it is missing, then corrupt: unknown fails closed.
        for record_body in (None, "{not json"):
            d = tempfile.mkdtemp(prefix="emit_withheld_claim_")
            self._clean_empty_board(d)
            self._write(d, "early_verdicts.json",
                        {"date": self.DATE, "verdicts": [],
                         "arbiter_promoted": True})
            if record_body is not None:
                with open(os.path.join(
                        d, "early_arbiter_record.json"), "w") as f:
                    f.write(record_body)
            self._suite_log(d, "OK (skipped=35)")
            self.assertEqual(self._main(d), 0)
            _ev, ids = self._event_ids(d)
            self.assertEqual(ids, ["arbiter-promotion-unproven"])

    def test_explicit_hard_blocker_record_withholds(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_blocker_record_")
        self._clean_empty_board(d)
        self._promoted(d)
        self._suite_log(d, "OK (skipped=35)")
        self._write(d, "hard_blockers.json", {"blockers": [
            {"id": "operator-hold", "title": "Operator hold",
             "evidence": "hold placed for this run"}]})
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["operator-hold"])

        d = tempfile.mkdtemp(prefix="emit_withheld_blocker_corrupt_")
        self._clean_empty_board(d)
        self._promoted(d)
        self._suite_log(d, "OK (skipped=35)")
        with open(os.path.join(d, "hard_blockers.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(self._main(d), 0)
        _ev, ids = self._event_ids(d)
        self.assertEqual(ids, ["hard-blocker-record-unreadable"])

    def test_booking_pending_plus_real_fail_still_withholds(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_real_fail_")
        for name, body in (("verdicts.json", "[]"), ("slips.json", "{}")):
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        items = [_item("book-live", "PENDING",
                       evidence="no booking file yet"),
                 _item("an-dnb", "FAIL")]
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(items), f)
        self._write(d, "early_engine_selfcheck_result_%s.json" % self.DATE,
                    self._verifier("PASS_LABELLED", [],
                                   "2026-12-23T21:19:37+00:00"))
        self._empty_slips(d)
        self.assertEqual(self._main(d), 0)
        ev = json.load(open(os.path.join(
            d, "withheld_%s.json" % self.DATE)))
        ids = [c["id"] for c in ev["failing_checks"]]
        self.assertIn("an-dnb", ids)
        # A downstream booking PENDING is never named as a cause
        # when a real failure already explains the withheld board.
        self.assertNotIn("book-live", ids)

    def test_clean_verifier_with_legs_missing_checklist_errors(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_legs_")
        self._write(d, "early_engine_selfcheck_result_%s.json" % self.DATE,
                    self._verifier("PASS", [],
                                   "2026-12-23T21:19:37+00:00"))
        self._write(d, "early_slips.json", {"slips": [
            {"name": "Overnight", "legs": [{"eventId": "x"}]}]})
        self.assertEqual(self._main(d), 1)
        self.assertFalse(os.path.exists(os.path.join(d, "withheld.html")))

    def test_withheld_event_only_missing_checklist_emits(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_event_only_")
        self._write(d, "withheld_%s.json" % self.DATE, {
            "date": self.DATE, "event_type": "WITHHELD",
            "failing_checks": ["HARD_INTEGRITY_SYSTEMIC"],
            "verdict_file": "verifier_result_%s.json" % self.DATE,
            "timestamp_utc": "2026-12-23T21:19:15+00:00",
            "fixed": False, "fix_attempts": []})
        self.assertEqual(self._main(d), 0)
        page = open(os.path.join(d, "withheld.html")).read()
        self.assertIn("HARD INTEGRITY SYSTEMIC", page)

    def test_corrupt_verifier_missing_checklist_withholds(self):
        d = tempfile.mkdtemp(prefix="emit_withheld_corrupt_verifier_")
        with open(os.path.join(
                d, "early_engine_selfcheck_result_%s.json" % self.DATE),
                "w") as f:
            f.write("{not json")
        self.assertEqual(self._main(d), 0)
        ev = json.load(open(os.path.join(
            d, "withheld_%s.json" % self.DATE)))
        self.assertEqual([c["id"] for c in ev["failing_checks"]],
                         ["verifier-record-unreadable"])
