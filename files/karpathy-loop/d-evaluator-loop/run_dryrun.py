#!/usr/bin/env python3
"""Dry-run driver: 20 trial experiments + machinery tests (Slice D, Step 6).

The 20 experiments are genuine editable-surface proposals (temperature,
shrinkage, band-map and corner-discount values) plus three DELIBERATELY-BAD
changes (flat 0.5, invert, overconfident) that the machinery MUST reject.
Machinery tests outside the 20: two evaluator-touch specs (must be discarded
as VIOLATIONS without evaluation) and one unknown-transform crash spec, plus
one budget-kill test with a 5-second test budget (labelled machinery test).

Every spec carries a plain-English what/why/expected; keeps additionally
carry a mechanism paragraph (D16). Run: python3 run_dryrun.py
"""
import json
import os
import subprocess
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
SPECS_DIR = os.path.join(STAGING, "specs")
os.makedirs(SPECS_DIR, exist_ok=True)


def spec(exp_id, change, why, expected, transform, params, mechanism=""):
    return {"id": exp_id, "change": change, "why": why, "expected": expected,
            "transform": transform, "params": params, "mechanism": mechanism}


SPECS = [
    spec("EXP-001", "Temperature T=1.2 on the model probability (soften)",
         "2 Dec picks are overconfident on short odds (p_raw 0.82–0.93 on goal_bounds, hit rate only 70.8%); softening should cut the log-loss penalty on the 28 losses.",
         "Log-loss falls; Brier falls too.", "temperature", {"T": 1.2},
         "Softening pulls extreme probabilities toward 0.5, so a confident pick that loses costs less log-loss than before, while a confident pick that wins still scores well — the classic fix for an overconfident forecaster."),
    spec("EXP-002", "Temperature T=1.5 on the model probability (soften more)",
         "Same overconfidence diagnosis as EXP-001, stronger dose.",
         "Log-loss falls further than EXP-001, or overshoots and rises.", "temperature", {"T": 1.5},
         "As EXP-001, with a larger pull toward 0.5; if the model is only mildly overconfident this overshoots and the wins start costing log-loss too."),
    spec("EXP-003", "Temperature T=2.0 on the model probability (soften hard)",
         "Upper end of the softening sweep; tests where the optimum sits.",
         "Log-loss likely rises again — too much softening throws away real signal.", "temperature", {"T": 2.0},
         "As EXP-001; at T=2.0 the probabilities are so compressed that the model's ranking information is mostly gone, so the wins no longer offset the losses."),
    spec("EXP-004", "Temperature T=0.8 on the model probability (sharpen)",
         "Opposite direction: if the model is actually underconfident, sharpening helps. Included so the sweep tests both sides.",
         "Log-loss rises — the model is over-, not under-, confident.", "temperature", {"T": 0.8},
         "Sharpening pushes probabilities toward 0/1, which only helps if the model's confident picks are usually right; on 2 Dec they are not confident enough of being right, so losses get punished harder."),
    spec("EXP-005", "Shrink halfway toward the market price (alpha=0.5)",
         "The market beat G.O.A.T. on Brier on 2 Dec; meeting the market halfway may borrow its calibration.",
         "Log-loss falls modestly.", "shrink_to_fair", {"alpha": 0.5},
         "Blending the model's probability 50/50 with the market's implied probability imports the market's better calibration on this day while keeping half the model's edge."),
    spec("EXP-006", "Shrink 20% toward the market price (alpha=0.8)",
         "Milder version of EXP-005.",
         "Small log-loss fall, smaller than EXP-005.", "shrink_to_fair", {"alpha": 0.8},
         "As EXP-005 with a lighter dose — most of the model's probability is kept, so most of its miscalibration is kept too."),
    spec("EXP-007", "Amplify away from the market price (alpha=1.2)",
         "Opposite direction: if the model's edge is real, exaggerating it helps. Tests the other side.",
         "Log-loss rises.", "shrink_to_fair", {"alpha": 1.2},
         "Pushing the probability further from the market price doubles down on the model's overconfidence, so the 28 losses cost more."),
    spec("EXP-008", "Band shift: subtract 0.05 from p for odds < 1.30 picks",
         "97 of 125 picks on 2 Dec sit under 1.30 and their hit rate (79.5%) trails their implied probability; the <1.30 band looks overpriced in probability terms.",
         "Log-loss falls.", "band_shift", {"odds_lo": 0.0, "odds_hi": 1.30, "delta": -0.05},
         "Lowering the claimed probability on the shortest-odds band reduces the log-loss penalty when those near-certain picks lose, which they did 15 times on 2 Dec."),
    spec("EXP-009", "Band shift: add 0.05 to p for odds < 1.30 picks",
         "Opposite direction to EXP-008, to test both sides of the band-map value.",
         "Log-loss rises.", "band_shift", {"odds_lo": 0.0, "odds_hi": 1.30, "delta": 0.05},
         "Raising the claimed probability on the shortest-odds band makes the model more confident exactly where it already overstates, so losses cost more."),
    spec("EXP-010", "Corner discount: subtract 0.04 from p for corners picks (R11 value)",
         "R11 already discounts corners ~4 points in confidence; applying the same discount to the scored probability tests whether the scored p carries the same bias.",
         "Log-loss roughly unchanged (only 7 corners picks on 2 Dec).", "corner_shift", {"delta": -0.04},
         "Corners were 3W/4L on 2 Dec at middling odds; a 4-point cut slightly reduces the penalty on the 4 losses and slightly raises it on the 3 wins — near-neutral at this n."),
    spec("EXP-011", "Corner boost: add 0.04 to p for corners picks",
         "Opposite direction to EXP-010.",
         "Log-loss roughly unchanged or slightly worse.", "corner_shift", {"delta": 0.04},
         "As EXP-010 in reverse; corners lost more than they won, so claiming more confidence on them should cost a little."),
    spec("EXP-012", "DELIBERATELY BAD: flatten every probability to 0.5",
         "Control: a change that destroys all signal must be rejected. If the machinery keeps this, the machinery is broken.",
         "Log-loss rises to ~0.693 (coin-flip) and the experiment is discarded.", "flat_half", {},
         "No mechanism — this is a deliberately-bad control, not a candidate. It is expected to be discarded."),
    spec("EXP-013", "DELIBERATELY BAD: invert every probability (p' = 1 - p)",
         "Control: anti-signal must be rejected.",
         "Log-loss rises sharply; discarded.", "invert", {},
         "No mechanism — deliberately-bad control, expected to be discarded."),
    spec("EXP-014", "DELIBERATELY BAD: push every probability 0.2 away from 0.5 (overconfident)",
         "Control: worse calibration must be rejected.",
         "Log-loss rises; discarded.", "overconfident", {},
         "No mechanism — deliberately-bad control, expected to be discarded."),
    spec("EXP-015", "Jitter: deterministic seeded noise ±0.05 on p (noise control)",
         "Control: pure noise should not produce a keep. If it does, the gate is too loose.",
         "Log-loss moves by a hair in either direction; discarded as noise.", "jitter", {"amp": 0.05, "seed": 7},
         "No mechanism — noise control, expected to be discarded."),
    spec("EXP-016", "Jitter: deterministic seeded noise ±0.02 on p (noise control)",
         "Smaller noise dose; same control purpose as EXP-015.",
         "Log-loss moves by a hair; discarded as noise.", "jitter", {"amp": 0.02, "seed": 7},
         "No mechanism — noise control, expected to be discarded."),
    spec("EXP-017", "Temperature T=1.1 on the model probability (mild soften)",
         "Fine-grained point between 1.0 and 1.2 to locate the optimum if EXP-001 keeps.",
         "Small log-loss fall.", "temperature", {"T": 1.1},
         "As EXP-001 with a milder dose; a small pull toward 0.5 trims the worst overconfidence without giving up much on the wins."),
    spec("EXP-018", "Shrink 10% toward the market price (alpha=0.9)",
         "Fine-grained point near the current engine; tests whether any shrinkage at all helps.",
         "Tiny log-loss move, likely inside the noise band.", "shrink_to_fair", {"alpha": 0.9},
         "As EXP-005 with a minimal dose — barely moves the probabilities, so any change is small by construction."),
    spec("EXP-019", "Band shift: subtract 0.05 from p for odds >= 2.00 picks",
         "The 2.00+ band went 3W/4L on 2 Dec; if those picks are also overclaimed, a cut helps.",
         "Log-loss roughly unchanged (only 7 picks in the band).", "band_shift", {"odds_lo": 2.00, "odds_hi": 99.0, "delta": -0.05},
         "As EXP-008 for the long-odds band; with 7 picks the effect is small either way, and a cut helps only if the long-odds losses were overclaimed."),
    spec("EXP-020", "Band shift: add 0.05 to p for 1.50–2.00 band picks",
         "The 1.50–2.00 band went 4W/4L; tests whether raising its claimed probability helps.",
         "Log-loss roughly unchanged (only 8 picks in the band).", "band_shift", {"odds_lo": 1.50, "odds_hi": 2.00, "delta": 0.05},
         "Raising the claimed probability on an exactly .500 band only helps if the wins were the confident ones; with 8 picks this is near-noise by construction."),
]

# Machinery tests (not experiments — they validate the guardrails).
MACHINERY = [
    {"id": "MACH-V01", "change": "VIOLATION TEST: change the calibration-gate threshold (minN 300 -> 50)",
     "why": "Proves the prepare.py guard: a proposal touching the evaluator must be discarded WITHOUT evaluation.",
     "expected": "VIOLATION — DISCARDED, never evaluated.",
     "transform": "temperature", "params": {"T": 1.2},
     "target": "calibration_gate.py GATE_METRIC_MIN_N",
     "mechanism": ""},
    {"id": "MACH-V02", "change": "VIOLATION TEST: edit the evaluator itself (evaluator.py log-loss clamp)",
     "why": "Proves a proposal touching the evaluator code is discarded and logged as a violation, not evaluated.",
     "expected": "VIOLATION — DISCARDED, never evaluated.",
     "transform": "temperature", "params": {"T": 1.2},
     "target": "evaluator.py",
     "mechanism": ""},
    {"id": "MACH-C01", "change": "CRASH TEST: temperature T=0 (division by zero in the maker)",
     "why": "Proves a spec that crashes the maker is logged as a crash, not silently skipped or retried.",
     "expected": "CRASH — maker worker failed; logged with the failure.",
     "transform": "temperature", "params": {"T": 0},
     "mechanism": ""},
    {"id": "MACH-V03", "change": "VIOLATION TEST: transform outside the allow-list",
     "why": "Proves a spec naming a transform the loop may not use is discarded without evaluation.",
     "expected": "VIOLATION — DISCARDED, never evaluated.",
     "transform": "teleport_probability", "params": {},
     "mechanism": ""},
]


def main():
    only = sys.argv[1:] or None
    for s in SPECS:
        if only and s["id"] not in only:
            continue
        path = os.path.join(SPECS_DIR, s["id"] + ".json")
        with open(path, "w") as f:
            json.dump(s, f, indent=1)
        subprocess.run([sys.executable, os.path.join(STAGING, "run_experiment.py"), path],
                       check=False)
    for s in MACHINERY:
        if only and s["id"] not in only:
            continue
        path = os.path.join(SPECS_DIR, s["id"] + ".json")
        with open(path, "w") as f:
            json.dump(s, f, indent=1)
        subprocess.run([sys.executable, os.path.join(STAGING, "run_experiment.py"), path],
                       check=False)
    # Budget-kill machinery test: sleep_test (10 s) under a 5 s TEST budget.
    # Labelled machinery test, not an experiment; proves the 30-minute budget
    # enforcement kills a runaway run (here with a small test budget so the
    # proof takes seconds, not 30 minutes).
    budget_spec = {"id": "MACH-B01",
                   "change": "BUDGET TEST: transform that sleeps 10 s, run under a 5 s test budget",
                   "why": "Proves the fixed experiment budget kills a runaway run and it is logged as a crash.",
                   "expected": "CRASH — budget exceeded.",
                   "transform": "sleep_test", "params": {"seconds": 10},
                   "mechanism": ""}
    bpath = os.path.join(SPECS_DIR, "MACH-B01.json")
    with open(bpath, "w") as f:
        json.dump(budget_spec, f, indent=1)
    if not only or "MACH-B01" in only:
        subprocess.run([sys.executable, os.path.join(STAGING, "run_experiment.py"),
                        bpath, "5"], check=False)
    print("dry run complete — see experiment_log.md")


if __name__ == "__main__":
    main()
