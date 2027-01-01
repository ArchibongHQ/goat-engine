#!/usr/bin/env python3
"""A1 follow-up tests (holistic plan ratification, 1 Dec 2026).

Covers the gaps found when ratifying built item A1 against plan §A1 +
C1 §8.1/§8.2:

  * WITHHELD page recorded in the delivery ledger as kind ``notice``
    (was missing entirely — no "notice" existed in any A1 module).
  * ``WITHHELD_PAGE_UNSAFE`` escalation: the code-free self-check
    failure is a typed error, writes a withheld-event of that type and
    exits 3 — it was a plain ValueError + generic exit 1 before.
  * Multi-chunk send-text: a chunk without a message_id must record
    AMBIGUOUS, never SENT (classify_outcome only looked at the FIRST
    chunk's id before).
  * A Bot API result of None (ok:true, no result object) must flow to
    AMBIGUOUS, never crash the sender.

Plus the A3 prove-it-can-go-red discipline (TestMutationRed): each
gate in this file is shown going red on a deliberately broken input —
a gate never seen going red is not a gate.

Stdlib only (unittest). No network, no Telegram sends, no live files:
every test uses a fresh temp dir. Run from the staging dir:
    python3 -m unittest test_a1_followups -v
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import delivery_ledger as dl  # noqa: E402
import emit_withheld  # noqa: E402
import send_telegram as st  # noqa: E402
from withheld_page import (  # noqa: E402
    WithheldPageUnsafeError, assert_code_free, build_withheld_html)


def _checklist(items):
    return {"run_dir": "2026-12-02", "version": "2",
            "summary": {"PASS": 1, "FAIL": 1, "WARN": 0, "N/A": 0,
                        "PENDING": 0},
            "validator_exit": 0, "items": items}


def _item(iid, status="FAIL", blocking=True, evidence="some evidence"):
    return {"id": iid, "stage": "B", "title": "Title " + iid,
            "rule": "Plan §6", "blocking": blocking, "status": status,
            "evidence": evidence}


def _run_dir_with_checklist(tmp, items):
    run_dir = os.path.join(tmp, "2026-12-02")
    os.makedirs(run_dir)
    with open(os.path.join(run_dir, "checklist.json"), "w",
              encoding="utf-8") as f:
        json.dump(_checklist(items), f)
    return run_dir


class TestLedgerNotice(unittest.TestCase):
    """Plan §A1 / C1 §8.1: the WITHHELD page is recorded in the
    delivery ledger as kind ``notice``."""

    def test_record_notice_writes_kind_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            notice = dl.record_notice(
                ledger, "2026-12-02", event="withheld_2026-12-02.json",
                note="WITHHELD page emitted for delivery")
            self.assertEqual(notice["kind"], "notice")
            self.assertEqual(notice["artifact"], dl.NOTICE_ARTIFACT)
            self.assertEqual(notice["run_date"], "2026-12-02")
            data = dl.load_ledger(ledger)
            self.assertEqual(len(data["notices"]), 1)
            self.assertEqual(data["notices"][0]["event"],
                             "withheld_2026-12-02.json")
            # A notice is not a send entry: no dedupe key is created.
            self.assertEqual(data["entries"], {})

    def test_notice_never_blocks_send_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            dl.record_notice(ledger, "2026-12-02")
            data = dl.load_ledger(ledger)
            for artifact in (dl.ARTIFACT_REPORT, dl.ARTIFACT_CODES_TEXT):
                allowed, _, _ = dl.check_before_send(
                    data, "2026-12-02", artifact, "123")
                self.assertTrue(
                    allowed,
                    "a WITHHELD notice must never block the later "
                    "corrected-board delivery of %s" % artifact)

    def test_old_ledger_without_notices_loads_fine(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            with open(ledger, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "entries": {}}, f)
            data = dl.load_ledger(ledger)
            self.assertEqual(data["notices"], [])

    def test_malformed_notices_is_corruption_not_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            with open(ledger, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "entries": {},
                           "notices": "not-a-list"}, f)
            with self.assertRaises(dl.CorruptLedgerError):
                dl.load_ledger(ledger)

    def test_notices_cli_lists_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            dl.record_notice(ledger, "2026-12-02", chat_id="123")
            code = dl.main(["--ledger", ledger, "notices"])
            self.assertEqual(code, 0)


class TestMultiChunkClassification(unittest.TestCase):
    """Plan §A1: a 2xx without message_id records AMBIGUOUS, never
    SENT — applied to EVERY chunk of a multi-chunk send, not just the
    first."""

    def test_all_chunk_ids_required_for_sent(self):
        self.assertEqual(
            dl.classify_outcome(ok=True, message_ids=[42, 43]), dl.SENT)
        self.assertEqual(
            dl.classify_outcome(ok=True, message_ids=[42, None]),
            dl.AMBIGUOUS)
        self.assertEqual(
            dl.classify_outcome(ok=True, message_ids=[None, 43]),
            dl.AMBIGUOUS)
        self.assertEqual(
            dl.classify_outcome(ok=True, message_ids=[]), dl.AMBIGUOUS)

    def test_single_id_behaviour_unchanged(self):
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=42), dl.SENT)
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=None), dl.AMBIGUOUS)
        self.assertEqual(
            dl.classify_outcome(ok=False, error_code=401),
            dl.FAILED_TERMINAL)

    def test_record_result_partial_chunk_ids_is_ambiguous(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = dl.record_intent(
                ledger, "2026-12-02", dl.ARTIFACT_CODES_TEXT, "123",
                content=dl.proof_for_text("codes"))
            status = dl.record_result(
                ledger, key, ok=True, message_id=[42, None],
                content=dl.proof_for_text("codes"))
            self.assertEqual(status, dl.AMBIGUOUS)
            entry = dl.load_ledger(ledger)["entries"][key]
            self.assertEqual(entry["status"], dl.AMBIGUOUS)
            # Unresolved: a blind re-send is refused until read-back.
            allowed, _, _ = dl.check_before_send(
                dl.load_ledger(ledger), "2026-12-02",
                dl.ARTIFACT_CODES_TEXT, "123")
            self.assertFalse(allowed)

    def test_send_text_second_chunk_without_result_is_ambiguous(self):
        """End to end through send_telegram: chunk 1 returns an id,
        chunk 2 returns no result object at all (ok:true, no result).
        The ledger must say AMBIGUOUS, and the sender must not crash.
        Exit code is 1 (E4 patch 01 / ruling 8: AMBIGUOUS agrees with
        the ledger, it does not exit 0)."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            text_path = os.path.join(tmp, "codes.txt")
            # Two lines of ~2,500 chars each: two sendMessage chunks.
            with open(text_path, "w", encoding="utf-8") as f:
                f.write("A" * 2500 + "\n" + "B" * 2500 + "\n")
            # Hard gate: board delivery needs a passing checklist
            # beside the file (validator_exit 0 recorded).
            # Test-change-reason: the send-boundary gate fails closed
            # without a board fingerprint, so bind the checklist to
            # verdicts.json and slips.json like run_checklist.py does.
            for _name, _doc in (("verdicts.json", {"verdicts": []}),
                                ("slips.json", {"slips": []})):
                with open(os.path.join(tmp, _name), "w",
                          encoding="utf-8") as f:
                    json.dump(_doc, f)
            def _sha(_name):
                with open(os.path.join(tmp, _name), "rb") as fh:
                    return hashlib.sha256(fh.read()).hexdigest()
            _fp = {"verdicts": {"file": "verdicts.json",
                                "sha256": _sha("verdicts.json")},
                   "slips": {"file": "slips.json",
                             "sha256": _sha("slips.json")}}
            with open(os.path.join(tmp, "checklist.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"validator_exit": 0, "board_fingerprint": _fp, "items": [{"id": "book-verify", "status": "PASS", "blocking": True}]}, f)
            # Lane 269: fresh manifest beside the checklist, as
            # run_checklist.py leaves a passed board.
            from manifest_fixture import write_fresh_manifest
            write_fresh_manifest(tmp)
            calls = []

            def fake(method, payload, token_override=None):
                calls.append(payload["text"][:1])
                return {"message_id": 42} if len(calls) == 1 else None

            real = st.api_post_json
            st.api_post_json = fake
            try:
                code = st.main(["send-text", "--file", text_path,
                                "--chat-id", "123", "--ledger", ledger,
                                "--run-date", "2026-12-02",
                                "--allow-picks-text"])
            finally:
                st.api_post_json = real
            self.assertEqual(code, 1)  # AMBIGUOUS (E4/ruling 8): exit agrees with the ledger
            self.assertEqual(calls, ["A", "B"])
            key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                              "123")
            entry = dl.load_ledger(ledger)["entries"][key]
            self.assertEqual(entry["status"], dl.AMBIGUOUS)
            # The id chunk 1 DID return is kept for the read-back
            # resolve; the entry's delivered message_id stays None.
            self.assertEqual(entry["message_ids"], [42])
            self.assertIsNone(entry["message_id"])

    def test_result_message_id_helper(self):
        self.assertEqual(st._result_message_id({"message_id": 7}), 7)
        self.assertIsNone(st._result_message_id(None))
        self.assertIsNone(st._result_message_id("not-a-dict"))
        # E4: a 0 id is not usable (Bot API 10.5 — scheduled/ephemeral).
        self.assertIsNone(st._result_message_id({"message_id": 0}))


class TestWithheldPageUnsafe(unittest.TestCase):
    """Plan §A1 / C1 §8.1: the self-check failure escalates as
    WITHHELD_PAGE_UNSAFE — a typed error, not a generic ValueError."""

    def test_assert_code_free_raises_typed_error(self):
        with self.assertRaises(WithheldPageUnsafeError) as ctx:
            assert_code_free("<p>code Q0HCD3 leaked</p>")
        self.assertIn("Q0HCD3", ctx.exception.tokens)

    def test_typed_error_is_still_a_value_error(self):
        # Existing handlers catching ValueError keep working.
        self.assertTrue(issubclass(WithheldPageUnsafeError, ValueError))
        with self.assertRaises(ValueError):
            assert_code_free("<p>code Q0HCD3 leaked</p>")

    def test_code_in_artifact_name_trips_the_check(self):
        # run_date / artifact are escaped but not strip_codes'd — the
        # assert is the tripwire for exactly this path.
        with self.assertRaises(WithheldPageUnsafeError):
            build_withheld_html(run_date="2026-12-02",
                                run_dir_name="2026-12-02",
                                artifact="Q0HCD3", failing=[])

    def test_clean_page_still_passes(self):
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[_item("an-rule21")])
        self.assertIn("an-rule21", page)
        self.assertNotIn("Q0HCD3", page)


class TestEmitWithheldFollowups(unittest.TestCase):
    """emit_withheld.py: verdict file on the event, ledger notice on
    every emit, WITHHELD_PAGE_UNSAFE escalation (exit 3)."""

    def test_emit_records_notice_and_verdict_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            run_dir = _run_dir_with_checklist(tmp, [_item("an-rule21")])
            code = emit_withheld.main(
                [run_dir, "--ledger", ledger, "--chat-id", "123"])
            self.assertEqual(code, 0)
            with open(os.path.join(run_dir, "withheld_2026-12-02.json"),
                      encoding="utf-8") as f:
                event = json.load(f)
            self.assertEqual(event["event_type"], "WITHHELD")
            self.assertEqual(event["verdict_file"], "checklist.json")
            self.assertEqual(event["ledger_notice"], "recorded")
            data = dl.load_ledger(ledger)
            self.assertEqual(len(data["notices"]), 1)
            self.assertEqual(data["notices"][0]["kind"], "notice")
            self.assertEqual(data["notices"][0]["event"],
                             "withheld_2026-12-02.json")
            self.assertTrue(os.path.exists(
                os.path.join(run_dir, "withheld.html")))

    def test_emit_unsafe_escalates_exit_3_and_writes_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            run_dir = _run_dir_with_checklist(tmp, [_item("an-rule21")])

            def boom(*args, **kwargs):
                raise WithheldPageUnsafeError(
                    "WITHHELD page carries code-like token(s): Q0HCD3",
                    tokens=["Q0HCD3"])

            # Test-change-reason: emit_withheld now renders from the
            # failing list it gathered through build_withheld_html,
            # so the unsafe-page fault is injected at that seam.
            real = emit_withheld.build_withheld_html
            emit_withheld.build_withheld_html = boom
            try:
                code = emit_withheld.main(
                    [run_dir, "--ledger", ledger, "--chat-id", "123"])
            finally:
                emit_withheld.build_withheld_html = real
            # Exit 3: the distinct WITHHELD_PAGE_UNSAFE code.
            self.assertEqual(code, 3)
            # The page was NOT written.
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "withheld.html")))
            # But the event WAS written, as the escalation type, so the
            # watcher still has a trigger.
            with open(os.path.join(run_dir, "withheld_2026-12-02.json"),
                      encoding="utf-8") as f:
                event = json.load(f)
            self.assertEqual(event["event_type"], "WITHHELD_PAGE_UNSAFE")
            self.assertEqual(event["unsafe_tokens"], ["Q0HCD3"])
            self.assertIsNone(event["page"])
            self.assertEqual(event["ledger_notice"], "recorded")
            data = dl.load_ledger(ledger)
            self.assertIn("WITHHELD_PAGE_UNSAFE",
                          data["notices"][0]["note"])

    def test_emit_ledger_failure_does_not_lose_the_page(self):
        # Best-effort rule: a corrupt/unwritable ledger must never lose
        # a WITHHELD page or event.
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            with open(ledger, "w", encoding="utf-8") as f:
                f.write("{not json")
            run_dir = _run_dir_with_checklist(tmp, [_item("an-rule21")])
            code = emit_withheld.main([run_dir, "--ledger", ledger])
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(
                os.path.join(run_dir, "withheld.html")))
            with open(os.path.join(run_dir, "withheld_2026-12-02.json"),
                      encoding="utf-8") as f:
                event = json.load(f)
            self.assertTrue(
                str(event["ledger_notice"]).startswith("failed:"))


class TestMutationRed(unittest.TestCase):
    """A3 prove-it-can-go-red discipline, applied to A1: each gate
    below is shown going red on a deliberately broken input. A gate
    never seen going red is not a gate."""

    def test_mutated_ledger_aborts_instead_of_looking_empty(self):
        # Flip one byte of a SENT ledger: the loader must refuse to
        # treat it as empty (an empty-looking ledger would allow a
        # double-post).
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = dl.record_intent(
                ledger, "2026-12-02", dl.ARTIFACT_REPORT, "123",
                content=dl.proof_for_text("report"))
            dl.record_result(ledger, key, ok=True, message_id=9,
                             content=dl.proof_for_text("report"))
            with open(ledger, "rb") as f:
                raw = bytearray(f.read())
            raw[raw.index(b'"version"') + 10] ^= 0x01  # corrupt a byte
            with open(ledger, "wb") as f:
                f.write(raw)
            with self.assertRaises(dl.CorruptLedgerError):
                dl.load_ledger(ledger)

    def test_mutated_sent_entry_refuses_resend(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = dl.record_intent(
                ledger, "2026-12-02", dl.ARTIFACT_REPORT, "123",
                content=dl.proof_for_text("report"))
            dl.record_result(ledger, key, ok=True, message_id=9,
                             content=dl.proof_for_text("report"))
            with self.assertRaises(dl.AlreadyDeliveredError):
                dl.record_intent(
                    ledger, "2026-12-02", dl.ARTIFACT_REPORT, "123",
                    content=dl.proof_for_text("report"))

    def test_mutated_page_input_goes_red_not_silent(self):
        # A code smuggled into an unstripped field (artifact name) must
        # trip the self-check and raise — never render silently.
        with self.assertRaises(WithheldPageUnsafeError):
            build_withheld_html(run_date="2026-12-02",
                                run_dir_name="2026-12-02",
                                artifact="Q0HCD3", failing=[])
        # A code in a stripped field (fix_note) is removed visibly
        # instead of tripping the check — the two layers complement.
        page = build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[_item("an-rule21")],
            fix_note="fix code Q0HCD3 now")
        self.assertIn("[code removed]", page)
        self.assertNotIn("Q0HCD3", page)


if __name__ == "__main__":
    unittest.main()
