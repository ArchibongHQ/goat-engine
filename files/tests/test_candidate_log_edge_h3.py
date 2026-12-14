"""P0-3 full candidate log + H3 Edge distribution tests (14 Dec 2026).

- 50-fixture sample: log row count == SportyBet offered count.
- Every offered row carries price + market p; priced rows carry
  model p; unpriced rows record model_p=None (never invented).
- Selected flag marks exactly the verdict pick.
- Live by default (14 Dec override); kill switch writes nothing;
  live write = rolling full log +
  permanent candidate table; prune removes >90d full logs only.
- H3: negative-edge share / floored share / distribution on known
  values, F5 verdict mechanical.
"""
import gzip
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import candidate_log as cl  # noqa: E402
import edge_log as el  # noqa: E402


def _event(eid, n_markets=4):
    markets = []
    for i in range(n_markets):
        markets.append({
            "id": str(100 + i), "name": "Market %d" % i, "status": 0,
            "outcomes": {"Over %d.5" % i: 1.80, "Under %d.5" % i: 1.95},
            "outcomes_probability": {"Over %d.5" % i: 0.52,
                                     "Under %d.5" % i: 0.48},
        })
    # a suspended market must not count as offered
    markets.append({"id": "999", "name": "Suspended", "status": 1,
                    "outcomes": {"Home": 2.0}})
    return {"eventId": eid, "odds": {"markets": markets}}


def _cand(eid, market="Market 0", outcome="Over 0.5", edge=3.0,
          value_edge=2.0, edge_comp=55.0):
    return {"eid": eid, "market_name": market, "market": market,
            "specifier": "total=0.5", "outcome": outcome, "odds": 1.80,
            "family": "totals", "not_lose": 0.55, "raw": 0.55,
            "imp": 0.52, "edge": edge, "eligible": True, "in_set": True,
            "score": {"value_edge": value_edge, "edge_comp": edge_comp,
                      "total": 60.0,
                      "breakdown": {"edge": edge_comp}}}


class CandidateLogTest(unittest.TestCase):
    def test_50_fixture_sample_row_count_equals_offered(self):
        events = [_event("e%d" % i) for i in range(50)]
        cands = [_cand("e%d" % i) for i in range(50)]
        verdicts = [{"eventId": "e%d" % i, "verdict": "SELECTION",
                     "market": "Market 0", "outcome": "Over 0.5"}
                    for i in range(50)]
        rows, extra = cl.build_rows(events, cands, verdicts, "2026-12-13")
        offered = 50 * 4 * 2  # 4 live markets x 2 outcomes; suspended out
        self.assertEqual(len(rows), offered)
        self.assertEqual(cl.validate_rows(rows, events), [])
        self.assertEqual(extra["unmatched_candidates"], 0)
        self.assertEqual(extra["unmatched_selections"], 0)
        s = cl.summarise(rows)
        self.assertEqual(s["offered_rows"], offered)
        self.assertEqual(s["priced_rows"], 50)
        self.assertEqual(s["selected_rows"], 50)

    def test_unpriced_rows_honest_and_priced_rows_complete(self):
        events = [_event("e1")]
        rows, _ = cl.build_rows(events, [_cand("e1")], [], "2026-12-13")
        priced = [r for r in rows if r["priced"]]
        unpriced = [r for r in rows if not r["priced"]]
        self.assertEqual(len(priced), 1)
        self.assertEqual(priced[0]["model_p"], 0.55)
        self.assertEqual(priced[0]["market_p"], 0.52)
        self.assertEqual(priced[0]["odds"], 1.80)
        for r in unpriced:
            self.assertIsNone(r["model_p"])
            self.assertIsNotNone(r["odds"])
            self.assertIsNotNone(r["market_p"])

    def test_market_p_devig_fallback_labelled(self):
        ev = {"eventId": "e1", "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0,
             "outcomes": {"Home": 2.0, "Draw": 4.0, "Away": 4.0}}]}}
        rows = cl.enumerate_offered([ev])
        self.assertAlmostEqual(sum(r["market_p"] for r in rows), 1.0,
                               places=5)
        self.assertEqual({r["market_p_method"] for r in rows},
                         {"proportional_devig"})

    def test_unmatched_candidate_appended_not_dropped(self):
        events = [_event("e1")]
        rows, extra = cl.build_rows(
            events, [_cand("e1", market="Nope", outcome="X")], [])
        self.assertEqual(extra["unmatched_candidates"], 1)
        self.assertEqual(sum(1 for r in rows if not r["offered"]), 1)
        self.assertEqual(cl.validate_rows(rows, events), [])

    def test_live_by_default_kill_switch_writes_nothing(self):
        events = [_event("e1")]
        rows, _ = cl.build_rows(events, [_cand("e1")], [], "2026-12-13")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "log")
            self.assertIsNone(cl.write_log(
                rows, out, "2026-12-13",
                env={"GOAT_CANDIDATE_LOG": "0"}))
            self.assertFalse(os.path.exists(out))
            written = cl.write_log(rows, out, "2026-12-13", env={})
            self.assertTrue(os.path.exists(written["full_log"]))
            with gzip.open(written["full_log"], "rt") as f:
                logged = [json.loads(x) for x in f]
            self.assertEqual(len(logged), len(rows))
            con = sqlite3.connect(written["candidate_table"])
            n = con.execute(
                "SELECT COUNT(*) FROM candidate_rows").fetchone()[0]
            con.close()
            self.assertEqual(n, 1)  # priced rows only, permanent tier

    def test_prune_90d_full_log_only_candidate_table_permanent(self):
        with tempfile.TemporaryDirectory() as d:
            old = date.today() - timedelta(days=91)
            recent = date.today() - timedelta(days=10)
            for stamp in (old, recent):
                with gzip.open(os.path.join(
                        d, "candidate_log_%s.jsonl.gz" % stamp), "wt") as f:
                    f.write("{}\n")
            db = os.path.join(d, "candidate_table.db")
            sqlite3.connect(db).close()
            deleted = cl.prune_full_log(d)
            self.assertEqual(len(deleted), 1)
            self.assertTrue(os.path.exists(db))
            self.assertTrue(os.path.exists(os.path.join(
                d, "candidate_log_%s.jsonl.gz" % recent)))


class EdgeLogH3Test(unittest.TestCase):
    def _rows(self):
        specs = [(-30.0, 0.0), (-10.0, 25.0), (-2.0, 45.0),
                 (0.0, 50.0), (5.0, 62.5), (25.0, 100.0)]
        return [{"priced": True, "selected": i == 4, "eligible": True,
                 "family": "totals", "value_edge_pts": ve,
                 "raw_edge_pts": ve + 4.0, "edge_comp": ec}
                for i, (ve, ec) in enumerate(specs)]

    def test_distribution_negative_and_floored_shares(self):
        rep = el.edge_report(self._rows())
        o = rep["overall"]
        self.assertEqual(o["candidates"], 6)
        self.assertEqual(o["value_edge_pts"]["negative_share"], 0.5)
        self.assertEqual(o["floored_share_edge_comp_0"], round(1 / 6, 4))
        self.assertEqual(o["capped_share_edge_comp_100"],
                         round(1 / 6, 4))
        self.assertEqual(o["neutral_share_edge_comp_50"],
                         round(1 / 6, 4))
        self.assertEqual(o["negative_edge_floored_share"],
                         round(1 / 3, 4))
        self.assertTrue(o["negative_edge_comp_varies"])
        self.assertEqual(rep["selected_only"]["candidates"], 1)
        self.assertIn("totals", rep["by_family"])

    def test_f5_verdict_signed_not_floored(self):
        rep = el.edge_report(self._rows())
        self.assertIn("NOT CONFIRMED", rep["f5_verdict"])

    def test_render_text_board_section(self):
        text = el.render_text(el.edge_report(self._rows()))
        self.assertIn("Edge distribution (H3/F5)", text)
        self.assertIn("Negative-edge share 50.0%", text)
        self.assertIn("floored (==0)", text)

    def test_f5_verdict_confirmed_when_all_floored(self):
        rows = [{"priced": True, "selected": False, "eligible": True,
                 "family": "totals", "value_edge_pts": -5.0,
                 "raw_edge_pts": -1.0, "edge_comp": 0.0}
                for _ in range(4)]
        rep = el.edge_report(rows)
        self.assertIn("F5 CONFIRMED", rep["f5_verdict"])


if __name__ == "__main__":
    unittest.main()
