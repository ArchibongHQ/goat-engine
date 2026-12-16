#!/usr/bin/env python3
"""D-23 — odds-target slips by story conviction + one-product rule.

Peter, 10 Dec 2026 ~15:43 WAT ("Adopt"): build the 100-odds and
1000-odds slips greedily by story conviction (data tier, story
strength, stats chance, edge) to first reach the target, never
padded, short ships with a reason; if the legs are the same as the
Top 20 slip, do not issue it as a second slip. The odds slips
themselves already existed — D-23 adopts the first-reach
construction and the dedup rule, and ties the rank key to the story
instead of only to price.

What this pins:
- the story-conviction ranker orders by the four-part tuple
  (data tier, story strength, stats chance, edge), price-blind;
  a leg without a conviction sorts last, never first, and keeps
  combined-score order among the unconvinced.
- first-reach stops the moment the band floor is first reached and
  books short with a reason when the pool exhausts below it — never
  padded, never trimmed to the ceiling.
- the composite (1000-odds) ranks its rest pool and its final
  display order by the same rank key.
- the dedup: when a slip's leg set equals an earlier slip's, only
  one is issued — the later one is emptied with duplicate_of,
  duplicate_legs and a "not booked separately" note. (GOAT AI has
  no Top 20 slip — that is ORACLE's product; the GOAT AI analogue
  is the lottery ticket, top 40. The dedup is set-based, so it
  fires against whichever slip holds the same legs first in board
  order.)
- the config rank keys are story_conviction, and the validator
  accepts them.
- coverage is reported on the slip, never silent: no story verdicts
  -> "story conviction unavailable"; partial coverage -> the
  count of legs without one.

Run from files/tests: python3 -m unittest test_d23_odds_target -v
"""
import math
import os
import sys
import unittest
import unittest.mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
RUN_10DEC = os.path.expanduser("~/workspace/daily-runs/2026-12-10")


def leg(eid, score=70.0, odds=2.0, raw_prob=80.0, edge=10.0,
        market="Over/Under", outcome="Over 1.5", kickoff="2026-12-10 16:00:00+01:00"):
    return {"eventId": eid, "market": market, "outcome": outcome,
            "odds": odds, "combined_score": score, "raw_prob": raw_prob,
            "value_edge": edge, "c_hat": 92.0, "confidence": 92.0, "lb_ev": 0.05,
            "ev_value": round(92.0 * odds - 100.0, 1), # ev_value stamp: clean gate needs point EV > 0 (16 Dec soften)
            "score_breakdown": {"confidence": 70.0, "data": 70.0,
                                "edge": edge, "lowvar": 70.0,
                                "news": 70.0},
            "kickoff_wat": kickoff}


def eligible_leg(eid, score=70.0, odds=1.5, raw_prob=80.0, edge=10.0,
                 kickoff="2026-12-10 16:00:00+01:00"):
    """A verdict that passes the slip-eligibility contract: SELECTION,
    KEEP with a SUPPORTED audit, no story block, no cut family,
    calibrated edge above the -5 floor."""
    v = leg(eid, score=score, odds=odds, raw_prob=raw_prob, edge=edge,
            kickoff=kickoff)
    v["verdict"] = "SELECTION"
    v["market_family"] = "goals"
    v["goal_verifier"] = {"action": "KEEP",
                          "evidence_audit": {"verdict": "SUPPORTED"}}
    return v


def story(eid, data_100, story_name, strength):
    return {"eventId": eid, "data_100": data_100, "story": story_name,
            "story_scores": {story_name: {"strength": strength,
                                          "score": strength / 2.0}},
            "selection": {"p_stats": 0.8, "final_p": 0.8, "ev": 0.1,
                          "raw_edge_pts": 10.0,
                          "score": {"data_100": data_100}}}


def prod(legs):
    return round(math.prod(float(v["odds"]) for v in legs), 6)


class TestStoryConvictionRanker(unittest.TestCase):
    def test_orders_by_conviction_tuple(self):
        a = leg("sr:match:a", score=50.0, odds=1.20)
        b = leg("sr:match:b", score=99.0, odds=9.00)
        c = leg("sr:match:c", score=60.0, odds=1.50)
        a["story_conviction"] = (90.0, 0.9, 0.85, 12.0)
        b["story_conviction"] = (90.0, 0.9, 0.85, 5.0)
        c["story_conviction"] = (80.0, 1.0, 0.99, 40.0)
        # Data tier first: a and b (90) beat c (80) despite c's
        # perfect strength and edge. Between a and b the edge decides.
        # Combined score (b 99, c 60, a 50) and odds (b 9.00) agree
        # on the opposite order — the conviction wins over both.
        # Doctrine EV ranking (14 Dec) ranks ahead of conviction when
        # on; pin the conviction tuple itself with EV rank killed.
        # The EV-on order is pinned in test_doctrine_audit.
        with unittest.mock.patch.dict(
                os.environ, {"GOAT_DOCTRINE_EV_RANK": "0"}):
            ranked = slip_builder._rank_story_conviction([c, b, a])
        self.assertEqual([v["eventId"] for v in ranked],
                         ["sr:match:a", "sr:match:b", "sr:match:c"])

    def test_price_blind_same_conviction_different_odds(self):
        cheap = leg("sr:match:cheap", score=50.0, odds=1.05,
                    kickoff="2026-12-10 15:00:00+01:00")
        pricey = leg("sr:match:pricey", score=99.0, odds=10.00,
                     kickoff="2026-12-10 16:00:00+01:00")
        for v in (cheap, pricey):
            v["story_conviction"] = (85.0, 0.8, 0.8, 10.0)
        # Same conviction: the earlier kickoff leads, whatever the
        # price or the combined score says -- price-blind within the
        # conviction ranker. Doctrine EV ranking deliberately breaks
        # price-blindness when on (pinned in test_doctrine_audit), so
        # kill it here to pin the ranker contract itself.
        with unittest.mock.patch.dict(
                os.environ, {"GOAT_DOCTRINE_EV_RANK": "0"}):
            ranked = slip_builder._rank_story_conviction([pricey, cheap])
        self.assertEqual([v["eventId"] for v in ranked],
                         ["sr:match:cheap", "sr:match:pricey"])

    def test_no_conviction_sorts_last_by_combined_score(self):
        conv = leg("sr:match:conv", score=40.0, odds=2.0)
        conv["story_conviction"] = (50.0, 0.5, 0.5, 1.0)
        high = leg("sr:match:high", score=95.0, odds=2.0)
        low = leg("sr:match:low", score=60.0, odds=2.0)
        ranked = slip_builder._rank_story_conviction([high, low, conv])
        # Missing is never zero, never first: the convicted leg leads
        # even at the weakest conviction, and the unconvinced keep
        # combined-score order among themselves.
        self.assertEqual([v["eventId"] for v in ranked],
                         ["sr:match:conv", "sr:match:high",
                          "sr:match:low"])

    def test_ranker_registered_under_story_conviction(self):
        self.assertIs(slip_builder.RANKERS["story_conviction"],
                      slip_builder._rank_story_conviction)
        self.assertIn("story_conviction", slip_builder.VALID_RANK_KEYS)


class TestAttachStoryConviction(unittest.TestCase):
    def test_forms_tuple_from_story_and_leg(self):
        v = leg("sr:match:a", score=70.0, odds=2.0, raw_prob=82.0,
                edge=14.0)
        sv = {"sr:match:a": story("sr:match:a", 78.0, "goals_rush", 0.85)}
        n_with, n_total = slip_builder.attach_story_conviction([v], sv)
        self.assertEqual((n_with, n_total), (1, 1))
        self.assertEqual(v["story_conviction"], (78.0, 0.85, 0.82, 14.0))

    def test_accepts_verdicts_doc_list_and_path(self):
        v1 = leg("sr:match:a", raw_prob=80.0, edge=10.0)
        v2 = leg("sr:match:b", raw_prob=80.0, edge=10.0)
        doc = {"verdicts": [story("sr:match:a", 80.0, "s", 0.7)]}
        n_with, _ = slip_builder.attach_story_conviction([v1], doc)
        self.assertEqual(n_with, 1)
        mapping = {"sr:match:b": story("sr:match:b", 80.0, "s", 0.7)}
        n_with, _ = slip_builder.attach_story_conviction([v2], mapping)
        self.assertEqual(n_with, 1)

    def test_missing_story_means_no_conviction_never_zero(self):
        v = leg("sr:match:a", raw_prob=80.0, edge=10.0)
        n_with, n_total = slip_builder.attach_story_conviction([v], {})
        self.assertEqual((n_with, n_total), (0, 1))
        self.assertNotIn("story_conviction", v)
        # None input is a fail-open no-op, not an exception.
        n_with, n_total = slip_builder.attach_story_conviction([v], None)
        self.assertEqual((n_with, n_total), (0, 1))

    def test_incomplete_conviction_is_no_conviction(self):
        # No data tier anywhere: not a zero-tier conviction.
        v = leg("sr:match:a", raw_prob=80.0, edge=10.0)
        sv = {"sr:match:a": {"eventId": "sr:match:a", "story": "s",
                             "story_scores": {"s": {"strength": 0.9}}}}
        n_with, _ = slip_builder.attach_story_conviction([v], sv)
        self.assertEqual(n_with, 0)
        self.assertNotIn("story_conviction", v)
        # No stats chance on the leg: no conviction either.
        v2 = leg("sr:match:b", raw_prob=80.0, edge=10.0)
        del v2["raw_prob"]
        sv2 = {"sr:match:b": story("sr:match:b", 80.0, "s", 0.9)}
        n_with, _ = slip_builder.attach_story_conviction([v2], sv2)
        self.assertEqual(n_with, 0)

    def test_edge_falls_back_to_value_edge(self):
        v = leg("sr:match:a", raw_prob=80.0, edge=10.0)
        del v["score_breakdown"]["edge"]
        sv = {"sr:match:a": story("sr:match:a", 80.0, "s", 0.7)}
        n_with, _ = slip_builder.attach_story_conviction([v], sv)
        self.assertEqual(n_with, 1)
        self.assertEqual(v["story_conviction"][3], 10.0)


class TestFirstReach(unittest.TestCase):
    CAT = {"build": {"floor": 80, "ceiling": 125, "cap": 40},
           "rank_key": "story_conviction"}

    def _pool(self):
        # Conviction order a > b > c; combined-score order is the
        # reverse (c 99, b 60, a 50). Every leg is odds 10.00, so the
        # floor is first reached at exactly two legs.
        legs = [leg("sr:match:a", score=50.0, odds=10.0),
                leg("sr:match:b", score=60.0, odds=10.0),
                leg("sr:match:c", score=99.0, odds=10.0)]
        for v, conv in zip(legs, [(90.0, 0.9, 0.8, 10.0),
                                   (80.0, 0.9, 0.8, 10.0),
                                   (70.0, 0.9, 0.8, 10.0)]):
            v["story_conviction"] = conv
        return legs

    def test_stops_at_first_reach_in_conviction_order(self):
        legs, qualified, shortfall, _ = slip_builder._build_first_reach(
            self.CAT, self._pool())
        self.assertEqual([v["eventId"] for v in legs],
                         ["sr:match:a", "sr:match:b"])
        self.assertEqual(prod(legs), 100.0)
        self.assertIsNone(shortfall)

    def test_never_pads_books_short_with_reason(self):
        pool = [leg("sr:match:a", score=90.0, odds=1.01),
                leg("sr:match:b", score=80.0, odds=1.01)]
        for v in pool:
            v["story_conviction"] = (90.0, 0.9, 0.8, 10.0)
        legs, qualified, shortfall, _ = slip_builder._build_first_reach(
            self.CAT, pool)
        # The whole pool is taken (2 legs) and the slip still ships:
        # short, with the reason on it — never padded with a weak leg.
        self.assertEqual(len(legs), 2)
        self.assertLess(prod(legs), 80)
        self.assertIn("books short", shortfall)
        self.assertIn("band floor not reached", shortfall)

    def test_empty_pool_is_empty_with_reason(self):
        legs, _, shortfall, _ = slip_builder._build_first_reach(
            self.CAT, [])
        self.assertEqual(legs, [])
        self.assertIn("empty", shortfall)

    def test_no_rank_key_keeps_combined_score_order(self):
        # A category without rank_key (e.g. a synthetic test cat)
        # still builds, in combined-score order.
        cat = {"build": {"floor": 80, "ceiling": 125, "cap": 40}}
        pool = [leg("sr:match:a", score=50.0, odds=10.0),
                leg("sr:match:b", score=99.0, odds=10.0)]
        legs, _, _, _ = slip_builder._build_first_reach(cat, pool)
        self.assertEqual([v["eventId"] for v in legs],
                         ["sr:match:b", "sr:match:a"])


class TestCompositeConviction(unittest.TestCase):
    def test_rest_and_display_order_follow_conviction(self):
        # Base: 2 legs at 1.10 (product 1.21). Rest: three legs whose
        # conviction order (r1 > r2 > r3) is the reverse of their
        # combined-score order (r3 99 > r2 80 > r1 50). Floor 800 is
        # unreachable here (the point is the ORDER, not the reach):
        # every rest leg is taken, and the finished composite is
        # re-ranked by conviction, strongest first.
        base = [leg("sr:match:base1", score=60.0, odds=1.10),
                leg("sr:match:base2", score=55.0, odds=1.10)]
        rest = [leg("sr:match:r1", score=50.0, odds=2.0),
                leg("sr:match:r2", score=80.0, odds=2.0),
                leg("sr:match:r3", score=99.0, odds=2.0)]
        for v, conv in zip(base + rest,
                           [(60.0, 0.6, 0.7, 5.0), (55.0, 0.6, 0.7, 5.0),
                            (90.0, 0.9, 0.8, 10.0), (80.0, 0.8, 0.8, 10.0),
                            (70.0, 0.7, 0.8, 10.0)]):
            v["story_conviction"] = conv
        cat = {"build": {"floor": 800, "ceiling": 1250, "cap": 40,
                         "base_slips": ["three_odds", "hundred_odds"]},
               "rank_key": "story_conviction"}
        built = {"three_odds": {"legs": []},
                 "hundred_odds": {"legs": list(base)}}
        legs, _, shortfall, _ = slip_builder._build_composite(
            cat, built, list(rest), {})
        self.assertEqual([v["eventId"] for v in legs],
                         ["sr:match:r1", "sr:match:r2", "sr:match:r3",
                          "sr:match:base1", "sr:match:base2"])
        self.assertEqual({v["eventId"] for v in legs},
                         {v["eventId"] for v in base + rest})
        self.assertIn("band floor not reached", shortfall or "")


class TestDedup(unittest.TestCase):
    def test_lottery_vs_hundred_unit(self):
        # The named D-23 case, at unit level: the 100-odds slip holds
        # exactly the lottery ticket's legs (different order — the
        # dedup is order-insensitive). Only one product is issued.
        legs = [leg("sr:match:%d" % i, score=90.0 - i, odds=1.5)
                for i in range(5)]
        other = [leg("sr:match:other", score=50.0, odds=2.0)]
        built = {"lottery_ticket": {"legs": list(legs),
                                    "combined_odds": prod(legs),
                                    "notes": [], "category": {}},
                 "hundred_odds": {"legs": list(reversed(legs)),
                                  "combined_odds": prod(legs),
                                  "notes": [], "category": {}},
                 "defensible_10": {"legs": list(other),
                                   "combined_odds": 2.0,
                                   "notes": [], "category": {}}}
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(dups, [("hundred_odds", "lottery_ticket")])
        self.assertEqual(built["lottery_ticket"]["legs"], legs)
        self.assertEqual(built["hundred_odds"]["legs"], [])
        self.assertEqual(built["hundred_odds"]["duplicate_of"],
                         "lottery_ticket")
        # duplicate_legs keeps the slip's own leg order (here the
        # reversed order it was built in) — the SET is what matches.
        self.assertEqual({v["eventId"] for v in
                          built["hundred_odds"]["duplicate_legs"]},
                         {v["eventId"] for v in legs})
        self.assertIn("Identical to lottery_ticket — not booked "
                      "separately",
                      built["hundred_odds"]["notes"])
        self.assertIsNone(built["hundred_odds"]["combined_odds"])
        # The unrelated slip is untouched.
        self.assertEqual(built["defensible_10"]["legs"], other)

    def test_subset_is_not_a_duplicate(self):
        legs = [leg("sr:match:%d" % i, score=90.0 - i, odds=1.5)
                for i in range(5)]
        built = {"lottery_ticket": {"legs": list(legs),
                                    "combined_odds": prod(legs),
                                    "notes": [], "category": {}},
                 "hundred_odds": {"legs": legs[:3],
                                  "combined_odds": prod(legs[:3]),
                                  "notes": [], "category": {}}}
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(dups, [])
        self.assertEqual(len(built["hundred_odds"]["legs"]), 3)

    def test_end_to_end_hundred_suppressed_when_it_equals_a_slip(self):
        # Five eligible legs at 1.50: every accumulate/top_n slip
        # takes all five (product 7.59, far below every floor), so
        # the 100-odds first-reach over the lottery legs takes the
        # same five. Exactly one slip may carry that leg set.
        #
        # Precedence is board (approved) order, per the decided
        # Opp-1 option b: the dedup runs on the output dict, which
        # is ordered by approved_slips, not by build_order — so the
        # 100-odds slip (approved #2) keeps the set and the lottery
        # ticket (approved #4) is the one not issued a second time.
        # The same precedence pins the 2 Dec triple (thousand_odds
        # keeps over lottery_ticket / twenty_thousand_odds).
        verdicts = [eligible_leg("sr:match:%d" % i, score=90.0 - i,
                                 odds=1.5,
                                 kickoff="2026-12-10 1%d:00:00+01:00" % i)
                    for i in range(5)]
        sv = {v["eventId"]: story(v["eventId"], 80.0 - i, "s", 0.9)
              for i, v in enumerate(verdicts)}
        cfg = slip_builder.load_config(CONFIG)
        built = slip_builder.build_slips(verdicts, cfg=cfg,
                                         story_verdicts=sv)
        hundred = built["hundred_odds"]
        ticket = built["lottery_ticket"]
        self.assertEqual(len(hundred["legs"]), 5)
        self.assertEqual(ticket["legs"], [])
        self.assertEqual(ticket.get("duplicate_of"), "hundred_odds")
        self.assertEqual(len(ticket["duplicate_legs"]), 5)
        self.assertTrue(any("not booked separately" in n
                            for n in ticket["notes"]))
        key = slip_builder._slip_leg_set(hundred["legs"])
        holders = [name for name, info in built.items()
                   if info.get("legs")
                   and slip_builder._slip_leg_set(info["legs"]) == key]
        # Defensible is a keep-legs product (F-342 treatment,
        # C-plus): it books the same set under its own category;
        # generic duplicates (lottery) still dedup.
        self.assertEqual(holders, ["hundred_odds", "defensible_10"])


class TestConfigAndCoverage(unittest.TestCase):
    def test_odds_slips_rank_by_story_conviction(self):
        cfg = slip_builder.load_config(CONFIG)
        cats = {c["name"]: c for c in cfg["categories"]}
        self.assertEqual(cats["hundred_odds"]["rank_key"],
                         "story_conviction")
        self.assertEqual(cats["thousand_odds"]["rank_key"],
                         "story_conviction")
        self.assertEqual(cfg["version"], "slips_config 2.6 (C-plus F-350)")
        # The stale "Hard cap 25 legs" note on the 1000-odds slip is
        # corrected: the build cap is 40.
        self.assertIn("Hard cap 40 legs",
                      cats["thousand_odds"]["note"])
        self.assertNotIn("25 legs", cats["thousand_odds"]["note"])

    def test_coverage_note_when_no_story_verdicts(self):
        verdicts = [eligible_leg("sr:match:%d" % i, score=90.0 - i,
                                 odds=1.5) for i in range(3)]
        cfg = slip_builder.load_config(CONFIG)
        built = slip_builder.build_slips(verdicts, cfg=cfg,
                                         story_verdicts=None)
        for name in ("hundred_odds", "thousand_odds"):
            self.assertTrue(
                any("story conviction unavailable" in n
                    for n in built[name]["notes"]),
                "%s carries no unavailable-conviction note" % name)

    def test_coverage_note_when_partial(self):
        verdicts = [eligible_leg("sr:match:%d" % i, score=90.0 - i,
                                 odds=1.5) for i in range(5)]
        sv = {verdicts[0]["eventId"]: story(verdicts[0]["eventId"],
                                            80.0, "s", 0.9),
              verdicts[1]["eventId"]: story(verdicts[1]["eventId"],
                                            80.0, "s", 0.9),
              verdicts[2]["eventId"]: story(verdicts[2]["eventId"],
                                            80.0, "s", 0.9)}
        cfg = slip_builder.load_config(CONFIG)
        built = slip_builder.build_slips(verdicts, cfg=cfg,
                                         story_verdicts=sv)
        for name in ("hundred_odds", "thousand_odds"):
            self.assertTrue(
                any("story conviction on 3/5 eligible legs" in n
                    for n in built[name]["notes"]),
                "%s carries no partial-coverage note" % name)

    def test_no_coverage_note_when_fully_covered(self):
        verdicts = [eligible_leg("sr:match:%d" % i, score=90.0 - i,
                                 odds=1.5) for i in range(3)]
        sv = {v["eventId"]: story(v["eventId"], 80.0, "s", 0.9)
              for v in verdicts}
        cfg = slip_builder.load_config(CONFIG)
        built = slip_builder.build_slips(verdicts, cfg=cfg,
                                         story_verdicts=sv)
        for name in ("hundred_odds", "thousand_odds"):
            self.assertFalse(
                any("story conviction" in n
                    for n in built[name]["notes"]),
                "%s carries a coverage note on a fully-covered board"
                % name)


@unittest.skipUnless(
    os.path.exists(os.path.join(RUN_10DEC, "verdicts.json"))
    and os.path.exists(os.path.join(RUN_10DEC, "story_verdicts.json")),
    "10 Dec run folder not present")
class TestRealData10Dec(unittest.TestCase):
    def test_hundred_and_thousand_ordered_by_conviction(self):
        import json
        with open(os.path.join(RUN_10DEC, "verdicts.json"),
                  encoding="utf-8") as f:
            verdicts = json.load(f)["verdicts"]
        cfg = slip_builder.load_config(CONFIG)
        built = slip_builder.build_slips(
            verdicts, cfg=cfg,
            story_verdicts=os.path.join(RUN_10DEC,
                                        "story_verdicts.json"))
        for name in ("hundred_odds", "thousand_odds"):
            legs = built[name]["legs"]
            self.assertTrue(legs, "%s built no legs on real data" % name)
            convs = [slip_builder._story_conviction_key(v) for v in legs]
            convicted = [c for c in convs if c is not None]
            # Convicted legs first, in non-increasing tuple order.
            self.assertEqual(convicted, sorted(convicted, reverse=True),
                             "%s is not conviction-ordered" % name)
            # No unconvicted leg ahead of a convicted one.
            seen_gap = False
            for c in convs:
                if c is None:
                    seen_gap = True
                elif seen_gap:
                    self.fail("%s: a convicted leg follows an "
                              "unconvicted one" % name)
            # The coverage note matches the real coverage.
            _vs = [slip_builder.haircut_copy(v) for v in verdicts]
            slip_builder.attach_story_conviction(
                [v for v in _vs if v.get("verdict") == "SELECTION"],
                os.path.join(RUN_10DEC, "story_verdicts.json"))
            eligible, _ = slip_builder.eligible_legs(_vs, cfg)  # F-333
            n_with = sum(
                1 for v in eligible
                if slip_builder._story_conviction_key(v) is not None)
            if n_with < len(eligible):
                self.assertTrue(
                    any("story conviction on %d/%d" % (n_with,
                                                       len(eligible)) in n
                        for n in built[name]["notes"]),
                    "%s: coverage note missing for %d/%d"
                    % (name, n_with, len(eligible)))
        # One product: no two issued slips share the same leg set.
        seen = {}
        for name, info in built.items():
            legs = info.get("legs") or []
            if not legs:
                continue
            key = slip_builder._slip_leg_set(legs)
            self.assertNotIn(key, seen,
                             "%s duplicates %s" % (name, seen.get(key)))
            seen[key] = name


@unittest.skipUnless(
    os.path.exists(os.path.join(RUN_10DEC, "verdicts.json"))
    and os.path.exists(os.path.join(RUN_10DEC, "story_verdicts.json")),
    "10 Dec run folder not present")
class TestDriverWiring(unittest.TestCase):
    """The two callers pass the same story verdicts, so the report
    and the booker build the same odds slips leg-for-leg."""

    def _load(self):
        import json
        with open(os.path.join(RUN_10DEC, "verdicts.json"),
                  encoding="utf-8") as f:
            vdata = json.load(f)
        with open(os.path.join(RUN_10DEC, "story_verdicts.json"),
                  encoding="utf-8") as f:
            sv_doc = json.load(f)
        return vdata["verdicts"], vdata, sv_doc

    def test_report_driver_carries_conviction_into_display_legs(self):
        import build_report
        verdicts, vdata, _ = self._load()
        slips = build_report.build_slips(
            verdicts, vdata,
            story_verdicts=os.path.join(RUN_10DEC,
                                        "story_verdicts.json"))
        by = {s["name"]: s for s in slips}
        for name in ("100 odds", "1000 odds"):
            legs = by[name]["legs"]
            self.assertTrue(legs, "%s built no legs" % name)
            convs = [tuple(v["story_conviction"])
                     for v in legs if v.get("story_conviction")]
            self.assertEqual(len(convs), len(legs),
                             "%s: a display leg lost its conviction"
                             % name)
            self.assertEqual(convs, sorted(convs, reverse=True),
                             "%s display legs are not conviction-ordered"
                             % name)

    def test_booker_reproduces_report_odds_slips(self):
        import build_report
        import importlib.util
        # Load the booker by explicit path, not by bare import: the
        # live files dir carries a stale 2 Dec run-folder copy of
        # book_main_slips.py, and test_booking_driver puts run-folder
        # first on sys.path — a bare import in the same process would
        # resolve to that copy (no story_verdicts parameter) once the
        # booking-driver tests have run.
        spec = importlib.util.spec_from_file_location(
            "book_main_slips_live",
            os.path.join(STAGE, "book_main_slips.py"))
        book_main_slips = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(book_main_slips)
        verdicts, vdata, sv_doc = self._load()
        cfg = slip_builder.load_config(CONFIG)
        slips = build_report.build_slips(
            verdicts, vdata,
            story_verdicts=os.path.join(RUN_10DEC,
                                        "story_verdicts.json"))
        by = {s["name"]: s for s in slips}
        cats, _, _ = book_main_slips.categories(
            verdicts, vdata, cfg, story_verdicts=sv_doc)
        # The booker's rebuild must reproduce slips.json leg-for-leg,
        # so it must read the same story verdicts as the report.
        self.assertEqual(
            [v["eventId"] for v in cats["hundred_odds"]],
            [v["eventId"] for v in by["100 odds"]["legs"]])
        self.assertEqual(
            [v["eventId"] for v in cats["thousand_odds"]],
            [v["eventId"] for v in by["1000 odds"]["legs"]])


if __name__ == "__main__":
    unittest.main()
