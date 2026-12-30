"""Replay tests: today's invented rules must block, mapped rules pass.

Each bad snippet is the shape of a rule Peter never gave, found on
25 Dec 2026. The audit is the permanent guard, so these cases stay
in the gate as incident eval cases.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import orphan_rule_audit as audit  # noqa: E402

REGISTRY = audit.load_registry({"entries": [
    {"id": "D05", "kind": "peter_directive", "date_wat": "2026-12-24",
     "scope": "Arbiter finality",
     "exact_words": "Arbiter signs, code books"},
    {"id": "D09", "kind": "peter_directive", "date_wat": "2026-12-25",
     "scope": "invented rules",
     "exact_words": "No invented caps or label fences"},
    {"id": "LC1", "kind": "lane_choice", "date_wat": "2026-12-25",
     "scope": "ranking only", "owner": "lane 212",
     "review_date": "2027-06-30"},
    {"id": "PV1", "kind": "provisional", "date_wat": "2026-12-25",
     "scope": "funnel census", "owner": "lane 207",
     "review_date": "2027-06-30"},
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
            "# rule-map: none-not-a-rule effect=log reviewer=lane256 "
            "reason=counts printed rows only\n"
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

    def test_only_named_replay_file_skipped_by_default(self):
        diff = ("+++ b/files/tests/test_orphan_rule_audit.py\n"
                "@@ -0,0 +1 @@\n+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertEqual(audit.scan_diff(diff, REGISTRY), [])
        other = ("+++ b/files/tests/test_x.py\n@@ -0,0 +1 @@\n"
                 "+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(audit.scan_diff(other, REGISTRY))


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
        from datetime import date
        self.assertEqual(audit.validate_decision_log(
            log, today=date(2026, 12, 25)), [])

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



FULL_REGISTRY = audit.load_registry({"entries": [
    {"id": "D05", "kind": "peter_directive", "date_wat": "2026-12-24",
     "scope": "Arbiter finality", "exact_words": "Arbiter signs"},
    {"id": "LC1", "kind": "lane_choice", "date_wat": "2026-12-25",
     "scope": "ranking only", "owner": "lane 212",
     "review_date": "2027-06-30"},
    {"id": "PV1", "kind": "provisional", "date_wat": "2026-12-25",
     "scope": "funnel census", "owner": "lane 207",
     "review_date": "2027-06-30"},
]})


def full_blocks(text):
    return [f for f in audit.scan_text("files/x.py", text, FULL_REGISTRY)
            if f["verdict"] == "block"]


class StructuralDetection(unittest.TestCase):
    def test_slice_cap_blocks(self):
        self.assertTrue(full_blocks("legs = legs[:2]\n"))

    def test_numeric_ceiling_continue_blocks(self):
        self.assertTrue(full_blocks(
            "for leg in legs:\n"
            "    if leg.odds > 2.10:\n"
            "        continue\n"))

    def test_quota_reject_and_config_limit_block(self):
        self.assertTrue(full_blocks("if count >= quota: reject_leg(leg)\n"))
        self.assertTrue(full_blocks("CONFIG = {'per_league': 2}\n"))
        self.assertTrue(full_blocks("ban_list.append(team)\n"))
        self.assertTrue(full_blocks(
            "qualified = [leg for leg in legs if leg.odds <= 2.10]\n"))

    def test_ordinary_maths_and_labelling_pass(self):
        text = ("capture_odds = fetch()\n"
                "aggregate = sum(scores)\n"
                "ratio = wins / max(1, played)\n"
                "if score > best:\n"
                "    best = score\n"
                "if total > 100:\n"
                "    print(total)\n"
                "if league_below_floor:\n"
                "    print('below floor label')\n")
        self.assertEqual(full_blocks(text), [])

    def test_condition_only_fence_blocks(self):
        found = full_blocks(
            "for leg in legs:\n"
            "    if league_below_floor:\n"
            "        continue\n")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["line"], 2)


class AnnotationBinding(unittest.TestCase):
    def test_annotation_does_not_cover_filler_then_cap(self):
        found = full_blocks(
            "# rule-map: D05 effect=finality\n"
            "x = 1\n"
            "y = 2\n"
            "MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(found)

    def test_annotation_never_spills_across_completed_statement(self):
        # Regression: a reject map bound to a completed assert must
        # not spill through a later open call in a new method onto
        # cap and floor config lines.
        text = ("class T:\n"
                "    def test_a(self):\n"
                "        # rule-map: D05 effect=finality\n"
                "        assert rejected.get('gate_blocked') == 1\n"
                "\n"
                "    def test_b(self):\n"
                "        proof = build(\n"
                "            {'product_floor': 3.0, 'cap': 5,\n"
                "             'optimizer': {'min_legs': 2}})\n")
        found = full_blocks(text)
        self.assertEqual([f["line"] for f in found], [8, 9])

    def test_named_lines_cover_named_count_only(self):
        text = ("# rule-map: D05 effect=finality lines=2\n"
                "signed = [r for r in rows if r['watchlist']]\n"
                "assert not watchlist(signed)\n"
                "MAX_LEGS_PER_LEAGUE = 2\n")
        found = full_blocks(text)
        self.assertEqual([f["line"] for f in found], [4])

    def test_every_identifier_judged_before_warn(self):
        found = full_blocks(
            "# rule-map: LC1, D99 effect=rank\n"
            "penalty = league_floor_penalty(leg)\n")
        self.assertTrue(found)
        self.assertEqual(found[0]["code"], "unknown_registry_id")

    def test_lane_choice_effect_vocabulary_closed(self):
        for effect in ("exclusion", "banana", "cap"):
            found = full_blocks(
                "# rule-map: LC1 effect=%s\n"
                "MAX_LEGS_PER_LEAGUE = 2\n" % effect)
            self.assertTrue(found, effect)
        findings = audit.scan_text(
            "files/x.py",
            "# rule-map: LC1 effect=labelling\n"
            "label = league_floor_label(leg)\n", FULL_REGISTRY)
        self.assertEqual([f["verdict"] for f in findings], ["warn"])

    def test_none_not_a_rule_needs_reason_shape_and_reviewer(self):
        self.assertTrue(full_blocks(
            "# rule-map: none-not-a-rule effect=log reason=x\n"
            "MAX_LEGS_PER_LEAGUE = 2\n"))
        self.assertTrue(full_blocks(
            "# rule-map: none-not-a-rule effect=log "
            "reason=counts printed rows only\n"
            "gate_count = len(gates)\n"))
        findings = audit.scan_text(
            "files/x.py",
            "# rule-map: none-not-a-rule effect=log reviewer=lane256 "
            "reason=counts printed rows only\n"
            "gate_count = len(gates)\n", FULL_REGISTRY)
        self.assertEqual([f["verdict"] for f in findings], ["warn"])


class RegistryTrust(unittest.TestCase):
    def test_row_without_kind_or_proof_refuses(self):
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": [{"id": "FAKE"}]})
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": [
                {"id": "D1", "kind": "peter_directive"}]})

    def test_duplicate_and_unknown_shape_refuse(self):
        row = {"id": "D05", "kind": "peter_directive",
               "date_wat": "2026-12-24", "scope": "Arbiter",
               "exact_words": "final"}
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": [row, dict(row)]})
        with self.assertRaises(ValueError):
            audit.load_registry({"surprise": [row]})
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": []})

    def test_manual_registry_row_without_proof_blocks(self):
        registry = {"FAKE": {"id": "FAKE", "kind": "peter_directive"}}
        found = [f for f in audit.scan_text(
            "files/x.py",
            "# rule-map: FAKE effect=cap\nMAX_LEGS_PER_LEAGUE = 2\n",
            registry) if f["verdict"] == "block"]
        self.assertTrue(found)


class DiffRepair(unittest.TestCase):
    def test_removed_mapping_rejudges_following_rule(self):
        diff = ("+++ b/files/x.py\n@@ -1,2 +1,1 @@\n"
                "-# rule-map: D05 effect=cap\n"
                " MAX_LEGS_PER_LEAGUE = 2\n")
        found = [f for f in audit.scan_diff(diff, FULL_REGISTRY)
                 if f["verdict"] == "block"]
        self.assertTrue(found)

    def test_only_named_replay_test_file_skipped(self):
        replay = ("+++ b/files/tests/test_orphan_rule_audit.py\n"
                  "@@ -0,0 +1 @@\n+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertEqual(audit.scan_diff(replay, FULL_REGISTRY), [])
        other = ("+++ b/files/tests/test_helper.py\n"
                 "@@ -0,0 +1 @@\n+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(audit.scan_diff(other, FULL_REGISTRY))
        copied = ("+++ b/files/orphan_rule_audit.py\n"
                  "@@ -0,0 +1 @@\n+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertEqual(audit.scan_diff(copied, FULL_REGISTRY), [])
        elsewhere = ("+++ b/tools/orphan_rule_audit.py\n"
                     "@@ -0,0 +1 @@\n+MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(audit.scan_diff(elsewhere, FULL_REGISTRY))

    def test_docstring_example_skipped_code_string_judged(self):
        text = ('"""Example only.\n'
                'gate_threshold = 0.95\n'
                '"""\n'
                "excluded.append('league_below_floor')\n")
        found = full_blocks(text)
        self.assertEqual([f["line"] for f in found], [4])


class DecisionLogRepair(unittest.TestCase):
    def test_dates_scope_alias_and_provisional_owner(self):
        from datetime import date
        log = [
            {"id": "LC1", "kind": "lane_choice", "date_wat": "whenever",
             "scope": "x", "owner": "lane 1",
             "review_date": "2026-12-20", "authorizes_rule": True,
             "rule_authority": True},
            {"id": "PV1", "kind": "provisional",
             "date_wat": "2026-12-25", "scope": "funnel census"},
        ]
        errors = audit.validate_decision_log(
            log, today=date(2026, 12, 25))
        joined = "\n".join(errors)
        self.assertIn("date_wat", joined)
        self.assertIn("scope", joined)
        self.assertIn("review_date", joined)
        self.assertIn("rule authority", joined)
        self.assertIn("owner", joined)

    def test_supersedes_cycle_and_reciprocity(self):
        from datetime import date
        log = [
            {"id": "A", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "Arbiter",
             "exact_words": "a words", "supersedes": "B"},
            {"id": "B", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "Arbiter",
             "exact_words": "b words", "supersedes": "A"},
            {"id": "C", "kind": "peter_decision",
             "date_wat": "2026-12-25", "scope": "Arbiter",
             "exact_words": "c words", "superseded_by": "A"},
        ]
        errors = audit.validate_decision_log(
            log, today=date(2026, 12, 25))
        joined = "\n".join(errors)
        self.assertIn("cycles", joined)
        self.assertIn("reciprocal", joined)


class CliRepair(unittest.TestCase):
    def test_registry_required_and_empty_diff_refused(self):
        import contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            diff = os.path.join(tmp, "empty.diff")
            open(diff, "w").write("")
            registry = os.path.join(tmp, "registry.json")
            with open(registry, "w") as handle:
                json.dump({"entries": [
                    {"id": "D05", "kind": "peter_directive",
                     "date_wat": "2026-12-24", "scope": "Arbiter",
                     "exact_words": "final means final"}]}, handle)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(audit.main(["--diff", diff]), 2)
            import hashlib
            digest = hashlib.sha256(
                open(registry, "rb").read()).hexdigest()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry,
                     "--registry-sha256", digest, "--diff", diff])
            self.assertEqual(code, 2)
            self.assertIn("no change judged", out.getvalue())
            # Lane 339: allow-empty-diff is census reporting only,
            # so the pinned gate line refuses it by name. Census
            # mode keeps it, printed census only.
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry,
                     "--registry-sha256", digest, "--diff", diff,
                     "--allow-empty-diff"])
            self.assertEqual(code, 2)
            self.assertIn("census", out.getvalue().lower())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry, "--census",
                     "--diff", diff, "--allow-empty-diff"])
            self.assertEqual(code, 0)
            self.assertIn("CENSUS ONLY", out.getvalue())
            self.assertIn("no change judged", out.getvalue())

    def test_missing_and_malformed_files_exit_two_named(self):
        import contextlib
        import io
        import tempfile
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = audit.main(
                ["--registry", "/tmp/no-such-registry-264.json",
                 "--diff", "/tmp/no-such-264.diff"])
        self.assertEqual(code, 2)
        self.assertIn("no-such-registry-264", out.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.json")
            open(bad, "w").write("{not json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", bad, "--path", __file__])
            self.assertEqual(code, 2)
            self.assertIn("bad.json", out.getvalue())

    def test_warn_fails_by_default(self):
        import contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            registry = os.path.join(tmp, "registry.json")
            with open(registry, "w") as handle:
                json.dump({"entries": [
                    {"id": "LC1", "kind": "lane_choice",
                     "date_wat": "2026-12-25", "scope": "ranking only",
                     "owner": "lane 212",
                     "review_date": "2026-12-26"}]}, handle)
            diff = os.path.join(tmp, "change.diff")
            with open(diff, "w") as handle:
                handle.write(
                    "+++ b/files/x.py\n@@ -0,0 +2 @@\n"
                    "+# rule-map: LC1 effect=rank\n"
                    "+penalty = league_floor_penalty(leg)\n")
            import hashlib
            digest = hashlib.sha256(
                open(registry, "rb").read()).hexdigest()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(audit.main(
                    ["--registry", registry,
                     "--registry-sha256", digest, "--diff", diff]), 1)

class CallerShapes(unittest.TestCase):
    def test_prose_files_not_judged_config_limits_judged(self):
        docs = ("+++ b/docs/rules.md\n@@ -0,0 +1 @@\n"
                "+Example: MAX_LEGS_PER_LEAGUE = 2 is a cap.\n")
        self.assertEqual(audit.scan_diff(docs, FULL_REGISTRY), [])
        config = ("+++ b/files/config.json\n@@ -0,0 +1 @@\n"
                  '+{"per_league": 2}\n')
        self.assertTrue(audit.scan_diff(config, FULL_REGISTRY))

    def test_registry_prose_skipped_other_json_still_judged(self):
        # The pinned registry is authority input, not shipped code:
        # scope prose naming a rule class must not block itself.
        # Any other JSON config carrying a limit still judges.
        registry = ("+++ b/docs/directive-registry.json\n"
                    "@@ -1,1 +1,2 @@\n"
                    '+{"scope": "no odds ceiling cap gate fence"}\n')
        self.assertEqual(audit.scan_diff(registry, FULL_REGISTRY), [])
        config = ("+++ b/files/config.json\n@@ -1,1 +1,2 @@\n"
                  '+{"per_league_cap": 2}\n')
        self.assertTrue(audit.scan_diff(config, FULL_REGISTRY))

    def test_trailing_annotation_and_replaced_mapping(self):
        findings = audit.scan_text(
            "files/x.py",
            "signed = [r for r in rows if r['watchlist']]  "
            "# rule-map: D05 effect=finality\n", FULL_REGISTRY)
        self.assertEqual([f["verdict"] for f in findings], ["pass"])
        diff = ("+++ b/files/x.py\n@@ -1,2 +1,2 @@\n"
                "-# rule-map: D99 effect=cap\n"
                "+# rule-map: D05 effect=finality\n"
                " MAX_LEGS_PER_LEAGUE = 2\n")
        findings = audit.scan_diff(diff, FULL_REGISTRY)
        self.assertEqual([f["verdict"] for f in findings], ["pass"])




class Lane286Probes(unittest.TestCase):
    """Fresh bypass probes from lane 286 re-review must block."""

    def test_diff_added_body_under_context_condition_blocks(self):
        diff = ("+++ b/files/x.py\n@@ -1,2 +1,3 @@\n"
                " if leg.odds > 2.10:\n"
                "+    continue\n"
                " keep(leg)\n")
        found = [f for f in audit.scan_diff(diff, FULL_REGISTRY)
                 if f["verdict"] == "block"]
        self.assertTrue(found)

    def test_diff_removed_multiline_mapping_rejudges_span(self):
        diff = ("+++ b/files/x.py\n@@ -1,4 +1,3 @@\n"
                "-# rule-map: D05 effect=finality lines=3\n"
                " x = 1\n"
                " MAX_LEGS_PER_LEAGUE = 2\n"
                " MAX_PER_TEAM = 1\n")
        found = [f for f in audit.scan_diff(diff, FULL_REGISTRY)
                 if f["verdict"] == "block"]
        self.assertEqual(len(found), 2)

    def test_annotation_completed_filler_does_not_bind(self):
        found = full_blocks(
            "# rule-map: D05 effect=finality\n"
            "x = (1,\n"
            "     2)\n"
            "MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(found)

    def test_annotation_banana_effect_huge_span_blocks(self):
        found = full_blocks(
            "# rule-map: D05 effect=banana lines=99\n"
            "MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(found)

    def test_annotation_irrelevant_effect_blocks(self):
        found = full_blocks(
            "# rule-map: D05 effect=cap\n"
            "MAX_LEGS_PER_LEAGUE = 2\n")
        self.assertTrue(found)
        self.assertEqual(found[0]["code"],
                         "annotation_effect_irrelevant")

    def test_structural_shapes_block(self):
        shapes = [
            "legs = legs[0:2]\n",
            "legs = legs[-2:]\n",
            "legs = list(islice(sorted(legs, key=rank), 2))\n",
            "eligible = leg.odds <= 2.10\n",
            "pick = leg if leg.odds <= 2.10 else None\n",
            "if (leg.odds >\n        2.10):\n    continue\n",
            "if leg.odds > 2.10:\n    selected = []\n",
            "if not eligible:\n    continue\n",
            "selected.discard(leg)\n",
            "legs.remove(leg)\n",
            "ban_team(team)\n",
            "disallow(team)\n",
        ]
        for shape in shapes:
            self.assertTrue(full_blocks(shape), shape)
        for key in ("perLeague", "per-league"):
            diff = ("+++ b/files/config.json\n@@ -0,0 +1 @@\n"
                    '+{"%s": 2}\n' % key)
            self.assertTrue(audit.scan_diff(diff, FULL_REGISTRY), key)

    def test_registry_floors_and_strict_date_refuse(self):
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": [
                {"id": "D1", "kind": "peter_directive",
                 "date_wat": "2026-12-25", "scope": "cap",
                 "exact_words": "yes"}]})
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": [
                {"id": "D1", "kind": "peter_directive",
                 "date_wat": "2026-12-25 banana",
                 "scope": "Arbiter finality",
                 "exact_words": "Arbiter signs, code books"}]})

    def test_s1_registry_adapter_exact_only_authorises(self):
        registry = audit.load_registry({
            "schema": "directive-registry-v1", "rows": [
                {"id": "D21", "verbatim_status": "exact",
                 "exact_peter_words": "No board should be sent",
                 "date_iso": "2026-12-25",
                 "scope": "shipping halt until issues fixed"},
                {"id": "D04", "verbatim_status": "partial",
                 "exact_peter_words": "fix 3 odds because signup",
                 "date_iso": "2026-12-25", "scope": "three odds"},
                {"id": "D01", "verbatim_status": "unknown",
                 "exact_peter_words": None, "date_iso": "2026-12-24",
                 "scope": "Oracle imported verbatim"}]})
        ok = audit.scan_text(
            "files/x.py",
            "# rule-map: D21 effect=halt\n"
            "if halted: raise SystemExit('halt')\n", registry)
        self.assertEqual([f["verdict"] for f in ok], ["pass"])
        for rid in ("D04", "D01"):
            found = [f for f in audit.scan_text(
                "files/x.py",
                "# rule-map: %s effect=halt\n"
                "if halted: raise SystemExit('halt')\n" % rid,
                registry) if f["verdict"] == "block"]
            self.assertTrue(found, rid)
            self.assertEqual(found[0]["code"], "verbatim_not_exact")

    def test_decision_log_empty_and_authority_keys_refuse(self):
        self.assertTrue(audit.validate_decision_log({"entries": []}))
        log = [{"id": "LC1", "kind": "lane_choice",
                "date_wat": "2026-12-25", "scope": "ranking only",
                "owner": "lane 1", "review_date": "2026-12-26",
                "enforces": True, "rule_power": True}]
        errors = audit.validate_decision_log(log)
        self.assertTrue(any("enforces" in e for e in errors))
        self.assertTrue(any("rule_power" in e for e in errors))

    def test_maths_and_label_false_positives_pass(self):
        text = ("total = cap + floor\n"
                "label = \"excluded\"\n"
                "if league_below_floor:\n"
                "    label = \"below floor\"\n")
        self.assertEqual(full_blocks(text), [])

    def test_registry_hash_pin_cli(self):
        import contextlib
        import hashlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            registry = os.path.join(tmp, "registry.json")
            with open(registry, "w") as handle:
                json.dump({"entries": [
                    {"id": "D05", "kind": "peter_directive",
                     "date_wat": "2026-12-24",
                     "scope": "Arbiter finality",
                     "exact_words": "Arbiter signs, code books"}]},
                    handle)
            digest = hashlib.sha256(
                open(registry, "rb").read()).hexdigest()
            diff = os.path.join(tmp, "change.diff")
            open(diff, "w").write(
                "+++ b/files/x.py\n@@ -0,0 +1 @@\n+x = 1\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry,
                     "--registry-sha256", digest, "--diff", diff])
            self.assertEqual(code, 0)
            self.assertIn(digest, out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry,
                     "--registry-sha256", "0" * 64, "--diff", diff])
            self.assertEqual(code, 2)



class Lane317Probes(unittest.TestCase):
    """Fresh bypass probes from lane 317 re-review must block."""

    def test_diff_nested_added_body_under_context_condition(self):
        diff = ("+++ b/files/x.py\n@@ -1,3 +1,4 @@\n"
                " if leg.odds > 2.10:\n"
                "     if ready:\n"
                "+        continue\n"
                " keep(leg)\n")
        found = [f for f in audit.scan_diff(diff, FULL_REGISTRY)
                 if f["verdict"] == "block"]
        self.assertTrue(found)

    def test_rule_condition_body_shapes_block(self):
        bodies = [
            "    legs = [x for x in legs if x is not leg]\n",
            "    legs = without(legs, leg)\n",
            "    del legs[0]\n",
            "    leg.bookable = False\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    legs = sorted(legs, key=rank)\n"
                  "    total = sum(leg.odds for leg in legs)\n"
                  "    leg.seen = True\n"
                  "    label = 'long odds'\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_structural_rewordings_block(self):
        shapes = [
            "legs = legs[:2+1]\n",
            "legs = legs[2*1:]\n",
            "trim_to_two(legs)\n",
            "legs = keep_best(legs, 2)\n",
            "legs = head(sorted(legs, key=rank), 2)\n",
        ]
        for shape in shapes:
            self.assertTrue(full_blocks(shape), shape)
        for key in ("legsPerLeague", "leagueCap"):
            diff = ("+++ b/files/config.json\n@@ -0,0 +1 @@\n"
                    '+{"%s": 2}\n' % key)
            self.assertTrue(audit.scan_diff(diff, FULL_REGISTRY), key)
        lawful = ("legs = sorted(legs, key=rank)\n"
                  "best = keep_best(legs)\n"
                  "ratio = round(share, 2)\n"
                  "capacity = 100\n"
                  "timeout_seconds = 30\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_removed_annotation_across_hunks_rejudges(self):
        diff = ("+++ b/files/x.py\n"
                "@@ -1,5 +1,4 @@\n"
                "-# rule-map: D05 effect=finality lines=6\n"
                " a = 1\n"
                " b = 2\n"
                " c = 3\n"
                "@@ -20,2 +19,2 @@\n"
                " MAX_LEGS_PER_LEAGUE = 2\n"
                " MAX_PER_TEAM = 1\n")
        found = [f for f in audit.scan_diff(diff, FULL_REGISTRY)
                 if f["verdict"] == "block"]
        self.assertEqual(len(found), 2)

    def test_relevance_generic_effect_and_reviewer_warn(self):
        registry = audit.load_registry({"entries": [
            {"id": "D30", "kind": "peter_directive",
             "date_wat": "2026-12-25", "scope": "market population",
             "exact_words": "every market considered in turn"}]})
        found = audit.scan_text(
            "files/x.py",
            "# rule-map: D30 effect=market\n"
            "MAX_LEGS_PER_LEAGUE = 2\n", registry)
        self.assertEqual([f["verdict"] for f in found], ["block"])
        # Reviewer acceptance of an irrelevant effect warns, never
        # passes mapped, and a generic reviewer name blocks.
        found = audit.scan_text(
            "files/x.py",
            "# rule-map: D05 effect=cap reviewer=lane317\n"
            "MAX_LEGS_PER_LEAGUE = 2\n", FULL_REGISTRY)
        self.assertEqual([f["verdict"] for f in found], ["warn"])
        self.assertEqual(found[0]["code"],
                         "annotation_effect_reviewer_accepted")
        found = audit.scan_text(
            "files/x.py",
            "# rule-map: D05 effect=cap reviewer=anyone\n"
            "MAX_LEGS_PER_LEAGUE = 2\n", FULL_REGISTRY)
        self.assertEqual([f["verdict"] for f in found], ["block"])

    def test_registry_pin_required_and_contract_keys_closed(self):
        import contextlib
        import hashlib
        import io
        import tempfile
        with self.assertRaises(ValueError):
            audit.load_registry({"entries": [
                {"id": "LC9", "kind": "lane_choice",
                 "date_wat": "2026-12-25", "scope": "ranking only",
                 "owner": "lane 1", "review_date": "2027-06-30",
                 "enforces": True, "rule_power": True}]})
        with tempfile.TemporaryDirectory() as tmp:
            registry = os.path.join(tmp, "registry.json")
            with open(registry, "w") as handle:
                json.dump({"entries": [
                    {"id": "D99", "kind": "peter_directive",
                     "date_wat": "2026-12-25",
                     "scope": "maximum legs cap",
                     "exact_words": "invented words claiming a cap"}]},
                    handle)
            digest = hashlib.sha256(
                open(registry, "rb").read()).hexdigest()
            diff = os.path.join(tmp, "change.diff")
            open(diff, "w").write(
                "+++ b/files/x.py\n@@ -0,0 +2 @@\n"
                "+# rule-map: D99 effect=cap\n"
                "+MAX_LEGS_PER_LEAGUE = 2\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry, "--diff", diff])
            self.assertEqual(code, 2)
            self.assertIn("registry-sha256", out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry, "--diff", diff,
                     "--census"])
            self.assertEqual(code, 0)
            self.assertIn("CENSUS ONLY", out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = audit.main(
                    ["--registry", registry,
                     "--registry-sha256", digest, "--diff", diff])
            self.assertEqual(code, 0)

class Lane339Probes(unittest.TestCase):
    """Fresh bypass probes from lane 339 re-review must block."""

    def test_flag_writes_and_slice_filter_body_block(self):
        bodies = [
            "    setattr(leg, 'bookable', False)\n",
            "    setattr(leg, 'eligible', False)\n",
            "    leg.update(bookable=False)\n",
            "    leg.update({'eligible': False})\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        league = ("if league_count > 2:\n"
                  "    legs[:] = [l for l in legs if l.ok]\n")
        self.assertTrue(full_blocks(league), league)
        lawful = ("if leg.odds > 2.10:\n"
                  "    setattr(leg, 'seen', True)\n"
                  "    leg.update(label='long odds')\n"
                  "    legs[:] = sorted(legs, key=rank)\n"
                  "    labels[:] = [l.label for l in legs]\n")
        self.assertEqual(full_blocks(lawful), [])
        standalone = "legs[:] = [l for l in legs if l.ok]\n"
        self.assertEqual(full_blocks(standalone), [])

    def test_count_in_name_helpers_block(self):
        shapes = [
            "legs = first_two(legs)\n",
            "legs = take_two(legs)\n",
            "legs = choose_two(legs)\n",
            "legs = best_two(legs)\n",
            "legs = pick_top_two(legs)\n",
            "legs = top2(legs)\n",
        ]
        for shape in shapes:
            self.assertTrue(full_blocks(shape), shape)
        lawful = ("legs = trim(legs)\n"
                  "best = keep_best(legs)\n"
                  "top = head(legs)\n"
                  "name = first_name(leg)\n"
                  "snap = take_snapshot(legs)\n"
                  "effort = best_effort(legs)\n"
                  "picked = pick_top(legs)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_generic_selection_effect_blocks(self):
        registry = audit.load_registry({"entries": [
            {"id": "D31", "kind": "peter_directive",
             "date_wat": "2026-12-25", "scope": "selection population",
             "exact_words": "selection considered in turn"}]})
        for effect in ("selection", "select"):
            found = audit.scan_text(
                "files/x.py",
                "# rule-map: D31 effect=%s\n"
                "MAX_LEGS_PER_LEAGUE = 2\n" % effect, registry)
            self.assertEqual([f["verdict"] for f in found], ["block"],
                             effect)

    def test_allow_flags_refuse_in_gate_mode(self):
        import contextlib
        import hashlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            registry = os.path.join(tmp, "registry.json")
            with open(registry, "w") as handle:
                json.dump({"entries": [
                    {"id": "LC1", "kind": "lane_choice",
                     "date_wat": "2026-12-25", "scope": "ranking only",
                     "owner": "lane 212",
                     "review_date": "2027-06-30"}]}, handle)
            digest = hashlib.sha256(
                open(registry, "rb").read()).hexdigest()
            warn_diff = os.path.join(tmp, "warn.diff")
            with open(warn_diff, "w") as handle:
                handle.write(
                    "+++ b/files/x.py\n@@ -0,0 +2 @@\n"
                    "+# rule-map: LC1 effect=rank\n"
                    "+penalty = league_floor_penalty(leg)\n")
            empty_diff = os.path.join(tmp, "empty.diff")
            open(empty_diff, "w").write("")
            pinned = ["--registry", registry,
                      "--registry-sha256", digest]
            for extra, diff in ((["--allow-warn"], warn_diff),
                                (["--allow-empty-diff"], empty_diff)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = audit.main(pinned + ["--diff", diff] + extra)
                self.assertEqual(code, 2, extra)
                self.assertIn("census", out.getvalue().lower())
            # Census mode keeps both flags, printed census only.
            for extra, diff in ((["--allow-warn"], warn_diff),
                                (["--allow-empty-diff"], empty_diff)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = audit.main(
                        ["--registry", registry, "--census",
                         "--diff", diff] + extra)
                self.assertEqual(code, 0, extra)
                self.assertIn("CENSUS ONLY", out.getvalue())

    def test_reviewer_shape_limit_warns_never_passes(self):
        # Named limit: a dotted handle or lane number shape is not
        # identity proof. It warns, warns fail by default, and the
        # coordinator verifies acceptance before clearing.
        for reviewer in ("anyone.smith", "peter.archibong",
                         "lane999"):
            found = audit.scan_text(
                "files/x.py",
                "# rule-map: D05 effect=cap reviewer=%s\n"
                "MAX_LEGS_PER_LEAGUE = 2\n" % reviewer, FULL_REGISTRY)
            self.assertEqual([f["verdict"] for f in found], ["warn"],
                             reviewer)


class Lane364Probes(unittest.TestCase):
    """Fresh bypass probes from lane 364 re-review must block."""

    def test_dict_update_flag_anywhere_blocks(self):
        bodies = [
            "    leg.update({'label': 'x', 'eligible': False})\n",
            "    leg.update({'eligible': False, 'label': 'x'})\n",
            "    leg.update(label='x', eligible=False)\n",
            "    leg.update({'label': 'x', 'note': 'y',"
            " 'bookable': False})\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    leg.update({'label': 'x', 'note': 'y'})\n"
                  "    leg.update(label='x', seen=True)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_widened_helper_verbs_and_numbers_block(self):
        shapes = [
            "legs = grab_two(legs)\n",
            "legs = shortlist_two(legs)\n",
            "legs = first_eleven(legs)\n",
            "legs = grab2(legs)\n",
            "legs = top2_legs(legs)\n",
            "legs = take_3_legs(legs)\n",
        ]
        for shape in shapes:
            self.assertTrue(full_blocks(shape), shape)

    def test_lawful_digit_suffix_names_pass(self):
        lawful = ("report = top2_report(legs)\n"
                  "head = first2chars(name)\n"
                  "wait = take2_minutes(legs)\n"
                  "rows = first_two_reports(legs)\n")
        self.assertEqual(full_blocks(lawful), [])


class Lane383Probes(unittest.TestCase):
    """Ordinary update spellings from lane 383 must block."""

    def test_update_spellings_flag_anywhere_block(self):
        bodies = [
            "    leg.update(**{'label': 'x', 'eligible': False})\n",
            "    leg.update(dict(label='x', eligible=False))\n",
            "    leg.update([('label', 'x'), ('eligible', False)])\n",
            "    leg.update((('label', 'x'), ('bookable', False)))\n",
            "    leg.update(dict([('label', 'x'),"
            " ('eligible', False)]))\n",
            "    leg.update({'label': 'x', 'eligible': 0})\n",
            "    leg.update(label='x', eligible=0)\n",
            "    leg.update(**{'label': 'x', 'eligible': None})\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    leg.update(**{'label': 'eligible'})\n"
                  "    leg.update(dict(label='x', seen=True))\n"
                  "    leg.update([('label', 'x'), ('seen', 0)])\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_helper_low_shapes_block(self):
        shapes = [
            "legs = trim_eleven(legs)\n",
            "legs = grab_legs2(legs)\n",
            "legs = shortlist_legs2(legs)\n",
            "legs = top2_leg(legs)\n",
            "legs = take2_leg(legs)\n",
            "legs = grab_twentyone(legs)\n",
            "legs = first_twentyone(legs)\n",
            "legs = grab_twentyone_legs(legs)\n",
        ]
        for shape in shapes:
            self.assertTrue(full_blocks(shape), shape)
        lawful = ("report = trim_eleven_reports(legs)\n"
                  "report = grab_legs2_report(legs)\n"
                  "report = first_twentyone_reports(legs)\n")
        self.assertEqual(full_blocks(lawful), [])


class Lane403Probes(unittest.TestCase):
    """Structural update statements from lane 403 must block."""

    def test_multiline_and_composite_updates_block(self):
        bodies = [
            "    leg.update({\n"
            "        'label': 'x',\n"
            "        'eligible': False})\n",
            "    leg.update(\n"
            "        label='x',\n"
            "        eligible=False)\n",
            "    leg.update([\n"
            "        ('label', 'x'),\n"
            "        ('eligible', False)])\n",
            "    leg.update([['label', 'x'],"
            " ['eligible', False]])\n",
            "    leg.update((['label', 'x'],"
            " ['bookable', False]))\n",
            "    leg.update({'label': 'a,b',"
            " 'eligible': False})\n",
            "    leg.update(label='a,b', eligible=False)\n",
            "    leg.update([('label', 'a,b'),"
            " ('eligible', False)])\n",
            "    leg.update(label=make_label('a', 'b'),"
            " eligible=False)\n",
            "    leg.update({'label': 'x'}, eligible=False)\n",
            "    leg.update([('label', 'x')], eligible=False)\n",
            "    leg.update(**extra, eligible=False)\n",
            "    leg.update({**extra, 'eligible': False})\n",
            "    leg.update({'eligible': ''})\n",
            "    leg.update({'eligible': []})\n",
            "    leg.update({'eligible': {}})\n",
            "    leg.update({'eligible': ()})\n",
            "    leg.update(eligible='')\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    leg.update({\n"
                  "        'label': 'a,b',\n"
                  "        'seen': 0})\n"
                  "    leg.update(\n"
                  "        label=make_label('a', 'b'),\n"
                  "        seen=True)\n"
                  "    leg.update([['label', 'x'],"
                  " ['seen', False]])\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_other_flag_writes_and_camel_helpers_block(self):
        bodies = [
            "    leg.setdefault('eligible', False)\n",
            "    leg = leg | {'eligible': False}\n",
            "    leg = {**leg, 'eligible': False}\n",
            "    leg |= {'eligible': False}\n",
            "    leg |= dict(eligible=False)\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    leg.setdefault('label', 'x')\n"
                  "    leg = leg | {'label': 'x'}\n"
                  "    leg |= {'seen': False}\n")
        self.assertEqual(full_blocks(lawful), [])
        for shape in ("legs = trimEleven(legs)\n",
                      "legs = grabLegs2(legs)\n"):
            self.assertTrue(full_blocks(shape), shape)
        lawful_helpers = ("report = trimElevenReports(legs)\n"
                          "report = grabLegs2Report(legs)\n")
        self.assertEqual(full_blocks(lawful_helpers), [])


class Lane419Probes(unittest.TestCase):
    """Truthy literals, tuple targets and augmented writes block."""

    def test_truthy_literal_flag_writes_block(self):
        bodies = [
            "    leg.update(eligible=1)\n",
            "    leg.update(eligible='yes')\n",
            "    leg.update(eligible=[1])\n",
            "    leg.update({'bookable': 1})\n",
            "    leg.eligible = 1\n",
            "    leg['bookable'] = 'yes'\n",
            "    setattr(leg, 'eligible', 1)\n",
            "    leg = leg | {'eligible': 1}\n",
            "    leg |= {'eligible': 1}\n",
            "    leg.setdefault('eligible', 1)\n",
            "    leg.update(eligible=True)\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    leg.update(label='yes', seen=1)\n"
                  "    leg.label = 'yes'\n"
                  "    leg['seen'] = 1\n"
                  "    setattr(leg, 'label', 'yes')\n"
                  "    leg = leg | {'label': 'yes'}\n"
                  "    leg |= {'seen': 1}\n"
                  "    leg.setdefault('label', 'yes')\n"
                  "    data = {'eligible': 1}\n"
                  "    report = trimElevenReports(legs)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_tuple_targets_and_augmented_flag_writes_block(self):
        bodies = [
            "    leg.eligible, leg.label = False, 'x'\n",
            "    [leg.bookable, leg.label] = [1, 'x']\n",
            "    (leg.eligible, (leg.label, leg.seen)) ="
            " False, ('x', True)\n",
            "    leg.label, leg.eligible = 'x', 1\n",
            "    leg.eligible, *rest = False, 'x', 'y'\n",
            "    *rest, leg.eligible = 'x', 'y', False\n",
            "    leg.eligible, leg.label, leg.seen ="
            " False, *['x', True]\n",
            "    leg.eligible &= False\n",
            "    leg['eligible'] &= False\n",
            "    leg.eligible |= 1\n",
            "    leg['bookable'] += 1\n",
            "    leg.eligible = other = 1\n",
            "    leg.eligible: bool = 1\n",
        ]
        for body in bodies:
            text = "if leg.odds > 2.10:\n" + body
            self.assertTrue(full_blocks(text), body)
        lawful = ("if leg.odds > 2.10:\n"
                  "    leg.label, leg.seen = 'x', 1\n"
                  "    data, label = {'eligible': 1}, 'x'\n"
                  "    leg.label += 'x'\n"
                  "    leg['seen'] += 1\n")
        self.assertEqual(full_blocks(lawful), [])
        # Lane740 coordinator repair: a runtime variable value
        # in an explicit flag position was the named detector
        # limit and a lawful control here. It now blocks as
        # unjudged_computed_rule, because an unknown value
        # writing the eligibility flag cannot be told apart
        # from an invented fence.
        variable = ("if leg.odds > 2.10:\n"
                    "    leg.eligible = keep\n"
                    "    leg.update(eligible=keep)\n"
                    "    leg.eligible, leg.label = keep, 'x'\n"
                    "    leg.eligible &= keep\n")
        codes = [f["code"] for f in full_blocks(variable)]
        self.assertIn("unjudged_computed_rule", codes)


class Lane740ComputedShapes(unittest.TestCase):
    """Computed flag writes fold or surface unjudged, never clean.

    Coordinator repair of the lane723 named detector limit:
    dynamic keys, aliases, zip pairs, dynamic setattr, variable
    values, earlier mappings and helper merges judge by constant
    folding, and a shape that cannot be judged blocks as
    unjudged_computed_rule in a flag write position. Ordinary
    use outside rule containers and mapped annotations pass.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_dynamic_key_folds_and_runtime_key_unjudged(self):
        folded = [
            "leg.update({'elig' + 'ible': False})\n",
            "leg.update({'{}{}'.format('elig', 'ible'): False})\n",
            "leg.update({f\"{'elig'}ible\": False})\n",
            "KEY = 'eligible'\nleg.update({KEY: False})\n",
            "key = 'elig'\nkey = key + 'ible'\n"
            "leg.update({key: False})\n",
            "leg['elig' + 'ible'] = False\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        runtime = ("def apply(key):\n"
                   "    leg.update({key: False})\n")
        self.assertIn("unjudged_computed_rule",
                      self.codes(runtime), runtime)
        lawful = "leg.update({'lab' + 'el': 'x'})\n"
        self.assertEqual(full_blocks(lawful), [])

    def test_zip_pairs_fold_and_runtime_zip_unjudged(self):
        folded = [
            "leg.update(zip(['eligible'], [False]))\n",
            "leg.update(dict(zip(['label', 'eligible'],"
            " ['x', False])))\n",
            "patch = dict(zip(['eligible'], [False]))\n"
            "leg.update(patch)\n",
            "keys = ('eligible',)\n"
            "leg.update(zip(keys, [False]))\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "leg.update(zip(['eligible'], values))\n",
            "leg.update(zip(keys, values))\n",
            "leg.update(zip(keys, [False]))\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("leg.update(zip(['label'], ['x']))\n"
                  "pairs = dict(zip(names, values))\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_variable_value_folds_or_unjudged(self):
        folded = [
            "keep = False\nleg.eligible = keep\n",
            "keep = 'yes'\nleg.update(eligible=keep)\n",
            "keep = 0\nleg.setdefault('eligible', keep)\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "def apply(keep):\n    leg.eligible = keep\n",
            "leg.eligible = decide(leg)\n",
            "keep = False\nkeep = decide(leg)\n"
            "leg.eligible = keep\n",
            "leg.update(eligible=decide(leg))\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("keep = False\nleg.label = keep\n"
                  "leg.update(label=keep)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_update_mapping_variable_and_runtime(self):
        folded = [
            "patch = {'eligible': False}\nleg.update(patch)\n",
            "patch = {'label': 'x'}\n"
            "patch = {'eligible': False}\nleg.update(patch)\n",
            "base = {'label': 'x'}\n"
            "patch = {**base, 'eligible': False}\n"
            "leg.update(patch)\n",
            "patch = dict(eligible=False)\nleg.update(**patch)\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        runtime = ("def apply(patch):\n"
                   "    leg.update(patch)\n")
        self.assertIn("unjudged_computed_rule",
                      self.codes(runtime), runtime)
        lawful = ("patch = {'label': 'x'}\nleg.update(patch)\n"
                  "def load(config, settings):\n"
                  "    config.update(settings)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_aliased_method_blocks_and_unknown_alias_unjudged(self):
        folded = [
            "upd = leg.update\nupd(eligible=False)\n",
            "upd = leg.update\ng = upd\ng({'eligible': False})\n",
            "sd = leg.setdefault\nsd('eligible', False)\n",
            "upd = leg.meta.update\nupd(eligible=False)\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "def apply(method):\n"
            "    fn = getattr(leg, method)\n"
            "    fn(eligible=False)\n",
            "def apply(patch):\n"
            "    upd = leg.update\n"
            "    upd(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("upd = leg.update\nupd(label='x')\n"
                  "render = page.render\nrender(label='x')\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_dynamic_setattr_folds_and_runtime_unjudged(self):
        folded = [
            "setattr(leg, 'elig' + 'ible', False)\n",
            "NAME = 'eligible'\nsetattr(leg, NAME, False)\n",
            "setattr(leg, '{}{}'.format('book', 'able'), 1)\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        runtime = ("def apply(name):\n"
                   "    setattr(leg, name, False)\n")
        self.assertIn("unjudged_computed_rule",
                      self.codes(runtime), runtime)
        lawful = ("def apply(obj, name):\n"
                  "    setattr(obj, name, False)\n"
                  "setattr(leg, 'seen', True)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_helper_merge_folds_or_unjudged(self):
        folded = [
            "def patch():\n    return {'eligible': False}\n"
            "leg.update(patch())\n",
            "def patch(extra):\n    return extra\n"
            "leg.update(patch({'eligible': False}))\n",
            "def patch():\n"
            "    return {'elig' + 'ible': False}\n"
            "leg.update(patch())\n",
            "leg = merge_patch(leg, {'eligible': False})\n",
        ]
        for text in folded:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "def patch():\n    return build_patch()\n"
            "leg.update(patch())\n",
            "def patch():\n    return patch()\n"
            "leg.update(patch())\n",
            "def apply(extra):\n"
            "    leg = merge_patch(leg, extra)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("def patch():\n    return {'label': 'x'}\n"
                  "leg.update(patch())\n"
                  "def render(page):\n    return page.title\n"
                  "title = render(page)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_obfuscation_neighbours_block(self):
        folded = [
            "object.__setattr__(leg, 'eligible', False)\n",
            "leg.__dict__['eligible'] = False\n",
            "vars(leg)['eligible'] = False\n",
            "leg.__dict__.update(eligible=False)\n",
            "vars(leg).update(eligible=False)\n",
            "leg.__dict__ = {'eligible': False}\n",
            "put = setattr\nput(leg, 'eligible', False)\n",
            "getattr(leg, 'update')(eligible=False)\n",
        ]
        for text in folded:
            self.assertTrue(full_blocks(text), text)
        lawful = ("object.__setattr__(leg, 'seen', True)\n"
                  "leg.__dict__['seen'] = True\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_ordinary_apply_and_set_update_stay_clean(self):
        lawful = (
            "apply_contract(out, cfg, eligible=ranked)\n"
            "legs = apply_combined_odds(cat, legs, cfg)\n"
            "clean_fixtures.update(str(leg) for leg in legs)\n"
            "seen_legs.update(['a', 'b'])\n"
            "def build_leg():\n    return make_leg()\n"
            "leg = build_leg()\n"
            "process(leg, {'label': 'x'})\n"
            "def copy_leg(v):\n    leg = dict(v)\n    return leg\n"
            "legs[legs.index(lowest)] = cand\n"
            "counts = {'eligible': 0}\n"
            "def tally(counts, more):\n"
            "    counts.update(more)\n"
            "flagged_slips[name] = list(flags)\n"
            "legs[:] = sorted(legs, key=rank)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_mapped_computed_shape_passes(self):
        text = ("# rule-map: D05 effect=finality lines=2\n"
                "upd = leg.update\n"
                "upd(eligible=False)\n")
        self.assertEqual(full_blocks(text), [])
        text = ("# rule-map: D05 effect=finality\n"
                "leg.update(zip(['eligible'], [False]))\n")
        self.assertEqual(full_blocks(text), [])


class Lane754FailOpen(unittest.TestCase):
    """Lane748 fail-open shapes judge like their literal spellings.

    Subscript keys built by concatenation or a call, runtime
    writes through vars, tracked mappings mutated at runtime,
    and renamed containers surface unjudged instead of passing
    clean. Arithmetic indexing, unhinted vars, known label
    mutation, and unhinted config aliases stay clean.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_subscript_concat_call_runtime_key_blocks(self):
        folded = "suffix = 'ible'\nleg['elig' + suffix] = False\n"
        self.assertIn("unmapped_rule", self.codes(folded), folded)
        unjudged = [
            "def apply(suffix):\n"
            "    leg['elig' + suffix] = False\n",
            "leg[make_key()] = False\n",
            "def apply(suffix):\n"
            "    leg['elig{}'.format(suffix)] = False\n",
            "def apply(prefix, suffix):\n"
            "    leg[prefix + suffix] = False\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("row[i + 1] = cand\n"
                  "leg[i * 2] = cand\n"
                  "leg[-1] = cand\n"
                  "rows[name] = cand\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_vars_runtime_write_blocks_unhinted_clean(self):
        unjudged = [
            "def apply(patch):\n"
            "    vars(leg).update(patch)\n",
            "def apply(key):\n"
            "    vars(leg)[key] = False\n",
            "vars(leg).update(build_patch())\n",
            "def apply(key):\n"
            "    vars(leg).setdefault(key, False)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("def apply(obj, patch, key):\n"
                  "    vars(obj).update(patch)\n"
                  "    vars(obj)[key] = False\n"
                  "vars(leg)['seen'] = True\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_tracked_mapping_runtime_mutation_blocks_flow(self):
        unjudged = [
            "patch = {'label': 'x'}\n"
            "patch.update(extra)\n"
            "leg.update(patch)\n",
            "def apply(key):\n"
            "    patch = {'label': 'x'}\n"
            "    patch[key] = False\n"
            "    leg.update(patch)\n",
            "def apply(key):\n"
            "    patch = {'label': 'x'}\n"
            "    patch.setdefault(key, False)\n"
            "    leg.update(patch)\n",
            "patch = {'label': 'x'}\n"
            "upd = patch.update\n"
            "upd(extra)\n"
            "leg.update(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        flagged = ("patch = {'label': 'x'}\n"
                   "patch.update(eligible=False)\n")
        self.assertIn("unmapped_rule", self.codes(flagged), flagged)
        lawful = ("patch = {'label': 'x'}\n"
                  "patch.update({'label': 'y'})\n"
                  "leg.update(patch)\n"
                  "other = {'label': 'x'}\n"
                  "other['label'] = 'y'\n"
                  "leg.update(other)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_renamed_container_carries_hint(self):
        unjudged = [
            "def apply(patch):\n"
            "    thing = leg\n"
            "    thing.update(patch)\n",
            "def apply(patch):\n"
            "    thing = leg\n"
            "    other = thing\n"
            "    other.update(patch)\n",
            "def apply(key):\n"
            "    thing = leg\n"
            "    thing[key] = False\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("def apply(settings):\n"
                  "    thing = config\n"
                  "    thing.update(settings)\n"
                  "def reset(patch):\n"
                  "    thing = leg\n"
                  "    thing = config\n"
                  "    thing.update(patch)\n")
        self.assertEqual(full_blocks(lawful), [])


class Lane754PlainData(unittest.TestCase):
    """Merge-shaped plain data judges at flow, not by spelling.

    A counts dict built by unpacking, union, augmented union,
    dict call, or a helper return holds data and stays clean
    until it flows into a flag write position, matching the
    plain dict spelling. The same shapes into a hinted leg
    target, and any flow into a leg, still block.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_counts_merge_spellings_stay_clean(self):
        lawful = [
            "counts = {**base, 'eligible': 0}\n",
            "counts = base | {'eligible': 0}\n",
            "counts = {}\ncounts |= {'eligible': 0}\n",
            "counts = dict(base, eligible=0)\n",
            "def patch():\n    return {'eligible': 0}\n"
            "counts = patch()\n",
            "counts = {'eligible': 0}\n",
            "report = {**base, 'label': 'x'}\n",
        ]
        for text in lawful:
            self.assertEqual(full_blocks(text), [], text)

    def test_counts_block_on_flow_into_leg(self):
        blocked = [
            "counts = {**base, 'eligible': 0}\n"
            "leg.update(counts)\n",
            "counts = base | {'eligible': 0}\n"
            "leg.update(counts)\n",
            "counts = {}\ncounts |= {'eligible': 0}\n"
            "leg.update(counts)\n",
            "counts = dict(base, eligible=0)\n"
            "leg.update(counts)\n",
            "def patch():\n    return {'eligible': 0}\n"
            "counts = patch()\n"
            "leg.update(counts)\n",
        ]
        for text in blocked:
            self.assertIn("unmapped_rule", self.codes(text), text)

    def test_hinted_target_merge_spellings_block(self):
        blocked = [
            "leg = {**base, 'eligible': False}\n",
            "leg = base | {'eligible': False}\n",
            "leg |= {'eligible': False}\n",
            "leg = dict(base, eligible=False)\n",
            "def patch():\n    return {'eligible': False}\n"
            "leg = patch()\n",
        ]
        for text in blocked:
            self.assertIn("unmapped_rule", self.codes(text), text)


class Lane763WalrusTrackedGetattr(unittest.TestCase):
    """Lane760 rename and flow spellings judge like literal ones.

    A walrus rename binds the hint, a tracked flag mapping
    assigned into a hinted target judges its tracked state,
    and a runtime write through getattr dict unwraps exactly
    as vars unwraps. Unhinted walrus, walrus arithmetic, plain
    counts into leg, label-only tracked mappings, and getattr
    of an unhinted receiver stay clean.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_walrus_rename_binds_hint(self):
        unjudged = [
            "def apply(patch):\n"
            "    (thing := leg).update(patch)\n",
            "def apply(patch):\n"
            "    x = (thing := leg)\n"
            "    thing.update(patch)\n",
            "def apply(key):\n"
            "    (thing := leg)[key] = False\n",
            "def apply(key):\n"
            "    (thing := leg).setdefault(key, False)\n",
            "def apply(patch):\n"
            "    if (thing := leg):\n"
            "        thing.update(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        flagged = "(thing := leg).update({'eligible': False})\n"
        self.assertIn("unmapped_rule", self.codes(flagged), flagged)
        lawful = ("def apply(settings, i):\n"
                  "    (thing := config).update(settings)\n"
                  "    row[(n := i + 1)] = cand\n"
                  "def reset(patch):\n"
                  "    (thing := leg)\n"
                  "    (thing := config)\n"
                  "    thing.update(patch)\n"
                  "(thing := leg)['seen'] = True\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_tracked_mapping_into_hinted_target(self):
        unmapped = [
            "patch = {'eligible': False}\nleg = patch\n",
            "patch = {'eligible': False}\n"
            "other = patch\nleg = other\n",
            "patch = {'eligible': False}\n"
            "leg: dict = patch\n",
            "patch = {'eligible': False}\n"
            "leg, x = patch, 1\n",
            "patch = {'eligible': False}\n(leg := patch)\n",
        ]
        for text in unmapped:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "patch = {**extra}\nleg = patch\n",
            "patch = {'label': 'x'}\n"
            "patch.update(extra)\nleg = patch\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("counts = {'total': 0}\nleg = counts\n"
                  "patch = {'label': 'x'}\nleg = patch\n"
                  "flagged = {'eligible': False}\n"
                  "counts = flagged\n")
        self.assertEqual(full_blocks(lawful), [])
        field_writes = ("patch = {'label': 'x'}\n"
                        "leg['labels'] = patch\n"
                        "trial = list(legs)\n"
                        "legs[:] = trial\n")
        self.assertEqual(full_blocks(field_writes), [])

    def test_getattr_dict_runtime_write_blocks(self):
        unjudged = [
            "def apply(patch):\n"
            "    getattr(leg, '__dict__').update(patch)\n",
            "def apply(key):\n"
            "    getattr(leg, '__dict__')[key] = False\n",
            "def apply(key):\n"
            "    getattr(leg, '__dict__').setdefault(key, False)\n",
            "attr = '__dict__'\n"
            "def apply(patch):\n"
            "    getattr(leg, attr).update(patch)\n",
            "def apply(patch):\n"
            "    thing = leg\n"
            "    getattr(thing, '__dict__').update(patch)\n",
            "def apply(name, patch):\n"
            "    getattr(leg, name).update(patch)\n",
            "patch = {'label': 'x'}\n"
            "getattr(patch, name).update(extra)\n"
            "leg.update(patch)\n",
            "patch = {'label': 'x'}\n"
            "getattr(patch, name)[key] = False\n"
            "leg.update(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        flagged = ("getattr(leg, '__dict__')"
                   ".update({'eligible': False})\n")
        self.assertIn("unmapped_rule", self.codes(flagged), flagged)
        lawful = ("def apply(patch, key):\n"
                  "    getattr(config, '__dict__').update(patch)\n"
                  "    getattr(config, '__dict__')[key] = False\n"
                  "    getattr(leg, 'label').update(patch)\n")
        self.assertEqual(full_blocks(lawful), [])


class Lane787TargetWalrusCopyProducer(unittest.TestCase):
    """Lane777 lows judge like their value-side spellings.

    A walrus bound only in a subscript target key, a del
    subscript, or an annotation carries the hint to a later
    runtime write. A copy producer into a hinted target
    judges its source mapping like dict of that mapping:
    flagged blocks unmapped, unknown blocks unjudged, plain
    counts and label-only sources stay clean, and a copy
    into an unhinted name stays plain data until flow.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_target_side_walrus_binds_hint(self):
        unjudged = [
            "def apply(patch):\n"
            "    box[(thing := leg)] = 1\n"
            "    thing.update(patch)\n",
            "def apply(key):\n"
            "    box[(thing := leg)] = 1\n"
            "    thing[key] = False\n",
            "def apply(key):\n"
            "    box[(thing := leg)] = 1\n"
            "    thing.setdefault(key, False)\n",
            "def apply(patch):\n"
            "    del box[(thing := leg)]\n"
            "    thing.update(patch)\n",
            "def apply(patch):\n"
            "    x: (thing := leg) = 1\n"
            "    thing.update(patch)\n",
            "def apply(patch):\n"
            "    x: (thing := leg)\n"
            "    thing.update(patch)\n",
            "def apply(patch):\n"
            "    box[(thing := leg)] += 1\n"
            "    thing.update(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        flagged = ("box[(thing := leg)] = 1\n"
                   "thing.update({'eligible': False})\n")
        self.assertIn("unmapped_rule", self.codes(flagged),
                      flagged)
        lawful = ("def apply(settings, i):\n"
                  "    box[(thing := config)] = 1\n"
                  "    thing.update(settings)\n"
                  "    box[(n := i + 1)] = cand\n"
                  "    del box[(other := config)]\n"
                  "    other.update(settings)\n"
                  "    x: (label := config) = 1\n"
                  "    label.update(settings)\n"
                  "(thing := leg)['seen'] = True\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_copy_producer_into_hinted_target(self):
        unmapped = [
            "patch = {'eligible': False}\nleg = patch.copy()\n",
            "leg = {'eligible': False}.copy()\n",
            "patch = {'eligible': False}\n"
            "leg: dict = patch.copy()\n",
            "patch = {'eligible': False}\n(leg := patch.copy())\n",
            "patch = {'eligible': False}\n"
            "leg, x = patch.copy(), 1\n",
            "patch = {'eligible': False}\n"
            "counts = patch.copy()\nleg.update(counts)\n",
            "patch = {'eligible': False}\n"
            "leg.update(patch.copy())\n",
            "import copy\n"
            "patch = {'eligible': False}\n"
            "leg = copy.deepcopy(patch)\n",
            "from copy import deepcopy\n"
            "patch = {'eligible': False}\n"
            "leg = deepcopy(patch)\n",
        ]
        for text in unmapped:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "def apply(patch):\n    leg = patch.copy()\n",
            "patch = {**extra}\nleg = patch.copy()\n",
            "patch = {'label': 'x'}\n"
            "patch.update(extra)\nleg = patch.copy()\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("counts = {'total': 0}\nleg = counts.copy()\n"
                  "patch = {'label': 'x'}\nleg = patch.copy()\n"
                  "flagged = {'eligible': False}\n"
                  "counts = flagged.copy()\n"
                  "leg = leg.copy()\n")
        self.assertEqual(full_blocks(lawful), [])
        field_writes = ("patch = {'label': 'x'}\n"
                        "leg['labels'] = patch.copy()\n"
                        "leg['goal_verifier'] = "
                        "copy.deepcopy(gv)\n"
                        "leg.labels = dict(patch)\n"
                        "leg['labels'] = {**patch}\n")
        self.assertEqual(full_blocks(field_writes), [])


class Lane802CopyFunctionLambdaDefault(unittest.TestCase):
    """Lane793 lows judge like their sibling spellings.

    The standard library copy function in its copy.copy,
    from-import copy, and dict.copy spellings judges its one
    argument exactly as patch.copy() and deepcopy judge
    theirs: flagged blocks unmapped, unknown blocks
    unjudged, plain counts and label-only stay clean, and a
    copy call carrying extra arguments or keywords stays an
    unknown producer. Lambda defaults and keyword defaults
    evaluate in the enclosing scope, so a walrus there binds
    the hint for a later write; the lambda body is never
    descended into, so a walrus bound only in the body stays
    the named limit.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_copy_function_into_hinted_target(self):
        unmapped = [
            "import copy\n"
            "patch = {'eligible': False}\n"
            "leg = copy.copy(patch)\n",
            "from copy import copy\n"
            "patch = {'eligible': False}\n"
            "leg = copy(patch)\n",
            "patch = {'eligible': False}\n"
            "leg = dict.copy(patch)\n",
            "import copy\n"
            "patch = {'eligible': False}\n"
            "leg, x = copy.copy(patch), 1\n",
            "import copy\n"
            "patch = {'eligible': False}\n"
            "(leg := copy.copy(patch))\n",
            "import copy\n"
            "patch = {'eligible': False}\n"
            "counts = copy.copy(patch)\nleg.update(counts)\n",
            "import copy\n"
            "patch = {'eligible': False}\n"
            "leg.update(copy.copy(patch))\n",
        ]
        for text in unmapped:
            self.assertIn("unmapped_rule", self.codes(text), text)
        unjudged = [
            "import copy\n"
            "def apply(patch):\n    leg = copy.copy(patch)\n",
            "from copy import copy\n"
            "def apply(patch):\n    leg = copy(patch)\n",
            "def apply(patch):\n    leg = dict.copy(patch)\n",
            "import copy\n"
            "patch = {**extra}\nleg = copy.copy(patch)\n",
            "import copy\n"
            "patch = {'label': 'x'}\n"
            "patch.update(extra)\nleg = copy.copy(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        lawful = ("import copy\n"
                  "counts = {'total': 0}\n"
                  "leg = copy.copy(counts)\n"
                  "patch = {'label': 'x'}\n"
                  "leg = dict.copy(patch)\n"
                  "flagged = {'eligible': False}\n"
                  "counts = copy.copy(flagged)\n"
                  "leg = copy.copy(leg)\n"
                  "leg = copy.copy(flagged, 1)\n"
                  "leg = copy.copy(x=flagged)\n"
                  "leg = flagged.copy(1)\n")
        self.assertEqual(full_blocks(lawful), [])

    def test_lambda_default_walrus_binds_hint(self):
        unjudged = [
            "def apply(patch):\n"
            "    g = lambda x=(thing := leg): x\n"
            "    thing.update(patch)\n",
            "g = lambda x=(thing := leg): x\n"
            "def apply(patch):\n"
            "    thing.update(patch)\n",
            "def apply(patch):\n"
            "    g = lambda *, x=(thing := leg): x\n"
            "    thing.update(patch)\n",
            "def apply(key):\n"
            "    g = lambda x=(thing := leg): x\n"
            "    thing[key] = False\n",
            "def apply(key):\n"
            "    g = lambda x=(thing := leg): x\n"
            "    thing.setdefault(key, False)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        flagged = ("g = lambda x=(thing := leg): x\n"
                   "thing.update({'eligible': False})\n")
        self.assertIn("unmapped_rule", self.codes(flagged),
                      flagged)
        lawful = ("def apply(settings, i):\n"
                  "    g = lambda x=(thing := config): x\n"
                  "    thing.update(settings)\n"
                  "    h = lambda x=(n := i + 1): x\n"
                  "    box[n] = cand\n"
                  "def later(patch):\n"
                  "    g = lambda: (thing := leg)\n"
                  "    thing.update(patch)\n"
                  "g = lambda x=(thing := leg): x\n"
                  "thing['seen'] = True\n")
        self.assertEqual(full_blocks(lawful), [])


class Lane814CopyImportAlias(unittest.TestCase):
    """Lane810 low: aliased copy imports judge like plain ones.

    import copy as c, from copy import copy as cp, and from
    copy import deepcopy as dc are the same standard library
    producers lane802 judged under their plain spellings, so
    a flagged source into a hinted target blocks unmapped,
    an unknown source blocks unjudged, and plain counts and
    label-only sources stay clean. An alias rebound by
    assignment, parameter, or delete drops the mapping.
    Assignment alias, subclass, chain, and getattr spellings
    stay named unknown producer and reflection limits, and
    foo.copy stays clean: the fix reads the import binding,
    never every one-argument method named copy.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_aliased_copy_flagged_blocks(self):
        unmapped = [
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "leg = c.copy(patch)\n",
            "from copy import copy as cp\n"
            "patch = {'eligible': False}\n"
            "leg = cp(patch)\n",
            "from copy import deepcopy as dc\n"
            "patch = {'eligible': False}\n"
            "leg = dc(patch)\n",
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "leg = c.deepcopy(patch)\n",
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "leg, x = c.copy(patch), 1\n",
            "from copy import copy as cp\n"
            "patch = {'eligible': False}\n"
            "(leg := cp(patch))\n",
            "from copy import copy as cp\n"
            "patch = {'eligible': False}\n"
            "counts = cp(patch)\nleg.update(counts)\n",
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "leg.update(c.copy(patch))\n",
            "def apply():\n"
            "    import copy as c\n"
            "    patch = {'eligible': False}\n"
            "    leg = c.copy(patch)\n",
            "def apply():\n"
            "    from copy import deepcopy as dc\n"
            "    patch = {'eligible': False}\n"
            "    leg = dc(patch)\n",
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "def apply():\n"
            "    leg = c.copy(patch)\n",
            "if flag:\n"
            "    import copy as c\n"
            "patch = {'eligible': False}\n"
            "leg = c.copy(patch)\n",
            "try:\n"
            "    import copy as c\n"
            "except ImportError:\n"
            "    c = fallback\n"
            "patch = {'eligible': False}\n"
            "leg = c.copy(patch)\n",
            "import copy as c\n"
            "if flag:\n"
            "    c = make()\n"
            "patch = {'eligible': False}\n"
            "leg = c.copy(patch)\n",
        ]
        for text in unmapped:
            self.assertIn("unmapped_rule", self.codes(text), text)

    def test_aliased_copy_unknown_blocks(self):
        unjudged = [
            "import copy as c\n"
            "def apply(patch):\n    leg = c.copy(patch)\n",
            "from copy import copy as cp\n"
            "def apply(patch):\n    leg = cp(patch)\n",
            "from copy import deepcopy as dc\n"
            "def apply(patch):\n    leg = dc(patch)\n",
            "from copy import copy as cp\n"
            "patch = {**extra}\nleg = cp(patch)\n",
            "def outer():\n"
            "    import copy as c\n"
            "    def inner(patch):\n"
            "        leg = c.copy(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)

    def test_aliased_copy_plain_and_shadowed_clean(self):
        lawful = (
            "import copy as c\n"
            "from copy import copy as cp\n"
            "from copy import deepcopy as dc\n"
            "counts = {'total': 0}\n"
            "leg = c.copy(counts)\n"
            "leg = cp(counts)\n"
            "leg = dc(counts)\n"
            "patch = {'label': 'x'}\n"
            "leg = c.copy(patch)\n"
            "flagged = {'eligible': False}\n"
            "counts = c.copy(flagged)\n"
            "leg = c.copy(leg)\n"
            "leg = c.copy(flagged, 1)\n"
            "leg = cp(x=flagged)\n"
            "leg = foo.copy(flagged)\n")
        self.assertEqual(full_blocks(lawful), [])
        shadowed = (
            "import copy as c\n"
            "from copy import copy as cp\n"
            "flagged = {'eligible': False}\n"
            "c = make()\n"
            "leg = c.copy(flagged)\n"
            "cp = make()\n"
            "leg = cp(flagged)\n"
            "def apply(c, cp):\n"
            "    leg = c.copy(flagged)\n"
            "    leg = cp(flagged)\n")
        self.assertEqual(full_blocks(shadowed), [])
        cleared = (
            "import copy as c\n"
            "flagged = {'eligible': False}\n"
            "if flag:\n"
            "    c = make()\n"
            "else:\n"
            "    c = other()\n"
            "leg = c.copy(flagged)\n"
            "import copy as d\n"
            "del d\n"
            "leg = d.copy(flagged)\n"
            "import json as j\n"
            "leg = j.copy(flagged)\n"
            "from helpers import copy as hc\n"
            "leg = hc(flagged)\n"
            "from .copy import copy as rc\n"
            "leg = rc(flagged)\n")
        self.assertEqual(full_blocks(cleared), [])
        limits = (
            "import copy\n"
            "flagged = {'eligible': False}\n"
            "cp = copy.copy\n"
            "leg = cp(flagged)\n"
            "leg = D.copy(flagged)\n"
            "leg = mod.copy.copy(flagged)\n"
            "leg = getattr(copy, 'copy')(flagged)\n")
        self.assertEqual(full_blocks(limits), [])



class Lane834MatchWalk(unittest.TestCase):
    """Lane825 low: match bodies, guards, and subject are walked.

    The statement walker had no Match case and match_case is
    neither statement nor expression, so an aliased copy import
    inside a case, a flagged update inside a case, a subject
    walrus used in a case, and a guard flag write all passed
    clean where the If and Try spellings block. Match is an
    ordinary conditional spelling, so the whole computed judge
    walks it: subject and guard walrus bind, pattern captures
    bind unknown on the matched path, case bodies judge, and
    copy aliases merge from before the match and every case
    end. A wildcard case with no guard covers every path, so
    clearing the alias in every case stays clean; without a
    wildcard the fall-through path keeps the alias bound.
    """

    def codes(self, text):
        return [f["code"] for f in full_blocks(text)]

    def test_match_case_bodies_judged(self):
        unmapped = [
            # Aliased import and use inside the same case.
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        import copy as c\n"
            "        leg = c.copy(patch)\n",
            # Aliased import in a case, used after the match:
            # that path may have bound the alias.
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        import copy as c\n"
            "    case _:\n"
            "        pass\n"
            "leg = c.copy(patch)\n",
            # Flagged update inside a case, no import involved:
            # the whole computed judge was blind inside match.
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        leg.update(patch)\n",
            # Subject walrus binds for the case body.
            "patch = {'eligible': False}\n"
            "match (thing := leg):\n"
            "    case 1:\n"
            "        thing.update(patch)\n",
            # Guard flag write judges.
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1 if leg.update(patch):\n"
            "        pass\n",
            # Guard walrus binds for the case body.
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1 if (seen := patch):\n"
            "        leg.update(seen)\n",
            # One case clears the alias, another leaves it
            # bound, wildcard present: still may bind after.
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        c = make()\n"
            "    case _:\n"
            "        pass\n"
            "leg = c.copy(patch)\n",
            # Every case clears but no wildcard: the
            # fall-through path keeps the alias bound.
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        c = make()\n"
            "    case 2:\n"
            "        c = other()\n"
            "leg = c.copy(patch)\n",
            # A capture shadowing the alias binds unknown on
            # the matched path only; the next case still sees
            # the import alias.
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case c:\n"
            "        leg = c.copy(patch)\n"
            "    case _:\n"
            "        leg = c.copy(patch)\n",
            # A guarded wildcard covers no fall-through, so
            # clearing in both cases still keeps the alias.
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        c = make()\n"
            "    case _ if flag:\n"
            "        c = other()\n"
            "leg = c.copy(patch)\n",
            # Nested match inside a case judges too.
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        match other:\n"
            "            case 2:\n"
            "                leg.update(patch)\n",
            # Match inside a function body judges.
            "def apply(patch):\n"
            "    match kind:\n"
            "        case 1:\n"
            "            leg.update({'eligible': False})\n",
        ]
        for text in unmapped:
            self.assertIn("unmapped_rule", self.codes(text), text)

    def test_match_unknown_and_captures(self):
        unjudged = [
            # Unknown source copied through an alias bound in
            # a case blocks unjudged, as outside match.
            "def apply(patch):\n"
            "    match kind:\n"
            "        case 1:\n"
            "            import copy as c\n"
            "            leg = c.copy(patch)\n",
            # Runtime update inside a case blocks unjudged.
            "def apply(patch):\n"
            "    match kind:\n"
            "        case 1:\n"
            "            leg.update(patch)\n",
        ]
        for text in unjudged:
            self.assertIn("unjudged_computed_rule",
                          self.codes(text), text)
        # Pattern captures of every shape bind unknown, so a
        # capture named like the alias shadows it in that
        # case, and capture values are not tracked mappings.
        shadowed = (
            "import copy as c\n"
            "from copy import copy as cp\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case {'k': c, **cp}:\n"
            "        leg = c.copy(patch)\n"
            "        leg = cp(patch)\n"
            "    case [c, *cp]:\n"
            "        leg = c.copy(patch)\n"
            "        leg = cp(patch)\n"
            "    case Point(x=c) | [cp]:\n"
            "        leg = c.copy(patch)\n"
            "        leg = cp(patch)\n"
            "    case _:\n"
            "        pass\n")
        self.assertEqual(full_blocks(shadowed), [])

    def test_match_plain_and_cleared_clean(self):
        lawful = (
            "import copy as c\n"
            "counts = {'total': 0}\n"
            "patch = {'label': 'x'}\n"
            "match kind:\n"
            "    case 1:\n"
            "        leg = c.copy(counts)\n"
            "        leg.update(patch)\n"
            "    case {'total': total} if total:\n"
            "        leg.update(counts)\n"
            "    case _:\n"
            "        pass\n")
        self.assertEqual(full_blocks(lawful), [])
        # Clear in every case with a wildcard covering all
        # paths: the alias is unbound after the match.
        cleared = (
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        c = make()\n"
            "    case _:\n"
            "        c = other()\n"
            "leg = c.copy(patch)\n")
        self.assertEqual(full_blocks(cleared), [])
        # A guarded wildcard does not cover every path, so
        # the fall-through keeps the alias: covered in the
        # blocking shapes by the no-wildcard spelling; here
        # the bare capture case clears and covers.
        bare_capture = (
            "import copy as c\n"
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        c = make()\n"
            "    case rest:\n"
            "        c = other()\n"
            "leg = c.copy(patch)\n")
        self.assertEqual(full_blocks(bare_capture), [])
        # An import inside one case does not judge a later
        # case body: only one case runs. It still may bind
        # after the match, covered in the blocking shapes.
        cross_case = (
            "patch = {'eligible': False}\n"
            "match kind:\n"
            "    case 1:\n"
            "        import copy as c\n"
            "    case _:\n"
            "        counts = {'total': 0}\n"
            "        leg = c.copy(counts)\n")
        self.assertEqual(full_blocks(cross_case), [])

    def test_other_statement_forms_audited(self):
        # Same-family audit: async with and async for bodies,
        # assert and raise expressions, and comprehension and
        # conditional walrus already walk or bind; pin them so
        # a future walker change cannot blind them silently.
        unmapped = [
            "async def apply():\n"
            "    patch = {'eligible': False}\n"
            "    async with lock:\n"
            "        leg.update(patch)\n",
            "async def apply():\n"
            "    patch = {'eligible': False}\n"
            "    async for item in stream:\n"
            "        leg.update(patch)\n",
            "patch = {'eligible': False}\n"
            "assert leg.update(patch)\n",
            "patch = {'eligible': False}\n"
            "seen = [leg.update(patch) for item in items]\n",
            "patch = {'eligible': False}\n"
            "seen = leg.update(patch) if flag else None\n",
            "patch = {'eligible': False}\n"
            "try:\n"
            "    pass\n"
            "except Error:\n"
            "    leg.update(patch)\n"
            "finally:\n"
            "    leg.update(patch)\n",
        ]
        for text in unmapped:
            self.assertIn("unmapped_rule", self.codes(text), text)

if __name__ == "__main__":
    unittest.main()
