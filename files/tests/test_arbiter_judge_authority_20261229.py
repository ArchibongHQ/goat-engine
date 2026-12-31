"""Judge authority registry shape and fail closed validation.

Lane 6075a, 29 December 2026. Peter first filled the Gemini
row for a proof spin only, then approved production judge
authority on 30 December 2026, booking allowed when all
gates pass. Every other route stays blank. Blank must be named, never
filled in by code, and a route that claims a state outside the
known not enabled states must refuse until Peter supplies the
values. The deterministic fallback stays degraded.
"""
import copy
import json
import os
import tempfile
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import arbiter_core as core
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


class _ProofSpinStateIsolation:
    """Each test gets its own persistent cap state file."""

    def setUp(self):
        judge._PROOF_SPIN_ROUTED["rows"] = 0
        self._state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._state_tmp.cleanup)
        self.state_path = os.path.join(
            self._state_tmp.name, "proof_spin.json")
        self.environ = {
            judge.PROOF_SPIN_STATE_ENV: self.state_path}


class JudgeAuthorityRegistryTests(
        _ProofSpinStateIsolation, unittest.TestCase):

    def test_gemini_production_authority_filled_others_blank(self):
        self.assertEqual(
            judge.AUTHORITY_FIELDS,
            ("authorised_by", "authorised_on",
             "approval_reference"))
        self.assertIn("Peter", judge.PETER_AUTHORITY_GATE)
        gemini = judge.ADAPTER_REGISTRY["gemini_testing"]
        self.assertEqual(
            gemini["authority_fields"]["authorised_by"],
            "Peter Archibong")
        self.assertEqual(
            gemini["authority_fields"]["authorised_on"],
            "2026-12-30")
        self.assertIn(
            "Approve production judge authority",
            gemini["authority_fields"]["approval_reference"])
        self.assertIn(
            "booking allowed when all gates pass",
            gemini["authority_fields"]["approval_reference"])
        self.assertEqual(
            gemini["authority_scope"],
            "production_booking_when_gates_pass")
        self.assertIsNone(gemini["max_routed_rows"])
        self.assertIs(gemini["booking_allowed"], True)
        self.assertEqual(
            judge.missing_authority_fields("gemini_testing"), ())
        for route, row in judge.ADAPTER_REGISTRY.items():
            self.assertTrue(row["authority"].strip(), route)
            self.assertEqual(
                tuple(row["authority_fields"]),
                judge.AUTHORITY_FIELDS, route)
            if route == "gemini_testing":
                continue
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

    def test_enabled_claim_with_filled_fields_fails_closed(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        row = registry["kimi_token_pass"]
        row["state"] = "live"
        row["authority_fields"] = {
            field: "recorded" for field in judge.AUTHORITY_FIELDS}
        row["authority_scope"] = \
            "production_booking_when_gates_pass"
        row["max_routed_rows"] = None
        row["booking_allowed"] = True
        problems = judge.validate_adapter_registry(registry)
        self.assertIn("kimi_token_pass.state", problems)
        for field in judge.AUTHORITY_FIELDS:
            self.assertIn(
                "kimi_token_pass.authority_fields." + field,
                problems)

    def test_widened_production_fields_fail_closed(self):
        for key, widened in (
                ("authority_scope", "live"),
                ("max_routed_rows", 101),
                ("booking_allowed", False)):
            registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
            registry["gemini_testing"][key] = widened
            problems = judge.validate_adapter_registry(registry)
            self.assertIn(
                "gemini_testing." + key, problems, key)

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
            checker = judge.default_judge_checker(environ=self.environ)
        finally:
            judge.ADAPTER_REGISTRY = original
        self.assertIn(
            "gemini_testing.authority",
            checker.registry_problems)
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "judge_route_misconfigured")

    def test_unconfigured_route_still_degrades_by_name(self):
        checker = judge.default_judge_checker(environ=self.environ)
        self.assertEqual(checker.registry_problems, ())
        self.assertEqual(
            checker.gate_scope,
            "production_booking_when_gates_pass")
        self.assertIsNone(checker.row_cap)
        # Unconfigured production route still fails closed.
        self.assertIs(checker.booking_allowed, False)
        self.assertIs(checker.proof_spin_only, False)
        self.assertIs(checker.production_authority, True)
        self.assertEqual(
            checker.gate_fields["by"],
            "Peter Archibong")
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind,
            "credential_route_not_configured")

    def test_checker_gate_metadata_is_not_identity(self):
        # Regression: authority shaped checker attributes were
        # read by arbiter_core as provider declarations, and
        # their container values overflowed every checker into
        # judge_route_misconfigured. Gate metadata must leave
        # the declared identity exactly the configured route.
        for checker in (
                judge.default_judge_checker(
                    environ=self.environ),
                judge.make_judge_checker(
                    sender=lambda request: {},
                    provider="vercel_gateway",
                    route_name="vercel_gateway",
                    intended_model="moonshotai/kimi-k2-thinking")):
            declared = core.collect_declared_identity(
                core.identity_attributes(checker))
            self.assertFalse(declared["overflow"], declared)
            self.assertEqual(
                declared["route"], [checker.judge_route])
            self.assertEqual(
                declared["provider"], [checker.judge_provider])

    def test_unavailable_checker_burns_no_cap_row(self):
        # Regression: unavailable Gemini checkers were wrapped
        # in the cap, so a board run with no connector
        # configured burned persistent proof rows with no
        # model call. They keep the booking off gate metadata
        # and their error kind, and claim nothing.
        for environ, kind in (
                (dict(self.environ),
                 "credential_route_not_configured"),
                (dict(self.environ, GOAT_JUDGE_TIMEOUT_S="0"),
                 "judge_route_misconfigured"),
                (dict(self.environ,
                      GOAT_JUDGE_GEMINI_CONNECTOR="named",
                      GOAT_JUDGE_GEMINI_MODEL="not-a-model"),
                 "judge_route_misconfigured")):
            checker = judge.default_judge_checker(
                environ=environ)
            self.assertIs(checker.booking_allowed, False)
            self.assertIs(checker.proof_spin_only, False)
            with self.assertRaises(
                    judge.JudgeUnavailable) as caught:
                checker(_packet())
            self.assertEqual(caught.exception.kind, kind)
            self.assertFalse(
                os.path.exists(self.state_path),
                "unavailable checker claimed a cap row")

    def test_configured_production_checker_books_when_gates_pass(self):
        checker = judge.default_judge_checker(environ={
            "GOAT_JUDGE_GEMINI_CONNECTOR": "custom.gemini-defter3",
            "GOAT_JUDGE_GEMINI_MODEL": "gemini-3.6-flash"})
        self.assertIs(checker.booking_allowed, True)
        self.assertIs(checker.production_authority, True)
        self.assertIs(checker.proof_spin_only, False)
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"judge_present_class_census": {
                      "schema": "arbiter-judge-present-class-census-v2",
                      "present_classes": [],
                      "distinct_decided_fixtures": 0,
                      "model_decided": 0, "minimum_three_met": False,
                      "degraded": 0, "uncovered_names": [],
                      "gap_class": "no_present_classes",
                      "ruling_coverable": False,
                      "non_audit_present_class_proof_met": False}},
                  "board_verification": {"ok": True,
                                         "booking_allowed": True,
                                         "withheld": False}}
        self.assertFalse(
            judge.enforce_booking_authority(result, checker))
        self.assertIs(result["booking_allowed"], True)
        self.assertIs(result["withheld"], False)
        self.assertEqual(
            result["judge_booking_authority"]["authority_scope"],
            "production_booking_when_gates_pass")
        # No proof spin row is claimed by production authority.
        self.assertFalse(os.path.exists(self.state_path))

    def test_blank_and_unknown_routes_never_book(self):
        for route in ("kimi_token_pass", "claude_connector",
                      "vercel_gateway", "deterministic",
                      "no_model", "bogus_route"):
            checker = judge.default_judge_checker(
                environ={"GOAT_JUDGE_ROUTE": route})
            result = {"booking_allowed": True, "withheld": False,
                      "board_verification": {
                          "ok": True, "booking_allowed": True,
                          "withheld": False}}
            self.assertTrue(
                judge.enforce_booking_authority(result, checker),
                route)
            self.assertIs(result["booking_allowed"], False, route)
            self.assertIs(result["withheld"], True, route)
        result = {"booking_allowed": True, "withheld": False}
        self.assertTrue(
            judge.enforce_booking_authority(result, None))
        self.assertIs(result["booking_allowed"], False)

    def test_misconfigured_connector_name_never_books(self):
        # A connector value failing the connector-name pattern
        # is misconfiguration, like a blank connector: the
        # checker is unavailable and booking stays off, for the
        # primary and for the fallback alike.
        for environ in (
                {"GOAT_JUDGE_GEMINI_CONNECTOR": "bad name!"},
                {"GOAT_JUDGE_GEMINI_CONNECTOR": "custom.gemini",
                 "GOAT_JUDGE_GEMINI_FALLBACK_CONNECTOR":
                 "bad/name"}):
            checker = judge.default_judge_checker(
                environ=environ)
            self.assertIs(checker.booking_allowed, False)
            result = {"booking_allowed": True, "withheld": False}
            self.assertTrue(
                judge.enforce_booking_authority(result, checker))
            self.assertIs(result["booking_allowed"], False)
            with self.assertRaises(
                    judge.JudgeUnavailable) as caught:
                checker(_packet())
            self.assertEqual(
                caught.exception.kind,
                "judge_route_misconfigured")

    def test_malformed_gate_fields_default_deny(self):
        # Gate fields that are not a dictionary must default
        # deny, never crash and never leave booking standing.
        checker = judge.default_judge_checker(environ={
            "GOAT_JUDGE_GEMINI_CONNECTOR": "custom.gemini"})
        for malformed in ("forged", ["forged"], 7):
            checker.gate_fields = malformed
            result = {"booking_allowed": True,
                      "withheld": False}
            self.assertTrue(
                judge.enforce_booking_authority(
                    result, checker), repr(malformed))
            self.assertIs(result["booking_allowed"], False)
            self.assertIs(result["withheld"], True)

    def test_missing_gemini_row_is_named(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        del registry["gemini_testing"]
        self.assertIn(
            "gemini_testing.missing",
            judge.validate_adapter_registry(registry))

    def test_no_bet_candidate_never_stands_in_prompt(self):
        request = judge.judge_request(_packet())
        self.assertIn(
            "no_bet never stands",
            request["packet"]["evidence_note"])

    def test_proof_spin_cap_refuses_row_101_by_name(self):
        calls = []

        def fake(packet, feedback=None, route=None):
            calls.append(packet)
            return {"verdict": "A_stands"}

        checker = judge._proof_spin_checker(fake, environ=self.environ)
        for _ in range(100):
            checker(_packet())
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "judge_route_misconfigured")
        self.assertIn("100 routed rows", str(caught.exception))
        self.assertEqual(len(calls), 100)
        self.assertIs(checker.booking_allowed, False)



class JudgeBookingCapEnforcementTests(
        _ProofSpinStateIsolation, unittest.TestCase):

    def test_forged_gemini_authority_values_named(self):
        registry = copy.deepcopy(judge.ADAPTER_REGISTRY)
        registry["gemini_testing"]["authority_fields"] = {
            field: "recorded" for field in judge.AUTHORITY_FIELDS}
        problems = judge.validate_adapter_registry(registry)
        for field in judge.AUTHORITY_FIELDS:
            self.assertIn(
                "gemini_testing.authority_fields." + field,
                problems)

    def test_cap_shared_across_checker_instances(self):
        calls = []
        def fake(packet, feedback=None, route=None):
            calls.append(1)
            return {"verdict": "A_stands"}
        first = judge._proof_spin_checker(fake, environ=self.environ)
        for _ in range(60):
            first(_packet())
        second = judge._proof_spin_checker(fake, environ=self.environ)
        for _ in range(40):
            second(_packet())
        with self.assertRaises(judge.JudgeUnavailable):
            second(_packet())
        self.assertEqual(len(calls), 100)

    def test_booking_authority_forces_result_off(self):
        checker = judge._proof_spin_checker(
            lambda packet, feedback=None, route=None: {},
            environ=self.environ)
        result = {"booking_allowed": True, "withheld": False,
                  "board_verification": {
                      "ok": True, "booking_allowed": True,
                      "withheld": False}}
        self.assertTrue(
            judge.enforce_booking_authority(result, checker))
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)
        self.assertIs(
            result["board_verification"]["booking_allowed"],
            False)
        self.assertEqual(
            result["judge_booking_authority"]["authority_scope"],
            "proof_spin_only")
        self.assertEqual(
            result["judge_booking_authority"]["cap_scope"],
            "persistent_proof_spin_total")

    def test_cap_persists_across_process_restart(self):
        # The cap is 100 routed rows for the whole proof spin.
        # Simulate a producer restart by resetting every
        # in-process counter; only the state file may carry
        # the count, and row 101 must still refuse before the
        # wrapped checker runs.
        calls = []

        def fake(packet, feedback=None, route=None):
            calls.append(1)
            return {"verdict": "A_stands"}

        first = judge._proof_spin_checker(
            fake, environ=self.environ)
        for _ in range(100):
            first(_packet())
        with open(self.state_path, encoding="utf-8") as fh:
            state = json.load(fh)
        self.assertEqual(state["routed_rows"], 100)
        self.assertEqual(
            state["proof_spin_id"], judge.PROOF_SPIN_ID)
        judge._PROOF_SPIN_ROUTED["rows"] = 0
        restarted = judge._proof_spin_checker(
            fake, environ=self.environ)
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            restarted(_packet())
        self.assertIn(
            "100 routed rows", str(caught.exception))
        self.assertEqual(len(calls), 100)

    def test_unprovable_cap_state_refuses_before_model(self):
        calls = []

        def fake(packet, feedback=None, route=None):
            calls.append(1)
            return {"verdict": "A_stands"}

        for raw in ("not json",
                    json.dumps({"proof_spin_id": "other",
                                "routed_rows": 0}),
                    json.dumps(
                        {"proof_spin_id": judge.PROOF_SPIN_ID,
                         "routed_rows": "zero"})):
            with open(self.state_path, "w",
                      encoding="utf-8") as fh:
                fh.write(raw)
            checker = judge._proof_spin_checker(
                fake, environ=self.environ)
            with self.assertRaises(
                    judge.JudgeUnavailable) as caught:
                checker(_packet())
            self.assertEqual(
                caught.exception.kind,
                "judge_route_misconfigured")
            self.assertIn(
                "cap state unprovable", str(caught.exception))
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
