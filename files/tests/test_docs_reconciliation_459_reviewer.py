#!/usr/bin/env python3
"""Independent reviewer (16 Dec flagged-PR gate): the reconciliation
doc must stay true after issue 454 lands, so the push correction is
stated basis-aware, not as a temporary pre-454 rule."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))


class TestReviewerBasisAwareDoc(unittest.TestCase):
    def test_doc_states_basis_aware_push_correction(self):
        with open(os.path.join(
                ROOT, "docs/audit-reconciliation-2026-12-16.md"),
                encoding="utf-8") as fh:
            doc = fh.read()
        self.assertIn("push_included_v2", doc)
        self.assertNotIn("until that lands", doc)


if __name__ == "__main__":
    unittest.main()
