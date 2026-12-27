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

    def test_invalid_share_code_error_never_echoes_value(self):
        # Lane755 low: the validator message repriced the raw
        # rejected value into ambiguous errors that print and
        # journal. Shape only now: length class, pattern class.
        cases = (
            ("padded", " PADDED1 ", "whitespace-padded"),
            ("slash", "AB/CD12", "slash"),
            ("query", "ABC123?x=1", "query"),
            ("short", "AB", "1 to 3"),
            ("long", "A" * 40, "over 32"),
            ("number", 123456, "non-string"),
            ("null", None, "non-string"),
        )
        for label, bad, shape in cases:
            with self.subTest(shape=label):
                with self.assertRaises(ValueError) as ctx:
                    booking_links.validate_share_code(bad)
                message = str(ctx.exception)
                self.assertTrue(shape in message)
                self.assertTrue("length class" in message)
                self.assertTrue("pattern class" in message)
                raw = str(bad).strip()
                self.assertFalse(bool(raw) and raw in message)
        # Valid handling unchanged.
        self.assertEqual(
            booking_links.validate_share_code("ABC123"), "ABC123")

    def test_ambiguous_create_error_never_echoes_code(self):
        orig = BSA.post_json
        BSA.post_json = lambda *a, **k: (200, {
            "bizCode": 10000,
            "data": {"shareCode": " PADDED1 ",
                     "shareURL": "https://evil.example/x"}})
        self.addCleanup(setattr, BSA, "post_json", orig)
        with self.assertRaises(RuntimeError) as ctx:
            BSA.create_code([{"eventId": "1"}], attempts=3)
        message = str(ctx.exception)
        self.assertTrue("AMBIGUITY" in message)
        self.assertTrue("whitespace-padded" in message)
        self.assertFalse("PADDED1" in message)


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


# Lane727 c6: cancelled-code tombstones. A cancelled leg set
# never re-mints, force included, after the slip entry is
# deleted by hand. Every booker, listing and journal here is a
# fake or a disposable directory. Network fakes are installed
# before the first probe and their counters asserted in every
# run, so no probe can fetch a real listing.
import contextlib
import hashlib
import io
import types

TOMB_GEN = "2026-12-26-main-010000-abcdef12"
TOMB_CODE = "CANCELLED1"
TOMB_CODE_HASH = hashlib.sha256(TOMB_CODE.encode()).hexdigest()


def tomb_bound_sel(event="sr:match:1"):
    return {"eventId": event, "marketId": 18, "outcomeId": 12,
            "gameId": "g1", "specifier": "total=1.5", "odds": 1.5,
            "_match": "Home v Away", "_market": "Over/Under",
            "_market_id": 18, "_outcome": "Over 1.5",
            "_outcome_id": 12, "_analysed_odds": 1.5,
            "_kickoff_wat": "2026-12-26T20:00:00+01:00",
            "home": "Home", "away": "Away"}


def tomb_slip_leg(event="sr:match:1"):
    return {"eventId": event, "home": "Home", "away": "Away",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.5,
            "kickoff_wat": "2026-12-26T20:00:00+01:00"}


def make_tombstone(category, event="sr:match:1",
                   generation=TOMB_GEN, code=TOMB_CODE):
    return {
        "code_hash": hashlib.sha256(code.encode()).hexdigest(),
        "category": category,
        "generation_id": generation,
        "leg_set_hash": booking_journal.leg_set_hash(
            [tomb_bound_sel(event)], category=category),
        "cancelled_at_utc": "2026-12-26T01:00:00+00:00",
        "reason": "cancelled; do not use"}


class TombstoneCase(unittest.TestCase):
    def setUp(self):
        import book_early_slips
        import book_feeling_lucky
        import book_main_slips
        self.early = book_early_slips
        self.feeling = book_feeling_lucky
        self.bms = book_main_slips
        self.network = {"n": 0}
        self.mints = {"n": 0}

        def no_network(*args, **kwargs):
            self.network["n"] += 1
            raise AssertionError("network fake called in probe")

        # Fakes first, before any probe body runs.
        for module in (BSA, self.bms, self.early):
            for name in ("get_json", "post_json"):
                if hasattr(module, name):
                    self.patch(module, name, no_network)
        self.patch(sys, "argv", list(sys.argv))

    def patch(self, obj, name, value):
        old = getattr(obj, name)
        setattr(obj, name, value)
        self.addCleanup(setattr, obj, name, old)
        return value

    def run_dir(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        run = os.path.join(td.name, "2026-12-26")
        os.makedirs(run)
        return run

    def write_json(self, path, doc):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def inventory(self, folder):
        out = {}
        for root, _dirs, names in os.walk(folder):
            for name in names:
                path = os.path.join(root, name)
                with open(path, "rb") as fh:
                    out[os.path.relpath(path, folder)] = \
                        hashlib.sha256(fh.read()).hexdigest()
        return out

    def assert_inventory_unchanged(self, before, after):
        for path, digest in before.items():
            self.assertEqual(after.get(path), digest,
                             "changed file %s" % path)
        for path in after:
            if path not in before:
                self.assertTrue(path.endswith(".lock"),
                                "new file %s" % path)

    def invoke(self, func):
        buf = io.StringIO()
        code = None
        with contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(buf):
            try:
                code = func()
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 2
                if isinstance(exc.code, str):
                    buf.write(exc.code)
        self.assertEqual(self.network["n"], 0,
                         "network fake was called")
        return code, buf.getvalue()

    def assert_tombstone_refusal(self, result, category):
        code, out, before, after, mint_delta = result
        self.assertEqual(code, 2, out)
        self.assertEqual(mint_delta, 0, out)
        self.assertIn("tombstone", out.lower())
        self.assertIn(category, out)
        self.assertIn(TOMB_CODE_HASH[:12], out)
        leg_hash = make_tombstone(category)["leg_set_hash"]
        self.assertIn(leg_hash[:12], out)
        self.assertNotIn(TOMB_CODE, out)
        self.assert_inventory_unchanged(before, after)

    def fake_create(self, sels, attempts=3):
        self.mints["n"] += 1
        return ({"code": "NEWCODE1",
                 "loadUrl": "https://www.sportybet.com/ng/"
                            "?shareCode=NEWCODE1",
                 "ticket_legs": len(sels)},
                {"bizCode": 10000})

    def run_early(self, force=False, generation=TOMB_GEN,
                  journal_doc=None, suite_ok=True):
        run = self.run_dir()
        self.write_json(os.path.join(run, "early_slips.json"),
                        {"slips": [{"name": "early_slip",
                                    "legs": [tomb_slip_leg()],
                                    "combined_odds": 1.5}]})
        journal = os.path.join(run, "early_booking_journal.json")
        self.write_json(journal, journal_doc or {
            "slips": {},
            "cancelled_tombstones": [
                make_tombstone("early_slip",
                               generation=generation)]})
        early = self.early
        self.patch(early, "RUN", run)
        self.patch(early, "DATE", "2026-12-26")
        self.patch(early, "JOURNAL", journal)

        def suite_gate(_run):
            if not suite_ok:
                print("suite gate STOP: red suite record")
            return suite_ok
        self.patch(early, "suite_gate_or_stop", suite_gate)
        self.patch(early.board_generation, "resolve_generation",
                   lambda *a, **k: TOMB_GEN)
        self.patch(early.board_generation, "conflict_in_paths",
                   lambda paths: None)
        self.patch(early.safety_gates,
                   "authoritative_withheld_block",
                   lambda *a, **k: None)
        self.patch(early, "executing_head",
                   lambda *a, **k: ("a" * 40, "executing head aaaa"))
        self.patch(early, "assess_release_composition",
                   lambda *a, **k: {"booking_allowed": True,
                                    "failures": []})
        self.patch(early, "bind_live",
                   lambda leg, cache: (
                       tomb_bound_sel(leg["eventId"]), None))

        def post_share(payload, timeout=60):
            self.mints["n"] += 1
            return ({"code": "NEWCODE1",
                     "loadUrl": "https://www.sportybet.com/ng/"
                                "?shareCode=NEWCODE1",
                     "ticket_legs": 1}, None)
        self.patch(early, "post_share", post_share)
        sys.argv = ["book_early_slips.py", "--book"] + \
            (["--force"] if force else [])
        before = self.inventory(run)
        code, out = self.invoke(early.main)
        return code, out, before, self.inventory(run)

    def run_feeling(self, force=False, generation=TOMB_GEN,
                    event="sr:match:1", journal_doc=None,
                    code_doc=None):
        run = self.run_dir()
        self.write_json(os.path.join(run, "feeling_lucky.json"), {
            "date": "2026-12-26",
            "board_fingerprint": "a" * 64,
            "legs": [tomb_slip_leg(event)]})
        self.write_json(
            os.path.join(run, "feeling_lucky_journal.json"),
            journal_doc or {
                "slips": {},
                "cancelled_tombstones": [
                    make_tombstone("feeling_lucky",
                                   generation=generation)]})
        if code_doc is not None:
            self.write_json(
                os.path.join(run, "feeling_lucky_code.json"),
                code_doc)
        feeling = self.feeling
        self.patch(feeling, "suite_gate_or_stop", lambda run: True)
        self.patch(feeling, "executing_head",
                   lambda *a, **k: ("a" * 40, "executing head aaaa"))
        self.patch(feeling, "assess_release_composition",
                   lambda *a, **k: {"booking_allowed": True,
                                    "failures": []})
        self.patch(feeling.board_generation, "resolve_generation",
                   lambda *a, **k: TOMB_GEN)
        self.patch(feeling.board_generation, "conflict_in_paths",
                   lambda paths: None)
        self.patch(feeling.safety_gates, "delivered_board_block",
                   lambda *a, **k: None)
        self.patch(feeling, "RATE_LIMIT_WAIT_S", 0)
        self.patch(feeling.bms, "bind_live",
                   lambda leg, cache: (
                       tomb_bound_sel(leg["eventId"]), None))
        self.patch(feeling.bms, "create_code", self.fake_create)
        sys.argv = ["book_feeling_lucky.py", "--run-dir", run] + \
            (["--force"] if force else [])
        before = self.inventory(run)
        code, out = self.invoke(feeling.main)
        return code, out, before, self.inventory(run)

    def run_main(self, force=False, generation=TOMB_GEN):
        run = self.run_dir()
        leg = tomb_slip_leg()
        self.write_json(
            os.path.join(run, "booking_2026-12-26_journal.json"),
            {"slips": {},
             "cancelled_tombstones": [
                 make_tombstone("three_odds",
                                generation=generation)]})
        bms = self.bms
        self.patch(bms, "suite_gate_or_stop", lambda run: True)
        self.patch(bms.safety_gates,
                   "authoritative_withheld_block",
                   lambda *a, **k: None)
        self.patch(bms, "executing_head",
                   lambda *a, **k: ("a" * 40, "executing head aaaa"))
        self.patch(bms, "assess_release_composition",
                   lambda *a, **k: {"booking_allowed": True,
                                    "failures": []})
        contract = types.SimpleNamespace(
            enforce_slip_contract=lambda cat, legs, pool=None:
                (legs, []),
            assert_slip_contract=lambda *a: None,
            _singles_index_of=lambda name: None,
            stable_slip_id=lambda cat, idx: "slip-id",
            p_category_for=lambda cat: cat,
            verify_manifest=lambda manifest: True)
        self.patch(bms, "_contract_mod", contract)
        parity = types.SimpleNamespace(
            normalize_category=lambda cat: cat,
            bind_drift=lambda leg, odds: (None, 1.5, odds),
            drift_flag=lambda *a, **k: None)
        self.patch(bms, "_parity_mod", parity)
        self.patch(bms, "_reprice_reason", lambda *a, **k: None)
        self.patch(bms, "_main_generation_id", lambda run: TOMB_GEN)
        self.patch(bms.board_generation, "conflict_in_paths",
                   lambda paths: None)
        self.patch(bms, "load_slips", lambda: {
            "slips": [{"name": "3 odds", "category": "three_odds",
                       "legs": [leg]}]})
        self.patch(bms, "validate_new_board_categories",
                   lambda *a, **k: None)
        self.patch(bms, "load_verdicts", lambda: ([], {}))
        self.patch(bms, "categories",
                   lambda *a, **k: ({"three_odds": [leg]}, [],
                                    [leg]))
        self.patch(bms, "verify_against_slips",
                   lambda *a, **k: (True, []))
        self.patch(bms, "_load_early_codes",
                   lambda: {"slips": []})
        self.patch(bms, "_load_early_booking",
                   lambda: {"slips": {}})
        self.patch(bms, "bind_live",
                   lambda leg, cache: (
                       tomb_bound_sel(leg["eventId"]), None))
        self.patch(bms, "kickoff_recheck", lambda sel: True)
        self.patch(bms, "create_code", self.fake_create)
        shadow = types.SimpleNamespace(
            assert_no_shadow_in_slips=lambda *a, **k: None,
            ShadowLegInSlipError=type("ShadowLegInSlipError",
                                      (Exception,), {}))
        old_shadow = sys.modules.get("shadow")
        sys.modules["shadow"] = shadow
        self.addCleanup(
            lambda: sys.modules.__setitem__("shadow", old_shadow)
            if old_shadow is not None
            else sys.modules.pop("shadow", None))
        sys.argv = ["book_main_slips.py", "--book", "--fallback",
                    "--run-dir", run, "--out-dir", run] + \
            (["--force"] if force else [])
        before = self.inventory(run)
        code, out = self.invoke(bms.main)
        return code, out, before, self.inventory(run)

    def run_pipeline(self, force=False, generation=TOMB_GEN):
        run = self.run_dir()
        leg = tomb_slip_leg()
        slip = {"name": "3 odds", "category": "three_odds",
                "legs": [leg]}
        self.write_json(
            os.path.join(run, "booking_2026-12-26_journal.json"),
            {"slips": {},
             "cancelled_tombstones": [
                 make_tombstone("three_odds",
                                generation=generation)]})
        self.patch(BSA, "suite_gate_or_stop", lambda run: True)
        self.patch(BSA.board_generation, "resolve_from_files",
                   lambda *a, **k: TOMB_GEN)
        self.patch(BSA.board_generation, "conflict_in_paths",
                   lambda paths: None)
        self.patch(BSA, "require_slip_gate", lambda: None)
        self.patch(BSA, "executing_head",
                   lambda *a, **k: ("a" * 40, "executing head aaaa"))
        self.patch(BSA, "refuse_if_withheld",
                   lambda *a, **k: None)
        self.patch(BSA, "load_slips",
                   lambda run: ({"slips": [slip]}, [slip]))
        self.patch(BSA, "_load_slips_config", lambda cfg: None)
        self.patch(BSA, "booking_order_slips",
                   lambda slips, cfg, doc: slips)
        self.patch(BSA, "load_early_codes",
                   lambda run: {"slips": []})
        self.patch(BSA, "load_early_booking",
                   lambda run: {"slips": {}})

        def fetch_listing():
            self.network["n"] += 0
            return {}
        self.patch(BSA, "fetch_listing", fetch_listing)
        self.patch(BSA, "_build_reprice_ctx",
                   lambda *a, **k: None)

        class FakeFetcher:
            def __init__(self, cache):
                self.pacer = types.SimpleNamespace(interval=0)

            def prefetch(self, eids, label="", deadline=None):
                return {"fetched": 0, "cached": 0, "errors": 0,
                        "elapsed": 0.0}
        self.patch(BSA, "EventFetcher", FakeFetcher)
        self.patch(BSA, "bind_leg",
                   lambda leg, cache, listing, ctx, **kw:
                       (tomb_bound_sel(leg["eventId"]), None, {}))
        self.patch(BSA, "_reprice_reason", lambda *a, **k: None)
        self.patch(BSA, "enforce_exact_legs",
                   lambda name, cat, current, cfg: (current, []))
        self.patch(BSA, "slip_target",
                   lambda *a, **k: (1, None, None, 50, False,
                                    "plain"))
        self.patch(BSA, "backfill_after_gate",
                   lambda *a, **k: [])
        self.patch(BSA, "build_bind_audit", lambda *a, **k: {})
        self.audit_writes = {"n": 0}

        def write_audit(out_dir, date, mode, audit):
            self.audit_writes["n"] += 1
            return os.path.join(out_dir, "bind_audit.json")
        self.patch(BSA, "write_bind_audit", write_audit)
        self.patch(BSA, "create_code", self.fake_create)
        self.patch(BSA, "verify_code",
                   lambda *a, **k: (True, {}))
        sys.argv = ["book_slips_api.py", "--book",
                    "--run-dir", run] + \
            (["--force"] if force else [])
        before = self.inventory(run)
        code, out = self.invoke(BSA.main)
        return code, out, before, self.inventory(run)

    def four_bookers(self, **kwargs):
        out = []
        for category, runner in (
                ("early_slip", self.run_early),
                ("feeling_lucky", self.run_feeling),
                ("three_odds", self.run_main),
                ("three_odds", self.run_pipeline)):
            before_mints = self.mints["n"]
            result = runner(**kwargs)
            out.append((category, result + (
                self.mints["n"] - before_mints,)))
        return out

    def test_tombstone_blocks_after_hand_deletion(self):
        # Slip entry deleted by hand, code file and receipts
        # absent, no rival skip cause: the tombstone alone stops
        # every booker before any mint.
        for category, result in self.four_bookers():
            with self.subTest(category=category):
                self.assert_tombstone_refusal(result, category)

    def test_tombstone_blocks_under_force(self):
        for category, result in self.four_bookers(force=True):
            with self.subTest(category=category):
                self.assert_tombstone_refusal(result, category)

    def test_force_without_tombstone_unchanged(self):
        entry = {"status": "booked", "code": "OLDCODE12",
                 "generation_id": TOMB_GEN,
                 "board_fingerprint": "a" * 64,
                 "booked": 1, "totalOdds": 1.5}
        code, out, _before, _after = self.run_feeling(
            force=True,
            journal_doc={"slips": {"feeling_lucky": entry}},
            code_doc={"generation_id": TOMB_GEN,
                      "board_fingerprint": "a" * 64})
        self.assertEqual(code, 0, out)
        self.assertEqual(self.mints["n"], 1, out)

    def test_tombstone_malformed_aborts(self):
        base = make_tombstone("three_odds")
        variants = []
        for field, bad in (("code_hash", "xyz"),
                           ("leg_set_hash", "xyz"),
                           ("category", 7),
                           ("generation_id", 7),
                           ("cancelled_at_utc", "not-a-time"),
                           ("reason", 7)):
            row = dict(base, **{field: bad})
            variants.append((field, row))
        row = dict(base)
        del row["reason"]
        variants.append(("reason", row))
        variants.append(("code", dict(base, code=TOMB_CODE)))
        for field, row in variants:
            with self.subTest(field=field):
                with self.assertRaises(ValueError) as ctx:
                    booking_journal.validate_journal(
                        {"slips": {},
                         "cancelled_tombstones": [row]})
                self.assertIn(field, str(ctx.exception))
                self.assertNotIn(TOMB_CODE, str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            booking_journal.validate_journal(
                {"slips": {}, "cancelled_tombstones": "nope"})
        self.assertIn("cancelled_tombstones", str(ctx.exception))
        # Gate order: a corrupt tombstone beside a red suite
        # aborts named before any mint and touches nothing.
        # Journal validation now runs before the suite gate,
        # so the abort names the tombstone, raw absent.
        bad = dict(base, code_hash="xyz")
        code, out, before, after = self.run_early(
            suite_ok=False,
            journal_doc={"slips": {},
                         "cancelled_tombstones": [bad]})
        self.assertEqual(code, 2, out)
        self.assertIn("tombstone", out.lower())
        self.assertEqual(self.mints["n"], 0)
        self.assert_inventory_unchanged(before, after)

    def test_tombstone_non_list_shapes_abort_named(self):
        # Lane755 low: null validated empty everywhere and the
        # writer crashed uncaught. Absent still validates
        # empty; every present non-list aborts naming the
        # field and shape class, raw value never echoed.
        self.assertEqual(
            booking_journal.validate_tombstones({"slips": {}}),
            [])
        leg_hash = make_tombstone("three_odds")["leg_set_hash"]
        shapes = (("null", None), ("string", "SECRETCODE1"),
                  ("object", {}), ("number", 7),
                  ("boolean", True))
        for label, bad in shapes:
            with self.subTest(shape=label):
                doc = {"slips": {}, "cancelled_tombstones": bad}
                with self.assertRaises(ValueError) as ctx:
                    booking_journal.validate_journal(doc)
                message = str(ctx.exception)
                self.assertTrue("cancelled_tombstones" in message)
                self.assertTrue(label in message)
                self.assertFalse("SECRETCODE1" in message)
                # Writer refuses by name, journal bytes intact.
                run = self.run_dir()
                path = os.path.join(run, "journal.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                with open(path, "rb") as fh:
                    before = fh.read()
                with self.assertRaises(ValueError) as ctx:
                    booking_journal.record_cancelled_tombstone(
                        path, TOMB_CODE, "three_odds", TOMB_GEN,
                        leg_hash, "cancelled; do not use",
                        cancelled_at_utc="2026-12-26T01:00:00+00:00")
                self.assertTrue(
                    "cancelled_tombstones" in str(ctx.exception))
                self.assertFalse(
                    "SECRETCODE1" in str(ctx.exception))
                with open(path, "rb") as fh:
                    self.assertEqual(fh.read(), before)
                # Receipts cross-check names it, never empty.
                failures = delivery_receipts.cross_check_tombstones(
                    {"generation_id": TOMB_GEN,
                     "cancelled_codes": [], "corrections": [],
                     "receipts": []}, [doc])
                joined = " ".join(failures)
                self.assertTrue("cancelled_tombstones" in joined)
                self.assertFalse("SECRETCODE1" in joined)

    def test_tombstone_duplicate_identical_aborts(self):
        row = make_tombstone("three_odds")
        with self.assertRaises(ValueError) as ctx:
            booking_journal.validate_journal(
                {"slips": {},
                 "cancelled_tombstones": [row, dict(row)]})
        self.assertIn(TOMB_CODE_HASH[:12], str(ctx.exception))
        self.assertNotIn(TOMB_CODE, str(ctx.exception))

    def test_tombstone_writer_append_only(self):
        run = self.run_dir()
        path = os.path.join(run, "journal.json")
        leg_hash = make_tombstone("three_odds")["leg_set_hash"]
        first = booking_journal.record_cancelled_tombstone(
            path, TOMB_CODE, "three_odds", TOMB_GEN, leg_hash,
            "cancelled; do not use",
            cancelled_at_utc="2026-12-26T01:00:00+00:00")
        self.assertEqual(first["code_hash"], TOMB_CODE_HASH)
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
        self.assertNotIn(TOMB_CODE, raw)
        before = self.inventory(run)
        again = booking_journal.record_cancelled_tombstone(
            path, TOMB_CODE, "three_odds", TOMB_GEN, leg_hash,
            "cancelled; do not use",
            cancelled_at_utc="2026-12-26T01:00:00+00:00")
        self.assertEqual(again, first)
        self.assert_inventory_unchanged(before,
                                        self.inventory(run))
        booking_journal.record_cancelled_tombstone(
            path, "OTHERCODE1", "three_odds", TOMB_GEN, leg_hash,
            "reissued code also cancelled",
            cancelled_at_utc="2026-12-26T02:00:00+00:00")
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(len(doc["cancelled_tombstones"]), 2)
        self.assertEqual(doc["cancelled_tombstones"][0], first)

    def test_tombstone_writer_conflict_refuses(self):
        run = self.run_dir()
        path = os.path.join(run, "journal.json")
        leg_hash = make_tombstone("three_odds")["leg_set_hash"]
        booking_journal.record_cancelled_tombstone(
            path, TOMB_CODE, "three_odds", TOMB_GEN, leg_hash,
            "cancelled; do not use",
            cancelled_at_utc="2026-12-26T01:00:00+00:00")
        before = self.inventory(run)
        conflicts = (
            ("category", ("steady_5", TOMB_GEN, leg_hash)),
            ("generation_id",
             ("three_odds", "2026-12-27-main-010000-abcdef12",
              leg_hash)),
            ("leg_set_hash", ("three_odds", TOMB_GEN, "b" * 64)))
        for field, args in conflicts:
            with self.subTest(field=field):
                with self.assertRaises(ValueError) as ctx:
                    booking_journal.record_cancelled_tombstone(
                        path, TOMB_CODE, args[0], args[1], args[2],
                        "conflicting record")
                self.assertIn(field, str(ctx.exception))
                self.assertNotIn(TOMB_CODE, str(ctx.exception))
                self.assert_inventory_unchanged(
                    before, self.inventory(run))

    def test_receipts_tombstone_cross_check(self):
        receipts = {"generation_id": TOMB_GEN,
                    "cancelled_codes": [TOMB_CODE],
                    "corrections": [], "receipts": []}
        failures = delivery_receipts.cross_check_tombstones(
            receipts, [{"slips": {}}])
        self.assertTrue(failures)
        self.assertIn(TOMB_CODE_HASH[:12], " ".join(failures))
        self.assertNotIn(TOMB_CODE, " ".join(failures))
        # Category is named where a journal entry proves it.
        journal = {"slips": {"3 odds": {
            "code": TOMB_CODE, "category": "three_odds",
            "booked": 1, "totalOdds": 1.5}}}
        failures = delivery_receipts.cross_check_tombstones(
            receipts, [journal])
        self.assertIn("three_odds", " ".join(failures))
        # Orphan tombstone: no receipts cancellation names it.
        empty = {"generation_id": TOMB_GEN, "cancelled_codes": [],
                 "corrections": [], "receipts": []}
        failures = delivery_receipts.cross_check_tombstones(
            empty, [{"slips": {},
                     "cancelled_tombstones": [
                         make_tombstone("three_odds")]}])
        self.assertTrue(failures)
        self.assertIn("three_odds", " ".join(failures))
        self.assertIn(TOMB_CODE_HASH[:12], " ".join(failures))
        self.assertNotIn(TOMB_CODE, " ".join(failures))
        # Matching pair passes both directions.
        failures = delivery_receipts.cross_check_tombstones(
            receipts, [{"slips": {},
                        "cancelled_tombstones": [
                            make_tombstone("three_odds")]}])
        self.assertEqual(failures, [])

    def test_tombstone_extra_key_never_echoes(self):
        # Lane781 low: a code-shaped extra field name echoed in
        # row validation, assess print and cross-check. Extra
        # fields are count and shape only; a known field name
        # from the closed allowlist may still be named, and
        # missing fields are closed tombstone names only.
        secret = "ZXQSECRET99"
        row = dict(make_tombstone("three_odds"), **{secret: 1})
        with self.assertRaises(ValueError) as ctx:
            booking_journal.validate_journal(
                {"slips": {}, "cancelled_tombstones": [row]})
        message = str(ctx.exception)
        self.assertFalse(secret in message)
        self.assertTrue("extra 1 unrecognised field" in message)
        self.assertTrue("shape" in message)
        # Cross-check direct route carries the same message.
        failures = delivery_receipts.cross_check_tombstones(
            {"generation_id": TOMB_GEN, "cancelled_codes": [],
             "corrections": [], "receipts": []},
            [{"slips": {}, "cancelled_tombstones": [row]}])
        self.assertFalse(secret in " ".join(failures))
        # Writer route: journal on disk, bytes unchanged.
        run = self.run_dir()
        path = os.path.join(run, "journal.json")
        doc = {"slips": {}, "cancelled_tombstones": [row]}
        self.write_json(path, doc)
        with open(path, "rb") as fh:
            before = fh.read()
        leg_hash = make_tombstone("three_odds")["leg_set_hash"]
        with self.assertRaises(ValueError) as ctx:
            booking_journal.record_cancelled_tombstone(
                path, TOMB_CODE, "three_odds", TOMB_GEN, leg_hash,
                "cancelled; do not use",
                cancelled_at_utc="2026-12-26T01:00:00+00:00")
        self.assertFalse(secret in str(ctx.exception))
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), before)
        # Known extra field name is named; missing is closed.
        row = dict(make_tombstone("three_odds"), code=TOMB_CODE)
        del row["reason"]
        with self.assertRaises(ValueError) as ctx:
            booking_journal.validate_journal(
                {"slips": {}, "cancelled_tombstones": [row]})
        message = str(ctx.exception)
        self.assertTrue("missing reason" in message)
        self.assertTrue("code" in message)
        self.assertFalse(TOMB_CODE in message)

    def test_cross_check_category_generation_never_echo(self):
        # Journal-authored category and generation values are
        # arbitrary text. Cross-check failures name a closed
        # category or shape only, and a generation by strict
        # board shape or hash prefix, never raw.
        secret_cat = "ZXQCAT99"
        secret_gen = "ZXQGEN99"
        row = make_tombstone(secret_cat, generation=secret_gen)
        failures = delivery_receipts.cross_check_tombstones(
            {"generation_id": secret_gen, "cancelled_codes": [],
             "corrections": [], "receipts": []},
            [{"slips": {}, "cancelled_tombstones": [row]}])
        joined = " ".join(failures)
        self.assertTrue(failures)
        self.assertFalse(secret_cat in joined)
        self.assertFalse(secret_gen in joined)
        self.assertTrue("unrecognised category" in joined)
        self.assertTrue("generation sha256:" in joined)
        # Category proven by a journal entry, same rule.
        receipts = {"generation_id": TOMB_GEN,
                    "cancelled_codes": [TOMB_CODE],
                    "corrections": [], "receipts": []}
        journal = {"slips": {"3 odds": {
            "code": TOMB_CODE, "category": secret_cat,
            "booked": 1, "totalOdds": 1.5}}}
        failures = delivery_receipts.cross_check_tombstones(
            receipts, [journal])
        self.assertFalse(secret_cat in " ".join(failures))
        # Refusal line: arbitrary labels sanitized, known
        # category and strict generation still named.
        line = booking_journal.tombstone_refusal(
            row, secret_cat, secret_gen)
        self.assertFalse(secret_cat in line)
        self.assertFalse(secret_gen in line)
        line = booking_journal.tombstone_refusal(
            make_tombstone("three_odds"), "three_odds", TOMB_GEN)
        self.assertTrue("three_odds" in line)
        self.assertTrue(TOMB_GEN in line)

    def test_booking_error_text_never_echoes_raw_values(self):
        # Audit sweep: journal entry name and status, leg
        # identity, and receipt channel, kind, status and
        # correction refusals carry shape or closed names
        # only, never the raw arbitrary value.
        secret = "ZXQSECRET99"
        with self.assertRaises(ValueError) as ctx:
            booking_journal.validate_journal(
                {"slips": {secret: {"status": secret}}})
        self.assertFalse(secret in str(ctx.exception))
        for bad_leg in (secret, {"eventId": secret}):
            with self.assertRaises(ValueError) as ctx:
                booking_journal.leg_set_hash([bad_leg])
            self.assertFalse(secret in str(ctx.exception))
        run = self.run_dir()
        for kwargs in ({"channel": secret, "kind": "board"},
                       {"channel": "main", "kind": secret},
                       {"channel": "main", "kind": "board",
                        "status": secret},
                       {"channel": "main", "kind": "withheld",
                        "correction_id": secret,
                        "message_id": "m1", "text": "held"}):
            with self.assertRaises(
                    delivery_receipts.ReceiptError) as ctx:
                delivery_receipts.record_receipt(run, **kwargs)
            self.assertFalse(secret in str(ctx.exception))

    def test_tombstone_different_leg_set_proceeds(self):
        code, out, _before, _after = self.run_feeling(
            event="sr:match:2")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.mints["n"], 1, out)

    def test_tombstone_null_generation_blocks(self):
        for category, result in self.four_bookers(
                force=True, generation=None):
            with self.subTest(category=category):
                self.assert_tombstone_refusal(result, category)
                self.assertIn("null generation", result[1])

    def test_journal_without_tombstones_validates(self):
        doc = booking_journal.validate_journal({"slips": {}})
        self.assertEqual(doc["slips"], {})
        doc = booking_journal.validate_journal({"slips": {
            "3 odds": {"code": "ABC123", "booked": 1,
                       "totalOdds": 1.5, "verified": True}}})
        self.assertEqual(doc["slips"]["3 odds"]["code"], "ABC123")
        self.assertIsNone(booking_journal.tombstone_match(
            {"slips": {}}, "three_odds", TOMB_GEN, "b" * 64))

    def test_declare_correction_chain_never_echoes_conflict(self):
        # Lane797 low: the sanitised ReceiptError was raised
        # inside the except block, so a formatted traceback
        # still printed the raw generation conflict text from
        # source artefacts. Message and chain both stay clean.
        import traceback
        secret = "ZXQCHAIN99"
        run = self.run_dir()
        self.write_json(os.path.join(run, "verdicts.json"),
                        {"generation_conflict":
                         "conflict beside %s" % secret})
        with self.assertRaises(
                delivery_receipts.ReceiptError) as ctx:
            delivery_receipts.declare_correction(
                run, correction_id="c1")
        exc = ctx.exception
        self.assertFalse(secret in str(exc))
        formatted = "".join(traceback.format_exception(
            type(exc), exc, exc.__traceback__))
        self.assertFalse(secret in formatted)
        self.assertTrue(exc.__suppress_context__)

    def test_merged_receipts_conflict_sanitised_at_source(self):
        # Lane797 related surface: the merged receipts document
        # carried generation_conflict text raw in memory and
        # Feeling Lucky copies that field from the merged doc.
        # Sanitise at the merge source: hash prefix label with
        # shape and length class, truthiness kept, raw absent
        # from the whole merged document.
        secret = "ZXQMERGE99"
        secret_row = "ZXQROW99"
        run = self.run_dir()
        doc = {
            "schema": delivery_receipts.SCHEMA,
            "correction_id": "c1",
            "prior_withheld_message_id": None,
            "generation_id": None,
            "generation_conflict": "top conflict %s" % secret,
            "cancelled_codes": [],
            "corrections": [{
                "correction_id": "c1",
                "prior_withheld_message_id": None,
                "cancelled_codes": [],
                "generation_id": None,
                "generation_conflict":
                    "row conflict %s" % secret_row,
            }],
            "receipts": [],
        }
        self.write_json(os.path.join(
            run, "delivery_receipts.json"), doc)
        merged = delivery_receipts.load_delivery_receipts_set(run)
        self.assertTrue(merged["generation_conflict"])
        dumped = json.dumps(merged)
        self.assertFalse(secret in dumped)
        self.assertFalse(secret_row in dumped)
        self.assertTrue("sha256:" in merged["generation_conflict"])
        self.assertTrue("shape" in merged["generation_conflict"])
        self.assertTrue("length class"
                        in merged["generation_conflict"])
        # The exact copy both Feeling Lucky paths make.
        delivery_source = {
            "generation_id": merged.get("generation_id"),
            "generation_conflict":
                merged.get("generation_conflict")}
        self.assertFalse(secret in json.dumps(delivery_source))
        self.assertTrue(delivery_source["generation_conflict"])

    def test_merged_deep_conflict_sanitised_everywhere(self):
        # Lane844 residual: validation does not close extra
        # fields and the merge copied receipt rows verbatim and
        # declaration rows shallowly, so a receipt row own
        # generation_conflict and nested subrecords inside
        # correction and receipt rows carried raw conflict text
        # into the merged document. Deep-sanitise every
        # generation_conflict anywhere in merged declarations
        # and receipts through the one helper. Truthiness kept,
        # raw absent from the whole dumped document, boolean
        # absence only.
        secrets = ["ZXQRECEIPT99", "ZXQNESTC99", "ZXQNESTR99"]
        run = self.run_dir()
        doc = {
            "schema": delivery_receipts.SCHEMA,
            "correction_id": "c1",
            "prior_withheld_message_id": None,
            "generation_id": None,
            "generation_conflict": None,
            "cancelled_codes": [],
            "corrections": [{
                "correction_id": "c1",
                "prior_withheld_message_id": None,
                "cancelled_codes": [],
                "generation_id": None,
                "generation_conflict": None,
                "checks": [{"generation_conflict":
                            "nested correction %s" % secrets[1]}],
            }],
            "receipts": [{
                "channel": "main",
                "kind": "board",
                "status": "failed",
                "sequence": 1,
                "correction_id": "c1",
                "message_id": None,
                "text": None,
                "text_sha256": None,
                "sent_at": None,
                "generation_conflict":
                    "receipt own %s" % secrets[0],
                "audit": {"generation_conflict":
                          "nested receipt %s" % secrets[2]},
            }],
        }
        self.write_json(os.path.join(
            run, "delivery_receipts.json"), doc)
        merged = delivery_receipts.load_delivery_receipts_set(run)
        self.assertTrue(merged["generation_conflict"])
        dumped = json.dumps(merged)
        for secret in secrets:
            self.assertFalse(secret in dumped)
        receipt = merged["receipts"][0]
        self.assertTrue(receipt["generation_conflict"])
        self.assertTrue(
            "sha256:" in receipt["generation_conflict"])
        self.assertTrue(
            receipt["audit"]["generation_conflict"])
        self.assertTrue(
            "sha256:" in receipt["audit"]["generation_conflict"])
        nested = merged["corrections"][0]["checks"][0]
        self.assertTrue(nested["generation_conflict"])
        self.assertTrue(
            "sha256:" in nested["generation_conflict"])

    def test_merged_duplicate_declaration_conflict_carried(self):
        # Lane844 observation: a duplicate declaration whose
        # conflict arrives only in the second sibling file
        # merged with top level truthy but the row falsy.
        # Carry the label into the existing row so row
        # truthiness stays honest, raw absent.
        marker = "ZXQSIBLING99"
        run = self.run_dir()

        def doc(conflict):
            return {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": "c1",
                "prior_withheld_message_id": None,
                "generation_id": None,
                "generation_conflict": conflict,
                "cancelled_codes": [],
                "corrections": [{
                    "correction_id": "c1",
                    "prior_withheld_message_id": None,
                    "cancelled_codes": [],
                    "generation_id": None,
                    "generation_conflict": conflict,
                }],
                "receipts": [],
            }

        self.write_json(os.path.join(
            run, "delivery_receipts.json"), doc(None))
        self.write_json(os.path.join(
            run, "delivery_receipts_correction2.json"),
            doc("sibling conflict %s" % marker))
        merged = delivery_receipts.load_delivery_receipts_set(run)
        self.assertTrue(merged["generation_conflict"])
        row = merged["corrections"][0]
        self.assertTrue(row["generation_conflict"])
        self.assertTrue("sha256:" in row["generation_conflict"])
        self.assertFalse(marker in json.dumps(merged))

    def test_merged_deep_conflict_beyond_recursion_limit(self):
        # Lane867 residual: the recursive sanitise helper raised
        # RecursionError on a receipt extra nested 500 levels of
        # record plus list around a generation_conflict, while
        # parse, the iterative conflict searchers, and dump each
        # handle depth 2000. The copy must be iterative with an
        # explicit stack so planted depth merges labelled with
        # top truthy instead of crashing gate and Feeling
        # readers. Falsy conflict and a legitimate leaf at the
        # same depth keep their value. Boolean absence only.
        secret = "ZXQDEEP99"
        for depth in (500, 2000):
            with self.subTest(depth=depth):
                node = {"generation_conflict":
                        "deep conflict %s" % secret}
                for _ in range(depth):
                    node = {"extra": [node]}
                run = self.run_dir()
                doc = {
                    "schema": delivery_receipts.SCHEMA,
                    "correction_id": "c1",
                    "prior_withheld_message_id": None,
                    "generation_id": None,
                    "generation_conflict": None,
                    "cancelled_codes": [],
                    "corrections": [{
                        "correction_id": "c1",
                        "prior_withheld_message_id": None,
                        "cancelled_codes": [],
                        "generation_id": None,
                        "generation_conflict": None,
                    }],
                    "receipts": [{
                        "channel": "main",
                        "kind": "board",
                        "status": "failed",
                        "sequence": 1,
                        "correction_id": "c1",
                        "message_id": None,
                        "text": None,
                        "text_sha256": None,
                        "sent_at": None,
                        "audit": node,
                    }],
                }
                with open(os.path.join(
                        run, "delivery_receipts.json"),
                        "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(doc))
                merged = delivery_receipts.load_delivery_receipts_set(
                    run)
                self.assertTrue(merged["generation_conflict"])
                self.assertFalse(secret in json.dumps(merged))
                leaf = merged["receipts"][0]["audit"]
                for _ in range(depth):
                    leaf = leaf["extra"][0]
                self.assertTrue(leaf["generation_conflict"])
                self.assertTrue(
                    "sha256:" in leaf["generation_conflict"])
        node = {"generation_conflict": None, "note": "kept"}
        for _ in range(2000):
            node = {"extra": [node]}
        run = self.run_dir()
        doc = {
            "schema": delivery_receipts.SCHEMA,
            "correction_id": "c1",
            "prior_withheld_message_id": None,
            "generation_id": None,
            "generation_conflict": None,
            "cancelled_codes": [],
            "corrections": [{
                "correction_id": "c1",
                "prior_withheld_message_id": None,
                "cancelled_codes": [],
                "generation_id": None,
                "generation_conflict": None,
            }],
            "receipts": [{
                "channel": "main",
                "kind": "board",
                "status": "failed",
                "sequence": 1,
                "correction_id": "c1",
                "message_id": None,
                "text": None,
                "text_sha256": None,
                "sent_at": None,
                "audit": node,
            }],
        }
        with open(os.path.join(
                run, "delivery_receipts.json"),
                "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc))
        merged = delivery_receipts.load_delivery_receipts_set(run)
        self.assertIsNone(merged["generation_conflict"])
        leaf = merged["receipts"][0]["audit"]
        for _ in range(2000):
            leaf = leaf["extra"][0]
        self.assertIsNone(leaf["generation_conflict"])
        self.assertEqual(leaf["note"], "kept")
