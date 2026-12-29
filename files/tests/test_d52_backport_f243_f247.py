#!/usr/bin/env python3
"""D-52 back-port tests — F-243 to F-247 (9 Dec 2026 re-derivation fixes).

F-243 (Tier 1 c_hat exemption in the slip-build check) needed NO port:
the repo checklist already carries it — pinned here by source, and
behaviourally by test_run_checklist.py's Tier 1 tests. The other four
are live-only fixes ported into the repo by this change:

  F-244  bookers keep an already-booked slip's recorded legs
         (journal-skip + NEVER_REBOOK), error None with a note.
  F-245  a slip whose every leg vanished at booking is a faithful drop
         (booked_legs [], no error, note) and the checklist exempts
         exactly that shape from the no-code / no-codes-entry problems.
  F-246  slips.json envelope date comes from the run (verdicts.json),
         not the hardcoded "2026-12-02" literal.
  F-247  band-discounted confidence clips to [0, 100] (the F7 fitted
         bands carry negative discounts at 70%+, so raw - gap can
         exceed 100 — Esperance 101.2 on the 9 Dec board).

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if FILES not in sys.path:
    # build_report.py does `import slip_builder` at module level.
    sys.path.insert(0, FILES)
import suite_gate  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_composition_fixture import (  # noqa: E402
    write_passing_gate_composition)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gs = _load("goat_scoring", os.path.join(FILES, "goat_scoring.py"))
BSA = _load("book_slips_api", os.path.join(FILES, "book_slips_api.py"))
rc = _load("run_checklist", os.path.join(FILES, "run_checklist.py"))
br = _load("build_report", os.path.join(FILES, "build_report.py"))


# ---------------------------------------------------------------- F-247
def _write_hard_gate_ready(folder):
    """Ready hard AI Mode enrichment gate record for fixtures.

    Test-change-reason lane 6009: board entry refuses without
    enrichment for all acquired fixtures, so report fixtures
    carry a named zero-fixture empty-pack provenance
    census and matching owner job identity.
    """
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-01",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {"board_date": "2026-12-01", "generation_id": "gen1",
              "queried": 0, "answered": 0, "accepted": 0,
              "joined": 0, "consumed": 0, "rejected": 0,
              "pending": 0, "unavailable": 0, "expired": 0,
              "stop_reason": None, "structured_present": [],
              "acquired_fixture_count": 0,
              "acquired_fixture_coverage": dict(provenance),
              "empty_pack_provenance": dict(provenance)}
    for name, payload in (
            ("aimode_enrichment_census.json", census),
            ("aimode_owner_job.json",
             {"board_date": "2026-12-01",
              "generation_id": "gen1", "tasks": []}),
            ("aimode_owner_answers.json", {})):
        with open(os.path.join(folder, name), "w") as handle:
            json.dump(payload, handle)
class F247ConfidenceClipCase(unittest.TestCase):
    def setUp(self):
        self._flag = gs.F7_INTERIM_ENABLED

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._flag

    def test_ceiling_f7_negative_discount(self):
        # Esperance 2H DC, 9 Dec board: raw 97.4 - (-3.8) = 101.2.
        gs.F7_INTERIM_ENABLED = True
        # Monotone map live (14 Dec 2026): clip [1, 99].
        self.assertEqual(gs.confidence_from_raw(97.4, 97.4), 99.0)

    def test_floor_interim_positive_discount(self):
        # PLAN step discount was 33: 5 - 33 = -28. Monotone map
        # floors the adjusted value at 1, never negative.
        gs.F7_INTERIM_ENABLED = False
        self.assertEqual(gs.confidence_from_raw(5.0, 5.0), 1.0)

    def test_ordinary_value_unchanged(self):
        # 65% implied, F7 on: 65 - (-3.0) = 68 (existing pin).
        gs.F7_INTERIM_ENABLED = True
        self.assertAlmostEqual(gs.confidence_from_raw(65.0, 65.0), 68.0,
                               places=9)
        # F7 off: 65 - 9 = 56 (midpoint anchor preserves the pin).
        gs.F7_INTERIM_ENABLED = False
        self.assertAlmostEqual(gs.confidence_from_raw(65.0, 65.0), 56.0,
                               places=9)

    def test_swap_and_early_sites_carry_the_clip(self):
        # The three inline `cand_conf = prob*100 - gap` sites in the
        # swapper and the inline site in the early-pass driver compute
        # the same quantity outside confidence_from_raw; each must
        # carry the same [0, 100] clip (behaviourally covered by the
        # shared arithmetic above; this pins the sites themselves).
        # Phase 5: the verifier files moved into engine/.
        swap = open(os.path.join(FILES, "engine",
                                 "goat_verifier_swap.py")).read()
        self.assertEqual(
            swap.count("cand_conf = min(100.0, max(0.0, prob * 100 - gap))"), 2)
        self.assertIn(
            "cand_conf = min(100.0, max(0.0, (prob * 100 - gap", swap)
        self.assertNotIn("cand_conf = prob * 100 - gap\n", swap)
        early = open(os.path.join(FILES, "build_early_analysis.py")).read()
        self.assertIn("conf = min(100.0, max(0.0, conf))", early)


# ---------------------------------------------------------------- F-243
class F243Tier1ExemptionPresentCase(unittest.TestCase):
    def test_repo_checklist_carries_the_tier1_exemption(self):
        # The Tier 1 (3 odds) c_hat exemption is config now
        # (11 Dec 2026): slips_config.json ranks three_odds by
        # calibrated_p and the checklist reads each category's
        # effective rank_key, subsuming the old hardcoded exemption.
        # Pin both halves so the exemption cannot silently vanish.
        # (Behaviourally covered by test_run_checklist.py.)
        cfg = json.load(open(os.path.join(FILES, "slips_config.json")))
        three = [c for c in cfg["categories"]
                 if c["name"] == "steady_2"]
        self.assertEqual(len(three), 1)
        self.assertEqual(three[0]["rank_key"], "confidence")
        src = open(os.path.join(FILES, "run_checklist.py")).read()
        self.assertIn('"calibrated_p (c_hat)"', src)


# ---------------------------------------------------------------- F-244/F-245
# Book-slips-api harness (same stubbed network as test_book_slips_api.py).
def future_ms(hours=5):
    return int((datetime.now(timezone.utc)
                + timedelta(hours=hours)).timestamp() * 1000)


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": oid, "desc": desc, "odds": odds}
                         for oid, desc, odds in outcomes]}


EVENTS = {
    "sr:match:1": {"eventId": "sr:match:1", "gameId": "g1",
                   "estimateStartTime": future_ms(), "matchStatus": "Not start",
                   "markets": [market("18", "Over/Under", "total=1.5",
                                      [("o1", "Over 1.5", 1.50),
                                       ("o2", "Under 1.5", 2.50)])]},
    "sr:match:2": {"eventId": "sr:match:2", "gameId": "g2",
                   "estimateStartTime": future_ms(), "matchStatus": "Not start",
                   "markets": [market("1", "1X2", "",
                                      [("o1", "Home", 2.00),
                                       ("o2", "Draw", 3.40),
                                       ("o3", "Away", 3.60)])]},
}


def leg(**kw):
    x = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "market": "Over/Under", "market_id": "18", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.50, "lb_ev": 0.05}
    x.update(kw)
    # Gate-clean probability truth (Q4/Q17, PR855 pattern):
    # confidence is implied plus a 10 point edge, edge and EV
    # agree with confidence and odds, and the leg carries a
    # SUPPORTED exact-leg audit plus odds age, so booking judges
    # the journal mechanism, not a stale synthetic claim.
    conf = round(100.0 / x["odds"] + 10.0, 2)
    x.update({
        "c_hat": conf, "confidence": conf,
        "implied_prob": round(conf - 8.0, 2),
        "value_edge": 10.0,
        "ev_value": round(conf * x["odds"] - 100.0, 1),
        "odds_age_hours": 1.0,
        "goal_verifier": {"action": "KEEP",
            "evidence_audit": {"verdict": "SUPPORTED",
                "audited_market": x["market"],
                "audited_specifier": x["specifier"],
                "audited_outcome": x["outcome"],
                "audited_odds": x["odds"]}}})
    return x


class BookSlipsApiD52Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.run_dir = os.path.join(self.dir, "2026-12-07")
        os.makedirs(self.run_dir)
        # Booking refuses without a passed release gate record
        # (19 Dec 2026 wiring, Q4/Q17 fail closed). These journal
        # fixtures are a passed board; the withheld refusal has
        # its own tests elsewhere.
        with open(os.path.join(self.run_dir, "release_gate.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"passed": True}, fh)
        # Suite stop rule (23 Dec 2026): the pipeline booker
        # also refuses --book without a fresh green suite
        # record, so the fixture carries the record a real
        # run folder holds after the recorded repo suite.
        # The gate itself is pinned in
        # test_pipeline_booker_suite_gate_20261223.py.
        with open(os.path.join(self.run_dir, "main_suite.log"),
                  "w", encoding="utf-8") as _lf:  # bound suite log
            _lf.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
        with open(os.path.join(self.run_dir,
                               "suite_result.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({
                "status": "PASS", "exit_code": 0,
                "run_date": "2026-12-07",
                "suite_dir": FILES,
                **suite_gate.suite_provenance(FILES),
                "suite_log_sha256": hashlib.sha256(
                    b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest(),
                "log": "main_suite.log",
                "result_line": "OK (skipped=35)",
                "recorded_at_utc":
                    datetime.now(timezone.utc).isoformat()}, fh)
        self._saved = (BSA.get_json, BSA.post_json, BSA.time.sleep)
        BSA.time.sleep = lambda s: None
        self._orig_argv = sys.argv
        self.post_calls = {"n": 0}

    def tearDown(self):
        BSA.get_json, BSA.post_json, BSA.time.sleep = self._saved
        sys.argv = self._orig_argv

    def _stub_network(self):
        def get_json(url, retries=3):
            if "pcUpcomingEvents" in url:
                return {"bizCode": 10000,
                        "data": {"totalNum": 2,
                                 "tournaments": [{"name": "Test League",
                                                  "events": [
                                                      {"eventId": "sr:match:1",
                                                       "homeTeamName": "Home FC",
                                                       "awayTeamName": "Away FC",
                                                       "estimateStartTime": future_ms()},
                                                      {"eventId": "sr:match:2",
                                                       "homeTeamName": "Other FC",
                                                       "awayTeamName": "Third FC",
                                                       "estimateStartTime": future_ms()},
                                                  ]}]}}
            if "factsCenter/event" in url:
                for eid, ev in EVENTS.items():
                    if eid.replace(":", "%3A") in url or eid in url:
                        return {"bizCode": 10000, "data": ev}
                return {"bizCode": 10000, "data": {}}
            if "/orders/share/" in url:
                return {"bizCode": 10000,
                        "data": {"ticket": {"selections": [
                            {"eventId": "sr:match:1", "marketId": "18",
                             "specifier": "total=1.5", "outcomeId": "o1"},
                            {"eventId": "sr:match:2", "marketId": "1",
                             "specifier": "", "outcomeId": "o1"}]},
                                  "outcomes": [dict(EVENTS["sr:match:1"]),
                                               dict(EVENTS["sr:match:2"])]}}
            raise AssertionError(f"unexpected GET {url}")

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            n = len(payload["selections"])
            return (200, {"bizCode": 10000,
                          "data": {"shareCode": "TEST01",
                                   "shareURL": "https://x/TEST01",
                                   "ticket": {"selections": [{"id": i}
                                                             for i in range(n)]}}})

        BSA.get_json = get_json
        BSA.post_json = post_json

    def _write(self, name, obj):
        with open(os.path.join(self.run_dir, name), "w") as f:
            json.dump(obj, f)

    def _book(self):
        # Test-change-reason: full gate composition fixture, as in
        # test_book_slips_api. The real gate judges the records.
        write_passing_gate_composition(self.run_dir)
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir, "--book"]
        self.assertEqual(BSA.main(), 0)
        with open(os.path.join(self.run_dir, "booking_2026-12-07.json")) as f:
            return json.load(f)

    def test_f244_journal_skip_keeps_recorded_legs(self):
        # Book once, then book again: the journal-skipped slip keeps
        # its recorded booked_legs with error None (before F-244 it
        # wrote booked_legs [] + an error, failing slip-merge and
        # book-verify even though the booking was faithful).
        self._stub_network()
        self._write("slips.json", {"slips": [{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00)]}]})
        first = self._book()
        self.assertEqual(first["slips"]["Test slip"]["booked"], 2)
        self.assertEqual(self.post_calls["n"], 1)
        second = self._book()
        entry = second["slips"]["Test slip"]
        self.assertEqual(self.post_calls["n"], 1)  # nothing re-minted
        self.assertIsNone(entry.get("error"))
        self.assertEqual(len(entry["booked_legs"]), 2)
        self.assertEqual(entry["booked_legs"],
                         first["slips"]["Test slip"]["booked_legs"])
        # Security review 24 Dec 2026: verified survives the skip
        # only on leg identity hash proof, named in the note.
        self.assertIn("leg identity hash proof",
                      entry.get("note", ""))
        self.assertTrue(entry.get("verified"))

    def test_f244_never_rebook_keeps_early_legs(self):
        # Overnight is NEVER_REBOOK: the entry carries the early
        # pass's booked legs (from early_booking.json), error None.
        self._stub_network()
        self._write("slips.json", {"slips": [{"name": "Overnight", "legs": [
            leg()]}]})
        self._write("early_codes.json", {"slips": [
            {"category": "Overnight", "code": "KHEXJ6", "legs": 2,
             "combined_odds": 3.30,
             "loadUrl": "https://www.sportybet.com/ng/?shareCode=KHEXJ6"}]})
        eb_legs = [{"eventId": "sr:match:1", "match": "Home FC v Away FC",
                    "bound_market": "Over/Under", "bound_outcome": "Over 1.5",
                    "bound_specifier": "total=1.5",
                    "bound_odds": 1.50, "analysed_odds": 1.50},
                   {"eventId": "sr:match:2", "match": "Other FC v Third FC",
                    "bound_market": "1X2", "bound_outcome": "Home",
                    "bound_specifier": "",
                    "bound_odds": 2.00, "analysed_odds": 2.00}]
        self._write("early_booking.json", {"slips": {"Overnight": {
            "code": "KHEXJ6", "booked": 2, "totalOdds": 3.00,
            "booked_legs": eb_legs, "unmatched": []}}})
        booking = self._book()
        entry = booking["slips"]["Overnight"]
        self.assertEqual(entry["code"], "KHEXJ6")
        self.assertEqual(entry["requested"], 2)  # F-259: legs actually booked
        self.assertEqual(entry["booked"], 2)
        self.assertEqual(entry["booked_legs"], eb_legs)
        self.assertIsNone(entry.get("error"))
        # Security review: early code reload-proved, not trusted.
        self.assertTrue(entry.get("verified"))
        self.assertEqual(entry.get("note"),
                         "already booked by early pass — not re-booked")
        self.assertEqual(self.post_calls["n"], 0)  # nothing minted

    def test_f244_never_rebook_falls_back_to_error_without_record(self):
        # No early_booking.json: keep the error shape so the checklist
        # fails honestly instead of claiming booked legs it never saw.
        self._stub_network()
        self._write("slips.json", {"slips": [{"name": "Overnight", "legs": [
            leg()]}]})
        self._write("early_codes.json", {"slips": [
            {"category": "Overnight", "code": "KHEXJ6", "legs": 1,
             "combined_odds": 1.50,
             "loadUrl": "https://www.sportybet.com/ng/?shareCode=KHEXJ6"}]})
        booking = self._book()
        entry = booking["slips"]["Overnight"]
        self.assertEqual(entry["booked_legs"], [])
        self.assertEqual(entry.get("error"),
                         "already booked by early pass — not re-booked")

    def test_f245_all_legs_vanished_is_a_faithful_drop(self):
        # The slip's only leg is on an event the book no longer lists:
        # no code is created (a code with zero legs is never created),
        # booked_legs [], no error, note records why.
        self._stub_network()
        self._write("slips.json", {"slips": [{"name": "Match result 10",
                                              "legs": [leg(
                                                  eventId="sr:match:99",
                                                  home="Ghost FC",
                                                  away="Nope FC")]}]})
        booking = self._book()
        entry = booking["slips"]["Match result 10"]
        self.assertIsNone(entry.get("code"))
        self.assertEqual(entry["requested"], 1)
        self.assertEqual(entry["booked"], 0)
        self.assertIsNone(entry.get("totalOdds"))
        self.assertEqual(entry.get("booked_legs"), [])
        self.assertEqual(len(entry["unmatched"]), 1)
        self.assertIsNone(entry.get("error"))
        self.assertIn("slip dropped, no code", entry.get("note", ""))

    def test_load_early_booking_missing_is_empty(self):
        self.assertEqual(BSA.load_early_booking(self.run_dir), {"slips": {}})

    def test_load_early_booking_reads_the_file(self):
        self._write("early_booking.json", {"slips": {"Overnight": {"code": "X"}}})
        self.assertEqual(BSA.load_early_booking(self.run_dir),
                         {"slips": {"Overnight": {"code": "X"}}})


# ---------------------------------------------------------------- F-245 (checklist)
def _cl_verdict(**kw):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "level": "Senior",
         "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "verdict": "SELECTION", "market": "Over/Under", "market_family": "totals",
         "market_id": "18", "specifier": "total=1.5", "outcome": "Over 1.5", "odds": 1.30,
         "raw_prob": 80, "raw_edge": 5.0, "confidence": 70, "implied_prob": 0.77,
         "combined_score": 70.0, "previews_found": 10, "thin_data": False,
         "score_breakdown": {"edge": 70, "confidence": 70, "data": 70,
                             "lowvar": 70, "news": 70},
         "evaluated_families": {"1x2": "x", "double_chance": "x",
                                "draw_no_bet": "x", "asian_handicap": "x",
                                "handicap_3way": "x", "totals": "x",
                                "asian_totals": "x", "team_totals": "x",
                                "btts": "x", "both_halves": "x", "halves": "x",
                                "result_and_totals": "x", "goal_bounds": "x",
                                "to_qualify": "x", "corners": "x",
                                "cards_shots_fouls_offsides": "x"},
         "pivoted": False}
    v.update(kw)
    return v


def _cl_event(**kw):
    e = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "marketCount_listing": 5,
         "odds": {"markets": [{"name": "1X2"}, {"name": "Over/Under"}]},
         "stats": {"stats_season_goals": True, "stats_season_fixtures": True,
                   "h2h": []},
         "statscoverage": {"odds_present": True, "xg_present": True,
                           "weather_present": True, "elo_present": True}}
    e.update(kw)
    return e


class F245ChecklistCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.leg = _cl_verdict()
        self._write("verdicts.json", [self.leg])
        self._write("events.json", [_cl_event()])
        self._write("coverage.json",
                    {"odds_present_share": 1.0, "stats_present_share": 1.0,
                     "xg_share": 1.0, "weather_share": 1.0, "elo_share": 1.0,
                     "leagues_total": 1})
        # The slip holds the one leg; the booking drops it faithfully.
        self._write("slips.json", {"top_10": {"legs": [dict(self.leg)]}})
        self._write("codes.json", {"slips": []})

    def _write(self, name, obj):
        with open(os.path.join(self.dir, name), "w") as f:
            json.dump(obj, f)

    def _check(self, booking):
        self._write("booking.json", booking)
        old = sys.argv
        sys.argv = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                    "--slips", "slips.json", "--report", "no_such_report.html",
                    "--booking", "booking.json", "--codes", "codes.json"]
        try:
            rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        return {i["id"]: i for i in out["items"]}

    def _faithful_drop(self, error=None):
        return {"slips": {"top_10": {
            "code": None, "requested": 1, "booked": 0, "totalOdds": None,
            "booked_legs": [], "ticket_legs": 0,
            "unmatched": [{"eventId": "sr:match:100",
                           "reason": "BOOK_AS_NOT_OFFERED"}],
            "error": error,
            "note": "no picks could be mapped — slip dropped, no code"}}}

    def test_faithful_drop_warns_book_verify(self):
        # 9 Dec Match result 10: booked 0, shortfall fully accounted,
        # no code, no totalOdds — the missing code is the correct
        # record, not a verification failure. Checklist truth
        # (14 Dec audit): requested != booked is named as WARN,
        # never a PASS claiming equality.
        items = self._check(self._faithful_drop())
        self.assertEqual(items["book-verify"]["status"], "WARN",
                         items["book-verify"]["evidence"])
        self.assertIn("requested != booked",
                      items["book-verify"]["evidence"])

    def test_error_carrying_faithful_drop_warns_book_verify(self):
        # F-261: an ambiguous E3 failure drops the same shape but MUST
        # record its error as the reason for the drop — and still not
        # fail; requested != booked warns (14 Dec checklist truth).
        items = self._check(self._faithful_drop(error="TimeoutError: E3"))
        self.assertEqual(items["book-verify"]["status"], "WARN",
                         items["book-verify"]["evidence"])
        self.assertIn("requested != booked",
                      items["book-verify"]["evidence"])

    def test_unaccounted_drop_still_fails(self):
        # Booked 0 with nothing in unmatched is NOT a faithful drop:
        # the shortfall is unaccounted for, so book-verify still fails.
        bad = self._faithful_drop()
        bad["slips"]["top_10"]["unmatched"] = []
        items = self._check(bad)
        self.assertEqual(items["book-verify"]["status"], "FAIL")


# ---------------------------------------------------------------- F-246
class F246SlipsDateCase(unittest.TestCase):
    def test_slips_json_carries_the_run_date(self):
        # --slips-only rebuilds slips.json from verdicts dated 9 Dec:
        # the envelope must say 2026-12-09, not the old 2026-12-02.
        d = tempfile.mkdtemp()
        old_base = br.BASE
        br.BASE = d
        _write_hard_gate_ready(d)
        try:
            v = _cl_verdict()
            # Tier 1 rates from the totals reason (a dict); the "x"
            # placeholders the checklist helper uses are strings.
            v["evaluated_families"] = dict(v["evaluated_families"])
            v["evaluated_families"]["totals"] = {"reason": ""}
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump({"date": "2026-12-09",
                           "generated_at_utc": "2026-12-09T01:43:00Z",
                           "verdicts": [v]}, f)
            with open(os.path.join(d, "events.json"), "w") as f:
                json.dump([_cl_event()], f)
            self.assertEqual(br.main(["--slips-only"]), 0)
            with open(os.path.join(d, "slips.json")) as f:
                slips = json.load(f)
            self.assertEqual(slips["date"], "2026-12-09")
            self.assertEqual(slips["generated_at"], "2026-12-09T01:43:00Z")
        finally:
            br.BASE = old_base


if __name__ == "__main__":
    unittest.main()
