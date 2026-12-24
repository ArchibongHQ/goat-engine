"""All-markets consideration regressions, 24 Dec 2026.

Peter directive: every SportyBet Nigeria fixture is analysed one by
one and every offered market is considered. Considered must not be
confused with scored or selectable. These tests pin exact identity
through story legs, the outcome manifest, candidate log and Arbiter
card manifest, plus a reconciliation audit that states each stage
with its own denominator.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import arbiter_producers as ap
import candidate_log as cl
from market_manifest import build_manifest, validate_manifest
from market_register import classify_market
from selector_market_mapping import exact_identity_for_leg


def _event(markets):
    return {"eventId": "e1", "home": "Home", "away": "Away",
            "odds": {"markets": markets}}


def _mkt(name, outcomes, specifier="", status=0, desc=None):
    return {"id": name, "name": name, "desc": desc or name,
            "specifier": specifier, "status": status,
            "outcomes": outcomes}


class TestExactStoryIdentity(unittest.TestCase):
    def test_canonical_legs_carry_raw_market_specifier_outcome(self):
        cases = [
            ({"market": "Team Over", "team": "home", "line": 1.5,
              "specifier": "total=1.5"},
             ("Home O/U", "total=1.5", "Over 1.5")),
            ({"market": "AH", "team": "away", "line": -1.0,
              "specifier": "hcp=-1", "outcome_label": "Away (+1)"},
             ("Handicap", "hcp=-1", "Away (+1)")),
            ({"market": "BTTS", "line": None, "specifier": ""},
             ("GG/NG", "", "Yes")),
            ({"market": "Both Halves Under 1.5 - No", "line": None,
              "specifier": ""},
             ("Both Halves Under X.5", "total=1.5", "No")),
            ({"market": "Over/Under", "line": 2.5,
              "specifier": "total=2.5", "direction": "under"},
             ("Over/Under", "total=2.5", "Under 2.5")),
            ({"market": "Clean Sheet", "team": "away", "outcome": "No",
              "line": None, "specifier": ""},
             ("Away Team Clean Sheet", "", "No")),
        ]
        for leg, expected in cases:
            ident = exact_identity_for_leg(leg)
            self.assertEqual(
                (ident["market_name"], ident["specifier"],
                 ident["outcome"]), expected, leg)

    def test_manifest_prices_story_leg_without_explicit_outcome(self):
        ev = _event([
            _mkt("Home O/U", {"Over 1.5": 1.8, "Under 1.5": 2.0},
                 "total=1.5"),
            _mkt("GG/NG", {"Yes": 1.9, "No": 1.9}),
            _mkt("Both Halves Under X.5", {"Yes": 2.2, "No": 1.65},
                 "total=1.5"),
        ])
        legs = [
            {"market": "Team Over", "team": "home", "line": 1.5,
             "specifier": "total=1.5"},
            {"market": "BTTS", "line": None, "specifier": ""},
            {"market": "Both Halves Under 1.5 - No", "line": None,
             "specifier": ""},
        ]
        for leg in legs:
            leg.update(exact_identity_for_leg(leg))
        mf = build_manifest(ev, priced_legs=legs)
        self.assertEqual(validate_manifest(mf), [])
        self.assertEqual(mf["counts"]["priced_selectable"], 3)
        self.assertEqual(mf["counts"]["banned_direction"], 3)
        self.assertEqual(mf["counts"]["market_unmodeled"], 0)
        by_outcome = {(r["market"], r["outcome"]): r["disposition"]
                      for r in mf["rows"]}
        self.assertEqual(
            by_outcome[("Both Halves Under X.5", "No")],
            "priced_selectable")
        self.assertEqual(
            by_outcome[("Both Halves Under X.5", "Yes")],
            "banned_direction")

    def test_blank_name_uses_desc_identity_not_duplicate(self):
        ev = _event([
            _mkt("", {"Yes": 1.2, "No": 4.0},
                 desc="Any Team To Score 2 or More Goals in a Row"),
            _mkt("", {"Yes": 1.9, "No": 1.9},
                 desc="Any Team To Score 3 or More Goals in a Row"),
        ])
        mf = build_manifest(ev)
        self.assertEqual(mf["counts"]["duplicate_offer"], 0)
        self.assertEqual(mf["counts"]["record_only"], 4)
        self.assertEqual({row["market"] for row in mf["rows"]}, {
            "Any Team To Score 2 or More Goals in a Row",
            "Any Team To Score 3 or More Goals in a Row"})
        self.assertEqual({row["family"] for row in mf["rows"]},
                         {"consecutive_goals"})

    def test_winning_method_is_named_record_only_not_unmapped(self):
        cls = classify_market(
            "Winning Method", "Winning Method (whole round)")
        self.assertEqual(cls["family"], "winning_method")
        self.assertEqual(cls["stage"], "record_only")
        self.assertIn("overtime", cls["reason"])


    def test_inactive_unmapped_and_priced_sibling_stay_named(self):
        ev = _event([
            _mkt("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9},
                 "total=2.5"),
            _mkt("Over/Under", {"Over 3.5": 2.4, "Under 3.5": 1.55},
                 "total=3.5"),
            _mkt("Quantum Market", {"Yes": 2.0, "No": 2.0}),
            _mkt("Suspended Market", {}, "total=2.5", status=1),
        ])
        mf = build_manifest(ev, priced_legs=[{
            "market_name": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5"}])
        self.assertEqual(validate_manifest(mf), [])
        self.assertEqual(mf["counts"]["priced_selectable"], 1)
        self.assertEqual(mf["counts"]["invalid_offer"], 1)
        rows = {(row["market"], row["specifier"], row["outcome"]):
                row for row in mf["rows"]}
        self.assertEqual(
            rows[("Over/Under", "total=3.5", "Over 3.5")]
            ["disposition"], "market_unmodeled")
        self.assertEqual(
            rows[("Quantum Market", "", "Yes")]["reason"],
            "new_family_unmapped")


class TestCandidateExactIdentity(unittest.TestCase):
    def test_specifier_joins_exact_line_not_first_same_outcome(self):
        ev = _event([
            _mkt("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9},
                 "total=2.5"),
            _mkt("Over/Under", {"Over 2.5": 2.4, "Under 2.5": 1.55},
                 "total=3.5"),
        ])
        cand = {"eid": "e1", "market": "Over/Under",
                "specifier": "total=3.5", "outcome": "Over 2.5",
                "odds": 2.4, "family": "totals", "raw": 0.45,
                "imp": 0.40, "eligible": True, "in_set": True}
        rows, extra = cl.build_rows([ev], [cand], [], "2026-12-24")
        priced = [r for r in rows if r["priced"]]
        self.assertEqual(extra["unmatched_candidates"], 0)
        self.assertEqual(len(priced), 1)
        self.assertEqual(priced[0]["specifier"], "total=3.5")
        self.assertEqual(priced[0]["odds"], 2.4)

    def test_missing_specifier_ambiguous_candidate_not_guessed(self):
        ev = _event([
            _mkt("Over/Under", {"Over 2.5": 1.9}, "total=2.5"),
            _mkt("Over/Under", {"Over 2.5": 2.4}, "total=3.5"),
        ])
        cand = {"eid": "e1", "market": "Over/Under", "specifier": "",
                "outcome": "Over 2.5", "odds": 1.9,
                "family": "totals", "raw": 0.55, "imp": 0.52}
        rows, extra = cl.build_rows([ev], [cand], [], "2026-12-24")
        self.assertEqual(extra["unmatched_candidates"], 1)
        self.assertEqual(extra["ambiguous_candidates"], 1)
        self.assertFalse(any(r["priced"] and r["offered"]
                             for r in rows))
        appended = [r for r in rows if not r["offered"]]
        self.assertEqual(appended[0]["join_reason"],
                         "ambiguous_missing_specifier")


class TestArbiterManifestTruth(unittest.TestCase):
    def test_goat_priced_keys_resolve_story_legs_and_stage_reasons(self):
        fixture = {"event_id": "e1", "home": "Home", "away": "Away",
                   "raw_markets": [
            {"market_name": "Home O/U", "specifier": "total=1.5",
             "outcomes": [{"outcome": "Over 1.5", "odds": 1.8},
                          {"outcome": "Under 1.5", "odds": 2.0}]},
            {"market_name": "Anytime Goalscorer", "specifier": "",
             "outcomes": [{"outcome": "Player A", "odds": 2.5}]},
            {"market_name": "Odd/Even", "specifier": "",
             "outcomes": [{"outcome": "Odd", "odds": 1.9},
                          {"outcome": "Even", "odds": 1.9}]},
            {"market_name": "Quantum Market", "specifier": "",
             "outcomes": [{"outcome": "Yes", "odds": 2.0}]},
        ]}
        leg = {"market": "Team Over", "team": "home", "line": 1.5,
               "specifier": "total=1.5"}
        priced = ap._priced_keys_from_story_legs(fixture, [leg])
        self.assertIn(("Home O/U", "total=1.5"), priced)
        rows = ap._manifest(
            fixture,
            {"market_name": "Home O/U", "specifier": "total=1.5",
             "outcome": "Over 1.5"},
            priced, "GOAT")
        by_name = {r["market_name"]: r for r in rows}
        self.assertEqual(by_name["Home O/U"]["disposition"],
                         "priced_selectable")
        self.assertEqual(by_name["Anytime Goalscorer"]["disposition"],
                         "record_only")
        self.assertEqual(by_name["Odd/Even"]["disposition"],
                         "market_unmodeled")
        self.assertIn("shadow", by_name["Odd/Even"]["reason"])
        self.assertEqual(by_name["Quantum Market"]["disposition"],
                         "market_unmodeled")
        self.assertIn("unmapped", by_name["Quantum Market"]["reason"])


class TestScoredShareExactDenominator(unittest.TestCase):
    def test_blank_name_and_specifier_rows_do_not_collapse(self):
        import scored_share
        events = [_event([
            _mkt("", {"Yes": 1.2, "No": 4.0},
                 desc="Any Team To Score 2 or More Goals in a Row"),
            _mkt("", {"Yes": 1.9, "No": 1.9},
                 desc="Any Team To Score 3 or More Goals in a Row"),
            _mkt("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9},
                 "total=2.5"),
            _mkt("Over/Under", {"Over 2.5": 2.4, "Under 2.5": 1.55},
                 "total=3.5"),
            _mkt("1X2", {"Home": 2.0}, status=1),
        ])]
        verdicts = [{"eventId": "e1"}]
        scored = {("e1", "Over/Under", "total=3.5", "Over 2.5")}
        with tempfile.TemporaryDirectory() as d:
            census = scored_share.compute_scored_share(
                d, events=events, verdicts=verdicts,
                scored_lines=scored)
        self.assertEqual(census["markets_offered"], 4)
        self.assertEqual(census["markets_scored"], 1)
        self.assertEqual(census["total_outcome_lines"], 8)
        self.assertEqual(census["scored_outcome_lines"], 1)
        self.assertEqual(
            census["by_stage"]["record_only"]["offered"], 2)
        self.assertEqual(
            census["by_stage"]["selectable"]["scored"], 1)


class TestAllMarketsAudit(unittest.TestCase):
    def test_reconciliation_states_each_denominator(self):
        import all_markets_audit as ama
        with tempfile.TemporaryDirectory() as d:
            events = [_event([
                _mkt("1X2", {"Home": 2.0, "Draw": 3.0, "Away": 4.0}),
                _mkt("Odd/Even", {"Odd": 1.9, "Even": 1.9}),
                _mkt("Anytime Goalscorer", {"Player A": 2.5}),
                _mkt("Suspended", {}, "total=2.5", status=1),
            ])]
            story = {"summary": {"market_coverage": {
                        "offered_markets_total": 3,
                        "offered_outcomes_total": 6,
                        "priced_legs_total": 2,
                        "selectable_legs_total": 1,
                        "record_only_markets_total": 1}},
                     "verdicts": [{
                         "eventId": "e1",
                         "legs": [{"market": "1X2", "team": "home"}],
                         "evaluated_not_selected": [],
                         "market_coverage": {
                             "offered_markets": 3,
                             "offered_outcomes": 6,
                             "priced_legs": 2,
                             "selectable_legs": 1,
                             "record_only_markets": 1,
                             "shadow_markets": 1,
                             "selectable_markets": 1},
                         "market_manifest": {
                             "raw_markets": 4, "raw_outcomes": 7,
                             "counts": {
                                 "priced_selectable": 1,
                                 "priced_shadow": 0,
                                 "evaluated_not_selected": 0,
                                 "banned_direction": 0,
                                 "record_only": 1,
                                 "market_unmodeled": 4,
                                 "invalid_offer": 1,
                                 "duplicate_offer": 0},
                             "unmodeled": []}}]}
            scored = {"markets_offered": 3, "markets_scored": 1,
                      "markets_logged_only": 2,
                      "scored_share": 1 / 3,
                      "scored_outcome_lines": 1,
                      "total_outcome_lines": 6}
            for name, data in (("events.json", events),
                               ("story_verdicts.json", story),
                               ("scored_share.json", scored)):
                with open(os.path.join(d, name), "w") as f:
                    json.dump(data, f)
            out = ama.audit_run(d)
        self.assertEqual(out["raw"]["market_rows"], 4)
        self.assertEqual(out["raw"]["active_market_rows"], 3)
        self.assertEqual(out["raw"]["inactive_market_rows"], 1)
        self.assertEqual(out["register"]["selectable"]["market_rows"], 1)
        self.assertEqual(out["register"]["shadow"]["market_rows"], 1)
        self.assertEqual(out["register"]["record_only"]["market_rows"], 1)
        self.assertFalse(out["verdict"]["all_scored"])
        self.assertFalse(out["verdict"]["all_selectable"])
        self.assertTrue(out["verdict"]["all_inventoried"])
        self.assertIn("not every offered market was scored",
                      out["verdict"]["plain"])


if __name__ == "__main__":
    unittest.main()
