"""EL codes leg detail: codes.json slips carry booked leg detail
with confidence and exact identity, so the BG-02 board trimmer can
read a shipped slip. Nothing is invented: a leg with no recorded
confidence carries None, and a count-only legacy entry stays
count-only. Mocks only, nothing is booked or minted."""
import importlib.util
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SAVED = {}


def _stub(name, **attrs):
    _SAVED.setdefault(name, sys.modules.get(name))
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    sys.modules[name] = mod
    return mod


_stub("market_register", is_gg_no=lambda *a, **k: False,
      is_simulated_fixture=lambda *a, **k: False,
      is_under_direction=lambda *a, **k: False)
_stub("reprice")
_stub("lineup_feed")
_stub("slip_builder",
      achieved_display_name=lambda cat, total, cfg: (cat, False, None),
      odds_target_band=lambda cat: None,
      category_rank_key=lambda cat, leg: 0)
_stub("slip_gate", leg_definition_ok=lambda cat, leg, cfg: True,
      _family_name=lambda leg: "x",
      _max_capped_legs=lambda n, cap: n,
      family_cap_for=lambda cat, cfg: {},
      _is_handicap=lambda leg: False,
      handicap_cap_for=lambda cfg: 1.0)
_stub("leg_parity",
      bound_admission_reason=lambda *a, **k: None,
      parity_required=lambda leg: False,
      ensure_lb_fields=lambda leg, odds=None: None,
      shippable_proof_ok=lambda leg: True,
      slip_admission_ok=lambda cat, leg: True,
      admission_reasons=lambda *a, **k: [],
      bind_drift=lambda leg, odds: (None, leg.get("odds"), odds),
      drift_flag=lambda leg, odds: None,
      overnight_record_exempt=lambda *a, **k: False,
      normalize_category=lambda cat: cat)
_stub("slip_eligibility")


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSA = _load("book_slips_api")
EARLY = _load("book_early_slips")
for _name, _saved in _SAVED.items():
    if _saved is None:
        sys.modules.pop(_name, None)
    else:
        sys.modules[_name] = _saved


def booked_leg(i, c_hat=80.0):
    return {"eventId": "sr:match:%d" % i, "match": "H%d v A%d" % (i, i),
            "home": "H%d" % i, "away": "A%d" % i,
            "bound_market": "Over/Under", "bound_market_id": "18",
            "bound_specifier": "total=1.5", "bound_outcome": "Over 1.5",
            "bound_outcome_id": "12", "bound_odds": 1.4,
            "analysed_odds": 1.35, "c_hat": c_hat,
            "confidence": c_hat, "confidencePct": c_hat}


class CodesLegDetail(unittest.TestCase):
    def test_codes_entry_emits_leg_detail_with_confidence(self):
        entry = {"code": "ABC123", "loadUrl": "https://x/ABC123",
                 "requested": 6, "booked": 6, "totalOdds": 99.0,
                 "booked_legs": [booked_leg(i, 80.0 - i)
                                 for i in range(6)],
                 "unmatched": [], "shortfall": None}
        out = BSA.codes_slip_entry(entry, "steady_5", "Steady 5")
        self.assertEqual(out["leg_count"], 6)
        self.assertEqual(out["booked_legs"], 6)
        self.assertEqual(len(out["leg_detail"]), 6)
        self.assertEqual(out["legs"], out["leg_detail"])
        leg = out["leg_detail"][0]
        # Exact identity: event, market name, specifier, outcome.
        self.assertEqual(leg["eventId"], "sr:match:0")
        self.assertEqual(leg["game"], "H0 v A0")
        self.assertEqual((leg["home"], leg["away"]), ("H0", "A0"))
        self.assertEqual(leg["market"], "Over/Under")
        self.assertEqual(leg["specifier"], "total=1.5")
        self.assertEqual(leg["outcome"], "Over 1.5")
        self.assertEqual(leg["odds"], 1.4)
        self.assertEqual(leg["c_hat"], 80.0)
        self.assertEqual(leg["confidencePct"], 80.0)
        self.assertEqual(out["leg_detail"][5]["confidencePct"], 75.0)

    def test_count_only_legacy_entry_invents_no_detail(self):
        entry = {"code": "ABC123", "requested": 6, "booked": 6,
                 "totalOdds": 9.9, "booked_legs": [],
                 "unmatched": [], "shortfall": None}
        out = BSA.codes_slip_entry(entry, "steady_5", "Steady 5")
        self.assertEqual(out["legs"], 6)
        self.assertEqual(out["leg_count"], 6)
        self.assertEqual(out["leg_detail"], [])

    def test_missing_or_invalid_confidence_stays_none(self):
        legs = [booked_leg(0), booked_leg(1, c_hat=None),
                booked_leg(2, c_hat=150.0)]
        legs[1]["confidence"] = None
        legs[1]["confidencePct"] = None
        legs[2]["confidence"] = None
        legs[2]["confidencePct"] = None
        detail = BSA.codes_leg_detail(legs)
        self.assertEqual(detail[0]["confidencePct"], 80.0)
        self.assertIsNone(detail[1]["confidencePct"])
        self.assertIsNone(detail[1]["c_hat"])
        # Test-change-reason: fresh security review, invalid raw
        # confidence must not ride beside a null confidencePct.
        self.assertIsNone(detail[2]["c_hat"])
        self.assertIsNone(detail[2]["confidencePct"])

    def test_fraction_scale_and_analysed_identity_stay_null(self):
        leg = booked_leg(0, c_hat=0.82)
        leg["confidence"] = 1
        leg["confidencePct"] = None
        leg["bound_market"] = None
        leg["bound_outcome"] = None
        leg["bound_odds"] = None
        detail = BSA.codes_leg_detail([leg])
        self.assertIsNone(detail[0]["confidencePct"])
        self.assertIsNone(detail[0]["market"])
        self.assertIsNone(detail[0]["outcome"])
        self.assertIsNone(detail[0]["odds"])

    def test_confidence_falls_back_to_recorded_confidence(self):
        leg = booked_leg(0, c_hat=None)
        leg["confidence"] = 71.5
        leg["confidencePct"] = None
        detail = BSA.codes_leg_detail([leg])
        self.assertEqual(detail[0]["confidencePct"], 71.5)


class BindCarriesConfidence(unittest.TestCase):
    def _event(self):
        return {"bizCode": 10000, "data": {
            "gameId": "1", "matchStatus": "Not start",
            "markets": [{"id": "18", "name": "Over/Under",
                         "specifier": "total=1.5", "status": 0,
                         "outcomes": [{"id": "12", "desc": "Over 1.5",
                                       "odds": "1.40",
                                       "isActive": 1}]}]}}

    def _leg(self):
        return {"eventId": "sr:match:1", "home": "H", "away": "A",
                "market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.35, "c_hat": 82.0, "confidence": 82.0}

    def test_bind_leg_carries_confidence_off_the_wire(self):
        sel, reason, _audit = BSA.bind_leg(
            self._leg(), {"sr:match:1": self._event()},
            [{"eventId": "sr:match:1"}])
        self.assertIsNone(reason)
        self.assertEqual(sel["_c_hat"], 82.0)
        self.assertEqual(sel["_confidence"], 82.0)
        self.assertEqual((sel["_home"], sel["_away"]), ("H", "A"))
        # The mint payload strips underscore fields, so confidence
        # never rides to the bookmaker.
        sent = {}
        BSA.post_json = lambda url, body, **kwargs: (
            sent.update(body) or (200, {"bizCode": 10000, "data": {
                "shareCode": "ABC123", "shareURL": "https://x",
                "ticket": {"selections": [{}]}}}))
        BSA.create_code([sel])
        wire = sent["selections"][0]
        self.assertFalse(any(k.startswith("_") for k in wire))
        self.assertNotIn("c_hat", wire)
        self.assertNotIn("confidence", wire)

    def test_early_bind_carries_confidence(self):
        sel, reason = EARLY.bind_live(
            self._leg(), {"sr:match:1": self._event()})
        self.assertIsNone(reason)
        self.assertEqual(sel["_c_hat"], 82.0)
        self.assertEqual(sel["_confidence"], 82.0)
        self.assertEqual((sel["_home"], sel["_away"]), ("H", "A"))


if __name__ == "__main__":
    unittest.main()
