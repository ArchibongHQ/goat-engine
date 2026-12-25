"""Replay tests: today's invented rules must block, mapped rules pass.

Each bad snippet is the shape of a rule Peter never gave, found on
25 Dec 2026. The audit is the permanent guard, so these cases stay
in the gate as incident eval cases.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import orphan_rule_audit as audit  # noqa: E402

REGISTRY = audit.load_registry({"entries": [
    {"id": "D05", "kind": "peter_directive",
     "exact_words": "Arbiter signs, code books"},
    {"id": "D09", "kind": "peter_directive",
     "exact_words": "No invented caps or label fences"},
    {"id": "LC1", "kind": "lane_choice", "owner": "lane 212",
     "review_date": "2026-12-26"},
    {"id": "PV1", "kind": "provisional"},
]})


def blocks(text):
    return [f for f in audit.scan_text("files/x.py", text, REGISTRY)
            if f["verdict"] == "block"]


class ReplayInventedRules(unittest.TestCase):
    def test_league_below_floor_fence_blocks(self):
        found = blocks(
            "if league_rate < 0.70:\n"
            "    excluded.append((leg, 'league_below_floor'))\n")
        self.assertTrue(found)
        self.assertEqual(found[0]["code"], "unmapped_rule")

    def test_audit_label_fencing_signed_final_blocks(self):
        found = blocks(
            "if label == 'NOT_SUPPORTED':\n"
            "    return False  # signed final cannot enter slips\n")
        self.assertTrue(found)

    def test_max_two_legs_per_league_blocks(self):
        found = blocks("MAX_LEGS_PER_LEAGUE = 2  # cap per league\n")
        self.assertTrue(found)

    def test_captcha_stop_rule_blocks(self):
        found = blocks(
            "STOP_RULE = 'captcha_stop'  # stop all queries\n"
            "if captcha: raise SystemExit(STOP_RULE)\n")
        self.assertTrue(found)

    def test_funnel_census_provisional_gate_blocks(self):
        found = blocks(
            "# rule-map: PV1 effect=gate\n"
            "if funnel_census_gate(legs): withhold_board()\n")
        self.assertTrue(found)
        self.assertEqual(found[0]["code"], "provisional_rule")

    def test_unmapped_provisional_line_names_provisional(self):
        found = blocks("gate_threshold = provisional_value  # 0.95\n")
        self.assertEqual(found[0]["code"], "provisional_unmapped")


class MappedRules(unittest.TestCase):
    def test_arbiter_finality_mapped_passes(self):
        text = ("# rule-map: D05 effect=finality\n"
                "signed_finals = [row for row in rows "
                "if row['arbiter_final']]\n"
                "# rule-map: D05 effect=finality\n"
                "assert not watchlist(signed_finals)\n")
        findings = audit.scan_text("files/x.py", text, REGISTRY)
        self.assertEqual([f for f in findings
                          if f["verdict"] == "block"], [])
        self.assertTrue(any(f["code"] == "mapped_to_peter_row"
                            for f in findings))

    def test_unknown_registry_id_blocks(self):
        found = blocks("# rule-map: D99 effect=cap\ncap = 2\n")
        self.assertEqual(found[0]["code"], "unknown_registry_id")

    def test_lane_choice_cannot_authorise_cap(self):
        found = blocks("# rule-map: LC1 effect=cap\n"
                       "MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertEqual(found[0]["code"], "lane_choice_enforced")

    def test_lane_choice_ranking_warns_not_blocks(self):
        findings = audit.scan_text(
            "files/x.py",
            "# rule-map: LC1 effect=rank\n"
            "penalty = league_floor_penalty(leg)\n", REGISTRY)
        self.assertEqual([f["verdict"] for f in findings], ["warn"])

    def test_declared_not_a_rule_needs_reason(self):
        found = blocks("# rule-map: none-not-a-rule\n"
                       "gate_count = len(gates)\n")
        self.assertTrue(found)
        findings = audit.scan_text(
            "files/x.py",
            "# rule-map: none-not-a-rule effect=log "
            "reason=counts printed rows\n"
            "gate_count = len(gates)\n", REGISTRY)
        self.assertEqual([f["verdict"] for f in findings], ["warn"])


class DiffScan(unittest.TestCase):
    def test_only_added_lines_judged(self):
        diff = ("diff --git a/files/x.py b/files/x.py\n"
                "--- a/files/x.py\n+++ b/files/x.py\n"
                "@@ -1,2 +1,3 @@\n"
                " context = 1\n"
                "-MAX_LEGS_PER_LEAGUE = 2\n"
                "+MAX_LEGS_PER_LEAGUE = 3\n")
        findings = audit.scan_diff(diff, REGISTRY)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["line"], 2)
        self.assertEqual(findings[0]["verdict"], "block")

    def test_test_files_skipped_by_default(self):
        diff = ("+++ b/files/tests/test_x.py\n@@ -0,0 +1 @@\n"
                "+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertEqual(audit.scan_diff(diff, REGISTRY), [])


class DecisionLogSchema(unittest.TestCase):
    def test_valid_log_passes(self):
        log = {"entries": [
            {"id": "D05", "kind": "peter_directive",
             "date_wat": "2026-12-24", "scope": "Arbiter",
             "exact_words": "Arbiter signs, code books",
             "superseded_by": "D05b"},
            {"id": "D05b", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "Arbiter",
             "exact_words": "final means final",
             "supersedes": "D05"},
            {"id": "LC1", "kind": "lane_choice",
             "date_wat": "2026-12-25", "scope": "ranking only",
             "owner": "lane 212", "review_date": "2026-12-26"},
        ]}
        self.assertEqual(audit.validate_decision_log(log), [])

    def test_lane_choice_rule_authority_rejected(self):
        log = [{"id": "LC1", "kind": "lane_choice",
                "date_wat": "2026-12-25", "scope": "cap",
                "owner": "lane 1", "review_date": "2026-12-26",
                "authorises_rule": True}]
        errors = audit.validate_decision_log(log)
        self.assertTrue(any("rule authority" in e for e in errors))

    def test_peter_entry_without_exact_words_rejected(self):
        log = [{"id": "D1", "kind": "peter_decision",
                "date_wat": "2026-12-25", "scope": "summary only"}]
        errors = audit.validate_decision_log(log)
        self.assertTrue(any("exact_words" in e for e in errors))

    def test_superseded_chain_unknown_and_cycle_rejected(self):
        log = [
            {"id": "A", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "x",
             "exact_words": "a", "superseded_by": "B"},
            {"id": "B", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "x",
             "exact_words": "b", "superseded_by": "A"},
            {"id": "C", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "x",
             "exact_words": "c", "superseded_by": "ZZ"},
        ]
        errors = audit.validate_decision_log(log)
        self.assertTrue(any("cycles" in e for e in errors))
        self.assertTrue(any("unknown entry" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
