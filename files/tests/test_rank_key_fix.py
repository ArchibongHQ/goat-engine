#!/usr/bin/env python3
"""Failing-first tests: builder/checker rank-key agreement + coherence_gate
reason-code contract (14 Dec 2026).

Run: python3 -m unittest tests.test_rank_key_fix -v   (from files/)
"""
import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

from ci_skip import has_path, load_json_file  # noqa: E402
# No os.chdir(HERE): importing this module must not move the
# whole suite process into files/ (20 Dec 2026 suite
# investigation). Config reads resolve beside their script,
# and relative-path fallbacks in later tests must see the
# caller's cwd, not this module's.

import board_gate  # noqa: E402
import merge_early  # noqa: E402
import run_checklist as rc  # noqa: E402
import slip_builder as sb  # noqa: E402

CPLUS_CODES = {"kicked_off", "buffer", "no_markets", "srl",
               "no_data", "data_void"}


def verdict(eid, combined, *, penalty=0.0, family="btts", raw_edge=2.0,
            kickoff="2027-12-15 01:00:00+01:00"):  # future: gate reads now
    return {
        "eventId": eid, "home": "H" + eid[-1], "away": "A" + eid[-1],
        "league": "Test League", "kickoff_wat": kickoff,
        "verdict": "SELECTION", "market": "BTTS", "outcome": "Yes",
        "market_family": family, "odds": 1.9, "confidence": 60.0,
        "raw_prob": 55.0, "raw_edge": raw_edge, "value_edge": 4.0,
        "combined_score": combined,
        "combined_score_labelled": combined - penalty,
        "ranking_edge": combined - penalty,
        "ranking_penalty_pts": penalty,
        "gate_labels": ["negative_ev"] if penalty else [],
        "score_breakdown": {"edge": 50, "confidence": 60, "data": 70,
                            "lowvar": 50, "news": 50, "total": combined},
        "bookAs": {"market_name": "BTTS", "specifier": "",
                   "selection_desc": "Yes", "market_id": 1},
        "evaluated_families": {},
    }


class FlagsMixin:
    def set_flags(self, on):
        old = os.environ.get("GOAT_PHASE4_PRICE_BLIND_RANKING")
        if on:
            os.environ["GOAT_PHASE4_PRICE_BLIND_RANKING"] = "1"
        else:
            os.environ.pop("GOAT_PHASE4_PRICE_BLIND_RANKING", None)
        self.addCleanup(lambda: (os.environ.__setitem__(
            "GOAT_PHASE4_PRICE_BLIND_RANKING", old) if old is not None
            else os.environ.pop("GOAT_PHASE4_PRICE_BLIND_RANKING", None)))


class TestEarlyRankAgreement(FlagsMixin, unittest.TestCase):
    """merge_early must order Overnight/NONSENIOR by the shared
    category_rank_key the checker verifies with -- not combined_score."""

    def legs(self):
        # Labelled leg has the highest combined score; clean legs must
        # rank first under C-plus (penalty tier), whatever the flag.
        return [verdict("sr:match:1", 90.0, penalty=25.0),
                verdict("sr:match:2", 80.0),
                verdict("sr:match:3", 70.0)]

    def checker_keys(self, cat_name, legs, verdicts):
        cats, err = rc.load_slip_categories()
        self.assertIsNone(err)
        by = {v["eventId"]: v for v in verdicts}
        cat = cats[cat_name]
        return rc.slip_rank_keys(cat, rc.effective_rank_key(cat),
                                 legs, by)

    def test_flags_on_builder_order_passes_checker(self):
        self.set_flags(True)
        vs = self.legs()
        ranked = merge_early.ranked_verdicts("overnight", vs)
        self.assertEqual([v["eventId"] for v in ranked],
                         ["sr:match:2", "sr:match:3", "sr:match:1"])
        legs = [merge_early.leg(v) for v in ranked]
        keys = self.checker_keys("overnight", legs, vs)
        self.assertEqual(keys, sorted(keys))

    def test_flags_off_builder_order_passes_checker(self):
        # Legacy combined_score: builder final sort is labelled-score
        # order (slip_builder._rank_combined / category_rank_key);
        # checker must verify that same key, not plain combined.
        self.set_flags(False)
        vs = self.legs()
        ranked = merge_early.ranked_verdicts("overnight", vs)
        legs = [merge_early.leg(v) for v in ranked]
        keys = self.checker_keys("overnight", legs, vs)
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(ranked[-1]["eventId"], "sr:match:1")

    def test_family_haircut_swap_flags_on(self):
        # 14 Dec miniature: equal labelled score, corners haircut
        # (12.6) demotes below btts (1.0) under the checker key.
        self.set_flags(True)
        vs = [verdict("sr:match:1", 80.0, family="corners"),
              verdict("sr:match:2", 80.0, family="btts")]
        ranked = merge_early.ranked_verdicts("overnight", vs)
        self.assertEqual([v["eventId"] for v in ranked],
                         ["sr:match:2", "sr:match:1"])

    def test_order_only_same_legs_same_odds(self):
        self.set_flags(True)
        vs = self.legs()
        ranked = merge_early.ranked_verdicts("nonsenior", vs)
        self.assertEqual({v["eventId"] for v in ranked},
                         {v["eventId"] for v in vs})
        prod = lambda xs: round(__import__("math").prod(
            x["odds"] for x in xs), 6)
        self.assertEqual(prod(ranked), prod(vs))

    def test_evidence_13_14_dec_shared_key_passes_checker(self):
        # Real slips: pre-watcher order was combined-desc and failed
        # the flags-ON checker; shared-key order == watcher order.
        # Test-change-reason: 30 Dec 2026 skip-unskip exposure. The
        # watcher order is a 14 Dec artefact of the rank key then in
        # force; the shared builder and checker key has since gained
        # doctrine EV and later penalty tiers, so current shared-key
        # order legitimately differs from the historical watcher
        # order on 13 Dec Overnight. The contract pinned now is the
        # live one: pre-watcher order still fails the checker, the
        # current shared-key order passes it, and the leg set is
        # exactly the watcher's set, order only.
        self.set_flags(True)
        cats, err = rc.load_slip_categories()
        self.assertIsNone(err)
        for d in ("2026-12-13", "2026-12-14"):
            base = f"/home/hatch/workspace/daily-runs/{d}"
            pre = os.path.join(base, "early_slips.json.pre-watcher-sort-bak")
            evidence = [pre,
                        os.path.join(base, "early_verdicts.json"),
                        os.path.join(base, "early_slips.json")]
            if not all(has_path(p) for p in evidence):  # .json.gz counts
                self.skipTest(f"evidence absent under {base}")
            doc = load_json_file(pre)
            vd = load_json_file(os.path.join(base, "early_verdicts.json"))
            vs = vd["verdicts"] if isinstance(vd, dict) else vd
            by = {v["eventId"]: v for v in vs}
            watcher = load_json_file(os.path.join(base, "early_slips.json"))
            for slip, wslip in zip(doc["slips"], watcher["slips"]):
                legs = slip["legs"]
                if not legs:
                    continue
                cat = cats["overnight" if slip["name"] == "Overnight"
                           else "nonsenior"]
                keys = rc.slip_rank_keys(
                    cat, rc.effective_rank_key(cat), legs, by)
                self.assertNotEqual(keys, sorted(keys),
                                    f"{d} {slip['name']} should reproduce")
                shared = sorted(legs, key=lambda l: rc.category_rank_key(
                    cat, l, by.get(l["eventId"])))
                shared_keys = rc.slip_rank_keys(
                    cat, rc.effective_rank_key(cat), shared, by)
                self.assertEqual(shared_keys, sorted(shared_keys),
                                 f"{d} {slip['name']} shared-key order "
                                 "must pass the checker")
                self.assertEqual({l["eventId"] for l in shared},
                                 {l["eventId"] for l in wslip["legs"]},
                                 f"{d} {slip['name']} leg set must "
                                 "match the watcher set")


def no_data_verdict():
    v = verdict("sr:match:9", 50.0)
    v.update({"confidence": 55.0, "value_edge": -3.0, "raw_edge": -3.0,
              "ev_value": -5.0, "c_hat": 40.0, "score_breakdown": None,
              "story_data_100": None, "data_100": None,
              "combined_score_labelled": None, "ranking_edge": None,
              "ranking_penalty_pts": None, "gate_labels": []})
    return v


class TestCoherenceGateCode(unittest.TestCase):
    """C-plus contract: NO_BET only for kicked-off/buffer/no-markets/
    SRL/no-data/data-void (validate_board R21). A coherence-blocked
    fixture with no data must carry no_data, with the coherence
    cause preserved for audit -- never coherence_gate as the code."""

    def test_strip_path_maps_to_no_data(self):
        v = no_data_verdict()
        board_gate.apply_board_gate([v], {}, {}, early_exempt=False)
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertIn(v["no_bet_reason_code"], CPLUS_CODES)
        self.assertEqual(v["no_bet_reason_code"], "no_data")
        self.assertIn(v.get("gated_reason_code"),
                      ("coherence_gate", "data_honesty_gate"))

    def test_strip_path_coherence_exact_maps_to_no_markets(self):
        # 12 Dec shape: market gone, coherence violation on the stale
        # pick -- code must be the exception, cause kept for audit.
        v = verdict("sr:match:7", 60.0)
        v.update({"value_edge": -3.0, "raw_edge": -3.0, "ev_value": -5.0,
                  "c_hat": 40.0, "market": None})
        board_gate.apply_board_gate([v], {}, {}, early_exempt=False)
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "no_markets")
        self.assertEqual(v.get("gated_reason_code"), "coherence_gate")

    def test_upstream_no_bet_coherence_maps_to_exception(self):
        v = no_data_verdict()
        v.update({"verdict": "NO_BET", "market": None, "confidence": None,
                  "no_bet_reason_code": "coherence_gate",
                  "no_bet_reason": "coherence gate"})
        board_gate.apply_board_gate([v], {}, {}, early_exempt=False)
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertIn(v["no_bet_reason_code"], CPLUS_CODES)
        self.assertEqual(v.get("gated_reason_code"), "coherence_gate")

    def test_selection_with_data_stays_labelled_selection(self):
        # No behaviour change beyond the code: with data + markets a
        # coherence violation labels, never NO_BETs (F-348/C-plus).
        v = verdict("sr:match:8", 60.0)
        # Coherent maths, negative edge only: confidence = c_hat
        # and ev = 50 x 1.9 - 100 = -5. Probability-truth defects
        # (confidence/c_hat mismatch, ev off basis) are structural
        # since 15 Dec and must not ship labelled; this fixture
        # pins the label path, so it must not carry one.
        v.update({"value_edge": -3.0, "raw_edge": -3.0, "ev_value": -5.0,
                  "confidence": 50.0, "c_hat": 50.0})
        board_gate.apply_board_gate([v], {}, {}, early_exempt=False)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v.get("gate_labels"))
        self.assertIsNone(v.get("no_bet_reason_code"))


if __name__ == "__main__":
    unittest.main()
