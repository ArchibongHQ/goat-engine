"""Phase 3 proof: re-derive the edge gate + fall-through on real boards.

Re-runs the Phase 3 logic over the recorded 9 and 10 December 2026
boards and checks the plan's proof bar against real data. Read-only:
it never writes into a run folder.

Usage (from files/):
  python3 phase3_proof.py <run-dir> [<run-dir> ...]
  e.g. python3 phase3_proof.py \\
           ~/workspace/daily-runs/2026-12-09 \\
           ~/workspace/daily-runs/2026-12-10

  python3 phase3_proof.py --dump-off <file> <run-dir> [...]
      also writes the flag-OFF re-derived verdicts (one full verdict
      record per comparable fixture) to <file> as JSON. Run it once
      with the new code and once with the base (pre-Phase 3) code
      and diff the two files: identical dumps are the proof that
      the flag-OFF board is byte-identical.

What it checks, per run folder:
  A1  every flag-ON decide_pick pick has calibrated edge > 0
      (edge <= 0 never ships).
  A2  every flag-ON decide_pick None carries no_bet_reason_code
      "no_positive_edge" with the gate reason.
  A3  flag OFF reproduces the recorded merged board exactly: the
      merge-time application (_apply_story_to_verdict) over the
      recorded batch verdicts + candidates + story handoffs must
      return the recorded merged pick (market, outcome) on every
      comparable fixture. The comparison target is verdicts.json
      (the final delivered board). A mismatch is EXPLAINED, not a
      failure, only when the verifier's own swap record
      (swapped_verdicts_<date>.json) shows the verifier changed
      that fixture to exactly the recorded pick — the Goal Verifier
      runs after the merge and can swap picks, so such a pick is a
      verifier swap, not a merge reproduction failure. Any other
      mismatch fails. A second, drift-free check is the --dump-off
      diff against base code (see above): that is the proof that
      Phase 3 changes nothing with the flag off, independent of
      what the live merge ran on.
  A4  every flag-ON merge swap moves to a gated pick (edge > 0).
  B   batches 1-3: the gated pick re-derived from the recorded
      candidates (max value_edge among eligible with value_edge
      > 0) vs the recorded batch pick — how many change, how many
      become No bet. Pivoted fixtures are counted separately
      (their recorded pick is a pivot target, not the max-edge
      pick); their recorded picks' value_edge is reported, since a
      pivot target at or below 0 is the hole the flag closes.

Exit 0 when A1, A2, A3 and A4 all hold; exit 1 otherwise (with the
failing items printed). B is reported, not asserted — it measures
the gate's effect on the delivered board.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import goat_merge as gm
import goat_scoring as gs
import story_selector as ss

FLAG3 = "GOAT_PHASE3_EDGE_GATE"
FLAG2 = "GOAT_PHASE2_STORY_FIRST"


def _load(path):
    with open(path) as f:
        return json.load(f)


def _set_flag(name, on):
    if on:
        os.environ[name] = "1"
    else:
        os.environ.pop(name, None)


def _day_report(run_dir):
    """Returns (report_lines, ok_bool, stats_dict, off_dump)."""
    name = os.path.basename(run_dir.rstrip("/"))
    lines = ["== %s ==" % run_dir]
    stats = {"fixtures": 0, "comparable": 0, "off_match": 0,
             "off_mismatch": [], "on_changed": 0, "on_swaps": 0,
             "on_fallthrough_swaps": 0, "on_none": 0,
             "fallthrough_uses": 0, "b13_changed": 0, "b13_nobet": 0,
             "b13_pivoted": 0, "b13_pivot_le_zero": 0,
             "ft_edge_le_zero": 0, "ft_no_candidate": 0}
    off_dump = {}
    ok = True

    story_doc = _load(os.path.join(run_dir, "story_verdicts.json"))
    full_by_eid = {v["eventId"]: v for v in story_doc["verdicts"]}
    board = _load(os.path.join(run_dir, "verdicts.json"))["verdicts"]
    # The verifier's own swap record: a recorded pick that differs
    # from the merge re-derivation is a verifier swap, not a merge
    # failure, only when this file shows the verifier changed that
    # fixture to exactly the recorded pick.
    swapped_path = os.path.join(
        run_dir, "swapped_verdicts_%s.json" % name)
    swapped = {}
    if os.path.exists(swapped_path):
        swapped_doc = _load(swapped_path)
        swapped_vs = swapped_doc["verdicts"] \
            if isinstance(swapped_doc, dict) and \
            "verdicts" in swapped_doc else swapped_doc
        swapped = {x["eventId"]: (x.get("market"), x.get("outcome"))
                   for x in swapped_vs if isinstance(x, dict)}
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

    _set_flag(FLAG2, False)
    for v in board:
        eid = v["eventId"]
        stats["fixtures"] += 1
        b = batch_verdict.get(eid)
        if b is None:
            # No batch verdict: an early-pass fixture (the merge
            # skips it) or a fixture added after the morning batches
            # (e.g. the midday Blacks Power v Kataka addition). Not
            # comparable at merge level — skip, do not fail.
            lines.append("  (skip %s: no batch verdict%s)"
                         % (eid, " (early-pass)"
                            if v.get("early_pass_done") else
                            " (added after the morning batches)"))
            continue
        batch_no, bv = b
        entry = batch_entry.get(eid)
        full = full_by_eid.get(eid)
        if entry is None or full is None:
            # No candidates or no story verdict: the merge leaves the
            # published pick alone; the recorded pick must equal the
            # batch pick.
            if (v.get("market"), v.get("outcome")) != (
                    bv.get("market"), bv.get("outcome")):
                lines.append("  !! %s: no candidates/story but the "
                             "recorded pick differs from the batch pick"
                             % eid)
                ok = False
            continue
        dp_list, model = gm.normalise_candidates(entry[1])
        if not dp_list:
            continue
        handoff_off = full.get("story_verdict") or {}
        handoff_on = ss.emit_story_verdict(full)
        if (handoff_on.get("market"), handoff_on.get("outcome")) != (
                handoff_off.get("market"), handoff_off.get("outcome")):
            lines.append("  !! %s: rebuilt handoff disagrees with the "
                         "recorded handoff" % eid)
            ok = False
        # --- decide_pick level: A1 + A2 + fall-through counts ---
        _set_flag(FLAG3, False)
        dec_off = gs.decide_pick(dp_list, handoff_off)
        _set_flag(FLAG3, True)
        dec_on = gs.decide_pick(dp_list, handoff_on)
        _set_flag(FLAG3, False)
        if dec_on["pick"] is not None:
            if float(dec_on["pick"]["edge"]) <= 0.0:
                lines.append("  !! A1 FAIL %s: flag-ON pick %s %s has "
                             "edge %+.1f" % (
                                 eid, dec_on["pick"].get("market"),
                                 dec_on["pick"].get("outcome"),
                                 float(dec_on["pick"]["edge"])))
                ok = False
            ft = dec_on.get("story_fallthrough") or []
            if any(not e.get("matched") for e in ft) and \
                    any(e.get("matched") for e in ft):
                stats["fallthrough_uses"] += 1
            for e in ft:
                if e.get("matched"):
                    continue
                if "no eligible candidate" in (e.get("reason") or ""):
                    stats["ft_no_candidate"] += 1
                else:
                    stats["ft_edge_le_zero"] += 1
        else:
            stats["on_none"] += 1
            if dec_on.get("no_bet_reason_code") != "no_positive_edge":
                lines.append("  !! A2 FAIL %s: flag-ON None carries "
                             "code %r" % (
                                 eid, dec_on.get("no_bet_reason_code")))
                ok = False
        # --- merge level: A3 (flag OFF reproduces the board) ---
        counts = {}
        v_off = copy.deepcopy(bv)
        _set_flag(FLAG3, False)
        gm._apply_story_to_verdict(
            v_off, handoff_off, dp_list, model,
            events_by_id.get(eid),
            gs.decide_pick, gs.final_story_flags, counts)
        _set_flag(FLAG3, False)
        stats["comparable"] += 1
        off_dump[eid] = v_off
        if (v_off.get("market"), v_off.get("outcome")) == (
                v.get("market"), v.get("outcome")):
            stats["off_match"] += 1
        else:
            stats["off_mismatch"].append(
                (eid, (bv.get("market"), bv.get("outcome")),
                 (v_off.get("market"), v_off.get("outcome")),
                 (v.get("market"), v.get("outcome"))))
        # --- merge level: flag ON vs the recorded board (A4) ---
        counts_on = {}
        v_on = copy.deepcopy(bv)
        _set_flag(FLAG3, True)
        gm._apply_story_to_verdict(
            v_on, handoff_on, dp_list, model,
            events_by_id.get(eid),
            gs.decide_pick, gs.final_story_flags, counts_on)
        _set_flag(FLAG3, False)
        if (v_on.get("market"), v_on.get("outcome")) != (
                v.get("market"), v.get("outcome")):
            stats["on_changed"] += 1
            if counts_on.get("swaps"):
                stats["on_swaps"] += 1
                stats["on_fallthrough_swaps"] += counts_on.get(
                    "phase3_fallthrough_swaps", 0)
                # A4: the swap target is decide_pick's pick, which
                # A1 already proved gated — but check the verdict
                # itself carries a gated edge.
                if v_on.get("value_edge") is not None and \
                        float(v_on["value_edge"]) <= 0.0:
                    lines.append("  !! A4 FAIL %s: flag-ON swap lands "
                                 "on value_edge %+.1f"
                                 % (eid, float(v_on["value_edge"])))
                    ok = False
    # --- batches 1-3 gated-pick re-derivation (B) ---
    # Base (pre-Phase 3) goat_scoring has no edge_gate_passes; the
    # gate is edge > 0, so fall back to that inline for base runs.
    gate = getattr(gs, "edge_gate_passes",
                   lambda edge_pts: float(edge_pts) > 0.0)
    for n in (1, 2, 3):
        bdoc = _load(os.path.join(
            run_dir, "analysis_results", "batch_%d.json" % n))
        cdoc = _load(os.path.join(
            run_dir, "analysis_results", "batch_%d_candidates.json" % n))
        for bv in bdoc["verdicts"]:
            eid = bv["eventId"]
            if bv.get("verdict") != "SELECTION":
                continue
            entry = cdoc.get(eid)
            if entry is None:
                continue
            cands = entry.get("cands") or []
            elig = [c for c in cands if c.get("eligible")]
            gated = [c for c in elig
                     if gate(
                         float((c.get("score") or {}).get(
                             "value_edge", -99.0)))]
            if bv.get("pivoted"):
                stats["b13_pivoted"] += 1
                if bv.get("value_edge") is not None and \
                        float(bv["value_edge"]) <= 0.0:
                    stats["b13_pivot_le_zero"] += 1
                continue
            if not gated:
                stats["b13_nobet"] += 1
                continue
            gp = max(gated, key=lambda c: (
                float(c["score"]["value_edge"]),
                float(c.get("not_lose") or 0.0) * 100.0))
            if (gp.get("market_name") or gp.get("market"),
                    gp.get("outcome")) != (
                    bv.get("market"), bv.get("outcome")):
                stats["b13_changed"] += 1
    lines.append("decide_pick: flag-ON None (new No bets): %d; "
                 "fall-through uses: %d "
                 "(first-market failures: %d edge at or below 0, "
                 "%d no eligible candidate)"
                 % (stats["on_none"], stats["fallthrough_uses"],
                    stats["ft_edge_le_zero"], stats["ft_no_candidate"]))
    lines.append("merge flag OFF vs recorded board: %d/%d match"
                 % (stats["off_match"], stats["comparable"]))
    for eid, batch_pick, off_pick, rec_pick in stats["off_mismatch"]:
        if swapped.get(eid) == rec_pick:
            lines.append("  A3 verifier-swap %s: batch %s -> "
                         "re-derived %s, recorded %s (verifier's own "
                         "swap record)" % (eid, batch_pick, off_pick,
                                          rec_pick))
        else:
            lines.append("  A3 MISMATCH %s: batch %s -> re-derived %s, "
                         "recorded %s" % (eid, batch_pick, off_pick,
                                         rec_pick))
            ok = False
    lines.append("merge flag ON vs recorded board: %d picks change "
                 "(%d swaps, %d of them fall-through)"
                 % (stats["on_changed"], stats["on_swaps"],
                    stats["on_fallthrough_swaps"]))
    lines.append("batches 1-3 (non-pivoted): %d gated picks differ "
                 "from the recorded pick; %d become No bet; "
                 "%d pivoted (of which %d pivot targets at or below 0)"
                 % (stats["b13_changed"], stats["b13_nobet"],
                    stats["b13_pivoted"], stats["b13_pivot_le_zero"]))
    return lines, ok, stats, off_dump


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
    if dump_off:
        with open(dump_off, "w") as f:
            json.dump(dumps, f, indent=1, sort_keys=True)
        print("flag-OFF dump written: %s" % dump_off)
    print("\n== TOTALS ==  fixtures=%d comparable=%d off_match=%d "
          "on_changed=%d on_swaps=%d fallthrough_swaps=%d on_none=%d "
          "fallthrough_uses=%d b13_changed=%d b13_nobet=%d "
          "b13_pivoted=%d b13_pivot_le_zero=%d "
          "ft_edge_le_zero=%d ft_no_candidate=%d"
          % (totals.get("fixtures", 0), totals.get("comparable", 0),
             totals.get("off_match", 0), totals.get("on_changed", 0),
             totals.get("on_swaps", 0),
             totals.get("on_fallthrough_swaps", 0),
             totals.get("on_none", 0), totals.get("fallthrough_uses", 0),
             totals.get("b13_changed", 0), totals.get("b13_nobet", 0),
             totals.get("b13_pivoted", 0),
             totals.get("b13_pivot_le_zero", 0),
             totals.get("ft_edge_le_zero", 0),
             totals.get("ft_no_candidate", 0)))
    print("PROOF: %s" % ("PASS" if all_ok else "FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
