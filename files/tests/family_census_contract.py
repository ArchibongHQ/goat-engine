#!/usr/bin/env python3
"""Shared synthetic contract tests for endpoint family census modules.

Each family test file imports its module and calls
`census_contract_tests(module)` to build the TestCase class. Every
payload is synthetic; no network, no real quote, no booking.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import decision_sources as ds
import endpoint_family_census as core
import family_census_fixtures as fx
import restored_endpoint_families as ref


def census_contract_tests(mod):
    FAMILY = mod.FAMILY

    class CensusContract(unittest.TestCase):
        def test_contract_matches_registry(self):
            self.assertIn(FAMILY, ref.REGISTRY)
            spec = ref.REGISTRY[FAMILY]
            self.assertEqual(mod.GROUP, spec["group"])
            self.assertEqual(mod.ROLE, spec["role"])
            if mod.ROLE == "decision_maker":
                self.assertEqual(
                    mod.NAMED_WEIGHT, ds.FAMILY_WEIGHTS[FAMILY])
            else:
                self.assertEqual(mod.NAMED_WEIGHT, spec["weight"])
            self.assertTrue(mod.EFFECT)
            self.assertTrue(mod.LAWFUL_UNAVAILABLE)
            for code, text in mod.LAWFUL_UNAVAILABLE.items():
                self.assertTrue(code)
                self.assertTrue(text)

        def test_consumed_fixture_has_effect_named(self):
            row = fx.present_row(
                source="synthetic " + FAMILY + " producer row")
            ev = fx.with_row(row, FAMILY)
            verdict = fx.consumed_verdict(mod, ev, FAMILY, row)
            res = mod.census([ev], {ev["eventId"]: verdict})
            self.assertEqual(res["eligible"], 1)
            counts = res["counts"]
            self.assertEqual(
                (counts["arrived"], counts["present"],
                 counts["joined"], counts["consumed"]),
                (1, 1, 1, 1))
            if mod.ROLE == "decision_maker" \
                    and not getattr(mod, "AUDIT_ONLY", False):
                self.assertEqual(counts["affected"], 1)
            else:
                self.assertEqual(counts["affected"], 0)
            fixture = res["fixtures"][ev["eventId"]]
            self.assertTrue(fixture["consumed"])
            self.assertEqual(fixture["effect"], mod.EFFECT)
            self.assertTrue(res["consumed_above_zero"])
            self.assertEqual(counts["unreconciled"], 0)
            self.assertIsNone(res["alarm"])

        def test_present_without_verdict_read_is_named(self):
            ev = fx.with_row(fx.present_row(), FAMILY)
            joined_only = {"eventId": ev["eventId"]}
            res = mod.census([ev], {ev["eventId"]: joined_only})
            counts = res["counts"]
            self.assertEqual(counts["arrived"], 1)
            self.assertEqual(counts["present"], 1)
            self.assertEqual(counts["joined"], 1)
            self.assertEqual(counts["consumed"], 0)
            self.assertEqual(counts["unreconciled"], 1)
            expected = core.REASON_NOT_CONSUMED \
                if mod.ROLE == "decision_maker" else core.REASON_PRINT_ONLY
            self.assertEqual(res["reasons"].get(expected), 1)
            self.assertIsNotNone(res["alarm"])
            self.assertFalse(res["consumed_above_zero"])
            no_verdict = mod.census([ev], {})
            self.assertEqual(no_verdict["counts"]["joined"], 0)
            self.assertEqual(no_verdict["counts"]["consumed"], 0)
            self.assertEqual(
                no_verdict["reasons"].get(core.REASON_PRINT_ONLY), 1)

        def test_mismatched_provenance_is_not_consumed(self):
            row = fx.present_row()
            ev = fx.with_row(row, FAMILY)
            verdict = fx.consumed_verdict(mod, ev, FAMILY, row)
            if mod.ROLE == "decision_maker":
                verdict["decision_source_contributions"][0]["source"] = \
                    "a different source"
                expected = core.REASON_PROVENANCE
            else:
                verdict["restored_endpoint_context"][FAMILY]["source"] = \
                    "a different source"
                expected = core.REASON_PRINT_ONLY
            res = mod.census([ev], {ev["eventId"]: verdict})
            self.assertEqual(res["counts"]["consumed"], 0)
            self.assertEqual(res["reasons"].get(expected), 1)
            self.assertIsNotNone(res["alarm"])

        def test_lawful_unavailable_reconciles_zero(self):
            code = sorted(mod.LAWFUL_UNAVAILABLE)[0]
            ev = fx.absent_event(FAMILY)
            res = mod.census(
                [ev], {}, unavailable_by_event={ev["eventId"]: code})
            counts = res["counts"]
            self.assertEqual(counts["consumed"], 0)
            self.assertEqual(counts["lawful_unavailable"], 1)
            self.assertEqual(counts["unreconciled"], 0)
            self.assertTrue(res["all_lawfully_unavailable"])
            self.assertIsNone(res["alarm"])
            self.assertEqual(res["unavailable_reasons"][code], 1)
            self.assertEqual(
                res["fixtures"][ev["eventId"]]["unavailable"], code)
            self.assertIn("lawfully unavailable 1",
                          mod.census_line(res))

        def test_unknown_unavailable_code_is_refused(self):
            ev = fx.absent_event(FAMILY)
            res = mod.census(
                [ev], {},
                unavailable_by_event={ev["eventId"]: "made_up_code"})
            counts = res["counts"]
            self.assertEqual(counts["lawful_unavailable"], 0)
            self.assertEqual(counts["unreconciled"], 1)
            self.assertEqual(
                res["reasons"].get(core.REASON_UNAVAILABLE_NOT_LISTED), 1)
            self.assertIsNotNone(res["alarm"])

        def test_simulated_fixture_is_refused(self):
            ev = fx.with_row(fx.present_row(), FAMILY)
            ev["league"] = "Simulated SRL Test Cup"
            res = mod.census([ev], {})
            self.assertEqual(res["eligible"], 0)
            self.assertEqual(res["refused_simulated"], 1)
            self.assertEqual(res["reasons"].get(core.REASON_SIMULATED), 1)
            self.assertIsNotNone(res["alarm"])

        def test_duplicate_and_hostile_shapes_fail_closed(self):
            row = fx.present_row()
            ev = fx.with_row(row, FAMILY)
            duplicate = fx.with_row(row, FAMILY)
            verdict = fx.consumed_verdict(mod, ev, FAMILY, row)
            res = mod.census(
                [ev, duplicate], {ev["eventId"]: verdict})
            self.assertEqual(res["eligible"], 1)
            self.assertEqual(res["counts"]["consumed"], 1)
            self.assertEqual(res["reasons"].get(core.REASON_DUPLICATE), 1)

            bad_events = mod.census("not a list", [])
            self.assertEqual(bad_events["eligible"], 0)
            self.assertEqual(
                bad_events["reasons"].get(core.REASON_EVENTS_CONTAINER), 1)
            self.assertIsNotNone(bad_events["alarm"])

            bad_verdicts = mod.census([ev], [])
            self.assertEqual(bad_verdicts["counts"]["consumed"], 0)
            self.assertEqual(
                bad_verdicts["reasons"].get(core.REASON_VERDICTS_CONTAINER),
                1)

            no_identity = mod.census([{"eventId": object()}], {})
            self.assertEqual(
                no_identity["reasons"].get(core.REASON_NO_IDENTITY), 1)

        def test_ablation_difference_marks_affected(self):
            row = fx.present_row()
            ev = fx.with_row(row, FAMILY)
            verdict = fx.consumed_verdict(mod, ev, FAMILY, row)
            ablation = {"eventId": ev["eventId"], "market": "1X2",
                        "outcome": "Away", "probability": 0.44}
            res = mod.census(
                [ev], {ev["eventId"]: verdict},
                {ev["eventId"]: ablation})
            self.assertEqual(res["counts"]["consumed"], 1)
            self.assertEqual(res["counts"]["affected"], 1)
            self.assertTrue(res["fixtures"][ev["eventId"]]["affected"])

        def test_census_line_prints_board_counters(self):
            row = fx.present_row()
            ev = fx.with_row(row, FAMILY)
            verdict = fx.consumed_verdict(mod, ev, FAMILY, row)
            line = mod.census_line(
                mod.census([ev], {ev["eventId"]: verdict}))
            self.assertIn(FAMILY, line)
            self.assertIn("offered 1", line)
            self.assertIn("present (not considered) 1", line)
            self.assertIn("selected (affected)", line)
            self.assertIn("booked 0", line)
            self.assertIn("effect:", line)

    return CensusContract
