"""Phase 0 wiring tests, Slice C side (19 Dec 2026).

Booker refuse_if_withheld, manifest union, Slip Score config
reader with drift guard, and Slice A ranking inside eligibility
with gate-set false winning. Fixture data only, no booking, no
network.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)
from manifest_fixture import write_fresh_manifest  # noqa: E402

BOOKING = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)
# Lane702 c4 fixture head: a named constant passed by keyword,
# never read back from the suite record it is compared with.
EXPECTED_HEAD = "d" * 40


def leg(i, conf=80.0, odds=1.50, **kw):
    ko = BOOKING + timedelta(minutes=180)
    base = {
        "eventId": "sr:match:%d" % (2000 + i),
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": ko.isoformat(),
        "verdict": "SELECTION", "market": "Over/Under",
        "outcome": "Over 2.5", "market_family": "totals",
        "market_id": "18", "specifier": "total=2.5", "odds": odds,
        "confidence": conf, "c_hat": conf, "raw_prob": conf,
        "ev_value": round(conf * odds - 100.0, 2),
        "lb_ev": 0.05, "lb_chance": round(1.05 / odds, 4),
        "lb_basis": "push_included", "p_push": 0.0,
        "implied_prob": round(100.0 / odds, 2),
        "value_edge": round(conf - 100.0 / odds, 2),
        "combined_score": 60.0 + conf / 10.0,
        "thin_data": False, "early_pass_done": False,
        "data_tier": "Full", "odds_age_hours": 1.0,
        "story_pick": {"market": "Over/Under",
                       "outcome": "Over 2.5"},
        "story_disagrees": False,
        "score_breakdown": {"edge": 55.0, "confidence": conf,
                            "data": 70, "total": 60.0},
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "agreement": {"agree": True},
            "evidence_audit": {"verdict": "SUPPORTED",
                               "audited_market": "Over/Under",
                               "audited_specifier": "total=2.5",
                               "audited_outcome": "Over 2.5",
                               "audited_odds": odds},
            "reason": "NONE: synthetic", "swap": None,
            "swap_target_audit": None},
    }
    base.update(kw)
    return base


class BookerRefuseIfWithheld(unittest.TestCase):
    def setUp(self):
        import book_slips_api
        self.bsa = book_slips_api
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        with open(os.path.join(self.tmp.name, "slips.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"slips": []}, fh)

    def _gate(self, text):
        with open(os.path.join(self.tmp.name, "release_gate.json"),
                  "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_refuses_withheld_board(self):
        self._gate('{"passed": true}')
        with open(os.path.join(self.tmp.name,
                               "withheld_release_gate.txt"), "w",
                  encoding="utf-8") as fh:
            fh.write("WITHHELD")
        with self.assertRaises(SystemExit) as ctx:
            self.bsa.refuse_if_withheld(
                self.tmp.name, expected_head=EXPECTED_HEAD)
        self.assertEqual(ctx.exception.code, 2)

    def test_refuses_failed_gate_record(self):
        self._gate('{"passed": false}')
        with self.assertRaises(SystemExit) as ctx:
            self.bsa.refuse_if_withheld(
                self.tmp.name, expected_head=EXPECTED_HEAD)
        self.assertEqual(ctx.exception.code, 2)

    def test_refuses_missing_gate_record(self):
        with self.assertRaises(SystemExit) as ctx:
            self.bsa.refuse_if_withheld(
                self.tmp.name, expected_head=EXPECTED_HEAD)
        self.assertEqual(ctx.exception.code, 2)

    def test_refuses_corrupt_gate_record(self):
        self._gate("{broken")
        with self.assertRaises(SystemExit) as ctx:
            self.bsa.refuse_if_withheld(
                self.tmp.name, expected_head=EXPECTED_HEAD)
        self.assertEqual(ctx.exception.code, 2)

    def test_passed_board_allowed(self):
        # 25 Dec 2026 composition rule: a release pass alone is
        # diagnostic, never booking permission. The board is
        # allowed only when validator, Arbiter verification,
        # checklist, exact-head suite and release gate all pass
        # on one generation identity.
        import hashlib
        gen = "board-wiring-c-gen"
        run = self.tmp.name

        def write(name, doc):
            with open(os.path.join(run, name), "w",
                      encoding="utf-8") as fh:
                json.dump(doc, fh)

        def sha(name):
            with open(os.path.join(run, name), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()

        leg = {"eventId": "sr:match:1", "home": "Home FC",
               "away": "Away FC",
               "kickoff_wat": "2026-12-25T18:00",
               "market": "Over/Under", "specifier": "total=2.5",
               "outcome": "Over 2.5", "market_id": "18",
               "bookAs": {"market_name": "Over/Under",
                          "specifier": "total=2.5",
                          "selection_desc": "Over 2.5"},
               "odds": 1.9}
        write("verdicts.json",
              {"generation_id": gen,
               "verdicts": [dict(leg, verdict="SELECTION")]})
        write("slips.json",
              {"generation_id": gen,
               "slips": [{"category": "three_odds",
                          "name": "3.15 odds",
                          "legs": [leg]}]})
        import board_generation
        fingerprint = \
            board_generation.board_content_fingerprint_files(run)
        self._gate(json.dumps(
            {"passed": True, "withheld": False,
             "generation_id": gen,
             "board_content_fingerprint": fingerprint,
             "checks": {"board_content": {"passed": True,
                                           "failures": []}}}))
        with open(os.path.join(FILES, "run_checklist.json"),
                  encoding="utf-8") as fh:
            _template = json.load(fh)
        _pending = {"book-buffer", "book-live", "book-verify",
                    "postbook-quality", "rep-deliver",
                    "wa-deliver"}
        _items = [{
            "id": item["id"], "blocking": item["blocking"],
            "status": ("PENDING" if item["id"] in _pending
                       else "PASS"),
            "evidence": "fixture evidence",
        } for item in _template["items"]]
        _summary = {"PASS": 0, "FAIL": 0, "WARN": 0,
                    "N/A": 0, "PENDING": 0}
        for _item in _items:
            _summary[_item["status"]] += 1
        write("checklist_prebooking.json", {
            "generation_id": gen,
            "board_content_fingerprint": fingerprint,
            "validator_exit": 0,
            "verifier_exit": 0, "verifier_result": "PASS",
            "checklist_pass": "pre-booking",
            "final_gate": {"final": True,
                           "pass": "pre-booking",
                           "blocked": False,
                           "nonblocking_fails": [],
                           "ship_with_fail_reason": None},
            "board_fingerprint": {
                "verdicts": {"file": "verdicts.json",
                             "sha256": sha("verdicts.json")},
                "slips": {"file": "slips.json",
                          "sha256": sha("slips.json")}},
            "summary": _summary,
            "items": _items})
        write("arbiter_record.json", {
            "generation_id": gen, "withheld": False,
            "board_content_fingerprint": fingerprint,
            "booking_allowed": True,
            "summary": {
                "judge_present_class_census": {
                    "schema": "arbiter-judge-present-class-census-v2",
                    "present_classes": [],
                    "distinct_decided_fixtures": 0,
                    "model_decided": 0, "minimum_three_met": False,
                    "degraded": 0, "uncovered_names": [],
                    "gap_class": "no_present_classes",
                    "ruling_coverable": False,
                    "non_audit_present_class_proof_met": False}},
            "board_verification": {
                "ok": True, "withheld": False,
                "booking_allowed": True, "failures": []}})
        write("suite_result.json", {
            "generation_id": gen, "status": "PASS",
            "board_content_fingerprint": fingerprint,
            "exit_code": 0, "repo_head": EXPECTED_HEAD,
            "run_date": os.path.basename(run),
            "result_line": "OK (skipped=33)",
            "log_completed_at_utc":
                datetime.now(timezone.utc).isoformat(),
            "recorded_at_utc":
                datetime.now(timezone.utc).isoformat()})
        # Lane 269: manifest.json is a governing record, fresh
        # beside the slips it describes.
        write_fresh_manifest(run)
        self.assertIsNone(self.bsa.refuse_if_withheld(
            run, expected_head=EXPECTED_HEAD))

    def test_release_pass_alone_refused(self):
        # The 25 Dec 2026 incident shape in miniature: release
        # passed, every governing record beside it absent.
        self._gate('{"passed": true, "withheld": false}')
        with self.assertRaises(SystemExit) as ctx:
            self.bsa.refuse_if_withheld(
                self.tmp.name, expected_head=EXPECTED_HEAD)
        self.assertEqual(ctx.exception.code, 2)


class ManifestUnion(unittest.TestCase):
    def test_manifest_union_complete(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            closure = json.load(fh)["import_closure"]
        self.assertEqual(len(closure), len(set(closure)))
        for name in ("release_gates.py", "gate_config.json",
                     "board_presentation.py", "slip_contract.py",
                     "book_main_slips.py", "one_engine.py"):
            self.assertEqual(closure.count(name), 1, name)
            self.assertTrue(
                os.path.exists(os.path.join(FILES, name)), name)

    def test_manifest_arms_gate(self):
        import slip_contract as sc
        self.assertTrue(sc._release_gates_is_required())


class SlipScoreConfigReader(unittest.TestCase):
    def setUp(self):
        import slip_contract as sc
        self.sc = sc
        self.cfg = sc._release_gates.load_config()

    def test_reads_config_weights(self):
        one = leg(0, conf=72.0, odds=1.48, odds_age_hours=0.5)
        base = self.sc.compute_slip_score(
            copy.deepcopy(one), booking_time=BOOKING,
            gate_cfg=copy.deepcopy(self.cfg))
        changed = copy.deepcopy(self.cfg)
        changed["slip_score"]["weights"]["probability"] = 50
        changed["slip_score"]["weights"]["headline_ev"] = 15
        moved = self.sc.compute_slip_score(
            copy.deepcopy(one), booking_time=BOOKING,
            gate_cfg=changed)
        self.assertNotAlmostEqual(base["score"], moved["score"],
                                  places=6)
        self.assertGreater(moved["parts"]["P"], base["parts"]["P"])

    def test_missing_weight_key_raises(self):
        bad = copy.deepcopy(self.cfg)
        del bad["slip_score"]["weights"]["story_alignment"]
        with self.assertRaises(self.sc.SlipContractError):
            self.sc.compute_slip_score(
                leg(0), booking_time=BOOKING, gate_cfg=bad)

    def test_weights_must_sum_100(self):
        bad = copy.deepcopy(self.cfg)
        bad["slip_score"]["weights"]["probability"] = 39
        with self.assertRaises(self.sc.SlipContractError):
            self.sc.compute_slip_score(
                leg(0), booking_time=BOOKING, gate_cfg=bad)

    def test_version_and_provisional_from_config(self):
        changed = copy.deepcopy(self.cfg)
        changed["slip_score"]["version"] = "slip_score_v9.9"
        changed["slip_score"]["provisional"] = False
        out = self.sc.compute_slip_score(
            leg(0), booking_time=BOOKING, gate_cfg=changed)
        self.assertEqual(out["version"], "slip_score_v9.9")
        self.assertIs(out["weights_provisional_pending_approval"],
                      False)

    def test_no_fallback_constants(self):
        with open(os.path.join(FILES, "slip_contract.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("SLIP_SCORE_WEIGHTS", src)
        self.assertNotIn("SLIP_SCORE_VERSION", src)
        self.assertNotIn("_TIER_VALUES", src)


class RankingFalseWins(unittest.TestCase):
    def setUp(self):
        import slip_builder
        self.sb = slip_builder

    def _scored(self, i, score, **kw):
        one = leg(i, **kw)
        one["published_score"] = {"score": score}
        one["one_engine"] = {"published_score": {"score": score}}
        return one

    def test_gate_false_drops_out_of_ranked_pool(self):
        high = self._scored(0, 99.0, slip_eligible=False)
        low = self._scored(1, 10.0)
        ranked, dropped = self.sb._ranked_eligible(
            [high, low], [])
        self.assertEqual([v["eventId"] for v in ranked],
                         [low["eventId"]])
        self.assertEqual(dropped, 1)
        self.assertIs(high["slip_eligible"], False)
        self.assertIs(low["slip_eligible"], True)

    def test_ranking_orders_by_published_score_stable(self):
        a = self._scored(0, 50.0)
        b = self._scored(1, 90.0)
        c = self._scored(2, 90.0)
        ranked, dropped = self.sb._ranked_eligible([a, b, c], [])
        self.assertEqual([v["eventId"] for v in ranked],
                         [b["eventId"], c["eventId"], a["eventId"]])
        self.assertEqual(dropped, 0)

    def test_ineligible_stamped_false_top_and_nested(self):
        one = self._scored(0, 99.0)
        ranked, _dropped = self.sb._ranked_eligible(
            [], [(one, "thin_data")])
        self.assertEqual(ranked, [])
        self.assertIs(one["slip_eligible"], False)
        self.assertIs(one["one_engine"]["slip_eligible"], False)

    def test_own_stale_false_does_not_block_rebuild(self):
        one = self._scored(0, 50.0, slip_eligible=False)
        one["one_engine"]["slip_eligible_basis"] = "slip_builder"
        ranked, dropped = self.sb._ranked_eligible([one], [])
        self.assertEqual(len(ranked), 1)
        self.assertEqual(dropped, 0)


class GateFalseAllPools(unittest.TestCase):
    """Residual bypass: totals and Tier 1 read verdicts directly,
    bypassing ranked_eligible, so a gate-set false leg could enter
    there, and in refill/alternative pools. False wins everywhere;
    a false the builder stamped itself (contract ineligibility)
    keeps the deliberately broader totals sourcing."""

    def setUp(self):
        import slip_builder
        self.sb = slip_builder
        self.cfg = slip_builder.load_config()

    def _totals_leg(self, i, **kw):
        v = leg(i, **kw)
        v["evaluated_families"] = {"totals": {"best_line": {
            "market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "total=1.5", "market_id": "18",
            "odds": 1.30, "raw_prob": 85.0,
            "combined_score": 80.0, "confidence": 85.0,
            "value_edge": 5.0}}}
        v["goal_verifier"]["agreement"] = {
            "agree": True,
            "story_pick": {"market": "Over/Under",
                           "outcome": "Over 1.5"}}
        return v

    def test_totals_pool_excludes_gate_false(self):
        bad = self._totals_leg(0, conf=95.0, slip_eligible=False)
        good = self._totals_leg(1, conf=80.0)
        own = self._totals_leg(2, conf=70.0, slip_eligible=False)
        own["one_engine"] = {"slip_eligible": False,
                             "slip_eligible_basis": "slip_builder"}
        cat = {"name": "three_odds", "rank_key": "combined_score",
               "build": {"target": 1.6, "cap": 40}}
        legs, qualified, _short, notes = \
            self.sb._build_totals_best_line(
                cat, [bad, good, own], self.cfg)
        ids = [l["eventId"] for l in legs]
        self.assertNotIn(bad["eventId"], ids)
        self.assertEqual(ids, [good["eventId"], own["eventId"]])
        self.assertEqual(qualified, 2)
        self.assertIn("gate_false_slip_ineligible=1",
                      " ".join(notes))

    def test_tier1_pool_excludes_gate_false(self):
        bad = leg(0, slip_eligible=False)
        good = leg(1)
        _rated, ranked, reasons, _notes, _by_id = \
            self.sb._tier1_rate_board(
                [bad, good], [], {}, {}, None, {})
        self.assertEqual(ranked, [])
        self.assertEqual(
            reasons.get("gate_false_slip_ineligible"), 1)
        self.assertEqual(reasons.get("no_event_packet"), 1)

    def test_refill_and_alternative_pools_exclude_gate_false(self):
        bad = leg(0, conf=95.0, slip_eligible=False)
        good = leg(1, conf=80.0)
        ext = self.sb._extension_candidates(
            [bad, good], [], self.cfg)
        self.assertEqual([v["eventId"] for v in ext],
                         [good["eventId"]])
        cat = [c for c in self.cfg["categories"]
               if c["name"] == "steady_5"][0]
        pool = self.sb.category_pool(
            cat, [bad, good], [bad, good], self.cfg)
        self.assertEqual([v["eventId"] for v in pool],
                         [good["eventId"]])
        ok, reasons = self.sb.slip_admission(
            bad, self.cfg, "steady_5")
        self.assertFalse(ok)
        self.assertIn("gate_false_slip_ineligible", reasons)

    def test_contract_pool_excludes_gate_false(self):
        import slip_contract as sc
        bad = leg(0, conf=95.0, slip_eligible=False)
        self.assertEqual(
            sc.leg_contract_reason("steady_5", bad),
            "gate_false_slip_ineligible")


if __name__ == "__main__":
    unittest.main()
