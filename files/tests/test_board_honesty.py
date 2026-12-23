"""Batch D board-honesty tests (Findings 4+7+8, F-313..F-315).

Pure-structure tests: board_honesty produces dicts a report can render;
nothing here books, withholds, or mutates a verdict.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_honesty as bh


def verdict(**kw):
    base = {
        "eventId": "sr:match:1", "home": "A", "away": "B",
        "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
        "specifier": "", "odds": 1.80, "confidence": 60.5,
        "raw_prob": 62.0, "implied_prob": 52.0, "raw_edge": 10.0,
        "value_edge": 8.5, "edge_basis": "implied",
        "previews_found": 10, "thin_data": False,
        "score_breakdown": {"data": 85},
        "xg": {"home": 1.8, "away": 0.9, "source": "fotmob"},
        "kickoff_wat": "2026-12-11 20:00:00+01:00",
    }
    base.update(kw)
    return base


def codes(result):
    return {f["code"] for f in result["flags"]}


class CoherenceTest(unittest.TestCase):
    def test_coherent_pick_has_no_flags(self):
        r = bh.coherence_check(verdict())
        self.assertTrue(r["coherent"])
        self.assertEqual(r["flags"], [])

    def test_raw_edge_nonpositive_flagged_with_reason(self):
        r = bh.coherence_check(verdict(raw_prob=50.0, raw_edge=-2.0,
                                       confidence=55.0, value_edge=3.0))
        self.assertIn("raw_edge_nonpositive", codes(r))
        self.assertFalse(r["coherent"])
        self.assertTrue(all(f["reason"] for f in r["flags"]))

    def test_negative_ev_flagged(self):
        r = bh.coherence_check(verdict(negative_ev=True, ev_value=-3.8,
                                       edge_basis="EV"))
        self.assertIn("negative_ev", codes(r))

    def test_conf_raw_gap_over_20_flagged_but_15_not(self):
        big = bh.coherence_check(verdict(confidence=31.9, raw_prob=82.3,
                                         implied_prob=30.0, raw_edge=52.3,
                                         value_edge=1.9))
        self.assertIn("conf_raw_gap", codes(big))
        ok = bh.coherence_check(verdict(confidence=50.0, raw_prob=64.0,
                                        implied_prob=45.0, raw_edge=19.0,
                                        value_edge=5.0))
        self.assertNotIn("conf_raw_gap", codes(ok))

    def test_edge_arithmetic_mismatch_beyond_1p5_flagged(self):
        r = bh.coherence_check(verdict(value_edge=20.0))  # conf-implied=8.5
        self.assertIn("edge_arithmetic_mismatch", codes(r))
        within = bh.coherence_check(verdict(value_edge=9.9))  # dev 1.4
        self.assertNotIn("edge_arithmetic_mismatch", codes(within))

    def test_raw_edge_arithmetic_only_on_implied_basis(self):
        bad = bh.coherence_check(verdict(raw_edge=3.0))  # raw-implied=10
        self.assertIn("raw_edge_arithmetic_mismatch", codes(bad))
        push = bh.coherence_check(verdict(raw_edge=3.0, edge_basis="EV"))
        self.assertNotIn("raw_edge_arithmetic_mismatch", codes(push))

    def test_edge_sanity_cap_flagged(self):
        r = bh.coherence_check(verdict(raw_prob=90.0, raw_edge=38.0,
                                       confidence=88.0, value_edge=36.0))
        self.assertIn("edge_sanity", codes(r))

    def test_round_integer_confidence_labelled_not_incoherent(self):
        r = bh.coherence_check(verdict(confidence=61, value_edge=9.0))
        self.assertTrue(r["template_confidence"])
        self.assertIn("template_confidence", r["labels"])
        self.assertTrue(r["coherent"])

    def test_missing_fields_flagged(self):
        r = bh.coherence_check(verdict(raw_prob=None))
        self.assertIn("missing_fields", codes(r))

    def test_summary_counts(self):
        board = [verdict(), verdict(eventId="sr:match:2", raw_edge=-1.0,
                                     raw_prob=51.0, confidence=55.0,
                                     value_edge=3.0)]
        s = bh.coherence_summary(board)
        self.assertEqual(s["selections"], 2)
        self.assertEqual(s["flagged"], 1)
        self.assertEqual(s["by_code"]["raw_edge_nonpositive"], 1)


class DiffTest(unittest.TestCase):
    def test_kept_changed_became_no_bet_with_reasons(self):
        prev = [verdict(eventId="sr:match:1"),
                verdict(eventId="sr:match:2"),
                verdict(eventId="sr:match:3")]
        curr = [verdict(eventId="sr:match:1"),
                verdict(eventId="sr:match:2", market="BTTS", outcome="Yes",
                        decision_reason="story market changed"),
                verdict(eventId="sr:match:3", verdict="NO_BET",
                        no_bet_reason_code="no_positive_edge",
                        no_bet_reason="best edge -1.2")]
        d = bh.board_diff(prev, curr)
        self.assertEqual(d["counts"]["kept"], 1)
        self.assertEqual(d["counts"]["changed"], 1)
        self.assertEqual(d["counts"]["became_no_bet"], 1)
        self.assertIn("no_positive_edge",
                      d["became_no_bet"][0]["reason"])
        self.assertEqual(d["changed"][0]["from"]["market"], "1X2")
        self.assertEqual(d["changed"][0]["to"]["market"], "BTTS")

    def test_kicked_off_in_rerun_window_protected_label(self):
        prev = [verdict(eventId="sr:match:9", confidence=93.0)]
        curr = [verdict(eventId="sr:match:9", verdict="NO_BET",
                        no_bet_reason_code="kicked_off",
                        kickoff_wat="2026-12-11 12:30:00+01:00")]
        d = bh.board_diff(prev, curr,
                          rerun_window=("2026-12-11T11:00:00+01:00",
                                        "2026-12-11T13:00:00+01:00"))
        entry = d["became_no_bet"][0]
        self.assertTrue(entry["protected"])
        self.assertIn("stands", entry["label"])
        self.assertEqual(entry["standing_pick"]["market"], "1X2")
        self.assertEqual(d["counts"]["protected_kicked_off"], 1)

    def test_kicked_off_outside_window_not_protected(self):
        prev = [verdict(eventId="sr:match:9")]
        curr = [verdict(eventId="sr:match:9", verdict="NO_BET",
                        no_bet_reason_code="kicked_off",
                        kickoff_wat="2026-12-11 09:00:00+01:00")]
        d = bh.board_diff(prev, curr,
                          rerun_window=("2026-12-11T11:00:00+01:00",
                                        "2026-12-11T13:00:00+01:00"))
        self.assertFalse(d["became_no_bet"][0]["protected"])

    def test_new_and_dropped_fixtures_counted(self):
        d = bh.board_diff([verdict(eventId="sr:match:1")],
                          [verdict(eventId="sr:match:2")])
        self.assertEqual(d["counts"]["new_fixtures"], 1)
        self.assertEqual(d["counts"]["dropped_fixtures"], 1)


class OddsAgeTest(unittest.TestCase):
    def test_age_at_delivery(self):
        a = bh.odds_age("2026-12-11T07:36:00Z", "2026-12-11T12:15:00Z")
        self.assertEqual(a["age_minutes"], 279)
        self.assertIn("4h 39m", a["age_label"])
        self.assertTrue(a["stale"])  # default threshold 240 minutes

    def test_fresh_odds_not_stale_and_missing_is_honest(self):
        a = bh.odds_age("2026-12-11T12:00:00Z", "2026-12-11T12:15:00Z")
        self.assertFalse(a["stale"])
        missing = bh.odds_age(None, "2026-12-11T12:15:00Z")
        self.assertIsNone(missing["age_minutes"])
        self.assertIn("not recorded", missing["age_label"])


class DataLineTest(unittest.TestCase):
    def test_full_data_line(self):
        line = bh.data_line(verdict(), odds_retrieved_at="2026-12-11T07:36:00Z",
                            delivered_at="2026-12-11T12:15:00Z")
        self.assertEqual(line["data_score"], 85)
        self.assertEqual(line["previews_found"], 10)
        self.assertEqual(line["xg_basis"], "real")
        self.assertEqual(line["odds_age_minutes"], 279)
        self.assertFalse(line["thin_data"])
        self.assertTrue(line["slip_eligible_default"])
        self.assertEqual(line["coverage_tier"], "partial")
        self.assertIn(
            "Data coverage: partial (expected goals data present,",
            line["text"])

    def test_xg_basis_proxy_mirrored_none(self):
        proxy = bh.data_line(verdict(xg={"home": 1.2, "away": 1.1,
                                         "source": "goals_proxy"}))
        self.assertEqual(proxy["xg_basis"], "proxy")
        mirrored = bh.data_line(verdict(xg_basis="mirrored"))
        self.assertEqual(mirrored["xg_basis"], "mirrored")
        # Source named but values null = no xG actually used (11 Dec shape).
        none = bh.data_line(verdict(xg={"home": None, "away": None,
                                        "source": "footystats"}))
        self.assertEqual(none["xg_basis"], "none")

    def test_apwin_block_only_is_xg_none(self):
        # APWin xG is shadow only, never an engine input, so the honesty
        # label must read none even though values are present.
        v = verdict(xg={"home": 1.69, "away": 0.91,
                        "source": "APWin (method unknown)"})
        line = bh.data_line(v)
        self.assertEqual(line["xg_basis"], "none")
        self.assertIn(
            "Data coverage: thin (expected goals data missing,",
            line["text"])
        self.assertIn("xg-none", line["labels"])
        counts = bh.data_line_completeness([v])["xg_basis_counts"]
        self.assertEqual(counts, {"none": 1})

    def test_apwin_shadow_basis_text_is_xg_none(self):
        # Exact basis text data_honesty writes for an APWin shadow source.
        v = verdict(
            xg_basis=("engine xG: Not publicly available; APWin "
                      "xG is shadow only, not an engine input, "
                      "affects selections: no"),
            xg={"home": 1.69, "away": 0.91,
                "source": "APWin (method unknown)"})
        self.assertEqual(bh.data_line(v)["xg_basis"], "none")

    def test_apwin_block_with_real_fotmob_block_stays_real(self):
        v = verdict(
            xg={"home": 1.69, "away": 0.91,
                "source": "APWin (method unknown)"},
            xg_fotmob={"home": 1.8, "away": 0.9, "source": "fotmob"})
        self.assertEqual(bh.data_line(v)["xg_basis"], "real")

    def test_thin_data_labelled_and_excluded_from_slips_by_default(self):
        line = bh.data_line(verdict(thin_data=True,
                                    score_breakdown={"data": 5},
                                    previews_found=0))
        self.assertTrue(line["thin_data"])
        self.assertFalse(line["slip_eligible_default"])
        self.assertIn("thin-data", line["labels"])
        low_score = bh.data_line(verdict(score_breakdown={"data": 30}))
        self.assertTrue(low_score["thin_data"])


class CategoryContentsTest(unittest.TestCase):
    def test_short_category_carries_reason(self):
        slips = [{"name": "Halves 10", "category": "halves_10",
                  "legs": [{"eventId": "sr:match:1"}]},
                 {"name": "Top 5", "category": "top_5",
                  "legs": [{}] * 5},
                 {"name": "Match result 10", "category": "match_result_10",
                  "legs": []}]
        out = bh.category_contents(
            slips, eligible_counts={"halves_10": 1, "match_result_10": 0})
        halves, top5, mr = out
        self.assertEqual((halves["legs"], halves["target"],
                          halves["short_by"]), (1, 10, 9))
        self.assertIn("1 eligible", halves["reason_if_short"])
        self.assertIsNone(top5["reason_if_short"])
        self.assertIn("0 eligible", mr["reason_if_short"])


class ReportTest(unittest.TestCase):
    def test_report_aggregates_and_renders(self):
        prev = [verdict(eventId="sr:match:1")]
        curr = [verdict(eventId="sr:match:1", raw_edge=-1.0, raw_prob=51.0,
                        confidence=55.0, value_edge=3.0)]
        report = bh.board_honesty_report(
            curr, previous=prev,
            slips=[{"name": "Top 5", "category": "top_5", "legs": [{}]}],
            odds_retrieved_at="2026-12-11T07:36:00Z",
            delivered_at="2026-12-11T12:15:00Z")
        self.assertEqual(report["coherence"]["flagged"], 1)
        self.assertEqual(report["diff"]["counts"]["kept"], 1)
        self.assertEqual(len(report["data_lines"]), 1)
        text = bh.render_text(report)
        self.assertIn("Odds retrieved", text)
        self.assertIn("Top 5: 1 legs", text)


if __name__ == "__main__":
    unittest.main()
