#!/usr/bin/env python3
"""Synthetic replay tests for the isolated S7 dispatch checker.

No real agent is dispatched. Registry, registry checker, plan, brief,
skill files, digest file and replay record are all disposable test
artefacts. A pass behind the test banner never dispatches a lane.
"""
import contextlib
import datetime
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "scripts"))

import dispatch_lint as dl  # noqa: E402
from dispatch_lint import append_replay_record, build_replay_record  # noqa: E402
from dispatch_lint import dispatch_lint, main as dispatch_main  # noqa: E402

EXACT = "Fix every named issue permanently."
SUBSTANCE = "Recorded substance (D01, not Peter words): unknown wording, do not reconstruct."
ARTEFACT_D23 = "replay records showing the old violation failing the new check"
ARTEFACT_D01 = "codes count and delivery receipts, all zero while halt stands"


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


class DispatchLintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.lane = 999
        self.folder = os.path.join(self.root, "2026-12-25-lane999-replay")
        os.makedirs(self.folder)
        self.plan_path = os.path.join(self.folder, "PLAN.md")
        self.brief_path = os.path.join(self.folder, "BRIEF.md")
        self.registry_path = os.path.join(self.root, "fixture-registry.json")
        self.lint_path = os.path.join(self.root, "registry_lint.py")
        self.replay_path = os.path.join(self.folder, "dispatch-replay.jsonl")
        self.digest_path = os.path.join(self.root, "gstack-AGENTS.md")
        with open(self.digest_path, "w", encoding="utf-8") as handle:
            handle.write("digest\n")
        self.skill_paths = {}
        for name in ("humanizer", "ponytail", "security-enforcement"):
            folder = os.path.join(self.root, "skills", name)
            os.makedirs(folder)
            path = os.path.join(folder, "SKILL.md")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(name + "\n")
            self.skill_paths[name] = path
        self.write_registry()
        self.write_registry_lint()
        self.write_plan()
        self.write_brief()

    def tearDown(self):
        self.tmp.cleanup()

    def write_registry(self, exact=EXACT):
        registry = {
            "schema": "directive-registry-v1",
            "rows": [
                {
                    "id": "D01",
                    "verbatim_status": "unknown",
                    "exact_peter_words": None,
                    "verbatim_sha256": None,
                    "verbatim_note": "unknown wording, do not reconstruct.",
                    "artefact_field": ARTEFACT_D01,
                },
                {
                    "id": "D23",
                    "verbatim_status": "exact",
                    "exact_peter_words": exact,
                    "verbatim_sha256": sha256_text(exact),
                    "verbatim_note": "exact fixture row",
                    "artefact_field": ARTEFACT_D23,
                },
            ],
        }
        with open(self.registry_path, "w", encoding="utf-8") as handle:
            json.dump(registry, handle, sort_keys=True)
            handle.write("\n")

    def write_registry_lint(self):
        code = '''#!/usr/bin/env python3
import json
import sys

registry = json.load(open(sys.argv[sys.argv.index("--registry") + 1]))
brief = open(sys.argv[-1], encoding="utf-8").read()
problems = []
for row in registry["rows"]:
    if row["verbatim_status"] == "exact":
        quote = '> [%s exact] "%s"' % (row["id"], row["exact_peter_words"])
        if quote not in brief:
            problems.append(row["id"] + " quoted words do not match registry character for character")
    if row["verbatim_status"] == "unknown":
        marker = "> [%s verbatim unknown]" % row["id"]
        if marker in brief and "Recorded substance (%s, not Peter words):" % row["id"] not in brief:
            problems.append(row["id"] + " unknown row missing recorded substance")
if problems:
    for problem in problems:
        print("FAIL " + problem)
    raise SystemExit(1)
print("PASS registry slice, internal consistency only, dispatch proof not claimed")
'''
        with open(self.lint_path, "w", encoding="utf-8") as handle:
            handle.write(code)

    def plan_text(self, exact=EXACT):
        return f"""# Plan: Lane {self.lane} replay
Created: 2026-12-25 22:57 Nigerian time
Owner: Lane {self.lane}

## Gstack proof fields
Router start: synthetic router run 22:57 WAT.
Session identifier: 846-1798234620-abcdef12
Agents digest read: {self.digest_path}
Review before finishing: synthetic review record in this plan.
Closing telemetry: synthetic telemetry record in this plan.

## Peter's exact words
> {exact}
Directive registry identifiers: D23, D01
{SUBSTANCE}

## Outcome and constraints
Synthetic replay outcome, halt stands, codes zero.

## Steps
1. Synthetic replay step, owner lane {self.lane}.

## Proof stated before work
Synthetic cases refuse or pass by name.

## Gates and Peter-reserved decisions
No merge, booking, sending, generation or schedule change.

## Check-ins
- 2026-12-25 22:57 WAT start, already done none, unverified synthetic replay.

## Restart, compaction and replacement protocol
Reread this plan and exact words, continue from the last evidenced check-in.

## Closeout
Recorded: this plan. Built: synthetic. Merged: no. Live: no. Delivered: nothing. Proven: synthetic only.
"""

    def write_plan(self, exact=EXACT, text=None):
        with open(self.plan_path, "w", encoding="utf-8") as handle:
            handle.write(self.plan_text(exact) if text is None else text)

    def brief_text(self, exact=EXACT, **overrides):
        values = {
            "owner": f"Lane {self.lane}",
            "successor": "Lane 1000",
            "stamp": "2026-12-25 22:57 WAT",
            "registry_hash": sha256_file(self.registry_path),
            "checker_hash": sha256_file(self.lint_path),
            "exact_hash": sha256_text(exact),
            "skills": (
                f"Humanizer {self.skill_paths['humanizer']}; "
                f"Ponytail {self.skill_paths['ponytail']}; "
                f"Security Enforcement {self.skill_paths['security-enforcement']}; "
                "QA Enforcement absent, named"
            ),
            "proof": "synthetic refusal and pass cases named before work",
            "gates": "halt stands, Peter lift reserved, no merge or delivery",
            "load": "targeted tests only while load1 is below 8; exact suite sole heavy with two workers",
            "halt": "halt stands, codes zero, no merge, booking, delivery, generation or job change",
            "summary": "synthetic replay brief, exact words and saved plan govern.",
            "extra": "",
            "gstack": f"""Gstack router start: synthetic router run 22:57 WAT, evidence in {self.plan_path}
Gstack session identifier: 846-1798234620-abcdef12
Gstack agents digest read: yes, {self.digest_path}
Gstack review before finishing: synthetic review, evidence in {self.plan_path} check-in
Gstack closing telemetry: synthetic telemetry, evidence in {self.plan_path}""",
            "rows": "D23, D01",
            "quote_block": f'> [D23 exact] "{exact}"',
            "unknown_block": "> [D01 verbatim unknown] Unknown verbatim. Recorded substance only, not Peter words.",
        }
        values.update(overrides)
        return f"""Lane: {self.lane}
Owner: {values['owner']}
Successor: {values['successor']}
Dispatch stamp: {values['stamp']}
Plan: {self.plan_path}
Plan-first status: new
Registry rows: {values['rows']}
Registry sha256: {values['registry_hash']}
Registry checker sha256: {values['checker_hash']}
Exact words sha256 (D23): {values['exact_hash']}
Exact words sha256 (D01): null
Skills: {values['skills']}
Proof: {values['proof']}
Gates: {values['gates']}
Load: {values['load']}
Halt: {values['halt']}
{values['gstack']}
{values['quote_block']}
{values['unknown_block']}
{SUBSTANCE}
Artefact field (D23): {ARTEFACT_D23}
Artefact field (D01): {ARTEFACT_D01}
Summary (non-authoritative): {values['summary']}
{values['extra']}"""

    def write_brief(self, text=None, **overrides):
        with open(self.brief_path, "w", encoding="utf-8") as handle:
            handle.write(self.brief_text(**overrides) if text is None else text)

    def run_lint(self):
        return dispatch_lint(
            self.brief_path,
            lint_path=self.lint_path,
            registry_path=self.registry_path,
            allow_test_overrides=True,
        )

    def problems(self):
        plan_problems, registry_problems, _ = self.run_lint()
        return plan_problems + registry_problems

    def assert_refused(self, needle):
        problems = self.problems()
        self.assertTrue(
            any(needle.lower() in problem.lower() for problem in problems),
            f"expected refusal containing {needle!r}, got {problems!r}",
        )

    def run_main(self, extra=None):
        argv = [
            "--allow-test-overrides",
            "--registry-lint", self.lint_path,
            "--registry", self.registry_path,
        ]
        if extra:
            argv.extend(extra)
        argv.append(self.brief_path)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = dispatch_main(argv)
        return code, output.getvalue()

    def test_compliant_synthetic_brief_passes_test_banner_only(self):
        self.assertEqual([], self.problems())
        code, output = self.run_main()
        self.assertEqual(0, code, output)
        self.assertIn("TEST-ONLY", output)
        self.assertIn("TEST PASS ONLY", output)
        self.assertIn("dispatch proof not claimed", output)
        self.assertNotIn("\nBRIEF COMPLETE", output)

    def test_production_mode_refuses_absent_pinned_s1_paths(self):
        # On the S7 base the merged S1 paths may be absent. If a later
        # integrated checkout has them, production must still refuse
        # this synthetic pair because it is not the pinned pair.
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = dispatch_main([self.brief_path])
        self.assertEqual(2, code, output.getvalue())
        self.assertTrue(
            "unavailable" in output.getvalue()
            or "pinned" in output.getvalue()
            or "stale" in output.getvalue(),
            output.getvalue(),
        )

    def test_missing_owner_successor_skills_proof_gates_load_halt(self):
        cases = [
            ({"owner": ""}, "owner"),
            ({"successor": ""}, "successor"),
            ({"successor": f"Lane {self.lane}"}, "successor"),
            ({"skills": "Humanizer only"}, "skills"),
            ({"proof": "missing"}, "proof"),
            ({"gates": ""}, "gates"),
            ({"load": "run everything at once"}, "load"),
            ({"halt": "proceed"}, "halt"),
        ]
        for overrides, needle in cases:
            with self.subTest(needle=needle, overrides=overrides):
                self.write_brief(**overrides)
                self.assert_refused(needle)

    def test_missing_gstack_field_refuses(self):
        gstack = self.brief_text().split("Gstack session identifier:")[0]
        text = self.brief_text()
        text = "\n".join(
            line for line in text.splitlines()
            if not line.startswith("Gstack session identifier:")
        ) + "\n"
        self.assertNotIn("Gstack session identifier:", text)
        self.write_brief(text=text)
        self.assert_refused("session identifier")

    def test_unknown_reconstructed_and_missing_row_refuse(self):
        self.write_brief(
            quote_block='> [D01 exact] "Invented wording presented as exact."',
            unknown_block="",
            exact_hash=sha256_text("Invented wording presented as exact."),
        )
        self.assert_refused("unknown")
        self.write_brief(rows="D23, D99")
        self.assert_refused("D99")

    def test_exact_hash_mismatch_refuses(self):
        self.write_brief(exact_hash="0" * 64)
        self.assert_refused("exact words sha256")

    def test_invisible_only_quote_refuses(self):
        invisible = "\u0301\ufe0f\u2800\u3164\uffa0\ufffc\u200b"
        self.write_registry(exact=invisible)
        self.write_plan(exact=invisible)
        self.write_brief(exact=invisible)
        self.assert_refused("invisible")

    def test_overcap_brief_refuses(self):
        self.write_brief(extra="x" * 100001 + "\n")
        self.assert_refused("cap")

    def test_bad_and_future_stamp_refuse(self):
        self.write_brief(stamp="2026-12-25 22:57 UTC")
        self.assert_refused("stamp")
        self.write_brief(stamp="2999-12-25 22:57 WAT")
        self.assert_refused("stamp")

    def test_wrong_pair_stale_registry_and_superseded_checker_refuse(self):
        self.write_brief(registry_hash="0" * 64)
        self.assert_refused("registry sha256")
        self.write_brief(checker_hash="18aba4ac" + "0" * 56)
        self.assert_refused("superseded")
        self.write_brief()
        with open(self.registry_path, "a", encoding="utf-8") as handle:
            handle.write(" ")
        self.assert_refused("registry sha256")

    def test_shorthand_and_banned_dash_refuse(self):
        self.write_brief(extra="Finish ASAP.\n")
        self.assert_refused("shorthand")
        self.write_brief(summary="synthetic replay \u2014 exact words govern.")
        self.assert_refused("banned dash")
        self.write_brief(summary="synthetic replay \u2013 exact words govern.")
        self.assert_refused("banned dash")

    def test_replay_record_append_duplicate_idempotent_and_verify(self):
        code, output = self.run_main(["--replay-record", self.replay_path])
        self.assertEqual(0, code, output)
        with open(self.replay_path, encoding="utf-8") as handle:
            lines = handle.readlines()
        self.assertEqual(1, len(lines))
        record = json.loads(lines[0])
        self.assertEqual(sha256_file(self.brief_path), record["hashes"]["brief"])
        self.assertEqual(sha256_file(self.plan_path), record["hashes"]["plan"])
        self.assertEqual(sha256_file(self.registry_path), record["hashes"]["registry"])
        self.assertEqual(sha256_file(self.lint_path), record["hashes"]["registry_checker"])
        self.assertIn("plan_slice", record["hashes"])
        self.assertIn("dispatch_checker", record["hashes"])
        self.assertEqual("pass", record["verdict"])
        self.assertFalse(record["dispatch_proof_claimed"])

        code, output = self.run_main(["--replay-record", self.replay_path])
        self.assertEqual(0, code, output)
        with open(self.replay_path, encoding="utf-8") as handle:
            self.assertEqual(lines, handle.readlines())

        code, output = self.run_main(["--verify-replay", self.replay_path])
        self.assertEqual(0, code, output)
        with open(self.plan_path, "a", encoding="utf-8") as handle:
            handle.write("\nPlan changed after the pass.\n")
        code, output = self.run_main(["--verify-replay", self.replay_path])
        self.assertEqual(2, code, output)
        self.assertIn("replay mismatch", output.lower())

    def test_replay_mismatch_and_malformed_record_append_nothing(self):
        record = build_replay_record(
            self.brief_path, self.lint_path, self.registry_path, "pass")
        status, problems = append_replay_record(self.replay_path, record)
        self.assertEqual(("appended", []), (status, problems))
        with open(self.replay_path, "rb") as handle:
            before = handle.read()
        changed = json.loads(json.dumps(record))
        changed["hashes"]["plan"] = "0" * 64
        changed.pop("record_sha256", None)
        changed = dl.finalise_replay_record(changed)
        status, problems = append_replay_record(self.replay_path, changed)
        self.assertEqual("refused", status)
        self.assertTrue(any("replay mismatch" in p for p in problems), problems)
        with open(self.replay_path, "rb") as handle:
            self.assertEqual(before, handle.read())

        with open(self.replay_path, "a", encoding="utf-8") as handle:
            handle.write("not json\n")
        with open(self.replay_path, "rb") as handle:
            before = handle.read()
        status, problems = append_replay_record(self.replay_path, record)
        self.assertEqual("refused", status)
        self.assertTrue(any("malformed" in p for p in problems), problems)
        with open(self.replay_path, "rb") as handle:
            self.assertEqual(before, handle.read())

    def test_replay_torn_append_without_newline_refuses(self):
        record = build_replay_record(
            self.brief_path, self.lint_path, self.registry_path, "pass")
        status, problems = append_replay_record(self.replay_path, record)
        self.assertEqual(("appended", []), (status, problems))
        with open(self.replay_path, "rb") as handle:
            torn = handle.read().rstrip(b"\n")
        with open(self.replay_path, "wb") as handle:
            handle.write(torn)
        changed = json.loads(json.dumps(record))
        changed["hashes"]["plan"] = "0" * 64
        changed = dl.finalise_replay_record(changed)
        for candidate in (changed, record):
            status, problems = append_replay_record(
                self.replay_path, candidate)
            self.assertEqual("refused", status)
            self.assertTrue(
                any("newline" in p for p in problems), problems)
            with open(self.replay_path, "rb") as handle:
                self.assertEqual(torn, handle.read())

    def test_replay_record_shape_and_duplicate_keys_refuse(self):
        record = build_replay_record(
            self.brief_path, self.lint_path, self.registry_path, "pass")
        bad = json.loads(json.dumps(record))
        bad["hashes"] = "not-a-record"
        bad = dl.finalise_replay_record(bad)
        with open(self.replay_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(bad, sort_keys=True) + "\n")
        with open(self.replay_path, "rb") as handle:
            before = handle.read()
        status, problems = append_replay_record(self.replay_path, record)
        self.assertEqual("refused", status)
        self.assertTrue(any("malformed" in p for p in problems), problems)
        with open(self.replay_path, "rb") as handle:
            self.assertEqual(before, handle.read())

        line = json.dumps(record, sort_keys=True)
        duplicate = line[:-1] + ', "verdict": "pass"}\n'
        with open(self.replay_path, "w", encoding="utf-8") as handle:
            handle.write(duplicate)
        status, problems = append_replay_record(self.replay_path, record)
        self.assertEqual("refused", status)
        self.assertTrue(
            any("duplicate" in p or "malformed" in p for p in problems),
            problems)
        with open(self.replay_path, encoding="utf-8") as handle:
            self.assertEqual(duplicate, handle.read())

    def test_replay_concurrent_appends_serialise(self):
        base = build_replay_record(
            self.brief_path, self.lint_path, self.registry_path, "pass")
        results = []

        def append_one(index):
            candidate = json.loads(json.dumps(base))
            candidate["hashes"]["plan"] = "%064x" % index
            candidate = dl.finalise_replay_record(candidate)
            results.append(append_replay_record(
                self.replay_path, candidate)[0])

        threads = [threading.Thread(target=append_one, args=(i,))
                   for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(1, results.count("appended"), results)
        self.assertEqual(7, results.count("refused"), results)
        with open(self.replay_path, encoding="utf-8") as handle:
            lines = handle.readlines()
        self.assertEqual(1, len(lines))
        json.loads(lines[0])

    def test_invalid_utf8_brief_and_plan_refuse_by_name(self):
        with open(self.brief_path, "wb") as handle:
            handle.write(b"Lane: 999\n\xff\xfe not utf-8\n")
        code, output = self.run_main()
        self.assertEqual(2, code, output)
        self.assertIn("utf-8", output.lower())
        self.assertNotIn("Traceback", output)
        self.write_brief()
        with open(self.plan_path, "wb") as handle:
            handle.write(b"# Plan\n\xff\xfe not utf-8\n")
        self.assert_refused("utf-8")

    def test_duplicate_and_ambiguous_brief_fields_refuse(self):
        self.write_brief(successor="Lane 0999")
        self.assert_refused("successor")
        self.write_brief(extra="Gstack session identifier: 999-1798234620-1234abcd\n")
        self.assert_refused("session identifier")
        self.write_brief(extra="Plan-first status: backfilled\n")
        self.assert_refused("plan-first status")
        self.write_brief(extra="**Owner:** Lane 1234\n")
        self.assert_refused("owner")
        self.write_brief(extra="**Proof:** a second proof statement\n")
        self.assert_refused("proof")
        self.write_brief(extra="**Registry sha256:** " + "0" * 64 + "\n")
        self.assert_refused("registry sha256")

    def test_skill_folder_binding_and_negated_load_halt_refuse(self):
        swapped = (
            f"Humanizer {self.skill_paths['ponytail']}; "
            f"Ponytail {self.skill_paths['humanizer']}; "
            f"Security Enforcement {self.skill_paths['humanizer']}; "
            "QA Enforcement absent, named")
        self.write_brief(skills=swapped)
        self.assert_refused("skills")
        self.write_brief(
            load="targeted tests only while load1 is not below 8; "
                 "exact suite sole heavy with two workers")
        self.assert_refused("load")
        self.write_brief(
            halt="halt does not stand, codes zero, no merge, booking, "
                 "delivery, generation or job change")
        self.assert_refused("halt")

    def test_halt_load_contradiction_wording_refuses(self):
        halt = ("halt stands, codes zero, no merge, booking, "
                "delivery, generation or job change")
        for ending in ("merge is allowed", "booking may proceed",
                       "codes are nonzero", "delivery is permitted",
                       "merge approved by the coordinator",
                       "codes are not zero any more"):
            with self.subTest(ending=ending):
                self.write_brief(halt=halt + ", " + ending)
                self.assert_refused("halt")
        load = ("targeted tests only while load1 is below 8; "
                "exact suite sole heavy with two workers")
        for ending in ("ignore the ceiling", "run above eight",
                       "the ceiling is waived for this lane"):
            with self.subTest(ending=ending):
                self.write_brief(load=load + ", " + ending)
                self.assert_refused("load")

    def test_halt_load_word_order_and_non_ascii_refuse(self):
        halt = ("halt stands, codes zero, no merge, booking, "
                "delivery, generation or job change")
        for ending in ("codes not zero", "not halt", "never halt",
                       "no halt", "halt not stands",
                       "codes zero not", "merge"):
            with self.subTest(ending=ending):
                self.write_brief(halt=halt + ", " + ending)
                self.assert_refused("halt")
        load = ("targeted tests only while load1 is below 8; "
                "exact suite sole heavy with two workers")
        for ending in ("no ceiling", "ceiling no",
                       "load1 not below 8", "below 8 not"):
            with self.subTest(ending=ending):
                self.write_brief(load=load + ", " + ending)
                self.assert_refused("load")
        # A contradiction word in Cyrillic letters produces no ASCII
        # token; non-ASCII letters refuse by field name.
        self.write_brief(halt=halt + ", \u0440\u0430\u0437\u0440\u0435\u0448\u0435\u043d\u043e")
        self.assert_refused("halt")
        self.write_brief(load=load + ", \u0438\u0433\u043d\u043e\u0440\u0438\u0440\u0443\u0439")
        self.assert_refused("load")
        # Lawful closed clauses still pass beside the required value.
        self.write_brief(
            halt=halt + ", matrix approvals foreign binder "
                        "finality separate")
        self.assertEqual([], self.problems())
        self.write_brief(load=load + "; execution deferred by name")
        self.assertEqual([], self.problems())

    def test_owner_separator_variants_refuse(self):
        for extra in ("Owner / Lane 1234\n", "Owner -> Lane 1234\n",
                      "Owner; Lane 1234\n", "Owner, Lane 1234\n",
                      "Owner \u2014 Lane 1234\n"):
            with self.subTest(extra=extra):
                self.write_brief(extra=extra)
                self.assert_refused("owner")

    def test_fabricated_pass_record_null_hashes_refuses(self):
        record = build_replay_record(
            self.brief_path, self.lint_path, self.registry_path, "pass")
        fabricated = json.loads(json.dumps(record))
        fabricated["lane"] = "0999"
        fabricated["owner"] = ""
        fabricated["hashes"] = {
            name: None for name in fabricated["hashes"]}
        fabricated = dl.finalise_replay_record(fabricated)
        status, problems = append_replay_record(
            self.replay_path, fabricated)
        self.assertEqual("refused", status)
        self.assertTrue(
            any("malformed" in p for p in problems), problems)
        self.assertFalse(os.path.exists(self.replay_path))

    def test_fake_quote_marker_and_unassigned_quote_refuse(self):
        self.write_brief(extra="> [note] prose hiding a dash \u2014 here\n")
        self.assert_refused("banned dash")
        invisible = "\u2065"
        self.write_registry(exact=invisible)
        self.write_plan(exact=invisible)
        self.write_brief(exact=invisible)
        self.assert_refused("invisible")

    def test_stamp_fraction_counts_in_future_comparison(self):
        lagos = datetime.timezone(datetime.timedelta(hours=1))
        for _ in range(40):
            now = datetime.datetime.now(lagos)
            if now.microsecond < 500000:
                break
            time.sleep(0.05)
        stamp = now.replace(microsecond=900000).strftime(
            "%Y-%m-%d %H:%M:%S.%f WAT")
        self.write_brief(stamp=stamp)
        self.assert_refused("stamp")


if __name__ == "__main__":
    unittest.main()
