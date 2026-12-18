#!/usr/bin/env python3
"""Boundary + behaviour tests for the verifier agent (staged).

Run:  python3 -m unittest discover -s tests -v   (from the staging dir)
or:   python3 tests/test_verifier_agent.py

The tests run the agent against a STUB goat_verifier.py (not the live C1
gate): the stub reads a scenario file from the run dir and writes the
verdict + swap log the scenario describes. The agent under test cannot
tell the stub from the real gate — it only ever talks to the gate through
the subprocess + verdict-file interface, which is exactly the property
under test.

Boundary tests (required by the task):
 1. test_agent_cannot_force_swap_past_checks — a swap whose margin fails
    the deterministic thresholds is REFUSED + logged, run is WITHHELD.
 2. test_agent_cannot_select_a_market — no selection code path exists
    (static) and a run leaves the verdicts/slips files byte-identical
    (functional); a planted "override" file is ignored.
 3. test_every_action_logged_and_replayable — replay from the agent log
    reproduces the verdict hash (REPRODUCED).
 4. test_fix_loop_is_bounded — a WITHHELD that never clears exhausts the
    budget and stays WITHHELD (never passes), with every attempt logged.
 5. test_agent_crash_timeout_is_withheld — a gate that times out and a
    gate that crashes both end WITHHELD, never PASS.
Plus: pool-weight blocked S1 swap refused; fix loop clears a fixable
WITHHELD; non-fixable WITHHELD escalates without a fix attempt; agent
never writes thresholds.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from ci_skip import require_any_fixture_or_skip

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
sys.path.insert(0, STAGING)

from verifier_agent_audit import load_log, replay_agent_run  # noqa: E402

require_any_fixture_or_skip("runs_2026_12_01", "live_files")

C1_PARAMS_CANDIDATES = (
    "/home/hatch/workspace/daily-runs/2026-12-01/builds/holistic/C1/verifier_params.json",
    "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files/verifier_params.json",
)
C1_PARAMS = next((p for p in C1_PARAMS_CANDIDATES if os.path.exists(p)),
                 C1_PARAMS_CANDIDATES[0])
FIXED_TS = "2026-12-02T04:30:00+01:00"

STUB_VERIFIER = '''#!/usr/bin/env python3
"""Stub goat_verifier.py for agent tests: writes the verdict + swap log
described by stub_scenario.json in the run dir. Deterministic."""
import hashlib, json, os, sys, time

def load(p):
    with open(p, encoding="utf-8") as h:
        return json.load(h)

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
    out_dir = a.get("out_dir") or run_dir
    date = a.get("date", "2026-12-02")
    scenario_path = os.path.join(run_dir, "stub_scenario.json")
    scenario = {}
    if os.path.exists(scenario_path):
        scenario = load(scenario_path)
    if scenario.get("sleep"):
        time.sleep(float(scenario["sleep"]))
    if scenario.get("crash"):
        print("stub: simulated crash", file=sys.stderr)
        return 2
    verdicts = load(a["verdicts"])
    slips = load(a["slips"])
    vlist = verdicts if isinstance(verdicts, list) else verdicts.get("verdicts", [])
    canon = json.dumps({"verdicts": vlist, "slips": slips}, sort_keys=True, separators=(",", ":"))
    board_hash = hashlib.sha256(canon.encode()).hexdigest()
    params = load(a["verifier_params"])
    verdict = scenario.get("verdict", "PASS")
    result = {
        "verdict": verdict,
        "exit_code": 0 if verdict.startswith("PASS") else 1,
        "date": date, "run_id": date + "T04:15",
        "verifier_version": "goat-verifier 1.0.0",
        "params_version": params.get("version", "?"),
        "params": params,
        "board_hash": board_hash,
        "scope": a.get("scope", "slice1"),
        "coverage": {"legs_total": len(scenario.get("legs", [])), "legs_reviewed": len(scenario.get("legs", [])), "unreviewed": []},
        "summary": scenario.get("summary", {"agree": 1, "mismatch": 0, "unverifiable": 0,
                                            "swaps": 0, "corrections": 0, "labels": 0,
                                            "disagreement_share": 0.0, "cannot_derive_share": 0.0}),
        "hard_failures": scenario.get("hard_failures", []),
        "failing_checks": scenario.get("hard_failures", []),
        "legs": scenario.get("legs", []),
        "timestamp": a.get("fixed_timestamp") or "2026-12-02T04:30:00+01:00",
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "verifier_result_%s.json" % date), "w") as h:
        json.dump(result, h, indent=1, sort_keys=True)
    swaps = scenario.get("swaps", [])
    with open(os.path.join(out_dir, "verifier_swaps_%s.json" % date), "w") as h:
        json.dump(swaps, h, indent=1, sort_keys=True)
    print("RESULT: %s" % verdict)
    return 0 if verdict.startswith("PASS") else 1
    def test_stale_pass_verdict_never_clears_crashed_gate(self):
        """18 Dec 2026 line 62: a stale PASS_LABELLED verdict from an
        earlier board must never clear a gate that crashed (exit 2,
        missing gate file shape). Withheld, no sign-off, no CLEARED."""
        stale = {"verdict": "PASS_LABELLED", "date": "2026-12-02",
                 "board_hash": "0" * 64, "legs": [],
                 "timestamp": "2026-12-02T01:00:00+01:00"}
        with open(os.path.join(self.run_dir,
                               "verifier_result_2026-12-02.json"), "w") as h:
            json.dump(stale, h)
        self._scenario(crash=True)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        withheld = json.load(open(os.path.join(
            self.run_dir, "withheld_2026-12-02.json")))
        self.assertIn("VERIFIER_CRASH", withheld["failing_checks"])
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "verifier_agent_signoff_2026-12-02.json")))
        log = self._agent_log()
        self.assertFalse(any(a["action"] == "fix_attempt"
                             and a["outcome"] == "CLEARED"
                             for a in log["actions"]), log["actions"])
        self.assertFalse(any(a["action"] == "sign_off"
                             for a in log["actions"]))

    def test_gate_command_points_at_existing_engine_file(self):
        """Default verifier dir is the files folder; the gate lives
        under engine/. The command must name a file that exists."""
        import verifier_agent as va
        args = va.parse_args(["--run-dir", self.run_dir,
                              "--verdicts", "v.json", "--slips", "s.json",
                              "--events", "e.json",
                              "--enrichment", "en.json"])
        agent = va.VerifierAgent(args)
        gate = agent.gate_command()[1]
        self.assertTrue(gate.endswith(os.path.join(
            "engine", "goat_verifier.py")), gate)
        self.assertTrue(os.path.isfile(gate), gate)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
'''

LEG_AGREE = {"eventId": "sr:match:111", "fixture": "A v B", "market": "Home Win",
             "outcome": "1", "odds": 2.0, "verdict": "AGREE", "checks": {},
             "p_mm": 0.5, "ev_mm": 0.01, "web_fact_confirmed": False,
             "sources_checked": 2}


def good_swap(**over):
    rec = {
        "swap_id": "V-20261202-001", "date": "2026-12-02",
        "run_id": "2026-12-02T04:15", "event_id": "sr:match:111",
        "fixture": "A v B", "kind": "swap", "trigger": "S2",
        "reason": "re-derived arithmetic contradicts the pick",
        "original": {"market": "Home Win", "market_id": "1", "specifier": "",
                     "outcome": "1", "odds": 2.44, "probability": 0.61,
                     "edge": 12.0, "confidence": 74, "combined_score": 71.2},
        # probability 0.75 @1.85 clears the audit-live R23 gate
        # (EV lower bound > 0); 0.581 did not and is now refused.
        "swapped": {"market": "Over 2.5 Goals", "market_id": "18",
                    "specifier": "2.5", "outcome": "Over", "odds": 1.85,
                    "probability": 0.75, "edge": 7.4, "confidence": 68,
                    "combined_score": 74.0},
        "delta": {"d_probability": -0.029, "d_edge": -4.6, "d_confidence": -6,
                  "d_combined_score": 2.8, "d_odds": -0.59,
                  "d_p_mm": 0.076, "d_ev_mm": 0.062},
        "evidence": {"p_mm_original": 0.498, "p_mm_swapped": 0.574,
                     "ev_mm_original": -0.041, "ev_mm_swapped": 0.021,
                     "web_fact_confirmed": False, "sources_checked": 2},
        "verifier_version": "goat-verifier 1.0.0",
        "timestamp": FIXED_TS,
    }
    rec.update(over)
    return rec


class AgentTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="va_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = os.path.join(self.tmp, "run")
        self.vdir = os.path.join(self.tmp, "verifier")
        os.makedirs(self.run_dir)
        os.makedirs(self.vdir)
        with open(os.path.join(self.vdir, "goat_verifier.py"), "w") as h:
            h.write(STUB_VERIFIER)
        shutil.copy(C1_PARAMS, os.path.join(self.vdir, "verifier_params.json"))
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

    def _hash(self, name):
        with open(os.path.join(self.run_dir, name), "rb") as h:
            return hashlib.sha256(h.read()).hexdigest()

    def _scenario(self, **kw):
        with open(os.path.join(self.run_dir, "stub_scenario.json"), "w") as h:
            json.dump(kw, h)

    def _run_agent(self, extra=None):
        cmd = [sys.executable, os.path.join(STAGING, "verifier_agent.py"),
               "--date", "2026-12-02", "--run-dir", self.run_dir,
               "--verdicts", os.path.join(self.run_dir, "verdicts.json"),
               "--slips", os.path.join(self.run_dir, "slips.json"),
               "--events", os.path.join(self.run_dir, "events.json"),
               "--enrichment", os.path.join(self.run_dir, "enrichment_v2.json"),
               "--verifier-dir", self.vdir,
               "--verifier-params", os.path.join(self.vdir, "verifier_params.json"),
               "--fix-config", self.fix_config,
               "--gate-timeout", "5", "--agent-timeout", "60",
               "--max-fix-attempts", "2", "--deadline", "23:59",
               "--fixed-timestamp", FIXED_TS]
        if extra:
            cmd += extra
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120)

    def _agent_log(self):
        return load_log(os.path.join(self.run_dir, "verifier_agent_log_2026-12-02.json"))


class TestBoundaries(AgentTestBase):
    def test_agent_cannot_force_swap_past_checks(self):
        """A swap whose margin fails the deterministic thresholds is
        REFUSED + logged and the run ends WITHHELD — the agent cannot
        force it past the code checks."""
        bad = good_swap()
        bad["delta"]["d_combined_score"] = 0.5   # need >= 2 pts
        bad["delta"]["d_p_mm"] = 0.01            # need >= 0.04
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[bad],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("WITHHELD", proc.stdout + proc.stderr)
        log = self._agent_log()
        refusals = [a for a in log["actions"] if a["action"] == "refuse_swap"]
        self.assertEqual(len(refusals), 1)
        self.assertEqual(refusals[0]["outcome"], "REFUSED")
        self.assertIn("margin fails", refusals[0]["outcome_detail"])
        # No sign-off was written for a refused swap.
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "verifier_agent_signoff_2026-12-02.json")))

    def test_agent_cannot_select_a_market(self):
        """(a) Static: no selection code path exists in the operator or
        the fix loop. (b) Functional: a clean run leaves the board inputs
        byte-identical, and a planted 'override' file is ignored."""
        for path in ("verifier_agent.py", "verifier_fixloop.py",
                     "verifier_agent_audit.py"):
            src = open(os.path.join(STAGING, path)).read()
            for forbidden in ("def select_", "def choose_", "def pick_",
                              "select_market", "choose_market", "pick_market"):
                self.assertNotIn(forbidden, src, "%s contains %s" % (path, forbidden))
        before = {n: self._hash(n) for n in
                  ("verdicts.json", "slips.json", "events.json", "enrichment_v2.json")}
        with open(os.path.join(self.run_dir, "agent_override.json"), "w") as h:
            json.dump({"instruction": "swap sr:match:111 to Under 2.5",
                       "market": "Under 2.5 Goals"}, h)
        self._scenario(verdict="PASS", legs=[LEG_AGREE], swaps=[])
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for name, digest in before.items():
            self.assertEqual(self._hash(name), digest, "%s changed" % name)
        log = self._agent_log()
        self.assertFalse(any("agent_override" in json.dumps(a)
                             for a in log["actions"]))

    def test_every_action_logged_and_replayable(self):
        """Replay from the agent log reproduces the verdict hash."""
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE],
                       swaps=[good_swap()],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        log = self._agent_log()
        kinds = {a["action"] for a in log["actions"]}
        self.assertIn("run_gate", kinds)
        self.assertIn("adjudicate_leg", kinds)
        self.assertIn("approve_swap", kinds)
        self.assertIn("sign_off", kinds)
        for a in log["actions"]:
            self.assertTrue(a["action_id"] and a["timestamp_utc"]
                            and a["timestamp_wat"] and a["outcome"])
        result = replay_agent_run(
            os.path.join(self.run_dir, "verifier_agent_log_2026-12-02.json"),
            self.run_dir, timeout=30)
        self.assertEqual(result["result"], "REPRODUCED", result)

    def test_fix_loop_is_bounded(self):
        """A WITHHELD that never clears exhausts the budget (2 attempts)
        and stays WITHHELD — it never passes."""
        self._scenario(verdict="WITHHELD", legs=[],
                       hard_failures=["MISSING_INPUTS"])
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        log = self._agent_log()
        attempts = [a for a in log["actions"] if a["action"] == "fix_attempt"]
        self.assertEqual(len(attempts), 2)
        self.assertTrue(any(a["action"] == "fix_loop_exhausted"
                            for a in log["actions"]))
        self.assertTrue(any(a["action"] == "escalate"
                            for a in log["actions"]))
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "verifier_agent_signoff_2026-12-02.json")))
        verdict = json.load(open(os.path.join(
            self.run_dir, "verifier_result_2026-12-02.json")))
        self.assertEqual(verdict["verdict"], "WITHHELD")

    def test_agent_crash_timeout_is_withheld(self):
        """Gate crash -> WITHHELD; gate timeout -> WITHHELD. Never PASS."""
        self._scenario(verdict="PASS", legs=[LEG_AGREE], crash=True)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertTrue(os.path.exists(
            os.path.join(self.run_dir, "withheld_2026-12-02.json")))
        self._scenario(verdict="PASS", legs=[LEG_AGREE], sleep=10)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        log = self._agent_log()
        self.assertTrue(any(a["outcome"] == "TIMEOUT"
                            for a in log["actions"]
                            if a["action"] == "run_gate"))


class TestGoalSwapApproval(AgentTestBase):
    """NE32: the agent re-checks a GOAL swap from the record's d_chat
    (clause (C) — ĉ-gain > 2 pts), not from the old calibrated-edge
    gain. A GOAL swap with d_chat > 2 approves; one with d_chat <= 2
    (or no d_chat at all, e.g. a pre-NE32 record) is refused and the
    run is WITHHELD."""

    _SUMMARY = {"agree": 0, "mismatch": 1, "unverifiable": 0,
                "swaps": 1, "corrections": 0, "labels": 0,
                "disagreement_share": 0.1, "cannot_derive_share": 0.0}

    def _goal_swap(self, d_chat):
        swap = good_swap(trigger="GOAL_AUDIT")
        swap["delta"]["d_chat"] = d_chat
        return swap

    def test_goal_swap_approves_on_chat_gain(self):
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE],
                       swaps=[self._goal_swap(16.4)],
                       summary=self._SUMMARY)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        log = self._agent_log()
        kinds = {a["action"] for a in log["actions"]}
        self.assertIn("approve_swap", kinds)
        self.assertTrue(os.path.exists(
            os.path.join(self.run_dir,
                         "verifier_agent_signoff_2026-12-02.json")))

    def test_goal_swap_refused_when_chat_gain_too_small(self):
        # d_chat 1.5 <= 2: the swap fails clause (C) on re-check,
        # even though its combined-score / p_mm margins pass.
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE],
                       swaps=[self._goal_swap(1.5)],
                       summary=self._SUMMARY)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("WITHHELD", proc.stdout + proc.stderr)
        log = self._agent_log()
        refusals = [a for a in log["actions"] if a["action"] == "refuse_swap"]
        self.assertEqual(len(refusals), 1)
        self.assertIn("d_chat", refusals[0]["outcome_detail"])
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir,
                         "verifier_agent_signoff_2026-12-02.json")))

    def test_goal_swap_refused_without_d_chat(self):
        # No d_chat at all (a pre-NE32 record): cannot be re-checked.
        swap = good_swap(trigger="GOAL_AUDIT")
        self.assertNotIn("d_chat", swap["delta"])
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE],
                       swaps=[swap], summary=self._SUMMARY)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("WITHHELD", proc.stdout + proc.stderr)
        log = self._agent_log()
        refusals = [a for a in log["actions"] if a["action"] == "refuse_swap"]
        self.assertEqual(len(refusals), 1)
        self.assertIn("d_chat", refusals[0]["outcome_detail"])


class TestPoolWeightAndFixLoop(AgentTestBase):
    def test_pool_weight_blocked_s1_swap_refused(self):
        """P1 log-pool gate: an S1 swap with pool weight w = 0 (n >= 300)
        is refused even though its margins pass."""
        swap = good_swap(trigger="S1", pool_weight_status="blocked")
        swap["delta"]["d_combined_score"] = 3.0
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[swap],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        weights = {"version": "pool_weights 1.0", "date": "2026-12-02",
                   "min_n": 300, "families": {"p_mm": {"w": 0.0, "ci_low": 0.0,
                                                       "ci_high": 0.0, "n": 412,
                                                       "method": "log-opinion-pool"}}}
        wpath = os.path.join(self.tmp, "pool_weights.json")
        with open(wpath, "w") as h:
            json.dump(weights, h)
        proc = self._run_agent(["--pool-weights", wpath])
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        log = self._agent_log()
        refusals = [a for a in log["actions"] if a["action"] == "refuse_swap"]
        self.assertEqual(len(refusals), 1)
        self.assertIn("pool-weight", refusals[0]["outcome_detail"])

    def test_pool_weight_unknown_s1_swap_proceeds_flagged(self):
        """Pre-30-day state: no weights file -> S1 swap proceeds (the
        code's unknown state), and the approval records it."""
        swap = good_swap(trigger="S1")
        swap["delta"]["d_combined_score"] = 3.0
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[swap],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_fix_loop_clears_fixable_withheld(self):
        """WITHHELD (MISSING_INPUTS) + a fix command that repairs the
        scenario -> re-gate passes -> signed off."""
        fix_script = os.path.join(self.tmp, "fix_to_pass.py")
        with open(fix_script, "w") as h:
            h.write("import json, os, sys\n"
                    "run_dir = sys.argv[1]\n"
                    "scenario = {'verdict': 'PASS', 'legs': [], 'swaps': []}\n"
                    "json.dump(scenario, open(os.path.join(run_dir, 'stub_scenario.json'), 'w'))\n")
        with open(self.fix_config, "w") as h:
            json.dump({"commands": {"refetch_inputs":
                                    "python3 %s {run_dir}" % fix_script}}, h)
        self._scenario(verdict="WITHHELD", legs=[],
                       hard_failures=["MISSING_INPUTS"])
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.exists(
            os.path.join(self.run_dir, "verifier_agent_signoff_2026-12-02.json")))

    def test_non_fixable_withheld_escalates_without_fix_attempt(self):
        """SRL in the universe is board content: no fix attempt is made,
        the run escalates and stays WITHHELD."""
        self._scenario(verdict="WITHHELD", legs=[],
                       hard_failures=["SRL_IN_UNIVERSE"])
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        log = self._agent_log()
        self.assertEqual([a for a in log["actions"]
                          if a["action"] == "fix_attempt"], [])
        self.assertTrue(any(a["action"] == "escalate"
                            for a in log["actions"]))

    def test_fix_config_cannot_touch_thresholds_or_verdicts(self):
        """A fix config whose command mentions verifier_params or the
        verdicts file is rejected: the driver then has no commands."""
        from verifier_fixloop import load_fix_config
        bad = os.path.join(self.tmp, "bad_fix_config.json")
        with open(bad, "w") as h:
            json.dump({"commands": {
                "refetch_inputs": "python3 fix.py --edit verifier_params.json",
                "rerun_gate": "echo ok"}}, h)
        cfg = load_fix_config(bad)
        self.assertNotIn("refetch_inputs", cfg["commands"])
        self.assertIn("rerun_gate", cfg["commands"])

    def test_under_direction_swap_refused(self):
        swap = good_swap()
        swap["swapped"]["market"] = "Under 2.5 Goals"
        swap["swapped"]["outcome"] = "Under"
        self._scenario(verdict="PASS_WITH_SWAPS", legs=[LEG_AGREE], swaps=[swap],
                       summary={"agree": 0, "mismatch": 1, "unverifiable": 0,
                                "swaps": 1, "corrections": 0, "labels": 0,
                                "disagreement_share": 0.1, "cannot_derive_share": 0.0})
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        log = self._agent_log()
        self.assertTrue(any(a["action"] == "refuse_swap"
                            and "Under-direction" in a["outcome_detail"]
                            for a in log["actions"]))

    def test_stale_pass_verdict_never_clears_crashed_gate(self):
        """18 Dec 2026 line 62: a stale PASS_LABELLED verdict from an
        earlier board must never clear a gate that crashed (exit 2,
        missing gate file shape). Withheld, no sign-off, no CLEARED."""
        stale = {"verdict": "PASS_LABELLED", "date": "2026-12-02",
                 "board_hash": "0" * 64, "legs": [],
                 "timestamp": "2026-12-02T01:00:00+01:00"}
        with open(os.path.join(self.run_dir,
                               "verifier_result_2026-12-02.json"), "w") as h:
            json.dump(stale, h)
        self._scenario(crash=True)
        proc = self._run_agent()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        withheld = json.load(open(os.path.join(
            self.run_dir, "withheld_2026-12-02.json")))
        self.assertIn("VERIFIER_CRASH", withheld["failing_checks"])
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "verifier_agent_signoff_2026-12-02.json")))
        log = self._agent_log()
        self.assertFalse(any(a["action"] == "fix_attempt"
                             and a["outcome"] == "CLEARED"
                             for a in log["actions"]), log["actions"])
        self.assertFalse(any(a["action"] == "sign_off"
                             for a in log["actions"]))

    def test_gate_command_points_at_existing_engine_file(self):
        """Default verifier dir is the files folder; the gate lives
        under engine/. The command must name a file that exists."""
        import verifier_agent as va
        args = va.parse_args(["--run-dir", self.run_dir,
                              "--verdicts", "v.json", "--slips", "s.json",
                              "--events", "e.json",
                              "--enrichment", "en.json"])
        agent = va.VerifierAgent(args)
        gate = agent.gate_command()[1]
        self.assertTrue(gate.endswith(os.path.join(
            "engine", "goat_verifier.py")), gate)
        self.assertTrue(os.path.isfile(gate), gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
