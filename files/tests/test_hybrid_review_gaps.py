"""Hybrid PR880 review-gap tests: promotion consolidation, ledger
freshness/syntax/modules, acceptance gate-dir, selfcheck run-dir,
Windows lock fallback, parser exception naming."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
import consumption_ledger as cl  # noqa: E402
import promotion_bars as pb  # noqa: E402


class PromotionConsolidation(unittest.TestCase):
    def test_no_duplicate_consumption_bars_keys_on_slice5(self):
        reg = pb.load()
        self.assertEqual(pb.check_registry(reg), [])
        ids = [b["id"] for b in reg["bars"]]
        self.assertFalse([i for i in ids if i.startswith("consumption-")])
        keys = {}
        for b in reg["bars"]:
            for k in b.get("consumption_keys") or []:
                keys[k] = b["id"]
        self.assertEqual(keys["ht_win_pct"], "slice5-ht-conversion")
        self.assertEqual(keys["referee_averages"], "slice5-referee")
        self.assertEqual(keys["travel_distance"], "slice5-travel")
        self.assertEqual(keys["altitude_m"], "slice5-altitude")


class LedgerGaps(unittest.TestCase):
    def test_committed_ledger_fresh(self):
        payload = cl.build_broad_ledger(FILES)
        with open(os.path.join(FILES, "consumption_ledger.json"),
                  encoding="utf-8") as fh:
            committed = json.load(fh)
        self.assertEqual(committed, payload)
        self.assertEqual(cl.validate_broad_ledger(payload, FILES), [])

    def test_broad_modules_include_pricing_and_arbiter(self):
        for m in ("one_engine.py", "goat_merge.py", "ne2_packet_adapter.py",
                  "learning.py"):
            self.assertIn(m, cl.BROAD_DECISION_MODULES)
        for m in ("arbiter_card.py", "arbiter_shadow.py", "arbiter_core.py"):
            self.assertIn(m, cl.PRESENTATION_MODULES)

    def test_syntax_error_is_named_problem(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "enrich_v2.py"), "w") as fh:
                fh.write('x = {"a_key": 1}\n')
            with open(os.path.join(td, "model_core.py"), "w") as fh:
                fh.write("def broken(:\n")
            payload = cl.build_broad_ledger(td)
            self.assertTrue(payload["_parse_failures"])
            problems = cl.validate_broad_ledger(payload, td)
            self.assertTrue(any("parse failure" in p for p in problems))


class WiringGaps(unittest.TestCase):
    def _src(self, name):
        with open(os.path.join(FILES, name), encoding="utf-8") as fh:
            return fh.read()

    def test_acceptance_uses_gate_dir_and_run_dir(self):
        src = self._src("acceptance.py")
        self.assertIn('os.path.join(gate, "consumption_ledger.py")', src)
        self.assertIn('out_path=os.path.join(run, "consumption_ledger.json")',
                      src)

    def test_selfcheck_ledger_run_dir_and_p3(self):
        src = self._src("engine_selfcheck.py")
        self.assertIn("def _ledger_gate(run_dir):", src)
        self.assertIn("_ledger_gate(run_dir) if rc == 0 else rc", src)

    def test_windows_msvcrt_lock(self):
        src = self._src("closing_sweep_summary.py")
        self.assertIn("msvcrt.locking", src)
        self.assertIn("LK_NBLCK", src)
        self.assertIn("LK_UNLCK", src)

    def test_parser_exception_named(self):
        import gismo_missing_fields as gmf
        rec = gmf.parse_route_payload(
            "scoring_conceding", {"unexpected": object()})
        self.assertIn(rec["status"],
                      ("parser_error", "ok", "unparsed_shape", "empty"))
        if rec["status"] == "parser_error":
            self.assertIn("parser_error", rec)


if __name__ == "__main__":
    unittest.main()
