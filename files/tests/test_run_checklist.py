"""Regression tests for run_checklist.py (plan §16).

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "run_checklist", os.path.join(FILES, "run_checklist.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


def verdict(**kw):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "level": "Senior",
         "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "verdict": "SELECTION", "market": "Over/Under", "market_family": "totals",
         "market_id": "18", "specifier": "total=1.5", "outcome": "Over 1.5", "odds": 1.30,
         "raw_prob": 88, "raw_edge": 5.0, "confidence": 85, "implied_prob": 0.77,
         "combined_score": 70.0, "previews_found": 10, "thin_data": False,
         "preview_status": "searched",
         "score_breakdown": {"edge": 70, "confidence": 70, "data": 70, "lowvar": 70, "news": 70},
         # Real shape: dict per family with combined_score; the selected
         # family carries selected + best_line (coverage-API funnel).
         "evaluated_families": {k: {"combined_score": 0.0} for k in (
                                "1x2", "double_chance", "draw_no_bet",
                                "asian_handicap", "handicap_3way", "asian_totals",
                                "team_totals", "btts", "both_halves", "halves",
                                "result_and_totals", "goal_bounds", "to_qualify",
                                "corners", "cards_shots_fouls_offsides")} | {
                                "totals": {"combined_score": 70.0, "selected": True,
                                           "best_line": "Over 1.5"}},
         "pivoted": False,
         # F-348/F-349: board_gate stamps every selection.
         "gate_labels": [], "slip_eligible": True,
         "slip_ineligible_reason": None,
         # Slice C item 6: one snapshot repriced this selection.
         "odds_snapshot_id": "snap-test",
         "odds_check": {"checked": True, "book_odds": 1.30,
                        "checked_at": "2026-12-02T00:20:00Z",
                        "snapshot_id": "snap-test"}}
    v.update(kw)
    # R29 story gate: clean selection is story-directed by default.
    if "story_pick" not in kw:
        v["story_pick"] = {"market": v["market"], "outcome": v["outcome"]}
    if "story_disagrees" not in kw:
        v["story_disagrees"] = False

    # Slice A proof fields: a clean shipped leg carries one
    # probability truth. Derive them from the final confidence/odds
    # unless a test sets them explicitly, so each rule test exercises
    # its own rule, not the proof gate.
    _conf, _odds = v.get("confidence"), v.get("odds")
    if v.get("verdict") == "SELECTION" \
            and isinstance(_conf, (int, float)) \
            and isinstance(_odds, (int, float)) and _odds > 1:
        v.setdefault("c_hat", float(_conf))
        v.setdefault("confidence_calibrated", float(_conf))
        v.setdefault("ev_value", round(float(_conf) * _odds - 100, 4))
        _lb = min(0.99, max(float(_conf) / 100 - 0.05, 1 / _odds + 0.02))
        v.setdefault("lb_chance", round(_lb, 4))
        v.setdefault("lb_ev", round(_lb * _odds - 1, 4))
    return v


def event(**kw):
    e = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "marketCount_listing": 5,
         "odds": {"markets": [{"name": "1X2"}, {"name": "Over/Under"}]},
         "stats": {"stats_season_goals": True, "stats_season_fixtures": True, "h2h": []},
         "statscoverage": {"odds_present": True, "xg_present": True,
                           "weather_present": True, "elo_present": True}}
    e.update(kw)
    return e


def coverage(**kw):
    c = {"odds_present_share": 1.0, "stats_present_share": 1.0, "xg_share": 1.0,
         "weather_share": 1.0, "elo_share": 1.0, "leagues_total": 1,
         # Audit fix 8: non-empty payload share per family.
         "payload_coverage": {
             "avg_squad": {"unit": "team", "total": 2, "present": 2,
                           "nonempty": 1, "empty_shell": 1,
                           "present_share": 1.0, "nonempty_share": 0.5},
             "funfacts": {"unit": "fixture", "total": 1, "present": 1,
                          "nonempty": 1, "empty_shell": 0,
                          "present_share": 1.0, "nonempty_share": 1.0}}}
    c.update(kw)
    return c


class ChecklistCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.vs = [verdict()]
        self.ev = [event()]
        self.slips = {"top_10": {"legs": [dict(self.vs[0])]}}
        self.booking = None
        self.codes = None
        # Audit 18 Dec 2026: any FAIL blocks --final, so a clean
        # board fixture must carry the scored-share census and the
        # xG join report. Tests for those items opt out or
        # overwrite the xG report with their own shape.
        self.write_clean_artifacts = True

    def write(self):
        if self.vs is not None:
            with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
                json.dump(self.vs, f)
        with open(os.path.join(self.dir, "events.json"), "w") as f:
            json.dump(self.ev, f)
        with open(os.path.join(self.dir, "coverage.json"), "w") as f:
            json.dump(getattr(self, "coverage_override", None)
                      or coverage(), f)
        if self.slips is not None:
            with open(os.path.join(self.dir, "slips.json"), "w") as f:
                json.dump(self.slips, f)
        if self.booking is not None:
            with open(os.path.join(self.dir, "booking.json"), "w") as f:
                json.dump(self.booking, f)
        if self.codes is not None:
            with open(os.path.join(self.dir, "codes.json"), "w") as f:
                json.dump(self.codes, f)
        # Line 46 four conditions: the persisted preview search
        # file is the independent searched_ok source the checklist
        # cross-checks previews_found against.
        if isinstance(self.vs, list) and self.vs:
            with open(os.path.join(
                    self.dir, "preview_search_2026-12-02.json"),
                    "w") as f:
                json.dump({"previews": {}, "searched_ok": {
                    v.get("eventId"): v.get("previews_found")
                    for v in self.vs if isinstance(v, dict)}}, f)
        if getattr(self, "write_clean_artifacts", True):
            n = len(self.vs) if isinstance(self.vs, list) and self.vs else 1
            with open(os.path.join(self.dir, "scored_share.json"),
                      "w") as f:
                json.dump({"markets_scored": 95, "markets_offered": 100,
                           "markets_logged_only": 5,
                           "scored_share": 0.95, "floor": 0.95,
                           "fixtures_analysed": n, "residue": []}, f)
            # Test-change-reason: producer health gate (23 Dec
            # 2026) judges expected goals, weather and football
            # data on every board, so a clean fixture must carry
            # healthy producer records or every clean board test
            # fails enrichment for a fixture reason, not a rule.
            _ids = [v.get("eventId") for v in self.vs
                    if isinstance(v, dict)] if isinstance(
                        self.vs, list) else ["sr:match:100"]
            if isinstance(self.vs, list):
                _vs = []
                for v in self.vs:
                    v = dict(v)
                    v.setdefault("xg_kind", "real")
                    v.setdefault("xg_source", "football-data")
                    _vs.append(v)
                with open(os.path.join(self.dir, "verdicts.json"),
                          "w") as f:
                    json.dump(_vs, f)
            with open(os.path.join(self.dir, "fixtures.json"),
                      "w") as f:
                json.dump([{"eventId": i} for i in _ids], f)
            with open(os.path.join(self.dir,
                                   "football_data.json"), "w") as f:
                json.dump({"blocks": {i: {"covered": True}
                                      for i in _ids}}, f)
            _ev = []
            for e in self.ev:
                e = dict(e)
                e["external"] = {"weather": {"value": {"temp_c": 20}}}
                _ev.append(e)
            with open(os.path.join(self.dir, "events.json"),
                      "w") as f:
                json.dump(_ev, f)
            with open(os.path.join(self.dir,
                                   "xg_join_2026-12-02.json"), "w") as f:
                json.dump({"date": "2026-12-02", "status": "ok",
                           "freshness": {"failures": []},
                           "coverage": {
                               "verdicts": n, "verdicts_with_xg": n,
                               "selections": n,
                               "selections_with_xg": n,
                               "teams_with_rows": 2,
                               "teams_requested": 2}}, f)

    def check(self, extra=None):
        self.write()
        args = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                "--slips", "slips.json", "--report", "no_such_report.html"]
        if self.booking is not None:
            args += ["--booking", "booking.json"]
        if self.codes is not None:
            args += ["--codes", "codes.json"]
        if extra:
            args += extra
        old = sys.argv
        sys.argv = args
        try:
            code = rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        return code, {i["id"]: i for i in out["items"]}

    def booking_for(self, legs, code="ABC123", error=None, total=None,
                    ticket=None, requested=1, unmatched=None, date=None,
                    with_bound_ids=True):
        booked = [{"eventId": l["eventId"], "bound_market": l.get("market"),
                   "bound_outcome": l.get("outcome"),
                   "bound_odds": l.get("odds", 1.30), "analysed_odds": l.get("odds", 1.30),
                   "fallback": None} for l in legs]
        if with_bound_ids:
            for b, l in zip(booked, legs):
                b["bound_market_id"] = l.get("market_id")
                b["bound_specifier"] = l.get("specifier", "")
        if total is None:
            total = round(1.30 ** len(legs), 2)
        if ticket is None:
            ticket = len(legs)
        out = {"slips": {"top_10": {"code": code, "error": error, "requested": requested,
                                     "booked": len(legs), "ticket_legs": ticket,
                                     "totalOdds": total, "booked_legs": booked,
                                     "unmatched": unmatched or [], "fallbacks": [],
                                     # Slice 3: short ships carry a note.
                                     "shortfall": (f"shortfall: ships "
                                                   f"{len(legs)}/{requested} legs"
                                                   if len(legs) < requested
                                                   else None)}}}
        if date is not None:
            out["date"] = date
        return out

    def codes_for(self, code="ABC123"):
        return {"slips": [{"category": "top_10", "code": code, "legs": 1,
                           "requested": 1, "totalOdds": 1.30, "loadUrl": "", "error": None}]}


class TestLoad(unittest.TestCase):
    def test_corrupt_json_raises(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, "bad.json")
        with open(p, "w") as f:
            f.write('{"a": 1, "b": ')
        with self.assertRaises(ValueError):
            rc.load(p)

    def test_missing_file_returns_default(self):
        self.assertIsNone(rc.load("/tmp/does-not-exist-xyz.json"))
        self.assertEqual(rc.load("/tmp/does-not-exist-xyz.json", {}), {})


class TestCorruptInputs(ChecklistCase):
    def test_corrupt_verdicts_fails_analysis_items(self):
        self.write()
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            f.write('[{"eventId": "sr:match:1", "verdict": "SELE')
        old = sys.argv
        sys.argv = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                    "--slips", "slips.json", "--report", "no_such_report.html"]
        try:
            code = rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        items = {i["id"]: i for i in out["items"]}
        self.assertEqual(items["an-checklist"]["status"], "FAIL")
        self.assertEqual(items["an-dnb"]["status"], "FAIL")
        self.assertEqual(code, 1)


class TestValidatorGating(ChecklistCase):
    def test_validator_failure_evidence_names_rule_counts(self):
        # 31 Dec 2026: slip-validate evidence carried only the final
        # RESULT line, hiding which validator rules failed and how
        # often, so the withheld page could not name root causes.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        fake = os.path.join(d, "fake_validator.py")
        with open(fake, "w") as f:
            f.write("print('  FAIL R27 first')\n"
                    "print('  FAIL R27 second')\n"
                    "print('  FAIL R32 snapshot missing')\n"
                    "print('RESULT: FAIL \u2014 do not book')\n"
                    "import sys; sys.exit(1)\n")
        old = rc.VALIDATOR
        rc.VALIDATOR = fake
        try:
            code, items = self.check()
        finally:
            rc.VALIDATOR = old
        self.assertEqual(items["slip-validate"]["status"], "FAIL")
        self.assertIn("R27 x2", items["slip-validate"]["evidence"])
        self.assertIn("R32 x1", items["slip-validate"]["evidence"])

    def test_validator_never_ran_is_fail_not_pass(self):
        # A validator that exits 2 with no output must not produce PASSes.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        fake = os.path.join(d, "fake_validator.py")
        with open(fake, "w") as f:
            f.write("import sys; sys.exit(2)\n")
        old = rc.VALIDATOR
        rc.VALIDATOR = fake
        try:
            code, items = self.check()
        finally:
            rc.VALIDATOR = old
        self.assertEqual(items["an-dnb"]["status"], "FAIL")
        self.assertIn("did not complete", items["an-dnb"]["evidence"])
        self.assertEqual(items["slip-validate"]["status"], "FAIL")


class TestFinalMode(ChecklistCase):
    def test_final_fails_on_pending_blocking_item(self):
        # No booking file: book items are PENDING (blocking). Without
        # --final the run exits 0; with --final it exits 1.
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PENDING")
        self.assertEqual(code, 0)
        code, items = self.check(extra=["--final"])
        self.assertEqual(code, 1)


class TestBookVerify(ChecklistCase):
    def setUp(self):
        super().setUp()
        self.booking = self.booking_for([dict(self.vs[0])])
        self.codes = self.codes_for()

    def test_clean_booking_passes(self):
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PASS", items["book-verify"]["evidence"])
        self.assertEqual(items["book-live"]["status"], "PASS")

    def test_code_none_fails(self):
        self.booking = self.booking_for([dict(self.vs[0])], code=None)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")

    def test_error_set_fails(self):
        self.booking = self.booking_for([dict(self.vs[0])], error="E3 bizCode=12345")
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")

    def test_ticket_legs_mismatch_fails(self):
        self.booking = self.booking_for([dict(self.vs[0])], ticket=0)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("ticket legs", items["book-verify"]["evidence"])

    def test_unaccounted_shortfall_fails(self):
        # Test-change-reason: booking accounting now counts the
        # legs actually attempted, not the requested target, so a
        # short slip that presented one leg is accounted. The
        # unaccounted shape is two legs presented, one booked and
        # no unmatched leg recorded for the other.
        leg = dict(self.vs[0])
        self.slips = {"top_10": {"legs": [
            leg, dict(leg, eventId="sr:match:200", home="Other FC")]}}
        self.booking = self.booking_for([dict(self.vs[0])], requested=2)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("unaccounted shortfall", items["book-verify"]["evidence"])

    def test_accounted_shortfall_passes(self):
        # requested 2, booked 1, 1 unmatched leg recorded. Accounted,
        # so not a FAIL -- but wording is recomputed: WARN naming
        # requested != booked, never a PASS claiming equality
        # (14 Dec 2026 audit).
        leg = dict(self.vs[0])
        self.booking = self.booking_for([leg], requested=2,
                                        unmatched=[{"eventId": "sr:match:200",
                                                    "reason": "BOOK_AS_NOT_OFFERED"}])
        self.slips = {"top_10": {"legs": [leg, dict(leg, eventId="sr:match:200",
                                                     home="Other FC")]}}
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "WARN", items["book-verify"]["evidence"])
        self.assertIn("requested != booked", items["book-verify"]["evidence"])

    def _candidate_drop_booking(self, recorded="absent",
                                candidate_stage="backfill",
                                candidate_reason="BOOK_AS_NOT_OFFERED"):
        # F-362 shape, scaled from 14 Dec 2026 (100 odds: requested
        # 14 + backfilled 5 - booked 15 = 4 against 5 unmatched).
        # requested 2, one original dropped at bind, one backfill
        # candidate dropped before it could be added, one backfill
        # added and booked: 2 + 1 + 1 - 2 = 2 unmatched.
        leg = dict(self.vs[0])
        dropped = dict(leg, eventId="sr:match:200", home="Other FC")
        added = dict(leg, eventId="sr:match:300", home="Added FC")
        self.slips = {"top_10": {"legs": [leg, dropped]}}
        self.booking = self.booking_for(
            [leg, added], requested=2,
            unmatched=[{"eventId": "sr:match:200", "stage": "bind",
                        "reason": "BOOK_AS_NOT_OFFERED"},
                       {"eventId": "sr:match:400",
                        "stage": candidate_stage,
                        "reason": candidate_reason}])
        entry = self.booking["slips"]["top_10"]
        entry["backfill_added"] = [added]
        if recorded != "absent":
            entry["backfill_candidates_dropped"] = recorded
        return entry

    def test_backfill_candidate_drop_reconciles_legacy(self):
        # Pre-F-362 booking file: no recorded count, the candidate
        # drop reconciles from its recorded stage alone.
        self._candidate_drop_booking()
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PASS",
                         items["book-verify"]["evidence"])

    def test_backfill_candidate_drop_reconciles_recorded(self):
        self._candidate_drop_booking(recorded=1)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PASS",
                         items["book-verify"]["evidence"])

    def test_backfill_candidate_count_mismatch_fails(self):
        # A recorded count that disagrees with the candidate drops
        # in unmatched is a bookkeeping defect, not a pass.
        self._candidate_drop_booking(recorded=0)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("backfill_candidates_dropped",
                      items["book-verify"]["evidence"])

    def test_mint_dropped_candidate_reconciles_legacy(self):
        # A candidate that bound but failed the mint recheck was
        # never added either: stage=mint, event in neither the
        # slip legs nor backfill_added.
        self._candidate_drop_booking(candidate_stage="mint",
                                     candidate_reason="kickoff_too_close")
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PASS",
                         items["book-verify"]["evidence"])

    def test_mint_dropped_counted_leg_is_not_a_candidate_warns(self):
        # A mint drop of an original slip leg balances requested -
        # booked on its own; counting it as a candidate too would
        # double-count and fail a faithful booking.
        leg = dict(self.vs[0])
        dropped = dict(leg, eventId="sr:match:200", home="Other FC")
        self.slips = {"top_10": {"legs": [leg, dropped]}}
        self.booking = self.booking_for(
            [leg], requested=2,
            unmatched=[{"eventId": "sr:match:200", "stage": "mint",
                        "reason": "kickoff_too_close"}])
        code, items = self.check()
        # Accounted, not failed; requested (2) != booked (1) warns
        # under 14 Dec checklist truth.
        self.assertEqual(items["book-verify"]["status"], "WARN",
                         items["book-verify"]["evidence"])
        self.assertIn("requested != booked",
                      items["book-verify"]["evidence"])

    def test_faithful_drop_with_candidate_drop_warns(self):
        # Booked 0, the one requested leg dropped at bind and one
        # backfill candidate dropped: 1 + 0 + 1 - 0 = 2 unmatched,
        # still a faithful drop with no code — WARN, not PASS,
        # because requested != booked (14 Dec checklist truth).
        self.booking = self.booking_for(
            [], code=None, requested=1, total=None, ticket=0,
            error="no picks could be mapped",
            unmatched=[{"eventId": "sr:match:100", "stage": "bind",
                        "reason": "BOOK_AS_NOT_OFFERED"},
                       {"eventId": "sr:match:400", "stage": "backfill",
                        "reason": "BOOK_AS_NOT_OFFERED"}])
        self.booking["slips"]["top_10"]["totalOdds"] = None
        self.codes = {"slips": [{"category": "top_10", "code": None}]}
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "WARN",
                         items["book-verify"]["evidence"])
        self.assertIn("requested != booked",
                      items["book-verify"]["evidence"])

    def test_accounted_shortfall_passes_slip_merge(self):
        # The same accounted drop is legitimate on slip-merge too
        # (booked = slip legs minus unmatched), but booking rewrote
        # the slip, so WARN with per-slip accounting, not PASS.
        leg = dict(self.vs[0])
        self.booking = self.booking_for([leg], requested=2,
                                        unmatched=[{"eventId": "sr:match:200",
                                                    "reason": "BOOK_AS_NOT_OFFERED"}])
        self.slips = {"top_10": {"legs": [leg, dict(leg, eventId="sr:match:200",
                                                     home="Other FC")]}}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "WARN", items["slip-merge"]["evidence"])
        self.assertIn("1/2 booked", items["slip-merge"]["evidence"])

    def test_display_keyed_booking_passes_slip_merge(self):
        # 11 Dec 2026 second board: slips.json keys by normalized
        # category, booking file keys by DISPLAY name. slip-merge
        # must resolve normalized -> display, not report missing.
        leg = dict(self.vs[0])
        self.slips = {"hundred_odds": {"legs": [leg]}}
        self.booking = self.booking_for([leg])
        self.booking["slips"] = {"100 odds": self.booking["slips"]["top_10"]}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "PASS",
                         items["slip-merge"]["evidence"])

    def test_stale_placeholder_beside_renamed_entry_slip_merge(self):
        # 16 Dec 2026: booking file held BOTH the stale canonical
        # placeholder ("3 odds", requested 0, unmatched []) and the
        # renamed actual entry ("1.83 odds", category three_odds).
        # slip-merge resolved the placeholder first and reported
        # the slip legs vs unmatched [] as unaccounted, masking
        # the actual entry whose shortfall is fully recorded.
        leg = dict(self.vs[0])
        other = dict(leg, eventId="sr:match:200", home="Other FC")
        self.slips = {"three_odds": {"legs": [leg, other]}}
        actual = self.booking_for(
            [leg], requested=2,
            unmatched=[{"eventId": "sr:match:200", "stage": "bind",
                        "reason": "kickoff_too_close"}])
        entry = actual["slips"]["top_10"]
        entry["category"] = "three_odds"
        self.booking = {"slips": {
            "3 odds": {"code": None, "requested": 0, "booked": 0,
                       "totalOdds": None, "booked_legs": [],
                       "unmatched": [], "error": None,
                       "category": "three_odds"},
            "1.83 odds": entry}}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "WARN",
                         items["slip-merge"]["evidence"])
        self.assertIn("1/2 booked", items["slip-merge"]["evidence"])

    def test_unaccounted_shortfall_fails_slip_merge(self):
        # A slip leg that is neither booked nor unmatched is a merge failure:
        # the booking does not account for the board's slip.
        leg = dict(self.vs[0])
        self.booking = self.booking_for([leg], requested=2, unmatched=[])
        self.slips = {"top_10": {"legs": [leg, dict(leg, eventId="sr:match:200",
                                                     home="Other FC")]}}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "FAIL", items["slip-merge"]["evidence"])

    def test_booking_leg_not_in_slips_fails_slip_merge(self):
        # A booked leg that was never on the board's slips (stale slips
        # file) is a merge failure even when everything else reconciles.
        leg = dict(self.vs[0])
        foreign = dict(leg, eventId="sr:match:999", home="Foreign FC")
        self.booking = self.booking_for([leg, foreign], requested=2)
        self.slips = {"top_10": {"legs": [leg, dict(leg, eventId="sr:match:200",
                                                     home="Other FC")]}}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "FAIL", items["slip-merge"]["evidence"])

    def test_empty_slip_skipped_by_slip_merge(self):
        # A category with no qualifying selection (0 legs) has nothing to
        # book and must not fail the merge for having no booking entry.
        self.booking = self.booking_for([dict(self.vs[0])])
        self.slips = {"top_10": {"legs": [dict(self.vs[0])]},
                      "BTTS": {"legs": []}}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "PASS", items["slip-merge"]["evidence"])

    def test_orphan_code_fails(self):
        self.codes = {"slips": [{"category": "top_10", "code": "ABC123"},
                                {"category": "ghost", "code": "XYZ789"}]}
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("orphan code", items["book-verify"]["evidence"])

    def test_superseded_code_delivered_fails(self):
        self.booking["supersedes"] = "ABC123 was superseded, do not use"
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("superseded", items["book-verify"]["evidence"])

    def test_booked_slip_without_codes_entry_fails(self):
        self.codes = {"slips": []}
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")

    def test_regen_display_vs_normalized_keying(self):
        # NE23, 2 Dec 2026: the regen final gate failed slip-merge +
        # book-verify because slips.json / codes.json use DISPLAY names
        # ("100 odds") while the booking file keys slips by NORMALIZED
        # name ("hundred_odds") — and the regen codes.json is a
        # display-keyed {"codes": {...}} dict with no "slips" list.
        # Both spellings must resolve, and the dict codes shape must be
        # accepted. An early-pass code carried in the same file is another
        # delivery's code, not an orphan of this board.
        leg = dict(self.vs[0])
        self.slips = {"100 odds": {"legs": [leg]}}
        booked = [{"eventId": leg["eventId"], "bound_market": leg.get("market"),
                   "bound_outcome": leg.get("outcome"),
                   "bound_odds": leg.get("odds", 1.30),
                   "analysed_odds": leg.get("odds", 1.30),
                   "bound_market_id": leg.get("market_id"),
                   "bound_specifier": leg.get("specifier", ""),
                   "fallback": None}]
        self.booking = {"date": "2026-12-02",
                        "slips": {"hundred_odds": {"code": "ABC123", "error": None,
                                                   "requested": 1, "booked": 1,
                                                   "ticket_legs": 1, "totalOdds": 1.30,
                                                   "booked_legs": booked,
                                                   "unmatched": [], "fallbacks": []}}}
        self.codes = {"date": "2026-12-02",
                      "codes": {"100 odds": "ABC123", "Strongest early": "EARLY1"}}
        code, items = self.check()
        self.assertEqual(items["slip-merge"]["status"], "PASS",
                         items["slip-merge"]["evidence"])
        self.assertEqual(items["book-verify"]["status"], "PASS",
                         items["book-verify"]["evidence"])

    def test_triple_mismatch_fails(self):
        # Test-change-reason: identity is name+specifier+outcome
        # (Oracle rule); an id-only change is the same product.
        # Mutate the specifier, a real triple difference.
        b = self.booking_for([dict(self.vs[0])])
        b["slips"]["top_10"]["booked_legs"][0]["bound_specifier"] = "total=9.5"
        self.booking = b
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")

    def test_outcome_prefix_fallback_passes(self):
        b = self.booking_for([dict(self.vs[0])])
        b["slips"]["top_10"]["booked_legs"][0]["bound_outcome"] = "Over 1.5 (2nd Half)"
        self.booking = b
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PASS", items["book-verify"]["evidence"])

    def test_flat_booking_schema_fails_all_book_items(self):
        self.booking = {"date": "2026-12-02", "code": "ABC123", "requested": 1, "booked": 1}
        code, items = self.check()
        for iid in ("slip-merge", "book-live", "book-buffer", "book-verify"):
            self.assertEqual(items[iid]["status"], "FAIL", iid)

    def _faithful_drop_booking(self, error=None, reason="BOOK_AS_NOT_OFFERED"):
        # The F-245 shape: the slip's only leg vanished at booking —
        # booked 0, the shortfall fully in unmatched under an allowed
        # reason, no code, no totalOdds. No codes.json entry either:
        # a code with zero legs is never created.
        b = self.booking_for([], requested=1,
                             unmatched=[{"eventId": "sr:match:100",
                                         "reason": reason}])
        b["slips"]["top_10"]["code"] = None
        b["slips"]["top_10"]["totalOdds"] = None
        b["slips"]["top_10"]["error"] = error
        self.booking = b
        self.codes = {"slips": []}

    def test_faithful_drop_passes(self):
        # F-245: a faithful drop is the correct record, not a
        # verification failure — no code, no codes.json entry, no
        # error, and the shortfall is fully accounted.
        self._faithful_drop_booking()
        code, items = self.check()
        # Not a failure, but requested (1) != booked (0) is named:
        # WARN, never PASS claiming equality.
        self.assertEqual(items["book-verify"]["status"], "WARN",
                         items["book-verify"]["evidence"])
        self.assertEqual(items["slip-merge"]["status"], "WARN",
                         items["slip-merge"]["evidence"])

    def test_faithful_drop_with_error_passes(self):
        # F-261: the E3-ambiguous drop (10 Dec xG 10) MUST record its
        # error — the error is the reason for the drop, recorded
        # loudly, and nothing is claimed booked. The error problem is
        # skipped exactly when the slip is a faithful drop.
        self._faithful_drop_booking(
            error="RuntimeError: E3 POST ambiguous: unparseable "
                  "response — NOT retried",
            reason="bind_error: E3 POST ambiguous — NOT retried")
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "WARN",
                         items["book-verify"]["evidence"])

    def test_faithful_drop_with_unallowed_reason_fails(self):
        # The exemption is exact: a drop whose unmatched reason is not
        # in the binder's allowed vocabulary is not a faithful drop,
        # so the no-code problem still fires.
        self._faithful_drop_booking(reason="market_gone")
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("no booking code", items["book-verify"]["evidence"])


class TestDropReasons(ChecklistCase):
    def setUp(self):
        super().setUp()
        self.booking = self.booking_for([], unmatched=[
            {"eventId": "sr:match:100", "reason": "fetch_failed:bizCode_500"}])
        self.codes = self.codes_for()

    def test_real_binder_reasons_are_allowed(self):
        code, items = self.check()
        self.assertEqual(items["book-live"]["status"], "WARN")
        self.assertEqual(items["book-buffer"]["status"], "PASS")

    def test_market_gone_is_not_allowed(self):
        self.booking["slips"]["top_10"]["unmatched"][0]["reason"] = "market_gone"
        code, items = self.check()
        self.assertEqual(items["book-live"]["status"], "FAIL")
        self.assertEqual(items["book-buffer"]["status"], "FAIL")


class TestSlipBuild(ChecklistCase):
    def test_banned_category_fails(self):
        self.slips = {"Agree only": {"legs": [dict(self.vs[0])]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("banned", items["slip-build"]["evidence"])

    def test_unknown_category_fails(self):
        self.slips = {"Mystery slip": {"legs": [dict(self.vs[0])]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")

    def test_unsorted_legs_fail(self):
        a = dict(self.vs[0], combined_score=60)
        b = dict(self.vs[0], eventId="sr:match:200", home="Other FC", combined_score=80)
        self.slips = {"top_10": {"legs": [a, b]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("ranked", items["slip-build"]["evidence"])

    def test_sorted_legs_pass(self):
        a = dict(self.vs[0], combined_score=80)
        b = dict(self.vs[0], eventId="sr:match:200", home="Other FC", combined_score=60)
        self.slips = {"top_10": {"legs": [a, b]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS", items["slip-build"]["evidence"])

    # Slip-ranking ruling (7 Dec 2026): the Tier 1 slip ranks by
    # c_hat, not combined_score. A Tier 1 leg's combined_score is
    # borrowed from the verdict's totals family, not the Over 1.5 line.
    # The delivered leg carries c_hat as its confidence field.
    # Test-change-reason: "3 odds" left the board in the 17 Dec 2026
    # strategy slips; Double Pick ranks by confidence, which is the
    # c_hat the Tier 1 leg carries. Assertions unchanged in intent.
    def _tier1_leg(self, event_id, c_hat, combined_score):
        return dict(self.vs[0], eventId=event_id, home="Home " + event_id[-3:],
                    combined_score=combined_score, confidence=c_hat,
                    c_hat=c_hat, confidence_calibrated=c_hat,
                    sourced_from="tier1_calibrated_pool",
                    market="Over/Under", outcome="Over 1.5",
                    specifier="total=1.5", market_id="18")

    def test_tier1_chat_order_passes_despite_combined_score_order(self):
        # The 7 Dec board shape: Abha c_hat 69.4 / cs 56.01 first, Al Wasl
        # 69.0 / 56.93 second, Bnei Yehuda 68.6 / 56.62 third — c_hat
        # descending, combined_score NOT descending. Must PASS.
        legs = [self._tier1_leg("sr:match:301", 69.4, 56.01),
                self._tier1_leg("sr:match:302", 69.0, 56.93),
                self._tier1_leg("sr:match:303", 68.6, 56.62)]
        self.slips = {"Double Pick": {"legs": legs}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS", items["slip-build"]["evidence"])
        self.assertIn("confidence", items["slip-build"]["evidence"])

    def test_tier1_out_of_chat_order_fails(self):
        legs = [self._tier1_leg("sr:match:301", 68.6, 56.62),
                self._tier1_leg("sr:match:302", 69.4, 56.01),
                self._tier1_leg("sr:match:303", 69.0, 56.93)]
        self.slips = {"Double Pick": {"legs": legs}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("confidence", items["slip-build"]["evidence"])

    def test_tier1_without_calibrated_source_falls_back_to_combined_score(self):
        # Legs that are not Tier 1 synthetic legs (no sourced_from) use
        # the old combined-score check, so pre-calibrated re-run boards
        # keep their verdict. Test-change-reason: "3 odds" left the
        # board 17 Dec 2026; top_10 is the approved re-run category
        # that keeps the combined-score fallback.
        a = dict(self.vs[0], combined_score=80)
        b = dict(self.vs[0], eventId="sr:match:200", home="Other FC", combined_score=60)
        self.slips = {"top_10": {"legs": [a, b]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS", items["slip-build"]["evidence"])
        self.slips = {"top_10": {"legs": [b, a]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")


class TestAcquisition(ChecklistCase):
    def test_srl_case_insensitive(self):
        self.ev = [event(league="Premier League srl")]
        code, items = self.check()
        # The SRL record is in events.json but not in the verdicts: PASS
        # (excluded from analysis), not a silent miss.
        self.assertEqual(items["acq-srl"]["status"], "PASS")

    def test_srl_in_verdicts_fails(self):
        self.vs = [verdict(league="Premier League srl")]
        code, items = self.check()
        self.assertEqual(items["acq-srl"]["status"], "FAIL")

    def test_missing_level_fails(self):
        self.vs = [verdict(level=None)]
        code, items = self.check()
        self.assertEqual(items["acq-identity"]["status"], "FAIL")

    def test_missing_inventory_fails_even_when_count_reconciles(self):
        self.ev = [event(odds={"markets": []}, marketCount_listing=0)]
        code, items = self.check()
        self.assertEqual(items["acq-count"]["status"], "FAIL")

    def test_enrich_missing_keys_warns(self):
        self.write()
        with open(os.path.join(self.dir, "coverage.json"), "w") as f:
            json.dump({"odds_present_share": 1.0}, f)
        old = sys.argv
        sys.argv = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                    "--slips", "slips.json", "--report", "no_such_report.html"]
        try:
            rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        items = {i["id"]: i for i in out["items"]}
        self.assertEqual(items["acq-enrich"]["status"], "WARN")

    def test_enrich_missing_payload_coverage_warns(self):
        # Audit fix 8: file-count shares alone must not PASS —
        # usable non-empty payload share is unverified without
        # payload_coverage.
        self.coverage_override = coverage(payload_coverage=None)
        code, items = self.check()
        self.assertEqual(items["acq-enrich"]["status"], "WARN")
        self.assertIn("non-empty", items["acq-enrich"]["evidence"])

    def test_enrich_pass_quotes_nonempty_share(self):
        code, items = self.check()
        self.assertEqual(items["acq-enrich"]["status"], "PASS")
        self.assertIn("avg_squad 1/2 (50% usable, 100% present)",
                      items["acq-enrich"]["evidence"])
        # Producer health sources ride in checklist.json itself,
        # not only in the evidence sentence (23 Dec 2026).
        self.assertIn("producer_health", items["acq-enrich"])
        self.assertTrue(
            items["acq-enrich"]["producer_health"].get("sources"))


class TestAnalysis(ChecklistCase):
    def test_previews_below_10_warns(self):
        self.vs = [verdict(previews_found=5)]
        code, items = self.check()
        self.assertEqual(items["an-previews"]["status"], "WARN")

    def test_previews_at_10_passes(self):
        code, items = self.check()
        self.assertEqual(items["an-previews"]["status"], "PASS")

    def _exhausted(self, count):
        base = "Home FC vs Away FC preview"
        variants = (" team news lineups injuries",
                    " prediction head to head",
                    " match preview analysis",
                    " form guide betting preview")
        return verdict(previews_found=count, thin_data=True,
                       raw_edge=1.0, preview_status="searched",
                       preview_note="no further previews exist",
                       depth_exhausted=True,
                       queries_tried=[base] + [base + v
                                               for v in variants])

    def test_previews_depth_exhausted_below_10_passes(self):
        # Line 46: 10 sources or a recorded no further previews
        # note. Proven exhaustion is treated, and named.
        self.vs = [self._exhausted(2)]
        code, items = self.check()
        self.assertEqual(items["an-previews"]["status"], "PASS")
        self.assertIn("depth-exhausted", items["an-previews"]["evidence"])
        self.assertIn("retry owed on 0 fixture(s)",
                      items["an-previews"]["evidence"])

    def test_previews_depth_exhausted_zero_passes(self):
        self.vs = [self._exhausted(0)]
        code, items = self.check()
        self.assertEqual(items["an-previews"]["status"], "PASS")
        self.assertIn("depth-exhausted", items["an-previews"]["evidence"])

    def test_previews_unproven_exhaustion_warns(self):
        v = self._exhausted(2)
        v["queries_tried"] = ["Home FC vs Away FC preview"]
        self.vs = [v]
        code, items = self.check()
        self.assertEqual(items["an-previews"]["status"], "WARN")

    def test_offered_family_not_priced_fails(self):
        # The event offers a corners market but the verdict's
        # evaluated_families lacks 'corners'.
        v = verdict()
        del v["evaluated_families"]["corners"]
        self.vs = [v]
        self.ev = [event(odds={"markets": [{"name": "1X2"},
                                           {"name": "Home Team Total Corners"}]})]
        code, items = self.check()
        self.assertEqual(items["an-checklist"]["status"], "FAIL")

    def test_halves_h2h_below_5_warns(self):
        v = verdict(market="Home To Win Either Half", market_family="halves", outcome="Yes",
                    p_win_h1=0.7, p_win_h2=0.7, p_win_match=0.81)
        self.vs = [v]
        self.ev = [event(stats={"stats_season_goals": True, "stats_season_fixtures": True,
                                "h2h": [{"data": {"matches": [{"_id": 1}, {"_id": 2}]}}]})]
        code, items = self.check()
        self.assertEqual(items["an-halves-data"]["status"], "WARN")


class TestReport(ChecklistCase):
    def test_card_and_badge_counts(self):
        self.write()
        html = ("<section class='card' id='f1'><span class='badge pick'>Selection</span></section>"
                "<h2>Board honesty, eligibility and coverage</h2>")
        with open(os.path.join(self.dir, "report.html"), "w") as f:
            f.write(html)
        old = sys.argv
        sys.argv = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                    "--slips", "slips.json", "--report", "report.html"]
        try:
            rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        items = {i["id"]: i for i in out["items"]}
        self.assertEqual(items["rep-build"]["status"], "PASS")

    def test_card_count_mismatch_fails(self):
        self.write()
        html = ("<section class='card' id='f1'><span class='badge pick'>Selection</span></section>"
                "<section class='card' id='f2'><span class='badge pick'>Selection</span></section>")
        with open(os.path.join(self.dir, "report.html"), "w") as f:
            f.write(html)
        old = sys.argv
        sys.argv = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                    "--slips", "slips.json", "--report", "report.html"]
        try:
            rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        items = {i["id"]: i for i in out["items"]}
        self.assertEqual(items["rep-build"]["status"], "FAIL")


class TestEscaping(unittest.TestCase):
    def test_html_fragment_escapes_fields(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, "verdicts.json"), "w") as f:
            json.dump([verdict()], f)
        with open(os.path.join(d, "events.json"), "w") as f:
            json.dump([event()], f)
        with open(os.path.join(d, "coverage.json"), "w") as f:
            json.dump(coverage(), f)
        with open(os.path.join(d, "slips.json"), "w") as f:
            json.dump({"top_10": {"legs": [verdict()]}}, f)
        old = sys.argv
        sys.argv = ["run_checklist.py", d, "--verdicts", "verdicts.json",
                    "--slips", "slips.json", "--report", "no_such_report.html"]
        try:
            rc.main()
        finally:
            sys.argv = old
        frag = open(os.path.join(d, "checklist.html")).read()
        self.assertNotIn("<script>", frag)
        # The evidence contains no raw markup: every field is escaped.
        self.assertNotIn("R25 Gomora", frag)  # no such finding on this board


class TestFinalModeCleanBoard(ChecklistCase):
    # Finding 1: the realistic pipeline state is a clean board run with
    # --final and no --delivered (the checklist runs after booking, before
    # delivery). rep-deliver is PENDING by design then, and must not stop
    # the run; only a different blocking PENDING may.
    # M2 (review, 2 Dec 2026): a clean board now also means the verifier
    # IS wired — --final with no --verifier FAILs an-verifier — so the
    # fixture writes a PASS-family verifier result and this class wires
    # it into every check. The missing-verifier case is pinned by
    # TestMissingVerifierFinal.
    def setUp(self):
        super().setUp()
        self.booking = self.booking_for([dict(self.vs[0])])
        self.codes = self.codes_for()
        with open(os.path.join(self.dir,
                               "verifier_result_2026-12-02.json"), "w") as f:
            json.dump({"verdict": "PASS_LABELLED", "exit_code": 0,
                       "legs": [{"eventId": "sr:match:100"}],
                       "summary": {"swaps": 0}}, f)
        # wa-deliver (port, 10 Dec 2026): a "clean board with delivered"
        # now means delivered on all three channels, so the fixture
        # creates both WhatsApp runonce jobs in a temp crons dir and
        # points the check at it. Without them the --delivered close
        # FAILs wa-deliver by design (the 9 Dec standing fix) and this
        # test would — correctly — exit 1.
        self.crons = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.crons, ignore_errors=True)
        self._old_wa_dir = os.environ.get("GOAT_WA_CRONS_DIR")
        os.environ["GOAT_WA_CRONS_DIR"] = self.crons
        run_date = os.path.basename(self.dir)
        for kind in ("board", "all-fixtures"):
            with open(os.path.join(
                    self.crons,
                    f"goat-{kind}-whatsapp-{run_date}"
                    "__runonce@2026-12-10T06:10:00.md"), "w") as f:
                f.write(f"---\nid: goat-{kind}-whatsapp-{run_date}\n---\n")

    def tearDown(self):
        if self._old_wa_dir is None:
            os.environ.pop("GOAT_WA_CRONS_DIR", None)
        else:
            os.environ["GOAT_WA_CRONS_DIR"] = self._old_wa_dir

    def check(self, extra=None):
        extra = list(extra or []) + ["--verifier",
                                     "verifier_result_2026-12-02.json"]
        return super().check(extra)

    def test_final_passes_on_clean_board_without_delivered(self):
        code, items = self.check(extra=["--final"])
        self.assertEqual(items["rep-deliver"]["status"], "PENDING")
        self.assertEqual(code, 0, json.dumps(items, indent=1))

    def test_final_passes_on_clean_board_with_delivered(self):
        code, items = self.check(extra=["--final", "--delivered", "delivered in chat"])
        self.assertEqual(items["rep-deliver"]["status"], "PASS")
        self.assertEqual(items["wa-deliver"]["status"], "PASS")
        self.assertEqual(code, 0)

    def test_final_still_fails_on_another_blocking_pending(self):
        # No booking file: book-verify is PENDING (blocking, not
        # rep-deliver) — --final must still stop the run.
        self.booking = None
        self.codes = None
        code, items = self.check(extra=["--final"])
        self.assertEqual(items["book-verify"]["status"], "PENDING")
        self.assertEqual(items["rep-deliver"]["status"], "PENDING")
        self.assertEqual(code, 1)


class TestMissingVerifierFinal(ChecklistCase):
    # M2 (review, 2 Dec 2026): a missing --verifier is a wiring
    # failure, never a pass. In --final mode it FAILs an-verifier (and
    # stays blocking, so --final exits 1); without --final it stays N/A,
    # report-only as before.
    def setUp(self):
        super().setUp()
        self.booking = self.booking_for([dict(self.vs[0])])
        self.codes = self.codes_for()

    def test_final_fails_when_verifier_not_wired(self):
        code, items = self.check(extra=["--final"])
        self.assertEqual(items["an-verifier"]["status"], "FAIL")
        self.assertTrue(items["an-verifier"]["blocking"])
        self.assertIn("not wired", items["an-verifier"]["evidence"])
        self.assertEqual(code, 1)

    def test_without_final_missing_verifier_is_na(self):
        code, items = self.check()
        self.assertEqual(items["an-verifier"]["status"], "N/A")
        self.assertEqual(code, 0)

    def test_final_auto_wires_verifier_result_in_run_folder(self):
        # 31 Dec 2026: the merged verifier result file is the wiring
        # contract. A caller omitting --verifier must not false-fail
        # an-verifier when that exact result already sits in the run
        # folder; absence still fails closed in the tests above.
        with open(os.path.join(self.dir,
                               "engine_selfcheck_result_2026-12-02.json"),
                  "w") as f:
            json.dump({"verdict": "PASS_LABELLED", "exit_code": 0,
                       "legs": [{"eventId": "sr:match:100"}],
                       "summary": {"swaps": 0}}, f)
        code, items = self.check(extra=["--final"])
        self.assertEqual(items["an-verifier"]["status"], "PASS",
                         items["an-verifier"]["evidence"])
        self.assertEqual(code, 0)

    def test_discovery_rejects_stale_dated_verifier_result(self):
        # A date folder wires only its own date. Yesterday's result
        # sitting in today's folder must never pass today's board.
        d = os.path.join(self.dir, "2026-12-31")
        os.makedirs(d)
        with open(os.path.join(
                d, "engine_selfcheck_result_2026-12-30.json"), "w") as f:
            json.dump({"verdict": "PASS", "exit_code": 0, "legs": []}, f)
        self.assertIsNone(
            rc.discover_verifier_file(d, "verdicts.json"))
        with open(os.path.join(
                d, "engine_selfcheck_result_2026-12-31.json"), "w") as f:
            json.dump({"verdict": "PASS", "exit_code": 0, "legs": []}, f)
        self.assertEqual(
            rc.discover_verifier_file(d, "verdicts.json"),
            "engine_selfcheck_result_2026-12-31.json")

    def test_final_passes_with_verifier_wired(self):
        # Control: a PASS-family verifier file wired in passes --final.
        with open(os.path.join(self.dir,
                               "verifier_result_2026-12-02.json"), "w") as f:
            json.dump({"verdict": "PASS_LABELLED", "exit_code": 0,
                       "legs": [{"eventId": "sr:match:100"}],
                       "summary": {"swaps": 0}}, f)
        code, items = self.check(
            extra=["--final", "--verifier",
                   "verifier_result_2026-12-02.json"])
        self.assertEqual(items["an-verifier"]["status"], "PASS")
        self.assertEqual(code, 0)


class TestShapeGuards(ChecklistCase):
    # Finding 2: a wrong-shaped board must FAIL its item, never crash the
    # gate (no checklist.json written at all).
    def test_list_form_evaluated_families_fails_an_checklist(self):
        v = verdict(evaluated_families=[
            {"family": "1X2", "selected": True, "reason": "selected"},
            {"family": "totals", "selected": False, "reason": "not selected"}])
        self.vs = [v]
        code, items = self.check()
        self.assertEqual(items["an-checklist"]["status"], "FAIL")
        self.assertIn("not a dict", items["an-checklist"]["evidence"])

    def test_combined_score_none_does_not_crash(self):
        self.vs = [verdict(combined_score=None),
                   verdict(eventId="sr:match:200", home="Other FC", combined_score=None)]
        code, items = self.check()
        # Reaching this assertion proves a checklist.json was written
        # (check() reads it) — the old code died with a TypeError here.
        self.assertIn(items["an-previews"]["status"], ("PASS", "WARN", "FAIL"))

    def test_combined_score_string_does_not_crash(self):
        self.vs = [verdict(combined_score="70")]
        code, items = self.check()
        self.assertIn(items["an-previews"]["status"], ("PASS", "WARN", "FAIL"))

    def test_non_numeric_slip_scores_warn_instead_of_crashing(self):
        a = dict(self.vs[0], combined_score="70")
        b = dict(self.vs[0], eventId="sr:match:200", home="Other FC", combined_score=60)
        self.slips = {"top_10": {"legs": [a, b]}}
        code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "WARN")
        self.assertIn("non-numeric", items["slip-build"]["evidence"])


class TestEmptyVerdicts(ChecklistCase):
    # Finding 5: a verdicts file that is present but yields no verdicts
    # FAILs the analysis items and slip-validate; only a missing file
    # goes N/A.
    ANALYSIS = ("an-checklist", "an-no-under", "an-dnb", "an-halves",
                "an-halves-data", "an-rule21", "an-score", "an-previews")

    def test_wrong_shape_verdicts_fails_analysis_items(self):
        self.vs = {"foo": 1}
        code, items = self.check()
        for iid in self.ANALYSIS:
            self.assertEqual(items[iid]["status"], "FAIL", iid)
        self.assertEqual(items["slip-validate"]["status"], "FAIL")
        self.assertEqual(code, 1)

    def test_empty_verdicts_list_fails_analysis_items(self):
        self.vs = []
        code, items = self.check()
        for iid in self.ANALYSIS:
            self.assertEqual(items[iid]["status"], "FAIL", iid)
        self.assertEqual(items["slip-validate"]["status"], "FAIL")
        self.assertEqual(code, 1)

    def test_absent_verdicts_file_stays_na(self):
        self.vs = None
        code, items = self.check()
        for iid in self.ANALYSIS:
            self.assertEqual(items[iid]["status"], "N/A", iid)
        self.assertEqual(items["slip-validate"]["status"], "N/A")


class TestTripleCheckBoundIds(ChecklistCase):
    # Finding 6: the C9 triple check is skipped only for pre-fix booking
    # files (dated 1 Dec 2026 or earlier); a later file without bound ids
    # FAILs book-verify, and an undated file fails closed.
    def setUp(self):
        super().setUp()
        self.codes = self.codes_for()

    def test_postfix_booking_without_bound_ids_fails(self):
        self.booking = self.booking_for([dict(self.vs[0])], date="2026-12-02",
                                        with_bound_ids=False)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")
        self.assertIn("bound marketId/specifier", items["book-verify"]["evidence"])

    def test_prefix_booking_without_bound_ids_passes_with_note(self):
        self.booking = self.booking_for([dict(self.vs[0])], date="2026-12-01",
                                        with_bound_ids=False)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "PASS", items["book-verify"]["evidence"])
        self.assertIn("predates bound-marketId", items["book-verify"]["evidence"])

    def test_undated_booking_without_bound_ids_fails(self):
        self.booking = self.booking_for([dict(self.vs[0])], with_bound_ids=False)
        code, items = self.check()
        self.assertEqual(items["book-verify"]["status"], "FAIL")


class TestRule21MissingCode(ChecklistCase):
    # Finding 8: a no-bet without a structured no_bet_reason_code FAILs
    # an-rule21 (plan §6 rule 21 — the code is required from the 2 Dec run).
    def test_no_bet_without_reason_code_fails(self):
        self.vs = [verdict(verdict="NO_BET")]
        self.slips = {"top_10": {"legs": []}}
        code, items = self.check()
        self.assertEqual(items["an-rule21"]["status"], "FAIL")
        self.assertIn("no_bet_reason_code", items["an-rule21"]["evidence"])

    def test_no_bet_with_reason_code_does_not_fail_on_code(self):
        self.vs = [verdict(verdict="NO_BET", no_bet_reason_code="data_void")]
        self.slips = {"top_10": {"legs": []}}
        code, items = self.check()
        self.assertNotIn("without a structured no_bet_reason_code",
                         items["an-rule21"]["evidence"])


# Minimal all-fixtures file that passes verify_fixtures_file.py checks
# 1-8 for the single-fixture ChecklistCase board: one event, one market
# (1X2, one outcome), one enrichment corners row, one priced MSport trio.
GOOD_FIXTURES_HTML = (
    "<html><head><title>All fixtures 2026-12-02</title></head><body>"
    # Test-change-reason: the fixtures file now opens with the
    # future selections index before the first fixture card, and
    # the verifier checks that order. The good file fixture
    # carries the index the builder emits.
    "<p>Generated 2026-12-02 06:00 WAT.</p>"
    "<div class='card' id='future-selections'>"
    "<a href='#sr:match:100'>Home FC v Away FC</a></div>"
    "<section class='card' id='sr:match:100'>"
    "<h2>Home FC v Away FC</h2><p>Premier League \u00b7 2026-12-02 18:00 WAT</p>"
    "<p><span class='badge pick'>Selection</span> "
    "Selection: Over/Under Over 1.5 @ 1.30</p>"
    "<details><summary>Fixture data</summary>"
    "<details><summary>(a) Enriched stats</summary>"
    "<table><tr><td>Corners \u2014 Home (last 5)</td>"
    "<td>for 5.0 / against 4.0</td></tr></table></details>"
    "<details><summary>(b) Odds comparison</summary>"
    "<p>MSport 1X2: Home @ 2.1 \u00b7 Draw @ 3.4 \u00b7 Away @ 3.1</p></details>"
    "<details><summary>(c) xG</summary>"
    "<p>xG for Home FC: Not publicly available</p></details>"
    "<details><summary>(d) All markets &amp; odds (1 markets)</summary>"
    "<table><tr><th>Market</th><th>Outcomes</th></tr>"
    "<tr><td>1X2</td><td class='num'>Home @ 2.00</td></tr></table></details>"
    "</details></section></body></html>"
)


class TestRepFixtures(ChecklistCase):
    # Step 9B (3 Dec 2026): the run checklist had no item covering the
    # all-fixtures file, so the 3 Dec skip was never caught. rep-fixtures
    # is NON-blocking (the file must never block the board): a missing or
    # failing file FAILs the item but exits 0, in --final mode too.
    def setUp(self):
        super().setUp()
        self.ev = [event(odds={"markets": [{"name": "1X2", "outcomes": [
            {"name": "Home", "odds": 2.0}]}]})]
        self.fx_html = None

    def write(self):
        super().write()
        with open(os.path.join(self.dir, "fixtures.json"), "w") as f:
            json.dump([{"eventId": "sr:match:100",
                        "ko": "2026-12-02 18:00"}], f)
        with open(os.path.join(self.dir, "enrichment_v2.json"), "w") as f:
            json.dump({"sr:match:100": {"non_goal_rates": {"home": {"corners": {
                "for_avg": 5.0, "against_avg": 4.0}}}}}, f)
        with open(os.path.join(self.dir, "msport_comparison.json"), "w") as f:
            json.dump({"sr:match:100": {"msport_1x2": {"Home": 2.1, "Draw": 3.4,
                                                       "Away": 3.1}}}, f)
        with open(os.path.join(self.dir, "football_data.json"), "w") as f:
            # Test-change-reason: producer gate reads blocks, a
            # coverage-only stub reads as a dead producer.
            json.dump({"coverage": {"covered": 1}, "blocks": {
                "sr:match:100": {"covered": True}}}, f)
        if self.fx_html is not None:
            fx_path = os.path.join(self.dir,
                                   "all_fixtures_2026-12-02.html")
            with open(fx_path, "w") as f:
                f.write(self.fx_html)
            # F-336: determinism proof manifest (no second build).
            spec_b = importlib.util.spec_from_file_location(
                "build_fixtures_file",
                os.path.join(FILES, "build_fixtures_file.py"))
            bff = importlib.util.module_from_spec(spec_b)
            spec_b.loader.exec_module(bff)
            bff.write_determinism_manifest(
                self.dir, "2026-12-02", "2026-12-02 06:00 WAT",
                [fx_path], {"fixtures": 1})

    def test_missing_file_fails_nonblocking(self):
        # The 3 Dec run folder has no all-fixtures file: the item must
        # report the gap, not crash and not claim a pass.
        code, items = self.check()
        self.assertEqual(items["rep-fixtures"]["status"], "FAIL")
        self.assertFalse(items["rep-fixtures"]["blocking"])
        self.assertIn("missing", items["rep-fixtures"]["evidence"])
        self.assertEqual(code, 0)

    def test_good_file_passes(self):
        self.fx_html = GOOD_FIXTURES_HTML
        code, items = self.check()
        self.assertEqual(items["rep-fixtures"]["status"], "PASS",
                         items["rep-fixtures"]["evidence"])
        self.assertIn("checks 1-9 PASS", items["rep-fixtures"]["evidence"])

    def test_broken_file_fails_but_does_not_stop_run(self):
        # The (d) summary claims 2 markets but only 1 row is rendered:
        # verifier check 3 fails, so the item FAILs — and the run still
        # exits 0 because the item is non-blocking.
        self.fx_html = GOOD_FIXTURES_HTML.replace("(1 markets)", "(2 markets)")
        code, items = self.check()
        self.assertEqual(items["rep-fixtures"]["status"], "FAIL")
        self.assertFalse(items["rep-fixtures"]["blocking"])
        self.assertIn("[3] FAILED", items["rep-fixtures"]["evidence"])
        self.assertEqual(code, 0)

    def test_missing_file_does_not_block_final_on_clean_board(self):
        # The step-9B failure rule: even in --final mode, a missing
        # fixtures file must not stop the board going out.
        self.booking = self.booking_for([dict(self.vs[0])])
        self.codes = self.codes_for()
        with open(os.path.join(self.dir,
                               "verifier_result_2026-12-02.json"), "w") as f:
            json.dump({"verdict": "PASS_LABELLED", "exit_code": 0,
                       "legs": [{"eventId": "sr:match:100"}],
                       "summary": {"swaps": 0}}, f)
        code, items = self.check(extra=["--final", "--verifier",
                                        "verifier_result_2026-12-02.json"])
        self.assertEqual(items["rep-fixtures"]["status"], "FAIL")
        self.assertFalse(items["rep-fixtures"]["blocking"])
        self.assertEqual(code, 0)


class TestXgFresh(ChecklistCase):
    """F12: the acq-xg-fresh item reads xg_join_<date>.json."""

    def setUp(self):
        super().setUp()
        # The xG report filename carries the run date, which the checker
        # derives from the run folder basename — so use a dated dir.
        self.dated = os.path.join(self.dir, "2026-12-02")
        os.makedirs(self.dated)
        self.dir = self.dated
        self.write_clean_artifacts = False

    def _write_xg_join(self, status, failures=None, coverage=None):
        report = {"date": "2026-12-02", "status": status,
                  "freshness": {"failures": failures or []},
                  "coverage": coverage or {}}
        with open(os.path.join(self.dir, "xg_join_2026-12-02.json"),
                  "w") as f:
            json.dump(report, f)

    def test_ok_report_passes_with_coverage(self):
        self._write_xg_join(
            "ok", coverage={"verdicts": 166, "verdicts_with_xg": 40,
                            "selections": 160, "selections_with_xg": 38,
                            "teams_with_rows": 30, "teams_requested": 32})
        _code, items = self.check()
        self.assertEqual(items["acq-xg-fresh"]["status"], "PASS")
        self.assertFalse(items["acq-xg-fresh"]["blocking"])
        self.assertIn("40/166", items["acq-xg-fresh"]["evidence"])

    def test_failed_report_warns_disclosed_not_fail(self):
        # F-354: disclosed xG failure + goals-only is the designed
        # degradation (WARN); wiring failures still FAIL below.
        self._write_xg_join(
            "failed", failures=["stale: manifest run_date '2026-12-01' "
                                "!= run date '2026-12-02'"])
        _code, items = self.check()
        self.assertEqual(items["acq-xg-fresh"]["status"], "WARN")
        self.assertFalse(items["acq-xg-fresh"]["blocking"])
        self.assertIn("goals-only", items["acq-xg-fresh"]["evidence"])

    def test_missing_report_fails(self):
        _code, items = self.check()
        self.assertEqual(items["acq-xg-fresh"]["status"], "FAIL")
        self.assertIn("never ran", items["acq-xg-fresh"]["evidence"])


class TestPhase1Families(ChecklistCase):
    # 11 Dec 2026: the hardcoded 19-key canonical set lacked the three
    # Phase 1 families, FAILing an-checklist on every Phase-1 board.
    # The register now derives from goat_merge.py (22 keys).
    def test_register_is_phase1_22_keys(self):
        self.assertEqual(len(rc.CANONICAL), 22)
        for key in ("anytime_goalscorer", "draw_or_btts", "shots_on_target"):
            self.assertIn(key, rc.CANONICAL)

    def test_phase1_board_passes_an_checklist(self):
        ef = {k: {"combined_score": 0.0} for k in rc.CANONICAL}
        ef["totals"] = {"combined_score": 70.0, "selected": True, "best_line": "Over 1.5"}
        self.vs = [verdict(evaluated_families=ef)]
        self.ev = [event(odds={"markets": [
            {"name": "1X2"}, {"name": "Over/Under"},
            {"name": "Draw Or GG/NG"}, {"name": "Anytime Goalscorer"},
            {"name": "Shots on Target Over/Under"},
            {"name": "Home Team Shots on Target O/U"}]})]
        _code, items = self.check()
        self.assertEqual(items["an-checklist"]["status"], "PASS",
                         items["an-checklist"]["evidence"])

    def test_non_canonical_key_still_fails(self):
        ef = {k: "x" for k in rc.CANONICAL}
        ef["mystery_family"] = "x"
        self.vs = [verdict(evaluated_families=ef)]
        _code, items = self.check()
        self.assertEqual(items["an-checklist"]["status"], "FAIL")
        self.assertIn("mystery_family", items["an-checklist"]["evidence"])

    def test_market_families_maps_phase1_markets(self):
        self.assertIn("draw_or_btts", rc.market_families("Draw Or GG/NG"))
        self.assertIn("anytime_goalscorer",
                      rc.market_families("Anytime Goalscorer"))
        self.assertIn("shots_on_target",
                      rc.market_families("Shots on Target Over/Under"))
        self.assertIn("shots_on_target",
                      rc.market_families("Home Team Shots on Target O/U"))
        self.assertEqual(rc.market_families("Player 1st half shots on target"),
                         set())
        self.assertNotIn("anytime_goalscorer",
                         rc.market_families("Last Goalscorer"))


class TestPhase4SlipRanking(ChecklistCase):
    # 11 Dec 2026: slip-build knew only combined_score, FAILing a
    # correctly built story_conviction thousand_odds. Ranking now
    # reads each category's rank_key from slips_config.json.
    def setUp(self):
        super().setUp()
        self._old_env = {k: os.environ.get(k) for k in
                         ("GOAT_PHASE4_PRICE_BLIND_RANKING",
                          "GOAT_PHASE7_OBJECTIVE")}
        os.environ["GOAT_PHASE4_PRICE_BLIND_RANKING"] = "1"
        os.environ["GOAT_PHASE7_OBJECTIVE"] = "1"

    def tearDown(self):
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _leg(self, event_id, **kw):
        leg = dict(self.vs[0], eventId=event_id, home="Home " + event_id[-3:])
        leg.update(kw)
        return leg

    # F-351: slip-build verifies C-plus rank keys (penalty tier,
    # then haircut ranking edge) -- the pre-C-plus edge /
    # story_conviction expectation FAILed the correctly built
    # 12 Dec board. Misordered under C-plus still FAILs.
    # Test-change-reason: top_5 left the board in the 17 Dec 2026
    # strategy slips; value_picks is an edge-ranked category and
    # keeps the C-plus rank check. Assertions unchanged in intent.
    def test_cplus_clean_before_labelled_passes_despite_edge(self):
        legs = [self._leg("sr:match:401", ranking_penalty_pts=0,
                          combined_score_labelled=50.0, value_edge=1.0),
                self._leg("sr:match:402", ranking_penalty_pts=25,
                          combined_score_labelled=124.0, value_edge=99.0)]
        self.slips = {"value_picks": {"legs": legs}}
        _code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS",
                         items["slip-build"]["evidence"])
        self.assertIn("value_picks=cplus", items["slip-build"]["evidence"])

    def test_misordered_cplus_slip_fails(self):
        legs = [self._leg("sr:match:401", ranking_penalty_pts=25,
                          combined_score_labelled=124.0, value_edge=99.0),
                self._leg("sr:match:402", ranking_penalty_pts=0,
                          combined_score_labelled=50.0, value_edge=1.0)]
        self.slips = {"value_picks": {"legs": legs}}
        _code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("cplus", items["slip-build"]["evidence"])

    def test_cplus_haircut_edge_order_passes(self):
        legs = [self._leg("sr:match:401", ranking_penalty_pts=0,
                          combined_score_labelled=80.0),
                self._leg("sr:match:402", ranking_penalty_pts=0,
                          combined_score_labelled=60.0)]
        self.slips = {"long_100": {"legs": legs}}
        _code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS",
                         items["slip-build"]["evidence"])

    def test_misordered_cplus_haircut_slip_fails(self):
        legs = [self._leg("sr:match:401", ranking_penalty_pts=0,
                          combined_score_labelled=60.0),
                self._leg("sr:match:402", ranking_penalty_pts=0,
                          combined_score_labelled=80.0)]
        self.slips = {"lottery_ticket": {"legs": legs}}
        _code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("cplus", items["slip-build"]["evidence"])

    def test_flag_off_reads_legacy_combined_score(self):
        os.environ.pop("GOAT_PHASE4_PRICE_BLIND_RANKING", None)
        legs = [self._leg("sr:match:401", combined_score=90,
                          score_breakdown={"edge": 1.0}),
                self._leg("sr:match:402", combined_score=50,
                          score_breakdown={"edge": 9.0})]
        self.slips = {"corners_10": {"legs": legs}}  # legacy rank_key
        _code, items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS",
                         items["slip-build"]["evidence"])


class TestWaDeliverBoardBinding(ChecklistCase):
    # 11 Dec 2026: morning WhatsApp jobs satisfied wa-deliver for a
    # replacement board that never created its own. PASS now binds to
    # jobs created for THIS board.
    def setUp(self):
        super().setUp()
        self.crons = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.crons, ignore_errors=True)
        self._old_wa_dir = os.environ.get("GOAT_WA_CRONS_DIR")
        os.environ["GOAT_WA_CRONS_DIR"] = self.crons
        self.run_date = os.path.basename(self.dir)
        self.codes = {"slips": [{"category": "top_5", "code": "NEW123",
                                 "legs": 1, "requested": 1,
                                 "totalOdds": 1.30, "error": None}]}

    def tearDown(self):
        if self._old_wa_dir is None:
            os.environ.pop("GOAT_WA_CRONS_DIR", None)
        else:
            os.environ["GOAT_WA_CRONS_DIR"] = self._old_wa_dir

    def _job(self, kind, body, age_seconds):
        path = os.path.join(
            self.crons,
            f"goat-{kind}-whatsapp-{self.run_date}"
            "__runonce@2026-12-11T06:10:00.md")
        with open(path, "w") as f:
            f.write(body)
        import time
        old = time.time() - age_seconds
        os.utime(path, (old, old))
        return path

    def test_stale_morning_jobs_do_not_pass_replacement(self):
        self._job("board", "old board OLD999", 7200)
        self._job("all-fixtures", "old fixtures", 7200)
        _code, items = self.check(extra=["--delivered", "delivered"])
        self.assertEqual(items["wa-deliver"]["status"], "FAIL",
                         items["wa-deliver"]["evidence"])
        self.assertIn("stale", items["wa-deliver"]["evidence"])

    def test_fresh_jobs_pass(self):
        self._job("board", "new board NEW123", 0)
        self._job("all-fixtures", "new fixtures", 0)
        _code, items = self.check(extra=["--delivered", "delivered"])
        self.assertEqual(items["wa-deliver"]["status"], "PASS",
                         items["wa-deliver"]["evidence"])

    def test_board_job_carrying_current_code_passes_when_old(self):
        self._job("board", "replacement NEW123", 7200)
        self._job("all-fixtures", "new fixtures", 0)
        _code, items = self.check(extra=["--delivered", "delivered"])
        self.assertEqual(items["wa-deliver"]["status"], "PASS",
                         items["wa-deliver"]["evidence"])


class TestRepCalibCapWarn(ChecklistCase):
    # 11 Dec 2026: OddsPapi projected-spend cap FAILed rep-calib
    # (blocking). Spend control is not board correctness: WARN only.
    def test_cap_breach_warns_not_fails(self):
        # Dated run folder: the manifest refuses a non-date folder.
        self.dir = os.path.join(self.dir, "2026-12-11")
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, "cost.json"), "w") as f:
            json.dump({"oddspapi_calls": 100000,
                       "oddspapi_calls_month_to_date": 100000}, f)
        _code, items = self.check()
        self.assertEqual(items["rep-calib"]["status"], "WARN",
                         items["rep-calib"]["evidence"])
        self.assertIn("non-blocking", items["rep-calib"]["evidence"])



class TestSlipValidateVerifierCoupling(ChecklistCase):
    # 11 Dec 2026 (Phase 5 redesign): slip-validate blocks only on
    # hard-integrity verifier withholds. Model-disagreement labels
    # (PASS_LABELLED, ENGINE_MISMATCH, D1/D4/D5/D6/D9/D10 counts)
    # WARN with counts and never withhold a labelled-but-passing
    # board; an-verifier follows the same split.
    def setUp(self):
        super().setUp()
        self.booking = self.booking_for([dict(self.vs[0])])
        self.codes = self.codes_for()

    def _write_verifier(self, doc):
        with open(os.path.join(self.dir,
                               "verifier_result_2026-12-02.json"), "w") as f:
            json.dump(doc, f)

    def _check(self):
        return self.check(extra=["--final", "--verifier",
                                 "verifier_result_2026-12-02.json"])

    def test_labelled_board_warns_not_fails(self):
        self._write_verifier({
            "verdict": "PASS_LABELLED", "exit_code": 0,
            "label": "ENGINE_MISMATCH", "engine_mismatch": True,
            "hard_failures": [],
            "legs": [{"eventId": "sr:match:100", "verdict": "MISMATCH"}],
            "summary": {"swaps": 0, "labels": 7, "mismatch": 1},
            "engine_selfcheck": {"integrity": {
                "model_label_counts": {"D1": 0, "D4": 2, "D5": 3,
                                       "D6": 5, "D9": 0, "D10": 1},
                "unrepaired_hard_legs": [],
                "shipping_hard_legs": []}}})
        code, items = self._check()
        self.assertEqual(items["slip-validate"]["status"], "WARN",
                         items["slip-validate"]["evidence"])
        self.assertIn("ENGINE_MISMATCH",
                      items["slip-validate"]["evidence"])
        self.assertIn("D6=5", items["slip-validate"]["evidence"])
        self.assertEqual(items["an-verifier"]["status"], "PASS",
                         items["an-verifier"]["evidence"])
        self.assertEqual(code, 0, json.dumps(items, indent=1))

    def test_hard_withheld_board_fails(self):
        self._write_verifier({
            "verdict": "WITHHELD", "exit_code": 2,
            "hard_failures": ["HARD_INTEGRITY_SYSTEMIC"],
            "failing_checks": ["HARD_INTEGRITY_SYSTEMIC"],
            "reason": "systemic hard-integrity failure"})
        code, items = self._check()
        self.assertEqual(items["slip-validate"]["status"], "FAIL",
                         items["slip-validate"]["evidence"])
        self.assertIn("HARD_INTEGRITY_SYSTEMIC",
                      items["slip-validate"]["evidence"])
        self.assertEqual(items["an-verifier"]["status"], "FAIL")
        # Hard FAIL is not demoted by the OD9/OD10 report-only rule.
        self.assertTrue(items["an-verifier"]["blocking"])
        self.assertEqual(code, 1)

    def test_pass_carrying_hard_code_fails_closed(self):
        self._write_verifier({
            "verdict": "PASS_LABELLED", "exit_code": 0,
            "label": "ENGINE_MISMATCH",
            "hard_failures": ["VERIFIER_COVERAGE"],
            "legs": [{"eventId": "sr:match:100"}],
            "summary": {"swaps": 0, "labels": 1}})
        code, items = self._check()
        self.assertEqual(items["slip-validate"]["status"], "FAIL",
                         items["slip-validate"]["evidence"])
        self.assertIn("VERIFIER_COVERAGE",
                      items["slip-validate"]["evidence"])
        self.assertEqual(items["an-verifier"]["status"], "FAIL")
        self.assertEqual(code, 1)


class TestEmptySlipGate(unittest.TestCase):
    """20 Dec 2026 closeout: qualified is the pool before the
    guardrails. An empty slip with a proven guardrail reason is a
    designed empty, never padded. An empty slip with no reason, a
    wiring fault, or a reason that contradicts the qualified count
    still fails."""

    def _row(self, category, qualified, reason):
        return {"category": category, "legs": [],
                "pool_counts": {"qualified": qualified},
                "empty_reason": reason}

    def test_proven_guardrail_empties_do_not_fail(self):
        rows = [
            self._row("three_odds", 11,
                      "no slip: book test failed, band unreachable: "
                      "no clean combination reaches 3.00; never padded"),
            self._row("goal_rush", 10,
                      "slip contract excluded every leg; ships "
                      "empty, never padded"),
            self._row("halves_10", 6,
                      "slip blocking fence removed every leg; ships "
                      "empty, no code"),
        ]
        fails, warns, proven = rc.empty_slip_gate(rows)
        self.assertEqual(fails, [])
        self.assertEqual(len(proven), 3)

    def test_wiring_fault_empty_still_fails(self):
        # Top 3 retired 23 Dec 2026. Active Single Pick carries
        # the same wiring fault regression.
        rows = [self._row(
            "single_pick", 9,
            "wiring fault: 9 qualified leg(s) but 0 "
            "scored legs shipped")]
        fails, warns, proven = rc.empty_slip_gate(rows)
        self.assertEqual(len(fails), 1)
        self.assertIn("single_pick", fails[0])
        self.assertEqual(proven, [])

    def test_contradictory_empty_reason_still_fails(self):
        rows = [self._row("single_pick", 9,
                          "empty: no eligible leg in the pool")]
        fails, warns, proven = rc.empty_slip_gate(rows)
        self.assertEqual(len(fails), 1)
        self.assertEqual(proven, [])

    def test_empty_without_reason_fails_when_qualified(self):
        rows = [self._row("bold_20", 9, None)]
        fails, warns, proven = rc.empty_slip_gate(rows)
        self.assertEqual(len(fails), 1)
        self.assertIn("no exact reason recorded", fails[0])


if __name__ == "__main__":
    unittest.main()
