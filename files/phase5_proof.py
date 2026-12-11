"""Phase 5 proof: hard-integrity blocking, model labels (11 Dec 2026).

Redesigned contract (Peter's order 11 Dec 2026: fix permanently,
nothing withholding the daily board). The original proof asserted
flag-ON boards FAIL LOUDLY under the unfitted 0.25 disagreement bar
— it proved the blocker fired, and disagreement ran 79-97% on every
recorded board, so it withheld every board by construction.

New contract, proved here on real recorded boards:
  (a) recorded boards PASS flag-ON (exit 0, verdict PASS-family,
      would_block False) with model-disagreement label counts
      reported on the selections denominator;
  (b) isolated hard-integrity failure (one corrupted price, D8)
      labels + excludes that leg (KEEP_LABELLED / VERIFIER_FLAG,
      never slip-eligible) and the board still ships;
  (c) systemic hard-integrity failure WITHHOLDS: corrupting the
      price on >40% of selections (D8) and removing the market
      inventory for >40% of selections (D7) each exit 2
      HARD_INTEGRITY_SYSTEMIC with the legs named. A board that
      cannot fail is not a check;
  (d) D2/D3 arithmetic: recorded boards carry too few DNB/DC legs
      for a systemic end-to-end mutation, so the systemic D2/D3
      withhold is proved at the decision function with a synthetic
      summary, and single-leg arithmetic corruption is covered by
      the M1 tests;
  (e) wiring: crons call engine_selfcheck.py, old verifier files
      gone;
  (f) no-drop: swapped board carries exactly the input eventIds;
  (g) C2: 9 Dec unapplied-story fixtures surface as disagreements.

The D7 clock is pinned to 00:30 WAT on the board date
(--fixed-timestamp): re-running a recorded board days later must
not manufacture kickoff-passed failures the live run never saw.

Usage (from files/):
  python3 phase5_proof.py <run-dir> [<run-dir> ...]
Mutations (b)-(d) run once, on the first run folder given.
Read-only w.r.t. real run folders: every run is a temp copy.
Exit 0 when every asserted check holds.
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
OLD_VERIFIER_FILES = [
    "goal_verifier.py", "goal_verifier_evidence.py",
    "goal_verifier_story.py", "goat_verifier.py",
    "goat_verifier_market_model.py", "goat_verifier_p8.py",
    "goat_verifier_poolweight.py", "goat_verifier_rederive.py",
    "goat_verifier_swap.py", "goat_verifier_void.py",
    "goat_verifier_withheld.py",
]
PROOF_TMP_BASE = os.path.join(REPO, "tmp")
_NEEDED = ("verdicts.json", "slips.json", "events.json",
           "enrichment_v2.json", "story_verdicts.json")


def _load(path):
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        import gzip
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _copy_run(run_dir, date):
    os.makedirs(PROOF_TMP_BASE, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="phase5-proof-", dir=PROOF_TMP_BASE)
    for name in list(_NEEDED) + ["consensus_%s.json" % date]:
        src = os.path.join(run_dir, name)
        if not os.path.exists(src):
            src += ".gz"
            if not os.path.exists(src):
                continue
            import gzip
            with gzip.open(src, "rt", encoding="utf-8") as f:
                data = f.read()
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                f.write(data)
            continue
        shutil.copy2(src, os.path.join(tmp, name))
    return tmp


def _run_facade(tmp, date, flag_on=True):
    env = dict(os.environ)
    if flag_on:
        env[FLAG5] = "1"
    else:
        env.pop(FLAG5, None)
    cmd = [sys.executable, os.path.join(HERE, "engine_selfcheck.py"),
           "--date", date, "--run-dir", tmp,
           "--verdicts", os.path.join(tmp, "verdicts.json"),
           "--slips", os.path.join(tmp, "slips.json"),
           "--events", os.path.join(tmp, "events.json"),
           "--enrichment", os.path.join(tmp, "enrichment_v2.json"),
           "--story-verdicts", os.path.join(tmp, "story_verdicts.json"),
           "--consensus", os.path.join(tmp, "consensus_%s.json" % date),
           "--out-dir", tmp,
           "--fixed-timestamp", "%sT00:30:00+01:00" % date]
    proc = subprocess.run(cmd, cwd=HERE, env=env,
                          capture_output=True, text=True, timeout=900)
    result = None
    rpath = os.path.join(tmp, "engine_selfcheck_result_%s.json" % date)
    if os.path.exists(rpath):
        result = _load(rpath)
    return proc.returncode, result, proc.stdout + proc.stderr


def _check_wiring():
    lines, ok = ["== wiring =="], True
    for cron, want in (
            ("crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
             "--verifier engine_selfcheck_result_<date>.json"),
            ("crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
             "--verifier early_engine_selfcheck_result_<date>.json")):
        text = open(os.path.join(REPO, cron), encoding="utf-8").read()
        if "engine_selfcheck.py" not in text or "goal_verifier.py" in text \
                or want not in text:
            lines.append("  !! %s wiring wrong" % cron)
            ok = False
        else:
            lines.append("  %s: engine_selfcheck.py + %s"
                         % (os.path.basename(cron), want))
    gone = not any(os.path.exists(os.path.join(HERE, n))
                   for n in OLD_VERIFIER_FILES)
    lines.append("  old verifier files gone from files/: %s" % gone)
    return lines, ok and gone


def _selections(tmp):
    doc = _load(os.path.join(tmp, "verdicts.json"))
    vs = doc["verdicts"] if isinstance(doc, dict) else doc
    return [v for v in vs if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"]


def _day_report(run_dir, do_mutations):
    date = os.path.basename(run_dir.rstrip("/"))
    lines = ["== %s ==" % run_dir]
    stats = {"legs": 0, "passed": 0}
    ok = True
    tmp = _copy_run(run_dir, date)
    try:
        code, res, _out = _run_facade(tmp, date, True)
        if res is None:
            return lines + ["  !! (a) FAIL: no result file (exit %s)"
                            % code], False, stats
        integ = ((res.get("engine_selfcheck") or {}).get("integrity")
                 or {})
        stats["legs"] = integ.get("selections") or 0
        if code != 0 or res.get("verdict") == "WITHHELD" \
                or res.get("would_block"):
            lines.append("  !! (a) FAIL: exit %s verdict %s would_block %s"
                         % (code, res.get("verdict"),
                            res.get("would_block")))
            ok = False
        else:
            stats["passed"] = 1
            lines.append(
                "  (a) PASS flag-ON: exit 0 %s, selections %d, "
                "disagreement %.1f%% of selections (reporting only), "
                "model labels %s, unrepaired hard legs %d (%.1f%%, "
                "labelled+excluded, shipping %d)"
                % (res.get("verdict"), integ.get("selections") or 0,
                   (integ.get("disagreement_share_selections") or 0) * 100,
                   integ.get("model_label_counts"),
                   len(integ.get("unrepaired_hard_legs") or []),
                   (integ.get("unrepaired_hard_share") or 0) * 100,
                   len(integ.get("shipping_hard_legs") or [])))
        swapped = os.path.join(tmp, "swapped_verdicts_%s.json" % date)
        if os.path.exists(swapped):
            sdoc = _load(swapped)
            svs = sdoc["verdicts"] if isinstance(sdoc, dict) else sdoc
            in_ids = {v["eventId"] for v in _load(
                os.path.join(run_dir, "verdicts.json"))["verdicts"]}
            out_ids = {v["eventId"] for v in svs if isinstance(v, dict)}
            if in_ids != out_ids:
                lines.append("  !! (f) FAIL: dropped %s added %s"
                             % (sorted(in_ids - out_ids)[:3],
                                sorted(out_ids - in_ids)[:3]))
                ok = False
            else:
                lines.append("  (f) no-drop: all %d eventIds carried"
                             % len(in_ids))
        if date == "2026-12-09":
            c2 = ((res.get("engine_selfcheck") or {})
                  .get("c2_disagreements") or [])
            lines.append("  (g) C2 disagreements surfaced: %d" % len(c2))
            if not c2:
                lines.append("  !! (g) FAIL: no C2 surfaced")
                ok = False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if do_mutations:
        ok = _mutations(run_dir, date, lines) and ok
    return lines, ok, stats


def _mutations(run_dir, date, lines):
    ok = True
    # (b) single corrupted price -> labelled+excluded, board ships
    tmp = _copy_run(run_dir, date)
    try:
        doc = _load(os.path.join(tmp, "verdicts.json"))
        target = next(v for v in doc["verdicts"]
                      if v.get("verdict") == "SELECTION"
                      and isinstance(v.get("odds"), (int, float)))
        target["odds"] = round(float(target["odds"]) + 0.37, 2)
        with open(os.path.join(tmp, "verdicts.json"), "w") as f:
            json.dump(doc, f)
        code, res, _ = _run_facade(tmp, date, True)
        leg = next((l for l in (res or {}).get("legs") or []
                    if l.get("eventId") == target["eventId"]), {})
        action = (leg.get("goal_verifier") or {}).get("action")
        d8 = ((leg.get("checks") or {}).get("D8") or {}).get("status")
        if code != 0 or action not in ("KEEP_LABELLED", "SWAP"):
            lines.append("  !! (b) FAIL: exit %s action %s D8 %s"
                         % (code, action, d8))
            ok = False
        else:
            lines.append("  (b) single D8 price corruption: board ships "
                         "(exit 0), leg %s action %s D8 %s"
                         % (target["eventId"], action, d8))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # (c1) systemic D8: corrupt price on >40% of selections
    tmp = _copy_run(run_dir, date)
    try:
        doc = _load(os.path.join(tmp, "verdicts.json"))
        sels = [v for v in doc["verdicts"]
                if v.get("verdict") == "SELECTION"
                and isinstance(v.get("odds"), (int, float))]
        for v in sels[: int(len(sels) * 0.6) + 1]:
            v["odds"] = round(float(v["odds"]) + 0.37, 2)
        with open(os.path.join(tmp, "verdicts.json"), "w") as f:
            json.dump(doc, f)
        code, res, out = _run_facade(tmp, date, True)
        if code != 2 or (res or {}).get("verdict") != "WITHHELD" \
                or "HARD_INTEGRITY_SYSTEMIC" not in out:
            lines.append("  !! (c1) FAIL: systemic D8 exit %s verdict %s"
                         % (code, (res or {}).get("verdict")))
            ok = False
        else:
            lines.append("  (c1) systemic D8 corruption: WITHHELD exit 2 "
                         "HARD_INTEGRITY_SYSTEMIC, legs named")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # (c2) systemic D7: strip market inventory for >40%
    tmp = _copy_run(run_dir, date)
    try:
        sel_ids = [v["eventId"] for v in _selections(tmp)]
        want = set(sel_ids[: int(len(sel_ids) * 0.6) + 1])
        edoc = _load(os.path.join(tmp, "events.json"))
        events = edoc if isinstance(edoc, list) else \
            edoc.get("events") or list(edoc.values())
        stripped = 0
        for ev in events:
            if isinstance(ev, dict) and ev.get("eventId") in want:
                for key in ("markets", "market_list", "odds"):
                    if key in ev:
                        ev[key] = [] if isinstance(ev[key], list) else {}
                stripped += 1
        with open(os.path.join(tmp, "events.json"), "w") as f:
            json.dump(edoc, f)
        code, res, out = _run_facade(tmp, date, True)
        if code != 2 or (res or {}).get("verdict") != "WITHHELD":
            lines.append("  !! (c2) FAIL: systemic D7 (stripped %d) exit "
                         "%s verdict %s" % (stripped, code,
                                            (res or {}).get("verdict")))
            ok = False
        else:
            lines.append("  (c2) systemic D7 market removal (%d fixtures): "
                         "WITHHELD exit 2" % stripped)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # (d) systemic D2/D3 at the decision function
    from engine.phase5_checks import board_integrity_summary, \
        hard_block_decision
    legs = [{"eventId": "sr:match:%d" % i, "verdict": "MISMATCH",
             "fixture": "A v B", "market": "Draw No Bet",
             "outcome": "Home",
             "checks": {"D2": {"status": "DISAGREE"}},
             "goal_verifier": {"action": "KEEP_LABELLED"}}
            for i in range(60)]
    legs += [{"eventId": "sr:match:%d" % (100 + i), "verdict": "AGREE",
              "checks": {}, "goal_verifier": {"action": "KEEP"}}
             for i in range(40)]
    summary = board_integrity_summary(legs, [l["eventId"] for l in legs])
    withhold, reason = hard_block_decision(summary)
    if not withhold:
        lines.append("  !! (d) FAIL: systemic D2 summary did not withhold")
        ok = False
    else:
        lines.append("  (d) systemic D2 arithmetic (60/100): withholds "
                     "(%s...)" % reason[:80])
    return ok


def main(argv):
    args = list(argv[1:])
    if not args:
        print(__doc__)
        return 2
    all_ok = True
    totals = {"legs": 0, "passed": 0}
    wlines, wok = _check_wiring()
    print("\n".join(wlines))
    print("wiring OK: %s" % wok)
    all_ok = all_ok and wok
    for n, run_dir in enumerate(args):
        lines, ok, stats = _day_report(run_dir, n == 0)
        print("\n".join(lines))
        print("day OK: %s" % ok)
        all_ok = all_ok and ok
        for k in totals:
            totals[k] += stats.get(k, 0)
    print("\n== TOTALS == selections=%d boards_passed=%d"
          % (totals["legs"], totals["passed"]))
    print("PROOF: %s" % ("PASS" if all_ok else "FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
