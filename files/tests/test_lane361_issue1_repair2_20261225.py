"""Lane 361: Issue 1 repair round 2, lane 355 findings.

Halt held. Nothing here books, sends or generates a shippable
board. Print population is not booking permission: held native
categories populate every category they can, booked_surface
stays false without per-family journal and reload proof, and
mapped non-story entries never book from mapped confidence.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import oracle_native_slips as native
import release_gate_composition as comp
import run_manifest
import slip_builder
import withheld_page


def verdict(i, **kw):
    v = {"verdict": "SELECTION", "arbiter_final": True,
         "eventId": "sr:match:%d" % i, "home": "H%d" % i,
         "away": "A%d" % i, "league": "Ligue 2", "level": "Senior",
         "family": "totals", "market_family": "totals",
         "market_id": "11", "odds": 1.50,
         "confidence_calibrated": 72.0,
         "kickoff_wat": "2026-12-25 %02d:%02d" % (13 + i // 4, (i % 4) * 15),
         "thin_data": False, "lower_bound_ev": 0.0, "played_min": 10, "data_tier": 1,
         "story_strength": 0.7,
         "bookAs": {"market_name": "Total Goals",
                    "specifier": "total=1.5",
                    "selection_desc": "Over 1.5"}}
    v.update(kw)
    return v


def by_kind(entries):
    return {e["category"]: e for e in entries}


class PrintPopulationTest(unittest.TestCase):
    def test_held_populates_every_native_category_unbooked(self):
        vs = [verdict(i) for i in range(1, 31)]
        vs.append(verdict(31, level="Youth"))
        held = native.build_held_artefact(vs, generation_id="gen-1")
        by = by_kind(held["categories"])
        self.assertEqual(len(by["STATS_BEST"]["legs"]), 30)
        self.assertEqual(len(by["STATS_BEST_TOP5"]["legs"]), 5)
        self.assertEqual(len(by["STATS_BEST_TOP10"]["legs"]), 10)
        self.assertEqual(len(by["STATS_TOP20"]["legs"]), 20)
        self.assertTrue(by["STATS_ODDS100"]["legs"])
        self.assertEqual(by["STATS_ODDS100"]["target_odds"], 100)
        self.assertEqual(by["STATS_ODDS100"]["achieved_odds"],
                         by["STATS_ODDS100"]["combined_odds"])
        self.assertGreaterEqual(by["STATS_ODDS100"]["achieved_odds"],
                                100)
        self.assertIn("Achieved odds", by["STATS_ODDS100"]
                      ["target_odds_explanation"])
        self.assertTrue(by["STATS_ODDS1000"]["legs"])
        self.assertGreaterEqual(
            by["STATS_ODDS1000"]["achieved_odds"], 1000)
        self.assertNotEqual(
            {l["eventId"] for l in by["STATS_ODDS100"]["legs"]},
            {l["eventId"] for l in by["STATS_ODDS1000"]["legs"]})
        self.assertTrue(by["MORNING_KO"]["legs"])
        self.assertTrue(by["EVENING_KO"]["legs"])
        self.assertEqual(len(by["NONSENIOR"]["legs"]), 1)
        self.assertEqual(len(by["STATS_GOALS"]["legs"]), 30)
        for entry in held["categories"]:
            self.assertFalse(entry["booked_surface"], entry)
            self.assertTrue(entry["print_population"], entry)
            self.assertIn("not a booking ruling",
                          entry["print_population_reason"])
        for entry in held["categories"]:
            if entry["category"].startswith("LADDER_"):
                self.assertEqual(entry["legs"], [])
                self.assertIn("analysed-leg population not supplied",
                              entry["empty_reason"])
        self.assertEqual(held["finals_mapped"], 31)
        self.assertEqual(held["finals_covered"], 31)
        self.assertEqual(held["uncovered_finals"], [])
        self.assertTrue(held["coverage_reconciles"])

    def test_thin_pool_identical_rungs_suppressed_named(self):
        vs = [verdict(i) for i in range(1, 9)]
        vs.append(verdict(9, level="Youth"))
        held = native.build_held_artefact(vs, generation_id="gen-1")
        by = by_kind(held["categories"])
        self.assertEqual(len(by["STATS_BEST"]["legs"]), 8)
        self.assertEqual(len(by["STATS_BEST_TOP5"]["legs"]), 5)
        for kind in ("STATS_BEST_TOP10", "STATS_TOP20"):
            # Alias rows keep legs for print and share one code.
            self.assertEqual(len(by[kind]["legs"]), 8, kind)
            self.assertEqual(by[kind]["primary_state"], "alias", kind)
            self.assertIn("identical leg set",
                          by[kind]["empty_reason"], kind)
        self.assertEqual(len(by["NONSENIOR"]["legs"]), 1)
        self.assertTrue(by["MORNING_KO"]["legs"])
        self.assertTrue(by["EVENING_KO"]["legs"])
        # The imported target builder itself refuses a second
        # name for the Top 20 leg set on a thin pool. The entry
        # still carries target and achieved fields, achieved
        # none, with the imported reason printed.
        self.assertEqual(len(by["STATS_ODDS100"]["legs"]), 8)
        self.assertEqual(by["STATS_ODDS100"]["alias_of"],
                         "STATS_BEST")
        self.assertEqual(by["STATS_ODDS100"]["target_odds"], 100)
        self.assertIsNotNone(by["STATS_ODDS100"]["achieved_odds"])
        self.assertFalse(any(e["booked_surface"]
                             for e in held["categories"]))

    def test_no_ruling_still_prints_but_never_books(self):
        chosen, _ = native.chosen_from_arbiter_finals(
            [verdict(i) for i in range(1, 4)])
        entries = native.build_native_categories(chosen)
        by = by_kind(entries)
        self.assertEqual(len(by["STATS_BEST"]["legs"]), 3)
        self.assertFalse(any(e["booked_surface"] for e in entries))


class HardBanTest(unittest.TestCase):
    def test_simulated_fixtures_excluded_named(self):
        for kw in ({"league": "Simulated Reality League"},
                   {"home": "Alpha Srl"},
                   {"away": "Beta Srl"}):
            chosen, excluded = native.chosen_from_arbiter_finals(
                [verdict(1, **kw)])
            self.assertEqual(chosen, [], kw)
            self.assertIn("simulated", excluded[0]["reason"])

    def test_banned_direction_punctuation_variants(self):
        forms = [
            ("Both Teams To Score", "No (NG)", ""),
            ("Both Teams To Score", "No.", ""),
            ("GG/NG", "NG - No", ""),
            ("Both Teams Score", "No", ""),
            ("Correct Score", "0 : 0", ""),
            ("Win Either Half", "No - Home", ""),
            ("Both Halves Under 1.5", "Yes - both halves", ""),
            ("Both Halves Under X.5", "Yes", "total=1.5"),
        ]
        for market, outcome, spec in forms:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    native.banned_direction(market, outcome, spec))

    def test_lawful_exception_and_yes_forms_stay_lawful(self):
        forms = [
            ("Both Halves Under 1.5", "No", ""),
            ("Both Halves Under 1.5", "No - both halves", ""),
            ("Both Halves Under X.5", "No", "total=1.5"),
            ("Both Teams To Score", "Yes (GG)", ""),
            ("GG/NG", "GG - Yes", ""),
            ("Correct Score", "1 : 0", ""),
            ("Win Either Half", "Yes - Home", ""),
            ("Draw No Bet", "Home", ""),
        ]
        for market, outcome, spec in forms:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(
                    native.banned_direction(market, outcome, spec))


class OverrideProvenanceTest(unittest.TestCase):
    def entries(self, **kw):
        chosen, _ = native.chosen_from_arbiter_finals(
            [verdict(1), verdict(2, level="Youth")])
        return by_kind(native.build_native_categories(chosen, **kw))

    def test_live_without_source_or_proof_never_books(self):
        by = self.entries(ruling={"live_stories": ["GOALS"]})
        self.assertFalse(any(e["booked_surface"]
                             for e in by.values()))
        by = self.entries(live_stories=["GOALS"])
        self.assertFalse(any(e["booked_surface"]
                             for e in by.values()))
        by = self.entries(ruling={
            "live_stories": ["GOALS"], "source": "recorded ruling"})
        self.assertFalse(by["STATS_GOALS"]["booked_surface"])
        self.assertIn("journal", by["STATS_GOALS"]
                      ["booking_proof_reason"])

    def test_true_proof_refuses_story_nonstory_and_nonsenior_never(self):
        by = self.entries(ruling={
            "live_stories": ["GOALS"], "source": "recorded ruling",
            "nonsenior_booked": True,
            "family_proof": {"GOALS": {"journal": True,
                                       "reload": True}}})
        # Shape-authority disable: true proof grants nothing.
        self.assertFalse(by["STATS_GOALS"]["booked_surface"])
        self.assertFalse(by["STATS_GOALS"]["booking_eligible"])
        self.assertIn("not been resolved",
                      by["STATS_GOALS"]["booking_proof_reason"])
        self.assertFalse(by["STATS_BEST"]["booked_surface"])
        self.assertIn("mapped", by["STATS_BEST"]
                      ["booking_proof_reason"])
        self.assertFalse(by["NONSENIOR"]["booked_surface"])
        # Test-change-reason: Peter, 1 Jan 2027, supersedes A5.
        self.assertNotIn("print_only_reason", by["NONSENIOR"])


class ManifestMalformedTest(unittest.TestCase):
    def test_banana_totals_named_refusal_everywhere(self):
        with tempfile.TemporaryDirectory() as run:
            slips = {"generation_id": "gen-1", "slips": [
                {"category": "three_odds", "name": "3 odds",
                 "legs": [{"eventId": "sr:match:1", "odds": 1.5,
                           "market": "Draw No Bet",
                           "specifier": "", "outcome": "Home"}],
                 "combined_odds": 1.5}]}
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(slips, f)
            manifest = run_manifest.build_manifest(
                run, [], slips, None)
            manifest["totals"]["combined_odds_by_slip"]["3 odds"] = \
                "banana"
            problems = run_manifest.check_manifest_against_run(
                manifest, run)
            self.assertTrue(any("malformed" in p and "banana" in p
                                for p in problems), problems)
            failures = []
            comp._check_manifest(run, manifest, failures)
            self.assertTrue(any("malformed" in f for f in failures),
                            failures)
            with open(os.path.join(run, "manifest.json"), "w") as f:
                json.dump(manifest, f)
            delivery = withheld_page.manifest_failures(run)
            self.assertTrue(delivery)
            self.assertIn("malformed", delivery[0]["evidence"])


class CoverageArithmeticTest(unittest.TestCase):
    def test_duplicate_event_finals_reconcile_by_identity(self):
        held = native.build_held_artefact(
            [verdict(1), verdict(1)], generation_id="gen-1")
        self.assertEqual(held["finals_mapped"], 1)
        self.assertEqual(held["finals_covered"], 1)
        self.assertEqual(held["uncovered_finals"], [])
        self.assertEqual(held["duplicate_final_identities"], 1)
        self.assertTrue(held["coverage_reconciles"])

    def test_price_only_row_now_counts_coverage(self):
        # Test-change-reason: Peter, 1 Jan 2027, price-only row
        # books, so finals it carries are covered, not benchmark
        # only uncovered. Pool exclusion reasons still recorded
        # in the artefact population records.
        held = native.build_held_artefact(
            [verdict(1, played_min=4), verdict(2, odds=1.22)],
            generation_id="gen-1")
        self.assertEqual(held["finals_mapped"], 2)
        self.assertEqual(held["finals_covered"], 2)
        self.assertEqual(len(held["uncovered_finals"]), 0)
        self.assertEqual(held["benchmark_only_finals"], 0)
        self.assertTrue(held["coverage_reconciles"])


class LowShapeTest(unittest.TestCase):
    def test_level_case_and_fractional_played(self):
        for level in ("senior", "SENIOR", " Senior "):
            chosen, _ = native.chosen_from_arbiter_finals(
                [verdict(1, level=level)])
            self.assertTrue(chosen[0]["senior"], level)
        chosen, _ = native.chosen_from_arbiter_finals(
            [verdict(1, played_min=5.9)])
        self.assertIsNone(chosen[0]["played_min"])

    def rated(self, **kw):
        r = {"over25_odds": None, "market_band": "C",
             "xg_band": "strong", "league_status": "ok",
             "shape_pass": True, "ft_over15_odds": 1.40,
             "league": "Ligue 2", "tier1_labels": [],
             "tier1_penalty_pts": 0.0}
        r.update(kw)
        return r

    def gates(self, r):
        return slip_builder._tier1_gates(
            r, {}, False, False, None, None)

    def test_a2_priced_after_unpriced_clears_label_penalty(self):
        r = self.rated()
        self.assertTrue(self.gates(r)[0])
        self.assertTrue(r["band_unknown"])
        self.assertEqual(r["tier1_penalty_pts"], 25.0)
        r["over25_odds"] = 1.80
        r["market_band"] = "C"
        self.assertTrue(self.gates(r)[0])
        self.assertFalse(r["band_unknown"])
        self.assertEqual(r["market_band_label"], "C")
        self.assertNotIn("over25_unpriced_band_unknown",
                         r["tier1_labels"])
        self.assertEqual(r["tier1_penalty_pts"], 0.0)

    def test_league_label_readds_after_rebuild_penalty_once(self):
        r = self.rated(over25_odds=1.80,
                       league_status="excluded_below_floor")
        self.assertTrue(self.gates(r)[0])
        self.assertIn("league_below_floor", r["tier1_labels"])
        r["tier1_labels"] = []
        self.assertTrue(self.gates(r)[0])
        self.assertIn("league_below_floor", r["tier1_labels"])
        self.assertEqual(r["tier1_penalty_pts"], 25.0)


if __name__ == "__main__":
    unittest.main()
