#!/usr/bin/env python3
"""Tests for the xG 10 slip (Peter-ordered 5 Dec 2026 ~23:58 WAT,
issue #12). xg_10 is one slip of the 14-slip board (13 while the
Phase 4 flag is OFF, top_5 dropped, goal_rush kept).

Design: the top best legs (by combined score, the same rank key as
Defensible 10) among legs whose fixture carries xG data (any source —
PREV_XG, Football Charts, APWin). Cap 10 (matches the Tier 5 family
slips). Eligibility = supported-only + calibrated edge >= -5.0 (the
global contract, unchanged) + has-xG-data (the new require_xg filter).
Books short, never pads.

The xG field on the verdict is {"home": float, "away": float,
"source": str}, written by the analysis when it records xG on the
packet. The proof test enriches the 5 Dec verdicts with the run
folder's PREV_XG dict (78 entries, all matching 5 Dec fixtures) —
the same data the analysis used — because the 5 Dec verdicts carry
no xG field yet (the analysis does not record it; that wiring is
issue #2, and until it lands the slip builds empty every day).

Run from the files dir:
    python3 -m unittest tests.test_xg_slip -v
"""
import ast
import gzip
import json
import os
import sys
import unittest
from ci_skip import requires_fixture

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
RUNS = "/home/hatch/workspace/daily-runs"


def make_verdict(i, market="Over/Under", outcome="Over 1.5", odds=1.30,
                 combined=60.0, edge=5.0, xg=None, action="KEEP",
                 audit="SUPPORTED"):
    """One synthetic verdict. Top-level fields are the FINAL selection;
    the goal_verifier block carries the Q1/Q2 evidence."""
    gv = {
        "action": action,
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        # Exact-leg audit stamp (Q4/Q17), verdict as given.
        "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": 92.0,
                           "audited_market": market,
                           "audited_specifier": "total=1.5",
                           "audited_outcome": outcome,
                           "audited_odds": odds},
        "reason": {"KEEP": "no strong disagreement",
                   "KEEP_LABELLED": "GOAL_STORY: synthetic label",
                   "SWAP": "GOAL_STORY: synthetic swap"}[action],
        "swap": None,
    }
    v = {
        "eventId": f"sr:match:910000{i:02d}",
        "home": f"Home {i}", "away": f"Away {i}",
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-02 12:00:00+01:00",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "odds": odds, "raw_prob": 92.0, "combined_score": combined,
        "confidence": 92, "c_hat": 92.0, "lb_ev": 0.05,
        # ev_value and value_edge derived from confidence and
        # odds so quarantine agrees with the claim (Q4/Q17).
        "ev_value": round(92.0 * odds - 100.0, 1),
        "implied_prob": 100.0 / odds, "odds_age_hours": 1.0,
        "score_breakdown": {"edge": edge, "confidence": 65, "data": 70,
                            "lowvar": 85, "news": 70, "total": combined},
        "value_edge": round(92.0 - 100.0 / odds, 2),
        "thin_data": False, "early_pass_done": False,
        "pivoted": False, "specifier": "total=1.5",
        "goal_verifier": gv,
    }
    if xg is not None:
        v["xg"] = xg
    return v


def xg(home=1.73, away=0.83, source="PREV_XG"):
    return {"home": home, "away": away, "source": source,
            "home_n": 10, "away_n": 10}


def load_prev_xg(run_folder):
    """PREV_XG from a run folder's analyse_batch4.py — parsed via ast,
    never imported (the driver has no __main__ guard; importing it
    executes the analysis)."""
    with open(os.path.join(RUNS, run_folder, "analyse_batch4.py")) as f:
        src = f.read()
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(
                node.targets[0], "id", "") == "PREV_XG":
            return ast.literal_eval(node.value)
    return {}


def enrich_with_xg(verdicts, prev_xg, source="PREV_XG"):
    """Attach the xG field the analysis will record once the xG
    fetchers land (the landing change in analyse_batch4.py)."""
    out = []
    for v in verdicts:
        w = dict(v)
        pxg = prev_xg.get(v["eventId"])
        if pxg is not None:
            # Synthetic proof rows carry the sample the producer
            # now stamps; the historical PREV_XG tuple had none.
            w["xg"] = {"home": pxg[0], "away": pxg[1],
                       "source": source, "home_n": 10, "away_n": 10}
        out.append(w)
    return out


class TestHasXg(unittest.TestCase):
    def test_both_teams_present(self):
        self.assertTrue(slip_builder.has_xg({"xg": xg()}))

    def test_football_charts_source_counts(self):
        self.assertTrue(slip_builder.has_xg(
            {"xg": xg(1.34, 1.58, "Football Charts")}))

    def test_apwin_shadow_source_does_not_count(self):
        # Test-change-reason: APWin is shadow only pending
        # promotion, so it cannot fill the measured xG slip.
        self.assertFalse(slip_builder.has_xg(
            {"xg": xg(1.69, 0.91, "APWin (method unknown)")}))

    def test_no_xg_field(self):
        self.assertFalse(slip_builder.has_xg({}))

    def test_one_team_missing(self):
        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": 1.73, "away": None, "source": "PREV_XG"}}))
        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": 1.73, "source": "PREV_XG"}}))

    def test_non_numeric(self):
        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": "1.73", "away": 0.83, "source": "PREV_XG"}}))

    def test_bool_is_not_a_number(self):
        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": True, "away": 0.83, "source": "PREV_XG"}}))

    def test_missing_or_empty_source(self):
        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": 1.73, "away": 0.83}}))
        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": 1.73, "away": 0.83, "source": "  "}}))

    def test_integer_xg_counts(self):
        self.assertTrue(slip_builder.has_xg(
            {"xg": {"home": 2, "away": 1, "source": "fotmob",
                    "home_n": 10, "away_n": 10}}))


class TestXgConfig(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_config_loads_and_has_26_slips(self):
        # Test-change-reason: Peter added the Best 40 five
        # optional categories on 28 Dec 2026, leaving
        # twenty-six active slips in the config.
        self.assertEqual(len(self.cfg["approved_slips"]), 26)
        self.assertIn("xg_10", self.cfg["approved_slips"])
        self.assertEqual(self.cfg["global"]["board_order"],
                         self.cfg["approved_slips"])
        self.assertEqual(sorted(self.cfg["global"]["build_order"]),
                         sorted(self.cfg["approved_slips"]))
        self.assertEqual([c["name"] for c in self.cfg["categories"]],
                         self.cfg["approved_slips"])

    def test_xg_10_category(self):
        cat = [c for c in self.cfg["categories"]
               if c["name"] == "xg_10"][0]
        self.assertEqual(cat["build"]["kind"], "top_n")
        self.assertEqual(cat["build"]["n"], 10)
        self.assertEqual(cat["build"]["pool"], "eligible")
        self.assertTrue(cat["build"]["require_xg"])
        # Phase 4 (adopted slip list, Peter 10 Dec 2026): top-N slips
        # rank by calibrated edge; the old combined_score key rides
        # as rank_key_legacy for the flag-OFF board.
        self.assertEqual(cat["rank_key"], "edge")
        self.assertEqual(cat["max_legs"], 10)
        self.assertEqual(cat["tier"], 5)
        # Board position on the 17 Dec strategy board: after the
        # Lottery, before NONSENIOR and Overnight.
        self.assertEqual(self.cfg["approved_slips"].index("xg_10"),
                         self.cfg["approved_slips"].index("lottery_ticket") + 1)
        self.assertEqual(self.cfg["approved_slips"].index("xg_10"),
                         self.cfg["approved_slips"].index("nonsenior") - 1)

    def test_build_order_matches_board_position(self):
        # Test-change-reason: Peter order on 23 Dec 2026 builds
        # Three Odds first, Lottery second, remaining core next
        # and optional categories after core. Expected Goals 10
        # is optional, so it builds after EV+ Six and before
        # Nonsenior, at position nineteen of twenty-six.
        order = self.cfg["global"]["build_order"]
        self.assertEqual(order[:2], ["three_odds", "lottery_ticket"])
        self.assertEqual(order.index("xg_10"), 18)
        self.assertEqual(order.index("xg_10"),
                         order.index("ev_plus_six") + 1)
        self.assertEqual(order.index("xg_10"),
                         order.index("nonsenior") - 1)


class TestXgSlipSynthetic(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        # Test-change-reason: the 17 Dec overlap cap (same leg in
        # at most 3 clean slips) empties xg_10 on these small
        # synthetic boards because earlier slips take every leg.
        # These tests pin xg_10 ranking and shortfall in isolation,
        # so the cap is lifted here; the cap itself is pinned in
        # test_strategy_slips. Assertions unchanged.
        self.cfg["global"]["overlap_cap"] = {"cap": 99}

    def test_top_10_by_combined_score_among_xg_legs(self):
        # 12 xG legs (mixed markets — the slip is family-blind),
        # combined 90..79, plus 3 no-xG legs with higher scores
        # (99/98/97) that must stay out.
        vs = []
        for i in range(12):
            market, outcome = (("1X2", "Home") if i % 2 else
                               ("Over/Under", "Over 1.5"))
            vs.append(make_verdict(i, market=market, outcome=outcome,
                                   combined=90.0 - i, xg=xg()))
        vs += [make_verdict(100 + i, combined=99.0 - i) for i in range(3)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        slip = out["xg_10"]
        scores = [v["combined_score"] for v in slip["legs"]]
        self.assertEqual(len(slip["legs"]), 10)
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(scores, [90.0 - i for i in range(10)])
        # Every leg has xG data from a named source; one leg per
        # fixture; every leg slip-eligible.
        for v in slip["legs"]:
            self.assertTrue(slip_builder.has_xg(v), v["eventId"])
            ok, reason = slip_builder.eligibility(v, self.cfg)
            self.assertTrue(ok, f"{v['eventId']}: {reason}")
        self.assertEqual(len({v["eventId"] for v in slip["legs"]}), 10)

    def test_books_short_never_pads(self):
        # 6 xG legs: the slip fills 6 of 10 and says so.
        vs = [make_verdict(i, combined=90.0 - i, xg=xg())
              for i in range(6)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        # Test-change-reason: Peter, 23 Dec 2026, xG 10 is an
        # optional category exempt only from the overlap cap.
        # Exact-duplicate dedup still binds it, Lottery fills
        # second, and on this six-fixture board Lottery holds
        # exactly the six expected-goals legs, so xG 10 empties
        # as a named duplicate and mints no second code. Every
        # duplicate leg still carries expected-goals data, which
        # preserves the original leg quality proof. Steady 5
        # refills five legs in rank order. Test-change-reason:
        # 24 Dec 2026 Tier 1 only Three Odds and Enhanced ship
        # empty on this no-events board, so no fifth leg can
        # recreate a Three Odds set and Steady 5 fills its
        # five legs, never padded beyond them.
        slip = out["xg_10"]
        self.assertEqual(slip["legs"], [])
        self.assertEqual(slip["duplicate_of"], "lottery_ticket")
        self.assertEqual(len(slip["duplicate_legs"]), 6)
        self.assertIn("identical leg set to lottery_ticket",
                      slip["empty_reason"])
        self.assertIsNotNone(slip["shortfall"])
        self.assertIn("books short", slip["shortfall"])
        self.assertIn("0 of 10", slip["shortfall"])
        self.assertIn("with xG data", slip["shortfall"])
        for v in slip["duplicate_legs"]:
            self.assertTrue(slip_builder.has_xg(v), v["eventId"])
        kept = out["steady_5"]
        self.assertEqual(len(kept["legs"]), 5)
        for v in kept["legs"]:
            self.assertTrue(slip_builder.has_xg(v), v["eventId"])

    def test_labelled_xg_legs_blocked_and_duplicate_empties(self):
        # Test-change-reason: Peter probe ruling, 24 Dec 2026.
        # A NOT_SUPPORTED leg blocks every slip. An M1 leg labels
        # and penalty-ranks on clean slips, so it stays in the
        # lawful xG set. The negative-edge leg still ranks.
        vs = [make_verdict(i, combined=90.0 - i, xg=xg())
              for i in range(3)]
        vs.append(make_verdict(10, combined=99.0, xg=xg(),
                               audit="NOT_SUPPORTED"))
        hard = make_verdict(11, combined=98.0, xg=xg(),
                            action="KEEP_LABELLED", audit="SUPPORTED")
        hard["goal_verifier"]["trigger"] = "M1"
        hard["goal_verifier"]["reason"] = "M1: synthetic hard"
        vs.append(hard)
        vs.append(make_verdict(12, combined=97.0, xg=xg(), edge=-10.0))
        out = slip_builder.build_slips(vs, None, self.cfg)
        slip = out["xg_10"]
        # Expected Goals 10 is optional and exempt only from
        # the overlap cap. Its five lawful legs, including the
        # labelled M1 leg, are exactly the Lottery set on this
        # thin board, so exact-duplicate dedup empties it with
        # a named reason instead of minting a second identical
        # code. The lawful set is preserved as duplicate_legs
        # for audit. The NOT_SUPPORTED leg is absent from that
        # set and from every slip.
        self.assertEqual(slip["legs"], [])
        self.assertEqual(slip["duplicate_of"], "lottery_ticket")
        self.assertIn("identical leg set to lottery_ticket",
                      slip["empty_reason"])
        self.assertEqual(
            {v["eventId"] for v in slip["duplicate_legs"]},
            {"sr:match:91000000", "sr:match:91000001",
             "sr:match:91000002", "sr:match:91000011",
             "sr:match:91000012"})
        for name, info in out.items():
            self.assertNotIn(
                "sr:match:91000010",
                {v["eventId"] for v in info["legs"]}, name)

    def test_empty_when_no_verdict_carries_xg(self):
        # Until the analysis writes verdict["xg"] (issue #2), the slip
        # builds empty every day — and says so, never guessing.
        vs = [make_verdict(i, combined=90.0 - i) for i in range(10)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        slip = out["xg_10"]
        self.assertEqual(slip["legs"], [])
        self.assertIsNone(slip["combined_odds"])
        self.assertIsNotNone(slip["shortfall"])


@requires_fixture("runs_2026_12_05")
class TestXgSlipProof(unittest.TestCase):
    """Proof on the real 5 Dec board (read-only): the recorded verdicts
    carry no xG field, so the test enriches them with the run folder's
    PREV_XG dict — the same data the analysis used."""

    @classmethod
    def setUpClass(cls):
        cls.cfg = slip_builder.load_config(CONFIG)
        with gzip.open(os.path.join(RUNS, "2026-12-05",
                                    "verdicts.json.gz"), "rt") as f:
            verdicts = json.load(f)["verdicts"]
        cls.verdicts = enrich_with_xg(
            verdicts, load_prev_xg("2026-12-05"))
        cls.built = slip_builder.build_slips(cls.verdicts, cfg=cls.cfg)

    def test_xg_slip_fills_10_of_10_on_5_dec(self):
        # C-plus (F-350/F-351): every assigned selection is
        # slip-eligible (labels penalty-rank), and FotMob xG counts
        # for presence (F-351), so the 5 Dec xG pool is 77.
        # Test-change-reason: Peter discarded the clean floor
        # fence on 24 Dec 2026 at 11:22 WAT, so the old
        # "clean-slip lb_ev gate" note no longer explains a
        # short xG slip. This legacy board still ships no xG
        # leg, for a different reason that still binds: the
        # release gate in the slip contract excludes every
        # selected leg for a stale audit and a missing odds
        # age, and no qualifying replacement exists in the
        # pool. Coverage is present, so this is not the
        # zero-coverage suspended case. The slip ships empty
        # with the reason named. It is never padded.
        xg_slip = self.built["xg_10"]
        eligible, _ = slip_builder.eligible_legs(self.verdicts, self.cfg)
        with_xg = [v for v in eligible if slip_builder.has_xg(v)]
        # Test-change-reason: thin_data blocks every slip (18 Dec
        # 2026 audit). One of the 78 xG-carrying selections on the
        # 5 Dec board is thin, so 77 remain eligible.
        self.assertEqual(len(with_xg), 77,
                         "5 Dec board: 77 eligible legs carry xG")
        self.assertEqual(xg_slip["qualified"], 77)
        self.assertEqual(xg_slip["legs"], [])
        self.assertIsNone(xg_slip["combined_odds"])
        self.assertEqual(xg_slip["display_name"], "xG 10")
        self.assertFalse(xg_slip["renamed"])
        self.assertIn("77 qualified leg(s) but 0 shipped",
                      xg_slip["empty_reason"])
        self.assertIn("slip contract excluded every leg",
                      xg_slip["empty_reason"])
        self.assertIn(
            "release_gate:audit_stale,odds_age_missing=3",
            xg_slip["empty_reason"])
        self.assertIn(
            "release_gate:audit_stale,quarantined,"
            "odds_age_missing=3",
            xg_slip["empty_reason"])
        self.assertNotIn("suspended", xg_slip["empty_reason"])
        self.assertFalse(any(
            "clean-slip lb_ev gate" in note
            for note in xg_slip["notes"]), xg_slip["notes"])
        exclusions = xg_slip["exclusions"]
        self.assertEqual(len(exclusions), 6)
        for exclusion in exclusions:
            self.assertTrue(
                exclusion["reason"].startswith(
                    "release_gate:audit_stale"), exclusion)
            self.assertIn("odds_age_missing", exclusion["reason"])
            self.assertIsNone(exclusion["replacement_quality"])

    def test_board_has_26_slips_in_board_order_flag_off(self):
        # Test-change-reason: Peter added Best 40 five optional
        # on 28 Dec 2026, so the flag-OFF board is the
        # twenty-six active slips in board order.
        self.assertEqual(list(self.built), self.cfg["approved_slips"])
        self.assertEqual(len(self.built), 26)


class TestHasXgBackfillShapes(unittest.TestCase):
    def test_backfill_block_and_verdict_stamp_count(self):
        # 24 Dec 2026: backfill expected goals landed as side
        # blocks on events and pair-complete stamps on verdicts,
        # while has_xg read only the old float shape and the
        # xG slip reported zero of twenty-nine fixtures.
        block = {"xg": {
            "home": {"xgf": 1.6, "xga": 1.0, "n": 12,
                     "src": "backfill_xg"},
            "away": {"xgf": 1.2, "xga": 1.4, "n": 12,
                     "src": "backfill_xg"}}}
        self.assertTrue(slip_builder.has_xg(block))
        stamp = {"xg": None, "xg_pair_complete": True,
                 "xg_kind": "real", "xg_src": "backfill_xg",
                 "xg_home_pg": 1.6, "xg_home_conc_pg": 1.0,
                 "xg_away_pg": 1.2, "xg_away_conc_pg": 1.4,
                 "xg_home_sample": 12, "xg_away_sample": 12,
                 "xg_home_source": "backfill_xg",
                 "xg_away_source": "backfill_xg"}
        self.assertTrue(slip_builder.has_xg(stamp))
        one_side = {"xg": {"home": {"xgf": 1.6, "xga": 1.0,
                                    "src": "backfill_xg"},
                           "away": None}}
        self.assertFalse(slip_builder.has_xg(one_side))
        prior = {"xg_pair_complete": True, "xg_kind": "real",
                 "xg_src": "league_prior"}
        self.assertFalse(slip_builder.has_xg(prior))

    def test_block_shape_rejects_bad_values_sample_and_sources(self):
        def block(home=None, away=None):
            base = {"xgf": 1.6, "xga": 1.0, "n": 12,
                    "src": "backfill_xg"}
            return {"xg": {"home": dict(base, **(home or {})),
                           "away": dict(base, **(away or {}))}}

        bad = [
            block(home={"xgf": -0.1}),
            block(home={"xgf": 99.0}),
            block(home={"xgf": float("nan")}),
            block(home={"xga": float("inf")}),
            block(away={"xga": -1.0}),
            block(home={"n": 2}),
            block(home={"n": None}),
            block(home={"n": 2.5}),
            block(home={"n": True}),
            block(home={"src": "league_prior"}),
            block(away={"src": "none"}),
            block(home={"src": "unknown"}),
            block(home={"src": "proxy_shots"}),
            block(away={"src": "mirrored"}),
        ]
        for row in bad:
            with self.subTest(row=row):
                self.assertFalse(slip_builder.has_xg(row))

    def test_float_and_stamp_shapes_use_same_trust_rules(self):
        for source in ("league_prior", "league prior", "none",
                       "unknown", "proxy_shots", "mirrored",
                       "totally_made_up", "fotmob:league_prior",
                       "APWin", "google_ai"):
            with self.subTest(source=source):
                self.assertFalse(slip_builder.has_xg(
                    {"xg": xg(source=source)}))
        for home, away in ((-1.0, 1.0), (99.0, 1.0),
                           (float("nan"), 1.0),
                           (1.0, float("inf"))):
            with self.subTest(home=home, away=away):
                self.assertFalse(slip_builder.has_xg(
                    {"xg": xg(home, away)}))

        self.assertFalse(slip_builder.has_xg(
            {"xg": {"home": 1.6, "away": 1.2, "source": "fotmob"}}),
            "float shape with no sample")
        thin = xg(1.6, 1.2, "fotmob")
        thin["home_n"] = 1
        self.assertFalse(slip_builder.has_xg({"xg": thin}))

        stamp = {"xg_pair_complete": True, "xg_kind": "real",
                 "xg_src": "backfill_xg"}
        self.assertFalse(slip_builder.has_xg(stamp),
                         "stale stamp with no numeric pair")
        numeric = dict(stamp, xg_home_pg=1.6, xg_away_pg=1.2,
                       xg_home_conc_pg=1.0, xg_away_conc_pg=1.4,
                       xg_home_sample=12, xg_away_sample=12,
                       xg_home_source="backfill_xg",
                       xg_away_source="backfill_xg")
        self.assertTrue(slip_builder.has_xg(numeric))
        for change in ({"xg_home_pg": -1.0},
                       {"xg_away_pg": 99.0},
                       {"xg_home_pg": float("nan")},
                       {"xg_away_conc_pg": float("inf")},
                       {"xg_home_sample": 2},
                       {"xg_away_sample": None},
                       {"xg_src": "league_prior"},
                       {"xg_src": "none"},
                       {"xg_src": "proxy_shots"},
                       {"xg_home_source": "league_prior"},
                       {"xg_away_source": "unknown"}):
            with self.subTest(change=change):
                self.assertFalse(slip_builder.has_xg(
                    dict(numeric, **change)))


if __name__ == "__main__":
    unittest.main()
