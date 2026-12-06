#!/usr/bin/env python3
"""Frozen evaluator for the G.O.A.T. Karpathy Loop inner-loop dry run (Slice D).

EVALUATOR VERSION: evaluator-v1.0.4-2026-12-04 (see evaluator_pin.json).

The evaluator is FROZEN. The loop agent must never edit this file, the scoring
arithmetic, the gate thresholds, the DB schema, the verifier, the test suite,
or the golden master (prepare.py principle, plan §7.2). Evaluator changes happen
only by human decision, outside any loop run, with a version bump.

Scoring arithmetic is a verbatim copy of oracle_panel.py (live pipeline,
sha256 recorded in evaluator_pin.json): log-loss with probabilities clamped to
[1e-9, 1-1e-9], Brier, claimed/realised edge. The copy is vendored HERE so the
frozen evaluator does not move when live files move.

Definitions (pinned):
  - Decisive rows: graded picks with outcome 1 (win) or 0 (loss). Pushes and
    ungraded picks are excluded, exactly as oracle_panel.calibration_block.
  - Model probability p = p_raw (the model's raw probability). fair = 1/odds
    (raw implied, NOT de-vigged), per panel.py ledger_row_for_pick.
  - Primary gate metric: log-loss on HELD-OUT picks. Held-out is CUMULATIVE
    (approved by Peter 4 Dec 2026): all scored days from 2026-12-02 onward
    (2 Dec + 3 Dec at v1.0.4, n=183 decisive). Lower is better. The held-out
    set only grows, never drops data, so a keep validated on it stays
    validated; the baseline is re-computed and re-pinned at each Sunday
    weekly review as new scored days land.
  - Gate: n >= 300 decisive rows to move weights; bootstrap 95% CI on the
    paired per-pick log-loss difference (1,000 resamples, seed 7). Until n>=300
    every keep is labelled PROVISIONAL.
  - CLV is price-based and invariant to probability/weight changes, so it is
    reported as a baseline scoreboard item, not recomputed per experiment.
    Baseline CLV definition: clv.mean_clv over rows with clv == 'available'
    and usable == True (partner leg present + positive overround); tracker
    value 2 Dec: mean log +1.80% over 28/125 picks (coverage 22.4%).

Data source: the historical DB at
  ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/goat_history.db
read in read-only mode (sqlite URI mode=ro) — ONLY the DB, per plan §7.1.
Until Slice C seeds the DB, the dry run reads the staging snapshot
(scored_picks_snapshot.json), extracted read-only from canonical run folders;
on DB landing the baseline is re-computed from the DB and must match.
The evaluator NEVER writes to the DB or to any live file.
"""
import json
import math
import os
import random
import sqlite3
import sys

# H5 (Hermes import, approved by Peter 3 Dec 2026): context-completeness
# assertion. The module is a sibling import; checker.py already does
# sys.path.insert(0, STAGING) then `import evaluator`, so this resolves
# from every existing entry point.
from context_completeness import (  # noqa: E402
    IncompleteInputError,
    assert_evaluator_input_complete,
    assert_heldout_decisive,
)

STAGING = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/goat_history.db"
)
SNAPSHOT_PATH = os.path.join(STAGING, "scored_picks_snapshot.json")
EVALUATOR_VERSION = "evaluator-v1.0.4-2026-12-04"

_EPS = 1e-9
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 7


# --- Frozen arithmetic (verbatim from oracle_panel.py) -----------------------
def log_loss(pairs):
    """Mean -[y ln x + (1-y) ln(1-x)], x clamped to [1e-9, 1-1e-9]."""
    xs = []
    for x, y in pairs:
        c = min(max(x, _EPS), 1.0 - _EPS)
        xs.append(-(y * math.log(c) + (1 - y) * math.log(1.0 - c)))
    return sum(xs) / len(xs) if xs else None


def brier(pairs):
    """Mean squared error of probability x against the 0/1 outcome y."""
    xs = [(x - y) ** 2 for x, y in pairs]
    return sum(xs) / len(xs) if xs else None


# --- Data access (DB only when present; snapshot until then) -----------------
def load_picks(source="auto", use_retrospective=False):
    """Return (picks, source_used). DB wins when it exists; else snapshot."""
    # H5 (Hermes import): fail loudly on a truncated / stale input. Never
    # silently score a partial view. Expected values are baseline values
    # (baseline.json, pinned 3 Dec 2026) and advance with the baseline
    # when a new scored day lands.
    if source in ("auto", "db") and os.path.exists(DB_PATH):
        picks = _load_from_db(use_retrospective=use_retrospective)
        src = ("db:" + DB_PATH
               + ("[retrospective-halves]" if use_retrospective
                  else "[delivered-grades]"))
        # DB total for the scored days in the query (1 Dec v1_raw 134 +
        # 2 Dec main 125 + 3 Dec main 125 = 384; evaluator_pin.json
        # db_reconciliation, verified live 4 Dec 2026). The query is
        # restricted to the DELIVERED board per day, so the count is stable
        # as the DB grows with backfill rows — but it ADVANCES when a new
        # scored day lands (4 Dec main), and the H5 assertion below then
        # fails loudly until the baseline is re-pinned at the weekly review.
        assert_evaluator_input_complete(
            picks, src, {"n_picks": 384, "heldout_date": "2026-12-03"})
        return picks, src
    if source == "db":
        raise FileNotFoundError(f"DB not present: {DB_PATH}")
    with open(SNAPSHOT_PATH) as f:
        snap = json.load(f)
    picks = snap["picks"]
    src = "snapshot:" + SNAPSHOT_PATH
    # Snapshot n_picks is read from the manifest (the source of truth
    # for the file), never hard-coded. The snapshot carries the same
    # scored days as the DB (1 Dec 129 + 2 Dec 124 + 3 Dec 124 = 377
    # is_pick rows; the 1-row-per-day gap vs the DB is the known
    # outcomes.jsonl gap, non-decisive rows only — decisive counts match).
    assert_evaluator_input_complete(
        picks, src,
        {"n_picks": snap["n_picks"], "heldout_date": "2026-12-03"})
    return picks, src


def _load_from_db(use_retrospective=False):
    """Read pick rows from the historical DB, read-only (sqlite URI mode=ro).

    Join: pick_grades (delivered grades) + verdicts (raw_prob, confidence),
    on fixture_id + run_date, restricted to the DELIVERED board version per
    day — 1 Dec 'v1_raw' (134 picks; raw_prob null on all of them, which
    is why 1 Dec contributes 0 decisive rows to the log-loss baseline) and
    every later day's 'main' board (2 Dec 125, 3 Dec 125). The 1 Dec
    'v6_corrected' board (124 rows) and each day's 'early' board are NOT
    joined: joining without the filter would double-count picks. The rule
    is written as a delivered-board rule (not an enumerated day list) so a
    new scored day's 'main' board is read automatically — the H5
    n_picks/heldout_date assertion in load_picks() then fails loudly until
    the baseline is re-pinned at the weekly review.

    Outcome: delivered grade W -> 1, L -> 0, P -> 'push', anything else ->
    None (excluded from log-loss/Brier, exactly as oracle_panel does).
    p_raw = verdicts.raw_prob / 100 (percent in the DB); p_cal =
    verdicts.confidence / 100; fair = 1 / odds (raw implied, panel.py note).

    RETROSPECTIVE HALVES FORK (D10, recorded 3 Dec 2026): the DB also
    carries grade_retrospective for the 26 halves picks that were
    not_gradeable on the delivered 2 Dec board (23 W / 3 L, each with an
    explicit half-goals-vs-0.5 rule and retrospective_verified=1). The
    PINNED baseline uses DELIVERED grades only (n=96), because that is what
    the published scoreboard (calibration_tracker.json) scored. The
    retrospective-inclusive variant is computed separately as a sensitivity
    (use_retrospective=True) and is NOT the baseline until a human rules on
    the held-out-set definition at the weekly review. The evaluator never
    silently switches between the two.
    """
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT pg.run_date, pg.fixture_id, pg.market, pg.market_family, "
            "pg.odds, v.raw_prob, v.confidence, pg.grade, "
            "pg.grade_retrospective, pg.retrospective_verified, "
            "pg.not_gradeable_reason, v.combined_score, v.thin_data, v.pivoted "
            "FROM pick_grades pg "
            "JOIN verdicts v ON v.fixture_id = pg.fixture_id "
            "  AND v.run_date = pg.run_date "
            "WHERE (pg.run_date = '2026-12-01' AND v.board_version = 'v1_raw') "
            "   OR v.board_version = 'main'"
        ).fetchall()
    finally:
        con.close()
    picks = []
    for (run_date, fid, market, family, odds, raw_prob, conf, grade,
         grade_retro, retro_verified, not_gradeable_reason,
         combined_score, thin_data, pivoted) in rows:
        eff_grade = grade
        if use_retrospective and grade == "not_gradeable" and grade_retro in ("W", "L"):
            eff_grade = grade_retro
        outcome = {"W": 1, "L": 0, "P": "push"}.get(eff_grade)
        picks.append({
            "date": run_date,
            "eventId": fid,
            "market_type": market,
            "family": family,
            "odds": odds,
            "fair": 1.0 / odds if odds else None,
            "p_raw": (raw_prob / 100.0) if raw_prob is not None else None,
            "p_cal": (conf / 100.0) if conf is not None else None,
            "outcome": outcome,
            "closing_odds": None,  # CLV is baseline-only (see module docstring)
            "clv_log": None,
            "combined_score": combined_score,
            "thin_data": thin_data,
            "pivoted": pivoted,
            "grade_delivered": grade,
            "grade_retrospective": grade_retro,
            "not_gradeable_reason": not_gradeable_reason,
        })
    return picks


# --- Scoring -----------------------------------------------------------------
def score_picks(picks, prob_fn=None):
    """Score a list of pick rows.

    prob_fn(pick) -> model probability; default is p_raw. Returns the full
    scoreboard dict. Held-out / train split is the caller's job; this function
    scores exactly the rows it is given and says so.
    """
    if prob_fn is None:
        prob_fn = lambda p: p.get("p_raw")
    decisive = []
    for p in picks:
        if p.get("outcome") not in (1, 0):
            continue
        prob = prob_fn(p)
        if prob is None or p.get("fair") is None:
            continue
        decisive.append((p, prob, p["outcome"]))
    n = len(decisive)
    if n == 0:
        return {"n_decisive": 0, "logloss_model": None, "logloss_market": None,
                "brier_model": None, "brier_market": None, "brier_skill": None,
                "claimed_edge": None, "realised_edge": None, "edge_gap": None,
                "realised_edge_se": None, "hit_rate": None,
                "note": "no decisive rows with a usable model probability"}
    mp = [(prob, y) for _, prob, y in decisive]
    mq = [(p["fair"], y) for p, _, y in decisive]
    b_o, b_m = brier(mp), brier(mq)
    l_o, l_m = log_loss(mp), log_loss(mq)
    claimed = sum(prob - p["fair"] for p, prob, _ in decisive) / n
    diffs = [y - p["fair"] for p, _, y in decisive]
    realised = sum(diffs) / n
    se = None
    if n >= 2:
        var = sum((d - realised) ** 2 for d in diffs) / (n - 1)
        se = math.sqrt(var / n)
    return {
        "n_decisive": n,
        "n_win": sum(1 for _, _, y in decisive if y == 1),
        "n_loss": sum(1 for _, _, y in decisive if y == 0),
        "logloss_model": round(l_o, 6),
        "logloss_market": round(l_m, 6),
        "brier_model": round(b_o, 6),
        "brier_market": round(b_m, 6),
        "brier_skill": round(1.0 - b_o / b_m, 6) if b_m else None,
        "claimed_edge": round(claimed, 6),
        "realised_edge": round(realised, 6),
        "edge_gap": round(realised - claimed, 6),
        "realised_edge_se": round(se, 6) if se is not None else None,
        "hit_rate": round(sum(y for _, _, y in decisive) / n, 6),
    }


def paired_bootstrap_ci(before_pairs, after_pairs, resamples=BOOTSTRAP_RESAMPLES,
                        seed=BOOTSTRAP_SEED):
    """95% CI on mean(per-pick after-log-loss minus before-log-loss).

    before_pairs / after_pairs are parallel lists of (p, y). Returns
    (mean_diff, lo, hi). Negative mean_diff = improvement. Deterministic
    (fixed seed 7, matching the gate file).
    """
    assert len(before_pairs) == len(after_pairs)
    n = len(before_pairs)

    def _ll(x, y):
        c = min(max(x, _EPS), 1.0 - _EPS)
        return -(y * math.log(c) + (1 - y) * math.log(1.0 - c))

    diffs = [_ll(a[0], a[1]) - _ll(b[0], b[1])
             for b, a in zip(before_pairs, after_pairs)]
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        s = sum(rng.choice(diffs) for _ in range(n)) / n
        means.append(s)
    means.sort()
    lo = means[int(0.025 * resamples)]
    hi = means[int(0.975 * resamples)]
    return round(sum(diffs) / n, 6), round(lo, 6), round(hi, 6)


def heldout_split(picks):
    """Held-out = CUMULATIVE: every scored day from 2026-12-02 onward.

    Approved by Peter 4 Dec 2026 (cumulative held-out decision): the
    held-out set is an expanding window — all decisive rows across all
    scored days from 2 Dec 2026 onward — instead of only the most recent
    scored day. Train = scored days before 2026-12-02 (1 Dec only, which
    contributes 0 decisive rows because p_raw is null there).
    The set only grows, never drops data, so a keep validated on it stays
    validated; the baseline is re-computed and re-pinned at each Sunday
    weekly review as new scored days land.
    """
    dates = sorted({p["date"] for p in picks})
    if not dates:
        return [], []
    held = [p for p in picks if p["date"] >= "2026-12-02"]
    train = [p for p in picks if p["date"] < "2026-12-02"]
    return train, held


if __name__ == "__main__":
    picks, src = load_picks()
    print(f"source: {src}")
    print(f"picks: {len(picks)}")
    train, held = heldout_split(picks)
    print(f"train days: {sorted({p['date'] for p in train})} n={len(train)}")
    print(f"held-out: {sorted({p['date'] for p in held})} n={len(held)}")
    print("BASELINE (held-out, current engine, delivered grades):")
    print(json.dumps(score_picks(held), indent=1))
    print("TRAIN (reference only — p_raw absent on 1 Dec):")
    print(json.dumps(score_picks(train), indent=1))
    if os.path.exists(DB_PATH):
        retro, rsrc = load_picks(use_retrospective=True)
        _, held_r = heldout_split(retro)
        print(f"SENSITIVITY (held-out, retrospective halves included) [{rsrc}]:")
        print(json.dumps(score_picks(held_r), indent=1))
