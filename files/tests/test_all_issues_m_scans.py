"""Failing-first regressions for M scanner and writing checks.

Scanner findings reconcile against baselines by rule, path, fingerprint,
reason, expiry and reviewer; a new finding is never baselined away; no
matched secret value is ever printed. Writing scan counts em dash and
en dash separately with scope named, size and hash per surface, and
requires Humanizer before counting. Small fixtures only.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import scanner_writing_checks as swc


NOW = 1_800_000_000


def finding(rule="secret", path="a.py", fp="fp1", value="SECRET_RAW"):
    return {"rule": rule, "path": path, "fingerprint": fp,
            "value": value}


def baseline(rule="secret", path="a.py", fp="fp1", expiry=NOW + 1000):
    return {"rule": rule, "path": path, "fingerprint": fp,
            "reason": "accepted test fixture", "expiry": expiry,
            "reviewer": "second reader"}


class ScannerCheckTests(unittest.TestCase):
    def test_clean_findings_reconcile_green(self):
        result = swc.reconcile_scanner([], [])
        self.assertTrue(result["ok"])
        self.assertEqual(result["counts"]["active"], 0)

    def test_reconciled_baseline_suppresses_only_matching_finding(self):
        result = swc.reconcile_scanner([finding()], [baseline()], now=NOW)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["counts"]["baselined"], 1)
        self.assertEqual(result["counts"]["active"], 0)

    def test_new_finding_never_baselined_away(self):
        result = swc.reconcile_scanner(
            [finding(fp="fp-new")], [baseline(fp="fp-old")], now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual(result["counts"]["active"], 1)
        self.assertEqual(result["counts"]["stale_baselines"], 1)

    def test_expired_baseline_does_not_suppress(self):
        result = swc.reconcile_scanner(
            [finding()], [baseline(expiry=NOW - 1)], now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual(result["counts"]["active"], 1)
        self.assertEqual(result["counts"]["invalid_baselines"], 1)

    def test_malformed_baseline_field_is_invalid(self):
        bad = baseline()
        del bad["reviewer"]
        result = swc.reconcile_scanner([finding()], [bad], now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual(result["counts"]["invalid_baselines"], 1)
        self.assertIn("missing:reviewer",
                      result["invalid_baselines"][0]["reasons"])

    def test_secret_value_is_never_printed(self):
        result = swc.reconcile_scanner([finding(fp="f2")], [], now=NOW)
        self.assertNotIn("SECRET_RAW", repr(result))
        self.assertEqual(result["active_findings"][0]["redacted"], True)

    def test_malformed_input_fails_closed(self):
        result = swc.reconcile_scanner("bad", "bad", now=NOW)
        self.assertFalse(result["ok"])
        self.assertIn("findings_not_a_list", result["faults"])


class WritingScanTests(unittest.TestCase):
    def test_clean_surfaces_pass_with_scope_size_and_hash(self):
        result = swc.writing_scan(
            {"report": "Plain hyphen - prose only.",
             "telegram": "Plain text."},
            scope="repository_prose")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["scope"], "repository_prose")
        self.assertEqual(result["em_dash_total"], 0)
        self.assertEqual(result["en_dash_total"], 0)
        self.assertEqual(len(result["surfaces"]), 2)
        for row in result["surfaces"]:
            self.assertGreater(row["size_bytes"], 0)
            self.assertEqual(len(row["sha256"]), 64)

    def test_em_dash_and_en_dash_counted_separately(self):
        result = swc.writing_scan({
            "report": "Bad %s and %s dash" % (swc.EM_DASH, swc.EN_DASH),
            "telegram": "One %s dash" % swc.EM_DASH,
        })
        self.assertFalse(result["ok"])
        self.assertEqual(result["em_dash_total"], 2)
        self.assertEqual(result["en_dash_total"], 1)
        by_surface = {row["surface"]: row for row in result["surfaces"]}
        self.assertEqual(by_surface["report"]["em_dash"], 1)
        self.assertEqual(by_surface["report"]["en_dash"], 1)
        self.assertEqual(by_surface["telegram"]["em_dash"], 1)

    def test_humanizer_must_be_applied_and_scope_named(self):
        clean = {"report": "Clean - prose."}
        self.assertFalse(swc.writing_scan(
            clean, humanizer_applied=False)["ok"])
        self.assertFalse(swc.writing_scan(clean, scope="")["ok"])

    def test_file_surface_hashes_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "prose.md")
            with open(path, "wb") as fh:
                fh.write(b"Clean prose with a hyphen.\r\n")
            result = swc.writing_scan({"file": path},
                                      scope="repository_prose")
            self.assertTrue(result["ok"])
            self.assertEqual(result["surfaces"][0]["size_bytes"],
                             len(b"Clean prose with a hyphen.\r\n"))


if __name__ == "__main__":
    unittest.main()
