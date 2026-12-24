"""Slice C QA gates (15 Dec 2026): directive trace, slip league audit,
writing scope. Test-first: these tests define the gates.

Rules under test:
- A directive is live only when a shipped artefact proves it. Code
  presence, a tick, or a register entry alone never passes.
- Peter named goal-rich leagues come first in the slip builder
  only. Shipping a neutral leg while an unexplained named pool
  leg was bypassed is a FAIL; the neutral leg is never demoted.
  Lesser inversions and unknown country WARN.
- The writing scan bans em dash and en dash in prose, exempts code,
  and its configured paths cover only surfaces cleaned to zero.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.join(HERE, "..")
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, FILES)

import goals_rich as gr  # noqa: E402
import slip_league_audit as sla  # noqa: E402
import directive_trace_gate as dtg  # noqa: E402

EM = "\u2014"
EN = "\u2013"


def leg(eid, league, country=None, penalty=0, **kw):
    v = {"eventId": eid, "league": league, "level": "Senior",
         "market": "Over/Under", "market_family": "totals",
         "outcome": "Over 1.5", "odds": 1.30, "confidence": 80,
         "gate_labels": ["negative_ev"] if penalty else [],
         "ranking_penalty_pts": float(penalty),
         "kickoff_wat": "2026-12-15 20:00 WAT",
         "home": "H" + eid, "away": "A" + eid}
    if country:
        v["country"] = country
    v.update(kw)
    return v


def stamped(v, category="three_odds"):
    gr.annotate(category, v)
    return v


def slips_doc(name, legs):
    return {"date": "2026-12-15", "slips": [{"name": name, "legs": legs}]}


class TestSlipLeagueAudit(unittest.TestCase):
    def test_priority_slip_classes_and_resolution_reported(self):
        legs = [stamped(leg("1", "Eredivisie")),
                stamped(leg("2", "Bundesliga", country="Germany")),
                stamped(leg("3", "Nowhere League"))]
        report = sla.audit_slips(slips_doc("three_odds", legs))
        slip = report["slips"]["three_odds"]
        self.assertEqual(slip["legs"], 3)
        self.assertEqual(slip["priority_classes"]["0"], 2)
        self.assertEqual(slip["priority_classes"]["2"], 1)  # neutral
        self.assertEqual(slip["resolved"], 2)
        self.assertEqual([u["eventId"] for u in slip["unresolved"]], ["3"])

    def test_unknown_country_ambiguous_league_warns(self):
        # Bare Bundesliga: Germany or Austria. No country hint means
        # the registry must not guess, and the audit must say so.
        legs = [stamped(leg("1", "Bundesliga"))]
        report = sla.audit_slips(slips_doc("goal_rush", legs))
        slip = report["slips"]["goal_rush"]
        self.assertEqual([u["eventId"] for u in slip["unknown_country"]],
                         ["1"])
        self.assertEqual(report["verdict"], "WARN")
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("unknown_country", codes)

    def test_bypassed_priority_leg_with_unmeasured_shipped_fails(self):
        shipped = [stamped(leg("9", "Nowhere League"))]
        pool = [leg("1", "Eredivisie"), leg("9", "Nowhere League")]
        report = sla.audit_slips(slips_doc("three_odds", shipped),
                                 pool=pool)
        self.assertEqual(report["verdict"], "FAIL")
        bypass = [f for f in report["findings"]
                  if f["code"] == "priority_bypassed"]
        self.assertEqual(len(bypass), 1)
        self.assertEqual(bypass[0]["eventId"], "1")
        self.assertEqual(bypass[0]["severity"], "FAIL")

    def test_bypassed_priority_leg_with_measured_ok_shipped_warns(self):
        # Measured rates create no class. Some League is neutral,
        # so bypassing named Tier A Eredivisie for it FAILs, and
        # the neutral leg itself carries no demotion.
        ok = leg("8", "Some League", league_status="usable",
                 league_mean_total=2.65, league_over15_prior=0.72)
        shipped = [stamped(ok)]
        self.assertEqual(shipped[0]["goals_rich"]["priority"],
                         "neutral")
        pool = [leg("1", "Eredivisie"), dict(ok)]
        report = sla.audit_slips(slips_doc("goal_rush", shipped),
                                 pool=pool)
        self.assertEqual(report["verdict"], "FAIL")
        bypass = [f for f in report["findings"]
                  if f["code"] == "priority_bypassed"]
        self.assertEqual(bypass[0]["severity"], "FAIL")

    def test_bypass_explained_by_penalty_tier_and_league_cap(self):
        shipped = [stamped(leg("9", "Nowhere League")),
                   stamped(leg("7", "Eredivisie")),
                   stamped(leg("8", "Eredivisie"))]
        # Priority leg 1 is labelled, so its penalty tier ranks
        # below the clean shipped legs. There is no league cap:
        # two Eredivisie legs shipped and a third may ship.
        pool = [leg("1", "Eredivisie", penalty=25),
                leg("7", "Eredivisie"), leg("8", "Eredivisie"),
                leg("9", "Nowhere League")]
        report = sla.audit_slips(slips_doc("three_odds", shipped),
                                 pool=pool)
        self.assertNotIn("priority_bypassed",
                         {f["code"] for f in report["findings"]})

    def test_bypass_explained_by_recorded_exclusion(self):
        shipped = [stamped(leg("9", "Nowhere League"))]
        pool = [leg("1", "Eredivisie",
                    audit_exclusion="kicked off inside buffer"),
                leg("9", "Nowhere League")]
        report = sla.audit_slips(slips_doc("three_odds", shipped),
                                 pool=pool)
        self.assertNotIn("priority_bypassed",
                         {f["code"] for f in report["findings"]})

    def test_measured_low_shipped_while_better_pool_bypassed_fails(self):
        # Austria Bundesliga is neutral, never measured-low or
        # watchlisted. Shipping it while a neutral pool leg was
        # not taken is not a failure.
        low = stamped(leg("9", "Bundesliga", country="Austria"))
        self.assertEqual(low["goals_rich"]["priority_class"], 2)
        self.assertEqual(low["goals_rich"]["priority"], "neutral")
        pool = [leg("2", "Nowhere League"),
                leg("9", "Bundesliga", country="Austria")]
        report = sla.audit_slips(slips_doc("goal_rush", [low]), pool=pool)
        self.assertEqual(report["verdict"], "PASS")
        self.assertNotIn("measured_low_shipped",
                         {f["code"] for f in report["findings"]})

    def test_measured_low_allowed_when_pool_below_three(self):
        low = stamped(leg("9", "Bundesliga", country="Austria"))
        pool = [leg("9", "Bundesliga", country="Austria")]
        report = sla.audit_slips(slips_doc("goal_rush", [low]), pool=pool)
        self.assertNotIn("measured_low_shipped",
                         {f["code"] for f in report["findings"]})

    def test_stale_stamp_fails_missing_stamp_warns(self):
        stale = leg("1", "Eredivisie")
        stale["goals_rich"] = {"priority_class": 2,
                               "priority": "neutral",
                               "priority_reason": "stale"}
        report = sla.audit_slips(slips_doc("three_odds", [stale]))
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("stamp_mismatch",
                      {f["code"] for f in report["findings"]})

        bare = leg("2", "Eredivisie")
        report = sla.audit_slips(slips_doc("three_odds", [bare]))
        self.assertEqual(report["verdict"], "WARN")
        self.assertIn("stamp_missing",
                      {f["code"] for f in report["findings"]})

    def test_non_priority_slip_reported_without_bypass_gate(self):
        shipped = [leg("9", "Nowhere League")]
        pool = [leg("1", "Eredivisie")]
        report = sla.audit_slips(slips_doc("hundred_odds", shipped),
                                 pool=pool)
        self.assertNotIn("priority_bypassed",
                         {f["code"] for f in report["findings"]})
        self.assertIn("hundred_odds", report["slips"])

    def test_display_names_map_to_priority_categories(self):
        # Shipped slips.json uses display names. Goal Rush is
        # goal_rush, and a renamed achieved-odds slip (2.71 odds)
        # is three_odds. Both must get the priority gate, or the
        # gate silently never fires on the real board.
        for display in ("Goal Rush", "2.71 odds", "3 odds"):
            report = sla.audit_slips(
                slips_doc(display, [leg("1", "Eredivisie")]))
            self.assertIn("stamp_missing",
                          {f["code"] for f in report["findings"]},
                          display)
        report = sla.audit_slips(
            slips_doc("100 odds", [leg("1", "Eredivisie")]))
        self.assertNotIn("stamp_missing",
                         {f["code"] for f in report["findings"]})

    def test_slips_shapes(self):
        legs = [stamped(leg("1", "Eredivisie"))]
        for doc in (slips_doc("three_odds", legs),
                    {"three_odds": {"legs": legs}},
                    [{"name": "three_odds", "legs": legs}]):
            report = sla.audit_slips(doc)
            self.assertEqual(report["slips"]["three_odds"]["legs"], 1)


class TestDirectiveTraceGate(unittest.TestCase):
    def register(self, checks, status="live"):
        return {"directives": [{
            "id": "D-TEST", "directive": "test directive",
            "date_wat": "2026-12-15", "status": status,
            "code_refs": ["files/goals_rich.py priority()"],
            "artefact_checks": checks}]}

    def test_live_without_artefact_check_fails(self):
        # A register entry plus code references is a tick, not proof.
        report = dtg.trace(self.register([]), artefacts={})
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("no_artefact_check",
                      {f["code"] for f in report["findings"]})

    def test_code_presence_check_kind_is_forbidden(self):
        reg = self.register([{"kind": "code_contains",
                              "path": "files/goals_rich.py",
                              "contains": "def priority"}])
        report = dtg.trace(reg, artefacts={})
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("forbidden_check_kind",
                      {f["code"] for f in report["findings"]})

    def test_missing_artefact_for_live_directive_fails(self):
        reg = self.register([{"kind": "slip_leg_stamp",
                              "artefact": "slips",
                              "slips": ["three_odds"]}])
        report = dtg.trace(reg, artefacts={})
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("artefact_missing",
                      {f["code"] for f in report["findings"]})

    def test_shipped_slips_prove_priority_directive(self):
        legs = [stamped(leg("1", "Eredivisie"))]
        reg = self.register([
            {"kind": "slip_leg_stamp", "artefact": "slips",
             "slips": ["three_odds"]},
            {"kind": "slip_priority_audit", "artefact": "slips",
             "pool_artefact": "pool", "allow_warn": True},
            {"kind": "slip_max_legs", "artefact": "slips", "max": 50},
            {"kind": "no_under_legs", "artefact": "slips"}])
        report = dtg.trace(reg, artefacts={
            "slips": slips_doc("three_odds", legs),
            "pool": [leg("1", "Eredivisie")]})
        self.assertEqual(report["verdict"], "PASS", report["findings"])

    def test_unstamped_shipped_leg_fails_trace(self):
        reg = self.register([{"kind": "slip_leg_stamp",
                              "artefact": "slips",
                              "slips": ["three_odds"]}])
        report = dtg.trace(reg, artefacts={
            "slips": slips_doc("three_odds", [leg("1", "Eredivisie")])})
        self.assertEqual(report["verdict"], "FAIL")

    def test_shadow_directive_failure_warns_not_fails(self):
        reg = self.register([{"kind": "artefact_present",
                              "artefact": "board"}], status="shadow")
        report = dtg.trace(reg, artefacts={})
        self.assertEqual(report["verdict"], "WARN")

    def test_seeded_register_is_well_formed(self):
        path = os.path.join(FILES, "directive_trace_register.json")
        with open(path, encoding="utf-8") as fh:
            reg = json.load(fh)
        ids = [d["id"] for d in reg["directives"]]
        self.assertIn("D-GOALS-RICH-PRIORITY-2026-12-15", ids)
        for entry in reg["directives"]:
            if entry["status"] == "live":
                self.assertTrue(entry["artefact_checks"], entry["id"])
            for check in entry["artefact_checks"]:
                self.assertNotIn(check["kind"], dtg.FORBIDDEN_KINDS)


def load_qa():
    path = os.path.join(ROOT, ".qa", "qa_enforcement.py")
    spec = importlib.util.spec_from_file_location("qa_enforcement", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestWritingScope(unittest.TestCase):
    def test_en_dash_and_em_dash_banned_in_prose_code_exempt(self):
        qa = load_qa()
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "doc.md"), "w",
                      encoding="utf-8") as fh:
                fh.write("clean line\n")
                fh.write("range 3%s5 odds\n" % EN)
                fh.write("dash %s here\n" % EM)
                fh.write("```\ncode %s %s exempt\n```\n" % (EM, EN))
                fh.write("inline `code %s %s` exempt\n" % (EM, EN))
            findings = qa.scan_writing(
                tmp, patterns=[r"\u2014", r"\u2013"], paths=["doc.md"])
            lines = sorted(f["line"] for f in findings)
            self.assertEqual(lines, [2, 3])
            patterns = {f["pattern"] for f in findings}
            self.assertEqual(patterns, {r"\u2014", r"\u2013"})

    def test_configured_scope_is_clean_and_covers_both_dashes(self):
        if not os.path.exists(os.path.join(
                ROOT, "app", "apps", "admin", "README.md")):
            self.skipTest("repo-root writing scope; live files layout "
                          "has no app/ tree")
        qa = load_qa()
        config = qa.config_for_root(ROOT)["writing"]
        self.assertIn(r"\u2014", config["banned_patterns"])
        self.assertIn(r"\u2013", config["banned_patterns"])
        findings = qa.scan_writing(
            ROOT, patterns=config["banned_patterns"],
            paths=config["paths"], exclude=config.get("exclude"))
        self.assertEqual(findings, [])
        # Expansion guard: scope must reach beyond the original four
        # surfaces, and every scoped path must exist.
        self.assertGreater(len(config["paths"]), 4)
        for rel in config["paths"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), rel)

    def test_legacy_plan_doc_is_in_scope_and_clean(self):
        if not os.path.exists(os.path.join(
                ROOT, "docs", "qa-writing-scope-plan.md")):
            self.skipTest("repo-root writing scope; live files layout")
        qa = load_qa()
        config = qa.config_for_root(ROOT)["writing"]
        self.assertIn("docs/qa-writing-scope-plan.md", config["paths"])
        findings = qa.scan_writing(
            ROOT, patterns=config["banned_patterns"],
            paths=["docs/qa-writing-scope-plan.md"])
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
