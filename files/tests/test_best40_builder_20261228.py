"""Best 40 five category builder tests, lane 4659 slice 3.

Purpose: prove the five settled Best 40 rules on persisted engine legs:
Oracle rank method with within family story percentile and named
fallback, GOAT probability order, combined 20 and 20 with one leg per
fixture and same half refill, exact agreement only with near agreement
excluded and named, Arbiter signed finals only, short and empty reasons
named, never a code or link on a codeless row, identical sets alias,
and deterministic output under shuffled input.
"""

import json
import random
import sys
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FILES))

import best40_builder as bb  # noqa: E402


def goat(event, p, odds=2.0, kickoff="2026-12-28T15:00:00Z",
         market="1x2", specifier="", outcome="Home", engine="goat", **extra):
    leg = {
        "engine": engine, "event_id": event, "market": market,
        "specifier": specifier, "outcome": outcome, "market_id": "m-" + event,
        "odds": odds, "probability": p, "kickoff": kickoff,
    }
    leg.update(extra)
    return leg


def oracle(event, tier, family, strength, p_stats, delta, odds=2.0,
           kickoff="2026-12-28T15:00:00Z", market="1x2", specifier="",
           outcome="Home", engine="oracle", **extra):
    leg = {
        "engine": engine, "event_id": event, "market": market,
        "specifier": specifier, "outcome": outcome, "market_id": "m-" + event,
        "odds": odds, "probability": p_stats, "kickoff": kickoff,
        "data_tier": tier, "story_family": family,
        "story_strength": strength, "p_stats": p_stats, "delta_p": delta,
        "rankable": True, "unrankable_reason": None,
    }
    leg.update(extra)
    return leg


def fixture(event, goat_leg=None, oracle_leg=None, final=None,
            agreement=None, **extra):
    doc = {"event_id": event, "kickoff": "2026-12-28T15:00:00Z",
           "engine_legs": {}}
    if goat_leg is not None:
        doc["engine_legs"]["goat"] = goat_leg
    if oracle_leg is not None:
        doc["engine_legs"]["oracle"] = oracle_leg
    if agreement is not None:
        doc["engine_legs"]["agreement"] = agreement
    if final is not None:
        doc["final"] = final
    doc.update(extra)
    return doc


def final(event, p, odds=2.0, kickoff="2026-12-28T15:00:00Z",
          chosen_engine="goat", market="1x2", specifier="", outcome="Home",
          source="arbiter_final"):
    return {
        "source": source, "event_id": event, "market": market,
        "specifier": specifier, "outcome": outcome, "market_id": "m-" + event,
        "odds": odds, "probability": p, "kickoff": kickoff,
        "chosen_engine": chosen_engine,
    }


class OracleRankTest(unittest.TestCase):
    def test_data_tier_first_then_story_percentile_not_probability(self):
        # e2 has the better data tier and stays first even though e1
        # has the strongest story. e1 beats e3 on percentile inside
        # the tier even though e3 has the higher stats chance.
        legs = [
            oracle("e1", 2, "A", 0.90, 0.40, 0.01),
            oracle("e0", 2, "A", 0.10, 0.20, 0.01),
            oracle("e2", 1, "B", 0.10, 0.30, 0.05),
            oracle("e3", 2, "C", 0.50, 0.95, 0.02),
        ]
        result = bb.build_best40([fixture(l["event_id"], oracle_leg=l)
                                  for l in legs])
        order = [leg["event_id"] for leg in
                 result["categories"][bb.ORACLE_ONLY]["legs"]]
        # e1 is the top of its two leg family (percentile 0.75) and
        # beats e3 (single leg family, percentile 0.5) and e0 (0.25)
        # even though e3 has the higher stats chance.
        self.assertEqual(order, ["e2", "e1", "e3", "e0"])
        self.assertAlmostEqual(
            result["categories"][bb.ORACLE_ONLY]["legs"][0]["rank"][
                "story_percentile"], 0.5)

    def test_story_percentile_is_inside_own_family_then_compared(self):
        # Family D has two measured strengths, so 0.60 is the top of
        # its family (percentile 1.0, midrank 0.75). Family E has one
        # leg at 0.70, percentile 0.5. The D leg at 0.60 therefore
        # outranks the E leg at 0.70 inside the same data tier.
        legs = [
            oracle("d1", 2, "D", 0.10, 0.50, 0.01),
            oracle("d2", 2, "D", 0.60, 0.50, 0.01),
            oracle("e1", 2, "E", 0.70, 0.50, 0.01),
        ]
        result = bb.build_best40([fixture(l["event_id"], oracle_leg=l)
                                  for l in legs])
        order = [leg["event_id"] for leg in
                 result["categories"][bb.ORACLE_ONLY]["legs"]]
        self.assertEqual(order[0], "d2")
        self.assertLess(order.index("e1"), order.index("d1"))

    def test_fallback_without_strength_uses_stats_then_delta(self):
        legs = [
            oracle("with", 2, "A", 0.20, 0.55, 0.00),
            oracle("none_low_p", 2, "B", None, 0.50, 0.09),
            oracle("none_high_p", 2, "C", None, 0.65, 0.01),
            oracle("none_delta_high", 2, "D", None, 0.65, 0.05),
        ]
        result = bb.build_best40([fixture(l["event_id"], oracle_leg=l)
                                  for l in legs])
        rows = result["categories"][bb.ORACLE_ONLY]["legs"]
        order = [leg["event_id"] for leg in rows]
        self.assertEqual(order[0], "with")
        self.assertEqual(order[1], "none_delta_high")
        self.assertEqual(order[2], "none_high_p")
        self.assertEqual(order[3], "none_low_p")
        self.assertTrue(rows[1]["rank"]["fallback_no_strength"])

    def test_unrankable_named_and_never_ranked_on_probability(self):
        bad = oracle("bad", 1, "A", 0.9, 0.95, 0.01, data_tier=None)
        flagged = oracle("flag", 1, "A", 0.9, 0.95, 0.01,
                         rankable=False,
                         unrankable_reason="oracle_rank_fields_missing: "
                                           "p_stats")
        good = oracle("good", 3, "A", 0.1, 0.30, 0.01)
        result = bb.build_best40([
            fixture("bad", oracle_leg=bad),
            fixture("flag", oracle_leg=flagged),
            fixture("good", oracle_leg=good),
        ])
        row = result["categories"][bb.ORACLE_ONLY]
        self.assertEqual([l["event_id"] for l in row["legs"]], ["good"])
        reasons = {item["event_id"]: item["reason"]
                   for item in row["excluded"]}
        self.assertEqual(reasons["bad"],
                         "oracle_rank_fields_missing: data_tier")
        self.assertEqual(reasons["flag"],
                         "oracle_rank_fields_missing: p_stats")


class GoatRankTest(unittest.TestCase):
    def test_probability_then_edge_then_kickoff_then_event(self):
        # a and b tie on probability; b has the larger edge because
        # its odds are higher at the same probability.
        legs = [
            goat("a", 0.60, odds=2.0, kickoff="2026-12-28T13:00:00Z"),
            goat("b", 0.60, odds=2.5, kickoff="2026-12-28T15:00:00Z"),
            goat("c", 0.70, odds=2.0, kickoff="2026-12-28T16:00:00Z"),
            goat("d", 0.60, odds=2.0, kickoff="2026-12-28T12:00:00Z"),
        ]
        result = bb.build_best40([fixture(l["event_id"], goat_leg=l)
                                  for l in legs])
        order = [leg["event_id"] for leg in
                 result["categories"][bb.GOAT_ONLY]["legs"]]
        self.assertEqual(order, ["c", "b", "d", "a"])

    def test_unknown_engine_origin_refused_by_name(self):
        odd = goat("x", 0.9, engine="betway")
        result = bb.build_best40([fixture("x", goat_leg=odd)])
        row = result["categories"][bb.GOAT_ONLY]
        self.assertEqual(row["legs"], [])
        self.assertIn("unknown_engine_origin: betway",
                      [item["reason"] for item in row["excluded"]])


class ShortAndHonestyTest(unittest.TestCase):
    def test_short_rows_name_reason_and_never_code_or_link(self):
        result = bb.build_best40([
            fixture("e1", goat_leg=goat("e1", 0.6),
                    oracle_leg=oracle("e1", 1, "A", 0.5, 0.6, 0.02)),
        ])
        for key in bb.CATEGORY_ORDER:
            row = result["categories"][key]
            self.assertEqual(row["gate_class"], "optional")
            self.assertEqual(row["cap"], 40)
            self.assertIsNone(row["code"])
            self.assertIsNone(row["load_url"])
            if row["leg_count"] < 40:
                self.assertTrue(row["short"])
                self.assertTrue(row["shortfall_reason"])
        row = result["categories"][bb.GOAT_ONLY]
        self.assertIn("1 of 40", row["shortfall_reason"])

    def test_cap_is_settled_at_40_from_fifty_candidates(self):
        fixtures = [fixture("e%02d" % i, goat_leg=goat("e%02d" % i,
                                                      0.90 - i * 0.001))
                    for i in range(50)]
        result = bb.build_best40(fixtures)
        row = result["categories"][bb.GOAT_ONLY]
        self.assertEqual(row["leg_count"], 40)
        self.assertFalse(row["short"])
        self.assertIsNone(row["shortfall_reason"])
        for bad in (39, 41, 50, 0):
            with self.assertRaises(ValueError):
                bb.build_best40(fixtures, cap=bad)

    def test_no_code_or_link_anywhere_in_result(self):
        result = bb.build_best40([
            fixture("e1", goat_leg=goat("e1", 0.6),
                    oracle_leg=oracle("e1", 1, "A", 0.5, 0.6, 0.02),
                    final=final("e1", 0.6)),
        ])

        def walk(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if key in ("code", "load_url"):
                        self.assertIsNone(nested, key)
                    walk(nested)
            elif isinstance(value, list):
                for item in value:
                    walk(item)
        walk(result)


class CombinedTest(unittest.TestCase):
    def _pools(self, goat_short=False):
        """Oracle order x00..x04 then o00.., GOAT order g00.. then x.

        Shared fixtures x00..x04 sit at Oracle ranks 0..4 and GOAT
        ranks 15..19, so Oracle keeps all five. The GOAT refill list
        starts with o00, already in the Oracle half, so it is skipped
        by name, then g15..g19 fill the five GOAT slots.
        """
        fixtures, oracles, goats = [], {}, {}
        for i in range(5):
            event = "x%02d" % i
            oracles[event] = oracle(event, 1, "X%02d" % i,
                                    0.90 - i * 0.01, 0.50, 0.01)
            goats[event] = goat(event, 0.60 - i * 0.001, odds=2.0)
        # The GOAT refill order after the top 20: o00 first (already
        # in the Oracle half), then g15..g19.
        for i in range(20):
            event = "o%02d" % i
            oracles[event] = oracle(event, 2, "O%02d" % i,
                                    0.50 - i * 0.001, 0.50, 0.01)
        if goat_short:
            for i in range(3):
                event = "g%02d" % i
                goats[event] = goat(event, 0.90 - i * 0.01, odds=2.0)
        else:
            for i in range(15):
                event = "g%02d" % i
                goats[event] = goat(event, 0.90 - i * 0.005, odds=2.0)
            goats["o00"] = goat("o00", 0.58, odds=2.0)
            for i in range(15, 20):
                event = "g%02d" % i
                goats[event] = goat(event, 0.59 - i * 0.002, odds=2.0)
        for event in sorted(set(oracles) | set(goats)):
            fixtures.append(fixture(event, goats.get(event),
                                    oracles.get(event)))
        return fixtures

    def test_combined_holds_20_and_20_no_fixture_twice(self):
        result = bb.build_best40(self._pools())
        row = result["categories"][bb.COMBINED]
        legs = row["legs"]
        self.assertEqual(row["leg_count"], 40)
        events = [leg["event_id"] for leg in legs]
        self.assertEqual(len(events), len(set(events)))
        halves = [leg["half"] for leg in legs]
        self.assertEqual(halves.count("oracle"), 20)
        self.assertEqual(halves.count("goat"), 20)
        self.assertTrue(row["short"] is False)
        census = result["census"]["combined"]
        self.assertEqual(sorted(census["shared_fixtures"]),
                         ["x00", "x01", "x02", "x03", "x04"])
        self.assertEqual(sorted(census["refills"]["goat"]),
                         ["g15", "g16", "g17", "g18", "g19"])
        # Shared fixtures sit at Oracle ranks 0..4 and GOAT ranks
        # 15..19, so Oracle keeps all five.
        for event in ["x00", "x01", "x02", "x03", "x04"]:
            owner = [leg["half"] for leg in legs
                     if leg["event_id"] == event]
            self.assertEqual(owner, ["oracle"])
        # o00 was the GOAT 21st candidate and already in the Oracle
        # half, so the refill skips it by name and takes g15 next.
        self.assertIn("o00", census["collisions_skipped"]["goat"])
        goat_events = [leg["event_id"] for leg in legs
                       if leg["half"] == "goat"]
        self.assertNotIn("o00", goat_events)
        self.assertIn("g15", goat_events)

    def test_combined_half_runs_out_ships_short_named(self):
        result = bb.build_best40(self._pools(goat_short=True))
        row = result["categories"][bb.COMBINED]
        events = [leg["event_id"] for leg in row["legs"]]
        self.assertEqual(len(events), len(set(events)))
        self.assertEqual(row["leg_count"], 20 + 3)
        self.assertTrue(row["short"])
        self.assertIn("GOAT half short: 3 of 20", row["shortfall_reason"])
        self.assertNotIn("Oracle half short", row["shortfall_reason"])

    def test_combined_position_tie_keeps_oracle_and_names_it(self):
        leg_g = goat("only", 0.7)
        leg_o = oracle("only", 1, "A", 0.5, 0.6, 0.02)
        result = bb.build_best40([fixture("only", leg_g, leg_o)])
        row = result["categories"][bb.COMBINED]
        self.assertEqual([leg["half"] for leg in row["legs"]], ["oracle"])
        self.assertEqual(
            result["census"]["combined"]["rank_ties_kept_by_oracle"],
            ["only"])
        self.assertIn("GOAT half short: 0 of 20", row["shortfall_reason"])


class AgreementTest(unittest.TestCase):
    def test_exact_only_and_near_agreement_excluded_and_named(self):
        fixtures = [
            fixture("exact",
                    goat("exact", 0.60),
                    oracle("exact", 1, "A", 0.5, 0.61, 0.02)),
            fixture("line",
                    goat("line", 0.60, specifier="2.5"),
                    oracle("line", 1, "A", 0.5, 0.61, 0.02,
                           specifier="3.5")),
            fixture("outcome",
                    goat("outcome", 0.60, outcome="Home"),
                    oracle("outcome", 1, "A", 0.5, 0.61, 0.02,
                           outcome="Away")),
            fixture("market",
                    goat("market", 0.60, market="1x2"),
                    oracle("market", 1, "A", 0.5, 0.61, 0.02,
                           market="over_under")),
            fixture("nobet", goat("nobet", 0.60)),
            fixture("empty"),
        ]
        result = bb.build_best40(fixtures)
        row = result["categories"][bb.AGREEMENT]
        self.assertEqual([leg["event_id"] for leg in row["legs"]],
                         ["exact"])
        reasons = {item["event_id"]: item["reason"]
                   for item in row["excluded"]}
        self.assertEqual(reasons, {
            "line": "same_market_different_line",
            "outcome": "same_market_different_outcome",
            "market": "same_fixture_different_market",
            "nobet": "oracle_no_bet",
            "empty": "no_engine_pick",
        })

    def test_both_chances_gap_and_stamp_printed_weaker_probability_first(self):
        fixtures = [
            fixture("weak",
                    goat("weak", 0.40, odds=3.0),
                    oracle("weak", 1, "A", 0.5, 0.44, 0.02, odds=3.0),
                    agreement={"stamped": False, "strong": False}),
            fixture("strong",
                    goat("strong", 0.80, odds=1.5),
                    oracle("strong", 1, "A", 0.5, 0.82, 0.02, odds=1.5),
                    agreement={"stamped": True, "strong": True}),
        ]
        result = bb.build_best40(fixtures)
        legs = result["categories"][bb.AGREEMENT]["legs"]
        self.assertEqual([leg["event_id"] for leg in legs],
                         ["strong", "weak"])
        for leg in legs:
            self.assertIn("goat_probability", leg)
            self.assertIn("oracle_probability", leg)
            self.assertIn("gap", leg)
            self.assertIn("stamped", leg)
        weak = legs[1]
        self.assertAlmostEqual(weak["goat_probability"], 0.40)
        self.assertAlmostEqual(weak["oracle_probability"], 0.44)
        self.assertAlmostEqual(weak["gap"], 0.04)
        self.assertAlmostEqual(weak["weaker_probability"], 0.40)
        self.assertFalse(weak["stamped"])
        self.assertTrue(legs[0]["stamped"])

    def test_near_agreement_census_prints_arbiter_chosen_engine(self):
        fixtures = [
            fixture("line",
                    goat("line", 0.60, specifier="2.5"),
                    oracle("line", 1, "A", 0.5, 0.61, 0.02,
                           specifier="3.5"),
                    final=final("line", 0.60, chosen_engine="goat")),
        ]
        result = bb.build_best40(fixtures)
        detail = result["census"]["agreement_exclusion_detail"]
        self.assertEqual(detail[0]["reason"],
                         "same_market_different_line")
        self.assertEqual(detail[0]["arbiter_chosen"], "goat")
        self.assertEqual(result["census"]["agreement_exclusions"],
                         {"same_market_different_line": 1})


class ArbiterTest(unittest.TestCase):
    def test_signed_finals_only_and_chosen_engine_split(self):
        fixtures = [
            fixture("a", final=final("a", 0.70, odds=2.0,
                                     chosen_engine="goat")),
            fixture("b", final=final("b", 0.80, odds=2.0,
                                     chosen_engine="oracle")),
            fixture("unsigned",
                    final=final("unsigned", 0.99, source="goat_card")),
            fixture("refused", final=final("refused", 0.99),
                    arbiter_final=False),
            fixture("none", goat_leg=goat("none", 0.5)),
        ]
        result = bb.build_best40(fixtures)
        row = result["categories"][bb.ARBITER]
        order = [leg["event_id"] for leg in row["legs"]]
        self.assertEqual(order, ["b", "a"])
        reasons = {item["event_id"]: item["reason"]
                   for item in row["excluded"]}
        self.assertEqual(reasons, {
            "unsigned": "unsigned_arbiter_leg_refused",
            "refused": "unsigned_arbiter_leg_refused",
            "none": "no_signed_arbiter_final",
        })
        self.assertEqual(row["chosen_engine_split"],
                         {"goat": 1, "oracle": 1, "unknown": 0})
        self.assertEqual(
            result["census"]["arbiter_chosen_engine_split"],
            {"goat": 1, "oracle": 1, "unknown": 0})
        self.assertEqual([leg["origin"] for leg in row["legs"]],
                         ["arbiter", "arbiter"])


class AliasAndDeterminismTest(unittest.TestCase):
    def test_identical_leg_sets_alias_to_one_primary(self):
        fixtures = []
        for event, p in (("e1", 0.70), ("e2", 0.60)):
            fixtures.append(fixture(
                event, goat(event, p, odds=2.0),
                oracle(event, 1, "A", 0.5, p, 0.02, odds=2.0),
                agreement={"stamped": True, "strong": True}))
        result = bb.build_best40(fixtures)
        groups = result["census"]["alias_groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["categories"],
                         [bb.ORACLE_ONLY, bb.GOAT_ONLY, bb.COMBINED,
                          bb.AGREEMENT])
        for key in (bb.GOAT_ONLY, bb.COMBINED, bb.AGREEMENT):
            self.assertEqual(result["categories"][key]["alias_of"],
                             bb.ORACLE_ONLY)
        self.assertIsNone(result["categories"][bb.ORACLE_ONLY]["alias_of"])
        self.assertIsNone(result["categories"][bb.ARBITER]["alias_of"])

    def test_duplicate_fixture_named_and_output_order_independent(self):
        fixtures = [
            fixture("e1", goat_leg=goat("e1", 0.6, odds=2.0),
                    oracle_leg=oracle("e1", 2, "A", 0.5, 0.6, 0.02),
                    final=final("e1", 0.6)),
            fixture("e2", goat_leg=goat("e2", 0.7, odds=2.0),
                    oracle_leg=oracle("e2", 1, "B", 0.4, 0.7, 0.03),
                    final=final("e2", 0.7)),
        ]
        clean = bb.build_best40(fixtures)
        duplicate = fixture("e1", goat_leg=goat("e1", 0.99, odds=2.0))
        shuffled_a = list(fixtures) + [duplicate]
        shuffled_b = list(fixtures) + [duplicate]
        random.Random(7).shuffle(shuffled_a)
        random.Random(11).shuffle(shuffled_b)
        first = bb.build_best40(shuffled_a)
        second = bb.build_best40(shuffled_b)
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True))
        # The duplicate is dropped and named, and the kept rows match
        # the clean single-row build whatever the input order.
        for key in bb.CATEGORY_ORDER:
            self.assertEqual(
                first["categories"][key]["legs"],
                clean["categories"][key]["legs"])
        self.assertIn("duplicate_fixture",
                      [item["reason"] for item in
                       second["categories"][bb.ORACLE_ONLY]["excluded"]])
        self.assertIn("duplicate_fixture",
                      [item["reason"] for item in
                       second["categories"][bb.ARBITER]["excluded"]])

    def test_optional_gate_inputs_list_only_the_five_new_names(self):
        import empty_majority_gate as gate
        result = bb.build_best40([])
        inputs = bb.empty_majority_inputs(result)
        self.assertEqual(inputs["optional_names"], list(bb.CATEGORY_ORDER))
        self.assertEqual(inputs["optional_empty"], list(bb.CATEGORY_ORDER))
        self.assertEqual(inputs["gate_class"], "optional")
        # Denominator guard, lane 4681 test 4: the gate input lists
        # exactly the 13 core names from the real gate module, and
        # none of the five optional names appears on that side.
        self.assertEqual(inputs["core_names"], list(gate.CORE_CATEGORIES))
        self.assertEqual(inputs["core_denominator"], 13)
        self.assertEqual(inputs["overlap_with_core"], [])
        self.assertNotEqual(set(inputs["core_names"]),
                            set(inputs["core_names"])
                            | set(inputs["optional_names"]))
        for key in bb.CATEGORY_ORDER:
            self.assertEqual(result["categories"][key]["gate_class"],
                             "optional")
            self.assertEqual(result["categories"][key]["leg_count"], 0)
            self.assertIn("empty", result["categories"][key]["empty_reason"])
        self.assertIn("Oracle pool 0 rankable, 0 present, 0 No bet",
                      result["categories"][bb.ORACLE_ONLY]["empty_reason"])
        self.assertIn("GOAT pool 0 lawful legs",
                      result["categories"][bb.GOAT_ONLY]["empty_reason"])
        self.assertIn("agreement exact count 0 of 0 fixtures",
                      result["categories"][bb.AGREEMENT]["empty_reason"])
        self.assertIn("Oracle pool 0 rankable, 0 present, 0 No bet",
                      result["categories"][bb.AGREEMENT]["empty_reason"])
        self.assertIn("signed Arbiter finals 0",
                      result["categories"][bb.ARBITER]["empty_reason"])


class OptionalGateBindingTest(unittest.TestCase):
    """Lane 4681 builder side proofs; verdict tests live in slice 2."""

    def _full_goat(self, events):
        return [fixture(e, goat_leg=goat(e, 0.90 - i * 0.005,
                                        odds=2.0),
                        final=final(e, 0.90 - i * 0.005, odds=2.0,
                                    chosen_engine="goat"))
                for i, e in enumerate(events)]

    def test_oracle_thin_three_picks_prints_pool_and_no_bet_count(self):
        events = ["s%02d" % i for i in range(40)]
        fixtures = self._full_goat(events)
        for i in range(3):
            event = events[i]
            fixtures[i]["engine_legs"]["oracle"] = oracle(
                event, 1, "A", 0.8, 0.7, 0.02, odds=2.0)
        result = bb.build_best40(fixtures)
        oracle_row = result["categories"][bb.ORACLE_ONLY]
        self.assertEqual(oracle_row["leg_count"], 3)
        self.assertTrue(oracle_row["short"])
        self.assertIn("short: 3 of 40", oracle_row["shortfall_reason"])
        self.assertIn("Oracle pool 3 rankable, 3 present, 37 No bet",
                      oracle_row["shortfall_reason"])
        combined = result["categories"][bb.COMBINED]
        self.assertIn("Oracle half short: 3 of 20",
                      combined["shortfall_reason"])
        self.assertEqual(combined["leg_count"], 23)
        self.assertEqual(
            sorted(leg["event_id"] for leg in combined["legs"]
                   if leg["half"] == "oracle"), ["s00", "s01", "s02"])
        agreement = result["categories"][bb.AGREEMENT]
        self.assertEqual(agreement["leg_count"], 3)
        self.assertIn("agreement exact count 3 of 40",
                      agreement["shortfall_reason"])
        # No padding: no GOAT leg is dressed as an Oracle leg.
        for leg in oracle_row["legs"]:
            self.assertEqual(leg["origin"], "oracle")
            self.assertEqual(leg["engine"], "oracle")
        for leg in combined["legs"]:
            if leg["half"] == "oracle":
                self.assertEqual(leg["engine"], "oracle")
            else:
                self.assertEqual(leg["engine"], "goat")

    def test_oracle_zero_all_no_bet_rows_empty_with_pool_named(self):
        events = ["z%02d" % i for i in range(40)]
        result = bb.build_best40(self._full_goat(events))
        for key in (bb.ORACLE_ONLY, bb.AGREEMENT):
            row = result["categories"][key]
            self.assertEqual(row["leg_count"], 0)
            self.assertTrue(row["empty_reason"].startswith("empty: "))
            self.assertIn("Oracle pool 0 rankable, 0 present, 40 No bet",
                          row["empty_reason"])
            self.assertIsNone(row["code"])
            self.assertIsNone(row["load_url"])
        self.assertEqual(result["categories"][bb.GOAT_ONLY]["leg_count"], 40)
        self.assertEqual(result["categories"][bb.ARBITER]["leg_count"], 40)
        combined = result["categories"][bb.COMBINED]
        self.assertEqual(combined["leg_count"], 20)
        self.assertIn("Oracle half short: 0 of 20",
                      combined["shortfall_reason"])
        self.assertEqual([leg["half"] for leg in combined["legs"]],
                         ["goat"] * 20)


if __name__ == "__main__":
    unittest.main()
