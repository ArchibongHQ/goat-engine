"""Oracle exact-bind identity (Peter, 16 Dec 2026).

Oracle's booking app (apps/booking/src/resolveSelection.ts,
resolveBookAs) proves identity by exact equality on
(market name, specifier, outcome) -- never by marketId, which is an
output of the bind, not an input to it. GOAT instead keyed on the
analysis-time market_id and only repaired it for hcp specifiers,
then the checklist re-failed the correctly bound leg whenever the
id pair was not on a hand-maintained alias whitelist (14/16 on
16 Dec 2026, after 20/16 and 29/14 before it). These tests pin
the Oracle rule for every market family.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import book_slips_api as BSA
import run_checklist as RC


def payload(markets):
    return {"bizCode": 10000, "data": {
        "gameId": "1", "matchStatus": "Not start",
        "estimateStartTime": 4102444800000, "markets": markets}}


OU = {"id": "999", "name": "Over/Under", "specifier": "total=2.5",
      "status": 0, "outcomes": [
          {"id": "12", "desc": "Over 2.5", "odds": "1.90"},
          {"id": "13", "desc": "Under 2.5", "odds": "1.90"}]}


def ou_leg(**kw):
    out = {"eventId": "sr:match:1", "home": "A", "away": "B",
           "market": "Over/Under", "outcome": "Over 2.5",
           "market_id": "18", "specifier": "total=2.5", "odds": 1.90,
           "bookAs": {"market_id": "18", "market_name": "Over/Under",
                      "selection_desc": "Over 2.5",
                      "specifier": "total=2.5"}}
    out.update(kw)
    return out


class TestExactBindIdentity(unittest.TestCase):
    def test_non_hcp_exact_triple_binds_under_corrected_id(self):
        sel, reason, audit = BSA.bind_leg(
            ou_leg(), {"sr:match:1": payload([OU])}, {})
        self.assertIsNone(reason)
        self.assertEqual(sel["marketId"], "999")
        self.assertEqual(audit.get("market_id_corrected_from"), "18")

    def test_ambiguous_exact_triple_drops_never_guesses(self):
        twin = dict(OU, id="998")
        sel, reason, audit = BSA.bind_leg(
            ou_leg(), {"sr:match:1": payload([OU, twin])}, {})
        self.assertIsNone(sel)
        self.assertEqual(reason, "ambiguous")
        self.assertTrue(RC.drop_reason_allowed("ambiguous"))

    def test_checklist_identity_is_triple_not_id_whitelist(self):
        # Any id pair passes when name+specifier+outcome are exact...
        self.assertTrue(RC.bound_triple_matches(
            {"bound_market_id": "999", "bound_specifier": "total=2.5",
             "bound_market": "Over/Under", "bound_outcome": "Over 2.5"},
            {"market_id": "18", "specifier": "total=2.5",
             "market": "Over/Under", "outcome": "Over 2.5"}))
        # ...and any triple difference still fails, id match or not.
        self.assertFalse(RC.bound_triple_matches(
            {"bound_market_id": "18", "bound_specifier": "total=2.5",
             "bound_market": "Over/Under", "bound_outcome": "Under 2.5"},
            {"market_id": "18", "specifier": "total=2.5",
             "market": "Over/Under", "outcome": "Over 2.5"}))
        self.assertFalse(RC.bound_triple_matches(
            {"bound_market_id": "999", "bound_specifier": "total=3.5",
             "bound_market": "Over/Under", "bound_outcome": "Over 2.5"},
            {"market_id": "18", "specifier": "total=2.5",
             "market": "Over/Under", "outcome": "Over 2.5"}))

    def test_scored_share_module_syncs_to_run_folder(self):
        # build_report imports scored_share lazily; absent from the
        # run folder it fail-opens and the checklist then FAILs
        # an-scored-share on a missing file (16 Dec 2026).
        m = json.load(open(os.path.join(
            os.path.dirname(__file__), "..",
            "gate_modules_manifest.json")))
        self.assertIn("scored_share.py",
                      m["import_closure"] + m["modules"])
        self.assertIn("no_bet_codes.py",
                      m["import_closure"] + m["modules"])


if __name__ == "__main__":
    unittest.main()
