#!/usr/bin/env python3
"""Slice D (19 Dec 2026): versioned gate config, exact leg
reconciliation, audit hard-block, implausible-claim quarantine,
release gates with a WITHHELD page, and calibration metrics.

Q4 note: stale and NOT_SUPPORTED hard-block everywhere, Lottery
included. Test-change-reason, lane 197 on 25 Dec 2026:
UNVERIFIABLE on its own is now a printed label and ranking
penalty on every slip, never watchlist only, because the label
alone emptied both three odds slips that morning.
This agrees with test_b3_not_supported_lottery.py, which already
blocks NOT_SUPPORTED on the Lottery ticket; nothing there is
superseded. These tests add the stale and UNVERIFIABLE halves.
"""
import json
import os
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import release_gates as rg  # noqa: E402


def card(i=1, **kw):
    v = {
        "eventId": "sr:match:940000%02d" % i,
        "market": "Over/Under", "specifier": "total=2.5",
        "outcome": "Over 2.5", "odds": 1.80,
        "raw_prob": 62.0, "confidence": 60.0,
        "implied_prob": 55.6, "lb_ev": 0.02, "p_push": 0.0,
        "kickoff_wat": "2026-12-19 20:00:00+01:00",
        "odds_age_hours": 1.0, "thin_data": False,
        "goal_verifier": {"action": "KEEP", "evidence_audit": {
            "verdict": "SUPPORTED",
            "audited_market": "Over/Under",
            "audited_specifier": "total=2.5",
            "audited_outcome": "Over 2.5", "audited_odds": 1.80}},
    }
    v.update(kw)
    return v


def board(cards, slips):
    return {"cards": cards, "slips": slips,
            "booking_time": "2026-12-19 12:00:00+01:00"}


class TestConfig(unittest.TestCase):
    def test_approved_values_and_hash(self):
        cfg = rg.load_config()
        t = cfg["thresholds"]
        # Test change reason, 23 Dec 2026: buffer aligned to the
        # delivered board booker at thirty minutes, config 1.5.0.
        self.assertEqual(t["bookable_buffer_minutes"], 30)
        self.assertEqual(t["odds_age_slip_reprice_hours"], 4)
        self.assertEqual(t["clean_lb_ev_floor"], -0.218)
        self.assertTrue(t["lottery_below_clean_floor"])
        self.assertEqual(t["bind_drift_max_fraction"], 0.25)
        self.assertEqual(t["coherence_max_points"], 25)
        self.assertEqual(t["max_legs_per_slip"], 50)
        self.assertTrue(t["never_under"] and t["never_gg_no"])
        self.assertTrue(cfg["changelog"])
        h = rg.config_hash(cfg)
        self.assertEqual(len(h), 64)
        self.assertIn(h[:12], rg.board_config_line(cfg))
        changed = json.loads(json.dumps(cfg))
        changed["thresholds"]["max_legs_per_slip"] = 49
        self.assertNotEqual(rg.config_hash(changed), h)


class TestReconciliation(unittest.TestCase):
    def test_exact_match_passes(self):
        c = card()
        self.assertEqual(rg.reconcile_leg(c, dict(c)), [])

    def test_specifier_or_odds_or_prob_mismatch_withholds(self):
        c = card()
        for bad in (card(specifier="total=3.5"), card(odds=1.90),
                    card(confidence=55.0),
                    card(outcome="Over 3.5")):
            self.assertTrue(rg.reconcile_leg(c, bad), bad)


class TestAuditDisposition(unittest.TestCase):
    def test_fresh_supported_ok(self):
        self.assertEqual(rg.audit_disposition(card())["status"], "ok")

    def test_not_supported_hard_block_including_lottery(self):
        c = card()
        c["goal_verifier"]["evidence_audit"]["verdict"] = \
            "NOT_SUPPORTED"
        self.assertEqual(rg.audit_disposition(c)["status"],
                         "hard_block")
        self.assertIn("audit_not_supported",
                      rg.slip_leg_violations("lottery_ticket", c))

    def test_stale_hard_block(self):
        c = card()
        c["goal_verifier"]["evidence_audit"]["audited_odds"] = 1.70
        d = rg.audit_disposition(c)
        self.assertEqual(d["status"], "hard_block")
        self.assertIn("audit_stale", d["reasons"])
        self.assertIn("audit_stale",
                      rg.slip_leg_violations("lottery_ticket", c))

    def test_unverifiable_labelled_on_every_slip(self):
        # Test-change-reason, lane 197 on 25 Dec 2026: the
        # label alone fenced the fifth qualified three odds
        # leg and emptied the slip. It now prints and penalty
        # ranks on clean slips and Lottery alike, and no
        # category reads it as a violation.
        c = card()
        c["goal_verifier"]["evidence_audit"]["verdict"] = \
            "UNVERIFIABLE"
        disp = rg.audit_disposition(c)
        self.assertEqual(disp["status"], "ok")
        self.assertEqual(disp["reasons"], ["audit_unverifiable"])
        for name in ("steady_2", "three_odds",
                     "three_odds_enhanced", "lottery_ticket"):
            self.assertNotIn(
                "audit_unverifiable",
                rg.slip_leg_violations(name, c), name)

    def test_missing_audit_watchlist(self):
        c = card(goal_verifier={})
        self.assertEqual(rg.audit_disposition(c)["status"],
                         "watchlist")


class TestQuarantine(unittest.TestCase):
    def test_implausible_edge_quarantined(self):
        c = card(odds=250.0, confidence=60.0, raw_prob=62.0,
                 implied_prob=0.4)
        q = rg.quarantine_check(c)
        self.assertTrue(q["quarantined"])
        self.assertFalse(q["publishable"])
        self.assertIn("quarantined",
                      rg.slip_leg_violations("lottery_ticket", c))

    def test_long_odds_alone_not_quarantined(self):
        # No odds ceiling: a consistent long price is fine.
        c = card(odds=20.0, confidence=6.0, raw_prob=6.5,
                 implied_prob=5.0, lb_ev=-0.1)
        self.assertFalse(rg.quarantine_check(c)["quarantined"])

    def test_rederivation_mismatch_and_manual_review(self):
        c = card(recomputed_prob=40.0)
        q = rg.quarantine_check(c)
        self.assertTrue(q["quarantined"])
        c["manual_review_approved"] = True
        self.assertTrue(rg.quarantine_check(c)["publishable"])


class TestReleaseGate(unittest.TestCase):
    def test_clean_board_passes(self):
        c = card()
        r = rg.release_gate(board([c], {"steady_2": {"legs": [c]}}))
        self.assertTrue(r["passed"], r)
        self.assertIn("config_hash", r)

    def test_gate_failure_withheld_page_names_checks(self):
        c = card(kickoff_wat="2026-12-19 12:05:00+01:00",
                 odds_age_hours=9.0)
        leg = card(specifier="total=3.5",
                   kickoff_wat="2026-12-19 12:05:00+01:00",
                   odds_age_hours=9.0)
        r = rg.release_gate(board([c], {"steady_2": {"legs": [leg]}}))
        self.assertFalse(r["passed"])
        page = r["withheld_page"]
        self.assertIn("WITHHELD", page)
        for name in ("reconciliation", "cutoff", "freshness"):
            self.assertIn(name, page)
            self.assertFalse(r["checks"][name]["passed"])

    def test_threshold_violations_zero_required(self):
        under = card(outcome="Under 2.5")
        under["goal_verifier"]["evidence_audit"][
            "audited_outcome"] = "Under 2.5"
        r = rg.release_gate(
            board([under], {"steady_2": {"legs": [under]}}))
        self.assertFalse(
            r["checks"]["zero_threshold_violating_slip_legs"]
            ["passed"])
        many = [card(i) for i in range(1, 52)]
        r = rg.release_gate(
            board(many, {"lottery_ticket": {"legs": many}}))
        self.assertFalse(r["passed"])


class TestMetrics(unittest.TestCase):
    def picks(self):
        return [
            {"date": "2026-12-18", "market": "Over/Under",
             "raw_prob": 62.0, "confidence": 60.0, "odds": 1.8,
             "closing_odds": 1.7, "outcome": "W"},
            {"date": "2026-12-18", "market": "1X2",
             "raw_prob": 55.0, "confidence": 50.0, "odds": 2.0,
             "closing_odds": 2.1, "outcome": "L"},
            {"date": "2026-12-19", "market": "Over/Under",
             "raw_prob": 70.0, "confidence": 80.0, "odds": 1.4,
             "outcome": "P"},
        ]

    def test_persist_raw_and_interim(self):
        rows = [rg.graded_pick_record(p) for p in self.picks()]
        self.assertEqual(rows[0]["raw_probability"], 0.62)
        self.assertEqual(rows[0]["interim_probability"], 0.60)

    def test_metrics_artifact(self):
        m = rg.calibration_metrics(self.picks())
        self.assertEqual(m["n_graded"], 2)
        self.assertEqual(m["n_push_or_void"], 1)
        self.assertIsNotNone(m["brier"])
        self.assertIsNotNone(m["log_loss"])
        self.assertTrue(m["reliability_by_band"])
        self.assertIn("Over/Under", m["by_market"])
        self.assertEqual(m["clv"]["n"], 2)
        self.assertEqual(m["scored_days"], 2)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "metrics.json")
            rg.write_metrics_artifact(self.picks(), path)
            saved = json.load(open(path))
        self.assertEqual(saved["n_graded"], 2)
        self.assertIn("sample_sizes", saved)


class TestCoordinatorRulings(unittest.TestCase):
    def test_provisional_and_numeric_keys(self):
        cfg = rg.load_config()
        t = cfg["thresholds"]
        self.assertEqual(t["quarantine_max_headline_ev_fraction"],
                         1.0)
        self.assertEqual(t["quarantine_max_raw_edge_points"], 25)
        self.assertEqual(
            t["quarantine_rederivation_tolerance_points"], 5)
        self.assertEqual(t["surface_probability_tolerance_points"],
                         0.1)
        self.assertEqual(t["swap_probability_gain_points"], 2)
        self.assertIn("swap_pmm_gain_fraction", t)
        self.assertEqual(t["category_max_legs"]["lottery_ticket"],
                         50)
        self.assertEqual(t["max_legs_per_slip"], 50)
        # Test-change-reason, lane 197 on 25 Dec 2026:
        # UNVERIFIABLE left the ineligible list. It is a
        # label and ranking penalty only.
        self.assertEqual(t["audit_ineligible_verdicts"],
                         ["NOT_SUPPORTED"])
        self.assertNotIn("quarantine_max_raw_edge_points",
                         cfg["provisional"])
        self.assertIn("probability_consistency_tolerance_points",
                      cfg["provisional"])
        approval = [e for e in cfg["changelog"]
                    if e["version"] == "1.4.0"][0]
        self.assertIn("21:13 WAT", approval["note"])

    def test_slip_score_in_hash(self):
        cfg = rg.load_config()
        self.assertEqual(cfg["slip_score"]["version"],
                         "slip_score_v1.0")
        self.assertTrue(cfg["slip_score"]["provisional"])
        changed = json.loads(json.dumps(cfg))
        changed["slip_score"]["weights"]["probability"] = 39
        self.assertNotEqual(rg.config_hash(changed),
                            rg.config_hash(cfg))
        changed = json.loads(json.dumps(cfg))
        changed["slip_score"]["tie_breaks"].reverse()
        self.assertNotEqual(rg.config_hash(changed),
                            rg.config_hash(cfg))

    def test_bind_drift_boundary_and_favourable(self):
        leg = card(odds=2.0, bound_odds=2.5)
        leg["goal_verifier"]["evidence_audit"]["audited_odds"] = 2.0
        self.assertNotIn("bind_drift",
                         rg.slip_leg_violations("steady_2", leg))
        flag = rg.bind_drift_flag(leg)
        self.assertTrue(flag["at_boundary"])
        worse = card(odds=2.0, bound_odds=1.4)
        worse["goal_verifier"]["evidence_audit"][
            "audited_odds"] = 2.0
        # Peter 24 Dec 2026: adverse drift flags, never violates.
        self.assertNotIn("bind_drift",
                         rg.slip_leg_violations("steady_2", worse))
        self.assertFalse(rg.bind_drift_flag(worse)["favourable"])

    def test_structured_artefact_and_strict_config(self):
        cfg = rg.load_config()
        c = card()
        art = rg.structured_artefact(
            board([c], {"steady_2": {"legs": [c]}}), cfg,
            picks=[{"date": "2026-12-18", "market": "Over/Under",
                    "raw_prob": 62.0, "confidence": 60.0,
                    "odds": 1.8, "outcome": "W"}])
        self.assertFalse(art["withheld"])
        self.assertEqual(set(art["release_gates"]), {
            "reconciliation", "cutoff", "freshness",
            "audit_completeness", "threshold_violations",
            "board_content", "board_completeness"})
        self.assertEqual(art["cards"][0]["audit_status"],
                         "SUPPORTED")
        self.assertEqual(art["metrics"]["n_graded"], 1)
        self.assertIn("diagnostics", art)
        with self.assertRaises((ValueError, FileNotFoundError)):
            rg.structured_artefact(board([], {}), None)
        with self.assertRaises(FileNotFoundError):
            rg.load_config_strict("/nonexistent/gate_config.json")


class TestGatesReviewFixes(unittest.TestCase):
    def cfg(self):
        return json.loads(json.dumps(rg.load_config()))

    def test_checker_section_strict_and_hash(self):
        cfg = rg.load_config()
        # Test-change-reason, lane 197 on 25 Dec 2026: gate
        # config 1.6.0 records the label-only rule above.
        self.assertEqual(cfg["version"], "1.7.0")
        self.assertEqual(cfg["changelog"][-1]["version"], "1.7.0")
        checker = cfg["checker"]
        self.assertEqual(checker["audit_fresh_hours"], 4)
        self.assertEqual(checker["approved_reason_codes"], [
            "kicked_off", "no_odds", "gate_blocked",
            "audit_blocked", "thin_data", "market_unmodeled",
            "pivot_failed"])
        self.assertFalse(checker["allow_stale_date_copy"])
        self.assertNotIn("checker.approved_reason_codes",
                         cfg["provisional"])
        for key in ("audit_fresh_hours", "legacy_strings",
                    "doctrine_sentence", "slip_criteria",
                    "one_in_n_rel_tol"):
            self.assertIn("checker." + key, cfg["provisional"])
        changed = self.cfg()
        changed["checker"]["audit_fresh_hours"] = 5
        self.assertNotEqual(rg.config_hash(changed),
                            rg.config_hash(cfg))
        changed = self.cfg()
        changed["checker"]["approved_reason_codes"] = [
            "gate_failed"] + changed["checker"][
                "approved_reason_codes"][1:]
        self.assertNotEqual(rg.config_hash(changed),
                            rg.config_hash(cfg))
        missing = self.cfg()
        del missing["checker"]["legacy_strings"]
        with self.assertRaisesRegex(ValueError, "checker.legacy_strings"):
            rg.validate_config(missing)
        bad = self.cfg()
        bad["thresholds"]["never_under"] = "yes"
        with self.assertRaisesRegex(ValueError, "never_under"):
            rg.validate_config(bad)
        missing = self.cfg()
        del missing["thresholds"]["lottery_lb_ev_floor"]
        with self.assertRaisesRegex(ValueError, "lottery_lb_ev_floor"):
            rg.validate_config(missing)

    def test_dead_keys_enforced_lottery_and_never(self):
        leg = card(odds=3.0, confidence=40.0, lb_ev=-0.50,
                   implied_prob=33.3)
        leg["goal_verifier"]["evidence_audit"]["audited_odds"] = 3.0
        v = rg.slip_leg_violations("lottery_ticket", leg)
        self.assertIn("below_lottery_lb_ev_floor", v)
        self.assertIn("lottery_confidence_below_min", v)
        self.assertIn("lottery_odds_out_of_band", v)
        ok = card(odds=2.0, confidence=55.0, lb_ev=-0.30,
                  implied_prob=50.0)
        ok["goal_verifier"]["evidence_audit"]["audited_odds"] = 2.0
        self.assertEqual(
            rg.slip_leg_violations("lottery_ticket", ok), [])
        cfg = self.cfg()
        cfg["thresholds"]["lottery_below_clean_floor"] = False
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. The clean floor fences nothing on
        # any category. The Lottery sanity fence above still
        # binds on its own floor, confidence and odds band.
        self.assertNotIn("below_clean_lb_ev_floor",
                         rg.slip_leg_violations(
                             "lottery_ticket", ok, cfg=cfg))
        self.assertEqual(
            rg.slip_leg_violations("steady_5", ok, cfg=cfg), [])
        under = card(outcome="Under 2.5")
        under["goal_verifier"]["evidence_audit"][
            "audited_outcome"] = "Under 2.5"
        self.assertIn("under_or_gg_no",
                      rg.slip_leg_violations("steady_2", under))
        gg = card(market="GG", specifier="", outcome="GG No")
        gg["goal_verifier"]["evidence_audit"].update(
            audited_market="GG", audited_specifier="",
            audited_outcome="GG No")
        self.assertIn("under_or_gg_no",
                      rg.slip_leg_violations("steady_2", gg))

    def test_audit_keys_unknown_and_evidence_only_fail_closed(self):
        c = card()
        c["goal_verifier"]["evidence_audit"]["verdict"] = "MAYBE"
        self.assertEqual(rg.audit_disposition(c)["status"],
                         "watchlist")
        self.assertTrue(rg.slip_leg_violations("steady_2", c))
        only = card(goal_verifier={}, evidence_verdict="SUPPORTED")
        self.assertEqual(rg.audit_disposition(only)["status"],
                         "hard_block")
        cfg = self.cfg()
        cfg["thresholds"]["audit_stale_ineligible"] = False
        stale = card()
        stale["goal_verifier"]["evidence_audit"]["audited_odds"] = 1.7
        self.assertEqual(
            rg.audit_disposition(stale, cfg)["status"], "ok")
        cfg["thresholds"]["audit_ineligible_verdicts"] = \
            ["NOT_SUPPORTED", "UNVERIFIABLE", "WEAKLY_SUPPORTED"]
        weak = card()
        weak["goal_verifier"]["evidence_audit"]["verdict"] = \
            "WEAKLY_SUPPORTED"
        self.assertEqual(
            rg.audit_disposition(weak, cfg)["status"], "hard_block")

    def test_freshness_missing_age_fails_closed(self):
        c = card()
        del c["odds_age_hours"]
        self.assertIn("odds_age_missing",
                      rg.slip_leg_violations("steady_2", c))
        r = rg.release_gate(board([c], {"steady_2": {"legs": [c]}}))
        self.assertFalse(r["checks"]["freshness"]["passed"])

    def test_quarantined_and_unverifiable_board_rules(self):
        q = card(odds=250.0, confidence=60.0, implied_prob=0.4,
                 verdict="SELECTION")
        q["goal_verifier"]["evidence_audit"]["audited_odds"] = 250.0
        r = rg.release_gate(board([q], {}))
        self.assertFalse(r["passed"])
        self.assertIn("quarantined",
                      r["withheld_page"].lower())
        # Test-change-reason, lane 197 on 25 Dec 2026: an
        # UNVERIFIABLE selection with no hard reason passes
        # as a labelled selection and may enter slips. The
        # quarantined card above still withholds.
        u = card(verdict="SELECTION")
        u["goal_verifier"]["evidence_audit"]["verdict"] = \
            "UNVERIFIABLE"
        r = rg.release_gate(board([u], {}))
        self.assertTrue(r["passed"], r)
        w = card(label="Watchlist")
        w["goal_verifier"]["evidence_audit"]["verdict"] = \
            "UNVERIFIABLE"
        r = rg.release_gate(board([w], {}))
        self.assertTrue(r["passed"], r)
        self.assertEqual(rg.slip_leg_violations("steady_2", w),
                         [])

    def test_two_picks_one_fixture_and_probability_fields(self):
        a = card()
        b = card(market="1X2", specifier="", outcome="Home",
                 odds=2.0, confidence=55.0, implied_prob=50.0)
        b["goal_verifier"]["evidence_audit"].update(
            audited_market="1X2", audited_specifier="",
            audited_outcome="Home", audited_odds=2.0)
        r = rg.release_gate(board(
            [a, b], {"steady_2": {"legs": [a, b]}}))
        self.assertTrue(r["passed"], r)
        x = card(interim_probability=0.60, confidence=60.0)
        y = card(interim_probability=0.60, confidence=55.0)
        self.assertIn("probability_mismatch",
                      rg.reconcile_leg(x, y))

    def test_empty_board_withheld_and_lottery_alias_cap(self):
        r = rg.release_gate(board([], {}))
        self.assertFalse(r["passed"])
        self.assertIn("empty", r["withheld_page"].lower())
        many = [card(i, odds=2.0, confidence=55.0, lb_ev=-0.30,
                     implied_prob=50.0) for i in range(1, 52)]  # 51 legs, over the 50 maximum
        for c in many:
            c["goal_verifier"]["evidence_audit"]["audited_odds"] = 2.0
        r = rg.release_gate(board(many, {"lottery": {"legs": many}}))
        self.assertFalse(
            r["checks"]["zero_threshold_violating_slip_legs"]
            ["passed"])

    def test_board_line_provisional_and_metrics_hash(self):
        line = rg.board_config_line()
        self.assertIn("provisional", line)
        self.assertIn("not Peter approved", line)
        cfg = rg.load_config()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "metrics.json")
            m = rg.write_metrics_artifact(
                [{"date": "2026-12-18", "market": "1X2",
                  "confidence": 60.0, "odds": 1.8,
                  "outcome": "W"}], path, cfg=cfg)
        self.assertEqual(m["config_version"], cfg["version"])
        self.assertEqual(m["config_hash"], rg.config_hash(cfg))

    def test_naive_datetime_rejected(self):
        c = card(kickoff_wat="2026-12-19 20:00:00")
        r = rg.release_gate(board([c], {"steady_2": {"legs": [c]}}))
        self.assertFalse(r["checks"]["cutoff"]["passed"])


class TestOwnerApprovalFold(unittest.TestCase):
    """Peter approved D1A to D34A with D13B, 19 Dec 2026
    21:13 WAT. Labels come off only where a decision
    confirms the value."""

    def cfg(self):
        return json.loads(json.dumps(rg.load_config()))

    def test_d6_d7_d9_provisional_removed_only_where_confirmed(self):
        cfg = rg.load_config()
        t = cfg["thresholds"]
        self.assertEqual(t["quarantine_max_headline_ev_fraction"],
                         1.0)
        self.assertEqual(t["quarantine_max_raw_edge_points"], 25)
        self.assertEqual(
            t["quarantine_rederivation_tolerance_points"], 5)
        self.assertEqual(t["surface_probability_tolerance_points"],
                         0.1)
        self.assertEqual(t["surface_ev_tolerance_points"], 0.2)
        self.assertEqual(
            t["surface_joint_probability_tolerance_points"], 0.1)
        self.assertEqual(t["surface_joint_relative_tolerance"],
                         0.01)
        self.assertEqual(t["surface_odds_decimal_places"], 2)
        for key in ("quarantine_max_headline_ev_fraction",
                    "quarantine_max_raw_edge_points",
                    "quarantine_rederivation_tolerance_points",
                    "surface_probability_tolerance_points",
                    "surface_ev_tolerance_points",
                    "surface_joint_probability_tolerance_points",
                    "surface_joint_relative_tolerance",
                    "surface_odds_decimal_places", "slip_score"):
            self.assertNotIn(key, cfg["provisional"])
        self.assertEqual(cfg["provisional"], [
            "probability_consistency_tolerance_points",
            "checker.audit_fresh_hours",
            "checker.legacy_strings",
            "checker.doctrine_sentence",
            "checker.slip_criteria",
            "checker.one_in_n_rel_tol"])

    def test_d1_label_stays_d9_weights_confirmed(self):
        cfg = rg.load_config()
        self.assertEqual(cfg["slip_score"]["weights"], {
            "probability": 40, "headline_ev": 25,
            "data_tier": 15, "odds_freshness": 10,
            "story_alignment": 10})
        self.assertEqual(cfg["slip_score"]["version"],
                         "slip_score_v1.0")
        self.assertTrue(cfg["slip_score"]["provisional"])
        note = [e for e in cfg["changelog"]
                if e["version"] == "1.4.0"][0]["note"]
        self.assertIn("D1 Slip Score provisional label stays",
                      note)
        self.assertIn("D9 Slip Score", note)

    def test_d11_no_ev_fence_key_d13_no_extension_key(self):
        cfg = rg.load_config()
        keys = set(cfg["thresholds"]) | set(cfg["checker"])
        self.assertFalse([k for k in keys
                          if "ev" in k and "fence" in k])
        self.assertFalse([k for k in keys if "extension" in k
                          or "28" in k])
        note = [e for e in cfg["changelog"]
                if e["version"] == "1.4.0"][0]["note"]
        self.assertIn("D11 no second 25 EV points", note)
        self.assertIn("D13B", note)
        self.assertIn("case by case", note)

    def test_d12_cap_key_strict_and_hash(self):
        cfg = rg.load_config()
        self.assertEqual(
            cfg["thresholds"]["combined_odds_cap_p3_p6"], 1000)
        changed = self.cfg()
        changed["thresholds"]["combined_odds_cap_p3_p6"] = 999
        self.assertNotEqual(rg.config_hash(changed),
                            rg.config_hash(cfg))
        missing = self.cfg()
        del missing["thresholds"]["combined_odds_cap_p3_p6"]
        with self.assertRaisesRegex(
                ValueError, "combined_odds_cap_p3_p6"):
            rg.validate_config(missing)

    def test_changelog_source_date_version_and_hash(self):
        cfg = rg.load_config()
        # Lane 3373, 26 Dec 2026: config 1.7.0 records drift
        # flag-only. Earlier entries stay on record.
        self.assertEqual(cfg["version"], "1.7.0")
        last = cfg["changelog"][-1]
        self.assertEqual(last["version"], "1.7.0")
        self.assertEqual(last["date"], "2026-12-26")
        self.assertIn("flagging threshold only", last["note"])
        buffer_entry = [e for e in cfg["changelog"]
                        if e["version"] == "1.5.0"][0]
        self.assertIn("thirty minutes", buffer_entry["note"])
        self.assertIn("Lottery fills second",
                      buffer_entry["note"])
        approved = [e for e in cfg["changelog"]
                    if e["version"] == "1.4.0"][0]
        self.assertIn("FINAL-GOAT-V2-PLAN D1A to D34A with D13B",
                      approved["note"])
        self.assertIn("21:13 WAT", approved["note"])
        changed = self.cfg()
        changed["provisional"] = []
        self.assertNotEqual(rg.config_hash(changed),
                            rg.config_hash(cfg))
        self.assertIn("1.7.0", rg.board_config_line(cfg))


if __name__ == "__main__":
    unittest.main()
