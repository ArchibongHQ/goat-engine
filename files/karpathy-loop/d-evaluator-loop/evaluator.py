#!/usr/bin/env python3
"""Frozen evaluator for the G.O.A.T. Karpathy Loop inner-loop dry run (Slice D).

EVALUATOR VERSION: evaluator-v1.0.5-2026-12-06 (see evaluator_pin.json).

Review fix 6 Dec 2026 (red-team HIGH, post-restart review): load_picks now
also verifies the held-out CONTENT digest and the snapshot file hash against
the pin and warns loudly on mismatch (warn-only — never a new failure mode).
No scoring arithmetic, gate, bootstrap, or seed changed; version stays
v1.0.5. See heldout_content_digest() below.

Decision 9 (Peter approved 6 Dec 2026): the hard H5 fail-loud assertion
is replaced by a re-pin workflow (repin.py). When a new scored day lands,
load_picks re-pins the evaluator (recomputes the baseline from the current
DB, updates evaluator_pin.json expected_input + heldout_content_digest and
baseline.json, with backups) and logs it loudly, instead of failing.
Shrinkage or incompleteness still fails loudly via IncompleteInputError.
The evaluator version stays v1.0.5 on a re-pin (expected-value advance
only, not a code change).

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
    (2 Dec–5 Dec at v1.0.5, n=926 decisive). Lower is better. The held-out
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
import hashlib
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
EVALUATOR_VERSION = "evaluator-v1.0.5-2026-12-06"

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
def load_picks(source="auto", use_retrospective=False, check=True):
    """Return (picks, source_used). DB wins when it exists; else snapshot.

    check=True (default): run the H5 completeness assertion. When a new
    scored day has landed, the assertion fails — and (Decision 9, Peter
    approved 6 Dec 2026) the failure is no longer terminal: the re-pin
    workflow (repin.py) re-pins the evaluator on GROWTH (counts up, date
    later, data complete) and load_picks proceeds; on SHRINKAGE or
    INCOMPLETENESS it still fails loudly via IncompleteInputError and no
    score is produced. check=False skips the assertion entirely — used
    only by repin.py's own CLI, which must see the raw input to decide
    whether a re-pin is due (calling the asserting path there would
    re-pin as a side effect and make --check-only meaningless).
    """
    # Decision 9: the expected input comes from the pin (the source of
    # truth), not from hard-coded counts. The hard-coded values are the
    # fallback only when the pin carries no expected_input (pre-migration
    # pin). evaluator.py's own module docstring records the v1.0.5
    # expected values (n_picks 1227, heldout_date 2026-12-05).
    expected = _pin_recorded("expected_input")
    if not isinstance(expected, dict) or "n_picks" not in expected \
            or "heldout_date" not in expected:
        expected = {"n_picks": 1227, "heldout_date": "2026-12-05"}

    def _assert_heldout_complete(picks, src):
        """A decisive held-out pick missing p_raw or fair is incomplete
        data, not design (1 Dec's null p_raw is on TRAIN rows, never
        held-out). assert_evaluator_input_complete checks counts/dates
        only, so this check runs alongside it; the checker re-checks it
        independently (assert_heldout_decisive). Raises
        IncompleteInputError on any missing decisive pick."""
        _, held = heldout_split(picks)
        missing = [p.get("eventId") for p in held
                   if p.get("outcome") in (1, 0)
                   and (p.get("p_raw") is None or p.get("fair") is None)]
        if missing:
            raise IncompleteInputError(
                f"{src}: {len(missing)} held-out pick(s) with a decisive "
                f"outcome are missing a model probability or fair price "
                f"(e.g. {missing[:3]}) — the held-out data is incomplete; "
                f"refusing to score a partial view")

    if source in ("auto", "db") and os.path.exists(DB_PATH):
        picks = _load_from_db(use_retrospective=use_retrospective)
        src = ("db:" + DB_PATH
               + ("[retrospective-halves]" if use_retrospective
                  else "[delivered-grades]"))
        # DB total for the scored days in the query (1 Dec v1_raw 134 +
        # 2 Dec main 125 + 3 Dec main 125 + 4 Dec main 228 + 5 Dec main 615
        # = 1227; evaluator_pin.json db_reconciliation, verified live
        # 6 Dec 2026). The query is restricted to the DELIVERED board per
        # day, so the count is stable as the DB grows with backfill rows —
        # but it ADVANCES when a new scored day lands (6 Dec main), and
        # (Decision 9) the re-pin workflow then re-pins instead of
        # failing: repin_if_grown re-pins on growth and raises
        # IncompleteInputError on shrinkage/incompleteness.
        if check:
            try:
                assert_evaluator_input_complete(picks, src, expected)
                _assert_heldout_complete(picks, src)
            except IncompleteInputError:
                # Lazy import (repin imports evaluator at top level; a
                # top-level import here would be circular).
                import repin
                repin.repin_if_grown(picks, src)
                # Re-pin succeeded: the pin now matches the input.
                # Re-run the assertions against the updated pin so the
                # returned picks are verified, not assumed.
                expected = _pin_recorded("expected_input") or expected
                assert_evaluator_input_complete(picks, src, expected)
                _assert_heldout_complete(picks, src)
        _warn_if_heldout_drifted(picks)
        return picks, src
    if source == "db":
        raise FileNotFoundError(f"DB not present: {DB_PATH}")
    with open(SNAPSHOT_PATH) as f:
        snap = json.load(f)
    picks = snap["picks"]
    src = "snapshot:" + SNAPSHOT_PATH
    # Snapshot n_picks is read from the manifest (the source of truth
    # for the file), never hard-coded. The snapshot carries the same
    # scored days as the DB (1 Dec 129 + 2 Dec 124 + 3 Dec 124 + 4 Dec 220
    # + 5 Dec 601 = 1198 is_pick rows; the 29-row gap vs the DB is the
    # known no_result rows outcomes.jsonl does not carry as is_pick,
    # non-decisive rows only — decisive counts match).
    if check:
        try:
            assert_evaluator_input_complete(
                picks, src,
                {"n_picks": snap["n_picks"],
                 "heldout_date": expected["heldout_date"]})
            _assert_heldout_complete(picks, src)
        except IncompleteInputError:
            import repin
            repin.repin_if_grown(picks, src)
            expected = _pin_recorded("expected_input") or expected
            assert_evaluator_input_complete(
                picks, src,
                {"n_picks": snap["n_picks"],
                 "heldout_date": expected["heldout_date"]})
            _assert_heldout_complete(picks, src)
    _warn_if_snapshot_hash_drifted()
    _warn_if_heldout_drifted(picks)
    return picks, src


def _load_from_db(use_retrospective=False):
    """Read pick rows from the historical DB, read-only (sqlite URI mode=ro).

    Join: pick_grades (delivered grades) + verdicts (raw_prob, confidence),
    on fixture_id + run_date, restricted to the DELIVERED board version per
    day — 1 Dec 'v1_raw' (134 picks; raw_prob null on all of them, which
    is why 1 Dec contributes 0 decisive rows to the log-loss baseline) and
    every later day's 'main' board (2 Dec 125, 3 Dec 125, 4 Dec 228,
    5 Dec 615). The 1 Dec 'v6_corrected' board (124 rows) and each day's
    'early' board are NOT joined: joining without the filter would
    double-count picks. The rule is written as a delivered-board rule (not
    an enumerated day list) so a new scored day's 'main' board is read
    automatically — the H5 n_picks/heldout_date assertion in load_picks()
    then fails loudly until the baseline is re-pinned at the weekly review.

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


# --- Pin verification (review fix 6 Dec 2026, red-team HIGH) ------------------
def heldout_content_digest(picks):
    """SHA-256 over the decisive held-out rows' scoring-relevant fields.

    The whole-DB file hash drifts on every 6-hourly loader refresh (DELETE +
    re-INSERT rewrites pages at identical counts — verified 6 Dec 2026: the
    DB hash moved 898ce244... -> 979e11de... at the 11:32 WAT refresh while
    every table count and the baseline stayed byte-identical), so a file hash
    cannot pin the scored content. This digest covers only the decisive
    held-out rows the baseline is computed from — (date, eventId, family,
    odds, p_raw, outcome), sorted — so a re-load of identical rows yields
    the identical digest, while any re-grade or row change is detected.
    market_type is deliberately NOT in the digest: the DB and the snapshot
    spell it differently for the same pick (DB "Goal Bounds" vs snapshot
    "goal_bounds_1-5+"), while family/odds/p_raw/outcome agree exactly —
    and scoring depends only on p_raw, fair=1/odds and outcome, so the
    digest covers exactly the scoring-relevant content. Pure function; the
    value is recorded in evaluator_pin.json as heldout_content_digest and in
    every experiment log entry. The snapshot branch and the DB branch must
    yield the same digest (decisive counts match exactly); a mismatch is
    itself a finding.
    """
    _, held = heldout_split(picks)
    rows = sorted(
        (p["date"], p["eventId"], p["family"], p["odds"],
         p["p_raw"], p["outcome"])
        for p in held if p["outcome"] in (1, 0)
    )
    h = hashlib.sha256()
    for row in rows:
        h.update(json.dumps(row, default=str).encode("utf-8") + b"\n")
    return h.hexdigest()


def _pin_recorded(key):
    """One value from evaluator_pin.json, or None when absent/unreadable."""
    try:
        with open(os.path.join(STAGING, "evaluator_pin.json")) as f:
            return json.load(f).get(key)
    except (OSError, ValueError):
        return None


def pin_heldout_digest():
    """Held-out content digest recorded in evaluator_pin.json, or None."""
    return _pin_recorded("heldout_content_digest")


def _warn_if_heldout_drifted(picks):
    """Loud warning (never fatal) when scored content differs from the pin.

    Warn-only by design: the held-out set legitimately advances when a new
    scored day lands before its Sunday re-pin, and the H5 assertion already
    fails loudly for that case. This warning catches the case the H5 counts
    cannot — same counts, different content (a re-grade rewriting rows at
    identical counts, or a poisoned row fooling maker and checker alike).
    """
    pinned = _pin_recorded("heldout_content_digest")
    if pinned is None:
        return
    live = heldout_content_digest(picks)
    if live != pinned:
        print(f"WARNING: held-out content digest {live[:12]}... != pin "
              f"{pinned[:12]}... — scored rows changed since the v1.0.5 pin. "
              f"Experiments run on unpinned data; the drift is recorded in "
              f"the experiment log entry, not fatal.",
              file=sys.stderr)


def _warn_if_snapshot_hash_drifted():
    """Loud warning (never fatal) when the snapshot file differs from the pin."""
    entry = _pin_recorded("snapshot")
    if not isinstance(entry, dict) or "sha256" not in entry:
        return
    h = hashlib.sha256()
    with open(SNAPSHOT_PATH, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != entry["sha256"]:
        print(f"WARNING: snapshot sha256 {h.hexdigest()[:12]}... != pin "
              f"{entry['sha256'][:12]}... — scored_picks_snapshot.json "
              f"changed since the pin; the snapshot branch scores unpinned "
              f"data.", file=sys.stderr)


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
