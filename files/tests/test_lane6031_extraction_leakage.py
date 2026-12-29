"""Lane 6031 extraction leakage regression.

Injected seams only. Nothing books a real code, logs in or
stakes. Bind refusal text is untrusted: a code, credential or
address inside it must never reach output or journal. Only
allowlisted internal bind codes survive. Generation stamps are
reported as bounded safe label plus hash, never raw. Both
generation stamps absent must hold native chosen booking, while
a mapped population still holds under decision A7.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

import oracle_native_caller as caller  # noqa: E402
from test_lane4788_oracle_native_caller import entry, leg, reload_leg  # noqa: E402

SECRET = "CODE99 token=sekritvalue 12 Secret Street Lagos"


class Lane6031Test(unittest.TestCase):
    def journal(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return td.name, os.path.join(td.name, "journal.json")

    def read_text(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def assert_no_leak(self, *texts):
        blob = "\n".join(texts)
        for needle in ("CODE99", "sekritvalue", "Secret Street",
                       "token="):
            self.assertNotIn(needle, blob)

    def test_bind_exception_generic_no_leak_retry_success(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        created = []

        def bind(_leg):
            raise RuntimeError(SECRET)

        mint = caller.make_booker_mint(
            bind, create_code=lambda sels: created.append(sels))
        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(created, [])
        row = result["rows"][0]
        self.assertEqual(row["decision"], "bind_refused_retryable")
        self.assert_no_leak(json.dumps(result), self.read_text(path))
        record = json.loads(self.read_text(path))["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "failed")
        self.assertTrue(record["retryable"])
        good = caller.make_booker_mint(
            lambda _leg: ({"eventId": "sr:match:1"}, None, {}),
            create_code=lambda sels: ({"code": "RETRY9",
                                       "loadUrl": None}, {}))
        again = caller.book_native_entries(
            rows, path, mint=good,
            reload=lambda code: {"legs": [reload_leg(leg(1))]})
        self.assertEqual(again["rows"][0]["decision"], "booked")
        self.assertEqual(again["minted"], 1)

    def test_tuple_refusal_allowlist_only_no_leak(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        mint = caller.make_booker_mint(
            lambda _leg: (None, SECRET, {}),
            create_code=lambda sels: ({"code": "NOPE99"}, {}))
        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(result["rows"][0]["decision"],
                         "bind_refused_retryable")
        self.assert_no_leak(json.dumps(result), self.read_text(path))
        # Allowlisted internal code survives by name.
        _run2, path2 = self.journal()
        mint2 = caller.make_booker_mint(
            lambda _leg: (None, "BOOK_AS_NOT_OFFERED", {}),
            create_code=lambda sels: ({"code": "NOPE98"}, {}))
        result2 = caller.book_native_entries(rows, path2, mint=mint2)
        self.assertIn("BOOK_AS_NOT_OFFERED",
                      result2["rows"][0]["reason"])
        self.assertIn("BOOK_AS_NOT_OFFERED", self.read_text(path2))

    def test_direct_bind_refused_secret_sanitised_at_journal(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]

        def mint(_legs, _cat):
            raise caller.BindRefused(SECRET)

        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(result["rows"][0]["decision"],
                         "bind_refused_retryable")
        self.assert_no_leak(json.dumps(result), self.read_text(path))

    def daily(self, doc, generation_id):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        run = td.name
        path = os.path.join(run, "journal.json")
        with open(os.path.join(run, "oracle_native_categories.json"),
                  "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        created = []
        result = caller.book_oracle_native_daily(
            run, path,
            bind=lambda _leg: ({"eventId": "sr:match:1"}, None, {}),
            create_code=lambda sels: created.append(sels) or (
                {"code": "GEN009", "loadUrl": None}, {}),
            share_read=lambda code: {"legs": [reload_leg(leg(1))]},
            generation_id=generation_id)
        return result, created, path

    def native_doc(self, stamp):
        doc = {"entries": [entry("STATS_GOALS", [leg(1)],
                                 population="native_chosen")]}
        if stamp is not None:
            doc["generation_id"] = stamp
        return doc

    def test_both_generation_absent_holds_mints_nothing(self):
        result, created, path = self.daily(self.native_doc(None), None)
        self.assertEqual(created, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["decision"],
                         "native_generation_mismatch")
        self.assertFalse(os.path.exists(path))

    def test_long_stamp_absent_from_mismatch_reason(self):
        stamp = "2026-12-28-" + "z" * 400 + "-CODE99-sekritvalue"
        result, created, path = self.daily(
            self.native_doc(stamp), "2026-12-29-main-bbbbbbbb")
        self.assertEqual(created, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["decision"],
                         "native_generation_mismatch")
        self.assertNotIn(stamp, result["reason"])
        self.assert_no_leak(result["reason"])
        self.assertLessEqual(len(result["reason"]), 220)
        self.assertIn("sha256:", result["reason"])
        self.assertFalse(os.path.exists(path))

    def test_mapped_both_absent_a7_hold_mints_nothing(self):
        mapped = entry(
            "STATS_GOALS",
            [leg(1, provenance=caller.MAPPED_PROVENANCE_PREFIX)],
            chance_provenance=caller.MAPPED_PROVENANCE_PREFIX)
        result, created, _path = self.daily({"entries": [mapped]}, None)
        self.assertEqual(created, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["rows"][0]["decision"], "awaiting_a7")


if __name__ == "__main__":
    unittest.main()
