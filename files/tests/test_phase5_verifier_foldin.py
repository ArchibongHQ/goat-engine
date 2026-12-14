#!/usr/bin/env python3
"""Targeted tests: Phase 5 verifier fold-in (10 Dec 2026, plan §7).

Covers the proof bar (a)-(g) at the mechanism level — fast, no board
runs (the end-to-end proof over the recorded 8/9/10 Dec boards lives
in files/phase5_proof.py, run as a script):
  (a) the mismatch bar (5.0 pts) and the fitted hard-integrity
      contract (11 Dec 2026 redesign) are the recorded constants
  (b) a deliberately changed recorded number is CONTRADICTED past
      the bar (m1_gap), never silently kept
  (c) a missing input is UNVERIFIED, never SUPPORTED (tri-state +
      leg_inputs + D10 trail)
  (d) the M1 trigger fires past the bar and the swap screens are the
      same ones (pool gate + no-drop invariant)
  (e) wiring: both daily crons call engine_selfcheck.py, never the
      deleted goal_verifier.py; the old files are gone
  (f) no-drop: assert_no_drop raises on any removed leg
  (g) C2: the four 9 Dec fixtures surface as disagreements even
      though the story was not applied on any of them

Run: PYTHONPATH=..:. python3 -m unittest test_phase5_verifier_foldin
(from files/tests). Stdlib only; synthetic verdicts throughout,
except the C2 test, which reads the recorded 9 Dec run folder
(read-only) and skips when it is absent.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

from ci_skip import load_json_file, requires_path  # noqa: E402

from engine import phase5_checks as p5  # noqa: E402
from engine.goal_verifier_evidence import resolve_lambdas  # noqa: E402
import engine_selfcheck  # noqa: E402
import slip_builder  # noqa: E402

RUNS_9DEC = "/home/hatch/workspace/daily-runs/2026-12-09"

C2_FIXTURES_9DEC = [
    ("America de Cali", "Bucaramanga"),
    ("Dimas Escazu", "Alajuelense"),
    ("Sporting FC", "Saprissa"),
    ("SS Pennarossa", "Tre Penne"),
]


def _verdict(**kw):
    v = {"eventId": "sr:match:1", "verdict": "SELECTION",
         "market": "Over/Under", "outcome": "Over 2.5",
         "specifier": "2.5", "odds": 1.90, "confidence": 70.0,
         "raw_prob": 70.0, "raw_edge": 5.0, "value_edge": 5.0}
    v.update(kw)
    return v


class TestMismatchBar(unittest.TestCase):
    """(a) the bar is 5.0 pts, recorded with its reasoning."""

    def test_bar_is_5_points(self):
        self.assertEqual(p5.MISMATCH_BAR_PTS, 5.0)
        # Fitted 11 Dec 2026 on 8/9/10/11 Dec boards; the unfitted
        # 0.25 disagreement block bar is gone.
        self.assertEqual(p5.HARD_INTEGRITY_CAP_SHARE, 0.40)
        self.assertEqual(p5.DISAGREEMENT_REPORTING_SHARE, 0.97)
        self.assertFalse(hasattr(p5, "BLOCK_DISAGREEMENT_SHARE"))

    def test_gap_below_bar_does_not_fire(self):
        fired, _detail, prob_gap, _edge, _hard = p5.m1_gap(
            _verdict(raw_prob=70.0, raw_edge=5.0),
            {"checks": {}, "rederived_prob": 66.0,
             "rederived_edge": 4.0})
        self.assertFalse(fired)
        self.assertAlmostEqual(prob_gap, 4.0)

    def test_gap_above_bar_fires(self):
        fired, detail, prob_gap, _edge, _hard = p5.m1_gap(
            _verdict(raw_prob=70.0, raw_edge=5.0),
            {"checks": {}, "rederived_prob": 60.0,
             "rederived_edge": 4.0})
        self.assertTrue(fired)
        self.assertAlmostEqual(prob_gap, 10.0)
        self.assertIn("5.0", detail)

    def test_hard_d_code_fires_even_with_small_gap(self):
        fired, _d, _pg, _eg, hard = p5.m1_gap(
            _verdict(raw_prob=70.0, raw_edge=5.0),
            {"checks": {"D2": {"status": "DISAGREE"}},
             "rederived_prob": 69.0,
             "rederived_edge": 5.0})
        self.assertTrue(fired)
        self.assertTrue(hard)


class TestHardIntegrityContract(unittest.TestCase):
    """11 Dec 2026 redesign: hard integrity blocks systemically,
    model disagreement labels only, D1 is model-based."""

    def _leg(self, i, codes, action="KEEP_LABELLED", verdict="MISMATCH"):
        return {"eventId": "sr:match:%d" % i, "verdict": verdict,
                "fixture": "A v B", "market": "M", "outcome": "Home",
                "checks": {c: {"status": "DISAGREE"} for c in codes},
                "goal_verifier": {"action": action}}

    def test_code_classes(self):
        self.assertEqual(p5.HARD_INTEGRITY_CODES,
                         ("D2", "D3", "D7", "D8"))
        for code in ("D1", "D4", "D5", "D6", "D10"):
            self.assertIn(code, p5.MODEL_LABEL_CODES)
            self.assertNotIn(code, p5.HARD_INTEGRITY_CODES)

    def test_model_disagreement_never_withholds(self):
        legs = [self._leg(i, ["D4", "D5", "D6", "D1", "D10"])
                for i in range(100)]
        summary = p5.board_integrity_summary(
            legs, [l["eventId"] for l in legs])
        self.assertEqual(summary["disagreement_share_selections"], 1.0)
        self.assertEqual(summary["model_label_counts"]["D6"], 100)
        withhold, _ = p5.hard_block_decision(summary)
        self.assertFalse(withhold)

    def test_isolated_hard_leg_labels_not_withholds(self):
        legs = [self._leg(0, ["D8"])] + [
            self._leg(i + 1, [], action="KEEP", verdict="AGREE")
            for i in range(99)]
        summary = p5.board_integrity_summary(
            legs, [l["eventId"] for l in legs])
        self.assertEqual(len(summary["unrepaired_hard_legs"]), 1)
        withhold, _ = p5.hard_block_decision(summary)
        self.assertFalse(withhold)

    def test_systemic_hard_withholds_and_names_legs(self):
        legs = [self._leg(i, ["D7"]) for i in range(60)] + [
            self._leg(100 + i, [], action="KEEP", verdict="AGREE")
            for i in range(40)]
        summary = p5.board_integrity_summary(
            legs, [l["eventId"] for l in legs])
        withhold, reason = p5.hard_block_decision(summary)
        self.assertTrue(withhold)
        self.assertIn("sr:match:0", reason)
        self.assertIn("D7", reason)

    def test_shipping_hard_leg_withholds_at_any_share(self):
        legs = [self._leg(0, ["D2"], action="KEEP")] + [
            self._leg(i + 1, [], action="KEEP", verdict="AGREE")
            for i in range(99)]
        summary = p5.board_integrity_summary(
            legs, [l["eventId"] for l in legs])
        withhold, reason = p5.hard_block_decision(summary)
        self.assertTrue(withhold)
        self.assertIn("unlabelled", reason)

    def test_swapped_hard_leg_is_repaired(self):
        legs = [self._leg(i, ["D8"], action="SWAP") for i in range(60)]
        legs += [self._leg(100 + i, [], action="KEEP", verdict="AGREE")
                 for i in range(40)]
        summary = p5.board_integrity_summary(
            legs, [l["eventId"] for l in legs])
        self.assertEqual(summary["unrepaired_hard_legs"], [])
        withhold, _ = p5.hard_block_decision(summary)
        self.assertFalse(withhold)

    def test_selections_denominator_excludes_no_bets(self):
        legs = [self._leg(i, ["D6"]) for i in range(50)]
        summary = p5.board_integrity_summary(
            legs, [l["eventId"] for l in legs[:50]])
        self.assertEqual(summary["selections"], 50)
        self.assertEqual(summary["code_shares"]["D6"], 1.0)


class TestTriStateAndInputs(unittest.TestCase):
    """(c) missing input is a flag, never a pass."""

    def test_tri_state(self):
        self.assertEqual(p5.tri_state("AGREE"), "SUPPORTED")
        self.assertEqual(p5.tri_state("MISMATCH"), "CONTRADICTED")
        for v in ("UNVERIFIABLE", "NO_BET", "SKIPPED", None, "???"):
            self.assertEqual(p5.tri_state(v), "UNVERIFIED", v)

    def test_missing_enrichment_record_is_named(self):
        used, missing = p5.leg_inputs(
            _verdict(), {"eventId": "sr:match:1"}, None, None, None)
        self.assertIn("enrichment_record", missing)
        self.assertIn("news_rows", missing)
        self.assertIn("sources_used", missing)
        self.assertNotIn("enrichment_record", used)

    def test_present_inputs_are_used_not_missing(self):
        record = {"news": {"total_rows": 2}, "sources_used": ["fotmob"]}
        used, missing = p5.leg_inputs(
            _verdict(), {"eventId": "sr:match:1"}, record,
            {"sr:match:1": {}}, {"market": "Over/Under"})
        self.assertIn("enrichment_record", used)
        self.assertIn("news_rows", used)
        self.assertIn("sources_used", used)
        self.assertIn("consensus", used)
        self.assertIn("story_pick", used)
        self.assertEqual(missing, [])


class TestFix1RawOnly(unittest.TestCase):
    """Fix 1: re-derive from raw inputs, never the engine's claims."""

    def test_raw_only_verdict_strips_claim_fields(self):
        v = _verdict(previews_found=10, sources_checked=8,
                     second_source="x", web_fact_confirmed=True)
        raw = p5.raw_only_verdict(v, {"news": {"home": {"rows": []},
                                          "away": {"rows": []}}})
        for field in ("previews_found", "sources_checked",
                      "second_source"):
            self.assertNotIn(field, raw)
        # The web-fact claim is replaced by the raw-derived one.
        self.assertIs(raw["web_fact_confirmed"], False)
        # The comparison targets survive.
        self.assertEqual(raw["raw_prob"], 70.0)
        self.assertEqual(raw["market"], "Over/Under")

    def test_trusted_pair_used_when_inversion_available(self):
        # Rationale cites a pair, no lambda_total: the inversion
        # cannot run, so the pair is the only source.
        v = _verdict(rationale="Model lambda H 1.8 / A 1.2, xG 1.9-1.1.")
        lam_h, lam_a, total, _src, _fl = resolve_lambdas(
            v, trust_cited_pair=True)
        self.assertEqual((lam_h, lam_a, total), (1.8, 1.2, 3.0))

    def test_untrusted_pair_is_unverifiable(self):
        v = _verdict(rationale="Model lambda H 1.8 / A 1.2, xG 1.9-1.1.")
        lam_h, lam_a, total, src, flags = resolve_lambdas(
            v, trust_cited_pair=False)
        self.assertIsNone(lam_h)
        self.assertIsNone(lam_a)
        self.assertIsNone(total)
        self.assertIn("no trusted lambda", src)
        self.assertIn("LAMBDA_NO_SOURCE", flags)


class TestFix4D10Trail(unittest.TestCase):
    """Fix 4: D10 from the raw trail, never the verdict's field."""

    def test_no_record_is_cannot_derive(self):
        status, _detail = p5.d10_evidence_trail(None)
        self.assertEqual(status, "CANNOT_DERIVE")

    def test_short_trail_disagrees(self):
        record = {"sources_used": ["fotmob"],
                  "news": {"home": {"rows": []}, "away": {"rows": []}}}
        # thin-data legs need a 10-source trail; one source disagrees.
        status, detail = p5.d10_evidence_trail(record, thin=True)
        self.assertEqual(status, "DISAGREE")
        self.assertIn("1", detail)

    def test_full_trail_agrees(self):
        rows = [{"source": "s%d" % i, "fetched_at": "2026-12-09T00:00:00Z"}
                for i in range(6)]
        record = {"sources_used": ["a", "b", "c", "d", "e"],
                  "news": {"home": {"rows": rows},
                           "away": {"rows": rows[:5]}}}
        status, _detail = p5.d10_evidence_trail(record)
        self.assertEqual(status, "AGREE")


class TestCheckBlockAccessor(unittest.TestCase):
    """Readers go through the facade's accessor, not a field guess."""

    def test_prefers_engine_selfcheck_block(self):
        v = {"engine_selfcheck": {"outcome": "SUPPORTED"},
             "goal_verifier": {"action": "KEEP"}}
        self.assertEqual(
            engine_selfcheck.verdict_check_block(v)["outcome"],
            "SUPPORTED")

    def test_falls_back_to_goal_verifier_block(self):
        v = {"goal_verifier": {"action": "KEEP"}}
        self.assertEqual(
            engine_selfcheck.verdict_check_block(v)["action"], "KEEP")

    def test_non_dict_is_none(self):
        self.assertIsNone(engine_selfcheck.verdict_check_block(None))
        self.assertIsNone(engine_selfcheck.verdict_check_block([]))


class TestEligibilityVeto(unittest.TestCase):
    """Slip eligibility consults the self-check (D-03/D-04)."""

    def _cfg(self):
        return slip_builder.load_config(
            os.path.join(FILES, "slips_config.json"))

    def test_contradicted_keep_is_eligible_without_hard_trigger(self):
        v = _verdict()
        v["goal_verifier"] = {"action": "KEEP",
                              "evidence_audit": {"verdict": "SUPPORTED"}}
        v["engine_selfcheck"] = {"outcome": "CONTRADICTED",
                                 "missing_inputs": [],
                                 "m1_trigger": {"fired": True},
                                 "c2_disagreement": False}
        # F-305: self-check CONTRADICTED without a hard (M1)
        # goal_verifier trigger is labelled-but-eligible; the
        # m1_trigger flag alone is model disagreement (11 Dec:
        # GOAL_STORY legs carried it and shipped labelled).
        eligible, reason = slip_builder.eligibility(v, self._cfg())
        self.assertTrue(eligible, reason)

    def test_contradicted_swap_is_not_vetoed_by_this_rule(self):
        # A swapped leg's self-check outcome judges the ORIGINAL pick;
        # the veto only fires on KEEP. (Whether the swap itself ships
        # is decided by the swap-target audit, not here.)
        v = _verdict()
        v["goal_verifier"] = {"action": "SWAP",
                              "evidence_audit": {"verdict": "SUPPORTED"},
                              "swap_target_audit": {
                                  "verdict": "SUPPORTED"}}
        v["engine_selfcheck"] = {"outcome": "CONTRADICTED",
                                 "missing_inputs": [],
                                 "m1_trigger": {"fired": True},
                                 "c2_disagreement": False}
        eligible, reason = slip_builder.eligibility(v, self._cfg())
        self.assertNotEqual(reason, "selfcheck_contradicted")

    def test_old_board_without_selfcheck_block_is_unaffected(self):
        v = _verdict()
        v["goal_verifier"] = {"action": "KEEP",
                              "evidence_audit": {"verdict": "SUPPORTED"}}
        eligible, _reason = slip_builder.eligibility(v, self._cfg())
        self.assertTrue(eligible)


class TestNoDrop(unittest.TestCase):
    """(f) D-04: swaps, corrections, labels only — never a drop."""

    def test_equal_sets_pass(self):
        p5.assert_no_drop(["a", "b"], ["b", "a"])

    def test_dropped_leg_raises(self):
        with self.assertRaises(ValueError) as caught:
            p5.assert_no_drop(["a", "b", "c"], ["a", "c"])
        self.assertIn("b", str(caught.exception))

    def test_added_leg_is_not_a_drop(self):
        # Adding is not removing; the invariant only forbids drops.
        p5.assert_no_drop(["a"], ["a", "b"])


class TestVerifyBookedCodes(unittest.TestCase):
    """Post-booking verification: codes match the board, offline."""

    def _run_dir(self, slips, codes, verdicts):
        d = tempfile.mkdtemp(prefix="phase5-vbc-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, "codes.json"), "w") as f:
            json.dump({"codes": codes, "slips": slips}, f)
        with open(os.path.join(d, "slips.json"), "w") as f:
            json.dump({"slips": slips}, f)
        with open(os.path.join(d, "verdicts.json"), "w") as f:
            json.dump(verdicts, f)
        return d

    def test_matching_board_passes(self):
        slips = [{"category": "3 odds", "display_name": "3 odds",
                  "code": "ABC123", "legs": 1, "combined_odds": 3.0}]
        codes = {"3 odds": "ABC123"}
        verdicts = [{"eventId": "sr:match:1", "market": "Over/Under",
                     "outcome": "Over 2.5"}]
        slips[0]["legs"] = [{"eventId": "sr:match:1",
                             "market": "Over/Under",
                             "outcome": "Over 2.5"}]
        d = self._run_dir(slips, codes, verdicts)
        ok, problems, detail = engine_selfcheck.verify_booked_codes(
            d, "2026-12-09")
        self.assertTrue(ok, problems)
        self.assertEqual(detail["problems"], 0)

    def test_dropped_leg_fails(self):
        slips = [{"category": "3 odds", "display_name": "3 odds",
                  "code": "ABC123",
                  "legs": [{"eventId": "sr:match:99",
                            "market": "Over/Under",
                            "outcome": "Over 2.5"}]}]
        codes = {"3 odds": "ABC123"}
        verdicts = [{"eventId": "sr:match:1", "market": "Over/Under",
                     "outcome": "Over 2.5"}]
        d = self._run_dir(slips, codes, verdicts)
        ok, problems, _detail = engine_selfcheck.verify_booked_codes(
            d, "2026-12-09")
        self.assertFalse(ok)
        self.assertTrue(any("sr:match:99" in p for p in problems))


class TestWiring(unittest.TestCase):
    """(e) nothing left calling a deleted verifier file."""

    def test_crons_call_the_facade(self):
        for cron, want in (
                ("crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
                 "--verifier engine_selfcheck_result_<date>.json"),
                ("crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
                 "--verifier early_engine_selfcheck_result_<date>.json")):
            with open(os.path.join(REPO, cron), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("engine_selfcheck.py", text, cron)
            self.assertNotIn("goal_verifier.py", text, cron)
            self.assertIn(want, text, cron)

    def test_old_verifier_files_are_gone(self):
        for name in ("goal_verifier.py", "goal_verifier_evidence.py",
                     "goal_verifier_story.py", "goat_verifier.py",
                     "goat_verifier_market_model.py", "goat_verifier_p8.py",
                     "goat_verifier_poolweight.py",
                     "goat_verifier_rederive.py", "goat_verifier_swap.py",
                     "goat_verifier_void.py", "goat_verifier_withheld.py"):
            self.assertFalse(os.path.exists(os.path.join(FILES, name)),
                             name)
        self.assertTrue(os.path.exists(
            os.path.join(FILES, "engine_selfcheck.py")))
        self.assertTrue(os.path.exists(
            os.path.join(FILES, "engine", "goal_verifier.py")))


class TestC2Surfacing(unittest.TestCase):
    """(g) the four 9 Dec fixtures surface even unapplied."""

    @requires_path(os.path.join(RUNS_9DEC, "verdicts.json"),
                   os.path.join(RUNS_9DEC, "story_verdicts.json"),
                   os.path.join(RUNS_9DEC, "events.json"))
    def test_four_unapplied_fixtures_surface(self):
        from engine.phase5_checks import surface_c2_disagreements
        board = load_json_file(
            os.path.join(RUNS_9DEC, "verdicts.json"))["verdicts"]
        story_doc = load_json_file(
            os.path.join(RUNS_9DEC, "story_verdicts.json"))
        found = surface_c2_disagreements(board, story_doc)
        found_ids = {d["eventId"] for d in found}
        events_doc = load_json_file(
            os.path.join(RUNS_9DEC, "events.json"))
        events_list = (events_doc if isinstance(events_doc, list)
                       else list(events_doc.values()))
        for home, away in C2_FIXTURES_9DEC:
            eid = None
            for ev in events_list:
                if not isinstance(ev, dict):
                    continue
                if home.lower() in (ev.get("home") or "").lower() \
                        and away.lower() in (ev.get("away") or "").lower():
                    eid = ev.get("eventId")
                    break
            self.assertIsNotNone(eid, "%s v %s" % (home, away))
            self.assertIn(eid, found_ids,
                          "%s v %s (%s) not surfaced" % (home, away, eid))


if __name__ == "__main__":
    unittest.main()
