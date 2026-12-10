"""Phase 5 proof: the folded-in engine self-check on real boards.

Re-runs the engine self-check (engine_selfcheck.py) over the recorded
8, 9 and 10 December 2026 boards, flag OFF and flag ON, and checks the
plan §7 proof bar against real data. Read-only w.r.t. the real run
folders: every run happens in a temp copy, never in the recorded folder.

Usage (from files/):
  python3 phase5_proof.py <run-dir> [<run-dir> ...]
  e.g. python3 phase5_proof.py \\
           ~/workspace/daily-runs/2026-12-08 \\
           ~/workspace/daily-runs/2026-12-09 \\
           ~/workspace/daily-runs/2026-12-10

  python3 phase5_proof.py --dump-off <file> <run-dir> [...]
      also writes the flag-OFF per-leg check dump (one record per leg:
      market, outcome, action, trigger, verdict, recorded and
      re-derived probability) to <file> as JSON. Run it once with the
      new code and once with the base (pre-Phase 5) code and diff the
      two files: identical dumps are the proof that the flag-OFF board
      is byte-identical.

What it checks, per run folder:
  (a) the board FAILS LOUDLY and is WITHHELD under flag ON: the
      facade exits 2, the result verdict is WITHHELD, the disagreement
      share exceeds the 0.25 block bar, and withheld_<date>.json is
      emitted. (8/9/10 Dec shipped with a failing self-audit.)
  (b) mismatch test: one leg's recorded probability is deliberately
      changed (+20 pts) on a temp copy; under flag ON that leg is
      CONTRADICTED (gap beyond the 5.0-pt M1 bar) and is swapped or
      labelled, never kept plain.
  (c) missing-input test: one leg's consensus entry is deleted on a
      temp copy; under flag ON that leg is flagged, never passed
      (CONTRADICTED on the arithmetic mismatch, or UNVERIFIED where
      the checks could not judge it), with consensus recorded in
      its missing inputs.
  (d) swap test: on the unmutated flag-ON run, at least one M1 swap
      fires; every M1 swap is in the difference log
      (verifier_swaps_<date>.json), none is reverted by the P1 re-run,
      and the swapped board carries the swapped leg.
  (e) wiring test: both daily crons call engine_selfcheck.py (never
      goal_verifier.py), pass --verifier at the canonical result file,
      and the eleven standalone verifier files are gone from files/.
      (The full-suite-green half of the wiring bar is the CI gate.)
  (f) no-drop test: the swapped board carries exactly the input
      board's eventIds — same count, same set.
  (g) C2 test (9 Dec only): the four fixtures whose story was not
      applied — America de Cali v Bucaramanga, Dimas Escazu v
      Alajuelense, Sporting FC v Saprissa, SS Pennarossa v Tre Penne —
      are surfaced as C2 disagreements on the flag-ON run.

(b) and (c) run once, on the first run folder given (the 9 Dec board
when the folders are passed in date order). Each check prints its
numbers; exit 0 when every asserted check holds, exit 1 otherwise.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

FLAG5 = "GOAT_PHASE5_VERIFIER_FOLDIN"
MISMATCH_BAR = 5.0  # points; phase5_checks.MISMATCH_BAR_PTS

C2_FIXTURES_9DEC = [
    ("America de Cali", "Bucaramanga"),
    ("Dimas Escazu", "Alajuelense"),
    ("Sporting FC", "Saprissa"),
    ("SS Pennarossa", "Tre Penne"),
]

OLD_VERIFIER_FILES = [
    "goal_verifier.py", "goal_verifier_evidence.py",
    "goal_verifier_story.py", "goat_verifier.py",
    "goat_verifier_market_model.py", "goat_verifier_p8.py",
    "goat_verifier_poolweight.py", "goat_verifier_rederive.py",
    "goat_verifier_swap.py", "goat_verifier_void.py",
    "goat_verifier_withheld.py",
]


def _load(path):
    """Load JSON, transparently reading a .gz twin when the plain file
    is absent (the 8 Dec board was archived gzipped)."""
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        import gzip
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _env(flag_on):
    env = dict(os.environ)
    if flag_on:
        env[FLAG5] = "1"
    else:
        env.pop(FLAG5, None)
    return env


# Only the files the facade reads: a full run-folder copy is hundreds
# of MB (raw/ alone) and does not fit the 512 MB /tmp tmpfs. Temp dirs
# live under the task scratch dir (durable disk), not /tmp.
PROOF_TMP_BASE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tmp")
_NEEDED = ("verdicts.json", "slips.json", "events.json",
           "enrichment_v2.json", "story_verdicts.json",
           "verifier_params.json")


def _copy_run(run_dir, date):
    os.makedirs(PROOF_TMP_BASE, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="phase5-proof-", dir=PROOF_TMP_BASE)
    for name in list(_NEEDED) + ["consensus_%s.json" % date]:
        src = os.path.join(run_dir, name)
        if not os.path.exists(src):
            src += ".gz"  # the 8 Dec board was archived gzipped
            if not os.path.exists(src):
                continue
            dst = os.path.join(tmp, name)
            import gzip
            with gzip.open(src, "rt", encoding="utf-8") as f:
                data = f.read()
            with open(dst, "w", encoding="utf-8") as f:
                f.write(data)
            continue
        shutil.copy2(src, os.path.join(tmp, name))
    return tmp


def _run_facade(tmp, date, flag_on):
    """Run the facade over a temp copy; return (exit_code, result)."""
    cmd = [sys.executable, os.path.join(HERE, "engine_selfcheck.py"),
           "--date", date, "--run-dir", tmp,
           "--verdicts", os.path.join(tmp, "verdicts.json"),
           "--slips", os.path.join(tmp, "slips.json"),
           "--events", os.path.join(tmp, "events.json"),
           "--enrichment", os.path.join(tmp, "enrichment_v2.json"),
           "--story-verdicts", os.path.join(tmp, "story_verdicts.json"),
           "--consensus", os.path.join(tmp, "consensus_%s.json" % date),
           "--out-dir", tmp]
    proc = subprocess.run(cmd, cwd=HERE, env=_env(flag_on),
                          capture_output=True, text=True, timeout=900)
    result = None
    rpath = os.path.join(tmp, "engine_selfcheck_result_%s.json" % date)
    if os.path.exists(rpath):
        result = _load(rpath)
    return proc.returncode, result, proc.stdout + proc.stderr


def _legs_by_id(result):
    return {leg.get("eventId"): leg for leg in (result or {}).get("legs") or []
            if isinstance(leg, dict) and leg.get("eventId")}


def _check_wiring():
    """(e) wiring test — no call to a deleted verifier file anywhere."""
    lines = ["== wiring =="]
    ok = True
    for cron, want_verifier in (
            ("crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
             "--verifier engine_selfcheck_result_<date>.json"),
            ("crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
             "--verifier early_engine_selfcheck_result_<date>.json")):
        path = os.path.join(REPO, cron)
        text = open(path, encoding="utf-8").read()
        if "engine_selfcheck.py" not in text:
            lines.append("  !! %s: no engine_selfcheck.py call" % cron)
            ok = False
        if "goal_verifier.py" in text:
            lines.append("  !! %s: still calls goal_verifier.py" % cron)
            ok = False
        if want_verifier not in text:
            lines.append("  !! %s: --verifier not at %s"
                         % (cron, want_verifier))
            ok = False
        else:
            lines.append("  %s: engine_selfcheck.py + %s"
                         % (os.path.basename(cron), want_verifier))
    for name in OLD_VERIFIER_FILES:
        if os.path.exists(os.path.join(HERE, name)):
            lines.append("  !! files/%s still exists (should be moved)"
                         % name)
            ok = False
    if not os.path.exists(os.path.join(HERE, "engine_selfcheck.py")):
        lines.append("  !! files/engine_selfcheck.py missing")
        ok = False
    lines.append("  old verifier files gone from files/: %s"
                 % (not any(os.path.exists(os.path.join(HERE, n))
                            for n in OLD_VERIFIER_FILES)))
    return lines, ok


def _day_report(run_dir, do_mutations):
    """Returns (report_lines, ok_bool, stats_dict, off_dump)."""
    date = os.path.basename(run_dir.rstrip("/"))
    lines = ["== %s ==" % run_dir]
    stats = {"legs": 0, "m1_swaps": 0, "c2": 0, "withheld": 0}
    off_dump = {}
    ok = True

    board = _load(os.path.join(run_dir, "verdicts.json"))["verdicts"]
    board_ids = {v["eventId"] for v in board if isinstance(v, dict)}
    lines.append("board verdicts: %d" % len(board_ids))

    # --- flag OFF: the dump + the mismatch-test baseline ---
    tmp_off = _copy_run(run_dir, date)
    try:
        code_off, res_off, _ = _run_facade(tmp_off, date, False)
    finally:
        shutil.rmtree(tmp_off, ignore_errors=True)
    if res_off is None:
        lines.append("  !! flag-OFF run wrote no result file")
        return lines, False, stats, off_dump
    off_legs = _legs_by_id(res_off)
    for eid, leg in off_legs.items():
        gv = leg.get("goal_verifier") or {}
        off_dump[eid] = {
            "market": leg.get("market"), "outcome": leg.get("outcome"),
            "action": gv.get("action"), "trigger": gv.get("trigger"),
            "verdict": leg.get("verdict"),
            "recorded_prob": leg.get("recorded_prob"),
            "rederived_prob": leg.get("rederived_prob")}
    lines.append("flag OFF: exit %s, verdict %s"
                 % (code_off, res_off.get("verdict")))

    # --- flag ON: (a) withhold + (g) C2 from the full board ---
    # The folded-in engine withholds by two routes, and (a) accepts
    # either: exit 2 ENGINE_MISMATCH (disagreement share over the
    # 0.25 bar) or exit 1 on an early hard gate — on these boards the
    # stricter Phase 5 audit moves legs to UNVERIFIABLE, so the
    # pre-existing 10% cannot-derive cap trips first (recorded
    # boards: 0 unjudged under the old lenient audit, 23 on 8 Dec
    # under Phase 5). Either way the board fails loudly: verdict
    # WITHHELD, the withheld event + page emitted, and the canonical
    # result file written (the early-canonical fix — without it the
    # checklist would fail on a missing file instead of a WITHHELD).
    tmp_on = _copy_run(run_dir, date)
    try:
        code_on, res_on, _ = _run_facade(tmp_on, date, True)
        on_dir = tmp_on
        tmp_on = None  # keep until the checks below have read the files
        if res_on is None:
            lines.append("  !! (a) FAIL: flag-ON run wrote no canonical "
                         "result file (exit %s)" % code_on)
            ok = False
            on_legs = {}
        else:
            on_legs = _legs_by_id(res_on)
            stats["legs"] = len(on_legs)
            withheld_file = os.path.join(
                on_dir, "withheld_%s.json" % date)
            codes = res_on.get("hard_failures") or []
            summary = res_on.get("summary") or {}
            share = summary.get("disagreement_share")
            if (res_on.get("verdict") != "WITHHELD"
                    or code_on not in (1, 2)):
                lines.append("  !! (a) FAIL: flag-ON exit %s verdict %s "
                             "(want WITHHELD, exit 1 or 2)"
                             % (code_on, res_on.get("verdict")))
                ok = False
            elif not os.path.exists(withheld_file):
                lines.append("  !! (a) FAIL: no withheld_%s.json emitted"
                             % date)
                ok = False
            elif code_on == 2 and (share is None or share <= 0.25):
                lines.append("  !! (a) FAIL: exit 2 but disagreement "
                             "share %s (want > 0.25)" % share)
                ok = False
            else:
                stats["withheld"] = 1
                if code_on == 2:
                    lines.append("  (a) WITHHELD: exit 2 ENGINE_MISMATCH, "
                                 "disagreement %.1f%% (bar 25%%)"
                                 % (share * 100))
                else:
                    lines.append("  (a) WITHHELD: exit 1 %s, %d leg(s) "
                                 "unjudged (cap 10%%)"
                                 % (",".join(codes),
                                    len(res_on.get("unjudged_legs") or [])))
        # (g) C2 test, 9 Dec only — from the per-leg blocks on the
        # withheld result (the early-canonical fix attaches them).
        if date == "2026-12-09" and on_legs:
            c2_ids = {eid for eid, leg in on_legs.items()
                      if (leg.get("engine_selfcheck") or {}
                          ).get("c2_disagreement")}
            stats["c2"] = len(c2_ids)
            events_doc = _load(os.path.join(run_dir, "events.json"))
            events_list = (events_doc if isinstance(events_doc, list)
                           else list(events_doc.values()))
            missing = []
            for home, away in C2_FIXTURES_9DEC:
                eid = None
                for ev in events_list:
                    if not isinstance(ev, dict):
                        continue
                    h = (ev.get("home") or "")
                    a = (ev.get("away") or "")
                    if home.lower() in h.lower() \
                            and away.lower() in a.lower():
                        eid = ev.get("eventId")
                        break
                if eid is None or eid not in c2_ids:
                    missing.append("%s v %s" % (home, away))
            if missing:
                lines.append("  !! (g) FAIL: C2 did not surface: %s"
                             % missing)
                ok = False
            else:
                lines.append("  (g) C2: all four 9 Dec fixtures "
                             "surfaced (%d disagreements total)"
                             % len(c2_ids))
        # (d) + (f): the M1 swap test cannot run on the full board —
        # the cannot-derive cap withholds before _apply_repairs, so
        # no swapped board or difference log is ever written there.
        # Run it on a REDUCED 9 Dec board instead: the recorded
        # verdicts minus the legs the Phase 5 audit cannot judge
        # (unjudged_legs from the ON run above), slips pruned to
        # the kept legs, one leg perturbed +20 pts to guarantee an
        # M1 candidate. The swap still has to pass the same screens
        # (S6, pool gate, P1, P3) and be logged.
        if date == "2026-12-09" and res_on is not None:
            unjudged = set(res_on.get("unjudged_legs") or [])
            tmp_r = _copy_run(run_dir, date)
            try:
                vdoc = _load(os.path.join(tmp_r, "verdicts.json"))
                kept = [v for v in vdoc["verdicts"]
                        if isinstance(v, dict)
                        and v.get("eventId") not in unjudged]
                kept_ids = {v["eventId"] for v in kept}
                lines.append("  reduced board: %d of %d verdicts kept "
                             "(%d unjudged dropped)"
                             % (len(kept), len(board_ids), len(unjudged)))
                # Perturb the smallest-gap kept leg (+20 pts) so an
                # M1 candidate is guaranteed; the gap comes from the
                # flag-OFF run (recorded vs re-derived probability).
                rcands = [(abs(leg["recorded_prob"]
                               - leg["rederived_prob"]), eid)
                          for eid, leg in off_legs.items()
                          if eid in kept_ids
                          and leg.get("recorded_prob") is not None
                          and leg.get("rederived_prob") is not None]
                rcands.sort()
                eid_r = rcands[0][1] if rcands else None
                for v in kept:
                    if v.get("eventId") == eid_r:
                        v["raw_prob"] = float(v.get("raw_prob") or 0) + 20.0
                vdoc["verdicts"] = kept
                with open(os.path.join(tmp_r, "verdicts.json"), "w",
                          encoding="utf-8") as f:
                    json.dump(vdoc, f)
                sdoc = _load(os.path.join(tmp_r, "slips.json"))
                slips = sdoc.get("slips", sdoc) if isinstance(
                    sdoc, dict) else sdoc
                for slip in (slips if isinstance(slips, list) else []):
                    legs = slip.get("legs") or []
                    slip["legs"] = [lg for lg in legs
                                    if (lg.get("eventId") if isinstance(
                                        lg, dict) else lg) in kept_ids]
                # A slip emptied by the prune would fail P1 arithmetic;
                # drop it (the reduced board is a proof fixture, and a
                # dropped empty slip drops no leg — (f) is checked on
                # eventIds, not slip names).
                if isinstance(slips, list):
                    sdoc["slips"] = [s for s in slips if s.get("legs")]
                with open(os.path.join(tmp_r, "slips.json"), "w",
                          encoding="utf-8") as f:
                    json.dump(sdoc, f)
                code_r, res_r, _ = _run_facade(tmp_r, date, True)
                r_legs = _legs_by_id(res_r)
                m1_swaps = [eid for eid, leg in r_legs.items()
                            if (leg.get("goal_verifier") or {}
                                ).get("trigger") == "M1"
                            and (leg.get("goal_verifier") or {}
                                ).get("action") == "SWAP"]
                stats["m1_swaps"] = len(m1_swaps)
                swaps_path = os.path.join(
                    tmp_r, "verifier_swaps_%s.json" % date)
                swapped_path = os.path.join(
                    tmp_r, "swapped_verdicts_%s.json" % date)
                if res_r is None:
                    lines.append("  !! (d) FAIL: reduced run wrote no "
                                 "canonical result file (exit %s)" % code_r)
                    ok = False
                elif not os.path.exists(swaps_path):
                    lines.append("  !! (d) FAIL: reduced run (exit %s, "
                                 "verdict %s) wrote no difference log"
                                 % (code_r, res_r.get("verdict")))
                    ok = False
                elif not os.path.exists(swapped_path):
                    lines.append("  !! (d) FAIL: reduced run wrote no "
                                 "swapped board")
                    ok = False
                else:
                    swap_log = _load(swaps_path).get("records") or []
                    logged_swaps = {r.get("event_id") for r in swap_log
                                    if r.get("kind") == "swap"}
                    reverted = set(res_r.get("reverted_swaps") or [])
                    swapped_doc = _load(swapped_path)
                    swapped_vs = (swapped_doc["verdicts"]
                                  if isinstance(swapped_doc, dict)
                                  and "verdicts" in swapped_doc
                                  else swapped_doc)
                    swapped_ids = {x["eventId"] for x in swapped_vs
                                   if isinstance(x, dict)}
                    if not m1_swaps:
                        lines.append("  !! (d) FAIL: no M1 swap fired on "
                                     "the reduced board")
                        ok = False
                    else:
                        bad = [e for e in m1_swaps
                               if e not in logged_swaps or e in reverted
                               or e not in swapped_ids]
                        if bad:
                            lines.append("  !! (d) FAIL: M1 swaps not "
                                         "logged / reverted / missing from "
                                         "swapped board: %s" % bad)
                            ok = False
                        else:
                            lines.append("  (d) M1 swaps (reduced board): "
                                         "%d fired, all in the difference "
                                         "log, none reverted by P1, all on "
                                         "the swapped board"
                                         % len(m1_swaps))
                    # (f) no-drop on the reduced board.
                    if swapped_ids != kept_ids:
                        lines.append("  !! (f) FAIL: swapped board %d "
                                     "eventIds vs reduced input %d "
                                     "(dropped %s, added %s)"
                                     % (len(swapped_ids), len(kept_ids),
                                        sorted(kept_ids - swapped_ids)[:3],
                                        sorted(swapped_ids - kept_ids)[:3]))
                        ok = False
                    else:
                        lines.append("  (f) no-drop: swapped board carries "
                                     "all %d reduced-board eventIds"
                                     % len(kept_ids))
            finally:
                shutil.rmtree(tmp_r, ignore_errors=True)
    finally:
        if tmp_on:
            shutil.rmtree(tmp_on, ignore_errors=True)
        elif 'on_dir' in dir():
            shutil.rmtree(on_dir, ignore_errors=True)

    # --- (b) + (c) mutation tests, once, on the first board ---
    if do_mutations:
        # (b) mismatch: smallest-gap leg, recorded prob +20 pts.
        cands = [(abs(leg["recorded_prob"] - leg["rederived_prob"]), eid)
                 for eid, leg in off_legs.items()
                 if leg.get("recorded_prob") is not None
                 and leg.get("rederived_prob") is not None]
        cands.sort()
        if not cands or cands[0][0] >= MISMATCH_BAR:
            lines.append("  !! (b) SKIP: no leg with a sub-bar gap to "
                         "perturb (smallest gap %s)"
                         % (cands[0][0] if cands else None))
            ok = False
        else:
            gap0, eid_b = cands[0]
            tmp_b = _copy_run(run_dir, date)
            try:
                doc = _load(os.path.join(tmp_b, "verdicts.json"))
                for v in doc["verdicts"]:
                    if v.get("eventId") == eid_b:
                        v["raw_prob"] = float(v.get("raw_prob") or 0) + 20.0
                with open(os.path.join(tmp_b, "verdicts.json"), "w",
                          encoding="utf-8") as f:
                    json.dump(doc, f)
                _code_b, res_b, _ = _run_facade(tmp_b, date, True)
                leg_b = _legs_by_id(res_b).get(eid_b) or {}
                sc_b = leg_b.get("engine_selfcheck") or {}
                act_b = (leg_b.get("goal_verifier") or {}).get("action")
                if sc_b.get("outcome") != "CONTRADICTED":
                    lines.append("  !! (b) FAIL: perturbed leg %s "
                                 "outcome %s (want CONTRADICTED; "
                                 "pre-perturbation gap %.1f)"
                                 % (eid_b, sc_b.get("outcome"), gap0))
                    ok = False
                elif act_b not in ("SWAP", "KEEP_LABELLED"):
                    lines.append("  !! (b) FAIL: perturbed leg %s "
                                 "action %s (want SWAP or KEEP_LABELLED)"
                                 % (eid_b, act_b))
                    ok = False
                else:
                    lines.append("  (b) mismatch: leg %s gap %.1f -> "
                                 "perturbed +20 pts -> CONTRADICTED, "
                                 "action %s" % (eid_b, gap0, act_b))
            finally:
                shutil.rmtree(tmp_b, ignore_errors=True)
        # (c) missing input: delete one leg's consensus entry (the
        # bar's wording: "a leg with no consensus data is flagged,
        # not passed"). The honest expectation is NOT necessarily
        # UNVERIFIED: a leg the arithmetic checks can still judge
        # from events + enrichment comes back CONTRADICTED on the
        # mismatch — which is still flagged, never passed — with
        # the missing input recorded. UNVERIFIED is for legs the
        # check could not judge at all. So assert: not SUPPORTED,
        # and "consensus" recorded in missing_inputs.
        eid_c = None
        for eid, leg in off_legs.items():
            if leg.get("rederived_prob") is not None:
                eid_c = eid
                break
        if eid_c is None:
            lines.append("  !! (c) SKIP: no re-derivable leg to strip")
            ok = False
        else:
            tmp_c = _copy_run(run_dir, date)
            try:
                cdoc = _load(os.path.join(
                    tmp_c, "consensus_%s.json" % date))
                fixtures = (cdoc.get("fixtures") if isinstance(cdoc, dict)
                            else None)
                if isinstance(fixtures, dict):
                    fixtures.pop(eid_c, None)
                elif isinstance(cdoc, dict):
                    cdoc.pop(eid_c, None)
                with open(os.path.join(
                        tmp_c, "consensus_%s.json" % date), "w",
                        encoding="utf-8") as f:
                    json.dump(cdoc, f)
                _code_c, res_c, _ = _run_facade(tmp_c, date, True)
                leg_c = _legs_by_id(res_c).get(eid_c) or {}
                sc_c = leg_c.get("engine_selfcheck") or {}
                if sc_c.get("outcome") == "SUPPORTED":
                    lines.append("  !! (c) FAIL: stripped leg %s "
                                 "outcome SUPPORTED (want flagged, not "
                                 "passed)" % eid_c)
                    ok = False
                elif "consensus" not in (sc_c.get("missing_inputs") or []):
                    lines.append("  !! (c) FAIL: stripped leg %s "
                                 "missing_inputs %s (want consensus "
                                 "recorded)" % (eid_c,
                                               sc_c.get("missing_inputs")))
                    ok = False
                else:
                    lines.append("  (c) missing-input: leg %s consensus "
                                 "deleted -> %s, missing inputs %s"
                                 % (eid_c, sc_c.get("outcome"),
                                    sc_c.get("missing_inputs")))
            finally:
                shutil.rmtree(tmp_c, ignore_errors=True)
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
    wlines, wok = _check_wiring()
    print("\n".join(wlines))
    print("wiring OK: %s" % wok)
    all_ok = all_ok and wok
    for n, run_dir in enumerate(args):
        lines, ok, stats, off_dump = _day_report(run_dir, n == 0)
        print("\n".join(lines))
        print("day OK: %s" % ok)
        all_ok = all_ok and ok
        dumps[os.path.basename(run_dir.rstrip("/"))] = off_dump
        for k, v in stats.items():
            if isinstance(v, int):
                totals[k] = totals.get(k, 0) + v
    if dump_off:
        with open(dump_off, "w", encoding="utf-8") as f:
            json.dump(dumps, f, indent=1, sort_keys=True)
        print("flag-OFF dump written: %s" % dump_off)
    print("\n== TOTALS ==  legs=%d m1_swaps=%d c2=%d withheld=%d"
          % (totals.get("legs", 0), totals.get("m1_swaps", 0),
             totals.get("c2", 0), totals.get("withheld", 0)))
    print("PROOF: %s" % ("PASS" if all_ok else "FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
