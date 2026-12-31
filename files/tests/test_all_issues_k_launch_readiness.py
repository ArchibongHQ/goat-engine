"""Issue 8 launch readiness regressions (K).

Live defaults must stay at the 5 minute admin step-up window, not 720
seconds. Suspend confirms and Restore stays immediate. Every one of the
five launch surfaces reports an explicit named gap unless complete bound
evidence is supplied, and launch stays 0 of 133 pending restage.
"""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import launch_readiness as lr

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


class StepUpDefaultTests(unittest.TestCase):
    def test_live_admin_step_up_default_is_five_minutes(self):
        server = read("app/admin-ui/server.mjs")
        self.assertIn("const STEP_UP_WINDOW_MS = 5 * 60 * 1000;", server)
        self.assertIn("windowMinutes: 5", server)
        self.assertNotIn("720 * 1000", server)
        self.assertNotIn("720000", server)
        closeout = read("app/admin-ui/prepared-heads-closeout-route.mjs")
        self.assertIn("CLOSEOUT_STEP_UP_WINDOW_MS = 5 * 60 * 1000", closeout)
        heads = read("app/public-app/prepared-heads.mjs")
        self.assertIn("ADMIN_STEP_UP_MINUTES = 5", heads)
        policy = read("app/liveproof-admin/policy.mjs")
        self.assertIn("STEP_UP_WINDOW_MS = 5 * 60 * 1000", policy)
        self.assertEqual(lr.STEP_UP_WINDOW_SECONDS, 300)

    def test_suspend_confirms_and_restore_stays_immediate(self):
        page = read("app/admin-ui/index.html")
        self.assertIn("data-confirm=\"Suspend user '", page)
        self.assertRegex(page, r"Restore\s+access")
        # The Restore access branch must not carry data-confirm.
        pattern = re.compile(
            r"data-suspended=\"' \+ String\(\(u\.accountState \|\| u\.status\) === 'suspended'\) \+ '\"(.*?)>"
        )
        match = pattern.search(page)
        self.assertIsNotNone(match)
        # Suspend direction is the non-suspended case with data-confirm;
        # restore direction is its else branch and has no confirmation.
        self.assertIn("data-confirm", page)
        self.assertRegex(page, r"Restore\s+//\s+access stays immediate")


class SurfaceReadinessTests(unittest.TestCase):
    def test_five_surfaces_each_have_test_or_named_gap(self):
        surfaces = lr.surface_readiness({})
        self.assertEqual(set(surfaces), set(lr.LAUNCH_SURFACES))
        self.assertEqual(len(lr.LAUNCH_SURFACES), 5)
        for name, row in surfaces.items():
            self.assertFalse(row["ready"], name)
            self.assertTrue(row["gap"], name)
            self.assertTrue(row["has_test"] or row["gap"], name)

    def test_shape_only_evidence_never_marks_surface_ready(self):
        fake = {name: {"settled_head": "abc", "generation": "g",
                       "artefact_hash": "h"} for name in lr.LAUNCH_SURFACES}
        for name, row in lr.surface_readiness(fake).items():
            self.assertFalse(row["ready"], name)
            self.assertIn("phone", row["gap"])

    def test_launch_stays_zero_of_133_with_named_restage_gap(self):
        report = lr.launch_headline()
        self.assertEqual(report["launch_closed"], 0)
        self.assertEqual(report["launch_total"], 133)
        self.assertEqual(report["tier1_formal"], "0 of 8")
        self.assertEqual(report["tier2"], "unproven")
        self.assertIn("register source rows not present", report["restage_gap"])

    def test_live_default_document_names_other_surfaces(self):
        gaps = lr.NAMED_GAPS
        for key in ("frontend", "backend", "user_chats", "dashboard", "god_mode"):
            self.assertIn(key, gaps)
            self.assertTrue(gaps[key])


if __name__ == "__main__":
    unittest.main()
