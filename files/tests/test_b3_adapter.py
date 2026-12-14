"""B3 adapter explicit-prob tests — fake sets only, 14 Dec 2026.

Run targeted only:
  cd files && python3 -m unittest tests.test_b3_adapter -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from engine.b3_feed_adapter import (build_feeds, explicit_prob,
                                    default_margin_fn, load_capture_rows,
                                    load_json)
from engine.b3_settler import settle_rows, devig_prob_points

MARGIN = default_margin_fn()
KO = "2026-12-14T19:00:00+00:00"
SEEN = "2026-12-14T18:40:00+00:00"


def cap(event, market, mid, spec, outcome, odds, usable=True,
        seen=SEEN, source="2026-12-14.jsonl"):
    return {"eventId": event, "market": market, "market_id": mid,
            "specifier": spec, "outcome": outcome, "odds_closing": odds,
            "usable": usable, "seen_at": seen, "kickoff_utc": KO,
            "_source_file": source}


def block_rows(event, market, mid, spec, outcomes, usable=True):
    return [cap(event, market, mid, spec, o, odds, usable=usable)
            for o, odds in outcomes.items()]


def row(event, target, shipped):
    return {"schema": "b3_shadow/2", "event_id": event,
            "target": target, "shipped": shipped,
            "settlement": {"blocked": {"result": None, "closing_odds": None,
                                       "closing_implied_prob": None},
                           "shipped": {"result": None, "closing_odds": None,
                                       "closing_implied_prob": None}}}


def leg(market, outcome, mid, family, spec=""):
    return {"market": market, "outcome": outcome, "market_id": mid,
            "family": family, "specifier": spec, "odds": 1.5}


DC = {"Home or Draw": 1.12, "Draw or Away": 1.22, "Home or Away": 3.00}  # booksum 2.046 > 2: fair < raw
GB = {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4, "4": 5.0, "5+": 8.0,
      "1-3": 1.50, "2-4": 1.80}  # coherent with exact partition
EXCL = {"0": 1.06, "1": 1.19, "2": 1.29, "3": 1.21, "4": 1.11, "5+": 1.08}
DNB = {"Home": 1.10, "Away": 7.0}
AH = {"Home (-1.5)": 2.10, "Away (+1.5)": 1.75}


def feeds(rows, capture, prices=None, results=None):
    return build_feeds(rows, capture, prices or {}, results or {},
                       margin_fn=MARGIN)


class OverlapMath(unittest.TestCase):
    def test_dc_true_scale_not_partition_half(self):
        prob, method, reason = explicit_prob(
            leg("Double Chance", "Home or Draw", "10", "double_chance"),
            {"market_name": "Double Chance", "outcomes": DC}, MARGIN)
        naive = devig_prob_points(DC, "Home or Draw")
        self.assertIsNone(reason)
        self.assertEqual(method, "double_chance_overlap_sum_div_2")
        self.assertAlmostEqual(prob, 2 * naive, places=3)
        self.assertGreater(prob, 70)  # naive reads ~39: fake CLV loss
        total = sum(explicit_prob(
            leg("Double Chance", o, "10", "double_chance"),
            {"market_name": "Double Chance", "outcomes": DC},
            MARGIN)[0] for o in DC)
        self.assertAlmostEqual(total, 200.0, places=2)

    def test_dc_partial_trio_is_miss_not_97(self):
        partial = {"Home or Draw": 1.55, "Draw or Away": 1.45}
        # Engine alone would return ~96.7 on this partial set.
        self.assertGreater(MARGIN({"name": "Double Chance",
                                   "outcomes": partial},
                                  "Home or Draw"), 0.9)
        prob, _, reason = explicit_prob(
            leg("Double Chance", "Home or Draw", "10", "double_chance"),
            {"market_name": "Double Chance", "outcomes": partial}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "dc_incomplete_trio")

    def test_dc_extra_outcome_is_miss(self):
        prob, _, reason = explicit_prob(
            leg("Double Chance", "Home or Draw", "10", "double_chance"),
            {"market_name": "Double Chance",
             "outcomes": dict(DC, Draw=3.0)}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "dc_unexpected_outcome_set")

    def test_goal_bounds_range_sums_exact_partition(self):
        prob, method, _ = explicit_prob(
            leg("Goal Bounds", "1-3", "x", "goal_bounds"),
            {"market_name": "Goal Bounds", "outcomes": GB}, MARGIN)
        exact = {k: devig_prob_points({e: GB[e] for e in
                                       ("0", "1", "2", "3", "4", "5+")}, k)
                 for k in ("1", "2", "3")}
        self.assertEqual(method, "goal_bounds_exact_partition")
        self.assertAlmostEqual(prob, sum(exact.values()), places=3)
        naive = devig_prob_points(GB, "1-3")  # over all 8 ranges
        self.assertGreater(prob, naive + 10)

    def test_goal_bounds_missing_exact_is_miss(self):
        broken = {k: v for k, v in GB.items() if k != "4"}
        prob, _, reason = explicit_prob(
            leg("Goal Bounds", "1-3", "x", "goal_bounds"),
            {"market_name": "Goal Bounds", "outcomes": broken}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "goal_bounds_exact_partition_incomplete")

    def test_goal_bounds_dead_irrelevant_range_does_not_poison(self):
        prob, _, reason = explicit_prob(
            leg("Goal Bounds", "1-3", "x", "goal_bounds"),
            {"market_name": "Goal Bounds",
             "outcomes": dict(GB, **{"2-4": 0.0})}, MARGIN)
        self.assertIsNone(reason)
        self.assertGreater(prob, 50)

    def test_goal_bounds_unresolvable_range_is_miss_not_zero(self):
        prob, _, reason = explicit_prob(
            leg("Goal Bounds", "9-9", "x", "goal_bounds"),
            {"market_name": "Goal Bounds",
             "outcomes": dict(GB, **{"9-9": 5.0})}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "goal_bounds_range_unresolvable")

    def test_goal_bounds_team_variant_is_miss(self):
        prob, _, reason = explicit_prob(
            leg("Goal Bounds - Home", "1-3", "x", "goal_bounds"),
            {"market_name": "Goal Bounds - Home", "outcomes": GB}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "goal_bounds_variant_unsupported")

    def test_excluded_k_minus_one(self):
        prob, method, _ = explicit_prob(
            leg("Excluded Goals", "5+", "x", "excluded_goals"),
            {"market_name": "Excluded Goals", "outcomes": EXCL}, MARGIN)
        self.assertEqual(method, "excluded_sum_div_k_minus_1")
        self.assertAlmostEqual(prob, 88.8, delta=0.5)
        naive = devig_prob_points(EXCL, "5+")
        self.assertGreater(prob, naive * 4)  # naive ~17.8: fake
        total = sum(explicit_prob(
            leg("Excluded Goals", o, "x", "excluded_goals"),
            {"market_name": "Excluded Goals", "outcomes": EXCL},
            MARGIN)[0] for o in EXCL)
        self.assertAlmostEqual(total, 500.0, places=1)

    def test_excluded_gap_is_miss_and_variant_k4_works(self):
        gap = {k: v for k, v in EXCL.items() if k != "2"}
        prob, _, reason = explicit_prob(
            leg("Excluded Goals", "5+", "x", "excluded_goals"),
            {"market_name": "Excluded Goals", "outcomes": gap}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "excluded_label_set_incomplete")
        variant = {"0": 1.30, "1": 1.45, "2": 1.60, "3+": 1.25}
        prob, _, reason = explicit_prob(
            leg("Excluded Goals - Home", "3+", "x", "excluded_goals"),
            {"market_name": "Excluded Goals - Home",
             "outcomes": variant}, MARGIN)
        self.assertIsNone(reason)
        self.assertGreater(prob, 60)

    def test_unknown_family_never_partition_guessed(self):
        prob, _, reason = explicit_prob(
            leg("Result And Totals", "Home & Over", "x",
                "result_and_totals"),
            {"market_name": "Result And Totals",
             "outcomes": {"Home & Over": 2.5, "Other": 1.5}}, MARGIN)
        self.assertIsNone(prob)
        self.assertTrue(reason.startswith("unknown_family_no_method"))

    def test_name_mismatch_refuses_wrong_convention(self):
        prob, _, reason = explicit_prob(
            leg("Double Chance", "Home or Draw", "10", "double_chance"),
            {"market_name": "1X2", "outcomes": DC}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "method_name_mismatch")

    def test_partition_extra_outcome_is_miss(self):
        prob, _, reason = explicit_prob(
            leg("Draw No Bet", "Home", "11", "draw_no_bet"),
            {"market_name": "Draw No Bet",
             "outcomes": dict(DNB, Draw=3.0)}, MARGIN)
        self.assertIsNone(prob)
        self.assertEqual(reason, "partition_incomplete_or_extra")


class AdapterFeeds(unittest.TestCase):
    def test_ah_usable_false_still_feeds(self):
        rows = [row("e1", leg("Draw No Bet", "Home", "11", "draw_no_bet"),
                    leg("Asian Handicap", "Home (-1.5)", "16",
                        "asian_handicap", "hcp=-1.5"))]
        capture = block_rows("e1", "Draw No Bet", "11", "", DNB) + \
            block_rows("e1", "Asian Handicap", "16", "hcp=-1.5", AH,
                       usable=False)
        out = feeds(rows, capture)
        rep = out["report"]
        self.assertEqual(rep["explicit_ok"], 2)
        self.assertEqual(rep["usable_false_blocks_used"], 1)
        self.assertEqual(rep["usable_false_outcomes_in_used_blocks"], 2)
        shipped = [e for e in rep["entries"] if e["half"] == "shipped"][0]
        self.assertAlmostEqual(shipped["closing_implied_prob"],
                               devig_prob_points(AH, "Home (-1.5)"),
                               places=3)

    def test_excluded_usable_false_still_feeds(self):
        rows = [row("e1", leg("Excluded Goals", "5+", "x",
                              "excluded_goals"),
                    leg("Draw No Bet", "Home", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Excluded Goals", "x", "", EXCL,
                             usable=False) + \
            block_rows("e1", "Draw No Bet", "11", "", DNB)
        out = feeds(rows, capture)
        self.assertEqual(out["report"]["explicit_ok"], 2)
        self.assertEqual(out["report"]["by_method"]
                         ["excluded_sum_div_k_minus_1"], 1)

    def test_partial_dc_records_odds_prob_none(self):
        rows = [row("e1", leg("Double Chance", "Home or Draw", "10",
                              "double_chance"),
                    leg("Draw No Bet", "Home", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Double Chance", "10", "",
                             {"Home or Draw": 1.55,
                              "Draw or Away": 1.45}) + \
            block_rows("e1", "Draw No Bet", "11", "", DNB)
        out = feeds(rows, capture)
        entry = out["closing_feed"]["e1"][0]
        self.assertEqual(entry["explicit"]["Home or Draw"]
                         ["closing_odds"], 1.55)
        self.assertIsNone(entry["explicit"]["Home or Draw"]
                          ["closing_implied_prob"])
        self.assertEqual(out["report"]["explicit_miss"], 1)

    def test_post_kickoff_rejected_latest_pre_wins_adjacent(self):
        rows = [row("e1", leg("Draw No Bet", "Home", "11", "draw_no_bet"),
                    leg("Draw No Bet", "Away", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Draw No Bet", "11", "", DNB) + [
            cap("e1", "Draw No Bet", "11", "", "Home", 1.50,
                seen="2026-12-14T18:55:00+00:00",
                source="2026-12-15.jsonl"),  # adjacent file, later
            cap("e1", "Draw No Bet", "11", "", "Home", 9.99,
                seen="2026-12-14T19:05:00+00:00")]  # post-KO: reject
        out = feeds(rows, capture)
        home = [e for e in out["report"]["entries"]
                if e["outcome"] == "Home"][0]
        self.assertEqual(home["closing_odds"], 1.50)
        self.assertEqual(out["report"]
                         ["post_kickoff_or_bad_ts_rejected"], 1)

    def test_fallback_whole_block_when_primary_partial_no_mixing(self):
        rows = [row("e1", leg("Double Chance", "Home or Draw", "10",
                              "double_chance"),
                    leg("Draw No Bet", "Home", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Double Chance", "10", "",
                             {"Home or Draw": 1.55,
                              "Draw or Away": 1.45}) + \
            block_rows("e1", "Draw No Bet", "11", "", DNB)
        prices = {"prices": {"e1": [
            {"market": "Double Chance", "market_id": "10",
             "specifier": "", "outcome": o, "odds": odds,
             "retrieved_at": "2026-12-14T18:30:00+00:00",
             "kickoff_utc": KO, "usable": True}
            for o, odds in DC.items()]}}
        out = feeds(rows, capture, prices)
        dc = [e for e in out["report"]["entries"]
              if e["family"] == "double_chance"][0]
        self.assertEqual(dc["tier"], "closing_prices_t25_35")
        self.assertEqual(dc["closing_odds"], 1.12)  # fallback's, whole
        self.assertEqual(out["report"]["fallback_tier_used"], 1)

    def test_primary_wins_over_fallback_when_complete(self):
        rows = [row("e1", leg("Draw No Bet", "Home", "11", "draw_no_bet"),
                    leg("Draw No Bet", "Away", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Draw No Bet", "11", "", DNB)
        prices = {"prices": {"e1": [
            {"market": "Draw No Bet", "market_id": "11", "specifier": "",
             "outcome": o, "odds": 2.0,
             "retrieved_at": "2026-12-14T18:30:00+00:00",
             "kickoff_utc": KO, "usable": True} for o in DNB]}}
        out = feeds(rows, capture, prices)
        self.assertEqual(out["report"]["fallback_tier_used"], 0)
        self.assertEqual(out["report"]["by_tier"], {"jsonl_t20": 2})

    def test_id_mismatch_unique_name_fallback_keyed_by_leg(self):
        # Leg carries drifted id 59; capture block is id 10.
        rows = [row("e1", leg("Double Chance", "Home or Draw", "59",
                              "double_chance"),
                    leg("Draw No Bet", "Home", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Double Chance", "10", "", DC) + \
            block_rows("e1", "Draw No Bet", "11", "", DNB)
        out = feeds(rows, capture)
        dc_entry = [e for e in out["closing_feed"]["e1"]
                    if e["market_id"] == "59"][0]
        self.assertEqual(dc_entry["explicit"]["Home or Draw"]
                         ["source_market_id"], "10")
        self.assertEqual(out["report"]["name_fallback_used"], 1)
        self.assertEqual(out["report"]["explicit_ok"], 2)

    def test_name_ambiguous_is_miss(self):
        rows = [row("e1", leg("Double Chance", "Home or Draw", "59",
                              "double_chance"),
                    leg("Draw No Bet", "Home", "11", "draw_no_bet"))]
        capture = block_rows("e1", "Double Chance", "10", "", DC) + \
            block_rows("e1", "Double Chance", "77", "", DC) + \
            block_rows("e1", "Draw No Bet", "11", "", DNB)
        out = feeds(rows, capture)
        self.assertEqual(out["report"]["explicit_miss"], 1)
        self.assertTrue(any("ambiguous" in r for r in
                            out["report"]["miss_reasons"]))

    def test_scores_mapping(self):
        results = {"fixtures": [
            {"eventId": "a", "status": "Ended", "home_score": 2,
             "away_score": 1},
            {"eventId": "b", "status": "Ended", "home_score": 0,
             "away_score": 0},
            {"eventId": "c", "status": "Ended", "home_score": 1,
             "away_score": 1},
            {"eventId": "d", "status": "Void"},
            {"eventId": "e", "status": "Cancelled"},
            {"eventId": "f", "status": "Postponed"}],
            "disputed": ["b"], "deferred": [{"eventId": "c"}]}
        out = feeds([], [], results=results)
        self.assertEqual(out["results_feed"]["a"],
                         {"status": "finished", "home_goals": 2,
                          "away_goals": 1})
        self.assertEqual(out["results_feed"]["d"], {"status": "void"})
        for held in ("b", "c", "e", "f"):  # never inferred void
            self.assertNotIn(held, out["results_feed"])


class SettlerExplicit(unittest.TestCase):
    def _dc_row_and_feed(self):
        rows = [row("e1", leg("Double Chance", "Home or Draw", "10",
                              "double_chance"),
                    leg("Asian Handicap", "Home (-1.5)", "16",
                        "asian_handicap", "hcp=-1.5"))]
        capture = block_rows("e1", "Double Chance", "10", "", DC) + \
            block_rows("e1", "Asian Handicap", "16", "hcp=-1.5", AH,
                       usable=False)
        results = {"fixtures": [{"eventId": "e1", "status": "Ended",
                                 "home_score": 2, "away_score": 0}],
                   "disputed": [], "deferred": []}
        return rows, feeds(rows, capture, results=results)

    def test_end_to_end_dc_clv_not_fake(self):
        rows, out = self._dc_row_and_feed()
        settled, rep = settle_rows(rows, out["results_feed"],
                                   out["closing_feed"], "2026-12-16")
        s = settled[0]["settlement"]
        self.assertEqual(s["status"], "settled")
        self.assertEqual((s["blocked"]["result"],
                          s["shipped"]["result"]), ("win", "win"))
        self.assertGreater(s["blocked"]["closing_implied_prob"], 70)
        self.assertEqual(rep["explicit_used"], 2)
        self.assertEqual(rep["closing_missing"], [])

    def test_overlap_without_explicit_is_miss_never_devig(self):
        rows, _ = self._dc_row_and_feed()
        legacy_feed = {"e1": [
            {"market_id": "10", "specifier": "", "outcomes": DC},
            {"market_id": "16", "specifier": "hcp=-1.5",
             "outcomes": AH}]}
        settled, rep = settle_rows(
            rows, {"e1": {"status": "finished", "home_goals": 2,
                          "away_goals": 0}}, legacy_feed, "2026-12-16")
        s = settled[0]["settlement"]
        self.assertEqual(s["blocked"]["closing_odds"], 1.12)
        self.assertIsNone(s["blocked"]["closing_implied_prob"])
        self.assertEqual(rep["closing_missing"][0]["reason"],
                         "explicit_required_overlap")
        # Partition half still legacy-de-vigs.
        self.assertIsNotNone(s["shipped"]["closing_implied_prob"])

    def test_invalid_explicit_no_devig_fallback(self):
        rows, out = self._dc_row_and_feed()
        entry = out["closing_feed"]["e1"][0]
        entry["explicit"]["Home or Draw"]["method"] = "partition"
        settled, rep = settle_rows(rows, out["results_feed"],
                                   out["closing_feed"], "2026-12-16")
        s = settled[0]["settlement"]
        self.assertIsNone(s["blocked"]["closing_implied_prob"])
        self.assertEqual(rep["explicit_invalid"][0]["reason"],
                         "method_family_mismatch")

    def test_explicit_odds_mismatch_and_range_rejected(self):
        for mutate in ({"closing_odds": 9.99},
                       {"closing_implied_prob": 140.0}):
            rows, out = self._dc_row_and_feed()
            out["closing_feed"]["e1"][0]["explicit"][
                "Home or Draw"].update(mutate)
            settled, rep = settle_rows(rows, out["results_feed"],
                                       out["closing_feed"], "2026-12-16")
            self.assertIsNone(settled[0]["settlement"]["blocked"]
                              ["closing_implied_prob"])
            self.assertEqual(len(rep["explicit_invalid"]), 1)

    def test_explicit_suspect_above_raw_listed_not_rejected(self):
        rows, out = self._dc_row_and_feed()
        # Raw for 1.12 is 89.29; fair 95 = underround or error.
        out["closing_feed"]["e1"][0]["explicit"]["Home or Draw"][
            "closing_implied_prob"] = 95.0
        settled, rep = settle_rows(rows, out["results_feed"],
                                   out["closing_feed"], "2026-12-16")
        self.assertEqual(settled[0]["settlement"]["blocked"]
                         ["closing_implied_prob"], 95.0)
        self.assertEqual(len(rep["closing_suspects"]), 1)

    def test_goal_bounds_excluded_closing_recorded_result_pending(self):
        # Grader does not cover GB/Excluded yet: closing prob still
        # lands, row stays pending + ungradeable listed (fail-open).
        rows = [row("e1", leg("Goal Bounds", "1-3", "g", "goal_bounds"),
                    leg("Excluded Goals", "5+", "x", "excluded_goals"))]
        capture = block_rows("e1", "Goal Bounds", "g", "", GB) + \
            block_rows("e1", "Excluded Goals", "x", "", EXCL,
                       usable=False)
        results = {"fixtures": [{"eventId": "e1", "status": "Ended",
                                 "home_score": 2, "away_score": 1}],
                   "disputed": [], "deferred": []}
        out = feeds(rows, capture, results=results)
        settled, rep = settle_rows(rows, out["results_feed"],
                                   out["closing_feed"], "2026-12-16")
        s = settled[0]["settlement"]
        self.assertEqual(s["status"], "pending")
        self.assertGreater(s["blocked"]["closing_implied_prob"], 50)
        self.assertAlmostEqual(s["shipped"]["closing_implied_prob"],
                               88.8, delta=0.5)
        self.assertEqual(len(rep["ungradeable"]), 2)
        self.assertEqual(rep["closing_missing"], [])


class Loaders(unittest.TestCase):
    def test_jsonl_gz_and_bad_lines_fail_open(self):
        import gzip as gz
        import json as js
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            a = os.path.join(td, "2026-12-13.jsonl")
            b = os.path.join(td, "2026-12-14.jsonl.gz")
            with open(a, "w") as fh:
                fh.write(js.dumps(cap("e1", "Draw No Bet", "11", "",
                                      "Home", 1.10)) + "\nnot json\n")
            with gz.open(b, "wt") as fh:
                fh.write(js.dumps(cap("e1", "Draw No Bet", "11", "",
                                      "Away", 7.0)) + "\n")
            rows = list(load_capture_rows([a, b, a + ".missing"]))
            self.assertEqual(len(rows), 2)
            self.assertEqual({r["_source_file"] for r in rows},
                             {"2026-12-13.jsonl", "2026-12-14.jsonl.gz"})
            self.assertEqual(load_json(a + ".missing"), {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
