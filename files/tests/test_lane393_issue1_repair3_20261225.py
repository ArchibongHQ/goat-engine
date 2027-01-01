"""Lane 393: Issue 1 repair round 3, lane 378 findings.

Halt held. Nothing here books, sends or generates a shippable
board. Hard bans judge separator variants, proof strings must
be structured evidence pointers (a forged well-shaped pointer
remains a shape limit for coordinator verification), malformed
manifest containers refuse by name even when falsy, combined
odds must be finite, and pool exclusion attribution follows
event plus booking identity, never the fixture label alone.
"""
import json
import math
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import market_register
import oracle_native_slips as native
import run_manifest


def verdict(i, **kw):
    v = {"verdict": "SELECTION", "arbiter_final": True,
         "eventId": "sr:match:%d" % i, "home": "H%d" % i,
         "away": "A%d" % i, "league": "Ligue 2", "level": "Senior",
         "family": "totals", "market_family": "totals",
         "market_id": "11", "odds": 1.50,
         "confidence_calibrated": 72.0,
         "kickoff_wat": "2026-12-25 %02d:%02d" % (13 + i // 4,
                                                   (i % 4) * 15),
         "thin_data": False, "played_min": 10, "data_tier": 1,
         "story_strength": 0.7,
         "bookAs": {"market_name": "Total Goals",
                    "specifier": "total=1.5",
                    "selection_desc": "Over 1.5"}}
    v.update(kw)
    return v


def by_kind(entries):
    return {e["category"]: e for e in entries}


class HardBanVariantTest(unittest.TestCase):
    def test_simulated_separator_variants_excluded(self):
        variants = [
            {"league": "SRL League"},
            {"competition": "SRL Cup"},
            {"home": "Alpha (Srl)"},
            {"home": "Alpha S.R.L."},
            {"away": "Beta [SRL]"},
            {"league": "S.R.L. Premier"},
        ]
        for kw in variants:
            with self.subTest(kw=kw):
                v = verdict(1, **kw)
                self.assertTrue(
                    market_register.is_simulated_fixture(v))
                chosen, excluded = \
                    native.chosen_from_arbiter_finals([v])
                self.assertEqual(chosen, [])
                self.assertIn("srl_simulated",
                              excluded[0]["reason"])

    def test_lawful_names_not_simulated(self):
        for kw in ({"league": "Ligue 2"}, {"home": "Alpha"},
                   {"home": "Srlovci"}, {"league": "Super League"}):
            with self.subTest(kw=kw):
                self.assertFalse(market_register
                                 .is_simulated_fixture(verdict(1, **kw)))

    def test_banned_direction_separator_variants(self):
        banned = [
            ("Both Teams To Score", "N/G", ""),
            ("BTTS", "N / G", ""),
            ("Under 2.5 Goals", "Yes", ""),
            ("Under 2.5 Goals", "Yes - under", ""),
            ("Both Halves Under 1.5", "Yes", ""),
        ]
        for market, outcome, spec in banned:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    native.banned_direction(market, outcome, spec))
                self.assertTrue(market_register.is_under_direction(
                    market, outcome))

    def test_lawful_direction_controls(self):
        lawful = [
            ("Both Halves Under 1.5", "No", ""),
            ("Both Halves Under X.5", "No", "total=1.5"),
            ("Draw No Bet", "Home", ""),
            ("Total Goals", "Over 2.5", "total=2.5"),
            ("Over/Under 2.5 Goals", "Over 2.5", ""),
            ("Both Teams To Score", "G/G", ""),
            ("Under 2.5 Goals", "No", ""),
        ]
        for market, outcome, spec in lawful:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(
                    native.banned_direction(market, outcome, spec))
                self.assertFalse(market_register.is_under_direction(
                    market, outcome))


class ProofPointerTest(unittest.TestCase):
    def entries(self, ruling):
        chosen, _ = native.chosen_from_arbiter_finals(
            [verdict(1), verdict(2)])
        return by_kind(native.build_native_categories(
            chosen, ruling=ruling))

    def ruling(self, journal, reload_, source="recorded ruling"):
        return {"live_stories": ["GOALS"], "source": source,
                "family_proof": {"GOALS": {"journal": journal,
                                           "reload": reload_}}}

    def test_placeholder_and_negation_proof_never_books(self):
        cases = [
            self.ruling("no", "not done", source="x"),
            self.ruling("TBD", "none"),
            self.ruling("pending", "unknown"),
            self.ruling("done", "yes"),
            self.ruling("journal proof", "reload proof"),
            self.ruling("journal:TBD", "reload:none"),
            self.ruling(True, "not done"),
            self.ruling("journal:abc123", "reload:def456",
                        source="x"),
            self.ruling("journal:abc123", "reload:def456",
                        source="TBD"),
        ]
        for ruling in cases:
            with self.subTest(ruling=ruling):
                by = self.entries(ruling)
                self.assertFalse(
                    by["STATS_GOALS"]["booked_surface"])

    def test_structured_pointer_and_true_refuse(self):
        for journal, reload_ in (
                (True, True),
                ("journal:2026-12-25/STATS_GOALS",
                 "reload:2026-12-25/STATS_GOALS"),
                ("runs/2026-12-25/journal.json#STATS_GOALS",
                 {"path": "runs/2026-12-25/reload.json",
                  "sha256": "a" * 64})):
            with self.subTest(journal=journal):
                by = self.entries(self.ruling(journal, reload_))
                # True, pointer, path plus digest and
                # digest-only shapes all refuse booking.
                self.assertFalse(
                    by["STATS_GOALS"]["booked_surface"])
                self.assertFalse(
                    by["STATS_GOALS"]["booking_eligible"])
                self.assertFalse(by["STATS_BEST"]["booked_surface"])


class ManifestMalformedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = self.tmp.name
        slips = {"generation_id": "gen-1", "slips": [
            {"category": "three_odds", "name": "3 odds",
             "legs": [{"eventId": "sr:match:1", "odds": 1.5,
                       "market": "Draw No Bet", "specifier": "",
                       "outcome": "Home"}],
             "combined_odds": 1.5}]}
        with open(os.path.join(self.run, "slips.json"), "w") as f:
            json.dump(slips, f)
        self.manifest = run_manifest.build_manifest(
            self.run, [], slips, None)

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self, mutate):
        manifest = json.loads(json.dumps(self.manifest))
        mutate(manifest)
        return run_manifest.check_manifest_against_run(
            manifest, self.run)

    def test_present_falsy_non_object_refuses_malformed(self):
        cases = [
            ("codes", lambda m: m.update(codes=[])),
            ("codes", lambda m: m.update(codes=0)),
            ("codes", lambda m: m.update(codes=None)),
            ("totals", lambda m: m.update(totals=[])),
            ("totals", lambda m: m.update(totals=0)),
            ("combined_odds_by_slip",
             lambda m: m["totals"].update(
                 combined_odds_by_slip=[])),
            ("combined_odds_by_slip",
             lambda m: m["totals"].update(
                 combined_odds_by_slip=0)),
        ]
        for field, mutate in cases:
            with self.subTest(field=field):
                problems = self.problems(mutate)
                self.assertTrue(
                    any("malformed" in p and field in p
                        for p in problems), problems)

    def test_non_finite_combined_odds_refuses_malformed(self):
        for bad in (math.nan, math.inf, -math.inf):
            with self.subTest(bad=bad):
                manifest = json.loads(json.dumps(self.manifest))
                manifest["totals"]["combined_odds_by_slip"][
                    "3 odds"] = bad
                problems = run_manifest.check_manifest_against_run(
                    manifest, self.run)
                self.assertTrue(
                    any("malformed" in p and "finite" in p
                        for p in problems), problems)

    def test_valid_manifest_still_clean(self):
        problems = run_manifest.check_manifest_against_run(
            json.loads(json.dumps(self.manifest)), self.run)
        self.assertEqual(problems, [])


class PoolExclusionIdentityTest(unittest.TestCase):
    def test_same_label_events_attributed_by_identity(self):
        # Same fixture label, two events: played four is pool
        # excluded from Stats Best, the normal final is covered.
        # Test-change-reason: Peter, 1 Jan 2027, TOP39_PRICE_ONLY
        # books, so the thin final is covered by that row and is
        # no longer uncovered; identity attribution is asserted
        # on the pool exclusion record itself.
        thin = verdict(1, home="Same", away="Label", played_min=4)
        normal = verdict(2, home="Same", away="Label")
        held = native.build_held_artefact(
            [thin, normal], generation_id="gen-1")
        self.assertEqual(held["finals_pool_excluded"], 1)
        self.assertTrue(held["coverage_reconciles"])
        self.assertEqual(held["uncovered_finals"], [])
        top39 = [e for e in held["categories"]
                 if e["category"] == "TOP39_PRICE_ONLY"][0]
        self.assertEqual(
            {leg["eventId"] for leg in top39["legs"]},
            {"sr:match:1", "sr:match:2"})
        stats_best = [e for e in held["categories"]
                      if e["category"] == "STATS_BEST"][0]
        identities = stats_best["pool_exclusion_identities"]
        self.assertEqual(len(identities), 1)
        self.assertEqual(identities[0]["eventId"], "sr:match:1")
        self.assertIn("played_min 4", identities[0]["reason"])

    def test_same_label_different_reasons_not_swapped(self):
        played = verdict(1, home="Same", away="Label",
                         played_min=4)
        priced = verdict(2, home="Same", away="Label", odds=1.22)
        held = native.build_held_artefact(
            [played, priced], generation_id="gen-1")
        self.assertEqual(held["finals_pool_excluded"], 2)
        # Test-change-reason: Peter, 1 Jan 2027, TOP39_PRICE_ONLY
        # books and covers both finals, so neither is uncovered;
        # the two exclusion reasons stay attributed by identity
        # on the Stats Best pool exclusion records.
        self.assertEqual(held["uncovered_finals"], [])
        stats_best = [e for e in held["categories"]
                      if e["category"] == "STATS_BEST"][0]
        by_event = {u["eventId"]: u["reason"] for u in
                    stats_best["pool_exclusion_identities"]}
        self.assertIn("played_min 4", by_event["sr:match:1"])
        self.assertNotIn("odds 1.22", by_event["sr:match:1"])
        self.assertIn("odds 1.22", by_event["sr:match:2"])
        self.assertNotIn("played_min", by_event["sr:match:2"])
        self.assertTrue(held["coverage_reconciles"])


if __name__ == "__main__":
    unittest.main()
