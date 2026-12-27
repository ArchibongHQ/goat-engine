"""Tests for the halt gate checker: fail closed unless a valid lift scope allows the job."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_gate  # noqa: E402

NOW = datetime(2026, 12, 27, 5, 0, tzinfo=timezone(timedelta(hours=1)))
ENV = {"GOAT_SHA_GATE": "refuse"}


def make_record(**overrides):
    """Build a valid lift scope record, then apply overrides and rehash unless told not to."""
    record = {
        "job": "daily-oracle-midday-refresh",
        "board_date": "2026-12-27",
        "generation_id": "2026-12-27-main-abc",
        "frozen_head": "a" * 40,
        "actions": ["refresh_board", "report_coordinator"],
        "expires_at": "2026-12-27T23:59:59+01:00",
    }
    rehash = overrides.pop("rehash", True)
    record.update(overrides)
    if rehash:
        record["lift_scope_hash"] = halt_gate.scope_hash(record)
    return record


class HaltGateTests(unittest.TestCase):
    """Each refusal shape must raise HaltRefusal; only a valid scope allows."""

    def write(self, record):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(record, tmp)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        return tmp.name

    def check(self, record, job="daily-oracle-midday-refresh", env=None):
        return halt_gate.require_job_allowed(
            job, record_path=self.write(record), now=NOW, env=ENV if env is None else env)

    def test_valid_scope_allows(self):
        result = self.check(make_record())
        self.assertEqual(result["job"], "daily-oracle-midday-refresh")

    def test_missing_record_refuses(self):
        with self.assertRaises(halt_gate.HaltRefusal):
            halt_gate.require_job_allowed(
                "daily-oracle-midday-refresh",
                record_path="/nonexistent/halt_lift_scope.json", now=NOW, env=ENV)

    def test_gate_not_refuse_refuses(self):
        for env in ({}, {"GOAT_SHA_GATE": "warn"}, {"GOAT_SHA_GATE": "off"},
                    {"GOAT_SHA_GATE": "REFUSE"}, {"GOAT_SHA_GATE": ""}):
            with self.assertRaises(halt_gate.HaltRefusal):
                self.check(make_record(), env=env)

    def test_override_or_release_env_present_refuses(self):
        for name in ("GOAT_SHA_GATE_OVERRIDE", "GOAT_SHA_GATE_OVERRIDE_LOG",
                     "GOAT_RELEASE_SHA", "GOAT_RELEASE_DIGEST"):
            env = dict(ENV, **{name: ""})
            with self.assertRaises(halt_gate.HaltRefusal):
                self.check(make_record(), env=env)

    def test_unknown_job_refuses(self):
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(make_record(), job="some-other-job")

    def test_wrong_job_date_expired_refuse(self):
        for record in (make_record(job="goat-feeling-lucky"),
                       make_record(board_date="2026-12-26"),
                       make_record(expires_at="2026-12-27T04:59:59+01:00")):
            with self.assertRaises(halt_gate.HaltRefusal):
                self.check(record)

    def test_hash_mismatch_and_placeholder_refuse(self):
        bad = make_record(actions=["refresh_board", "report_coordinator", "book"],
                          rehash=False, lift_scope_hash="0" * 64)
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(bad)
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(make_record(frozen_head="<FINAL_MERGED_HEAD>"))

    def test_missing_required_action_refuses(self):
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(make_record(actions=["refresh_board"]))

    def test_wider_grant_with_recomputed_hash_refuses(self):
        wider = make_record(
            actions=["refresh_board", "report_coordinator", "book"])
        with self.assertRaises(halt_gate.HaltRefusal) as ctx:
            self.check(wider)
        self.assertIn("wider", str(ctx.exception))

    def test_duplicate_action_refuses(self):
        dup = make_record(
            actions=["refresh_board", "refresh_board", "report_coordinator"])
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(dup)

    def test_wrongly_typed_binding_fields_refuse(self):
        bad = {"rehash": False, "lift_scope_hash": "0" * 64}
        for record in (make_record(frozen_head=["a"] * 40, **bad),
                       make_record(frozen_head=123, **bad),
                       make_record(generation_id={}, **bad),
                       make_record(generation_id=0, **bad),
                       make_record(generation_id=["<GEN>"], **bad)):
            with self.assertRaises(halt_gate.HaltRefusal):
                self.check(record)

    def test_unsigned_extra_field_refuses(self):
        record = make_record()
        record["book"] = True
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(record)

    def test_blank_generation_and_far_expiry_refuse(self):
        bad = {"rehash": False, "lift_scope_hash": "0" * 64}
        for record in (make_record(generation_id=" ", **bad),
                       make_record(generation_id="g\nx", **bad),
                       make_record(expires_at="2999-01-01T00:00:00+01:00")):
            with self.assertRaises(halt_gate.HaltRefusal):
                self.check(record)

    def test_non_text_job_refuses_not_crashes(self):
        with self.assertRaises(halt_gate.HaltRefusal):
            self.check(make_record(), job=[])

    def test_invisible_generation_and_overflow_expiry_refuse(self):
        bad = {"rehash": False, "lift_scope_hash": "0" * 64}
        for record in (make_record(generation_id="\u200b", **bad),
                       make_record(generation_id="\ufeff", **bad),
                       make_record(generation_id="\x00", **bad),
                       make_record(
                           expires_at="9999-12-31T23:59:59-12:00")):
            with self.assertRaises(halt_gate.HaltRefusal):
                self.check(record)

    def test_nested_and_duplicate_key_records_refuse(self):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        tmp.write("[" * 50000 + "]" * 50000)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        with self.assertRaises(halt_gate.HaltRefusal):
            halt_gate.require_job_allowed(
                "daily-oracle-midday-refresh", record_path=tmp.name,
                now=NOW, env=ENV)
        valid = json.dumps(make_record())
        tmp2 = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        tmp2.write('{"job":"goat-feeling-lucky",' + valid[1:])
        tmp2.close()
        self.addCleanup(os.unlink, tmp2.name)
        with self.assertRaises(halt_gate.HaltRefusal):
            halt_gate.require_job_allowed(
                "daily-oracle-midday-refresh", record_path=tmp2.name,
                now=NOW, env=ENV)

    def test_cli_refuses_without_record_exit_2(self):
        script = os.path.join(os.path.dirname(__file__), "..", "halt_gate.py")
        proc = subprocess.run(
            [sys.executable, script, "--job", "goat-feeling-lucky"],
            env={**os.environ, "GOAT_SHA_GATE": "refuse"},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("HALT_GATE: REFUSE", proc.stdout)


if __name__ == "__main__":
    unittest.main()
