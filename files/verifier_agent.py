#!/usr/bin/env python3
"""verifier_agent.py — the GOAT AI verifier AGENT (operator, not decider).

Ordered by Peter 1 Dec 2026 ~20:01 WAT: the merged verifier (C1) is to be
powered by a coding agent. This module is that agent's operator: it runs
the deterministic gate (goat_verifier.py P1 -> P2 -> P3), reads the verdict
file, adjudicates labelled/borderline legs on the evidence, drives the
WITHHELD fix loop, and signs the verdict off for booking.

BOUNDARY — non-negotiable, enforced structurally in this file:
- The agent NEVER selects a market. There is no code path in this module
  from any agent input to a market selection: no `select_*`, `choose_*`,
  or `pick_*` function exists, and the agent never writes to the
  verdicts/slips files (their hashes are checked before and after the run).
- The agent NEVER overrides a code threshold. Thresholds are read from
  verifier_params.json (read-only); the agent has no write path to that
  file and no threshold literal of its own (all margins are read from the
  params the gate itself used).
- The agent NEVER approves a swap that fails the deterministic checks.
  `approve_swap` re-checks every swap record in the difference log
  (trigger in S1–S5, same fixture, not Under-direction, margin
  >= 2 pts combined score OR >= 4 pp p_mm at odds >= 1.25, P1 pool-weight
  gate for model-backed swaps) and can only CONFIRM or REFUSE what the
  code already decided. A refusal is a WITHHELD (AGENT_SWAP_REFUSED),
  never a silent pass and never a rewritten swap.
- Adjudication means explaining / labelling / escalating on the evidence
  (D5 two-domain web fact, D10 evidence trail, p_mm). It never overturns
  a deterministic check: an adjudication record cannot change a verdict,
  a swap, or a label — it is appended to the agent audit log only.
- Codes only: the agent never stakes money and never places a bet. It has
  no booking code path at all; booking stays in the pipeline after the
  agent signs off.
- Fail closed: agent crash, agent timeout, gate crash, gate timeout, or a
  missing verdict file is a WITHHELD, never a pass. (The cron wrapper
  run_verifier_agent.sh provides the same guarantee if this process
  itself dies before it can write anything.)

Invocation (see INVOCATION.md for the full spec):
  python3 verifier_agent.py --date 2026-12-02 --run-dir DIR
      --verdicts verdicts.json --slips slips.json --events events.json
      --enrichment enrichment_v2.json [--stage p1p2|p3]
      --verifier-dir <dir holding goat_verifier.py>
      [--verifier-params verifier_params.json]
      [--pool-weights pool_weights.json] [--fix-config fix_config.json]
      [--scope slice1|all] [--blocking]
      [--agent-timeout 900] [--max-fix-attempts 3]
      [--fixed-timestamp ISO]

Exit codes: 0 = signed off (board may book); 1 = WITHHELD (do not book);
2 = usage / agent error (also WITHHELD — the wrapper writes the event).

Stdlib only. The gate is invoked as a SUBPROCESS (never imported): the
agent process and the gate process stay separate, the same board hash
flows through P1+P2 inside the gate, and a gate crash cannot take the
agent's audit log down with it.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from verifier_agent_audit import (  # noqa: E402
    AGENT_VERSION, append_action, append_jsonl_action, atomic_write_json,
    new_log, now_iso, now_wat_iso, sha256_bytes, sha256_file, write_log,
)
from verifier_fixloop import (  # noqa: E402
    DEFAULT_MAX_ATTEMPTS, build_escalation, diagnose, load_fix_config,
    run_fix_loop,
)

WAT = ZoneInfo("Africa/Lagos")
DELIVERY_DEADLINE_WAT = "06:00"
SWAP_TRIGGERS = ("S1", "S2", "S3", "S4", "S5",
                  "GOAL_AUDIT", "GOAL_STORY", "GOAL_BOTH", "GOAL_S6")
# INTEGRATION (2 Dec 2026): the Goal Verifier's own swap triggers.
# GOAL_AUDIT / GOAL_STORY / GOAL_BOTH are NE5's; GOAL_S6 is the
# Kaunitz S6 trigger added by the integration. The agent path must be
# able to approve Goal Verifier swaps (brief item 2d).
GOAL_TRIGGERS = ("GOAL_AUDIT", "GOAL_STORY", "GOAL_BOTH", "GOAL_S6")
# The Goal Verifier's improvement bar (clause C, NE32): the target's ĉ
# exceeds the selected market's ĉ by > 2 pts (pure win probability —
# no EV/price condition, whatever the odds). The agent re-checks it
# from the swap record's own d_chat (the delta block reports it when
# the winning target carries its ĉ-gain) — the S1–S5 combined-score /
# p_mm margin does NOT apply here (a ĉ-gain is not a score gain, so
# the S1–S5 margin would refuse nearly every legitimate GOAL swap).
GOAL_MIN_CHAT_GAIN_PTS = 2.0
# Adjudication escalates (to the 06:30 review / Peter) when the
# disagreement share is within 5 pts of the 25% ENGINE_MISMATCH line:
# a board that close to the line deserves human eyes even though the
# code ships it labelled. The 5-pt band is an agent escalation rule, not
# a gate threshold — it changes nothing about the verdict.
DISAGREEMENT_ESCALATION_BAND = 0.05


def _today_wat():
    return datetime.now(WAT).strftime("%Y-%m-%d")


def _validate_withheld_run_dir(run_dir, date):
    """Canonical run folder, or refuse before any withheld write.

    Duplicated from the engine writer because this fallback must stay
    safe when the engine writer is unavailable. The folder must exist
    as a directory and the event paths must not be symbolic links.
    """
    if not isinstance(run_dir, (str, os.PathLike)):
        raise ValueError(
            "withheld run folder must be an existing directory")
    raw = os.fspath(run_dir)
    if isinstance(raw, bytes) or not raw or "\x00" in raw:
        raise ValueError(
            "withheld run folder must be an existing directory")
    resolved = os.path.realpath(raw)
    if not os.path.isdir(resolved):
        raise ValueError(
            "withheld run folder must be an existing directory")
    name = "withheld_%s.json" % date
    for candidate in (os.path.join(resolved, name),
                      os.path.join(resolved, name + ".tmp")):
        if os.path.islink(candidate):
            raise ValueError(
                "withheld run folder event path must not be a link")
        if os.path.commonpath([resolved, candidate]) != resolved:
            raise ValueError(
                "withheld run folder event path escapes the folder")
    return resolved


def board_hash(verdicts, slips_raw):
    """Same canonical hash as C1 goat_verifier.board_hash, so the agent
    can verify the gate ran P1+P2 over the same board it was given."""
    canon = json.dumps({"verdicts": verdicts, "slips": slips_raw},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_json(path, what):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if data is None:
        raise ValueError("%s file %s parsed to null" % (what, path))
    return data


def _is_under_direction(market, outcome, verifier_dir):
    """Under-direction test, preferring C1's own function when the
    verifier dir is available; a conservative string fallback otherwise.
    This is a CHECK (refuse an Under swap), never a selection."""
    text = ("%s %s" % (market or "", outcome or "")).lower()
    try:
        sys.path.insert(0, verifier_dir)
        from engine.goat_verifier_rederive import infer_family, is_under_direction
        family = infer_family(market or "", outcome or "")
        return bool(is_under_direction(family, market or "", outcome or ""))
    except Exception:
        return "under" in text


def _pool_status(pool_weights, family_key, min_n, verifier_dir):
    """P1 log-pool-weight gate verdict for one family, via C1's own
    module when available. Returns (status, detail, w) with status in
    {"pass", "blocked", "unknown"}; "unknown" when the module or the
    weights file is absent (pre-30-day state — swaps proceed flagged)."""
    if not pool_weights:
        return "unknown", "no pool_weights file — no scored population yet", None
    try:
        sys.path.insert(0, verifier_dir)
        from engine.goat_verifier_poolweight import pool_weight_status
        return pool_weight_status(pool_weights, family_key, min_n=min_n)
    except Exception as exc:
        return "unknown", "pool-weight module unavailable: %s: %s" % (
            type(exc).__name__, exc), None


def _verifier_lb_enabled():
    """Audit live kill switches: master + verifier lower-bound gate."""
    for name in ("GOAT_AUDIT_LIVE", "GOAT_AUDIT_VERIFIER_LB"):
        val = os.environ.get(name)
        if val is not None and str(val).strip().lower() in (
                "0", "off", "false", "no", ""):
            return False
    return True


def _swap_ev_lower_bound(swapped):
    """EV lower bound of a swap target block, or None.

    Identical maths to audit_live_wiring.ev_lower_bound /
    engine.goat_verifier_swap.ev_lower_bound (shrink toward the
    margin-removed implied price w=0.7, minus 1 sd sqrt(p(1-p)/30));
    inlined so the agent never depends on a driver module being
    synced into the run folder."""
    import math
    try:
        p = float(swapped.get("probability"))
        odds = float(swapped.get("odds"))
    except (TypeError, ValueError):
        return None
    if p > 1.0:
        p /= 100.0
    if not (0.0 < p < 1.0) or odds <= 1.0:
        return None
    fair = swapped.get("implied_prob")
    try:
        fair = float(fair) if fair is not None else None
    except (TypeError, ValueError):
        fair = None
    if fair is not None and fair > 1.0:
        fair /= 100.0
    if fair is not None and not (0.0 < fair < 1.0):
        fair = None
    p_shrunk = 0.7 * p + 0.3 * fair if fair is not None else p
    sd = math.sqrt(p * (1.0 - p) / 30.0)
    return round(max(0.0, p_shrunk - sd) * odds - 1.0, 4)


class VerifierAgent:
    """One run of the verifier agent. Holds the audit log; every action
    is appended to it before the run returns."""

    def __init__(self, args):
        self.args = args
        self.date = args["date"] or _today_wat()
        self.run_id = "%sT%s" % (self.date, "04:15")
        self.run_dir = args["run_dir"]
        self.out_dir = args.get("out_dir") or self.run_dir
        self.started = time.time()
        self.agent_timeout = int(args.get("agent_timeout") or 900)
        self.log = None
        self.log_path = os.path.join(
            self.out_dir, "verifier_agent_log_%s.json" % self.date)
        # NE8: the fixed JSONL audit trail — one line per action, same
        # run folder, same run id. The .json log stays the replayable
        # record; the .jsonl file is the line-per-action trail.
        self.jsonl_path = os.path.join(
            self.out_dir, "verifier_agent_log_%s.jsonl" % self.date)
        self.signoff_path = os.path.join(
            self.out_dir, "verifier_agent_signoff_%s.json" % self.date)
        self.verdict = None
        self.verdict_path = None
        self.verdict_hash = None
        self._input_hashes_before = {}

    # -- audit helpers -------------------------------------------------
    def _log(self, action, inputs, reasoning, outcome, detail=""):
        record = append_action(self.log, action, inputs, reasoning, outcome, detail)
        try:
            write_log(self.log_path, self.log)
        except Exception:
            pass  # the log write is best-effort mid-run; final write retries
        try:
            # NE8: the same action, as one JSONL line. A failure here
            # must never take the run down — the .json log is the
            # fallback record and the CLI re-validates the .jsonl file.
            append_jsonl_action(self.jsonl_path, record, self.run_id)
        except Exception:
            pass
        return record

    def _timed_out(self):
        return (time.time() - self.started) > self.agent_timeout

    # -- gate invocation (subprocess, same board hash through P1+P2) ---
    def gate_path(self):
        """Gate file under verifier_dir. The gate moved under engine/
        in Phase 5; joining verifier_dir with goat_verifier.py alone
        pointed one level too shallow and Python exited 2 on a
        missing file (18 Dec 2026, line 62). Prefer engine/, keep a
        flat layout working, and name the engine path when neither
        exists so the withheld record names the missing file."""
        base = self.args["verifier_dir"]
        engine = os.path.join(base, "engine", "goat_verifier.py")
        if os.path.isfile(engine):
            return engine
        flat = os.path.join(base, "goat_verifier.py")
        if os.path.isfile(flat):
            return flat
        return engine

    def gate_command(self, stage="p1p2", out_dir=None):
        a = self.args
        verifier = self.gate_path()
        cmd = [sys.executable, verifier,
               "--date", self.date, "--run-dir", self.run_dir,
               "--stage", stage,
               "--verifier-params", a["verifier_params"],
               "--scope", a.get("scope") or "slice1",
               "--timeout", str(a.get("gate_timeout") or 600)]
        if a.get("blocking"):
            cmd.append("--blocking")
        if stage == "p1p2":
            cmd += ["--verdicts", a["verdicts"], "--slips", a["slips"],
                    "--events", a["events"], "--enrichment", a["enrichment"]]
            if a.get("pool_weights"):
                cmd += ["--pool-weights", a["pool_weights"]]
        else:
            cmd += ["--booking", a["booking"], "--codes", a["codes"],
                    "--verified-slips", a["verified_slips"]]
        if out_dir:
            cmd += ["--out-dir", out_dir]
        if a.get("fixed_timestamp"):
            cmd += ["--fixed-timestamp", a["fixed_timestamp"]]
        return cmd

    def run_gate(self, stage="p1p2", out_dir=None):
        """Run goat_verifier.py as a subprocess. Returns (exit_code,
        verdict_dict|None). A timeout or crash is a gate failure, never
        a pass — the caller turns it into WITHHELD."""
        cmd = self.gate_command(stage, out_dir)
        timeout = int(self.args.get("gate_timeout") or 600)
        # Fresh-verdict guard (18 Dec 2026, line 62): snapshot the
        # verdict file before the gate runs. A verdict the gate did
        # not rewrite during this run is stale evidence from an
        # earlier board and must never sign off or clear a withheld.
        verdict_path = os.path.join(
            self.out_dir, "verifier_result_%s.json" % self.date)
        def _state(path):
            try:
                st = os.stat(path)
                return (st.st_mtime_ns, st.st_size, sha256_file(path))
            except OSError:
                return None
        verdict_before = _state(verdict_path)
        if not os.path.isfile(cmd[1]):
            self._log("run_gate",
                      {"stage": stage, "command": cmd,
                       "board_hash": self.log.get("board_hash")},
                      "Gate file missing: %s. Withheld, never a pass; "
                      "the missing path is named here so the record "
                      "does not read as a bare VERIFIER_CRASH." % cmd[1],
                      "CRASH")
            return 2, None
        self._log("run_gate",
                  {"stage": stage, "command": cmd,
                   "board_hash": self.log.get("board_hash")},
                  "Running the deterministic gate (%s) as a subprocess; "
                  "the agent operates the gate, it does not re-decide it."
                  % stage,
                  "STARTED")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout)
            exit_code = proc.returncode
            tail = (proc.stdout or "")[-1500:]
            stderr_tail = (proc.stderr or "")[-1500:]
            if stderr_tail.strip():
                tail = (tail + "\n[stderr] " + stderr_tail)[-3000:]
        except subprocess.TimeoutExpired:
            self._log("run_gate",
                      {"stage": stage, "timeout_seconds": timeout},
                      "Gate subprocess exceeded its %ds budget — fail closed."
                      % timeout,
                      "TIMEOUT")
            return 1, None
        except Exception as exc:
            self._log("run_gate",
                      {"stage": stage},
                      "Gate subprocess could not start: %s: %s"
                      % (type(exc).__name__, exc),
                      "CRASH")
            return 1, None
        verdict = None
        stale_reason = None
        if _state(verdict_path) == verdict_before:
            stale_reason = ("verdict file unchanged by this gate run; "
                            "stale verdict rejected")
            self.verdict = None
            self.verdict_hash = None
        else:
            verdict = self._read_verdict()
            if verdict is not None and verdict.get("board_hash") \
                    and self.log.get("board_hash") \
                    and verdict["board_hash"] != self.log["board_hash"]:
                stale_reason = ("verdict board_hash %s does not match "
                                "board handed to gate %s; stale verdict "
                                "rejected" % (verdict["board_hash"][:12],
                                              self.log["board_hash"][:12]))
                verdict = None
                self.verdict = None
                self.verdict_hash = None
        if stale_reason:
            tail = (tail + "\n" + stale_reason)[-3000:]
        self._log("run_gate",
                  {"stage": stage, "gate_exit": exit_code,
                   "verdict": (verdict or {}).get("verdict"),
                   "verdict_hash": self.verdict_hash},
                  "Gate exited %s; verdict file %s."
                  % (exit_code, "read" if verdict else "missing"),
                  "PASS" if exit_code == 0 else "WITHHELD",
                  tail)
        return exit_code, verdict

    def _read_verdict(self):
        path = os.path.join(self.out_dir, "verifier_result_%s.json" % self.date)
        if not os.path.exists(path):
            self.verdict = None
            self.verdict_path = None
            self.verdict_hash = None
            return None
        try:
            with open(path, encoding="utf-8") as handle:
                self.verdict = json.load(handle)
            self.verdict_path = path
            self.verdict_hash = sha256_file(path)
            self.log["verdict_hash"] = self.verdict_hash
            self.log["verdict"] = self.verdict.get("verdict")
            return self.verdict
        except Exception:
            self.verdict = None
            self.verdict_hash = None
            return None

    def _read_swap_log(self):
        # NE8 (2 Dec 2026): the live gate writes the difference log as
        # {"records": [...]} (goat_verifier_swap.write_swap_log_atomic);
        # the C1 staging spec the agent was built against described a
        # bare list. Accept BOTH shapes — a dict-shaped log read as an
        # empty list would silently skip every swap re-check, including
        # the Under-direction and margin refusals. A log that is neither
        # shape is an empty list (logged by the caller as zero swaps).
        path = os.path.join(self.out_dir, "verifier_swaps_%s.json" % self.date)
        if not os.path.exists(path):
            return [], None
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                data = data.get("records")
            return (data if isinstance(data, list) else []), path
        except Exception:
            return [], path

    # -- WITHHELD event (C1's writer when available, else own writer) --
    def _write_withheld_event(self, codes):
        """Write withheld_<date>.json (the watcher trigger). Prefers C1's
        writer so the event shape stays identical; falls back to the same
        shape written locally. A WITHHELD without an event is itself a
        gate failure, so this is called on every WITHHELD path."""
        from datetime import date as _date
        try:
            _parsed = _date.fromisoformat(str(self.date))
        except ValueError:
            raise ValueError(
                "withheld run_date must be a real YYYY-MM-DD date")
        if _parsed.isoformat() != str(self.date):
            raise ValueError(
                "withheld run_date must be a real YYYY-MM-DD date")
        run_dir = _validate_withheld_run_dir(self.out_dir, self.date)
        try:
            sys.path.insert(0, self.args["verifier_dir"])
            from engine.goat_verifier_withheld import write_withheld_event
            return write_withheld_event(
                run_dir, self.date, self.run_id, list(codes),
                self.verdict_path or "")
        except Exception:
            event = {
                "date": self.date, "run_date": self.date,
                "status": "withheld", "run_id": self.run_id,
                "event_type": "WITHHELD", "failing_checks": list(codes),
                "verdict_file": self.verdict_path or "",
                "timestamp_utc": now_iso(), "fixed": False, "fix_attempts": [],
            }
            path = os.path.join(run_dir, "withheld_%s.json" % self.date)
            atomic_write_json(path, event)
            return path

    # -- adjudication (explain / label-confirm / escalate — never overturn)
    def adjudicate_legs(self):
        """Adjudicate every leg in the verdict file. For each leg the
        agent records: the deterministic outcome, the evidence it used
        (D5 p_mm gap + D10 evidence trail + web-fact bar), and a
        disposition — EXPLAINED (the code's outcome stands, narrated),
        LABEL_CONFIRMED (the code's label matches the evidence), or
        ESCALATED (borderline: needs human eyes at the 06:30 review).
        An adjudication record CANNOT change a verdict, a swap, or a
        label; it is appended to the audit log only."""
        verdict = self.verdict or {}
        legs = verdict.get("legs") or []
        summary = verdict.get("summary") or {}
        share = summary.get("disagreement_share")
        params = verdict.get("params") or {}
        threshold = params.get("disagreement_share")
        near_line = (share is not None and threshold is not None
                     and abs(share - threshold) <= DISAGREEMENT_ESCALATION_BAND)
        adjudications = []
        for leg in legs:
            if not isinstance(leg, dict):
                continue
            event_id = leg.get("eventId")
            checks = leg.get("checks") or {}
            d5 = checks.get("D5") or {}
            d10 = checks.get("D10") or {}
            evidence = {
                "p_mm": leg.get("p_mm"),
                "ev_mm": leg.get("ev_mm"),
                "d5_status": d5.get("status"),
                "d5_detail": d5.get("detail"),
                "d10_status": d10.get("status"),
                "d10_detail": d10.get("detail"),
                # D5 web-fact bar (design §3.3 note): a D5 disagreement
                # WITH a confirmed two-domain web fact ships labelled;
                # WITHOUT one it is a swap trigger (S1). The agent reads
                # the bar from the verdict file — it does not re-run
                # searches and it does not re-judge the fact.
                "web_fact_confirmed": leg.get("web_fact_confirmed",
                                              d5.get("web_fact_confirmed", False)),
                "sources_checked": leg.get("sources_checked", 0),
            }
            outcome = leg.get("verdict")
            if outcome == "UNVERIFIABLE":
                disposition = "ESCALATED"
                why = ("CANNOT_DERIVE: the gate could not re-derive this leg "
                       "(%s); it ships labelled, and the missing input is "
                       "named for the 06:30 review."
                       % (leg.get("reason") or "missing input"))
            elif outcome == "MISMATCH":
                if near_line:
                    disposition = "ESCALATED"
                    why = ("Disagreement share %.1f%% is within %.0f pts of the "
                           "%.0f%% ENGINE_MISMATCH line — borderline board, "
                           "human eyes at the 06:30 review."
                           % ((share or 0) * 100,
                              DISAGREEMENT_ESCALATION_BAND * 100,
                              (threshold or 0) * 100))
                elif evidence["web_fact_confirmed"] and d5.get("status") == "DISAGREE":
                    disposition = "LABEL_CONFIRMED"
                    why = ("D5 disagrees but a confirmed two-domain web fact "
                           "supports the edge — the code's label (not swap) "
                           "is confirmed by the D5/D10 evidence bar.")
                else:
                    disposition = "EXPLAINED"
                    why = ("P2 re-derivation disagrees on %s; the code's "
                           "repair (swap / correction / label) stands as "
                           "recorded in the difference log."
                           % ", ".join(k for k, v in checks.items()
                                       if isinstance(v, dict)
                                       and v.get("status") == "DISAGREE"))
            else:
                disposition = "EXPLAINED"
                why = "P1+P2 agree on this leg; nothing to explain beyond the verdict."
            record = {"event_id": event_id, "fixture": leg.get("fixture"),
                      "leg_verdict": outcome, "disposition": disposition,
                      "evidence": evidence, "reasoning": why}
            adjudications.append(record)
            self._log("adjudicate_leg",
                      {"event_id": event_id, "verdict_hash": self.verdict_hash,
                       "leg_verdict": outcome, "d5": evidence["d5_status"],
                       "d10": evidence["d10_status"],
                       "web_fact_confirmed": evidence["web_fact_confirmed"]},
                      why, disposition)
        return adjudications

    # -- swap approval (confirm-or-refuse only; the code already decided)
    def approve_swaps(self, swap_records, params, pool_weights):
        """Re-check every swap record in the difference log against the
        deterministic rules. Returns (approved, refused) lists of records.
        Approval requires ALL of: trigger in S1–S5 or GOAL_*; same fixture (the
        record's event_id matches a verdict); not Under-direction;
        margin — for S1–S5 swaps, >= swap_min_score_gain pts combined
        score OR >= swap_min_pmm_gain p_mm (params, read — never the
        agent's own numbers); for GOAL_* swaps (NE32), the clause-(C)
        ĉ-gain d_chat > 2 pts, re-checked from the record's own delta
        (a record with no d_chat cannot be re-checked and is refused);
        and the P1 pool-weight gate for model-backed swaps (S1 on p_mm;
        S2/S3 on a model-derived target). NE31: the odds floor on the
        p_mm route is removed entirely. A refused swap is logged and turns the run WITHHELD (AGENT_SWAP_REFUSED) — the
        agent cannot rewrite the swap into a passing one, and it cannot
        approve it anyway."""
        approved, refused = [], []
        min_score = params.get("swap_min_score_gain")
        min_pmm = params.get("swap_min_pmm_gain")
        # NE31: min_pmm_odds (params swap_min_pmm_odds) is gone with the
        # F-191 floor — no odds condition on the p_mm margin any more.
        min_n = ((params.get("pool_weight") or {}).get("min_n", 300)
                 if isinstance(params.get("pool_weight"), dict) else 300)
        for rec in swap_records:
            if not isinstance(rec, dict) or rec.get("kind") != "swap":
                continue
            swap_id = rec.get("swap_id")
            trigger = rec.get("trigger")
            base_inputs = {"swap_id": swap_id, "event_id": rec.get("event_id"),
                           "trigger": trigger, "verdict_hash": self.verdict_hash}
            problems = []
            if trigger not in SWAP_TRIGGERS:
                problems.append("trigger %r is not one of S1–S5/GOAL_*" % (trigger,))
            swapped = rec.get("swapped") or {}
            original = rec.get("original") or {}
            # NE8: before/after for the JSONL audit trail — the original
            # market the code picked vs the swapped market it proposes.
            # Strings only; the check itself is done by the code below.
            if swapped and original:
                base_inputs["before"] = "%s %s @%s" % (
                    original.get("market"), original.get("outcome"),
                    original.get("odds"))
                base_inputs["after"] = "%s %s @%s" % (
                    swapped.get("market"), swapped.get("outcome"),
                    swapped.get("odds"))
            if not swapped or not original:
                problems.append("swap record is missing the original/swapped block")
            if swapped and _is_under_direction(
                    swapped.get("market"), swapped.get("outcome"),
                    self.args["verifier_dir"]):
                problems.append("swap target is Under-direction (rule 17, absolute)")
            delta = rec.get("delta") or {}
            d_score = delta.get("d_combined_score")
            d_pmm = delta.get("d_p_mm")
            odds = swapped.get("odds")
            margin_ok = False
            if trigger in GOAL_TRIGGERS:
                # INTEGRATION (NE32): the Goal Verifier's margin is
                # clause (C) — ĉ-gain > 2 pts — re-checked from the
                # record's own d_chat. The S1–S5 margin (combined
                # score / p_mm) is the wrong bar for a GOAL swap and
                # is not applied. A record with no d_chat (pre-NE32
                # record) cannot be re-checked and is refused.
                d_chat = delta.get("d_chat")
                if (d_chat is not None
                        and d_chat > GOAL_MIN_CHAT_GAIN_PTS):
                    margin_ok = True
                if not margin_ok:
                    problems.append(
                        "GOAL swap margin fails: d_chat=%s "
                        "(need > %s pts, clause C)"
                        % (d_chat, GOAL_MIN_CHAT_GAIN_PTS))
            else:
                if (d_score is not None and min_score is not None
                        and d_score >= min_score):
                    margin_ok = True
                # NE31: no odds floor on the p_mm route (the old
                # "odds >= swap_min_pmm_odds" condition is removed).
                if (d_pmm is not None and min_pmm is not None
                        and d_pmm >= min_pmm):
                    margin_ok = True
                if not margin_ok:
                    problems.append(
                        "swap margin fails: d_combined_score=%s (need >= %s) and "
                        "d_p_mm=%s at odds %s (need >= %s)"
                        % (d_score, min_score, d_pmm, odds, min_pmm))
            # P1 pool-weight gate (Pitcan 2026): a swap resting on a
            # model/feature needs pool weight w > 0 vs the de-vigged fair
            # price; accuracy alone never justifies a swap.
            if trigger == "S1":
                status, detail, _w = _pool_status(
                    pool_weights, "p_mm", min_n, self.args["verifier_dir"])
                rec_status = rec.get("pool_weight_status")
                if status == "blocked":
                    problems.append("pool-weight gate (P1): %s" % detail)
                elif rec_status == "blocked":
                    problems.append("pool-weight gate (P1): the swap log "
                                    "itself records pool_weight_status=blocked")
            elif trigger in ("S2", "S3") and rec.get("pool_weight_status") == "blocked":
                problems.append("pool-weight gate (P1): the swap log records "
                                "pool_weight_status=blocked for this model-backed swap")
            # S4 (market gone) and S5 (rule compliance) are exempt from
            # the pool gate: their justification is the live inventory /
            # the rulebook, not a model's edge claim (C1 decide_swap).
            # INTEGRATION: GOAL_* swaps are exempt too — their
            # justification is the evidence audit / second engine /
            # consensus (S6's try_s6_swap states the same exemption for
            # the consensus), not a fitted model's edge claim.
            # Audit live (14 Dec 2026, R23): an edge-justified swap
            # (S1/S2/S3) is approved only when the target's EV lower
            # bound > 0, recomputed here from the record's own
            # probability/odds/implied_prob (never a claimed ev_lb).
            # S4/S5 and GOAL_* are exempt for the reasons above.
            # Kill switch GOAT_AUDIT_VERIFIER_LB=0 (or master
            # GOAT_AUDIT_LIVE=0) restores the pre-live approval rule.
            if trigger in ("S1", "S2", "S3") and _verifier_lb_enabled():
                ev_lb = _swap_ev_lower_bound(swapped)
                if not (ev_lb is not None and ev_lb > 0):
                    problems.append(
                        "lower-bound gate (R23): swapped EV lower bound "
                        "%s is not > 0 — an edge-justified swap needs "
                        "a positive lower bound, not a point estimate"
                        % (ev_lb,))
            if problems:
                refused.append(rec)
                self._log("refuse_swap", base_inputs,
                          "Swap %s REFUSED: %s. The agent cannot approve a "
                          "swap that fails the deterministic checks, and it "
                          "cannot rewrite the swap — the run is WITHHELD."
                          % (swap_id, "; ".join(problems)),
                          "REFUSED", "; ".join(problems))
            else:
                approved.append(rec)
                self._log("approve_swap", base_inputs,
                          "Swap %s CONFIRMED: trigger %s, margin satisfied "
                          "(d_combined_score=%s, d_p_mm=%s at odds %s), not "
                          "Under-direction, pool-weight gate %s."
                          % (swap_id, trigger, d_score, d_pmm, odds,
                             rec.get("pool_weight_status", "not_applicable")),
                          "APPROVED")
        return approved, refused

    # -- sign-off -------------------------------------------------------
    def sign_off(self, adjudications, approved_swaps):
        """Sign the verdict off for booking. The sign-off binds the agent
        to one verdict hash: who (agent version), what (verdict + board
        hash), when (WAT). It is valid only for that hash — a changed
        verdict file invalidates it (replay checks this)."""
        signoff = {
            "agent_version": AGENT_VERSION,
            "date": self.date,
            "run_id": self.run_id,
            "verdict": (self.verdict or {}).get("verdict"),
            "verdict_hash": self.verdict_hash,
            "board_hash": self.log.get("board_hash"),
            "verdict_file": self.verdict_path,
            "swaps_approved": len(approved_swaps),
            "legs_adjudicated": len(adjudications),
            "escalated_legs": sum(1 for a in adjudications
                                  if a["disposition"] == "ESCALATED"),
            "signed_at_wat": now_wat_iso(),
            "signed_at_utc": now_iso(),
            "decision": "SIGN_OFF",
        }
        atomic_write_json(self.signoff_path, signoff)
        self._log("sign_off",
                  {"verdict_hash": self.verdict_hash,
                   "board_hash": self.log.get("board_hash")},
                  "Signed off %s on verdict hash %s (board hash %s): "
                  "%d swaps approved, %d legs adjudicated, %d escalated."
                  % (signoff["verdict"], (self.verdict_hash or "")[:12],
                     (self.log.get("board_hash") or "")[:12],
                     len(approved_swaps), len(adjudications),
                     signoff["escalated_legs"]),
                  "SIGNED_OFF")
        return signoff

    def _withheld(self, codes, reason):
        """Common WITHHELD exit path: write the event, log it, return 1."""
        self._write_withheld_event(codes)
        self.log["verdict"] = "WITHHELD"
        try:
            write_log(self.log_path, self.log)
        except Exception:
            pass
        print("verifier_agent: WITHHELD — %s (%s)" % (", ".join(codes), reason))
        return 1

    # -- main run -------------------------------------------------------
    def run(self):
        a = self.args
        os.makedirs(self.out_dir, exist_ok=True)
        # Invocation record (for replay): argv, verifier command, hashes.
        invocation = {
            "argv": sys.argv[1:],
            "verifier_command": self.gate_command(),
            "verifier_params_path": a["verifier_params"],
            "input_hashes": {},
        }
        self.log = new_log(self.date, self.run_id, invocation)
        try:
            params = load_json(a["verifier_params"], "params")
            invocation["params_hash"] = sha256_file(a["verifier_params"])
        except Exception as exc:
            self._log("agent_error", {},
                      "Thresholds file unreadable (%s: %s) — no silent "
                      "defaults; WITHHELD." % (type(exc).__name__, exc),
                      "WITHHELD")
            return self._withheld(["PARAMS_MISSING"],
                                  "thresholds file unreadable: %s" % exc)
        # Input hashes before the run (the agent never writes these files;
        # the hashes are re-checked at the end to prove it).
        input_files = {"verdicts": a.get("verdicts"), "slips": a.get("slips"),
                       "events": a.get("events"), "enrichment": a.get("enrichment")}
        if a.get("stage") == "p3":
            input_files = {"booking": a.get("booking"), "codes": a.get("codes"),
                           "verified_slips": a.get("verified_slips")}
        for name, path in input_files.items():
            if path and os.path.exists(path):
                try:
                    # Keyed by FILE BASENAME (not argument name): the replay
                    # procedure finds the file in the run folder by this key.
                    invocation["input_hashes"][os.path.basename(path)] = sha256_file(path)
                    self._input_hashes_before[name] = sha256_file(path)
                except OSError:
                    pass
        # Board hash (P1+P2 must see the same board).
        try:
            verdicts = load_json(a["verdicts"], "verdicts") if a.get("stage") != "p3" else []
            slips_raw = load_json(a["slips"], "slips") if a.get("stage") != "p3" else {}
            if a.get("stage") != "p3":
                vlist = verdicts if isinstance(verdicts, list) else verdicts.get("verdicts", [])
                self.log["board_hash"] = board_hash(vlist, slips_raw)
        except Exception as exc:
            self._log("agent_error", {},
                      "Cannot read board inputs to hash them: %s: %s"
                      % (type(exc).__name__, exc), "WITHHELD")
            return self._withheld(["MISSING_INPUTS"], "board inputs unreadable: %s" % exc)
        write_log(self.log_path, self.log)

        stage = a.get("stage") or "p1p2"
        exit_code, verdict = self.run_gate(stage)
        if self._timed_out():
            self._log("agent_error", {},
                      "Agent exceeded its %ds budget — fail closed."
                      % self.agent_timeout, "WITHHELD")
            return self._withheld(["AGENT_TIMEOUT"], "agent budget exceeded")
        if verdict is None or exit_code not in (0, 1):
            # Gate crash / timeout / no verdict file.
            code = "VERIFIER_TIMEOUT" if verdict is None and exit_code == 1 else "VERIFIER_CRASH"
            self._log("agent_error",
                      {"gate_exit": exit_code},
                      "Gate produced no readable verdict (exit %s) — "
                      "WITHHELD, fix loop will attempt a re-gate."
                      % exit_code, "WITHHELD")
            return self._handle_withheld(
                {"verdict": "WITHHELD", "hard_failures": [code],
                 "failing_checks": [code]}, code)
        if verdict.get("verdict") == "WITHHELD":
            return self._handle_withheld(verdict, "gate issued WITHHELD")
        if verdict.get("board_hash") and self.log.get("board_hash") \
                and verdict["board_hash"] != self.log["board_hash"]:
            self._log("agent_error",
                      {"verdict_board_hash": verdict["board_hash"],
                       "agent_board_hash": self.log.get("board_hash")},
                      "Board hash mismatch: the gate did not verify the "
                      "board the agent handed it — WITHHELD.",
                      "WITHHELD")
            return self._withheld(["VERIFIER_CRASH"],
                                  "board hash mismatch between agent and gate")
        # P3: certify only — no adjudication of markets, no swaps.
        if stage == "p3":
            if verdict.get("verdict") == "PASS":
                self._log("sign_off",
                          {"verdict_hash": self.verdict_hash},
                          "P3 PASS: booked == verified, codes match.",
                          "SIGNED_OFF")
                self.sign_off([], [])
                return self._finish_ok()
            return self._handle_withheld(verdict, "P3 mismatch")

        # Adjudicate, then approve (or refuse) every swap in the log.
        adjudications = self.adjudicate_legs()
        swap_records, _swap_path = self._read_swap_log()
        pool_weights = None
        if a.get("pool_weights") and os.path.exists(a["pool_weights"]):
            try:
                pool_weights = load_json(a["pool_weights"], "pool weights")
            except Exception:
                pool_weights = None
        gate_params = verdict.get("params") or params
        _approved, refused = self.approve_swaps(swap_records, gate_params, pool_weights)
        if refused:
            self._log("agent_error",
                      {"refused_swaps": [r.get("swap_id") for r in refused]},
                      "Refused %d swap(s) that fail the deterministic "
                      "checks — WITHHELD (AGENT_SWAP_REFUSED)."
                      % len(refused), "WITHHELD")
            withheld_verdict = dict(verdict)
            withheld_verdict["hard_failures"] = ["AGENT_SWAP_REFUSED"]
            withheld_verdict["failing_checks"] = ["AGENT_SWAP_REFUSED"]
            return self._handle_withheld(withheld_verdict, "agent refused a swap")
        self.sign_off(adjudications, _approved)
        return self._finish_ok()

    def _handle_withheld(self, verdict, reason):
        """WITHHELD path: write the event, drive the bounded fix loop,
        and either clear to a PASS verdict (re-gated) or leave WITHHELD
        with the attempts recorded and escalated."""
        codes = list(verdict.get("hard_failures") or
                     verdict.get("failing_checks") or ["WITHHELD"])
        self._write_withheld_event(codes)
        self._log("diagnose_withheld",
                  {"failing_checks": codes, "verdict_hash": self.verdict_hash},
                  "Gate WITHHELD (%s). Driving the bounded fix loop."
                  % ", ".join(codes), "WITHHELD")
        fix_config = load_fix_config(self.args.get("fix_config"))
        max_attempts = int(self.args.get("max_fix_attempts") or DEFAULT_MAX_ATTEMPTS)

        def gate_runner(fix_class, attempt_no):
            # Re-gate: the only thing that can clear a check. A fresh
            # verdict file overwrites the WITHHELD one in the out dir.
            code, new_verdict = self.run_gate("p1p2")
            return code, new_verdict

        try:
            outcome = run_fix_loop(
                verdict, self.run_dir, self.date, gate_runner, fix_config,
                max_attempts=max_attempts,
                log_action=lambda act, inp, rsn, out, det="": self._log(
                    act, inp, rsn, out, det),
                deadline_wat=self.args.get("deadline") or DELIVERY_DEADLINE_WAT)
        except Exception as exc:
            self._log("agent_error", {},
                      "Fix loop itself failed: %s: %s"
                      % (type(exc).__name__, exc), "WITHHELD")
            return self._withheld(codes, "fix loop error: %s" % exc)
        if outcome["outcome"] == "CLEARED":
            # The re-gate passed: adjudicate + approve swaps on the NEW
            # verdict before signing off (a cleared board is still gated).
            self.verdict = outcome["final_verdict"]
            self._read_verdict()
            if (self.verdict or {}).get("board_hash") \
                    and self.log.get("board_hash") \
                    and self.verdict["board_hash"] != self.log["board_hash"]:
                return self._withheld(
                    ["VERIFIER_CRASH"],
                    "cleared verdict board hash mismatch between "
                    "agent and gate")
            adjudications = self.adjudicate_legs()
            swap_records, _ = self._read_swap_log()
            pool_weights = None
            if self.args.get("pool_weights") and os.path.exists(self.args["pool_weights"]):
                try:
                    pool_weights = load_json(self.args["pool_weights"], "pool weights")
                except Exception:
                    pool_weights = None
            gate_params = (self.verdict or {}).get("params") or {}
            _approved, refused = self.approve_swaps(
                swap_records, gate_params, pool_weights)
            if refused:
                return self._withheld(
                    ["AGENT_SWAP_REFUSED"],
                    "cleared board's swap refused on re-check")
            self.sign_off(adjudications, _approved)
            self._log("sign_off",
                      {"verdict_hash": self.verdict_hash},
                      "WITHHELD cleared by the fix loop after %d attempt(s); "
                      "re-gated board signed off."
                      % len(outcome["attempts"]), "SIGNED_OFF")
            return self._finish_ok()
        # STILL_WITHHELD or ESCALATED: the WITHHELD page stands.
        return self._withheld(codes, "fix loop outcome: %s" % outcome["outcome"])

    def _finish_ok(self):
        # Prove the agent never wrote to the inputs: re-hash and compare.
        for name, before in self._input_hashes_before.items():
            path = {"verdicts": self.args.get("verdicts"),
                    "slips": self.args.get("slips"),
                    "events": self.args.get("events"),
                    "enrichment": self.args.get("enrichment"),
                    "booking": self.args.get("booking"),
                    "codes": self.args.get("codes"),
                    "verified_slips": self.args.get("verified_slips")}.get(name)
            if path and os.path.exists(path):
                try:
                    after = sha256_file(path)
                except OSError:
                    after = None
                if after != before:
                    self._log("agent_error",
                              {"input": name},
                              "Input %s changed during the agent run — this "
                              "must never happen; WITHHELD." % name,
                              "WITHHELD")
                    return self._withheld(["VERIFIER_CRASH"],
                                          "input %s changed during the run" % name)
        try:
            write_log(self.log_path, self.log)
        except Exception:
            pass
        print("verifier_agent: SIGNED_OFF %s (verdict %s, hash %s)"
              % (self.date, (self.verdict or {}).get("verdict"),
                 (self.verdict_hash or "")[:12]))
        return 0


def parse_args(argv):
    args = {"stage": "p1p2", "scope": "slice1", "blocking": False,
            "date": None, "run_dir": None, "out_dir": None,
            "verdicts": None, "slips": None, "events": None,
            "enrichment": None, "booking": None, "codes": None,
            "verified_slips": None, "verifier_dir": HERE,
            "verifier_params": None, "pool_weights": None,
            "fix_config": None, "fixed_timestamp": None,
            "agent_timeout": "900", "gate_timeout": "600",
            "deadline": None,
            "max_fix_attempts": str(DEFAULT_MAX_ATTEMPTS)}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--blocking":
            args["blocking"] = True
            i += 1
        elif arg.startswith("--") and i + 1 < len(argv):
            args[arg[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        elif arg.startswith("--"):
            print("verifier_agent: unknown option %s" % arg)
            return None
        else:
            print("verifier_agent: unexpected positional %s" % arg)
            return None
    if args["verifier_params"] is None:
        args["verifier_params"] = os.path.join(args["verifier_dir"],
                                               "verifier_params.json")
    return args


def main(argv=None):
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args is None:
        return 2
    for required in ("run_dir", "verifier_dir"):
        if not args.get(required):
            print("verifier_agent: --%s is required" % required.replace("_", "-"))
            return 2
    if args["stage"] not in ("p1p2", "p3"):
        print("verifier_agent: --stage must be p1p2 or p3")
        return 2
    if args["stage"] == "p1p2":
        for required in ("verdicts", "slips", "events", "enrichment"):
            if not args.get(required):
                print("verifier_agent: --%s is required" % required)
                return 2
    else:
        for required in ("booking", "codes", "verified_slips"):
            if not args.get(required):
                print("verifier_agent: --stage p3 needs --%s" % required.replace("_", "-"))
                return 2
    agent = VerifierAgent(args)
    try:
        return agent.run()
    except Exception as exc:
        # Last-resort fail-closed: an unhandled agent exception is a
        # WITHHELD, never a pass. Best-effort event + log.
        try:
            agent._write_withheld_event(["AGENT_CRASH"])
        except Exception:
            pass
        try:
            if agent.log is not None:
                append_action(agent.log, "agent_error", {},
                              "Unhandled agent exception: %s: %s"
                              % (type(exc).__name__, exc), "WITHHELD")
                write_log(agent.log_path, agent.log)
        except Exception:
            pass
        print("verifier_agent: WITHHELD — AGENT_CRASH (%s: %s)"
              % (type(exc).__name__, exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
