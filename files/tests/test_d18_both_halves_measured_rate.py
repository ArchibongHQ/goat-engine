"""D-18 (10 Dec 2026): Both Halves rate from half-time scores, or the
market is unavailable.

The Both Halves Under 1.5 "No" probability must come from counted
half-time scores — the mean of the two teams' empirical rates of 2+-goal
halves — never from a Poisson total. The 30 Nov audit found 22 picks made
on a rate that was never computed, with a wrong glossary definition
("wins when each half has 1 goal or more" — that is both-halves-to-score;
"No" wins when at least one half has 2+ goals).

Covers, without importing the batch scripts (they execute on import):
  * the shared helper in goat_pricing.py (fd priority, goal-timing
    counts, min-n gate, the 0-1 fd "pct" trap);
  * the story selector gate via select_fixture (leg priced at the
    measured rate, never the tensor; no leg + "Not publicly available"
    when no rate exists; fd priority);
  * the board card via build_report.py (rate + sample sizes printed;
    "Not publicly available" when the rate is missing; raw-data row);
  * source pins: every batch prices the Under 1.5 No only from the
    measured rate (no Poisson in the No block), the merge carries the
    rate onto the verdict, and both enrichment writers emit the count.

Run: python3 -m unittest tests.test_d18_both_halves_measured_rate -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


import goat_pricing as gp  # noqa: E402

ss = _load("story_selector", os.path.join(PARENT, "story_selector.py"))
br = _load("build_report", os.path.join(PARENT, "build_report.py"))


def _read(name):
    with open(os.path.join(PARENT, name), encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------- helper: fixtures

def _gth(home_matches, home_two_plus, away_matches, away_two_plus):
    return {"home": {"matches": home_matches,
                     "two_plus_goal_half_matches": home_two_plus},
            "away": {"matches": away_matches,
                     "two_plus_goal_half_matches": away_two_plus}}


def _fd(home_pct, home_n, away_pct, away_n):
    return {"home_team": {"under_1_5_no_pct": home_pct, "matches": home_n},
            "away_team": {"under_1_5_no_pct": away_pct, "matches": away_n}}


class HelperCase(unittest.TestCase):
    def test_goal_timing_mean_rate(self):
        # Omonia v Celtic, 10 Dec 2026 (live check): home 6/9, away 5/5.
        r = gp.measured_both_halves_no_rate(_gth(9, 6, 5, 5))
        self.assertIsNotNone(r)
        rate, nh, na, src = r
        self.assertAlmostEqual(rate, (6 / 9 + 5 / 5) / 2, places=6)
        self.assertEqual((nh, na), (9, 5))
        self.assertEqual(src, "goal-timing halves (last 10)")

    def test_hajduk_live_values(self):
        # Hajduk Split v Nordsjaelland, 10 Dec 2026: home 5/8, away 5/10.
        r = gp.measured_both_halves_no_rate(_gth(8, 5, 10, 5))
        self.assertAlmostEqual(r[0], (5 / 8 + 5 / 10) / 2, places=6)
        self.assertEqual((r[1], r[2]), (8, 10))

    def test_fd_priority_over_goal_timing(self):
        r = gp.measured_both_halves_no_rate(_gth(9, 6, 5, 5),
                                            _fd(0.80, 200, 0.70, 180))
        self.assertAlmostEqual(r[0], 0.75, places=6)
        self.assertEqual((r[1], r[2]), (200, 180))
        self.assertEqual(r[3], "football-data")

    def test_fd_pct_is_a_0_to_1_rate_not_a_percentage(self):
        # The field is named "under_1_5_no_pct" but the packet stores a
        # 0-1 rate (football_data_loader returns 1.0 - hits/n). Dividing
        # by 100 here would price the pick at 0.75% — this test pins it.
        r = gp.measured_both_halves_no_rate({}, _fd(0.80, 200, 0.70, 180))
        self.assertAlmostEqual(r[0], 0.75, places=6)

    def test_thin_side_is_none(self):
        # Min n is 5 per side (the H2H/Bradford floor): 4 matches is not
        # a rate, it is a guess.
        self.assertIsNone(gp.measured_both_halves_no_rate(_gth(4, 4, 9, 6)))
        self.assertIsNone(gp.measured_both_halves_no_rate(_gth(9, 6, 4, 4)))

    def test_no_data_is_none(self):
        self.assertIsNone(gp.measured_both_halves_no_rate({}))
        self.assertIsNone(gp.measured_both_halves_no_rate(None))
        self.assertIsNone(gp.measured_both_halves_no_rate(
            {"home": {"matches": 9}, "away": {"matches": 9}}))

    def test_fd_one_side_falls_through_to_goal_timing(self):
        fd = {"home_team": {"under_1_5_no_pct": 0.80, "matches": 200}}
        r = gp.measured_both_halves_no_rate(_gth(9, 6, 5, 5), fd)
        self.assertIsNotNone(r)
        self.assertEqual(r[3], "goal-timing halves (last 10)")

    def test_bad_counts_are_none(self):
        self.assertIsNone(gp.measured_both_halves_no_rate(_gth(9, 10, 9, 6)))
        self.assertIsNone(gp.measured_both_halves_no_rate(_gth(9, -1, 9, 6)))
        self.assertIsNone(gp.measured_both_halves_no_rate(
            {}, _fd(1.20, 200, 0.70, 180)))


# ------------------------------------------------- story selector: the gate

def _event_with_bh():
    return {
        "eventId": "sr:match:50000001",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "outcomes": {
                "Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 1.5": 1.22, "Under 1.5": 4.20,
                "Over 2.5": 2.00, "Under 2.5": 1.85}},
            {"id": "20", "name": "Draw No Bet", "status": 0, "outcomes": {
                "Home": 1.40, "Away": 3.00}},
            {"id": "21", "name": "Asian Handicap", "status": 0,
             "outcomes": {"Home -0.5": 1.85, "Away +0.5": 2.00}},
            {"id": "22", "name": "Home To Win Either Half", "status": 0,
             "outcomes": {"Yes": 1.65, "No": 2.20}},
            {"id": "22", "name": "Away To Win Either Half", "status": 0,
             "outcomes": {"Yes": 2.90, "No": 1.40}},
            {"id": "25", "name": "Both Halves Under X.5", "status": 0,
             "outcomes": {"Yes": 2.60, "No": 1.50}},
            {"id": "19", "name": "Both Teams To Score", "status": 0,
             "outcomes": {"Yes": 1.80, "No": 2.00}},
            {"id": "23", "name": "1st Half - Over/Under", "status": 0,
             "outcomes": {"Over 0.5": 1.35, "Under 0.5": 3.10}},
            {"id": "24", "name": "2nd Half - Total", "status": 0,
             "outcomes": {"Over 0.5": 1.30, "Under 0.5": 3.40}},
            {"id": "50", "name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 8.5": 1.90, "Under 8.5": 1.90}},
        ]},
        "stats": {}, "external": {},
    }


def _enrichment_with_rate():
    return {"goal_timing_halves": {
        "home": {"matches": 9, "two_plus_goal_half_matches": 6,
                 "avg_1h_goals_for": 0.8, "avg_2h_goals_for": 0.7,
                 "avg_1h_goals_against": 0.4, "avg_2h_goals_against": 1.2,
                 "status": "Verified"},
        "away": {"matches": 5, "two_plus_goal_half_matches": 5,
                 "avg_1h_goals_for": 0.9, "avg_2h_goals_for": 0.6,
                 "avg_1h_goals_against": 0.5, "avg_2h_goals_against": 0.9,
                 "status": "Verified"}}}


def _bh_legs(verdict):
    return [l for l in verdict.get("legs") or []
            if l.get("market") == "Both Halves Under 1.5 - No"]


def _bh_ens(verdict, market):
    return [e for e in verdict.get("evaluated_not_selected") or []
            if e.get("market") == market]


class StoryGateCase(unittest.TestCase):
    def test_leg_priced_at_measured_rate_not_tensor(self):
        v = ss._select_fixture_impl(_event_with_bh(), None, None,
                              _enrichment_with_rate())
        self.assertFalse(v.get("no_bet"), v.get("no_bet_reason_code"))
        legs = _bh_legs(v)
        self.assertEqual(len(legs), 1, "expected exactly one BH leg")
        leg = legs[0]
        # Measured rate: (6/9 + 5/5) / 2 = 83.33%. The Poisson tensor
        # on this fixture says 72.2% — the leg must NOT use it.
        self.assertAlmostEqual(leg["bh_rate"], 0.8333, places=4)
        self.assertAlmostEqual(leg["p_win"], 0.8333, places=4)
        self.assertNotAlmostEqual(
            leg["p_win"], (v.get("half_probs") or {}).get("p_bhu15_no"),
            places=2)
        self.assertEqual((leg["bh_n_home"], leg["bh_n_away"]), (9, 5))
        self.assertEqual(leg["bh_source"], "goal-timing halves (last 10)")
        self.assertEqual(leg["odds"], 1.50, "leg odds must be the book price")
        # The measured rate rides on the verdict (board + verifier cite it).
        self.assertAlmostEqual(v["both_halves_rate"], 0.8333, places=4)
        self.assertEqual((v["both_halves_n_home"], v["both_halves_n_away"]),
                         (9, 5))

    def test_no_rate_means_no_leg_and_not_publicly_available(self):
        v = ss._select_fixture_impl(_event_with_bh(), None, None, {})
        self.assertEqual(_bh_legs(v), [], "no rate must mean no BH leg")
        ens = _bh_ens(v, "Both Halves Under 1.5 - No")
        self.assertEqual(len(ens), 1)
        self.assertFalse(ens[0]["eligible"])
        self.assertIn("Not publicly available", ens[0]["reason"])
        self.assertIsNone(ens[0]["p_stats"])
        self.assertIsNone(v.get("both_halves_rate"))
        # The Yes side still records its ban, with no invented rate.
        yes = _bh_ens(v, "Both Halves Under 1.5 - Yes")
        self.assertEqual(len(yes), 1)
        self.assertIn("banned by rule 17", yes[0]["reason"])
        self.assertIsNone(yes[0]["p_stats"])

    def test_thin_sample_means_no_leg(self):
        enr = _enrichment_with_rate()
        enr["goal_timing_halves"]["home"]["matches"] = 4
        v = ss._select_fixture_impl(_event_with_bh(), None, None, enr)
        self.assertEqual(_bh_legs(v), [])

    def test_fd_rate_wins_over_goal_timing(self):
        fd = {"covered": True, "measured_both_halves": {
            "home_team": {"under_1_5_no_pct": 0.80, "matches": 200},
            "away_team": {"under_1_5_no_pct": 0.70, "matches": 180}}}
        v = ss._select_fixture_impl(_event_with_bh(), fd, None,
                              _enrichment_with_rate())
        legs = _bh_legs(v)
        self.assertEqual(len(legs), 1)
        self.assertAlmostEqual(legs[0]["bh_rate"], 0.75, places=4)
        self.assertEqual(legs[0]["bh_source"], "football-data")


# ------------------------------------------------------------- board: the card

def _bh_verdict(with_rate=True):
    v = {"eventId": "sr:match:50000001", "home": "Highfield United",
         "away": "Lowtown Rovers", "league": "Premier League",
         "kickoff_wat": "2026-12-02 20:00", "verdict": "SELECTION",
         "market": "Both Halves Under X.5", "specifier": "total=1.5",
         "outcome": "No", "odds": 1.50, "confidence": 78,
         "implied_prob": 64.5, "value_edge": 12.3,
         "edge_basis": "implied", "market_family": "both_halves",
         "rationale": "Story: halves run hot on both sides.",
         "flag_for_oddsportal": False}
    if with_rate:
        v.update({"both_halves_rate": 0.8333, "both_halves_n_home": 9,
                  "both_halves_n_away": 5,
                  "both_halves_source": "goal-timing halves (last 10)"})
    return v


def _bh_event():
    return {"eventId": "sr:match:50000001", "home": "Highfield United",
            "away": "Lowtown Rovers", "league": "Premier League",
            "kickoff_wat": "2026-12-02 20:00",
            "odds": {"markets": [
                {"id": "25", "name": "Both Halves Under X.5", "status": 0,
                 "outcomes": {"Yes": 2.60, "No": 1.50}}]},
            "stats": {"retrieved_at": "2026-12-02 03:00 UTC"},
            "external": {}}


class BoardCardCase(unittest.TestCase):
    def test_card_prints_rate_with_sample_size_and_definition(self):
        html = br.fixture_card(1, _bh_verdict(True), _bh_event(), {})
        self.assertIn("83.3%", html)
        self.assertIn("home 9 matches", html)
        self.assertIn("away 5 matches", html)
        self.assertIn("goal-timing halves (last 10)", html)
        # The correct definition, not the old glossary error.
        self.assertIn("at least one half has 2 or more goals", html)

    def test_card_without_rate_says_not_publicly_available(self):
        html = br.fixture_card(1, _bh_verdict(False), _bh_event(), {})
        self.assertIn("Not publicly available", html)
        self.assertNotIn("83.3%", html)

    def test_raw_rows_rate_row(self):
        rows = br.raw_rows(_bh_event(), _bh_verdict(True), {})
        row = [r for r in rows
               if r[0] == "Both Halves Under 1.5 — No rate (measured)"]
        self.assertEqual(len(row), 1)
        self.assertIn("83.3%", row[0][1])
        self.assertIn("home 9 matches", row[0][1])
        self.assertEqual(row[0][4], "Verified")

    def test_raw_rows_unmeasured_is_not_publicly_available(self):
        rows = br.raw_rows(_bh_event(), _bh_verdict(False), {})
        row = [r for r in rows
               if r[0] == "Both Halves Under 1.5 — No rate (measured)"]
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0][1], "Not publicly available")
        self.assertEqual(row[0][4], "Not publicly available")

    def test_method_note_states_correct_definition(self):
        # Audit 18 Dec 2026: the footer method note was rewritten
        # from the manifest; the correct definition now rides on
        # the pick card in this wording.
        src = _read("build_report.py")
        self.assertIn(
            '\\"No\\" wins when at least one half has 2 or '
            'more goals', src)
        self.assertNotIn("Both Halves rates come from half-level data only",
                         src)


# ------------------------------------------- source pins: batches and merge

BATCH_FILES = ["analyse_batch1.py", "analyse_batch2.py",
               "analyse_batch3.py", "analyse_batch4.py",
               "build_batch5.py", "analyze_batch6.py",
               "build_early_analysis.py"]


def _bh_block(src, start, end):
    i = src.index(start)
    j = src.index(end, i)
    return src[i:j]


class BatchSourceCase(unittest.TestCase):
    def test_every_batch_computes_the_measured_rate(self):
        for name in BATCH_FILES:
            self.assertIn("measured_both_halves_no_rate", _read(name),
                          "%s never calls the measured-rate helper" % name)

    def test_no_poisson_in_any_under_15_no_block(self):
        blocks = {
            "analyse_batch1.py": ("# Both Halves Under 1.5 - No (D-18",
                                  "# Win Either Half"),
            "analyse_batch2.py": ("# Both Halves Under 1.5 - No (D-18",
                                  "# Win Either Half"),
            "analyse_batch3.py": ("# Both Halves Under 1.5 - No (D-18",
                                  "# Win Either Half"),
            "analyse_batch4.py": ("# Both Halves Under 1.5 - No (D-18",
                                  "# Win Either Half"),
            "build_batch5.py": ("# ---- Both Halves (market name is",
                                "# Both Halves Over 1.5"),
            "analyze_batch6.py": ("# Both Halves (D-18",
                                  "for m in find_markets(p, 'Both Halves Over X.5')"),
            "build_early_analysis.py": ("# Both Halves Under 1.5 - No (D-18",
                                        "# Win Either Half"),
        }
        for name, (start, end) in blocks.items():
            block = _bh_block(_read(name), start, end)
            self.assertNotIn("pois(", block,
                             "%s still Poisson-prices the No leg" % name)
            # Batches 1-5 + early read md/M["bh_measured"] (computed in
            # build_model); batch 6 computes it inline as _bh6.
            marker = "_bh6" if name == "analyze_batch6.py" else "bh_measured"
            self.assertIn(marker, block,
                          "%s No block does not use the measured rate" % name)

    def test_enrichment_writers_emit_the_count(self):
        for name in ("enrich_v2.py", "early_enrich_v2.py"):
            self.assertIn("two_plus_goal_half_matches", _read(name),
                          "%s halves_split emits no 2+-goal-half count" % name)

    def test_merge_carries_the_rate_onto_the_verdict(self):
        src = _read("goat_merge.py")
        self.assertIn('if new_family == "both_halves" and ref.get("bh_rate")',
                      src)
        self.assertIn('v["both_halves_rate"] = ref["bh_rate"]', src)

    def test_no_live_text_repeats_the_wrong_definition(self):
        # The wrong glossary definition ("wins when each half has 1 goal
        # or more") survives only as a quoted historical error in the
        # 1 Dec plan doc, which names it as a misdefinition. No live
        # code or board text may state it as the definition.
        for name in ("build_report.py", "story_selector.py",
                     "goat_merge.py", "analyse_batch1.py",
                     "build_batch5.py", "analyze_batch6.py",
                     "build_early_analysis.py", "verify_board.py"):
            self.assertNotIn("wins when each half has 1 goal or more",
                             _read(name),
                             "%s repeats the wrong definition" % name)


if __name__ == "__main__":
    unittest.main()
