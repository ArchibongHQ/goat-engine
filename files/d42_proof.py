#!/usr/bin/env python3
"""D-42 proof: non-senior / no-story exclusion (10 Dec 2026).

Decision (Peter, delegated 10 Dec 2026): a fixture that is non-senior
(youth, women, reserve) or has no story is excluded (No bet) unless
its Data score is >= 40. Flag GOAT_D42_NON_SENIOR_EXCLUSION,
default OFF.

Two parts, following the Phase 1-3 proof pattern:

A. In-memory replay over the recorded 9 + 10 Dec boards
   (verdicts.json + story_verdicts.json):
   - flag OFF: the gate returns None for every verdict, so the
     replayed board is byte-identical (per-verdict canonical JSON)
     to the recorded board.
   - flag ON: exactly the measured exclusions, with the right codes;
     every converted verdict passes the merge REQUIRED-loop shape
     (all REQUIRED keys present, code in PERMITTED_NB_CODES) and the
     NONSENIOR pool effect is measured (non-senior selections before
     vs after, via slip_builder.classify_nonsenior).
   - story-unavailable fail-open: with has_story=True for every
     fixture (the unavailable case), the no-story arm fires 0 times.

B. End-to-end staged merge_main run (10 Dec board only):
   stages a tree with the worktree files/ + goat_merge.py at the
   parent (merge_main imports goat_merge from the live dir, so the
   worktree copy must sit at the parent), runs the staged
   merge_main.py twice on a temp run dir (inputs symlinked, outputs
   fresh) — flag OFF vs flag ON — and requires the two outputs to
   differ by exactly the D-42 exclusions. Also runs the staged
   validate_board on the flag-ON board (exit 0 expected). The
   staged-OFF vs recorded comparison is reported as drift info only:
   the recorded board was built by live code, so any diff there is
   pre-existing drift, not a D-42 effect.

Usage (from the pipeline files dir):
  python3 d42_proof.py [--e2e] [--run-dir DIR ...]
Default: in-memory proof over both boards, no end-to-end run.
"""
import copy
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # files/

import goat_merge as gm
import merge_main as mm
import slip_builder as sb

FLAG = "GOAT_D42_NON_SENIOR_EXCLUSION"
RUN_DIRS = ["/home/hatch/workspace/daily-runs/2026-12-09",
            "/home/hatch/workspace/daily-runs/2026-12-10"]
SCRATCH = "/home/hatch/workspace/scratch/d42-non-senior-exclusion"


def _load(path):
    with open(path) as f:
        return json.load(f)


def _canon(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def _set_flag(on):
    if on:
        os.environ[FLAG] = "1"
    else:
        os.environ.pop(FLAG, None)


def _day_report(run_dir):
    """Returns (lines, ok, stats)."""
    lines = ["== %s ==" % run_dir]
    stats = {"fixtures": 0, "off_mismatch": 0, "on_excluded": 0,
             "on_non_senior": 0, "on_no_story": 0,
             "exception_kept": 0, "shape_bad": 0,
             "nonsenior_pool_before": 0, "nonsenior_pool_after": 0,
             "unavail_no_story_fires": 0}
    ok = True
    board = _load(os.path.join(run_dir, "verdicts.json"))["verdicts"]
    story_doc = _load(os.path.join(run_dir, "story_verdicts.json"))
    story_ids = {v["eventId"] for v in story_doc["verdicts"]}
    lines.append("board verdicts: %d; story verdicts: %d"
                 % (len(board), len(story_ids)))

    # --- flag OFF: byte-identical to the recorded board ---
    _set_flag(False)
    off = copy.deepcopy(board)
    for v in off:
        code = gm.d42_exclusion_code(v, v["eventId"] in story_ids)
        if code is not None:
            gm.apply_d42_exclusion(v, code)
    for orig, replayed in zip(board, off):
        stats["fixtures"] += 1
        if _canon(orig) != _canon(replayed):
            lines.append("  !! flag OFF changed %s" % orig["eventId"])
            ok = False
            stats["off_mismatch"] += 1
    lines.append("flag OFF: %d/%d verdicts byte-identical to recorded"
                 % (stats["fixtures"] - stats["off_mismatch"],
                    stats["fixtures"]))

    # --- flag ON: exclusions, exception-kept, NONSENIOR pool ---
    # Merge scope only: the gate in merge_main runs BEFORE the early
    # verdicts are appended, so already-booked early-pass verdicts are
    # never gated. Early verdicts that would match are counted
    # separately (out of scope, not excluded).
    _set_flag(True)
    early_would = []
    for v in board:
        eid = v["eventId"]
        has_story = eid in story_ids
        cls, _why = gm.d42_classify(v)
        data = gm.d42_data_score(v)
        is_sel = v.get("verdict") == "SELECTION"
        if v.get("early_pass_done"):
            if is_sel and gm.d42_exclusion_code(v, has_story):
                early_would.append((eid, gm.d42_exclusion_code(
                    v, has_story)))
            continue
        if is_sel and cls != "senior":
            stats["nonsenior_pool_before"] += 1
        code = gm.d42_exclusion_code(v, has_story)
        if code is None:
            # Exception-kept: non-senior or story-less, but Data >= 40.
            if is_sel and data is not None and data >= 40 and (
                    cls != "senior" or not has_story):
                stats["exception_kept"] += 1
            continue
        stats["on_excluded"] += 1
        if code == "d42_non_senior":
            stats["on_non_senior"] += 1
        else:
            stats["on_no_story"] += 1
        conv = copy.deepcopy(v)
        gm.apply_d42_exclusion(conv, code)
        # Shape check: the merge REQUIRED loop must accept this as a
        # No-bet (all keys present; market_family None is the batch
        # NO_BET shape; code permitted).
        missing = [k for k in mm.REQUIRED if k not in conv]
        if missing:
            lines.append("  !! %s converted verdict missing %s"
                         % (eid, missing))
            stats["shape_bad"] += 1
            ok = False
        if conv.get("no_bet_reason_code") not in mm.PERMITTED_NB_CODES:
            lines.append("  !! %s code %r not permitted"
                         % (eid, conv.get("no_bet_reason_code")))
            stats["shape_bad"] += 1
            ok = False
        if any(f.get("selected")
               for f in (conv.get("evaluated_families") or {}).values()
               if isinstance(f, dict)):
            lines.append("  !! %s converted verdict still selects a "
                         "family" % eid)
            stats["shape_bad"] += 1
            ok = False
        lines.append("  D-42 %s %s | %s | level %s | Data %s | was %s %s"
                     % (code, eid, v.get("league"), v.get("level"),
                        ("%.0f" % data) if data is not None else "?",
                        v.get("market"), v.get("outcome")))
    # Pool after: non-senior main-batch selections that survive flag ON
    # = the exception-kept non-senior ones.
    stats["nonsenior_pool_after"] = stats["nonsenior_pool_before"] - sum(
        1 for v in board
        if not v.get("early_pass_done")
        and v.get("verdict") == "SELECTION"
        and gm.d42_classify(v)[0] != "senior"
        and gm.d42_exclusion_code(v, v["eventId"] in story_ids)
        == "d42_non_senior")
    lines.append("flag ON (merge scope, main batch): excluded %d "
                 "(%d non-senior, %d no-story); exception keeps %d; "
                 "NONSENIOR pool %d -> %d; shape problems %d"
                 % (stats["on_excluded"], stats["on_non_senior"],
                    stats["on_no_story"], stats["exception_kept"],
                    stats["nonsenior_pool_before"],
                    stats["nonsenior_pool_after"], stats["shape_bad"]))
    if early_would:
        lines.append("early-pass fixtures that WOULD match but are out "
                     "of scope (already booked, gate never sees them): "
                     "%s" % (early_would,))
    if stats["shape_bad"]:
        ok = False

    # --- story-unavailable fail-open: has_story=True everywhere ---
    for v in board:
        if gm.d42_exclusion_code(v, True) == "d42_no_story":
            stats["unavail_no_story_fires"] += 1
    lines.append("story-unavailable fail-open: no-story arm fires %d "
                 "time(s) (must be 0)" % stats["unavail_no_story_fires"])
    if stats["unavail_no_story_fires"]:
        ok = False
    _set_flag(False)
    return lines, ok, stats


def _stage_tree():
    """Stage S: worktree files/ + goat_merge.py at the parent."""
    stage = os.path.join(SCRATCH, "e2e-stage")
    if os.path.exists(stage):
        shutil.rmtree(stage)
    files_dir = os.path.join(stage, "files")
    shutil.copytree(HERE, files_dir,
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(os.path.join(HERE, "goat_merge.py"),
                 os.path.join(stage, "goat_merge.py"))
    return stage


def _stage_run(run_dir, out_dir):
    """Temp run dir: symlinks to the read-only inputs; outputs fresh."""
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "analysis_batches"))
    os.makedirs(os.path.join(out_dir, "analysis_results"))
    for n in range(1, 7):
        for sub, pat in (("analysis_batches", "batch_%d.json"),
                         ("analysis_results", "batch_%d.json")):
            src = os.path.join(run_dir, sub, pat % n)
            os.symlink(src, os.path.join(out_dir, sub, pat % n))
        src = os.path.join(run_dir, "analysis_results",
                           "batch_%d_candidates.json" % n)
        os.symlink(src, os.path.join(
            out_dir, "analysis_results",
            "batch_%d_candidates.json" % n))
    for name in ("events.json", "story_verdicts.json",
                 "early_verdicts.json", "enrichment_v2.json"):
        os.symlink(os.path.join(run_dir, name),
                   os.path.join(out_dir, name))
    return out_dir


def _run_merge(stage, run_dir, flag_on):
    env = dict(os.environ)
    env["GOAT_RUN_DIR"] = run_dir
    if flag_on:
        env[FLAG] = "1"
    else:
        env.pop(FLAG, None)
    proc = subprocess.run(
        [sys.executable, os.path.join(stage, "files", "merge_main.py")],
        env=env, capture_output=True, text=True, timeout=600)
    return proc


def _e2e(run_dir):
    """End-to-end staged merge_main: OFF vs ON must differ by exactly
    the D-42 exclusions. Returns (lines, ok)."""
    lines = ["== end-to-end staged merge_main (%s) ==" % run_dir]
    ok = True
    stage = _stage_tree()
    off_dir = _stage_run(run_dir, os.path.join(SCRATCH, "e2e-off"))
    on_dir = _stage_run(run_dir, os.path.join(SCRATCH, "e2e-on"))
    off = _run_merge(stage, off_dir, False)
    on = _run_merge(stage, on_dir, True)
    lines.append("staged merge exit: OFF=%d ON=%d"
                 % (off.returncode, on.returncode))
    for tag, proc in (("OFF", off), ("ON", on)):
        tail = (proc.stdout.strip().splitlines() or [""])[-1]
        lines.append("  %s last line: %s" % (tag, tail))
        if proc.returncode not in (0, 1):
            lines.append("  !! %s merge crashed (rc=%d): %s"
                         % (tag, proc.returncode,
                            proc.stderr.strip()[-500:]))
            ok = False
    off_board = _load(os.path.join(off_dir, "verdicts.json"))["verdicts"]
    on_board = _load(os.path.join(on_dir, "verdicts.json"))["verdicts"]
    off_by = {v["eventId"]: v for v in off_board}
    on_by = {v["eventId"]: v for v in on_board}
    if set(off_by) != set(on_by):
        lines.append("  !! OFF/ON eventId sets differ")
        ok = False
    # Self-consistent expectation: apply the gate in-memory to the
    # staged OFF board's main-batch verdicts (the gate's actual input
    # — early verdicts are appended after it) and require the staged
    # ON board to equal exactly that. This isolates D-42 from any
    # drift between the staged re-run and the recorded board (story
    # flags, repaired events.json) — see the drift line below.
    story_doc = _load(os.path.join(run_dir, "story_verdicts.json"))
    story_ids = {v["eventId"] for v in story_doc["verdicts"]}
    _set_flag(True)
    expect = {}
    for v in off_board:
        if v.get("early_pass_done"):
            continue
        code = gm.d42_exclusion_code(v, v["eventId"] in story_ids)
        if code:
            expect[v["eventId"]] = code
    _set_flag(False)
    diffs = []
    for eid in off_by:
        a, b = off_by[eid], on_by[eid]
        if _canon(a) == _canon(b):
            continue
        # The ON verdict must equal the OFF verdict with exactly the
        # D-42 conversion applied (normalise_board runs after the gate
        # in both runs, so any further difference is a real interaction).
        conv = copy.deepcopy(a)
        code = expect.get(eid)
        if code:
            gm.apply_d42_exclusion(conv, code)
        match = _canon(conv) == _canon(b)
        diffs.append((eid, a.get("verdict"), b.get("verdict"),
                      b.get("no_bet_reason_code"), match))
    lines.append("OFF->ON changed verdicts: %d (expected %d)"
                 % (len(diffs), len(expect)))
    for eid, va, vb, code, match in diffs:
        lines.append("  %s %s -> %s (%s) conversion-exact=%s"
                     % (eid, va, vb, code, match))
        if expect.get(eid) != code or not match:
            lines.append("    !! expected %r" % expect.get(eid))
            ok = False
    if len(diffs) != len(expect):
        lines.append("  !! OFF/ON diff count != in-memory expectation")
        ok = False
    # Early verdicts untouched by the gate in both runs.
    for eid, v in on_by.items():
        if v.get("early_pass_done"):
            if _canon(v) != _canon(off_by[eid]):
                lines.append("  !! early verdict %s changed OFF->ON"
                             % eid)
                ok = False
            if v.get("no_bet_reason_code") in (
                    "d42_non_senior", "d42_no_story"):
                lines.append("  !! early verdict %s excluded by D-42"
                             % eid)
                ok = False
    # validate_board on the flag-ON board (staged copy).
    vb = subprocess.run(
        [sys.executable, os.path.join(stage, "files", "validate_board.py"),
         os.path.join(on_dir, "verdicts.json"),
         "--events", os.path.join(run_dir, "events.json")],
        capture_output=True, text=True, timeout=300)
    lines.append("validate_board on flag-ON board: exit %d"
                 % vb.returncode)
    if vb.returncode != 0:
        lines.append("  !! validate_board output: %s"
                     % (vb.stdout.strip() + vb.stderr.strip())[-800:])
        ok = False
    # Drift info only: staged-OFF vs the recorded board.
    recorded = _load(os.path.join(run_dir, "verdicts.json"))["verdicts"]
    rec_by = {v["eventId"]: v for v in recorded}
    drift = [eid for eid in rec_by
             if eid in off_by and _canon(rec_by[eid]) != _canon(off_by[eid])]
    lines.append("drift info: staged-OFF vs recorded differs on %d "
                 "verdict(s) (pre-existing drift, not a D-42 effect)"
                 % len(drift))
    for eid in drift[:10]:
        lines.append("  drift %s" % eid)
    return lines, ok


def main():
    args = sys.argv[1:]
    do_e2e = "--e2e" in args
    run_dirs = [a for a in args if not a.startswith("--")] or RUN_DIRS
    all_lines, all_ok = [], True
    for run_dir in run_dirs:
        lines, ok, stats = _day_report(run_dir)
        all_lines.extend(lines)
        all_ok = all_ok and ok
    if do_e2e:
        lines, ok = _e2e(run_dirs[-1])
        all_lines.extend(lines)
        all_ok = all_ok and ok
    print("\n".join(all_lines))
    print("\nD-42 PROOF: %s" % ("PASS" if all_ok else "FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
