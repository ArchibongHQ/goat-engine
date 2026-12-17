"""F-333 batch E: render-after-booking, ledger freshness, halves
guard, verifier label split, family edge audit."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import delivery_ledger as dl
import family_edge_audit as fea
import regenerate_board as rb
import slip_eligibility as se
from engine import phase5_checks


class RegenCodesTest(unittest.TestCase):
    def _board(self, html):
        td = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, td, ignore_errors=True)
        codes = {"codes": {"3 odds": "AAA111", "9.59 odds": "BBB222"}}
        cp = os.path.join(td, "codes.json")
        rp = os.path.join(td, "report.html")
        json.dump(codes, open(cp, "w"))
        open(rp, "w").write(html)
        cfg = {"categories": [{"display": "3 odds"},
                              {"display": "100 odds"}]}
        return rb.verify_report_codes(td, cp, rp, cfg)

    def test_renamed_code_missing_fails(self):
        ok, problems = self._board(
            "<h2>Board honesty, eligibility and coverage</h2>"
            "<tr><td>1. 3 odds</td><td>AAA111</td></tr>")
        self.assertFalse(ok)
        self.assertTrue(any("BBB222" in p for p in problems))

    def test_honesty_section_required(self):
        ok, problems = self._board(
            "<tr><td>1. 3 odds</td><td>AAA111</td></tr> BBB222")
        self.assertFalse(ok)
        self.assertTrue(any("honesty" in p for p in problems))

    def test_complete_passes(self):
        ok, problems = self._board(
            "<h2>Board honesty, eligibility and coverage</h2>"
            "<tr><td>1. 3 odds</td><td>AAA111</td></tr> BBB222")
        self.assertTrue(ok, problems)


def _entry(artifact, channel, status, when):
    entry = {"run_date": "2026-12-11", "artifact": artifact,
             "chat_id": channel, "status": status,
             "created_at_utc": when, "updated_at_utc": when}
    if str(channel).startswith("main:"):
        entry["evidence"] = "presented [presentation_id: p1]"
    return entry


class LedgerFreshnessTest(unittest.TestCase):
    def _ledger(self):
        e = {}
        # second board sends (stale for fresh board)
        for art in ("whatsapp_board", "all_fixtures_x", "feeling_lucky"):
            e["2026-12-11|%s|whatsapp:1|1" % art] = _entry(
                art, "whatsapp:1", "SENT", "2026-12-11T12:00:00+00:00")
        for art in ("codes_text", "report.html", "all_fixtures_x"):
            e["2026-12-11|%s|main:1|1" % art] = _entry(
                art, "main:1", "SENT", "2026-12-11T12:00:00+00:00")
            e["2026-12-11|%s|999|1" % art] = _entry(
                art, "999", "SENT", "2026-12-11T19:30:00+00:00")
        return {"entries": e}

    def test_stale_sends_do_not_satisfy_fresh_board(self):
        rep = dl.delivery_completeness(
            self._ledger(), "2026-12-11",
            board_generated_at="2026-12-11T19:15:00+00:00",
            expected_channel_kinds=["telegram", "whatsapp", "main"])
        self.assertFalse(rep["ok"])
        statuses = {(m["channel"], m["status"]) for m in rep["missing"]}
        self.assertIn(("whatsapp:1", "STALE_BEFORE_BOARD"), statuses)
        self.assertIn(("main:1", "STALE_BEFORE_BOARD"), statuses)
        self.assertFalse(any(m["channel"] == "999"
                             for m in rep["missing"]))

    def test_absent_channel_named(self):
        rep = dl.delivery_completeness(
            {"entries": {}}, "2026-12-11",
            board_generated_at="2026-12-11T19:15:00+00:00",
            expected_channel_kinds=["whatsapp"])
        self.assertFalse(rep["ok"])
        self.assertEqual(len(rep["missing"]), 3)

    def test_legacy_no_freshness_unchanged(self):
        rep = dl.delivery_completeness(self._ledger(), "2026-12-11")
        self.assertTrue(rep["ok"], rep["missing"])


class HalvesGuardTest(unittest.TestCase):
    def _leg(self, i, fam, edge=5.0):
        # Test-change-reason: 16 Dec clean gate requires guard
        # replacements to carry lb_ev >= -0.218; fixture legs are
        # admitted legs, assertions unchanged.
        return {"eventId": "sr:match:%d" % i, "market_family": fam,
                "value_edge": edge, "odds": 1.5, "lb_ev": 0.05,
                "ev_value": edge, "c_hat": 70.0, "confidence": 70.0,
                "implied_prob": 62.0}

    def test_top5_capped_with_swaps(self):
        legs = [self._leg(i, "halves", 10 - i) for i in range(5)]
        built = {"top_5": {"legs": list(legs)}}
        pool = [self._leg(100 + i, "1x2", 3.0) for i in range(5)]
        lines = se.apply_halves_guard(built, pool)
        out = built["top_5"]["legs"]
        self.assertLessEqual(sum(1 for l in out if se._is_halves_leg(l)), 2)  # ceil(35% of 5)
        self.assertEqual(len(out), 5)
        self.assertTrue(any("halves guard" in l for l in lines))

    def test_negative_replacement_fills_never_drops(self):
        # C-plus (F-350/F-351): slips fill; the guard swaps in the
        # only non-halves replacement even at negative value
        # (labelled, penalty-ranked) and never empties a leg with
        # no replacement, so the slip stays at 10.
        legs = [self._leg(i, "both_halves") for i in range(10)]
        built = {"defensible_10": {"legs": list(legs)}}
        pool = [self._leg(200, "1x2", -2.0)]
        se.apply_halves_guard(built, pool)
        out = built["defensible_10"]["legs"]
        self.assertEqual(len(out), 10)
        self.assertIn("sr:match:200", [l["eventId"] for l in out])

    def test_halves_slip_exempt_but_warned(self):
        legs = [self._leg(i, "halves") for i in range(10)]
        built = {"halves_10": {"legs": list(legs)}}
        lines = se.apply_halves_guard(built, [])
        self.assertEqual(len(built["halves_10"]["legs"]), 10)
        self.assertTrue(any("Concentration warning" in l
                            for l in lines))


class FamilyAuditTest(unittest.TestCase):
    def test_inflated_family_named(self):
        rows = ([{"family": "halves", "confidence": 80,
                  "implied_prob": 0.65, "value_edge": 12,
                  "grade": "W", "profit_units": 0.5,
                  "clv_pct": -1.0}] * 20
                + [{"family": "halves", "confidence": 80,
                    "implied_prob": 0.65, "value_edge": 12,
                    "grade": "L", "profit_units": -1.0,
                    "clv_pct": -2.0}] * 20)
        rep = fea.audit_rows(rows)
        self.assertEqual(rep["halves"]["verdict"],
                         "claimed_edge_inflated")
        self.assertIn("halves+both_halves", rep)
        self.assertEqual(rep["halves"]["clv_n"], 40)


if __name__ == "__main__":
    unittest.main()


class HaircutQuarantineTest(unittest.TestCase):
    def test_family_haircut_partial_pooling(self):
        v = {"market_family": "halves", "value_edge": 8.0,
             "raw_prob": 75.0, "score_breakdown": {"edge": 8.0}}
        c = se.haircut_copy(v)
        self.assertAlmostEqual(c["ranking_edge"], 1.9)
        self.assertEqual(c["value_edge"], 8.0)  # F-339: haircut ranking-only
        self.assertEqual(v["value_edge"], 8.0)  # original untouched
        self.assertEqual(c["family_haircut"]["pts"], 6.1)
        corners = se.haircut_copy({"market_family": "corners",
                                   "value_edge": 12.0})
        self.assertLess(corners["ranking_edge"], 0)

    def test_raw_edge_quarantine_demotes_in_ranking(self):
        # Excess claimed raw edge past 10pts penalised point-for-
        # point in ranking edge; leg not hard-excluded (hard
        # exclusion emptied band slips on replay boards).
        inflated = se.haircut_copy(
            {"market_family": "1x2", "value_edge": 5.0,
             "raw_edge": 16.0})
        honest = se.haircut_copy(
            {"market_family": "1x2", "value_edge": 5.0,
             "raw_edge": 3.0})
        self.assertAlmostEqual(inflated["ranking_edge"], 5.0 - 1.5 - 6.0)
        self.assertAlmostEqual(honest["ranking_edge"], 3.5)
        self.assertLess(inflated["ranking_edge"], honest["ranking_edge"])
