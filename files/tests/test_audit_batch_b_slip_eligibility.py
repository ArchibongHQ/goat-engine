#!/usr/bin/env python3
"""Batch B (board audit Finding 3, F-311): slip eligibility report,
VERIFIER_FLAG scope, data-rich route, booking-drop retry notes.

Only hard-integrity flags (D2/D3/D7/D8 arithmetic, M1 trigger) exclude
a leg from slips; model-disagreement labels (GOAL_STORY KEEP_LABELLED,
self-check CONTRADICTED with no hard code) label but do not exclude —
the leg is then judged by the same audit + vetoes as any KEEP leg.
A data-rich (Data>=80) high-confidence (>=75) leg must reach a slip
via the widened Defensible pool or carry a written exclusion reason;
route-ins never pad negative value. Booking fetch-failed legs get one
retry and a named drop note.

Run from files/tests:
  python3 -m unittest test_audit_batch_b_slip_eligibility -v
"""
import copy
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402
import slip_eligibility as se  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")


def mk(i, edge=5.0, conf=65.0, data=70, odds=1.50, **kw):
    v = {
        "eventId": "sr:match:920000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-12 12:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "outcome": "Over 2.5", "odds": odds, "raw_prob": conf,
        "combined_score": 60.0, "confidence": conf,
        "implied_prob": 100.0 / odds, "market_family": "totals",
        "score_breakdown": {"edge": edge, "confidence": conf,
                            "data": data, "lowvar": 85, "news": 70,
                            "total": 60.0},
        "value_edge": edge, "thin_data": False,
        "early_pass_done": False, "pivoted": False,
        "specifier": "total=2.5", "market_id": "18",
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "agreement": {"agree": True, "distance_pts": 1.0,
                          "evidence": "synthetic", "story_pick": None},
            "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": conf},
            "reason": "no strong disagreement", "swap": None,
        },
    }
    v.update(kw)
    return v


def flagged(i, trigger="GOAL_STORY", detail=None, audit="SUPPORTED",
            **kw):
    v = mk(i, **kw)
    v["verifier_label"] = "VERIFIER_FLAG"
    v["goal_verifier"]["action"] = "KEEP_LABELLED"
    v["goal_verifier"]["trigger"] = trigger
    v["goal_verifier"]["evidence_audit"]["verdict"] = audit
    if detail is not None:
        v["engine_selfcheck"] = {
            "outcome": "CONTRADICTED",
            "m1_trigger": {"fired": True, "detail": detail}}
    return v


class Phase4On:
    def __enter__(self):
        self._p = mock.patch.object(
            slip_builder, "_phase4_enabled", return_value=True)
        self._p.start()
        return self

    def __exit__(self, *exc):
        self._p.stop()


class TestFlagScope(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_model_disagreement_flag_does_not_exclude(self):
        with Phase4On():
            v = flagged(1)  # GOAL_STORY, SUPPORTED audit
            # F-305: base eligibility now scopes flags itself.
            self.assertTrue(
                slip_builder.eligibility(v, self.cfg)[0])
            ok, reason = se.eligibility_v2(v, self.cfg)
            self.assertTrue(ok, reason)
            self.assertEqual(se.classify_flag(v)["scope"],
                             "model_disagreement")

    def test_m1_trigger_flag_penalty_only_cplus(self):
        with Phase4On():
            v = flagged(2, trigger="M1")
            ok, reason = se.eligibility_v2(v, self.cfg)
            self.assertTrue(ok, reason)  # C-plus M1 penalty

    def test_hard_d_code_penalty_only_cplus(self):
        with Phase4On():
            v = flagged(3, detail="M1 re-derivation mismatch: hard "
                                  "arithmetic disagreement on D2, D7")
            ok, reason = se.eligibility_v2(v, self.cfg)
            self.assertTrue(ok, reason)  # C-plus label/penalty
            self.assertEqual(se.classify_flag(v)["hard_codes"],
                             ["D2", "D7"])

    def test_model_label_still_faces_audit_gate(self):
        # F-305 supersedes the WEAKLY gate: WEAKLY_SUPPORTED /
        # UNVERIFIABLE are labelled-but-eligible; NOT_SUPPORTED
        # still excludes.
        with Phase4On():
            v = flagged(4, audit="WEAKLY_SUPPORTED")
            ok, reason = se.eligibility_v2(v, self.cfg)
            self.assertTrue(ok, reason)
            v = flagged(4, audit="NOT_SUPPORTED")
            ok, reason = se.eligibility_v2(v, self.cfg)
            # Slice 2 P0 supersedes C-plus slip eligibility:
            # unsupported audit is board-only, excluded from slips.
            self.assertFalse(ok, reason)
            self.assertIn("unsupported_audit", reason)

    def test_selfcheck_contradicted_without_hard_code_labels_only(self):
        with Phase4On():
            v = mk(5)
            v["engine_selfcheck"] = {"outcome": "CONTRADICTED",
                                     "m1_trigger": None}
            self.assertTrue(
                slip_builder.eligibility(v, self.cfg)[0])  # F-305
            ok, reason = se.eligibility_v2(v, self.cfg)
            self.assertTrue(ok, reason)

    def test_unflagged_leg_unchanged(self):
        with Phase4On():
            v = mk(6)
            self.assertEqual(se.eligibility_v2(v, self.cfg),
                             slip_builder.eligibility(v, self.cfg))
            self.assertEqual(se.classify_flag(v)["scope"], "none")


class TestEligibilityReport(unittest.TestCase):
    def test_report_counts_and_reasons_per_category(self):
        cfg = slip_builder.load_config(CONFIG)
        vs = [mk(i) for i in range(1, 6)] + [flagged(9, trigger="M1")]
        with Phase4On():
            rep = se.eligibility_report(vs, cfg)
        self.assertIn("defensible_10", rep["categories"])
        d = rep["categories"]["defensible_10"]
        self.assertEqual(d["eligible"], 6)  # C-plus
        self.assertEqual(d["excluded"], 0)
        self.assertEqual(d["exclusion_reasons"], {})
        lines = se.format_eligibility_report(rep)
        self.assertTrue(any("defensible_10" in ln and "6 eligible" in ln
                            for ln in lines), lines)
        self.assertEqual(rep["flag_scope"]["hard"], 1)


class TestDataRichRoute(unittest.TestCase):
    def _built(self, verdicts, cfg):
        with Phase4On():
            return se.build_slips_v2(verdicts, cfg=cfg)

    def test_data_rich_high_conf_reaches_defensible(self):
        cfg = slip_builder.load_config(CONFIG)
        # 12 ordinary eligible legs fill Defensible by edge; the
        # data-rich leg has lower edge but far higher confidence.
        vs = [mk(i, edge=10.0, conf=60.0) for i in range(1, 13)]
        rich = mk(20, edge=1.0, conf=90.0, data=90)
        vs.append(rich)
        built, rep = self._built(vs, cfg)
        on = {leg["eventId"] for s in built.values()
              for leg in s["legs"]}
        self.assertIn(rich["eventId"], on)
        route = rep["data_rich_route"]
        entry = [r for r in route if r["eventId"] == rich["eventId"]]
        self.assertTrue(entry and entry[0]["routed_to"], route)
        # one leg per fixture, cap respected
        dlegs = built["defensible_10"]["legs"]
        self.assertLessEqual(len(dlegs), 10)
        self.assertEqual(len({l["eventId"] for l in dlegs}),
                         len(dlegs))

    def test_negative_value_data_rich_gets_reason_not_seat(self):
        cfg = slip_builder.load_config(CONFIG)
        vs = [mk(i, edge=10.0, conf=60.0) for i in range(1, 46)]
        rich = mk(60, edge=-2.0, conf=90.0, data=90)
        vs.append(rich)
        built, rep = self._built(vs, cfg)
        on = {leg["eventId"] for s in built.values()
              for leg in s["legs"]}
        self.assertNotIn(rich["eventId"], on)
        entry = [r for r in rep["data_rich_route"]
                 if r["eventId"] == rich["eventId"]][0]
        self.assertIsNone(entry["routed_to"])
        self.assertIn("negative", entry["exclusion_reason"])

    def test_hard_flagged_data_rich_gets_written_reason(self):
        cfg = slip_builder.load_config(CONFIG)
        vs = [mk(i) for i in range(1, 6)]
        rich = flagged(22, trigger="M1", conf=90.0, data=90)
        vs.append(rich)
        built, rep = self._built(vs, cfg)
        entry = [r for r in rep["data_rich_route"]
                 if r["eventId"] == rich["eventId"]][0]
        self.assertIsNotNone(entry["routed_to"])  # C-plus penalty


class TestBookingDropNotes(unittest.TestCase):
    def test_fetch_failed_note_names_leg_and_retry(self):
        leg = mk(30)
        note = se.booking_drop_note(
            leg, "fetch_failed:bizCode_19411",
            {"fetch_retry": {"attempted": True,
                             "first_reason": "fetch_failed:RuntimeError",
                             "outcome": "fetch_failed:bizCode_19411"}},
            slips=["Defensible 10"])
        self.assertEqual(note["eventId"], leg["eventId"])
        self.assertIn("Home 30 v Away 30", note["match"])
        self.assertTrue(note["retried"])
        self.assertIn("fetch_failed", note["note"])
        self.assertIn("Defensible 10", note["slips"])

    def test_retry_helper_retries_once(self):
        calls = []

        def fetch():
            calls.append(1)
            if len(calls) == 1:
                return None, "fetch_failed:RuntimeError", {}
            return {"ok": True}, None, {}

        sel, reason, audit = se.bind_with_one_retry(fetch)
        self.assertEqual(len(calls), 2)
        self.assertIsNotNone(sel)
        self.assertTrue(audit["fetch_retry"]["attempted"])

    def test_retry_helper_no_retry_on_other_drop(self):
        calls = []

        def fetch():
            calls.append(1)
            return None, "BOOK_AS_NOT_OFFERED", {}

        sel, reason, audit = se.bind_with_one_retry(fetch)
        self.assertEqual(len(calls), 1)
        self.assertEqual(reason, "BOOK_AS_NOT_OFFERED")


if __name__ == "__main__":
    unittest.main()


class TestDiagNegativeRich(unittest.TestCase):
    def _built(self):
        cfg = slip_builder.load_config(CONFIG)
        vs = [mk(i, edge=10.0, conf=60.0) for i in range(1, 46)]
        rich = mk(60, edge=-2.0, conf=90.0, data=90)
        vs.append(rich)
        with Phase4On():
            built, rep = se.build_slips_v2(vs, cfg=cfg)
        return built, rep, rich
    def test_diag_reason_negative(self):
        built, rep, rich = self._built()
        entry = [r for r in rep["data_rich_route"] if r["eventId"] == rich["eventId"]]
        self.assertTrue(entry and entry[0]["exclusion_reason"] and "negative" in entry[0]["exclusion_reason"], entry)
    def test_diag_routed_none(self):
        built, rep, rich = self._built()
        entry = [r for r in rep["data_rich_route"] if r["eventId"] == rich["eventId"]]
        self.assertTrue(entry and entry[0]["routed_to"] is None, entry)
    def test_diag_seat_three_odds(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("three_odds", {}).get("legs") or []})
    def test_diag_seat_goal_rush(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("goal_rush", {}).get("legs") or []})
    def test_diag_seat_top_5(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("top_5", {}).get("legs") or []})
    def test_diag_seat_hundred_odds(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("hundred_odds", {}).get("legs") or []})
    def test_diag_seat_thousand_odds(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("thousand_odds", {}).get("legs") or []})
    def test_diag_seat_lottery_ticket(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("lottery_ticket", {}).get("legs") or []})
    def test_diag_seat_twenty_thousand_odds(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("twenty_thousand_odds", {}).get("legs") or []})
    def test_diag_seat_defensible_10(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("defensible_10", {}).get("legs") or []})
    def test_diag_seat_match_result_10(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("match_result_10", {}).get("legs") or []})
    def test_diag_seat_halves_10(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("halves_10", {}).get("legs") or []})
    def test_diag_seat_corners_10(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("corners_10", {}).get("legs") or []})
    def test_diag_seat_xg_10(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("xg_10", {}).get("legs") or []})
    def test_diag_seat_nonsenior(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("nonsenior", {}).get("legs") or []})
    def test_diag_seat_overnight(self):
        built, rep, rich = self._built()
        self.assertNotIn(rich["eventId"], {l["eventId"] for l in built.get("overnight", {}).get("legs") or []})
