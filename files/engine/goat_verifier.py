#!/usr/bin/env python3
"""goat_verifier.py — Goal Verifier (the C1 merged verifier, renamed
2 Dec 2026 — NE5). One invocation, one verdict file, one exit code.

The user-facing name is "Goal Verifier" (VERIFIER_NAME); the filename
stays goat_verifier.py so existing imports keep working, and
VERIFIER_VERSION stays "goat-verifier 1.1.0" (pinned by test_p8.py).
goal_verifier.py is the canonical entry module for the all-legs run.

Exit 0 = PASS / PASS_WITH_SWAPS / PASS_LABELLED (board may book)
Exit 1 = WITHHELD (do not book; WITHHELD page is sent)
Exit 2 = usage / unreadable inputs (also WITHHELD)

Stages: P1 rule validation (validate_board.py, run as a subprocess — the
live code, unmodified, so P1 is exactly the validator Peter's board
already passes through) -> P2 independent re-derivation + swap engine
(goat_verifier_rederive.py + goat_verifier_swap.py, zero shared imports
with the analysis path) -> P1 re-run over the swapped board (bounded,
REVIEW_PASSES = 2) -> verdict file + difference log. P3 post-booking
re-verification is a separate invocation (--stage p3) after the E3 calls.

NEVER REMOVE: the verifier's only repair actions are swap a market,
correct numbers on the same market, or label a leg. No refill. The
no-removal invariant (output verdict count == input verdict count, every
input eventId present in the output) is asserted before the verdict file
is written; a violation is a gate failure, not a shipped board.

Blocking switch (--blocking, default OFF per OD9/OD10): on the first live
runs the gate is REPORT-ONLY for P2 disagreement findings — mismatches
are labelled and legs ship. The verdict file always records
`blocking_mode` and `would_block` (whether P2 findings would block
booking under blocking mode); the checklist patch consumes `would_block`
when --verifier-blocking is passed. The exit-code ladder itself (§3.5)
does not change between modes: a hard failure withholds in both modes,
and an above-25% disagreement ships labelled in both modes (OD7).

P1 log-pool gate (Pitcan 2026, approved): model-evidence swaps (S1,
S2/S3 on model-derived targets) consult pool_weights.json; w known ≈ 0
downgrades the swap to a POOL_WEIGHT_BLOCKED label. P3 de-vigging (Goto
2026): the de-vig method follows params (proportional default; OO-EPC
opt-in); FL-GLM is never a fair-price source until fitted at the 30-day
gate. See goat_verifier_poolweight.py and goat_verifier_market_model.py.

Usage:
  python3 goat_verifier.py --date 2026-12-02 --run-dir DIR \\
      --verdicts verdicts.json --slips slips.json \\
      --events events.json --enrichment enrichment_v2.json \\
      [--football-data DIR] [--scope slice1|all] [--blocking] \\
      [--verifier-params verifier_params.json] [--validator PATH] \\
      [--pool-weights pool_weights.json] [--consensus consensus.json] \\
      [--out-dir DIR]
      [--fixed-timestamp ISO] [--timeout SEC]
  python3 goat_verifier.py --date 2026-12-02 --run-dir DIR --stage p3 \\
      --booking booking.json --codes codes.json \\
      --verified-slips swapped_slips.json [--verifier-params ...]

Stdlib only (plus the C1 sibling modules in this directory, which are
themselves stdlib-only). Read-only on inputs: the gate never writes to
the run folder except for its own artifacts in --out-dir (default: the
run folder itself), and never modifies the verdicts/slips files it was
given — swapped versions are written as separate files.
"""

import gzip
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Phase 5 (10 Dec 2026): this module moved into engine/; its
# sibling data files (validate_board.py, verifier_params.json,
# story_selector.py) still live one level up, in files/.
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from .goat_verifier_market_model import resolve_fair_price_source  # noqa: E402
from .goat_verifier_poolweight import load_pool_weights  # noqa: E402
from .goat_verifier_rederive import (  # noqa: E402
    check_slip_arithmetic, infer_family, is_under_direction,
    league_corner_mean, league_half_means, rederive_leg,
)
import goat_scoring  # noqa: E402  Phase 7: the post-swap combined_score
# recomputes with the single-home weights (combined_weights), never a
# local copy — the F-212 desync must not recur. Stdlib-only, no cycle.
from .goat_verifier_swap import SWAP_TOUCHED_KEYS, decide_swap, validate_log, write_swap_log_atomic  # noqa: E402
from .goat_verifier_withheld import build_withheld_page, write_withheld_event  # noqa: E402
from .goat_verifier_void import void_status  # noqa: E402

WAT = ZoneInfo("Africa/Lagos")
VERIFIER_NAME = "Goal Verifier"
VERIFIER_VERSION = "goat-verifier 1.1.0"

REQUIRED_PARAM_KEYS = (
    "version", "verifier_version", "mm_gap_max", "mm_ev_floor",
    "swap_min_score_gain", "swap_min_pmm_gain",
    "halves_gap_tol", "halves_recorded_tol", "dnb_dc_ev_tol",
    "dnb_dc_field_tol", "disagreement_share", "drift_tol",
    "cannot_derive_cap_share", "cannot_derive_cap_top10",
    "review_passes", "slice1_slips", "max_legs_per_slip",
    "max_data_void_no_bets", "kickoff_buffer_minutes",
    "pmm_fit_tol", "prob_tol", "devig_method", "fl_glm",
    "pool_weight", "timeout_seconds", "s6",
)
# NE31 (2 Dec 2026): "swap_min_pmm_odds", "lowvar_raw_prob",
# "lowvar_max_odds" and "lowvar_slips" are removed from the required
# keys with the F-191 floor and the D11 low-variance check they fed.
# (The old keys are gone from verifier_params.json too.)

DEFAULT_VALIDATOR = os.path.join(HERE, "validate_board.py")


def _now_iso(fixed=None):
    if fixed:
        return fixed
    return datetime.now(timezone.utc).isoformat()


def _now_wat(fixed=None):
    """D7 clock (NE21, 2 Dec 2026): when --fixed-timestamp was passed
    explicitly, D7 evaluates live-bindability against that frozen
    instant instead of the wall clock, so a run is reproducible at
    any time of day. When no fixed timestamp was passed this is
    exactly datetime.now(WAT) — production behaviour unchanged.
    An unparseable fixed value falls back to the wall clock (the
    timestamp string itself is still recorded verbatim in the
    verdict file, as before)."""
    if fixed:
        try:
            parsed = datetime.fromisoformat(str(fixed).replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(WAT)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=WAT)
        return parsed.astimezone(WAT)
    return datetime.now(WAT)


def _today_wat():
    return datetime.now(WAT).strftime("%Y-%m-%d")


def load_json_strict(path, what):
    # Archived run folders gzip delivered JSON in place, so a plain
    # .json path may only exist as its .json.gz sibling. Read the
    # archived sibling instead of degrading the agreement half to
    # no story pick, which silently changed swap counts on the
    # 2 December 2026 board.
    if str(path).endswith(".gz"):
        handle = gzip.open(path, "rt", encoding="utf-8")
    elif not os.path.exists(path) and os.path.exists(str(path) + ".gz"):
        handle = gzip.open(str(path) + ".gz", "rt", encoding="utf-8")
    else:
        handle = open(path, encoding="utf-8")
    with handle:
        data = json.load(handle)
    if data is None:
        raise ValueError("%s file %s parsed to null" % (what, path))
    return data


def load_params(path):
    """Load verifier_params.json strictly: a missing file, an unreadable
    file, or a missing key is a WITHHELD (no silent defaults)."""
    try:
        params = load_json_strict(path, "params")
    except FileNotFoundError:
        raise ValueError("PARAMS_MISSING: thresholds file %s is missing — no silent defaults" % path)
    except (ValueError, OSError) as exc:
        raise ValueError("PARAMS_MISSING: thresholds file %s is unreadable: %s" % (path, exc))
    if not isinstance(params, dict):
        raise ValueError("PARAMS_MISSING: thresholds file %s is not an object" % path)
    missing = [k for k in REQUIRED_PARAM_KEYS if k not in params]
    if missing:
        raise ValueError("PARAMS_MISSING: thresholds file %s is missing keys: %s (no silent defaults)"
                         % (path, missing))
    # D2 review (6 Dec 2026): devig_method is a value, not just a key —
    # a typo here used to crash every leg's D5/D6 fit mid-run (the
    # re-derive path raises on an unknown method). Fail loudly at load
    # time instead, consistent with the no-silent-defaults rule.
    method = params.get("devig_method")
    if method is not None and method not in ("power", "proportional", "oo_epc"):
        raise ValueError(
            "PARAMS_MISSING: thresholds file %s has unknown devig_method %r "
            "(must be power, proportional or oo_epc)" % (path, method))
    return params


def verdict_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("verdicts"), list):
        return data["verdicts"]
    raise ValueError("verdicts file is not a list and has no 'verdicts' list")


def slip_legs_by_name(data):
    out = {}
    if isinstance(data, dict) and isinstance(data.get("slips"), list):
        for entry in data["slips"]:
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                out[entry.get("name") or "?"] = entry["legs"]
    elif isinstance(data, dict):
        for name, entry in data.items():
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                out[name] = entry["legs"]
    elif isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                out[entry.get("name") or "?"] = entry["legs"]
    return out


def event_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("events"), list):
        return data["events"]
    raise ValueError("events file is not a list and has no 'events' list")


def board_hash(verdicts, slips_raw):
    canon = json.dumps({"verdicts": verdicts, "slips": slips_raw},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def is_srl_verdict(x):
    league = (x.get("league") or "").lower()
    home = (x.get("home") or "").lower()
    away = (x.get("away") or "").lower()
    return "srl" in league or home.endswith("srl") or away.endswith("srl")


def leg_event_id(leg):
    return leg if isinstance(leg, str) else (leg or {}).get("eventId")


def run_p1(validator_path, verdicts_path, slips_path, events_path, timeout=120):
    """Run validate_board.py as a subprocess (P1, the live code). Returns
    (exit_code, findings) where findings is a list of dicts
    {rule, severity, text}. A validator that cannot run or produces no
    RESULT line is reported as a crash finding, never a pass."""
    cmd = [sys.executable, validator_path, verdicts_path]
    if slips_path:
        cmd += ["--slips", slips_path]
    if events_path:
        cmd += ["--events", events_path]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return 2, [{"rule": "P1", "severity": "FAIL",
                    "text": "validate_board.py did not run (%s: %s)" % (type(exc).__name__, exc)}]
    lines = proc.stdout.splitlines()
    complete = any(ln.startswith("RESULT:") for ln in lines)
    findings = []
    for ln in lines:
        m = re.match(r"\s*(FAIL|WARN) (R\d+)\s*(.*)", ln)
        if m:
            findings.append({"rule": m.group(2), "severity": m.group(1),
                             "text": ln.strip()})
    if not complete:
        findings.append({"rule": "P1", "severity": "FAIL",
                         "text": "validate_board.py did not complete (no RESULT line); "
                                 "stderr: %s" % proc.stderr[:200]})
        return 2, findings
    return proc.returncode, findings


def _write_exclusive(path, write):
    """Write one file through an exclusive temp plus replace.

    Inputs: target path and a write callable taking the open text
    handle. Outputs: none, the target holds exactly what write
    produced. Failure behaviour: a planted hardlink or symlink at
    the old fixed temp name or at the target is never written
    through, the old target survives any failure, the temp this
    run created is removed, and the error re-raises. Existing
    regular target permission bits are kept, a new file gets
    0o644.
    """
    folder = os.path.dirname(path) or "."
    try:
        st = os.lstat(path)
        regular = stat.S_ISREG(st.st_mode)
        mode = st.st_mode & 0o777 if regular else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".goat-verifier-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            write(handle)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_json(path, obj):
    """Write obj as verdict JSON, indent 1, sort_keys True.

    Bytes match the old fixed temp writer exactly, including no
    trailing newline. See _write_exclusive for failure behaviour.
    """
    _write_exclusive(
        path,
        lambda handle: json.dump(obj, handle, indent=1,
                                 sort_keys=True))


def atomic_write_text(path, text):
    """Write text exactly as given. See _write_exclusive."""
    _write_exclusive(path, lambda handle: handle.write(text))


def parse_args(argv):
    args = {"stage": "p1p2", "scope": "slice1", "blocking": False,
            "validator": DEFAULT_VALIDATOR, "football_data": None,
            "pool_weights": None, "booking": None, "codes": None,
            "verified_slips": None, "out_dir": None,
            "fixed_timestamp": None, "timeout": None,
            "verifier_params": os.path.join(HERE, "verifier_params.json"),
            "consensus": None,
            "date": None, "run_dir": None, "verdicts": None,
            "slips": None, "events": None, "enrichment": None}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--blocking",):
            args["blocking"] = True
            i += 1
        elif arg in ("--report-only",):
            args["blocking"] = False
            i += 1
        elif arg.startswith("--") and i + 1 < len(argv):
            args[arg[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        elif arg.startswith("--"):
            print("goal_verifier: unknown option %s" % arg)
            return None
        else:
            print("goal_verifier: unexpected positional %s" % arg)
            return None
    if args["stage"] not in ("p1p2", "p3"):
        print("goal_verifier: --stage must be p1p2 or p3")
        return None
    return args


def _s6_verdict_block(params, args, consensus, s6_status, results, swap_records):
    """The verdict file's "s6" block. Built from _s6_params (validated),
    so the block always reports the EFFECTIVE config — never the raw
    params values, which may be invalid, non-dict, or missing. Counts
    S6 evaluation errors (RT-3): a systematic S6 failure must be
    diagnosable from the verdict file, not indistinguishable from
    "evaluated and found nothing"."""
    from .goat_verifier_p8 import S6_VERSION, _s6_params  # local import: same package
    cfg = _s6_params(params)
    errors = [r.get("s6_error") for r in (results or [])
              if r.get("s6_error")]
    return {
        "status": s6_status,
        "s6_version": S6_VERSION,
        "mode": cfg["mode"],
        "threshold": cfg["threshold"],
        # NE31: "min_odds" is gone with the F-191 floor.
        "min_books": cfg["min_books"],
        "params_problems": cfg["problems"],
        "consensus_file": args.get("consensus"),
        "consensus_date": (consensus or {}).get("date"),
        "fixtures_with_consensus": len((consensus or {}).get("fixtures") or {}),
        "fixtures_skipped": (consensus or {}).get("skipped") or [],
        "fixtures_skipped_count": (consensus or {}).get("skipped_count"),
        "legs_evaluated": sum(
            1 for r in results
            if (r.get("s6_evaluation") or {}).get("status")
            in ("no_fixture", "no_outlier", "found")),
        # NE31: the F-191 floor-blocked counts are gone with the floor
        # (evaluate_s6 no longer reports candidates_blocked_by_floor).
        # INTEGRATION: Goal Verifier S6 swaps carry trigger GOAL_S6 —
        # they are S6 swaps (same screen, same target bar) and count here.
        "swaps": sum(1 for r in swap_records
                     if r.get("kind") == "swap"
                     and r.get("trigger") in ("S6", "GOAL_S6")),
        "shadow_evaluations": sum(1 for r in swap_records
                                  if r.get("kind") == "label" and r.get("trigger") == "S6"),
        "s6_errors": len(errors),
        "s6_first_error": errors[0] if errors else None,
    }


def _withheld_result(args, params, date, run_id, codes, reason, timestamp,
                     extra=None):
    """Build a WITHHELD verdict dict (shared by every hard-failure path)."""
    from .goat_verifier_p8 import S6_VERSION, _s6_params  # local import: same package
    s6_cfg = _s6_params(params)
    result = {
        "verdict": "WITHHELD",
        "exit_code": 1,
        "date": date,
        "run_id": run_id,
        "verifier_name": VERIFIER_NAME,
        "verifier_version": VERIFIER_VERSION,
        "params_version": params.get("version", "?"),
        "params": params,
        "hard_failures": list(codes),
        "failing_checks": list(codes),
        "reason": reason,
        "blocking_mode": bool(args.get("blocking")),
        "timestamp": timestamp,
        # S6 did not run on a WITHHELD board, but the block is present
        # with the effective config so consumers can rely on its shape.
        # NE31: "min_odds" and the floor-blocked counts are gone with
        # the F-191 floor.
        "s6": {
            "status": "withheld",
            "s6_version": S6_VERSION,
            "mode": s6_cfg["mode"],
            "threshold": s6_cfg["threshold"],
            "min_books": s6_cfg["min_books"],
            "params_problems": s6_cfg["problems"],
            "consensus_file": args.get("consensus"),
            "legs_evaluated": 0,
            "swaps": 0,
            "shadow_evaluations": 0,
            "s6_errors": 0,
            "s6_first_error": None,
        },
    }
    if extra:
        result.update(extra)
    return result


def _emit_withheld(args, result, out_dir, date, run_id, timestamp):
    """Write the verdict file, the withheld event, and the WITHHELD page
    (built from the verdict file only). Returns (verdict_path, page_path
    or None, page_problems)."""
    verdict_path = os.path.join(out_dir, "verifier_result_%s.json" % date)
    atomic_write_json(verdict_path, result)
    event_path = write_withheld_event(
        out_dir, date, run_id, result.get("hard_failures") or [],
        verdict_path)
    page, problems = build_withheld_page(result)
    page_path = None
    if page is None:
        # The page failed its own code-free self-check: never send it.
        # Escalate as a WITHHELD_PAGE_UNSAFE event.
        write_withheld_event(out_dir, date, run_id,
                             ["WITHHELD_PAGE_UNSAFE"], verdict_path,
                             event_type="WITHHELD_PAGE_UNSAFE")
        print("goal_verifier: WITHHELD page FAILED its code-free self-check "
              "(%s) — page not written, escalated as WITHHELD_PAGE_UNSAFE"
              % "; ".join(problems))
    else:
        page_path = os.path.join(out_dir, "verifier_withheld_%s.html" % date)
        atomic_write_text(page_path, page)
    print("goal_verifier: withheld event written to %s" % event_path)
    return verdict_path, page_path, problems


# ---------------------------------------------------------------------------
# Stage P1+P2
# ---------------------------------------------------------------------------

def _unbindable_legs(bad_swapped, p1c_findings):
    """Reverted legs whose ORIGINAL also fails P1 on a bindability rule
    (R24/R26 — the leg cannot be booked at all). PER-LEG attachment:
    a leg is unbindable only when a finding with rule R24 or R26 NAMES
    THAT LEG's eventId.

    Smoke-run fix (1 Dec 2026): the previous form matched the eventId
    against ANY finding text and R24/R26 against ANY finding text, so
    on the 1 Dec board (104 R26 lines board-wide) it declared 4 of 5
    legs unbindable whose originals do not fail R24/R26 at all — two
    fail R25 only (DNB/DC arithmetic, not bindability), two pass P1
    entirely — and withheld the run on a false positive.
    SWAP_LOOP_NONTERMINATION withholds the delivery, so this check
    must be precise.
    """
    return [eid for eid in bad_swapped
            if any(f.get("rule") in ("R24", "R26")
                   and eid in f.get("text", "")
                   for f in p1c_findings)]


def run_p1p2(args, params, timestamp):
    date = args["date"] or _today_wat()
    run_id = "%sT%s" % (date, "04:15")
    out_dir = args["out_dir"] or args["run_dir"] or "."
    os.makedirs(out_dir, exist_ok=True)
    started = time.time()
    timeout = int(args["timeout"] or params.get("timeout_seconds") or 600)

    def timed_out():
        return (time.time() - started) > timeout

    # --- load inputs (unreadable / wrong shape / empty -> exit 2) ---
    try:
        verdicts = verdict_list(load_json_strict(args["verdicts"], "verdicts"))
        slips_raw = load_json_strict(args["slips"], "slips")
        events = event_list(load_json_strict(args["events"], "events"))
        enrichment = load_json_strict(args["enrichment"], "enrichment")
    except Exception as exc:
        result = _withheld_result(
            args, params, date, run_id, ["MISSING_INPUTS"],
            "inputs unreadable: %s: %s" % (type(exc).__name__, exc), timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — MISSING_INPUTS")
        return 2
    if not isinstance(enrichment, dict):
        result = _withheld_result(
            args, params, date, run_id, ["MISSING_INPUTS"],
            "enrichment file is not an eventId-keyed object", timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — MISSING_INPUTS")
        return 2
    if not verdicts:
        result = _withheld_result(
            args, params, date, run_id, ["EMPTY_BOARD"],
            "verdicts file contains zero verdicts — an empty board is not a pass",
            timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — EMPTY_BOARD")
        return 2

    slips_by_name = slip_legs_by_name(slips_raw)
    verdicts_by_id = {}
    for item in verdicts:
        if isinstance(item, dict) and item.get("eventId"):
            verdicts_by_id[item["eventId"]] = item
    events_by_id = {e.get("eventId"): e for e in events
                    if isinstance(e, dict) and e.get("eventId")}
    digest = board_hash(verdicts, slips_raw)

    # --- hard-failure pre-checks (design §3.6(1)(2)) ---
    srl = [x.get("eventId") for x in verdicts if isinstance(x, dict) and is_srl_verdict(x)]
    if srl:
        result = _withheld_result(
            args, params, date, run_id, ["SRL_IN_UNIVERSE"],
            "SRL fixture(s) in the analysis universe: %s" % srl[:5], timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — SRL_IN_UNIVERSE")
        return 1
    seen_ids = set()
    dupes = set()
    for item in verdicts:
        if not isinstance(item, dict):
            continue
        eid = item.get("eventId")
        if not eid:
            result = _withheld_result(
                args, params, date, run_id, ["IDENTITY_FAILURE"],
                "a verdict has no eventId", timestamp)
            _emit_withheld(args, result, out_dir, date, run_id, timestamp)
            print("RESULT: WITHHELD — IDENTITY_FAILURE")
            return 1
        if eid in seen_ids:
            dupes.add(eid)
        seen_ids.add(eid)
    if dupes:
        result = _withheld_result(
            args, params, date, run_id, ["IDENTITY_FAILURE"],
            "duplicate eventId(s) in the verdicts: %s" % sorted(dupes)[:5], timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — IDENTITY_FAILURE")
        return 1

    # --- scope: slice 1 (Top 10 / Top 40) or whole board ---
    if args["scope"] == "slice1":
        wanted = [name for name in params["slice1_slips"] if name in slips_by_name]
        if not wanted:
            wanted = sorted(slips_by_name)[:2]
        scope = "slice1"
    else:
        wanted = sorted(slips_by_name)
        scope = "all"
    # Unique legs in scope (a leg in Top 10 and Top 40 is verified once).
    scope_legs = {}  # eventId -> (slip_name, leg, rank)
    rank_counter = {}
    for name in wanted:
        for pos, leg in enumerate(slips_by_name[name]):
            eid = leg_event_id(leg)
            if not eid:
                continue
            rank_counter[name] = rank_counter.get(name, 0) + 1
            if eid not in scope_legs:
                scope_legs[eid] = (name, leg, rank_counter[name])
    legs_total = len(scope_legs)

    # Duplicate scan within one slip (D9b — hard failure §3.6(2)).
    for name in wanted:
        seen_in_slip = set()
        for leg in slips_by_name[name]:
            eid = leg_event_id(leg)
            if eid in seen_in_slip:
                result = _withheld_result(
                    args, params, date, run_id, ["IDENTITY_FAILURE"],
                    "duplicate eventId %s inside slip %r (one pick per fixture)"
                    % (eid, name), timestamp)
                _emit_withheld(args, result, out_dir, date, run_id, timestamp)
                print("RESULT: WITHHELD — IDENTITY_FAILURE")
                return 1
            seen_in_slip.add(eid)

    # --- P1: rule validation (validate_board.py, as a library call) ---
    p1_exit, p1_findings = run_p1(
        args["validator"], args["verdicts"], args["slips"], args["events"])
    print("goal_verifier: P1 (validate_board.py) exit %s, %d findings"
          % (p1_exit, len(p1_findings)))
    if timed_out():
        result = _withheld_result(
            args, params, date, run_id, ["VERIFIER_TIMEOUT"],
            "verifier exceeded its %ds budget before P2" % timeout, timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_TIMEOUT")
        return 1

    # --- P2: independent re-derivation + swap engine ---
    pool_weights = load_pool_weights(args["pool_weights"]) if args.get("pool_weights") else None
    if args.get("pool_weights") and pool_weights is None:
        print("goal_verifier: pool_weights file %s absent/unreadable — "
              "pool-weight status will be unknown (P1)" % args["pool_weights"])
    fair_source = resolve_fair_price_source(params)
    # --- S6 (P8 Kaunitz): consensus input, optional by design. A
    # missing/unreadable consensus file disables S6 (status recorded in
    # the verdict) — never a block, never a crash: the consensus is an
    # enhancement input, not a gate input.
    consensus = None
    s6_status = "consensus_not_provided"
    if args.get("consensus"):
        from .goat_verifier_p8 import _s6_params, load_consensus  # local import: same package
        consensus, s6_status = load_consensus(
            args["consensus"], expected_date=date,
            min_books_floor=_s6_params(params)["min_books"])
        if consensus is None:
            print("goal_verifier: consensus file %s unusable — S6 disabled (%s)"
                  % (args["consensus"], s6_status))
        else:
            print("goal_verifier: consensus loaded (%d fixtures, %d skipped) — S6 active"
                  % (len(consensus.get("fixtures") or {}),
                     len(consensus.get("skipped") or [])))
    ctx = {
        "league_means": league_half_means(enrichment),
        "corner_mean": league_corner_mean(enrichment),
        "events_by_id": events_by_id,
        "consensus": consensus,
    }
    # NE21: D7's clock is the frozen --fixed-timestamp when one was
    # passed explicitly, else the wall clock (unchanged).
    now_wat = _now_wat(args.get("fixed_timestamp"))
    results = []
    swap_records = []
    seq = 0
    cannot_derive_legs = []
    top10_names = {"Top 10 singles", "top_10"}
    try:
        for event_id, (slip_name, leg, rank) in sorted(scope_legs.items()):
            verdict = verdicts_by_id.get(event_id)
            if verdict is None or verdict.get("verdict") != "SELECTION":
                results.append({"eventId": event_id, "slip": slip_name,
                                "verdict": "UNVERIFIABLE",
                                "reason": "leg is not a selection in the verdicts"})
                continue
            try:
                outcome = rederive_leg(
                    verdict, leg, events_by_id.get(event_id),
                    enrichment.get(event_id), ctx, params,
                    now_wat=now_wat, slip_name=slip_name, slip_rank=rank)
            except Exception as exc:
                # One bad leg must never fail the whole board (ORACLE 1 Dec
                # lesson): it is UNVERIFIABLE, flagged, and counted toward
                # the CANNOT_DERIVE cap.
                outcome = {"eventId": event_id, "slip": slip_name,
                           "fixture": "%s v %s" % (verdict.get("home"), verdict.get("away")),
                           "market": verdict.get("market"),
                           "outcome": verdict.get("outcome"),
                           "verdict": "UNVERIFIABLE",
                           "reason": "re-derivation error: %s: %s — flagged, not crashed"
                                     % (type(exc).__name__, exc),
                           "checks": {}}
            outcome["slip"] = slip_name
            results.append(outcome)
            if outcome["verdict"] == "UNVERIFIABLE":
                cannot_derive_legs.append(event_id)
                continue
            if outcome["verdict"] != "MISMATCH":
                continue
            seq += 1
            try:
                action, record = decide_swap(
                    verdict, leg, events_by_id.get(event_id),
                    enrichment.get(event_id), ctx, params, outcome,
                    date, run_id, seq, VERIFIER_VERSION, timestamp,
                    pool_weights=pool_weights)
            except Exception as exc:
                # The swap engine raising on a leg is a verifier failure
                # on that leg, not a board failure: label and continue.
                print("goal_verifier: swap engine error on %s (%s: %s) — labelling"
                      % (event_id, type(exc).__name__, exc))
                action, record = "label", None
                outcome["verdict"] = "MISMATCH"
                outcome["swap_error"] = "%s: %s" % (type(exc).__name__, exc)
            if record is not None:
                swap_records.append(record)
                outcome["swap_action"] = action
                outcome["swap_id"] = record.get("swap_id")
                outcome["verifier_label"] = record.get("label") if action == "label" else None
    except Exception as exc:
        # An exception escaping the per-leg guards is a verifier crash:
        # WITHHELD, never a pass (fail closed, §8.4).
        result = _withheld_result(
            args, params, date, run_id, ["VERIFIER_CRASH"],
            "verifier crashed outside the per-leg guards: %s: %s"
            % (type(exc).__name__, exc), timestamp,
            extra={"board_hash": digest, "scope": scope})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_CRASH")
        return 1

    # D12 slip arithmetic (slip-level).
    d12_findings = []
    for name in wanted:
        d12_findings.extend(check_slip_arithmetic(
            name, slips_by_name[name], verdicts_by_id))

    # --- coverage, CANNOT_DERIVE cap, disagreement share ---
    legs_reviewed = len(results)
    unreviewed = [eid for eid in scope_legs if eid not in {r.get("eventId") for r in results}]
    agree = [r for r in results if r["verdict"] == "AGREE"]
    mismatch = [r for r in results if r["verdict"] == "MISMATCH"]
    unverifiable = [r for r in results if r["verdict"] == "UNVERIFIABLE"]
    disagree_share = (len(mismatch) / legs_total) if legs_total else None
    cannot_share = (len(cannot_derive_legs) / legs_total) if legs_total else 0.0
    top10_cannot = [eid for eid in cannot_derive_legs
                    if scope_legs.get(eid, (None,))[0] in top10_names]

    hard = []
    if unreviewed or legs_reviewed != legs_total:
        hard.append("VERIFIER_COVERAGE")
    if cannot_share > params["cannot_derive_cap_share"] or top10_cannot:
        hard.append("CANNOT_DERIVE_CAP")
    if timed_out():
        hard.append("VERIFIER_TIMEOUT")
    if hard:
        reason = ("coverage %d/%d reviewed; CANNOT_DERIVE %.1f%% of slip legs "
                  "(cap %.0f%%), Top-10 CANNOT_DERIVE: %s"
                  % (legs_reviewed, legs_total, cannot_share * 100,
                     params["cannot_derive_cap_share"] * 100, top10_cannot[:5]))
        result = _withheld_result(
            args, params, date, run_id, hard, reason, timestamp,
            extra={"board_hash": digest, "scope": scope,
                   "coverage": {"legs_total": legs_total,
                                "legs_reviewed": legs_reviewed,
                                "unreviewed": unreviewed},
                   "cannot_derive_legs": cannot_derive_legs,
                   # A WITHHELD verdict must still show the P1 rule
                   # failures (e.g. R24 for a deleted specifier) — the
                   # fix loop needs them, and the checklist reads them.
                   "p1_findings": p1_findings})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — %s" % ", ".join(hard))
        return 1

    # --- build the swapped board (in memory) and re-run P1 (bounded) ---
    swapped_verdicts, swapped_slips = _apply_repairs(
        verdicts, slips_raw, results, swap_records)
    swapped_verdicts_path = os.path.join(out_dir, "swapped_verdicts_%s.json" % date)
    swapped_slips_path = os.path.join(out_dir, "swapped_slips_%s.json" % date)
    atomic_write_json(swapped_verdicts_path, swapped_verdicts)
    atomic_write_json(swapped_slips_path, swapped_slips)
    p1b_exit, p1b_findings = run_p1(
        args["validator"], swapped_verdicts_path, swapped_slips_path, args["events"])
    print("goal_verifier: P1 re-run over the swapped board: exit %s, %d findings"
          % (p1b_exit, len(p1b_findings)))
    reverted = []
    if p1b_exit != 0:
        # A swapped leg that fails P1 is reverted to the original, which
        # ships labelled VERIFIER_FLAG (§3.4). If the reverted original
        # ALSO fails P1 on a bindability rule (R24/R26 — the leg cannot
        # be booked at all), that is swap-loop non-termination (§3.6(8)).
        swapped_ids = {r.get("event_id") for r in swap_records if r.get("kind") == "swap"}
        # F-339: only bindability/coherence findings on the swapped
        # target revert a swap. R29 story findings mention every
        # leg on a story-less board and reverting re-shipped the
        # original Under leg (M1). Story gate handles R29 downstream.
        # F-351 C-plus: only FAIL findings revert a swap. WARN
        # findings are labelled penalty-ranked legs (R27/R29);
        # reverting on them re-shipped the original Under leg.
        failing_text = " ".join(
            f.get("text", "") for f in p1b_findings
            if f.get("severity") == "FAIL"
            and f.get("rule") in ("R17", "R24", "R26", "R27"))
        bad_swapped = [eid for eid in swapped_ids if eid in failing_text]
        if bad_swapped:
            swapped_verdicts, swapped_slips = _revert_swaps(
                verdicts, slips_raw, swapped_verdicts, swapped_slips,
                swap_records, bad_swapped)
            reverted = bad_swapped
            atomic_write_json(swapped_verdicts_path, swapped_verdicts)
            atomic_write_json(swapped_slips_path, swapped_slips)
            p1c_exit, p1c_findings = run_p1(
                args["validator"], swapped_verdicts_path, swapped_slips_path,
                args["events"])
            still_failing = " ".join(f.get("text", "") for f in p1c_findings)
            unbindable = _unbindable_legs(bad_swapped, p1c_findings)
            if unbindable and p1c_exit != 0:
                result = _withheld_result(
                    args, params, date, run_id, ["SWAP_LOOP_NONTERMINATION"],
                    "bounded loop ended with P1 still failing swapped leg(s) %s "
                    "whose revert-to-original also fails P1 on bindability rules"
                    % unbindable[:5], timestamp,
                    extra={"board_hash": digest, "scope": scope})
                _emit_withheld(args, result, out_dir, date, run_id, timestamp)
                print("RESULT: WITHHELD — SWAP_LOOP_NONTERMINATION")
                return 1
            p1b_exit, p1b_findings = p1c_exit, p1c_findings

    # --- no-removal invariant (asserted before anything ships) ---
    out_ids = {x.get("eventId") for x in swapped_verdicts
               if isinstance(x, dict) and x.get("eventId")}
    in_ids = {x.get("eventId") for x in verdicts
              if isinstance(x, dict) and x.get("eventId")}
    if len(swapped_verdicts) != len(verdicts) or out_ids != in_ids:
        result = _withheld_result(
            args, params, date, run_id, ["VERIFIER_CRASH"],
            "no-removal invariant violated: input %d verdicts / %d eventIds, "
            "output %d verdicts / %d eventIds"
            % (len(verdicts), len(in_ids), len(swapped_verdicts), len(out_ids)),
            timestamp, extra={"board_hash": digest, "scope": scope})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_CRASH (no-removal invariant)")
        return 1

    # --- difference log (an unlogged swap blocks the run) ---
    swaps_path = os.path.join(out_dir, "verifier_swaps_%s.json" % date)
    try:
        write_swap_log_atomic(swaps_path, swap_records)
    except Exception as exc:
        result = _withheld_result(
            args, params, date, run_id, ["VERIFIER_LOG_INVALID"],
            "swap log unwritable or schema-invalid: %s" % exc, timestamp,
            extra={"board_hash": digest, "scope": scope})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_LOG_INVALID")
        return 1
    log_problems = validate_log(swap_records)
    if log_problems:
        result = _withheld_result(
            args, params, date, run_id, ["VERIFIER_LOG_INVALID"],
            "swap log fails its own schema check: %s" % "; ".join(log_problems[:5]),
            timestamp, extra={"board_hash": digest, "scope": scope})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_LOG_INVALID")
        return 1

    # --- verdict ---
    n_swaps = sum(1 for r in swap_records if r.get("kind") == "swap")
    n_corrections = sum(1 for r in swap_records if r.get("kind") == "correction")
    n_labels = sum(1 for r in swap_records if r.get("kind") == "label")
    engine_mismatch = bool(disagree_share is not None
                           and disagree_share > params["disagreement_share"])
    if engine_mismatch:
        verdict = "PASS_LABELLED"
        label = "ENGINE_MISMATCH"
    elif n_swaps or n_corrections:
        verdict = "PASS_WITH_SWAPS"
        label = None
    elif n_labels:
        verdict = "PASS_LABELLED"
        label = "METHOD_DISAGREEMENT"
    else:
        verdict = "PASS"
        label = None
    would_block = bool(engine_mismatch and args["blocking"])
    result = {
        "verdict": verdict,
        "exit_code": 0,
        "date": date,
        "run_id": run_id,
        "verifier_name": VERIFIER_NAME,
        "verifier_version": VERIFIER_VERSION,
        "params_version": params.get("version", "?"),
        "params": params,
        "board_hash": digest,
        "scope": scope,
        "scope_slips": wanted,
        "fair_price_source": fair_source,
        "pool_weight": {
            "status": ("unknown" if pool_weights is None else "loaded"),
            "weights_file": args.get("pool_weights"),
            "families": (list((pool_weights or {}).get("families") or {}) if pool_weights else []),
        },
        "s6": _s6_verdict_block(params, args, consensus, s6_status,
                                results, swap_records),
        "coverage": {"legs_total": legs_total, "legs_reviewed": legs_reviewed,
                     "unreviewed": unreviewed},
        "summary": {"agree": len(agree), "mismatch": len(mismatch),
                    "unverifiable": len(unverifiable),
                    "swaps": n_swaps, "corrections": n_corrections,
                    "labels": n_labels,
                    "disagreement_share": disagree_share,
                    "cannot_derive_share": cannot_share},
        "engine_mismatch": engine_mismatch,
        "label": label,
        "p1_findings": p1_findings,
        "p1_swapped_findings": p1b_findings,
        "d12_findings": d12_findings,
        "reverted_swaps": reverted,
        "legs": results,
        "swap_log": swaps_path,
        "swapped_verdicts": swapped_verdicts_path,
        "swapped_slips": swapped_slips_path,
        "hard_failures": [],
        "blocking_mode": bool(args["blocking"]),
        "would_block": would_block,
        "timestamp": timestamp,
    }
    verdict_path = os.path.join(out_dir, "verifier_result_%s.json" % date)
    try:
        atomic_write_json(verdict_path, result)
    except Exception as exc:
        withheld = _withheld_result(
            args, params, date, run_id, ["VERIFIER_NO_VERDICT"],
            "verdict file could not be written: %s" % exc, timestamp)
        _emit_withheld(args, withheld, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_NO_VERDICT")
        return 1
    # Gate's own self-check: the verdict file must exist and parse.
    try:
        check = load_json_strict(verdict_path, "verdict")
        assert check.get("verdict") == verdict
    except Exception as exc:
        withheld = _withheld_result(
            args, params, date, run_id, ["VERIFIER_NO_VERDICT"],
            "verdict file missing or unreadable after the gate claimed success: %s" % exc,
            timestamp)
        _emit_withheld(args, withheld, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_NO_VERDICT")
        return 1
    print("goal_verifier: %s — %d agree, %d mismatch, %d unverifiable, "
          "%d swaps, %d corrections, %d labels (disagreement %.1f%%)"
          % (verdict, len(agree), len(mismatch), len(unverifiable),
             n_swaps, n_corrections, n_labels,
             (disagree_share or 0.0) * 100))
    print("RESULT: %s" % verdict)
    return 0


def _rebuild_swap_rationale(verdict, record, swapped, target_audit):
    """NE28 (F1): rebuild the rationale so it describes the SHIPPED
    market. The old code left the engine's rationale untouched, so the
    board showed the swap target's market with the ORIGINAL market's
    reasoning (and its lambdas). The new rationale names the shipped
    market, its re-derived probability, the trigger, and the target
    audit verdict with its recompute basis; the original rationale is
    kept below a marker so the swap stays reversible and auditable.
    """
    original_rationale = verdict.get("rationale") or ""
    prob = swapped.get("probability")
    prob_txt = ("%.1f%%" % (prob * 100)) if prob is not None else "n/a"
    audit = target_audit if isinstance(target_audit, dict) else {}
    audit_verdict = audit.get("verdict") or "not audited"
    audit_evidence = audit.get("evidence") or ""
    header = (
        "GOAL VERIFIER SWAP (trigger %s): shipped market %s %s @%s. "
        "Re-derived probability %s; target audit %s. %s %s"
        % (record.get("trigger"), swapped.get("market"),
           swapped.get("outcome"), swapped.get("odds"), prob_txt,
           audit_verdict, record.get("reason") or "",
           audit_evidence))
    verdict["rationale"] = (
        header + " [Original pick rationale: " + original_rationale + "]")


def _final_block(record, verdict, disposition):
    """Final shipped or reverted leg for the swap record.

    The booking identity carries the market identifier through
    only from a record block that names this exact leg, market,
    specifier and outcome together, with an identity naming the
    same leg. The verdict top level identifier alone never fills
    the booking identity: on 24 Dec 2026 five reverted finals
    carried a stale board identifier beside an empty booking
    identity, and copying the stale value across would have
    booked the wrong market while passing the schema check. When
    no exact block carries the identifier, the identity stays
    empty and the swap log schema check withholds by name.
    """
    import copy
    book_as = copy.deepcopy(verdict.get("bookAs"))
    if isinstance(book_as, dict) and not str(
            book_as.get("market_id") or ""):
        for name in ("original", "swapped", "corrected"):
            block = record.get(name)
            if not isinstance(block, dict):
                continue
            if (str(block.get("market") or "")
                    != str(verdict.get("market") or "")
                    or str(block.get("specifier") or "")
                    != str(verdict.get("specifier") or "")
                    or str(block.get("outcome") or "")
                    != str(verdict.get("outcome") or "")):
                continue
            identity = block.get("book_as") or block.get("bookAs") or {}
            market_id = str(identity.get("market_id") or "")
            if not market_id:
                continue
            if (str(identity.get("market_name") or "")
                    != str(verdict.get("market") or "")
                    or str(identity.get("specifier") or "")
                    != str(verdict.get("specifier") or "")
                    or str(identity.get("selection_desc")
                           or identity.get("outcome") or "")
                    != str(verdict.get("outcome") or "")):
                continue
            book_as["market_id"] = market_id
            if isinstance(verdict.get("bookAs"), dict):
                verdict["bookAs"]["market_id"] = market_id
            if not str(verdict.get("market_id") or ""):
                verdict["market_id"] = market_id
            break
    return {
        "disposition": disposition,
        "market": verdict.get("market"),
        "market_id": verdict.get("market_id"),
        "specifier": verdict.get("specifier"),
        "outcome": verdict.get("outcome"),
        "odds": verdict.get("odds"),
        "family": verdict.get("market_family"),
        "bookAs": book_as,
        "decision_reason": verdict.get("decision_reason"),
        "reason": record.get("reason"),
    }


def _apply_repairs(verdicts, slips_raw, results, swap_records):
    """Build the swapped board in memory: swaps replace the market on the
    verdict (and the leg, where the leg carries market fields); corrections
    update numbers on the same market; labels annotate the verdict with
    verifier_label / verifier_swap_id. NOTHING is removed: the output has
    exactly the input's verdicts and eventIds."""
    import copy
    verdicts_out = copy.deepcopy(verdicts)
    slips_out = copy.deepcopy(slips_raw)
    by_id = {x.get("eventId"): x for x in verdicts_out
             if isinstance(x, dict) and x.get("eventId")}
    # NE28 (F1): the target audit evidence (recompute basis) for the
    # rationale rebuild, keyed by eventId from the per-leg results.
    target_audit_by_id = {}
    for item in (results or []):
        if isinstance(item, dict) and item.get("eventId"):
            gv = item.get("goal_verifier") or {}
            if isinstance(gv, dict) and gv.get("swap_target_audit"):
                target_audit_by_id[item["eventId"]] = gv["swap_target_audit"]
    # F-351: swap ids are scoped to THIS pass. Stale ids from an
    # earlier pass (12 Dec: 26 verdicts carried cumulative
    # GV-...-001..030 while this pass made 4 swaps) are cleared
    # first; current records stamp verifier_pass_id beside the
    # swap id so a reader can tell which pass acted.
    _pass_ids = {r.get("run_id") or r.get("timestamp")
                 for r in swap_records or [] if isinstance(r, dict)}
    _pass_ids.discard(None)
    _current_ids = {r.get("event_id") for r in swap_records or []
                    if isinstance(r, dict)}
    for _eid, _v in by_id.items():
        if _eid not in _current_ids:
            for _k in ("verifier_swap_id", "verifier_pass_id",
                       "verifier_swap_trigger"):
                _v.pop(_k, None)
    for record in swap_records:
        event_id = record.get("event_id")
        verdict = by_id.get(event_id)
        if verdict is None:
            continue
        record.setdefault("pass_id", record.get("run_id")
                          or record.get("timestamp"))
        kind = record.get("kind")
        if kind == "swap":
            swapped = record["swapped"]
            verdict["market"] = swapped["market"]
            verdict["market_id"] = swapped["market_id"]
            verdict["specifier"] = swapped["specifier"]
            verdict["outcome"] = swapped["outcome"]
            verdict["odds"] = swapped["odds"]
            # NE5: the family must follow the market — without this the
            # swapped verdict keeps the ORIGINAL market_family and P1's
            # R25 checks the wrong market type (a DNB check on a DC
            # target, or both checks at once).
            if swapped.get("family"):
                verdict["market_family"] = swapped["family"]
            # NE5: bookAs must describe the swapped market, or the board
            # lies about what to book. The bookAs shape is
            # {market_name, specifier, selection_desc, market_id}.
            # Owner H: always write it. The old guard kept a missing
            # or null bookAs on the swapped leg, so booking fell back
            # to stale fields while the board showed the target.
            verdict["bookAs"] = {
                "market_name": swapped["market"],
                "specifier": swapped["specifier"],
                "selection_desc": swapped["outcome"],
                "market_id": swapped["market_id"],
            }
            verdict["verifier_swap_id"] = record["swap_id"]
            verdict["verifier_pass_id"] = record.get("pass_id")
            verdict["verifier_swap_trigger"] = record["trigger"]
            if swapped.get("probability") is not None:
                verdict["verifier_probability"] = swapped["probability"]
            # The shipped leg carries the TARGET's re-derived numbers,
            # not the original leg's stale ones: a swapped DNB leg whose
            # raw_edge still says -16 fails the P1 re-run on R25 and is
            # reverted to the original (which then ships labelled). The
            # score breakdown is rebuilt from the new edge/confidence
            # (edge component = 5x the CALIBRATED edge, clamped
            # [0,100], the board's own convention — v4 (NE1): the raw
            # edge feeds the gate only, never the score; data/lowvar/
            # news unchanged) so R22 still recomputes. The verifier's
            # ranking score is kept separately as
            # verifier_combined_score.
            if swapped.get("probability") is not None:
                verdict["raw_prob"] = round(swapped["probability"] * 100, 1)
                # v4 (NE1): implied_prob is the swapped market's
                # margin-removed implied probability, carried on the
                # swap record. The old code set it equal to raw_prob
                # (defect 2: no margin removal at all). Pre-v4 records
                # carry no implied_prob and keep the old behaviour.
                if swapped.get("implied_prob") is not None:
                    verdict["implied_prob"] = swapped["implied_prob"]
                else:
                    verdict["implied_prob"] = verdict["raw_prob"]
            if swapped.get("confidence") is not None:
                verdict["confidence"] = swapped["confidence"]
            if swapped.get("edge") is not None:
                verdict["raw_edge"] = swapped["edge"]
                # v4 (NE1): value_edge is the calibrated edge — one
                # definition. The swap record carries it; pre-v4
                # records fall back to the raw edge.
                verdict["value_edge"] = (
                    swapped["calibrated_edge"]
                    if swapped.get("calibrated_edge") is not None
                    else swapped["edge"])
            bd = dict(verdict.get("score_breakdown") or {})
            if swapped.get("edge") is not None:
                # v4 (NE1): the Edge component is 5x the CALIBRATED
                # edge (the old code used 5x the raw edge — defect 4).
                cal_edge = (swapped["calibrated_edge"]
                            if swapped.get("calibrated_edge") is not None
                            else swapped["edge"])
                bd["edge"] = round(min(100.0, max(0.0, 5.0 * cal_edge)), 1)
            if swapped.get("confidence") is not None:
                bd["confidence"] = swapped["confidence"]
            verdict["score_breakdown"] = bd
            # F-212 (5 Dec 2026): D-c/C1 weights — 0.40 Edge / 0.20
            # Confidence (landed, Peter-approved); the old 0.30/0.30
            # Rule 22 weights are superseded. A swapped leg's recorded
            # combined_score must recompute under the same weights the
            # validator (R22) enforces, or the swap creates an R22 fail.
            # Phase 7 (10 Dec 2026): the weights come from the single
            # home (goat_scoring.combined_weights) — LowVar 0.15 with
            # the flag OFF, 0.00 with it ON. Never a local copy.
            # Defensive getattr: a pre-Phase-7 goat_scoring resolved
            # from another layout has no combined_weights — fall
            # back to the pre-Phase-7 weights (its own truth).
            _w = getattr(goat_scoring, "combined_weights", None)
            if _w is not None:
                w_e, w_c, w_d, w_l, w_n = _w()
            else:
                w_e, w_c, w_d, w_l, w_n = 0.40, 0.20, 0.15, 0.15, 0.10
            verdict["combined_score"] = round(
                w_e * bd.get("edge", 0) + w_c * bd.get("confidence", 0)
                + w_d * bd.get("data", 0) + w_l * bd.get("lowvar", 0)
                + w_n * bd.get("news", 0), 2)
            verdict["verifier_combined_score"] = swapped.get("combined_score")
            verdict["verifier_edge"] = swapped.get("edge")
            # NE28 (F1): the rationale must describe the SHIPPED market,
            # not the original pick's. Rebuilt from the swap record and
            # the target audit; the original rationale is preserved
            # below a marker inside it.
            _rebuild_swap_rationale(
                verdict, record, swapped,
                target_audit_by_id.get(event_id))
            # Owner H: the final reason must describe the shipped
            # leg. The old writer left decision_reason and the
            # evaluated_families selected flags/reasons naming the
            # original pick, so the board reason and the shipped
            # market disagreed. The original reason stays on the
            # record (original.decision_reason) for audit.
            verdict["decision_reason"] = (
                "GOAL VERIFIER SWAP (%s): Selected: %s %s @%s. %s"
                % (record.get("trigger"), swapped["market"],
                   swapped["outcome"], swapped["odds"],
                   record.get("reason") or ""))
            _fams = verdict.get("evaluated_families")
            if isinstance(_fams, dict):
                for _fam, _rec in _fams.items():
                    if isinstance(_rec, dict):
                        _rec["selected"] = False
                _new_fam = swapped.get("family") or verdict.get("market_family")
                if _new_fam:
                    _rec = _fams.get(_new_fam)
                    if not isinstance(_rec, dict):
                        _rec = {}
                        _fams[_new_fam] = _rec
                    _rec["selected"] = True
                    _rec["reason"] = (
                        "Selected: %s %s. Swapped in by the Goal "
                        "Verifier (%s): %s"
                        % (swapped["market"], swapped["outcome"],
                           record.get("trigger"),
                           record.get("reason") or ""))
            # F-351 C-plus: the swapped leg's gate labels/penalty
            # describe the SHIPPED market, never the original's.
            # Stale labels made R27 FAIL the swapped leg as an
            # unlabelled violation and the revert path re-shipped
            # the original (Under) leg.
            try:
                import board_gate as _bg
                _labels = _bg.selection_violations(verdict)
                verdict["gate_labels"] = _labels
                verdict["ranking_penalty_pts"] = 25.0 * len(_labels)
                verdict["combined_score_labelled"] = round(
                    verdict["combined_score"]
                    - verdict["ranking_penalty_pts"], 2)
                verdict["slip_eligible"] = True
            except Exception:
                pass  # labels stay as recorded; R27 judges them
            # Owner H: the record states the final shipped leg as
            # written, so original -> target -> final can be checked
            # without reconstructing the writer's behaviour.
            record["final"] = _final_block(record, verdict, "shipped")
            _update_slip_leg(slips_out, event_id, swapped)
        elif kind == "correction":
            corrected = record["corrected"]
            if corrected.get("probability") is not None:
                verdict["verifier_probability"] = corrected["probability"]
            if corrected.get("edge") is not None:
                verdict["verifier_edge"] = corrected["edge"]
            if corrected.get("combined_score") is not None:
                verdict["verifier_combined_score"] = corrected["combined_score"]
            verdict["verifier_swap_id"] = record["swap_id"]
            verdict["verifier_pass_id"] = record.get("pass_id")
        elif kind == "label":
            verdict["verifier_label"] = record.get("label")
            verdict["verifier_swap_id"] = record.get("swap_id")
            verdict["verifier_pass_id"] = record.get("pass_id")
    for item in results:
        verdict = by_id.get(item.get("eventId"))
        if verdict is None:
            continue
        if item.get("verifier_label"):
            verdict["verifier_label"] = item["verifier_label"]
    return verdicts_out, slips_out


def _update_slip_leg(slips_raw, event_id, swapped):
    """Replace the market fields on a slip leg dict (bare-string legs
    carry no market fields and need no update — the verdict is the
    record of the swap). NE25: a best-line-sourced leg
    (sourced_from="totals_best_line") is NOT the verdict's selection —
    it is the fixture's evaluated totals line — so a swap on the
    selected pick never rewrites it; the leg keeps its Over 1.5 market.
    The Tier 1 calibrated-pool leg (sourced_from="tier1_calibrated_pool")
    is the same kind of synthetic leg — it books Over 1.5 on the
    independent Dixon-Coles model, not the verdict's selection — so it
    gets the identical treatment. (The Over 2.5 edge-pool leg retired
    with the W pool.)
    (In the normal flow this is dormant — slips are empty at verify
    time and rebuilt from the promoted board — but it protects a
    verifier re-run on an already-promoted board.)"""
    cats = []
    if isinstance(slips_raw, dict) and isinstance(slips_raw.get("slips"), list):
        cats = slips_raw["slips"]
    elif isinstance(slips_raw, list):
        cats = slips_raw
    for entry in cats:
        if not isinstance(entry, dict):
            continue
        for leg in entry.get("legs") or []:
            if isinstance(leg, dict) and leg.get("eventId") == event_id:
                if leg.get("sourced_from") in ("totals_best_line", "tier1_calibrated_pool") or str(leg.get("sourced_from") or "").startswith("family_best_line:"):
                    continue
                leg["market_id"] = swapped["market_id"]
                leg["specifier"] = swapped["specifier"]
                leg["outcome"] = swapped["outcome"]
                if swapped.get("odds") is not None:
                    leg["odds"] = swapped["odds"]


def _revert_swaps(verdicts, slips_raw, swapped_verdicts, swapped_slips,
                  swap_records, event_ids):
    """Revert named swaps to the original legs (which ship labelled
    VERIFIER_FLAG). Returns fresh swapped-board copies.

    NE5: the old version restored only the market fields, so a reverted
    leg shipped as a Frankenstein — the ORIGINAL market carrying the
    TARGET's raw_prob/raw_edge/confidence/combined_score (and P1's R25
    then failed it again on the reverted board). A revert restores the
    whole leg: market fields, numbers, family, bookAs, and the slip
    legs _update_slip_leg rewrote. The verifier_* numbers set by the
    swap are dropped; the VERIFIER_FLAG label stays."""
    import copy
    verdicts_out = copy.deepcopy(swapped_verdicts)
    slips_out = copy.deepcopy(swapped_slips)
    orig_by_id = {x.get("eventId"): x for x in verdicts
                  if isinstance(x, dict) and x.get("eventId")}
    by_id = {x.get("eventId"): x for x in verdicts_out
             if isinstance(x, dict) and x.get("eventId")}
    records_by_id = {r.get("event_id"): r for r in swap_records or []
                     if isinstance(r, dict)}
    for event_id in event_ids:
        orig = orig_by_id.get(event_id)
        verdict = by_id.get(event_id)
        if verdict is None:
            continue
        record = records_by_id.get(event_id) or {}
        if orig is not None:
            present = [k for k in SWAP_TOUCHED_KEYS if k in orig]
            values = {k: copy.deepcopy(orig[k]) for k in present}
        else:
            # Owner H: reversible from the record alone. The
            # original block snapshots every touched field.
            snap = ((record.get("original") or {})
                    .get("verdict_snapshot") or {})
            present = list(snap.get("present") or [])
            values = copy.deepcopy(snap.get("values") or {})
            if not present and not values:
                continue
        for key in SWAP_TOUCHED_KEYS:
            if key in present:
                verdict[key] = copy.deepcopy(values.get(key))
            else:
                verdict.pop(key, None)
        verdict["verifier_label"] = "VERIFIER_FLAG"
        if record:
            record["final"] = _final_block(record, verdict, "reverted")
        _restore_slip_leg(slips_out, slips_raw, event_id)
    return verdicts_out, slips_out


def _restore_slip_leg(slips_out, slips_raw, event_id):
    """Restore one slip leg dict to its original shape (the fields
    _update_slip_leg rewrote). Bare-string legs carry no market fields
    and need no restore. The original leg's market fields are the same
    in every category (they come from the verdict), so the first
    original leg found for the eventId is the restore source."""
    def _cats(data):
        if isinstance(data, dict) and isinstance(data.get("slips"), list):
            return data["slips"]
        if isinstance(data, dict):
            return list(data.values())
        if isinstance(data, list):
            return data
        return []
    orig = None
    for entry in _cats(slips_raw):
        if not isinstance(entry, dict):
            continue
        for leg in entry.get("legs") or []:
            # NE25: a best-line-sourced leg is never the restore source —
            # its market fields come from the totals line, not the
            # verdict's selection, so restoring other legs from it (or
            # restoring it from a selected-pick leg) would corrupt them.
            # The Tier 1 calibrated-pool leg is the same kind of
            # synthetic leg (books Over 1.5 on the Dixon-Coles model),
            # so it is skipped identically. (The Over 2.5 edge-pool
            # leg retired with the W pool.)
            if isinstance(leg, dict) and leg.get("eventId") == event_id:
                if leg.get("sourced_from") in ("totals_best_line", "tier1_calibrated_pool") or str(leg.get("sourced_from") or "").startswith("family_best_line:"):
                    continue
                orig = leg
                break
        if orig is not None:
            break
    if orig is None:
        return
    for entry in _cats(slips_out):
        if not isinstance(entry, dict):
            continue
        for leg in entry.get("legs") or []:
            if not (isinstance(leg, dict) and leg.get("eventId") == event_id):
                continue
            # NE25: a best-line-sourced leg was never rewritten by
            # _update_slip_leg, so it never needs restoring. The Tier 1
            # calibrated-pool leg is the same kind of synthetic leg, so
            # it is skipped identically. (The Over 2.5 edge-pool leg
            # retired with the W pool.)
            if leg.get("sourced_from") in ("totals_best_line", "tier1_calibrated_pool") or str(leg.get("sourced_from") or "").startswith("family_best_line:"):
                continue
            for key in ("market_id", "specifier", "outcome", "odds"):
                if key in orig:
                    leg[key] = orig[key]
                else:
                    leg.pop(key, None)


# ---------------------------------------------------------------------------
# Stage P3 — post-booking re-verification
# ---------------------------------------------------------------------------

DROP_REASONS_OK = ("kickoff_too_close", "kickoff_unknown",
                   "BOOK_AS_NOT_OFFERED",
                   # Option A sanity fences (17 Dec 2026): recorded
                   # fence drops are explained, never withheld as
                   # unexplained.
                   "bind_drift", "coherence_quarantine",
                   "lottery_fence")


def _drop_reason_allowed(reason):
    if reason in DROP_REASONS_OK:
        return True
    if isinstance(reason, str) and (reason.startswith("fetch_failed:")
                                    or reason.startswith("already_started:")
                                    or reason.startswith("bind_error:")):
        return True
    return False


def run_p3(args, params, timestamp):
    """P3: booked legs == verified slips, codes match, live odds logged
    for CLV. P3 never swaps and never drops for drift — Peter's
    book-at-whatever-odds rule governs booking time; drift is logged,
    not acted on. A P3 mismatch is a WITHHELD, except a booking-time
    drop for an allowed reason, which is reported, not withheld."""
    date = args["date"] or _today_wat()
    run_id = "%sT%s" % (date, "04:15")
    out_dir = args["out_dir"] or args["run_dir"] or "."
    os.makedirs(out_dir, exist_ok=True)
    try:
        booking = load_json_strict(args["booking"], "booking")
        codes = load_json_strict(args["codes"], "codes")
        verified_slips = load_json_strict(args["verified_slips"], "verified slips")
    except Exception as exc:
        result = _withheld_result(
            args, params, date, run_id, ["MISSING_INPUTS"],
            "P3 inputs unreadable: %s: %s" % (type(exc).__name__, exc), timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — MISSING_INPUTS (P3)")
        return 2
    problems = []
    drift_log = []
    verified_by_name = slip_legs_by_name(verified_slips)
    booking_slips = booking.get("slips") if isinstance(booking, dict) else None
    if not isinstance(booking_slips, dict):
        problems.append("booking file has no 'slips' dict")
        booking_slips = {}
    codes_list = codes.get("slips", []) if isinstance(codes, dict) else []
    code_by_cat = {c.get("category"): c for c in codes_list if isinstance(c, dict)}
    for name, booked in booking_slips.items():
        if not isinstance(booked, dict):
            problems.append("%s: booking slip is not an object" % name)
            continue
        verified_legs = verified_by_name.get(name, [])
        verified_by_id = {}
        for leg in verified_legs:
            eid = leg_event_id(leg)
            if eid:
                verified_by_id[eid] = leg
        for booked_leg in booked.get("booked_legs", []):
            if not isinstance(booked_leg, dict):
                problems.append("%s: booked leg is not an object" % name)
                continue
            eid = booked_leg.get("eventId")
            vleg = verified_by_id.get(eid)
            if vleg is None:
                problems.append("%s: booked leg %s is not in the verified slips"
                                % (name, eid))
                continue
            bound = (str(booked_leg.get("bound_market_id")),
                     str(booked_leg.get("bound_specifier") or ""),
                     str(booked_leg.get("bound_outcome") or ""))
            if isinstance(vleg, dict):
                want = (str(vleg.get("market_id")),
                        str(vleg.get("specifier") or ""),
                        str(vleg.get("outcome") or ""))
                if bound != want and bound[0] != "None":
                    problems.append(
                        "%s: booked leg %s triple %s != verified slip triple %s"
                        % (name, eid, bound, want))
            live_odds = booked_leg.get("bound_odds")
            if live_odds is None:
                problems.append("%s: booked leg %s records no live odds (CLV cannot be computed)"
                                % (name, eid))
            else:
                drift_log.append({"eventId": eid, "slip": name,
                                  "odds_booked": live_odds,
                                  "odds_verified": (vleg.get("odds") if isinstance(vleg, dict) else None)})
        if booked.get("error"):
            problems.append("%s: booking error recorded: %s" % (name, booked.get("error")))
        if not booked.get("code"):
            problems.append("%s: no booking code" % name)
        code_entry = code_by_cat.get(name)
        if code_entry and code_entry.get("code") != booked.get("code"):
            problems.append("%s: codes.json %s != booking %s"
                            % (name, code_entry.get("code"), booked.get("code")))
        if name not in code_by_cat and booked.get("booked"):
            problems.append("%s: booked slip has no codes.json entry" % name)
        try:
            prod = 1.0
            for leg in booked.get("booked_legs", []):
                prod *= float(leg.get("bound_odds", 1))
            if booked.get("totalOdds") is not None and abs(round(prod, 2) - float(booked["totalOdds"])) > 0.02:
                problems.append("%s: recomputed total %.2f != recorded %s"
                                % (name, round(prod, 2), booked.get("totalOdds")))
        except (TypeError, ValueError):
            problems.append("%s: cannot recompute the total (bad bound_odds)" % name)
        for unmatched in booked.get("unmatched", []):
            reason = (unmatched or {}).get("reason")
            if not _drop_reason_allowed(reason):
                problems.append("%s: booking drop with an unexplained reason: %r"
                                % (name, reason))
    for entry in codes_list:
        if isinstance(entry, dict) and entry.get("category") not in booking_slips:
            problems.append("codes.json has %s with no matching booking slip (orphan code)"
                            % entry.get("category"))
    result = {
        "verdict": "WITHHELD" if problems else "PASS",
        "exit_code": 1 if problems else 0,
        "stage": "P3",
        "date": date,
        "run_id": run_id,
        "verifier_name": VERIFIER_NAME,
        "verifier_version": VERIFIER_VERSION,
        "params_version": params.get("version", "?"),
        "problems": problems,
        "drift_log": drift_log,
        "hard_failures": ["P3_MISMATCH"] if problems else [],
        "timestamp": timestamp,
    }
    out_path = os.path.join(out_dir, "verifier_p3_%s.json" % date)
    atomic_write_json(out_path, result)
    if problems:
        withheld = _withheld_result(
            args, params, date, run_id, ["P3_MISMATCH"],
            "P3 post-booking re-verification failed: %s" % "; ".join(problems[:5]),
            timestamp)
        _emit_withheld(args, withheld, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — P3_MISMATCH")
        return 1
    print("goal_verifier: P3 PASS — booked == verified, codes match, "
          "%d legs' live odds logged for CLV" % len(drift_log))
    print("RESULT: PASS (P3)")
    return 0


def main(argv=None):
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args is None:
        return 2
    timestamp = _now_iso(args.get("fixed_timestamp"))
    try:
        params = load_params(args["verifier_params"])
    except ValueError as exc:
        print("goal_verifier: %s" % exc)
        print("RESULT: WITHHELD — PARAMS_MISSING")
        # Best-effort WITHHELD artifacts: without them the watcher and
        # the checklist have nothing to see (a silent exit 2). The
        # verdict file and withheld event are written even though the
        # thresholds could not be read — no silent defaults are used.
        try:
            date = args.get("date") or _today_wat()
            run_id = "%sT%s" % (date, "04:15")
            out_dir = args.get("out_dir") or args.get("run_dir") or "."
            os.makedirs(out_dir, exist_ok=True)
            result = _withheld_result(
                args, {}, date, run_id, ["PARAMS_MISSING"],
                "thresholds file unreadable: %s" % exc, timestamp)
            _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        except Exception:
            pass
        return 2
    if args["stage"] == "p3":
        for required in ("booking", "codes", "verified_slips"):
            if not args.get(required):
                print("goal_verifier: --stage p3 needs --%s" % required.replace("_", "-"))
                return 2
        return run_p3(args, params, timestamp)
    for required in ("verdicts", "slips", "events", "enrichment"):
        if not args.get(required):
            print("goal_verifier: --%s is required" % required)
            return 2
    if not args.get("run_dir") and not args.get("out_dir"):
        print("goal_verifier: --run-dir or --out-dir is required")
        return 2
    try:
        return run_p1p2(args, params, timestamp)
    except Exception as exc:
        # Last-resort fail-closed: an unhandled verifier exception is a
        # WITHHELD, never a pass. (The withheld event is best-effort here:
        # if even that fails, the exit code still says WITHHELD.)
        date = args["date"] or _today_wat()
        run_id = "%sT%s" % (date, "04:15")
        out_dir = args["out_dir"] or args["run_dir"] or "."
        try:
            result = _withheld_result(
                args, params, date, run_id, ["VERIFIER_CRASH"],
                "unhandled verifier exception: %s: %s" % (type(exc).__name__, exc),
                timestamp)
            _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        except Exception:
            pass
        print("RESULT: WITHHELD — VERIFIER_CRASH (%s: %s)" % (type(exc).__name__, exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
