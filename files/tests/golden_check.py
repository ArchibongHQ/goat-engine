#!/usr/bin/env python3
"""NE13 golden check: re-run the four patched batch drivers in a scratch
run directory (inputs symlinked read-only from the 2 Dec run folder;
nothing in the live run folder or live pipeline is written), then run
NE6's merge fix-9 check (goat_merge._best_pick, imported from the NE6
staging dir) on every emitted verdict.

Also verifies the recorded scores are the drivers' own score() outputs:
  * the selected family's combined_score == the verdict's combined_score
    (the driver's score() output for the pick), exactly, on every
    SELECTION verdict;
  * every non-selected family's combined_score == its MAX-EDGE
    PICK-ELIGIBLE line's combined score — pick-eligible (FIX_PLAN
    §2(b)+(e), D-c/C1, landed 5 Dec 2026) = raw_prob >= 50%,
    non-Under-direction (rule 17), not an OR-market "No"; in_set is a
    LABEL now, not eligibility. The representative line is the max-EDGE
    line, so the recorded score is THAT line's combined score — not
    necessarily the max combined score in the pool. The early driver is
    the exception: it records the max combined over its in-set
    candidates (it creates no Under-direction candidates), so its
    oracle uses in_set with the driver's label->family map.
  * 0.0 exactly when the family has no pick-eligible line (early:
    no in-set line).

Family-score definition (NE13, see family_scores_method.md): the
selected family records the pick's own score; every other family records
its best eligible line's score. Recording the max over ALL lines instead
flags the pick as outscored by never-selectable lines (out-of-set
near-certainties at 1.01-1.04 — 19/28 such false flags on batch 6).

Usage: python3 golden_check.py [--no-rerun]
  --no-rerun re-checks the outputs already in the scratch dir.
Writes golden_report.json next to this script. Exit 0 iff every driver
finishes, the fix-9 check passes (zero problems) on every SELECTION
verdict, and every recorded score matches the driver's own scoring.
"""
import hashlib
import json
import os
import subprocess
import sys

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # INTEGRATION: drivers live at the tree root, not tests/
NE6 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # INTEGRATION: goat_merge.py is at the tree root
RUN2 = "/home/hatch/workspace/daily-runs/2026-12-02"
SCRATCH = os.environ.get(
    "NE13_SCRATCH", "/home/hatch/workspace/scratch/neural-engine/ne13-family-scores")
RUN = os.path.join(SCRATCH, "run")
TMP = os.path.join(SCRATCH, "tmp")

CANONICAL = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
             "handicap_3way", "totals", "team_totals", "btts",
             "both_halves", "halves", "result_and_totals", "goal_bounds",
             "to_qualify", "corners", "second_half_goals",
             "excluded_number_of_goals", "asian_totals",
             "anytime_goalscorer", "shots_on_target", "draw_or_btts",
             "clean_sheet", "cards_shots_fouls_offsides"]
# Phase 1 (10 Dec 2026): the 22-key union — 21 whitelist keys (the
# 16 F-226 keys plus anytime_goalscorer, shots_on_target,
# draw_or_btts, asian_totals and clean_sheet) + the ONE
# cut family (cards_shots_fouls_offsides), which all four drivers
# now record as evaluated-not-selected (F-228 ruling). Cut still
# means never priced and never selected.
# D-27 (10 Dec 2026): 22 keys — clean_sheet joins the whitelist, so
# the union is 21 whitelist keys + the ONE cut family.

DRIVERS = [
    # NOTE (NE13, 2 Dec): the early driver is listed LAST because NE1's
    # v4 calibrated_ev_edge() raises (discounted win probability <= 0)
    # on a DNB Away candidate (p_win=0.15, discount=18pts) and the driver
    # cannot finish on the 2 Dec inputs — see PATCH_NOTES.md "Open
    # defect: v4 crash in the early driver". The other three drivers are
    # checked first so their results stand on their own.
    ("batch_6", "analyze_batch6.py", "analysis_results/batch_6.json"),
    ("batch_4", "analyse_batch4.py", "analysis_results/batch_4.json"),
    ("batch_5", "build_batch5.py", "analysis_results/batch_5.json"),
    ("early", "build_early_analysis.py", "early_analysis.json"),
]

# Inputs each driver reads from the run folder (symlinked, never copied:
# events.json alone is 186MB).
LINKS = [
    "analysis_batches/batch_4.json",
    "analysis_batches/batch_5.json",
    "analysis_batches/batch_6.json",
    "analysis_results/batch_6_packets.json",
    "events.json",
    "enrichment_v2.json",
    "football_data.json",
    "msport_comparison.json",
    "coverage.json",
    "early_events.json",
]


def setup_scratch():
    for sub in ("analysis_batches", "analysis_results"):
        os.makedirs(os.path.join(RUN, sub), exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    for rel in LINKS:
        dst = os.path.join(RUN, rel)
        src = os.path.join(RUN2, rel)
        if os.path.islink(dst) and not os.path.exists(dst):
            os.unlink(dst)
        if os.path.lexists(dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(src):
            os.symlink(src, dst)
        elif os.path.exists(src + ".gz"):
            # Archived run: plain name was replaced by .gz sibling.
            import gzip
            import shutil as _shutil
            with gzip.open(src + ".gz", "rb") as fin, open(dst, "wb") as fout:
                _shutil.copyfileobj(fin, fout)
        else:
            os.symlink(src, dst)
    # The instrumented copies run from TMP and need the staged scorer.
    # NE31: refresh the staged scorer from the live file on EVERY run.
    # It used to copy only when TMP/goat_scoring.py did not exist, so
    # the staged copy froze at first-copy time and went stale: after
    # NE28 added the `thin` parameter to confidence_from_raw, the
    # regenerated instrumented drivers (which track live) called it with
    # thin=... against the pre-NE28 staged scorer and the suite failed
    # with TypeError. The staged scorer must track live, exactly like
    # the instrumented drivers do.
    staged_gs = os.path.join(STAGE, "goat_scoring.py")
    tmp_gs = os.path.join(TMP, "goat_scoring.py")
    import shutil
    shutil.copyfile(staged_gs, tmp_gs)
    # F-225: same for goat_pricing — the instrumented batch_4/5 copies
    # import it from their own dir (TMP wins over the hardcoded live
    # path), and the F-225 branch added resolve_blended_lambdas, which
    # the live goat_pricing.py does not have yet. Without this copy the
    # instrumented driver dies with AttributeError and the suite aborts
    # (see the SystemExit note in instrument_and_run).
    staged_gp = os.path.join(STAGE, "goat_pricing.py")
    tmp_gp = os.path.join(TMP, "goat_pricing.py")
    shutil.copyfile(staged_gp, tmp_gp)
    # F9: same for draw_rule — the F9 branch adds `import draw_rule`
    # to batches 1-6, and the instrumented batch_4/5 copies import it
    # from their own dir (TMP). Without this copy the instrumented
    # driver dies with ModuleNotFoundError and the whole ne13 module
    # errors in setUpModule (17 tests never run). NOTE: any future
    # driver import must be staged here too — this list is a silent
    # tripwire (NE31, F-225, F9).
    staged_dr = os.path.join(STAGE, "draw_rule.py")
    tmp_dr = os.path.join(TMP, "draw_rule.py")
    shutil.copyfile(staged_dr, tmp_dr)
    # F6: same for independent_lambda — the F6 branch adds
    # `import independent_lambda` to batches 1-6, and the instrumented
    # batch_4/5 copies import it from their own dir (TMP). Without
    # this copy the instrumented driver dies with ModuleNotFoundError
    # and the whole ne13 module errors in setUpModule (17 tests never
    # run). independent_lambda loads its fitted tables lazily via a
    # __file__-relative path, so the tables must be staged at
    # TMP/data/f6_tables.json too.
    staged_il = os.path.join(STAGE, "independent_lambda.py")
    tmp_il = os.path.join(TMP, "independent_lambda.py")
    shutil.copyfile(staged_il, tmp_il)
    # Hard gate fixture and owner closure: every batch driver
    # now fails closed without a ready AI Mode enrichment
    # record in the run folder, so the scratch run carries the
    # positive ready fixture for the 2 Dec board. The
    # instrumented copies run from TMP, so the owner closure
    # stages beside them too, exactly like the scorer copies
    # above, or they import a stale owner from elsewhere. The
    # gate itself is unchanged.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from hard_gate_fixture import write_ready_gate
    write_ready_gate(RUN, board_date="2026-12-02",
                     generation_id="gen1")
    for _owner_name in ("aimode_enrichment_owner.py",
                        "aimode_owner_caller.py",
                        "aimode_owner_pipeline.py",
                        "aimode_acquisition_owner.py",
                        "aimode_cloud_dispatch.py"):
        shutil.copyfile(os.path.join(STAGE, _owner_name),
                        os.path.join(TMP, _owner_name))
    staged_il_tables = os.path.join(STAGE, "data", "f6_tables.json")
    tmp_il_tables = os.path.join(TMP, "data", "f6_tables.json")
    os.makedirs(os.path.dirname(tmp_il_tables), exist_ok=True)
    shutil.copyfile(staged_il_tables, tmp_il_tables)


def _run(script_path, cwd):
    env = dict(os.environ, GOAT_RUN_DIR=RUN, TMPDIR=TMP)
    proc = subprocess.run(
        [sys.executable, script_path],
        capture_output=True, text=True, cwd=cwd, env=env, timeout=900)
    tail = "\n".join((proc.stdout or "").splitlines()[-3:])
    print(f"[{os.path.basename(script_path)}] rc={proc.returncode} :: {tail}")
    if proc.returncode != 0:
        print(proc.stdout[-2000:])
        print(proc.stderr[-2000:], file=sys.stderr)
    return proc.returncode


def run_drivers():
    """Run every patched driver in scratch. A driver failure is recorded
    (not fatal): the report must still show the drivers that did run."""
    status = {}
    for name, script, _out in DRIVERS:
        status[name] = _run(os.path.join(STAGE, script), STAGE)
    return status


def _hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def instrument_and_run(name, script, dump_name):
    """Batches 4/5 emit no candidate dump: run a scratch copy with dump
    code injected (verdict logic untouched) and return the dump. The
    copy's verdict output must be byte-identical to the staged driver's
    (hash-checked) — the instrumentation changes nothing else.
    NOTE (story-wiring branch, 8 Dec 2026): the staged drivers now
    persist their own batch_N_candidates.json in the merge shape
    ({eid: {"model", "cands"}}) AFTER the injected DIAG dump runs, so
    the file read back here is the branch's dump, not the DIAG dump.
    That is fine — eligible_best normalises both shapes (see
    _normalise_cands) — and the injected dump stays as a fallback for
    a driver that ever stops persisting candidates."""
    src = open(os.path.join(STAGE, script)).read()
    if name == "batch_4":
        anchor = "    if pick is None:"
        inject = ("    DIAG_CANDS[eid] = [{\"family\": c[\"family\"], "
                  "\"in_set\": c[\"in_set\"], \"total\": c[\"score\"][\"total\"], "
                  "\"not_lose\": c[\"not_lose\"], \"market_name\": c.get(\"market_name\"), "
                  "\"outcome\": c.get(\"outcome\"), \"value_edge\": c[\"score\"][\"value_edge\"]} "
                  "for c in scored]\n")
        assert anchor in src, "batch_4 anchor moved — instrumentation stale"
        src = src.replace(anchor, inject + anchor, 1)
        src = src.replace("verdicts = []",
                          "DIAG_CANDS = {}\nverdicts = []", 1)
        out_anchor = 'out = {"batch": 4, "verdicts": verdicts}'
        dump = ("json.dump(DIAG_CANDS, open(os.path.join(BASE, "
                "\"analysis_results\", \"batch_4_candidates.json\"), \"w\"), indent=1)\n")
        assert out_anchor in src, "batch_4 out anchor moved"
        src = src.replace(out_anchor, dump + out_anchor, 1)
    elif name == "batch_5":
        anchor = ('        pick_c, orig_under, scored, data, tier, decision = '
                  'pick(eid, M, cands)')
        inject = ("\n        DIAG_CANDS[eid] = [{\"family\": c[\"family\"], "
                  "\"in_set\": c[\"in_set\"], \"direction\": c[\"direction\"], "
                  "\"combined_score\": c[\"combined_score\"], \"raw_pct\": c[\"raw_pct\"], "
                  "\"market\": c.get(\"market\"), \"outcome\": c.get(\"outcome\"), "
                  "\"value_edge\": c[\"value_edge\"]} for c in scored]")
        assert anchor in src, "batch_5 anchor moved — instrumentation stale"
        src = src.replace(anchor, anchor + inject, 1)
        src = src.replace("def main():\n    verdicts = []",
                          "DIAG_CANDS = {}\ndef main():\n    verdicts = []", 1)
        out_anchor = '    out = {"batch": 5, "verdicts": verdicts}'
        dump = ("    json.dump(DIAG_CANDS, open(os.path.join(BASE, "
                "\"analysis_results\", \"batch_5_candidates.json\"), \"w\"), indent=1)\n")
        assert out_anchor in src, "batch_5 out anchor moved"
        src = src.replace(out_anchor, dump + out_anchor, 1)
    else:
        raise ValueError(name)
    copy_path = os.path.join(TMP, "instr_" + script)
    with open(copy_path, "w") as f:
        f.write(src)
    verdict_rel = dict((n, o) for n, _s, o in DRIVERS)[name]
    verdict_path = os.path.join(RUN, verdict_rel)
    before = _hash(verdict_path) if os.path.exists(verdict_path) else None
    rc = _run(copy_path, TMP)
    if rc != 0:
        # AssertionError, not SystemExit: SystemExit is a BaseException,
        # so unittest lets it propagate out of setUpModule and it aborts
        # the whole suite with no summary. A failed instrumented driver
        # must fail one module, not kill the run.
        raise AssertionError(f"instrumented {name} driver failed (rc={rc})")
    after = _hash(verdict_path)
    assert before == after, (f"instrumented {name} changed the verdict "
                             f"output — instrumentation is not neutral")
    with open(os.path.join(RUN, "analysis_results", dump_name)) as f:
        return json.load(f)


def load_outputs():
    out = {}
    for name, _script, rel in DRIVERS:
        path = os.path.join(RUN, rel)
        if not os.path.exists(path):
            print(f"[{name}] no output (driver failed?) — skipped")
            continue
        with open(path) as f:
            out[name] = json.load(f)["verdicts"]
    return out


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# Independent oracle for the early driver's label -> family map.
# Mirrors build_early_analysis.family_of_label EXACTLY (order matters):
# A2 moved 2nd-half total Over lines into their own family
# (second_half_goals), and Excluded lines into
# excluded_number_of_goals. The old oracle mapped "2H " to halves and
# had no Excluded branch: that stale copy was the early driver's 9
# mismatches. Re-synced 16 Dec 2026: Phase 1 (asian_totals,
# draw_or_btts) and D-27 (clean_sheet, half-scoped team totals and
# half 1X2/DC) labels were missing here, so the oracle filed those
# candidates under halves/second_half_goals or no family and the
# exact-score check reported 12 false mismatches on the early board.
# Any disagreement with the driver fails the check.
def oracle_family_of_label(label):
    s = str(label or "")
    if s.startswith("1X2 "):
        return "1x2"
    if s.startswith("DNB "):
        return "draw_no_bet"
    if s.startswith("DC "):
        return "double_chance"
    if s.startswith("AH "):
        return "asian_handicap"
    if s.startswith("BTTS"):
        return "btts"
    if s.startswith("Asian Total Over "):
        return "asian_totals"
    if s.startswith("Draw or BTTS"):
        return "draw_or_btts"
    if s.startswith("Excluded "):
        return "excluded_number_of_goals"
    if s.startswith(("Clean Sheet ", "Win To Nil ", "Or Any Clean Sheet ",
                    "1H Clean Sheet ", "1H Win To Nil ",
                    "2H Clean Sheet ", "2H Win To Nil ")):
        return "clean_sheet"
    if s.startswith(("1H Home Team Total ", "1H Away Team Total ",
                    "2H Home Team Total ", "2H Away Team Total ")):
        return "team_totals"
    if s.startswith(("1H 1X2 ", "2H 1X2 ", "1H DC ")):
        return "halves"
    if s.startswith(("Home Team Total ", "Away Team Total ")):
        return "team_totals"
    if s.startswith("2H "):
        return "second_half_goals"
    if s.startswith("1H "):
        return "halves"
    if s.startswith("Win Either Half"):
        return "halves"
    if s.startswith("Both Halves"):
        return "both_halves"
    if s.startswith("Goal Bounds"):
        return "goal_bounds"
    if s.startswith("Total Corners") or s.endswith("Corners Over 3.5"):
        return "corners"
    if s.startswith("Over "):
        return "totals"
    return None


def _normalise_cands(name, cands):
    """One fixture's candidate dump in EITHER persisted shape.

    The NE13 oracle was written against the flat shape
    ({eid: [candidate dicts]}) that instrument_and_run's DIAG dump
    writes. The story-wiring branch persists the same candidates in
    the merge shape ({eid: {"model": {...}, "cands": [...]}}) and its
    own _write_candidates runs AFTER the injected DIAG dump, so the
    file on disk after a branch run is the merge shape — the DIAG
    dump is overwritten, not missing. Normalise here so
    eligible_best works on either shape:

    - flat list -> as-is;
    - {"cands": [...]} -> the list (batch 5 raw scored cands already
      carry the fields eligible_best needs);
    - batch 4 decide_pick-shaped entries ({"ref": <raw candidate>})
      -> project the raw candidate's fields into the flat DIAG shape
      (family / not_lose / total / value_edge / market_name /
      outcome / in_set), exactly the projection instrument_and_run
      injects. The ref IS the raw candidate, so this is a
      re-projection, not a reinterpretation.
    """
    if isinstance(cands, dict):
        cands = cands.get("cands", [])
    if name == "batch_4":
        flat = []
        for c in cands:
            if isinstance(c, dict) and "ref" in c:
                r = c["ref"]
                flat.append({
                    "family": r["family"],
                    "in_set": r.get("in_set"),
                    "total": r["score"]["total"],
                    "not_lose": r["not_lose"],
                    "market_name": r.get("market_name"),
                    "outcome": r.get("outcome"),
                    "value_edge": r["score"]["value_edge"],
                })
            else:
                flat.append(c)
        return flat
    return list(cands)


def eligible_best(name, cands, fam):
    """The combined score the driver records for a non-selected family:
    its MAX-EDGE pick-eligible line's combined score, or 0.0 when it
    has none. Pick-eligible (FIX_PLAN §2(b)+(e), D-c/C1, landed 5 Dec
    2026) = raw_prob >= 50%, non-Under-direction, not an OR-market
    "No"; in_set is a label now, not eligibility. The max is by
    (value_edge, combined) — the representative line is the max-EDGE
    line, and the recorded score is THAT line's combined score, which
    is not necessarily the max combined score in the pool.
    The early driver is the exception: it records the max combined
    over its in-set candidates (it creates no Under-direction
    candidates), so its oracle uses in_set with the driver's
    label->family map (oracle_family_of_label). `cands` is the
    driver's own candidate dump, in that driver's shape. `_normalise_cands`
    above accepts both the flat shape and the merge shape
    ({eid: {"model", "cands"}}) — see its docstring."""
    cands = _normalise_cands(name, cands)
    if name == "batch_6":
        elig = [c for c in cands
                if c["family"] == fam and c["raw"] >= 50.0
                and not c.get("under")
                and not (" Or " in (c.get("market") or "")
                         and c.get("outcome") == "No")]
        if not elig:
            return 0.0
        rep = max(elig, key=lambda c: (c["value_edge"], c["combined"]))
        return round(rep["combined"], 2)
    elif name == "batch_5":
        elig = [c for c in cands
                if c["family"] == fam and c["raw_pct"] >= 50.0
                and c.get("direction") != "under"
                and not (" Or " in (c.get("market") or "")
                         and c.get("outcome") == "No")]
        if not elig:
            return 0.0
        rep = max(elig, key=lambda c: (c["value_edge"], c["combined_score"]))
        return round(rep["combined_score"], 2)
    elif name == "batch_4":
        elig = [c for c in cands
                if c["family"] == fam and c["not_lose"] >= 0.50
                and not (" Or " in (c.get("market_name") or "")
                         and c.get("outcome") == "No")
                # F-250 (10 Dec 2026): "Or Under" combos are
                # Under-direction (the combo wins on the Under leg
                # alone), so they are not pick-eligible — mirrors the
                # driver's _pick_pool.
                and " Or Under " not in (c.get("market_name") or "")]
        if not elig:
            return 0.0
        rep = max(elig, key=lambda c: (c["value_edge"], c["total"]))
        return round(rep["total"], 2)
    elif name == "early":
        vals = [c["score"]["total"] for c in cands
                if oracle_family_of_label(c["label"]) == fam
                and c.get("in_set")]
        return round(max(vals), 2) if vals else 0.0
    else:
        raise ValueError(name)


def main():
    rerun = "--no-rerun" not in sys.argv
    setup_scratch()
    status = run_drivers() if rerun else {n: 0 for n, _s, _o in DRIVERS}
    sys.path.insert(0, NE6)
    import goat_merge

    verdicts = load_outputs()
    # Candidate dumps, for the exact score-equality check.
    dumps = {}
    for name, fname in (("batch_6", "batch_6_candidates.json"),
                        ("early", None)):
        if name == "batch_6":
            p = os.path.join(RUN, "analysis_results", fname)
            if os.path.exists(p):
                with open(p) as f:
                    dumps[name] = json.load(f)
        else:
            p = os.path.join(TMP, "early_candidates.json")
            if os.path.exists(p):
                with open(p) as f:
                    dumps[name] = json.load(f)
    if rerun and "batch_4" in verdicts:
        dumps["batch_4"] = instrument_and_run(
            "batch_4", "analyse_batch4.py", "batch_4_candidates.json")
    elif not rerun:
        p = os.path.join(RUN, "analysis_results", "batch_4_candidates.json")
        if os.path.exists(p):
            with open(p) as f:
                dumps["batch_4"] = json.load(f)
    if rerun and "batch_5" in verdicts:
        dumps["batch_5"] = instrument_and_run(
            "batch_5", "build_batch5.py", "batch_5_candidates.json")
    elif not rerun:
        p = os.path.join(RUN, "analysis_results", "batch_5_candidates.json")
        if os.path.exists(p):
            with open(p) as f:
                dumps["batch_5"] = json.load(f)

    report = {"drivers": {}, "totals": {}, "driver_rc": status}
    total_sel = total_fix9_pass = total_flagged_not_top = 0
    total_score_mismatch = 0
    unscorable = []  # (fixture, family, reason) — no eligible line

    for name, vs in verdicts.items():
        n_sel = n_pass = n_flag = n_mismatch = 0
        families_seen = set()
        for v in vs:
            ef = v.get("evaluated_families")
            # 1. shape: dict, all 16 canonical keys, numeric score each.
            assert isinstance(ef, dict), (name, v["eventId"], type(ef))
            assert sorted(ef) == sorted(CANONICAL), (name, v["eventId"])
            for fam, d in ef.items():
                families_seen.add(fam)
                assert isinstance(d, dict), (name, v["eventId"], fam)
                assert _num(d.get("combined_score")) is not None, \
                    (name, v["eventId"], fam, "no numeric combined_score")
                assert 0.0 <= _num(d["combined_score"]) <= 100.0, \
                    (name, v["eventId"], fam, d["combined_score"])
            if v.get("verdict") != "SELECTION":
                continue
            n_sel += 1
            # 2. exactly one selected family; its recorded score == the
            # verdict's own combined_score (the driver's score() output
            # for the pick), exactly.
            sel = [f for f, d in ef.items() if d.get("selected")]
            assert len(sel) == 1, (name, v["eventId"], sel)
            sel_score = _num(ef[sel[0]]["combined_score"])
            if sel_score != _num(v.get("combined_score")):
                n_mismatch += 1
                print(f"  MISMATCH {name} {v['eventId']}: selected family "
                      f"{sel[0]}={sel_score} vs verdict "
                      f"combined_score={v.get('combined_score')}")
            # 3. fix-9 check itself (NE6). _best_pick mutates the verdict
            # (sets best_pick_flag / best_alternative), so run it on a
            # copy and read the flag back from the copy.
            vv = dict(v)
            problems, flags = goat_merge._best_pick(vv)
            if problems:
                print(f"  FIX9 PROBLEM {name} {v['eventId']}: {problems}")
            else:
                n_pass += 1
            if vv.get("best_pick_flag") is False:
                n_flag += 1
            # 4. exact score equality: every non-selected family's
            # recorded score == the max over its ELIGIBLE lines in the
            # driver's own candidate dump.
            dump = dumps.get(name)
            if dump is not None:
                cands = (dump[v["eventId"]]["cands"] if name == "batch_6"
                         else dump[v["eventId"]])
                for fam, d in ef.items():
                    if fam == sel[0]:
                        continue
                    want = eligible_best(name, cands, fam)
                    if _num(d["combined_score"]) != want:
                        n_mismatch += 1
                        print(f"  MISMATCH {name} {v['eventId']} {fam}: "
                              f"recorded {d['combined_score']} vs eligible "
                              f"max {want}")
                    if want == 0.0:
                        unscorable.append((v["eventId"], fam,
                                           "no eligible (in-set, non-Under) "
                                           "line in family"))
            else:
                print(f"  (no candidate dump for {name} — exact check "
                      f"skipped for {v['eventId']})")
        report["drivers"][name] = {
            "verdicts": len(vs),
            "selection": n_sel,
            "fix9_pass": n_pass,
            "fix9_problems": n_sel - n_pass,
            "best_pick_flag_false": n_flag,
            "score_mismatches": n_mismatch,
            "families_seen": sorted(families_seen),
        }
        total_sel += n_sel
        total_fix9_pass += n_pass
        total_flagged_not_top += n_flag
        total_score_mismatch += n_mismatch
        print(f"[{name}] verdicts={len(vs)} SELECTION={n_sel} "
              f"fix9_pass={n_pass} not_top_flags={n_flag} "
              f"score_mismatches={n_mismatch}")

    # 5. full merge path on the sample: normalise_verdict, fix-9 problems
    # only (other fixes may still flag/correct the 2 Dec board — out of
    # NE13 scope; phantoms short-circuit before fix 9 by design).
    events = {e["eventId"]: e for e in json.load(open(os.path.join(RUN, "events.json")))}
    enr = json.load(open(os.path.join(RUN, "enrichment_v2.json")))
    enr_by_id = enr if isinstance(enr, dict) else {}
    fix9_via_merge = fix9_via_merge_problems = 0
    for name, vs in verdicts.items():
        for v in vs:
            if v.get("verdict") != "SELECTION":
                continue
            if goat_merge.is_phantom(v.get("eventId")):
                continue
            res = goat_merge.normalise_verdict(
                dict(v), events.get(v["eventId"]),
                enr_by_id.get(v["eventId"]))
            fix9_via_merge += 1
            bad = [p for p in res["problems"]
                   if "combined_score" in p or "marked selected" in p
                   or "eligible family" in p]
            fix9_via_merge_problems += len(bad)
            for p in bad:
                print(f"  MERGE FIX9 PROBLEM {name} {v['eventId']}: {p}")
    report["totals"] = {
        "fixtures": sum(len(vs) for vs in verdicts.values()),
        "selection_verdicts": total_sel,
        "fix9_pass": total_fix9_pass,
        "fix9_problems": total_sel - total_fix9_pass,
        "best_pick_flag_false": total_flagged_not_top,
        "score_mismatches": total_score_mismatch,
        "unscorable_family_entries": len(unscorable),
        "normalise_verdict_fix9_checked": fix9_via_merge,
        "normalise_verdict_fix9_problems": fix9_via_merge_problems,
    }
    report["unscorable_family_entries"] = unscorable
    with open(os.path.join(SCRATCH, "golden_report.json"), "w") as f:  # INTEGRATION: never write into the tree during a test
        json.dump(report, f, indent=2)
    print("TOTALS:", json.dumps(report["totals"], indent=2))
    print("unscorable (0.0, no eligible line):", len(unscorable))
    all_ran = all(rc == 0 for rc in status.values())
    ok = (all_ran and total_fix9_pass == total_sel
          and total_score_mismatch == 0 and fix9_via_merge_problems == 0)
    print("GOLDEN:", "PASS" if ok else "FAIL"
          + ("" if all_ran else " (a driver failed to finish — see driver_rc)"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
