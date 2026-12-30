"""Three Odds and Enhanced population proof, 29 Dec 2026.

Failing-first coverage for the empty-population defects:
- the optimizer must search the exact ranked search_pool 24
  prefix, never the whole admitted clean pool beyond it;
  Test-change-reason: Peter Option A directive confirmed
  30 Dec 2026, search pool 24, booked minimum 3;
- a second priced option for one fixture stays searchable but may
  never be combined with itself;
- an in-band combination above the joint floor must beat a
  higher joint_c_hat combination below the floor;
- a lawful band-unreachable empty is named and the census proof
  accepts it, while a thin pool is never padded;
- feasibility mirrors the optimizer for both bands, with no 2.10
  cap, per-fixture alternatives, joint floor, and fifth-leg gate;
- Enhanced A-D pivot fields survive the optimizer unchanged;
- signed final identity is preserved and never split;
- the lawful pool sink records Three Odds and Enhanced parity;
- weak-day skips are named lawful reasons.

No network, no booking, no codes.
"""
import copy
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import empty_majority_gate as gate  # noqa: E402
import funnel_census as fc  # noqa: E402
import slip_builder as sb  # noqa: E402
import three_odds_enhanced as enhanced  # noqa: E402
import three_odds_optimizer as opt  # noqa: E402


CFG = json.load(open(os.path.join(FILES, "slips_config.json")))
CATS = {c["name"]: c for c in CFG["categories"]}
BAND_CATEGORIES = ("three_odds", "three_odds_enhanced")


def leg(eid, odds, c_hat, p_model=None, **extra):
    row = {
        "eventId": eid,
        "ft_over15_odds": odds,
        "c_hat": c_hat,
        "p_model_pct": c_hat if p_model is None else p_model,
        "p_market_pct": round(100.0 / odds - 3.0, 1),
        "league": "Test League",
        "kickoff_wat": "20:00",
    }
    # rule-map: D27 effect=eligibility lines=10
    if "thin_data" in extra: row["thin_data"] = extra["thin_data"]
    if "slip_eligible" in extra: row["slip_eligible"] = extra["slip_eligible"]
    if "p_market_pct" in extra: row["p_market_pct"] = extra["p_market_pct"]
    if "market" in extra: row["market"] = extra["market"]
    if "specifier" in extra: row["specifier"] = extra["specifier"]
    if "outcome" in extra: row["outcome"] = extra["outcome"]
    if "arbiter_final" in extra: row["arbiter_final"] = extra["arbiter_final"]
    if "arbiter" in extra: row["arbiter"] = extra["arbiter"]
    unknown = set(extra) - {"thin_data", "slip_eligible", "p_market_pct", "market", "specifier", "outcome", "arbiter_final", "arbiter"}
    if unknown: raise TypeError("unknown leg fields: %s" % sorted(unknown))
    return row


def raw_leg(eid, odds, confidence=80.0, p_model=80.0):
    return {
        "eventId": eid,
        "odds": odds,
        "confidence": confidence,
        "p_model_pct": p_model,
    }


def band_config(category):
    return {"categories": [copy.deepcopy(CATS[category])]}


class PopulationSearchTests(unittest.TestCase):
    def test_exact_search_pool_prefix_not_whole_pool_for_both(self):
        # Test-change-reason: Option A search pool 24 prefix.
        # Top 24 ranked legs cannot reach band; lawful legs
        # outside prefix must not be searched or booked.
        pool = [leg("short%d" % i, 1.20, 95.0) for i in range(24)]
        pool += [leg("long%d" % i, 1.50, 72.0) for i in range(3)]
        for name in BAND_CATEGORIES:
            build = CATS[name]["build"]
            self.assertEqual(build["optimizer"]["search_pool"], 24, name)
            # rule-map: D31 effect=floor
            self.assertEqual(build["optimizer"].get("booked_min_legs", opt.DEFAULTS["booked_min_legs"]), 3, name)
            result = opt.optimize(pool, build)
            self.assertFalse(result["book"], (name, result))
            self.assertEqual(result["legs"], [], name)
            self.assertFalse(
                {row["eventId"] for row in result["would_be"]} &
                {"long0", "long1", "long2"}, name)

    def test_duplicate_fixture_is_alternative_not_dropped(self):
        # X at 1.30 cannot reach the band with Y and Z; X at 1.60
        # can. The second priced option for X must stay searchable
        # as an alternative and still count as a duplicate fixture.
        pool = [leg("X", 1.30, 80.0), leg("X", 1.60, 70.0),
                leg("Y", 1.50, 80.0), leg("Z", 1.50, 80.0)]
        for name in BAND_CATEGORIES:
            result = opt.optimize(pool, CATS[name]["build"])
            self.assertTrue(result["book"], (name, result))
            ids = [row["eventId"] for row in result["legs"]]
            self.assertEqual(sorted(ids), ["X", "Y", "Z"], name)
            self.assertEqual(len(ids), len(set(ids)), name)
            chosen_x = [row for row in result["legs"]
                        if row["eventId"] == "X"][0]
            self.assertEqual(chosen_x["ft_over15_odds"], 1.60, name)
            self.assertAlmostEqual(result["product"], 3.60, places=6,
                                   msg=name)
            self.assertEqual(
                # rule-map: D27 effect=reject
                result["rejected"].get("duplicate_fixture"), 1, name)

    def test_joint_floor_qualifying_combo_beats_higher_c_hat_weak(self):
        # AAA is in band with the highest joint_c_hat (0.729) but
        # its p_model joint is 0.064, below the 0.25 floor. BBB is
        # also in band with a lower joint_c_hat (0.343) and a
        # p_model joint of 0.4219, so it must book instead of the
        # whole day being skipped.
        # Test-change-reason: D31 full pool search also sees mixed
        # A/B combos, so A p_model 40 keeps every combo with an A
        # leg below the 0.25 joint floor (0.40 x 0.75 x 0.75).
        pool = [leg("A%d" % i, 1.45, 90.0, p_model=40.0)
                for i in range(3)]
        # Booked minimum is 3; B is a lawful three-leg combo.
        pool += [leg("B%d" % i, 1.45, 70.0, p_model=75.0)
                 for i in range(3)]
        for name in BAND_CATEGORIES:
            result = opt.optimize(pool, CATS[name]["build"])
            self.assertTrue(result["book"], (name, result))
            self.assertEqual(
                {row["eventId"] for row in result["legs"]},
                {"B0", "B1", "B2"}, name)
            self.assertAlmostEqual(result["product"], 1.45 ** 3,
                                   places=6, msg=name)
            self.assertAlmostEqual(result["joint"], 0.75 ** 3,
                                   places=4, msg=name)
            self.assertAlmostEqual(result["joint_c_hat"], 0.70 ** 3,
                                   places=4, msg=name)

    def test_unreachable_empty_named_and_thin_never_padded(self):
        pool = [leg("a", 1.20, 80.0), leg("b", 1.35, 80.0),
                leg("c", 1.40, 80.0)]
        raw = [raw_leg(row["eventId"], row["ft_over15_odds"], 80.0, 80.0)
               for row in pool]
        for name in BAND_CATEGORIES:
            result = opt.optimize(pool, CATS[name]["build"])
            self.assertFalse(result["book"], name)
            self.assertEqual(result["legs"], [], name)
            self.assertTrue(any("band unreachable" in f and
                                "never padded" in f
                                for f in result["failed_tests"]),
                            (name, result["failed_tests"]))
            # rule-map: D31 effect=floor lines=2
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertFalse(feasible, (name, proof))
            self.assertIn("no combination inside the three to below "
                          "four band", proof, name)
            self.assertIn("3 lawful leg(s)", proof, name)

        thin_pool = [leg("clean1", 1.45, 72.0),
                     leg("clean2", 1.45, 72.0),
                     leg("thin", 1.50, 99.0, thin_data=True),
                     # rule-map: D27 effect=eligibility
                     leg("gate", 1.60, 99.0, slip_eligible=False)]
        for name in BAND_CATEGORIES:
            result = opt.optimize(thin_pool, CATS[name]["build"])
            self.assertFalse(result["book"], name)
            self.assertEqual(result["legs"], [], name)
            # rule-map: D27 effect=reject
            self.assertEqual(result["rejected"].get("thin_data"), 1, name)
            # rule-map: D27 effect=reject
            self.assertEqual(result["rejected"].get("gate_blocked"), 1, name)
            self.assertNotIn(
                "thin", {row["eventId"] for row in result["would_be"]},
                name)

    def test_unreachable_proof_census_accepts_both_categories(self):
        odds = [1.20, 1.35, 1.40]
        admitted = [{"eventId": "e%d" % i, "ft_over15_odds": price}
                    for i, price in enumerate(odds)]
        # rule-map: D31 effect=floor lines=5
        proof = sb._tier1_pool_proof(
            admitted, {}, {},
            {"product_floor": 3.0, "cap": 5,
             "optimizer": {"min_legs": 2}},
            qualified=3, parity_checked=True)
        # rule-map: D31 effect=ceiling
        self.assertEqual(proof["max_reachable_combined_odds"], 2.268)
        reason = ("3 qualified leg(s) but 0 shipped: no slip: book "
                  "test failed: band unreachable: no clean 2 to 5 "
                  "leg combination reaches 3.00 inside [3.00, 4.00); "
                  "skip day, no code, never padded")
        for name in BAND_CATEGORIES:
            slip = {"category": name, "qualified": 3,
                    "tier1_pool_proof": copy.deepcopy(proof),
                    "empty_reason": reason}
            warning = fc._lawful_band_unreachable(slip, name, reason)
            self.assertIsNotNone(warning, name)
            self.assertIn("3 qualified", warning, name)
            self.assertIn("3 admitted", warning, name)
            # rule-map: D27 effect=exclusion
            self.assertIn("0 excluded", warning, name)
            self.assertIn("2.268", warning, name)

    def test_weak_day_skip_is_a_named_lawful_census_reason(self):
        # Exact phrase only: a loose "weak day" substring would let
        # any reason mentioning a weak day pass as lawful.
        self.assertIn("weak day skipped:", fc.LAWFUL_EMPTY_MARKERS)
        self.assertNotIn("weak day", fc.LAWFUL_EMPTY_MARKERS)
        self.assertFalse(any(
            marker in "weak daylight failure, pool wiring broken"
            for marker in fc.LAWFUL_EMPTY_MARKERS))


class FeasibilityMirrorTests(unittest.TestCase):
    def test_no_2_10_cap_for_both_categories(self):
        # Test-change-reason: D31 booked minimum is 3 legs, so the
        # above-2.10 leg completes the band with two more legs.
        raw = [raw_leg("a", 2.30), raw_leg("b", 1.20),
               raw_leg("c", 1.20)]
        for name in BAND_CATEGORIES:
            # rule-map: D29 effect=cap
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertTrue(feasible, (name, proof))
            self.assertIn("3.3120", proof, name)

    def test_duplicate_alternative_needed_for_band(self):
        # X's max-odds option is 2.09 but its low chance fails the
        # joint floor; X's max-chance option is 1.20 and cannot
        # reach 3.00. The middle alternative 1.50 completes 3.375
        # with Y and Z and must stay visible to feasibility.
        raw = [raw_leg("X", 1.20, 90.0, 90.0),
               raw_leg("X", 1.50, 80.0, 80.0),
               raw_leg("X", 2.09, 20.0, 20.0),
               raw_leg("Y", 1.50, 80.0, 80.0),
               raw_leg("Z", 1.50, 80.0, 80.0)]
        for name in BAND_CATEGORIES:
            # rule-map: D27 effect=gate
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertTrue(feasible, (name, proof))
            self.assertIn("3.3750", proof, name)

    def test_same_fixture_options_never_combine_with_themselves(self):
        raw = [raw_leg("X", 1.90, 90.0, 90.0),
               raw_leg("X", 1.70, 90.0, 90.0)]
        for name in BAND_CATEGORIES:
            # rule-map: D27 effect=gate
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertFalse(feasible, (name, proof))

    def test_thin_weak_and_fifth_blocked_are_impossible_for_both(self):
        thin = [raw_leg("a", 1.20), raw_leg("b", 1.35),
                raw_leg("c", 1.40)]
        weak = [raw_leg("a", 1.45, 90.0, 50.0),
                raw_leg("b", 1.45, 90.0, 50.0),
                raw_leg("c", 1.45, 90.0, 50.0)]
        fifth = [raw_leg("a", 1.25, 80.0, 80.0),
                 raw_leg("b", 1.25, 80.0, 80.0),
                 raw_leg("c", 1.25, 80.0, 80.0),
                 raw_leg("d", 1.25, 80.0, 80.0),
                 raw_leg("e", 1.25, 80.0, 69.0)]
        for label, raw in (("thin", thin), ("weak", weak),
                           ("fifth", fifth)):
            for name in BAND_CATEGORIES:
                # rule-map: D31 effect=floor lines=2
                feasible, proof = gate._feasibility(
                    name, raw, band_config(name))
                self.assertFalse(feasible, (label, name, proof))


class EnhancedAndFinalIdentityTests(unittest.TestCase):
    def test_enhanced_ad_pivot_rules_and_fields_preserved(self):
        events = {"e1": {"odds": {"markets": [
            {"name": "GG/NG",
             "outcomes": {"Yes": 2.0, "No": 2.0}},
            {"name": "1st Half - Over/Under",
             "outcomes": {"Over 0.5": 1.4, "Under 0.5": 3.0}},
        ]}}}
        pool = [
            leg("e1", 1.45, 80.0, p_model=68.0, p_market_pct=70.0),
            leg("e2", 1.45, 80.0, p_model=85.0, p_market_pct=70.0),
            leg("e3", 1.45, 80.0, p_model=80.0, p_market_pct=75.0),
        ]
        enriched = enhanced.rank_shadow(
            enhanced.enrich_pool(pool, events, {}))
        by_id = {row["eventId"]: row for row in enriched}
        self.assertAlmostEqual(by_id["e1"]["blend"], 73.5, places=2)
        self.assertEqual(by_id["e1"]["boost"], 4.0)
        self.assertAlmostEqual(by_id["e1"]["shadow_score"], 77.5,
                               places=2)
        # rule-map: D31 effect=demotion
        self.assertFalse(by_id["e1"]["demoted"])
        # rule-map: D31 effect=demotion
        self.assertTrue(by_id["e2"]["demoted"])
        self.assertAlmostEqual(by_id["e2"]["shadow_score"], 63.5,
                               places=2)
        result = opt.optimize(enriched, CATS["three_odds_enhanced"]["build"])
        self.assertTrue(result["book"], result)
        selected = {row["eventId"]: row for row in result["legs"]}
        self.assertEqual(set(selected), {"e1", "e2", "e3"})
        for eid in selected:
            # rule-map: D31 effect=rank lines=4
            for field in ("blend", "blend_rank", "shadow_score",
                          "boost", "demoted", "btts_implied",
                          "fh_over05_implied", "weather", "lineups",
                          "closing_odds"):
                self.assertIn(field, selected[eid], (eid, field))
            self.assertEqual(selected[eid]["blend"],
                             by_id[eid]["blend"], eid)
            self.assertEqual(selected[eid]["shadow_score"],
                             by_id[eid]["shadow_score"], eid)

    def test_signed_final_identity_preserved_and_not_split(self):
        signed = leg(
            "final", 1.45, 80.0, p_model=80.0,
            market="Over/Under", specifier="total=1.5",
            outcome="Over 1.5", arbiter_final=True,
            arbiter={"final_pick": {
                "event_id": "final", "market": "Over/Under",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.45, "probability": 0.80}})
        pool = [signed, leg("A", 1.45, 80.0), leg("B", 1.45, 80.0),
                leg("final", 1.30, 90.0, market="1X2",
                    specifier="", outcome="Home",
                    arbiter_final=False)]
        before = copy.deepcopy(pool)
        result = opt.optimize(pool, CATS["three_odds"]["build"])
        self.assertTrue(result["book"], result)
        ids = [row["eventId"] for row in result["legs"]]
        self.assertEqual(sorted(ids), ["A", "B", "final"])
        self.assertEqual(len(ids), len(set(ids)))
        chosen = [row for row in result["legs"]
                  if row["eventId"] == "final"][0]
        self.assertEqual(chosen["market"], "Over/Under")
        self.assertEqual(chosen["specifier"], "total=1.5")
        self.assertEqual(chosen["outcome"], "Over 1.5")
        self.assertIs(chosen["arbiter_final"], True)
        self.assertEqual(chosen["arbiter"], signed["arbiter"])
        self.assertEqual(pool, before)

    def test_lawful_pool_sink_parity_for_both_categories(self):
        ranked = [{"eventId": "e1", "ft_over15_odds": 1.20,
                   "goal_verifier": {"evidence_audit":
                                     # rule-map: D27 effect=fence
                                     {"verdict": "NOT_SUPPORTED"}},
                   "c_hat": 80.0, "p_model_pct": 80.0,
                   "p_market_pct": 78.0}]
        verdicts = {"e1": {"eventId": "e1", "verdict": "SELECTION"}}
        for name in BAND_CATEGORIES:
            lawful_sink = []
            proof_sink = {}
            with mock.patch.object(
                    sb, "_tier1_rate_board",
                    return_value=([], list(ranked), {}, [], verdicts)), \
                    mock.patch.object(
                        sb, "_tier1_parity_admitted",
                        side_effect=lambda rows, _v, _c: (
                            list(rows), {})):
                cat = copy.deepcopy(CATS[name])
                legs, qualified, shortfall, notes = \
                    sb._build_tier1_calibrated_pool(
                        cat, [], CFG, events=[],
                        lawful_pool_sink=lawful_sink,
                        tier1_proof_sink=proof_sink)
            self.assertEqual(legs, [], name)
            self.assertEqual(qualified, 1, name)
            self.assertTrue(shortfall, name)
            self.assertEqual(len(lawful_sink), 1, name)
            row = lawful_sink[0]
            self.assertEqual(row["eventId"], "e1", name)
            self.assertEqual(row["odds"], 1.20, name)
            self.assertEqual(row["c_hat"], 80.0, name)
            self.assertEqual(row["p_model"], 80.0, name)
            self.assertEqual(row["p_model_pct"], 80.0, name)
            self.assertEqual(row["p_implied"], 78.0, name)
            self.assertEqual(row["p_market_pct"], 78.0, name)
            self.assertEqual(row["audit_verdict"],
                             # rule-map: D27 effect=fence
                             "NOT_SUPPORTED", name)
            self.assertEqual(proof_sink.get("admitted_count"), 1, name)

    def test_build_slips_passes_lawful_sink_to_enhanced(self):
        cfg = sb.load_config()
        seen = {}

        def fake(cat, *args, **kwargs):
            seen[cat["name"]] = kwargs.get("lawful_pool_sink")
            return [], 0, "empty: test", []

        with mock.patch.object(
                sb, "_build_tier1_calibrated_pool", side_effect=fake):
            sb.build_slips([], cfg=cfg, events=[], board_type="main")
        self.assertIsInstance(seen.get("three_odds"), list)
        self.assertIsInstance(seen.get("three_odds_enhanced"), list)
        self.assertIsNot(seen["three_odds"],
                         seen["three_odds_enhanced"])


class GateDedupeTests(unittest.TestCase):
    def test_dedupe_keeps_guard_differing_options(self):
        base = {"eventId": "e1", "odds": 1.8, "c_hat": 60.0,
                "market": "M", "specifier": "", "outcome": "Home"}
        blocked = dict(base, board_slip_eligible=False)
        lawful = dict(base, board_slip_eligible=True)
        # rule-map: D27 effect=fence
        self.assertEqual(len(gate._pool_legs([blocked, lawful])), 2)
        audit = dict(base, audit_blocked=True)
        # rule-map: D27 effect=fence
        self.assertEqual(len(gate._pool_legs([audit, lawful])), 2)


class ReviewBlockerTests(unittest.TestCase):
    """Lane 6063 review blockers, failing first."""

    def test_exact_best_matches_brute_force_on_random_pools(self):
        import itertools
        import random

        def brute(pool):
            build = CATS["three_odds"]["build"]
            best = None
            best_band = None
            for size in range(2, 6):
                for combo in itertools.combinations(pool, size):
                    if len({r["eventId"] for r in combo}) < size:
                        continue
                    prod = 1.0
                    joint_ch = 1.0
                    joint_pm = 1.0
                    for r in combo:
                        prod *= r["ft_over15_odds"]
                        joint_ch *= r["c_hat"] / 100.0
                        joint_pm *= r["p_model_pct"] / 100.0
                    # rule-map: D31 effect=floor
                    if not build["product_floor"] <= prod < build["ceiling"]:
                        continue
                    # rule-map: D31 effect=cap
                    if size == build["cap"] and min(
                            r["p_model_pct"] for r in combo) < build["fifth_min"]:
                        continue
                    key = (joint_ch, -size, -abs(prod - 3.0))
                    if best_band is None or key > best_band[0]:
                        best_band = (key, combo, joint_pm)
                    # Test-change-reason: D31 booked minimum 3;
                    # 2-leg combos are searched, never booked.
                    if size >= 3 and joint_pm >= 0.25 and (  # rule-map: D31 effect=cap
                            best is None or key > best[0]):
                        best = (key, combo, joint_pm)
            return best, best_band

        for seed in range(12):
            rng = random.Random(6063 + seed)
            pool = []
            for i in range(14):
                odds = round(rng.uniform(1.12, 1.85), 2)
                c_hat = round(min(96.0, max(
                    45.0, 100.0 / odds - rng.uniform(-8.0, 14.0))), 1)
                p_model = round(min(97.0, max(
                    40.0, c_hat + rng.uniform(-18.0, 10.0))), 1)
                pool.append(leg("e%d" % (i % 12), odds, c_hat,
                                p_model=p_model))
            result = opt.optimize(pool, {})
            best, best_band = brute(pool)
            if best is None:
                self.assertFalse(result["book"], (seed, result))
                if best_band is not None:
                    self.assertAlmostEqual(
                        result["joint_c_hat"], best_band[0][0],
                        places=4, msg=str(seed))
            else:
                self.assertTrue(result["book"], (seed, result))
                self.assertAlmostEqual(
                    result["joint_c_hat"], best[0][0], places=4,
                    msg=str(seed))
                self.assertEqual(result["leg_count"], -best[0][1],
                                 seed)
                expected_prod = 1.0
                for row in best[1]:
                    expected_prod *= row["ft_over15_odds"]
                self.assertAlmostEqual(
                    result["product"], expected_prod, places=6,
                    msg=str(seed))

    def test_large_pool_94_legs_fast_and_exact_shape(self):
        import time
        pools = {}
        pools["identical"] = [leg("i%d" % i, 1.25, 80.0)
                              for i in range(94)]
        pools["unreachable"] = [leg("u%d" % i, 1.20, 95.0)
                                for i in range(94)]
        graded = []
        strong = []
        for i in range(94):
            odds = (1.18, 1.22, 1.26, 1.30, 1.35, 1.40)[i % 6]
            c_hat = round(100.0 / odds - 4.0 - (i % 7), 1)
            graded.append(leg("g%d" % i, odds, c_hat,
                              p_model=c_hat - 2.0))
            # Test-change-reason: D31 search pool is the ranked
            # 24 prefix and booked minimum is 3, so the strong
            # pool carries band-reaching odds inside that prefix.
            s_odds = (1.42, 1.45, 1.48, 1.50)[i % 4]
            c_hat = round(100.0 / s_odds + 6.0 - (i % 5), 1)
            strong.append(leg("s%d" % i, s_odds, c_hat,
                              p_model=c_hat - 1.0))
        pools["graded_weak"] = graded
        pools["graded_strong"] = strong
        for label, pool in pools.items():
            start = time.monotonic()
            result = opt.optimize(pool, {})
            elapsed = time.monotonic() - start
            self.assertLess(elapsed, 2.0, (label, elapsed))
            if label in ("unreachable", "graded_weak"):
                self.assertFalse(result["book"], label)
            else:
                self.assertTrue(result["book"], (label, result))
                self.assertGreaterEqual(result["product"], 3.0, label)
                self.assertLess(result["product"], 4.0, label)
                self.assertGreaterEqual(result["joint"], 0.25, label)

    def test_gate_no_probability_substitution(self):
        # Missing c_hat: p_model must not be copied into c_hat.
        raw = [{"eventId": str(i), "odds": 1.45, "p_model_pct": 80.0,
                "p_model": 80.0, "p_implied": 66.0}
               for i in range(3)]
        # rule-map: D27 effect=gate
        feasible, _proof = gate._three_odds_feasible(raw, {})
        self.assertFalse(feasible)
        # Missing p_model on the fifth leg: confidence must not be
        # copied into p_model_pct to pass the fifth-leg floor.
        raw = [raw_leg(str(i), 1.25, 80.0, 80.0) for i in range(4)]
        raw.append({"eventId": "e", "odds": 1.25, "c_hat": 80.0,
                    "confidence": 80.0, "p_implied": 77.0})
        # rule-map: D27 effect=gate
        feasible, _proof = gate._three_odds_feasible(raw, {})
        self.assertFalse(feasible)
        # Price gap reads the carried implied probability.
        raw = [{"eventId": str(i), "odds": 1.50, "c_hat": 99.0,
                "p_model_pct": 99.0, "p_model": 99.0,
                "p_implied": 50.0} for i in range(3)]
        # rule-map: D27 effect=gate
        feasible, _proof = gate._three_odds_feasible(raw, {})
        self.assertFalse(feasible)

    def test_gate_builder_parity_on_carried_pool(self):
        pools = [
            [leg(str(i), 1.45, 80.0) for i in range(4)],
            [leg(str(i), 1.45, 90.0, p_model=50.0) for i in range(3)],
            [leg("X", 1.30, 80.0), leg("X", 1.60, 70.0),
             leg("Y", 1.50, 80.0), leg("Z", 1.50, 80.0)],
            [leg(str(i), 1.50, 99.0, p_market_pct=50.0)
             for i in range(3)],
        ]
        for pool in pools:
            carried = [{
                "eventId": r["eventId"],
                "odds": r["ft_over15_odds"],
                "c_hat": r["c_hat"], "confidence": r["c_hat"],
                "p_model": r["p_model_pct"],
                "p_model_pct": r["p_model_pct"],
                "p_implied": r["p_market_pct"],
                "p_market_pct": r["p_market_pct"],
            } for r in pool]
            # rule-map: D27 effect=gate
            feasible, _proof = gate._three_odds_feasible(carried, {})
            self.assertEqual(
                feasible, opt.optimize(pool, {})["book"], pool)
        # rule-map: D27 effect=fence
        frozen = gate.frozen_record(
            "main", 3, {"three_odds": carried,
                        "three_odds_enhanced": carried})
        for name in BAND_CATEGORIES:
            row = frozen["lawful_pool"][name][0]
            self.assertEqual(row["c_hat"], carried[0]["c_hat"], name)
            self.assertEqual(row["p_model"], carried[0]["p_model"],
                             name)
            self.assertEqual(row["p_implied"],
                             carried[0]["p_implied"], name)

    def test_enhanced_rank_keeps_unscored_legs(self):
        unscored = leg("c", 1.45, 80.0)
        unscored["c_hat"] = None
        pool = [leg("a", 1.45, 80.0),
                leg("b", 1.45, 80.0, p_market_pct=None),
                unscored]
        ranked = enhanced.rank_shadow(pool)
        self.assertEqual({r["eventId"] for r in ranked},
                         {"a", "b", "c"})
        by_id = {r["eventId"]: r for r in ranked}
        self.assertIsNone(by_id["b"]["blend"])
        self.assertIsNone(by_id["b"]["shadow_score"])
        self.assertEqual(ranked[0]["eventId"], "a")

    def test_enhanced_blend_choice_differs_from_plain(self):
        pool = []
        for i in range(3):
            pool.append(leg("A%d" % i, 1.45, 90.0, p_model=70.0,
                            p_market_pct=65.0))
            pool.append(leg("B%d" % i, 1.45, 80.0, p_model=80.0,
                            p_market_pct=80.0))
        verdicts = {r["eventId"]: {"eventId": r["eventId"],
                                   "verdict": "SELECTION"}
                    for r in pool}
        chosen = {}
        for name in BAND_CATEGORIES:
            with mock.patch.object(
                    sb, "_tier1_rate_board",
                    return_value=(copy.deepcopy(pool),
                                  copy.deepcopy(pool), {}, [],
                                  verdicts)), \
                    mock.patch.object(
                        sb, "_tier1_parity_admitted",
                        side_effect=lambda rows, _v, _c: (
                            list(rows), {})):
                legs, _q, _s, _n = sb._build_tier1_calibrated_pool(
                    copy.deepcopy(CATS[name]), [], CFG, events=[])
            chosen[name] = {r["eventId"] for r in legs}
        self.assertEqual(chosen["three_odds"], {"A0", "A1", "A2"})
        self.assertEqual(chosen["three_odds_enhanced"],
                         {"B0", "B1", "B2"})

    def test_signed_final_wins_duplicate_alternative(self):
        pool = [
            leg("F", 1.45, 80.0, arbiter_final=True,
                market="Over/Under", specifier="total=1.5",
                outcome="Over 1.5"),
            leg("F", 1.60, 90.0, market="1X2", specifier="",
                outcome="Home", arbiter_final=False),
            leg("A", 1.45, 80.0), leg("B", 1.45, 80.0)]
        result = opt.optimize(pool, {})
        self.assertTrue(result["book"], result)
        chosen = [r for r in result["legs"]
                  if r["eventId"] == "F"][0]
        self.assertEqual(chosen["market"], "Over/Under")
        self.assertEqual(chosen["outcome"], "Over 1.5")
        # A guard-blocked signed final still blocks the alternative:
        # downstream never splits the signed pick.
        # rule-map: D27 effect=finality
        blocked = [dict(pool[0], thin_data=True)] + pool[1:]
        result = opt.optimize(blocked, {})
        self.assertFalse(result["book"], result)
        self.assertNotIn(
            "F", {r["eventId"] for r in result["would_be"]})

    def test_probability_ranges_no_fraction_misread(self):
        # Percent fields: 0.85 is 0.85 percent, never 85 percent.
        pool = [leg(str(i), 1.45, 0.85, p_model=0.85)
                for i in range(3)]
        result = opt.optimize(pool, {})
        self.assertFalse(result["book"], result)
        self.assertLess(result["joint_c_hat"], 0.001)
        for bad in ({"c_hat": 150.0}, {"c_hat": 0.0},
                    {"c_hat": float("nan")},
                    {"p_model_pct": 150.0},
                    {"p_market_pct": 150.0},
                    {"p_market_pct": -5.0}):
            pool = []
            for i in range(3):
                row = leg(str(i), 1.45, 80.0)
                # rule-map: D28 effect=reject lines=3
                for field in ("c_hat", "p_model_pct", "p_market_pct"):
                    if field in bad:
                        row[field] = bad[field]
                pool.append(row)
            result = opt.optimize(pool, {})
            self.assertFalse(result["book"], (bad, result))
            self.assertEqual(result["legs"], [], bad)

    def test_duplicate_note_and_weak_day_wording(self):
        pool = [leg("X", 1.30, 80.0), leg("X", 1.60, 70.0),
                leg("Y", 1.50, 80.0), leg("Z", 1.50, 80.0)]
        result = opt.optimize(pool, {})
        self.assertTrue(result["book"], result)
        # rule-map: D27 effect=reject
        self.assertEqual(result["rejected"].get("duplicate_fixture"), 1)
        notes = " ".join(result["notes"])
        # rule-map: D27 effect=reject
        self.assertNotIn("guard rejected 1", notes)
        self.assertIn("alternative", notes)
        weak = [leg(str(i), 1.45, 90.0, p_model=50.0)
                for i in range(3)]
        result = opt.optimize(weak, {})
        self.assertFalse(result["book"], result)
        text = " ".join(result["failed_tests"] + result["notes"])
        self.assertEqual(text.count("weak day skipped:"), 1, text)
        self.assertIn("best in-band combination joint", text)


if __name__ == "__main__":
    unittest.main()
