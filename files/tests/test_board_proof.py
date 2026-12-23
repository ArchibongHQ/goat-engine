"""Wave 1 board proof: Items 1, 3, 7, 8.

Error injected replay, separate evaluator capped at two
revision rounds, idempotent step receipts with booking keyed
to the signed manifest hash, and state scope enforcement.
No real booking, delivery, or pipeline entry point is touched.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from board_proof import evaluator, receipts, replay, scopes


class ReplayTests(unittest.TestCase):
    def test_healthy_thin_day_passes(self):
        board = replay.healthy_thin_board()
        result = evaluator.evaluate_board(board)
        self.assertTrue(result["ok"], result["failures"])
        self.assertFalse(result["withheld"])

    def test_recorded_bad_day_shape_withholds(self):
        board = replay.bad_day_board()
        cats = board["slips"]["categories"]
        self.assertEqual(len(cats), 27)
        self.assertEqual(
            sum(1 for c in cats.values() if not c["legs"]), 13)
        unique = {leg["event_id"] for c in cats.values()
                  for leg in c["legs"]}
        self.assertEqual(len(unique), 9)
        result = evaluator.evaluate_board(board)
        self.assertTrue(result["withheld"])
        codes = {f["code"] for f in result["failures"]}
        self.assertIn("canonical_final_mismatch", codes)
        self.assertIn("selected_fixture_not_in_slips", codes)
        self.assertIn("category_empty_without_reason", codes)

    def test_every_injected_fault_case(self):
        evidence = replay.run_replay()
        self.assertTrue(evidence["all_passed"], evidence)
        names = {c["case"] for c in evidence["cases"]}
        for required in (
                "stale_odds", "market_gone", "kickoff_buffer",
                "arbiter_finals_stale_canonical",
                "producer_failure", "weather_missing",
                "expected_goals_missing",
                "duplicate_fixture_names", "simulated_fixture",
                "stale_odds_and_weather_missing",
                "healthy_thin_day", "recorded_bad_day"):
            self.assertIn(required, names)
        for case in evidence["cases"]:
            self.assertTrue(case["passed"], case)
            self.assertEqual(case["outcome"],
                             case["expected_outcome"], case)
            for forbidden in case["forbidden_asserted"]:
                self.assertTrue(forbidden["held"], case)

    def test_replay_never_books_or_pads(self):
        evidence = replay.run_replay()
        for case in evidence["cases"]:
            self.assertFalse(case["booking_attempted"], case)
            self.assertFalse(case["padded"], case)
            self.assertFalse(case["silent_drop"], case)


class EvaluatorTests(unittest.TestCase):
    def test_evaluator_names_check_and_cannot_change_pick(self):
        board = replay.healthy_thin_board()
        board["rows"][0]["market"] = "Under 2.5"
        board["rows"][0]["outcome"] = "Under"
        before = copy.deepcopy(board)
        result = evaluator.evaluate_board(board)
        self.assertEqual(board, before)
        self.assertNotIn("board", result)
        self.assertNotIn("pick", result)
        codes = {f["code"] for f in result["failures"]}
        self.assertIn("forbidden_selection", codes)

    def test_two_round_cap_withholds_forever_loop(self):
        board = replay.bad_day_board()
        calls = []

        def never_fixes(current, failures):
            calls.append([f["code"] for f in failures])
            return copy.deepcopy(current)

        result = evaluator.run_revision_loop(board, never_fixes)
        self.assertEqual(result["outcome"], "withheld")
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(len(calls), 2)
        self.assertTrue(result["failures"])

    def test_revision_within_cap_can_ship(self):
        board = replay.healthy_thin_board()
        board["report_text"] = "Board ready \u2014 check it"

        def fixes_text(current, failures):
            fixed = copy.deepcopy(current)
            fixed["report_text"] = "Board ready. Check it."
            return fixed

        result = evaluator.run_revision_loop(board, fixes_text)
        self.assertEqual(result["outcome"], "ship")
        self.assertEqual(result["rounds"], 1)

    def test_side_file_disagreement_flags_and_canonical_wins(self):
        board = replay.healthy_thin_board()
        side = copy.deepcopy(board)
        side["rows"][0]["market"] = "Both Teams To Score"
        delivered, flags = scopes.resolve_delivery(board, side)
        self.assertIs(delivered, board)
        self.assertTrue(any("side" in f for f in flags))
        board["side_files"] = {"arbiter_side": side}
        result = evaluator.evaluate_board(board)
        self.assertTrue(result["ok"], result["failures"])
        self.assertTrue(result["flags"])


class ScopeTests(unittest.TestCase):
    def test_scopes_named_and_enforced(self):
        for scope in ("run", "board", "season", "lane"):
            doc = scopes.tag_document({"x": 1}, scope,
                                      board_date="2026-12-24")
            scopes.validate_scope(doc, scope)
            with self.assertRaises(scopes.ScopeError):
                scopes.validate_scope(doc, "board"
                                      if scope != "board" else "run")

    def test_side_file_is_evidence_never_booking_input(self):
        self.assertEqual(
            scopes.classify_name("arbiter_finals_side.json"),
            "evidence")
        self.assertEqual(
            scopes.classify_name("calibration_season.json"),
            "season")
        side = scopes.tag_document({"rows": []}, "board",
                                   canonical=False, evidence=True)
        with self.assertRaises(scopes.ScopeError):
            scopes.assert_booking_input(side)
        canonical = scopes.tag_document({"rows": []}, "board",
                                        canonical=True)
        scopes.assert_booking_input(canonical)

    def test_stale_label_cannot_attach(self):
        leg = {"event_id": "sr:match:1", "market": "Over 2.5",
               "outcome": "Over"}
        stale = {"kind": "gate", "board_date": "2026-12-23",
                 "event_id": "sr:match:1", "market": "Over 2.5",
                 "outcome": "Over"}
        self.assertFalse(scopes.label_can_attach(
            stale, leg, "2026-12-24"))
        fresh = dict(stale, board_date="2026-12-24")
        self.assertTrue(scopes.label_can_attach(
            fresh, leg, "2026-12-24"))
        wrong_leg = dict(fresh, market="Over 1.5")
        self.assertFalse(scopes.label_can_attach(
            wrong_leg, leg, "2026-12-24"))

    def test_credentials_never_in_scoped_state(self):
        with self.assertRaises(scopes.ScopeError):
            scopes.tag_document({"api_key": "x"}, "run")


class ReceiptTests(unittest.TestCase):
    def _pipeline(self, root, kill_after=None, counter=None):
        runner = receipts.StepRunner(root)
        state = {"value": 1}
        for index, name in enumerate(("acquire", "analyse",
                                      "slips", "manifest")):
            def step(inputs, name=name):
                if counter is not None:
                    counter.append(name)
                return {"step": name,
                        "value": inputs["value"] * 2 + 1}
            state, _skipped = runner.run_step(name, state, step)
            if kill_after == index:
                raise RuntimeError("killed at boundary %d" % index)
        return state

    def test_kill_resume_at_each_boundary_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = self._pipeline(os.path.join(tmp, "clean"))
            for boundary in range(4):
                root = os.path.join(tmp, "kill%d" % boundary)
                with self.assertRaises(RuntimeError):
                    self._pipeline(root, kill_after=boundary)
                resumed = self._pipeline(root)
                self.assertEqual(resumed, clean)
                self.assertEqual(receipts.canonical_hash(resumed),
                                 receipts.canonical_hash(clean))

    def test_rerun_skips_and_hand_edit_or_new_input_redoes(self):
        with tempfile.TemporaryDirectory() as tmp:
            counter = []
            self._pipeline(tmp, counter=counter)
            self.assertEqual(len(counter), 4)
            counter.clear()
            self._pipeline(tmp, counter=counter)
            self.assertEqual(counter, [])
            path = os.path.join(tmp, "analyse.json")
            with open(path) as handle:
                doc = json.load(handle)
            doc["value"] = 999
            with open(path, "w") as handle:
                json.dump(doc, handle)
            counter.clear()
            result = self._pipeline(tmp, counter=counter)
            self.assertIn("analyse", counter)
            self.assertNotEqual(result["value"], 999)

    def test_booking_keyed_to_signed_manifest_hash(self):
        manifest = receipts.sign_manifest(
            {"board_date": "2026-12-24",
             "slips": {"3 odds": ["sr:match:1"]}}, signer="arbiter")
        calls = []
        provider_codes = {}

        def fake_book(idempotency_key, signed_manifest):
            calls.append(idempotency_key)
            if idempotency_key not in provider_codes:
                provider_codes[idempotency_key] = "FAKE-CODE-1"
            return {"code": provider_codes[idempotency_key]}

        with tempfile.TemporaryDirectory() as tmp:
            ledger = receipts.BookingLedger(
                os.path.join(tmp, "booking_ledger.json"))
            first, replayed = ledger.book(manifest, fake_book)
            second, replayed_again = ledger.book(manifest, fake_book)
            self.assertFalse(replayed)
            self.assertTrue(replayed_again)
            self.assertEqual(first, second)
            self.assertEqual(len(calls), 1)
            self.assertEqual(
                calls[0], receipts.manifest_hash(manifest))
            tampered = copy.deepcopy(manifest)
            tampered["slips"] = {"3 odds": ["sr:match:2"]}
            with self.assertRaises(receipts.ReceiptError):
                ledger.book(tampered, fake_book)
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
