"""P0 live slice B: board rendering of claims / info-test / edge /
devig / harm / ledger / candidate coverage (14 Dec 2026).

Rendering only: synthetic verdicts + synthetic run-folder JSON.
Absent results must render as placeholders, never as pass/OK;
blocked claims are withheld; everything is escaped; corrupt JSON
fails open instead of crashing the board.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO_FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_FILES not in sys.path:
    sys.path.insert(0, REPO_FILES)
spec = importlib.util.spec_from_file_location(
    "build_report", os.path.join(REPO_FILES, "build_report.py"))
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

DATE = "2026-12-14"


def verdicts():
    edges = [-6, 0, 1, 3, 7, 12]
    vs = [{"eventId": "sr:match:%d" % i, "verdict": "SELECTION",
           "value_edge": e, "edge_basis": "implied",
           "market_family": "totals",
           "evaluated_families": {"totals": {"best_line": "Over 2.5"}}}
          for i, e in enumerate(edges)]
    vs.append({"eventId": "sr:match:x", "verdict": "NO_BET",
               "value_edge": None})
    return vs


class P0LiveCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, data):
        with open(os.path.join(self.dir, name), "w") as f:
            if isinstance(data, str):
                f.write(data)
            else:
                json.dump(data, f)

    def section(self, vs=None, events=None):
        return br.p0_live_section(vs if vs is not None else verdicts(),
                                  events=events or [],
                                  run_dir=self.dir, date=DATE)


class TestAbsentResults(P0LiveCase):
    def test_all_blocks_render_with_honest_placeholders(self):
        html = self.section()
        for marker in ("Claims table", "Incremental-information test",
                       # Test-change-reason (lane 114): the
                       # heading drops the internal check code.
                       # Lane 119: margin removal and harm
                       # headings print in full words.
                       "Edge distribution",
                       "Bookmaker margin removal method",
                       "Goal rich harm status",
                       "Daily bundle ledger hash", "Candidate coverage"):
            self.assertIn(marker, html)
        self.assertIn("not yet available", html)
        self.assertIn("placeholder, not a pass", html)
        # Absent harm result is not enough evidence, never safe.
        self.assertIn("not enough evidence, or not yet run", html)
        self.assertNotIn("<b>safe</b>", html)
        # No edge claim without the information test.
        self.assertIn("Not claimed", html)
        # No ledger hash claimed without an entry.
        self.assertIn("no ledger hash is claimed", html)

    def test_claims_table_thresholds(self):
        html = self.section()
        self.assertIn("300 resolved per bin", html)
        self.assertIn("7 days", html)
        self.assertIn("80% closing-price coverage", html)
        self.assertIn("labelled soft", html)
        self.assertIn("never a promotion or claims gate", html)

    def test_edge_distribution_counts(self):
        html = self.section()
        # Test-change-reason (lane 114): counts and points
        # print in full words in the edge distribution.
        self.assertIn("6 selections with a recorded edge", html)
        self.assertIn("4 of 6 (66.7%) claim a positive edge", html)
        self.assertIn("1 claim at least 10 points", html)
        # Test-change-reason (lane 119): minimum and
        # maximum print in full words in the edge panel.
        self.assertIn("maximum +12.0", html)

    def test_no_edges_is_unavailable_not_zero(self):
        html = self.section(vs=[{"eventId": "a", "verdict": "NO_BET",
                                 "value_edge": None}])
        self.assertIn("Edge distribution unavailable", html)

    def test_devig_live_power_shadow_record_only(self):
        html = self.section()
        # Test-change-reason (lane 114): full words, and the
        # internal phase code no longer prints for the reader.
        # Lane 119: the margin removal method prints plainly.
        self.assertIn(
            "Live method: <b>Shin for three outcome books, power "
            "otherwise, the earlier live method", html)
        self.assertIn("No margin removal result file", html)

    def test_board_fingerprint_labelled_not_ledger(self):
        self.write("verdicts.json", {"verdicts": []})
        html = self.section()
        self.assertIn("Board fingerprint", html)
        self.assertIn("not a ledger commitment", html)
        self.assertIn("sha256", html)


class TestSuppliedJson(P0LiveCase):
    def test_blocked_claim_withheld_allowed_claim_shown(self):
        self.write("claims_%s.json" % DATE, {"claims": [
            {"kind": "hit_rate", "text": "SECRET-BLOCKED-TEXT",
             "n_per_bin": 10, "days": 2, "ci": None},
            {"kind": "clv", "text": "CLV +1.2% (soft)",
             "coverage": 0.9, "labelled_soft": True},
        ]})
        html = self.section()
        self.assertNotIn("SECRET-BLOCKED-TEXT", html)
        self.assertIn("BLOCKED", html)
        self.assertIn("CLV +1.2% (soft)", html)
        self.assertIn("Allowed by claims policy", html)

    def test_information_test_file_renders_rows_escaped(self):
        self.write("information_test_%s.json" % DATE, {
            "status": "passed", "n": 5000, "days": 40,
            "by_tier": {"<script>x</script>": {
                "weight": 0.42, "ci": [0.1, 0.7],
                "excludes_zero": True, "n": 3000}},
            "brier_decomposition": {"reliability": 0.01}})
        html = self.section()
        self.assertIn("<b>passed</b>", html)
        self.assertIn("0.420", html)
        self.assertIn("[0.100, 0.700]", html)
        self.assertNotIn("<script>x</script>", html)
        self.assertIn("&lt;script&gt;", html)
        # Test-change-reason (lane 119): recorded extras
        # print under plain names, never field names.
        self.assertIn("Brier score breakdown", html)

    def test_information_test_p02_shape(self):
        # Shape emitted by information_test.build_report (P0-2).
        block = {"n": 4000, "days": 35, "w_hat": 0.31,
                 "w_ci": [0.05, 0.55], "brier_diff": -0.004,
                 "logloss_diff": -0.01, "clv_coverage": 0.85,
                 "murphy_engine": {"reliability": 0.01}}
        self.write("information_test.json", {
            "n_primary": 4000, "days_primary": 35,
            "r12_bars": {"min_days": 28, "min_paired_picks": 3000},
            "overall": block,
            "by_tier": {"top5": block, "obscure": dict(
                block, w_ci=[-0.2, 0.4])},
            "claims_recommendation": {
                "top5": "top5: engine adds information"}})
        html = self.section()
        # Test-change-reason (lane 119): the panel prints the
        # learned engine weight and sample size requirements
        # in full words at the same values.
        self.assertIn("learned engine weight 0.310", html)
        self.assertIn("Sample size requirements: 35 of 28 days "
                      "and 4000 of 3000 paired picks", html)
        self.assertIn("engine adds information", html)
        self.assertIn("<td>yes</td>", html)   # top5 CI excludes 0
        self.assertIn("<td>no</td>", html)    # obscure CI includes 0

    def test_harm_file_renders_harm_loudly(self):
        self.write("goals_rich_harm_%s.json" % DATE, {
            "status": "HARM", "scored_days": 9,
            "primary_pooled": {"n": 120, "mean_diff_per_unit": -0.05,
                               "cs_lo": -0.09, "cs_hi": -0.03,
                               "status": "HARM"},
            "by_category": {"three_odds": {"n": 80, "status": "HARM"}},
            "kill_switch_current": False,
            "recommendation": "Flag to the owner SAME DAY."})
        html = self.section()
        # Test-change-reason (lane 119): the harm status
        # prints in plain words at the same strength.
        self.assertIn("<b>harm found</b>", html)
        self.assertIn("class='warn'", html)
        self.assertIn("SAME DAY", html)
        self.assertIn("kill switch currently False", html)

    def test_ledger_jsonl_last_entry_and_chain(self):
        ledger = br._p0_import("daily_bundle_ledger")
        self.assertIsNotNone(ledger)
        e1 = ledger.commit({"date": "2026-12-13", "picks": []},
                           committed_at="2026-12-13T05:00:00+01:00")
        e2 = ledger.commit({"date": DATE, "picks": [1]},
                           prev_hash=e1["entry_hash"],
                           committed_at="2026-12-14T05:00:00+01:00")
        self.write("bundle_ledger.jsonl",
                   json.dumps(e1) + "\n" + json.dumps(e2) + "\n")
        html = self.section()
        self.assertIn(e2["bundle_hash"], html)
        self.assertIn(e2["entry_hash"], html)
        self.assertIn("Chain check: intact (2 entries)", html)

    def test_candidate_coverage_file(self):
        self.write("candidate_coverage_%s.json" % DATE,
                   {"fixtures": 180, "offered": 9000, "logged": 8990,
                    "coverage_share": 0.999, "contradictions": []})
        html = self.section()
        # Test-change-reason (lane 119): candidate counts
        # print as labelled values, never field assignments.
        self.assertIn("offered 9000", html)
        self.assertIn("logged 8990", html)

    def test_devig_shadow_report_file(self):
        self.write("devig_shadow_%s.json" % DATE, {
            "status": "insufficient_data", "n_books": 42,
            "methods": {"shadow": {"slope": 0.98, "brier": 0.21},
                        "proportional": {"slope": 0.9, "brier": 0.22}}})
        html = self.section()
        # Test-change-reason (lane 119): the bookmaker
        # count prints under its plain name.
        self.assertIn("bookmaker count 42", html)
        self.assertIn("shadow slope 0.980", html)

    def test_p0_live_integration_report_consumed(self):
        # Shape emitted by p0_live.py (integration slice).
        self.write("p0_live_report.json", {
            "claims_table": [{"claim": "Forecasting edge over market",
                              "kind": "forecasting_edge",
                              "violations": ["needs information test"],
                              "publishable": False}],
            "harm_monitor": {"status": "INSUFFICIENT",
                             "scored_days": 0,
                             "primary_pooled": {"n": 0,
                                                "status": "INSUFFICIENT"},
                             "by_category": {},
                             "recommendation": "keep collecting"},
            "bundle_ledger": {"written": True, "entry": {
                "date": DATE, "bundle_hash": "b" * 64,
                "entry_hash": "e" * 64, "prev_hash": "0" * 64,
                "committed_at": "2026-12-14T01:00:00+00:00",
                "algorithm": "none"}}})
        self.write("devig_live.jsonl",
                   json.dumps({"method": "shin", "decides": True})
                   + "\n" + json.dumps(
                       {"method": "power", "decides": True}) + "\n")
        vs = verdicts()
        vs[0]["devig_method_live"] = "shin"
        html = self.section(vs=vs)
        self.assertIn("Not publishable yet", html)
        # Test-change-reason (lane 119): recorded statuses
        # print in lower case plain words.
        self.assertIn("<b>insufficient</b>", html)
        self.assertIn("b" * 64, html)
        self.assertIn(
            "Shin for three outcome books, power otherwise, live",
            html)
        # Test-change-reason (lane 119): recorded method
        # counts print as plain labelled pairs.
        self.assertIn("2 marked live and deciding", html)

    def test_corrupt_json_fails_open(self):
        self.write("information_test_%s.json" % DATE, "{not json")
        self.write("goals_rich_harm_%s.json" % DATE, "{also not")
        html = self.section()  # must not raise
        self.assertIn("could not be read as JSON", html)
        self.assertIn("Claims table", html)

    def test_date_stamped_file_wins_over_undated(self):
        self.write("candidate_coverage.json", {"offered": 1})
        self.write("candidate_coverage_%s.json" % DATE,
                   {"offered": 9000})
        html = self.section()
        # Test-change-reason (lane 119): candidate counts
        # print as labelled values, never field assignments.
        self.assertIn("offered 9000", html)


if __name__ == "__main__":
    unittest.main()
