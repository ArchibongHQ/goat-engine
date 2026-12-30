"""One-fixture proof harness tests, 29 December 2026.

Booking mocked, codes zero, featured 12 first plus exactly 51,
gaps named Not publicly available at weight zero, broken inputs
refuse by name.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import one_fixture_proof as proof  # noqa: E402

FIXTURE = {"eventId": "sr:match:78154050",
           "home": "Point Fortin FC", "away": "Eagles FC"}
CENSUS = {"eventId": "sr:match:78154050", "enrichment_ran": True,
          "fields": {"xg_home": {"state": "unavailable"},
                     "form_home": {"state": "accepted"},
                     "lineups": {"state": "quarantined"}}}
FINAL = {"eventId": "sr:match:78154050", "signed": True,
         "market": "Totals Over 1.5", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.45}


class OneFixtureProofTest(unittest.TestCase):
    def test_shape_featured_first_51_codes_zero(self):
        out = proof.run_one_fixture_proof(FIXTURE, CENSUS, FINAL)
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["featured_12"]), 12)
        self.assertEqual(len(out["adopted_51"]), 51)
        self.assertEqual(out["row_order"],
                         ["featured_12", "adopted_51"])
        self.assertEqual(out["codes_count"], 0)
        self.assertEqual(out["codes"], {})
        self.assertFalse(out["booked"])
        self.assertEqual(out["booking"]["booking"], "mocked")

    def test_gaps_named_weight_zero_never_invented(self):
        out = proof.run_one_fixture_proof(FIXTURE, CENSUS, FINAL)
        names = {g["field"] for g in out["gaps"]}
        self.assertEqual(names, {"xg_home", "lineups"})
        for gap in out["gaps"]:
            self.assertEqual(gap["display"], "Not publicly available")
            self.assertEqual(gap["weight"], 0)

    def test_no_bet_with_reason_passes_codes_zero(self):
        out = proof.run_one_fixture_proof(
            FIXTURE, CENSUS,
            {"eventId": "sr:match:78154050", "no_bet": True, "reason": "market gone"})
        self.assertTrue(out["ok"])
        self.assertTrue(out["no_bet"])
        self.assertEqual(out["codes_count"], 0)

    def test_broken_inputs_refuse_by_name(self):
        cases = [
            ({}, CENSUS, FINAL, "fixture_event_id_missing"),
            (FIXTURE, {}, FINAL, "enrichment_census_missing"),
            (FIXTURE, {"eventId": "sr:match:1"}, FINAL,
             "census_fixture_mismatch"),
            (FIXTURE, CENSUS, {"eventId": "sr:match:78154050", "market": "Totals Over 1.5"},
             "final_not_signed"),
            (FIXTURE, CENSUS,
             {"eventId": "sr:match:78154050", "signed": True, "market": "Under 2.5"},
             "banned_market:under 2.5"),
            (FIXTURE, CENSUS, {"eventId": "sr:match:78154050", "no_bet": True},
             "no_bet_reason_missing"),
            (dict(FIXTURE, simulated=True), CENSUS, FINAL,
             "simulated_fixture_banned"),
        ]
        for fixture, census, final, reason in cases:
            out = proof.run_one_fixture_proof(fixture, census, final)
            self.assertFalse(out["ok"], reason)
            self.assertIn(reason, out["reasons"])
            self.assertEqual(out["codes_count"], 0)

    def test_mock_book_mints_nothing(self):
        out = proof.mock_book([{"category": "x"}] * 63)
        self.assertEqual(out["codes"], {})
        self.assertEqual(out["codes_count"], 0)
        self.assertFalse(out["booked"])



class BlockersTest(unittest.TestCase):
    def test_final_in_rows_and_identity_required(self):
        out=proof.run_one_fixture_proof(FIXTURE,CENSUS,FINAL)
        self.assertEqual(out["adopted_51"][0]["legs"][0]["market"],"Totals Over 1.5")
        for c,f,r in [({ "enrichment_ran":True},FINAL,"census_event_id_missing"),(CENSUS,{"signed":True,"market":"Over 1.5"},"final_event_id_missing")]:
            o=proof.run_one_fixture_proof(FIXTURE,c,f); self.assertIn(r,o["reasons"])
    def test_gap_states_and_banned_forms(self):
        c=dict(CENSUS,fields={k:{"state":k} for k in ("claimed","answered","expired","weird","accepted")})
        out=proof.run_one_fixture_proof(FIXTURE,c,FINAL)
        self.assertEqual({g["field"] for g in out["gaps"]},{"claimed","answered","expired","weird"})
        for m in ("GG-No","BTTS - No","Both Halves Under 1.5 Yes","Totals UNDER 3.5"):
            o=proof.run_one_fixture_proof(FIXTURE,CENSUS,dict(FINAL,market=m)); self.assertFalse(o["ok"],m)
        o=proof.run_one_fixture_proof(FIXTURE,CENSUS,dict(FINAL,market="Both Halves Under 1.5 No")); self.assertTrue(o["ok"])


class BlockFixTest(unittest.TestCase):
    """Regression tests for the 30 Dec 2026 fresh-review BLOCK."""

    def test_banned_selection_in_outcome_refuses(self):
        for market, outcome in (
                ("Both Teams To Score", "No"),
                ("GG", "No"),
                ("Totals", "Under 2.5"),
                ("Both Halves Under 1.5", "Yes")):
            final = dict(FINAL, market=market, specifier="",
                         outcome=outcome)
            out = proof.run_one_fixture_proof(FIXTURE, CENSUS, final)
            self.assertFalse(out["ok"], (market, outcome))
            self.assertTrue(
                any(r.startswith("banned_market:")
                    for r in out["reasons"]), out["reasons"])
        allowed = dict(FINAL, market="Both Halves Under 1.5",
                       specifier="", outcome="No")
        out = proof.run_one_fixture_proof(FIXTURE, CENSUS, allowed)
        self.assertTrue(out["ok"], out)

    def test_outcome_and_specifier_required_and_carried(self):
        for drop, reason in (("outcome", "final_outcome_missing"),
                             ("specifier", "final_specifier_missing")):
            final = {k: v for k, v in FINAL.items() if k != drop}
            out = proof.run_one_fixture_proof(FIXTURE, CENSUS, final)
            self.assertFalse(out["ok"], drop)
            self.assertIn(reason, out["reasons"])
        out = proof.run_one_fixture_proof(FIXTURE, CENSUS, FINAL)
        leg = out["adopted_51"][0]["legs"][0]
        self.assertEqual(leg["specifier"], "total=1.5")
        self.assertEqual(leg["outcome"], "Over 1.5")
        # Empty specifier is the canonical identity for markets
        # without a line, so a present empty string still passes.
        final = dict(FINAL, market="Double Chance", specifier="",
                     outcome="Home or Draw")
        out = proof.run_one_fixture_proof(FIXTURE, CENSUS, final)
        self.assertTrue(out["ok"], out)

    def test_empty_census_refuses(self):
        cases = [
            ({"eventId": FIXTURE["eventId"]},
             "census_fields_missing"),
            ({"eventId": FIXTURE["eventId"], "enrichment_ran": True},
             "census_fields_missing"),
            ({"eventId": FIXTURE["eventId"], "enrichment_ran": True,
              "fields": {}}, "census_fields_missing"),
            ({"eventId": FIXTURE["eventId"], "enrichment_ran": True,
              "fields": []}, "census_fields_missing"),
            ({"eventId": FIXTURE["eventId"],
              "fields": {"xg_home": {"state": "accepted"}}},
             "enrichment_ran_missing"),
            ({"eventId": FIXTURE["eventId"], "enrichment_ran": False,
              "fields": {"xg_home": {"state": "accepted"}}},
             "enrichment_not_run"),
        ]
        for census, reason in cases:
            out = proof.run_one_fixture_proof(FIXTURE, census, FINAL)
            self.assertFalse(out["ok"], census)
            self.assertIn(reason, out["reasons"])

    def test_sportradar_id_and_odds_validated(self):
        for event_id in ("12345", "sr:match:abc", "sr:match:",
                         "match:78154050"):
            fixture = dict(FIXTURE, eventId=event_id)
            census = dict(CENSUS, eventId=event_id)
            final = dict(FINAL, eventId=event_id)
            out = proof.run_one_fixture_proof(fixture, census, final)
            self.assertFalse(out["ok"], event_id)
            self.assertIn("fixture_event_id_invalid", out["reasons"])
        for odds in (None, 0, 1, 1.0, -1.5, "1.45", True,
                     float("nan"), float("inf")):
            final = dict(FINAL, odds=odds)
            out = proof.run_one_fixture_proof(FIXTURE, CENSUS, final)
            self.assertFalse(out["ok"], odds)
            self.assertIn("final_odds_invalid", out["reasons"])


if __name__ == "__main__":
    unittest.main()
