"""PROD-012: delivery guard refuses duplicates, oversize files,
missing receipt fields, and Feeling Lucky off WhatsApp."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from delivery_guard import plan_delivery  # noqa: E402

BASE = dict(run_date="2026-12-24", artifact="report.html",
            channel="telegram", recipient="chat-1",
            size_bytes=1024)


class DeliveryGuardTest(unittest.TestCase):
    def test_clean_send_allowed(self):
        out = plan_delivery(**BASE)
        self.assertTrue(out["allowed"], out["reasons"])

    def test_restart_duplicate_refused(self):
        prior = [{"run_date": "2026-12-24", "artifact": "report.html",
                  "channel": "telegram", "recipient": "chat-1",
                  "status": "AMBIGUOUS"}]
        out = plan_delivery(**BASE, prior_receipts=prior)
        self.assertFalse(out["allowed"])
        self.assertTrue(any("duplicate" in r for r in out["reasons"]))

    def test_failed_prior_does_not_block_retry(self):
        prior = [{"run_date": "2026-12-24", "artifact": "report.html",
                  "channel": "telegram", "recipient": "chat-1",
                  "status": "FAILED_TERMINAL"}]
        self.assertTrue(plan_delivery(**BASE, prior_receipts=prior)["allowed"])

    def test_oversize_and_unknown_size_refused(self):
        big = plan_delivery(**{**BASE, "size_bytes": 51 * 1024 * 1024})
        self.assertFalse(big["allowed"])
        unknown = plan_delivery(**{**BASE, "size_bytes": None})
        self.assertFalse(unknown["allowed"])

    def test_feeling_lucky_whatsapp_only(self):
        wrong = plan_delivery(**{**BASE, "artifact": "feeling_lucky"})
        self.assertFalse(wrong["allowed"])
        right = plan_delivery(**{**BASE, "artifact": "feeling_lucky",
                                 "channel": "whatsapp"})
        self.assertTrue(right["allowed"], right["reasons"])

    def test_missing_receipt_field_refused(self):
        out = plan_delivery(**{**BASE, "recipient": ""})
        self.assertFalse(out["allowed"])
        self.assertTrue(any("recipient" in r for r in out["reasons"]))


if __name__ == "__main__":
    unittest.main()
