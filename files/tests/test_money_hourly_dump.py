"""Hourly money dump producer: fake local records only.

No database, no upload, no real backup. The encryptor is injected
by the caller (the AES-256-GCM encryptor built on the backup
encryption branch); here a fake stands in and its manifest block
must still pass the same validation a real block faces.
"""
import base64
import hashlib
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)

import money_hourly_dump as mh

UTC = timezone.utc
TAKEN = datetime(2026, 12, 19, 15, 0, tzinfo=UTC)
PLAN = {
    "cadence_minutes": 60,
    "tables": ["subscriptions", "quota_ledger", "billing_audit"],
    "encryption": {"algorithm": "aes-256-gcm",
                   "key_source": "secure-vault", "key_id": "k1"},
    "destination_prefix": "goat-backup/money/",
    "daily_full": True,
    "retention_hours": 168,
}
RECORDS = {
    "subscriptions": [{"id": "sub_fake_1", "status": "active"}],
    "quota_ledger": [{"id": "q_fake_1", "delta": -1},
                     {"id": "q_fake_2", "delta": 10}],
    "billing_audit": [],
}


def fake_encryptor(plaintext, object_key):
    block = {
        "algorithm": "aes-256-gcm",
        "key_source": "secure-vault",
        "key_id": "k1",
        "nonce": base64.b64encode(b"\x01" * 12).decode(),
        "plaintext_sha256": hashlib.sha256(plaintext).hexdigest(),
    }
    return b"FAKE-CIPHER:" + plaintext[::-1], block


def produce(taken=TAKEN, records=None, plan=None, encryptor=fake_encryptor):
    return mh.produce_hourly_dump(
        RECORDS if records is None else records,
        taken_at=taken, plan=PLAN if plan is None else plan,
        encryptor=encryptor)


class PlanTest(unittest.TestCase):
    def test_good_plan_passes(self):
        self.assertEqual(mh.plan_problems(PLAN), [])

    def test_plaintext_and_key_material_refused(self):
        bad = dict(PLAN, encryption={})
        self.assertTrue(mh.plan_problems(bad))
        bad = dict(PLAN, encryption=dict(PLAN["encryption"], key="x"))
        self.assertTrue(any("key material" in p
                            for p in mh.plan_problems(bad)))

    def test_missing_table_and_bad_retention_refused(self):
        bad = dict(PLAN, tables=["subscriptions"])
        self.assertTrue(any("quota_ledger" in p
                            for p in mh.plan_problems(bad)))
        self.assertTrue(mh.plan_problems(dict(PLAN, retention_hours=0)))


class ProduceTest(unittest.TestCase):
    def test_produce_builds_key_ciphertext_and_manifest(self):
        key, ciphertext, entry = produce()
        self.assertEqual(
            key, "goat-backup/money/2026/12/19/1500Z.json.enc")
        self.assertTrue(ciphertext.startswith(b"FAKE-CIPHER:"))
        self.assertNotIn(b"sub_fake_1", ciphertext)
        self.assertEqual(entry["row_counts"], {
            "subscriptions": 1, "quota_ledger": 2, "billing_audit": 0})
        self.assertEqual(entry["total_rows"], 3)
        self.assertEqual(mh.manifest_problems(entry, ciphertext), [])

    def test_missing_table_fails_loud(self):
        records = {k: v for k, v in RECORDS.items()
                   if k != "billing_audit"}
        with self.assertRaises(mh.DumpRefused) as ctx:
            produce(records=records)
        self.assertIn("billing_audit", str(ctx.exception))

    def test_extra_table_and_non_dict_record_fail_loud(self):
        with self.assertRaises(mh.DumpRefused):
            produce(records=dict(RECORDS, users=[]))
        bad = dict(RECORDS, subscriptions=["not-a-dict"])
        with self.assertRaises(mh.DumpRefused):
            produce(records=bad)

    def test_off_hour_and_naive_time_fail_loud(self):
        with self.assertRaises(mh.DumpRefused):
            produce(taken=TAKEN + timedelta(minutes=30))
        with self.assertRaises(mh.DumpRefused):
            produce(taken=TAKEN.replace(tzinfo=None))

    def test_no_encryptor_or_bad_block_fails_loud(self):
        with self.assertRaises(mh.DumpRefused):
            produce(encryptor=None)

        def plaintext_block(plaintext, object_key):
            return plaintext, {}

        with self.assertRaises(mh.DumpRefused):
            produce(encryptor=plaintext_block)

        def wrong_hash(plaintext, object_key):
            ct, block = fake_encryptor(plaintext, object_key)
            return ct, dict(block, plaintext_sha256="0" * 64)

        with self.assertRaises(mh.DumpRefused):
            produce(encryptor=wrong_hash)


class ManifestTest(unittest.TestCase):
    def test_tampered_ciphertext_and_counts_caught(self):
        _, ciphertext, entry = produce()
        self.assertTrue(mh.manifest_problems(entry, ciphertext + b"x"))
        bad = dict(entry, total_rows=99)
        self.assertTrue(mh.manifest_problems(bad, ciphertext))
        bad = dict(entry, encryption=dict(entry["encryption"], key="x"))
        self.assertTrue(mh.manifest_problems(bad, ciphertext))

    def test_sequence_gap_and_age(self):
        entries = [produce(taken=TAKEN + timedelta(hours=h))[2]
                   for h in (0, 1, 3)]
        problems = mh.sequence_problems(entries)
        self.assertTrue(any("gap" in p for p in problems))
        entries = entries[:2]
        self.assertEqual(mh.sequence_problems(entries), [])
        age = mh.newest_age_hours(entries, TAKEN + timedelta(hours=2))
        self.assertEqual(age, 1.0)
        self.assertTrue(mh.is_stale(entries, TAKEN + timedelta(hours=5)))
        self.assertFalse(mh.is_stale(entries, TAKEN + timedelta(hours=2)))

    def test_retention_keeps_newest_and_never_drops_invalid(self):
        entries = [produce(taken=TAKEN + timedelta(hours=h))[2]
                   for h in range(5)]
        now = TAKEN + timedelta(hours=100)
        plan = mh.retention_plan(entries, now=now, retention_hours=168)
        self.assertEqual(plan["delete"], [])
        plan = mh.retention_plan(entries, now=now, retention_hours=96)
        self.assertEqual(len(plan["delete"]), 4)
        self.assertIn(entries[-1]["key"], plan["keep"])
        broken = dict(entries[0], total_rows=99)
        plan = mh.retention_plan([broken], now=now, retention_hours=1)
        self.assertEqual(plan["delete"], [])
        self.assertTrue(plan["problems"])


if __name__ == "__main__":
    unittest.main()
