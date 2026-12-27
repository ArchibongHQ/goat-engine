"""Tests for the halt lift record writer: second fence, fail closed, codes zero."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_gate  # noqa: E402
import halt_lift_writer  # noqa: E402

NOW = datetime(2026, 12, 27, 5, 0, tzinfo=timezone(timedelta(hours=1)))
HEAD = "a" * 40
GEN = "2026-12-27-main-abc"


def make_form(**overrides):
    """Build a lawful lift form, then apply overrides."""
    form = {
        "job": "daily-oracle-midday-refresh",
        "board_date": "2026-12-27",
        "generation_id": GEN,
        "frozen_head": HEAD,
        "actions": ["refresh_board", "report_coordinator"],
        "expires_at": "2026-12-27T23:59:59+01:00",
    }
    form.update(overrides)
    return form


class HaltLiftWriterTests(unittest.TestCase):
    """Each refusal writes nothing; only a lawful form writes one record."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def write(self, form=None, **kwargs):
        kwargs.setdefault("now", NOW)
        kwargs.setdefault("expected_head", HEAD)
        kwargs.setdefault("expected_generation_id", GEN)
        return halt_lift_writer.write_lift_record(
            make_form() if form is None else form, record_dir=self.dir, **kwargs)

    def assert_refused_clean(self, form=None, **kwargs):
        with self.assertRaises(halt_lift_writer.WriterRefusal):
            self.write(form, **kwargs)
        self.assertEqual(os.listdir(self.dir), [])

    def test_lawful_write_atomic_readback_codes_zero(self):
        record = self.write()
        path = os.path.join(self.dir, halt_gate.RECORD_NAME)
        self.assertEqual(os.listdir(self.dir), [halt_gate.RECORD_NAME])
        with open(path, encoding="utf-8") as handle:
            on_disk = json.load(handle)
        self.assertEqual(on_disk, record)
        self.assertEqual(set(on_disk), set(halt_gate.SCOPE_FIELDS) | {"lift_scope_hash"})
        self.assertEqual(on_disk["lift_scope_hash"], halt_gate.scope_hash(on_disk))
        # The checker itself accepts what the writer wrote.
        allowed = halt_gate.require_job_allowed(
            "daily-oracle-midday-refresh", record_path=path, now=NOW,
            env={"GOAT_SHA_GATE": "refuse"})
        self.assertEqual(allowed["frozen_head"], HEAD)

    def test_blank_field_refused(self):
        self.assert_refused_clean(make_form(generation_id=""))
        self.assert_refused_clean(make_form(generation_id="   "))

    def test_placeholder_refused(self):
        self.assert_refused_clean(make_form(frozen_head="<FINAL_MERGED_HEAD>"))
        self.assert_refused_clean(make_form(generation_id="<GEN>"))

    def test_unknown_job_refused(self):
        self.assert_refused_clean(make_form(job="some-other-job"))

    def test_wider_actions_refused(self):
        self.assert_refused_clean(make_form(
            actions=["refresh_board", "report_coordinator", "book"]))

    def test_wider_grant_recomputed_hash_still_refused(self):
        # Even a form whose hash would recompute correctly never writes wider.
        form = make_form(actions=["refresh_board", "report_coordinator", "book"])
        self.assertTrue(halt_gate.scope_hash(form))
        self.assert_refused_clean(form)

    def test_narrower_actions_refused(self):
        self.assert_refused_clean(make_form(actions=["refresh_board"]))

    def test_generation_mismatch_refused(self):
        self.assert_refused_clean(expected_generation_id="2026-12-27-main-xyz")

    def test_short_head_refused(self):
        self.assert_refused_clean(make_form(frozen_head="a" * 39),
                                  expected_head="a" * 39)

    def test_non_hex_head_refused(self):
        self.assert_refused_clean(make_form(frozen_head="g" * 40),
                                  expected_head="g" * 40)
        self.assert_refused_clean(make_form(frozen_head="A" * 40),
                                  expected_head="A" * 40)

    def test_naive_expiry_refused(self):
        self.assert_refused_clean(make_form(expires_at="2026-12-27T23:59:59"))

    def test_past_expiry_refused(self):
        self.assert_refused_clean(make_form(expires_at="2026-12-27T04:59:59+01:00"))

    def test_wrong_board_date_refused(self):
        self.assert_refused_clean(make_form(
            board_date="2026-12-26", expires_at="2026-12-26T23:59:59+01:00"))

    def test_moved_head_refused(self):
        self.assert_refused_clean(expected_head="b" * 40)

    def test_second_different_head_refused(self):
        self.write()
        with self.assertRaises(halt_lift_writer.WriterRefusal):
            self.write(make_form(frozen_head="b" * 40), expected_head="b" * 40)
        with open(os.path.join(self.dir, halt_gate.RECORD_NAME),
                  encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["frozen_head"], HEAD)

    def test_unexpired_different_job_record_refused(self):
        self.write()
        form = make_form(job="goat-feeling-lucky",
                         actions=["build_slip", "book", "send_whatsapp"])
        with self.assertRaises(halt_lift_writer.WriterRefusal):
            self.write(form)
        with open(os.path.join(self.dir, halt_gate.RECORD_NAME),
                  encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["job"],
                             "daily-oracle-midday-refresh")

    def test_type_confusion_every_field_refused(self):
        for field in halt_gate.SCOPE_FIELDS:
            for bad in ([], {}, 7, True, None):
                self.assert_refused_clean(make_form(**{field: bad}))

    def test_unsigned_extra_field_refused(self):
        form = make_form()
        form["book"] = True
        self.assert_refused_clean(form)

    def test_invisible_generation_refused(self):
        for gen in ("\u200b", "\ufeff", "\x00", "a b", "a\nb"):
            self.assert_refused_clean(make_form(generation_id=gen),
                                      expected_generation_id=gen)

    def test_far_future_and_off_board_date_expiry_refused(self):
        self.assert_refused_clean(
            make_form(expires_at="9999-12-31T23:59:59-12:00"))
        self.assert_refused_clean(
            make_form(expires_at="2026-12-28T00:30:00+01:00"))
        # Lying offset: same wall time, Lagos date is the next day.
        self.assert_refused_clean(
            make_form(expires_at="2026-12-27T23:59:59-12:00"))

    def test_duplicate_actions_refused_reordered_writes_table_order(self):
        self.assert_refused_clean(make_form(
            actions=["refresh_board", "refresh_board", "report_coordinator"]))
        record = self.write(make_form(
            actions=["report_coordinator", "refresh_board"]))
        self.assertEqual(record["actions"],
                         list(halt_gate.JOB_ACTIONS["daily-oracle-midday-refresh"]))

    def test_symlink_record_dir_refused(self):
        link = os.path.join(tempfile.mkdtemp(), "link")
        os.symlink(self.dir, link)
        with self.assertRaises(halt_lift_writer.WriterRefusal):
            halt_lift_writer.write_lift_record(
                make_form(), record_dir=link, now=NOW,
                expected_head=HEAD, expected_generation_id=GEN)
        self.assertEqual(os.listdir(self.dir), [])

    def test_readback_mismatch_refuses_and_leaves_no_record(self):
        real_replace = os.replace

        def corrupting_replace(src, dst):
            real_replace(src, dst)
            with open(dst, "w", encoding="utf-8") as handle:
                handle.write("{}")

        halt_lift_writer.os.replace = corrupting_replace
        try:
            with self.assertRaises(halt_lift_writer.WriterRefusal):
                self.write()
        finally:
            halt_lift_writer.os.replace = real_replace
        self.assertEqual(os.listdir(self.dir), [])

    def test_falsy_wrongly_typed_clock_refused(self):
        for bad_now in (0, False, ""):
            self.assert_refused_clean(now=bad_now)

    def test_cli_duplicate_and_nested_form_refuse_exit_2(self):
        script = os.path.join(os.path.dirname(__file__), "..",
                              "halt_lift_writer.py")
        for payload in ('{"job":"x",' + json.dumps(make_form())[1:],
                        "[" * 50000 + "]" * 50000):
            form_path = os.path.join(self.dir, "form.json")
            with open(form_path, "w", encoding="utf-8") as handle:
                handle.write(payload)
            proc = subprocess.run(
                [sys.executable, script, "--form", form_path,
                 "--record-dir", self.dir, "--expected-head", HEAD,
                 "--expected-generation-id", GEN],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("codes=0", proc.stdout)
            self.assertNotIn(halt_gate.RECORD_NAME, os.listdir(self.dir))
            os.unlink(form_path)


if __name__ == "__main__":
    unittest.main()
