#!/usr/bin/env python3
"""goat_verifier_p8.py — P8 Kaunitz consensus-outlier screen, verifier
swap trigger S6 (OD12, approved by Peter 1 Dec 2026 via the multi-user
plan, "All approved, build now").

Paper: Kaunitz, Zhong & Kreiner (2017), "Beating the bookies with
their own numbers — and how the online sports betting market is
rigged", arXiv:1710.02824. The strategy does NOT build a forecasting
model: it exploits the probability information implicit in the odds
publicly available in the marketplace, betting when one book's price
stands far above the cross-bookmaker consensus average. Profitable in
a 10-year historical simulation on closing odds (~+3.5% vs -3.32% for
a random strategy) and a 5-month live trial with real money (+8.5%).
Honest limits, carried over from the arXiv proposal (P8) and the D1
build: 2017 data, soft-book execution, and the threshold is UNFITTED —
the screen is a trigger, never proof of edge.

Design (see README.md in this directory for the full write-up):

* The screen itself is a PORT of D1's ``kaunitz_screen`` (builds/
  multiuser/D1/d1_board.py), same contract, same 10% starting
  threshold. Do not re-derive it here; D1 owns the screen.
* The consensus input is a FILE (``consensus.json``), produced by
  D1's ``consensus_line`` over the OddsPapi board (median of de-vigged
  fair probabilities across >= 2 active books, OO-EPC default). The
  verifier never fetches odds itself. If the file is absent, S6 is
  skipped silently — never a block, never a crash.
* S6 fires ONLY on MISMATCH legs, AFTER S1–S5 in ``decide_swap``.
  It is an opportunistic upgrade, not a defect repair: it fires only
  when no defect trigger produced a swap. Extending it to AGREE legs
  would make the verifier a second selector; that needs a separate
  approval (see README.md).
* S6 scope v1 is the 1X2 FAMILY ONLY: 1X2, Draw No Bet and Double
  Chance, whose consensus fair odds derive exactly from the 1X2
  consensus fair probabilities (no margin). Other families have no
  consensus mapping yet — the screen cannot run for them (skip, not
  a failure). Totals/AH consensus is a D1 follow-up.
* S6 scope v1 is FULL-TIME markets only: market ids "1" (1X2), "10"
  (DNB) and "11" (DC). The consensus is a FULL-TIME 1X2 consensus,
  so pricing a half-time or exotic market against it is meaningless
  and produces false outliers — the real-board regression caught
  exactly this: on Coventry City v Ipswich Town (1 Dec) the screen
  flagged "1st Half - Double Chance" Home or Away @1.56 (+13.3%
  vs the full-time DC-12 fair 1.376), "1st Half - 1X2" Home @2.90
  (+16.7%) and "1X2 - Never Down" Home @2.75 (+10.7%). All three
  are false: a first-half market's fair price is not the full-time
  fair price. The market-id guard (``screen_outcome``'s
  ``market_id`` argument) rejects anything outside ids 1/10/11
  with flag False, never a crash.
* A swap needs ALL of: the candidate is a consensus outlier (edge >=
  threshold) AND the original is NOT an outlier (the screen endorses
  the original, so there is nothing to upgrade); the candidate passes
  the standard S1–S5 eligibility (same fixture, P1+P2, live-bindable,
  never Under); and the standard improvement margin (>= 2 pts combined
  score OR >= 4 pp p_mm). NE31 (2 Dec 2026, Peter: remove ALL odds
  bounds): the F-191 floor (1.25) is removed entirely — no minimum
  odds applies on the S6 route or on the score route.
  ``screen_ran`` distinguishes the two False cases: when the original
  screen COULD NOT RUN (non-1X2 family — no mapping; missing price;
  full-time-guard rejection), flag False means "unscreenable", NOT
  "endorsed". S6 MAY upgrade an unscreenable original by design —
  there is nothing to endorse — but the evaluation records
  ``screen_ran`` so the 06:30 review can tell the two cases apart
  (RT-5). A three-state (outlier / not-outlier / unknown) swap rule
  would change swap behaviour and is a coordinator decision, not
  part of this build.
* When several eligible outliers survive, S6 takes the FIRST-ranked
  survivor from evaluate_candidates' tie-break (same family, then
  higher re-derived probability, then lower odds), NOT the largest
  screen edge. The screen is a GATE (outlier or not), not a ranking:
  the tie-break systematically prefers the shortest-priced,
  highest-probability survivor — typically the smallest consensus
  edge. That is a conservative preference (lower variance), not an
  edge-aware choice; it is documented here deliberately rather
  than changed (RT-12). Ranking survivors by screen edge would
  prefer longer odds and higher variance, and is a coordinator
  decision if wanted.
* The s6_evaluation records attached to the verdict are CENSORED
  by construction: they exist only for legs that REACH the S6
  branch (MISMATCH legs S1–S5 left alone). AGREE legs and
  S1–S5-resolved legs are never evaluated, so the fitting data is
  conditional on reaching S6 — the fitted threshold is a threshold
  for legs the other triggers left alone, not for the whole board
  (RT-9). Evaluating (never swapping) on every reviewed leg would
  remove the censoring but costs one candidate enumeration per leg;
  that is an orchestrator design change for the coordinator.
* Known limitation (RT-7, verifier-wide, not S6-specific): the
  swap engine does not re-check the low-variance rule (D11 / rule
  19) on a swap TARGET, and the post-swap P1 re-run has no lowvar
  rule. S6 selects by construction higher-priced markets (edge >=
  +10% over fair, odds >= 1.25, no upper bound), so an S6 swap CAN
  move a leg on a low-variance slip above the 1.55 cap or below
  the 0.65 raw-prob floor. The same gap applies to S1–S5. Fixing
  it needs the slip context threaded through decide_swap — a C1
  design change for the coordinator, not part of this build.
* The original is screened at its LIVE inventory price (same source
  as the candidates), falling back to the recorded board odds when
  the live price is unavailable (RT-4). The gate runs on a fresh
  board where recorded == live; the distinction matters on re-runs.
* The consensus file carries a "date"; the orchestrator refuses a
  file whose date differs from the run date (status
  "consensus_stale") so a stale file reused after a D1 failure
  cannot screen silently (RT-10). The effective min-books gate is
  max(params s6.min_books, file min_books) — the file never lowers
  its own gate (RT-1).
* Pool-weight gate (P1): S6 evidence is the cross-bookmaker CONSENSUS
  (live market prices), not a fitted model — the gate does not apply,
  and the record says so (``pool_weight_status: not_applicable``).
  The threshold is unfitted, which is a CALIBRATION issue, not a
  model-weight issue: S6 swaps are scored against their counterfactual
  at the 06:30 review (swap_scoring.py), and the threshold is re-fit
  on scored data at the 30-day gate.
* ``s6_mode``: "live" (default — S6 swaps) or "shadow" (S6 evaluates
  and logs S6_SHADOW label records, never swaps). Shadow mode is the
  safe rollout path: measure the screen's hit rate before trusting it.

Stdlib only.
"""

import json
import math
import os

KAUNITZ_DEFAULT_THRESHOLD = 0.10
S6_VERSION = "p8-kaunitz 1.0.0"
# NE31 (2 Dec 2026, Peter: remove ALL odds bounds): the F-191 1.25
# floor is removed entirely — the import of SWAP_MIN_ODDS_DEFAULT /
# swap_min_odds from goat_verifier_swap.py and the S6_MIN_ODDS_DEFAULT
# alias are gone with it. The S6 screen keeps threshold, min_books
# and mode; no minimum odds applies on any route.
# Load-time guards for the consensus file (untrusted input: it is
# produced in-run by D1, but a corrupt or stale file must never crash
# the verifier or bloat the verdict). A real board carries ~180
# fixtures at ~1 KB each; 5 MB is a generous ceiling.
MAX_CONSENSUS_BYTES = 5_000_000
MAX_SKIPPED_RETAINED = 50

# Full-time 1X2-family market ids (SportyBet inventory). The consensus
# is a full-time 1X2 consensus: only these three ids may be screened.
# Half-time markets ("1st Half - 1X2", id != 1), exotic markets
# ("1X2 - Never Down") and every other family are out of scope in v1.
S6_FULLTIME_MARKET_IDS = ("1", "10", "11")

# The 1X2 outcomes the consensus file must carry, in order.
CONSENSUS_OUTCOMES = ("Home", "Draw", "Away")

# Outcome -> (family, derived fair-odds key) for the 1X2 family.
# DNB/DC fair odds derive exactly from the 1X2 fair probabilities
# (same formulas as rederive_probability's D2/D3: DNB conditions on
# no draw; DC sums the covered outcomes). No margin is added.
_DC_FAIR = {
    "Home or Draw": ("Home", "Draw"),
    "Home or Away": ("Home", "Away"),
    "Draw or Away": ("Draw", "Away"),
}


def _num(value):
    """Finite float or None. Non-finite numbers (Infinity, NaN, 1e400 —
    all parseable by json.load) are treated as missing: they must never
    reach int() (OverflowError/ValueError) or a comparison that silently
    passes (NaN comparisons are False)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def load_consensus(path, expected_date=None, min_books_floor=2):
    """Load and validate a consensus file.

    Returns (consensus, status) where consensus is
    {"fixtures": {eventId: {"n_books", "method", "fair_probs",
    "fair_odds"}}, "method", "source", "date", "skipped": [...],
    "skipped_count": N} or None, and status is one of "loaded",
    "missing_file", "unreadable", "no_usable_fixtures",
    "consensus_stale", "consensus_too_large". A missing/unreadable/
    stale/oversize file is NOT an error for the caller: S6 is skipped
    and the verdict records the status. Malformed fixture entries are
    SKIPPED (listed in "skipped", capped at MAX_SKIPPED_RETAINED with
    the full count in "skipped_count"), never a crash — a bad row must
    not withhold the board. The per-entry body is wrapped so an
    unexpected entry shape can never escape this function.

    ``expected_date`` (the run date, "YYYY-MM-DD"): when given AND
    the file carries a "date", a mismatch means a stale file was
    reused (e.g. yesterday's consensus after a D1 failure) and the
    file is refused as "consensus_stale". A file with no date cannot
    be freshness-checked and is accepted (the producer should write
    one). ``min_books_floor`` is the verifier's floor from
    verifier_params s6.min_books: the effective gate is
    max(params floor, file min_books) — the file never gets to lower
    its own gate below the params floor.
    """
    if not path or not os.path.exists(path):
        return None, "missing_file"
    try:
        if os.path.getsize(path) > MAX_CONSENSUS_BYTES:
            return None, "consensus_too_large"
    except OSError:
        return None, "unreadable"
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (ValueError, OSError):
        return None, "unreadable"
    if not isinstance(data, dict):
        return None, "unreadable"
    if expected_date is not None and data.get("date") is not None:
        if str(data.get("date")) != str(expected_date):
            return None, "consensus_stale"
    fixtures_in = data.get("fixtures")
    if not isinstance(fixtures_in, dict):
        return None, "no_usable_fixtures"
    file_min = _num(data.get("min_books"))
    if file_min is None or file_min < 1:
        file_min = 2
    floor = _num(min_books_floor)
    if floor is None or floor < 2:
        floor = 2
    min_books = max(int(floor), int(file_min))
    fixtures = {}
    skipped = []
    for event_id, entry in fixtures_in.items():
        try:
            if _load_one_fixture(event_id, entry, min_books, fixtures,
                                 data.get("method")):
                continue
        except Exception:
            pass  # never let one bad entry escape load_consensus
        skipped.append(str(event_id))
    if not fixtures:
        return None, "no_usable_fixtures"
    return {"fixtures": fixtures,
            "method": data.get("method"),
            "source": data.get("source"),
            "date": data.get("date"),
            "min_books": min_books,
            "skipped": skipped[:MAX_SKIPPED_RETAINED],
            "skipped_count": len(skipped)}, "loaded"


def _load_one_fixture(event_id, entry, min_books, fixtures, file_method=None):
    """Validate one consensus fixture entry; store it in ``fixtures``
    and return True, or return False when it must be skipped.
    Raises nothing — the caller wraps this in try/except."""
    if not isinstance(entry, dict):
        return False
    # n_books is REQUIRED: without it the min-books gate cannot be
    # verified, so the entry is malformed, not grandfathered in.
    n_books = _num(entry.get("n_books"))
    if n_books is None:
        return False
    if n_books < min_books:
        return False
    fair_probs = entry.get("fair_probs")
    fair_odds = entry.get("fair_odds")
    # Each side must be a dict or absent (None derives from the other);
    # a list/str/int on either side is malformed, not a derivation.
    if fair_probs is not None and not isinstance(fair_probs, dict):
        return False
    if fair_odds is not None and not isinstance(fair_odds, dict):
        return False
    if not isinstance(fair_probs, dict) and not isinstance(fair_odds, dict):
        return False
    probs = {}
    odds = {}
    for label in CONSENSUS_OUTCOMES:
        p_in = _num((fair_probs or {}).get(label))
        o_in = _num((fair_odds or {}).get(label))
        if p_in is None and o_in is None:
            return False
        p = p_in
        o = o_in
        if p is None:
            p = 1.0 / o if o and o > 1.0 else None
        if o is None:
            o = 1.0 / p if p and 0.0 < p < 1.0 else None
        if p is None or o is None or not (0.0 < p < 1.0) or o <= 1.0:
            return False
        # Coherence: when BOTH sides were supplied they must agree
        # (|1/p - o| within tolerance); a corrupt/hand-edited file
        # must not make kaunitz_screen and screen_outcome disagree
        # about the same outcome (one reads fair_odds, the other
        # derives from fair_probs). Derived sides agree exactly.
        if p_in is not None and o_in is not None:
            if abs(1.0 / p - o) > 0.02:
                return False
        probs[label] = round(p, 6)
        odds[label] = round(o, 4)
    fixtures[str(event_id)] = {
        "n_books": int(n_books),
        "method": entry.get("method") or file_method,
        "fair_probs": probs,
        "fair_odds": odds,
    }
    return True


def kaunitz_screen(sportybet_odds, consensus, outcome,
                   threshold=KAUNITZ_DEFAULT_THRESHOLD):
    """P8 consensus-outlier screen — PORT of D1's kaunitz_screen
    (builds/multiuser/D1/d1_board.py), same contract, same return
    shape. ``sportybet_odds`` is SportyBet NG's OFFERED price on
    ``outcome`` (from SportyBet's own API — never from OddsPapi);
    ``consensus`` is one fixture's entry from load_consensus()
    (a dict with "fair_odds"). edge = offered / consensus_fair - 1.
    Returns {"outcome","sportybet_odds","consensus_fair_odds","edge",
    "threshold","flag","note"}. ``flag`` is a SCREEN for the
    verifier's swap trigger — never proof of edge, never a re-ranking.
    The threshold is unfitted until scored data exists.
    """
    if consensus is None:
        return {"outcome": outcome, "sportybet_odds": sportybet_odds,
                "consensus_fair_odds": None, "edge": None,
                "threshold": threshold, "flag": False,
                "screen_ran": False,
                "note": "No consensus line: screen cannot run."}
    fair = (consensus.get("fair_odds") or {}).get(outcome)
    offered = _num(sportybet_odds)
    if fair is None or offered is None:
        return {"outcome": outcome, "sportybet_odds": sportybet_odds,
                "consensus_fair_odds": fair, "edge": None,
                "threshold": threshold, "flag": False,
                "screen_ran": False,
                "note": "Missing price: screen cannot run."}
    edge = round(offered / fair - 1.0, 4)
    return {"outcome": outcome, "sportybet_odds": offered,
            "consensus_fair_odds": fair, "edge": edge,
            "threshold": threshold, "flag": edge >= threshold,
            "screen_ran": True,
            "note": ("Consensus-outlier SCREEN (Kaunitz P8): SportyBet "
                     "stands %.1f%% above the consensus fair price. "
                     "A screen, never proof of edge; threshold "
                     "unfitted until scored data exists."
                     % (edge * 100.0))}


def derive_fair_odds(fair_probs, family, outcome):
    """Consensus fair odds for a 1X2-family (market, outcome), derived
    exactly from the 1X2 consensus fair probabilities. Returns the
    fair odds (float) or None when the (family, outcome) has no
    consensus mapping (any non-1X2-family market)."""
    if not isinstance(fair_probs, dict):
        return None
    p_h = _num(fair_probs.get("Home"))
    p_d = _num(fair_probs.get("Draw"))
    p_a = _num(fair_probs.get("Away"))
    if p_h is None or p_d is None or p_a is None:
        return None
    if family == "1x2":
        probs = {"Home": p_h, "Draw": p_d, "Away": p_a}
        p = probs.get(str(outcome))
        return (1.0 / p) if p and 0.0 < p < 1.0 else None
    if family == "draw_no_bet":
        denom = p_h + p_a
        if denom <= 0:
            return None
        if str(outcome) == "Home":
            return denom / p_h if p_h > 0 else None
        if str(outcome) == "Away":
            return denom / p_a if p_a > 0 else None
        return None
    if family == "double_chance":
        pair = _DC_FAIR.get(str(outcome))
        if pair is None:
            return None
        covered = {"Home": p_h, "Draw": p_d, "Away": p_a}
        total = covered[pair[0]] + covered[pair[1]]
        return (1.0 / total) if 0.0 < total < 1.0 else None
    return None


def screen_outcome(odds, fair_probs, family, outcome,
                   threshold=KAUNITZ_DEFAULT_THRESHOLD, market_id=None):
    """Screen one (family, outcome, offered odds) against the 1X2
    consensus fair probabilities. Returns the D1-shaped screen dict
    (flag False with a note when the outcome has no consensus mapping
    or the price is missing — a screen that cannot run, not an error).

    ``market_id`` (when given) enforces the full-time scope: only
    market ids "1" (1X2), "10" (DNB) and "11" (DC) may be screened —
    the consensus is a full-time 1X2 consensus, so a half-time or
    exotic market priced against it is a false outlier, not a find.
    """
    if market_id is not None and str(market_id) not in S6_FULLTIME_MARKET_IDS:
        return {"outcome": outcome, "sportybet_odds": odds,
                "consensus_fair_odds": None, "edge": None,
                "threshold": threshold, "flag": False,
                "screen_ran": False,
                "note": "Market id %r is not a full-time 1X2-family "
                        "market (ids 1/10/11) — the consensus is a "
                        "full-time consensus; screen cannot run."
                        % (market_id,)}
    fair = derive_fair_odds(fair_probs, family, outcome)
    if fair is None:
        return {"outcome": outcome, "sportybet_odds": odds,
                "consensus_fair_odds": None, "edge": None,
                "threshold": threshold, "flag": False,
                "screen_ran": False,
                "note": "No consensus mapping for family %r outcome %r — "
                        "screen cannot run (S6 scope v1 is the 1X2 family only)."
                        % (family, outcome)}
    return kaunitz_screen(odds, {"fair_odds": {outcome: fair}},
                          outcome, threshold=threshold)


def _s6_params(params):
    """S6 parameters from verifier_params.json (nested "s6" block),
    validated. This function NEVER raises: a non-dict "s6" block, a
    non-numeric value, or an out-of-range value falls back to the
    documented default and is recorded in "problems" (surfaced in the
    verdict file's s6 block), so the reported config always equals
    the effective config and the two call sites (evaluation and the
    verdict block) can never disagree.

    Fail-closed rules: an unknown mode (anything but live/shadow,
    case-insensitive) becomes "shadow" — S6 evaluates but never swaps
    — never live. A threshold outside (0, 1] falls back to its default.
    NE31: min_odds is gone entirely (the F-191 floor is removed, so
    there is no floor to configure or reject). min_books is the
    verifier's floor for load_consensus (effective gate = max(params
    floor, file min_books)); it must be an int >= 2, else 2.
    """
    problems = []
    raw = (params or {}).get("s6")
    if raw is None:
        raw = {}
    elif not isinstance(raw, dict):
        problems.append("s6 block is not an object (%r) — using defaults"
                        % (type(raw).__name__,))
        raw = {}
    threshold = _num(raw.get("threshold"))
    if threshold is None:
        if "threshold" in raw:
            problems.append("s6.threshold %r is not a number — default %.2f"
                            % (raw.get("threshold"), KAUNITZ_DEFAULT_THRESHOLD))
        threshold = KAUNITZ_DEFAULT_THRESHOLD
    elif not 0.0 < threshold <= 1.0:
        problems.append("s6.threshold %.4g out of range (0, 1] — default %.2f"
                        % (threshold, KAUNITZ_DEFAULT_THRESHOLD))
        threshold = KAUNITZ_DEFAULT_THRESHOLD
    # NE31: min_odds is gone (F-191 floor removed). A stale min_odds
    # in the config is recorded, not honoured.
    if "min_odds" in raw:
        problems.append("s6.min_odds is removed (NE31) — ignored")
    min_books = _num(raw.get("min_books"))
    if min_books is None:
        if "min_books" in raw:
            problems.append("s6.min_books %r is not a number — default 2"
                            % (raw.get("min_books"),))
        min_books = 2
    elif min_books < 2:
        problems.append("s6.min_books %.4g below 2 — default 2" % min_books)
        min_books = 2
    else:
        min_books = int(min_books)
    mode = raw.get("mode")
    if mode is None:
        mode = "live"
    else:
        mode = str(mode).strip().lower()
        if mode not in ("live", "shadow"):
            problems.append("s6.mode %r is not live/shadow — fail-closed "
                            "to shadow" % (raw.get("mode"),))
            mode = "shadow"
    return {"threshold": threshold,
            "min_books": min_books, "mode": mode, "problems": problems}


def _live_odds(event, market_id, specifier, outcome):
    """Live inventory price for one (market, outcome), or None.
    Same source the candidates are screened at, so the original and
    the candidates are compared on one price vintage (RT-4)."""
    from goat_verifier_rederive import find_market  # local import: same package
    market = find_market(event, market_id, specifier, outcome)
    if not isinstance(market, dict):
        return None
    outcomes = market.get("outcomes")
    if isinstance(outcomes, dict):
        return _num(outcomes.get(outcome))
    if isinstance(outcomes, list):
        for o in outcomes:
            if isinstance(o, dict) and o.get("name") == outcome:
                return _num(o.get("odds"))
    return None


def evaluate_s6(verdict, leg, event, record, ctx, params, rederived):
    """Evaluate the S6 screen for one MISMATCH leg.

    Returns a dict with "status" one of:
      "no_consensus"   — no consensus file was loaded (S6 cannot run)
      "no_fixture"     — this fixture has no consensus entry (or it
                         was skipped at load: < min_books / malformed)
      "no_outlier"     — screen ran; no eligible candidate is an
                         outlier while the original is not
      "found"          — an eligible consensus-outlier candidate
                         exists (with "target" + "original_screen" +
                         "candidate_screen")
    The returned dict is attached to the rederived result as
    ``s6_evaluation`` by the caller, so the verdict file records
    every S6 evaluation (the 06:30 review scores S6 swaps against
    their counterfactuals — that is how the threshold gets fitted).
    Censored by construction: only legs that reach the S6 branch are
    evaluated (MISMATCH legs S1–S5 left alone); see the module
    docstring (RT-9).

    Eligibility reuses evaluate_candidates() from the swap engine, so
    S6 targets satisfy exactly the S1–S5 bar: same fixture, P1+P2,
    live-bindable, never Under, improvement >= 2 pts combined score
    OR >= 4 pp p_mm. NE31: the F-191 odds floor is removed entirely,
    so there is no floor re-check here and no "candidates_blocked_by_
    floor" reporting — a candidate is screened on the consensus
    screen itself.
    """
    from goat_verifier_swap import evaluate_candidates  # local import: same package
    cfg = _s6_params(params)
    consensus = (ctx or {}).get("consensus")
    if not consensus:
        return {"status": "no_consensus", "threshold": cfg["threshold"],
                "mode": cfg["mode"]}
    event_id = verdict.get("eventId")
    entry = (consensus.get("fixtures") or {}).get(event_id)
    if entry is None:
        return {"status": "no_fixture", "threshold": cfg["threshold"],
                "mode": cfg["mode"], "event_id": event_id}
    fair_probs = entry.get("fair_probs") or {}
    original_family = rederived.get("family")
    # Screen the original at its LIVE inventory price (same source as
    # the candidates), not its recorded board odds: the two vintages
    # can disagree, and the recorded price is exactly what is suspect
    # on a MISMATCH leg. Fall back to the recorded odds when the live
    # price is unavailable (a gone market is S4's business, and S4
    # runs before S6; if S4 found no swap, recorded is the best
    # available). The market id falls back verdict -> leg -> "" so
    # the full-time guard always runs ("" is not a full-time id, so
    # the screen refuses rather than screening a half-time/exotic
    # market against the full-time consensus).
    orig_mid = (verdict.get("market_id") or (leg or {}).get("market_id") or "")
    live_odds = _live_odds(event, verdict.get("market_id"),
                           verdict.get("specifier"), verdict.get("outcome"))
    orig_odds = live_odds if live_odds is not None else verdict.get("odds")
    orig_source = "live" if live_odds is not None else "recorded"
    original_screen = screen_outcome(
        orig_odds, fair_probs, original_family,
        verdict.get("outcome"), threshold=cfg["threshold"],
        market_id=orig_mid)
    candidates = evaluate_candidates(
        verdict, leg, event, record, ctx, params, rederived)
    survivors = []
    screened = []
    for cand in candidates:
        if cand.get("odds") is None:
            # No price — cannot be screened against the consensus fair
            # odds. (NE31: the old floor re-check on cfg["min_odds"]
            # is gone with the F-191 floor.)
            continue
        screen = screen_outcome(
            cand.get("odds"), fair_probs, cand.get("family"),
            cand.get("outcome"), threshold=cfg["threshold"],
            market_id=(cand.get("market_id") or ""))
        screened.append({"market": cand.get("market"),
                         "outcome": cand.get("outcome"),
                         "odds": cand.get("odds"),
                         "screen_edge": screen.get("edge"),
                         "screen_flag": screen.get("flag")})
        # The candidate must be an outlier AND the original must not
        # be one: when the screen endorses the original too, there is
        # nothing to upgrade (S6 is not a re-ranking).
        if screen.get("flag") and not original_screen.get("flag"):
            survivors.append((cand, screen))
    base = {"status": "no_outlier", "threshold": cfg["threshold"],
            "mode": cfg["mode"], "event_id": event_id,
            "n_books": entry.get("n_books"),
            "consensus_method": entry.get("method"),
            "original_screen": original_screen,
            "original_odds_source": orig_source,
            "candidates_screened": screened}
    if not survivors:
        return base
    target, screen = survivors[0]  # candidates arrive tie-break ranked
    base.update({"status": "found", "target": target,
                 "candidate_screen": screen})
    return base


def try_s6_swap(verdict, leg, event, record, ctx, params, rederived, base):
    """The S6 branch of decide_swap (called after S1–S5, only when no
    defect trigger produced a swap). Returns (action, record) or None
    (no S6 swap — the caller falls through to the label path). The
    evaluation is attached to ``rederived["s6_evaluation"]`` either
    way, so the verdict file records it.

    Pool-weight gate: S6 evidence is the cross-bookmaker consensus
    (live market prices), not a fitted model — the P1 pool-weight gate
    does not apply, and the record says so. The unfitted threshold is
    a calibration issue handled by swap scoring + the 30-day gate.
    """
    from goat_verifier_swap import make_swap_record  # local import: same package
    evaluation = evaluate_s6(verdict, leg, event, record, ctx, params, rederived)
    rederived["s6_evaluation"] = evaluation
    if evaluation.get("status") != "found":
        return None
    cfg = _s6_params(params)
    target = evaluation["target"]
    screen = evaluation["candidate_screen"]
    original_screen = evaluation["original_screen"]
    evidence = dict(base.get("evidence") or {})
    evidence["s6_screen"] = {
        "threshold": cfg["threshold"],
        "mode": cfg["mode"],
        "n_books": evaluation.get("n_books"),
        "consensus_method": evaluation.get("consensus_method"),
        "original_edge": original_screen.get("edge"),
        "original_flag": original_screen.get("flag"),
        "candidate_edge": screen.get("edge"),
        "candidate_flag": screen.get("flag"),
        "candidate_consensus_fair_odds": screen.get("consensus_fair_odds"),
        "original_consensus_fair_odds": original_screen.get("consensus_fair_odds"),
        "original_screen_ran": original_screen.get("screen_ran"),
        "original_odds_source": evaluation.get("original_odds_source"),
    }
    reason = ("Kaunitz consensus-outlier screen (P8): SportyBet stands "
              "%.1f%% above the consensus fair price on %s %s @%.2f "
              "(consensus fair %.2f, %s book(s), %s) while the original "
              "%s %s @%s stands %.1f%% — swapped to the outlier market"
              % ((screen.get("edge") or 0) * 100,
                 target.get("market"), target.get("outcome"), target.get("odds") or 0,
                 screen.get("consensus_fair_odds") or 0,
                 evaluation.get("n_books"),
                 evaluation.get("consensus_method"),
                 verdict.get("market"), verdict.get("outcome"),
                 verdict.get("odds"),
                 (original_screen.get("edge") or 0) * 100))
    if cfg["mode"] == "shadow":
        # The shadow record must not overwrite the underlying
        # disagreement: the leg reached S6 only because P2 disagreed
        # with it, and the 06:30 review counts labels by trigger.
        # Keep the disagreeing check codes on the record so the
        # disagreement stays visible (RT-8).
        checks = (rederived or {}).get("checks") or {}
        disagree = sorted(k for k, v in checks.items()
                          if isinstance(v, dict) and v.get("status") == "DISAGREE")
        rec = dict(base, kind="label", trigger="S6",
                   reason=(reason + " — SHADOW MODE: evaluated only, "
                           "no swap applied; the original ships. "
                           "Underlying P2 disagreement: %s."
                           % (", ".join(disagree) if disagree else "none recorded")),
                   label="S6_SHADOW")
        rec["disagree_checks"] = disagree
        rec["evidence"] = evidence
        rec["s6_would_swap"] = {
            "market": target.get("market"),
            "market_id": target.get("market_id"),
            "specifier": target.get("specifier"),
            "outcome": target.get("outcome"),
            "odds": target.get("odds"),
            "combined_score": target.get("combined_score"),
            "screen_edge": screen.get("edge"),
        }
        return "label", rec
    action, rec = make_swap_record(base, target, "S6", reason, evidence, verdict)
    # S6 evidence is the consensus (live market prices), not a fitted
    # model: the P1 pool-weight gate does not apply.
    rec["pool_weight_status"] = "not_applicable"
    rec["pool_weight_detail"] = ("S6 rests on the cross-bookmaker consensus "
                                 "of live prices (Kaunitz P8), not on a "
                                 "competing fitted model (P1 does not apply); "
                                 "the unfitted threshold is a calibration "
                                 "matter for swap scoring + the 30-day gate")
    return action, rec
