"""Tests for verifier flags V1-V8 (LIVESCORE-REA-AUDIT §9.7).

Tests for the overnight close-out item D (landed 7 Dec 2026). Run from
the pipeline files dir:
    python3 -m unittest tests.test_verifier_flags_v1_v8 -v

Grounding: the baseline fixture is a REAL 5 Dec board verdict
(sr:match:77317860, Carolina Ascent USLW v Lexington SC, Double
Chance Home or Away @1.29) with its REAL enrichment packet, which
audits SUPPORTED (recomputed 74.0, delta 0.0). The synthetic
livescore blocks injected per test simulate the fetcher packet
(Phase A shape per build_report._livescore_block; Phase B fields
per audit §9.1 E3/E6/E8/E10). Where the real 5 Dec packet lacks a
gismo counterpart (referee identity is null; formation is null on
this fixture), the test injects it — that scaffolding simulates the
fix round's fixed read path, it is not a claim about the live data.

The no-silent-replacement proof (required by the brief): for EVERY
flag, the fire case must leave the verdict dict byte-identical and
the audit verdict / recomputed_prob / delta_pts identical to the
baseline run with no livescore block at all.
"""

import copy
import gzip
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

from goal_verifier_evidence import (  # noqa: E402
    FATAL_FLAGS,
    LIVESCORE_FLAG_DEFS,
    WEAKLY_FORCING,
    audit_board,
    audit_pick,
    livescore_cross_checks,
)

_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-05"
_BASE_EVENT = "sr:match:77317860"
_V_FLAGS = [d[0] for d in LIVESCORE_FLAG_DEFS]


def _load_json(path):
    """Plain file, falling back to the .gz (run folders get compressed)."""
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    with gzip.open(path + ".gz", "rt") as f:
        return json.load(f)


def _load_baseline():
    verdicts = _load_json(os.path.join(_RUN_DIR, "verdicts.json"))["verdicts"]
    enrich = _load_json(os.path.join(_RUN_DIR, "enrichment_v2.json"))
    verdict = next(v for v in verdicts if v.get("eventId") == _BASE_EVENT)
    return verdict, enrich[_BASE_EVENT]


def _ls_block(**over):
    """A Phase A livescore block; callers override per-side fields."""
    block = {
        "source": "livescore.sportybet.com",
        "retrieved_at": "2026-12-05T05:55:07Z",
        "status": "ok",
        "match_id": 77317860,
        "referee": {"name": "Michael Oliver", "id": 123},
        "teams": {
            "home": {"league_position": {"position": 1, "of": 12},
                     "form_rating": 82,
                     "form_last5": [{"result": "W", "margin": 1}] * 5},
            "away": {"league_position": {"position": 4, "of": 12},
                     "form_rating": 55,
                     "form_last5": [{"result": "D", "margin": 0}] * 5},
        },
        "missing_fields": [],
        "agreement": {},
    }
    block.update(over)
    return block


def _enrich_with_ls(base_enrich, ls_block, gismo_referee=None,
                    gismo_formation=None):
    """Deepcopy of the real packet + injected livescore block (+ optional
    gismo-side scaffolding the real 5 Dec packet lacks)."""
    enr = copy.deepcopy(base_enrich)
    enr["livescore"] = ls_block
    if gismo_referee is not None:
        enr["enrichment"]["referee"]["referee"]["value"] = gismo_referee
    if gismo_formation is not None:
        enr["distill_additions"]["formation"] = gismo_formation
    return enr


def _rec(records, flag):
    return next(r for r in records if r["flag"] == flag)


class TestVFlagsPresent(unittest.TestCase):
    def test_eight_flags_defined_in_order(self):
        self.assertEqual(_V_FLAGS, [
            "V1_REFEREE_MISMATCH",
            "V2_FORM_RATING_GROSS_DISAGREEMENT",
            "V3_FORMATION_DIFFERS",
            "V4_LINEUP_COVERAGE_MISMATCH",
            "V5_LEAGUE_POSITION_DIFFERS",
            "V6_SCORER_COMMENT_MISMATCH",
            "V7_LIVE_CARDS_MISMATCH",
            "V8_REFEREE_AVERAGES_SANITY",
        ])

    def test_no_v_flag_is_fatal_or_weakly_forcing(self):
        # The decision: flags only — a V flag can never downgrade the
        # audit verdict, so none may sit in either forcing set.
        for flag in _V_FLAGS:
            self.assertNotIn(flag, FATAL_FLAGS)
            self.assertNotIn(flag, WEAKLY_FORCING)

    def test_cross_checks_always_returns_eight_records(self):
        verdict, enr = _load_baseline()
        recs = livescore_cross_checks(verdict, enr)
        self.assertEqual([r["flag"] for r in recs], _V_FLAGS)
        for r in recs:
            self.assertIn("livescore_value", r)
            self.assertIn("gismo_value", r)
            self.assertIn("livescore_source", r)
            self.assertIn("gismo_source", r)
            self.assertIn("input_available", r)

    def test_cross_checks_never_mutates_inputs(self):
        verdict, enr = _load_baseline()
        enr2 = _enrich_with_ls(enr, _ls_block())
        v_before, e_before = copy.deepcopy(verdict), copy.deepcopy(enr2)
        livescore_cross_checks(verdict, enr2)
        self.assertEqual(verdict, v_before)
        self.assertEqual(enr2, e_before)


class TestRealPacketHasNoLivescoreInput(unittest.TestCase):
    """Honest current-pipeline state: the 5 Dec packet carries no
    livescore block (0/720 records), so every V check must report
    input unavailable and none may fire."""

    def test_baseline_board_sample_all_unavailable(self):
        verdicts = _load_json(os.path.join(_RUN_DIR, "verdicts.json"))["verdicts"]
        enrich = _load_json(os.path.join(_RUN_DIR, "enrichment_v2.json"))
        checked = 0
        for v in verdicts:
            if not v.get("market"):
                continue
            audit = audit_pick(v, enrich.get(v.get("eventId")))
            self.assertIn("livescore_flags", audit)
            self.assertEqual(len(audit["livescore_flags"]), 8)
            for r in audit["livescore_flags"]:
                self.assertFalse(r["fired"], r)
                self.assertFalse(r["input_available"], r)
            self.assertFalse(any(f.startswith("V") and f[1].isdigit()
                                 for f in audit["flags"]
                                 if f in _V_FLAGS))
            checked += 1
            if checked >= 30:
                break
        self.assertEqual(checked, 30)


class TestNoSilentReplacement(unittest.TestCase):
    """Per-flag proof: firing the flag leaves the pick/price and the
    audit's verdict/probability/delta byte-identical to the baseline
    run with no livescore block."""

    def _assert_no_silent_replacement(self, enr_firing):
        verdict, base_enr = _load_baseline()
        baseline = audit_pick(copy.deepcopy(verdict), base_enr)
        verdict_copy = copy.deepcopy(verdict)
        fired = audit_pick(verdict_copy, enr_firing)
        self.assertEqual(verdict_copy, verdict,
                         "audit_pick mutated the verdict")
        self.assertEqual(fired["verdict"], baseline["verdict"])
        self.assertEqual(fired["recomputed_prob"], baseline["recomputed_prob"])
        self.assertEqual(fired["delta_pts"], baseline["delta_pts"])
        return baseline, fired

    def test_v1_fire_no_silent_replacement(self):
        _, enr = _load_baseline()
        ls = _ls_block(referee={"name": "Anthony Taylor", "id": 999})
        firing = _enrich_with_ls(
            enr, ls, gismo_referee={"name": "Michael Oliver", "_id": 123})
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V1_REFEREE_MISMATCH", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V1_REFEREE_MISMATCH")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["livescore_value"], "Anthony Taylor")
        self.assertEqual(rec["gismo_value"], "Michael Oliver")
        self.assertEqual(rec["severity"], "warn")

    def test_v2_fire_no_silent_replacement(self):
        # Home last-5 is WWDWW (zero losses); rating <=30 is gross.
        _, enr = _load_baseline()
        ls = _ls_block()
        ls["teams"]["home"]["form_rating"] = 25
        firing = _enrich_with_ls(enr, ls)
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V2_FORM_RATING_GROSS_DISAGREEMENT", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V2_FORM_RATING_GROSS_DISAGREEMENT")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["severity"], "info")

    def test_v3_fire_no_silent_replacement(self):
        _, enr = _load_baseline()
        ls = _ls_block(formation={"home": "3-5-2", "away": "4-3-3"})
        firing = _enrich_with_ls(
            enr, ls, gismo_formation={"home": "4-4-2", "away": "4-3-3"})
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V3_FORMATION_DIFFERS", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V3_FORMATION_DIFFERS")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["livescore_value"]["home"], "3-5-2")
        self.assertEqual(rec["gismo_value"]["home"], "4-4-2")

    def test_v4_fire_no_silent_replacement(self):
        _, enr = _load_baseline()
        ls = _ls_block(coverage={"lineup": True}, match_squads={})
        firing = _enrich_with_ls(enr, ls)
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V4_LINEUP_COVERAGE_MISMATCH", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V4_LINEUP_COVERAGE_MISMATCH")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["severity"], "warn")

    def test_v5_fire_no_silent_replacement(self):
        # Home table Pos 1; livescore Pos 5 (diff 4), same fetch time.
        _, enr = _load_baseline()
        ls = _ls_block()
        ls["teams"]["home"]["league_position"] = {"position": 5, "of": 12}
        firing = _enrich_with_ls(enr, ls)
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V5_LEAGUE_POSITION_DIFFERS", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V5_LEAGUE_POSITION_DIFFERS")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["livescore_value"]["home"], 5)
        self.assertEqual(rec["gismo_value"]["home"], 1)

    def test_v6_fire_no_silent_replacement(self):
        _, enr = _load_baseline()
        ls = _ls_block(scorer_comment="Salah 23'")
        firing = _enrich_with_ls(enr, ls)
        firing["match_timeline"] = {"goal_events": [
            {"scorer": "Salah", "minute": 24}]}
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V6_SCORER_COMMENT_MISMATCH", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V6_SCORER_COMMENT_MISMATCH")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["severity"], "warn")

    def test_v7_fire_no_silent_replacement(self):
        _, enr = _load_baseline()
        ls = _ls_block(live_cards={"home": 2, "away": 2, "total": 4})
        firing = _enrich_with_ls(enr, ls)
        firing["match_statistics"] = {"home": 3, "away": 2, "total": 5}
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V7_LIVE_CARDS_MISMATCH", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V7_LIVE_CARDS_MISMATCH")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["livescore_value"], 4)
        self.assertEqual(rec["gismo_value"], 5)

    def test_v8_fire_no_silent_replacement(self):
        _, enr = _load_baseline()
        ls = _ls_block(referee_averages={
            "n_matches": 4, "cards_per_game": 4.2,
            "first_half_pct": 40, "second_half_pct": 60})
        firing = _enrich_with_ls(enr, ls)
        _, fired = self._assert_no_silent_replacement(firing)
        self.assertIn("V8_REFEREE_AVERAGES_SANITY", fired["flags"])
        rec = _rec(fired["livescore_flags"], "V8_REFEREE_AVERAGES_SANITY")
        self.assertTrue(rec["fired"])
        self.assertEqual(rec["severity"], "info")


class TestNoFireCases(unittest.TestCase):
    """Agreement on both sides -> input available, flag not fired."""

    def test_v1_agree_and_name_order_normalisation(self):
        verdict, enr = _load_baseline()
        ls = _ls_block(referee={"name": "Oliver, Michael", "id": 123})
        got = _enrich_with_ls(enr, ls,
                              gismo_referee={"name": "Michael Oliver", "_id": 123})
        rec = _rec(livescore_cross_checks(verdict, got), "V1_REFEREE_MISMATCH")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v2_agree(self):
        verdict, enr = _load_baseline()
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, _ls_block())),
            "V2_FORM_RATING_GROSS_DISAGREEMENT")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v3_agree(self):
        verdict, enr = _load_baseline()
        ls = _ls_block(formation={"home": "4-4-2", "away": "4-3-3"})
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(
                enr, ls, gismo_formation={"home": "4-4-2", "away": "4-3-3"})),
            "V3_FORMATION_DIFFERS")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v4_agree(self):
        verdict, enr = _load_baseline()
        ls = _ls_block(
            coverage={"lineup": True},
            match_squads={"startinglineup": {"players": [{"name": "A"}]}})
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, ls)), "V4_LINEUP_COVERAGE_MISMATCH")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v5_within_one_place_agrees(self):
        verdict, enr = _load_baseline()
        ls = _ls_block()
        ls["teams"]["home"]["league_position"] = {"position": 2, "of": 12}
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, ls)), "V5_LEAGUE_POSITION_DIFFERS")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v5_timing_may_explain_does_not_fire(self):
        verdict, enr = _load_baseline()
        ls = _ls_block(retrieved_at="2026-12-06T08:00:00Z")
        ls["teams"]["home"]["league_position"] = {"position": 5, "of": 12}
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, ls)), "V5_LEAGUE_POSITION_DIFFERS")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])
        self.assertIn("timing", rec["detail"])

    def test_v6_agree(self):
        verdict, enr = _load_baseline()
        firing = _enrich_with_ls(enr, _ls_block(scorer_comment="Salah 23'"))
        firing["match_timeline"] = {"goal_events": [
            {"scorer": "Salah", "minute": 23}]}
        rec = _rec(livescore_cross_checks(verdict, firing),
                   "V6_SCORER_COMMENT_MISMATCH")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v7_agree(self):
        verdict, enr = _load_baseline()
        firing = _enrich_with_ls(
            enr, _ls_block(live_cards={"home": 2, "away": 3, "total": 5}))
        firing["match_statistics"] = {"home": 2, "away": 3, "total": 5}
        rec = _rec(livescore_cross_checks(verdict, firing),
                   "V7_LIVE_CARDS_MISMATCH")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])

    def test_v8_sane_averages(self):
        verdict, enr = _load_baseline()
        ls = _ls_block(referee_averages={
            "n_matches": 12, "cards_per_game": 4.2,
            "first_half_pct": 40, "second_half_pct": 60})
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, ls)), "V8_REFEREE_AVERAGES_SANITY")
        self.assertTrue(rec["input_available"])
        self.assertFalse(rec["fired"])


class TestUnavailableCases(unittest.TestCase):
    """A missing defined input records unavailable and never fires."""

    def test_v1_unavailable_when_gismo_referee_null(self):
        # Real 5 Dec state: gismo referee value is null.
        verdict, enr = _load_baseline()
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, _ls_block())),
            "V1_REFEREE_MISMATCH")
        self.assertFalse(rec["input_available"])
        self.assertFalse(rec["fired"])
        self.assertIn("gismo referee", rec["unavailable_reason"])

    def test_v3_v4_v6_v7_v8_unavailable_without_phase_b_fields(self):
        verdict, enr = _load_baseline()
        recs = livescore_cross_checks(
            verdict, _enrich_with_ls(enr, _ls_block()))
        for flag in ("V3_FORMATION_DIFFERS", "V4_LINEUP_COVERAGE_MISMATCH",
                     "V6_SCORER_COMMENT_MISMATCH", "V7_LIVE_CARDS_MISMATCH",
                     "V8_REFEREE_AVERAGES_SANITY"):
            rec = _rec(recs, flag)
            self.assertFalse(rec["input_available"], flag)
            self.assertFalse(rec["fired"], flag)

    def test_v8_each_sanity_bound_fires(self):
        verdict, enr = _load_baseline()
        cases = [
            ({"n_matches": 12, "cards_per_game": 11.0,
              "first_half_pct": 40, "second_half_pct": 60}, "cards/game"),
            ({"n_matches": 12, "cards_per_game": 4.0,
              "first_half_pct": 45, "second_half_pct": 60}, "1H%+2H%"),
        ]
        for avgs, needle in cases:
            rec = _rec(livescore_cross_checks(
                verdict, _enrich_with_ls(
                    enr, _ls_block(referee_averages=avgs))),
                "V8_REFEREE_AVERAGES_SANITY")
            self.assertTrue(rec["fired"], avgs)
            self.assertIn(needle, rec["detail"])

    def test_v4_reverse_mismatch_fires(self):
        verdict, enr = _load_baseline()
        ls = _ls_block(
            coverage={"lineup": False},
            match_squads={"startinglineup": {"players": [{"name": "A"}]}})
        rec = _rec(livescore_cross_checks(
            verdict, _enrich_with_ls(enr, ls)), "V4_LINEUP_COVERAGE_MISMATCH")
        self.assertTrue(rec["fired"])
        # Audit §9.7: the packet records lineup_coverage_mismatch.
        self.assertTrue(rec.get("lineup_coverage_mismatch"))
        self.assertTrue(rec["input_available"])

    def test_audit_board_propagates_livescore_flags(self):
        verdict, enr = _load_baseline()
        firing = _enrich_with_ls(
            enr, _ls_block(referee={"name": "Anthony Taylor", "id": 999}),
            gismo_referee={"name": "Michael Oliver", "_id": 123})
        rows = audit_board([copy.deepcopy(verdict)],
                           {_BASE_EVENT: firing})
        self.assertEqual(len(rows), 1)
        self.assertIn("V1_REFEREE_MISMATCH", rows[0]["flags"])
        self.assertEqual(len(rows[0]["livescore_flags"]), 8)
        self.assertEqual(rows[0]["market"], verdict["market"])
        self.assertEqual(rows[0]["odds"], verdict["odds"])


if __name__ == "__main__":
    unittest.main()
