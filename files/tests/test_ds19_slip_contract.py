#!/usr/bin/env python3
"""DS19 Slice C: Q11/Q12/Q17 slip contract and P1-P8 shapes.

Fixture slips only. No booking, no network, no stakes.
Run from files/: python3 -m pytest tests/test_ds19_slip_contract.py -q
"""
import copy
import unittest
import os
import sys
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_contract as sc  # noqa: E402

BOOKING = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)


def leg(i, conf=80.0, odds=1.50, market="Over/Under", outcome="Over 2.5",
        lb_ev=0.05, kickoff_min=180, **kw):
    ko = BOOKING + timedelta(minutes=kickoff_min)
    base = {
        "eventId": "sr:match:%d" % (1000 + i),
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": ko.isoformat(),
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "market_family": "totals", "market_id": "18",
        "specifier": "total=2.5", "odds": odds,
        "confidence": conf, "c_hat": conf, "raw_prob": conf,
        "ev_value": round(conf * odds - 100.0, 2),
        "lb_ev": lb_ev, "lb_chance": round((lb_ev + 1.0) / odds, 4),
        "lb_basis": "push_included", "p_push": 0.0,
        "implied_prob": round(100.0 / odds, 2),
        "value_edge": round(conf - 100.0 / odds, 2),
        "combined_score": 60.0 + conf / 10.0,
        "thin_data": False, "early_pass_done": False,
        "data_tier": "Standard", "odds_age_hours": 1.0,
        "story_pick": {"market": market, "outcome": outcome},
        "story_disagrees": False,
        "score_breakdown": {"edge": 55.0, "confidence": conf,
                            "data": 70, "total": 60.0},
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "agreement": {"agree": True},
            "evidence_audit": {"verdict": "SUPPORTED",
                               "audited_market": market,
                               "audited_specifier": "total=2.5",
                               "audited_outcome": outcome,
                               "audited_odds": odds},
            "reason": "NONE: synthetic", "swap": None,
            "swap_target_audit": None},
    }
    base.update(kw)
    return base


def pool(n=14):
    # Confidence falls with i, so rank order is leg 0, 1, 2, ...
    return [leg(i, conf=90.0 - i) for i in range(n)]


class TestDs19SlipContract(unittest.TestCase):

    def test_metrics_print_joint_one_in_n_implied_and_ev(self):
        legs = [leg(0, conf=80.0, odds=1.50), leg(1, conf=70.0, odds=2.00)]
        m = sc.slip_metrics(legs)
        assert abs(m["joint_hit_probability"] - 0.56) < 1e-9
        assert abs(m["one_in_n"] - 1.0 / 0.56) < 1e-6
        assert abs(m["combined_odds"] - 3.0) < 1e-9
        assert abs(m["implied_probability"] - 1.0 / 3.0) < 1e-9
        assert abs(m["ev"] - (0.56 * 3.0 - 1.0)) < 1e-9
        line = sc.metrics_line("top_3_slip_score", legs, m)
        for token in ("joint hit probability", "1-in-", "implied",
                      "EV"):
            assert token in line, line


    def test_metrics_missing_probability_is_none_never_invented(self):
        bad = leg(0)
        bad["confidence"] = None
        bad["c_hat"] = None
        bad["raw_prob"] = None
        m = sc.slip_metrics([bad])
        assert m["joint_hit_probability"] is None
        assert m["one_in_n"] is None
        assert m["ev"] is None
        assert m["implied_probability"] is not None
        assert m["missing_probability_legs"] == [bad["eventId"]]


    def test_long_slip_labelled_never_low_variance_or_safe(self):
        legs = pool(12)
        label = sc.label_class("corners_10", legs)
        assert label in ("lottery", "odds_target", "long_shot")
        line = sc.metrics_line("corners_10", legs)
        assert "long" in line.lower()
        assert "not low-variance" in line.lower()
        assert "not safe" in line.lower()
        # A display that sells a long slip as safe fails the assertion.
        try:
            sc.assert_label_honest("corners_10", legs,
                                   display_name="Safe Low-Variance 12")
        except sc.SlipContractError as exc:
            assert "label" in str(exc)
        else:
            raise AssertionError("dishonest label accepted")


    def test_lottery_and_odds_target_label_classes(self):
        assert sc.label_class("lottery_ticket", pool(3)) == "lottery"
        assert sc.label_class("long_100", pool(3)) == "odds_target"
        assert sc.label_class("single_pick", pool(1)) == "clean"


    # --------------------------------------------------------------- Q12

    def test_assertions_fire_on_under_ggno_duplicate_and_over_50(self):
        under = leg(0, outcome="Under 2.5")
        gg_no = leg(1, market="GG/NG", outcome="No",
                    market_family="btts")
        for legs, token in (([under], "under"),
                            ([gg_no], "under"),
                            ([leg(2), leg(2)], "duplicate"),
                            (pool(14) * 4, "50")):
            try:
                sc.assert_slip_contract("top_3_slip_score", legs)
            except sc.SlipContractError as exc:
                assert token in str(exc).lower(), str(exc)
            else:
                raise AssertionError("contract accepted %r" % token)


    def test_over_outcome_on_over_under_market_is_eligible(self):
        # P6 correction: the ban is Under outcomes, not the market name.
        legs = [leg(0, market="Over/Under", outcome="Over 1.5")]
        assert sc.assert_slip_contract("non_under_three", legs) is True
        assert not sc.is_under_direction(legs[0])


    def test_enforce_shortens_logs_exclusion_and_replacement_quality(self):
        good = pool(4)
        bad = leg(9, outcome="Under 2.5", conf=90.0)
        kept, exclusions = sc.enforce_slip_contract(
            "top_3_slip_score", [bad] + good[:2], pool=good, requested=3,
            booking_time=BOOKING)
        assert [l["eventId"] for l in kept] == [l["eventId"]
                                                for l in good[:2]]
        assert len(exclusions) == 1
        ex = exclusions[0]
        assert ex["eventId"] == bad["eventId"]
        assert "under" in ex["reason"]
        # Replacement quality is named even when no replacement ships:
        # the next qualifying pool leg and its quality, or none.
        assert "replacement_quality" in ex
        assert ex["replacement_quality"]["eventId"] == good[2]["eventId"]


    def test_enforce_gate_failed_leg_never_pads_clean_slip(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the clean floor as a fence. The below-floor
        # leg is retained on the clean slip, stamped
        # below_clean_floor with its ranking penalty. Nothing
        # is padded in from the pool and nothing is excluded
        # for the floor alone.
        clean = pool(2)
        below_floor = leg(8, conf=90.0, lb_ev=-0.30)
        kept, exclusions = sc.enforce_slip_contract(
            "top_3_slip_score", clean + [below_floor], pool=clean, requested=3,
            booking_time=BOOKING)
        assert len(kept) == 3
        assert exclusions == []
        shipped = {l["eventId"]: l for l in kept}
        assert shipped[below_floor["eventId"]][
            "below_clean_floor"] is True
        assert shipped[below_floor["eventId"]][
            "clean_floor_penalty_pts"] > 0
        assert all(shipped[l["eventId"]]["below_clean_floor"]
                   is False for l in clean)
        assert all(shipped[l["eventId"]][
            "clean_floor_penalty_pts"] == 0.0 for l in clean)


    def test_kickoff_must_be_more_than_thirty_minutes_after_booking(self):
        # Buffer aligned to the booker at thirty minutes, 23 Dec 2026.
        soon = leg(0, kickoff_min=30)
        kept, exclusions = sc.enforce_slip_contract(
            "single_pick", [soon], pool=[], requested=1,
            booking_time=BOOKING)
        assert kept == []
        assert exclusions[0]["reason"] == "kickoff_within_30_min"
        later = leg(1, kickoff_min=31)
        kept, exclusions = sc.enforce_slip_contract(
            "single_pick", [later], pool=[], requested=1,
            booking_time=BOOKING)
        assert len(kept) == 1 and exclusions == []


    def test_slip_that_cannot_meet_label_does_not_ship_under_it(self):
        # Top 3 with only two qualifying legs renames to achieved count.
        name, note = sc.honest_display_name(
            "top_3_slip_score", "Top 3 by Slip Score", pool(2), requested=3)
        assert name != "Top 3 by Slip Score"
        assert "2" in name
        assert note


    # --------------------------------------------------------------- P1-P8

    def test_active_short_shapes(self):
        # Peter retired P3 to P6 on 23 Dec 2026. Single Pick and
        # Singles Basket are the active short shapes here.
        # Double Pick reuses steady_2 in the config builder.
        built = sc.build_short_slips(pool(14), booking_time=BOOKING)
        assert set(built) == {"single_pick", "singles_basket"}
        assert len(built["single_pick"]["legs"]) == 1
        basket = built["singles_basket"]
        assert len(basket["singles"]) == 10
        assert all(len(s["legs"]) == 1 for s in basket["singles"])
        assert sc.P_CATEGORY == {
            "single_pick": "P1", "steady_2": "P2",
            "singles_basket": "P7"}
        for name, info in built.items():
            if name == "singles_basket":
                continue
            assert info["metrics"]["joint_hit_probability"] is not None
            assert info["metrics"]["one_in_n"] is not None
            assert "1-in-" in info["metrics_line"]

    def test_direction_ban_keeps_over_and_drops_under(self):
        mixed = [leg(0, conf=90.0, outcome="Under 2.5"),
                 leg(1, conf=89.0, market="Over/Under",
                     outcome="Over 2.5"),
                 leg(2, conf=88.0, market="GG/NG", outcome="Yes",
                     market_family="btts"),
                 leg(3, conf=87.0, market="1X2", outcome="Home",
                     market_family="1x2"),
                 leg(4, conf=86.0, market="GG/NG", outcome="No",
                     market_family="btts")]
        built = sc.build_short_slips(mixed, booking_time=BOOKING)
        legs = built["single_pick"]["legs"]
        assert [l["eventId"] for l in legs] == [mixed[1]["eventId"]]
        reasons = {e["eventId"]: e["reason"]
                   for e in built["single_pick"]["exclusions"]}
        assert "under" in reasons[mixed[0]["eventId"]]
        basket_ids = [s["legs"][0]["eventId"]
                      for s in built["singles_basket"]["singles"]]
        assert mixed[0]["eventId"] not in basket_ids
        assert mixed[4]["eventId"] not in basket_ids

    def test_p8_no_bet_list_presentation(self):
        verdicts = pool(3) + [
            leg(7, verdict="NO_BET", no_bet_reason="thin_data"),
            leg(8, thin_data=True),
        ]
        rows = sc.no_bet_list(verdicts, booking_time=BOOKING)
        by_id = {r["eventId"]: r for r in rows}
        assert verdicts[3]["eventId"] in by_id
        assert by_id[verdicts[3]["eventId"]]["reason"]
        assert verdicts[4]["eventId"] in by_id
        # Slip-eligible fixtures are not on the no-bet list.
        assert verdicts[0]["eventId"] not in by_id
        lines = sc.format_no_bet_list(rows)
        assert lines and "No Bet List" in lines[0]


    def test_short_slips_drop_rather_than_substitute_non_qualifying(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the clean floor as a fence, so the
        # below-floor leg now ships in the Singles Basket
        # stamped and labelled cautious value margin below. The thin-data
        # fence was not discarded: that leg still drops and no
        # non-qualifying leg is substituted in.
        thin_pool = pool(2) + [leg(9, conf=90.0, thin_data=True),
                               leg(10, conf=89.0, lb_ev=-0.40)]
        built = sc.build_short_slips(thin_pool, booking_time=BOOKING)
        assert len(built["single_pick"]["legs"]) == 1
        assert len(built["singles_basket"]["singles"]) == 3
        shipped = {s["legs"][0]["eventId"]: s
                   for s in built["singles_basket"]["singles"]}
        assert thin_pool[2]["eventId"] not in shipped
        below = shipped[thin_pool[3]["eventId"]]
        assert below["legs"][0]["below_clean_floor"] is True
        assert below["legs"][0]["clean_floor_penalty_pts"] > 0
        assert any("cautious value margin below" in note
                   for note in below["notes"])
        assert any("cautious value margin below" in note for note in
                   built["singles_basket"]["notes"])


    # --------------------------------------------------------------- Q17

    def test_reprice_at_binding_recomputes_ev_and_joint(self):
        legs = [leg(0, conf=80.0, odds=1.50), leg(1, conf=70.0, odds=2.00)]
        bound = {legs[0]["eventId"]: 1.40, legs[1]["eventId"]: 2.10}
        out = sc.reprice_slip("steady_2", legs, bound,
                              booking_time=BOOKING)
        assert out["dropped"] == []
        m = out["metrics"]
        assert abs(m["combined_odds"] - 1.40 * 2.10) < 1e-9
        assert abs(m["joint_hit_probability"] - 0.56) < 1e-9
        assert abs(m["ev"] - (0.56 * 1.40 * 2.10 - 1.0)) < 1e-9
        assert out["legs"][0]["analysed_odds"] == 1.50
        assert out["legs"][0]["bound_odds"] == 1.40


    def test_reprice_keeps_drifted_leg_and_drops_coherence(self):
        # Peter 24 Dec 2026: shortened bound price ships labelled.
        short = leg(0, conf=60.0, odds=2.00, lb_ev=-0.10)
        out = sc.reprice_slip("single_pick", [short],
                              {short["eventId"]: 1.20},
                              booking_time=BOOKING)
        assert len(out["legs"]) == 1
        assert out["legs"][0]["analysed_odds"] == 2.00
        assert out["legs"][0]["bound_odds"] == 1.20
        assert out["legs"][0]["drift_flag"] == "adverse_bind_drift"
        # Coherence fence: confidence vs implied over 25 points.
        incoherent = leg(1, conf=90.0, implied_prob=60.0)
        out = sc.reprice_slip("single_pick", [incoherent],
                              {incoherent["eventId"]: 1.50},
                              booking_time=BOOKING)
        assert out["legs"] == []
        assert "coherence" in out["dropped"][0]["reason"]


    def test_reprice_lottery_band_below_clean_floor_labelled(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the clean floor as a fence. Below the floor
        # but inside the Lottery sanity fence, the leg ships on
        # Lottery under its label and on a clean category too,
        # stamped below_clean_floor with its ranking penalty
        # and labelled with the literal words cautious value margin below
        # at the bound price on both surfaces.
        lot = leg(0, conf=52.0, odds=1.80, lb_ev=-0.30,
                  story_exact_match=True)
        out = sc.reprice_slip("lottery_ticket", [lot],
                              {lot["eventId"]: 1.80},
                              booking_time=BOOKING)
        assert len(out["legs"]) == 1
        assert out["label_class"] == "lottery"
        assert out["legs"][0]["below_clean_floor"] is True
        assert out["legs"][0]["clean_floor_penalty_pts"] > 0
        assert any("cautious value margin below" in note
                   for note in out["notes"])
        clean = sc.reprice_slip("single_pick", [copy.deepcopy(lot)],
                                {lot["eventId"]: 1.80},
                                booking_time=BOOKING)
        assert len(clean["legs"]) == 1
        assert clean["dropped"] == []
        assert clean["legs"][0]["below_clean_floor"] is True
        assert clean["legs"][0]["clean_floor_penalty_pts"] > 0
        assert any("cautious value margin below" in note
                   for note in clean["notes"])


    def test_booking_manifest_hash_verifies_and_tamper_fails(self):
        legs = pool(3)
        manifest = sc.booking_manifest(
            date="2026-12-19", booker="fixture",
            slips=[{"category": "top_3_slip_score", "code": "ABC123",
                    "legs": legs, "bound_odds": {
                        l["eventId"]: 1.45 for l in legs},
                    "dropped": [{"eventId": "sr:match:9",
                                 "reason": "bind_drift",
                                 "analysed_odds": 2.0,
                                 "bound_odds": 1.2}]}],
            generated_at="2026-12-19T06:00:00+00:00")
        # Edit leaving the old hash in place fails; a deliberate
        # edit can recompute, so this is not tamper proof.
        assert manifest["manifest_hash"]
        assert manifest["hash_algorithm"] == "sha256"
        assert "signature" not in manifest
        assert sc.verify_manifest(manifest) is True
        tampered = copy.deepcopy(manifest)
        tampered["slips"][0]["code"] = "ZZZ999"
        assert sc.verify_manifest(tampered) is False
        slip = manifest["slips"][0]
        assert slip["metrics"]["joint_hit_probability"] is not None
        assert slip["legs"][0]["analysed_odds"] is not None
        assert slip["legs"][0]["bound_odds"] == 1.45
        assert slip["dropped"][0]["reason"] == "bind_drift"



    # Coordinator rulings 19 Dec 2026.
    def test_drift_exactly_25_percent_passes_flagged(self):
        one = leg(0, conf=70.0, odds=2.00)
        out = sc.reprice_slip("single_pick", [one],
                              {one["eventId"]: 1.50},
                              booking_time=BOOKING)
        assert len(out["legs"]) == 1
        assert out["legs"][0]["drift_flag"] == "bind_drift_25pct"
        assert out["dropped"] == []

    def test_adverse_drift_above_25_kept_flagged(self):
        # Peter 24 Dec 2026: drift flags, never drops.
        one = leg(0, conf=70.0, odds=2.00)
        out = sc.reprice_slip("single_pick", [one],
                              {one["eventId"]: 1.40},
                              booking_time=BOOKING)
        assert len(out["legs"]) == 1
        assert out["legs"][0]["drift_flag"] == "adverse_bind_drift"
        assert out["dropped"] == []

    def test_favourable_drift_kept_flagged_if_band_passes(self):
        one = leg(0, conf=80.0, odds=1.50)
        out = sc.reprice_slip("single_pick", [one],
                              {one["eventId"]: 2.00},
                              booking_time=BOOKING)
        assert len(out["legs"]) == 1
        assert out["legs"][0]["drift_flag"] == "favourable_bind_drift"

    def test_unverifiable_labelled_not_supported_stale_barred(self):
        # Test-change-reason, lane 197 on 25 Dec 2026:
        # UNVERIFIABLE alone is a printed label and ranking
        # penalty on every slip, single pick included. It
        # emptied both three odds slips that morning as a
        # fence. NOT_SUPPORTED and stale still bar every slip.
        for mutate, token in (
                (lambda v: v["goal_verifier"]["evidence_audit"]
                 .update(verdict="UNVERIFIABLE"), "unverifiable"),
                (lambda v: v["goal_verifier"]["evidence_audit"]
                 .update(verdict="NOT_SUPPORTED"), "not_supported"),
                (lambda v: v.update(evidence_audit_stale=True),
                 "stale")):
            for cat in ("single_pick", "lottery_ticket"):
                one = leg(0, conf=80.0, odds=1.80)
                mutate(one)
                kept, exclusions = sc.enforce_slip_contract(
                    cat, [one], pool=[], requested=1,
                    booking_time=BOOKING)
                if token == "unverifiable":
                    # Label only on every category, not Lottery
                    # alone. NOT_SUPPORTED and stale still block.
                    assert len(kept) == 1, (cat, token, exclusions)
                    continue
                assert kept == [], (cat, token)
                assert token in exclusions[0]["reason"], exclusions

    def test_slip_score_worked_example(self):
        # SLIP-SCORE.md acceptance: B 78.27, A 71.88, C 71.32.
        def scored(conf, odds, tier, age, pivoted=False):
            one = leg(0, conf=conf, odds=odds, data_tier=tier,
                      odds_age_hours=age, pivoted=pivoted,
                      implied_prob=round(100.0 / odds, 2))
            return sc.compute_slip_score(one, booking_time=BOOKING)
        a = scored(84.0, 1.14, "Standard", 3.5)
        b = scored(72.0, 1.48, "Full", 0.5)
        c = scored(78.0, 1.25, "Full", 1.0, pivoted=True)
        assert abs(b["score"] - 78.27) < 0.01, b
        assert abs(a["score"] - 71.88) < 0.01, a
        assert abs(c["score"] - 71.32) < 0.01, c
        assert b["version"] == "slip_score_v1.0"
        assert b["weights_provisional_pending_approval"] is True

    def test_slip_score_null_for_ineligible_and_missing(self):
        thin = leg(0, thin_data=True)
        assert sc.compute_slip_score(thin, booking_time=BOOKING) is None
        missing = leg(1)
        for key in ("data_tier", "coverage_tier", "tier", "data_100",
                    "story_data_100", "data_score_published",
                    "data_score", "score_breakdown"):
            missing.pop(key, None)
        assert sc.compute_slip_score(missing,
                                     booking_time=BOOKING) is None
        ranked = sc.rank_by_slip_score([thin, leg(2)],
                                       booking_time=BOOKING)
        assert [l["eventId"] for l in ranked] == [leg(2)["eventId"]]


if __name__ == "__main__":
    unittest.main()
