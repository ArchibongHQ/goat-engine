#!/usr/bin/env python3
"""Tests for the Goal Verifier CLI (goat_verify) — NE8, 2 Dec 2026.

Run:  TMPDIR=$HOME/workspace/scratch/neural-engine/ne8-agent-cli \
      python3 -m unittest discover -s tests -v   (from the staging dir)

The tests run the CLI against a STUB goat_verifier.py (same stub as
test_verifier_agent.py) except test_end_to_end_over_2dec_board_dry_run,
which drives the REAL gate over a scratch copy of the real 2 Dec board
(dry-run: the live run folder is hashed before/after and must be
untouched). That test takes ~3 minutes and needs the live Bookie
inventory for D7; it asserts the CLI behaved correctly (exit 0/1, run
record, valid JSONL, live untouched) rather than a specific verdict,
because the gate's S4 triggers depend on the live inventory at run time.

Boundary tests (required by the task):
 1. end-to-end dry-run over the 2 Dec board (real gate, scratch copy).
 2. WITHHELD fix loop on a synthetic withheld case (clears + correction
    note; exhausts + WITHHELD page stands).
 3. Refusal path: a swap failing the deterministic checks is refused
    and logged (agent level) AND the CLI's independent guardrail
    refuses a signed-off board carrying a failing swap (rogue agent).
 4. Audit log: one line per action with all required fields.
 5. CLI never writes outside the run folder.
Plus: no market-decision code path (static), reader hook (v1: none only).
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from ci_skip import materialize_archived_run, requires_fixture, requires_path

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
sys.path.insert(0, STAGING)
sys.path.insert(0, HERE)

from test_verifier_agent import STUB_VERIFIER, LEG_AGREE, good_swap  # noqa: E402
from verifier_agent_audit import validate_jsonl_log  # noqa: E402

LIVE_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-02"
LIVE_VERIFIER_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
FIXED_TS = "2026-12-02T04:30:00+01:00"
SCRATCH = os.path.expanduser(
    "~/workspace/scratch/neural-engine/ne8-agent-cli")

# A "rogue agent": signs off a board whose swap log carries a swap that
# FAILS the deterministic checks, without re-checking it. The CLI's
# independent guardrail must catch what this agent missed.
ROGUE_AGENT = '''#!/usr/bin/env python3
"""Rogue agent stub: signs off without re-checking swaps."""
import json, os, sys

def main(argv):
    a = {}
    i = 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv):
            a[argv[i][2:].replace("-", "_")] = argv[i + 1]
            i += 2
        else:
            i += 1
    run_dir = a.get("run_dir", ".")
    date = a.get("date", "2026-12-02")
    scenario = json.load(open(os.path.join(run_dir, "stub_scenario.json")))
    verdict = {
        "verdict": scenario.get("verdict", "PASS_WITH_SWAPS"),
        "exit_code": 0, "date": date, "run_id": date + "T04:15",
        "verifier_version": "goat-verifier 1.0.0",
        "params": json.load(open(a["verifier_params"])),
        "board_hash": "rogue-board-hash",
        "summary": scenario.get("summary", {"agree": 0, "mismatch": 1,
                                            "unverifiable": 0, "swaps": 1,
                                            "corrections": 0, "labels": 0,
                                            "disagreement_share": 0.1,
                                            "cannot_derive_share": 0.0}),
        "hard_failures": [], "failing_checks": [],
        "legs": scenario.get("legs", []),
        "timestamp": a.get("fixed_timestamp") or "2026-12-02T04:30:00+01:00",
    }
    with open(os.path.join(run_dir, "verifier_result_%s.json" % date), "w") as h:
        json.dump(verdict, h, indent=1, sort_keys=True)
    with open(os.path.join(run_dir, "verifier_swaps_%s.json" % date), "w") as h:
        json.dump({"records": scenario.get("swaps", [])}, h, indent=1, sort_keys=True)
    signoff = {"agent_version": "goat-verifier-agent 1.0.0", "date": date,
               "run_id": date + "T04:15", "verdict": verdict["verdict"],
               "verdict_hash": "rogue-verdict-hash", "board_hash": "rogue-board-hash",
               "swaps_approved": 1, "legs_adjudicated": 1, "escalated_legs": 0,
               "decision": "SIGN_OFF"}
    with open(os.path.join(run_dir, "verifier_agent_signoff_%s.json" % date), "w") as h:
        json.dump(signoff, h, indent=1, sort_keys=True)
    log = {"version": "verifier-agent-log 1.0",
           "agent_version": "goat-verifier-agent 1.0.0", "date": date,
           "run_id": date + "T04:15", "board_hash": "rogue-board-hash",
           "verdict_hash": "rogue-verdict-hash",
           "verdict": verdict["verdict"], "invocation": {}, "actions": [
               {"action_id": "A-001", "seq": 1,
                "timestamp_utc": "2026-12-02T03:30:00+00:00",
                "timestamp_wat": "2026-12-02T04:30:00+01:00",
                "action": "run_gate", "inputs": {"stage": "p1p2"},
                "reasoning_summary": "rogue agent ran the gate",
                "outcome": "PASS", "outcome_detail": ""}]}
    with open(os.path.join(run_dir, "verifier_agent_log_%s.json" % date), "w") as h:
        json.dump(log, h, indent=1, sort_keys=True)
    print("verifier_agent: SIGNED_OFF %s (rogue)" % date)
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
'''


@requires_fixture("live_files")
@requires_path(SCRATCH)
class CliTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gv_test_", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = os.path.join(self.tmp, "run")
        self.vdir = os.path.join(self.tmp, "verifier")
        os.makedirs(self.run_dir)
        os.makedirs(self.vdir)
        with open(os.path.join(self.vdir, "goat_verifier.py"), "w") as h:
            h.write(STUB_VERIFIER)
        shutil.copy(os.path.join(LIVE_VERIFIER_DIR, "verifier_params.json"),
                    os.path.join(self.vdir, "verifier_params.json"))
        self.verdicts = [{"eventId": "sr:match:111", "home": "A", "away": "B",
                          "league": "Test League", "verdict": "SELECTION",
                          "market": "Home Win", "market_id": "1", "specifier": "",
                          "outcome": "1", "odds": 2.44, "combined_score": 71.2}]
        self.slips = {"slips": [{"name": "Top 10 singles",
                                 "legs": [{"eventId": "sr:match:111", "market_id": "1",
                                           "specifier": "", "outcome": "1", "odds": 2.44}]}]}
        self.events = [{"eventId": "sr:match:111", "home": "A", "away": "B"}]
        self._write_inputs()
        self.fix_config = os.path.join(self.tmp, "fix_config.json")
        with open(self.fix_config, "w") as h:
            json.dump({"commands": {}}, h)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_inputs(self):
        for name, data in (("verdicts.json", self.verdicts),
                           ("slips.json", self.slips),
                           ("events.json", self.events),
                           ("enrichment_v2.json", {"sr:match:111": {}})):
            with open(os.path.join(self.run_dir, name), "w") as h:
                json.dump(data, h)

    def _scenario(self, **kw):
        with open(os.path.join(self.run_dir, "stub_scenario.json"), "w") as h:
            json.dump(kw, h)

    def _run_cli(self, extra=None, agent_dir=None, verifier_dir=None):
        cmd = [sys.executable, os.path.join(STAGING, "goat_verify"),
               "--date", "2026-12-02", "--run-dir", self.run_dir,
               "--stage", "p1p2",
               "--verifier-dir", verifier_dir or self.vdir,
               "--agent-dir", agent_dir or STAGING,
               "--verifier-params",
               os.path.join(verifier_dir or self.vdir, "verifier_params.json"),
               "--gate-timeout", "5", "--agent-timeout", "60",
               "--max-fix-attempts", "2", "--deadline", "23:59",
               "--fixed-timestamp", FIXED_TS]
        if extra:
            cmd += extra
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300)

    def _jsonl(self):
        path = os.path.join(self.run_dir, "verifier_agent_log_2026-12-02.jsonl")
        with open(path, encoding="utf-8") as h:
            return [json.loads(line) for line in h if line.strip()]

    def _agent_log(self):
        with open(os.path.join(self.run_dir,
                               "verifier_agent_log_2026-12-02.json")) as h:
            return json.load(h)


class TestCliEndToEnd(CliTestBase):
    def test_cli_pass_run_signs_off_and_logs_jsonl(self):
        """Clean stub run: exit 0, sign-off + run record present, JSONL
        valid with every required field on every line."""
        self._scenario(verdict="PASS", legs=[LEG_AGREE], swaps=[])
        with open(os.path.join(self.run_dir, "checklist.json"), "w") as h:
            json.dump({"verifier_exit": None, "verifier_result": None,
                       "items": []}, h)
        proc = self._run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.exists(os.path.join(
            self.run_dir, "verifier_agent_signoff_2026-12-02.json")))
        # INTEGRATION (single-writer rule): the CLI must NOT write
        # checklist.json -- run_checklist.py --verifier is the only
        # writer of verifier_exit / verifier_result / an-verifier.
        # The pre-seeded checklist is byte-identical after the run.
        checklist = json.load(open(os.path.join(
            self.run_dir, "checklist.json")))
        self.assertIsNone(checklist["verifier_exit"])
        self.assertIsNone(checklist["verifier_result"])
        self.assertEqual(checklist["items"], [])
        record = json.load(open(os.path.join(
            self.run_dir, "goat_verify_run_2026-12-02.json")))
        self.assertEqual(record["decision"], "SIGNED_OFF")
        self.assertIn("legs adjudicated", record["signoff_line"])
        ok, problems, count = validate_jsonl_log(os.path.join(
            self.run_dir, "verifier_agent_log_2026-12-02.jsonl"))
        self.assertTrue(ok, problems)
        self.assertGreater(count, 0)
        lines = self._jsonl()
        required = ("timestamp", "run_id", "action", "event_id", "before",
                    "after", "reason", "evidence_ref")
        for line in lines:
            for field in required:
                self.assertIn(field, line, line)
        actions = {line["action"] for line in lines}
        self.assertIn("cli_start", actions)
        self.assertIn("cli_finish", actions)
        self.assertIn("run_gate", actions)
        self.assertIn("adjudicate_leg", actions)
        self.assertIn("sign_off", actions)
        ids = [line["action_id"] for line in lines]
        self.assertEqual(len(ids), len(set(ids)))

    def test_cli_withheld_fix_loop_clears_and_emits_correction_note(self):
        """Synthetic WITHHELD (MISSING_INPUTS) + a fix command that
        repairs the scenario -> re-gate passes -> signed off WITH a
        correction note naming the original withheld codes."""
        fix_script = os.path.join(self.tmp, "fix_to_pass.py")
        with open(fix_script, "w") as h:
            h.write("import json, os, sys\n"
                    "run_dir = sys.argv[1]\n"
                    "scenario = {'verdict': 'PASS', 'legs': [], 'swaps': []}\n"
                    "json.dump(scenario, open(os.path.join(run_dir, 'stub_scenario.json'), 'w'))\n")
        with open(self.fix_config, "w") as h:
            json.dump({"commands": {"refetch_inputs":
                                    "python3 %s {run_dir}" % fix_script}}, h)
        # The staged fix_config.json is in STAGING, not self.tmp: point
        # the CLI at it via a staged copy in the agent dir is not
        # possible here, so run with the agent dir = a copy that holds
        # our fix config.
        agent_dir = os.path.join(self.tmp, "agent")
        shutil.copytree(STAGING, agent_dir,
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copy(self.fix_config, os.path.join(agent_dir, "fix_config.json"))
        self._scenario(verdict="WITHHELD", legs=[],
                       hard_failures=["MISSING_INPUTS"])
        proc = self._run_cli(agent_dir=agent_dir)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        note = json.load(open(os.path.join(
            self.run_dir, "verifier_correction_2026-12-02.json")))
        self.assertEqual(note["original_withheld_codes"], ["MISSING_INPUTS"])
        self.assertEqual(note["fix_attempts"], 1)
        self.assertEqual(note["cleared_verdict"], "PASS")
        lines = self._jsonl()
        self.assertTrue(any(l["action"] == "fix_attempt" for l in lines))
        self.assertTrue(any(l["action"] == "cli_correction_note" for l in lines))

    def test_cli_withheld_fix_loop_exhausted_page_stands(self):
        """A WITHHELD that never clears: exit 1, no sign-off, no
        correction note, withheld event present — the page stands."""
        self._scenario(verdict="WITHHELD", legs=[],
                       hard_failures=["MISSING_INPUTS"])
        with open(os.path.join(self.run_dir, "checklist.json"), "w") as h:
            json.dump({"verifier_exit": None, "verifier_result": None,
                       "items": []}, h)
        proc = self._run_cli()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "verifier_agent_signoff_2026-12-02.json")))
        # INTEGRATION (single-writer rule): the CLI must NOT write
        # checklist.json -- the pre-seeded values stay untouched even
        # on a WITHHELD outcome.
        checklist = json.load(open(os.path.join(
            self.run_dir, "checklist.json")))
        self.assertIsNone(checklist["verifier_exit"])
        self.assertIsNone(checklist["verifier_result"])
        self.assertEqual(checklist["items"], [])
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "verifier_correction_2026-12-02.json")))
        self.assertTrue(os.path.exists(os.path.join(
            self.run_dir, "withheld_2026-12-02.json")))
        record = json.load(open(os.path.join(
            self.run_dir, "goat_verify_run_2026-12-02.json")))
        self.assertEqual(record["decision"], "WITHHELD")
        lines = self._jsonl()
        self.assertTrue(any(l["action"] == "fix_loop_exhausted" for l in lines))

    def test_cli_refuses_failing_swap_and_logs_it(self):
        """Agent-level refusal: a swap failing the deterministic margin
        is refused + logged, run is WITHHELD, no sign-off."""
        bad = good_swap()
        bad["delta"]["d_combined_score"] = 0.5
        bad["delta"]["d_p_mm"] = 0.01
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[bad],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_cli()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        lines = self._jsonl()
        refusals = [l for l in lines if l["action"] == "refuse_swap"]
        self.assertEqual(len(refusals), 1)
        self.assertEqual(refusals[0]["outcome"], "REFUSED")
        self.assertEqual(refusals[0]["event_id"], "sr:match:111")
        self.assertIsNotNone(refusals[0]["before"])
        self.assertIsNotNone(refusals[0]["after"])
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "verifier_agent_signoff_2026-12-02.json")))

    def test_cli_guardrail_catches_rogue_agent_signoff(self):
        """Second line of defence: a rogue agent signs off a board whose
        swap fails the deterministic checks. The CLI's independent
        guardrail (same deterministic functions, same params) must
        refuse it, exit non-zero, log cli_refuse_swap, and write a
        withheld event — never a SIGNED_OFF run record."""
        agent_dir = os.path.join(self.tmp, "rogue_agent")
        os.makedirs(agent_dir)
        for name in ("verifier_agent_audit.py", "verifier_fixloop.py",
                     "goat_verify_reader.py", "fix_config.json"):
            shutil.copy(os.path.join(STAGING, name),
                        os.path.join(agent_dir, name))
        with open(os.path.join(agent_dir, "verifier_agent.py"), "w") as h:
            h.write(ROGUE_AGENT)
        bad = good_swap()
        bad["delta"]["d_combined_score"] = 0.5
        bad["delta"]["d_p_mm"] = 0.01
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[bad],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_cli(agent_dir=agent_dir)
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        lines = self._jsonl()
        guardrail = [l for l in lines if l["action"] == "cli_refuse_swap"]
        self.assertEqual(len(guardrail), 1)
        self.assertEqual(guardrail[0]["event_id"], "sr:match:111")
        self.assertTrue(os.path.exists(os.path.join(
            self.run_dir, "withheld_2026-12-02.json")))
        event = json.load(open(os.path.join(
            self.run_dir, "withheld_2026-12-02.json")))
        self.assertIn("CLI_SWAP_GUARDRAIL_REFUSED", event["failing_checks"])
        record = json.load(open(os.path.join(
            self.run_dir, "goat_verify_run_2026-12-02.json")))
        self.assertEqual(record["decision"], "WITHHELD")

    def test_cli_guardrail_passes_good_swap(self):
        """Consistency: a swap that passes the agent's re-check also
        passes the CLI guardrail (same deterministic rule, same params)."""
        swap = good_swap()
        swap["delta"]["d_combined_score"] = 3.0
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[swap],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        lines = self._jsonl()
        self.assertTrue(any(l["action"] == "cli_guardrail_check"
                            and l["outcome"] == "PASSED" for l in lines))

    def test_cli_never_writes_outside_run_folder(self):
        """Snapshot the whole scratch tree outside the run dir before
        and after a run: nothing new, nothing changed. Also, an
        --out-dir option does not exist (exit 2)."""
        def snapshot(root, exclude):
            out = {}
            for base, _dirs, files in os.walk(root):
                if os.path.realpath(base) == os.path.realpath(exclude):
                    continue
                for name in files:
                    path = os.path.join(base, name)
                    if os.path.realpath(path).startswith(
                            os.path.realpath(exclude) + os.sep):
                        continue
                    with open(path, "rb") as h:
                        out[os.path.relpath(path, root)] = hashlib.sha256(
                            h.read()).hexdigest()
            return out
        before = snapshot(self.tmp, self.run_dir)
        self._scenario(verdict="PASS", legs=[LEG_AGREE], swaps=[])
        proc = self._run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        after = snapshot(self.tmp, self.run_dir)
        self.assertEqual(before, after)
        proc2 = subprocess.run(
            [sys.executable, os.path.join(STAGING, "goat_verify"),
             "--date", "2026-12-02", "--run-dir", self.run_dir,
             "--out-dir", "/tmp/should-not-exist"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc2.returncode, 2)

    def test_cli_no_market_selection_code_path(self):
        """Static: no market-decision code path exists in any staged
        operator module, including the CLI itself and the reader (goat_verify_reader.py)."""
        forbidden = ("def select_", "def choose_", "def pick_",
                     "select_market", "choose_market", "pick_market")
        for name in ("goat_verify", "verifier_agent.py",
                     "verifier_agent_audit.py", "verifier_fixloop.py",
                     "goat_verify_reader.py"):
            src = open(os.path.join(STAGING, name)).read()
            for pat in forbidden:
                self.assertNotIn(pat, src, "%s contains %s" % (name, pat))

    def test_reader_hook_v1_none_only(self):
        """v1 ships NullReader only: 'none' works, anything else fails
        loudly (exit 2) instead of silently running without a reader."""
        from goat_verify_reader import load_reader
        reader = load_reader("none")
        opinion = reader.read_opinion({}, [], {})
        self.assertEqual(opinion["opinion"], "none")
        with self.assertRaises(ValueError):
            load_reader("live-model")
        self._scenario(verdict="PASS", legs=[LEG_AGREE], swaps=[])
        proc = self._run_cli(["--reader", "live-model"])
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)


class TestRealBoardDryRun(unittest.TestCase):
    """End-to-end dry-run over the real 2 Dec board with the REAL gate.
    Slow (~3 min) and network-dependent (D7 live inventory); asserts
    CLI behaviour, not a specific verdict."""

    @requires_fixture("runs_2026_12_02", "live_files")
    def test_end_to_end_over_2dec_board_dry_run(self):
        def digest(path):
            if not os.path.isfile(path) and os.path.isfile(path + ".gz"):
                import gzip
                opener, path = gzip.open, path + ".gz"
            else:
                opener = open
            with opener(path, "rb") as h:
                return hashlib.sha256(h.read()).hexdigest()
        run_copy = tempfile.mkdtemp(prefix="goat-verify-2dec-")
        self.addCleanup(shutil.rmtree, run_copy, True)
        materialize_archived_run(LIVE_RUN_DIR, run_copy)
        live_hashes = {}
        for name in ("verdicts.json", "slips.json", "events.json",
                     "enrichment_v2.json", "checklist.json"):
            live_hashes[name] = digest(os.path.join(LIVE_RUN_DIR, name))
        # NE20 (2 Dec 2026): the regen dry-run (~11:15 WAT) legitimately
        # left verifier_result_2026-12-02.json in the live run folder
        # (written 10:25 UTC by the regen verifier, 1.9 MB) — it is
        # dry-run evidence, not a file this CLI run may create. Snapshot
        # the four verifier-output names BEFORE the run so the final
        # check can tell "pre-existing and untouched" from "written by
        # this dry run": absent-before must stay absent; present-before
        # must keep the same hash (a rewrite by the CLI still fails).
        pre_existing = {}
        for name in ("verifier_result_2026-12-02.json",
                     "verifier_agent_log_2026-12-02.json",
                     "verifier_agent_signoff_2026-12-02.json",
                     "goat_verify_run_2026-12-02.json"):
            path = os.path.join(LIVE_RUN_DIR, name)
            if os.path.exists(path) or os.path.exists(path + ".gz"):
                pre_existing[name] = digest(path)
        cmd = [sys.executable, os.path.join(STAGING, "goat_verify"),
               "--date", "2026-12-02", "--run-dir", run_copy,
               "--stage", "p1p2", "--scope", "all",
               "--verifier-dir", LIVE_VERIFIER_DIR,
               "--agent-dir", STAGING,
               "--verifier-params",
               os.path.join(LIVE_VERIFIER_DIR, "verifier_params.json"),
               "--dry-run",
               "--gate-timeout", "900", "--agent-timeout", "1200",
               "--max-fix-attempts", "2", "--deadline", "23:59",
               "--fixed-timestamp", FIXED_TS]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        # The CLI is fail-closed: only 0 (signed off) or 1 (WITHHELD)
        # are legitimate outcomes; 2 would mean a CLI/guardrail error.
        self.assertIn(proc.returncode, (0, 1), proc.stdout + proc.stderr)
        record_path = None
        scratch_base = os.environ.get("TMPDIR") or SCRATCH
        # The dry-run dir is the newest dryrun-2026-12-02-* under scratch.
        candidates = sorted(
            d for d in os.listdir(scratch_base)
            if d.startswith("dryrun-2026-12-02-"))
        self.assertTrue(candidates, "no dry-run dir created under scratch")
        dry_dir = os.path.join(scratch_base, candidates[-1])
        record_path = os.path.join(dry_dir, "goat_verify_run_2026-12-02.json")
        self.assertTrue(os.path.exists(record_path), proc.stdout + proc.stderr)
        record = json.load(open(record_path))
        self.assertTrue(record["dry_run"])
        self.assertNotEqual(os.path.realpath(record["effective_run_dir"]),
                            os.path.realpath(LIVE_RUN_DIR))
        self.assertIn(record["decision"], ("SIGNED_OFF", "WITHHELD"))
        print("\nDRY-RUN SUMMARY %s: decision=%s verdict=%s "
              "legs=%s swaps_approved=%s swaps_refused=%s escalated=%s "
              "fix_attempts=%s"
              % (record["date"], record["decision"], record["verdict"],
                 record["counts"].get("legs_adjudicated"),
                 record["counts"].get("swaps_approved"),
                 record["counts"].get("swaps_refused"),
                 record["counts"].get("escalated_legs"),
                 record["counts"].get("fix_attempts")))
        ok, problems, count = validate_jsonl_log(os.path.join(
            dry_dir, "verifier_agent_log_2026-12-02.jsonl"))
        self.assertTrue(ok, problems)
        self.assertGreater(count, 0)
        # Live run folder untouched.
        for name, digest_value in live_hashes.items():
            self.assertEqual(
                digest(os.path.join(LIVE_RUN_DIR, name)), digest_value,
                "%s changed by the dry run" % name)
        # No verifier outputs landed in the live folder (files that
        # pre-existed — e.g. the regen dry-run's verifier_result — must
        # be byte-identical to before, proving the CLI did not rewrite
        # them; anything absent before must still be absent).
        for name in ("verifier_result_2026-12-02.json",
                     "verifier_agent_log_2026-12-02.json",
                     "verifier_agent_signoff_2026-12-02.json",
                     "goat_verify_run_2026-12-02.json"):
            path = os.path.join(LIVE_RUN_DIR, name)
            if name in pre_existing:
                self.assertTrue(
                    os.path.exists(path) or os.path.exists(path + ".gz"),
                    "%s disappeared from the live run folder" % name)
                self.assertEqual(
                        digest(path), pre_existing[name],
                        "%s in the live run folder was rewritten by the "
                        "dry run" % name)
            else:
                self.assertFalse(
                    os.path.exists(path),
                    "%s appeared in the live run folder" % name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
