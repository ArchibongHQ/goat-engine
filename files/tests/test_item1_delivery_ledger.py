#!/usr/bin/env python3
"""Unit tests for ORACLE import item 1 (delivery ledger + WITHHELD page).

Runnable standalone from the staging dir with either:
    python3 -m pytest tests/test_item1_delivery_ledger.py
    python3 -m unittest discover -s tests -v
Stdlib only (unittest). No network, no Telegram sends, no live files:
every test uses a fresh temp dir.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import delivery_ledger as dl
import withheld_page as wp

# Message B from ~/workspace/daily-runs/2026-12-01/
# telegram_codes_message_measurement.md -- the full 22-category day
# (measured 1,882 characters). Copied verbatim -- historical header
# kept as sent; rebranding it breaks the exact-length ground truth.
MESSAGE_B = """G.O.A.T. — Tuesday 1 Dec 2026
62 selections / 117 no-bets (179 fixtures)

Strongest 5
1. Notts County v AFC Wimbledon — Away Team Total Corners Over 3.5 @1.69 (conf 61%)
2. Bayern Munich v Hertha — Handicap Away (+2.5) @1.39 (conf 73%)
3. Plymouth Argyle v Bromley FC — Away Team Total Corners Over 3.5 @1.72 (conf 69%)
4. Finland v Italy — Home O/U Over 0.5 @1.49 (conf 76%)
5. AL Shamal Future v Umm-Salal SC — Handicap Home (+2.5) @1.51 (conf 75%)

Slip codes — Bookie Nigeria (load via share code)
Strongest 5 — P7ZY29 — 5 legs @8.09
Top 3 treble — PFYDNH — 3 legs @3.57
3 odds slip — QWWSCJ — 3 legs @3.20
Top 10 singles — 10 separate codes: P7ZY1M, N7QUKC, KW6BXG, XAR9P9, XBC579, UTPDDX, Y2F4MK, K2N64C, TV8SJJ, V3P75D
Best value 5 — X8A4BC — 5 legs @20.75
Defensible 10 — N5WG7D — 10 legs @80.86
Value acca, max 10 — JU2XR4 — 10 legs @510.34
Top Best 20 — G2NWTK — 20 legs @6,994.74 — lottery ticket
40 best — G4AKH9 — 40 legs @312,121,822.51 — lottery ticket
Goals — PSC2QY — 32 legs @28,667,951.05 — lottery ticket
Match result — KW6BXE — 3 legs @6.44
Handicap & DNB — WJER8C — 10 legs @283.79 — lottery ticket
BTTS — J3LTAJ — 2 legs @3.64
Halves — no qualifying selections
Team goals — JTG4EZ — 10 legs @156.99 — lottery ticket
Corners — K7REBA — 8 legs @249.33 — lottery ticket
Cards & stats — no qualifying selections
Morning — ZV0VS4 — 6 legs @21.90
Afternoon — TMAAS7 — 16 legs @15,598.76 — lottery ticket
Night — L44TTA — 39 legs @3,801,736,938.35 — lottery ticket
Overnight — no qualifying selections
High-odds acca — JCSUYF — 5 legs @94.21

Notes
- Lottery tickets (hit rate below 1%): Top Best 20, 40 best, Goals, Handicap & DNB, Team goals, Corners, Afternoon, Night.
- Fixtures that kicked off before 06:00 are not in this board.
- SRL (simulated) fixtures are never analysed or booked.
- Full board with every fixture, market and rationale: attached report."""

# Message A (v6 corrected board, 1,168 chars) -- fits a caption? No:
# 1,168 > 1,024, so it must also refuse or truncate code-safely.
MESSAGE_A = """G.O.A.T. — Tuesday 1 Dec 2026
123 selections / 1 no-bet (124 fixtures)

Strongest 5
1. Notts County v AFC Wimbledon — Away Team Total Corners Over 3.5 @1.69 (conf 61%)
2. Bayern Munich v Hertha — Handicap Away (+2.5) @1.39 (conf 73%)
3. Plymouth Argyle v Bromley FC — Away Team Total Corners Over 3.5 @1.72 (conf 69%)
4. Finland v Italy — Home O/U Over 0.5 @1.49 (conf 76%)
5. AL Shamal Future v Umm-Salal SC — Handicap Home (+2.5) @1.51 (conf 75%)

Slip codes — Bookie Nigeria (load via share code)
Top Best 10 — QV2EF0 — 10 legs @72.73
Top Best 40 — HQS04D — 40 legs @944,590.22 — lottery ticket
Over 1.5 trio — U2TF86 — 3 legs @2.09

Notes
- Top Best 40 is a lottery ticket: 40 legs at combined odds 944,590.22, hit rate far below 1%.
- Over 1.5 trio pays 2.09, not 3.00: today's surest Over 1.5 prices are 1.16–1.38, so three of them cannot reach 3.00 without a low-probability leg.
- 1 no-bet: Morocco v Venezuela (Women) — data void, nothing could be priced credibly.
- Fixtures that kicked off before 06:00 are not in this board.
- SRL (simulated) fixtures are never analysed or booked.
- Full board with every fixture, market and rationale: attached report."""


def _proof(date, artifact):
    return dl.proof_for_text(date + artifact)


class LedgerTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "delivery_ledger.json")
        dl.init_ledger(self.ledger)
        self.chat = "123456789"

    def tearDown(self):
        self.tmp.cleanup()


class TestDedupe(LedgerTestBase):
    def test_pre_send_dedupe_blocks_duplicate(self):
        """A crashed-then-restarted run must not double-post."""
        key = dl.record_intent(self.ledger, "2026-12-02",
                               dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        status = dl.record_result(
            self.ledger, key, ok=True, message_id=42, http_code=200,
            content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        self.assertEqual(status, dl.SENT)
        ledger = dl.load_ledger(self.ledger)
        allowed, reason, existing = dl.check_before_send(
            ledger, "2026-12-02", dl.ARTIFACT_REPORT, self.chat)
        self.assertFalse(allowed)
        self.assertEqual(existing, dl.SENT)
        self.assertIn("already SENT", reason)
        with self.assertRaises(dl.AlreadyDeliveredError):
            dl.record_intent(self.ledger, "2026-12-02",
                             dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))

    def test_dedupe_key_is_per_artifact(self):
        """report.html SENT does not block the codes_text companion."""
        key = dl.record_intent(self.ledger, "2026-12-02",
                               dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        dl.record_result(self.ledger, key, ok=True, message_id=42,
                         content=_proof("2026-12-02",
                                        dl.ARTIFACT_REPORT))
        # Companion artifact is a different key: allowed.
        allowed, _, _ = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-02",
            dl.ARTIFACT_CODES_TEXT, self.chat)
        self.assertTrue(allowed)
        # Different run date is a different key too.
        allowed, _, _ = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-03",
            dl.ARTIFACT_REPORT, self.chat)
        self.assertTrue(allowed)

    def test_unresolved_intent_blocks_resend(self):
        """Intent recorded, sender crashed before a result: no blind
        re-send; only an operator resolve clears it."""
        dl.record_intent(self.ledger, "2026-12-02",
                         dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        ledger = dl.load_ledger(self.ledger)
        allowed, reason, existing = dl.check_before_send(
            ledger, "2026-12-02", dl.ARTIFACT_REPORT, self.chat)
        self.assertFalse(allowed)
        self.assertEqual(existing, dl.INTENDED)
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(self.ledger, "2026-12-02",
                             dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        # Operator read-back: nothing went out -> NOT_SENT -> allowed.
        key = dl.make_key("2026-12-02", dl.ARTIFACT_REPORT, self.chat)
        self.assertEqual(
            dl.resolve_attempt(self.ledger, key, "not-sent"), dl.NOT_SENT)
        allowed, _, _ = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-02",
            dl.ARTIFACT_REPORT, self.chat)
        self.assertTrue(allowed)


class TestLedgerOverride(LedgerTestBase):
    """Ledger override (4 Dec 2026, board v2 test send): a SENT entry
    can be re-sent only with an explicit authorisation note, and the
    prior delivery stays in the record as SUPERSEDED."""

    def _send_once(self, artifact, message_id):
        key = dl.record_intent(self.ledger, "2026-12-04", artifact,
                               self.chat,
                               content=_proof("2026-12-04", artifact))
        status = dl.record_result(
            self.ledger, key, ok=True, message_id=message_id,
            content=_proof("2026-12-04", artifact))
        self.assertEqual(status, dl.SENT)
        return key

    def test_override_supersedes_sent_and_allows_fresh_intent(self):
        key = self._send_once(dl.ARTIFACT_CODES_TEXT, 2828)
        note = ("Peter Archibong authorised 4 Dec 2026: re-send for the "
                "board-v2 keyboard test send")
        prior = dl.record_override(self.ledger, "2026-12-04",
                                   dl.ARTIFACT_CODES_TEXT, self.chat, note)
        self.assertEqual(prior, 2828)
        entry = dl.load_ledger(self.ledger)["entries"][key]
        self.assertEqual(entry["status"], dl.SUPERSEDED)
        # The morning delivery stays in the attempts history: intent,
        # result, then the override. (D-30: the old entry has 3 attempts
        # — intent + result + manual-override — not 2; the design doc's
        # §3 "2 attempts" miscounts the intent attempt.)
        kinds = [a["kind"] for a in entry["attempts"]]
        self.assertIn("manual-override", kinds)
        self.assertEqual(entry["attempts"][1]["message_ids"], [2828])
        self.assertEqual(entry["attempts"][2]["note"], note)
        self.assertEqual(entry["message_id"], 2828)
        # Snapshot the old entry: a re-send must never touch it again.
        before = json.dumps(entry, sort_keys=True)
        # A fresh intent is now allowed, and it creates a NEW entry.
        allowed, _, existing = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-04",
            dl.ARTIFACT_CODES_TEXT, self.chat)
        self.assertTrue(allowed)
        self.assertEqual(existing, dl.SUPERSEDED)
        key2 = dl.record_intent(self.ledger, "2026-12-04",
                                dl.ARTIFACT_CODES_TEXT, self.chat, content=_proof("2026-12-04", dl.ARTIFACT_CODES_TEXT))
        self.assertNotEqual(key2, key)
        status = dl.record_result(
            self.ledger, key2, ok=True, message_id=2901,
            content=_proof("2026-12-04", dl.ARTIFACT_CODES_TEXT))
        self.assertEqual(status, dl.SENT)
        # The old entry is byte-identical after the re-send.
        after = json.dumps(
            dl.load_ledger(self.ledger)["entries"][key], sort_keys=True)
        self.assertEqual(after, before)
        # The new entry is its own send: attempt 2, linked to the old.
        new_entry = dl.load_ledger(self.ledger)["entries"][key2]
        self.assertEqual(new_entry["status"], dl.SENT)
        self.assertEqual(new_entry["message_id"], 2901)
        self.assertEqual(len(new_entry["attempts"]), 2)  # intent + result
        self.assertEqual(new_entry["attempt_number"], 2)
        self.assertEqual(new_entry["prior_key"], key)
        # The family has 2 entries; the latest is SENT, so no more sends.
        allowed, _, existing = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-04",
            dl.ARTIFACT_CODES_TEXT, self.chat)
        self.assertFalse(allowed)
        self.assertEqual(existing, dl.SENT)

    def test_override_requires_sent_entry_and_note(self):
        # No entry at all.
        with self.assertRaises(KeyError):
            dl.record_override(self.ledger, "2026-12-04",
                               dl.ARTIFACT_CODES_TEXT, self.chat, "note")
        # INTENDED (unresolved) is never overridden.
        dl.record_intent(self.ledger, "2026-12-04",
                         dl.ARTIFACT_CODES_TEXT, self.chat, content=_proof("2026-12-04", dl.ARTIFACT_CODES_TEXT))
        with self.assertRaises(dl.LedgerError):
            dl.record_override(self.ledger, "2026-12-04",
                               dl.ARTIFACT_CODES_TEXT, self.chat, "note")
        # A SENT entry with no note is refused.
        key = dl.make_key("2026-12-04", dl.ARTIFACT_CODES_TEXT, self.chat)
        dl.record_result(
            self.ledger, key, ok=True, message_id=2828,
            content=_proof("2026-12-04", dl.ARTIFACT_CODES_TEXT))
        with self.assertRaises(ValueError):
            dl.record_override(self.ledger, "2026-12-04",
                               dl.ARTIFACT_CODES_TEXT, self.chat, "")


class TestTwoXxIsNotDelivery(LedgerTestBase):
    def test_ok_false_is_not_delivered(self):
        key = dl.record_intent(self.ledger, "2026-12-02",
                               dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        status = dl.record_result(
            self.ledger, key, ok=False, http_code=200, error_code=400,
            error="Bad Request: chat not found",
            content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        self.assertNotEqual(status, dl.SENT)
        self.assertEqual(status, dl.AMBIGUOUS)
        entry = dl.load_ledger(self.ledger)["entries"][key]
        self.assertIsNone(entry["message_id"])
        # And it is NOT marked delivered for the dedupe check.
        allowed, _, existing = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-02",
            dl.ARTIFACT_REPORT, self.chat)
        self.assertFalse(allowed)
        self.assertEqual(existing, dl.AMBIGUOUS)

    def test_ok_true_without_message_id_is_not_delivered(self):
        """ok:true with no message_id is NOT delivery (2xx != delivery)."""
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=None, http_code=200),
            dl.AMBIGUOUS)
        key = dl.record_intent(self.ledger, "2026-12-02",
                               dl.ARTIFACT_CODES_TEXT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_CODES_TEXT))
        status = dl.record_result(
            self.ledger, key, ok=True, message_id=None, http_code=200,
            content=_proof("2026-12-02", dl.ARTIFACT_CODES_TEXT))
        self.assertEqual(status, dl.AMBIGUOUS)

    def test_ok_true_with_message_id_is_delivered(self):
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=7, http_code=200),
            dl.SENT)


class TestAmbiguousNeverRetried(LedgerTestBase):
    def test_timeout_5xx_unparseable_are_ambiguous(self):
        cases = [
            dict(ok=None, kind="timeout"),
            dict(ok=None, kind="network"),
            dict(ok=None, kind="unparseable", http_code=200),
            dict(ok=False, http_code=500, error_code=500),
            dict(ok=False, http_code=502, error_code=502),
            dict(ok=False, http_code=200, error_code=429),
        ]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                self.assertEqual(dl.classify_outcome(**kwargs),
                                 dl.AMBIGUOUS)

    def test_ambiguous_is_never_auto_retried(self):
        """After an ambiguous result, record_intent refuses: the send
        may have gone through. Only resolve_attempt clears it."""
        key = dl.record_intent(self.ledger, "2026-12-02",
                               dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        dl.record_result(
            self.ledger, key, ok=None, kind="timeout",
            content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(self.ledger, "2026-12-02",
                             dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        # Operator read-back found the message: resolve delivered.
        self.assertEqual(
            dl.resolve_attempt(self.ledger, key, "delivered",
                               message_id=99), dl.SENT)
        entry = dl.load_ledger(self.ledger)["entries"][key]
        self.assertEqual(entry["message_id"], 99)

    def test_terminal_401_403(self):
        self.assertEqual(
            dl.classify_outcome(ok=False, http_code=403, error_code=403),
            dl.FAILED_TERMINAL)
        self.assertEqual(
            dl.classify_outcome(ok=False, http_code=401, error_code=401),
            dl.FAILED_TERMINAL)
        key = dl.record_intent(self.ledger, "2026-12-02",
                               dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        status = dl.record_result(
            self.ledger, key, ok=False, http_code=403, error_code=403,
            error="Forbidden: bot was blocked",
            content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        self.assertEqual(status, dl.FAILED_TERMINAL)
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(self.ledger, "2026-12-02",
                             dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))

    def test_429_honours_retry_after_capped_one_retry(self):
        self.assertEqual(dl.retry_delay_429(30), 30)
        self.assertEqual(dl.retry_delay_429(300), 120)  # capped
        self.assertEqual(dl.retry_delay_429(None), 5)   # default
        self.assertTrue(dl.should_retry_429(0))
        self.assertFalse(dl.should_retry_429(1))


class TestLedgerIntegrity(LedgerTestBase):
    def test_corrupt_ledger_raises_aborts(self):
        with open(self.ledger, "w", encoding="utf-8") as f:
            f.write("{not json,,,")
        with self.assertRaises(dl.CorruptLedgerError):
            dl.load_ledger(self.ledger)
        with self.assertRaises(dl.CorruptLedgerError):
            dl.record_intent(self.ledger, "2026-12-02",
                             dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        # Wrong shape is corrupt too.
        with open(self.ledger, "w", encoding="utf-8") as f:
            json.dump({"entries": []}, f)
        with self.assertRaises(dl.CorruptLedgerError):
            dl.load_ledger(self.ledger)
        # Empty file is corrupt, not empty.
        with open(self.ledger, "w", encoding="utf-8") as f:
            f.write("")
        with self.assertRaises(dl.CorruptLedgerError):
            dl.load_ledger(self.ledger)

    def test_missing_ledger_is_empty_not_corrupt(self):
        # New contract (19 Dec 2026): a missing ledger is refused,
        # never read as empty. An absent file once hid the whole
        # delivery history and the checklist could not close.
        # Empty is available only through explicit init.
        missing = os.path.join(self.tmp.name, "missing_ledger.json")
        with self.assertRaises(dl.MissingLedgerError):
            dl.load_ledger(missing)
        self.assertEqual(dl.load_ledger(missing, init=True),
                         dl._empty_ledger())
        self.assertFalse(os.path.exists(missing))
        dl.init_ledger(missing)
        self.assertEqual(dl.load_ledger(missing), dl._empty_ledger())
        # Init never overwrites an existing ledger.
        dl.record_intent(missing, "2026-12-02",
                         dl.ARTIFACT_REPORT, self.chat, content=_proof("2026-12-02", dl.ARTIFACT_REPORT))
        dl.init_ledger(missing)
        self.assertEqual(len(dl.load_ledger(missing)["entries"]), 1)

    def test_atomic_write_leaves_no_partial_file(self):
        for i in range(5):
            dl.record_intent(
                self.ledger, "2026-12-0%d" % (i + 1),
                dl.ARTIFACT_REPORT, self.chat,
                content=_proof("2026-12-0%d" % (i + 1),
                               dl.ARTIFACT_REPORT))
            dl.record_result(
                self.ledger,
                dl.make_key("2026-12-0%d" % (i + 1),
                            dl.ARTIFACT_REPORT, self.chat),
                ok=True, message_id=100 + i,
                content=_proof("2026-12-0%d" % (i + 1),
                               dl.ARTIFACT_REPORT))
        leftovers = [n for n in os.listdir(self.tmp.name)
                     if n.endswith(".tmp") or n.startswith(".delivery_ledger_")]
        self.assertEqual(leftovers, [])
        # The ledger itself parses and holds all 5 entries.
        ledger = dl.load_ledger(self.ledger)
        self.assertEqual(len(ledger["entries"]), 5)
        self.assertTrue(all(e["status"] == dl.SENT
                            for e in ledger["entries"].values()))

    def test_record_result_without_intent_is_a_bug(self):
        with self.assertRaises(KeyError):
            dl.record_result(self.ledger, "2026-12-02|report.html|1",
                             ok=True, message_id=1)


class TestCaptionFitting(unittest.TestCase):
    def test_message_b_length(self):
        # Ground truth from the measurement doc: 1,879 chars (1,882
        # before the Dec 2026 book-name rename — the old name was
        # 3 chars longer than "Bookie").
        self.assertEqual(dl.utf16_len(MESSAGE_B), 1879)
        self.assertGreater(dl.utf16_len(MESSAGE_B), dl.MAX_CAPTION)

    def test_message_b_codes_extracted(self):
        codes = dl.extract_codes(MESSAGE_B)
        for expected in ["P7ZY29", "PFYDNH", "QWWSCJ", "P7ZY1M", "XAR9P9",
                         "N7QUKC", "JCSUYF", "L44TTA", "G4AKH9", "K7REBA"]:
            self.assertIn(expected, codes)

    def test_caption_fitting_never_drops_a_code_message_b(self):
        """1,879-char Message B cannot fit a 1024 caption: refuse with
        an explicit error naming codes that would be lost, never
        silent truncation."""
        with self.assertRaises(dl.FittingError) as ctx:
            dl.fit_caption(MESSAGE_B)
        err = str(ctx.exception)
        # The error names codes truncation-to-fit would drop (the last
        # code lines go first) and states the limit.
        self.assertIn("JCSUYF", err)
        self.assertIn("1024", err)
        self.assertIn("dropping share codes", err)

    def test_caption_fitting_message_a_truncates_notes_only(self):
        """Message A (1,165 chars) exceeds 1024, but its codes sit above
        long code-free notes -- so the safe path is to truncate the
        notes, keep every code, and say so. (An earlier draft of this
        test wrongly expected a refusal here.)"""
        self.assertEqual(dl.utf16_len(MESSAGE_A), 1165)
        fitted = dl.fit_caption(MESSAGE_A)
        self.assertLessEqual(dl.utf16_len(fitted), dl.MAX_CAPTION)
        self.assertEqual(set(dl.extract_codes(fitted)),
                         set(dl.extract_codes(MESSAGE_A)))
        for code in ("QV2EF0", "HQS04D", "U2TF86"):
            self.assertIn(code, fitted)
        self.assertIn("truncated", fitted)

    def test_caption_fitting_short_text_passes_through(self):
        short = "GOAT AI — 2 Dec 2026\nTop Best 10 — QV2EF0 — 10 legs"
        self.assertEqual(dl.fit_caption(short), short)

    def test_caption_fitting_truncates_only_code_free_notes(self):
        # Long caption whose only excess is trailing code-free notes:
        # safe truncation keeps every code and appends a note.
        lines = ["GOAT AI — 2 Dec 2026",
                 "Top Best 10 — QV2EF0 — 10 legs @72.73"]
        lines += ["note line %d: filler text with no codes at all" % i
                  for i in range(40)]
        text = "\n".join(lines)
        self.assertGreater(dl.utf16_len(text), dl.MAX_CAPTION)
        fitted = dl.fit_caption(text)
        self.assertLessEqual(dl.utf16_len(fitted), dl.MAX_CAPTION)
        self.assertIn("QV2EF0", fitted)
        self.assertIn("truncated", fitted)
        self.assertEqual(set(dl.extract_codes(fitted)),
                         set(dl.extract_codes(text)))

    def test_split_text_safe_keeps_all_codes(self):
        chunks = dl.split_text_safe(MESSAGE_B)
        self.assertEqual(len(chunks), 1)  # 1,882 < 4,096: one message
        self.assertEqual("".join(chunks), MESSAGE_B)
        # A long text splits on line boundaries and loses no code.
        big = "\n\n".join([MESSAGE_B] * 3)
        chunks = dl.split_text_safe(big)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(dl.utf16_len(c) <= dl.MAX_TEXT for c in chunks))
        codes_before, codes_after = set(), set()
        codes_before.update(dl.extract_codes(big))
        for chunk in chunks:
            codes_after.update(dl.extract_codes(chunk))
        self.assertEqual(codes_after, codes_before)

    def test_split_text_safe_refuses_code_on_overlong_line(self):
        bad_line = "X" * 5000 + " QV2EF0"
        with self.assertRaises(dl.FittingError):
            dl.split_text_safe(bad_line)


class TestWithheldPage(unittest.TestCase):
    def _checklist(self, items):
        return {"run_dir": "/tmp/run", "version": "2",
                "summary": {"PASS": 1, "FAIL": len(items), "WARN": 0,
                            "N/A": 0, "PENDING": 0},
                "validator_exit": 0, "items": items}

    def test_withheld_page_names_failing_checks_and_artifact(self):
        items = [
            {"id": "acq-srl", "stage": "A", "title": "SRL guard",
             "rule": "Plan §3", "blocking": True, "status": "PASS",
             "evidence": "0 SRL in 124 verdicts"},
            {"id": "an-dnb", "stage": "B", "title": "DNB/DC arithmetic",
             "rule": "Plan §6 rule 25", "blocking": True, "status": "FAIL",
             "evidence": "FCSB DC leg +4.8 edge without p_win/p_draw"},
            {"id": "an-r21", "stage": "B", "title": "No-bet reason code",
             "rule": "Plan §6 rule 21", "blocking": True, "status": "FAIL",
             "evidence": "Morocco v Venezuela Women no-bet has no code"},
        ]
        page = wp.build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=wp.failing_items(items),
            summary={"PASS": 1, "FAIL": 2})
        self.assertIn("an-dnb", page)
        self.assertIn("an-r21", page)
        self.assertIn("FCSB DC leg", page)
        self.assertIn("Morocco v Venezuela Women", page)
        self.assertIn("report.html", page)
        self.assertIn("withheld", page.lower())
        self.assertNotIn("QV2EF0", page)  # no codes invented on the page
        # The PASS item is not listed as failing.
        self.assertNotIn("SRL guard", page)

    def test_withheld_page_no_fail_says_so_plainly(self):
        page = wp.build_withheld_html(
            run_date="2026-12-02", run_dir_name="2026-12-02",
            artifact="report.html", failing=[])
        self.assertIn("Nothing withheld", page)
        self.assertIn("no FAIL items", page)

    def test_withheld_page_from_checklist_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "checklist.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._checklist([
                    {"id": "an-dnb", "stage": "B",
                     "title": "DNB/DC arithmetic", "rule": "rule 25",
                     "blocking": True, "status": "FAIL",
                     "evidence": "missing p_win/p_draw"}]), f)
            out, n = wp.build_withheld_page(
                tmp, run_date="2026-12-02", artifact="report.html")
            self.assertEqual(n, 1)
            self.assertTrue(os.path.exists(out))
            with open(out, encoding="utf-8") as f:
                content = f.read()
            self.assertIn("an-dnb", content)
            self.assertIn("report.html", content)

    def test_withheld_page_missing_checklist_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                wp.build_withheld_page(tmp, run_date="2026-12-02")


class TestPicksTextFlag(unittest.TestCase):
    """Correction C6 (1 Dec 2026): ORACLE_ALLOW_PICKS_TEXT is doc-only in
    ORACLE — no code enforces it. GOAT AI enforces its own flag:
    picks-as-text is refused unless GOAT_ALLOW_PICKS_TEXT=on or
    --allow-picks-text is passed. The approved codes-text companion
    passes the flag; nothing else may send picks as text."""

    def _text_file(self, tmp):
        # Hard gate: board delivery needs a passing checklist beside
        # the file (validator_exit 0), so the picks-text flag is the
        # refusal under test, not the checklist gate.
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
        sys.path.insert(0, os.path.dirname(
            os.path.abspath(__file__)))
        from manifest_fixture import write_fresh_manifest
        write_fresh_manifest(tmp)
        path = os.path.join(tmp, "codes.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("GOAT AI codes\nQV2EF0\n")
        return path

    def test_refused_without_flag_and_leaves_no_ledger_trace(self):
        import send_telegram as st
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            env = {k: v for k, v in os.environ.items()
                   if k != "GOAT_ALLOW_PICKS_TEXT"}
            with unittest.mock.patch.dict(os.environ, env, clear=True):
                code = st.main(["send-text", "--file", self._text_file(tmp),
                                "--chat-id", "123", "--ledger", ledger,
                                "--run-date", "2026-12-02"])
            self.assertEqual(code, 1)
            # The refusal happens before any file read or ledger write.
            self.assertFalse(os.path.exists(ledger))

    def test_refused_without_flag_even_when_env_is_off(self):
        import send_telegram as st
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            with unittest.mock.patch.dict(
                    os.environ, {"GOAT_ALLOW_PICKS_TEXT": "off"}):
                code = st.main(["send-text", "--file", self._text_file(tmp),
                                "--chat-id", "123", "--ledger", ledger,
                                "--run-date", "2026-12-02"])
            self.assertEqual(code, 1)

    def test_succeeds_with_flag(self):
        import send_telegram as st
        import delivery_ledger as dl
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            sent = []
            real = st.api_post_json

            def fake(method, payload, token_override=None):
                sent.append((method, payload))
                return {"ok": True, "message_id": 42}

            st.api_post_json = fake
            try:
                code = st.main(["send-text", "--file", self._text_file(tmp),
                                "--chat-id", "123", "--ledger", ledger,
                                "--run-date", "2026-12-02",
                                "--allow-picks-text"])
            finally:
                st.api_post_json = real
            self.assertEqual(code, 0)
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], "sendMessage")
            entries = dl.load_ledger(ledger)
            self.assertTrue(entries)
            # A SENT entry blocks a second send for the same artifact.
            allowed, reason, _ = dl.check_before_send(
                entries, "2026-12-02", dl.ARTIFACT_CODES_TEXT, "123")
            self.assertFalse(allowed)
            self.assertIn("SENT", reason)

    def test_succeeds_with_env_flag(self):
        import send_telegram as st
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            real = st.api_post_json
            st.api_post_json = lambda m, p, token_override=None: {
                "ok": True, "message_id": 7}
            try:
                with unittest.mock.patch.dict(
                        os.environ, {"GOAT_ALLOW_PICKS_TEXT": "on"}):
                    code = st.main(
                        ["send-text", "--file", self._text_file(tmp),
                         "--chat-id", "123", "--ledger", ledger,
                         "--run-date", "2026-12-02"])
            finally:
                st.api_post_json = real
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
