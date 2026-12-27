"""Lane 1186 sibling crash and duplicate key classes.

Fakes and disposable files only. Marker absence is asserted as a
boolean so a failure cannot echo the marker into a log.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_early_slips  # noqa: E402
import book_feeling_lucky  # noqa: E402
import book_main_slips as BMS  # noqa: E402
import book_slips_api as BSA  # noqa: E402
import booking_journal  # noqa: E402
import release_gate_composition  # noqa: E402

MARKER = "LANE1186-SYNTHETIC-MARKER-41bc"
SEL = [{"eventId": "sr:match:118601", "marketId": 18,
        "specifier": "total=1.5", "outcomeId": 12}]


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class CreateCodeNonRecordTest(unittest.TestCase):
    def shapes(self):
        return [
            [MARKER],
            MARKER,
            {"bizCode": 10000, "data": [MARKER]},
            {"bizCode": 10000, "data": MARKER},
            {"bizCode": 10000, "data": {"shareCode": None,
                                        "ticket": [MARKER]}},
        ]

    def test_both_create_code_refuse_non_record_by_name(self):
        for module in (BMS, BSA):
            for resp in self.shapes():
                with mock.patch.object(
                        module, "post_json",
                        return_value=(200, resp)), \
                        mock.patch.object(module.time, "sleep"):
                    info, last = module.create_code(SEL, attempts=1)
                self.assertIsNone(info)
                self.assertIs(last, resp)
                label = booking_journal.safe_response_label(last)
                self.assertTrue(MARKER not in label)
                self.assertIn("parsed rejection", label)


class BindAndListingNonRecordTest(unittest.TestCase):
    def leg(self):
        return {"eventId": "sr:match:118601", "market": "Over/Under",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "home": "Home", "away": "Away"}

    def test_bind_leg_non_record_data_refuses_by_name(self):
        for data in ([MARKER], MARKER, 7):
            cache = {"sr:match:118601": {"bizCode": 10000,
                                         "data": data}}
            sel, reason, _audit = BSA.bind_leg(
                self.leg(), cache, {})
            self.assertIsNone(sel)
            self.assertTrue(reason.startswith("fetch_failed:"))
            self.assertTrue(MARKER not in reason)

    def test_fetch_listing_non_record_data_refuses_by_name(self):
        resp = {"bizCode": 10000, "data": [MARKER]}
        with mock.patch.object(BSA, "get_json", return_value=resp):
            with self.assertRaises(RuntimeError) as ctx:
                BSA.fetch_listing()
        self.assertTrue(MARKER not in str(ctx.exception))
        self.assertIn("listing fetch failed", str(ctx.exception))


class DuplicateKeyLoadTest(unittest.TestCase):
    def test_load_slips_duplicate_and_non_record_refuse(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, "slips.json"),
                  '{"slips": [{"name": "x"}], "slips": []}')
            with self.assertRaises(ValueError) as ctx:
                BSA.load_slips(run)
            self.assertIn("duplicate JSON key", str(ctx.exception))
            write(os.path.join(run, "slips.json"), '["slips"]')
            with self.assertRaises(ValueError) as ctx:
                BSA.load_slips(run)
            self.assertIn("not a JSON object", str(ctx.exception))
            write(os.path.join(run, "slips.json"),
                  '{"slips": [{"name": "x"}]}')
            _doc, slips = BSA.load_slips(run)
            self.assertEqual(len(slips), 1)

    def test_refuse_if_withheld_duplicate_gate_refuses_first(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, "release_gate.json"),
                  '{"passed": false, "withheld": true,'
                  ' "passed": true, "withheld": false}')
            with mock.patch.object(
                    BSA.safety_gates,
                    "authoritative_withheld_block",
                    return_value=None), \
                    mock.patch.object(
                        BSA, "assess_release_composition") as comp:
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        BSA.refuse_if_withheld(run, "a" * 40)
            self.assertEqual(ctx.exception.code, 2)
            comp.assert_not_called()

    def test_composition_load_duplicate_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, "release_gate.json"),
                  '{"passed": false, "passed": true}')
            failures = []
            doc = release_gate_composition._load(
                run, "release_gate.json", failures)
            self.assertIsNone(doc)
            self.assertTrue(any("duplicate JSON key" in f
                                for f in failures))

    def test_feeling_lucky_duplicate_slip_refuses(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, "feeling_lucky.json"),
                  '{"legs": [{"eventId": "x"}], "legs": []}')
            argv = ["book_feeling_lucky.py", "--run-dir", run,
                    "--dry-run"]
            with mock.patch.object(sys, "argv", argv):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(book_feeling_lucky.main(), 2)

    def test_early_duplicate_slips_refuse(self):
        with tempfile.TemporaryDirectory() as run:
            write(os.path.join(run, "early_slips.json"),
                  '{"slips": [{"name": "x"}], "slips": []}')
            argv = ["book_early_slips.py", "--dry-run"]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(book_early_slips, "RUN", run):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(book_early_slips.main(), 2)


class FeelingMintResultTest(unittest.TestCase):
    def test_non_record_mint_result_reads_safe(self):
        for resp in ([MARKER], MARKER, None, 7):
            self.assertIsNone(
                book_feeling_lucky.parsed_biz_code(resp))
        self.assertEqual(
            book_feeling_lucky.parsed_biz_code({"bizCode": 19411}),
            19411)
        for info in ([MARKER], MARKER, None, {},
                     {"code": "ABC123"}):
            self.assertFalse(
                book_feeling_lucky.valid_mint_result(info))
        self.assertTrue(book_feeling_lucky.valid_mint_result(
            {"code": "ABC123", "loadUrl": "https://example.invalid"}))


if __name__ == "__main__":
    unittest.main()
