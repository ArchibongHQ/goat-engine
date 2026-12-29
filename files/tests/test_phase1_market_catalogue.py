#!/usr/bin/env python3
"""Phase 1 (10 Dec 2026) market catalogue tests: the four new families
(Anytime Goalscorer, Shots on Target, Draw-or-BTTS, Asian Totals) are
wired in — register, family map, pricing, and the catalogue that
proves every offered market has a disposition. D-27 (10 Dec 2026)
adds a fifth: Clean Sheet / Win to Nil.

- Register: 21 whitelist families, 1 cut family.
- Merge _infer_family: the Phase 1 arms file each market in the
  family the batches price it under (the old mis-filings are pinned:
  "Draw Or GG/NG" was btts in the merge, result_and_totals in batch
  6, and unpriced under result_and_totals in batch 4; "1X2 &
  Over/Under" was totals in the merge, result_and_totals in the
  batches; count-prop O/U markets were totals).
- Batch 6 fam_of: the same arms, extracted from the driver source
  (analyze_batch6.py has no __main__ guard, so it cannot be
  imported — the function is exec'd in isolation from its AST).
- Catalogue: every 9+10 Dec offered market (audit table) has a row
  in files/market_catalogue.json with a reason.
- Pricing (subprocess, NE31 pattern): batch 5 builds Draw-or-BTTS,
  Shots on Target and Asian Totals candidates with the flag on, and
  none with the flag off.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from goat_merge import _infer_family, WHITELIST_FAMILIES, CUT_FAMILIES
from ci_skip import materialize_archived_run, requires_fixture

AUDIT_TABLE = "/home/hatch/workspace/scratch/goat-story-first-2026-12-10/audit/audit_table.json"
CATALOGUE = os.path.join(FILES, "market_catalogue.json")

NEW_FAMILIES = ("anytime_goalscorer", "shots_on_target", "draw_or_btts",
                "asian_totals", "clean_sheet")


class TestRegisterCount(unittest.TestCase):
    def test_whitelist_is_21_with_the_five_new_families(self):
        self.assertEqual(len(WHITELIST_FAMILIES), 21)
        for fam in NEW_FAMILIES:
            self.assertIn(fam, WHITELIST_FAMILIES)
        # The 16 pre-Phase-1 families are all still there.
        for fam in ("1x2", "double_chance", "draw_no_bet", "asian_handicap",
                    "handicap_3way", "totals", "team_totals", "btts",
                    "both_halves", "halves", "result_and_totals",
                    "goal_bounds", "to_qualify", "corners",
                    "second_half_goals", "excluded_number_of_goals"):
            self.assertIn(fam, WHITELIST_FAMILIES)

    def test_cut_is_cards_only(self):
        self.assertEqual(list(CUT_FAMILIES),
                         ["cards_shots_fouls_offsides"])


class TestMergeInferFamily(unittest.TestCase):
    """(market, outcome) -> family, from the merge's own map."""

    CASES = [
        # The four new families.
        ("Anytime Goalscorer", "Home", "anytime_goalscorer"),
        ("First Goalscorer", "Home", "anytime_goalscorer"),
        ("Draw Or GG/NG", "Yes", "draw_or_btts"),
        ("Shots on Target Over/Under", "Over 8.5", "shots_on_target"),
        ("Home Team Shots on Target O/U", "Over 3.5", "shots_on_target"),
        ("Asian Total", "Over 2.5", "asian_totals"),
        # The old mis-filings, pinned.
        ("1X2 & Over/Under", "Home & Over 2.5", "result_and_totals"),
        ("Home Team Or Over 2.5", "Yes", "result_and_totals"),
        ("GG or Over 2.5 Goals", "Yes", None),  # no joint model
        ("Which Team To Score", "Both teams", "btts"),
        ("Home No Bet", "Home", "draw_no_bet"),
        # Count-prop O/U markets are cut, not totals.
        ("Shots Over/Under", "Over 9.5", "cards_shots_fouls_offsides"),
        ("Fouls Over/Under", "Over 9.5", "cards_shots_fouls_offsides"),
        ("Offsides Over/Under", "Over 3.5", "cards_shots_fouls_offsides"),
        ("Cards Over/Under", "Over 3.5", "cards_shots_fouls_offsides"),
        ("Goal Kicks Over/Under", "Over 15.5", "cards_shots_fouls_offsides"),
        ("Bookings Over/Under", "Over 3.5", "cards_shots_fouls_offsides"),
        # Half-split bookings are cut, not halves.
        ("1st Half - Home Total Bookings", "Over 1.5", "cards_shots_fouls_offsides"),
        # Player props are cut — except goalscorers.
        ("Player Shots on Target", "Over 1.5", "cards_shots_fouls_offsides"),
        ("Player to Score", "Yes", "anytime_goalscorer"),
        ("Player Fouls", "Over 1.5", "cards_shots_fouls_offsides"),
        # The kept families still file where the batches price them.
        ("Over/Under", "Over 2.5", "totals"),
        ("GG/NG", "Yes", "btts"),
        ("Corners - Over/Under", "Over 9.5", "corners"),
        ("1X2", "Home", "1x2"),
        ("Double Chance", "Home or Draw", "double_chance"),
        ("Draw No Bet", "Home", "draw_no_bet"),
        ("To Qualify", "Home", "to_qualify"),
        ("Goal Bounds", "1-3", "goal_bounds"),
        ("Excluded Goals", "0", "excluded_number_of_goals"),
        ("2nd Half - Total", "Over 1.5", "second_half_goals"),
        ("Handicap", "Home (+1.5)", "asian_handicap"),
        ("Handicap", "Home (0:1)", "handicap_3way"),
        # Test-change-reason: 1st Half Over 0.5 competes again
        # (Peter, 16 Dec 2026 market breadth); it files as halves.
        ("1st Half - Over/Under", "Over 0.5", "halves"),
        ("1st Half - Over/Under", "Over 1.5", "halves"),
    ]

    def test_cases(self):
        for market, outcome, want in self.CASES:
            got = _infer_family(market, outcome)
            self.assertEqual(got, want, (market, outcome))

    def test_anytime_and_sot_never_file_under_cut(self):
        for market in ("Anytime Goalscorer", "First Goalscorer",
                       "Shots on Target Over/Under",
                       "Home Team Shots on Target O/U",
                       "Away Team Shots on Target O/U"):
            self.assertNotEqual(_infer_family(market, "Over 1.5"),
                                "cards_shots_fouls_offsides", market)


def _load_batch6_fam_of():
    """Exec batch 6's fam_of in isolation (the driver has no __main__
    guard, so importing it would run the whole batch)."""
    with open(os.path.join(FILES, "analyze_batch6.py")) as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "fam_of":
            mod = ast.Module(body=[node], type_ignores=[])
            ns = {}
            exec(compile(mod, "analyze_batch6.py", "exec"), ns)
            return ns["fam_of"]
    raise AssertionError("fam_of not found in analyze_batch6.py")


class TestBatch6FamOf(unittest.TestCase):
    CASES = [
        ({"name": "Anytime Goalscorer", "desc": ""}, "anytime_goalscorer"),
        ({"name": "First Goalscorer", "desc": ""}, "anytime_goalscorer"),
        ({"name": "Draw Or GG/NG", "desc": ""}, "draw_or_btts"),
        ({"name": "Which Team To Score", "desc": ""}, "btts"),
        ({"name": "Home No Bet", "desc": ""}, "draw_no_bet"),
        ({"name": "Shots on Target Over/Under", "desc": ""}, "shots_on_target"),
        ({"name": "Home Team Shots on Target O/U", "desc": ""}, "shots_on_target"),
        ({"name": "Asian Total", "desc": ""}, "asian_totals"),
        ({"name": "1X2 & Over/Under", "desc": ""}, "result_and_totals"),
        ({"name": "Shots Over/Under", "desc": ""}, "cards_shots_fouls_offsides"),
        ({"name": "Fouls Over/Under", "desc": ""}, "cards_shots_fouls_offsides"),
        ({"name": "1st Half - Home Total Bookings", "desc": ""}, "cards_shots_fouls_offsides"),
        ({"name": "Player Shots on Target", "desc": ""}, "cards_shots_fouls_offsides"),
        ({"name": "Player to Score", "desc": ""}, "anytime_goalscorer"),
        ({"name": "Over/Under", "desc": ""}, "totals"),
        ({"name": "GG/NG", "desc": ""}, "btts"),
        ({"name": "Corners - Over/Under", "desc": ""}, "corners"),
        ({"name": "1X2", "desc": ""}, "1x2"),
        ({"name": "Double Chance", "desc": ""}, "double_chance"),
        ({"name": "Draw No Bet", "desc": ""}, "draw_no_bet"),
        ({"name": "To Qualify", "desc": ""}, "to_qualify"),
        ({"name": "Goal Bounds", "desc": ""}, "goal_bounds"),
        ({"name": "Excluded Goals", "desc": ""}, "excluded_number_of_goals"),
        ({"name": "2nd Half - Total", "desc": ""}, "second_half_goals"),
        ({"name": "Handicap", "desc": "Asian Handicap"}, "asian_handicap"),
        ({"name": "Handicap", "desc": "Handicap 0:1"}, "handicap_3way"),
        ({"name": "1st Half - Over/Under", "desc": ""}, "halves"),
    ]

    def test_cases(self):
        fam_of = _load_batch6_fam_of()
        for m, want in self.CASES:
            self.assertEqual(fam_of(m), want, m)


@unittest.skipUnless(os.path.exists(AUDIT_TABLE),
                     "audit table only exists on the dev VM")
class TestCatalogueCoverage(unittest.TestCase):
    def test_every_offered_market_has_a_catalogue_row_with_a_reason(self):
        with open(AUDIT_TABLE) as f:
            audit = json.load(f)
        with open(CATALOGUE) as f:
            cat = json.load(f)
        rows = {r["market"]: r for r in cat["rows"]}
        self.assertEqual(len(rows), 320)
        for row in audit["rows"]:
            name = row["market"]
            self.assertIn(name, rows, name)
            self.assertTrue(rows[name]["reason"].strip(), name)
            self.assertTrue(rows[name]["status"], name)

    def test_key_markets_have_their_phase1_dispositions(self):
        with open(CATALOGUE) as f:
            cat = json.load(f)
        rows = {r["market"]: r for r in cat["rows"]}
        self.assertEqual(rows["Draw Or GG/NG"]["family"], "draw_or_btts")
        self.assertEqual(rows["Draw Or GG/NG"]["status"], "priced")
        for name in ("Home Team Shots on Target O/U",
                     "Away Team Shots on Target O/U",
                     "Shots on Target Over/Under"):
            self.assertEqual(rows[name]["family"], "shots_on_target")
            self.assertEqual(rows[name]["status"], "priced")
        self.assertEqual(rows["Anytime Goalscorer"]["family"],
                         "anytime_goalscorer")
        self.assertEqual(rows["Anytime Goalscorer"]["status"],
                         "registered-not-priced")


class TestBatch5Phase1Pricing(unittest.TestCase):
    """Batch 5 builds the new-family candidates with the flag on and
    none with the flag off (NE31 subprocess pattern — the driver
    import loads the 2 Dec events, so this runs out-of-process)."""

    DRIVER = (
        "import os, sys\n"
        "sys.path.insert(0, %r)\n"
        "import build_batch5 as b5\n"
        "p_over, pois = b5.p_over, b5.pois\n"
        "eid = 'sr:match:test-phase1'\n"
        "b5.PREV = dict(b5.PREV)\n"
        "b5.PREV[eid] = {'n': 10, 'news': 50, 'note': 'stub'}\n"
        "b5.EV_BY_ID = dict(b5.EV_BY_ID)\n"
        "b5.EV_BY_ID[eid] = {'odds': {'markets': []}}\n"
        "b5.FIX = dict(b5.FIX)\n"
        "b5.FIX[eid] = {'league': 'Test League'}\n"
        "_MK = {\n"
        " '1X2': {'Home': 1.50, 'Draw': 4.00, 'Away': 6.00},\n"
        " 'Over/Under': {'Over 2.5': 1.80, 'Under 2.5': 2.00},\n"
        " 'Asian Total': {'Over 1.5': 1.40, 'Under 1.5': 2.90,\n"
        "                 'Over 2.5': 1.85, 'Under 2.5': 1.95},\n"
        " 'GG/NG': {'Yes': 1.70, 'No': 2.10},\n"
        " 'Draw Or GG/NG': {'Yes': 2.20, 'No': 1.65},\n"
        " 'Home Team Shots on Target O/U': {'Over 3.5': 1.90, 'Under 3.5': 1.90,\n"
        "                                  'Over 4.5': 2.40, 'Under 4.5': 1.55},\n"
        " 'Away Team Shots on Target O/U': {'Over 3.5': 2.00, 'Under 3.5': 1.80},\n"
        " 'Shots on Target Over/Under': {'Over 8.5': 1.85, 'Under 8.5': 1.95},\n"
        "}\n"
        "b5.get_markets = lambda e, name: dict(_MK.get(name, {}))\n"
        "b5.has_market = lambda e, name: name in _MK\n"
        "M = {'lh': 1.5, 'la': 1.0, 'ph': 0.55, 'pd': 0.25, 'pa': 0.20,\n"
        "     'covered': True, 'elo_h': 1500, 'elo_a': 1400,\n"
        "     'precip': None, 'wind': None, 'adequate': True,\n"
        "     'h1': 0.7, 'h2': 0.8, 'a1': 0.5, 'a2': 0.5,\n"
        "     'ch': None, 'ca': None, 'sh': 4.6, 'sa': 4.2,\n"
        "     'halves_n': 10, 'ah_lh': 1.5, 'ah_la': 1.0,\n"
        "     'ah_note': '', 'bad_weather': False, 'ms': None,\n"
        "     'fd': {}, 'ng': {}}\n"
        # Test-change-reason: default ON since Peter 16 Dec 2026
        # (Slice C); flag-off is the explicit kill switch, not unset.
        "os.environ['GOAT_PHASE1_NEW_FAMILIES'] = '0'\n"
        "off = b5.build_cands(eid, M)\n"
        "off_fams = sorted({c['family'] for c in off})\n"
        "assert 'draw_or_btts' not in off_fams, off_fams\n"
        "assert 'shots_on_target' not in off_fams, off_fams\n"
        "assert 'asian_totals' not in off_fams, off_fams\n"
        "os.environ['GOAT_PHASE1_NEW_FAMILIES'] = '1'\n"
        "on = b5.build_cands(eid, M)\n"
        "by_fam = {}\n"
        "for c in on: by_fam.setdefault(c['family'], []).append(c)\n"
        "assert 'draw_or_btts' in by_fam, sorted(by_fam)\n"
        "assert 'shots_on_target' in by_fam, sorted(by_fam)\n"
        "assert 'asian_totals' in by_fam, sorted(by_fam)\n"
        "assert 'anytime_goalscorer' not in by_fam, sorted(by_fam)\n"
        "# Draw-or-BTTS raw == P(draw) + P(BTTS) - P(draw AND BTTS).\n"
        "p_btts = (1 - pois(1.5, 0)) * (1 - pois(1.0, 0))\n"
        "p_both = sum(pois(1.5, k) * pois(1.0, k) for k in range(1, 13))\n"
        "want = 0.25 + p_btts - p_both\n"
        "got = [c for c in by_fam['draw_or_btts'] if c['outcome'] == 'Yes'][0]\n"
        "assert abs(got['raw'] - want) < 1e-9, (got['raw'], want)\n"
        "# SoT team Over 3.5 raw == P(Poisson(4.6) > 3.5).\n"
        "got = [c for c in by_fam['shots_on_target']\n"
        "       if c['market'] == 'Home Team Shots on Target O/U'\n"
        "       and c['outcome'] == 'Over 3.5'][0]\n"
        "assert abs(got['raw'] - p_over(4.6, 3.5)[0]) < 1e-9, got['raw']\n"
        "# Asian Totals Over 2.5 raw == P(Poisson(2.5) > 2.5).\n"
        "got = [c for c in by_fam['asian_totals']\n"
        "       if c['outcome'] == 'Over 2.5'][0]\n"
        "assert abs(got['raw'] - p_over(2.5, 2.5)[0]) < 1e-9, got['raw']\n"
        "print('PHASE1-PRICING-OK')\n"
    )

    @requires_fixture("runs_2026_12_02")
    def test_flag_on_builds_new_families_flag_off_builds_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            driver = os.path.join(tmp, "run_phase1_pricing.py")
            with open(driver, "w") as f:
                f.write(self.DRIVER % FILES)
            # Pin the run folder: build_batch5 loads its batch at
            # import from GOAT_RUN_DIR, and a leaked value from an
            # earlier test in the same worker pointed it at a temp
            # run with no batch_5.json (suite failure 17 Dec 2026).
            env = dict(os.environ)
            run_dir = materialize_archived_run(
                "/home/hatch/workspace/daily-runs/2026-12-02",
                os.path.join(tmp, "run"))
            # Hard gate fixture: the batch driver now fails
            # closed without a ready AI Mode enrichment record,
            # so the staged run carries the positive ready
            # fixture. The gate itself is unchanged.
            from hard_gate_fixture import write_ready_gate
            write_ready_gate(run_dir, board_date="2026-12-02",
                             generation_id="gen1")
            env["GOAT_RUN_DIR"] = run_dir
            proc = subprocess.run(
                [sys.executable, driver], env=env,
                capture_output=True, text=True, cwd=FILES, timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stderr[-3000:])
            self.assertIn("PHASE1-PRICING-OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
