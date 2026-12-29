"""Judge authority registry shape and fail closed validation.

Lane 6075a, 29 December 2026. The authority values are owed by
Peter, so every shipped value stays blank. Blank must be named,
never filled in by code, and a route that claims a state outside
the known not enabled states must refuse until Peter supplies
the values. The deterministic fallback stays degraded.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import arbiter_judge as judge


def _packet():
    return {
        "candidates": {
            "A": {"leg": {"market": "Draw No Bet",
                          "outcome": "Home"}},
            "B": {"leg": {"market": "Draw No Bet",
                          "outcome": "Away"}},
        },
        "evidence_ids": ["ev-1"],
        "triggers": ["disagreement"],
    }


class JudgeAuthorityRegistryTests(unittest.TestCase):
    def test_every_route_has_blank_peter_authority_fields(self):
        self.assertEqual(
            judge.AUTHORITY_FIELDS,
            ("authorised_by", "authorised_on",
             "approval_reference"))
        self.assertIn("Peter", judge.PETER_AUTHORITY_GATE)
        for route, row in judge.ADAPTER_REGISTRY.items():
            self.assertTrue(row["authority"].strip(), route)
            self.assertEqual(
                tuple(row["authority_fields"]),
                judge.AUTHORITY_FIELDS, route)
            for field in judge.AUTHORITY_FIELDS:
                self.assertIsNone(
                    row["authority_fields"][field],
                    route + "." + field)
            self.assertEqual(
                judge.missing_authority_fields(route),
                judge.AUTHORITY_FIELDS, route)

    def test_current_registry_shape_is_valid(self):
        self.assertEqual(judge.validate_adapter_registry(), ())

    def test_blank_authority_sentence_is_named(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        registry["gemini_testing"]["authority"] = "  "
        problems = judge.validate_adapter_registry(registry)
        self.assertIn("gemini_testing.authority", problems)

    def test_missing_and_extra_authority_fields_are_named(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        del registry["kimi_token_pass"]["authority_fields"][
            "authorised_on"]
        registry["kimi_token_pass"]["authority_fields"][
            "invented"] = "x"
        problems = judge.validate_adapter_registry(registry)
        self.assertIn(
            "kimi_token_pass.authority_fields.authorised_on",
            problems)
        self.assertIn(
            "kimi_token_pass.authority_fields.invented",
            problems)

    def test_enabled_claim_with_blank_fields_fails_closed(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        registry["kimi_token_pass"]["state"] = "live"
        problems = judge.validate_adapter_registry(registry)
        for field in judge.AUTHORITY_FIELDS:
            self.assertIn(
                "kimi_token_pass.authority_fields." + field,
                problems)

    def test_enabled_claim_with_filled_fields_passes(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        row = registry["kimi_token_pass"]
        row["state"] = "live"
        row["authority_fields"] = {
            field: "recorded" for field in judge.AUTHORITY_FIELDS}
        self.assertEqual(
            judge.validate_adapter_registry(registry), ())
        self.assertEqual(
            judge.missing_authority_fields(
                "kimi_token_pass", registry), ())

    def test_unknown_route_names_every_field_missing(self):
        self.assertEqual(
            judge.missing_authority_fields("no_such_route"),
            judge.AUTHORITY_FIELDS)

    def test_default_checker_refuses_invalid_registry_by_name(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        registry["gemini_testing"]["authority"] = ""
        original = judge.ADAPTER_REGISTRY
        judge.ADAPTER_REGISTRY = registry
        try:
            checker = judge.default_judge_checker(environ={})
        finally:
            judge.ADAPTER_REGISTRY = original
        self.assertIn(
            "gemini_testing.authority",
            checker.authority_problems)
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "judge_route_misconfigured")

    def test_unconfigured_route_still_degrades_by_name(self):
        checker = judge.default_judge_checker(environ={})
        self.assertEqual(checker.authority_problems, ())
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind,
            "credential_route_not_configured")


if __name__ == "__main__":
    unittest.main()
