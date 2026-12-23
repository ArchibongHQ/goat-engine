"""Slip contract gate removals are explained booking drops.

23 Dec 2026 fresh board: the post-backfill gate removed a
quarantined leg with reason slip_contract:release_gate:quarantined,
and book-live plus book-buffer failed as unexplained.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import run_checklist  # noqa: E402


class TestSlipContractDropReason(unittest.TestCase):
    def test_slip_contract_reason_allowed(self):
        self.assertTrue(run_checklist.drop_reason_allowed(
            "slip_contract:release_gate:quarantined"))


if __name__ == "__main__":
    unittest.main()
