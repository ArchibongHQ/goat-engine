#!/usr/bin/env python3
"""Lane 197, 25 Dec 2026: audit_unverifiable is a label only.

Replay shape from the 25 Dec 2026 regeneration board. Four
admitted Tier 1 legs multiply to 2.5201, below the three odds
band floor of 3.00. A fifth qualified Over 1.5 leg at 1.20
carries only the audit_unverifiable label, with a ranking
penalty of twenty five points. Four legs times the fifth leg
is 3.024, inside the band from 3.00 to below 4.00. The old
release gate fence excluded that fifth leg before selection,
so both three odds slips shipped empty while the Oracle goals
family filled five fixtures, and the funnel census withheld
the board. Peter standing rule: weak support, thin data,
unverifiable state and verifier disagreement are labels or
ranking penalties after Arbiter signature, not blockers on
their own. NOT_SUPPORTED and a stale audit still hard block,
and the hard reason is named.
"""
import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import funnel_census  # noqa: E402
import release_gates as rg  # noqa: E402
import slip_builder  # noqa: E402
import slip_contract  # noqa: E402
import three_odds_optimizer  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))
CATS = {c["name"]: c for c in CFG["categories"]}

# Four admitted legs multiply to 2.5201 to four decimal places.
ADMITTED_ODDS = (1.25, 1.25, 1.25, 1.2903)
LABELLED_ODDS = 1.20


def verdict(eid, audit="SUPPORTED", **over):
    out = {
        "eventId": eid, "verdict": "SELECTION",
        "home": "Home " + eid, "away": "Away " + eid,
        "league": "Test League", "level": "senior",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.45,
        "kickoff_wat": "2026-12-25 20:00:00+01:00",
        "odds_age_hours": 1.0, "thin_data": False,
        "story_disagrees": False, "slip_eligible": True,
        "story_pick": {"market": "Over/Under",
                       "outcome": "Over 1.5"},
        "goal_verifier": {"action": "KEEP", "evidence_audit": {
            "verdict": audit, "audited_market": "Over/Under",
            "audited_specifier": "total=1.5",
            "audited_outcome": "Over 1.5", "audited_odds": 1.45}},
    }
    out.update(over)
    return out


def rated(eid, odds, labelled=False):
    out = {"eventId": eid, "ft_over15_odds": odds,
           "p_model_pct": 80.0, "c_hat": 80.0,
           "p_market_pct": 69.0,
           "kickoff_wat": "2026-12-25 20:00:00+01:00",
           "home": "Home " + eid, "away": "Away " + eid,
           "league": "Test League",
           "tier1_labels": [], "tier1_penalty_pts": 0.0}
    if labelled:
        out["tier1_labels"] = ["audit_unverifiable"]
        out["tier1_penalty_pts"] = 25.0
    return out


def replay_pool():
    ranked = [rated("a%d" % i, odds)
              for i, odds in enumerate(ADMITTED_ODDS)]
    ranked.append(rated("labelled", LABELLED_ODDS, labelled=True))
    verdicts = {r["eventId"]: verdict(r["eventId"])
                for r in ranked}
    verdicts["labelled"] = verdict(
        "labelled", audit="UNVERIFIABLE",
        gate_labels=["audit_unverifiable"],
        ranking_penalty_pts=25.0)
    return ranked, verdicts


def card(audit="UNVERIFIABLE", **over):
    out = verdict("card1", audit=audit)
    out.update({"odds": 1.20, "confidence": 80.0,
                "c_hat": 80.0, "raw_prob": 80.0,
                "implied_prob": 69.0, "value_edge": 11.0,
                "raw_edge": 11.0, "ev_value": -4.0,
                "lb_ev": -0.05, "p_push": 0.0})
    out["goal_verifier"]["evidence_audit"]["audited_odds"] = 1.20
    out.update(over)
    return out


class TestTier1Replay(unittest.TestCase):
    def test_labelled_fifth_leg_fills_three_odds_band(self):
        ranked, verdicts = replay_pool()
        four = 1.0
        for odds in ADMITTED_ODDS:
            four *= odds
        self.assertAlmostEqual(four, 2.5201, places=4)
        self.assertLess(four, 3.0)
        self.assertGreaterEqual(four * LABELLED_ODDS, 3.0)
        self.assertLess(four * LABELLED_ODDS, 4.0)

        for name in ("three_odds", "three_odds_enhanced"):
            admitted, excluded = \
                slip_builder._tier1_parity_admitted(
                    copy.deepcopy(ranked), verdicts, name)
            self.assertEqual(excluded, {}, name)
            self.assertEqual(
                [r["eventId"] for r in admitted],
                [r["eventId"] for r in ranked], name)
            acc = three_odds_optimizer.optimize(
                admitted, CATS[name]["build"])
            self.assertTrue(acc["book"], (name, acc))
            self.assertGreaterEqual(acc["product"], 3.0, name)
            self.assertLess(acc["product"], 4.0, name)
            self.assertIn("labelled",
                          [r["eventId"] for r in acc["legs"]],
                          name)

    def test_label_and_penalty_print_on_the_leg(self):
        ranked, verdicts = replay_pool()
        leg = slip_builder._tier1_synthetic_leg(
            verdicts["labelled"], ranked[-1])
        self.assertIn("audit_unverifiable", leg["tier1_labels"])
        self.assertEqual(leg["tier1_penalty_pts"], 25.0)
        self.assertEqual(
            slip_builder.tier1_labels(verdicts["labelled"]),
            ["audit_unverifiable"])
        fields = rg.audit_fields(leg)
        self.assertEqual(fields["audit_status"], "UNVERIFIABLE")
        self.assertIn("audit_unverifiable",
                      fields["audit_reasons"])
        self.assertEqual(fields["audit_disposition"], "ok")


class TestReleaseGateLabelOnly(unittest.TestCase):
    def test_unverifiable_alone_is_ok_with_label_reason(self):
        disp = rg.audit_disposition(card())
        self.assertEqual(disp["status"], "ok")
        self.assertEqual(disp["reasons"], ["audit_unverifiable"])
        for name in ("three_odds", "three_odds_enhanced",
                     "steady_2", "lottery_ticket"):
            self.assertNotIn(
                "audit_unverifiable",
                rg.slip_leg_violations(name, card()), name)
            self.assertIsNone(
                slip_contract.leg_contract_reason(name, card()),
                name)

    def test_config_listing_cannot_refence_the_label(self):
        cfg = copy.deepcopy(rg.load_config())
        cfg["thresholds"]["audit_ineligible_verdicts"] = [
            "NOT_SUPPORTED", "UNVERIFIABLE"]
        self.assertEqual(
            rg.audit_disposition(card(), cfg)["status"], "ok")
        shipped = rg.load_config()["thresholds"][
            "audit_ineligible_verdicts"]
        self.assertNotIn("UNVERIFIABLE", shipped)
        self.assertIn("NOT_SUPPORTED", shipped)

    def test_release_audit_completeness_passes_labelled_leg(self):
        c = card()
        board = {"cards": [c],
                 "slips": {"three_odds": {"legs": [dict(c)]}},
                 "booking_time": "2026-12-25 13:15:00+01:00"}
        result = rg.release_gate(board)
        self.assertTrue(
            result["checks"]["audit_completeness"]["passed"],
            result["checks"]["audit_completeness"])
        self.assertTrue(result["passed"], result)

    def test_funnel_census_no_oracle_alarm_when_slip_fills(self):
        ranked, _verdicts = replay_pool()
        legs = [{"eventId": r["eventId"],
                 "odds": r["ft_over15_odds"]} for r in ranked]
        cards = [{"eventId": r["eventId"], "verdict": "SELECTION",
                  "slip_eligible": True} for r in ranked]
        cards += [{"eventId": "extra%d" % i,
                   "verdict": "SELECTION", "slip_eligible": True}
                  for i in range(5)]
        board = {
            "cards": cards,
            "slips": [
                {"category": "three_odds", "legs": legs,
                 "qualified": 5},
                {"category": "three_odds_enhanced",
                 "legs": [dict(leg) for leg in legs],
                 "qualified": 5},
            ],
            "oracle_card": {"families": {"goals": 5}},
        }
        census = funnel_census.build_funnel_census(board)
        codes = [entry["code"] for entry in census["alarms"]]
        self.assertNotIn("oracle_fills_goat_empty", codes)


class TestHardBlocksUnchanged(unittest.TestCase):
    def test_not_supported_still_excluded_and_named(self):
        ranked, verdicts = replay_pool()
        verdicts["labelled"] = verdict(
            "labelled", audit="NOT_SUPPORTED")
        ranked[-1]["tier1_labels"] = []
        ranked[-1]["tier1_penalty_pts"] = 0.0
        admitted, excluded = slip_builder._tier1_parity_admitted(
            ranked, verdicts, "three_odds")
        self.assertNotIn("labelled",
                         [r["eventId"] for r in admitted])
        self.assertTrue(
            any("audit_not_supported" in reason
                for reason in excluded["labelled"]), excluded)
        disp = rg.audit_disposition(card(audit="NOT_SUPPORTED"))
        self.assertEqual(disp["status"], "hard_block")
        self.assertIn("audit_not_supported", disp["reasons"])
        self.assertIn(
            "audit_not_supported",
            rg.slip_leg_violations(
                "three_odds", card(audit="NOT_SUPPORTED")))

    def test_unverifiable_plus_stale_still_hard_blocks(self):
        stale = card()
        stale["goal_verifier"]["evidence_audit"][
            "audited_odds"] = 1.10
        disp = rg.audit_disposition(stale)
        self.assertEqual(disp["status"], "hard_block")
        self.assertIn("audit_stale", disp["reasons"])
        violations = rg.slip_leg_violations("three_odds", stale)
        self.assertIn("audit_stale", violations)
        self.assertNotIn("audit_unverifiable", violations)
        reason = slip_contract.leg_contract_reason(
            "three_odds", stale)
        self.assertIn("audit_stale", reason)
        self.assertNotIn("audit_unverifiable", reason)

    def test_missing_and_unknown_audit_still_watchlist(self):
        missing = card(goal_verifier={})
        disp = rg.audit_disposition(missing)
        self.assertEqual(disp["status"], "watchlist")
        self.assertEqual(disp["reasons"], ["audit_missing"])
        unknown = card(audit="MAYBE")
        disp = rg.audit_disposition(unknown)
        self.assertEqual(disp["status"], "watchlist")
        self.assertEqual(disp["reasons"],
                         ["audit_unknown_verdict"])


class OddsRefreshAuditSeparationCommit5(unittest.TestCase):
    def test_odds_refresh_alone_never_clears_stale_audit(self):
        import refresh_selection_odds as refresh_mod
        row = card()
        row.update({
            "eventId": "sr:match:73774694",
            "market": "Away Team Win To Nil", "specifier": "",
            "outcome": "No", "odds": 1.09,
            "evidence_audit_stale": True,
            "arbiter_final": True,
            "arbiter": {"final_pick": {
                "market": "Away Team Win To Nil",
                "specifier": "", "outcome": "No",
                "odds": 1.25}},
        })
        audit = row["goal_verifier"]["evidence_audit"]
        audit.update({
            "audited_eventId": "sr:match:73774694",
            "audited_market": "Away Team Win To Nil",
            "audited_specifier": "", "audited_outcome": "No",
            "audited_odds": 1.09})
        # Refreshed odds now equal audited odds exactly. The
        # price move alone still clears nothing; only the
        # bound audit refresh may clear stale.
        refresh_mod._stamp_arbiter_refresh(row, 1.25, "test")
        self.assertTrue(row["evidence_audit_stale"])
        self.assertFalse(
            row["arbiter_odds_refresh"]["audit_stale_cleared"])
        # Odds moving away from audited odds stamps the
        # separation and stale reason by name.
        row["odds"] = 1.12
        refresh_mod._stamp_arbiter_refresh(row, 1.09, "test")
        self.assertTrue(row["evidence_audit_stale"])
        self.assertEqual(audit["stale_reason"],
                         "audited_odds_mismatch_current")
        self.assertFalse(audit["bound_audit"])


if __name__ == "__main__":
    unittest.main()
