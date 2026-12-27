#!/usr/bin/env python3
"""D-77: rest of the fix for the 9 Dec 2026 wrong-program booking run
(F-251/F-252).

All fixtures are the REAL 9 Dec evidence, verified on disk from
~/workspace/daily-runs/2026-12-09/:
- the 18-entry journal: the 02:03 "3 odds" entry (XP2GM9), the 9 stale
  snake_case entries written by the legacy booker at 07:26, and the 8
  display-name entries written by the correct re-book at 07:50-51
  (same 8 codes — the re-book was content-deterministic);
- the 20-entry booking file (booking_2026-12-09.json.pre-cleanup.bak):
  10 display-name entries beside 10 snake_case ones;
- the two dropped legs: Bugesera FC v Mukura VS Over 1.5 @1.48
  (sr:match:73806178 — SportyBet re-lined the totals market from 1.5
  to 2.5) and AC Leon v Milan Futuro Over 2.5 @1.75
  (sr:match:76772772 — transiently withdrawn), both
  BOOK_AS_NOT_OFFERED in the Lottery ticket slip.

Tests:
1. re-book merge replaces, never keeps (item 3) — on the 20-entry shape;
2. journal guard is key-insensitive (item 4) — snake_case-only journal;
3. legacy booker refuses without --fallback, runs with it (item 2);
4. bind audit names each dropped leg, its reason and the live-response
   state (item 6) — the Bugesera re-line vs the AC Leon withdrawal are
   distinguishable from the audit alone;
5. journal prune removes exactly the 9 stale aliases, with a verified
   backup (item 5).

The E2/E3 network is stubbed: get_json and post_json are
monkeypatched with canned payloads, so no live call is ever made.

Run: python3 -m unittest tests.test_d77_booking_fix -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import io
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone, timedelta

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)  # slip_builder lives beside the booker
import suite_gate  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_composition_fixture import (  # noqa: E402
    write_passing_gate_composition)

import slip_builder  # noqa: E402
import book_main_slips as BMS  # noqa: E402


def _load_module(name, filename):
    path = os.path.join(FILES, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BSA = _load_module("book_slips_api", "book_slips_api.py")
PRUNE = _load_module("prune_journal_aliases", "prune_journal_aliases.py")
CFG = slip_builder.load_config(os.path.join(FILES, "slips_config.json"))
INTERNAL_BY_NAME = {d: i for i, d in
                    slip_builder.display_map(CFG).items()}

# --- Real 9 Dec 2026 evidence (verified on disk) --------------------
# The 18-entry journal: (key, code, booked, totalOdds, booked_at_utc).
JOURNAL_9DEC = [
    ("3 odds", "XP2GM9", 5, 2.38, "2026-12-09T02:03:25.747002+00:00"),
    ("three_odds", "XP2GM9", 5, 2.34, "2026-12-09T07:26:41.606745+00:00"),
    ("hundred_odds", "YLGKFE", 18, 110.25,
     "2026-12-09T07:26:43.514740+00:00"),
    ("thousand_odds", "WHWZX1", 22, 882.78,
     "2026-12-09T07:26:45.240437+00:00"),
    ("lottery_ticket", "WRVFRF", 32, 1950.85,
     "2026-12-09T07:26:46.878946+00:00"),
    ("twenty_thousand_odds", "WR8NCW", 12, 98.79,
     "2026-12-09T07:26:48.735194+00:00"),
    ("defensible_10", "X1NBP8", 10, 17.02,
     "2026-12-09T07:26:50.355922+00:00"),
    ("match_result_10", "Y1AM2X", 4, 3.18,
     "2026-12-09T07:26:52.163267+00:00"),
    ("halves_10", "YMH6AJ", 10, 20.05,
     "2026-12-09T07:26:53.661187+00:00"),
    ("corners_10", "WUXGKU", 1, 1.46,
     "2026-12-09T07:26:55.432557+00:00"),
    ("100 odds", "YLGKFE", 18, 110.25, "2026-12-09T07:50:43.771454+00:00"),
    ("1000 odds", "WHWZX1", 22, 882.78, "2026-12-09T07:50:46.928959+00:00"),
    ("Lottery ticket", "WRVFRF", 32, 1912.84,
     "2026-12-09T07:50:50.082708+00:00"),
    ("20,000 odds", "WR8NCW", 12, 98.79, "2026-12-09T07:50:52.890038+00:00"),
    ("Defensible 10", "X1NBP8", 10, 17.02,
     "2026-12-09T07:50:55.824886+00:00"),
    ("Match result 10", "Y1AM2X", 4, 3.18,
     "2026-12-09T07:50:58.576496+00:00"),
    ("Halves 10", "YMH6AJ", 10, 20.05, "2026-12-09T07:51:01.527046+00:00"),
    ("Corners 10", "WUXGKU", 1, 1.46, "2026-12-09T07:51:04.239997+00:00"),
]
# The 9 stale snake_case aliases (item 5 removes exactly these).
STALE_9 = ["three_odds", "hundred_odds", "thousand_odds",
           "lottery_ticket", "twenty_thousand_odds", "defensible_10",
           "match_result_10", "halves_10", "corners_10"]
# (display name, internal name) for the 9 morning slips + Overnight.
SLIPS_9DEC = [("3 odds", "three_odds"), ("100 odds", "hundred_odds"),
              ("1000 odds", "thousand_odds"),
              ("Lottery ticket", "lottery_ticket"),
              ("20,000 odds", "twenty_thousand_odds"),
              ("Defensible 10", "defensible_10"),
              ("Match result 10", "match_result_10"),
              ("Halves 10", "halves_10"), ("Corners 10", "corners_10")]
# The two dropped legs (slips.json shape, real eventIds/odds).
# Test-change-reason: the two dropped legs keep their real
# identity and odds, but confidence, edge and EV now agree and
# each carries a SUPPORTED exact-leg audit plus odds age
# (Q4/Q17, PR855 pattern), so they reach the bind and drop as
# BOOK_AS_NOT_OFFERED instead of dropping at admission.
def _dropped_leg(base):
    conf = round(100.0 / base["odds"] + 10.0, 2)
    base.update({
        "confidence": conf, "c_hat": conf,
        "confidence_calibrated": conf,
        "implied_prob": round(conf - 8.0, 2),
        "value_edge": 10.0,
        "ev_value": round(conf * base["odds"] - 100.0, 1),
        "lb_chance": round(1.05 / base["odds"], 6), "lb_ev": 0.05,
        "odds_age_hours": 1.0,
        "story_pick": {"market": base["market"],
                       "outcome": base["outcome"]},
        "story_disagrees": False, "thin_data": False,
        "goal_verifier": {"action": "KEEP",
            "evidence_audit": {"verdict": "SUPPORTED",
                "audited_market": base["market"],
                "audited_specifier": base["specifier"],
                "audited_outcome": base["outcome"],
                "audited_odds": base["odds"]}}})
    return base


BUGESEERA = _dropped_leg(
    {"eventId": "sr:match:73806178", "home": "Bugesera FC",
     "away": "Mukura VS", "market": "Over/Under",
     "market_id": "18", "specifier": "total=1.5",
     "outcome": "Over 1.5", "odds": 1.48,
     "kickoff_wat": "2026-12-09 14:00:00+01:00"})
AC_LEON = _dropped_leg(
    {"eventId": "sr:match:76772772", "home": "AC Leon",
     "away": "Milan Futuro", "market": "Over/Under",
     "market_id": "18", "specifier": "total=2.5",
     "outcome": "Over 2.5", "odds": 1.75,
     "kickoff_wat": "2026-12-09 14:30:00+01:00"})


def _journal_dict(rows):
    return {"slips": {
        key: {"code": code, "loadUrl": f"https://x/{code}",
              "booked": booked, "totalOdds": total,
              "booked_at_utc": at}
        for key, code, booked, total, at in rows}}


def future_ms(hours=5):
    return int((datetime.now(timezone.utc)
                + timedelta(hours=hours)).timestamp() * 1000)


def _market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": oid, "desc": desc, "odds": odds}
                         for oid, desc, odds in outcomes]}


def _stub_events():
    """Stub event payloads. E1 + E2_k bind; Bugesera's market 18 is
    re-lined to total=2.5 only (the 1.5 line is gone); AC Leon's
    markets are withdrawn entirely. Both legs must therefore drop as
    BOOK_AS_NOT_OFFERED — for different live reasons, which the bind
    audit must distinguish."""
    evs = {
        "sr:match:1": {
            "eventId": "sr:match:1", "gameId": "g1",
            "estimateStartTime": future_ms(), "matchStatus": "Not start",
            "markets": [_market("18", "Over/Under", "total=1.5",
                                [("o1", "Over 1.5", 1.50),
                                 ("o2", "Under 1.5", 2.50)]),
                        _market("1", "1X2", "",
                                [("o1", "Home", 1.50),
                                 ("o2", "Draw", 3.40),
                                 ("o3", "Away", 3.60)]),
                        _market("60", "Home To Win Either Half", "",
                                [("o1", "Yes", 1.50),
                                 ("o2", "No", 2.50)]),
                        _market("166", "Corners Over/Under",
                                "total=8.5",
                                [("o1", "Over 8.5", 1.50),
                                 ("o2", "Under 8.5", 2.50)])]},
        "sr:match:73806178": {
            "eventId": "sr:match:73806178", "gameId": "gB",
            "estimateStartTime": future_ms(), "matchStatus": "Not start",
            "markets": [_market("18", "Over/Under", "total=2.5",
                                [("o1", "Over 2.5", 2.10),
                                 ("o2", "Under 2.5", 1.80)])]},
        "sr:match:76772772": {
            "eventId": "sr:match:76772772", "gameId": "gL",
            "estimateStartTime": future_ms(), "matchStatus": "Not start",
            "markets": []},
    }
    # Distinct 1X2 Home odds per morning slip, so each slip's booked
    # total (and hence its achieved display name) is distinct — the
    # D-21 one-name-one-code check would otherwise see three slips
    # renamed to the same achieved name.
    for k, odds in enumerate((1.80, 1.90, 2.00, 2.10, 2.20, 2.30, 2.40,
                              2.50, 2.60), start=2):
        eid = f"sr:match:{k}"
        evs[eid] = {
            "eventId": eid, "gameId": f"g{k}",
            "estimateStartTime": future_ms(), "matchStatus": "Not start",
            "markets": [_market("1", "1X2", "",
                                [("o1", "Home", odds),
                                 ("o2", "Draw", 3.40),
                                 ("o3", "Away", 3.60)]),
                        _market("18", "Over/Under", "total=1.5",
                                [("o1", "Over 1.5", odds),
                                 ("o2", "Under 1.5", 2.50)]),
                        _market("60", "Home To Win Either Half", "",
                                [("o1", "Yes", odds),
                                 ("o2", "No", 2.50)]),
                        _market("166", "Corners Over/Under",
                                "total=8.5",
                                [("o1", "Over 8.5", odds),
                                 ("o2", "Under 8.5", 2.50)])]}
    # Test-change-reason: the rollover guard (20 Dec 2026) mints
    # no three_odds code below the [3.00, 4.00) band, and the old
    # two-leg fixture priced 1.50 x 1.80 = 2.70, so the re-book
    # correctly minted 8 codes, not 9. A third clean Over 1.5 leg
    # at 1.20 puts the slip in band (3.24) and the merge claim is
    # judged on a bookable slip again.
    evs["sr:match:11"] = {
        "eventId": "sr:match:11", "gameId": "g11",
        "estimateStartTime": future_ms(), "matchStatus": "Not start",
        "markets": [_market("18", "Over/Under", "total=1.5",
                            [("o1", "Over 1.5", 1.20),
                             ("o2", "Under 1.5", 4.50)]),
                    _market("1", "1X2", "",
                            [("o1", "Home", 1.20),
                             ("o2", "Draw", 5.50),
                             ("o3", "Away", 9.00)])]}
    return evs


EVENTS = _stub_events()
# Home/away names for the listing (Dice fallback needs them).
TEAMS = {
    "sr:match:1": ("Home FC", "Away FC"),
    "sr:match:73806178": ("Bugesera FC", "Mukura VS"),
    "sr:match:76772772": ("AC Leon", "Milan Futuro"),
}
for _k in range(2, 12):
    TEAMS[f"sr:match:{_k}"] = (f"SideA{_k} FC", f"SideB{_k} FC")


# Slice B themed definition: a themed slip's legs are that theme's
# markets and carry market_family, as real slips.json legs do; a
# leg with no recorded family cannot prove it belongs.
_THEME = {
    "three_odds": ("Over/Under", "18", "total=1.5", "Over 1.5",
                   "totals"),
    "match_result_10": ("1X2", "1", "", "Home", "1x2"),
    "halves_10": ("Home To Win Either Half", "60", "", "Yes",
                  "halves"),
    "corners_10": ("Corners Over/Under", "166", "total=8.5",
                   "Over 8.5", "corners"),
}


def _leg_for(eid, cat=None):
    home, away = TEAMS[eid]
    if eid == "sr:match:1":
        odds = 1.50
        market, mid, spec, outcome, family = _THEME.get(
            cat, ("Over/Under", "18", "total=1.5", "Over 1.5",
                  "totals"))
    else:
        ev = EVENTS[eid]
        odds = ev["markets"][0]["outcomes"][0]["odds"]
        market, mid, spec, outcome, family = _THEME.get(
            cat, ("1X2", "1", "", "Home", "1x2"))
    # Gate-clean probability truth (Q4/Q17, PR855 pattern):
    # confidence, edge and EV agree, with a SUPPORTED exact-leg
    # audit and odds age.
    conf = round(100.0 / odds + 10.0, 2)
    return {"eventId": eid, "home": home, "away": away,
            "market": market, "market_family": family,
            "market_id": mid, "specifier": spec,
            "outcome": outcome, "odds": odds, "confidence": conf,
            "c_hat": conf, "confidence_calibrated": conf,
            "implied_prob": round(conf - 8.0, 2),
            "value_edge": 10.0, "odds_age_hours": 1.0,
            "story_pick": {"market": market, "outcome": outcome},
            "story_disagrees": False, "thin_data": False,
            "ev_value": round(conf * odds - 100.0, 1),
            "goal_verifier": {"action": "KEEP",
                "evidence_audit": {"verdict": "SUPPORTED",
                    "audited_market": market,
                    "audited_specifier": spec,
                    "audited_outcome": outcome,
                    "audited_odds": odds}},
            "lb_chance": round(1.05 / odds, 6), "lb_ev": 0.05}


def _slips_9dec():
    """The 9 Dec board shape: 9 morning slips + Overnight. Every
    morning slip binds two legs; the Lottery ticket also carries the
    two real dropped legs."""
    slips = []
    for i, (disp, cat) in enumerate(SLIPS_9DEC):
        legs = [_leg_for("sr:match:1", cat),
                _leg_for(f"sr:match:{i + 2}", cat)]
        if cat == "three_odds":
            # In-band third leg (see _stub_events): 3.24 total.
            legs.append(_leg_for("sr:match:11", cat))
        if disp == "Lottery ticket":
            legs = legs + [dict(BUGESEERA), dict(AC_LEON)]
        slips.append({"name": disp, "category": cat, "legs": legs})
    slips.append({"name": "Overnight", "category": "overnight",
                  "legs": [_leg_for("sr:match:1"),
                           _leg_for("sr:match:2")]})
    return slips


class D77Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        # main() takes the date from the run-dir basename: 9 Dec,
        # the date of the incident.
        self.run_dir = os.path.join(self.dir, "2026-12-09")
        os.makedirs(self.run_dir)
        # Booking refuses without a passed release gate record
        # (19 Dec 2026 wiring, Q4/Q17 fail closed). These merge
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
        provenance = suite_gate.suite_provenance(FILES)
        with open(os.path.join(self.run_dir,
                               "suite_result.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({
                "status": "PASS", "exit_code": 0,
                "run_date": "2026-12-09",
                "suite_dir": FILES,
                **provenance,
                "suite_log_sha256": hashlib.sha256(
                    b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest(),
                "log": "main_suite.log",
                "result_line": "OK (skipped=35)",
                "recorded_at_utc":
                    datetime.now(timezone.utc).isoformat()}, fh)
        self._saved = (BSA.get_json, BSA.post_json, BSA.time.sleep,
                       BSA.executing_head)
        BSA.time.sleep = lambda s: None
        # Composition wiring (25 Dec 2026): the booker binds the
        # release record to the executing head, read from
        # release_sha.json beside suite_gate.py in a synced live
        # folder. A repo checkout has no such record, so the
        # fixture binds the helper to the suite record head, as
        # the sibling booking tests do. The real composition
        # still judges every governing record; a wrong head
        # refusal is pinned in
        # test_release_gate_composition_20261225.py. The fallback
        # mirrors gate_composition_fixture, which stamps the
        # same placeholder when provenance names no head.
        head = provenance.get("repo_head")
        if not (isinstance(head, str) and len(head) == 40
                and all(c in "0123456789abcdef" for c in head)):
            head = "d" * 40
        BSA.executing_head = lambda *a, **k: (
            head,
            "executing head %s from release record "
            "release_sha.json; manifest digest matches"
            % head[:12])
        self._orig_argv = sys.argv
        self.post_calls = {"n": 0}
        self.posted = {}  # shareCode -> selections (share-read stub)

    def tearDown(self):
        (BSA.get_json, BSA.post_json, BSA.time.sleep,
         BSA.executing_head) = self._saved
        sys.argv = self._orig_argv

    def _save_slip_builder_state(self):
        # BMS.main() forces slip_builder._HONESTY_AVAILABLE False +
        # swaps RANKERS["edge_winsorized"] (book_main_slips.py
        # pinned-context guard). That mutates the shared module;
        # restore it on cleanup so later test modules in the same
        # process still see the real honesty state.
        honesty = slip_builder._HONESTY_AVAILABLE
        ranker = slip_builder.RANKERS.get("edge_winsorized")

        def _restore():
            slip_builder._HONESTY_AVAILABLE = honesty
            if ranker is None:
                slip_builder.RANKERS.pop("edge_winsorized", None)
            else:
                slip_builder.RANKERS["edge_winsorized"] = ranker

        self.addCleanup(_restore)

    def _stub_network(self):
        def get_json(url, retries=3):
            if "pcUpcomingEvents" in url:
                return {"bizCode": 10000,
                        "data": {"totalNum": len(EVENTS),
                                 "tournaments": [{"name": "Test League",
                                                  "events": [
                                                      {"eventId": eid,
                                                       "homeTeamName": TEAMS[eid][0],
                                                       "awayTeamName": TEAMS[eid][1],
                                                       "estimateStartTime": future_ms()}
                                                      for eid in EVENTS]}]}}
            if "factsCenter/event" in url:
                for eid, ev in EVENTS.items():
                    # Exact eventId parameter match: a prefix check
                    # would answer sr:match:10 with sr:match:1's
                    # payload ("sr%3Amatch%3A1" is a prefix of
                    # "sr%3Amatch%3A10").
                    if ("eventId=" + eid.replace(":", "%3A") + "&") in url:
                        return {"bizCode": 10000, "data": ev}
                return {"bizCode": 10000, "data": {}}
            if "/orders/share/" in url:
                code = url.rstrip("/").rsplit("/", 1)[-1]
                sels = self.posted.get(code, [])
                outs = [dict(EVENTS[s["eventId"]]) for s in sels
                        if s["eventId"] in EVENTS]
                return {"bizCode": 10000,
                        "data": {"ticket": {"selections": sels},
                                 "outcomes": outs}}
            raise AssertionError(f"unexpected GET {url}")

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            code = "TEST%02d" % self.post_calls["n"]
            sels = payload["selections"]
            self.posted[code] = [dict(s) for s in sels]
            return (200, {"bizCode": 10000,
                          "data": {"shareCode": code,
                                   "shareURL": f"https://x/{code}",
                                   "ticket": {"selections": [
                                       {"id": i}
                                       for i in range(len(sels))]}}})

        BSA.get_json = get_json
        BSA.post_json = post_json

    def _write(self, name, doc):
        with open(os.path.join(self.run_dir, name), "w") as f:
            json.dump(doc, f)

    def _write_slips(self):
        self._write("slips.json", {"slips": _slips_9dec()})

    def _write_early(self):
        # The early pass's Overnight record (real 9 Dec code KAPKNG).
        self._write("early_codes.json", {"slips": [
            {"category": "Overnight", "code": "KAPKNG",
             "loadUrl": "https://www.sportybet.com/ng/?shareCode=KAPKNG",
             "legs": 2, "combined_odds": 4.73}]})
        self._write("early_booking.json", {"slips": {"Overnight": {
            "booked_legs": [
                {"eventId": "sr:match:1", "match": "Home FC v Away FC",
                 "bound_market": "Over/Under", "bound_market_id": "18",
                 "bound_specifier": "total=1.5",
                 "bound_outcome": "Over 1.5", "bound_outcome_id": "o1",
                 "bound_odds": 1.50, "analysed_odds": 1.50,
                 "reprice": None},
                {"eventId": "sr:match:2",
                 "match": "SideA2 FC v SideB2 FC",
                 "bound_market": "1X2", "bound_market_id": "1",
                 "bound_specifier": "", "bound_outcome": "Home",
                 "bound_outcome_id": "o1", "bound_odds": 1.80,
                 "analysed_odds": 1.80, "reprice": None}],
            "unmatched": []}}})

    def _book(self):
        # Test-change-reason: full gate composition fixture, as in
        # test_book_slips_api. The real gate judges the records.
        write_passing_gate_composition(self.run_dir)
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir,
                    "--book"]
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = BSA.main()
        self.assertEqual(rc, 0, buf.getvalue())
        with open(os.path.join(self.run_dir,
                               "booking_2026-12-09.json")) as f:
            return json.load(f), buf.getvalue()

    def _audit(self, booking):
        name = booking.get("bind_audit")
        self.assertTrue(name, "booking file must record the bind audit")
        path = os.path.join(self.run_dir, name)
        self.assertTrue(os.path.exists(path),
                        f"bind audit file missing: {name}")
        with open(path) as f:
            return json.load(f)

    # --- item 4: canonical keys (unit level) -------------------------
    def test_canonical_key_maps_both_forms(self):
        for disp, internal in SLIPS_9DEC + [("Overnight", "overnight")]:
            self.assertEqual(
                BSA._canonical_slip_key(disp, INTERNAL_BY_NAME), internal)
            self.assertEqual(
                BSA._canonical_slip_key(internal, INTERNAL_BY_NAME),
                internal)
            # The legacy booker's twin agrees.
            self.assertEqual(
                BMS._canonical_slip_key(disp, INTERNAL_BY_NAME), internal)
            self.assertEqual(
                BMS._canonical_slip_key(internal, INTERNAL_BY_NAME),
                internal)

    def test_lookup_by_canonical_finds_either_form(self):
        slips = {"three_odds": {"code": "XP2GM9"}}
        key, entry = BSA._lookup_by_canonical(
            slips, "3 odds", INTERNAL_BY_NAME)
        self.assertEqual(key, "three_odds")
        self.assertEqual(entry["code"], "XP2GM9")
        key, entry = BSA._lookup_by_canonical(
            {"3 odds": {"code": "XP2GM9"}}, "three_odds",
            INTERNAL_BY_NAME)
        self.assertEqual(key, "3 odds")
        self.assertEqual(
            BSA._lookup_by_canonical({}, "3 odds", INTERNAL_BY_NAME),
            (None, None))

    def test_drop_superseded_aliases_on_20_entry_shape(self):
        # The real 9 Dec pre-cleanup booking file: 20 keys.
        existing = {k: {"code": "X"} for k in
                    [d for d, _ in SLIPS_9DEC] + ["Overnight"]
                    + [i for _, i in SLIPS_9DEC] + ["overnight"]}
        self.assertEqual(len(existing), 20)
        kept = BSA._drop_superseded_aliases(
            existing, [d for d, _ in SLIPS_9DEC] + ["Overnight"],
            INTERNAL_BY_NAME)
        self.assertEqual(sorted(kept),
                         sorted([d for d, _ in SLIPS_9DEC] + ["Overnight"]))

    def test_drop_superseded_aliases_on_achieved_rename(self):
        # 16 Dec 2026: a re-book under the achieved-odds name
        # ("1.83 odds", category three_odds) left the stale
        # canonical placeholder ("3 odds", requested 0) beside it,
        # because alias identity keyed on the name alone and an
        # achieved name resolves to no internal name. Category is
        # the identity when the entry carries it.
        existing = {
            "3 odds": {"code": None, "requested": 0, "booked": 0,
                       "category": "three_odds", "unmatched": []},
            "100 odds": {"code": "ABC123", "requested": 5,
                         "category": "hundred_odds"}}
        new = {"1.83 odds": {"code": None, "requested": 3,
                             "category": "three_odds"}}
        for mod in (BSA, BMS):
            kept = mod._drop_superseded_aliases(
                existing, new, INTERNAL_BY_NAME)
            self.assertEqual(sorted(kept), ["100 odds"], mod.__name__)

    # --- item 3 + 6: re-book merge + bind audit (end to end) ---------
    def test_rebook_replaces_20_entry_merge_and_audits_drops(self):
        self._stub_network()
        self._write_slips()
        self._write_early()
        # Seed the real 20-entry shape (real codes from the bak).
        seed = {}
        codes = {row[0]: row[1] for row in JOURNAL_9DEC}
        for disp, cat in SLIPS_9DEC:
            seed[disp] = {"code": codes[disp], "requested": 5,
                          "booked": 5, "totalOdds": 2.38,
                          "booked_legs": [], "unmatched": [],
                          "error": None}
            seed[cat] = {"code": codes[cat], "requested": 5,
                         "booked": 5, "totalOdds": 2.38,
                         "booked_legs": [], "unmatched": [],
                         "error": None}
        seed["Overnight"] = {"code": "KAPKNG", "requested": 2,
                             "booked": 2, "totalOdds": 4.73,
                             "booked_legs": [],
                             "unmatched": [],
                             "error": "already booked by early pass"}
        seed["overnight"] = {"code": "KAPKNG", "requested": 0,
                             "booked": 0, "totalOdds": None,
                             "booked_legs": [], "unmatched": [],
                             "error": "skipped: pool empty"}
        self.assertEqual(len(seed), 20)
        self._write("booking_2026-12-09.json",
                    {"date": "2026-12-09",
                     "booked_at_utc": "2026-12-09T07:51:04.745987+00:00",
                     "booker": "book_slips_api.py", "slips": seed})
        booking, out = self._book()
        # (3) exactly one entry per slip: no snake_case survivor.
        self.assertEqual(
            sorted(booking["slips"]),
            sorted([d for d, _ in SLIPS_9DEC] + ["Overnight"]))
        # The re-book minted NEW codes (replaced, not kept).
        self.assertEqual(self.post_calls["n"], 9)
        for disp, _ in SLIPS_9DEC:
            self.assertTrue(
                booking["slips"][disp]["code"].startswith("TEST"),
                f"{disp} kept the stale code")
        # The journal the re-book wrote holds one entry per slip,
        # keyed by the display name — no alias was left behind.
        with open(os.path.join(
                self.run_dir, "booking_2026-12-09_journal.json")) as f:
            journal = json.load(f)
        self.assertEqual(sorted(journal["slips"]),
                         sorted([d for d, _ in SLIPS_9DEC]))
        # Overnight: the early-pass record stands verbatim.
        self.assertEqual(booking["slips"]["Overnight"]["code"], "KAPKNG")
        self.assertEqual(booking["slips"]["Overnight"]["totalOdds"], 4.73)
        # The Lottery ticket books 2/4; the two real legs dropped.
        ticket = booking["slips"]["Lottery ticket"]
        self.assertEqual(ticket["booked"], 2)
        self.assertEqual(ticket["requested"], 4)
        dropped = {(d["eventId"], d["reason"])
                   for d in ticket["unmatched"]}
        self.assertIn(("sr:match:73806178", "BOOK_AS_NOT_OFFERED"), dropped)
        self.assertIn(("sr:match:76772772", "BOOK_AS_NOT_OFFERED"), dropped)
        # (6) the bind audit names both legs, their reason, and the
        # live-response state that decided each.
        audit = self._audit(booking)
        self.assertEqual(audit["booker"], "book_slips_api.py")
        self.assertEqual(audit["mode"], "book")
        # 17 unique bind tuples: the themed slips now carry their
        # own markets (slice B definition), so sr:match:1 binds in
        # four shapes instead of one, plus the in-band third
        # three_odds leg on sr:match:11.
        self.assertEqual(audit["legs"], 17)
        self.assertEqual(audit["bound"], 15)
        self.assertEqual(audit["dropped"], 2)
        by_eid = {r["eventId"]: r for r in audit["records"]}
        bug = by_eid["sr:match:73806178"]
        self.assertEqual(bug["decision"], "not_offered")
        self.assertEqual(bug["reason"], "BOOK_AS_NOT_OFFERED")
        self.assertEqual(bug["slips"], ["Lottery ticket"])
        self.assertTrue(bug["event_found"])
        # Re-line, not absence: market 18 is offered at total=2.5 only.
        offered = {(m["id"], m["specifier"])
                   for m in bug["offered_markets"]}
        self.assertIn(("18", "total=2.5"), offered)
        self.assertNotIn(("18", "total=1.5"), offered)
        leon = by_eid["sr:match:76772772"]
        self.assertEqual(leon["decision"], "not_offered")
        self.assertEqual(leon["reason"], "BOOK_AS_NOT_OFFERED")
        self.assertTrue(leon["event_found"])
        # Withdrawal: the event is there but offers no markets at all.
        self.assertEqual(leon["offered_markets"], [])
        bound = next(r for r in audit["records"]
                     if r["eventId"] == "sr:match:1"
                     and r["bound_market_id"] == "18")
        self.assertEqual(bound["decision"], "bound")
        self.assertEqual(bound["bound_market_id"], "18")
        self.assertEqual(bound["live_odds"], 1.50)

    # --- item 4: journal guard, key-insensitive (end to end) --------
    def test_guard_skips_snake_case_only_journal(self):
        # The journal as the 07:26 legacy run left it: the 02:03
        # "3 odds" entry plus the 9 snake_case entries — NO
        # display-name twins. The old exact-key guard would re-book
        # 8 slips here; the canonical guard must skip all 9.
        self._stub_network()
        self._write_slips()
        self._write_early()
        rows = [r for r in JOURNAL_9DEC
                if r[0] == "3 odds" or r[0] in STALE_9]
        self.assertEqual(len(rows), 10)
        self._write("booking_2026-12-09_journal.json", _journal_dict(rows))
        before = open(os.path.join(
            self.run_dir, "booking_2026-12-09_journal.json")).read()
        booking, out = self._book()
        self.assertEqual(self.post_calls["n"], 0,
                         "guard must skip every journaled slip — no E3 POST")
        codes = {row[0]: row[1] for row in JOURNAL_9DEC}
        for disp, _ in SLIPS_9DEC:
            self.assertEqual(booking["slips"][disp]["code"], codes[disp])
        self.assertEqual(booking["slips"]["Overnight"]["code"], "KAPKNG")
        # The journal is untouched by a pure skip (no re-book, no
        # new entries, no alias rewrite in the skip path).
        after = open(os.path.join(
            self.run_dir, "booking_2026-12-09_journal.json")).read()
        self.assertEqual(after, before)

    def test_guard_skips_full_18_entry_journal(self):
        self._stub_network()
        self._write_slips()
        self._write_early()
        self._write("booking_2026-12-09_journal.json",
                    _journal_dict(JOURNAL_9DEC))
        booking, out = self._book()
        self.assertEqual(self.post_calls["n"], 0)
        self.assertEqual(booking["slips"]["3 odds"]["code"], "XP2GM9")
        self.assertEqual(booking["slips"]["100 odds"]["code"], "YLGKFE")

    # --- item 2: legacy booker gate ----------------------------------
    def test_legacy_booker_refuses_without_fallback(self):
        tmp = os.path.join(self.dir, "2026-12-09-empty")
        os.makedirs(tmp)
        sys.argv = ["book_main_slips.py", "--book", "--run-dir", tmp]
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = BMS.main()
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED", buf.getvalue())
        self.assertIn("book_slips_api.py", buf.getvalue())

    def test_legacy_booker_runs_with_fallback(self):
        tmp = os.path.join(self.dir, "2026-12-09-empty")
        os.makedirs(tmp)
        # Suite stop rule (23 Dec 2026): --book also needs a fresh
        # green suite record, so the folder carries one, as a real
        # run folder does after the recorded repo suite.
        with open(os.path.join(tmp, "main_suite.log"), "w") as _lf:
            _lf.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
        with open(os.path.join(tmp, "suite_result.json"), "w") as f:
            json.dump({
                "status": "PASS", "exit_code": 0,
                "run_date": "2026-12-09",
                "suite_dir": FILES,
                **suite_gate.suite_provenance(FILES),
                "suite_log_sha256": hashlib.sha256(
                    b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest(),
                "log": "main_suite.log",
                "result_line": "OK (skipped=35)",
                "recorded_at_utc":
                    datetime.now(timezone.utc).isoformat()}, f)
        sys.argv = ["book_main_slips.py", "--book", "--fallback",
                    "--run-dir", tmp]
        buf = io.StringIO()
        # Test-change-reason: the fallback flag still passes the
        # D-77 legacy gate, which the warning proves, and the
        # suite record still passes the suite stop rule. Since
        # 25 Dec 2026 the empty folder then refuses at the gate
        # composition, because no governing record exists for a
        # board that does not exist. That refusal is the correct
        # fail closed outcome, named exactly here, and it is not
        # the D-77 refusal.
        # D-77/C1: BMS.main() forces slip_builder._HONESTY_AVAILABLE
        # False + swaps the edge_winsorized ranker (book_main_slips.py
        # pinned-context guard). That mutates the shared slip_builder
        # module; restore it so later test modules in the same process
        # (e.g. test_slip_builder_honesty) still see the real state.
        self._save_slip_builder_state()
        with redirect_stdout(buf):
            rc = BMS.main()
        self.assertEqual(rc, 2)
        self.assertIn("WARNING: --fallback", buf.getvalue())
        self.assertIn("FATAL: release gate composition:",
                      buf.getvalue())
        self.assertIn("checklist_prebooking.json is missing",
                      buf.getvalue())
        self.assertNotIn("is NOT the pipeline booker",
                         buf.getvalue())

    def test_legacy_booker_dry_run_needs_no_fallback(self):
        tmp = os.path.join(self.dir, "2026-12-09-empty")
        os.makedirs(tmp)
        sys.argv = ["book_main_slips.py", "--dry-run", "--run-dir", tmp]
        buf = io.StringIO()
        # Same shared-module restore as test_legacy_booker_runs_with_
        # fallback: BMS.main() mutates slip_builder globals.
        self._save_slip_builder_state()
        with redirect_stdout(buf):
            with self.assertRaises(FileNotFoundError):
                BMS.main()
        self.assertNotIn("REFUSED", buf.getvalue())

    # --- item 5: journal prune ---------------------------------------
    def test_prune_removes_exactly_the_nine_stale_aliases(self):
        path = os.path.join(self.dir, "journal.json")
        with open(path, "w") as f:
            json.dump(_journal_dict(JOURNAL_9DEC), f, indent=2)
        with open(path, "rb") as f:
            orig = f.read()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = PRUNE.main([path, "--config",
                             os.path.join(FILES, "slips_config.json")])
        self.assertEqual(rc, 0, buf.getvalue())
        with open(path) as f:
            pruned = json.load(f)
        self.assertEqual(len(pruned["slips"]), 9)
        self.assertEqual(sorted(pruned["slips"]),
                         sorted(["3 odds", "100 odds", "1000 odds",
                                 "Lottery ticket", "20,000 odds",
                                 "Defensible 10", "Match result 10",
                                 "Halves 10", "Corners 10"]))
        # The 02:03 "3 odds" entry and the 8 display-name re-book
        # entries survive with their real codes.
        self.assertEqual(pruned["slips"]["3 odds"]["code"], "XP2GM9")
        self.assertEqual(pruned["slips"]["Lottery ticket"]["code"],
                         "WRVFRF")
        # Backup exists, byte-identical to the original 18-entry file.
        backup = path + ".pre-d77-prune.bak"
        self.assertTrue(os.path.exists(backup))
        with open(backup, "rb") as f:
            self.assertEqual(f.read(), orig)
        with open(backup) as f:
            self.assertEqual(len(json.load(f)["slips"]), 18)

    def test_prune_leaves_code_mismatch_alone(self):
        rows = [list(r) for r in JOURNAL_9DEC]
        for r in rows:
            if r[0] == "three_odds":
                r[1] = "XXXXXX"  # same slip, different code: ambiguous
        path = os.path.join(self.dir, "journal.json")
        with open(path, "w") as f:
            json.dump(_journal_dict([tuple(r) for r in rows]), f)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = PRUNE.main([path, "--config",
                             os.path.join(FILES, "slips_config.json")])
        self.assertEqual(rc, 0, buf.getvalue())
        with open(path) as f:
            pruned = json.load(f)
        self.assertEqual(len(pruned["slips"]), 10)
        self.assertIn("three_odds", pruned["slips"])
        self.assertIn("ambiguous", buf.getvalue())

    def test_prune_dry_run_writes_nothing(self):
        path = os.path.join(self.dir, "journal.json")
        with open(path, "w") as f:
            json.dump(_journal_dict(JOURNAL_9DEC), f, indent=2)
        with open(path, "rb") as f:
            before = f.read()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = PRUNE.main([path, "--config",
                             os.path.join(FILES, "slips_config.json"),
                             "--dry-run"])
        self.assertEqual(rc, 0)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertFalse(os.path.exists(path + ".pre-d77-prune.bak"))

    # --- item 6: bind decision mapping (unit level) -------------------
    def test_bind_decision_mapping(self):
        self.assertEqual(BSA._bind_decision({"odds": 1.5}, None), "bound")
        self.assertEqual(BSA._bind_decision(None, "BOOK_AS_NOT_OFFERED"),
                         "not_offered")
        self.assertEqual(BSA._bind_decision(None, "suspended"), "suspended")
        self.assertEqual(
            BSA._bind_decision(None, "fetch_failed:bizCode_19411"),
            "fetch_failed")
        self.assertEqual(BSA._bind_decision(None, "kickoff_too_close"),
                         "kickoff_too_close")
        self.assertEqual(BSA._bind_decision(None, "no_event_id"),
                         "no_event_id")
        self.assertEqual(
            BSA._bind_decision(None, "repriced_below_fair_close"),
            "repriced_drop")

    # --- legacy merge: never_rebook protection -----------------------
    def test_legacy_merge_keeps_good_overnight_record(self):
        # Realistic input: the morning file (display keys, good
        # Overnight record) merged under the legacy booker's internal
        # keys. The thin pool-empty Overnight log entry must neither
        # displace the good record nor add a duplicate key.
        # (merge_booking_log reads the existing file from disk.)
        out_dir = os.path.join(self.dir, "out")
        os.makedirs(out_dir)
        existing = {"date": "2026-12-09", "slips": {}}
        for disp, cat in SLIPS_9DEC:
            existing["slips"][disp] = {"code": "OLD", "booked": 5}
        existing["slips"]["Overnight"] = {"code": "KAPKNG", "requested": 2,
                                          "booked": 2, "totalOdds": 4.73,
                                          "booked_legs": [],
                                          "unmatched": [],
                                          "error": "already booked"}
        with open(os.path.join(out_dir, "booking_2026-12-09.json"),
                  "w") as f:
            json.dump(existing, f)
        log = {"slips": {}}
        for disp, cat in SLIPS_9DEC:
            log["slips"][cat] = {"code": "NEW", "booked": 2}
        log["slips"]["overnight"] = {"code": None, "requested": 0,
                                     "booked": 0, "totalOdds": None,
                                     "booked_legs": [], "unmatched": [],
                                     "error": "skipped: pool empty"}
        merged, _path, _had = BMS.merge_booking_log(
            log, "2026-12-09", out_dir, self.dir, {"overnight"},
            internal_by_name=INTERNAL_BY_NAME)
        self.assertEqual(
            sorted(merged["slips"]),
            sorted([cat for _, cat in SLIPS_9DEC] + ["Overnight"]))
        self.assertEqual(merged["slips"]["Overnight"]["code"], "KAPKNG")
        self.assertEqual(merged["slips"]["Overnight"]["totalOdds"], 4.73)
        self.assertNotIn("overnight", merged["slips"])


if __name__ == "__main__":
    unittest.main()
