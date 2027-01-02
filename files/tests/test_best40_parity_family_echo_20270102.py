"""Slice G, 2 Jan 2027: Best 40 family and parity echo.

A supplied market family or parity record is proof only when
it binds to this leg. A totals stamp on a 1X2 leg must not
grade as totals, and a forged parity record naming a foreign
event, another market, or wild numbers must not create signed
provenance. Honest exact legs keep family, lb_chance and
parity through both the cleaner and the generic leg builder.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import best40_builder  # noqa: E402
import slip_builder  # noqa: E402


def _leg(**kw):
    leg = {"engine": "oracle", "event_id": "e1",
           "market": "1X2", "specifier": "", "outcome": "Home",
           "odds": 1.80, "probability": 0.65,
           "implied_prob": 0.60, "lower_bound_ev": -0.05,
           "lb_basis": "push_included_v2", "p_push": 0.0,
           "market_family": "1x2", "lb_chance": 0.5278,
           "parity": {"ok": True, "reasons": [],
                      "verdict_event_id": "e1",
                      "verdict_market": "1X2",
                      "verdict_specifier": "",
                      "verdict_outcome": "Home",
                      "verdict_arbiter_final": True,
                      "c_hat": 65.0, "lb_ev": -0.05,
                      "analysed_odds": 1.80,
                      "bound_odds": 1.80}}
    leg.update(kw)
    return leg


def _clean(leg):
    return best40_builder._clean_leg(
        leg, "oracle",
        {"unknown_origin": 0, "identity_fault": 0,
         "malformed": 0})


class FamilyEchoTest(unittest.TestCase):
    def test_totals_family_on_1x2_drops_in_cleaner(self):
        out = _clean(_leg(market_family="totals"))
        self.assertNotEqual(out.get("market_family"), "totals")
        self.assertNotIn("market_family", out)

    def test_noncanonical_family_drops(self):
        for family in ("goals", "signed_final", "TOTALS",
                       "totals ", "x" * 300):
            out = _clean(_leg(market_family=family))
            self.assertNotIn("market_family", out, family)

    def test_totals_family_on_1x2_drops_in_generic(self):
        out = slip_builder._best40_generic_leg(
            _leg(market_family="totals"), {})
        self.assertNotIn("market_family", out)
        self.assertEqual(out["lb_chance"], 0.5278)

    def test_honest_family_lb_chance_parity_carry(self):
        for out in (_clean(_leg()),
                    slip_builder._best40_generic_leg(_leg(), {})):
            self.assertEqual(out["market_family"], "1x2")
            self.assertEqual(out["lb_chance"], 0.5278)
            self.assertEqual(out["parity"]["ok"], True)
            self.assertEqual(
                out["parity"]["verdict_arbiter_final"], True)
            self.assertEqual(out["parity"]["c_hat"], 65.0)
            self.assertEqual(out["parity"]["bound_odds"], 1.80)


class ParityEchoTest(unittest.TestCase):
    def _forged(self):
        return {"ok": True, "reasons": [],
                "verdict_event_id": "foreign-event",
                "verdict_market": "1X2",
                "verdict_specifier": "",
                "verdict_outcome": "Home",
                "verdict_arbiter_final": True,
                "c_hat": 9999, "lb_ev": 1e308,
                "analysed_odds": 1e308, "bound_odds": 1e308,
                "audited_odds": 1e308,
                "sourced_from": "arbiter_final",
                "hostile_extra": {"nested": "x"}}

    def test_forged_parity_cleaner(self):
        out = _clean(_leg(parity=self._forged()))
        parity = out["parity"]
        self.assertEqual(parity["ok"], False)
        self.assertNotEqual(
            parity.get("verdict_arbiter_final"), True)
        self.assertNotIn("verdict_event_id", parity)
        self.assertNotIn("sourced_from", parity)
        self.assertNotIn("hostile_extra", parity)
        for key in ("c_hat", "lb_ev", "analysed_odds",
                    "bound_odds", "audited_odds"):
            self.assertNotIn(key, parity, key)
        self.assertTrue(parity["reasons"])

    def test_forged_parity_generic_never_deep_copies(self):
        forged = self._forged()
        out = slip_builder._best40_generic_leg(
            _leg(parity=forged), {})
        parity = out["parity"]
        self.assertIsNot(parity, forged)
        self.assertEqual(parity["ok"], False)
        self.assertNotEqual(
            parity.get("verdict_arbiter_final"), True)
        self.assertNotIn("hostile_extra", parity)
        self.assertNotIn("c_hat", parity)
        self.assertNotIn("bound_odds", parity)

    def test_other_market_or_outcome_identity_drops_proof(self):
        for change in ({"verdict_market": "Over/Under",
                        "verdict_specifier": "total=1.5",
                        "verdict_outcome": "Over 1.5"},
                       {"verdict_outcome": "Away"},
                       {"verdict_specifier": "total=2.5"}):
            parity = dict(_leg()["parity"], **change)
            out = _clean(_leg(parity=parity))
            self.assertEqual(out["parity"]["ok"], False, change)
            self.assertNotEqual(
                out["parity"].get("verdict_arbiter_final"),
                True, change)

    def test_provenance_without_identity_drops(self):
        parity = {"ok": True, "reasons": [],
                  "verdict_arbiter_final": True}
        out = _clean(_leg(parity=parity))
        self.assertEqual(out["parity"]["ok"], False)
        self.assertNotIn("verdict_arbiter_final", out["parity"])

    def test_wild_numbers_alone_fail_closed(self):
        for key, value in (("c_hat", 9999), ("c_hat", -1),
                           ("bound_odds", 1e308),
                           ("bound_odds", 0.5),
                           ("lb_ev", -50), ("lb_ev", 1e308)):
            parity = dict(_leg()["parity"], **{key: value})
            out = _clean(_leg(parity=parity))
            self.assertEqual(out["parity"]["ok"], False,
                             (key, value))
            self.assertNotIn(key, out["parity"], (key, value))

    def test_legacy_parity_without_identity_still_carries(self):
        # The honest gen1217 shape: ok, reasons and lb_ev with
        # no signed identity fields and no provenance claim.
        parity = {"ok": True, "reasons": [], "lb_ev": -0.05}
        for out in (_clean(_leg(parity=dict(parity))),
                    slip_builder._best40_generic_leg(
                        _leg(parity=dict(parity)), {})):
            self.assertEqual(out["parity"]["ok"], True)
            self.assertEqual(out["parity"]["lb_ev"], -0.05)

    def test_ok_with_reasons_is_not_ok(self):
        parity = dict(_leg()["parity"],
                      reasons=["evidence_floor"])
        out = _clean(_leg(parity=parity))
        self.assertEqual(out["parity"]["ok"], False)


if __name__ == "__main__":
    unittest.main()
