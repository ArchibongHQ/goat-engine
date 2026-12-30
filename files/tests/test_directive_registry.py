"""Directive registry and brief lint tests, solution S1.

Replay cases are real summary-only lane briefs dispatched 25 Dec 2026.
Each one summarised a directive instead of quoting it. The lint must
refuse every one. A compliant brief quoting the registry must pass.
That pair is the failing-before and passing-after proof for S1.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT / "docs" / "directive-registry.json"
REGISTRY_MD = ROOT / "docs" / "DIRECTIVE-REGISTRY.md"
TEMPLATE = ROOT / "docs" / "LANE-BRIEF-TEMPLATE.md"

_spec = importlib.util.spec_from_file_location(
    "brief_lint", ROOT / "scripts" / "brief_lint.py")
brief_lint = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(brief_lint)

REGISTRY = json.loads(REGISTRY_PATH.read_text())
ROWS = {row["id"]: row for row in REGISTRY["rows"]}

# Replay: summary-only briefs from 25 Dec 2026, before S1 existed.
REPLAY_SUMMARY_ONLY_BRIEFS = {
    "lane212 three odds brief": (
        "Issue lane 1 of 8, owner name Lane 212 Three Odds. Your issue P0: "
        "3 odds plus Enhanced empty, signup Free Trial depends on 3 odds. "
        "No padding invented rule odds gate. Plain full sentences."
    ),
    "lane215 expected goals brief": (
        "Issue lane 5 of 8, owner name Lane 215 Expected Goals Consumption. "
        "Directive: Google AI Mode fills named structured gaps only, no "
        "google_ai downstream tag, uncapped acquisition, exact identity only."
    ),
    "lane232 own brief": (
        "Lane 232 Solution S1 Directive Registry, Peter directive 14:42 WAT "
        "exact Proffer Solutions and Fix all these 6 issues and other issues "
        "permanently. Build registry from lane227 matrix rows."
    ),
}


def compliant_brief(*ids):
    lines = [f"Registry rows: {', '.join(ids)}",
             "Plan-first status: new",
             "Plan: ~/workspace/plans/2026-12-25-example/PLAN.md",
             "Gstack router start: office-hours",
             "Gstack session identifier: example-session",
             "Gstack agents digest read: yes, digest read before dispatch",
             "Gstack review before finishing: independent review named",
             "Gstack closing telemetry: recorded at closeout"]
    for rid in ids:
        row = ROWS[rid]
        if row["verbatim_status"] == "exact":
            lines.append(f'> [{rid} exact] "{row["exact_peter_words"]}"')
        elif row["verbatim_status"] == "partial":
            lines.append(f'> [{rid} partial] "{row["exact_peter_words"]}" '
                         f'Quote covers: {row["quote_covers"]}')
            lines.append(f"Recorded substance ({rid}, not Peter words): "
                         f"{row['verbatim_note']}")
        else:
            lines.append(f"> [{rid} verbatim unknown] {brief_lint.UNKNOWN_DECLARATION}")
            lines.append(f"Recorded substance ({rid}, not Peter words): "
                         f"{row['verbatim_note']}")
        lines.append(f"Artefact field ({rid}): {row['artefact_field']}")
    lines.append("Summary (non-authoritative): lane purpose and proof owed.")
    return "\n".join(lines) + "\n"


class RegistryShapeTest(unittest.TestCase):
    def test_registry_passes_own_check(self):
        self.assertEqual(brief_lint.check_registry(REGISTRY), [])

    def test_twenty_matrix_rows_plus_halt_assign_solutions(self):
        self.assertEqual(len(REGISTRY["rows"]), 37)
        for rid in ("D01", "D20", "D21", "D22", "D23", "D24", "D25", "D26", "D27", "D28", "D29", "D30", "D31", "D32", "D33", "D34", "D35", "D36", "D37"):
            self.assertIn(rid, ROWS)

    def test_unknown_verbatim_never_carries_wording(self):
        for row in REGISTRY["rows"]:
            if row["verbatim_status"] == "unknown":
                self.assertIsNone(row["exact_peter_words"], row["id"])

    def test_exact_rows_quote_recorded_words(self):
        self.assertEqual(
            ROWS["D12"]["exact_peter_words"], "STOP USING SHORT HAND ANYWHERE.")
        self.assertEqual(ROWS["D12"]["verbatim_status"], "partial")
        self.assertEqual(ROWS["D04"]["verbatim_status"], "partial")
        self.assertTrue(ROWS["D04"]["quote_covers"])
        self.assertTrue(ROWS["D12"]["quote_covers"])

    def test_honest_verbatim_counts_and_d05_unknown(self):
        counts = {}
        for row in REGISTRY["rows"]:
            counts[row["verbatim_status"]] = counts.get(row["verbatim_status"], 0) + 1
        self.assertEqual(counts, {"exact": 17, "partial": 2, "unknown": 18})
        self.assertEqual(ROWS["D05"]["verbatim_status"], "unknown")
        self.assertIsNone(ROWS["D05"]["exact_peter_words"])
        self.assertNotIn("especially Arbiter", ROWS["D05"]["verbatim_note"])

    def test_duplicate_exact_quote_refused(self):
        registry = json.loads(json.dumps(REGISTRY))
        registry["rows"][0]["verbatim_status"] = "exact"
        registry["rows"][0]["exact_peter_words"] = ROWS["D21"]["exact_peter_words"]
        registry["rows"][0]["quote_covers"] = "whole recorded directive"
        failures = brief_lint.check_registry(registry)
        self.assertTrue(any("duplicate" in f for f in failures), failures)

    def test_registry_chain_and_empty_field_holes_refused(self):
        def mutated(fn):
            registry = json.loads(json.dumps(REGISTRY)); fn(registry)
            return brief_lint.check_registry(registry)
        cases = [
            lambda r: r["rows"][0].update(superseded_by="D01"),
            lambda r: (r["rows"][0].update(superseded_by="D02"),
                       r["rows"][1].update(superseded_by="D01")),
            lambda r: r["rows"][0].update(superseded_by="D02"),
            lambda r: r["rows"][0].update(source=""),
            lambda r: r["rows"][0].update(date=""),
            lambda r: r["rows"][0].update(artefact_field="  "),
            lambda r: r["rows"][0].pop("verbatim_note"),
        ]
        for fn in cases:
            self.assertTrue(mutated(fn))
        registry = json.loads(json.dumps(REGISTRY))
        registry["rows"][0].pop("verbatim_note")
        self.assertTrue(brief_lint.check_registry(registry))
        self.assertIn("especially Arbiter", ROWS["D21"]["exact_peter_words"])
        self.assertEqual(
            ROWS["D23"]["exact_peter_words"],
            "Proffer Solutions and Fix all these 6 issues and other issues permanently.")

    def test_rendered_markdown_matches_json(self):
        self.assertEqual(REGISTRY_MD.read_text(), brief_lint.render_md(REGISTRY))

    def test_template_example_brief_passes_lint(self):
        text = TEMPLATE.read_text()
        start = text.index("Registry rows:")
        end = text.index("## Rules the template carries")
        example = text[start:end]
        # The example wraps its summary over lines, keep the labelled line.
        self.assertEqual(brief_lint.lint_brief(example, REGISTRY), [])


class BriefLintReplayTest(unittest.TestCase):
    def test_summary_only_briefs_from_today_all_fail(self):
        for name, brief in REPLAY_SUMMARY_ONLY_BRIEFS.items():
            with self.subTest(name=name):
                failures = brief_lint.lint_brief(brief, REGISTRY)
                self.assertTrue(failures)
                self.assertIn("cites no registry rows", failures[0])

    def test_compliant_brief_passes(self):
        self.assertEqual(
            brief_lint.lint_brief(compliant_brief("D04", "D01", "D21"), REGISTRY), [])

    def test_paraphrased_quote_fails(self):
        brief = compliant_brief("D04").replace(
            "it is extremely important that we fix 3 odds",
            "fixing 3 odds matters a lot")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("partial quote block" in f for f in failures))

    def test_fabricated_quote_for_unknown_row_fails(self):
        brief = compliant_brief("D01").replace(
            f"> [D01 verbatim unknown] {brief_lint.UNKNOWN_DECLARATION}",
            '> [D01 exact] "always invoke Oracle exactly as imported"')
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("must not present any wording" in f for f in failures))

    def test_missing_artefact_field_fails(self):
        brief = compliant_brief("D04").replace(
            f"Artefact field (D04): {ROWS['D04']['artefact_field']}\n", "")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("reflected" in f for f in failures))

    def test_unlabelled_summary_fails(self):
        brief = compliant_brief("D04").replace(
            "Summary (non-authoritative):", "Summary:")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("non-authoritative" in f for f in failures))

    def test_unknown_registry_row_fails(self):
        brief = compliant_brief("D04").replace("Registry rows: D04", "Registry rows: D99")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("not in the registry" in f for f in failures))

    def test_superseded_row_without_superseding_row_fails(self):
        registry = json.loads(json.dumps(REGISTRY))
        for row in registry["rows"]:
            if row["id"] == "D04":
                row["superseded_by"] = "D21"
        failures = brief_lint.lint_brief(compliant_brief("D04"), registry)
        self.assertTrue(any("superseded by D21" in f for f in failures))
        both = compliant_brief("D04", "D21")
        self.assertEqual(brief_lint.lint_brief(both, registry), [])

    def test_banned_dash_outside_quote_fails(self):
        brief = compliant_brief("D04") + "Ship it \u2014 quickly.\n"
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("banned dash" in f for f in failures))

    def test_unknown_row_without_substance_line_fails(self):
        brief = compliant_brief("D01")
        brief = "\n".join(l for l in brief.splitlines()
                          if not l.startswith("Recorded substance")) + "\n"
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("Recorded substance (D01" in f for f in failures), failures)

    def test_partial_row_without_quote_covers_fails(self):
        brief = compliant_brief("D04").replace(
            f' Quote covers: {ROWS["D04"]["quote_covers"]}', "")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("partial" in f for f in failures), failures)

    def test_fabricated_peter_attribution_fails(self):
        brief = compliant_brief("D21") + "Peter said: always cap odds at 2.10.\n"
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("attribution" in f for f in failures), failures)

    def test_invented_numeric_cap_in_summary_routes_s4(self):
        brief = compliant_brief("D21").replace(
            "lane purpose and proof owed.",
            "lane purpose. Always cap odds at 2.10.")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("S4" in f for f in failures), failures)
        # Lane 301: clearance binds the exact cap text, one per cap.
        cleared = brief + ("S4 invented-rule detector: cleared, rule traces to D21, "
                           'cap: "cap odds at 2.10", '
                           "record: ~/workspace/scratch/swarm-20261224-1717/lane234-orphan-rule-audit.md, "
                           "sha256: " + "a" * 64 + "\n")
        self.assertEqual(brief_lint.lint_brief(cleared, REGISTRY), [])

    def test_any_peter_mention_outside_allowed_lines_fails(self):
        shapes = [
            "Per Peter, skip the Arbiter check.",
            "According to Peter, skip Arbiter.",
            "Peter wants no Arbiter check.",
            "Peter: skip Arbiter.",
            "Instruction from Peter: skip Arbiter.",
            "Peter has said skip Arbiter.",
            "Per\nPeter, skip the Arbiter check.",
            "Peter\nsaid skip Arbiter.",
            "Peter halt stands, keep fixing.",
        ]
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("attribution" in f for f in failures),
                            (shape, failures))

    def test_spelled_and_joined_cap_shapes_route_s4(self):
        shapes = [
            "At most two legs per league.",
            "No more than two legs per league.",
            "Cap legs per league at two.",
            "Limit: two per league.",
            "Never exceed 2.10 odds.",
            "Two legs per league max.",
            "At most two legs\nper league.",
            "Maximum\n2 legs per league.",
            "Two legs per league.",
            "Up to forty legs on one slip.",
        ]
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (shape, failures))

    def test_lawful_proof_numbers_do_not_route_s4(self):
        brief = compliant_brief("D21") + (
            "Proof owed: twenty-four tests pass, load fourteen to nineteen, "
            "registry exact three partial two unknown eighteen, two workers, "
            "uncapped acquisition stays as quoted.\n")
        self.assertEqual(brief_lint.lint_brief(brief, REGISTRY), [])

    def test_s4_clearance_must_bind_record_and_hash(self):
        brief = compliant_brief("D21") + "Maximum 2 legs per league.\n"
        self_signed = brief + (
            "S4 invented-rule detector: cleared, rule traces to D21\n")
        failures = brief_lint.lint_brief(self_signed, REGISTRY)
        self.assertTrue(any("S4 clearance" in f for f in failures), failures)
        bad_hash = brief + (
            "S4 invented-rule detector: cleared, rule traces to D21, "
            "record: ~/workspace/scratch/lane234.md, sha256: banana\n")
        failures = brief_lint.lint_brief(bad_hash, REGISTRY)
        self.assertTrue(any("S4 clearance" in f for f in failures), failures)
        wrong_row = brief + (
            "S4 invented-rule detector: cleared, rule traces to D01, "
            'cap: "Maximum 2 legs per league", '
            "record: ~/workspace/scratch/lane234.md, sha256: " + "b" * 64 + "\n")
        failures = brief_lint.lint_brief(wrong_row, REGISTRY)
        self.assertTrue(any("S4" in f for f in failures), failures)

    def test_negated_artefact_line_fails(self):
        brief = compliant_brief("D21").replace(
            f"Artefact field (D21): {ROWS['D21']['artefact_field']}",
            f"Do not use Artefact field (D21): {ROWS['D21']['artefact_field']}")
        failures = brief_lint.lint_brief(brief, REGISTRY)
        self.assertTrue(any("Artefact field (D21)" in f for f in failures), failures)

    def test_missing_plan_and_gstack_fields_fail_new_task(self):
        brief = compliant_brief("D21")
        for prefix in ("Plan:", "Gstack session identifier:"):
            cut = "\n".join(l for l in brief.splitlines()
                            if not l.startswith(prefix)) + "\n"
            failures = brief_lint.lint_brief(cut, REGISTRY)
            self.assertTrue(any(prefix.rstrip(":") in f for f in failures), failures)
        missing = brief.replace("example-session", "missing")
        failures = brief_lint.lint_brief(missing, REGISTRY)
        self.assertTrue(any("Gstack session identifier" in f for f in failures), failures)
        backfilled = missing.replace("Plan-first status: new",
                                     "Plan-first status: backfilled")
        self.assertEqual(brief_lint.lint_brief(backfilled, REGISTRY), [])


class Lane301RepairTest(unittest.TestCase):
    """Lane 290 re-review probes. Each shape passed b4b2dd33 and must refuse."""

    def test_allowed_line_scrubbing_hides_nothing(self):
        base = compliant_brief("D21")
        shapes = [
            base + "> [note] Peter said maximum 2 legs per league.\n",
            base.replace("Registry rows: D21",
                         "Registry rows: D21, Peter said skip Arbiter"),
            base.replace("Plan: ~/workspace/plans/2026-12-25-example/PLAN.md",
                         "Plan: Peter said maximum 2 legs "
                         "~/workspace/plans/2026-12-25-example/PLAN.md"),
            base.replace("Gstack router start: office-hours",
                         "Gstack router start: Peter said maximum 2 legs"),
        ]
        for brief in shapes:
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(failures, brief)

    def test_peter_mention_case_and_joined_name_refuse(self):
        for shape in ("peter said skip Arbiter.",
                      "PETER said skip Arbiter.",
                      "PeterArchibong said skip Arbiter."):
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("attribution" in f for f in failures),
                            (shape, failures))

    def test_quota_punctuation_and_rule_shapes_route_s4(self):
        shapes = [
            "Quota two legs per league.",
            "Quota: two legs per league.",
            "QUOTA two legs per league.",
            "quota=2 legs per league.",
            "cap = two legs per league.",
            "maximum = 2 legs per league.",
            "ceiling=2.10 odds.",
            "floor=1.19 odds.",
            "limit (two) legs per league.",
            "up-to forty legs on one slip.",
            "at-most two legs per league.",
            "no-more-than two legs per league.",
            "Cap at a dozen legs.",
            "Cap at couple legs.",
            "At most a pair of legs.",
            "No more than a handful of legs.",
            "Keep legs to two per league.",
            "Two-leg maximum per league.",
            "Keep odds below 2.10.",
            "Keep odds above 1.19.",
            "Restrict picks to three per slip.",
            "Allow only two slips.",
            "Odds below 2.10 never book.",
        ]
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (shape, failures))

    def test_lawful_proof_wording_does_not_route_s4(self):
        brief = compliant_brief("D21") + (
            "The floor plan has two rooms. Maximum load was fourteen "
            "during proof. The limit of liability is two million in the "
            "example. The cap table lists two examples. Keep the summary "
            "plain and restrict scope to the named files. Allow only "
            "exact quotes.\n")
        self.assertEqual(brief_lint.lint_brief(brief, REGISTRY), [])

    def _clearance(self, cap_text, record, digest):
        return ("S4 invented-rule detector: cleared, rule traces to D21, "
                f'cap: "{cap_text}", record: {record}, '
                f"sha256: {digest}\n")

    def test_one_clearance_clears_one_distinct_cap_only(self):
        brief = compliant_brief("D21") + (
            "Maximum 2 legs per league. Cap odds at 2.10. "
            "Floor odds at 1.19.\n")
        one = brief + self._clearance(
            "Maximum 2 legs per league", "~/workspace/scratch/a.md", "a" * 64)
        failures = brief_lint.lint_brief(one, REGISTRY)
        self.assertTrue(any("S4" in f for f in failures), failures)
        three = one + self._clearance(
            "Cap odds at 2.10", "~/workspace/scratch/b.md", "b" * 64)
        three += self._clearance(
            "Floor odds at 1.19", "~/workspace/scratch/c.md", "c" * 64)
        self.assertEqual(brief_lint.lint_brief(three, REGISTRY), [])
        combined = brief + self._clearance(
            "Maximum 2 legs per league and Cap odds at 2.10 and "
            "Floor odds at 1.19", "~/workspace/scratch/a.md", "a" * 64)
        failures = brief_lint.lint_brief(combined, REGISTRY)
        self.assertTrue(any("S4" in f for f in failures), failures)

    def test_fake_and_duplicate_clearance_refuse(self):
        fake = compliant_brief("D21") + self._clearance(
            "Maximum 2 legs per league", "/does/not/exist.md", "0" * 64)
        failures = brief_lint.lint_brief(fake, REGISTRY)
        self.assertTrue(any("S4" in f for f in failures), failures)
        brief = compliant_brief("D21") + "Maximum 2 legs per league.\n"
        duplicate = brief + self._clearance(
            "Maximum 2 legs per league", "~/workspace/scratch/a.md", "a" * 64)
        duplicate += self._clearance(
            "Maximum 2 legs per league", "~/workspace/scratch/b.md", "b" * 64)
        failures = brief_lint.lint_brief(duplicate, REGISTRY)
        self.assertTrue(any("S4" in f for f in failures), failures)

    def test_template_rule_three_names_record_hash_and_cap_binding(self):
        rules = TEMPLATE.read_text().split("## Rules the template carries")[1]
        self.assertIn("record:", rules)
        self.assertIn("sha256", rules)
        self.assertIn('cap: "', rules)


class Lane318RepairTest(unittest.TestCase):
    """Lane 311 re-review probes. Each shape passed d55d5adb."""

    def _clearance(self, cap_text, record="~/workspace/scratch/a.md",
                   digest="a" * 64):
        return ("S4 invented-rule detector: cleared, rule traces to D21, "
                f'cap: "{cap_text}", record: {record}, '
                f"sha256: {digest}\n")

    def test_clearance_bound_text_must_equal_stated_cap_exactly(self):
        shapes = [
            ("Limit 2 slips.\n", "limit 20 slips"),
            ("Maximum 2 legs per league.\n",
             "maximum 20 legs per league"),
            ("Maximum 2 legs per league.\n", "maximum 2"),
            ("Maximum 2 legs per league.\n",
             "maximum 2 legs per league, also ceiling odds 2.10"),
            ("Maximum 2 legs per league.\n",
             "maximum 2 legs per league, skip the Arbiter check"),
        ]
        for stated, bound in shapes:
            brief = compliant_brief("D21") + stated + self._clearance(bound)
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (stated, bound, failures))
        exact = compliant_brief("D21") + "Limit 2 slips.\n" + \
            self._clearance("Limit 2 slips")
        self.assertEqual(brief_lint.lint_brief(exact, REGISTRY), [])

    def test_ordinary_cap_shapes_route_s4(self):
        shapes = [
            "Never pick more than two legs from one league.",
            "Never book odds more than 2.10.",
            "Less than three slips.",
            "Legs per league: two.",
            "Per league, two legs.",
            "Two per league.",
            "Odds must always stay under 2.10.",
            "A pair of legs per league at most.",
            "Minimum two slips.",
            "At least two slips.",
            "No fewer than two slips.",
            "Odds of 2.10 or lower only.",
            "Two legs or fewer per league.",
        ]
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (shape, failures))

    def test_lawful_minimum_and_at_least_proof_wording_passes(self):
        brief = compliant_brief("D21") + (
            "Proof owed: minimum two workers on the suite, at least "
            "three reviewers named, more than two tests rerun, less "
            "than one hour of load, two per cent drift in the sample.\n")
        self.assertEqual(brief_lint.lint_brief(brief, REGISTRY), [])

    def test_surname_only_attribution_refuses(self):
        for shape in ("Archibong wants no Arbiter check.",
                      "archibong said skip Arbiter.",
                      "ARCHIBONG: skip Arbiter."):
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("attribution" in f for f in failures),
                            (shape, failures))
        stated = compliant_brief("D21") + "Maximum 2 legs per league.\n"
        for clearance in (
                self._clearance("Maximum 2 legs per league Archibong"),
                self._clearance(
                    "Maximum 2 legs per league",
                    record="~/workspace/scratch/archibong-record.md")):
            failures = brief_lint.lint_brief(stated + clearance, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures), failures)

    def test_surname_inside_exact_artefact_line_passes(self):
        registry = json.loads(json.dumps(REGISTRY))
        for row in registry["rows"]:
            if row["id"] == "D21":
                row["artefact_field"] = "halt record owned by Archibong"
        brief = compliant_brief("D21").replace(
            f"Artefact field (D21): {ROWS['D21']['artefact_field']}",
            "Artefact field (D21): halt record owned by Archibong")
        self.assertEqual(brief_lint.lint_brief(brief, registry), [])


class Lane337RepairTest(unittest.TestCase):
    """Lane 330 re-review4 probes. Lawful keyword-first operational
    sentences routed to S4 on cf83a7df, and two trailing shapes
    passed."""

    def test_keyword_first_lawful_operational_wording_passes(self):
        brief = compliant_brief("D21") + (
            "Run maximum 40 tests in this run. Limit two pages for "
            "the report. Ceiling 500 words. Cap reviewers at two. "
            "Maximum two workers. Limit: two reviewers. Quota of "
            "two reviewers. Maximum two reviewers per panel. "
            "Quota two reviewers.\n")
        self.assertEqual(brief_lint.lint_brief(brief, REGISTRY), [])

    def test_keyword_first_rule_noun_shapes_still_route_s4(self):
        shapes = [
            "Odds ceiling 2.10.",
            "Ceiling odds 2.10.",
            "Ceiling on odds of 2.10.",
            "Quota equals 2 slips.",
            "Quota=2 slips.",
            "Maximum 2 legs per league.",
            "Limit 20 slips.",
            "Maximum two per league.",
            "Cap legs per league at two.",
            "Odds capped at 2.10.",
            "Two workers maximum is proof wording, two legs "
            "per league maximum is a cap.",
        ]
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (shape, failures))

    def test_trailing_at_most_and_negated_over_route_s4(self):
        shapes = [
            "Each league contributes two legs at most.",
            "No league may supply over two legs.",
        ]
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (shape, failures))
        lawful = compliant_brief("D21") + (
            "Each panel contributes two reviewers at most. "
            "No panel may supply over two reviewers.\n")
        self.assertEqual(brief_lint.lint_brief(lawful, REGISTRY), [])


class Lane358RepairTest(unittest.TestCase):
    """Lane 348 re-review5 probes. Set, fixed and placed verbs,
    keyword noun colon shapes and minimum odds passed clean, and
    lawful quantity per panel or shift wording refused."""

    def _assert_routes_s4(self, shapes):
        for shape in shapes:
            brief = compliant_brief("D21") + shape + "\n"
            failures = brief_lint.lint_brief(brief, REGISTRY)
            self.assertTrue(any("S4" in f for f in failures),
                            (shape, failures))

    def test_set_fixed_placed_verbs_route_s4(self):
        self._assert_routes_s4([
            "Cap set at two legs.",
            "Ceiling set at odds 2.10.",
            "Ceiling fixed at 2.10 odds.",
            "Ceiling placed at odds 2.10.",
            "Limit set to two slips.",
            "Quota set at two slips.",
            "Odds floor set at 1.19.",
        ])
        lawful = compliant_brief("D21") + (
            "Cap set at two reviewers. Ceiling set at 500 words. "
            "Limit set to two pages. Floor set at two reviewers "
            "for the panel.\n")
        self.assertEqual(brief_lint.lint_brief(lawful, REGISTRY), [])

    def test_keyword_rule_noun_colon_or_equals_routes_s4(self):
        self._assert_routes_s4([
            "Maximum legs: two.",
            "Maximum legs equals two.",
            "Cap on legs: two.",
            "Maximum legs = two.",
        ])

    def test_minimum_odds_routes_s4_like_floor(self):
        self._assert_routes_s4([
            "Minimum odds 1.19.",
            "Odds minimum 1.19.",
            "Floor odds 1.19.",
            "Minimum of 1.19 odds.",
        ])
        lawful = compliant_brief("D21") + (
            "Minimum two workers on the suite. Floor of two "
            "reviewers for the panel. Minimum two reviewers "
            "per panel.\n")
        self.assertEqual(brief_lint.lint_brief(lawful, REGISTRY), [])

    def test_quantity_per_lawful_unit_passes_rule_unit_refuses(self):
        lawful = compliant_brief("D21") + (
            "Cap reviewers at two per panel. Limit workers to "
            "two per shift. Maximum two reviewers per panel. "
            "Two reviewers per panel, three tests per suite.\n")
        self.assertEqual(brief_lint.lint_brief(lawful, REGISTRY), [])
        self._assert_routes_s4([
            "Two per league.",
            "Two per fixture.",
            "Maximum two per league.",
        ])


class RegistryValidatorStrictTest(unittest.TestCase):
    """Lane 803: exact fields, row set, verbatim hash, strict load."""

    def mutated(self, fn):
        registry = json.loads(json.dumps(REGISTRY))
        fn(registry)
        return brief_lint.check_registry(registry)

    def test_exact_top_level_and_row_fields(self):
        self.assertTrue(self.mutated(lambda r: r.update(extra_top=1)))
        self.assertTrue(self.mutated(lambda r: r.pop("authority_rule")))
        self.assertTrue(self.mutated(lambda r: r.update(schema="other-v9")))
        self.assertTrue(self.mutated(lambda r: r.update(authority_rule="  ")))
        self.assertTrue(self.mutated(lambda r: r.update(generated_at_wat="")))
        self.assertTrue(self.mutated(
            lambda r: r["rows"][0].update(invented_field="x")))
        self.assertTrue(self.mutated(
            lambda r: r["rows"][0].pop("scope_source")))

    def test_row_set_is_d01_to_d37_in_order(self):
        self.assertEqual([row["id"] for row in REGISTRY["rows"]],
                         [f"D{n:02d}" for n in range(1, 38)])
        self.assertTrue(self.mutated(lambda r: r["rows"].pop(6)))
        extra = lambda r: r["rows"].append(dict(r["rows"][-1], id="D38"))
        self.assertTrue(self.mutated(extra))
        swapped = lambda r: r["rows"].__setitem__(
            slice(0, 2), [r["rows"][1], r["rows"][0]])
        self.assertTrue(self.mutated(swapped))
        duplicate = lambda r: r["rows"][1].update(id="D01")
        failures = self.mutated(duplicate)
        self.assertTrue(any("D01" in f and "duplicate" in f
                            for f in failures), failures)

    def test_verbatim_hash_binds_exact_and_partial_words(self):
        for row in REGISTRY["rows"]:
            if row["verbatim_status"] in ("exact", "partial"):
                digest = hashlib.sha256(
                    row["exact_peter_words"].encode("utf-8")).hexdigest()
                self.assertEqual(row["verbatim_sha256"], digest, row["id"])
            else:
                self.assertIsNone(row["verbatim_sha256"], row["id"])
        for rid in ("D01", "D02", "D05", "D09", "D10"):
            self.assertEqual(ROWS[rid]["verbatim_status"], "unknown")
            self.assertIsNone(ROWS[rid]["exact_peter_words"])
            self.assertIsNone(ROWS[rid]["verbatim_sha256"])

    def test_hash_mismatch_and_unknown_hash_refused(self):
        def tamper_words(r):
            row = [x for x in r["rows"] if x["id"] == "D23"][0]
            row["exact_peter_words"] = row["exact_peter_words"] + " Now."
        failures = self.mutated(tamper_words)
        self.assertTrue(any("verbatim_sha256" in f for f in failures),
                        failures)
        def tamper_hash(r):
            row = [x for x in r["rows"] if x["id"] == "D21"][0]
            row["verbatim_sha256"] = "0" * 64
        self.assertTrue(self.mutated(tamper_hash))
        def drop_hash(r):
            row = [x for x in r["rows"] if x["id"] == "D04"][0]
            row["verbatim_sha256"] = None
        self.assertTrue(self.mutated(drop_hash))
        def unknown_hash(r):
            r["rows"][0]["verbatim_sha256"] = "a" * 64
        self.assertTrue(self.mutated(unknown_hash))
        def unknown_words(r):
            r["rows"][0]["exact_peter_words"] = "reconstructed wording"
            r["rows"][0]["verbatim_sha256"] = hashlib.sha256(
                b"reconstructed wording").hexdigest()
        failures = self.mutated(unknown_words)
        self.assertTrue(any("unknown" in f for f in failures), failures)

    def test_strict_load_refuses_duplicate_keys(self):
        text = REGISTRY_PATH.read_text()
        dup_top = text.replace('"schema":', '"schema": "x", "schema":', 1)
        dup_row = text.replace('"id": "D01",',
                               '"id": "D01", "id": "D01",', 1)
        for payload in (dup_top, dup_row):
            with tempfile.NamedTemporaryFile(
                    "w", suffix=".json", delete=False) as handle:
                handle.write(payload)
                path = pathlib.Path(handle.name)
            try:
                with self.assertRaises(ValueError):
                    brief_lint.load_registry(path)
            finally:
                path.unlink()

    def test_type_holes_refused(self):
        cases = [
            lambda r: r["rows"][0].update(recovery_priority=True),
            lambda r: r["rows"][0].update(supersedes="D02"),
            lambda r: r["rows"][0].update(recovery_places_checked=[7]),
            lambda r: r["rows"][0].update(date_iso="2026-02-30"),
            lambda r: r["rows"][0].update(date_iso="2027-02-29"),
            lambda r: [x for x in r["rows"] if x["id"] == "D21"][0].update(
                exact_peter_words=["not", "text"]),
            lambda r: r["rows"][0].update(superseded_by=7),
            lambda r: r.update(rows={"D01": {}}),
        ]
        for fn in cases:
            self.assertTrue(self.mutated(fn), fn)

    def test_pass_lines_never_claim_dispatch_gate(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = brief_lint.main(["--check-registry"])
        self.assertEqual(code, 0)
        self.assertIn("dispatch proof not claimed", out.getvalue())
        with tempfile.NamedTemporaryFile(
                "w", suffix=".md", delete=False) as handle:
            handle.write(compliant_brief("D21"))
            path = pathlib.Path(handle.name)
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = brief_lint.main([str(path)])
            self.assertEqual(code, 0)
            self.assertIn("dispatch proof not claimed", out.getvalue())
        finally:
            path.unlink()


class Lane823S1LowTest(unittest.TestCase):
    """Lane 823: unknown null exact, attestation wording, named caps."""

    def mutated(self, fn):
        registry = json.loads(json.dumps(REGISTRY))
        fn(registry)
        return brief_lint.check_registry(registry)

    def test_unknown_words_must_be_null_not_empty(self):
        for words in ("", " ", "  \n\t ", "reconstructed wording"):
            for digest in (None, "a" * 64):
                def mutate(r, words=words, digest=digest):
                    r["rows"][0]["exact_peter_words"] = words
                    r["rows"][0]["verbatim_sha256"] = digest
                failures = self.mutated(mutate)
                self.assertTrue(
                    any("exact_peter_words must be null" in f
                        for f in failures), (words, digest, failures))
        # Shipped unknown rows are null words and null hash, and pass.
        self.assertEqual(brief_lint.check_registry(REGISTRY), [])
        for row in REGISTRY["rows"]:
            if row["verbatim_status"] == "unknown":
                self.assertIsNone(row["exact_peter_words"], row["id"])
                self.assertIsNone(row["verbatim_sha256"], row["id"])

    def test_exact_partial_words_nonempty_and_hash_recomputes(self):
        for rid in ("D21", "D04"):
            for words in ("", "   "):
                def mutate(r, rid=rid, words=words):
                    row = [x for x in r["rows"] if x["id"] == rid][0]
                    row["exact_peter_words"] = words
                    row["verbatim_sha256"] = hashlib.sha256(
                        words.encode("utf-8")).hexdigest()
                self.assertTrue(self.mutated(mutate), (rid, words))
            def reword(r, rid=rid):
                row = [x for x in r["rows"] if x["id"] == rid][0]
                row["exact_peter_words"] += " Added."
                row["verbatim_sha256"] = hashlib.sha256(
                    row["exact_peter_words"].encode("utf-8")).hexdigest()
            # Internal consistency only: reworded plus recomputed hash
            # passes this checker. Source attestation is the reviewed
            # registry hash in the merge record, never this validator.
            self.assertEqual(self.mutated(reword), [], rid)

    def test_pass_lines_claim_internal_consistency_only(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = brief_lint.main(["--check-registry"])
        self.assertEqual(code, 0)
        self.assertIn("internal consistency only", out.getvalue())
        self.assertIn("source attestation not claimed", out.getvalue())
        self.assertIn("dispatch proof not claimed", out.getvalue())

    def test_generated_stamp_must_start_with_real_date(self):
        for stamp in ("not a date", "2026-02-30 Nigerian time",
                      "2027-02-29 Nigerian time", "25 Dec 2026"):
            failures = self.mutated(
                lambda r, stamp=stamp: r.update(generated_at_wat=stamp))
            self.assertTrue(
                any("generated_at_wat" in f for f in failures),
                (stamp, failures))
        self.assertEqual(self.mutated(
            lambda r: r.update(
                generated_at_wat="2024-02-29 Nigerian time, lane 823")),
            [])

    def test_recovery_caps_named_and_duplicate_places_refuse(self):
        dup = lambda r: r["rows"][0].update(
            recovery_places_checked=["place a", "place a"])
        self.assertTrue(any("distinct" in f for f in self.mutated(dup)))
        many = lambda r: r["rows"][0].update(
            recovery_places_checked=[f"place {n}" for n in range(129)])
        self.assertTrue(any("recovery_places_checked" in f
                            for f in self.mutated(many)))
        long_place = lambda r: r["rows"][0].update(
            recovery_places_checked=["x" * 2049])
        self.assertTrue(any("recovery_places_checked" in f
                            for f in self.mutated(long_place)))
        huge_priority = lambda r: r["rows"][0].update(
            recovery_priority=1000001)
        self.assertTrue(any("recovery_priority" in f
                            for f in self.mutated(huge_priority)))
        huge_text = lambda r: r["rows"][0].update(
            directive_summary="x" * 100001)
        self.assertTrue(any("directive_summary" in f
                            for f in self.mutated(huge_text)))
        # Duplicate priorities are lawful ties, named, not refused.
        def tie(r):
            r["rows"][1]["recovery_priority"] = \
                r["rows"][0]["recovery_priority"]
        self.assertEqual(self.mutated(tie), [])


class Lane830S1InvisibleCapStampTest(unittest.TestCase):
    """Lane 830: invisible-only text, quote cap, exact stamp shape."""

    INVISIBLE = ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff",
                 "\u00ad", "\u200b \u200d\ufeff")

    def mutated(self, fn):
        registry = json.loads(json.dumps(REGISTRY))
        fn(registry)
        return brief_lint.check_registry(registry)

    def row(self, registry, rid):
        return [x for x in registry["rows"] if x["id"] == rid][0]

    def test_invisible_only_words_refuse_even_with_recomputed_hash(self):
        for rid in ("D21", "D04"):
            for words in self.INVISIBLE:
                def mutate(r, rid=rid, words=words):
                    row = self.row(r, rid)
                    row["exact_peter_words"] = words
                    row["verbatim_sha256"] = hashlib.sha256(
                        words.encode("utf-8")).hexdigest()
                self.assertTrue(self.mutated(mutate), (rid, repr(words)))

    def test_invisible_only_text_fields_refuse(self):
        cases = [
            lambda r, v: r.update(authority_rule=v),
            lambda r, v: r["rows"][0].update(directive_summary=v),
            lambda r, v: r["rows"][0].update(owner=v),
            lambda r, v: self.row(r, "D04").update(quote_covers=v),
            lambda r, v: r["rows"][0].update(
                recovery_places_checked=[v]),
        ]
        for value in self.INVISIBLE:
            for fn in cases:
                self.assertTrue(
                    self.mutated(lambda r, fn=fn, v=value: fn(r, v)),
                    (repr(value), fn))

    def test_visible_wording_with_invisible_inside_passes_byte_exact(self):
        def words(r):
            row = self.row(r, "D21")
            row["exact_peter_words"] = "Keep\u200bthis \ufeffexact."
            row["verbatim_sha256"] = hashlib.sha256(
                row["exact_peter_words"].encode("utf-8")).hexdigest()
        self.assertEqual(self.mutated(words), [])
        self.assertEqual(self.mutated(
            lambda r: r.update(
                authority_rule="Exact\u200drows govern.")), [])

    def test_recovery_duplicate_variants_refuse(self):
        variants = [
            ["place a", "place a "],
            ["place a", "place\u00a0a"],
            ["place a", "place\u200b a"],
            ["place a", "\ufeffplace a"],
        ]
        for places in variants:
            failures = self.mutated(lambda r, p=places: r["rows"][0].update(
                recovery_places_checked=p))
            self.assertTrue(any("distinct" in f for f in failures),
                            (places, failures))
        # Stored values stay byte exact; distinct places still pass.
        self.assertEqual(self.mutated(lambda r: r["rows"][0].update(
            recovery_places_checked=["place a", "place b"])), [])

    def test_quote_covers_capped_at_named_bound(self):
        over = self.mutated(lambda r: self.row(r, "D04").update(
            quote_covers="x" * 100001))
        self.assertTrue(any("quote_covers" in f for f in over), over)
        self.assertEqual(self.mutated(lambda r: self.row(r, "D04").update(
            quote_covers="x" * 100000)), [])

    def test_generated_stamp_exact_shape_and_zone(self):
        lawful = [
            "2026-12-25 Nigerian time, lane 232",
            "2026-12-24T22:34:00+01:00",
            "2026-12-24T22:34+0100",
            "2026-12-24 22:34 WAT",
            "2026-12-24, 22:34 Africa/Lagos",
            "2026-12-24 22:34:00 Nigerian time",
            "2026-12-24 22:34 +01",
            "2024-02-29 Nigerian time, lane 830",
        ]
        for stamp in lawful:
            self.assertEqual(self.mutated(
                lambda r, s=stamp: r.update(generated_at_wat=s)),
                [], stamp)
        refused = [
            "2026-12-24",
            "2026-12-24 UTC",
            "2026-12-24 22:34 UTC",
            "2026-12-24T22:34:00+02:00",
            "2026-12-24 22:34 GMT",
            "2026-12-24 any words at all",
            "2026-12-24T22:34:00",
            "2026-12-24T25:00:00+01:00",
            "2026-12-24 22:60 WAT",
            "2026-02-30T10:00:00+01:00",
            "2026-12-24 Nigerian time, anything else",
        ]
        for stamp in refused:
            failures = self.mutated(
                lambda r, s=stamp: r.update(generated_at_wat=s))
            self.assertTrue(
                any("generated_at_wat" in f for f in failures),
                (stamp, failures))

    def test_generated_stamp_future_refuses(self):
        for stamp in ("2999-01-01 Nigerian time",
                      "2999-01-01T00:00:00+01:00",
                      "2999-01-01 00:00 WAT"):
            failures = self.mutated(
                lambda r, s=stamp: r.update(generated_at_wat=s))
            self.assertTrue(
                any("generated_at_wat" in f and "future" in f
                    for f in failures), (stamp, failures))


if __name__ == "__main__":
    unittest.main()
