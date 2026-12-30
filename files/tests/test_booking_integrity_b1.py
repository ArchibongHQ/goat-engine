"""B1/B5 booking integrity: mocks only, nothing is booked or minted."""
import importlib.util
import json
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_SAVED_MODULES = {}
_MODULES_BEFORE_STUBS = dict(sys.modules)


def _stub(name, **attrs):
    _SAVED_MODULES.setdefault(name, sys.modules.get(name))
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    sys.modules[name] = mod
    return mod


_stub("market_register",
      is_gg_no=lambda market, outcome, family=None: False,
      is_simulated_fixture=lambda row: False,
      is_under_direction=lambda *a, **k: False)
_stub("reprice")
_stub("lineup_feed")
_stub("slip_builder",
      achieved_display_name=lambda cat, total, cfg: (
          (next((c["display"] for c in cfg["categories"]
                 if c["name"] == cat), cat)
           + ("" if total is None else
              " (achieved %.2f odds)" % total
              if cat in ("steady_5", "bold_10") and total < 5
              else "")), False, None),
      odds_target_band=lambda cat: None,
      category_rank_key=lambda cat, leg: leg.get(
          "ranking_penalty_pts") or 0)
_stub("slip_gate", leg_definition_ok=lambda cat, leg, cfg: True,
      _norm=lambda cat: str(cat or "").strip().lower().replace(" ", "_").replace("-", "_"),
      _family_name=lambda leg: leg.get("market_family") or "x",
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
      drift_flag=lambda leg, bound_odds: None,
      overnight_record_exempt=lambda cat, leg: False,
      below_clean_floor=lambda leg: False,
      clean_floor_penalty_pts=lambda leg: 0,
      lottery_label=lambda *a, **k: None,
      normalize_category=lambda cat: cat)
_stub("slip_eligibility")


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSA = _load("book_slips_api")
RC = _load("rebook_commit")
# Restore real modules: stubs must not pollute other test modules
# sharing this worker process. Loading the booker also loads
# slip_contract under the stubs, and that module captures the stub
# helpers in its globals. Restoring only the stub names would leak
# that polluted slip_contract to every later test in the worker, so
# restore every module added or replaced while the stubs were live.
# BSA and RC keep their direct references for this file's tests.
for _name in list(sys.modules):
    if _MODULES_BEFORE_STUBS.get(_name) is not sys.modules[_name]:
        if _name in _MODULES_BEFORE_STUBS:
            sys.modules[_name] = _MODULES_BEFORE_STUBS[_name]
        else:
            sys.modules.pop(_name, None)
CFG = json.load(open(os.path.join(HERE, "slips_config.json")))


def leg(eid, odds=1.5):
    # Gate-clean probability truth (Q4/Q17, PR855 pattern):
    # confidence, edge and EV agree, with a SUPPORTED exact-leg
    # audit and odds age, so backfill judges the ledger
    # mechanism, not a stale synthetic claim.
    conf = round(100.0 / odds + 10.0, 2)
    return {"eventId": eid, "home": "H" + eid, "away": "A" + eid,
            "market": "Over/Under", "market_id": "18",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": odds, "ranking_penalty_pts": 0,
            "confidence": conf, "c_hat": conf, "lb_ev": 0.05,
            "implied_prob": round(conf - 8.0, 2),
            "value_edge": 10.0,
            "ev_value": round(conf * odds - 100.0, 1),
            "odds_age_hours": 1.0,
            "goal_verifier": {"action": "KEEP",
                "evidence_audit": {"verdict": "SUPPORTED",
                    "audited_market": "Over/Under",
                    "audited_specifier": "total=1.5",
                    "audited_outcome": "Over 1.5",
                    "audited_odds": odds}}}


def sel(eid, odds=1.5):
    return {"eventId": eid, "odds": odds, "_match": "H v A",
            "_market": "Over/Under", "_market_id": "18",
            "_outcome": "Over 1.5", "specifier": "total=1.5"}


class SteadyTwoExactLegs(unittest.TestCase):
    def test_config_says_exactly_two_legs(self):
        cat = next(c for c in CFG["categories"]
                   if c["name"] == "steady_2")
        self.assertEqual(cat["build"]["exact_legs"], 2)
        self.assertEqual(cat["build"]["cap"], 2)
        self.assertEqual(cat["build"]["min_legs"], 2)
        self.assertEqual(cat["max_legs"], 2)

    def test_booking_target_and_cap_are_two_even_if_builder_sends_three(self):
        want, _floor, _ceil, max_legs, _hex, _rank = BSA.slip_target(
            "steady_2", {"legs": [leg("1"), leg("2"), leg("3")]}, CFG)
        self.assertEqual((want, max_legs), (2, 2))

    def test_excess_leg_never_mints_and_is_ledgered(self):
        pairs = [(leg(str(i)), sel(str(i))) for i in (1, 2, 3)]
        kept, drops = BSA.enforce_exact_legs(
            "Steady 2", "steady_2", pairs, CFG)
        self.assertEqual(len(kept), 2)
        self.assertEqual(len(drops), 1)
        self.assertEqual(drops[0]["reason"], "exact_legs_cap")
        self.assertEqual(drops[0]["eventId"], "3")


class AchievedOddsAndLedger(unittest.TestCase):
    def test_achieved_odds_from_booked_legs_only(self):
        booked = [{"bound_odds": 1.39}, {"bound_odds": 1.33}]
        self.assertEqual(BSA.achieved_odds(booked), 1.85)
        self.assertIsNone(BSA.achieved_odds([]))
        self.assertIsNone(BSA.achieved_odds([{"bound_odds": None}]))

    def test_stamp_recomputes_stale_total_and_titles_match(self):
        entry = {"code": "ABC123", "requested": 5, "booked": 5,
                 "totalOdds": 9.99,
                 "booked_legs": [{"bound_odds": 2.0},
                                 {"bound_odds": 2.09}],
                 "unmatched": [{"eventId": "9", "match": "X v Y",
                                "market": "Corners",
                                "outcome": "Over 2.5",
                                "reason": "slip_definition",
                                "stage": "post_backfill_gate"}],
                 "shortfall": None}
        BSA.stamp_booking_integrity(entry, "Steady 5 (achieved 4.18 odds)")
        self.assertEqual(entry["totalOdds"], 4.18)
        self.assertEqual(entry["achieved_odds"], 4.18)
        self.assertEqual(entry["booked"], 2)
        self.assertEqual(entry["title"], entry["display_name"])
        self.assertEqual(entry["requested_legs"], 5)
        self.assertEqual(entry["booked_count"], 2)
        self.assertIn("ships 2/5", entry["shortfall"])
        self.assertEqual(entry["dropped_legs"][0]["reason"],
                         "slip_definition")
        self.assertTrue(
            entry["dropped_legs"][0]["counts_against_requested"])

    def test_codes_entry_prints_requested_booked_title_drops(self):
        entry = {"code": "ABC123", "loadUrl": "https://x/ABC123",
                 "requested": 8, "booked": 6, "totalOdds": 99.0,
                 "booked_legs": [{"bound_odds": 2.0}] * 6,
                 "unmatched": [{"eventId": "9", "match": "X v Y",
                                "market": "Corners",
                                "outcome": "Over 2.5",
                                "reason": "slip_definition",
                                "stage": "post_backfill_gate"}],
                 "backfill_added": [],
                 "backfill_candidates_dropped": 0,
                 "shortfall": None}
        out = BSA.codes_slip_entry(entry, "bold_10",
                                   "Bold 10 (achieved 6.89 odds)")
        # Title is the table title: one string, used everywhere.
        self.assertEqual(out["title"], out["display_name"])
        self.assertEqual(out["requested_legs"], 8)
        self.assertEqual(out["booked_legs"], 6)
        # EL: legs carries booked leg detail, count in leg_count.
        self.assertEqual(out["leg_count"], 6)
        self.assertEqual(len(out["legs"]), 6)
        self.assertEqual(out["legs"], out["leg_detail"])
        # 2.0 ** 6 from booked legs, never the stored 99.0.
        self.assertEqual(out["achieved_odds"], 64.0)
        self.assertEqual(out["combined_odds"], 64.0)
        self.assertEqual(out["dropped_legs"][0]["stage"],
                         "post_backfill_gate")
        self.assertIn("ships 6/8", out["shortfall"])


class BackfillAfterGate(unittest.TestCase):
    def test_gate_drop_refills_from_penalty_pool_then_regates(self):
        final = {"Steady 5": [(leg("1"), sel("1")),
                              (leg("2"), sel("2"))]}
        info = {"Steady 5": {"added": [], "drops": [],
                             "original_drops": [],
                             "original_count": 2,
                             "candidates_dropped": 0,
                             "shortfall": None}}
        gate_calls = {"n": 0}

        def gate(final_legs, backfill, slips, internal, cfg):
            gate_calls["n"] += 1
            if gate_calls["n"] == 1:
                bad = final_legs["Steady 5"].pop()
                drop = {"eventId": bad[0]["eventId"], "slip": "Steady 5",
                        "reason": "slip_definition",
                        "stage": "post_backfill_gate"}
                backfill["Steady 5"]["drops"].append(drop)
                backfill["Steady 5"]["shortfall"] = (
                    "post-backfill gate removed 1 leg(s); ships 1/2")
                return [drop]
            return []

        # Penalty pool: worse penalty first in the list, refill must
        # still pick the clean candidate.
        pool = [dict(leg("bad"), ranking_penalty_pts=50),
                dict(leg("good"), ranking_penalty_pts=0)]
        drops = BSA.backfill_after_gate(
            final, info, [{"name": "Steady 5"}],
            {"Steady 5": "steady_5"}, CFG,
            pool_fn=lambda cat: pool,
            binder=lambda cand: (sel(cand["eventId"]), None, {}),
            gate_fn=gate)
        self.assertEqual([l["eventId"] for l, _s in final["Steady 5"]],
                         ["1", "good"])
        self.assertEqual([l["eventId"] for l in info["Steady 5"]["added"]],
                         ["good"])
        self.assertIsNone(info["Steady 5"]["shortfall"])
        self.assertEqual(len(drops), 1)

    def test_pool_exhausted_keeps_explicit_shortfall(self):
        final = {"Steady 5": [(leg("1"), sel("1"))]}
        info = {"Steady 5": {"added": [], "drops": [],
                             "original_drops": [],
                             "original_count": 2,
                             "candidates_dropped": 0,
                             "shortfall": "ships 1/2"}}
        drops = BSA.backfill_after_gate(
            final, info, [{"name": "Steady 5"}],
            {"Steady 5": "steady_5"}, CFG,
            pool_fn=lambda cat: [],
            binder=lambda cand: (None, "x", {}),
            gate_fn=lambda *a: [])
        self.assertEqual(drops, [])
        self.assertIn("1 of 2 legs", info["Steady 5"]["shortfall"])


class RebookVerifyIntegrity(unittest.TestCase):
    def _run_dir(self, tmp, booking_slips, codes):
        import tempfile
        run = os.path.join(tmp, "2026-12-18")
        os.makedirs(run)
        with open(os.path.join(run, "booking_2026-12-18.json"), "w") as f:
            json.dump({"slips": booking_slips,
                       "drop_summary": {"instances": 0},
                       "drops": []}, f)
        with open(os.path.join(run, "codes.json"), "w") as f:
            json.dump(codes, f)
        return run

    def test_display_title_key_mismatch_is_not_missed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run_dir(
                tmp,
                {"Corners 10 (4 legs)": {
                    "code": "OLD111", "display_name": "Corners 10",
                    "category": "corners_10", "requested": 4,
                    "booked": 4, "totalOdds": 5.23,
                    "booked_legs": [{"bound_odds": 5.23}]
                    + [{"bound_odds": 1.0}] * 3,
                    "unmatched": []}},
                {"codes": {"Corners 10": "NEW222"}, "slips": []})
            problems = RC.verify(run, "2026-12-18")
            self.assertTrue(any("Corners 10" in p for p in problems),
                            problems)

    def test_stale_total_odds_is_a_problem(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run_dir(
                tmp,
                {"Steady 5": {
                    "code": "ABC123", "display_name": "Steady 5",
                    "category": "steady_5", "requested": 2,
                    "booked": 2, "totalOdds": 9.99,
                    "booked_legs": [{"bound_odds": 2.0},
                                    {"bound_odds": 2.09}],
                    "unmatched": []}},
                {"codes": {"Steady 5": "ABC123"}, "slips": []})
            problems = RC.verify(run, "2026-12-18")
            self.assertTrue(any("totalOdds" in p for p in problems),
                            problems)


if __name__ == "__main__":
    unittest.main()
