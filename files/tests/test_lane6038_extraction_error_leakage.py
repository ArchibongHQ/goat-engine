"""Lane 6038 extraction error leakage regression.

Injected seams only. Nothing books a real code, logs in or
stakes. Mint, create_code and reload error text is untrusted:
a lowercase credential, address or code inside it must never
reach output or journal. Each path keeps a generic safe
reason by name, ambiguous stays ambiguous and never retries,
failed stays failed, and reload failure still masks code and
link. A whitespace-only generation stamp is not a proven
board identity and must hold, minting nothing.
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

SECRET = "code99 token=sekritvalue 12 secret street lagos"


class Lane6038Test(unittest.TestCase):
    def journal(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return td.name, os.path.join(td.name, "journal.json")

    def read_text(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def assert_no_leak(self, *texts):
        blob = "\n".join(texts)
        for needle in ("code99", "sekritvalue", "secret street",
                       "token="):
            self.assertNotIn(needle, blob)

    def test_create_code_exception_generic_ambiguous_no_retry(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        created = []

        def create_code(_sels):
            created.append(1)
            raise RuntimeError(SECRET)

        mint = caller.make_booker_mint(
            lambda _leg: ({"eventId": "sr:match:1"}, None, {}),
            create_code=create_code)
        result = caller.book_native_entries(rows, path, mint=mint)
        row = result["rows"][0]
        self.assertEqual(row["decision"], "mint_ambiguous")
        self.assertIsNone(row["code"])
        self.assert_no_leak(json.dumps(result), self.read_text(path))
        record = json.loads(self.read_text(path))["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "ambiguous")
        self.assertFalse(record["retryable"])
        again = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(len(created), 1)
        self.assertEqual(again["minted"], 0)
        self.assert_no_leak(json.dumps(again), self.read_text(path))

    def test_mint_error_dict_generic_failed_no_leak(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        result = caller.book_native_entries(
            rows, path,
            mint=lambda _legs, _cat: {"code": None, "error": SECRET})
        row = result["rows"][0]
        self.assertEqual(row["decision"], "mint_failed")
        self.assertIsNone(row["code"])
        self.assert_no_leak(json.dumps(result), self.read_text(path))
        record = json.loads(self.read_text(path))["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "failed")
        self.assertTrue(record["retryable"])

    def test_reload_error_generic_masks_code_and_link(self):
        for mode in ("raise", "payload", "payload_legs"):
            with self.subTest(mode=mode):
                _run, path = self.journal()
                rows = [entry("STATS_GOALS", [leg(1)])]

                def reload(_code, mode=mode):
                    if mode == "raise":
                        raise RuntimeError(SECRET)
                    if mode == "payload_legs":
                        return {"legs": [], "error": SECRET}
                    return {"error": SECRET}

                result = caller.book_native_entries(
                    rows, path,
                    mint=lambda _legs, _cat: {
                        "code": "MASK09", "loadUrl": None},
                    reload=reload)
                row = result["rows"][0]
                self.assertEqual(row["decision"], "reload_failed")
                self.assertIsNone(row["code"])
                self.assertIsNone(row["sportybet_link"])
                self.assertIsNone(row["loadUrl"])
                self.assert_no_leak(
                    json.dumps(result), self.read_text(path))
                record = json.loads(
                    self.read_text(path))["slips"]["STATS_GOALS"]
                self.assertFalse(record["verified"])

    def test_whitespace_generation_holds_mints_nothing(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        run = td.name
        path = os.path.join(run, "journal.json")
        doc = {"generation_id": "   ",
               "entries": [entry("STATS_GOALS", [leg(1)],
                                 population="native_chosen")]}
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
            generation_id="   ")
        self.assertEqual(created, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["decision"],
                         "native_generation_mismatch")
        self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
