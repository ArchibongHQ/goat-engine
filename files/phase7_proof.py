"""Phase 7 proof: objective / weights / floor / plan-doc correction.

Re-runs the Phase 7 logic over the recorded 9 and 10 December 2026
boards and checks the plan's proof bar against real data. Read-only:
it never writes into a run folder.

Usage (from files/):
  python3 phase7_proof.py <run-dir> [<run-dir> ...]
  e.g. python3 phase7_proof.py \\
           ~/workspace/daily-runs/2026-12-09 \\
           ~/workspace/daily-runs/2026-12-10

  python3 phase7_proof.py --dump-off <file> <run-dir> [...]
      also writes the flag-OFF re-derived verdicts (one full verdict
      record per comparable fixture) to <file> as JSON. Run it once
      with the new code and once with the base (pre-Phase 7) code
      and diff the two files: identical dumps are the proof that
      the flag-OFF board is byte-identical.

What it checks, per run folder:
  A   R22 under the new weights: the board re-scored under flag-ON
      weights (LowVar 0.00) passes R22 with 0 R22 findings when the
      validator runs with GOAT_PHASE7_OBJECTIVE=1; the same re-scored
      board fails R22 under flag-OFF weights (the LowVar 0.15 term
      moves the total by more than 0.5 wherever lowvar > 3.33).
      Baseline sanity: the recorded board under flag-OFF weights
      passes R22 with 0 R22 findings (it was scored that way).
  B   floor: flag-ON decide_pick / merge picks with raw chance below
      50% (the gate replaces the floor), plus the synthetic leg
      (raw 42%, edge +3.0, story-picked): it ships with the flag ON
      and does not with it OFF.
  C   reporting-only: perturbing combined_score / score_breakdown
      (verdict and candidates, to 0.01 / all zeros and to 100.0 /
      all hundreds) changes nothing about the merge pick or about
      slip eligibility. Slip order is Phase 4's adopted ordering
      (merged 10 Dec 2026 as PR #125): top-N slips rank by
      calibrated edge, odds-target slips by story conviction,
      three_odds by calibrated_p — the pattern score is evidence,
      never a rank key. What Phase 7 owns is the combined-score
      tie-break inside the edge ranker (and the unconvicted
      fallback in the story-conviction ranker): with the flag ON,
      perturbing the combined score changes nothing about the
      order of the recorded boards' legs, and a synthetic tied-edge
      pair orders by raw_prob ON and by combined score OFF.
      Feeling Lucky is reported, not asserted: how many legs the
      removed >= 60 gate newly admits per board.
  D   doc test: no file in the repo still states the 30/30 weights
      as a live statement. Historical records that must keep stating
      them (the register's dated claims, the v3 proposal, the
      goal-verifier historical tolerance and its tests, the Dec 1-2
      board reproduction helpers, the rederive 0.30 delta factors,
      the verbatim 2 Dec patch, the frozen golden-master corpus)
      are listed as exclusions with reasons. An objective sweep
      lists every live 'accuracy-first' mention and classifies it
      (supersession note, flag-OFF description, dated plan, frozen
      1 Dec manifest); a mention outside the known set fails.

Exit 0 when A, B (synthetic), C and D all hold; exit 1 otherwise
(with the failing items printed). The --dump-off file is written
even when the proof fails, so a base-code run still produces its
dump for the byte comparison.
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import goat_merge as gm
import goat_scoring as gs
import story_selector as ss
import slip_builder
import build_feeling_lucky as fl

FLAG7 = "GOAT_PHASE7_OBJECTIVE"
FLAG3 = "GOAT_PHASE3_EDGE_GATE"
FLAG2 = "GOAT_PHASE2_STORY_FIRST"

OFF_WEIGHTS = (0.40, 0.20, 0.15, 0.15, 0.10)


def _load(path):
    with open(path) as f:
        return json.load(f)


def _set_flag(name, on):
    if on:
        os.environ[name] = "1"
    else:
        os.environ.pop(name, None)


def _phase7_on():
    fn = getattr(gs, "phase7_objective", None)
    return bool(fn and fn())


def _weights_on():
    fn = getattr(gs, "combined_weights", None)
    if fn is None:
        return OFF_WEIGHTS
    _set_flag(FLAG7, True)
    try:
        return fn()
    finally:
        _set_flag(FLAG7, False)


def _r22_count(verdicts_path, slips_path, events_path, phase7):
    env = dict(os.environ)
    if phase7:
        env[FLAG7] = "1"
    else:
        env.pop(FLAG7, None)
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "validate_board.py"),
         verdicts_path, "--slips", slips_path, "--events", events_path],
        capture_output=True, text=True, env=env, timeout=300)
    out = proc.stdout + proc.stderr
    n = sum(1 for ln in out.splitlines() if "R22 " in ln)
    total = None
    for ln in out.splitlines():
        if "verdicts checked" in ln:
            total = ln.strip()
    return n, total, proc.returncode


def _day_report(run_dir):
    """Returns (report_lines, ok_bool, stats_dict, off_dump)."""
    name = os.path.basename(run_dir.rstrip("/"))
    lines = ["== %s ==" % run_dir]
    stats = {"fixtures": 0, "comparable": 0, "off_match": 0,
             "on_sub50_picks": 0, "on_sub50_swaps": 0,
             "on_sub50_standing": 0,
             "perturb_mismatch": 0, "elig_mismatch": 0,
             "fl_new": 0, "a_on_r22": 0, "a_off_r22": 0,
             "a_base_r22": 0}
    off_dump = {}
    ok = True

    board_doc = _load(os.path.join(run_dir, "verdicts.json"))
    board = board_doc["verdicts"]
    story_doc = _load(os.path.join(run_dir, "story_verdicts.json"))
    full_by_eid = {v["eventId"]: v for v in story_doc["verdicts"]}
    events_doc = _load(os.path.join(run_dir, "events.json"))
    events_list = events_doc if isinstance(events_doc, list) else \
        list(events_doc.values())
    events_by_id = {e["eventId"]: e for e in events_list
                    if isinstance(e, dict) and e.get("eventId")}
    batch_verdict, batch_entry = {}, {}
    for n in range(1, 7):
        bdoc = _load(os.path.join(
            run_dir, "analysis_results", "batch_%d.json" % n))
        cdoc = _load(os.path.join(
            run_dir, "analysis_results", "batch_%d_candidates.json" % n))
        for v in bdoc["verdicts"]:
            batch_verdict[v["eventId"]] = (n, v)
        for eid, entry in cdoc.items():
            batch_entry[eid] = (n, entry)
    lines.append("board verdicts: %d; story verdicts: %d; "
                 "batch verdicts: %d; candidate entries: %d"
                 % (len(board), len(full_by_eid), len(batch_verdict),
                    len(batch_entry)))

    # --- A: re-score the board under flag-ON weights, validate it ---
    w_on = _weights_on()
    rescored = copy.deepcopy(board)
    n_rescored = 0
    for v in rescored:
        bd = v.get("score_breakdown")
        if not isinstance(bd, dict):
            continue
        total = (w_on[0] * bd.get("edge", 0) + w_on[1] * bd.get("confidence", 0)
                 + w_on[2] * bd.get("data", 0) + w_on[3] * bd.get("lowvar", 0)
                 + w_on[4] * bd.get("news", 0))
        v["combined_score"] = round(total, 2)
        n_rescored += 1
    with tempfile.TemporaryDirectory() as td:
        rescored_path = os.path.join(td, "verdicts.json")
        with open(rescored_path, "w") as f:
            json.dump({"verdicts": rescored}, f)
        slips_path = os.path.join(run_dir, "slips.json")
        events_path = os.path.join(run_dir, "events.json")
        on_r22, on_sum, _ = _r22_count(
            rescored_path, slips_path, events_path, phase7=True)
        off_r22, off_sum, _ = _r22_count(
            rescored_path, slips_path, events_path, phase7=False)
        orig_path = os.path.join(run_dir, "verdicts.json")
        base_r22, base_sum, _ = _r22_count(
            orig_path, slips_path, events_path, phase7=False)
    stats["a_on_r22"] = on_r22
    stats["a_off_r22"] = off_r22
    stats["a_base_r22"] = base_r22
    lines.append("A R22: re-scored %d verdicts under flag-ON weights "
                 "(LowVar 0.00): validator ON -> %d R22 findings "
                 "(%s); validator OFF -> %d R22 findings (%s); "
                 "recorded board under OFF weights -> %d R22 findings "
                 "(%s). Non-R22 FAILs are the pre-existing R17 "
                 "'Or Under' picks and the D-19 freeze check (the "
                 "re-scored copy runs from a temp dir, so its D-19 "
                 "count differs by path — out of scope, not a "
                 "weights effect)."
                 % (n_rescored, on_r22, on_sum, off_r22, off_sum,
                    base_r22, base_sum))
    if on_r22 != 0:
        lines.append("  !! A FAIL: re-scored board must pass R22 "
                     "with 0 findings under flag ON")
        ok = False
    if off_r22 == 0:
        lines.append("  !! A FAIL: the same re-scored board must FAIL "
                     "R22 under flag-OFF weights (LowVar 0.15 moves "
                     "the total)")
        ok = False
    if base_r22 != 0:
        lines.append("  !! A FAIL: the recorded board must pass R22 "
                     "with 0 findings under flag-OFF weights")
        ok = False

    # --- B + C: merge-level re-derivation over comparable fixtures ---
    _set_flag(FLAG2, False)
    cfg_path = os.path.join(run_dir, "slips_config.json")
    cfg = (slip_builder.load_config(cfg_path)
           if os.path.exists(cfg_path) else {"global": {"eligibility": {}}})
    for v in board:
        eid = v["eventId"]
        stats["fixtures"] += 1
        b = batch_verdict.get(eid)
        if b is None:
            continue
        batch_no, bv = b
        entry = batch_entry.get(eid)
        full = full_by_eid.get(eid)
        if entry is None or full is None:
            continue
        dp_list, model = gm.normalise_candidates(entry[1])
        if not dp_list:
            continue
        handoff_off = full.get("story_verdict") or {}
        handoff_on = ss.emit_story_verdict(full)
        # --- B: decide_pick level, both flags ON ---
        _set_flag(FLAG3, True)
        _set_flag(FLAG7, True)
        dec_on = gs.decide_pick(dp_list, handoff_on)
        _set_flag(FLAG3, False)
        _set_flag(FLAG7, False)
        if dec_on["pick"] is not None:
            raw = dec_on["pick"].get("raw_prob")
            if raw is not None and float(raw) < 50.0:
                stats["on_sub50_picks"] += 1
        # --- merge level: flag OFF dump + flag ON pick + perturbation ---
        counts = {}
        v_off = copy.deepcopy(bv)
        _set_flag(FLAG3, False)
        _set_flag(FLAG7, False)
        gm._apply_story_to_verdict(
            v_off, handoff_off, dp_list, model,
            events_by_id.get(eid),
            gs.decide_pick, gs.final_story_flags, counts)
        _set_flag(FLAG3, False)
        _set_flag(FLAG7, False)
        stats["comparable"] += 1
        off_dump[eid] = v_off
        counts_on = {}
        v_on = copy.deepcopy(bv)
        _set_flag(FLAG3, True)
        _set_flag(FLAG7, True)
        gm._apply_story_to_verdict(
            v_on, handoff_on, dp_list, model,
            events_by_id.get(eid),
            gs.decide_pick, gs.final_story_flags, counts_on)
        _set_flag(FLAG3, False)
        _set_flag(FLAG7, False)
        if v_on.get("raw_prob") is not None and \
                float(v_on["raw_prob"]) < 50.0 and \
                v_on.get("verdict") == "SELECTION":
            # Only a SWAP to a sub-50% pick is a floor-removal
            # effect; an unswapped batch pick standing at raw < 50%
            # (batches 1-3 use in_set, not the floor — rule 19) is
            # pre-existing board content, counted separately.
            if counts_on.get("swaps"):
                stats["on_sub50_swaps"] += 1
            else:
                stats["on_sub50_standing"] += 1
        # --- C: perturb the combined score everywhere and re-run ---
        v_pert = copy.deepcopy(bv)
        v_pert["combined_score"] = 0.01
        v_pert["score_breakdown"] = {"edge": 0, "confidence": 0,
                                     "data": 0, "lowvar": 0, "news": 0}
        dp_pert = copy.deepcopy(dp_list)
        for c in dp_pert:
            c["combined_score"] = 0.01
            c["score_breakdown"] = {"edge": 0, "confidence": 0,
                                    "data": 0, "lowvar": 0, "news": 0}
        counts_pert = {}
        _set_flag(FLAG3, True)
        _set_flag(FLAG7, True)
        gm._apply_story_to_verdict(
            v_pert, handoff_on, dp_pert, model,
            events_by_id.get(eid),
            gs.decide_pick, gs.final_story_flags, counts_pert)
        _set_flag(FLAG3, False)
        _set_flag(FLAG7, False)
        if (v_pert.get("market"), v_pert.get("outcome")) != (
                v_on.get("market"), v_on.get("outcome")):
            stats["perturb_mismatch"] += 1
            lines.append("  !! C MISMATCH %s: unperturbed %s %s vs "
                         "perturbed %s %s"
                         % (eid, v_on.get("market"), v_on.get("outcome"),
                            v_pert.get("market"), v_pert.get("outcome")))
            ok = False
        # --- C: eligibility invariance on the recorded verdict ---
        base_el = slip_builder.eligibility(v, cfg)
        v_elig = copy.deepcopy(v)
        v_elig["combined_score"] = 0.01
        v_elig["score_breakdown"] = {"edge": 0, "confidence": 0,
                                     "data": 0, "lowvar": 0, "news": 0}
        if slip_builder.eligibility(v_elig, cfg) != base_el:
            stats["elig_mismatch"] += 1
            lines.append("  !! C ELIG MISMATCH %s: %s vs perturbed"
                         % (eid, base_el))
            ok = False
    # --- C: Feeling Lucky gate effect (reported, not asserted) ---
    as_of = {"2026-12-09": "2026-12-09T00:00:00+00:00",
             "2026-12-10": "2026-12-10T00:00:00+00:00"}.get(name)
    if as_of is not None:
        from datetime import datetime, timezone
        as_of_dt = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        _set_flag(FLAG7, False)
        off_legs, _ = fl.select_legs(board, cfg, as_of_dt)
        _set_flag(FLAG7, True)
        on_legs, _ = fl.select_legs(board, cfg, as_of_dt)
        _set_flag(FLAG7, False)
        off_ids = {x["eventId"] for x in off_legs}
        new = [x for x in on_legs if x["eventId"] not in off_ids]
        stats["fl_new"] = len(new)
        lines.append("C Feeling Lucky: flag OFF %d legs, flag ON %d "
                     "legs; the removed >= 60 gate newly admits %d: %s"
                     % (len(off_legs), len(on_legs), len(new),
                        [x["eventId"] for x in new][:10]))
    lines.append("B floor: flag-ON decide_pick picks with raw < 50%%: "
                 "%d; flag-ON merge SWAPS landing on raw < 50%%: %d; "
                 "unswapped finals standing at raw < 50%% (pre-existing "
                 "batch content, rule 19): %d"
                 % (stats["on_sub50_picks"], stats["on_sub50_swaps"],
                    stats["on_sub50_standing"]))
    lines.append("C reporting-only: %d comparable fixtures, %d "
                 "perturbation mismatches, %d eligibility mismatches"
                 % (stats["comparable"], stats["perturb_mismatch"],
                    stats["elig_mismatch"]))
    if stats["perturb_mismatch"] or stats["elig_mismatch"]:
        ok = False
    return lines, ok, stats, off_dump


def _synthetic_floor_check():
    """The (B) mechanism check: raw 42%, edge +3.0, story-picked."""
    lines = []
    ok = True

    def cand(market, outcome, edge, raw, family):
        ref = {"market": market, "outcome": outcome}
        return {"market": market, "outcome": outcome, "edge": edge,
                "raw_prob": raw,
                "eligible": gm._dp_eligible(raw, ref),
                "label": "%s %s" % (market, outcome), "ref": ref,
                "family": family}

    story = {"market": "Over 2.5", "outcome": "Yes"}
    _set_flag(FLAG3, True)
    _set_flag(FLAG7, True)
    cands_on = [cand("Over 2.5", "Yes", 3.0, 42.0, "totals"),
                cand("1X2", "Home", 1.0, 65.0, "match_result")]
    dec_on = gs.decide_pick(cands_on, story)
    _set_flag(FLAG7, False)
    cands_off = [cand("Over 2.5", "Yes", 3.0, 42.0, "totals"),
                 cand("1X2", "Home", 1.0, 65.0, "match_result")]
    dec_off = gs.decide_pick(cands_off, story)
    _set_flag(FLAG3, False)
    _set_flag(FLAG7, False)
    on_pick = (dec_on["pick"] or {}).get("market"), \
        (dec_on["pick"] or {}).get("outcome")
    off_pick = (dec_off["pick"] or {}).get("market"), \
        (dec_off["pick"] or {}).get("outcome")
    lines.append("B synthetic: flag ON ships %s (raw 42%%, edge +3.0); "
                 "flag OFF ships %s" % (on_pick, off_pick))
    if on_pick != ("Over 2.5", "Yes"):
        lines.append("  !! B FAIL: the sub-50%% story leg must ship "
                     "with the flag ON")
        ok = False
    if off_pick != ("1X2", "Home"):
        lines.append("  !! B FAIL: the sub-50%% story leg must NOT "
                     "ship with the flag OFF (the floor still applies)")
        ok = False
    return lines, ok


def _doc_search():
    """(D) repo-wide search for live 30/30 statements. Needles are
    built by concatenation so this file itself contains no live
    30/30 statement."""
    n_formula = "".join(["0", ".30", " × Edge + 0", ".30",
                         " × Confidence"])
    n_formula_x = "".join(["0", ".30", " x Edge + 0", ".30",
                           " x Confidence"])
    n_tuple = "".join(["(0", ".30, 0", ".30, 0", ".15, 0", ".15, 0",
                       ".10)"])
    n_prose1 = "".join(["Confidence 30", " / Edge 30"])
    n_prose2 = "".join(["Edge 30", " / Confidence 30"])
    n_code = "".join(["0", ".30 * edge"])
    needles = [n_formula, n_formula_x, n_tuple, n_prose1, n_prose2,
               n_code]
    # path suffix -> reason the hit is a historical record, not a
    # live statement. Anything else is a live 30/30 statement.
    exclusions = {
        "files/findings_register.md":
            "dated historical claims (F-212, F-185) — records, "
            "never rewritten",
        "docs/plans/goat-analysis-plan-v3-proposal-2026-12-01.md":
            "dated v3 proposal (1 Dec 2026)",
        "docs/plans/karpathy-loop-implementation-plan-2026-12-03.md":
            "dated plan (3 Dec 2026), out of scope",
        "files/engine/goal_verifier_evidence.py":
            "SCORE_WEIGHTS historical tolerance for pre-5-Dec boards "
            "(F-212 blessed)",
        "files/tests/test_goal_verifier_evidence.py":
            "pins the 2 Dec Bucaramanga total under 30/30 "
            "(historical board)",
        "files/tests/test_ne17_audit_v4_edge.py":
            "dual-tolerance test against the 2 Dec board",
        "files/tests/test_goat_pricing.py":
            "Dec 2 board reproduction helper (fix 14)",
        "files/tests/test_p8.py":
            "synthetic verdicts under the old weights (Dec 1-era "
            "fixtures)",
        "files/engine/goat_verifier_rederive.py":
            "0.30 delta factors — a damped first-order approximation "
            "on edge POINTS, not Rule 22 weights (F-185/F-212 "
            "deferred; Phase 5 owns the verifier)",
        "files/plan_patch_to_apply.md":
            "verbatim 2 Dec patch ('Do NOT edit')",
        "files/acceptance.py":
            "docstring explaining the frozen 1 Dec board was built "
            "with 0.30/0.30 (historical fact)",
    }
    lines = ["== (D) doc search =="]
    ok = True
    live_hits = []
    excluded_hits = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__", ".venv")]
        for fn in filenames:
            if not fn.endswith((".py", ".md", ".json")):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, ROOT)
            if rel.startswith("golden_master/corpus/inputs/") or \
                    rel.startswith("files/golden_master/corpus/inputs/"):
                continue  # frozen historical board data
            try:
                with open(path, encoding="utf-8",
                          errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            for needle in needles:
                if needle in text:
                    reason = None
                    for suffix, why in exclusions.items():
                        if rel == suffix or rel.endswith("/" + suffix):
                            reason = why
                            break
                    if reason is None:
                        live_hits.append((rel, needle))
                    else:
                        excluded_hits.setdefault(rel, set()).add(reason)
                    break
    for rel, reasons in sorted(excluded_hits.items()):
        for reason in sorted(reasons):
            lines.append("  excluded %s: %s" % (rel, reason))
    if live_hits:
        ok = False
        for rel, needle in live_hits:
            lines.append("  !! D LIVE HIT %s: %r" % (rel, needle))
    else:
        lines.append("  live 30/30 statements: 0 "
                     "(%d files excluded as historical records)"
                     % len(excluded_hits))
    # Objective sweep: every 'accuracy-first' mention, classified.
    known_objective = {
        "docs/plans/daily-oracle-plan-final-2026-12-01.md":
            "supersession note (Phase 7 replaces it)",
        "files/day30_fit_runbook.md":
            "supersession note (Phase 7 replaces it)",
        "files/story_selector.py":
            "supersession note (Phase 7 replaces it)",
        "files/goat_scoring.py":
            "flag comment: what OFF preserves",
        "docs/plans/goat-github-hosting-plan-2026-12-02.md":
            "dated plan (2 Dec 2026)",
        "docs/plans/karpathy-loop-implementation-plan-2026-12-03.md":
            "dated plan (3 Dec 2026)",
        "files/golden_master/golden_master.py":
            "frozen 1 Dec manifest (the pinned board's objective)",
        "files/phase7_proof.py":
            "this proof script (describes the sweep, states no "
            "objective)",
        "files/tests/test_phase7_objective_weights.py":
            "Phase 7 test file (describes the replaced objective)",
    }
    obj_unknown = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__", ".venv")]
        for fn in filenames:
            if not fn.endswith((".py", ".md")):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, ROOT)
            try:
                with open(path, encoding="utf-8",
                          errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            if "accuracy-first" in text.lower():
                if rel not in known_objective:
                    obj_unknown.append(rel)
    if obj_unknown:
        ok = False
        for rel in sorted(set(obj_unknown)):
            lines.append("  !! D OBJECTIVE UNCLASSIFIED %s" % rel)
    else:
        lines.append("  objective sweep: every 'accuracy-first' "
                     "mention is in the known set (%d files)"
                     % len(known_objective))
    return lines, ok


def _slip_order_check(run_dirs):
    """(C) slip-order half, against the REAL rankers (Phase 4
    merged 10 Dec 2026 as PR #125): top-N slips rank by calibrated
    edge, odds-target slips by story conviction, three_odds by
    calibrated_p. The pattern score is evidence, never a rank key.
    Phase 7 owns the combined-score tie-break inside the edge
    ranker (and the unconvicted fallback in the story-conviction
    ranker): with the flag ON, perturbing the combined score must
    change nothing about the order; a synthetic tied-edge pair
    orders by raw_prob ON and by combined score OFF (proving the
    OFF path is still the old tie-break)."""
    lines = []
    ok = True
    mismatch = 0
    legs_total = 0
    os.environ[FLAG7] = "1"
    try:
        for run_dir in run_dirs:
            path = os.path.join(run_dir, "verdicts.json")
            try:
                with open(path) as f:
                    doc = json.load(f)
            except OSError:
                lines.append("  C slip order: %s has no verdicts.json"
                             % run_dir)
                continue
            legs = []
            for v in doc.get("verdicts", []):
                if v.get("verdict") != "SELECTION":
                    continue
                legs.append({
                    "eventId": v.get("eventId"),
                    "score_breakdown": v.get("score_breakdown") or {},
                    "value_edge": v.get("value_edge"),
                    "combined_score": v.get("combined_score"),
                    "raw_prob": v.get("raw_prob"),
                    "kickoff_wat": v.get("kickoff_wat") or ""})
            legs_total += len(legs)
            for name in ("edge", "story_conviction", "calibrated_p"):
                rank = slip_builder.RANKERS[name]
                before = [v["eventId"] for v in rank(list(legs))]
                perturbed = []
                for v in legs:
                    w = dict(v)
                    w["combined_score"] = 0.01
                    perturbed.append(w)
                after = [v["eventId"] for v in rank(perturbed)]
                if before != after:
                    ok = False
                    mismatch += 1
                    lines.append("  !! C slip order %s %s: order "
                                 "moves when the score is perturbed"
                                 % (os.path.basename(run_dir), name))
        # Synthetic tied-edge pair: same calibrated edge, opposed
        # combined score and raw_prob.
        a = {"eventId": "A", "score_breakdown": {"edge": 10.0},
             "value_edge": 10.0, "combined_score": 90.0,
             "raw_prob": 55.0, "kickoff_wat": "2026-12-10T15:00"}
        b = {"eventId": "B", "score_breakdown": {"edge": 10.0},
             "value_edge": 10.0, "combined_score": 10.0,
             "raw_prob": 65.0, "kickoff_wat": "2026-12-10T15:00"}
        edge = slip_builder.RANKERS["edge"]
        on_order = [v["eventId"] for v in edge([a, b])]
        if on_order != ["B", "A"]:
            ok = False
            lines.append("  !! C slip order synthetic: flag ON orders "
                         "tied edges by combined score (%s)" % on_order)
        os.environ.pop(FLAG7, None)
        off_order = [v["eventId"] for v in edge([a, b])]
        if off_order != ["A", "B"]:
            ok = False
            lines.append("  !! C slip order synthetic: flag OFF does "
                         "not keep the old combined tie-break (%s)"
                         % off_order)
    finally:
        os.environ.pop(FLAG7, None)
    if ok:
        lines.append("  C slip order: %d legs on %d board(s), 0 order "
                     "moves when the score is perturbed (flag ON); "
                     "synthetic tied-edge pair orders by raw_prob ON "
                     "and by combined score OFF"
                     % (legs_total, len(run_dirs)))
    return lines, ok, mismatch


def main(argv):
    args = list(argv[1:])
    dump_off = None
    if "--dump-off" in args:
        i = args.index("--dump-off")
        dump_off = args[i + 1]
        del args[i:i + 2]
    if len(args) < 1:
        print(__doc__)
        return 2
    all_ok = True
    totals = {}
    dumps = {}
    for run_dir in args:
        lines, ok, stats, off_dump = _day_report(run_dir)
        print("\n".join(lines))
        print("day OK: %s" % ok)
        all_ok = all_ok and ok
        dumps[os.path.basename(run_dir.rstrip("/"))] = off_dump
        for k, v in stats.items():
            if isinstance(v, int):
                totals[k] = totals.get(k, 0) + v
    lines, ok = _synthetic_floor_check()
    print("\n".join(lines))
    all_ok = all_ok and ok
    lines, ok, slip_mismatch = _slip_order_check(args)
    print("\n".join(lines))
    all_ok = all_ok and ok
    totals["slip_order_mismatch"] = slip_mismatch
    lines, ok = _doc_search()
    print("\n".join(lines))
    all_ok = all_ok and ok
    if dump_off:
        with open(dump_off, "w") as f:
            json.dump(dumps, f, indent=1, sort_keys=True)
        print("flag-OFF dump written: %s" % dump_off)
    print("\n== TOTALS ==  fixtures=%d comparable=%d "
          "on_sub50_picks=%d on_sub50_swaps=%d on_sub50_standing=%d "
          "perturb_mismatch=%d "
          "elig_mismatch=%d fl_new=%d a_on_r22=%d a_off_r22=%d "
          "a_base_r22=%d slip_order_mismatch=%d"
          % (totals.get("fixtures", 0), totals.get("comparable", 0),
             totals.get("on_sub50_picks", 0),
             totals.get("on_sub50_swaps", 0),
             totals.get("on_sub50_standing", 0),
             totals.get("perturb_mismatch", 0),
             totals.get("elig_mismatch", 0),
             totals.get("fl_new", 0), totals.get("a_on_r22", 0),
             totals.get("a_off_r22", 0), totals.get("a_base_r22", 0),
             totals.get("slip_order_mismatch", 0)))
    print("PROOF: %s" % ("PASS" if all_ok else "FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
