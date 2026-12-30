#!/usr/bin/env python3
"""Board exact-final completion after fences, 30 Dec 2026.

The 30 Dec board verification named 24 exact_final_uncovered
faults after the fence passes. An exact Arbiter signed final
must reach a lawful slip claim after every fence that removes
legs: audit staleness labels it and never erases it, a below
clean floor final goes Lottery only labelled and never clean,
a synthetic same-fixture leg never cures exact absence, and
category shape and leg caps are met by lawful placement or
swap, never by watchlisting, splitting or erasing the final.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import leg_parity  # noqa: E402
import release_gates  # noqa: E402
import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
WAT = timezone(timedelta(hours=1))


def exact_row(event_id="sr:match:a", **kw):
    row = {
        "eventId": event_id, "home": "Home " + event_id,
        "away": "Away " + event_id, "league": "Premier League",
        "level": "Senior",
        "kickoff_wat": "2026-12-30 20:00:00+01:00",
        "verdict": "SELECTION", "market": "Double Chance",
        "specifier": "", "outcome": "Home or Draw",
        "odds": 1.5, "confidence": 70.0, "combined_score": 60.0,
        "thin_data": False, "arbiter_final": True,
        "arbiter": {"mode": "live", "chosen_engine": "goat"},
        "evidence_verdict": "SUPPORTED", "gate_labels": [],
        "lb_ev": 0.02, "lb_chance": 0.68, "ev_value": 5.0,
        "implied_prob": 66.7, "raw_prob": 70.0,
        "odds_age_hours": 0.1,
    }
    row.update(kw)
    row["goal_verifier"] = {
        "action": "KEEP",
        "evidence_audit": {
            "verdict": row["evidence_verdict"],
            "audited_market": row["market"],
            "audited_specifier": str(row["specifier"]).rsplit("=", 1)[-1],
            "audited_outcome": row["outcome"],
            "audited_odds": row["odds"],
        },
    }
    return row


def synthetic_leg(verdict, **kw):
    leg = dict(verdict)
    leg.update({
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.4, "confidence": 72.0,
        "implied_prob": 71.4, "synthetic": True,
        "sourced_from": "family_best_line",
    })
    leg.update(kw)
    leg["goal_verifier"] = {
        "action": "KEEP",
        "evidence_audit": {
            "verdict": "SUPPORTED",
            "audited_market": leg["market"],
            "audited_specifier": "1.5",
            "audited_outcome": leg["outcome"],
            "audited_odds": leg["odds"],
        },
    }
    return leg


def built_info(legs):
    return {"legs": list(legs), "notes": [], "empty_reason": None,
            "combined_odds": slip_builder.combined_odds(legs)
            if legs else None}


class TestExactCompletionAfterFences(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.regen = datetime(2026, 12, 30, 15, 0, tzinfo=WAT)

    def complete(self, built, verdicts):
        return slip_builder._complete_exact_final_coverage(
            built, verdicts, self.cfg, regen_time=self.regen)

    def identities(self, built, name):
        return [slip_builder._leg_identity(leg)
                for leg in built[name]["legs"]]

    def test_stale_audit_labels_exact_final_never_erases_it(self):
        a = exact_row("sr:match:a", evidence_audit_stale=True)
        disp = release_gates.audit_disposition(a)
        self.assertEqual(disp["status"], "ok", disp)
        self.assertIn("audit_stale", disp["reasons"])
        built = {
            "goal_rush": built_info([synthetic_leg(a)]),
            "lottery_ticket": built_info([]),
            "steady_5": built_info([]),
        }
        record = self.complete(built, [a])
        self.assertEqual(record["exact_covered"], 1, record)
        self.assertEqual(record["exact_uncovered"], [])
        self.assertEqual(record["synthetic_only_event_ids"], [])
        placed = [name for name in built
                  if slip_builder._leg_identity(a)
                  in self.identities(built, name)]
        self.assertTrue(placed, built)
        # An unsigned stale row keeps the hard block.
        unsigned = exact_row(
            "sr:match:u", arbiter_final=False,
            evidence_audit_stale=True)
        self.assertEqual(
            release_gates.audit_disposition(unsigned)["status"],
            "hard_block")
        # A synthetic leg with a copied signed stamp beside the
        # signed verdict is not the exact final and gains no
        # stale-audit exemption.
        synth = synthetic_leg(a, evidence_audit_stale=True)
        self.assertFalse(leg_parity.exact_signed_leg(synth, a))
        self.assertEqual(
            release_gates.audit_disposition(
                synth, verdict=a)["status"],
            "hard_block")

    def test_below_floor_final_lottery_only_past_forty_fill(self):
        # Lottery fills toward forty; its category maximum is
        # fifty legs. A below clean floor signed final with a
        # stale audit must reach the Lottery labelled, never a
        # clean slip, when the ticket already carries forty.
        legs = [dict(exact_row("sr:match:f%d" % i))
                for i in range(40)]
        a = exact_row(
            "sr:match:a", evidence_audit_stale=True,
            # rule-map: D37 effect=exclusion
            lb_ev=-0.30, lower_bound_ev=-0.30)
        built = {
            "lottery_ticket": built_info(legs),
            "steady_5": built_info([]),
        }
        verdicts = [exact_row("sr:match:f%d" % i)
                    for i in range(40)] + [a]
        record = self.complete(built, verdicts)
        self.assertEqual(record["exact_uncovered"], [], record)
        self.assertIn(slip_builder._leg_identity(a),
                      self.identities(built, "lottery_ticket"))
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 41)
        self.assertNotIn(slip_builder._leg_identity(a),
                         self.identities(built, "steady_5"))
        placed = [leg for leg in built["lottery_ticket"]["legs"]
                  if leg["eventId"] == "sr:match:a"][0]
        self.assertIs(placed.get("signed_final_lottery_only"), True)
        self.assertIs(placed.get("below_clean_floor"), True)

    def test_leg_cap_swaps_unsigned_leg_never_sole_exact(self):
        a = exact_row("sr:match:a")
        full = [exact_row("sr:match:u%d" % i, odds=1.3,
                          arbiter_final=False,
                          combined_score=float(i))
                for i in range(8)]
        built = {"steady_5": built_info(full)}
        record = self.complete(built, [a])
        self.assertEqual(record["exact_covered"], 1, record)
        self.assertEqual(record["actions"][0]["action"],
                         "swap_non_exact")
        self.assertEqual(len(built["steady_5"]["legs"]), 8)
        self.assertIn(slip_builder._leg_identity(a),
                      self.identities(built, "steady_5"))

    def test_completion_reruns_after_fence_removes_exact_leg(self):
        a = exact_row("sr:match:a")
        b = exact_row("sr:match:b")
        built = {
            "lottery_ticket": built_info([]),
            "steady_5": built_info([dict(b)]),
        }
        record = self.complete(built, [a, b])
        self.assertEqual(record["exact_covered"], 2, record)
        # A later fence removes the exact leg and leaves only a
        # synthetic same-fixture leg. Synthetic coverage never
        # cures exact absence; completion after the fences
        # re-adds the exact leg lawfully.
        for info in built.values():
            info["legs"] = [leg for leg in info["legs"]
                            if leg["eventId"] != "sr:match:a"]
        built["goal_rush"] = built_info([synthetic_leg(a)])
        refreshed = slip_builder._refresh_exact_final_coverage(
            built, [a, b], self.cfg)
        self.assertEqual(refreshed["exact_uncovered_event_ids"],
                         ["sr:match:a"])
        final = slip_builder._complete_exact_final_coverage_after_fences(
            built, [a, b], self.cfg, regen_time=self.regen)
        self.assertEqual(final["exact_covered"], 2, final)
        self.assertEqual(final["exact_uncovered"], [])
        self.assertEqual(final["synthetic_only_event_ids"], [])
        placed = [name for name in built
                  if slip_builder._leg_identity(a)
                  in self.identities(built, name)]
        self.assertTrue(placed, built)


if __name__ == "__main__":
    unittest.main()
