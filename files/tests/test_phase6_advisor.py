import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from llm_advisor import (AdvisorUnavailable, FileBridgeAdvisor,
                         build_prompt, estimate_tokens,
                         make_advisor_from_env, parse_advisor_text,
                         priced_pool_from_candidates, trust_verdict)


class TestAdvisor(unittest.TestCase):
    def test_parse_strict(self):
        self.assertEqual(parse_advisor_text(
            '{"verdict":"keep","facts":[]}')["verdict"], "keep")
        with self.assertRaises(AdvisorUnavailable):
            parse_advisor_text("no json here")
        with self.assertRaises(AdvisorUnavailable):
            parse_advisor_text("")

    def test_bridge_roundtrip_and_usage(self):
        with tempfile.TemporaryDirectory() as d:
            adv = FileBridgeAdvisor(d)
            payload = {"eventId": "sr:match:1", "market": "1X2"}
            with self.assertRaises(AdvisorUnavailable):
                adv(payload, 20)
            self.assertTrue(os.path.exists(
                os.path.join(d, "sr:match:1.request.json")))
            json.dump({"recommendation": {"verdict": "keep", "facts": []},
                       "input_tokens": 500, "output_tokens": 40},
                      open(os.path.join(d, "sr:match:1.response.json"), "w"))
            self.assertEqual(adv(payload, 20)["verdict"], "keep")
            self.assertEqual(adv.usage["calls"], 1)
            self.assertEqual(adv.usage["input_tokens_measured"], 500)
            self.assertEqual(adv.usage["cost_usd"], 0.0)

    def test_env_default_off(self):
        self.assertIsNone(make_advisor_from_env({}))
        self.assertIsNone(make_advisor_from_env(
            {"GOAT_PHASE6_ADVISOR": "filebridge"}))
        self.assertIsNotNone(make_advisor_from_env(
            {"GOAT_PHASE6_ADVISOR": "filebridge",
             "GOAT_PHASE6_BRIDGE_DIR": "/tmp/x"}))

    def test_priced_pool_units(self):
        pool = priced_pool_from_candidates({1: {"e1": {"cands": [
            {"market": "1X2", "outcome": "Home", "odds": 2.0,
             "raw": 0.55, "imp": 0.50, "specifier": "",
             "score": {"conf": 54.0, "value_edge": 4.0}}]}}})
        c = pool["e1"][0]
        self.assertEqual((c["raw_prob"], c["implied_prob"],
                          c["confidence"], c["value_edge"]),
                         (55.0, 50.0, 54.0, 4.0))

    def test_trust_gate(self):
        self.assertEqual(trust_verdict(1.0, 0.01, 3), "trusted")
        self.assertEqual(trust_verdict(1.0, -0.01, 3), "not_trusted")
        self.assertEqual(trust_verdict(None, 0.01, 3), "insufficient_data")
        self.assertEqual(trust_verdict(1.0, 0.01, 0), "insufficient_data")

    def test_prompt_and_tokens(self):
        p = build_prompt({"eventId": "e"})
        self.assertIn("ONLY one JSON", p)
        self.assertGreater(estimate_tokens(p), 50)


if __name__ == "__main__":
    unittest.main()
