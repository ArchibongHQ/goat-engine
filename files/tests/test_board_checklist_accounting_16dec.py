"""16 Dec replacement-board WITHHELD root causes.

Mint gate overlap double-count emptied three_odds/goal_rush/Corners,
renamed slips left stale config-name entries, refill appended out of
rank order, backfill records dropped p_push (push-corrected floor
unverifiable), withheld page leaked a pure-letter code.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import book_slips_api as bk
import leg_parity as lp
import run_checklist as rc
import slip_builder as sb
import withheld_page as wp


def leg(eid, market="Over/Under", outcome="Over 1.5", family="totals",
        odds=1.5, **kw):
    d = {"eventId": eid, "home": "H" + eid, "away": "A" + eid,
         "market": market, "outcome": outcome, "market_family": family,
         "market_id": "18", "specifier": "total=1.5", "odds": odds,
         "confidence": 70.0, "c_hat": 70.0,
         "story_pick": {"market": market, "outcome": outcome},
         "story_disagrees": False, "lb_ev": -0.1,
         "ranking_penalty_pts": 0.0,
         "combined_score": 50.0, "combined_score_labelled": 50.0,
         "kickoff_wat": "2027-12-16 20:00:00+01:00"}
    d.update(kw)
    # Gate-clean probability truth (Q4/Q17): a caller-set edge
    # claim moves confidence with it, and edge, EV and implied
    # are derived from the final confidence and odds unless the
    # caller set them as the claim under test. The leg carries
    # an exact-leg SUPPORTED audit and odds age, so the
    # fail-closed release gate judges overlap, refill order and
    # accounting, not stale synthetic arithmetic.
    if "value_edge" in kw and "confidence" not in kw:
        d["confidence"] = d["c_hat"] = round(
            100.0 / odds + kw["value_edge"], 2)
    conf = float(d["confidence"])
    d.setdefault("value_edge", round(conf - 100.0 / odds, 2))
    d.setdefault("raw_edge", d["value_edge"])
    d.setdefault("ev_value", round(conf * odds - 100.0, 1))
    d.setdefault("implied_prob", round(conf - 8.0, 2))
    d.setdefault("odds_age_hours", 1.0)
    d.setdefault("goal_verifier", {"action": "KEEP",
        "evidence_audit": {"verdict": "SUPPORTED",
            "audited_market": d["market"],
            "audited_specifier": d["specifier"],
            "audited_outcome": d["outcome"],
            "audited_odds": odds}})
    return d


def pair(eid, **kw):
    l = leg(eid, **kw)
    return (l, {"odds": l["odds"], "eventId": eid})


class MintGateOverlap(unittest.TestCase):
    def test_non_defensible_mint_not_trimmed_by_defensible_overlap(self):
        # Defensible shares >70% with lottery; minting three_odds must
        # not replace its legs with Defensible's trimmed legs.
        # R25 structured probabilities: a Double Chance leg
        # without them is proof-missing and drops before overlap.
        shared = [pair("sr:match:%d" % i, market="Double Chance",
                       outcome="Home or Draw", family="double_chance",
                       p_win=0.5, p_draw=0.25)
                  for i in range(8)]
        others = {"defensible_10": shared,
                  "lottery_ticket": list(shared)}
        mine = [pair("sr:match:100"), pair("sr:match:101"),
                pair("sr:match:102")]
        kept, drops, _rec = bk.gate_mint_pairs(
            "1.83 odds", "three_odds", mine, 3, None, others)
        self.assertEqual([l["eventId"] for l, _ in kept],
                         ["sr:match:100", "sr:match:101", "sr:match:102"])
        self.assertEqual(drops, [])

    def test_defensible_mint_overlap_report_only(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Overlap removes nothing at mint.
        fams = ["double_chance", "btts", "totals", "halves",
                "draw_no_bet", "result_and_totals", "both_halves",
                "clean_sheet"]
        shared = [pair("sr:match:%d" % i, market="Double Chance",
                       outcome="Home or Draw", family=fams[i],
                       p_win=0.5, p_draw=0.25)
                  for i in range(8)]
        kept, drops, _rec = bk.gate_mint_pairs(
            "Value Picks", "value_picks", list(shared), 10, None,
            {"lottery_ticket": list(shared)})
        self.assertEqual(len(kept), 8)
        self.assertFalse(any(d["reason"] == "overlap_cap"
                             for d in drops))


class RenamedAccounting(unittest.TestCase):
    def test_internal_map_covers_config_display_names(self):
        m = bk._internal_by_name(
            [{"name": "1.83 odds", "category": "three_odds"}],
            {"three_odds": "3 odds", "goal_rush": "Goal Rush"})
        self.assertEqual(m["3 odds"], "three_odds")
        self.assertEqual(m["1.83 odds"], "three_odds")
        self.assertEqual(m["Goal Rush"], "goal_rush")

    def test_stale_config_entry_dropped_for_renamed_rebook(self):
        existing = {"3 odds": {"category": "three_odds", "code": None},
                    "Lottery ticket": {"category": "lottery_ticket"}}
        kept = bk._drop_superseded_aliases(
            existing, ["1.83 odds"],
            {"1.83 odds": "three_odds", "3 odds": "three_odds"})
        self.assertNotIn("3 odds", kept)
        self.assertIn("Lottery ticket", kept)

    def test_stale_code_key_dropped_for_renamed(self):
        codes = {"20,000 odds": "", "2,169.46 odds": "ABCDEF",
                 "100 odds": "ZZZZZZ"}
        bk._drop_stale_code_keys(
            codes, "twenty_thousand_odds", "2,169.46 odds",
            {"twenty_thousand_odds": "20,000 odds",
             "hundred_odds": "100 odds"})
        self.assertNotIn("20,000 odds", codes)
        self.assertEqual(codes["100 odds"], "ZZZZZZ")

    def test_journal_lookup_resolves_old_achieved_name_by_category(self):
        # PR #480 residual: the journal guard must find an entry
        # keyed under an older achieved-odds name when the entry
        # records its category, or a renamed slip re-books.
        by_name = bk._internal_by_name(
            [{"name": "2,169.46 odds",
              "category": "twenty_thousand_odds"}],
            {"twenty_thousand_odds": "20,000 odds"})
        key, entry = bk._lookup_by_canonical(
            {"99.59 odds": {"code": "OLD123",
                            "category": "twenty_thousand_odds"}},
            "2,169.46 odds", by_name)
        self.assertEqual((key, entry["code"]), ("99.59 odds", "OLD123"))

    def test_superseded_new_side_resolves_by_entry_category(self):
        by_name = bk._internal_by_name(
            [{"name": "2,169.46 odds",
              "category": "twenty_thousand_odds"}],
            {"twenty_thousand_odds": "20,000 odds"})
        kept = bk._drop_superseded_aliases(
            {"20,000 odds": {"code": None,
                             "category": "twenty_thousand_odds"},
             "Top 5": {"code": "TOP555", "category": "top_5"}},
            {"7,777.77 odds": {"code": "NEW123",
                               "category": "twenty_thousand_odds"}},
            by_name)
        self.assertEqual(sorted(kept), ["Top 5"])

    def test_stale_code_key_current_slip_name_dropped(self):
        # Codes map keyed by today's slips name beside the booked
        # achieved-odds display name: one product, one name.
        codes = {"2,169.46 odds": "OLD123", "Top 5": "TOP555"}
        bk._drop_stale_code_keys(
            codes, "twenty_thousand_odds", "1,999.99 odds",
            {"twenty_thousand_odds": "20,000 odds"},
            {"2,169.46 odds": "twenty_thousand_odds",
             "20,000 odds": "twenty_thousand_odds"})
        self.assertEqual(codes, {"Top 5": "TOP555"})

    def test_no_code_category_drops_stale_booked_entry(self):
        slips_arr = [
            {"category": "twenty_thousand_odds", "code": "OLD123"},
            {"category": "top_5", "code": "TOP555"}]
        kept = bk._drop_stale_booked_entries(
            slips_arr, {"twenty_thousand_odds"})
        self.assertEqual([s["category"] for s in kept], ["top_5"])

    def test_ambiguous_record_carries_category(self):
        rec = bk.ambiguous_journal_record(
            "2,169.46 odds", "boom", 9,
            category="twenty_thousand_odds")
        self.assertEqual(rec["category"], "twenty_thousand_odds")
        self.assertTrue(bk.journal_entry_blocks_retry(rec, force=True))


class RankOrder(unittest.TestCase):
    def test_refill_returns_category_rank_order(self):
        # Backfill candidate ranks ahead of a kept leg: appended
        # order would break slip-build rank verification.
        # Test-change-reason: value edge is confidence minus the
        # de-vigged implied probability, and the release gate now
        # quarantines a leg whose recorded edge disagrees with
        # that definition. Each leg therefore records the implied
        # probability its edge claim implies, so the rank order
        # proof judges ranking, not incoherent arithmetic.
        weak = leg("sr:match:1", ranking_penalty_pts=25.0,
                   value_edge=1.0, implied_prob=66.67,
                   combined_score_labelled=10.0)
        strong = leg("sr:match:2", ranking_penalty_pts=0.0,
                     value_edge=9.0, implied_prob=66.67,
                     combined_score_labelled=60.0)
        mid = leg("sr:match:3", ranking_penalty_pts=0.0,
                  value_edge=5.0, implied_prob=66.67,
                  combined_score_labelled=40.0)
        cfg = {"categories": [{"name": "value_picks", "rank_key": "edge",
                               "build": {"kind": "top_n"}}]}
        def binder(cand):
            return ({"odds": cand["odds"], "eventId": cand["eventId"],
                     "_match": "H v A", "_market": cand["market"],
                     "_outcome": cand["outcome"],
                     "_market_id": "18", "specifier": "total=1.5"},
                    None, {})
        # Test-change-reason: pin now before the fixture kickoff;
        # the unpinned run dropped the candidate as kickoff_too_close
        # once the calendar passed 16 Dec, assertions unchanged.
        from datetime import datetime, timezone
        out = bk.refill_slip(
            [(weak, {"odds": 1.5}), (mid, {"odds": 1.5})],
            [strong], binder, want_legs=3, max_legs=5,
            category="value_picks", cfg=cfg,
            now=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc))
        ids = [l["eventId"] for l, _ in out["legs"]]
        self.assertEqual(ids[0], "sr:match:2")
        self.assertEqual(ids[-1], "sr:match:1")

    def test_checklist_family_leg_not_polluted_by_verdict(self):
        fam = leg("sr:match:9", market="GG/NG", outcome="Yes",
                  family="btts", sourced_from="family_best_line:btts",
                  implied_prob=None, p_push=None)
        verdict = dict(fam, market="Handicap", outcome="Home (+1.0)",
                       implied_prob=30.0, p_push=0.25,
                       gate_labels=["x", "y"])
        cat = {"name": "top_5", "rank_key": "edge",
               "build": {"kind": "top_n"}}
        with_verdict = rc.category_rank_key(cat, fam, verdict)
        leg_only = rc.category_rank_key(cat, fam, None)
        self.assertEqual(with_verdict, leg_only)


class BackfillPushRecord(unittest.TestCase):
    def test_record_carries_push_so_floor_verifiable(self):
        l = leg("sr:match:5", outcome="Over 2", lb_ev=-0.4225,
                p_push=0.2706, p_push_pct=27.1, implied_prob=55.0)
        rec = bk.backfill_leg_record(l)
        self.assertEqual(rec["p_push"], 0.2706)
        self.assertTrue(lp.clean_lb_ok("hundred_odds", rec))
        below = leg("sr:match:6", outcome="Over 2", lb_ev=-0.60,
                    p_push=0.10)
        # Test-change-reason: Peter 29 Dec 2026 superseded the
        # 24 Dec discard. Below the clean floor routes to
        # Lottery only; the push record still proves which
        # side of the floor it is on.
        record = bk.backfill_leg_record(below)
        self.assertFalse(lp.clean_lb_ok("hundred_odds", record))
        self.assertTrue(lp.clean_lb_ok("lottery_ticket", record))
        self.assertTrue(lp.below_clean_floor(record))
        self.assertGreater(lp.clean_floor_penalty_pts(record), 0)


class WithheldStrip(unittest.TestCase):
    def test_pure_letter_code_stripped_from_evidence(self):
        self.assertNotIn("KUHRCD", wp.strip_codes(
            "20,000 odds: codes.json KUHRCD != booking None"))
        page = wp.build_withheld_html(
            run_date="2026-12-16", run_dir_name="2026-12-16",
            artifact="report.html",
            failing=[{"id": "book-verify", "blocking": True,
                      "title": "t", "rule": "r",
                      "evidence": "codes.json KUHRCD != booking"}])
        self.assertNotIn("KUHRCD", page)

    def test_mint_gate_reason_allowed(self):
        self.assertTrue(rc.drop_reason_allowed("mint_gate_not_ok"))


if __name__ == "__main__":
    unittest.main()


class ProofFieldExclusion(unittest.TestCase):
    def test_proof_missing_leg_not_shippable(self):
        bad = leg("sr:match:7", ev_value=None, push_split_known=False)
        self.assertFalse(lp.shippable_proof_ok(bad))
        good = leg("sr:match:8", ev_value=5.0, lb_chance=0.6,
                   confidence_calibrated=70.0)
        # lb identity: 0.6*1.5-1=-0.1 matches lb_ev
        self.assertTrue(lp.shippable_proof_ok(good))

    def test_r25_verdict_without_structured_probs_not_shippable(self):
        self.assertFalse(lp.verdict_r25_ok(
            {"market": "Double Chance", "outcome": "Draw or Away"}))
        self.assertTrue(lp.verdict_r25_ok(
            {"market": "Double Chance", "p_win": 0.4, "p_draw": 0.25}))
        self.assertTrue(lp.verdict_r25_ok({"market": "Over/Under"}))


class FinalProofFilter(unittest.TestCase):
    def test_guard_reintroduced_r25_leg_dropped_at_final_pass(self):
        # Halves/direction guard swaps reintroduced Double Chance
        # verdicts without p_win/p_draw onto Lottery/twenty slips
        # after the record gate (validator R25 FAIL, 16 Dec rebuild).
        dc = leg("sr:match:9", market="Double Chance",
                 outcome="Draw or Away", family="double_chance")
        good = leg("sr:match:10")
        out = {"lottery_ticket": {"legs": [dc, good], "notes": [],
                                  "combined_odds": 2.25,
                                  "display_name": "Lottery ticket"}}
        verdicts = [dict(dc, verdict="SELECTION"),
                    dict(good, verdict="SELECTION")]
        sb.drop_unshippable_legs(out, verdicts)
        self.assertEqual(
            [l["eventId"] for l in out["lottery_ticket"]["legs"]],
            ["sr:match:10"])
        self.assertTrue(any("proof/R25" in n
                            for n in out["lottery_ticket"]["notes"]))
