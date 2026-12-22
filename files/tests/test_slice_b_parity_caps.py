"""Slice B items 3+5 (16 Dec 2026): backfill/themed parity and
post-backfill slip-gate caps must hold on EVERY path that can put a
leg on a slip, not only the paths slice 2/3 first wired.

Item 3 gaps pinned here: a failing parity record was ignored when
sourced_from was absent / family_final_selection / an unknown
source; an unknown sourced_from needed no parity at all; a backfill
pool leg with no verdict shipped; is_verdict_leg accepted a
different specifier when market+outcome text matched.

Item 5 gaps pinned here: enforce_post_backfill removed legs in one
pass, so band-ceiling / overfill removals re-broke the family and
handicap caps and the slip shipped with gate ok=False; duplicate
fixtures were flagged but never removed; legs with no market_family
evaded the family cap and themed definition; refill_slip (the
mint-time backfill, which runs AFTER the post-backfill gate) added
legs with no family/handicap cap check at all.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import leg_parity as lp  # noqa: E402
import run_checklist  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))


def leg(eid, odds=1.25, family="totals", market="Over/Under",
        outcome="Over 1.5", **kw):
    # Confidence follows the price, eight points over the raw
    # implied chance and capped, so a long price is not an
    # incoherent 88 percent claim. A caller confidence wins.
    conf0 = float(kw.get("confidence") or
                  min(92.0, round(100.0 / odds + 8.0, 2)))
    d = {"eventId": eid, "home": f"H{eid}", "away": f"A{eid}",
         "market": market, "market_family": family,
         "market_id": "18", "specifier": "total=1.5",
         "outcome": outcome, "odds": odds,
         "kickoff_wat": "2099-01-01T00:00:00Z",
         "c_hat": conf0, "confidence": conf0,
         "confidence_calibrated": conf0,
         "story_pick": {"market": market, "outcome": outcome},
         "story_disagrees": False,
         "lb_ev": 0.1}
    d.update(kw)
    # Probability truth derived from the final confidence and
    # odds, plus exact-leg audit and odds age (Q4/Q17), unless
    # the caller set them: the release gate then judges parity
    # and caps, not stale synthetic arithmetic. A caller-set
    # value_edge or ev_value stands as the test claim.
    conf = float(d.get("confidence") or 88.0)
    d.setdefault("value_edge", round(conf - 100.0 / odds, 2))
    d.setdefault("ev_value", round(conf * odds - 100.0, 1))
    d.setdefault("implied_prob", round(100.0 / odds, 2))
    d.setdefault("odds_age_hours", 1.0)
    d.setdefault("goal_verifier", {"action": "KEEP",
        "evidence_audit": {"verdict": "SUPPORTED",
            "audited_market": d["market"],
            "audited_specifier": d["specifier"],
            "audited_outcome": d["outcome"],
            "audited_odds": odds}})
    return d


def ah(eid, odds=1.4, **kw):
    return leg(eid, odds=odds, family="asian_handicap",
               market="Handicap", outcome="Away (+1.0)", **kw)


class TestParityRequiredEverySource(unittest.TestCase):
    def test_failing_parity_record_never_ships_any_sourcing(self):
        for sourced in (None, "", "family_final_selection",
                        "runner_up", "backfill_mint", "backfill"):
            with self.subTest(sourced_from=sourced):
                bad = leg("z", market="Double Chance",
                          outcome="Draw or Away",
                          parity={"ok": False,
                                  "reasons": ["direction"]})
                if sourced is not None:
                    bad["sourced_from"] = sourced
                rec = slip_gate.validate_post_backfill(
                    "top_5", [bad], 1, CFG)
                self.assertFalse(rec["ok"], rec)
                self.assertIn("parity", "; ".join(rec["violations"]))
                kept, removed, rec = \
                    slip_gate.enforce_post_backfill(
                        "top_5", [bad], 1, CFG)
                self.assertEqual(kept, [])
                self.assertEqual([r for _l, r in removed],
                                 ["parity_fail"])

    def test_unknown_sourcing_without_parity_fails(self):
        bad = leg("z", sourced_from="runner_up")
        kept, removed, _rec = slip_gate.enforce_post_backfill(
            "top_5", [bad], 1, CFG)
        self.assertEqual(kept, [])
        self.assertEqual([r for _l, r in removed], ["parity_fail"])

    def test_verdict_leg_and_final_selection_need_no_parity(self):
        plain = leg("a")
        final = leg("b", sourced_from="family_final_selection")
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "top_5", [plain, final], 2, CFG)
        self.assertEqual(len(kept), 2, rec)
        self.assertEqual(removed, [])

    def test_refill_rejects_unknown_sourcing_and_failed_parity(self):
        cand = leg("x", odds=2.0, sourced_from="runner_up")
        out = booker.refill_slip(
            [], [cand], lambda c: ({"odds": 2.0}, None, {}),
            want_legs=1, max_legs=10, category="top_5")
        self.assertEqual(out["legs"], [])
        self.assertTrue(any(d["reason"] == "parity_fail"
                            for d in out["drops"]), out["drops"])
        cand = leg("y", odds=2.0,
                   parity={"ok": False, "reasons": ["evidence"]})
        out = booker.refill_slip(
            [], [cand], lambda c: ({"odds": 2.0}, None, {}),
            want_legs=1, max_legs=10, category="top_5")
        self.assertEqual(out["legs"], [])

    def test_is_verdict_leg_requires_exact_triple(self):
        verdict = {"eventId": "1", "market": "Handicap",
                   "market_id": "16", "specifier": "hcp=1",
                   "outcome": "Away (+1.0)"}
        other_line = dict(verdict, specifier="hcp=2")
        self.assertFalse(lp.is_verdict_leg(other_line, verdict))
        self.assertTrue(lp.is_verdict_leg(dict(verdict), verdict))

    def test_backfill_pool_drops_leg_with_no_verdict(self):
        # hundred_odds draws its source slip's legs first; a source
        # leg whose fixture has no verdict is an orphan and must
        # never enter the backfill pool (parity unverifiable).
        orphan = leg("orphan", odds=2.0)
        slips = {"lottery_ticket": {"legs": [orphan]}}
        verdicts = []
        for i in range(3):
            v = leg(f"e{i}")
            v.update({"verdict": "SELECTION", "level": "Senior",
                      "thin_data": False, "confidence": 70.0,
                      "goal_verifier": {"evidence_audit":
                                        {"verdict":
                                         "WEAKLY_SUPPORTED"}}})
            verdicts.append(v)
        pool = booker.backfill_pool_for_category(
            "hundred_odds", verdicts, CFG, slips)
        self.assertNotIn("orphan",
                         [l.get("eventId") for l in pool])


class TestSlipGateCapsHoldAfterEnforce(unittest.TestCase):
    def test_band_ceiling_removal_rebreaks_no_cap(self):
        legs = [ah(f"a{i}", odds=1.1) for i in range(3)] + \
            [leg(f"x{i}", odds=3.0, family=f"f{i}")
             for i in range(7)]
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "hundred_odds", legs, 10, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertLessEqual(rec["handicap_legs"] / len(kept), 0.35)

    def test_overfill_removal_rebreaks_no_family_cap(self):
        legs = [leg(f"a{i}", family="famA") for i in range(3)] + \
            [leg(f"x{i}", family=f"f{i}") for i in range(7)]
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "lottery_ticket", legs, 6, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertLessEqual(len(kept), 6)

    def test_duplicate_fixture_removed(self):
        legs = [leg("a", family="f1", market="1X2", outcome="Home"),
                leg("a", family="f2", market="1X2", outcome="Home"),
                leg("b", family="f3", market="1X2", outcome="Home"),
                leg("c", family="f4", market="1X2", outcome="Home"),
                leg("d", family="f5", market="1X2", outcome="Home")]
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "top_5", legs, 5, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(len(kept), 4)
        self.assertIn("duplicate_fixture",
                      [r for _l, r in removed])
        self.assertTrue(
            run_checklist.drop_reason_allowed("duplicate_fixture"))
        self.assertTrue(
            run_checklist.drop_reason_allowed("negative_lb_ev"))

    def test_missing_family_counts_against_family_cap(self):
        legs = [leg(f"e{i}", family="") for i in range(10)]
        rec = slip_gate.validate_post_backfill(
            "lottery_ticket", legs, 10, CFG)
        self.assertFalse(rec["ok"], rec)
        kept, _removed, rec = slip_gate.enforce_post_backfill(
            "lottery_ticket", legs, 10, CFG)
        self.assertTrue(rec["ok"], rec)

    def test_themed_definition_requires_family(self):
        no_family = leg("m", family="", market="1X2", outcome="Home")
        self.assertFalse(slip_gate.leg_definition_ok(
            "match_result_10", no_family, CFG))
        themed = leg("m", family="1x2", market="1X2", outcome="Home")
        self.assertTrue(slip_gate.leg_definition_ok(
            "match_result_10", themed, CFG))


class TestRefillAndMintCaps(unittest.TestCase):
    def _current(self, n=6):
        # Test-change-reason: D5 (19 Dec 2026) drops adverse
        # bind drift over 25 percent even when the bound price
        # passes the band, so a bound 1.1 against analysed 1.5
        # would drop every current leg and the cap refill would
        # have nothing to refill around. Bound equals analysed.
        return [(leg(f"c{i}", odds=1.5, family=f"f{i}",
                     market="1X2", outcome="Home"),
                 {"odds": 1.5}) for i in range(n)]

    def test_refill_respects_family_and_handicap_caps(self):
        # Handicap legs rank first on a consistent higher
        # confidence; a 50 point edge claim is quarantined.
        pool = [ah(f"p{i}", odds=1.5, confidence=91.0,
                   c_hat=91.0, confidence_calibrated=91.0)
                for i in range(4)] + \
            [leg(f"q{i}", odds=1.5, family=f"g{i}", market="1X2",
                 outcome="Home") for i in range(4)]
        out = booker.refill_slip(
            self._current(), pool,
            lambda c: ({"odds": 2.0}, None, {}),
            want_legs=10, max_legs=10, category="defensible_10",
            cfg=CFG)
        legs = [l for l, _s in out["legs"]]
        rec = slip_gate.validate_post_backfill(
            "defensible_10", legs, 10, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(len(legs), 10)
        self.assertLessEqual(rec["handicap_legs"], 3)

    def test_mint_gate_revalidates_after_mint_drops(self):
        # Gate passed 3/10 handicap; mint drops shrink the slip to
        # 3/7 (43%) with no refill: the mint gate must trim back
        # under the cap instead of minting the breach.
        pairs = [(ah(f"a{i}"), {"odds": 1.4}) for i in range(3)] + \
            [(leg(f"x{i}", family=f"f{i}"), {"odds": 1.25})
             for i in range(4)]
        kept, drops, rec = booker.gate_mint_pairs(
            "Defensible 10", "defensible_10", pairs, 10, CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertTrue(drops)
        self.assertTrue(all(d["stage"] == "post_backfill_gate"
                            for d in drops))

    def test_mint_gate_overlap_never_rewrites_other_slips(self):
        # 16 Dec 2026: gate_mint_pairs ran the Defensible overlap
        # trim for EVERY slip, then treated the trimmed Defensible
        # legs as the current slip. three_odds/goal_rush shipped
        # 0 legs with Defensible legs recorded as their unmatched,
        # so slip-merge shortfall accounting could not reconcile.
        # Test-change-reason: the rollover guard (20 Dec 2026)
        # mints no three_odds code below the [3.00, 4.00) band,
        # so the old 1.25 cubed fixture (1.95) is now emptied by
        # the guard before overlap is judged. The overlap claim
        # needs a slip that is valid on its own: 1.45 cubed is
        # 3.05, inside the band. The assertions are unchanged.
        pairs = [(leg(f"t{i}", odds=1.45), {"odds": 1.45})
                 for i in range(3)]
        defensible = pairs + [(leg(f"d{i}", odds=1.25,
                                   family=f"f{i}"), {"odds": 1.25})
                              for i in range(7)]
        kept, drops, rec = booker.gate_mint_pairs(
            "3 odds", "three_odds", pairs, 3, CFG,
            {"defensible_10": defensible})
        self.assertEqual([l["eventId"] for l, _s in kept],
                         ["t0", "t1", "t2"])
        self.assertEqual(drops, [])


if __name__ == "__main__":
    unittest.main()
