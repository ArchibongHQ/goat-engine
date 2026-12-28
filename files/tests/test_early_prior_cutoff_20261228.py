"""Lane 4492: early enrich prior cutoff mirror, lane 4459 item 5.

Lane 4484 gave enrich_v2 a lawful per-fixture prior and named the
early_enrich_v2 mirror owed. The early script still built one run-wide
season pool with no kickoff cutoff, so an early fixture prior could
contain matches played after its kickoff. These tests pin the mirror:
parse_stats_doc carries the kickoff uts, team_rates builds the prior
through prior_cutoff.build_prior with suspect and own-window inputs,
every family row is stamped, and no run-wide pool remains.

The early script runs its pipeline at import, so it is never imported
here. parse_stats_doc is extracted by syntax tree and run alone; the
wiring is pinned in source. Prior arithmetic is pinned by the lane
4484 tests and is not duplicated.
"""
import ast
import os
import unittest

EARLY = os.path.join(os.path.dirname(__file__), "..", "early_enrich_v2.py")


def early_source():
    with open(EARLY, encoding="utf-8") as fh:
        return fh.read()


def load_parse_stats_doc():
    tree = ast.parse(early_source())
    keep = [node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "STAT_NAMES"
                    for t in node.targets)
            or isinstance(node, ast.FunctionDef)
            and node.name == "parse_stats_doc"]
    namespace = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), EARLY, "exec"),
         namespace)
    return namespace["parse_stats_doc"]


class EarlyPriorCutoffTest(unittest.TestCase):
    def test_parse_stats_doc_carries_kickoff_uts(self):
        parse = load_parse_stats_doc()
        doc = {"match": {"_seasonid": 7, "_id": 42,
                         "time": {"uts": 1234567}},
               "statistics": {"values": {}}}
        out = parse(doc)
        self.assertEqual(out["uts"], 1234567)
        self.assertEqual(out["season_id"], 7)
        self.assertEqual(out["match_id"], 42)

    def test_parse_stats_doc_absent_uts_stays_none(self):
        parse = load_parse_stats_doc()
        doc = {"match": {"_seasonid": 7, "_id": 42},
               "statistics": {"values": {}}}
        self.assertIsNone(parse(doc)["uts"])

    def test_no_run_wide_pool_remains(self):
        src = early_source()
        for name in ("season_mean", "global_mean", "season_sums"):
            self.assertFalse(name in src, name + " pool remains")

    def test_team_rates_builds_prior_with_cutoff_inputs(self):
        src = early_source()
        for needle in ("from prior_cutoff import build_prior", "prior_rows",
                       "parse_ko(ev[\"kickoff_wat\"]).timestamp()",
                       "suspect=suspect, own_match_ids=last5"):
            self.assertTrue(needle in src, "missing wiring: " + needle)

    def test_every_family_row_stamped(self):
        src = early_source()
        for field in ("league_mean_prior", "prior_denominator",
                      "prior_source", "prior_cutoff_uts",
                      "prior_suspect_excluded",
                      "prior_own_window_overlap"):
            self.assertTrue(field in src, "missing stamp: " + field)


if __name__ == "__main__":
    unittest.main()
