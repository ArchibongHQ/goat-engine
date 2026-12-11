"""NE12 acceptance tests: specifier normalisation for the verifier's
market lookup (GOAT Neural Engine build).

Peter approved the build 2 Dec 2026 ~07:39 WAT. NE3's live run found
S4 firing on 35/40 slice-1 legs because verdicts record specifier
"total=3.5" while the captured events.json inventory splits those
markets into per-line entries with NO specifier key at all (the line
lives in the outcome names / entry desc). These tests pin the NE12
behaviour against the STAGED modules in this directory:

  * find_market: "total=3.5" matches a per-line 3.5 entry whose
    specifier is null; it NEVER matches a 2.5 or 4.5 entry; "total=2.5"
    matches its own line; "total=3.5"/"3.5"/"line=3.5" spellings all
    match the same entry; "hcp=-2" matches "Away (+2.0)" (home-
    relative) and never the +1.5 line; a line-free market still
    matches by market+outcome; a genuinely absent market still fails
    (D7 DISAGREE, S4 still fires);
  * D8: the price check reads the leg's own market (market_id
    preference + exact-name preference), so "Goal Bounds - Away"
    no longer mis-binds to "Goal Bounds - Home";
  * book_main_slips.bind_live: the same normalisation on the booking
    bind — exact specifier first (the live-API shape, unchanged),
    per-line fallback for captured-shape entries, never a wrong line.

Run: python3 -m unittest tests.test_ne12_specifier -v
from this staging directory, with TMPDIR under
~/workspace/scratch/neural-engine/ne12-specifier/.
"""

import importlib.util
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine import goat_verifier_rederive as rd

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)


# ---------------------------------------------------------------------------
# Fixture builders (captured events.json shape: NO specifier key)
# ---------------------------------------------------------------------------

def captured_market(mid, name, outcomes, desc=None, status=0):
    return {"id": mid, "name": name, "desc": desc or name,
            "group": "Corners", "status": status,
            "outcomes": dict(outcomes)}


def corners_event():
    """One fixture with per-line Away Team Total Corners entries."""
    return {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
            "odds": {"markets": [
                captured_market("1", "1X2",
                                {"Home": 2.44, "Draw": 3.59, "Away": 3.03}),
                captured_market("900301", "Away Team Total Corners",
                                {"Over 2.5": 1.20, "Under 2.5": 4.00}),
                captured_market("900301", "Away Team Total Corners",
                                {"Over 3.5": 1.35, "Under 3.5": 3.05}),
                captured_market("900301", "Away Team Total Corners",
                                {"Over 4.5": 1.68, "Under 4.5": 2.10}),
            ]}}


def handicap_event():
    return {"eventId": "sr:match:2", "home": "Home FC", "away": "Away FC",
            "odds": {"markets": [
                captured_market("1", "1X2",
                                {"Home": 1.90, "Draw": 3.60, "Away": 4.20}),
                {"id": "16", "name": "Handicap",
                 "desc": "Asian Handicap -2", "group": "Main", "status": 0,
                 "outcomes": {"Home (-2.0)": 2.20, "Away (+2.0)": 1.63}},
                {"id": "16", "name": "Handicap",
                 "desc": "Asian Handicap 1.5", "group": "Main", "status": 0,
                 "outcomes": {"Home (+1.5)": 1.35, "Away (-1.5)": 3.00}},
            ]}}


def goal_bounds_event():
    """Sibling Goal Bounds markets: same outcome key, different price."""
    return {"eventId": "sr:match:3", "home": "Home FC", "away": "Away FC",
            "odds": {"markets": [
                captured_market("1", "1X2",
                                {"Home": 2.00, "Draw": 3.40, "Away": 3.80}),
                captured_market("450001", "Goal Bounds",
                                {"0": 11.59, "1-4": 1.50, "2-3+": 2.40}),
                captured_market("450002", "Goal Bounds - Home",
                                {"0": 9.00, "1-4": 1.90, "2-3+": 5.57}),
                captured_market("450003", "Goal Bounds - Away",
                                {"0": 7.85, "1-4": 2.10, "2-3+": 1.31}),
            ]}}


def both_halves_event():
    return {"eventId": "sr:match:4", "home": "Home FC", "away": "Away FC",
            "odds": {"markets": [
                captured_market("1", "1X2",
                                {"Home": 2.10, "Draw": 3.30, "Away": 3.60}),
                {"id": "59", "name": "Both Halves Under X.5",
                 "desc": "Both Halves Under 1.5", "group": "Goals",
                 "status": 0, "outcomes": {"Yes": 3.33, "No": 1.26}},
            ]}}


def make_verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "league": "Premiership", "market": "Away Team Total Corners",
         "market_id": "900301", "market_family": "corners",
         "specifier": "total=3.5", "outcome": "Over 3.5", "odds": 1.35,
         "combined_score": 80.0, "implied_prob": 69.3, "value_edge": 6.2,
         "previews_found": 5, "sources_checked": 2}
    v.update(kw)
    return v


def staged_params():
    with open(os.path.join(STAGING, "verifier_params.json")) as fh:
        return json.load(fh)


def empty_ctx():
    return {"league_means": rd.league_half_means({}),
            "corner_mean": rd.league_corner_mean({}),
            "events_by_id": {}}


class TestSpecifierParsing(unittest.TestCase):
    def test_total_spellings(self):
        for spec in ("total=3.5", "3.5", "line=3.5"):
            self.assertEqual(rd.parse_specifier_line(spec), ("total", 3.5))

    def test_hcp_spellings(self):
        self.assertEqual(rd.parse_specifier_line("hcp=-2"), ("hcp", -2.0))
        self.assertEqual(rd.parse_specifier_line("hcp=1.5"), ("hcp", 1.5))

    def test_line_free_and_unparseable(self):
        self.assertEqual(rd.parse_specifier_line(""), (None, None))
        self.assertEqual(rd.parse_specifier_line(None), (None, None))
        self.assertEqual(rd.parse_specifier_line("WRONG"), (None, None))

    def test_entry_line_from_outcome(self):
        self.assertEqual(rd._entry_line_from_outcome("Over 3.5"),
                         ("total", 3.5))
        self.assertEqual(rd._entry_line_from_outcome("Under 2.5"),
                         ("total", 2.5))
        # hcp is home-relative: Away (+2.0) is hcp=-2.
        self.assertEqual(rd._entry_line_from_outcome("Away (+2.0)"),
                         ("hcp", -2.0))
        self.assertEqual(rd._entry_line_from_outcome("Home (+1.5)"),
                         ("hcp", 1.5))
        self.assertEqual(rd._entry_line_from_outcome("Away +1.5"),
                         ("hcp", -1.5))
        # European handicap outcomes carry the starting score.
        self.assertEqual(rd._entry_line_from_outcome("Home (0:1)"),
                         ("hcp", -1.0))
        # Shapes that carry no line under the parser.
        self.assertEqual(rd._entry_line_from_outcome("1-4"), (None, None))
        self.assertEqual(rd._entry_line_from_outcome("No"), (None, None))

    def test_entry_line_from_desc(self):
        both = {"id": "59", "name": "Both Halves Under X.5",
                "desc": "Both Halves Under 1.5", "outcomes": {"No": 1.26}}
        self.assertEqual(rd.entry_specifier_line(both, "No"),
                         ("total", 1.5))
        ah = {"id": "16", "name": "Handicap",
              "desc": "Asian Handicap -2",
              "outcomes": {"Home (-2.0)": 2.20, "Away (+2.0)": 1.63}}
        self.assertEqual(rd.entry_specifier_line(ah, "Away (+2.0)"),
                         ("hcp", -2.0))

    def test_entry_specifier_field_wins(self):
        live = {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
                "outcomes": {"Over 2.5": 1.39, "Under 2.5": 2.70}}
        self.assertEqual(rd.entry_specifier_line(live, "Over 2.5"),
                         ("total", 2.5))
        bare = {"id": "18", "name": "Over/Under", "specifier": "2.5",
                "outcomes": {"Over 2.5": 1.39, "Under 2.5": 2.70}}
        self.assertEqual(rd.entry_specifier_line(bare, "Over 2.5"),
                         ("total", 2.5))

    def test_entry_line_is_read_off_the_entry_not_the_verdict(self):
        # Regression (NE12 review): entry_specifier_line used to parse
        # the VERDICT's outcome string, so a 2.5 entry posed as a 3.5
        # entry whenever the verdict outcome was "Over 3.5". The line
        # is a property of the entry: its own outcome keys agree on it.
        entry_25 = {"id": "900301", "name": "Away Team Total Corners",
                    "outcomes": {"Over 2.5": 1.20, "Under 2.5": 4.00}}
        self.assertEqual(rd.entry_specifier_line(entry_25, "Over 3.5"),
                         ("total", 2.5))
        self.assertEqual(rd.entry_specifier_line(entry_25),
                         ("total", 2.5))
        self.assertFalse(rd.specifier_matches("total=3.5", entry_25,
                                              "Over 3.5"))
        self.assertTrue(rd.specifier_matches("total=2.5", entry_25,
                                             "Over 2.5"))


class TestFindMarket(unittest.TestCase):
    def test_total_matches_per_line_null_specifier(self):
        ev = corners_event()
        m = rd.find_market(ev, "900301", "total=3.5", "Over 3.5")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["Over 3.5"], 1.35)

    def test_total_spellings_match_same_entry(self):
        ev = corners_event()
        for spec in ("total=3.5", "3.5", "line=3.5"):
            m = rd.find_market(ev, "900301", spec, "Over 3.5")
            self.assertIsNotNone(m, spec)
            self.assertEqual(m["outcomes"]["Over 3.5"], 1.35)

    def test_total_never_matches_a_different_line(self):
        ev = corners_event()
        # Only the 2.5 and 4.5 lines exist for this outcome set: a 3.5
        # verdict must find nothing, not the nearest line.
        ev2 = {"eventId": "sr:match:1", "odds": {"markets": [
            captured_market("900301", "Away Team Total Corners",
                            {"Over 2.5": 1.20, "Under 2.5": 4.00}),
            captured_market("900301", "Away Team Total Corners",
                            {"Over 4.5": 1.68, "Under 4.5": 2.10}),
        ]}}
        self.assertIsNone(rd.find_market(ev2, "900301", "total=3.5",
                                         "Over 3.5"))
        self.assertIsNone(rd.find_market(ev2, "900301", "total=3.5",
                                         "Under 3.5"))
        # And when all three lines exist, the 3.5 verdict binds the 3.5
        # entry, not the first entry with that market id.
        m = rd.find_market(ev, "900301", "total=3.5", "Under 3.5")
        self.assertEqual(m["outcomes"]["Under 3.5"], 3.05)

    def test_total_2_5_matches_its_own_line(self):
        ev = corners_event()
        m = rd.find_market(ev, "900301", "total=2.5", "Over 2.5")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["Over 2.5"], 1.20)

    def test_line_free_market_still_matches(self):
        ev = corners_event()
        m = rd.find_market(ev, "1", "", "Home")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["Home"], 2.44)
        m = rd.find_market(ev, "1", None, "Draw")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["Draw"], 3.59)

    def test_hcp_matches_home_relative_line(self):
        ev = handicap_event()
        m = rd.find_market(ev, "16", "hcp=-2", "Away (+2.0)")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["Away (+2.0)"], 1.63)
        m = rd.find_market(ev, "16", "hcp=1.5", "Home (+1.5)")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["Home (+1.5)"], 1.35)

    def test_hcp_never_matches_a_different_line(self):
        ev = handicap_event()
        self.assertIsNone(rd.find_market(ev, "16", "hcp=-2",
                                         "Away (+1.5)"))
        self.assertIsNone(rd.find_market(ev, "16", "hcp=1.5",
                                         "Home (-2.0)"))
        # A totals specifier never matches a handicap entry.
        self.assertIsNone(rd.find_market(ev, "16", "total=2",
                                         "Away (+2.0)"))

    def test_both_halves_under_matches_via_desc(self):
        ev = both_halves_event()
        m = rd.find_market(ev, "59", "total=1.5", "No")
        self.assertIsNotNone(m)
        self.assertEqual(m["outcomes"]["No"], 1.26)
        # A different line does not match the only entry.
        self.assertIsNone(rd.find_market(ev, "59", "total=2.5", "No"))

    def test_genuinely_absent_market_still_fails(self):
        ev = corners_event()
        self.assertIsNone(rd.find_market(ev, "900301", "total=5.5",
                                         "Over 5.5"))
        self.assertIsNone(rd.find_market(ev, "999999", "total=3.5",
                                         "Over 3.5"))
        self.assertIsNone(rd.find_market(ev, "900301", "WRONG",
                                         "Over 3.5"))

    def test_exact_specifier_still_wins_live_shape(self):
        live = {"eventId": "sr:match:1", "odds": {"markets": [
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over 2.5": 1.39, "Under 2.5": 2.70}},
            {"id": "18", "name": "Over/Under", "specifier": "total=3.5",
             "outcomes": {"Over 3.5": 1.80, "Under 3.5": 1.95}},
        ]}}
        m = rd.find_market(live, "18", "total=3.5", "Over 3.5")
        self.assertEqual(m["outcomes"]["Over 3.5"], 1.80)
        # Cross-spelling: verdict "total=2.5" vs entry specifier "2.5".
        bare = {"eventId": "sr:match:1", "odds": {"markets": [
            {"id": "18", "name": "Over/Under", "specifier": "2.5",
             "outcomes": {"Over 2.5": 1.39, "Under 2.5": 2.70}},
        ]}}
        m = rd.find_market(bare, "18", "total=2.5", "Over 2.5")
        self.assertIsNotNone(m)


class TestD7D8(unittest.TestCase):
    def test_d7_agrees_when_the_line_is_offered(self):
        verdict = make_verdict()
        res = rd.rederive_leg(verdict, verdict, corners_event(), None,
                              empty_ctx(), staged_params(), now_wat=None)
        self.assertEqual(res["checks"]["D7"]["status"], "AGREE")

    def test_d7_disagrees_when_the_line_is_absent(self):
        # Only 2.5/4.5 lines offered: the 3.5 market genuinely is not
        # offered, so D7 must still DISAGREE (S4 still fires).
        verdict = make_verdict()
        ev = {"eventId": "sr:match:1", "odds": {"markets": [
            captured_market("1", "1X2",
                            {"Home": 2.44, "Draw": 3.59, "Away": 3.03}),
            captured_market("900301", "Away Team Total Corners",
                            {"Over 2.5": 1.20, "Under 2.5": 4.00}),
            captured_market("900301", "Away Team Total Corners",
                            {"Over 4.5": 1.68, "Under 4.5": 2.10}),
        ]}}
        res = rd.rederive_leg(verdict, verdict, ev, None,
                              empty_ctx(), staged_params(), now_wat=None)
        self.assertEqual(res["checks"]["D7"]["status"], "DISAGREE")
        self.assertIn("absent from the live inventory",
                      res["checks"]["D7"]["detail"])

    def test_d8_reads_the_legs_own_goal_bounds_market(self):
        # NE3: D8 DISAGREE on sr:match:68380682 (Goal Bounds - Away
        # 2-3+ @1.31) because _bind_by_name bound "Goal Bounds -
        # Home" first (same outcome key, 5.57). With the market_id
        # the price is read off 450003 and D8 AGREEs.
        verdict = make_verdict(eventId="sr:match:3",
                               market="Goal Bounds - Away",
                               market_id="450003",
                               market_family="goal_bounds",
                               specifier="", outcome="2-3+", odds=1.31)
        res = rd.rederive_leg(verdict, verdict, goal_bounds_event(),
                              None, empty_ctx(), staged_params(),
                              now_wat=None)
        self.assertEqual(res["checks"]["D8"]["status"], "AGREE")

    def test_d8_binds_a_half_totals_leg(self):
        # Regression (NE12 review): the halves family only listed
        # "Win Either Half" in _bind_by_name, so a 1st-half totals
        # leg (family "halves", market "1st Half - Over/Under")
        # could never bind for D8 — sr:match:76161578 and 76455600
        # on the 2 Dec board. An entry named exactly the verdict's
        # market is that market, whatever family is recorded.
        ev = {"eventId": "sr:match:5", "odds": {"markets": [
            captured_market("1", "1X2",
                            {"Home": 2.44, "Draw": 3.59, "Away": 3.03}),
            captured_market("68", "1st Half - Over/Under",
                            {"Over 0.5": 1.48, "Under 0.5": 2.40}),
            captured_market("68", "1st Half - Over/Under",
                            {"Over 1.5": 2.10, "Under 1.5": 1.70}),
        ]}}
        verdict = make_verdict(eventId="sr:match:5",
                               market="1st Half - Over/Under",
                               market_id="68", market_family="halves",
                               specifier="total=0.5",
                               outcome="Over 0.5", odds=1.48)
        res = rd.rederive_leg(verdict, verdict, ev, None,
                              empty_ctx(), staged_params(), now_wat=None)
        self.assertEqual(res["checks"]["D8"]["status"], "AGREE")
        self.assertEqual(res["checks"]["D7"]["status"], "AGREE")

    def test_bind_by_name_prefers_the_exact_market_name(self):
        ev = goal_bounds_event()
        m = rd._bind_by_name(ev, "goal_bounds", "Goal Bounds - Away",
                             "2-3+", "")
        self.assertIsNotNone(m)
        self.assertEqual(m["id"], "450003")
        # And the market_id path is authoritative even when the name
        # scan would find a sibling first.
        m = rd._bind_by_name(ev, "goal_bounds", "Goal Bounds - Away",
                             "2-3+", "", market_id="450003")
        self.assertEqual(m["id"], "450003")
        self.assertEqual(m["outcomes"]["2-3+"], 1.31)

    def test_odds_in_payload_with_and_without_id(self):
        ev = goal_bounds_event()
        self.assertTrue(rd._odds_in_payload(
            ev, "goal_bounds", "Goal Bounds - Away", "2-3+", "", 1.31,
            market_id="450003"))
        # Without the id the name scan binds the first sibling with
        # that outcome key (Goal Bounds - Home, 5.57): documented
        # first-match behaviour of the no-id path, now guarded by the
        # exact-name preference in _bind_by_name — which binds 450003
        # here because the verdict market name matches exactly.
        self.assertTrue(rd._odds_in_payload(
            ev, "goal_bounds", "Goal Bounds - Away", "2-3+", "", 1.31))

    def test_d8_binds_or_over_by_id_despite_empty_name_market(self):
        # 11 Dec 2026: result_and_totals was absent from the binder's
        # family map, so D8 fell through to a substring scan. An
        # empty-name market matched every verdict market ("" in name)
        # and supplied an unrelated Yes price, falsely rejecting 39
        # verbatim Or-Over prices. The entry itself carries no
        # specifier; desc "Away or Over 2.5" carries the line.
        ev = {"eventId": "sr:match:6", "odds": {"markets": [
            captured_market("60010", "", {"Yes": 1.73, "No": 2.12},
                            desc="Any Team To Score 2 or More Goals"),
            captured_market("858", "Away Team Or Over X.5",
                            {"Yes": 1.50, "No": 2.35},
                            desc="Away or Over 2.5"),
        ]}}
        self.assertTrue(rd._odds_in_payload(
            ev, "result_and_totals", "Away Team Or Over X.5", "Yes",
            "total=2.5", 1.50, market_id="858"))
        self.assertFalse(rd._odds_in_payload(
            ev, "result_and_totals", "Away Team Or Over X.5", "Yes",
            "total=2.5", 1.73, market_id="858"))


# ---------------------------------------------------------------------------
# Booking bind (staged book_main_slips.py, live E2 shape + captured shape)
# ---------------------------------------------------------------------------

def load_book_main():
    # INTEGRATION: book_main_slips.py is a run-folder script at run
    # time (a copy is staged into the run folder at prep); the
    # canonical copy lives in the files dir, which is what this
    # test loads. files/run-folder/ never existed in this repo.
    path = os.path.join(STAGING, "book_main_slips.py")
    spec = importlib.util.spec_from_file_location("book_main_ne12", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def future_ms(hours=5):
    return int((datetime.now(timezone.utc)
                + timedelta(hours=hours)).timestamp() * 1000)


def canned_e2(markets):
    return {"bizCode": 10000,
            "data": {"gameId": "g1", "estimateStartTime": future_ms(),
                     "matchStatus": "Not start", "markets": markets}}


def live_market(mid, name, spec, outcomes):
    """Live E2 shape: outcomes are a LIST of {id, desc, odds}; the
    specifier may be present (live shape) or absent (captured shape)."""
    m = {"id": mid, "name": name,
         "outcomes": [{"id": "o%d" % i, "desc": d, "odds": o}
                      for i, (d, o) in enumerate(outcomes)]}
    if spec is not None:
        m["specifier"] = spec
    return m


def book_leg(**kw):
    x = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "market": "Away Team Total Corners", "specifier": "total=3.5",
         "outcome": "Over 3.5", "odds": 1.35,
         "bookAs": {"market_name": "Away Team Total Corners",
                    "specifier": "total=3.5",
                    "selection_desc": "Over 3.5",
                    "market_id": "900301"}}
    x.update(kw)
    return x


class TestBookBind(unittest.TestCase):
    def setUp(self):
        self.mod = load_book_main()
        self._orig_sleep = self.mod.time.sleep
        self.mod.time.sleep = lambda s: None
        self._orig_get_json = self.mod.get_json

    def tearDown(self):
        self.mod.time.sleep = self._orig_sleep
        self.mod.get_json = self._orig_get_json

    def bind(self, leg_dict, markets):
        self.mod.get_json = lambda url: canned_e2(markets)
        return self.mod.bind_live(leg_dict, {})

    def test_exact_specifier_live_shape_still_binds(self):
        sel, reason = self.bind(book_leg(), [
            live_market("900301", "Away Team Total Corners", "total=3.5",
                        [("Over 3.5", 1.35), ("Under 3.5", 3.05)])])
        self.assertIsNone(reason)
        self.assertEqual(sel["marketId"], "900301")
        self.assertEqual(sel["odds"], 1.35)

    def test_per_line_fallback_captured_shape(self):
        # No specifier key at all (the events.json capture shape):
        # the total=3.5 bookAs binds the 3.5 entry by its outcome line.
        sel, reason = self.bind(book_leg(), [
            live_market("900301", "Away Team Total Corners", None,
                        [("Over 2.5", 1.20), ("Under 2.5", 4.00)]),
            live_market("900301", "Away Team Total Corners", None,
                        [("Over 3.5", 1.35), ("Under 3.5", 3.05)]),
            live_market("900301", "Away Team Total Corners", None,
                        [("Over 4.5", 1.68), ("Under 4.5", 2.10)]),
        ])
        self.assertIsNone(reason)
        self.assertEqual(sel["marketId"], "900301")
        self.assertEqual(sel["odds"], 1.35)

    def test_per_line_fallback_never_binds_a_different_line(self):
        sel, reason = self.bind(book_leg(), [
            live_market("900301", "Away Team Total Corners", None,
                        [("Over 2.5", 1.20), ("Under 2.5", 4.00)]),
            live_market("900301", "Away Team Total Corners", None,
                        [("Over 4.5", 1.68), ("Under 4.5", 2.10)]),
        ])
        self.assertIsNone(sel)
        self.assertEqual(reason, "BOOK_AS_NOT_OFFERED")

    def test_bind_line_is_read_off_the_entry_not_the_wanted_outcome(self):
        # Regression (NE12 review): the entry line used to be parsed
        # from the WANTED outcome desc, so a 2.5 entry posed as a 3.5
        # entry. It is read off the entry's own outcome descs.
        entry_25 = live_market("900301", "Away Team Total Corners",
                               None, [("Over 2.5", 1.20),
                                      ("Under 2.5", 4.00)])
        self.assertEqual(self.mod._bind_entry_line(entry_25, "Over 3.5"),
                         ("total", 2.5))
        self.assertFalse(self.mod._bind_specifier_matches(
            "total=3.5", entry_25, "Over 3.5"))

    def test_hcp_fallback_captured_shape(self):
        leg = book_leg(market="Handicap", specifier="hcp=-2",
                       outcome="Away (+2.0)", odds=1.63,
                       bookAs={"market_name": "Handicap",
                               "specifier": "hcp=-2",
                               "selection_desc": "Away (+2.0)",
                               "market_id": "16"})
        sel, reason = self.bind(leg, [
            live_market("16", "Handicap", None,
                        [("Home (-2.0)", 2.20), ("Away (+2.0)", 1.63)]),
        ])
        self.assertIsNone(reason)
        self.assertEqual(sel["odds"], 1.63)

    def test_bare_number_live_specifier(self):
        # Live Both Halves entries carry a bare-number specifier
        # ("1.5"); a total=1.5 bookAs must bind it.
        leg = book_leg(market="Both Halves Under 1.5",
                       specifier="total=1.5", outcome="No", odds=1.26,
                       bookAs={"market_name": "Both Halves Under X.5",
                               "specifier": "total=1.5",
                               "selection_desc": "No",
                               "market_id": "59"})
        sel, reason = self.bind(leg, [
            live_market("59", "Both Halves Under X.5", "1.5",
                        [("Yes", 3.33), ("No", 1.26)]),
        ])
        self.assertIsNone(reason)
        self.assertEqual(sel["odds"], 1.26)

    def test_line_free_bind_unchanged(self):
        leg = book_leg(market="1X2", specifier="", outcome="Home",
                       odds=2.44,
                       bookAs={"market_name": "1X2", "specifier": "",
                               "selection_desc": "Home",
                               "market_id": "1"})
        sel, reason = self.bind(leg, [
            live_market("1", "1X2", "",
                        [("Home", 2.44), ("Draw", 3.59), ("Away", 3.03)]),
        ])
        self.assertIsNone(reason)
        self.assertEqual(sel["odds"], 2.44)


if __name__ == "__main__":
    unittest.main()
