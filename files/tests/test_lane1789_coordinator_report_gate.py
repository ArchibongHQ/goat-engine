import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import coordinator_report_gate as gate


LAWFUL = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no. "
    "Booking code AB12-CD34 is preserved exactly."
)
GRANTS = {"merge": False, "enablement": False, "booking": False,
          "delivery": False, "halt_lift": False}


def write(directory, name, content):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return path


class CoordinatorReportGateTest(unittest.TestCase):
    def run_gate(self, draft, facts_obj, extra=()):
        with tempfile.TemporaryDirectory() as directory:
            draft_path = write(directory, "draft.md", draft)
            if isinstance(facts_obj, str):
                facts_path = write(directory, "facts.json", facts_obj)
            else:
                facts_path = write(directory, "facts.json", json.dumps(facts_obj))
            return gate.run([draft_path, "--facts", facts_path, *extra])

    def test_lawful_draft_passes_grants_false_checker_once(self):
        with mock.patch.object(gate, "lint_coordinator_draft",
                               wraps=gate.lint_coordinator_draft) as checker:
            code, payload = self.run_gate(
                LAWFUL, {"facts": {}, "expected_codes": ["AB12-CD34"]})
        self.assertEqual(0, code)
        self.assertTrue(payload["ok"])
        self.assertEqual([], payload["findings"])
        self.assertEqual(GRANTS, payload["grants"])
        self.assertEqual(1, checker.call_count)
        self.assertNotIn("AB12-CD34", json.dumps(payload))

    def test_exact_code_argument_must_match_byte_for_byte(self):
        code, payload = self.run_gate(LAWFUL, {"facts": {}},
                                      extra=("--code", "AB12CD34"))
        self.assertEqual(1, code)
        self.assertIn("EXACT_CODE_NOT_PRESERVED",
                      [f["code"] for f in payload["findings"]])
        self.assertEqual(GRANTS, payload["grants"])

    def test_smoothed_draft_refuses_with_exact_codes(self):
        draft = "The fix is merged locally and live. " + LAWFUL
        code, payload = self.run_gate(
            draft, {"facts": {"merged_scope": "local"}})
        self.assertEqual(1, code)
        codes = [f["code"] for f in payload["findings"]]
        self.assertIn("STAGE_SMOOTHING", codes)
        self.assertIn("CONTRADICTION_LOCAL_NOT_LIVE", codes)

    def test_true_grant_refuses_and_grants_stay_false(self):
        code, payload = self.run_gate(
            LAWFUL, {"facts": {}, "grants": {"booking": True}})
        self.assertEqual(1, code)
        self.assertIn("GRANT_TRUE", [f["code"] for f in payload["findings"]])
        self.assertEqual(GRANTS, payload["grants"])

    def test_missing_draft_is_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            facts_path = write(directory, "facts.json", "{}")
            code, payload = gate.run(
                [os.path.join(directory, "absent.md"), "--facts", facts_path])
        self.assertEqual(2, code)
        self.assertFalse(payload["ok"])
        self.assertEqual(GRANTS, payload["grants"])

    def test_invalid_facts_json_is_invalid(self):
        code, payload = self.run_gate(LAWFUL, "{not json")
        self.assertEqual(2, code)
        self.assertIn("INVALID_INPUT", [f["code"] for f in payload["findings"]])

    def test_mistyped_fact_is_invalid_not_refusal(self):
        code, payload = self.run_gate(LAWFUL, {"facts": {"live": "false"}})
        self.assertEqual(2, code)
        self.assertIn("INVALID_INPUT", [f["code"] for f in payload["findings"]])

    def test_unknown_fact_key_is_invalid(self):
        code, payload = self.run_gate(LAWFUL, {"facts": {"surprise": True}})
        self.assertEqual(2, code)

    def test_duplicate_keys_refused_at_every_level(self):
        cases = (
            '{"facts": {}, "grants": {"booking": true, "booking": false}}',
            '{"facts": {"live": false, "live": true}}',
            '{"facts": {}, "facts": {"live": true}}',
            '{"live": false, "live": true}',
            '{"facts": {"merged_scope": {"a": 1, "a": 2}}}',
        )
        for raw in cases:
            code, payload = self.run_gate(LAWFUL, raw)
            self.assertEqual(2, code, raw)
            self.assertIn("duplicate", payload["findings"][0]["detail"])
            self.assertEqual(GRANTS, payload["grants"])

    def test_unknown_key_echoes_length_only(self):
        key = "k" * 60000
        code, payload = self.run_gate(LAWFUL, {"facts": {key: True}})
        self.assertEqual(2, code)
        rendered = json.dumps(payload)
        self.assertNotIn(key, rendered)
        self.assertIn("60000", rendered)
        self.assertLess(len(rendered), 1000)

    def test_mistyped_fact_echoes_field_and_length_only(self):
        value = "v" * 60000
        code, payload = self.run_gate(LAWFUL, {"facts": {"live": value}})
        self.assertEqual(2, code)
        rendered = json.dumps(payload)
        self.assertNotIn(value, rendered)
        self.assertIn("live", rendered)
        self.assertIn("60000", rendered)
        self.assertLess(len(rendered), 1000)

    def test_missing_exact_code_never_echoes_code(self):
        code, payload = self.run_gate(LAWFUL, {"facts": {}},
                                      extra=("--code", "ZZ99-SECRET1"))
        self.assertEqual(1, code)
        self.assertIn("EXACT_CODE_NOT_PRESERVED",
                      [f["code"] for f in payload["findings"]])
        self.assertNotIn("ZZ99-SECRET1", json.dumps(payload))

    def test_nonstandard_json_constants_refused(self):
        for raw in ('{"facts": {"expected_goals_consumed": NaN}}',
                    '{"facts": {"expected_goals_consumed": Infinity}}',
                    '{"facts": {"expected_goals_consumed": -Infinity}}',
                    '{"facts": {"expected_goals_consumed": 1e999}}'):
            code, payload = self.run_gate(LAWFUL, raw)
            self.assertEqual(2, code, raw)
            self.assertEqual(GRANTS, payload["grants"])

    def test_oversized_draft_is_invalid(self):
        code, payload = self.run_gate("x" * (gate.MAX_DRAFT_BYTES + 1),
                                      {"facts": {}})
        self.assertEqual(2, code)

    def test_deeply_nested_facts_refused_not_crash(self):
        raw = '{"facts": {"merged_scope": ' + "[" * 20000 + "]" * 20000 + "}}"
        self.assertLess(len(raw.encode()), gate.MAX_FACTS_BYTES)
        code, payload = self.run_gate(LAWFUL, raw)
        self.assertEqual(2, code)
        self.assertIn("INVALID_INPUT", [f["code"] for f in payload["findings"]])
        self.assertIn("nesting", payload["findings"][0]["detail"])
        self.assertEqual(GRANTS, payload["grants"])

    def test_duplicate_stage_detail_never_echoes_draft_code(self):
        draft = (
            "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
            "Built: yes, branch fix/example at head 2337c32b. "
            "Merged: yes, code ZZ99-SECRET1 at head 2337c32b. Merged: no. "
            "Live: no. Delivered: no. Proven: no."
        )
        code, payload = self.run_gate(draft, {"facts": {}})
        self.assertEqual(1, code)
        self.assertIn("DUPLICATE_STAGE_CONTRADICTION",
                      [f["code"] for f in payload["findings"]])
        rendered = json.dumps(payload)
        self.assertNotIn("ZZ99-SECRET1", rendered)
        detail = [f["detail"] for f in payload["findings"]
                  if f["code"] == "DUPLICATE_STAGE_CONTRADICTION"][0]
        self.assertIn("merged", detail)
        self.assertIn("length", detail)


if __name__ == "__main__":
    unittest.main()
