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


def _allowlist(kind, path, enabled, review="2027-01-12",
               job_id="oddxg-aimode-acquisition-owner",
               schedule="kind=daily;time=00:05:00;"
                        "timezone=Africa/Lagos"):
    return (
        "<!-- cron-sync-allowlist:start -->\n"
        "- %s | %s | enabled=%s | id=%s | schedule=%s | "
        "owner=coordinator | review=%s | "
        "reason=named test reason\n"
        "<!-- cron-sync-allowlist:end -->\n"
        % (kind, path, enabled, job_id, schedule, review))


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


class DuplicateAndBindingTest(unittest.TestCase):
    """Reviewer probes: duplicates and unbound allowlist entries
    must never hide an enabled job."""

    PATH = ("daily/oddxg-aimode-acquisition-owner__"
            "daily@00:05:00.md")

    def test_duplicate_enabled_key_refuses_repo_only(self):
        repo_text = FLAT_OWNER.replace(
            "enabled: true", "enabled: false\nenabled: true")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, repo_text, None,
                _allowlist("repo-only", self.PATH, "false"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertTrue(
                plan[0]["action"].startswith("refuse-"),
                plan[0]["action"])

    def test_duplicate_enabled_key_refuses_saved_only(self):
        saved_text = NESTED_OWNER.replace(
            "enabled: true", "enabled: false\nenabled: true")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(
                td, None, saved_text,
                _allowlist("saved-only", self.PATH, "false"))
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertTrue(
                plan[0]["action"].startswith("refuse-"),
                plan[0]["action"])

    def test_duplicate_enabled_yaml_spellings_refuse(self):
        for spelling in ('"enabled": true', "'enabled': true",
                         "enabled : true", "? enabled\n: true"):
            with self.subTest(spelling=spelling):
                repo_text = FLAT_OWNER.replace(
                    "enabled: true",
                    "enabled: false\n" + spelling)
                with tempfile.TemporaryDirectory() as td:
                    repo, saved, _ = _tree(
                        td, repo_text, None,
                        _allowlist("repo-only", self.PATH,
                                   "false"))
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertTrue(
                        plan[0]["action"].startswith("refuse-"),
                        plan[0]["action"])

    def test_duplicate_schedule_yaml_spellings_refuse(self):
        for spelling in ('  "time": 00:06:00',
                         "  'time': 00:06:00",
                         "  time : 00:06:00",
                         "  ? time\n  : 00:06:00"):
            with self.subTest(spelling=spelling):
                saved_text = NESTED_OWNER.replace(
                    "  time: 00:05:00",
                    "  time: 00:05:00\n" + spelling)
                with tempfile.TemporaryDirectory() as td:
                    repo, saved, _ = _tree(
                        td, saved_text=saved_text)
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertTrue(
                        plan[0]["action"].startswith("refuse-"),
                        plan[0]["action"])

    def test_duplicate_schedule_key_refuses_both_sides(self):
        saved_text = NESTED_OWNER.replace(
            "  time: 00:05:00",
            "  time: 00:05:00\n  time: 00:06:00")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, saved_text=saved_text)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertTrue(
                plan[0]["action"].startswith("refuse-"),
                plan[0]["action"])

    def test_allowlist_duplicate_keys_refuse(self):
        allowlist = (
            "<!-- cron-sync-allowlist:start -->\n"
            "- saved-only | %s | enabled=false | "
            "id=oddxg-aimode-acquisition-owner | "
            "schedule=kind=daily;time=00:05:00;"
            "timezone=Africa/Lagos | owner=coordinator | "
            "review=2026-01-01 | reason=stale | enabled=true | "
            "review=2027-01-12\n"
            "<!-- cron-sync-allowlist:end -->\n" % self.PATH)
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, None, NESTED_OWNER,
                                   allowlist)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"],
                             "refuse-saved-only")

    def test_malformed_allowlist_line_voids_entry(self):
        allowlist = _allowlist(
            "saved-only", self.PATH, "true").replace(
                "<!-- cron-sync-allowlist:end -->",
                "- saved-only | %s\n"
                "<!-- cron-sync-allowlist:end -->" % self.PATH)
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, None, NESTED_OWNER,
                                   allowlist)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertEqual(plan[0]["action"],
                             "refuse-saved-only")

    def test_saved_only_binds_id_and_schedule(self):
        for saved_text in (
                NESTED_OWNER.replace(
                    "id: oddxg-aimode-acquisition-owner",
                    "id: some-other-job"),
                NESTED_OWNER.replace("00:05:00", "00:06:00")):
            with tempfile.TemporaryDirectory() as td:
                repo, saved, _ = _tree(
                    td, None, saved_text,
                    _allowlist("saved-only", self.PATH, "true"))
                plan = sync.plan_sync(repo, saved, today=TODAY)
                self.assertEqual(plan[0]["action"],
                                 "refuse-saved-only")

    def test_enabled_mismatch_both_sides_refuses(self):
        for repo_text, saved_text in (
                (FLAT_OWNER.replace("enabled: true",
                                    "enabled: false"),
                 NESTED_OWNER),
                (FLAT_OWNER,
                 NESTED_OWNER.replace("enabled: true",
                                      "enabled: false"))):
            with tempfile.TemporaryDirectory() as td:
                repo, saved, _ = _tree(td, repo_text, saved_text)
                plan = sync.plan_sync(repo, saved, today=TODAY)
                self.assertEqual(plan[0]["action"],
                                 "refuse-enabled-mismatch")


class NoncanonicalIdentityTest(unittest.TestCase):
    """Identity keys in any spelling but plain canonical refuse.

    A single alternate spelling on both sides reads as None on
    both sides in a plain reader, so differing live state would
    compare equal and report in-sync. Fail closed instead.
    """

    PATH = DuplicateAndBindingTest.PATH

    def _action(self, repo_text, saved_text, allowlist=""):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, repo_text, saved_text,
                                   allowlist)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            return plan[0]["action"]

    def test_both_sides_alternate_enabled_refuses(self):
        for spelling in ('"enabled"', "'enabled'", "enabled ",
                         "? enabled\n"):
            with self.subTest(spelling=spelling):
                repo_text = FLAT_OWNER.replace(
                    "enabled: true", spelling + ": false")
                saved_text = NESTED_OWNER.replace(
                    "enabled: true", spelling + ": true")
                action = self._action(repo_text, saved_text)
                self.assertTrue(action.startswith("refuse-"),
                                action)

    def test_both_sides_alternate_id_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "id: oddxg-aimode-acquisition-owner",
            '"id": job-a')
        saved_text = NESTED_OWNER.replace(
            "id: oddxg-aimode-acquisition-owner",
            '"id": job-b')
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_both_sides_alternate_schedule_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "schedule: daily@00:05:00",
            '"schedule": daily@00:05:00')
        saved_text = NESTED_OWNER.replace(
            "schedule:\n", '"schedule":\n').replace(
                "00:05:00", "00:06:00")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_both_sides_alternate_nested_time_refuses(self):
        repo_text = NESTED_OWNER.replace(
            "  time: 00:05:00", '  "time": 00:05:00')
        saved_text = NESTED_OWNER.replace(
            "  time: 00:05:00", '  "time": 00:06:00')
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_case_variant_identity_key_refuses(self):
        repo_text = FLAT_OWNER.replace("enabled: true",
                                       "Enabled: false")
        saved_text = NESTED_OWNER.replace("enabled: true",
                                          "Enabled: true")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_exotic_duplicate_enabled_spellings_refuse(self):
        for spelling in (r'"\u0065nabled": true',
                         "!!str enabled: true",
                         "&a enabled: true"):
            with self.subTest(spelling=spelling):
                repo_text = FLAT_OWNER.replace(
                    "enabled: true",
                    "enabled: false\n" + spelling)
                action = self._action(
                    repo_text, None,
                    _allowlist("repo-only", self.PATH, "false"))
                self.assertTrue(action.startswith("refuse-"),
                                action)


class OpaqueIdentityValueTest(unittest.TestCase):
    """Opaque identity values refuse instead of comparing tokens.

    An alias, block scalar or anchored or tagged container can
    carry the same token on both sides while a YAML reader
    resolves different enabled state, id or schedule from the
    anchor definition or the indented block. Fail closed.
    """

    PATH = DuplicateAndBindingTest.PATH

    def _action(self, repo_text, saved_text, allowlist=""):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, repo_text, saved_text,
                                   allowlist)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            return plan[0]["action"]

    def test_alias_enabled_both_sides_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "enabled: true", "x: &a false\nenabled: *a")
        saved_text = NESTED_OWNER.replace(
            "enabled: true", "x: &a true\nenabled: *a")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_alias_id_both_sides_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "id: oddxg-aimode-acquisition-owner",
            "x: &a job-a\nid: *a")
        saved_text = NESTED_OWNER.replace(
            "id: oddxg-aimode-acquisition-owner",
            "x: &a job-b\nid: *a")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_alias_nested_time_both_sides_refuses(self):
        repo_text = NESTED_OWNER.replace(
            "schedule:\n",
            "x: &a '00:05:00'\nschedule:\n").replace(
                "  time: 00:05:00", "  time: *a")
        saved_text = NESTED_OWNER.replace(
            "schedule:\n",
            "x: &a '00:06:00'\nschedule:\n").replace(
                "  time: 00:05:00", "  time: *a")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_anchored_or_tagged_schedule_map_refuses(self):
        for token in ("&s", "!!map"):
            with self.subTest(token=token):
                repo_text = NESTED_OWNER.replace(
                    "schedule:\n", "schedule: %s\n" % token)
                saved_text = repo_text.replace(
                    "00:05:00", "00:06:00")
                action = self._action(repo_text, saved_text)
                self.assertTrue(action.startswith("refuse-"),
                                action)

    def test_block_scalar_enabled_both_sides_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "enabled: true", "enabled: |\n  false")
        saved_text = NESTED_OWNER.replace(
            "enabled: true", "enabled: |\n  true")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_opaque_identity_values_refuse_one_sided(self):
        cases = (
            FLAT_OWNER.replace(
                "schedule: daily@00:05:00", "schedule: *a"),
            FLAT_OWNER.replace(
                "timezone: Africa/Lagos", "timezone: *a"),
            FLAT_OWNER.replace(
                "id: oddxg-aimode-acquisition-owner",
                "name: *a\nid: oddxg-aimode-acquisition-owner"),
            FLAT_OWNER.replace(
                "enabled: true", "enabled: >-\n  false"),
            NESTED_OWNER.replace(
                "  timezone: Africa/Lagos", "  timezone: *a"),
        )
        for repo_text in cases:
            with self.subTest(repo_text=repo_text):
                action = self._action(
                    repo_text, None,
                    _allowlist("repo-only", self.PATH, "false"))
                self.assertEqual(
                    action, "refuse-noncanonical-frontmatter-repo")


class MultilineIdentityValueTest(unittest.TestCase):
    """Multiline identity values refuse, zero indent included.

    A flow mapping or quoted scalar can continue on the next
    line at zero indentation, where the continuation looks like
    a plain top-level key to this reader. The first line then
    compares equal on both sides while a YAML reader resolves
    the differing time, alias or id from the continuation.
    Fail closed on any identity value not complete on its line.
    """

    PATH = DuplicateAndBindingTest.PATH

    def _action(self, repo_text, saved_text, allowlist=""):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, repo_text, saved_text,
                                   allowlist)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            return plan[0]["action"]

    def test_flow_schedule_alias_zero_indent_refuses(self):
        repo_text = FLAT_OWNER.replace(
            "schedule: daily@00:05:00",
            "x: &a '00:05:00'\n"
            "schedule: {kind: daily,\n"
            "time: *a}")
        saved_text = FLAT_OWNER.replace(
            "schedule: daily@00:05:00",
            "x: &a '00:06:00'\n"
            "schedule: {kind: daily,\n"
            "time: *a}")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_flow_schedule_time_zero_indent_refuses(self):
        for prefix in ("", "&s ", "!!map "):
            with self.subTest(prefix=prefix):
                repo_text = FLAT_OWNER.replace(
                    "schedule: daily@00:05:00",
                    "schedule: %s{kind: daily,\n"
                    "time: '00:05:00'}" % prefix)
                saved_text = repo_text.replace(
                    "00:05:00", "00:06:00")
                action = self._action(repo_text, saved_text)
                self.assertTrue(action.startswith("refuse-"),
                                action)

    def test_flow_id_and_enabled_zero_indent_refuse(self):
        repo_text = FLAT_OWNER.replace(
            "id: oddxg-aimode-acquisition-owner",
            "id: {a: x,\nb: job-a}")
        saved_text = FLAT_OWNER.replace(
            "id: oddxg-aimode-acquisition-owner",
            "id: {a: x,\nb: job-b}")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)
        repo_text = FLAT_OWNER.replace(
            "enabled: true", "enabled: [\na: false]")
        saved_text = FLAT_OWNER.replace(
            "enabled: true", "enabled: [\na: true]")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_quoted_multiline_id_zero_indent_refuses(self):
        for quote in ('"', "'"):
            with self.subTest(quote=quote):
                repo_text = FLAT_OWNER.replace(
                    "id: oddxg-aimode-acquisition-owner",
                    "id: %sjob-\na: a%s" % (quote, quote))
                saved_text = FLAT_OWNER.replace(
                    "id: oddxg-aimode-acquisition-owner",
                    "id: %sjob-\na: b%s" % (quote, quote))
                action = self._action(repo_text, saved_text)
                self.assertTrue(action.startswith("refuse-"),
                                action)

    def test_nested_schedule_multiline_flow_refuses(self):
        repo_text = NESTED_OWNER.replace(
            "  time: 00:05:00",
            "  time: {a: x,\nb: '00:05:00'}")
        saved_text = repo_text.replace("00:05:00", "00:06:00")
        action = self._action(repo_text, saved_text)
        self.assertTrue(action.startswith("refuse-"), action)

    def test_complete_single_line_values_stay_visible(self):
        # Balanced flow and closed quotes on one line are stated
        # in full, so they are compared as written, not refused
        # as multiline. A nested dow flow list stays visible.
        for frontmatter in (
                "---\nschedule: {kind: daily, "
                "time: '00:05:00'}\n---\n",
                '---\nid: "job-a" # note\n---\n',
                "---\nid: 'job-a'\n---\n",
                "---\nschedule:\n  kind: weekly\n"
                "  dow: [Mon, Tue]\n---\n"):
            with self.subTest(frontmatter=frontmatter):
                self.assertEqual(
                    sync._noncanonical_keys(frontmatter), [])


class NestedScheduleTruncationTest(unittest.TestCase):
    """Nested schedule lines after blank or comment lines, or at
    an indent other than two spaces, are still schedule state a
    YAML reader acts on. The reader must see the whole block, so
    a differing time refuses and an allowlist entry binds it."""

    VARIANTS = (
        # One-space nested indent is valid YAML.
        "schedule:\n kind: daily\n timezone: Africa/Lagos\n"
        " time: %s\n",
        # Blank line inside the nested block.
        "schedule:\n  kind: daily\n  timezone: Africa/Lagos\n"
        "\n  time: %s\n",
        # Comment line inside the nested block.
        "schedule:\n  kind: daily\n  # timing below\n"
        "  timezone: Africa/Lagos\n  time: %s\n",
        # Deeper nested indent is valid YAML too.
        "schedule:\n    kind: daily\n"
        "    timezone: Africa/Lagos\n    time: %s\n",
    )

    def _text(self, variant, time):
        return ("---\nid: oddxg-aimode-acquisition-owner\n"
                "enabled: true\n" + variant % time
                + "---\nbody\n")

    def test_differing_time_after_truncation_point_refuses(self):
        for variant in self.VARIANTS:
            with self.subTest(variant=variant):
                with tempfile.TemporaryDirectory() as td:
                    repo, saved, _ = _tree(
                        td, self._text(variant, "00:05:00"),
                        self._text(variant, "00:06:00"))
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertEqual(
                        plan[0]["action"],
                        "refuse-schedule-mismatch")

    def test_same_time_after_truncation_point_stays_in_sync(self):
        for variant in self.VARIANTS:
            with self.subTest(variant=variant):
                with tempfile.TemporaryDirectory() as td:
                    text = self._text(variant, "00:05:00")
                    repo, saved, _ = _tree(td, text, text)
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertEqual(plan[0]["action"], "in-sync")
                    self.assertIn("time=00:05:00",
                                  plan[0]["saved_schedule"])

    def test_allowlist_binds_time_after_blank_line(self):
        # A saved-only job rescheduled after the blank line must
        # fall out of its allowlist entry, not stay accepted.
        variant = self.VARIANTS[1]
        path = ("daily/oddxg-aimode-acquisition-owner__"
                "daily@00:05:00.md")
        allowlist = _allowlist("saved-only", path, "true")
        for time, expected in (("00:05:00", "accepted-saved-only"),
                               ("00:06:00", "refuse-saved-only")):
            with self.subTest(time=time):
                with tempfile.TemporaryDirectory() as td:
                    repo, saved, _ = _tree(
                        td, None, self._text(variant, time),
                        allowlist)
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertEqual(plan[0]["action"], expected)

    def test_marker_line_inside_schedule_refuses(self):
        # An indented marker, or a zero-indent marker with a
        # trailing space, inside the schedule block is not the
        # frontmatter delimiter. It must not truncate the time
        # stated after it into an in-sync or accepted row.
        for marker in ("  ---\n", "--- \n"):
            with self.subTest(marker=repr(marker)):
                variant = ("schedule:\n  kind: daily\n"
                           "  timezone: Africa/Lagos\n"
                           + marker + "  time: %s\n")
                with tempfile.TemporaryDirectory() as td:
                    repo, saved, _ = _tree(
                        td, self._text(variant, "00:05:00"),
                        self._text(variant, "00:06:00"))
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertTrue(
                        plan[0]["action"].startswith("refuse-"),
                        plan[0]["action"])
                path = ("daily/oddxg-aimode-acquisition-owner__"
                        "daily@00:05:00.md")
                allowlist = _allowlist("saved-only", path, "true")
                with tempfile.TemporaryDirectory() as td:
                    repo, saved, _ = _tree(
                        td, None,
                        self._text(variant, "00:06:00"),
                        allowlist)
                    plan = sync.plan_sync(repo, saved,
                                          today=TODAY)
                    self.assertTrue(
                        plan[0]["action"].startswith("refuse-"),
                        plan[0]["action"])

    def test_duplicate_time_after_marker_refuses(self):
        text = self._text(
            "schedule:\n  kind: daily\n"
            "  timezone: Africa/Lagos\n  time: 00:05:00\n"
            "  ---\n  time: %s\n", "00:06:00")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, text, text)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertTrue(
                plan[0]["action"].startswith("refuse-"),
                plan[0]["action"])

    def test_duplicate_time_after_comment_refuses(self):
        text = self._text(
            "schedule:\n  kind: daily\n  time: 00:05:00\n"
            "  # again\n  time: %s\n", "00:06:00")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = _tree(td, text, text)
            plan = sync.plan_sync(repo, saved, today=TODAY)
            self.assertTrue(
                plan[0]["action"].startswith("refuse-"),
                plan[0]["action"])


if __name__ == "__main__":
    unittest.main()
