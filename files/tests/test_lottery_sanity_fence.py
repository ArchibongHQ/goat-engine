"""Lottery sanity fence, Option A (Peter, 17 Dec 2026 09:49 WAT).

Evidence classes from the 17 Dec board: Ajax 65.00 conf 1.9
story-unaligned and Xelaju 3.00 unaligned reached the Lottery;
Wisla analysed 3.10 bound 1.69 drifted past any sane reprice;
a clean-sheet leg analysed 1.23 conf 37 bound 2.40 was both
incoherent and drifted; Monaco 1.02 and Al-Ittihad 1.03 sat
below any useful band. The fence: Lottery admits only odds
1.10-2.50, confidence at least 50% and lb_ev at least -0.35.
Story disagreement is a speculative label, not a fence
(Peter, 23 Dec 2026: fill forty eligible fixtures second,
after 3 odds). Ships short, never pads, label stays. Bind drift over 25% either way is flagged and kept at the
bound price (Peter, 24 Dec 2026), never a drop or backfill trigger. Confidence versus de-vigged implied
over 25 points quarantines the leg from every slip that day.
Boundaries are exact: 1.10, 2.50, 50%, -0.35, 25% drift and
25-point coherence all admit; past them does not.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import leg_parity as parity  # noqa: E402
import slip_builder  # noqa: E402
import run_checklist  # noqa: E402
import slip_gate  # noqa: E402

CFG = slip_builder.load_config()


def leg(eid="e1", home="Home", away="Away", odds=1.80, conf=62.0,
        implied=52.0, lb_ev=-0.10, aligned=True, market="Over/Under",
        outcome="Over 2.5", family="totals"):
    v = {
        "eventId": eid, "home": home, "away": away,
        "league": "Premier League", "verdict": "SELECTION",
        "market": market, "market_family": family,
        "market_id": "18", "specifier": "total=2.5",
        "outcome": outcome, "odds": odds,
        "confidence": conf, "c_hat": conf,
        "confidence_calibrated": conf,
        "implied_prob": implied,
        # Edge claim agrees with confidence and odds (Q4/Q17),
        # so the quarantine judges the fence mechanism.
        "value_edge": round(conf - 100.0 / odds, 2),
        "ev_value": round(conf * odds - 100.0, 1),
        "lb_ev": lb_ev,
        "lb_chance": (None if lb_ev is None
                      else round((lb_ev + 1.0) / odds, 4)),
        "lb_basis": parity.LB_BASIS,
        "kickoff_wat": "2027-12-12T21:00:00+01:00",
        "ranking_penalty_pts": 0.0, "combined_score": conf,
        "thin_data": False,
        "story_pick": {"market": market, "outcome": outcome}
        if aligned else {"market": "1X2", "outcome": "Home"},
        "story_disagrees": not aligned,
        "odds_age_hours": 1.0,
        # Exact-leg SUPPORTED audit stamp (Q4/Q17, PR855
        # pattern): the release gate fails closed without it.
        "goal_verifier": {"action": "KEEP",
            "evidence_audit": {"verdict": "SUPPORTED",
                "audited_market": market,
                "audited_specifier": "total=2.5",
                "audited_outcome": outcome,
                "audited_odds": odds}},
    }
    return v


def sel(l, odds=None):
    return {"eventId": l["eventId"],
            "odds": l["odds"] if odds is None else odds,
            "_match": f"{l['home']} v {l['away']}",
            "_market": l["market"], "_outcome": l["outcome"],
            "_market_id": str(l["market_id"]),
            "_kickoff_wat": l["kickoff_wat"]}


class TestLotteryFenceUnits(unittest.TestCase):
    def test_ajax_65_unaligned_conf_1_9_rejected(self):
        ajax = leg("ajax", "Ajax", "Opponent", odds=65.00, conf=1.9,
                   implied=1.4, lb_ev=-0.20, aligned=False)
        ok, reasons = parity.lottery_fence(ajax)
        self.assertFalse(ok)
        self.assertIn("lottery_odds_out_of_band", reasons)
        self.assertIn("lottery_confidence_below_50", reasons)
        self.assertNotIn("lottery_story_unaligned", reasons)

    def test_xelaju_3_00_unaligned_rejected(self):
        x = leg("xelaju", "Xelaju", "Opponent", odds=3.00, conf=58.0,
                implied=31.0, lb_ev=-0.05, aligned=False)
        ok, reasons = parity.lottery_fence(x)
        self.assertFalse(ok)
        self.assertEqual(reasons, ["lottery_odds_out_of_band"])

    def test_monaco_and_al_ittihad_below_band_rejected(self):
        for name, odds in (("Monaco", 1.02), ("Al-Ittihad", 1.03)):
            v = leg(name, name, "Opponent", odds=odds, conf=95.0,
                    implied=94.0, lb_ev=-0.02)
            ok, reasons = parity.lottery_fence(v)
            self.assertFalse(ok, name)
            self.assertEqual(reasons, ["lottery_odds_out_of_band"])

    def test_normal_leg_passes(self):
        self.assertEqual(parity.lottery_fence(leg()), (True, []))

    def test_aligned_fallthrough_passes(self):
        v = leg(aligned=False)
        v["story_fallthrough"] = [{
            "market": v["market"], "outcome": v["outcome"],
            "chosen": True, "matched": True}]
        # Story pick Over 2.5 direction: same side fall-through.
        v["story_pick"] = {"market": "Over/Under",
                           "outcome": "Over 1.5"}
        self.assertTrue(parity.lottery_fence(v)[0])

    def test_boundaries_admit(self):
        for odds, conf, lb in ((1.10, 50.0, -0.35),
                               (2.50, 50.0, -0.35),
                               (1.10, 90.0, 0.0), (2.50, 90.0, 0.0)):
            v = leg(odds=odds, conf=conf, implied=conf - 5.0,
                    lb_ev=lb)
            self.assertTrue(parity.lottery_fence(v)[0],
                            (odds, conf, lb))

    def test_past_boundaries_reject(self):
        cases = [
            (leg(odds=1.09, conf=90.0, implied=88.0),
             "lottery_odds_out_of_band"),
            (leg(odds=2.51, conf=60.0, implied=38.0),
             "lottery_odds_out_of_band"),
            (leg(conf=49.9, implied=50.0),
             "lottery_confidence_below_50"),
            (leg(lb_ev=-0.351), "lottery_lb_ev_below_floor"),
            (leg(lb_ev=None), "lottery_lb_ev_below_floor"),
        ]
        for v, reason in cases:
            ok, reasons = parity.lottery_fence(v)
            self.assertFalse(ok, reason)
            self.assertIn(reason, reasons)

    def test_signed_final_below_clean_floor_lottery_only(self):
        # Peter, 30 Dec 2026 11:02pm WAT: signed final also
        # failing Lottery fence is named exception, never
        # forced. Odds, confidence and lb floor fail here.
        v = leg(odds=4.57, conf=17.4, implied=16.6, lb_ev=-0.60)
        v["arbiter_final"] = True
        # rule-map: D37 effect=exclusion
        self.assertFalse(parity.lottery_fence(v)[0])
        self.assertFalse(
            parity.slip_admission_ok("lottery_ticket", v))
        self.assertEqual(
            # rule-map: D37 effect=exclusion
            parity.signed_final_lottery_fence_exception(v)["exception_code"],
            # rule-map: D37 effect=exclusion
            "signed_final_lottery_fence_exception")
        self.assertFalse(parity.slip_admission_ok("steady_2", v))
        self.assertIn(
            "below_clean_floor_lottery_only",
            parity.admission_reasons("steady_2", v))
        self.assertTrue(
            parity.stamp_signed_final_lottery_only(v))
        self.assertTrue(v["signed_final_lottery_only"])
        self.assertTrue(v["below_clean_floor"])
        self.assertGreater(v["clean_floor_penalty_pts"], 0)
        self.assertEqual(parity.bound_admission_reason(
            # rule-map: D37 effect=exclusion
            "lottery_ticket", v, 4.57), "lottery_fence")

    def test_signed_final_favourable_drift_fence_exception(self):
        # Peter 30 Dec 2026 11:02pm WAT: bound price outside
        # Lottery band and confidence under 50 is a named
        # exception, never forced into Lottery.
        v = leg(odds=2.4, conf=45.0, implied=41.0, lb_ev=-0.2309)
        v["arbiter_final"] = True
        self.assertTrue(parity.stamp_signed_final_lottery_only(v))
        self.assertEqual(parity.bound_admission_reason(
            # rule-map: D37 effect=exclusion
            "lottery_ticket", v, 2.64), "lottery_fence")
        probe = dict(v)
        parity.ensure_lb_fields(probe, odds=2.64)
        self.assertFalse(
            # rule-map: D37 effect=exclusion
            parity.lottery_fence(probe, odds=2.64)[0])

    def test_copied_stamp_drift_gains_nothing(self):
        # Stamp binds exact identity atomically: copying the
        # whole stamp to another outcome must not switch on
        # the favourable-drift Lottery exception.
        v = leg(odds=2.4, conf=45.0, implied=41.0, lb_ev=-0.2309)
        v["arbiter_final"] = True
        self.assertTrue(parity.stamp_signed_final_lottery_only(v))
        copied = dict(v, outcome="Under 2.5")
        self.assertFalse(
            parity.signed_final_lottery_only(copied))

    def test_restamp_after_drift_preserves_analysed_lb(self):
        v = leg(odds=2.4, conf=45.0, implied=41.0, lb_ev=-0.2309)
        v["arbiter_final"] = True
        self.assertTrue(parity.stamp_signed_final_lottery_only(v))
        v["lb_ev"] = -0.10
        self.assertTrue(parity.stamp_signed_final_lottery_only(v))
        self.assertEqual(
            v["signed_final_lottery_only_analysed_lb_ev"],
            -0.2309)
        self.assertTrue(parity.signed_final_lottery_only(v))

    def test_best40_generic_leg_never_inherits_other_identity_lb(self):
        engine_leg = {
            "event_id": "e1", "market": "Over/Under",
            "specifier": "total=2.5", "outcome": "Under 2.5",
            "odds": 1.9, "probability": 0.55, "engine": "goat",
        }
        verdict = leg(lb_ev=-0.05)
        out = slip_builder._best40_generic_leg(
            engine_leg, {"e1": verdict})
        self.assertNotIn("lb_ev", out)
        self.assertNotIn("lower_bound_ev", out)

    def test_unsigned_below_clean_floor_keeps_lottery_fence(self):
        v = leg(odds=4.57, conf=17.4, implied=16.6, lb_ev=-0.60)
        ok, reasons = parity.lottery_fence(v)
        self.assertFalse(ok)
        self.assertIn("lottery_odds_out_of_band", reasons)
        self.assertFalse(
            parity.slip_admission_ok("lottery_ticket", v))

    def test_copied_stamp_other_outcome_gains_nothing(self):
        verdict = leg(odds=4.57, conf=17.4, implied=16.6,
                      lb_ev=-0.60)
        verdict["arbiter_final"] = True
        copied = dict(verdict, outcome="Under 2.5")
        ok, _reasons = parity.lottery_fence(
            copied, verdict=verdict)
        self.assertFalse(ok)
        self.assertFalse(parity.signed_final_lottery_only(
            copied, verdict))

    def test_missing_story_is_label_not_fence(self):
        v = leg(aligned=False)
        del v["story_pick"]
        self.assertEqual(parity.lottery_fence(v), (True, []))
        self.assertIn("story_unaligned",
                      slip_builder.lottery_speculative_labels(v, CFG))


class TestCoherenceQuarantine(unittest.TestCase):
    def test_clean_sheet_conf37_odds123_quarantined(self):
        v = leg("cs", odds=1.23, conf=37.0, implied=78.0,
                lb_ev=-0.30, market="Clean Sheet", outcome="Home",
                family="clean_sheet")
        self.assertTrue(parity.coherence_quarantined(v))
        for cat in ("lottery_ticket", "steady_2", "banker_treble",
                    "clean_sheet"):
            self.assertFalse(parity.slip_admission_ok(cat, v), cat)

    def test_boundary_25_points_admits_past_quarantines(self):
        at = leg(conf=75.0, implied=50.0)
        past = leg(conf=75.1, implied=50.0)
        below = leg(conf=25.0, implied=50.0)
        below_past = leg(conf=24.9, implied=50.0)
        self.assertFalse(parity.coherence_quarantined(at))
        self.assertTrue(parity.coherence_quarantined(past))
        self.assertFalse(parity.coherence_quarantined(below))
        self.assertTrue(parity.coherence_quarantined(below_past))

    def test_missing_implied_not_judged(self):
        v = leg()
        v["implied_prob"] = None
        self.assertFalse(parity.coherence_quarantined(v))


class TestBindDriftUnits(unittest.TestCase):
    def test_wisla_drift_measured(self):
        v = leg("wisla", "Wisla", "Opponent", odds=3.10, conf=40.0,
                implied=30.0, lb_ev=-0.10)
        drift, analysed, bound = parity.bind_drift(v, 1.69)
        self.assertEqual((analysed, bound), (3.10, 1.69))
        self.assertGreater(drift, 0.25)

    def test_boundary_25_percent_admits_either_way(self):
        v = leg(odds=2.00, conf=62.0, implied=52.0)
        for bound in (1.50, 2.50):
            drift, _a, _b = parity.bind_drift(v, bound)
            self.assertAlmostEqual(drift, 0.25)
            self.assertTrue(parity.drift_admission_ok(
                "steady_2", copy.deepcopy(v), bound), bound)

    def test_past_25_percent_adverse_kept_flagged(self):
        # Peter 24 Dec 2026: Wisla shape kept, adverse flag named.
        v = leg("wisla", "Wisla", "Opponent", odds=3.10, conf=40.0,
                implied=30.0, lb_ev=-0.10)
        self.assertTrue(parity.drift_admission_ok(
            "steady_2", v, 1.69))
        self.assertEqual(parity.drift_flag(v, 1.69),
                         "adverse_bind_drift")

    def test_past_25_percent_passing_reeval_admitted(self):
        # Drifted up: edge at the bound price still passes the
        # clean slip gate, so the leg stands.
        v = leg(odds=1.60, conf=72.0, implied=60.0, lb_ev=-0.05)
        self.assertTrue(parity.drift_admission_ok(
            "steady_2", v, 2.10))

    def test_lottery_drift_reeval_uses_fence_at_bound(self):
        v = leg(odds=1.80, conf=62.0, implied=52.0, lb_ev=-0.10)
        # Bound 2.40 is 33% drift but inside the fence band with
        # lb_ev repriced well above -0.35: admitted.
        self.assertTrue(parity.drift_admission_ok(
            "lottery_ticket", copy.deepcopy(v), 2.40))
        # Bound 1.05: drift admission passes; Lottery fence is
        # judged separately at the analysed price.
        self.assertTrue(parity.drift_admission_ok(
            "lottery_ticket", copy.deepcopy(v), 1.05))


class TestBuilderAdmission(unittest.TestCase):
    def test_lottery_ships_short_never_pads(self):
        verdicts = [
            leg("ajax", "Ajax", "Opponent", odds=65.00, conf=1.9,
                implied=1.4, lb_ev=-0.20, aligned=False),
            leg("xelaju", "Xelaju", "Opponent", odds=3.00,
                conf=58.0, implied=31.0, lb_ev=-0.05,
                aligned=False),
            leg("monaco", "Monaco", "Opponent", odds=1.02,
                conf=95.0, implied=94.0, lb_ev=-0.02),
            leg("ittihad", "Al-Ittihad", "Opponent", odds=1.03,
                conf=94.0, implied=93.0, lb_ev=-0.02),
            leg("cs", "Clean", "Sheet", odds=1.23, conf=37.0,
                implied=78.0, lb_ev=-0.30, market="Clean Sheet",
                outcome="Home", family="clean_sheet"),
        ] + [leg(f"ok{i}", f"Home{i}", f"Away{i}", odds=1.80,
                 conf=62.0, implied=52.0, lb_ev=-0.25)
             for i in range(3)]
        built = slip_builder.build_slips(
            copy.deepcopy(verdicts), None, CFG)
        lottery = built["lottery_ticket"]
        ids = [l["eventId"] for l in lottery["legs"]]
        self.assertEqual(sorted(ids), ["ok0", "ok1", "ok2"])
        notes = " ".join(lottery.get("notes") or [])
        self.assertIn("pool shortfall", notes + str(
            lottery.get("shortfall") or ""))
        # Label stays: kept legs fail the clean gate, so the face
        # label must be present.
        self.assertIn("cautious value margin below", notes)
        # Coherence quarantine: clean-sheet leg on no slip at all.
        for name, slip in built.items():
            self.assertNotIn(
                "cs", [l["eventId"] for l in slip.get("legs") or []],
                name)


class TestSlipGateEnforce(unittest.TestCase):
    def test_gate_removes_fence_coherence_and_drift(self):
        ajax = leg("ajax", "Ajax", "Opponent", odds=65.00,
                   conf=1.9, implied=1.4, lb_ev=-0.20,
                   aligned=False)
        ok_leg = leg("ok", odds=1.80, conf=62.0, implied=52.0,
                     lb_ev=-0.25)
        kept, removed, record = slip_gate.enforce_post_backfill(
            "lottery_ticket",
            [(ajax, sel(ajax)), (ok_leg, sel(ok_leg))], 2, CFG)
        self.assertEqual([l["eventId"] for l, _s in kept], ["ok"])
        self.assertEqual(removed[0][1], "lottery_fence")
        self.assertTrue(record["ok"], record)

        cs = leg("cs", odds=1.23, conf=37.0, implied=78.0,
                 lb_ev=-0.30, market="Clean Sheet",
                 outcome="Home", family="clean_sheet")
        kept, removed, _r = slip_gate.enforce_post_backfill(
            "clean_sheet", [(cs, sel(cs, odds=2.40))], 1, CFG)
        self.assertEqual(kept, [])
        self.assertEqual(removed[0][1], "coherence_quarantine")

        wisla = leg("wisla", "Wisla", "Opponent", odds=3.10,
                    conf=40.0, implied=30.0, lb_ev=-0.10)
        kept, removed, _r = slip_gate.enforce_post_backfill(
            "steady_2", [(wisla, sel(wisla, odds=1.69))], 1, CFG)
        # Peter 29 Dec 2026: drift alone never removes, but the
        # bound price reprices lb_ev below the clean floor, so
        # the leg routes to Lottery only and leaves steady_2
        # by the named floor reason, never bind_drift.
        self.assertEqual(kept, [])
        self.assertEqual([r for _l, r in removed],
                         ["negative_lb_ev"])

    def test_gate_validate_flags_fence(self):
        ajax = leg("ajax", "Ajax", "Opponent", odds=65.00,
                   conf=1.9, implied=1.4, lb_ev=-0.20,
                   aligned=False)
        record = slip_gate.validate_post_backfill(
            "lottery_ticket", [(ajax, sel(ajax))], 1, CFG)
        self.assertFalse(record["ok"])
        self.assertTrue(any("lottery fence" in v
                            for v in record["violations"]),
                        record["violations"])


class TestRefillDropAndBackfill(unittest.TestCase):
    def test_drifted_leg_kept_no_backfill_triggered(self):
        wisla = leg("wisla", "Wisla", "Opponent", odds=3.10,
                    conf=40.0, implied=30.0, lb_ev=-0.10)
        wisla["ranking_penalty_pts"] = 0.0
        good = leg("good", odds=1.80, conf=62.0, implied=52.0,
                   lb_ev=-0.05)
        good["ranking_penalty_pts"] = 1.0

        def binder(cand):
            odds = 1.69 if cand["eventId"] == "wisla" else 1.80
            return sel(cand, odds=odds), None, {}

        out = booker.refill_slip(
            [], [wisla, good], binder, want_legs=1, max_legs=1,
            category="steady_2", cfg=CFG)
        # Drifted Wisla is kept first; no backfill is triggered.
        self.assertEqual([l["eventId"] for l, _s in out["legs"]],
                         ["wisla"])
        drops = [d for d in out["drops"]
                 if d["eventId"] == "wisla"]
        self.assertEqual(drops, [], out["drops"])
        summary = booker.drop_summary(out["drops"])
        self.assertEqual(
            sum(summary["by_reason"].values()), len(out["drops"]))

    def test_lottery_backfill_never_pads_with_ajax(self):
        ajax = leg("ajax", "Ajax", "Opponent", odds=65.00,
                   conf=1.9, implied=1.4, lb_ev=-0.20,
                   aligned=False)

        def binder(cand):
            return sel(cand), None, {}

        out = booker.refill_slip(
            [], [ajax], binder, want_legs=1, max_legs=1,
            category="lottery_ticket", cfg=CFG)
        self.assertEqual(out["legs"], [])
        self.assertTrue(out["shortfall"])
        self.assertEqual(out["drops"][0]["reason"], "lottery_fence")


class TestDropVocabulary(unittest.TestCase):
    def test_fence_reasons_allowed_by_checklist(self):
        for reason in ("bind_drift", "coherence_quarantine",
                       "lottery_fence"):
            self.assertTrue(
                run_checklist.drop_reason_allowed(reason), reason)


class TestShippedAudit(unittest.TestCase):
    def test_audit_flags_lottery_fence_and_coherence(self):
        ajax = leg("ajax", "Ajax", "Opponent", odds=65.00,
                   conf=1.9, implied=1.4, lb_ev=-0.20,
                   aligned=False)
        ajax["confidence_calibrated"] = 1.9
        slips = [{"name": "lottery_ticket",
                  "category": "lottery_ticket",
                  "legs": [ajax],
                  "notes": ["cautious value margin below labelled"]}]
        violations = parity.audit_shipped_legs(slips, [ajax])
        self.assertTrue(any("lottery fence" in v
                            for v in violations), violations)


if __name__ == "__main__":
    unittest.main()
