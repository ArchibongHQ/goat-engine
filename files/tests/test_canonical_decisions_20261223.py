#!/usr/bin/env python3
"""Wave 0 W0-01: canonical decision record completeness.

The record at docs/canonical-decisions-2026-12-23.md carries the
recommendations approved 23 Dec 2026 19:23 WAT, with the exact blocked
facts named instead of invented. Duplicate surfaces carry stop-fix or
reference-only markers, old plans carry dated superseded notes, and the
README architecture statement names the canonical surfaces.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class TestCanonicalRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _read("docs/canonical-decisions-2026-12-23.md")

    def test_all_28_decisions_present(self):
        for n in range(1, 29):
            self.assertIn("C-%02d" % n, self.doc)

    def test_approval_stamp(self):
        self.assertIn("23 December 2026", self.doc)
        self.assertIn("19:23 WAT", self.doc)

    def test_blocked_facts_named_not_invented(self):
        for needle in (
            "C-05", "C-10", "C-12", "C-14", "C-15", "C-20", "C-24",
            "Blocked exact fact",
        ):
            self.assertIn(needle, self.doc)
        lowered = self.doc.lower()
        self.assertIn("inside or outside", lowered)
        self.assertIn("licence seat", lowered)
        self.assertIn("provider, size", lowered)

    def test_c09_wording_and_supersession(self):
        self.assertIn("Zero live conversion routes are proven", self.doc)
        for name in ("Bet9ja", "1xBet", "BetKing", "MSport",
                     "Betano", "Premier Bet"):
            self.assertIn(name, self.doc)
        self.assertIn("Betway is refused", self.doc)
        self.assertIn("no Betway link", self.doc)
        self.assertIn("supersedes", self.doc.lower())

    def test_beta_stale_figures_are_history_only(self):
        self.assertIn("279", self.doc)
        self.assertIn("history", self.doc.lower())
        self.assertIn("denominator", self.doc.lower())

    def test_duplicate_disposition_table(self):
        for path in ("app/web-home/", "app/public-app/",
                     "app/admin-ui/", "app/user-dashboard/",
                     "app/beta-ux/", "app/apps/web/", "app/admin/"):
            self.assertIn(path, self.doc)

    def test_no_em_or_en_dash(self):
        self.assertNotIn("\u2014", self.doc)
        self.assertNotIn("\u2013", self.doc)


class TestCanonicalPointers(unittest.TestCase):
    def test_readme_architecture_corrected(self):
        readme = _read("README.md")
        self.assertNotIn("Not a web app, not a hosted service", readme)
        self.assertNotIn("Not a multi-user or paid product", readme)
        self.assertIn("canonical-decisions-2026-12-23.md", readme)
        for path in ("app/web-home/", "app/public-app/",
                     "app/admin-ui/"):
            self.assertIn(path, readme)

    def test_prd_old_conversion_wording_gone(self):
        prd = _read("docs/goat-prd-final.md")
        self.assertNotIn("8 plus Betway link", prd)
        self.assertIn("0 live routes are proven", prd)

    def test_duplicate_surface_markers(self):
        for rel in ("app/apps/web/README.md",
                    "app/apps/admin/README.md",
                    "app/user-dashboard/README.md",
                    "app/admin/README.md",
                    "app/support/README.md"):
            text = _read(rel)
            self.assertIn("Stop-fix marker", text, rel)
            self.assertIn("canonical-decisions-2026-12-23.md", text, rel)
        beta = _read("app/beta-ux/README.md")
        self.assertIn("Reference only", beta)
        self.assertIn("canonical-decisions-2026-12-23.md", beta)

    def test_old_plans_superseded_notes(self):
        for rel in ("docs/plans/imessage-delivery-plan-2026-12-01.md",
                    "docs/plans/goat-github-hosting-plan-2026-12-02.md",
                    "docs/plans/stake-booking-guide.md",
                    "docs/implementation-plan-final.md",
                    "deploy/DEPLOY.md"):
            text = _read(rel)
            self.assertIn("Superseded note, 23 December 2026", text, rel)
            self.assertIn("canonical-decisions-2026-12-23.md", text, rel)


if __name__ == "__main__":
    unittest.main()
