"""Security regression tests: journal and receipts integrity.

Covers QA security review 24 Dec 2026 high findings 8, 9 and 10
and the medium atomic-write, share-code, receipts-race,
declaration-freeze and permissions findings. Every test here
failed against the code before the fix.
"""
import json
import os
import stat
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as BSA  # noqa: E402
import booking_journal  # noqa: E402
import booking_links  # noqa: E402
import delivery_receipts  # noqa: E402
import delivery_receipts as DR  # noqa: E402


def leg(event="sr:match:1", market="Over/Under", spec="total=1.5",
        outcome="Over 1.5", odds=1.50):
    return {"eventId": event, "match": "Home v Away", "home": "Home",
            "away": "Away", "bound_market": market,
            "bound_market_id": 18, "bound_specifier": spec,
            "bound_outcome": outcome, "bound_outcome_id": 12,
            "bound_odds": odds}


class JournalSchemaTest(unittest.TestCase):
    def _load(self, slips):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = os.path.join(td.name, "journal.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"slips": slips}, fh)
        return BSA.load_journal(path)

    def test_non_dict_and_empty_entries_abort(self):
        for bad in ("ABC123", {}, [], 7, None):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                self._load({"3 odds": bad})

    def test_booked_entry_without_code_aborts(self):
        with self.assertRaises(SystemExit):
            self._load({"3 odds": {"booked": 2, "totalOdds": 3.1,
                                   "verified": True}})

    def test_bad_types_abort(self):
        base = {"code": "ABC123", "booked": 2, "totalOdds": 3.1,
                "verified": True}
        for patch in ({"verified": "yes"}, {"booked": -1},
                      {"booked": True}, {"totalOdds": -3.1},
                      {"totalOdds": "3.1"}, {"code": "AB/CD1"},
                      {"code": "AB CD1"}, {"code": ""},
                      {"leg_identity_hash": "not-a-hash"}):
            entry = dict(base, **patch)
            with self.assertRaises(SystemExit, msg=repr(patch)):
                self._load({"3 odds": entry})

    def test_corrupt_entry_blocks_retry_even_forced(self):
        for bad in ("ABC123", {}, [], 7):
            self.assertTrue(
                BSA.journal_entry_blocks_retry(bad, force=True),
                repr(bad))
        self.assertFalse(
            BSA.journal_entry_blocks_retry(None, force=True))

    def test_evil_load_url_is_rebuilt_never_trusted(self):
        doc = self._load({"3 odds": {
            "code": "ABC123", "booked": 2, "totalOdds": 3.1,
            "verified": True,
            "loadUrl": "https://user:pass@evil.example/x?shareCode=ABC123"}})
        self.assertEqual(
            doc["slips"]["3 odds"]["loadUrl"],
            "https://www.sportybet.com/ng/?shareCode=ABC123")

    def test_ambiguous_entry_still_loads(self):
        doc = self._load({"3 odds": {
            "status": "ambiguous", "code": None, "loadUrl": None,
            "booked": 0, "totalOdds": None, "verified": False,
            "error": "timeout"}})
        self.assertEqual(doc["slips"]["3 odds"]["status"],
                         "ambiguous")


class LegIdentityHashTest(unittest.TestCase):
    def test_record_carries_hashes_bound_to_legs(self):
        legs = [leg(), leg("sr:match:2", odds=2.10)]
        rec = BSA.journal_code_record(
            None, {"code": "ABC123",
                   "loadUrl": "https://evil.example/ABC123"},
            2, 3.15, "3 odds", "three_odds", booked_legs=legs)
        self.assertEqual(rec["loadUrl"],
                         "https://www.sportybet.com/ng/?shareCode=ABC123")
        self.assertEqual(
            rec["leg_identity_hash"],
            BSA.leg_identity_hash(legs, category="three_odds"))
        self.assertEqual(
            rec["leg_set_hash"],
            BSA.leg_set_hash(legs, category="three_odds"))
        changed = [leg(), leg("sr:match:3", odds=2.10)]
        self.assertNotEqual(
            rec["leg_set_hash"],
            BSA.leg_set_hash(changed, category="three_odds"))
        drifted = [leg(odds=1.55), leg("sr:match:2", odds=2.00)]
        self.assertEqual(
            rec["leg_set_hash"],
            BSA.leg_set_hash(drifted, category="three_odds"))
        self.assertNotEqual(
            rec["leg_identity_hash"],
            BSA.leg_identity_hash(drifted, category="three_odds"))

    def test_skip_proof_requires_hash_match(self):
        legs = [leg()]
        rec = BSA.journal_code_record(
            None, {"code": "ABC123"}, 1, 1.50, "Single",
            "single_pick", verified=True, booked_legs=legs)
        ok, why = BSA.journal_skip_proof(rec, legs, legs)
        self.assertTrue(ok, why)
        ok, why = BSA.journal_skip_proof(
            rec, [leg("sr:match:9")], legs)
        self.assertFalse(ok)
        self.assertIn("identity", why)
        ok, why = BSA.journal_skip_proof(rec, legs, [leg(odds=9.9)])
        self.assertFalse(ok)
        legacy = dict(rec)
        del legacy["leg_identity_hash"], legacy["leg_set_hash"]
        ok, why = BSA.journal_skip_proof(legacy, legs, legs)
        self.assertFalse(ok)
        self.assertIn("reload", why)
        unverified = dict(rec, verified=False)
        ok, _why = BSA.journal_skip_proof(unverified, legs, legs)
        self.assertFalse(ok)


class ShareCodeValidationTest(unittest.TestCase):
    def test_validate_share_code(self):
        self.assertEqual(booking_links.validate_share_code("ABC123"),
                         "ABC123")
        for bad in ("AB/CD", "AB CD", "AB", "A" * 40, "",
                    "ABC123?x=1", "../ABC123", None, 123456):
            with self.assertRaises(ValueError, msg=repr(bad)):
                booking_links.validate_share_code(bad)

    def test_load_url_rejects_credentials_and_extra_query(self):
        good = "https://www.sportybet.com/ng/?shareCode=ABC123"
        for evil in (
                "https://user:pass@www.sportybet.com/ng/?shareCode=ABC123",
                good + "&next=https://evil.example",
                good + "#fragment",
                "https://www.sportybet.com/ng/?shareCode=ABC123&shareCode=DEF456"):
            self.assertEqual(booking_links.load_url("ABC123", evil),
                             good, evil)

    def test_create_code_ignores_evil_share_url(self):
        orig = BSA.post_json
        BSA.post_json = lambda *a, **k: (200, {
            "bizCode": 10000,
            "data": {"shareCode": "ABC123",
                     "shareURL": "https://evil.example/ABC123",
                     "ticket": {"selections": [1]}}})
        self.addCleanup(setattr, BSA, "post_json", orig)
        info, _resp = BSA.create_code([{"eventId": "1"}])
        self.assertEqual(
            info["loadUrl"],
            "https://www.sportybet.com/ng/?shareCode=ABC123")

    def test_create_code_rejects_bad_share_code(self):
        orig = BSA.post_json
        BSA.post_json = lambda *a, **k: (200, {
            "bizCode": 10000,
            "data": {"shareCode": "AB/CD12",
                     "shareURL": "https://evil.example/x"}})
        self.addCleanup(setattr, BSA, "post_json", orig)
        # A success response with an unusable code is ambiguous,
        # never retried: a code may exist server-side.
        with self.assertRaises(RuntimeError) as ctx:
            BSA.create_code([{"eventId": "1"}], attempts=3)
        self.assertIn("AMBIGUITY", str(ctx.exception))


class AtomicWriteTest(unittest.TestCase):
    def test_unique_staging_fsync_permissions(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = os.path.join(td.name, "journal.json")
        errors = []

        def write(n):
            try:
                for i in range(30):
                    BSA.atomic_write_json(path, {"writer": n, "i": i})
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=write, args=(n,))
                   for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertIn(doc["writer"], range(4))
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        leftovers = [n for n in os.listdir(td.name)
                     if n != "journal.json"]
        self.assertEqual(leftovers, [])


class ReceiptsIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name,
                                 "delivery_receipts.json")

    def _declare(self):
        DR.declare_correction(
            self.path, correction_id="corr-1",
            prior_withheld_message_id=205,
            cancelled_codes=["CANCELLED1"])

    def _board(self, correction="corr-1"):
        for channel in ("telegram", "whatsapp", "main"):
            DR.record_receipt(
                self.path, channel=channel, kind="correction",
                correction_id=correction,
                text="This correction supersedes withheld "
                     "message 205. Cancelled codes do not use.",
                message_id="%s-1" % channel,
                supersedes_message_id=205
                if channel == "telegram" else None)

    def test_feeling_lucky_text_and_code_never_stored(self):
        self._declare()
        self._board()
        DR.record_receipt(
            self.path, channel="whatsapp", kind="feeling_lucky",
            correction_id="corr-1",
            text="Feeling Lucky code SECRET99 load link")
        with open(self.path, encoding="utf-8") as fh:
            raw = fh.read()
        self.assertNotIn("SECRET99", raw)
        self.assertNotIn("Feeling Lucky code", raw)
        doc = json.loads(raw)
        lucky = [r for r in doc["receipts"]
                 if r["kind"] == "feeling_lucky"][0]
        self.assertIsNone(lucky["text"])

    def test_board_receipt_requires_declaration_and_message(self):
        with self.assertRaises(ValueError):
            DR.record_receipt(
                self.path, channel="telegram", kind="correction",
                correction_id="corr-1", text="supersedes 205",
                message_id="t-1", supersedes_message_id=205)
        self._declare()
        with self.assertRaises(ValueError):
            DR.record_receipt(
                self.path, channel="telegram", kind="correction",
                correction_id="corr-1", text="supersedes 205",
                supersedes_message_id=205)
        with self.assertRaises(ValueError):
            DR.record_receipt(
                self.path, channel="telegram", kind="correction",
                correction_id="corr-1", text="no supersede named",
                message_id="t-1", supersedes_message_id=999)
        with self.assertRaises(ValueError):
            DR.record_receipt(
                self.path, channel="whatsapp", kind="correction",
                correction_id="other", text="supersedes 205",
                message_id="w-1")

    def test_old_correction_receipts_do_not_unlock_lucky(self):
        # Plant receipts from another correction directly, as a
        # stale file from a previous board would look.
        doc = {"schema": DR.SCHEMA, "correction_id": "corr-1",
               "prior_withheld_message_id": 205,
               "cancelled_codes": [],
               "receipts": [
                   {"channel": c, "kind": "correction",
                    "status": "sent", "correction_id": "corr-old",
                    "message_id": "%s-0" % c,
                    "supersedes_message_id": 205,
                    "text": "old", "sequence": i + 1,
                    "sent_at": "2026-12-24T10:00:00+01:00"}
                   for i, c in enumerate(
                       ("telegram", "whatsapp", "main"))]}
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        with self.assertRaises(ValueError):
            DR.record_receipt(
                self.path, channel="whatsapp",
                kind="feeling_lucky", correction_id="corr-1",
                text="lucky")

    def test_declaration_frozen_after_first_sent(self):
        self._declare()
        self._board()
        DR.declare_correction(
            self.path, correction_id="corr-1",
            prior_withheld_message_id=205,
            cancelled_codes=["CANCELLED1"])  # exact repeat is fine
        with self.assertRaises(ValueError):
            DR.declare_correction(
                self.path, correction_id="corr-1",
                prior_withheld_message_id=999,
                cancelled_codes=["CANCELLED1"])
        with self.assertRaises(ValueError):
            DR.declare_correction(
                self.path, correction_id="corr-1",
                prior_withheld_message_id=205,
                cancelled_codes=["CANCELLED1", "LATECODE"])

    def test_repeat_with_different_supersedes_conflicts(self):
        self._declare()
        self._board()
        with self.assertRaises(ValueError):
            DR.record_receipt(
                self.path, channel="telegram", kind="correction",
                correction_id="corr-1",
                text="This correction supersedes withheld "
                     "message 205. Cancelled codes do not use.",
                message_id="telegram-1", supersedes_message_id=999)

    def test_malformed_receipt_entry_refused_on_load(self):
        for receipts in (["nope"], [{"channel": "telegram"}],
                         [{"channel": "telegram", "kind": "board",
                           "status": "sent", "sequence": "1"}],
                         [{"channel": "whatsapp",
                           "kind": "feeling_lucky", "status": "sent",
                           "sequence": 1, "text": "code SECRET99"}]):
            doc = {"schema": DR.SCHEMA, "correction_id": "corr-1",
                   "prior_withheld_message_id": 205,
                   "cancelled_codes": [], "receipts": receipts}
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            with self.assertRaises(ValueError, msg=repr(receipts)):
                DR.load_delivery_receipts(self.path)

    def test_concurrent_recorders_lose_nothing(self):
        self._declare()
        errors = []

        def record(channel):
            try:
                DR.record_receipt(
                    self.path, channel=channel, kind="correction",
                    correction_id="corr-1",
                    text="supersedes withheld message 205",
                    message_id="%s-1" % channel,
                    supersedes_message_id=205
                    if channel == "telegram" else None)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=record, args=(c,))
                   for c in ("telegram", "whatsapp", "main")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        doc = DR.load_delivery_receipts(self.path)
        sent = [r for r in doc["receipts"] if r["status"] == "sent"]
        self.assertEqual({r["channel"] for r in sent},
                         {"telegram", "whatsapp", "main"})
        self.assertEqual(
            stat.S_IMODE(os.stat(self.path).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()


class ReviewerRoundTwoCase(unittest.TestCase):
    def test_journal_shapes_recognised_or_rejected(self):
        for bad in ({"foo": 1}, {"status": "pending"},
                    {"status": "intent"},
                    {"status": "failed", "code": "ABC123",
                     "booked": 1, "totalOdds": 2.0},
                    {"code": "ABC123", "booked": 1,
                     "totalOdds": float("nan")},
                    {"code": "ABC123", "booked": 1,
                     "totalOdds": float("inf")}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                booking_journal.validate_journal_entry("x", bad)
        for blocking in ({"status": "intent", "error": "minting",
                          "requested": 2},
                         {"status": "pending", "error": "minting"}):
            entry = booking_journal.validate_journal_entry(
                "x", dict(blocking))
            self.assertTrue(
                booking_journal.journal_entry_blocks_retry(
                    entry, force=True))
        failed = booking_journal.validate_journal_entry(
            "x", {"status": "failed", "error": "no code minted"})
        self.assertFalse(
            booking_journal.journal_entry_blocks_retry(failed))

    def test_empty_leg_identity_rejected(self):
        with self.assertRaises(ValueError):
            booking_journal.leg_identity_hash(
                [{"eventId": "", "market": "", "outcome": "",
                  "odds": 1.5}])

    def test_invalid_code_success_is_ambiguous_one_post(self):
        import book_slips_api as bsa
        calls = {"n": 0}
        orig = bsa.post_json
        def fake_post(url, payload, timeout=60):
            calls["n"] += 1
            return 200, {"bizCode": 10000, "data": {
                "shareCode": "bad.code", "ticket": {"selections": [1]}}}
        bsa.post_json = fake_post
        try:
            with self.assertRaises(Exception) as ctx:
                bsa.create_code([{"eventId": "sr:match:1"}])
        finally:
            bsa.post_json = orig
        self.assertIn("AMBIGUITY", str(ctx.exception))
        self.assertEqual(calls["n"], 1)

    def test_all_fixtures_text_hash_only_and_declaration(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "delivery_receipts.json")
            with self.assertRaises(ValueError):
                delivery_receipts.record_receipt(
                    path, channel="whatsapp", kind="all_fixtures",
                    status="sent", message_id="a1",
                    text="Feeling Lucky code SECRET1")
            delivery_receipts.declare_correction(
                path, correction_id="corr-1",
                prior_withheld_message_id=205)
            delivery_receipts.record_receipt(
                path, channel="whatsapp", kind="all_fixtures",
                status="sent", message_id="a1",
                correction_id="corr-1",
                text="all fixtures text SECRET1")
            doc = delivery_receipts.load_delivery_receipts(path)
            self.assertIsNone(doc["receipts"][0]["text"])
            self.assertTrue(doc["receipts"][0]["text_sha256"])

    def test_declare_after_planted_sent_receipt_sets_correction(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "delivery_receipts.json")
            doc = delivery_receipts.empty_doc()
            doc["receipts"] = [{
                "channel": "whatsapp", "kind": "all_fixtures",
                "status": "sent", "sequence": 1,
                "correction_id": "corr-1", "message_id": "a1",
                "text": None, "text_sha256": "0" * 64,
                "supersedes_message_id": None,
                "sent_at": "2026-12-24T14:00:00+01:00"}]
            with open(path, "w") as f:
                json.dump(doc, f)
            out = delivery_receipts.declare_correction(
                path, correction_id="corr-1",
                prior_withheld_message_id=205)
            self.assertEqual(out["correction_id"], "corr-1")

    def test_receipt_boundary_types_validated(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "delivery_receipts.json")
            with self.assertRaises(ValueError):
                delivery_receipts.record_receipt(
                    path, channel="telegram", kind="board",
                    status="failed", text=123)
            with self.assertRaises(ValueError):
                delivery_receipts.declare_correction(
                    path, correction_id="corr-1",
                    cancelled_codes=[""])

    def test_planted_board_receipts_without_text_corrupt(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "delivery_receipts.json")
            doc = delivery_receipts.empty_doc()
            doc["correction_id"] = "corr-1"
            doc["prior_withheld_message_id"] = 205
            doc["receipts"] = [
                {"channel": ch, "kind": "correction",
                 "status": "sent", "sequence": i + 1,
                 "correction_id": "corr-1", "message_id": "m%d" % i,
                 "text": None, "text_sha256": None,
                 "supersedes_message_id": 205 if ch == "telegram"
                 else None,
                 "sent_at": "2026-12-24T14:00:00+01:00"}
                for i, ch in enumerate(
                    ("telegram", "whatsapp", "main"))]
            with open(path, "w") as f:
                json.dump(doc, f)
            with self.assertRaises(ValueError):
                delivery_receipts.load_delivery_receipts(path)
