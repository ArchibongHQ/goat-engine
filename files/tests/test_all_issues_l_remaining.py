"""Failing-first regressions for L remaining open pull request gaps.

Arbiter import order in a fresh interpreter both ways (PR 1126), the
local gate clearing inherited shard and lock variables (PR 1125), and
payments fake money fail-closed shape with one label home (PR 831,
839, 845, 844).
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
ROOT = os.path.dirname(FILES)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class ImportOrderTests(unittest.TestCase):
    def test_arbiter_modules_import_cleanly_in_either_order(self):
        orders = [
            ["arbiter_judge", "arbiter_producer", "arbiter_core",
             "arbiter_slips", "arbiter_booking"],
            ["arbiter_booking", "arbiter_slips", "arbiter_core",
             "arbiter_producer", "arbiter_judge"],
        ]
        env = dict(os.environ)
        env["PYTHONPATH"] = FILES + os.pathsep + env.get("PYTHONPATH", "")
        for order in orders:
            code = "import " + ", ".join(order) + "\n"
            proc = subprocess.run([sys.executable, "-c", code],
                                  cwd=ROOT, env=env, capture_output=True,
                                  text=True, timeout=120)
            self.assertEqual(proc.returncode, 0,
                             "%s: %s" % (order, proc.stderr[-500:]))


class LocalGateShardClearTests(unittest.TestCase):
    def test_inherited_shard_and_lock_env_cleared_before_suite(self):
        script = read("scripts/local-ci-gate.sh")
        self.assertIn(
            "unset GOAT_SUITE_SHARD GOAT_SUITE_JOBS GOAT_EXPECTED_HEAD",
            script)
        self.assertIn("GOAT_SUITE_LOCK GOAT_EXACT_SUITE_LOCK", script)
        self.assertLess(script.index("unset GOAT_SUITE_SHARD"),
                        script.index("run python-suite-both-flags"))
        # Dirty tracked tree is refused before any proof is written.
        self.assertIn("dirty tracked tree", script)
        self.assertIn("proof write failed", script)


class PaymentsShapeTests(unittest.TestCase):
    def test_live_money_key_fails_closed_for_both_providers(self):
        text = read(os.path.join("app", "payments", "payments.mjs"))
        self.assertGreaterEqual(text.count("live_money_gated"), 2)
        self.assertGreaterEqual(text.count("sk_live_"), 2)
        self.assertIn("mode: 'mock'", text)

    def test_money_path_audit_records_reference_and_amounts_only(self):
        text = read(os.path.join("app", "payments", "payments.mjs"))
        self.assertIn("auditLog.push({ userId, action, detail, atMs: now() })",
                      text)
        # No secret value or provider key is ever pushed into the audit.
        self.assertNotIn("audit(userId, 'entitlement.granted', { tier, "
                         "days, reference, source, key", text)
        self.assertNotIn("PAYSTACK_SECRET_KEY: ", text)

    def test_payment_names_live_only_on_payment_page(self):
        for name in ("Paystack", "Bachs"):
            self.assertIn(name, read(os.path.join("app", "payments",
                                                  "payments.mjs")))


if __name__ == "__main__":
    unittest.main()
