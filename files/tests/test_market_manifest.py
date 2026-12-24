"""Seeded silent vanish gate tests for the market manifest.

Every raw offered outcome gets exactly one disposition. A new
family, a renamed known market, a variant masked by a priced
sibling, a duplicate offer and a removed row must all stay visible
and reconciled. Isolated explicit-path loading of the engine
modules must not raise KeyError on alias registration.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import one_engine as oe  # noqa: E402
from market_manifest import (  # noqa: E402
    GRID_PREDICATE_FAMILIES, board_manifest, build_manifest,
    manifest_summary, price_grid_market, settlement_vector,
    validate_manifest)


def _event(markets):
    return {"eventId": "sr:match:1", "odds": {"markets": markets}}


def _mkt(name, outcomes, specifier=None, status=0, desc=None):
    return {"name": name, "desc": desc or name,
            "specifier": specifier, "status": status,
            "outcomes": outcomes}


class TestSilentVanish(unittest.TestCase):
    def test_seeded_new_family_is_market_unmodeled_and_reconciles(self):
        ev = _event([
            _mkt("1X2", {"Home": 2.0, "Draw": 3.2, "Away": 3.8}),
            _mkt("Quantum Corners Deluxe", {"Over 9.5": 1.9,
                                            "Under 9.5": 1.9}),
        ])
        mf = build_manifest(ev, priced_legs=[
            {"market": "1X2", "specifier": "", "outcome": "Home"}])
        self.assertEqual(validate_manifest(mf), [])
        self.assertEqual(mf["raw_outcomes"], 5)
        self.assertEqual(sum(mf["counts"].values()), 5)
        self.assertEqual(mf["counts"]["priced_selectable"], 1)
        self.assertGreaterEqual(mf["counts"]["market_unmodeled"], 1)
        board = board_manifest([mf])
        self.assertEqual(board["gate"], "PASS")
        self.assertIn("Quantum Corners Deluxe",
                      str(board["unmodeled_by_family_market"]))
        # Removing a row must turn the gate red.
        mf2 = dict(mf, rows=mf["rows"][:-1])
        self.assertTrue(validate_manifest(mf2))

    def test_unmapped_and_renamed_known_market_named_unmodeled(self):
        for name in ("Over/Under Deluxe",):
            mf = build_manifest(_event([_mkt(name, {"Home": 2.0})]))
            self.assertEqual(mf["rows"][0]["disposition"],
                             "market_unmodeled", name)
            self.assertEqual(mf["rows"][0]["reason"],
                             "new_family_unmapped", name)
            self.assertIn(name, str(board_manifest([mf])
                                    ["unmodeled_by_family_market"]))
        # Winning Method is a known cup market. It is record-only
        # because regular-time, overtime and penalty outcomes need
        # an overtime and penalties model that does not exist.
        mf = build_manifest(_event([
            _mkt("Winning Method", {"Home in regular time": 2.0})]))
        self.assertEqual(mf["rows"][0]["disposition"], "record_only")
        self.assertEqual(mf["rows"][0]["family"], "winning_method")
        self.assertIn("overtime", mf["rows"][0]["reason"])

    def test_variant_not_masked_by_priced_sibling(self):
        ev = _event([
            _mkt("Corners - Over/Under", {"Over 9.5": 1.9,
                                          "Under 9.5": 1.9},
                 specifier="total=9.5"),
            _mkt("Corner Handicap", {"Home": 1.9, "Away": 1.9}),
            _mkt("1st Half - Total Corners", {"Over 4.5": 1.9,
                                              "Under 4.5": 1.9},
                 specifier="total=4.5"),
        ])
        mf = build_manifest(ev, priced_legs=[
            {"market": "Corners - Over/Under",
             "specifier": "total=9.5", "outcome": "Over 9.5"}])
        self.assertEqual(validate_manifest(mf), [])
        self.assertEqual(mf["counts"]["priced_shadow"], 1)
        self.assertGreaterEqual(mf["counts"]["market_unmodeled"], 2)
        self.assertEqual(mf["counts"]["banned_direction"], 2)
        self.assertEqual(sum(mf["counts"].values()),
                         mf["raw_outcomes"])

    def test_duplicate_and_invalid_rows_reconcile(self):
        ev = _event([
            _mkt("GG/NG", {"Yes": 1.8, "No": 2.0}),
            _mkt("GG/NG", {"Yes": 1.85, "No": 1.95}),
            _mkt("1X2", {"Home": 0.5}, status=2),
            _mkt("Double Chance", {}),
        ])
        mf = build_manifest(ev, priced_legs=[
            {"market": "GG/NG", "specifier": "", "outcome": "Yes"}])
        self.assertEqual(validate_manifest(mf), [])
        self.assertEqual(mf["counts"]["duplicate_offer"], 2)
        self.assertEqual(mf["counts"]["invalid_offer"], 2)
        self.assertEqual(mf["counts"]["banned_direction"], 1)
        self.assertEqual(mf["counts"]["priced_selectable"], 1)

    def test_record_only_named_not_silent(self):
        mf = build_manifest(_event([
            _mkt("Anytime Goalscorer", {"Player A": 2.5})]))
        self.assertEqual(mf["rows"][0]["disposition"], "record_only")
        self.assertTrue(mf["rows"][0]["reason"])

    def test_summary_hash_unmodeled_rows_and_stamp_gate(self):
        ev = _event([_mkt("Quantum Market", {"Home": 2.0})])
        summary = manifest_summary(build_manifest(ev))
        self.assertEqual(len(summary["sha256"]), 64)
        self.assertEqual(len(summary["unmodeled"]), 1)
        self.assertEqual(summary["problems"], [])
        verdict = {"eventId": "sr:match:1", "no_bet": False,
                   "selection": {"market": "1X2", "outcome": "Home",
                                 "eligible": True, "final_p": 0.6,
                                 "ev": 0.1}}
        out = oe.stamp_one_engine(dict(verdict),
                                  market_manifest=summary)
        self.assertEqual(out["one_engine"]["market_manifest"],
                         summary)
        self.assertEqual(out["market_manifest"], summary)
        # Unmodeled alone does not withhold; problems fail closed.
        self.assertIsNone(out["slip_eligible"])
        bad = dict(summary, problems=["reconciliation broken"])
        out = oe.stamp_one_engine(dict(verdict), market_manifest=bad)
        self.assertFalse(out["slip_eligible"])
        self.assertEqual(out["one_engine"]["slip_eligible_state"],
                         "manifest_gate_failed")

    def test_board_record_without_manifest_fails_closed_named(self):
        # Replay shape, 19 Dec 2026: the one early-merged verdict
        # reached board_record with no one_engine stamp and no
        # market manifest, because the early file predated the
        # manifest and the merge has no raw markets to rebuild it
        # from. The record must carry a named problem summary and
        # fail closed, never a silent None that proof reads as an
        # absent summary with no reason.
        verdict = {"eventId": "sr:match:early", "no_bet": True,
                   "no_bet_reason_code": "data_void", "fallback": True,
                   "selection": None, "legs": [],
                   "evaluated_not_selected": []}
        rec = oe.board_record(dict(verdict))
        summary = rec["one_engine"]["market_manifest"]
        self.assertIsInstance(summary, dict)
        self.assertEqual(rec["market_manifest"], summary)
        self.assertTrue(summary["problems"])
        self.assertIn("absent", summary["problems"][0])
        self.assertIsNone(summary["raw_outcomes"])
        self.assertFalse(rec["slip_eligible"])
        self.assertEqual(rec["one_engine"]["slip_eligible_state"],
                         "manifest_gate_failed")
        # Idempotent: a second merge pass changes nothing.
        self.assertEqual(oe.board_record(rec), rec)
        # A record that already carries a clean summary keeps it,
        # at both levels, and stays gate-unknown.
        ev = _event([_mkt("1X2", {"Home": 2.0})])
        clean = manifest_summary(build_manifest(ev))
        kept = oe.board_record(
            {"eventId": "sr:match:1", "no_bet": False,
             "selection": {"market": "1X2", "outcome": "Home",
                           "eligible": True, "final_p": 0.6,
                           "ev": 0.1},
             "one_engine": {"market_manifest": clean,
                            "slip_eligible": None}})
        self.assertEqual(kept["market_manifest"], clean)
        self.assertEqual(kept["one_engine"]["market_manifest"], clean)


class TestIsolatedAliasCollect(unittest.TestCase):
    def test_explicit_path_load_without_sys_modules_registration(self):
        # Test collection by explicit path may exec a module without
        # registering it first; alias registration must not KeyError.
        import subprocess
        files_dir = os.path.realpath(os.path.join(
            os.path.dirname(__file__), ".."))
        script = (
            "import importlib.util, os, sys\n"
            "files = %r\n"
            "sys.path.insert(0, files)\n"
            "for stem in ('story_selector', 'one_engine'):\n"
            "    path = os.path.join(files, stem + '.py')\n"
            "    spec = importlib.util.spec_from_file_location(\n"
            "        'isolated_' + stem, path)\n"
            "    mod = importlib.util.module_from_spec(spec)\n"
            "    assert spec.name not in sys.modules\n"
            "    spec.loader.exec_module(mod)\n"
            "print('isolated-ok')\n" % files_dir)
        out = subprocess.run([sys.executable, "-c", script],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("isolated-ok", out.stdout)


class TestGridPredicatesReconciled(unittest.TestCase):
    """Frozen completeness branch grid pricing, ported onto main.

    Shadow families stay shadow. This prices from one score grid so
    families cannot contradict each other. No live caller is added.
    """

    def setUp(self):
        raw = [[0.30, 0.12, 0.04], [0.18, 0.10, 0.04],
               [0.08, 0.05, 0.03], [0.03, 0.02, 0.01]]
        total = sum(sum(r) for r in raw)
        self.grid = [[p / total for p in r] for r in raw]

    def test_shadow_families_expressible_and_reconcile(self):
        for family, outcome in [
                ("exact_goals", "2"), ("odd_even", "Odd"),
                ("winning_margin", "Home by 1"),
                ("which_team_to_score", "Both"),
                ("1x2", "Home"), ("btts", "Yes"),
                ("clean_sheet", "Home"), ("win_to_nil", "Home"),
                ("double_chance", "1X"), ("draw_no_bet", "Home")]:
            v = price_grid_market(self.grid, family, outcome)
            self.assertIsNotNone(v, family)
            self.assertAlmostEqual(sum(v.values()), 1.0, places=9)
            self.assertIn(family, GRID_PREDICATE_FAMILIES)

    def test_odd_even_complement(self):
        odd = price_grid_market(self.grid, "odd_even", "Odd")["p_win"]
        even = price_grid_market(self.grid, "odd_even", "Even")["p_win"]
        self.assertAlmostEqual(odd + even, 1.0, places=9)

    def test_push_aware_integer_and_quarter(self):
        v = price_grid_market(self.grid, "totals", "Over 2", line=2)
        self.assertGreater(v["p_push"], 0)
        self.assertAlmostEqual(sum(v.values()), 1.0, places=9)
        q = price_grid_market(self.grid, "totals", "Over 2.25",
                              line=2.25)
        self.assertAlmostEqual(sum(q.values()), 1.0, places=9)
        self.assertGreater(q["p_half_win"] + q["p_half_loss"], 0)
        dnb = price_grid_market(self.grid, "draw_no_bet", "Home")
        self.assertGreater(dnb["p_push"], 0)

    def test_goal_bounds_and_excluded_number(self):
        bounds = price_grid_market(self.grid, "goal_bounds", "1-3")
        exact = sum(price_grid_market(self.grid, "exact_goals", str(k))
                    ["p_win"] for k in (1, 2, 3))
        self.assertAlmostEqual(bounds["p_win"], exact, places=9)
        plus = price_grid_market(self.grid, "goal_bounds", "4+")
        self.assertAlmostEqual(bounds["p_win"] + plus["p_win"]
                               + price_grid_market(
                                   self.grid, "exact_goals", "0")
                               ["p_win"], 1.0, places=9)
        excluded = price_grid_market(
            self.grid, "excluded_number_of_goals", "2")
        self.assertAlmostEqual(
            excluded["p_win"] + price_grid_market(
                self.grid, "exact_goals", "2")["p_win"], 1.0, places=9)

    def test_winning_margin_plus_is_at_least(self):
        plus = price_grid_market(
            self.grid, "winning_margin", "Home by 2+")
        exact2 = price_grid_market(
            self.grid, "winning_margin", "Home by 2")
        exact3 = price_grid_market(
            self.grid, "winning_margin", "Home by 3")
        self.assertAlmostEqual(
            plus["p_win"], exact2["p_win"] + exact3["p_win"],
            places=9)

    def test_unmodeled_family_returns_none(self):
        self.assertIsNone(price_grid_market(
            self.grid, "player_props", "Player A"))
        self.assertNotIn("player_props", GRID_PREDICATE_FAMILIES)

    def test_settlement_vector_rejects_over_one(self):
        with self.assertRaises(ValueError):
            settlement_vector(0.8, p_push=0.3)

    def test_banned_direction_must_be_under_or_gg_no(self):
        mf = build_manifest(_event([
            _mkt("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9},
                 specifier="total=2.5")]))
        self.assertEqual(validate_manifest(mf), [])
        bad = dict(mf, rows=[dict(r) for r in mf["rows"]])
        for r in bad["rows"]:
            if r["outcome"] == "Over 2.5":
                r["disposition"] = "banned_direction"
            if r["outcome"] == "Under 2.5":
                r["disposition"] = "market_unmodeled"
        bad["counts"] = dict(mf["counts"])
        problems = validate_manifest(bad)
        self.assertTrue(any("banned_direction" in p for p in problems),
                        problems)


if __name__ == "__main__":
    unittest.main()
