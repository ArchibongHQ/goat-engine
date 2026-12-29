"""Cron sync owner shape and reconciliation allowlist tests.

Purpose: prove flat and nested schedule frontmatter canonicalise
only when kind, time, timezone and interval truly match, and that
saved-only or repo-only drift is accepted only through an exact,
unexpired, enabled-state-guarded reconciliation allowlist entry.
"""
import datetime
import os
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
import sync_saved_crons as sync  # noqa: E402

TODAY = datetime.date(2026, 12, 29)
NESTED_OWNER = """---
id: oddxg-aimode-acquisition-owner
enabled: true
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 00:05:00
---
body
"""
FLAT_OWNER = """---
id: oddxg-aimode-acquisition-owner
enabled: true
schedule: daily@00:05:00
timezone: Africa/Lagos
---
body
"""


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _tree(td, repo_text=FLAT_OWNER, saved_text=NESTED_OWNER,
          allowlist=""):
    repo = os.path.join(td, "repo")
    saved = os.path.join(td, "saved")
    name = "oddxg-aimode-acquisition-owner__daily@00:05:00.md"
    if repo_text is not None:
        _write(os.path.join(repo, "daily", name), repo_text)
    if saved_text is not None:
        _write(os.path.join(saved, "daily", name), saved_text)
    if allowlist:
        _write(os.path.join(repo, "RECONCILIATION.md"), allowlist)
    return repo, saved, name


def _allowlist(kind, path, enabled, review="2027-01-12"):
    return (
        "<!-- cron-sync-allowlist:start -->\n"
        "- %s | %s | enabled=%s | owner=coordinator | "
        "review=%s | reason=named test reason\n"
        "<!-- cron-sync-allowlist:end -->\n"
        % (kind, path, enabled, review))


class ScheduleCanonicalisationTest(unittest.TestCase):
    def test_flat_owner_matches_nested_saved(self):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual([row["action"] for row in plan],
                             ["in-sync"])

    def test_different_time_or_timezone_still_refuses(self):
        for saved_text in (
                NESTED_OWNER.replace("00:05:00", "00:06:00"),
                NESTED_OWNER.replace("Africa/Lagos", "UTC")):
            with tempfile.TemporaryDirectory() as td:
                repo, saved, _ = _tree(td, saved_text=saved_text)
                plan = sync.plan_sync(repo, saved, today=TODAY)
                self.assertEqual(plan[0]["action"],
                                 "refuse-schedule-mismatch")

    def test_interval_anchor_difference_still_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "schedule: daily@00:05:00", "schedule: interval@30m")
        saved_text = NESTED_OWNER.replace(
            "kind: daily\n  timezone: Africa/Lagos\n  time: 00:05:00",
            "kind: interval\n  timezone: Africa/Lagos\n"
            "  at: 2026-12-09T06:34:58\n  every: 30m")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, repo_text, saved_text)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"],
                             "refuse-schedule-mismatch")


class AllowlistTest(unittest.TestCase):
    def test_repo_only_history_accepted_only_when_disabled(self):
        repo_text = FLAT_OWNER.replace("enabled: true",
                                       "enabled: false")
        path = ("daily/oddxg-aimode-acquisition-owner__"
                "daily@00:05:00.md")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, repo_text, None,
                _allowlist("repo-only", path, "false"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"], "accepted-repo-only")
            self.assertEqual(plan[0]["allowlist_owner"],
                             "coordinator")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, FLAT_OWNER, None,
                _allowlist("repo-only", path, "true"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"], "refuse-repo-only")

    def test_saved_only_accepted_only_exact_enabled_state(self):
        path = ("daily/oddxg-aimode-acquisition-owner__"
                "daily@00:05:00.md")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, None, NESTED_OWNER,
                _allowlist("saved-only", path, "true"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"], "accepted-saved-only")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, None, NESTED_OWNER,
                _allowlist("saved-only", path, "false"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"], "refuse-saved-only")

    def test_expired_and_unlisted_entries_refuse(self):
        path = ("daily/oddxg-aimode-acquisition-owner__"
                "daily@00:05:00.md")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, None, NESTED_OWNER,
                _allowlist("saved-only", path, "true",
                           review="2026-12-28"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"], "refuse-saved-only")
            self.assertTrue(plan[0]["allowlist_expired"])
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, None, NESTED_OWNER)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"], "refuse-saved-only")


if __name__ == "__main__":
    unittest.main()
