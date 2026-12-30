#!/usr/bin/env python3
"""Tests for the NE14-staged booking driver (book_main_slips.py).

Staging only: the E3 calls are mocked, all writes go to a scratch dir,
and the real run folder is never touched. Covers the regen wiring:
--journal / --out-dir / --regen-time, and the Overnight skip when its
pool is empty (early fixtures kicked off; delivered code KWTDBC stands).
"""
import contextlib
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

# Audit 18 Dec 2026: ci_skip sits beside this file; add the tests
# dir so the import also works as tests.test_booking_driver.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ci_skip import requires_fixture, requires_path  # noqa: E402

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
NE5 = os.path.expanduser(
    "~/workspace/scratch/neural-engine/ne5-goal-verifier/fullboard4")
sys.path.insert(0, STAGE)
# Canonical layout: book_main_slips.py lives at files/ root. The
# run-folder/ copies are stale third copies (excluded by .gitignore);
# the repo tests the canonical copy.

import book_main_slips as booker  # noqa: E402
import suite_gate  # noqa: E402
from gate_composition_fixture import (  # noqa: E402
    write_passing_gate_composition)

REGEN_TIME = "2026-12-02 08:47:00+01:00"

def _write_green_suite_record(folder, run_date):
    """Fresh green suite record (23 Dec 2026 suite stop rule).

    The main booker refuses --book without one, so the scratch run
    folders carry the record a real folder holds after the
    recorded repo suite. These tests cover booking wiring, not
    the gate; the gate itself is pinned in
    test_main_suite_stop_gate_20261223.py.
    """
    with open(os.path.join(folder, "main_suite.log"), "w") as _lf:
        _lf.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
    with open(os.path.join(folder, "suite_result.json"), "w") as f:
        json.dump({
            "status": "PASS", "exit_code": 0, "run_date": run_date,
            "suite_dir": STAGE,
            **suite_gate.suite_provenance(STAGE),
            "suite_log_sha256": hashlib.sha256(
                b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest(),
            "log": "main_suite.log", "result_line": "OK (skipped=35)",
            "recorded_at_utc":
                datetime.now(timezone.utc).isoformat()}, f)



def _matching_slips_md5(tmp, verdicts_doc, cfg, regen_time, events=None):
    """Write a slips.json the canonical booker's rebuild reproduces.

    The canonical (4 Dec, rescued) booker requires slips.json in the run
    dir, md5-pinned (SLIPS_JSON_MD5), and asserts the rebuild reproduces
    it leg-for-leg before any E3 call. These wiring tests cover the
    regen/journal/Overnight behaviour, not the pin, so build the slips
    doc from the same rebuild main() runs and return its md5 for the
    test to patch in.

    The build AND the rebuild run in the run folder's honesty-fallback
    context: slip_honesty.py is not beside slip_builder.py in a run
    folder, so _HONESTY_AVAILABLE is False there and the
    edge-winsorized ranker falls back to plain edge at call time
    (slip_builder.py:652). The flag is patched, never assigned: a raw
    module-level assignment used to leak into the rest of the suite and
    break test_slip_builder_honesty with KeyError 'acca_gap' (the
    fallback honesty dict carries no acca_gap). Callers must patch the
    flag around booker.main() the same way; see _honesty_fallback.
    """
    with _honesty_fallback():
        return _matching_slips_md5_inner(
            tmp, verdicts_doc, cfg, regen_time, events)


@contextlib.contextmanager
def _honesty_fallback():
    """Scope the run-folder honesty-fallback context to one block.

    Patches slip_builder._HONESTY_AVAILABLE to False (the run-folder
    state) and restores it on exit. The edge-winsorized ranker reads
    the flag at call time, so no RANKERS change is needed.
    """
    with mock.patch.object(
            booker.slip_builder, "_HONESTY_AVAILABLE", False):
        yield


def _matching_slips_md5_inner(tmp, verdicts_doc, cfg, regen_time,
                              events=None):
    verdicts = verdicts_doc["verdicts"]
    cats, top10, _bookable = booker.categories(
        verdicts, verdicts_doc, cfg, regen_time=regen_time, events=events)
    display = booker.slip_builder.display_map(cfg)
    # Test-change-reason: the real slips file carries full leg
    # records, and the gate composition fingerprint binds those
    # leg identities. Bare event identifiers cannot be
    # fingerprinted, so the fixture writes the rebuilt legs
    # themselves, exactly as the report build writes them. The
    # rebuild verification compares their event identifiers.
    slips = [{"name": display.get(name, name),
              "legs": [dict(x) for x in legs]}
             for name, legs in cats.items()]
    # categories() pops the Singles Basket into top10 (separate
    # 1-leg codes), but slips.json carries it as one combined
    # entry and the rebuild verification checks that entry
    # leg-for-leg. Write it, or a non-empty basket reads as a
    # drifted board and booking refuses.
    for name in booker.slip_builder.singles_categories(cfg):
        slips.append({"name": display.get(name, name),
                      "category": name,
                      "legs": [dict(x) for x in top10]})
    raw = json.dumps({"slips": slips}).encode("utf-8")
    with open(os.path.join(tmp, "slips.json"), "wb") as f:
        f.write(raw)
    return hashlib.md5(raw).hexdigest()


def fake_selection(x, _cache=None):
    return {
        "eventId": x["eventId"], "gameId": "1", "marketId": "5",
        "specifier": x.get("specifier") or "", "outcomeId": "1",
        "odds": float(x["odds"]), "_match": f"{x['home']} v {x['away']}",
        "_market": x["market"], "_outcome": x["outcome"],
        "_analysed_odds": x["odds"],
    }, None


_FAKE_CODE_SEQ = [0]


def fake_create_code(selections):
    # D-21: the real E3 mints a distinct code per slip — the mock
    # must too, or the one-code-one-product rule (correctly) refuses
    # the booking. One shared "FAKE01" for every slip is the 5 Dec
    # YZ36X0 shape (one code, two products).
    _FAKE_CODE_SEQ[0] += 1
    code = "FAKE%02d" % _FAKE_CODE_SEQ[0]
    return {"code": code, "loadUrl": "https://example.invalid/" + code,
            "ticket_legs": len(selections)}, {"bizCode": 10000}


@requires_path(
    "~/workspace/scratch/neural-engine/ne5-goal-verifier/fullboard4/swapped_verdicts_2026-12-02.json",
    "/home/hatch/workspace/daily-runs/2026-12-02")
class TestBookingDriverRegenWiring(unittest.TestCase):
    def setUp(self):
        self.parent = tempfile.mkdtemp(prefix="ne14-book-")
        self.addCleanup(shutil.rmtree, self.parent, ignore_errors=True)
        # Canonical booker derives the run date from the run folder
        # name, so the scratch run dir must be named for its date.
        self.tmp = os.path.join(self.parent, "2026-12-02")
        os.makedirs(self.tmp)
        _write_green_suite_record(self.tmp, "2026-12-02")
        # Scratch run dir: NE5 swapped verdicts (with goal_verifier
        # blocks) as verdicts.json + the real early_codes.json.
        data = json.load(open(os.path.join(
            NE5, "swapped_verdicts_2026-12-02.json")))
        verdicts = data if isinstance(data, list) else data["verdicts"]
        # Gate-clean the scratch copy (Q4/Q17, PR855 pattern):
        # the 2 Dec verdicts predate the exact-leg audit stamp,
        # odds age and agreeing edge and EV, so the fail-closed
        # release gate drops every leg and the wiring under test
        # (regen, journal, Overnight skip) never runs. Stamp the
        # audit identity on the recorded verdict, keep its
        # verdict label (NOT_SUPPORTED legs still drop), and
        # derive edge and EV from confidence and odds. No
        # story_pick is added: the Lottery still ships empty.
        for v in verdicts:
            conf, odds = v.get("confidence"), v.get("odds")
            if not isinstance(conf, (int, float)) or not odds:
                continue
            # Lower-bound fields from the real parity stamper:
            # the clean floor judges the computed lb_ev, and
            # legs below it still drop.
            if booker._parity_mod is not None:
                booker._parity_mod.ensure_lb_fields(v)
            v["value_edge"] = v["raw_edge"] = round(
                conf - 100.0 / odds, 2)
            # Test-change-reason: value edge is confidence minus
            # the de-vigged implied probability, and the release
            # gate quarantines a leg whose recorded edge disagrees
            # with that definition. The gate clean copy therefore
            # records the implied probability its derived edge
            # implies, so the wiring proof judges booking, not
            # incoherent arithmetic on a frozen board.
            v["implied_prob"] = round(100.0 / odds, 2)
            v["ev_value"] = round(conf * odds - 100.0, 1)
            v["odds_age_hours"] = 1.0
            audit = ((v.get("goal_verifier") or {})
                     .get("evidence_audit"))
            if isinstance(audit, dict):
                audit.update({
                    "audited_market": v.get("market"),
                    "audited_specifier": v.get("specifier") or "",
                    "audited_outcome": v.get("outcome"),
                    "audited_odds": odds})
        self.verdicts_doc = {"verdicts": verdicts}
        with open(os.path.join(self.tmp, "verdicts.json"), "w") as f:
            json.dump(self.verdicts_doc, f)
        shutil.copy(os.path.join(RUN, "early_codes.json"),
                    os.path.join(self.tmp, "early_codes.json"))
        self.journal = os.path.join(self.tmp, "regen_journal.json")
        self.out_dir = os.path.join(self.tmp, "regen_out")
        # Canonical (4 Dec) booker contract: slips.json in the run dir,
        # md5-pinned, rebuild must reproduce it. Build it from the same
        # rebuild main() runs; the pin is patched in per test (these
        # tests cover the regen wiring, not the pin).
        cfg = booker.slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        self.slips_md5 = _matching_slips_md5(
            self.tmp, self.verdicts_doc, cfg, REGEN_TIME)
        # Test-change-reason: booking authority is the full gate
        # composition on one generation since 25 Dec 2026. The
        # fixture writes every governing record passing on this
        # board, then the slips pin is recomputed over the
        # generation stamped slips file the booker will read.
        write_passing_gate_composition(self.tmp, booking_artefacts=False)
        with open(os.path.join(self.tmp, "slips.json"), "rb") as f:
            self.slips_md5 = hashlib.md5(f.read()).hexdigest()

    def tearDown(self):
        shutil.rmtree(self.parent, ignore_errors=True)

    def test_load_slips_refuses_wrong_md5(self):
        # Canonical booker contract: slips.json must match the pinned
        # md5 or booking is refused before any E3 call.
        with open(os.path.join(self.tmp, "slips.json"), "w") as f:
            json.dump({"slips": []}, f)
        with mock.patch.object(booker, "RUN", self.tmp):
            with self.assertRaises(SystemExit):
                booker.load_slips()

    def test_dry_run_matches_preview_counts(self):
        argv = ["book_main_slips.py", "--dry-run", "--run-dir", self.tmp,
                "--config", os.path.join(STAGE, "slips_config.json"),
                "--regen-time", REGEN_TIME,
                "--journal", self.journal,
                "--out-dir", self.out_dir]
        ranker_before = booker.slip_builder.RANKERS.get(
            "edge_winsorized")
        with mock.patch.object(sys, "argv", argv), \
             mock.patch.object(booker, "SLIPS_JSON_MD5", self.slips_md5), \
             _honesty_fallback():
            rc = booker.main()
        self.assertEqual(rc, 0)
        # The pinned run-folder context scopes to the booker run:
        # the shared ranker must not stay swapped for later slip
        # builds in this process (suite pollution, 20 Dec 2026).
        self.assertIs(
            booker.slip_builder.RANKERS.get("edge_winsorized"),
            ranker_before)
        # Dry-run writes no journal and no booking/codes files (the
        # out-dir itself is created; it stays empty).
        self.assertFalse(os.path.exists(self.journal))
        self.assertEqual(os.listdir(self.out_dir), [])

    def test_book_without_early_codes_file(self):
        # m4 (review, 2 Dec 2026): a missing early_codes.json used to
        # crash the booker with FileNotFoundError before booking
        # anything. It now means "no early codes": with the Overnight
        # pool empty (no never_rebook slip has legs) the run books
        # normally and the Overnight slip is skipped with its code
        # unknown — the existing FATAL still fires when a never_rebook
        # slip WITH legs needs its standing code.
        os.unlink(os.path.join(self.tmp, "early_codes.json"))
        argv = ["book_main_slips.py", "--book", "--fallback", "--run-dir", self.tmp,
                "--config", os.path.join(STAGE, "slips_config.json"),
                "--regen-time", REGEN_TIME,
                "--journal", self.journal,
                "--out-dir", self.out_dir]
        with mock.patch.object(booker, "bind_live",
                               side_effect=fake_selection), \
             mock.patch.object(booker, "create_code",
                               side_effect=fake_create_code), \
             mock.patch.object(booker, "SLIPS_JSON_MD5", self.slips_md5), \
             mock.patch.object(sys, "argv", argv), \
             _honesty_fallback():
            rc = booker.main()
        self.assertEqual(rc, 0)
        log = json.load(open(os.path.join(
            self.out_dir, "booking_2026-12-02.json")))
        overnight = log["slips"]["overnight"]
        self.assertEqual(overnight["requested"], 0)
        self.assertIn("pool empty", overnight["error"])

    def test_book_skips_empty_overnight_and_uses_regen_journal(self):
        argv = ["book_main_slips.py", "--book", "--fallback", "--run-dir", self.tmp,
                "--config", os.path.join(STAGE, "slips_config.json"),
                "--regen-time", REGEN_TIME,
                "--journal", self.journal,
                "--out-dir", self.out_dir]
        with mock.patch.object(booker, "bind_live",
                               side_effect=fake_selection), \
             mock.patch.object(booker, "create_code",
                               side_effect=fake_create_code), \
             mock.patch.object(booker, "SLIPS_JSON_MD5", self.slips_md5), \
             mock.patch.object(sys, "argv", argv), \
             _honesty_fallback():
            rc = booker.main()
        self.assertEqual(rc, 0)
        log = json.load(open(os.path.join(
            self.out_dir, "booking_2026-12-02.json")))
        # Test-change-reason: Peter retired six categories on
        # 23 Dec 2026, leaving 21 approved slips, then added
        # five Best 40 categories 28 Dec 2026 for 26 approved;
        # singles_basket books as separate 1-leg codes, so the
        # log holds the other 20 plus one entry per basket leg.
        # Test-change-reason: singles are exempt from combined
        # slip caps (23 Dec 2026). Peter discarded the clean
        # floor as a fence on 24 Dec 2026, so below-floor legs
        # ship labelled with a ranking penalty. The builder
        # take on this frozen board was ten quarantined legs,
        # which the slip contract drops whole. The contract
        # pass now refills the basket from its contract-clean
        # short-family pool, so lawful senior singles book as
        # separate codes, below-floor ones labelled. No
        # quarantined leg books, and nothing pads: eleven
        # contract-clean verdicts exist, but refill is
        # senior-only and early-pass legs never leak into main
        # slips, so nine lawful senior singles book. The
        # nonsenior and early legs route to their own slips.
        self.assertEqual(sorted(log["slips"]),
                         sorted(["three_odds", "three_odds_enhanced", "steady_2", "steady_5", "bold_10",
                                 "bold_20", "long_50", "long_100",
                                 "goal_rush", "corners_10", "halves_10",
                                 "value_picks", "banker_treble",
                                 "clean_sheet", "single_pick",
                                 "ev_plus_six",
                                 "lottery_ticket",
                                 "singles_basket_01", "singles_basket_02",
                                 "singles_basket_03", "singles_basket_04",
                                 "singles_basket_05", "singles_basket_06",
                                 "singles_basket_07", "singles_basket_08",
                                 "singles_basket_09",
                                 "xg_10", "nonsenior", "overnight",
                                 "oracle_best_40", "goat_best_40",
                                 "oracle_goat_best_40",
                                 "agreement_best_40",
                                 "arbiter_best_40"]))
        overnight = log["slips"]["overnight"]
        # Empty pool: skipped, delivered code stands, no new code minted.
        self.assertEqual(overnight["code"], "KWTDBC")
        self.assertEqual(overnight["requested"], 0)
        self.assertIn("pool empty", overnight["error"])
        # The regen journal holds the booked slips but NOT overnight.
        # F-251: journal keys are display names (the spelling the API
        # booker uses), so the same slip is skipped by either booker.
        journal = json.load(open(self.journal))
        self.assertNotIn("Overnight", journal["slips"])
        # Peter, 23 Dec 2026: story proof labels a Lottery leg
        # instead of draining the pool, so the 2 Dec verdicts
        # fill the coverage ticket and it journals under its
        # display name like every booked slip.
        self.assertIn("Lottery ticket", journal["slips"])
        # Test-change-reason: the allocation fix merged after
        # this expectation was written (f49dab2c, 23 Dec 2026,
        # stop allocation inflating and bypassing slips) moved
        # this frozen thin board, and Peter discarded the
        # overlap fence on 24 Dec 2026. Bold 20 now holds the
        # same single leg as Steady 5, so exact duplicate
        # dedup empties Bold 20 and mints no second code for
        # the identical leg set. Steady 5 books that leg under
        # its achieved odds name, below half its target and
        # renamed, never suppressed and never padded. Banker
        # Treble ships honestly empty. A booked core slip
        # still journals under its display name, which is the
        # spelling proof, and an empty core slip still
        # journals nothing.
        self.assertTrue(any(
            name.startswith("Steady 5")
            for name in journal["slips"]), journal["slips"].keys())
        self.assertNotIn("Bold 20", journal["slips"])
        self.assertNotIn("Banker Treble", journal["slips"])
        # codes.json in the regen out-dir shows the standing Overnight
        # code; the real run folder's codes.json is untouched.
        codes = json.load(open(os.path.join(self.out_dir, "codes.json")))
        self.assertEqual(codes["codes"]["Overnight"], "KWTDBC")
        real_codes = json.load(open(os.path.join(RUN, "codes.json")))
        self.assertEqual(real_codes["codes"]["Overnight"], "KWTDBC")
        self.assertFalse(os.path.exists(os.path.join(
            self.tmp, "booking_2026-12-02_journal.json")))


class TestBookingDriverLegKeying(unittest.TestCase):
    """NE25: one fixture can carry TWO markets across slips — its
    selected pick and its evaluated totals Over 1.5 line — so the
    binder must key legs by (eventId, market triple), not eventId
    alone. Otherwise the first occurrence wins the dedup and every
    slip holding the fixture books that market."""

    def _verdict(self, i, pick_market, pick_outcome, pick_odds,
                 combined, line_odds=1.50, line_combined=90.0):
        # Gate-clean probability truth (Q4/Q17, PR855 pattern):
        # confidence, edge and EV agree for the pick and for
        # the totals line, each with its own SUPPORTED
        # exact-leg audit and odds age.
        conf = round(100.0 / pick_odds + 10.0, 2)
        return {
            "eventId": f"sr:match:900000{i:02d}",
            "home": f"Home {i}", "away": f"Away {i}",
            "league": "Synthetic League", "level": "Senior",
            "kickoff_wat": "2026-12-02 20:00:00+01:00",
            "verdict": "SELECTION", "market": pick_market,
            "market_id": "5", "specifier": "",
            "outcome": pick_outcome, "odds": pick_odds,
            "raw_prob": conf, "combined_score": combined,
            "confidence": conf, "c_hat": conf, "lb_ev": 0.05,
            "implied_prob": round(conf - 10.0, 2), "value_edge": 10.0,
            "odds_age_hours": 1.0,
            "story_pick": {"market": pick_market, "outcome": pick_outcome},
            "story_disagrees": False,
            "ev_value": round(conf * pick_odds - 100.0, 1),
            "thin_data": False, "early_pass_done": False,
            "pivoted": False,
            "score_breakdown": {"edge": 25, "confidence": 70, "data": 70,
                                "lowvar": 85, "news": 70, "total": combined},
            "evaluated_families": {
                "totals": {
                    # Tier 1 calibrated pool (C2/C5, 4 Dec 2026): the
                    # totals reason prices Over 2.5 (edge +5.0) and
                    # Over 1.5, so the fixture rates into three_odds
                    # when the events inventory offers FT Over 1.5
                    # (see _events()). The book test needs >= 3 legs,
                    # so _verdicts() carries three fixtures.
                    "reason": ("Priced: Over 1.5 @1.50 P 72.0% imp "
                               "66.7%; Over 2.5 @2.00 P 50.0% imp 45.0%."),
                    "best_line": {
                        "market": "Over/Under", "market_id": "18",
                        "specifier": "total=1.5", "outcome": "Over 1.5",
                        "odds": line_odds, "raw_prob": 70.0,
                        "implied_prob": 66.67,
                        "combined_score": line_combined, "confidence": 70,
                        "c_hat": 70.0, "lb_ev": 0.05,
                        "value_edge": round(70.0 - 100.0 / line_odds, 2),
                        "ev_value": round(70.0 * line_odds - 100.0, 1),
                        "odds_age_hours": 1.0,
                        "goal_verifier": {"action": "KEEP",
                            "evidence_audit": {
                                "verdict": "SUPPORTED",
                                "audited_market": "Over/Under",
                                "audited_specifier": "total=1.5",
                                "audited_outcome": "Over 1.5",
                                "audited_odds": line_odds}},
                        "score_breakdown": {"edge": 25, "confidence": 70,
                                            "data": 70, "lowvar": 85,
                                            "news": 70,
                                            "total": line_combined}},
                    "combined_score": line_combined, "selected": False}},
            "goal_verifier": {
                "action": "KEEP",
                "agreement": {
                    "agree": True,
                    "story_pick": {"market": "Over/Under",
                                   "outcome": "Over 1.5", "odds": line_odds,
                                   "specifier": "total=1.5"}},
                "evidence_audit": {"verdict": "SUPPORTED",
                                   "audited_market": pick_market,
                                   "audited_specifier": "",
                                   "audited_outcome": pick_outcome,
                                   "audited_odds": pick_odds},
                "reason": "no strong disagreement", "swap": None},
        }

    def _verdicts(self):
        # Fixture 1: pick 1X2 Home (defensible_10 via the pick) + a
        # Tier 1 Over 1.5 leg (three_odds via the calibrated pool).
        # Fixture 2: pick Over 1.5 (both slips via the same market —
        # no conflict, though the two legs key differently: the pick
        # carries specifier "" and the Tier 1 leg "total=1.5").
        # Fixture 3: pick 1X2 Home like fixture 1 — the third
        # Tier 1-rated fixture the C2/C5 book test needs (legs >= 3)
        # for three_odds to book at all.
        # Test-change-reason: coverage first overlap priority
        # (21 December 2026) lets the long and bold slips keep
        # their legs before small slips spend fixture
        # appearances, with the same fixture in at most three
        # clean slips. A three fixture board therefore starves
        # Banker Treble legitimately. The fixture carries forty
        # fixtures so every slip can fill under the cap and the
        # own market booking proof still runs at full strength.
        verdicts = [
            self._verdict(1, "1X2", "Home", 2.00, 90.0),
            self._verdict(2, "Over/Under", "Over 1.5", 1.30, 80.0,
                          line_combined=80.0),
            self._verdict(3, "1X2", "Home", 2.00, 70.0,
                          line_combined=70.0),
        ]
        for i in range(4, 41):
            combined = max(10.0, 95.0 - 2.0 * i)
            verdicts.append(self._verdict(
                i, "1X2", "Home", 2.00, combined,
                line_combined=combined))
        return verdicts

    def _events(self):
        # The events inventory for the Tier 1 pool: FT Over 1.5
        # offered at the line odds (strict market id 18) on all
        # three fixtures.
        return [{"eventId": v["eventId"], "home": v["home"],
                 "away": v["away"],
                 "odds": {"markets": [{"id": "18", "name": "Over/Under",
                                       "outcomes": {"Over 1.5": 1.50,
                                                    "Under 1.5": 3.50}}]}}
                for v in self._verdicts()]

    def test_bookable_holds_both_markets_for_one_fixture(self):
        cfg = booker.slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        _cats, _top10, bookable = booker.categories(
            self._verdicts(), None, cfg, regen_time=REGEN_TIME,
            events=self._events())
        keys = [booker._leg_key(x) for x in bookable]
        fixture1 = [x for x in bookable
                    if x["eventId"] == "sr:match:90000001"]
        self.assertTrue(fixture1)
        self.assertEqual(len(set(keys)), len(keys))
        self.assertTrue(
            {x["market"] for x in fixture1} <= {"1X2", "Over/Under"})

    @requires_fixture("runs_2026_12_02")
    def test_each_slip_books_its_own_market(self):
        parent = tempfile.mkdtemp(prefix="ne25-book-")
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        # Canonical booker derives the run date from the run folder
        # name, so the scratch run dir must be named for its date.
        tmp = os.path.join(parent, "2026-12-02")
        os.makedirs(tmp)
        _write_green_suite_record(tmp, "2026-12-02")
        try:
            with open(os.path.join(tmp, "verdicts.json"), "w") as f:
                json.dump({"verdicts": self._verdicts()}, f)
            # The booker loads the events inventory from the run dir
            # for the three_odds Tier 1 pool.
            with open(os.path.join(tmp, "events.json"), "w") as f:
                json.dump(self._events(), f)
            shutil.copy(os.path.join(RUN, "early_codes.json"),
                        os.path.join(tmp, "early_codes.json"))
            # Canonical (4 Dec) booker contract: slips.json in the run
            # dir, md5-pinned, rebuild must reproduce it. Build it from
            # the same rebuild main() runs (synthetic verdicts + the
            # Tier 1 events inventory); the pin is patched in below.
            cfg = booker.slip_builder.load_config(
                os.path.join(STAGE, "slips_config.json"))
            # Test-change-reason: this proof is about booking leg
            # keying, not overlap policy. Coverage first overlap
            # priority lets long and bold slips spend every
            # fixture appearance before Banker Treble and the
            # three odds slip, which starves both on a synthetic
            # board. The test config therefore puts those two
            # slips first in overlap priority, with the cap itself
            # unchanged, so both build and book their own legs.
            priority = cfg["global"]["overlap_cap"]["priority"]
            cfg["global"]["overlap_cap"]["priority"] = (
                ["three_odds", "banker_treble"]
                + [n for n in priority
                   if n not in ("three_odds", "banker_treble")])
            cfg_path = os.path.join(tmp, "slips_config.json")
            with open(cfg_path, "w") as f:
                json.dump(cfg, f)
            slips_md5 = _matching_slips_md5(
                tmp, {"verdicts": self._verdicts()}, cfg, REGEN_TIME,
                events=self._events())
            write_passing_gate_composition(tmp, booking_artefacts=False)
            with open(os.path.join(tmp, "slips.json"), "rb") as f:
                slips_md5 = hashlib.md5(f.read()).hexdigest()
            journal = os.path.join(tmp, "journal.json")
            out_dir = os.path.join(tmp, "out")
            argv = ["book_main_slips.py", "--book", "--fallback", "--run-dir", tmp,
                    "--config", cfg_path,
                    "--regen-time", REGEN_TIME,
                    "--journal", journal, "--out-dir", out_dir]
            with mock.patch.object(booker, "bind_live",
                                   side_effect=fake_selection), \
                 mock.patch.object(booker, "create_code",
                                   side_effect=fake_create_code), \
                 mock.patch.object(booker, "SLIPS_JSON_MD5", slips_md5), \
                 mock.patch.object(sys, "argv", argv), \
                 _honesty_fallback():
                rc = booker.main()
            self.assertEqual(rc, 0)
            log = json.load(open(os.path.join(
                out_dir, "booking_2026-12-02.json")))
            three = {b["eventId"]: b for b in
                     log["slips"]["three_odds"]["booked_legs"]}
            for booked in three.values():
                self.assertEqual(booked["bound_market"], "Over/Under")
            defen = {b["eventId"]: b for b in
                     log["slips"]["banker_treble"]["booked_legs"]}
            # Restored three_odds (18 Dec 2026) books the Tier 1
            # Over 1.5 legs. Banker Treble books each of its own
            # legs under that leg's own market and outcome, never
            # under the Tier 1 totals market for the same fixture.
            # Coverage first overlap priority decides which
            # fixtures reach Banker Treble, so the proof compares
            # every booked leg with the built slip leg.
            built_banker = booker.slip_builder.build_slips(
                self._verdicts(), {"verdicts": self._verdicts()}, cfg,
                regen_time=REGEN_TIME, events=self._events())
            banker_legs = {l["eventId"]: l for l in
                           built_banker["banker_treble"]["legs"]}
            self.assertEqual(sorted(defen), sorted(banker_legs))
            for eid, booked in defen.items():
                self.assertEqual(booked["bound_market"],
                                 banker_legs[eid]["market"])
                self.assertEqual(booked["bound_outcome"],
                                 banker_legs[eid]["outcome"])
            # F-251: every booked leg records the bound ids the
            # checklist's C9 triple check compares against the slip
            # leg (market id + specifier + outcome id), plus the
            # re-price record (None: this booker has no re-price
            # context). The fake binder binds everything to market
            # id 5 with outcome id 1; the Tier 1 legs carry
            # specifier "total=1.5", the 1X2 legs "".
            for b in log["slips"]["three_odds"]["booked_legs"]:
                self.assertEqual(b["bound_market_id"], "5")
                self.assertEqual(b["bound_specifier"], "total=1.5")
                self.assertEqual(b["bound_outcome_id"], "1")
                self.assertIsNone(b["reprice"])
            for booked in defen.values():
                self.assertEqual(booked["bound_specifier"], "")
                self.assertEqual(booked["bound_outcome_id"], "1")
            dup = log["slips"]["banker_treble"]
            self.assertEqual(len(dup.get("booked_legs") or []), 3)
            self.assertEqual(dup["requested"], 3)
            self.assertEqual(dup["booked"], 3)
            self.assertIsNone(dup.get("error"))
            built = booker.slip_builder.build_slips(
                self._verdicts(), {"verdicts": self._verdicts()}, cfg,
                regen_time=REGEN_TIME, events=self._events())
            self.assertEqual(len(built["banker_treble"]["legs"]), 3)
            # Test-change-reason: overlap is report only since
            # Peter discarded that fence on 24 Dec 2026, so
            # Banker Treble can empty as an exact duplicate in
            # an early pass and refill before the next dedup
            # pass. Refill clears the duplicate marker to None,
            # the representation test_f10_opp1_dedup pins for a
            # refilled slip. The proof is that Banker Treble is
            # not a duplicate and books its own three legs,
            # asserted above leg by leg.
            self.assertIsNone(
                built["banker_treble"].get("duplicate_of"))
            self.assertEqual(len(built["three_odds"]["legs"]), 3)
        finally:
            shutil.rmtree(parent, ignore_errors=True)


class TestMergeBookingLog(unittest.TestCase):
    """F-252: merge_booking_log replaces a re-booked slip by canonical
    identity. Proved on synthetic booking files, no network: the 9 Dec
    merged file held both the 03:06 display-name entry and the
    re-book's normalized-name entry for the same slip."""

    def _entry(self, code):
        return {"code": code, "requested": 2, "booked": 2,
                "totalOdds": 3.00, "booked_legs": [],
                "unmatched": [], "error": None}

    def test_rebook_replaces_stale_entry_in_either_spelling(self):
        parent = tempfile.mkdtemp(prefix="f252-merge-")
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        try:
            out_dir = os.path.join(parent, "out")
            os.makedirs(out_dir)
            with open(os.path.join(out_dir, "booking_2026-12-02.json"),
                      "w") as f:
                json.dump({"date": "2026-12-02", "slips": {
                    "3 odds": self._entry("OLD001"),
                    "three_odds": self._entry("OLD001"),
                    "100 odds": self._entry("OLD100")}}, f)
            log = {"slips": {"three_odds": self._entry("NEW001"),
                             "hundred_odds": self._entry("NEW100")}}
            merged, _path, had = booker.merge_booking_log(
                log, "2026-12-02", out_dir, parent, {"overnight"})
            self.assertTrue(had)
            self.assertEqual(sorted(merged["slips"]),
                             ["hundred_odds", "three_odds"])
            self.assertEqual(merged["slips"]["three_odds"]["code"],
                             "NEW001")
            self.assertEqual(merged["slips"]["hundred_odds"]["code"],
                             "NEW100")
        finally:
            shutil.rmtree(parent, ignore_errors=True)

    def test_never_rebook_existing_entry_stands_verbatim(self):
        parent = tempfile.mkdtemp(prefix="f252-merge-")
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        try:
            out_dir = os.path.join(parent, "out")
            os.makedirs(out_dir)
            with open(os.path.join(out_dir, "booking_2026-12-02.json"),
                      "w") as f:
                json.dump({"date": "2026-12-02", "slips": {
                    "Overnight": self._entry("KHEXJ6")}}, f)
            log = {"slips": {"overnight": self._entry("OTHER")}}
            merged, _path, _had = booker.merge_booking_log(
                log, "2026-12-02", out_dir, parent, {"overnight"})
            self.assertEqual(list(merged["slips"]), ["Overnight"])
            self.assertEqual(merged["slips"]["Overnight"]["code"],
                             "KHEXJ6")
        finally:
            shutil.rmtree(parent, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
