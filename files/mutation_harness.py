#!/usr/bin/env python3
"""Cheap seeded mutation harness (delta slice D, 14 Dec 2026).

Each seeded mutation is one exact source edit in a key module plus a
probe asserting the correct behaviour. The harness builds a mutant
tree (symlink farm of files/ with the one mutated file replaced),
runs the probe against the original (must pass — otherwise the
harness itself is broken and says so) and against the mutant
(killed = probe fails). Reports kill rate; a surviving mutant names
a behaviour no probe/test actually pins.

This is deliberately cheap: no full suite per mutant, probes are
small pure-function asserts. It complements, never replaces, the
targeted tests. Deterministic: fixed catalogue, --seed only shuffles
run order.

Run: python3 mutation_harness.py [--seed N] [--json PATH]
Exit 0 when every mutant is killed, 1 when any survives, 2 on
harness error (original probe fails / mutation anchor missing).
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

# (name, relative path, exact old, exact new, probe code)
MUTATIONS = [
    ("swap_boundary_ge", "engine/goal_verifier.py",
     "return (chat_target - chat_selected) > SWAP_MIN_CHAT_GAIN_PTS",
     "return (chat_target - chat_selected) >= SWAP_MIN_CHAT_GAIN_PTS",
     "from engine.goal_verifier import swap_gain_ok;"
     "assert not swap_gain_ok(72.0, 70.0); assert swap_gain_ok(72.1, 70.0)"),
    ("swap_threshold_zero", "engine/goal_verifier.py",
     "SWAP_MIN_CHAT_GAIN_PTS = 2.0  # clauses", "SWAP_MIN_CHAT_GAIN_PTS = 0.0  # clauses",
     "from engine.goal_verifier import swap_gain_ok;"
     "assert not swap_gain_ok(71.0, 70.0)"),
    ("midday_price_drop_returns", "midday_value_gate.py",
     '"action": "FLAG_ONLY"})\n    elif row["move_flag_15pct"]',
     '"action": "DROP"})\n    elif row["move_flag_15pct"]',
     "from datetime import datetime, timezone, timedelta;"
     "import midday_value_gate as m;"
     "leg = {'eventId': 'e1', 'market_id': '18',"
     " 'specifier': 'total=2.5', 'outcome': 'Over 2.5',"
     " 'market': 'Over/Under', 'kickoff_wat': '2026-12-14T20:00:00+01:00',"
     " 'analysed_odds': 2.0, 'raw_prob': 70.0, 'raw_edge': 10.0};"
     "live = {'markets': [{'id': '18', 'name': 'Over/Under', 'specifier': 'total=2.5',"
     " 'outcomes': {'Over 2.5': 1.4, 'Under 2.5': 3.0}}]};"
     "now = datetime(2026, 12, 14, 12, 0,"
     " tzinfo=timezone(timedelta(hours=1)));"
     "row = m.gate_leg(leg, {}, live, False, {}, {}, now);"
     "assert row['status'] == 'edge_below_gate_live', row;"
     "assert row['action'] == 'FLAG_ONLY', row"),
    ("midday_implied_units", "midday_value_gate.py",
     "return inv[outcome_desc] / total * 100.0",
     "return inv[outcome_desc] / total * 10.0",
     "import midday_value_gate as m;"
     "v = m.margin_removed_implied({'A': 2.0, 'B': 2.0}, 'A');"
     "assert abs(v - 50.0) < 1e-9, v"),
    ("story_exact_or", "story_gate.py",
     'and _norm(v.get("outcome")) == _norm(sp.get("outcome"))',
     'or _norm(v.get("outcome")) == _norm(sp.get("outcome"))',
     "import story_gate as sg;"
     "v = {'market': 'Over/Under', 'outcome': 'Over 2.5',"
     " 'story_pick': {'market': 'Over/Under', 'outcome': 'Under 2.5'}};"
     "assert not sg.exact_match(v)"),
    ("story_aligned_and", "story_gate.py",
     "return exact_match(v) or aligned_fallthrough(v)",
     "return exact_match(v) and aligned_fallthrough(v)",
     "import story_gate as sg;"
     "v = {'market': 'M', 'outcome': 'Home',"
     " 'story_pick': {'market': 'M', 'outcome': 'Home'}};"
     "assert sg.is_aligned(v)"),
    ("news_neutral_zero", "news_ablation.py",
     "NEWS_NEUTRAL = 50.0", "NEWS_NEUTRAL = 0.0",
     "import news_ablation as na; assert na.NEWS_NEUTRAL == 50.0"),
    ("news_rank_reversed", "news_ablation.py",
     "sorted(rows, key=lambda r: -r[field])",
     "sorted(rows, key=lambda r: r[field])",
     "import news_ablation as na;"
     "bd = lambda n: {'edge': 50, 'confidence': 60, 'data': 50,"
     " 'lowvar': 50, 'news': n, 'weights': {'edge': .4,"
     " 'confidence': .2, 'data': .15, 'lowvar': .15, 'news': .1}};"
     "r = na.ablate([{'verdict': 'SELECTION', 'eventId': 'a',"
     " 'score_breakdown': bd(100)}, {'verdict': 'SELECTION',"
     " 'eventId': 'b', 'score_breakdown': bd(0)}]);"
     "top = [x for x in r['rows'] if x['rank_with_news'] == 1][0];"
     "assert top['eventId'] == 'a', r['rows']"),
    ("checklist_env_yes_dropped", "run_checklist.py",
     'in ("1", "true", "yes")', 'in ("1", "true")',
     "import os; os.environ['GOAT_MUT_PROBE'] = 'yes';"
     "import run_checklist as rc; assert rc._env_flag('GOAT_MUT_PROBE')"),
    ("telegram_under_blind", "market_register.py",
     'if o.startswith("under") or o == "u":',
     'if o.startswith("underx") or o == "ux":',
     "import build_telegram_codes_message as t;"
     "assert t.is_under_direction({'market': 'Over/Under',"
     " 'outcome': 'U'})"),
    ("combined_news_sign", "goat_scoring.py",
     "+ w_n * float(news))", "- w_n * float(news))",
     "import goat_scoring as gs;"
     "hi, _ = gs.combined_score(5, 60, 50, 50, 100);"
     "lo, _ = gs.combined_score(5, 60, 50, 50, 0); assert hi > lo"),
    ("override_reason_no_digit", "board_gate.py",
     'return bool(txt) and bool(re.search(r"\\d", txt))',
     "return bool(txt)",
     "import board_gate as bg;"
     "assert not bg.has_override_reason("
     "{'story_override_reason': 'because reasons'});"
     "assert bg.has_override_reason("
     "{'story_override_reason': 'xG 1.9 vs 0.4'})"),
]


def _mutant_tree(mut_rel, mutated_src):
    """Temp dir mirroring files/ via symlinks, one file replaced."""
    root = tempfile.mkdtemp(prefix="goat-mutant-")
    for entry in os.listdir(HERE):
        if entry == "__pycache__":
            continue
        src = os.path.join(HERE, entry)
        dst = os.path.join(root, entry)
        if os.path.isdir(src) and not os.path.islink(src):
            os.makedirs(dst)
            for sub in os.listdir(src):
                if sub == "__pycache__":
                    continue
                os.symlink(os.path.join(src, sub), os.path.join(dst, sub))
        else:
            os.symlink(src, dst)
    target = os.path.join(root, mut_rel)
    if os.path.islink(target) or os.path.exists(target):
        os.remove(target)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(mutated_src)
    return root


def _run_probe(tree, probe):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(
        [sys.executable, "-c", probe], cwd=tree, env=env,
        capture_output=True, text=True, timeout=120)
    return proc.returncode, (proc.stderr or proc.stdout)[-500:]


def run(seed=0):
    mutations = list(MUTATIONS)
    random.Random(seed).shuffle(mutations)
    results, errors = [], []
    for name, rel, old, new, probe in mutations:
        with open(os.path.join(HERE, rel), encoding="utf-8") as fh:
            src = fh.read()
        if src.count(old) != 1:
            errors.append("%s: anchor found %d times in %s"
                          % (name, src.count(old), rel))
            continue
        code, tail = _run_probe(HERE, probe)
        if code != 0:
            errors.append("%s: probe fails on ORIGINAL: %s" % (name, tail))
            continue
        tree = _mutant_tree(rel, src.replace(old, new))
        try:
            code, _tail = _run_probe(tree, probe)
        finally:
            shutil.rmtree(tree, ignore_errors=True)
        results.append({"mutation": name, "module": rel,
                        "killed": code != 0})
    killed = sum(r["killed"] for r in results)
    return {"kind": "mutation_harness", "seed": seed,
            "mutants": len(results), "killed": killed,
            "survived": [r["mutation"] for r in results if not r["killed"]],
            "kill_rate": round(killed / len(results), 4) if results else None,
            "results": results, "errors": errors}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    report = run(seed=args.seed)
    for r in report["results"]:
        print("%s %s (%s)" % ("KILLED  " if r["killed"] else "SURVIVED",
                              r["mutation"], r["module"]))
    for e in report["errors"]:
        print("ERROR %s" % e)
    print("mutation kill rate: %d/%d = %s"
          % (report["killed"], report["mutants"], report["kill_rate"]))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True)
    if report["errors"]:
        return 2
    return 0 if not report["survived"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
