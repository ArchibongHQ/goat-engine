#!/usr/bin/env python3
"""verify_board.py — INDEPENDENT re-derivation verifier for a GOAT AI board.

Goal Verifier (NE5, 2 Dec 2026): the default slice is still the Top 10
and Top 40 slips' legs (ORACLE import item 6, first slice), but
--slips all verifies EVERY slip in slips.json AND every selection in
verdicts.json — the whole board, including the fixtures in no slip.
Board-only legs run under the pseudo-category "board-only" (not a slip
category; excluded from the D12 arithmetic check). The report carries
"verifier_name": "Goal Verifier" and "scope": "all" | "slice1".
Review pass 2 of REVIEW_PASSES = 2 (see below).

INDEPENDENCE (review H3 — this is the whole point):
  This file is a SEPARATE implementation. It shares ZERO imports with
  validate_board.py and with any analysis/booking module: it imports only
  the Python standard library, and it implements every formula from scratch
  in this file (Poisson probabilities, margin-removed de-vig, the rule-25 EV
  edge, half-win rates, shrinkage). It does not import, exec, or copy
  functions from validate_board.py, acquire.py, enrich_v2.py, distill.py,
  analyse_*.py, book_slips.py, build_report.py, or run_checklist.py.
  A test (tests/test_item6_verifier.py, test (e)) asserts this from the
  file's own import statements.

  The verdicts' structured fields (p_win/p_draw, p_win_h1/p_win_h2,
  raw_prob, raw_edge) are the COMPARISON TARGET, never an input. Every
  probability is re-derived from RAW data:
    - Win Either Half: raw half-level goals scored AND conceded per half
      (enrichment goal_timing_halves, from Sportradar gismo
      stats_season_fixtures), attack/defence blended, venue-side aware,
      shrunk to the league mean. NEVER from the verdict's p_win_h1/p_win_h2.
    - DNB / Double Chance: p_win/p_draw re-derived from the LIVE 1X2 market
      in events.json (margin-removed), NEVER from the verdict's p_win/p_draw.
    - Totals / Over (match, team, half): goals lambda from xG where present
      (FotMob season xG per match, rule 20), else league-relative
      attack/defence from the same half-level averages, shrunk to the
      league mean; P(Over line) from the Poisson, whole-number lines with
      the push as a refund (P(win) + 1/2 P(push)).
    - Asian Handicap: the same lambdas, scoreline enumeration.
    - Corners: last-5 corner for/against averages (enrichment
      non_goal_rates, from gismo match_statistics), blended, shrunk.
    - Both Halves Under 1.5 - No: half-level lambdas, P(at least one half
      has >= 2 goals).
  Where the raw data needed to re-derive a leg is absent, the leg is
  UNVERIFIABLE (listed separately, counts toward neither agree nor
  mismatch, flagged for the coordinator). Data is never invented.

FOOTBALL-DATA CROSS-CHECK (Use 2, ORACLE import item 6 addition):
  Where a fixture is covered by football-data.co.uk (21 divisions:
  E0 E1 E2 E3 SC0 SC1 SC2 SC3 D1 D2 SP1 SP2 I1 I2 F1 F2 N1 B1 P1 T1 G1),
  halves-family legs (Win Either Half, Both Halves) are ALSO checked
  against MEASURED rates computed from actual half-time scores
  (HTHG/HTAG/FTHG/FTAG) in the football-data CSVs (parsed.json rows):
  per-team half-win rates and per-team Both-Halves-No rates, shrunk to
  the division mean. This is a second INDEPENDENT source alongside the
  gismo half-level data. If the two sources disagree beyond tolerance,
  the leg is MISMATCH with both numbers shown. Where a fixture is NOT
  covered (cups, U21s, internationals — only 26/180 on 1 Dec), the
  football-data check is skipped and recorded as not_covered, never
  invented. The football-data tables are read from the directory given
  with --football-data (parsed.json + team_mapping.json + dryrun_*.json
  for coverage); the dry-run file is produced by item 4's loader
  (football_data/refresh.py) — see evidence_item6.md integration notes.

REVIEW_PASSES = 2 (review M1 — the defined referent in GOAT AI):
  Pass 1 = validate_board.py rule checks (plan §6 rules 13/17/19/21/22/
  24/25/26, machine-asserted on the merged board).
  Pass 2 = THIS verifier's re-derivation (this file).
  The pipeline runs pass 1, then pass 2; a board ships only when BOTH
  have run on the SAME merged board. Each pass records the board hash
  (sha256 over the canonical verdicts + slips JSON, printed by this
  script as board_hash). The pipeline computes the hash before pass 1
  and passes it here with --expect-hash; if the board changed between
  passes this script exits 2 (BOARD_CHANGED) and BOTH passes re-run.
  Pass 1 does not emit a hash itself, so the pipeline must compute it
  from the same two files (see integration notes in evidence_item6.md).

Tolerances (documented, not tuned to the board):
  - Win Either Half, recorded vs gismo re-derived P(either half): +/-5 pts
    (mandated by the item-6 brief).
  - DNB/DC EV edge, re-derived vs recorded raw_edge: +/-1.5 pts (rule 25);
    missing p_win/p_draw on the verdict = MISMATCH; a re-derived
    p_win/p_draw more than 5 pts from the recorded field is also MISMATCH.
  - Totals / AH / corners / half-totals / Both Halves, recorded raw_prob
    vs re-derived probability: +/-10 pts. The re-derivation carries
    model noise (Poisson from last-10 averages, no opposition-strength
    adjustment beyond the attack/defence blend, no Elo); +/-10 is the
    method-noise allowance. A gap beyond it is a real disagreement.
  - Football-data measured rates: +/-10 pts against the recorded value
    and against the gismo re-derivation. Measured rates rest on ~7-17
    matches per team (binomial SE ~8-14 pts even after shrinkage), so
    they are a second opinion with wider error bars, not a precision
    instrument.

Disagreement rule (ORACLE owner ruling 2026-10-21 P1, verified against
live repo HEAD 184ce80d — the proposal's drop+refill and the method doc
§11 are stale and do NOT apply): a method disagreement LABELS, it never
deletes. Both sides of the 25% threshold ship labelled. No leg is
ever dropped; safety failures are labelled (Under) or withhold the
board (duplicate eventId), and there is NO refill.
  mismatch_rate = MISMATCH / (AGREE + MISMATCH) over the slip legs.
  - 0% mismatched -> AGREE, exit 0.
  - 1..25% mismatched (rate <= 0.25; the threshold test is strict >) ->
    METHOD_DISAGREEMENT, exit 0. The mismatching legs ship LABELLED
    with their re-derived numbers; nothing is dropped, nothing refilled.
  - > 25% mismatched (rate > 0.25, strict) -> ENGINE_MISMATCH, exit 1.
    Safety-passing picks ship labelled ENGINE_MISMATCH.
  - SAFETY_WITHHELD (C1 delta, Peter's never-remove rule): NO leg is
    ever dropped by this verifier. The safety checks it can perform
    from its inputs are: (a) an Under-direction selection (plan rule
    17 — a restricted market) — the leg is LABELLED VERIFIER_FLAG and
    ships (the merged verifier's S5 swap is the repair; this verifier
    has no swap engine, so it labels); (b) the same eventId twice
    inside ONE slip category (one pick per fixture; the same leg
    appearing in Top 10 and Top 40 is the same leg verified once, not
    a duplicate) — an identity failure, so the WHOLE BOARD withholds
    (RESULT SAFETY_WITHHELD, exit 1) until the duplicate is fixed.
    Odds-verbatim and kickoff checks belong to pass 1
    (validate_board.py) and the merge, which hold the live book and
    the build time; this verifier does not re-check them. No refill
    exists, because nothing is removed.
  - UNVERIFIABLE legs count toward neither side and are listed for the
    coordinator. If NO leg is verifiable at all, exit 2.
  - D12 slip arithmetic (handover patch P-A6-01) and the D9 phantom
    check (P-A6-02) are REPORT-ONLY in slice 1: their findings are
    printed and recorded in the report JSON ("slip_arithmetic",
    "phantom_check") and never change the exit code. C1 decides
    whether either blocks.
  - Input errors (missing/unreadable files, unknown slip category,
    board changed since pass 1) -> exit 2.

Usage:
  python3 verify_board.py verdicts.json slips.json \\
      --events events.json --enrichment enrichment_v2.json \\
      [--football-data ~/workspace/daily-runs/2026-12-01/football_data] \\
      [--slips top_10,top_40|all] [--expect-hash <sha256>] \\
      [--include-eventIds sr:match:...,sr:match:...] [--out report.json]

  --include-eventIds checks extra fixtures (e.g. a demonstration leg)
  OUTSIDE the slip scope: they are reported under "demonstration" and
  never counted in the board verdict.
  No network calls are made by this script. Freshness comes from running
  it on the current run's freshly acquired files. Live gismo re-fetch
  is NOT wired in this slice: halves re-derivation consumes the
  acquisition step's already-fetched aggregates, and a verifier-side
  re-fetch would need the played-match ID lists that only the
  acquisition step holds (it would duplicate enrich_v2.py). Legs whose
  cached halves data is absent are UNVERIFIABLE, not guessed. The gismo
  base the acquisition step uses is
  https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/
  (match_statistics/{played_match_id}, stats_match_timeline/{id}).

Stdlib only. Read-only: this script never writes to the run folder
except for the optional --out report path given by the caller.
"""

import glob
import hashlib
import json
import math
import os
import sys

# ---------------------------------------------------------------------------
# Constants (documented choices, not tuned values)
# ---------------------------------------------------------------------------

TOL_HALVES_PTS = 5.0        # Win Either Half, recorded vs gismo (mandated)
TOL_EDGE_PTS = 1.5          # DNB/DC EV edge (rule 25)
TOL_FIELD_PTS = 5.0         # DNB/DC re-derived p_win/p_draw vs recorded
TOL_PROB_PTS = 10.0         # totals / AH / corners / half-totals / both halves
TOL_FD_PTS = 10.0           # football-data measured rates (small-sample noise)
SHRINK_K_HALVES = 5.0       # prior weight (matches) for lambda shrinkage
SHRINK_K_FD = 10.0          # prior weight (matches) for measured-rate shrinkage
MIN_POISSON_GOALS = 12      # scoreline enumeration cap (tail is negligible)
MISMATCH_LIMIT = 0.25       # mismatch share threshold (strict >): above
                            # it -> ENGINE_MISMATCH; at or below ->
                            # METHOD_DISAGREEMENT (labelled, exit 0)

FOOTBALL_DATA_DIVISIONS = (
    "E0", "E1", "E2", "E3", "SC0", "SC1", "SC2", "SC3", "D1", "D2",
    "SP1", "SP2", "I1", "I2", "F1", "F2", "N1", "B1", "P1", "T1", "G1",
)  # 21 divisions, not 22 (football-data README: no 22nd division exists)

GISMO_BASE = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/"
# Live gismo re-fetch is NOT wired in this slice (see module docstring).
# The constant is recorded here so the follow-up has the verified base URL.

# D12 slip arithmetic (handover patch P-A6-01): the approved 13 slip
# categories (Peter, 2 Dec 2026 ~08:47 WAT, replacing the old 22,
# plus xg_10, Peter-ordered 5 Dec 2026, plus nonsenior, D-17,
# Peter, 10 Dec 2026, plus Top 5 trial, F-329 11 Dec 2026),
# normalised the same way for the plan names and the file spellings.
# NE19: the old 22 names moved to RETIRED_SLIP_CATEGORIES below
# ("defensible10" and "overnight" carry over into the new 12, so they
# are approved, not retired).
APPROVED_SLIP_CATEGORIES = (
    # Strategy slips, 17 Dec 2026: 12 categories plus Lottery,
    # xG/NONSENIOR shadow, Overnight early-pass only.
    "3odds", "30oddsenhanced", "steady2", "steady5", "bold10", "bold20", "long50", "long100",
    "goalrush", "corners10", "halves10", "valuepicks",
    "bankertreble", "cleansheet",
    # Audit 18 Dec 2026: 3 new slips plus restored 3 odds and 3.0 Odds Enhanced, 21 categories.
    "evplussix", "verifiedthree", "pluslineawayfive",
    "lotteryticket", "xg10",
    "nonsenior", "overnight",
)
RETIRED_SLIP_CATEGORIES = (
    # Retired 1 Dec 2026: "All selections" as a slip, the two ladders,
    # and the Agree-only / Modify-only slips (Peter: no agree/modify
    # concept on the board).
    "allselections", "agreeonly", "modifyonly",
    "ladderover15", "ladderover25",
    # NE19: the old 22 slip categories retired 2 Dec 2026 when Peter
    # approved the 10-slip structure. "defensible10" and "overnight"
    # are NOT listed here -- they carry over into the approved 13.
    "strongest5", "top3treble", "3oddsslip", "top10singles",
    "bestvalue5", "valueaccamax10", "topbest20",
    "40best", "goals", "matchresult", "handicapdnb", "btts", "halves",
    "teamgoals", "corners", "cardsstats", "morning", "afternoon",
    "night", "highoddsacca",
    # Retired 17 Dec 2026 by the strategy slips set. "3odds"
    # was restored 18 Dec 2026, so it is approved, not retired.
    "top5", "100odds", "1000odds", "20000odds",
    "defensible10", "matchresult10",
)
SLIP_LEG_CAP = 50           # plan rule: 50-leg ceiling per slip
MEAN_TOL = 0.05             # mean recompute tolerance (2dp rounding)
LOW_N_MIN = 5               # sample-size flag threshold (plan minima:
                            # H2H 5 meetings; cards/shots min sample 5)
# Slice-1 scope keys are aliases, not plan section 14 names: the
# verifier is invoked with --slips top_10,top_40 and the corrected
# board's slips file is keyed top_10/top_40, while the daily slips
# file uses the display names ("Top 10 singles", "40 best").
SLIP_CATEGORY_ALIASES = {"top10": "top10singles", "top40": "40best"}


# ---------------------------------------------------------------------------
# Small numeric helpers (implemented here from scratch)
# ---------------------------------------------------------------------------

def _num(value):
    """A value as a float, or None when it is not a number."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def poisson_pmf(k, lam):
    if lam < 0 or k < 0:
        return 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def poisson_over(lam, line):
    """P(Over line) for a Poisson total with mean lam.

    Half lines: P(X > line). Whole-number lines: the push is a refund,
    value = P(win) + 1/2 * P(push) (plan rule 13(g)).
    """
    if lam is None or line is None:
        return None
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        p_win = 1.0 - sum(poisson_pmf(k, lam) for k in range(whole + 1))
        p_push = poisson_pmf(whole, lam)
        return p_win + 0.5 * p_push
    n = int(line) + 1
    return 1.0 - sum(poisson_pmf(k, lam) for k in range(n))


def poisson_win_half(lam_for, lam_against):
    """P(X > Y) with X ~ Pois(lam_for), Y ~ Pois(lam_against)."""
    total = 0.0
    for x in range(MIN_POISSON_GOALS + 1):
        px = poisson_pmf(x, lam_for)
        for y in range(x):
            total += px * poisson_pmf(y, lam_against)
    return total


def shrink(value, mean, n, k):
    """Shrink a rate toward a mean: (n*value + k*mean) / (n + k)."""
    if n is None or n <= 0:
        return mean
    return (n * value + k * mean) / (n + k)


def _derived_fields(result, n, rederived, odds, source=None):
    """Structured sample-size + re-derived edge fields (handover patch
    P-A6-03). The sample size behind a re-derivation and the re-derived
    EV edge, for C1's minimum-n rule (review M2: 5 of the 14 mismatches
    on the 1 Dec board rest on n=1 samples) and D4 work. These fields
    NEVER change the leg verdict in slice 1 — low_n only flags. n is
    None for market-derived legs (DNB/DC) and for xG-sourced totals
    (no halves sample behind the lambda). The re-derived edge is
    (p_rederived * odds - 1) * 100 in points — the RAW edge on the
    raw-1/odds basis. This helper has no market inventory, so it
    cannot margin-remove; the D4 block in goat_verifier_rederive
    recomputes the re-derived edge on the margin-removed basis from
    the live inventory. Under v4 (NE1) the D4 Edge component follows
    from the CALIBRATED edge, clip(edge, 0, 20) * 5; for the same leg
    the raw-edge delta equals the calibrated-edge delta (the band gap
    cancels — see rederived_combined_score), so this field's delta
    still tracks D4. The 123/123 verification on the 1 Dec board was
    under the pre-v4 raw-edge convention, while the Confidence
    component is NOT recomputed here (not invertible from board
    fields — see handover).
    """
    result["n"] = n
    result["low_n"] = n is not None and n < LOW_N_MIN
    if source is not None:
        result["lambda_source"] = source
    if rederived is not None and odds is not None:
        result["rederived_edge"] = round((rederived * odds - 1.0) * 100, 1)


def parse_line(text):
    """A totals/AH line (e.g. 2.5, 1, 0.5) out of a specifier/outcome."""
    if text is None:
        return None
    import re as _re
    m = _re.search(r"(-?\d+(?:\.\d+)?)", str(text))
    return float(m.group(1)) if m else None


def _devig_power_1x2(inv):
    """Power de-vig of 1X2 inverse odds (local implementation).

    p_i = pi_i ** e, e solved so sum(p_i) == 1 by bisection (100-iteration
    cap). e > 1 shrinks small probabilities proportionally more
    (favourite-longshot bias correction). Falls back to proportional
    when no root brackets, exactly as the market-model verifier's
    devig_power does. Kept local — this file shares zero imports with
    any analysis/verification module (independence, review H3)."""
    if sum(inv.values()) <= 1.0:
        s = sum(inv.values())
        return {key: val / s for key, val in inv.items()}

    def total(e):
        return sum(v ** e for v in inv.values())

    lo, hi = 1.0, 2.0
    while total(hi) > 1.0 and hi < 64.0:
        hi *= 2.0
    if total(hi) > 1.0:
        s = sum(inv.values())
        return {key: val / s for key, val in inv.items()}
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if total(mid) > 1.0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    e = 0.5 * (lo + hi)
    out = {key: v ** e for key, v in inv.items()}
    s = sum(out.values())
    return {key: v / s for key, v in out.items()}


def devig_1x2(outcomes):
    """Margin-removed 1X2 probabilities from Home/Draw/Away odds.

    Power de-vig (D2 live method, 3 Dec 2026, Peter-approved, re-pinned
    6 Dec Option A) — the same method the engine grading/CLV path, the
    market-model verifier, the re-derivation and the swap path all use.
    This layer used to be proportional, the one remaining proportional
    holdout in the verifier family (the 6 Dec price-alignment switch
    covered the market-model side but not this file). Proportional and
    power disagree beyond this file's own +/-1.5pt DNB/DC tolerance on
    about half the 7 Dec DNB legs (median DNB edge gap 1.46pp, max
    7.48pp), so the two methods cannot both be right about the same
    leg. Proportional survives only as the no-root fallback inside
    _devig_power_1x2. Local implementation, stdlib only — the file's
    zero-shared-import independence rule is unchanged."""
    if not isinstance(outcomes, dict):
        return None
    inv = {}
    for key in ("Home", "Draw", "Away"):
        odds = _num(outcomes.get(key))
        if odds is None or odds <= 1.0:
            return None
        inv[key] = 1.0 / odds
    total = sum(inv.values())
    if total <= 0:
        return None
    return _devig_power_1x2(inv)


def board_hash(verdicts, slips):
    canon = json.dumps({"verdicts": verdicts, "slips": slips},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Input loading (fresh parsers written for this file)
# ---------------------------------------------------------------------------

def load_json(path, what):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def verdict_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("verdicts"), list):
        return data["verdicts"]
    raise ValueError("verdicts file is not a list and has no 'verdicts' list")


# Canonical slip keys used by the crons (--slips top_10,top_40) and the
# display names the slips builder writes ("Top 10 singles", "40 best").
# Both spellings resolve to the canonical key so the report shape is
# stable whichever spelling a run passes or the file carries.
# (F-A6-04, 1 Dec 2026: the cron bodies pass top_10,top_40 but the daily
# slips.json carries display names; without this, slip_legs() raised and
# pass 2 exited 2 INPUT_ERROR on the first live run.)
SLIP_ALIASES = {
    "top_10": "Top 10 singles",
    "top_40": "40 best",
}
_SLIP_DISPLAY_TO_CANONICAL = {v: k for k, v in SLIP_ALIASES.items()}


def slip_legs(data, wanted):
    """{canonical_category: [leg, ...]} for the wanted categories.

    Handles the daily shape {slips: [{name, legs}]}, the re-run shape
    {name: {legs}}, and a bare list [{name, legs}]. Legs are leg dicts
    (bare eventId strings are accepted too).

    A wanted name may use either the canonical key (top_10, top_40) or
    the display name the slips builder writes ("Top 10 singles",
    "40 best"); the result is always keyed by the canonical name. An
    unknown category still raises ValueError (strictness preserved).
    """
    out = {}
    cats = []
    if isinstance(data, dict) and isinstance(data.get("slips"), list):
        for entry in data["slips"]:
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                cats.append((entry.get("name"), entry["legs"]))
    elif isinstance(data, dict):
        for name, entry in data.items():
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                cats.append((name, entry["legs"]))
    elif isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                cats.append((entry.get("name"), entry["legs"]))
    have = {name: legs for name, legs in cats}
    for name in wanted:
        canonical = _SLIP_DISPLAY_TO_CANONICAL.get(name, name)
        legs = have.get(canonical)
        if legs is None:
            legs = have.get(SLIP_ALIASES.get(canonical))
        if legs is None:
            raise ValueError("slips file has no category %r (has: %s)"
                             % (name, sorted(have)))
        out[canonical] = legs
    return out



def _norm_category(name):
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _slip_entries(data):
    """{category name: entry dict} for a slips file, either shape."""
    out = {}
    if isinstance(data, dict) and isinstance(data.get("slips"), list):
        for entry in data["slips"]:
            if isinstance(entry, dict):
                out[entry.get("name")] = entry
    elif isinstance(data, dict):
        for name, entry in data.items():
            if isinstance(entry, dict):
                out[name] = entry
    elif isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict):
                out[entry.get("name")] = entry
    return out


def _ranking_score(leg, verdict):
    """The score a slip is ranked by: the leg's corrected_score when
    present (the corrected board ranks by corrected_score — DNB EV and
    halves corrections applied), else combined_score, from the leg
    first and the verdict second. Returns None when no score exists.
    """
    for source in (leg, verdict):
        if isinstance(source, dict):
            for key in ("corrected_score", "combined_score"):
                value = _num(source.get(key))
                if value is not None:
                    return value
    return None


def check_slip_arithmetic(slips_raw, wanted, by_id):
    """D12 slip arithmetic (handover patch P-A6-01).

    Per wanted category: leg count <= 40; the category is one of the
    approved 13 (retired names are a finding); legs are ranked by the
    ranking score, non-increasing; a recorded mean_combined_score
    recomputes as the mean of the ranking scores OR of combined_score
    within 0.05 — the recorded field is ambiguous (on the 1 Dec board
    it equals mean(corrected), not mean(combined)), so both bases are
    accepted and the basis that matched is recorded. The combined-odds
    product is NOT checked here: the slips file carries no recorded
    combined-odds field, so there is nothing to recompute against —
    C1 checks the product against booking_<date>.json, which records
    combined odds per slip. Returns a report dict; findings never
    change the exit code in slice 1 (report-only).
    """
    entries = _slip_entries(slips_raw)
    findings = []
    categories = {}
    for name in wanted:
        entry = entries.get(name)
        legs = []
        if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
            legs = entry["legs"]
        info = {"legs": len(legs), "leg_count_ok": len(legs) <= SLIP_LEG_CAP,
                "category_ok": SLIP_CATEGORY_ALIASES.get(
                    _norm_category(name), _norm_category(name)
                    ) in APPROVED_SLIP_CATEGORIES,
                "ranking_ok": True, "mean_ok": True, "mean_recorded": None,
                "mean_recomputed": None, "mean_basis": None}
        if len(legs) > SLIP_LEG_CAP:
            findings.append("%s has %d legs (> %d-leg ceiling)"
                            % (name, len(legs), SLIP_LEG_CAP))
        norm = SLIP_CATEGORY_ALIASES.get(_norm_category(name),
                                         _norm_category(name))
        if norm in RETIRED_SLIP_CATEGORIES:
            findings.append("%s is a retired slip category — must not be built"
                            % name)
        elif norm not in APPROVED_SLIP_CATEGORIES:
            findings.append("%s is not one of the approved strategy slip categories"
                            % name)
        scores = []
        combined = []
        for leg in legs:
            event_id = leg if isinstance(leg, str) else (leg or {}).get("eventId")
            verdict = by_id.get(event_id)
            scores.append(_ranking_score(leg, verdict))
            combo = None
            if isinstance(leg, dict):
                combo = _num(leg.get("combined_score"))
            if combo is None and isinstance(verdict, dict):
                combo = _num(verdict.get("combined_score"))
            combined.append(combo)
        scored = [(idx, s) for idx, s in enumerate(scores) if s is not None]
        for (i1, s1), (i2, s2) in zip(scored, scored[1:]):
            if s1 + 1e-9 < s2:
                info["ranking_ok"] = False
                findings.append("%s is not ranked by score: leg %d (%.1f) "
                                "is below leg %d (%.1f)"
                                % (name, i1, s1, i2, s2))
                break
        recorded = None
        if isinstance(entry, dict):
            recorded = _num(entry.get("mean_combined_score"))
        if recorded is not None:
            cands = {}
            known = [s for s in scores if s is not None]
            known_c = [c for c in combined if c is not None]
            if known:
                cands["ranking"] = sum(known) / len(known)
            if known_c:
                cands["combined"] = sum(known_c) / len(known_c)
            if cands:
                basis, best = min(cands.items(),
                                  key=lambda kv: abs(kv[1] - recorded))
                info["mean_recorded"] = recorded
                info["mean_recomputed"] = round(best, 2)
                info["mean_basis"] = basis
                if abs(best - recorded) > MEAN_TOL:
                    info["mean_ok"] = False
                    findings.append("%s mean_combined_score %.2f != "
                                    "recomputed %.2f"
                                    % (name, recorded, best))
        categories[name] = info
    return {"ok": not findings, "categories": categories,
            "findings": findings}


def event_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("events"), list):
        return data["events"]
    raise ValueError("events file is not a list and has no 'events' list")


def find_1x2(event):
    """The plain 1X2 market (id '1', name exactly '1X2') outcomes, or None."""
    markets = (event.get("odds") or {}).get("markets") or []
    for market in markets:
        if not isinstance(market, dict):
            continue
        if str(market.get("id")) == "1" and market.get("name") == "1X2":
            outcomes = market.get("outcomes")
            if isinstance(outcomes, dict):
                return outcomes
    return None


# ---------------------------------------------------------------------------
# League means from the enrichment file (shrinkage targets, computed here)
# ---------------------------------------------------------------------------

def league_half_means(enrichment):
    """Per-league mean half goal rates (for/against, H1/H2), plus global."""
    per_league = {}
    all_rows = []
    for record in enrichment.values():
        if not isinstance(record, dict):
            continue
        halves = record.get("goal_timing_halves") or {}
        row = []
        ok = True
        for side in ("home", "away"):
            side_data = halves.get(side) or {}
            vals = [side_data.get("avg_1h_goals_for"),
                    side_data.get("avg_2h_goals_for"),
                    side_data.get("avg_1h_goals_against"),
                    side_data.get("avg_2h_goals_against")]
            if any(v is None for v in vals):
                ok = False
                break
            row.append(tuple(float(v) for v in vals))
        if not ok:
            continue
        # Average the two sides' (for, against) pairs per half.
        mean_row = (
            (row[0][0] + row[1][0]) / 2.0,   # mean 1H goals for
            (row[0][1] + row[1][1]) / 2.0,   # mean 2H goals for
            (row[0][2] + row[1][2]) / 2.0,   # mean 1H goals against
            (row[0][3] + row[1][3]) / 2.0,   # mean 2H goals against
        )
        all_rows.append(mean_row)
        per_league.setdefault(record.get("league"), []).append(mean_row)
    def mean(rows):
        n = len(rows)
        return tuple(sum(r[i] for r in rows) / n for i in range(4))
    result = {league: mean(rows) for league, rows in per_league.items()
              if len(rows) >= 3}
    result["__global__"] = mean(all_rows) if all_rows else (0.6, 0.65, 0.6, 0.65)
    return result


def league_corner_mean(enrichment):
    """Mean team corners per match across the enrichment set."""
    vals = []
    for record in enrichment.values():
        if not isinstance(record, dict):
            continue
        rates = record.get("non_goal_rates") or {}
        for side in ("home", "away"):
            side_data = rates.get(side) or {}
            matches = side_data.get("per_match") or []
            usable = [m for m in matches if isinstance(m, dict) and m.get("usable")]
            if not usable:
                continue
            corners = [float(m["corners_for"]) for m in usable
                       if _num(m.get("corners_for")) is not None]
            if corners:
                vals.append(sum(corners) / len(corners))
    return sum(vals) / len(vals) if vals else 4.6


# ---------------------------------------------------------------------------
# Raw-data re-derivation (all from the enrichment / events records)
# ---------------------------------------------------------------------------

def half_lambdas(record, league_means):
    """Per-half goal lambdas (home, away) for H1 and H2, shrunk to league.

    lambda_home_h = (home goals-for in half h + away goals-against in
    half h) / 2, and symmetrically for away — goals scored AND conceded
    per half (plan rule 13(b)). Returns (lambdas, n_matches) or None
    when the record carries no half-level data at all.
    """
    halves = (record or {}).get("goal_timing_halves") or {}
    home = halves.get("home") or {}
    away = halves.get("away") or {}
    if home.get("avg_1h_goals_for") is None or away.get("avg_1h_goals_for") is None:
        return None
    n = min(_num(home.get("matches")) or 0, _num(away.get("matches")) or 0)
    league = league_means.get(record.get("league")) or league_means["__global__"]
    out = {}
    for half, num in (("h1", 1), ("h2", 2)):
        hf = float(home["avg_%dh_goals_for" % num])
        ha = float(home["avg_%dh_goals_against" % num])
        af = float(away["avg_%dh_goals_for" % num])
        aa = float(away["avg_%dh_goals_against" % num])
        mean = league[0 if half == "h1" else 1]
        out[half] = (
            shrink((hf + aa) / 2.0, mean, n, SHRINK_K_HALVES),
            shrink((af + ha) / 2.0, mean, n, SHRINK_K_HALVES),
        )
    return out, int(n)


def _explicit_matches(record, side):
    """Explicit matches played for one side from the record, or None.

    Reads ONLY an explicit "matches" cell: football-data season_rates
    "matches" on a record-level fd block, or a "matches" cell on the
    match_performance block. League points are never read here (D25).
    """
    for block in (record.get("football_data") or {},
                  record.get("fd") or {}):
        teams = (block or {}).get("teams") or {}
        rates = ((teams.get(side) or {}).get("season_rates") or {})
        m = rates.get("matches")
        if isinstance(m, (int, float)):
            return float(m)
    perf = ((record.get("enrichment") or {}).get("match_performance") or {})
    m = ((perf.get(side) or {}).get("matches") or {}).get("value")
    if isinstance(m, (int, float)):
        return float(m)
    m2 = (perf.get(side) or {}).get("matches")
    if isinstance(m2, (int, float)):
        return float(m2)
    return None


def xg_lambdas(record, matches_home=None, matches_away=None):
    """Per-match xG lambdas (home, away) from FotMob season xG totals.

    D25: matches played must be supplied explicitly (football-data
    season_rates "matches" via the caller). NEVER derived from league
    points — league points are not a sufficient statistic for skill
    under 3-for-a-win (Q18) and must never enter a rating. Both teams
    need numeric season xG, xGA and an explicit match count in the
    sane range (5..40). Returns (lam_home, lam_away) or None. The
    season totals are the packet's xG form (rule 20: xG first where
    available). When no explicit count is available the fixture drops
    out of the xG path and total_lambdas() falls back to halves.
    """
    try:
        perf = record["enrichment"]["match_performance"]
        attack = record["enrichment"]["attacking"]
        defence = record["enrichment"]["defensive"]
    except (KeyError, TypeError):
        return None
    # D25: matches played must be supplied explicitly (football-data
    # season_rates "matches" via the caller, or an explicit "matches"
    # cell on the record) — NEVER derived from league points (Q18).
    # When no explicit count is available the fixture drops out of the
    # xG path and total_lambdas() falls back to the halves path.
    if matches_home is None:
        matches_home = _explicit_matches(record, "home")
    if matches_away is None:
        matches_away = _explicit_matches(record, "away")
    per_match = {}
    for side, matches in (("home", matches_home), ("away", matches_away)):
        xg = _num((attack.get(side) or {}).get("xg", {}).get("value"))
        xga = _num((defence.get(side) or {}).get("xga", {}).get("value"))
        if None in (xg, xga) or matches is None:
            return None
        if matches < 5 or matches > 40:
            return None
        per_match[side] = (xg / matches, xga / matches)
    lam_home = (per_match["home"][0] + per_match["away"][1]) / 2.0
    lam_away = (per_match["away"][0] + per_match["home"][1]) / 2.0
    return lam_home, lam_away


def total_lambdas(record, league_means, matches_home=None,
                    matches_away=None):
    """Match goal lambdas (home, away) with the source used.

    Returns (lam_home, lam_away, source, n) where source is 'xg' or
    'halves'. xG first where present (rule 20); otherwise the
    league-relative attack/defence blend from the half-level averages.
    """
    xg = xg_lambdas(record, matches_home=matches_home,
                        matches_away=matches_away)
    halves = half_lambdas(record, league_means)
    if xg is not None:
        return xg[0], xg[1], "xg", (halves[1] if halves else 0)
    if halves is None:
        return None
    lambdas, n = halves
    lam_home = lambdas["h1"][0] + lambdas["h2"][0]
    lam_away = lambdas["h1"][1] + lambdas["h2"][1]
    return lam_home, lam_away, "halves", n


def corner_lambda(record, side, corner_mean):
    """Expected corners for one team: (for + opponent against) / 2, shrunk."""
    rates = (record or {}).get("non_goal_rates") or {}
    own = rates.get(side) or {}
    other = rates.get("away" if side == "home" else "home") or {}
    def avg_corners(data):
        matches = data.get("per_match") or []
        usable = [m for m in matches if isinstance(m, dict) and m.get("usable")]
        if not usable:
            return None, 0
        fors = [_num(m.get("corners_for")) for m in usable]
        fors = [f for f in fors if f is not None]
        against = [_num(m.get("corners_against")) for m in usable]
        against = [a for a in against if a is not None]
        if not fors or not against:
            return None, 0
        return (sum(fors) / len(fors), sum(against) / len(against)), len(usable)
    own_avg, n_own = avg_corners(own)
    other_avg, n_other = avg_corners(other)
    if own_avg is None or other_avg is None:
        return None, 0
    raw = (own_avg[0] + other_avg[1]) / 2.0
    n = min(n_own, n_other)
    return shrink(raw, corner_mean, n, SHRINK_K_HALVES), n


def half_win_probability(lambdas, side):
    """P(win H1), P(win H2) for one side from the half lambdas."""
    p1 = poisson_win_half(lambdas["h1"][0] if side == "home" else lambdas["h1"][1],
                          lambdas["h1"][1] if side == "home" else lambdas["h1"][0])
    p2 = poisson_win_half(lambdas["h2"][0] if side == "home" else lambdas["h2"][1],
                          lambdas["h2"][1] if side == "home" else lambdas["h2"][0])
    return p1, p2


# ---------------------------------------------------------------------------
# Football-data measured rates (second independent source, Use 2)
# ---------------------------------------------------------------------------

class FootballData(object):
    """Measured half-level rates from football-data.co.uk CSV rows.

    Reads parsed.json (per-match HTHG/HTAG/FTHG/FTAG rows), team_mapping.json
    (football-data name -> Sportradar name) and dryrun_*.json (per-fixture
    coverage + division). A fixture is covered only if the dry-run block
    for its eventId says covered=true. Uncovered fixtures return
    status 'not_covered' and are never given invented rates.
    """

    def __init__(self, directory):
        self.directory = directory
        self.available = False
        self.reason = ""
        self.rows = {}
        self.mapping = {}
        self.coverage = {}
        try:
            with open(os.path.join(directory, "parsed.json"),
                      encoding="utf-8") as handle:
                parsed = json.load(handle)
            divisions = parsed.get("divisions") or {}
            for div, data in divisions.items():
                self.rows[div] = data.get("rows") or []
            with open(os.path.join(directory, "team_mapping.json"),
                      encoding="utf-8") as handle:
                mapping_doc = json.load(handle)
            self.mapping = mapping_doc.get("mapping") or {}
            dryruns = sorted(glob.glob(os.path.join(directory, "dryrun_*.json")))
            if dryruns:
                with open(dryruns[-1], encoding="utf-8") as handle:
                    dryrun = json.load(handle)
                for block in dryrun.get("blocks") or []:
                    if isinstance(block, dict) and block.get("eventId"):
                        self.coverage[block["eventId"]] = block
            self.available = True
        except Exception as exc:  # unreadable tables: fd check unavailable
            self.reason = "%s: %s" % (type(exc).__name__, exc)

    def division_for(self, event_id):
        """(covered, division) for a fixture, or (False, None)."""
        block = self.coverage.get(event_id)
        if not block:
            return False, None
        if not block.get("covered"):
            return False, None
        division = block.get("division")
        if division not in FOOTBALL_DATA_DIVISIONS:
            return False, None
        return True, division

    def _fd_name(self, sportradar_name):
        for fd_name, sr_name in self.mapping.items():
            if sr_name == sportradar_name:
                return fd_name
        return None

    @staticmethod
    def _half_goals(row):
        hth, hta = _num(row.get("HTHG")), _num(row.get("HTAG"))
        fth, fta = _num(row.get("FTHG")), _num(row.get("FTAG"))
        if None in (hth, hta, fth, fta):
            return None
        return hth, hta, fth - hth, fta - hta

    def _league_half_win(self, division, venue):
        """League mean P(win H1), P(win H2) for home/away teams."""
        w1 = w2 = n = 0
        for row in self.rows.get(division, []):
            goals = self._half_goals(row)
            if goals is None:
                continue
            h1h, h1a, h2h, h2a = goals
            if venue == "home":
                w1 += 1 if h1h > h1a else 0
                w2 += 1 if h2h > h2a else 0
            else:
                w1 += 1 if h1a > h1h else 0
                w2 += 1 if h2a > h2h else 0
            n += 1
        if n == 0:
            return None
        return n, w1 / n, w2 / n

    def half_win_rates(self, team, division, venue):
        """Measured, shrunk P(win H1), P(win H2) for a team in a venue role.

        Returns (p1, p2, n) or None when the team/division has no rows.
        """
        fd_name = self._fd_name(team)
        if fd_name is None:
            return None
        league = self._league_half_win(division, venue)
        if league is None:
            return None
        _, league_p1, league_p2 = league
        w1 = w2 = n = 0
        for row in self.rows.get(division, []):
            is_home = row.get("HomeTeam") == fd_name
            is_away = row.get("AwayTeam") == fd_name
            if venue == "home" and not is_home:
                continue
            if venue == "away" and not is_away:
                continue
            goals = self._half_goals(row)
            if goals is None:
                continue
            h1h, h1a, h2h, h2a = goals
            if venue == "home":
                w1 += 1 if h1h > h1a else 0
                w2 += 1 if h2h > h2a else 0
            else:
                w1 += 1 if h1a > h1h else 0
                w2 += 1 if h2a > h2h else 0
            n += 1
        if n == 0:
            return None
        p1 = shrink(w1 / n, league_p1, n, SHRINK_K_FD)
        p2 = shrink(w2 / n, league_p2, n, SHRINK_K_FD)
        return p1, p2, n

    def _league_both_halves_no(self, division):
        n = count = 0
        for row in self.rows.get(division, []):
            goals = self._half_goals(row)
            if goals is None:
                continue
            h1h, h1a, h2h, h2a = goals
            if (h1h + h1a) >= 2 or (h2h + h2a) >= 2:
                count += 1
            n += 1
        if n == 0:
            return None
        return n, count / n

    def both_halves_no_rate(self, home_team, away_team, division):
        """Measured, shrunk P(Both Halves Under 1.5 = No) for a fixture.

        Per-team measured No-rate (fraction of the team's matches where
        at least one half had >= 2 total goals), each shrunk to the
        division rate, then averaged across the two teams. Returns
        (rate, n_home, n_away) or None.
        """
        league = self._league_both_halves_no(division)
        if league is None:
            return None
        _, league_rate = league
        rates = []
        counts = []
        for team in (home_team, away_team):
            fd_name = self._fd_name(team)
            if fd_name is None:
                return None
            n = count = 0
            for row in self.rows.get(division, []):
                if row.get("HomeTeam") != fd_name and row.get("AwayTeam") != fd_name:
                    continue
                goals = self._half_goals(row)
                if goals is None:
                    continue
                h1h, h1a, h2h, h2a = goals
                if (h1h + h1a) >= 2 or (h2h + h2a) >= 2:
                    count += 1
                n += 1
            if n == 0:
                return None
            rates.append(shrink(count / n, league_rate, n, SHRINK_K_FD))
            counts.append(n)
        return (rates[0] + rates[1]) / 2.0, counts[0], counts[1]


# ---------------------------------------------------------------------------
# Per-leg verification
# ---------------------------------------------------------------------------

def recorded_probability(verdict, market, outcome):
    """The verdict's recorded probability for the selection, as a fraction.

    For Win Either Half: from p_win_h1/p_win_h2 when both are present and
    valid (P(either) = 1 - (1-p1)(1-p2)); otherwise from raw_prob.
    Otherwise: raw_prob (stored as a percent on the board).
    Returns None when the verdict records no usable probability.
    """
    if "Win Either Half" in (market or ""):
        p1 = _num(verdict.get("p_win_h1"))
        p2 = _num(verdict.get("p_win_h2"))
        if p1 is not None and p2 is not None and 0.0 <= p1 <= 1.0 and 0.0 <= p2 <= 1.0:
            return 1.0 - (1.0 - p1) * (1.0 - p2)
    raw = _num(verdict.get("raw_prob"))
    if raw is None:
        return None
    if raw > 1.0:  # stored as a percent
        return raw / 100.0
    return raw


def _is_gg_no(market, outcome, family=None):
    # Local mirror of market_register.is_gg_no: this verifier is
    # stdlib only with zero shared imports by design, so it cannot
    # import the shared classifier. Keep the two in step; the GG-No
    # ban tests pin both.
    m = (market or "").strip().lower()
    o = (outcome or "").strip().lower()
    fam = (family or "").strip().lower()
    if fam in ("btts", "gg_ng", "both_teams_to_score") and o in ("no", "n"):
        return True
    if not any(marker in m for marker in
               ("gg/ng", "btts", "both teams to score", "both teams")):
        return False
    oc = o.replace(" ", "")
    return (oc in ("no", "n", "ggno", "bttsno") or oc.startswith("no(")
            or oc.endswith(("&no", "&ggno", "&bttsno")))


def _is_under_direction(verdict):
    """True when the verdict's selection is an Under-direction market
    (plan rule 17 — a restricted market, a hard safety failure).

    Narrow by design: this mirrors rule 17 only for the families the
    verifier checks (totals / asian_totals Under, BTTS No, Both Halves
    Under 1.5 Yes). Pass 1 (validate_board.py) is the authoritative
    rule-17 enforcement across every family spelling; this check exists
    so pass 2 can flag a restricted leg even if pass 1 missed it.
    """
    family = (verdict.get("market_family") or "").strip().lower()
    # Local mirror of market_register.is_under_direction: this
    # verifier is stdlib only with zero shared imports by design,
    # so it cannot import the shared classifier. Keep the two in
    # step; the ban parity tests pin both. Shape set: outcome
    # Under, GG-No, compound Under or NG tokens, exact zero
    # goals, Both Halves Under Yes, Both Halves Over No, Or
    # Under combos, Or Over or Or GG No complements, low Goal
    # Bounds and exact low ranges, excluded open tail, To Score
    # In Both Halves No, To Win Either Half No. Both Halves
    # Under 1.5 No is allowed (Peter, 24 Dec 2026).
    m = (verdict.get("market") or "").strip().lower()
    o = (verdict.get("outcome") or "").strip().lower()
    if o.startswith("under") or o == "u":
        return True
    if o.replace(" ", "").replace("-", "") in ("ggno", "bttsno"):
        return True
    if m in ("gg", "btts") and o in ("no", "ng"):
        return True
    tokens = [t.strip("()/&-") for t in o.replace("/", " ").split()]
    if "under" in tokens and not o.startswith("over"):
        return True
    if "ng" in tokens:
        return True
    if ("exact goals" in m or "multigoals" in m) \
            and o in ("0", "no goal"):
        return True
    if "which team to score" in m and o == "none":
        return True
    if "both halves under" in m and o == "yes":
        return True
    if "both halves over" in m and o == "no":
        return True
    if "or under" in m and not (
            "over or under" in m and o.startswith("over")):
        return True
    if o == "no" and (" or over " in m or m.endswith(" or gg/ng")):
        return True
    if "or under" in o:
        return True
    if _is_gg_no(verdict.get("market"), verdict.get("outcome"),
                 family):
        return True
    if family in ("totals", "asian_totals", "team_totals") \
            and o.startswith("under"):
        return True
    if ("total" in m or "over/under" in m or "o/u" in m) \
            and "under" in o:
        return True
    low_bounds = ("0-1", "0-2", "0", "1-2")
    if "goal bounds" in m and o.replace(" ", "") in low_bounds:
        return True
    if ("exact goals" in m or "multigoals" in m
            or "goal range" in m) and (
            o == "no goal" or o.replace(" ", "") in low_bounds):
        return True
    if "excluded" in m and o.replace(" ", "").endswith("+"):
        return True
    if "to score in both halves" in m and o == "no":
        return True
    if "to win either half" in m and o == "no":
        return True
    if "result" in m and "total goals" in m and "under" in o:
        return True
    return False


def safety_failures(verdict):
    """Hard safety failures for one verdict (ORACLE §11.2 analogues
    this verifier can check from its inputs). Returns a list of reasons
    (empty = no safety failure). C1 delta: a safety failure no longer
    DROPS the leg — the leg is labelled VERIFIER_FLAG and ships (the
    merged verifier's S5 swap is the repair); only a duplicate eventId
    withholds the board, and that is a board-level WITHHELD, not a drop.
    """
    failures = []
    if _is_under_direction(verdict):
        failures.append(
            "Under-direction selection (plan rule 17 — restricted market)")
    return failures


def classify_leg(verdict, leg, event, record, league_means, corner_mean,
                 football_data):
    """Re-derive one slip leg. Returns a result dict.

    verdict fields are the comparison target only; nothing below reads a
    verdict field as a model input (the only verdict reads are the
    recorded probability / edge / odds used for the comparison).
    """
    home = verdict.get("home")
    away = verdict.get("away")
    market = verdict.get("market") or ""
    family = verdict.get("market_family") or ""
    outcome = str(verdict.get("outcome") or "")
    odds = _num(verdict.get("odds"))
    event_id = verdict.get("eventId")
    tag = "%s v %s" % (home, away)
    result = {
        "eventId": event_id, "fixture": tag, "market": market,
        "outcome": outcome, "odds": odds, "family": family,
        "fd_status": "not_checked",
        "n": None, "low_n": False, "rederived_edge": None,
    }
    recorded = recorded_probability(verdict, market, outcome)
    result["recorded_prob"] = (round(recorded * 100, 1)
                               if recorded is not None else None)

    def mismatch(reason, **extra):
        result.update(extra)
        result["verdict"] = "MISMATCH"
        result["reason"] = reason
        return result

    def agree(**extra):
        result.update(extra)
        result["verdict"] = "AGREE"
        result["reason"] = "re-derived values agree within tolerance"
        return result

    def unverifiable(reason, **extra):
        result.update(extra)
        result["verdict"] = "UNVERIFIABLE"
        result["reason"] = reason
        return result

    # HEAD merge #296 lesson (ORACLE 1 Dec 06:00 verifier crash): a
    # bare-string enrichment record (e.g. a story leg's bare favourite
    # side, fav = 'home') indexed as a dict raises TypeError and failed
    # ALL 302 legs, because the tests ran with the enrichment flag off
    # and never reached the line. A non-dict record is UNVERIFIABLE
    # here, never a crash — and main() also guards each leg call, so
    # one bad record can never fail the whole board.
    if record is not None and not isinstance(record, dict):
        return unverifiable(
            "enrichment record is not an object (bare %s) — flagged, "
            "not crashed" % type(record).__name__)

    # --- Win Either Half (rule 13(b)) ---
    if family == "halves" and "Win Either Half" in market:
        side = "home" if "Home" in market else "away"
        halves = half_lambdas(record, league_means)
        if halves is None:
            return unverifiable("no cached half-level data (gismo halves absent)")
        lambdas, n = halves
        p1, p2 = half_win_probability(lambdas, side)
        rederived = 1.0 - (1.0 - p1) * (1.0 - p2)
        result["rederived_prob"] = round(rederived * 100, 1)
        _derived_fields(result, n, rederived, odds, "halves")
        result["rederived_detail"] = (
            "gismo P(win H1)=%.1f%% P(win H2)=%.1f%% (n=%d halves matches)"
            % (p1 * 100, p2 * 100, n))
        if recorded is None:
            return mismatch("verdict records no probability to compare")
        gap = (rederived - recorded) * 100
        result["gap_pts"] = round(gap, 1)
        # Football-data second source (Use 2) runs even when the gismo
        # check already fails, so both numbers are always on the record.
        fd_outcome, fd_reason = check_football_data_halves(
            football_data, verdict, side, "win_either_half", result)
        if abs(gap) > TOL_HALVES_PTS:
            reason = ("gismo re-derived P(either half) %.1f%% vs recorded "
                      "%.1f%% (gap %+.1f pts, tolerance +/-%.0f)"
                      % (rederived * 100, recorded * 100, gap, TOL_HALVES_PTS))
            if fd_outcome == "MISMATCH":
                reason += "; " + fd_reason
            return mismatch(reason)
        if fd_outcome == "MISMATCH":
            return mismatch(fd_reason)
        return agree()

    # --- Half totals (1st/2nd Half Over/Under) ---
    if family == "halves" and "Over/Under" in market:
        halves = half_lambdas(record, league_means)
        if halves is None:
            return unverifiable("no cached half-level data (gismo halves absent)")
        lambdas, n = halves
        line = parse_line(verdict.get("specifier"))
        if line is None:
            line = parse_line(outcome)
        half = "h1" if "1st Half" in market else "h2"
        lam = lambdas[half][0] + lambdas[half][1]
        rederived = poisson_over(lam, line)
        result["rederived_prob"] = round(rederived * 100, 1)
        _derived_fields(result, n, rederived, odds, "halves")
        result["rederived_detail"] = (
            "gismo half lambda=%.2f (n=%d), line=%s" % (lam, n, line))
        if recorded is None:
            return mismatch("verdict records no probability to compare")
        gap = (rederived - recorded) * 100
        result["gap_pts"] = round(gap, 1)
        if abs(gap) > TOL_PROB_PTS:
            return mismatch("gismo re-derived %.1f%% vs recorded %.1f%% "
                            "(gap %+.1f pts, tolerance +/-%.0f)"
                            % (rederived * 100, recorded * 100, gap, TOL_PROB_PTS))
        return agree()

    # --- Both Halves ---
    if family == "both_halves":
        halves = half_lambdas(record, league_means)
        if halves is None:
            return unverifiable("no cached half-level data (gismo halves absent)")
        lambdas, n = halves
        def prob_le1(lam):
            return poisson_pmf(0, lam) + poisson_pmf(1, lam)
        lam_h1 = lambdas["h1"][0] + lambdas["h1"][1]
        lam_h2 = lambdas["h2"][0] + lambdas["h2"][1]
        # Outcome "No" on Both Halves Under 1.5 = at least one half has
        # >= 2 goals. ("Yes" would be the complement; it is Under-direction
        # and banned by rule 17, so only "No" is expected here.)
        if outcome == "No":
            rederived = 1.0 - prob_le1(lam_h1) * prob_le1(lam_h2)
        else:
            rederived = prob_le1(lam_h1) * prob_le1(lam_h2)
        result["rederived_prob"] = round(rederived * 100, 1)
        _derived_fields(result, n, rederived, odds, "halves")
        result["rederived_detail"] = (
            "gismo half lambdas H1=%.2f H2=%.2f (n=%d)"
            % (lam_h1, lam_h2, n))
        if recorded is None:
            return mismatch("verdict records no probability to compare")
        gap = (rederived - recorded) * 100
        result["gap_pts"] = round(gap, 1)
        # Football-data second source (Use 2) runs even when the gismo
        # check already fails, so both numbers are always on the record.
        fd_outcome, fd_reason = check_football_data_halves(
            football_data, verdict, None, "both_halves", result)
        if abs(gap) > TOL_PROB_PTS:
            reason = ("gismo re-derived %.1f%% vs recorded %.1f%% "
                      "(gap %+.1f pts, tolerance +/-%.0f)"
                      % (rederived * 100, recorded * 100, gap, TOL_PROB_PTS))
            if fd_outcome == "MISMATCH":
                reason += "; " + fd_reason
            return mismatch(reason)
        if fd_outcome == "MISMATCH":
            return mismatch(fd_reason)
        return agree()

    # --- Draw No Bet / Double Chance (rule 25, from the live 1X2) ---
    if family in ("draw_no_bet", "double_chance") or \
            "draw no bet" in market.lower() or "double chance" in market.lower():
        if event is None:
            return unverifiable("no events record for this fixture")
        outcomes_1x2 = find_1x2(event)
        if outcomes_1x2 is None:
            return unverifiable("no live 1X2 market in events.json")
        probs = devig_1x2(outcomes_1x2)
        if probs is None:
            return unverifiable("live 1X2 market is unusable (odds <= 1)")
        p_draw = probs["Draw"]
        is_dnb = family == "draw_no_bet" or "draw no bet" in market.lower()
        if is_dnb:
            side = "Home" if outcome == "Home" else "Away"
            p_win = probs[side]
            fair = (1.0 - p_draw) / p_win
            edge = p_win * (odds - fair) * 100 if odds is not None else None
            kind = "DNB %s" % side
            p_event = p_win
        else:
            if outcome in ("Home or Away", "12", "1 or 2"):
                kind, p_event = "DC 12", 1.0 - p_draw
                p_win = probs["Home"]
            elif outcome in ("Home or Draw", "1X", "1 or X"):
                kind, p_event = "DC 1X", probs["Home"] + p_draw
                p_win = probs["Home"]
            elif outcome in ("Draw or Away", "X2", "X or 2"):
                kind, p_event = "DC X2", p_draw + probs["Away"]
                p_win = probs["Away"]
            else:
                return mismatch("Double Chance outcome %r is not 1X / 12 / X2"
                                % outcome)
            if not (0.0 < p_event < 1.0):
                return mismatch("re-derived %s probability %.3f is not in "
                                "(0, 1) — the selection is treated as certain"
                                % (kind, p_event))
            fair = 1.0 / p_event
            edge = p_event * (odds - fair) * 100 if odds is not None else None
        result["rederived_detail"] = (
            "live 1X2 margin-removed P(home)=%.1f%% P(draw)=%.1f%% "
            "P(away)=%.1f%%; %s fair=%.2f, re-derived EV edge=%s"
            % (probs["Home"] * 100, p_draw * 100, probs["Away"] * 100,
               kind, fair, ("%+.1f pts" % edge) if edge is not None else "n/a"))
        result["rederived_p_win"] = round(p_win * 100, 1)
        result["rederived_p_draw"] = round(p_draw * 100, 1)
        result["rederived_edge"] = (round(edge, 1) if edge is not None else None)
        if edge is None:
            return mismatch("%s verdict has no numeric odds — the EV edge "
                            "cannot be recomputed" % kind)
        rec_pw = _num(verdict.get("p_win"))
        rec_pd = _num(verdict.get("p_draw"))
        rec_edge = _num(verdict.get("raw_edge"))
        if rec_pw is None or rec_pd is None:
            return mismatch(
                "%s verdict lacks structured p_win/p_draw (rule 25) — "
                "recorded edge %s cannot be verified against the live 1X2"
                % (kind, rec_edge))
        if rec_edge is None:
            return mismatch("%s verdict records no raw_edge to compare" % kind)
        field_gap = max(abs(rec_pw - p_win), abs(rec_pd - p_draw)) * 100
        edge_gap = edge - rec_edge if edge is not None else None
        result["gap_pts"] = round(edge_gap, 1) if edge_gap is not None else None
        if field_gap > TOL_FIELD_PTS:
            return mismatch(
                "%s re-derived p_win=%.1f%% p_draw=%.1f%% vs recorded "
                "p_win=%.1f%% p_draw=%.1f%% (field gap %.1f pts)"
                % (kind, p_win * 100, p_draw * 100,
                   rec_pw * 100, rec_pd * 100, field_gap))
        if edge_gap is None or abs(edge_gap) > TOL_EDGE_PTS:
            return mismatch(
                "%s re-derived EV edge %+.1f pts vs recorded %+s pts "
                "(gap %+.1f pts, tolerance +/-%.1f)"
                % (kind, edge, rec_edge, edge_gap, TOL_EDGE_PTS))
        return agree()

    # --- Totals / team totals (rule 20) ---
    if family in ("totals", "asian_totals", "team_totals") or "Over/Under" in market:
        totals = total_lambdas(record, league_means)
        if totals is None:
            return unverifiable("no cached goals data (halves absent, xG absent)")
        lam_home, lam_away, source, n = totals
        line = parse_line(verdict.get("specifier"))
        if line is None:
            line = parse_line(outcome)
        if line is None:
            return unverifiable("cannot parse the totals line from the verdict")
        if "Away" in market:
            lam, who = lam_away, "away"
        elif "Home" in market or market.startswith(home or "\x00"):
            lam, who = lam_home, "home"
        else:
            lam, who = lam_home + lam_away, "match"
        rederived = poisson_over(lam, line)
        result["rederived_prob"] = round(rederived * 100, 1)
        _derived_fields(result, n if source == "halves" else None,
                        rederived, odds, source)
        result["rederived_detail"] = (
            "%s lambda %s=%.2f (match lambdas H=%.2f A=%.2f, n=%d), line=%s"
            % (source, who, lam, lam_home, lam_away, n, line))
        if recorded is None:
            return mismatch("verdict records no probability to compare")
        gap = (rederived - recorded) * 100
        result["gap_pts"] = round(gap, 1)
        if abs(gap) > TOL_PROB_PTS:
            return mismatch("%s re-derived %.1f%% vs recorded %.1f%% "
                            "(gap %+.1f pts, tolerance +/-%.0f)"
                            % (source, rederived * 100, recorded * 100,
                               gap, TOL_PROB_PTS))
        return agree()

    # --- Asian Handicap ---
    if family == "asian_handicap" or market == "Handicap":
        totals = total_lambdas(record, league_means)
        if totals is None:
            return unverifiable("no cached goals data (halves absent, xG absent)")
        lam_home, lam_away, source, n = totals
        spec = str(verdict.get("specifier") or "")
        hcp = parse_line(spec.split("hcp=")[1]) if "hcp=" in spec else None
        if hcp is None:
            return unverifiable("cannot parse the handicap line from the verdict")
        side = "away" if outcome.startswith("Away") else "home"
        p_win = p_push = 0.0
        for goals_home in range(MIN_POISSON_GOALS + 1):
            for goals_away in range(MIN_POISSON_GOALS + 1):
                prob = (poisson_pmf(goals_home, lam_home)
                        * poisson_pmf(goals_away, lam_away))
                if side == "home":
                    adjusted, opponent = goals_home + hcp, goals_away
                else:
                    adjusted, opponent = goals_away - hcp, goals_home
                if adjusted > opponent:
                    p_win += prob
                elif abs(adjusted - opponent) < 1e-9:
                    p_push += prob
        rederived = p_win + 0.5 * p_push
        result["rederived_prob"] = round(rederived * 100, 1)
        _derived_fields(result, n if source == "halves" else None,
                        rederived, odds, source)
        result["rederived_detail"] = (
            "%s lambdas H=%.2f A=%.2f (n=%d), %s line hcp=%s, "
            "P(win)=%.1f%% P(push)=%.1f%%"
            % (source, lam_home, lam_away, n, side, hcp,
               p_win * 100, p_push * 100))
        if recorded is None:
            return mismatch("verdict records no probability to compare")
        gap = (rederived - recorded) * 100
        result["gap_pts"] = round(gap, 1)
        if abs(gap) > TOL_PROB_PTS:
            return mismatch("%s re-derived %.1f%% vs recorded %.1f%% "
                            "(gap %+.1f pts, tolerance +/-%.0f)"
                            % (source, rederived * 100, recorded * 100,
                               gap, TOL_PROB_PTS))
        return agree()

    # --- Corners ---
    if family == "corners":
        side = "away" if "Away" in market else "home"
        lam, n = corner_lambda(record, side, corner_mean)
        if lam is None:
            return unverifiable("no cached corner rates (non_goal_rates absent)")
        line = parse_line(verdict.get("specifier"))
        if line is None:
            line = parse_line(outcome)
        if line is None:
            return unverifiable("cannot parse the corners line from the verdict")
        rederived = poisson_over(lam, line)
        result["rederived_prob"] = round(rederived * 100, 1)
        _derived_fields(result, n, rederived, odds, "corners")
        result["rederived_detail"] = (
            "corners lambda %s=%.2f (last-5 blend, n=%d), line=%s"
            % (side, lam, n, line))
        if recorded is None:
            return mismatch("verdict records no probability to compare")
        gap = (rederived - recorded) * 100
        result["gap_pts"] = round(gap, 1)
        if abs(gap) > TOL_PROB_PTS:
            return mismatch("corners re-derived %.1f%% vs recorded %.1f%% "
                            "(gap %+.1f pts, tolerance +/-%.0f)"
                            % (rederived * 100, recorded * 100, gap, TOL_PROB_PTS))
        return agree()

    return unverifiable("unsupported market family %r — no re-derivation "
                        "implemented in this slice" % family)


def check_football_data_halves(football_data, verdict, side, kind, result):
    """Second-source check for a halves-family leg (Use 2).

    Always populates result's fd_* fields when the fixture is covered.
    Returns (outcome, reason): outcome is None when the check did not
    run (no tables / not covered / team unmapped), "AGREE" when the
    measured rate agrees with the recorded value and with the gismo
    re-derivation, or "MISMATCH" with the reason when it disagrees with
    either beyond TOL_FD_PTS. The caller decides the leg verdict; this
    function never sets it, so the gismo numbers stay on the record
    even when the fd check also fires.
    """
    if football_data is None or not football_data.available:
        result["fd_status"] = "not_available"
        result["fd_note"] = "football-data tables not supplied (--football-data)"
        return None, ""
    covered, division = football_data.division_for(verdict.get("eventId"))
    if not covered:
        result["fd_status"] = "not_covered"
        result["fd_note"] = ("fixture not in the 21 football-data divisions "
                             "(cup / U21 / international)")
        return None, ""
    result["fd_status"] = "covered"
    result["fd_division"] = division
    recorded = recorded_probability(verdict, verdict.get("market") or "",
                                    str(verdict.get("outcome") or ""))
    gismo_prob = (_num(result.get("rederived_prob")) or 0.0) / 100.0
    if kind == "win_either_half":
        rates = football_data.half_win_rates(
            verdict.get("home") if side == "home" else verdict.get("away"),
            division, side)
        if rates is None:
            result["fd_note"] = "team not mapped in football-data tables"
            return None, ""
        p1, p2, n = rates
        fd_prob = 1.0 - (1.0 - p1) * (1.0 - p2)
        result["fd_prob"] = round(fd_prob * 100, 1)
        result["fd_detail"] = (
            "football-data measured P(win H1)=%.1f%% P(win H2)=%.1f%% "
            "(n=%d %s matches, division %s)"
            % (p1 * 100, p2 * 100, n, side, division))
    else:  # both_halves
        rates = football_data.both_halves_no_rate(
            verdict.get("home"), verdict.get("away"), division)
        if rates is None:
            result["fd_note"] = "team not mapped in football-data tables"
            return None, ""
        fd_prob, n_home, n_away = rates
        if str(verdict.get("outcome") or "") != "No":
            fd_prob = 1.0 - fd_prob
        result["fd_prob"] = round(fd_prob * 100, 1)
        result["fd_detail"] = (
            "football-data measured Both-Halves-No rate %.1f%% "
            "(n=%d home-team matches, n=%d away-team matches, division %s)"
            % (fd_prob * 100, n_home, n_away, division))
    gaps = []
    if recorded is not None:
        gaps.append(("recorded-vs-fd", (fd_prob - recorded) * 100))
    gaps.append(("gismo-vs-fd", (fd_prob - gismo_prob) * 100))
    result["fd_gaps"] = {name: round(gap, 1) for name, gap in gaps}
    for name, gap in gaps:
        if abs(gap) > TOL_FD_PTS:
            return "MISMATCH", (
                "football-data measured %.1f%% disagrees with %s by %+.1f pts "
                "(tolerance +/-%.0f)"
                % (fd_prob * 100, name, gap, TOL_FD_PTS))
    return "AGREE", ""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args(argv):
    args = {"slips": ["top_10", "top_40"], "expect_hash": None,
            "football_data": None, "include": [], "out": None,
            "events": None, "enrichment": None}
    pos = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--events" and i + 1 < len(argv):
            args["events"] = argv[i + 1]; i += 2
        elif arg == "--enrichment" and i + 1 < len(argv):
            args["enrichment"] = argv[i + 1]; i += 2
        elif arg == "--football-data" and i + 1 < len(argv):
            args["football_data"] = argv[i + 1]; i += 2
        elif arg == "--slips" and i + 1 < len(argv):
            args["slips"] = [s.strip() for s in argv[i + 1].split(",") if s.strip()]
            i += 2
        elif arg == "--expect-hash" and i + 1 < len(argv):
            args["expect_hash"] = argv[i + 1]; i += 2
        elif arg == "--include-eventIds" and i + 1 < len(argv):
            args["include"] = [s.strip() for s in argv[i + 1].split(",") if s.strip()]
            i += 2
        elif arg == "--out" and i + 1 < len(argv):
            args["out"] = argv[i + 1]; i += 2
        elif arg.startswith("--"):
            print("verify_board: unknown option %s" % arg)
            return None
        else:
            pos.append(arg); i += 1
    if len(pos) < 2:
        print("usage: verify_board.py verdicts.json slips.json "
              "--events events.json --enrichment enrichment.json "
              "[--football-data DIR] [--slips top_10,top_40] "
              "[--expect-hash HASH] [--include-eventIds IDS] [--out report.json]")
        return None
    args["verdicts"] = pos[0]
    args["slips_file"] = pos[1]
    if not args["events"] or not args["enrichment"]:
        print("verify_board: --events and --enrichment are required")
        return None
    return args


def main(argv=None):
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args is None:
        return 2
    try:
        verdicts = verdict_list(load_json(args["verdicts"], "verdicts"))
        slips_raw = load_json(args["slips_file"], "slips")
        wanted = args["slips"]
        # NE5 (Goal Verifier): --slips all verifies every slip in the
        # file AND every selection in verdicts.json. Board-only selections
        # (in no slip) run under the pseudo-category "board-only" so the
        # existing per-leg loop handles them uniformly; the pseudo-category
        # is not a slip category and is excluded from D12 below.
        scope_all = "all" in wanted
        if scope_all:
            wanted = sorted(_slip_entries(slips_raw))
            slips = slip_legs(slips_raw, wanted)
            in_slips = set()
            for _legs in slips.values():
                for _leg in _legs:
                    _eid = _leg if isinstance(_leg, str) else (_leg or {}).get("eventId")
                    if _eid:
                        in_slips.add(_eid)
            board_only = [{"eventId": v["eventId"]}
                          for v in verdicts
                          if isinstance(v, dict) and v.get("verdict") == "SELECTION"
                          and v.get("eventId") and v["eventId"] not in in_slips]
            slips["board-only"] = board_only
            # slip_legs() keys by the CANONICAL name ("Top 10 singles"
            # -> "top_10"), so the per-leg loop below must iterate the
            # canonical keys, not the raw display names.
            wanted = sorted(slips)
        else:
            slips = slip_legs(slips_raw, wanted)
        events = event_list(load_json(args["events"], "events"))
        enrichment = load_json(args["enrichment"], "enrichment")
    except Exception as exc:
        print("verify_board: input error — %s: %s" % (type(exc).__name__, exc))
        print("RESULT: INPUT_ERROR")
        return 2
    if not isinstance(enrichment, dict):
        print("verify_board: enrichment file is not an eventId-keyed object")
        print("RESULT: INPUT_ERROR")
        return 2

    digest = board_hash(verdicts, slips_raw)
    print("verify_board: REVIEW PASS 2 (independent re-derivation)")
    print("verify_board: board_hash %s" % digest)
    if args["expect_hash"] and args["expect_hash"] != digest:
        print("verify_board: BOARD_CHANGED — the board differs from the one "
              "pass 1 (validate_board.py) ran on (expected %s). "
              "Re-run BOTH passes on the same merged board."
              % args["expect_hash"])
        print("RESULT: INPUT_ERROR")
        return 2

    by_id = {}
    for item in verdicts:
        if isinstance(item, dict) and item.get("eventId"):
            by_id[item["eventId"]] = item
    events_by_id = {e.get("eventId"): e for e in events
                    if isinstance(e, dict) and e.get("eventId")}

    # D9 phantom check (handover patch P-A6-02): a slip leg whose
    # eventId is absent from the sweep packet is a phantom — but only
    # when the events file is the complete packet. A partial extract
    # (fewer events than verdicts, as the item-6 tests use) cannot
    # prove a phantom, so the check is skipped and the skip is
    # recorded in the report.
    packet_complete = len(events_by_id) >= len(by_id)
    phantom_check = {"packet_complete": packet_complete,
                     "events": len(events_by_id), "verdicts": len(by_id)}

    league_means = league_half_means(enrichment)
    corner_mean = league_corner_mean(enrichment)
    football_data = None
    if args["football_data"]:
        football_data = FootballData(args["football_data"])
        if football_data.available:
            print("verify_board: football-data tables loaded from %s "
                  "(%d divisions, %d dry-run blocks)"
                  % (args["football_data"], len(football_data.rows),
                     len(football_data.coverage)))
        else:
            print("verify_board: football-data tables NOT loaded (%s) — "
                  "halves legs will be checked on gismo data only"
                  % football_data.reason)
    else:
        print("verify_board: --football-data not given — halves legs checked "
              "on gismo data only")

    results = []
    seen = set()
    for category in wanted:
        seen_in_category = set()
        for leg in slips[category]:
            event_id = leg if isinstance(leg, str) else (leg or {}).get("eventId")
            if not event_id:
                results.append({"slip": category, "eventId": None,
                                "verdict": "UNVERIFIABLE",
                                "reason": "slip leg with no eventId",
                                "fixture": "?"})
                continue
            if event_id in seen_in_category:
                # Same eventId twice inside ONE slip category: a hard
                # safety failure (one pick per fixture). The same leg
                # appearing in Top 10 and Top 40 is the same leg
                # verified once (the `seen` set below), not a duplicate.
                results.append({"slip": category, "eventId": event_id,
                                "verdict": "SAFETY_WITHHELD",
                                "reason": "duplicate eventId in slip %s "
                                          "(one pick per fixture) — identity "
                                          "failure: the board withholds" % category,
                                "fixture": event_id})
                continue
            seen_in_category.add(event_id)
            if event_id in seen:
                continue  # Top 10 legs also sit in Top 40: verify once
            seen.add(event_id)
            if packet_complete and event_id not in events_by_id:
                results.append({"slip": category, "eventId": event_id,
                                "verdict": "UNVERIFIABLE",
                                "reason": "phantom: slip leg references a "
                                          "fixture not in the sweep packet "
                                          "(events.json)",
                                "fixture": event_id})
                continue
            verdict = by_id.get(event_id)
            if verdict is None or verdict.get("verdict") != "SELECTION":
                results.append({"slip": category, "eventId": event_id,
                                "verdict": "UNVERIFIABLE",
                                "reason": "leg is not a selection in the verdicts",
                                "fixture": event_id})
                continue
            failures = safety_failures(verdict)
            if failures:
                # C1 delta (never-remove): the leg is NOT dropped. It is
                # a MISMATCH that ships labelled VERIFIER_FLAG; the
                # merged verifier attempts an S5 swap to a compliant
                # market on the same fixture.
                results.append({"slip": category, "eventId": event_id,
                                "verdict": "MISMATCH",
                                "verifier_label": "VERIFIER_FLAG",
                                "reason": "; ".join(failures) +
                                          " — labelled VERIFIER_FLAG, ships "
                                          "(merged verifier S5 swap candidate)",
                                "fixture": "%s v %s" % (verdict.get("home"),
                                                       verdict.get("away")),
                                "market": verdict.get("market"),
                                "outcome": verdict.get("outcome")})
                continue
            try:
                outcome = classify_leg(
                    verdict, leg, events_by_id.get(event_id),
                    enrichment.get(event_id), league_means, corner_mean,
                    football_data)
            except Exception as exc:
                # HEAD merge #296 lesson: one bad leg must never fail
                # the whole board. A re-derivation error is
                # UNVERIFIABLE, flagged for the coordinator.
                outcome = {"eventId": event_id,
                           "fixture": "%s v %s" % (verdict.get("home"),
                                                  verdict.get("away")),
                           "market": verdict.get("market"),
                           "outcome": verdict.get("outcome"),
                           "verdict": "UNVERIFIABLE",
                           "reason": "re-derivation error: %s: %s — "
                                     "flagged, not crashed"
                                     % (type(exc).__name__, exc)}
            outcome["slip"] = category
            results.append(outcome)

    demonstrations = []
    for event_id in args["include"]:
        verdict = by_id.get(event_id)
        if verdict is None:
            demonstrations.append({"eventId": event_id,
                                   "verdict": "UNVERIFIABLE",
                                   "reason": "no verdict for this eventId"})
            continue
        try:
            outcome = classify_leg(
                verdict, {}, events_by_id.get(event_id),
                enrichment.get(event_id), league_means, corner_mean,
                football_data)
        except Exception as exc:
            outcome = {"eventId": event_id,
                       "fixture": "%s v %s" % (verdict.get("home"),
                                              verdict.get("away")),
                       "market": verdict.get("market"),
                       "outcome": verdict.get("outcome"),
                       "verdict": "UNVERIFIABLE",
                       "reason": "re-derivation error: %s: %s — "
                                 "flagged, not crashed"
                                 % (type(exc).__name__, exc)}
        outcome["slip"] = "demonstration (not counted in the board verdict)"
        demonstrations.append(outcome)

    # D12 slip arithmetic (handover patch P-A6-01). Slice 1 is
    # REPORT-ONLY, so a D12 finding is reported in the report JSON and
    # on stdout and does NOT change the exit code; C1 decides the
    # blocking treatment (OD9-adjacent).
    slip_arithmetic = check_slip_arithmetic(
        slips_raw, [w for w in wanted if w != "board-only"], by_id)
    print("verify_board: D12 slip arithmetic: %s"
          % ("OK" if slip_arithmetic["ok"] else "FINDINGS — see report"))
    for finding in slip_arithmetic["findings"]:
        print("  D12 " + finding)

    agree = [r for r in results if r["verdict"] == "AGREE"]
    mismatch = [r for r in results if r["verdict"] == "MISMATCH"]
    unverifiable = [r for r in results if r["verdict"] == "UNVERIFIABLE"]
    safety_withheld = [r for r in results if r["verdict"] == "SAFETY_WITHHELD"]
    verifiable = len(agree) + len(mismatch)
    rate = (len(mismatch) / verifiable) if verifiable else None

    for item in results:
        line = "[%s] %s | %s | %s %s" % (
            item["verdict"], item.get("fixture") or item.get("eventId"),
            item.get("market") or "?", item.get("outcome") or "",
            ("@%s" % item["odds"]) if item.get("odds") is not None else "")
        detail = []
        if item.get("recorded_prob") is not None:
            detail.append("recorded %.1f%%" % item["recorded_prob"])
        if item.get("rederived_prob") is not None:
            detail.append("re-derived %.1f%%" % item["rederived_prob"])
        if item.get("rederived_edge") is not None:
            detail.append("re-derived edge %+.1f pts" % item["rederived_edge"])
        if item.get("gap_pts") is not None:
            detail.append("gap %+.1f pts" % item["gap_pts"])
        if item.get("rederived_detail"):
            detail.append(item["rederived_detail"])
        if item.get("fd_status") not in (None, "not_checked"):
            detail.append("football-data: %s%s%s" % (
                item["fd_status"],
                (" %.1f%%" % item["fd_prob"]) if item.get("fd_prob") is not None else "",
                (" (%s)" % item["fd_detail"]) if item.get("fd_detail") else ""))
            if item.get("fd_note"):
                detail.append("fd note: %s" % item["fd_note"])
        print(line)
        if detail:
            print("    " + "; ".join(detail))
        print("    -> %s" % item.get("reason", ""))

    if demonstrations:
        print("--- demonstration legs (outside the slip scope, not counted) ---")
        for item in demonstrations:
            print("[%s] %s | %s %s" % (
                item["verdict"], item.get("fixture") or item.get("eventId"),
                item.get("market") or "?", item.get("outcome") or ""))
            detail = []
            if item.get("recorded_prob") is not None:
                detail.append("recorded %.1f%%" % item["recorded_prob"])
            if item.get("rederived_prob") is not None:
                detail.append("re-derived %.1f%%" % item["rederived_prob"])
            if item.get("gap_pts") is not None:
                detail.append("gap %+.1f pts" % item["gap_pts"])
            if item.get("rederived_detail"):
                detail.append(item["rederived_detail"])
            if item.get("fd_status") not in (None, "not_checked"):
                detail.append("football-data: %s%s%s" % (
                    item["fd_status"],
                    (" %.1f%%" % item["fd_prob"]) if item.get("fd_prob") is not None else "",
                    (" (%s)" % item["fd_detail"]) if item.get("fd_detail") else ""))
                if item.get("fd_note"):
                    detail.append("fd note: %s" % item["fd_note"])
            if detail:
                print("    " + "; ".join(detail))
            print("    -> %s" % item.get("reason", ""))

    print("verify_board: %d legs checked (%d AGREE, %d MISMATCH, "
          "%d UNVERIFIABLE, %d SAFETY_WITHHELD)"
          % (len(results), len(agree), len(mismatch),
             len(unverifiable), len(safety_withheld)))
    if unverifiable:
        print("verify_board: UNVERIFIABLE legs (flagged for the coordinator):")
        for item in unverifiable:
            print("  - %s | %s: %s" % (item.get("fixture") or item.get("eventId"),
                                       item.get("market") or "?",
                                       item.get("reason")))
    if safety_withheld:
        # Identity failure: the board withholds. Nothing is removed —
        # the duplicate leg stays in the results; the fix is upstream.
        print("RESULT: SAFETY_WITHHELD — %d leg(s) with an identity failure "
              "(duplicate eventId in one slip); the board withholds:" % len(safety_withheld))
        for item in safety_withheld:
            print("  WITHHELD %s | %s %s — %s"
                  % (item.get("fixture"), item.get("market"),
                     item.get("outcome"), item.get("reason")))
        exit_code = 1
    elif rate is None:
        print("RESULT: NO_VERIFIABLE_LEGS — no leg could be re-derived; "
              "the board cannot be verified")
        return 2
    else:
        print("verify_board: mismatch rate %.1f%% (%d/%d verifiable)"
              % (rate * 100, len(mismatch), verifiable))
        if rate > MISMATCH_LIMIT:
            print("RESULT: ENGINE_MISMATCH — %.1f%% of verifiable slip legs "
                  "disagree with independent re-derivation (>25%%). "
                  "Safety-passing picks ship labelled ENGINE_MISMATCH."
                  % (rate * 100))
            exit_code = 1
        elif mismatch:
            print("RESULT: METHOD_DISAGREEMENT — %.1f%% of verifiable slip "
                  "legs disagree (<=25%%). The %d mismatching leg(s) ship "
                  "LABELLED with their re-derived numbers; nothing is "
                  "dropped, nothing refilled:"
                  % (rate * 100, len(mismatch)))
            for item in mismatch:
                print("  LABEL %s | %s %s — %s"
                      % (item.get("fixture"), item.get("market"),
                         item.get("outcome"), item.get("reason")))
            exit_code = 0
        else:
            print("RESULT: AGREE — every verifiable slip leg re-derives within "
                  "tolerance")
            exit_code = 0

    if args["out"]:
        report = {
            "pass": 2,
            "verifier_name": "Goal Verifier",
            "scope": "all" if scope_all else "slice1",
            "pass_name": "Goal Verifier — independent re-derivation (verify_board.py)",
            "pass_1": "validate_board.py rule checks",
            "board_hash": digest,
            "slips_checked": wanted,
            "legs": results,
            "demonstration_legs": demonstrations,
            "summary": {
                "legs": len(results), "agree": len(agree),
                "mismatch": len(mismatch),
                "unverifiable": len(unverifiable),
                "safety_withheld": len(safety_withheld),
                "mismatch_rate": rate,
            },
            "mismatch_list": [r["eventId"] for r in mismatch],
            "slip_arithmetic": slip_arithmetic,
            "phantom_check": phantom_check,
            "safety_withheld_list": [r["eventId"] for r in safety_withheld],
            "unverifiable_list": [r["eventId"] for r in unverifiable],
            "result": ("SAFETY_WITHHELD" if safety_withheld else
                       ("ENGINE_MISMATCH" if rate is not None
                        and rate > MISMATCH_LIMIT else
                        ("METHOD_DISAGREEMENT" if mismatch else "AGREE"))),
        }
        with open(args["out"], "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=1, sort_keys=True)
        print("verify_board: report written to %s" % args["out"])
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
