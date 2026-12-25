#!/usr/bin/env python3
"""goal_verifier.py — Goal Verifier (NE5): the merged verifier (C1),
renamed and live on ALL legs.

Canonical entry module for the Goal Verifier. It re-exports the merged
verifier (goat_verifier.py — filename kept so existing imports keep
working) and adds the Goal Verifier driver: every verdict on the board
is reviewed, not just the Top 10 / Top 40 slice, and every verdict gains
a verdict["goal_verifier"] block with the two jobs Peter approved
(2 Dec 2026 ~07:39 WAT):

  1. Second-engine agreement — the story selector's pick for the fixture
     (goal_verifier_story.get_story_pick) vs the engine pick: same
     market, or a different market, and the calibrated-edge distance.
  2. Evidence audit — audit_pick(verdict, enrichment) from
     goal_verifier_evidence (NE4's real module, landed by the
     integration): the pick recomputed from its own cited data.
  3. Kaunitz S6 (INTEGRATION): a consensus-outlier finding from
     evaluate_s6 (goat_verifier_p8) on MISMATCH legs is a third
     clause-(A) trigger (GOAL_S6), live mode only.
  4. D3 independence (Phase 1, approved 3 Dec 2026): the verifier's
     independent check (verifier_independence.py — pi-style ratings
     model + second feed + its own calibration map; disagreement
     thresholds <3pp noise / >=5pp genuine / >10pp from the de-vigged
     close outlier). Labels and audit flags ONLY: a hold escalates
     KEEP to KEEP_LABELLED, never fires a swap, never removes a leg.
     The independence audit rides on verdict["goal_verifier"]
     ["independence"] and on swap/label records' evidence.

Swap rule — "strongly disagrees", EXACT (do not reinterpret):
  SWAP iff (A) the evidence audit rates the pick NOT_SUPPORTED (delta
  >= 10 pts against, or missing/empty source, or an edge-sign-flipping
  arithmetic error) OR the story engine picks a different market whose
  calibrated win probability exceeds the engine pick's by > 2 pts OR
  the Kaunitz S6 screen finds a consensus-outlier target (live mode
  only); AND (B) the swap target passes deterministic checks (not
  Under-direction, specifier present, rule-25 EV >= 0 where
  applicable); AND (C) the swap target's calibrated win probability
  ĉ exceeds the original pick's ĉ by > 2 pts. There is NO price/EV
  condition on the target — the swap is pure win probability, whatever
  the odds (NE32, Peter's decision 2 Dec 2026 ~17:58 WAT: no
  odds-derived criterion may decide a selection).
  If (A) holds but no target clears (B)+(C): KEEP_LABELLED with a
  VERIFIER_FLAG (difference-log label record). Otherwise KEEP.
  A leg is NEVER removed. After a SWAP the target pick is itself
  evidence-audited (audit_swap_target on a target pseudo-verdict) and
  the result is stored as goal_verifier.swap_target_audit — slip
  eligibility is judged on the FINAL pick, so final_audit() returns
  the swap-target audit on SWAP legs and the evidence audit otherwise.

  C1 MISMATCH is NOT a swap trigger (coordinator rule, 2 Dec 2026):
  the C1 gate's MISMATCH verdict is unstable across runs (23 of 40 legs
  flipped verdict between the 2 Dec pass-2 report and a full-scope
  re-verification; D10 110, D6 99, D7 91, D4 77, D5 53) — a leg swaps
  ONLY on the two-question rule above. A C1 MISMATCH with a passing
  evidence audit and no story alternative is KEEP_LABELLED at most,
  never a swap; under the brief's rule it is KEEP (the audit is the
  evidence authority, and with a 97.3% full-scope mismatch rate,
  labelling every C1 mismatch would flood the log with an unstable
  signal). The legs list still records the C1 verdict verbatim.

Swap-record semantics (standardised with NE10): on a SWAP the
verdict's own market/outcome/odds/specifier fields (and market_id) are
the FINAL post-swap selection — what is booked and shown as the
selection — and verdict["goal_verifier"]["swap"] holds the ORIGINAL
pick {market, outcome, odds, specifier} plus the reason. The verdict
fields are rewritten by _apply_repairs (merged verifier) when it builds
the swapped board; the goal_verifier block records the original pick
so the swap is reversible from the board alone.

"Calibrated win probability" ĉ (NE32, the swap decision's quantity):
the model probability minus the interim band-discount gap applied
ONCE, minus 4 pts for corner picks, minus 5 pts for thin data
(goat_scoring.confidence_from_raw — the single place the discounts
are subtracted). For the selected market ĉ is the verdict's recorded
confidence, thin-corrected (confidence − 5 when thin_data — the
recorded confidence is the engine's claimed ĉ; recomputing from
raw_prob would be wrong for DNB, whose raw_prob is the not-lose
probability). For a swap target ĉ is recomputed from the candidate's
re-derived probability and margin-removed implied probability. The
swap rule compares ĉ, not edges: a target swaps iff its ĉ exceeds the
selected market's ĉ by > 2 pts (ε). "Calibrated edge"
((calibrated_probability * odds − 1) * 100) is retained as a DISPLAY
field on the board and in the agreement evidence — it no longer
decides any swap (NE32, Peter's decision 2 Dec 2026 ~17:58 WAT:
no odds-derived criterion may decide a selection). This is a stated
definition, not a fitted quantity.

Difference-log extension (§7.1, additive — the existing schema check
still passes): every swap/label record's evidence block gains a
"goal_verifier" key carrying the two-question evidence
{"agreement": {...}, "evidence_audit": {...}} (the same dicts stored on
the verdict). No required field changes; the old schema still validates.

Exit ladder (unchanged from the merged verifier): 0 = PASS /
PASS_WITH_SWAPS / PASS_LABELLED (board may book); 1 = WITHHELD (do not
book); 2 = usage / unreadable inputs (also WITHHELD). --blocking stays
OFF by default (report-only) until Peter approves blocking.

Cannot-derive cap (NE5 decision, documented): the merged verifier
withholds when rederive_leg's UNVERIFIABLE share exceeds the params cap.
The Goal Verifier counts only legs it could NOT JUDGE AT ALL — no
re-derived probability AND the evidence audit UNVERIFIABLE. A leg the
audit judges NOT_SUPPORTED (missing/empty source) IS judged: the cap is
for verifier blindness, not board weakness, and withholding a board
because 30 legs are unsupported would contradict the NE5 rule, whose
designed response to an unsupported pick is KEEP_LABELLED. On the
2 Dec board 30 legs lack goals data (no halves, no xG) — all 30 are
audit-judged NOT_SUPPORTED, so the cap basis is 0 after the Goal Bounds
"+" parse fix (3 legs); the summary still reports the raw
cannot_derive_probability count (30) for transparency.

Usage:
  python3 engine_selfcheck.py --date 2026-12-02 --run-dir DIR \\
      --verdicts verdicts.json --slips slips.json \\
      --events events.json --enrichment enrichment_v2.json \\
      [--story-verdicts story_verdicts.json] [--football-data DIR] \\
      [--blocking] [--verifier-params verifier_params.json] \\
      [--validator PATH] [--pool-weights pool_weights.json] \\
      [--consensus consensus.json] [--out-dir DIR]
      [--fixed-timestamp ISO] [--timeout SEC]
  python3 engine_selfcheck.py --date 2026-12-02 --run-dir DIR --stage p3 \\
      --booking booking.json --codes codes.json \\
      --verified-slips swapped_slips.json [--verifier-params ...]

Stdlib only (plus the C1 sibling modules, stdlib-only themselves).
Read-only on inputs: the driver never writes to the run folder except
for its own artifacts in --out-dir (default: the run folder itself),
and never modifies the verdicts/slips files it was given — EXCEPT with
--promote (B1), which after a PASSING run only backs up verdicts.json /
slips.json and copies the swapped board over them (see
promote_swapped_board). Without --promote the swapped board stays in
its side files and no downstream consumer ever sees it.
"""

import copy
import json
import os
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Phase 5 (10 Dec 2026): this module moved into engine/; its
# sibling data files (validate_board.py, verifier_params.json,
# story_selector.py) still live one level up, in files/.
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import board_generation  # noqa: E402

# The merged verifier, re-exported: goal_verifier.py is the canonical
# entry module; goat_verifier.py keeps its filename so every existing
# import (tests, verifier_agent, the fix loop) keeps working.
from . import goat_verifier as _merged  # noqa: E402
from .goat_verifier import (  # noqa: E402
    _apply_repairs,
    _emit_withheld,
    _revert_swaps,
    _s6_verdict_block,
    _unbindable_legs,
    _withheld_result,
    atomic_write_json,
    board_hash,
    event_list,
    load_json_strict,
    load_params,
    run_p1,
    run_p3,
    slip_legs_by_name,
    verdict_list,
)
from .goat_verifier_market_model import ev_at_p, p_mm_for_market  # noqa: E402
from .goat_verifier_poolweight import load_pool_weights  # noqa: E402
from .goat_verifier_rederive import (  # noqa: E402
    devig_1x2,
    find_1x2,
    infer_family,
    is_under_direction,
    league_corner_mean,
    league_half_means,
    rederive_leg,
)
from .goat_verifier_swap import (  # noqa: E402
    _apply_pool_gate,
    _delta_block,
    _original_block,
    evaluate_candidates,
    make_swap_record,
    validate_log,
    write_swap_log_atomic,
)
# Phase 5 (10 Dec 2026): the folded-in engine self-check's pure
# functions live in engine/phase5_checks.py (no import of this module,
# so no cycle): the raw-only re-derivation inputs, the rebuilt D10,
# the M1 mismatch trigger, the tri-state outcomes and the C2 surfacing.
from .phase5_checks import (  # noqa: E402
    DISAGREEMENT_REPORTING_SHARE,
    HARD_INTEGRITY_CAP_SHARE,
    HARD_INTEGRITY_CODES,
    MISMATCH_BAR_PTS,
    MODEL_LABEL_ALERT_SHARES,
    assert_no_drop,
    board_integrity_summary,
    c2_for_pair,
    d10_evidence_trail,
    hard_block_decision,
    honest_counts,
    leg_inputs,
    leg_outcome,
    m1_gap,
    raw_only_verdict,
    surface_c2_disagreements,
    tri_state,
)
from .goal_verifier_evidence import (  # noqa: E402
    audit_board_priced_lines,
    audit_pick,
)
import goat_scoring as gs  # noqa: E402  (NE32: ĉ via confidence_from_raw)
from .goal_verifier_story import (  # noqa: E402
    canonical_key,
    get_story_pick,
    picks_agree,
)

# D3 (Phase 1, approved 3 Dec 2026): verifier independence. Guarded
# import — verifier_independence.py is stdlib-only and dependency-free,
# so this cannot fail in the integrated tree; if it is ever absent the
# independence check degrades to "not_available" and the swap rule
# (NE32) runs exactly as before.
try:
    from verifier_independence import independence_audit as _independence_audit
    from verifier_independence import LABEL_GENUINE as _IND_LABEL_GENUINE
    from verifier_independence import LABEL_OUTLIER as _IND_LABEL_OUTLIER
except Exception:  # noqa: BLE001 — independence is labels-only, never blocking
    _independence_audit = None
    _IND_LABEL_GENUINE = "GENUINE_DISAGREEMENT"
    _IND_LABEL_OUTLIER = "OUTLIER"

__all__ = [name for name in dir(_merged) if not name.startswith("_")]
__all__ += ["VERIFIER_NAME", "VERIFIER_VERSION", "GOAL_VERIFIER_VERSION",
            "calibrated_edge", "engine_calibrated_edge", "build_agreement",
            "chat_for_selected", "chat_for_candidate",
            "target_passes_checks", "decide_goal_action",
            "b3_shadow_enabled", "write_b3_shadow_log",
            "build_swap_target_pseudo_verdict", "audit_swap_target",
            "final_audit", "promote_swapped_board", "run_goal_verifier",
            "main", "build_independence_audit"]

WAT = ZoneInfo("Africa/Lagos")
VERIFIER_NAME = "Goal Verifier"
VERIFIER_VERSION = "goal-verifier 1.0.0"
GOAL_VERIFIER_VERSION = VERIFIER_VERSION  # alias: the version string the
# verdict file carries. goat_verifier.VERIFIER_VERSION ("goat-verifier
# 1.1.0") is intentionally NOT changed — test_p8.py pins it.

# Swap-rule constants.
# NE32 (2 Dec 2026, Peter: drop the price check — pure win
# probability): SWAP_MIN_CAL_EDGE_GAIN_PTS = 5.0 (clauses (A-story)
# and (C)) is REMOVED. The swap rule is now a calibrated-win-
# probability comparison: SWAP_MIN_CHAT_GAIN_PTS = 2.0 (ε).
SWAP_MIN_CHAT_GAIN_PTS = 2.0  # clauses (A-story) and (C): ĉ-gain > ε


def swap_gain_ok(chat_target, chat_selected):
    """The verifier swap rule, one predicate (NE32, reaffirmed delta
    slice D 14 Dec 2026): swap only when the target's calibrated win
    probability ĉ exceeds the selected market's ĉ by MORE than 2
    points. Pure win probability — no EV, edge, odds or price
    condition in this predicate. Exactly +2.0 does
    not swap. Uncomputable ĉ on either side fails closed."""
    if chat_target is None or chat_selected is None:
        return False
    return (chat_target - chat_selected) > SWAP_MIN_CHAT_GAIN_PTS
# NE31 (2 Dec 2026, Peter: remove ALL odds bounds + the 65% bar):
# SWAP_MIN_ODDS = 1.25 (clause (B), the F-191 floor) and
# SWAP_MIN_RAW_PROB = 0.65 (clause (B), rule-19 floor) are REMOVED
# ENTIRELY. Clause (B) is now: not Under-direction, specifier present,
# rule-25 EV >= 0 where applicable. No odds floor, no probability bar.
# NOTE (delta slice D, 14 Dec 2026): clause (B3) EV>=0 for DNB/DC
# targets sits in tension with the pure-win-probability doctrine.
# Removing it was tried and reverted in this slice: frozen-board
# swaps jumped 5 -> 18 (test_goal_verifier_ne5), i.e. B3 is
# load-bearing against negative-EV DNB/DC targets whose chat gain
# clears +2. Option A prep (14 Dec 2026, no doctrine change): B3
# stays, re-documented as a cross-market consistency check -- a
# DNB/DC target must not be priced worse than the book's own 1X2
# fair price (its chat is derived from that same de-vigged 1X2, so
# the gain is partly arithmetic) -- and every would-be swap it
# blocks is shadow-logged record-only (b3_shadow, below) so the
# keep/remove/narrow call can rest on settled outcomes.
SWAP_TRIGGER_AUDIT = "GOAL_AUDIT"
SWAP_TRIGGER_STORY = "GOAL_STORY"
SWAP_TRIGGER_BOTH = "GOAL_BOTH"
SWAP_TRIGGER_S6 = "GOAL_S6"  # INTEGRATION: Kaunitz S6 consensus-outlier finding
# Phase 5 (10 Dec 2026): M1 is the NEW swap trigger — re-derivation
# mismatch beyond MISMATCH_BAR_PTS (phase5_checks). Not the old "M1"
# in the comments below (the NE28/F1 swap-target audit gate, which
# reverts a swap whose target fails its audit); that gate keeps its
# job and its name in prose, while the trigger value on a Phase 5
# swap record is "M1".
SWAP_TRIGGER_M1 = "M1"
LABEL_VERIFIER_FLAG = "VERIFIER_FLAG"

# Families whose specifier carries a line and must be non-empty (clause B).
_LINE_FAMILIES = ("totals", "asian_totals", "team_totals", "asian_handicap",
                  "corners", "halves", "cards_shots_fouls_offsides",
                  "goal_bounds")


def _now_iso(fixed=None):
    if fixed:
        return fixed
    return datetime.now(timezone.utc).isoformat()


def _now_wat(fixed=None):
    """D7 clock (NE21, 2 Dec 2026): when --fixed-timestamp was passed
    explicitly, D7 evaluates live-bindability against that frozen
    instant instead of the wall clock, so a run is reproducible at
    any time of day. When no fixed timestamp was passed this is
    exactly datetime.now(WAT) — production behaviour unchanged.
    An unparseable fixed value falls back to the wall clock (the
    timestamp string itself is still recorded verbatim in the
    verdict file, as before)."""
    if fixed:
        try:
            parsed = datetime.fromisoformat(str(fixed).replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(WAT)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=WAT)
        return parsed.astimezone(WAT)
    return datetime.now(WAT)


def _today_wat():
    return datetime.now(WAT).strftime("%Y-%m-%d")


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Calibrated edge
# ---------------------------------------------------------------------------

def calibrated_edge(probability, odds):
    """Edge in points at a calibrated probability: (p * odds - 1) * 100."""
    if probability is None or odds is None:
        return None
    return (probability * odds - 1.0) * 100


def engine_calibrated_edge(verdict):
    """The engine pick's calibrated edge: confidence is the
    band-discounted calibrated probability, so (confidence/100 * odds
    - 1) * 100. None when confidence or odds are missing.
    NE32: retained as a DISPLAY/diagnostic quantity — it no longer
    decides any swap (the swap rule compares ĉ, not edges)."""
    confidence = _num((verdict or {}).get("confidence"))
    odds = _num((verdict or {}).get("odds"))
    if confidence is None or odds is None:
        return None
    return calibrated_edge(confidence / 100.0, odds)


# ---------------------------------------------------------------------------
# Calibrated win probability ĉ (NE32) — the swap decision's quantity
# ---------------------------------------------------------------------------

def chat_for_selected(verdict):
    """The selected market's calibrated win probability ĉ (NE32).

    The verdict's recorded confidence IS the engine's claimed ĉ — it
    is what the board prints and the evidence audit checks. The
    thin −5 is applied here because the 2 Dec board's recorded
    confidence predates NE28 F4 and omits it on thin legs (on the
    regen board 46 of 47 legs whose recorded confidence diverges from
    confidence_from_raw differ by exactly +5.0, all thin). Recomputing
    from raw_prob would be wrong for DNB: verdict raw_prob is the
    not-lose probability (Liverpool DNB sr:match:72221448: raw 69.5,
    confidence 76.0, push-adjusted win prob 85.3 — a recompute gives
    57.5). None when confidence is missing."""
    confidence = _num((verdict or {}).get("confidence"))
    if confidence is None:
        return None
    if (verdict or {}).get("thin_data"):
        return round(confidence - 5.0, 1)
    return round(confidence, 1)


def chat_for_candidate(candidate, verdict, event=None):
    """A swap target's calibrated win probability ĉ (NE32), or None
    when it cannot be computed from the record (fail closed).

    ĉ = confidence_from_raw(probability×100, implied_pct, corner,
    thin=verdict thin_data): band gap once, −4 corners, −5 thin.
    implied_pct is the candidate's margin-removed implied_prob when
    present (evaluate_candidates targets always carry it); else one
    derivation attempt from the live inventory (the story candidate
    is stamped with it by _story_pick_as_candidate, so this path is
    a fallback only). A candidate with no probability or no implied
    probability has no ĉ and can never clear clause (C)."""
    prob = _num((candidate or {}).get("probability"))
    if prob is None:
        return None
    implied = _num((candidate or {}).get("implied_prob"))
    if implied is None and event is not None:
        try:
            from .goat_verifier_rederive import _bind_by_name
            family = ((candidate or {}).get("family") or infer_family(
                (candidate or {}).get("market") or "",
                (candidate or {}).get("outcome") or ""))
            bound = _bind_by_name(event, family, (candidate or {}).get("market"),
                                  (candidate or {}).get("outcome"),
                                  (candidate or {}).get("specifier"))
            if bound is not None:
                frac = gs.margin_removed_implied_for_market(
                    bound, (candidate or {}).get("outcome"))
                if frac is not None:
                    implied = frac * 100.0
        except Exception:  # noqa: BLE001 — fail closed, no ĉ
            implied = None
    if implied is None:
        return None
    family = ((candidate or {}).get("family") or infer_family(
        (candidate or {}).get("market") or "",
        (candidate or {}).get("outcome") or ""))
    corner = family == "corners"
    thin = bool((verdict or {}).get("thin_data"))
    return round(gs.confidence_from_raw(prob * 100.0, implied,
                                        corner=corner, thin=thin), 1)


def _story_pick_chat(story_pick, verdict, event=None):
    """The story pick's ĉ (NE32), or None when it cannot be computed.

    The story pick carries final_p (its probability) and, in tests /
    adapter-supplied records, its own implied_prob. Otherwise the
    implied probability is derived from the live inventory via the
    bound candidate form (_story_pick_as_candidate stamps it). A
    story pick with no probability or no implied probability has no
    computable ĉ — (A-story) cannot fire (fail closed)."""
    if story_pick is None:
        return None
    final_p = _num(story_pick.get("final_p"))
    if final_p is None:
        return None
    implied = _num(story_pick.get("implied_prob"))
    if implied is None:
        cand = _story_pick_as_candidate(story_pick, event)
        if cand is not None:
            implied = _num(cand.get("implied_prob"))
    if implied is None:
        return None
    family = infer_family(story_pick.get("market") or "",
                          story_pick.get("outcome") or "")
    return round(gs.confidence_from_raw(
        final_p * 100.0, implied, corner=(family == "corners"),
        thin=bool((verdict or {}).get("thin_data"))), 1)


# ---------------------------------------------------------------------------
# Agreement half (job 1)
# ---------------------------------------------------------------------------

def build_agreement(verdict, story_pick):
    """The agreement dict for one verdict.

    story_pick: the normalized story pick from get_story_pick (or None).
    agree is True only when the story engine picks the SAME market
    (canonical keys equal). distance_pts is the calibrated-edge distance
    (story edge minus engine edge, points) — a DIAGNOSTIC only since
    NE32: the swap rule compares ĉ, not edges (see chat_for_selected /
    chat_for_candidate and decide_goal_action).
    """
    engine_edge = engine_calibrated_edge(verdict)
    if story_pick is None:
        return {
            "story_pick": None,
            "agree": False,
            "distance_pts": None,
            "evidence": "story selector made no pick for this fixture "
                        "(no-bet / no story data) — no second engine to "
                        "agree or disagree with",
        }
    story_block = {"market": story_pick["market"],
                   "outcome": story_pick["outcome"],
                   "odds": story_pick["odds"],
                   "specifier": story_pick["specifier"]}
    agree, unmapped = picks_agree(verdict, story_pick)
    story_edge = story_pick.get("edge_pts")
    distance = None
    if story_edge is not None and engine_edge is not None:
        distance = round(story_edge - engine_edge, 1)
    bits = []
    bits.append("story pick %s %s @%s (edge %s pts)" % (
        story_pick["market"], story_pick["outcome"], story_pick["odds"],
        ("%+.1f" % story_edge) if story_edge is not None else "n/a"))
    bits.append("engine edge %s pts" % (
        "%+.1f" % engine_edge) if engine_edge is not None else "n/a")
    if distance is not None:
        bits.append("edge distance %+.1f pts" % distance)
    bits.append("same market" if agree else "different market")
    if unmapped:
        bits.append("unmapped story market — compared on raw spellings")
    return {"story_pick": story_block,
            "agree": bool(agree),
            "distance_pts": distance,
            "evidence": "; ".join(bits)}


# ---------------------------------------------------------------------------
# Clause (B): deterministic checks on a swap target
# ---------------------------------------------------------------------------

def _rule25_ev(target, event):
    """The rule-25 EV edge (points) for a DNB/DC target, from the live
    1X2 — the same quantity P1's R25 recomputes from the verdict's
    p_win/p_draw. Returns None when the target is not DNB/DC or the EV
    cannot be computed (no event / no 1X2 / unknown outcome)."""
    family = target.get("family") or infer_family(
        target.get("market") or "", target.get("outcome") or "")
    if family not in ("draw_no_bet", "double_chance"):
        return None
    if event is None:
        return None
    # D2 (3 Dec 2026, Peter-approved): the live de-vig is power — pass
    # it explicitly (D2 review, 6 Dec 2026) rather than relying on the
    # devig_1x2 default, so a future default change cannot silently
    # flip the rule-25 EV. _rule25_ev takes no params (pure function),
    # so the D2 live method is named here.
    probs = devig_1x2(find_1x2(event) or {}, method="power")
    if probs is None:
        return None
    odds = _num(target.get("odds"))
    if odds is None:
        return None
    outcome = str(target.get("outcome") or "")
    p_draw = probs["Draw"]
    if family == "draw_no_bet":
        # Only the standard "Draw No Bet" market refunds on the draw.
        # "Home No Bet" / "Away No Bet" refund on the NAMED team
        # instead (outcomes {Draw, Away} / {Home, Draw}) — the standard
        # DNB EV formula does not apply to them, and neither does P1's
        # R25 (which applies the standard formula with the verdict's
        # p_win). Their EV is unverifiable here, so they fail closed.
        # (The story engine names the same market "DNB" — that IS the
        # standard market and stays verifiable.)
        market = str(target.get("market") or "")
        if market != "DNB" and "Draw No Bet" not in market:
            return None
        side = "Home" if outcome in ("Home", "1") else "Away"
        p_win = probs[side]
        fair = (1.0 - p_draw) / p_win
        return p_win * (odds - fair) * 100
    if outcome in ("Home or Away", "12", "1 or 2"):
        p_event = 1.0 - p_draw
    elif outcome in ("Home or Draw", "1X", "1 or X"):
        p_event = probs["Home"] + p_draw
    elif outcome in ("Draw or Away", "X2", "X or 2"):
        p_event = p_draw + probs["Away"]
    else:
        return None
    if not (0.0 < p_event < 1.0):
        return None
    return p_event * (odds - 1.0 / p_event) * 100


def _rule25_ev_ok(target, event):
    """Clause (B3): rule-25 EV >= 0 for a DNB/DC target, from the
    live 1X2 -- a cross-market consistency check, not a value
    filter: the target must not be priced worse than the book's
    own 1X2 fair price. Returns (ok, reason). Fails closed:
    without the event or the 1X2 the EV cannot be verified, so the
    target does not clear (B). See the B3 note at
    SWAP_MIN_CHAT_GAIN_PTS (14 Dec 2026)."""
    family = target.get("family") or infer_family(
        target.get("market") or "", target.get("outcome") or "")
    if family not in ("draw_no_bet", "double_chance"):
        return True, "rule 25 does not apply (not DNB/DC)"
    ev = _rule25_ev(target, event)
    if ev is None:
        return False, "rule-25 EV unverifiable (no live event/1X2 or unknown outcome %r)" % str(target.get("outcome") or "")
    if ev >= 0:
        return True, "rule-25 EV %+.1f pts >= 0" % ev
    return False, "rule-25 EV %+.1f pts < 0" % ev


# NE31: _pivot_valid() is deleted with the clause-(B) 65% bar it
# served (it was used only by the removed (B5) check below).


def _specifier_present(target):
    """Clause (B) specifier check: the specifier field exists; line
    families additionally need a non-empty, parseable line."""
    if target.get("specifier") is None:
        return False, "specifier missing"
    spec = str(target.get("specifier") or "")
    family = target.get("family") or infer_family(
        target.get("market") or "", target.get("outcome") or "")
    if family in _LINE_FAMILIES:
        if not spec:
            return False, "specifier missing (line market needs one)"
        from .goat_verifier_rederive import parse_line
        if parse_line(spec) is None and parse_line(target.get("outcome") or "") is None:
            return False, "specifier %r carries no parseable line" % spec
    return True, "specifier present"


def target_passes_checks(target, event, verdict=None):
    """Clause (B) on one swap target. Returns (ok, [reasons]).

    (B1) not Under-direction; (B2) specifier present; (B3) rule-25 EV
    >= 0 where applicable (see B3 note at SWAP_MIN_CHAT_GAIN_PTS).
    NE31: the old (B2) odds floor (1.25) and
    the old (B5) raw_prob >= 65% / pivot-valid check are removed
    entirely; the checks are renumbered. A target with no price at
    all is still malformed and fails the check below.
    """
    reasons = []
    family = target.get("family") or infer_family(
        target.get("market") or "", target.get("outcome") or "")
    market = target.get("market") or ""
    outcome = target.get("outcome") or ""
    if is_under_direction(family, market, outcome):
        reasons.append("Under-direction target (rule 17)")
    # A DNB/DC target on a HALF market cannot be R25-verified: P1's
    # R25 recomputes the EV edge from the verdict's match-level
    # p_win/p_draw, so a half-based edge always misses its ±1.5pt
    # tolerance and the swap is reverted. Such a target does not clear
    # (B) — the leg keeps its original pick (labelled) instead.
    if family in ("draw_no_bet", "double_chance") and (
            "1st Half" in market or "2nd Half" in market
            or market.startswith("H1 ") or market.startswith("H2 ")):
        reasons.append("half DNB/DC target is not R25-verifiable "
                       "(P1 uses the match 1X2)")
    # NE31: the F-191 odds floor is gone. Only a missing price fails.
    odds = _num(target.get("odds"))
    if odds is None:
        reasons.append("odds missing (no price on the target)")
    ok_spec, why_spec = _specifier_present(target)
    if not ok_spec:
        reasons.append(why_spec)
    ok_ev, why_ev = _rule25_ev_ok(target, event)
    if not ok_ev:
        reasons.append(why_ev)
    return (not reasons), reasons


# ---------------------------------------------------------------------------
# B3 shadow log (option A prep, 14 Dec 2026): record-only
# ---------------------------------------------------------------------------
# Every target clause (B3) alone blocks that would otherwise have
# swapped (clause (A) fired, clause (C) chat-gain > 2 -- or an S5
# Under pivot, which has no gain bar) is recorded with target, chat
# gain, rule-25 EV and family, plus settlement-ready fields, so the
# blocked set can be settled and the B3 keep/remove/narrow call made
# on hit rate / CLV / ROI instead of doctrine. RECORD-ONLY: nothing
# here selects, books or changes an action; B3 stays exactly as is.
# Fail-open: any error building/emitting/writing a record is
# swallowed (printed by the writer) and the decision stands.
# Kill switch: GOAT_B3_SHADOW=0/off/false/no records nothing.
# Verifiability fail-closes (half DNB/DC, Home/Away No Bet, no live
# 1X2) are NOT shadow-logged: their EV is uncomputable, they are not
# part of the B3 question, and they stay blocked under every option.
# Schema b3_shadow/2 (writer fix, 14 Dec 2026): every row is a
# complete pair -- blocked `target` vs the leg that actually
# shipped (`shipped`: the swap winner on SWAP, a copy of `original`
# on KEEP_LABELLED), each with pick/odds/chat, and settlement has a
# blocked half and a shipped half (result + closing price each).
# /1 rows have no shipped leg on SWAP and never count toward the
# decision bar; the sample clock starts on the first /2 PASS day.
B3_SHADOW_FLAG = "GOAT_B3_SHADOW"


def b3_shadow_enabled(env=None):
    return (env or os.environ).get(B3_SHADOW_FLAG, "").strip().lower() \
        not in ("0", "off", "false", "no")


def _b3_candidate_leg(cand, chat):
    """One candidate-shaped leg (blocked target or shipped winner)
    as recorded on a B3 shadow row. Pure."""
    cand = cand or {}
    return {
        "market": cand.get("market"),
        "outcome": cand.get("outcome"),
        "odds": _num(cand.get("odds")),
        "specifier": cand.get("specifier"),
        "market_id": cand.get("market_id"),
        "family": (cand.get("family") or infer_family(
            cand.get("market") or "", cand.get("outcome") or "")),
        "probability": _num(cand.get("probability")),
        "implied_prob": _num(cand.get("implied_prob")),
        "edge": _num(cand.get("edge")),
        "chat": chat,
    }


def _b3_blocked_record(verdict, cand, event, engine_chat, trigger,
                       under_original, reasons_b):
    """One B3-blocked would-be swap record, or None when this
    B-failure is not a pure B3 block of a would-be swap. Pure:
    no clock, no I/O (the writer stamps run_date/recorded_at)."""
    if len(reasons_b or []) != 1:
        return None  # another (B) failure too: removing B3 alone
        # would not have swapped this target in
    family = cand.get("family") or infer_family(
        cand.get("market") or "", cand.get("outcome") or "")
    if family not in ("draw_no_bet", "double_chance"):
        return None
    ev = _rule25_ev(cand, event)
    if ev is None or ev >= 0:
        return None  # unverifiable (fail-close, not B3) or not blocked
    cand_chat = chat_for_candidate(cand, verdict, event)
    gain = (round(cand_chat - engine_chat, 1)
            if cand_chat is not None and engine_chat is not None
            else None)
    if not under_original and not swap_gain_ok(cand_chat, engine_chat):
        return None  # clause (C) would have blocked it anyway
    return {
        "schema": "b3_shadow/2",
        "record_only": True,
        "decides": False,
        "clause": "B3",
        "blocked_reason": reasons_b[0],
        "trigger": trigger,
        "under_pivot": bool(under_original),
        "event_id": verdict.get("eventId"),
        "home": verdict.get("home"),
        "away": verdict.get("away"),
        "league": verdict.get("league"),
        "kickoff_wat": verdict.get("kickoff_wat"),
        "original": {
            "market": verdict.get("market"),
            "outcome": verdict.get("outcome"),
            "odds": _num(verdict.get("odds")),
            "specifier": verdict.get("specifier"),
            "market_id": verdict.get("market_id"),
            "family": (verdict.get("market_family") or infer_family(
                verdict.get("market") or "",
                verdict.get("outcome") or "")),
            "implied_prob": _num(verdict.get("implied_prob")),
            "edge": _num(verdict.get("value_edge")),
            "chat": engine_chat,
        },
        "target": _b3_candidate_leg(cand, cand_chat),
        # Stamped by _emit_b3_shadow once the shipped leg is known
        # (winner on SWAP, original on KEEP_LABELLED); None here so
        # a row that somehow bypasses emit reads as pair-incomplete,
        # never as silently paired with the original.
        "shipped": None,
        "family": family,
        "chat_gain_pts": gain,
        "rule25_ev_pts": round(ev, 1),
        # Settlement-ready, both legs: a settler fills these from
        # the final score and each leg's closing price. `result`
        # is "win" / "loss" / "refund" (DNB push on a draw, either
        # leg); closing_implied_prob is the de-vigged closing
        # probability in points, the CLV input. Nothing here
        # pre-judges the result.
        "settlement": {
            "status": "pending",
            "home_goals": None, "away_goals": None,
            "blocked": {"result": None, "closing_odds": None,
                        "closing_implied_prob": None},
            "shipped": {"result": None, "closing_odds": None,
                        "closing_implied_prob": None},
            "settled_at": None},
    }


def _emit_b3_shadow(sink, records, action, winner_gain,
                    winner=None, winner_chat=None):
    """Annotate collected B3 records with what actually shipped and
    whether the blocked target would have won the ranking, then
    hand them to the sink (a list to extend, or a callable).
    `shipped` is the winning target's leg on SWAP (pick/odds/chat)
    and a copy of the original leg on KEEP_LABELLED, so every row
    is a complete blocked-vs-shipped pair. Provisional on SWAP:
    the driver re-stamps via _finalize_b3_shadow after the
    target-audit / pool gates, which can revert the swap.
    Fail-open: a broken sink never touches the decision."""
    if sink is None or not records or not b3_shadow_enabled():
        return
    try:
        for rec in records:
            rec["action_taken"] = action
            if action == "SWAP":
                rec["shipped"] = (
                    _b3_candidate_leg(
                        winner,
                        winner_chat if winner_chat is not None
                        else _num((winner or {}).get("chat")))
                    if winner is not None else None)
            else:
                rec["shipped"] = dict(rec.get("original") or {})
            rec["winner_chat_gain_pts"] = (
                round(winner_gain, 1) if winner_gain is not None
                else None)
            gain = rec.get("chat_gain_pts")
            rec["would_have_swapped"] = bool(
                winner_gain is None
                or (gain is not None and gain > winner_gain))
        if callable(sink):
            for rec in records:
                sink(rec)
        else:
            sink.extend(records)
    except Exception:  # noqa: BLE001 — record-only, fail-open
        pass


def _finalize_b3_shadow(records, final_action, final_target=None):
    """Re-stamp one leg's B3 records with the FINAL shipped leg.

    decide_goal_action emits provisionally; downstream the
    swap-target audit gate and the M1 pool gate can revert a SWAP
    to KEEP_LABELLED, in which case the original pick shipped, not
    the winner. Without this re-stamp those rows would pair the
    blocked leg against a pick that never shipped.
    `would_have_swapped` / `winner_chat_gain_pts` are NOT touched:
    they rank the blocked target against the compliant winner,
    which is the counterfactual the bar counts (absent B3 the
    winner still outranks it, and a reverted winner does not fall
    through to the next candidate). Pure; fail-open at the caller.
    """
    for rec in records or []:
        reverted = (rec.get("action_taken") == "SWAP"
                    and final_action != "SWAP")
        rec["swap_reverted"] = bool(reverted)
        if final_action == "SWAP" and final_target is not None:
            rec["action_taken"] = "SWAP"
            rec["shipped"] = _b3_candidate_leg(
                final_target, _num(final_target.get("chat")))
        elif final_action in ("KEEP_LABELLED", "KEEP"):
            rec["action_taken"] = final_action
            rec["shipped"] = dict(rec.get("original") or {})


def write_b3_shadow_log(records, out_dir, date, prefix="",
                        timestamp=None):
    """Write <prefix>b3_shadow_<date>.jsonl in out_dir: meta header
    + one record per B3-blocked would-be swap. Overwrite, not
    append (a same-day re-run replaces its own shadow). Returns the
    path, or None when the kill switch is off, there is nothing to
    record, or the write fails (fail-open: printed, never raised,
    never withholds a board)."""
    if not records or not b3_shadow_enabled():
        return None
    path = os.path.join(out_dir, "%sb3_shadow_%s.jsonl" % (prefix, date))
    try:
        meta = {"record_only": True, "kind": "b3_shadow",
                "schema": "b3_shadow/2", "date": date,
                "recorded_at": timestamp, "rows": len(records),
                "note": "record-only; B3 stays; settle the blocked "
                        "set before any keep/remove/narrow call"}
        with open(path, "w") as fh:
            fh.write(json.dumps(meta) + "\n")
            for rec in records:
                fh.write(json.dumps(dict(rec, run_date=date,
                                         recorded_at=timestamp)) + "\n")
        return path
    except Exception as exc:  # noqa: BLE001 — fail-open sidecar
        print("goal_verifier: b3_shadow write failed (%s: %s) — "
              "record-only, board unaffected"
              % (type(exc).__name__, exc))
        return None


def _swap_write_edge(target, event):
    """The edge written to raw_edge/value_edge for a swapped verdict.

    For DNB/DC targets the board's convention (enforced by P1's R25,
    ±1.5 pts) is the rule-25 EV edge from the live 1X2 — NOT the
    candidate's calibrated-points edge, which differs from the EV edge
    (no draw-refund term; re-derived vs live probabilities) and fails
    R25, reverting the swap. For every other family the candidate's
    calibrated edge is written unchanged. Returns None when the edge
    cannot be determined (the caller then keeps the candidate's edge).
    The decision (clause C) uses ĉ, not the edge — the written board
    edge is a display field (NE32); only the written edge changes."""
    family = target.get("family") or infer_family(
        target.get("market") or "", target.get("outcome") or "")
    if family not in ("draw_no_bet", "double_chance"):
        return _num(target.get("edge"))
    ev = _rule25_ev(target, event)
    if ev is None:
        return _num(target.get("edge"))
    return round(ev, 1)


# ---------------------------------------------------------------------------
# The swap decision (pure function — unit-testable without files)
# ---------------------------------------------------------------------------

def _same_target(a, b):
    """True when two candidate dicts name the same market line."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    return (str(a.get("market_id") or "") == str(b.get("market_id") or "")
            and str(a.get("specifier") or "") == str(b.get("specifier") or "")
            and str(a.get("outcome") or "") == str(b.get("outcome") or ""))


def build_swap_target_pseudo_verdict(verdict, target):
    """A verdict-shaped dict for the SWAP target, for the target re-audit.

    INTEGRATION (coordinator follow-up 2 Dec 2026): slip eligibility is
    judged on the FINAL pick, so a swapped leg needs an evidence audit
    of the TARGET, not only of the engine pick it replaces. The
    pseudo-verdict inherits everything fixture-level from the engine
    verdict (rationale lambdas, evaluated_families reasons,
    score_breakdown, p_win/p_draw, home/away, eventId) and takes the
    target's market/outcome/odds/specifier, its re-derived probability
    as raw_prob (target["probability"] is a fraction), its confidence,
    and its margin-removed implied probability when the candidate
    carries one (else raw 100/odds — the audit flags a non-margin-
    removed implied informationally, it does not fail on it). The
    pivot fields are cleared: the target is not a pivot record.
    """
    pseudo = dict(verdict or {})
    prob = _num((target or {}).get("probability"))
    # NE32: the pseudo-verdict's confidence is the target's ĉ (carried
    # on the target by decide_goal_action as "chat") — the claim the
    # swap decision used. The candidate's raw confidence lacks the
    # thin −5, so using it would make the audit flag
    # THIN_DISCOUNT_INCONSISTENT (WEAKLY-forcing) on every thin-fixture
    # target and the M1 gate would block every thin-fixture swap. A
    # target built without a ĉ (direct callers, old records) falls back
    # to the candidate's confidence, as before.
    target_chat = _num((target or {}).get("chat"))
    # NE28 (F1): the score_breakdown is NOT inherited — it describes
    # the ORIGINAL market's score (its edge/confidence components),
    # not the target's. Auditing the target against the original's
    # breakdown fires SCORE_CONF_MISMATCH / SCORE_EDGE_MISMATCH on
    # every genuine swap, capping the target audit at
    # WEAKLY_SUPPORTED — which would make the F1 gate (SUPPORTED
    # required to ship) a de-facto swap ban. The target has no board
    # score breakdown; the audit judges it on its probability, its
    # confidence formula, and its edges, which the candidate carries.
    pseudo["score_breakdown"] = {}
    pseudo.update({
        "market": target.get("market"),
        "outcome": target.get("outcome"),
        "odds": target.get("odds"),
        "specifier": target.get("specifier") or "",
        "market_id": target.get("market_id") or verdict.get("market_id"),
        "market_family": (target.get("family")
                          or infer_family(target.get("market") or "",
                                          target.get("outcome") or "")),
        "raw_prob": (round(prob * 100, 1) if prob is not None else None),
        "confidence": (target_chat if target_chat is not None
                       else target.get("confidence")),
        "raw_edge": target.get("edge"),
        "value_edge": target.get("edge"),
        "implied_prob": (target.get("implied_prob")
                         if target.get("implied_prob") is not None
                         else (round(100.0 / float(target["odds"]), 1)
                              if _num(target.get("odds")) else None)),
        "pivoted": False,
        "original_under_market": None,
        "goal_verifier_pseudo_target": True,
    })
    return pseudo


def stamp_evidence_audit(audit, selection):
    """Bind an audit to the exact selection it judged.

    Stamps audited market/outcome/specifier/odds and the exact
    evidence_key at creation. Without the stamp a later board-gate
    replacement inherits the label: on 18 Dec 2026, 94 of 147
    final selections carried an audit of a different pick, all
    marked not stale, Kasimpasa corners among them. Mirrors
    coherence_gate.stamp_evidence_audit (kept local: this module
    must not import the board gate)."""
    if isinstance(audit, dict) and isinstance(selection, dict):
        odds = _num(selection.get("odds"))
        key = {"eventId": selection.get("eventId"),
               "market": str(selection.get("market") or "").strip(),
               "outcome": str(selection.get("outcome") or "").strip(),
               "specifier": str(selection.get("specifier")
                                or "").strip(),
               "odds": odds}
        audit["evidence_key"] = key
        audit["audited_market"] = key["market"]
        audit["audited_outcome"] = key["outcome"]
        audit["audited_specifier"] = key["specifier"]
        audit["audited_odds"] = odds
    return audit


def _audit_bound_to(audit, selection):
    if not isinstance(audit, dict) or not isinstance(selection, dict):
        return False
    key = audit.get("evidence_key")
    if not isinstance(key, dict):
        if not audit.get("audited_market"):
            return False
        key = {"eventId": audit.get("audited_eventId"),
               "market": audit.get("audited_market"),
               "outcome": audit.get("audited_outcome"),
               "specifier": audit.get("audited_specifier"),
               "odds": audit.get("audited_odds")}
    if not key.get("market") or not key.get("outcome") \
            or _num(key.get("odds")) is None:
        return False
    if key.get("eventId") and \
            key.get("eventId") != selection.get("eventId"):
        return False
    return (str(key.get("market") or "").strip()
            == str(selection.get("market") or "").strip()
            and str(key.get("outcome") or "").strip()
            == str(selection.get("outcome") or "").strip()
            and str(key.get("specifier") or "").strip()
            == str(selection.get("specifier") or "").strip()
            and _num(key.get("odds")) == _num(selection.get("odds")))


def _swap_target_gate_blocks(swap_target_audit):
    """NE28 (F1): the M1 gate predicate. A swap ships only when its
    target audit returns SUPPORTED. Anything else — NOT_SUPPORTED,
    WEAKLY_SUPPORTED, UNVERIFIABLE, or a missing/non-dict audit —
    blocks the swap: the leg reverts to KEEP_LABELLED with its
    original pick, flagged. A swap target whose probability was never
    verified must never ship as a SELECTION (the 2 Dec GG/NG 2+ swaps
    shipped on a fabricated 94.8% because UNVERIFIABLE targets were
    allowed through).
    """
    if not isinstance(swap_target_audit, dict):
        return True
    return swap_target_audit.get("verdict") != "SUPPORTED"


def audit_swap_target(verdict, target, enrichment, event=None):
    """Evidence-audit the SWAP target (NE4's real audit_pick).

    Returns the audit dict for the target pick. Never raises: on any
    failure it returns an UNVERIFIABLE audit naming the error, so a
    target that cannot be audited ships as unaudited, never as
    silently supported — and never crashes the driver.
    event: the live event packet (or None) — threaded to audit_pick
    so Goal Bounds / Excluded Goals swap targets are re-derived off
    the book's exact-total partition (FIX 1) instead of Poisson.
    """
    try:
        pseudo = build_swap_target_pseudo_verdict(verdict, target)
        return stamp_evidence_audit(
            audit_pick(pseudo, enrichment, event=event), pseudo)
    except Exception as exc:  # noqa: BLE001 — fail-closed audit
        return stamp_evidence_audit(
            {"recomputed_prob": None, "delta_pts": None,
                "verdict": "UNVERIFIABLE",
                "flags": ["TARGET_AUDIT_ERROR"],
                "evidence": ("swap-target audit could not run (%s: %s)"
                             % (type(exc).__name__, exc))},
            target if isinstance(target, dict) else verdict)


def final_audit(verdict):
    """The audit that judges the FINAL (board) pick of one verdict.

    SWAP legs: the swap-target audit (goal_verifier.swap_target_audit)
    — the engine pick's audit judges a pick that no longer ships.
    KEEP / KEEP_LABELLED / no-bet legs: the evidence audit. Slip
    builders judge supported-only eligibility on this function, never
    on evidence_audit alone.
    """
    gv = (verdict or {}).get("goal_verifier") or {}
    audits = [gv.get(name) for name in
              ("evidence_audit", "swap_target_audit")
              if isinstance(gv.get(name), dict)]
    if not audits:
        return gv.get("evidence_audit")
    # The audit bound to the shipped selection judges it, whichever
    # slot it sits in: a reverted swap ships the original pick, so
    # its evidence audit binds; a shipped swap binds the target
    # audit. Neither bound (board-gate replacement, or no stamp)
    # means the label is downgraded, never inherited.
    for audit in audits:
        if _audit_bound_to(audit, verdict):
            out = dict(audit)
            out["evidence_stale"] = False
            out["accepted_verdict"] = audit.get(
                "verdict_before_downgrade") or audit.get("verdict")
            out["verdict"] = out["accepted_verdict"]
            return out
    preferred = gv.get("swap_target_audit") \
        if gv.get("action") == "SWAP" else gv.get("evidence_audit")
    audit = preferred if isinstance(preferred, dict) else audits[0]
    out = dict(audit)
    original = audit.get("verdict_before_downgrade") \
        or audit.get("verdict")
    out["evidence_stale"] = True
    out["accepted_verdict"] = "NOT_SUPPORTED" \
        if original == "NOT_SUPPORTED" else "UNVERIFIABLE"
    out["verdict"] = out["accepted_verdict"]
    return out


def build_independence_audit(verdict):
    """D3: the verifier's INDEPENDENT check for one verdict (labels
    only — never a removal, never a swap trigger).

    Reads verdict["verifier_independence"] — the payload produced
    upstream by whoever computes the verifier's independent
    probabilities (pi-style ratings model + second feed; see
    verifier_independence.independence_audit for the payload schema).
    When the payload is absent the check is "not_available": the
    independence audit is a label the pipeline has not (yet)
    supplied, not evidence against the pick. Never raises.
    """
    payload = (verdict or {}).get("verifier_independence")
    if _independence_audit is None:
        return {"version": None, "status": "not_available",
                "label": None, "sweep": None, "as_of": None,
                "calibration_band": None, "second_feed": None,
                "hold": False, "flags": ["INDEPENDENCE_MODULE_MISSING"],
                "evidence": "verifier_independence module unavailable — "
                            "independent check did not run"}
    try:
        return _independence_audit(payload)
    except Exception as exc:  # noqa: BLE001 — labels-only, fail soft
        return {"version": None, "status": "not_available",
                "label": None, "sweep": None, "as_of": None,
                "calibration_band": None, "second_feed": None,
                "hold": False, "flags": ["INDEPENDENCE_AUDIT_ERROR"],
                "evidence": ("independence audit could not run (%s: %s) — "
                             "flagged, not crashed"
                             % (type(exc).__name__, exc))}


def _independence_suffix(independence):
    """Short reason suffix recording a D3 independence hold, or "".

    Labels only: the suffix names the flag; it never changes which
    action was chosen (the caller decides that)."""
    if not isinstance(independence, dict) or not independence.get("hold"):
        return ""
    ind = independence.get("label") or {}
    bits = []
    if ind.get("label"):
        bits.append("independence %s" % ind["label"])
    if ind.get("delta_pp") is not None:
        bits.append("Δp %s pp" % ind["delta_pp"])
    if independence.get("sweep", {}).get("better_market_missed"):
        bits.append("better market missed (see independence sweep)")
    if independence.get("as_of", {}).get("status") == "LEAK":
        bits.append("as-of leak")
    return "; " + (", ".join(bits) if bits else "independence hold")


def arbiter_final_locked(verdict):
    """True when this row carries the exact signed Arbiter final.

    Arbiter chooses one engine pick. The verifier may label that
    pick, rank it by penalty under C-plus, and record a proposed
    swap for scoring. It must never apply the swap. Before this
    lock the verifier had no Arbiter check of its own, so a swap
    target that passed its audit could replace the signed final
    and only the later release gate would catch the meddling.
    """
    if not isinstance(verdict, dict):
        return False
    arbiter = verdict.get("arbiter")
    if not isinstance(arbiter, dict) or arbiter.get("mode") != "live":
        return False
    final = arbiter.get("final_pick")
    if not isinstance(final, dict) or not final.get("market"):
        return False
    return ((verdict.get("market"),
             str(verdict.get("specifier") or ""),
             verdict.get("outcome"))
            == (final.get("market"),
                str(final.get("specifier") or ""),
                final.get("outcome")))


def apply_arbiter_final_lock(action, target, trigger, reason, verdict):
    """Convert a verifier swap on a signed final to a proposal.

    Returns action, target, trigger, reason and proposal. The
    proposal keeps the verifier view for scoring and review. The
    shipped pick stays the Arbiter final, labelled and penalty
    ranked under C-plus. Supported-only is not approved, so weak
    support alone never removes or replaces the final here.
    """
    if action != "SWAP" or not arbiter_final_locked(verdict):
        return action, target, trigger, reason, None
    proposal = dict(target or {})
    return (
        "KEEP_LABELLED", None, trigger,
        ("Arbiter final lock: verifier proposed %s %s %s, "
         "recorded as a proposal only. The signed Arbiter final "
         "stands, labelled and penalty ranked. Original reason: %s"
         % (proposal.get("market"),
            proposal.get("specifier") or "",
            proposal.get("outcome"), reason)),
        proposal)


def verifier_count_definitions():
    """What the summary counts mean, in plain words.

    Two partitions describe the same reviewed rows, so counts
    from different partitions overlap and must never be added
    together as if they were one partition.
    """
    return {
        "rederivation_partition": (
            "agree, mismatch, unverifiable and skipped partition "
            "the reviewed rows by re-derivation outcome. No bet "
            "rows are counted separately in the leg records."),
        "action_partition": (
            "keep, labels and proposed swaps partition the "
            "selection rows by verifier action. Proposed swaps "
            "split again into shipped and reverted."),
        "overlap": (
            "The partitions overlap by design. One row can be "
            "mismatch in the re-derivation partition and keep, "
            "labelled or proposed swap in the action partition. "
            "Never add counts across partitions."),
        "support_labels": (
            "SUPPORTED, WEAKLY_SUPPORTED, UNVERIFIABLE and "
            "NOT_SUPPORTED are evidence audit labels. Under "
            "C-plus they label and penalty rank. They do not "
            "by themselves remove a leg or replace an Arbiter "
            "final. Supported-only is not approved."),
    }


def decide_goal_action(verdict, audit, story_pick, candidates,
                       event=None, ctx=None, params=None, s6_evaluation=None,
                       independence=None, m1_fired=False, m1_detail="",
                       b3_shadow_sink=None):
    """The Goal Verifier swap decision for one pick.

    verdict: the engine verdict. audit: the evidence-audit dict from
    audit_pick (or None when the audit could not run). story_pick: the
    normalized story pick (or None). candidates: eligible swap targets
    (evaluate_candidates output with require_improvement=False, plus the
    story pick as a candidate when it binds) — each with market,
    market_id, specifier, outcome, odds, probability (fraction),
    edge, confidence, combined_score, family, implied_prob.

    m1_fired / m1_detail: Phase 5 — the new M1 swap trigger. When the
    corrected re-derivation disagrees with the recorded numbers by
    more than MISMATCH_BAR_PTS, M1 fires clause (A) exactly like
    GOAL_AUDIT / GOAL_STORY / GOAL_S6: the leg is swapped when a
    target clears (B)+(C), labelled when none does. The trigger is
    "M1" when M1 is the only firing cause. Default False keeps the
    old behaviour.

    NE32: the swap decision is pure win probability. Clause (C) is
    ĉ(target) − ĉ(selected) > 2 pts (ε); there is no EV/price
    condition. Clause (A-story) is the same ĉ comparison applied to
    the story pick. The returned target carries its ĉ ("chat") and
    ĉ-gain ("chat_gain") so the target audit claims the ĉ the
    decision used and the swap record can report d_chat.

    Returns (action, target_or_None, trigger, reason):
      action "SWAP"         — target clears (B)+(C) under a fired (A).
      action "KEEP_LABELLED" — (A) fired but no target clears (B)+(C).
      action "KEEP"          — (A) did not fire.
    trigger: GOAL_AUDIT / GOAL_STORY / GOAL_BOTH / "NONE" / "M1"
    (Phase 5: "M1" when the re-derivation mismatch is the firing
    cause). A leg is NEVER removed: this function only ever returns
    one of the three actions above.

    B3 shadow (record-only): `b3_shadow_sink` is a list to extend
    (or a callable taking one record) receiving every would-be swap
    clause (B3) alone blocks; None (default) records nothing and the
    decision is byte-identical. Kill switch GOAT_B3_SHADOW=0.
    Fail-open: shadow errors never change the returned action.

    D3 independence (labels only): `independence` is the dict from
    build_independence_audit (verifier_independence.independence_audit).
    It NEVER fires clause (A) and NEVER causes a swap — the NE32 pure-ĉ
    swap rule above is untouched. It only escalates: when the
    independence label is GENUINE_DISAGREEMENT or OUTLIER (or the
    sweep/as-of checks hold) and the action would otherwise be KEEP,
    the action becomes KEEP_LABELLED with the flag named in the reason.
    The leg keeps its original pick, flagged for review. When a swap
    already fires on the NE32 rule, the swap stands and the
    independence label is recorded in the reason only.
    """
    engine_chat = chat_for_selected(verdict)
    # F-351 C-plus integrity: never-ship-Under (rule 17) is kept
    # even though M1/labels generally only penalty-rank. An
    # Under-direction leg fires clause (A) as S5 and pivots to the
    # best compliant candidate; clause (C)'s chat-gain bar does
    # not apply to a pivot (a lower-chance compliant market still
    # beats shipping Under). No compliant candidate: labelled.
    under_original = is_under_direction(
        verdict.get("market_family")
        or infer_family(verdict.get("market") or "",
                        verdict.get("outcome") or ""),
        verdict.get("market"), verdict.get("outcome"))
    audit_fail = bool(audit) and audit.get("verdict") == "NOT_SUPPORTED"
    story_disagrees = False
    story_chat = None
    if story_pick is not None:
        agree, _unmapped = picks_agree(verdict, story_pick)
        if not agree:
            # NE32: (A-story) is a ĉ comparison, not an edge comparison.
            # The old rule fired on (story_edge − engine_edge) >= 5 —
            # an odds-derived criterion deciding whether a swap is even
            # considered, which contradicts Peter's order (2 Dec 2026
            # ~17:58 WAT: no odds-derived criterion may decide a
            # selection; swap iff the target's ĉ exceeds the selected
            # market's ĉ by > ε). The story pick's ĉ is computed the
            # same way as any target's ĉ; an uncomputable story ĉ
            # cannot fire (A-story) — fail closed.
            story_chat = _story_pick_chat(story_pick, verdict, event)
            if swap_gain_ok(story_chat, engine_chat):
                story_disagrees = True
    # INTEGRATION (S6, Peter's order 2 Dec 2026 ~07:39 WAT — Kaunitz live
    # as a verifier swap trigger): a "found" S6 evaluation in live mode
    # is an (A)-trigger input exactly like GOAL_STORY/GOAL_AUDIT. In
    # shadow mode an S6 finding is recorded only, never a trigger (the
    # merged verifier's try_s6_swap shadow semantics). The S6 target
    # still has to clear (B) and (C) like any other candidate — the
    # trigger only fires clause (A).
    s6_target = None
    s6_disagrees = False
    if isinstance(s6_evaluation, dict):
        if s6_evaluation.get("status") == "found":
            s6_target = s6_evaluation.get("target")
            s6_disagrees = (s6_target is not None
                            and s6_evaluation.get("mode") == "live")
    clause_a = (under_original or audit_fail or story_disagrees
                or s6_disagrees or m1_fired)
    if under_original:
        trigger = "S5"
    elif audit_fail and story_disagrees:
        trigger = SWAP_TRIGGER_BOTH
    elif audit_fail:
        trigger = SWAP_TRIGGER_AUDIT
    elif story_disagrees:
        trigger = SWAP_TRIGGER_STORY
    elif s6_disagrees:
        trigger = SWAP_TRIGGER_S6
    elif m1_fired:
        trigger = SWAP_TRIGGER_M1
    else:
        trigger = "NONE"
    if not clause_a:
        # D3: an independence hold escalates KEEP to KEEP_LABELLED
        # (flagged for review, leg kept). It does not fire clause (A)
        # and cannot cause a swap — labels only.
        if isinstance(independence, dict) and independence.get("hold"):
            ind = independence.get("label") or {}
            return ("KEEP_LABELLED", None, trigger,
                    "no strong disagreement: audit %s, story %s; "
                    "independence %s (Δp %s) — ships labelled "
                    "VERIFIER_FLAG for review (leg kept)"
                    % ((audit or {}).get("verdict", "not run"),
                       ("agrees" if story_pick is not None and
                        picks_agree(verdict, story_pick)[0]
                        else ("no pick" if story_pick is None
                              else "disagrees")),
                       ind.get("label"),
                       ("%s pp" % ind.get("delta_pp"))
                       if ind.get("delta_pp") is not None else "n/a"))
        return ("KEEP", None, trigger,
                "no strong disagreement: audit %s, story %s"
                % ((audit or {}).get("verdict", "not run"),
                   ("agrees" if story_pick is not None and
                    picks_agree(verdict, story_pick)[0]
                    else ("no pick" if story_pick is None else "disagrees"))))
    # (A) fired: rank the targets that clear (B) and (C).
    # NE32: clause (C) is pure win probability — ĉ(target) exceeds
    # ĉ(selected) by > ε (2 pts). There is NO EV/price condition on
    # the target, whatever the odds.
    passing = []
    b3_blocked = []
    for cand in candidates or []:
        # A target identical to the engine pick is not a swap (the old
        # enumerator's _same_as_original misses it when the verdict's
        # market_id does not match the inventory id — e.g. "Away O/U").
        if picks_agree(verdict, cand)[0]:
            continue
        ok_b, reasons_b = target_passes_checks(cand, event, verdict)
        if not ok_b:
            # B3 shadow: collect at the B-failure point; emitted
            # below once the shipped action/winner are known.
            # Record-only and fail-open — B3 still blocks.
            if b3_shadow_sink is not None:
                try:
                    _rec = _b3_blocked_record(
                        verdict, cand, event, engine_chat, trigger,
                        under_original, reasons_b)
                    if _rec is not None:
                        b3_blocked.append(_rec)
                except Exception:  # noqa: BLE001 — fail-open
                    pass
            continue
        cand_chat = chat_for_candidate(cand, verdict, event)
        if under_original:
            # Pivot: rank compliant candidates by chat (unknown
            # chat last), no gain bar against the Under leg.
            gain = (cand_chat - engine_chat
                    if cand_chat is not None
                    and engine_chat is not None else 0.0)
            passing.append((gain, cand_chat or 0.0, cand))
            continue
        if engine_chat is None or cand_chat is None:
            continue  # (C) unevaluable — fail closed, no swap on this target
        gain = cand_chat - engine_chat
        if not swap_gain_ok(cand_chat, engine_chat):
            continue
        passing.append((gain, cand_chat, cand))
    if passing:
        # Best first: largest ĉ-gain; tie-breaks mirror
        # the swap engine's (same family, lower odds, market key).
        orig_family = infer_family(verdict.get("market") or "",
                                   verdict.get("outcome") or "")
        passing.sort(key=lambda item: (
            -item[0],
            0 if (item[2].get("family") or infer_family(
                item[2].get("market") or "", item[2].get("outcome") or "")) == orig_family else 1,
            _num(item[2].get("odds")) or 0.0,
            "%s|%s|%s" % (item[2].get("market_id") or "",
                          item[2].get("specifier") or "",
                          item[2].get("outcome") or "")))
        _gain, _chat, target = passing[0]
        # INTEGRATION: when the winning target is the S6 target, the
        # trigger names the finding that supplied it (GOAL_S6), even
        # when the audit/story also fired — the reason still records
        # the other firings via the audit/story evidence on the record.
        if s6_target is not None and _same_target(target, s6_target):
            trigger = SWAP_TRIGGER_S6
        # NE32: the winning target carries its ĉ and its ĉ-gain so the
        # target audit claims the ĉ the decision used and the swap
        # record's delta can report d_chat. Stamped on the candidate
        # itself (the caller builds candidates fresh per leg, and the
        # identity contract — the returned target IS the candidate —
        # is pinned by the tests).
        target["chat"] = _chat
        target["chat_gain"] = round(_gain, 1)
        _emit_b3_shadow(b3_shadow_sink, b3_blocked, "SWAP", _gain,
                        winner=target, winner_chat=_chat)
        if under_original:
            return ("SWAP", target, trigger,
                    "S5: Under-direction selection (rule 17) pivoted "
                    "to %s %s @%s -- never-ship-Under is an integrity "
                    "rule kept under C-plus; the chat-gain bar does "
                    "not apply to a pivot%s"
                    % (target.get("market"), target.get("outcome"),
                       target.get("odds"),
                       _independence_suffix(independence)))
        return ("SWAP", target, trigger,
                "%s: swap to %s %s @%s (ĉ %.1f%% vs engine ĉ %.1f%%, "
                "gain %+.1f pts)%s%s"
                % (trigger, target.get("market"), target.get("outcome"),
                   target.get("odds"), _chat,
                   engine_chat if engine_chat is not None else 0.0, _gain,
                   ("; %s" % m1_detail) if m1_fired and m1_detail else "",
                   _independence_suffix(independence)))
    _emit_b3_shadow(b3_shadow_sink, b3_blocked, "KEEP_LABELLED", None)
    if under_original:
        return ("KEEP_LABELLED", None, trigger,
                "S5: Under-direction selection (rule 17) and no "
                "compliant swap target exists -- ships labelled "
                "VERIFIER_FLAG, never plain%s"
                % _independence_suffix(independence))
    return ("KEEP_LABELLED", None, trigger,
            "%s: strong disagreement but no swap target clears the "
            "deterministic checks and the ĉ-gain > 2 pts — "
            "ships labelled VERIFIER_FLAG%s%s"
            % (trigger,
               ("; %s" % m1_detail) if m1_fired and m1_detail else "",
               _independence_suffix(independence)))


def cap_unjudged_legs(results):
    """Legs the Goal Verifier could not judge at all: no re-derived
    probability AND the evidence audit UNVERIFIABLE. A leg the audit
    judges NOT_SUPPORTED (missing/empty source) IS judged — the cap is
    for verifier blindness, not board weakness (see the module
    docstring). No-bet legs are never counted (nothing to judge)."""
    out = []
    for r in results or []:
        if not isinstance(r, dict):
            continue
        block = r.get("goal_verifier") or {}
        audit = block.get("evidence_audit") or {}
        if r.get("rederived_prob") is None and audit.get("verdict") == "UNVERIFIABLE":
            out.append(r.get("eventId"))
    return out


# ---------------------------------------------------------------------------
# Difference-log records (swap / label) for Goal Verifier actions
# ---------------------------------------------------------------------------

def _goal_base(verdict, p2, date, run_id, seq, timestamp, params):
    """The §7.1 base record shared by swap and label records."""
    original = _original_block(verdict, {}, p2)
    evidence = {
        "p_mm_original": p2.get("p_mm"),
        "p_mm_swapped": None,
        "ev_mm_original": p2.get("ev_mm"),
        "ev_mm_swapped": None,
        "web_fact_confirmed": p2.get("web_fact_confirmed", False),
        "sources_checked": _num(verdict.get("sources_checked")) or 0,
    }
    return {
        "swap_id": "GV-%s-%03d" % (date.replace("-", ""), seq),
        "date": date, "run_id": run_id,
        "event_id": verdict.get("eventId"),
        "fixture": p2.get("fixture"),
        "league": verdict.get("league"),
        "slips_affected": [p2.get("slip")] if p2.get("slip") else [],
        "original": original,
        "evidence": evidence,
        "verifier_version": VERIFIER_VERSION,
        "params_version": (params or {}).get("version", "?"),
        "timestamp": timestamp,
    }


def _goal_evidence_extension(agreement, audit, independence=None):
    """The §7.1 evidence extension (NE5): the two-question evidence,
    stored verbatim on every Goal Verifier swap/label record so the
    difference log holds the reason a swap happened, not just its delta.
    Additive: the existing schema check ignores extra evidence keys.
    D3: the independence audit rides along when present (labels only).
    """
    out = {"agreement": agreement, "evidence_audit": audit}
    if independence is not None:
        out["independence"] = independence
    return out


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def parse_args(argv):
    args = {"stage": "p1p2", "blocking": False, "promote": False,
            "validator": os.path.join(HERE, "validate_board.py"),
            "football_data": None, "pool_weights": None,
            "booking": None, "codes": None, "verified_slips": None,
            "out_dir": None, "fixed_timestamp": None, "timeout": None,
            "verifier_params": os.path.join(HERE, "verifier_params.json"),
            "consensus": None, "story_verdicts": None,
            "date": None, "run_dir": None, "verdicts": None,
            "slips": None, "events": None, "enrichment": None,
            "early_booking_journal": None}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--blocking",):
            args["blocking"] = True
            i += 1
        elif arg in ("--promote",):
            args["promote"] = True
            i += 1
        elif arg in ("--report-only",):
            args["blocking"] = False
            i += 1
        elif arg.startswith("--") and i + 1 < len(argv):
            args[arg[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        elif arg.startswith("--"):
            print("goal_verifier: unknown option %s" % arg)
            return None
        else:
            print("goal_verifier: unexpected positional %s" % arg)
            return None
    if args["stage"] not in ("p1p2", "p3"):
        print("goal_verifier: --stage must be p1p2 or p3")
        return None
    return args


def _goal_withheld(args, params, date, run_id, codes, reason, timestamp,
                   extra=None):
    """A WITHHELD verdict dict in Goal Verifier branding (the merged
    verifier's _withheld_result, re-stamped: same shape, Goal Verifier
    name + version)."""
    result = _withheld_result(args, params, date, run_id, codes, reason,
                              timestamp, extra=extra)
    result["verifier_name"] = VERIFIER_NAME
    result["verifier_version"] = VERIFIER_VERSION
    return result


def _write_early_canonical(result, results, swap_records, phase5,
                           out_dir, date, result_prefix):
    """Attach the per-leg results + the engine self-check block to an
    early-WITHHELD result and write the canonical
    engine_selfcheck_result_<date>.json alongside verifier_result.

    Phase 5: the canonical result is written ALWAYS — the early
    withhold paths (cannot-derive cap, coverage, timeout, crash,
    no-removal, bad swap log) return before the main result dict is
    built, so without this the checklist, the regen driver and the
    crons would fail on a MISSING file instead of failing loudly on
    a WITHHELD verdict. Best-effort: a write failure is printed,
    never fatal — the withhold itself already stands. The C2 list
    here comes from the per-leg blocks (the post-repair sweep has
    not run yet on these paths); the main result path still uses
    the swept list.
    """
    result["legs"] = results
    if phase5:
        c2 = []
        for r in results:
            sc = r.get("engine_selfcheck") or {}
            d = sc.get("c2_disagreement")
            if d:
                c2.append(d)
        result["engine_selfcheck"] = {
            "phase5_foldin": True,
            "flag": "GOAT_PHASE5_VERIFIER_FOLDIN",
            "mismatch_bar_pts": MISMATCH_BAR_PTS,
            "hard_integrity_cap_share": HARD_INTEGRITY_CAP_SHARE,
            "blocking": ("hard-integrity only (D2/D3/D7/D8 systemic "
                         "or shipping unlabelled); model disagreement "
                         "labels, never withholds"),
            "honest_counts": honest_counts(results),
            "m1_swaps": sum(1 for r in swap_records
                            if r.get("trigger") == SWAP_TRIGGER_M1
                            and r.get("kind") == "swap"),
            "m1_labels": sum(1 for r in swap_records
                             if r.get("trigger") == SWAP_TRIGGER_M1
                             and r.get("kind") == "label"),
            "c2_disagreements": c2,
        }
    try:
        atomic_write_json(
            os.path.join(out_dir, "%sengine_selfcheck_result_%s.json"
                         % (result_prefix, date)), result)
    except Exception as exc:  # noqa: BLE001 — recorded, not fatal
        print("goal_verifier: early engine_selfcheck result unwritable "
              "(%s) — verifier_result stands" % exc)


def _story_pick_as_candidate(story_pick, event):
    """The story pick as a swap-target candidate, or None.

    The pick must bind to the live inventory (market_id) — an
    unbindable story pick cannot be booked, so it is not offered as a
    target. Its probability is the story engine's final_p."""
    if story_pick is None or event is None:
        return None
    from .goat_verifier_rederive import _bind_by_name
    family = infer_family(story_pick.get("market") or "",
                          story_pick.get("outcome") or "")
    bound = _bind_by_name(event, family, story_pick.get("market"),
                          story_pick.get("outcome"),
                          story_pick.get("specifier"))
    if bound is None:
        return None
    final_p = story_pick.get("final_p")
    if final_p is None:
        return None
    # NE32: stamp the margin-removed implied probability of the story
    # market (from the bound live entry) so the story candidate's ĉ
    # can be computed the same way as any target's ĉ. A story pick
    # that already carries implied_prob keeps it. When the implied
    # probability cannot be derived the key is left absent — the
    # candidate's ĉ is then unevaluable (fail closed).
    implied_pct = None
    supplied = _num(story_pick.get("implied_prob"))
    if supplied is not None:
        implied_pct = supplied
    else:
        frac = gs.margin_removed_implied_for_market(
            bound, story_pick.get("outcome"))
        if frac is not None:
            implied_pct = round(frac * 100.0, 1)
    cand = {
        "market": story_pick["market"],
        "market_id": str(bound.get("id")),
        "specifier": story_pick.get("specifier") or "",
        "outcome": story_pick["outcome"],
        "odds": story_pick["odds"],
        "probability": round(final_p, 4),
        "p_mm": None,
        "ev_mm": None,
        "edge": story_pick.get("edge_pts"),
        "confidence": round(final_p * 100, 1),
        "combined_score": story_pick.get("combined_score"),
        "family": family,
        "evidence_kind": "story",
        "score_gain": None,
        "pmm_gain_pp": None,
    }
    if implied_pct is not None:
        cand["implied_prob"] = implied_pct
    return cand


PASS_VERDICTS = ("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED")


def promote_swapped_board(run_dir, date, prefix=""):
    """Promote the swapped board into verdicts.json / slips.json (B1).

    The Goal Verifier's swapped board lives in side files
    (swapped_verdicts_<date>.json / swapped_slips_<date>.json) that no
    downstream consumer reads — the report and both bookers read
    verdicts.json / slips.json. Promotion is the explicit, fail-closed
    step that makes the verifier's swaps and goal_verifier blocks reach
    the delivered board: back up the current verdicts.json / slips.json,
    then write the swapped board into them — verdicts.json keeps its
    ENVELOPE shape (see the shape rule below), slips.json takes the
    swapped slips envelope.

    Fail-closed: the verifier result file (verifier_result_<date>.json)
    must exist and say a PASS-family verdict with exit_code 0 — a
    WITHHELD run never promotes — and both swapped files must exist.
    Any refusal raises RuntimeError and copies NOTHING (a half-promoted
    board — verdicts without slips or vice versa — is worse than none).
    Backups are verdicts.json.pre-verifier-<date>.bak /
    slips.json.pre-verifier-<date>.bak in the same directory; an
    existing backup is kept (it is the true pre-verifier original — a
    second promotion must not overwrite it with an already-promoted
    board). The promoted verdicts.json keeps the ENVELOPE shape the
    consumers expect: the old file's scalar meta keys are kept,
    "verdicts" is replaced by the swapped list, and the stale
    board-list keys are dropped (the swapped file is a bare list — a
    verbatim copy breaks write_pool_lists / build_report / the booker,
    which all read verdicts.json as an envelope). The promoted
    slips.json is the swapped slips envelope verbatim. Writes are
    atomic (both files staged first, then replaced). Returns
    {"verdicts": path, "slips": path, "backed_up": [names]}. The CLI
    exposes this as --promote (after a passing run only); the regen
    driver and the daily wiring call it the same way.
    """
    if prefix not in ("", "early_"):
        raise RuntimeError(
            "promotion refused: unknown board prefix %r" % (prefix,))
    # 23 Dec 2026 early pass: the early result is
    # early_verifier_result_<date>.json and its board is
    # early_verdicts.json / early_slips.json. Reading the unprefixed
    # main result here let a stale main WITHHELD refuse a clean early
    # PASS, so goal_verifier blocks never reached early_verdicts.json
    # and the slip rebuild reported every leg no_goal_verifier. The
    # prefix is the whole board identity: result, verdicts and slips
    # are never read across prefixes.
    result_path = os.path.join(
        run_dir, "%sverifier_result_%s.json" % (prefix, date))
    try:
        with open(result_path, encoding="utf-8") as fh:
            result = json.load(fh)
    except Exception as exc:
        raise RuntimeError(
            "promotion refused: verifier result %s unreadable (%s)"
            % (result_path, exc))
    if not isinstance(result, dict):
        raise RuntimeError(
            "promotion refused: verifier result %s is not an object"
            % result_path)
    verdict_word = result.get("verdict")
    exit_code = result.get("exit_code")
    if verdict_word not in PASS_VERDICTS or exit_code != 0:
        raise RuntimeError(
            "promotion refused: verifier result is %s (exit %s), not a "
            "PASS-family pass — WITHHELD boards never promote"
            % (verdict_word, exit_code))
    swapped_verdicts_path = os.path.join(
        run_dir, "swapped_verdicts_%s.json" % date)
    swapped_slips_path = os.path.join(
        run_dir, "swapped_slips_%s.json" % date)
    for path in (swapped_verdicts_path, swapped_slips_path):
        if not os.path.exists(path):
            raise RuntimeError(
                "promotion refused: swapped board file missing: %s" % path)

    # Shape rule (found by the NE15 end-to-end smoke test, 2 Dec 2026):
    # the swapped files do NOT have the shape of the files they replace.
    # swapped_verdicts_<date>.json is a BARE LIST of verdicts, while
    # verdicts.json is an envelope dict (meta keys + "verdicts" + the
    # merge's board-list keys) — a verbatim copy breaks every consumer
    # that reads verdicts.json as an envelope (write_pool_lists,
    # build_report, book_main_slips all index ["verdicts"]). So the
    # promoted verdicts.json keeps the envelope: the old file's scalar
    # meta keys (date / run / generated_at_utc) are kept, "verdicts" is
    # replaced by the swapped list, and the stale board-list keys are
    # DROPPED — they describe the pre-verifier board under retired
    # categories (value_acca_10, top_best_20, forty_best, ...), and
    # nothing in the new pipeline reads them except strongest_5 via the
    # dashboard key, which write_pool_lists rewrites afterwards.
    # swapped_slips_<date>.json IS an envelope dict already
    # ({date, generated_at, note, slips}), so it copies verbatim; a
    # bare-list swapped slips file is wrapped in the same envelope.
    with open(swapped_verdicts_path, encoding="utf-8") as fh:
        swapped_verdicts_doc = json.load(fh)
    swapped_verdicts = swapped_verdicts_doc
    if isinstance(swapped_verdicts, dict):
        swapped_verdicts = swapped_verdicts.get("verdicts")
    if not isinstance(swapped_verdicts, list):
        raise RuntimeError(
            "promotion refused: %s does not hold a verdicts list"
            % swapped_verdicts_path)
    # F-233: a verifier swap can reintroduce an empty pick specifier
    # (the swap record carries the target's specifier, which may be
    # ""). Re-capture from the pick's own family best_line before the
    # promoted board is written -- the same gated copy merge_main
    # applies, so a non-matching line is never stamped onto a pick.
    # Local import: goat_merge is stdlib-only, but the verifier's
    # module load must stay untouched by this promotion step.
    from goat_merge import capture_pick_specifier as _capture_spec
    for _v in swapped_verdicts:
        if isinstance(_v, dict):
            _capture_spec(_v)
    # The verifier blocks landed after the merge-time gate labelled
    # this board, so the swapped board can carry pre-verifier labels
    # that miss verifier_labelled, m1_hard_trigger and the bound
    # audit label. Promotion is the boundary where the canonical
    # selections change, so the missing labels are stamped here,
    # before anything is staged or copied. A board gate that cannot
    # load refuses promotion and copies nothing, because shipping
    # unlabelled verifier violations is the 24 Dec 2026 failure.
    # The stamp adds labels and ranking penalty only. It does not
    # change any pick, claim field or supported-only eligibility.
    try:
        import board_gate as _board_gate
        _board_gate.stamp_missing_gate_labels(swapped_verdicts)
    except Exception as exc:
        raise RuntimeError(
            "promotion refused: verifier label stamping failed "
            "(%s), so the promoted board would carry unlabelled "
            "violations" % exc)
    with open(swapped_slips_path, encoding="utf-8") as fh:
        swapped_slips = json.load(fh)
    if isinstance(swapped_slips, list):
        swapped_slips = {"date": date, "generated_at": date,
                         "note": "Leg lists for booking (promoted swapped "
                                 "board).",
                         "slips": swapped_slips}
    if not isinstance(swapped_slips, dict) \
            or not isinstance(swapped_slips.get("slips"), list):
        raise RuntimeError(
            "promotion refused: %s does not hold a slips envelope"
            % swapped_slips_path)

    verdicts_name = "%sverdicts.json" % prefix
    slips_name = "%sslips.json" % prefix
    try:
        generation_id = board_generation.resolve_generation(
            board_generation.load_json_doc(
                os.path.join(run_dir, verdicts_name)),
            board_generation.load_json_doc(
                os.path.join(run_dir, slips_name)),
            swapped_slips,
            swapped_verdicts_doc
            if isinstance(swapped_verdicts_doc, dict)
            else {"verdicts": swapped_verdicts},
            run_dir=run_dir, early=(prefix == "early_"))
    except board_generation.GenerationConflict as exc:
        raise RuntimeError(
            "promotion refused: generation identity conflict: %s"
            % exc)
    if generation_id:
        board_generation.strip_generation_keys(swapped_slips)
        swapped_slips["generation_id"] = generation_id

    def _promoted_verdicts_envelope():
        target = os.path.join(run_dir, verdicts_name)
        envelope = {"date": date, "verdicts": swapped_verdicts}
        if generation_id:
            envelope["generation_id"] = generation_id
        try:
            with open(target, encoding="utf-8") as fh:
                current = json.load(fh)
        except Exception:
            return envelope
        if isinstance(current, dict):
            for key, value in current.items():
                if key == "verdicts" or key in \
                        board_generation.GENERATION_KEYS:
                    continue
                if isinstance(value, (str, int, float, bool)) \
                        or value is None:
                    envelope[key] = value
            if generation_id:
                envelope["generation_id"] = generation_id
                # Any other (list/dict) top-level key is board data from
                # the pre-verifier merge — dropped, not carried forward.
        return envelope

    def _stage_json(obj):
        tmp = os.path.join(run_dir, ".promote-%s.tmp"
                           % os.urandom(4).hex())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2)
        return tmp

    # Stage BOTH promoted files first, then replace both: a failure
    # staging either file leaves verdicts.json / slips.json untouched
    # (a half-promoted board — verdicts without slips or vice versa —
    # is worse than none).
    staged = {}
    try:
        staged[verdicts_name] = _stage_json(_promoted_verdicts_envelope())
        staged[slips_name] = _stage_json(swapped_slips)
    except Exception as exc:
        for tmp in staged.values():
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise RuntimeError(
            "promotion refused: could not stage swapped board (%s)" % exc)
    backed_up = []
    for name in (verdicts_name, slips_name):
        target = os.path.join(run_dir, name)
        backup = os.path.join(
            run_dir, "%s.pre-verifier-%s.bak" % (name, date))
        if os.path.exists(target) and not os.path.exists(backup):
            with open(target, "rb") as fh_in, open(backup, "wb") as fh_out:
                while True:
                    chunk = fh_in.read(1024 * 1024)
                    if not chunk:
                        break
                    fh_out.write(chunk)
            backed_up.append(name)
    # Backups for both files are written before either replace, so a
    # failure can never leave one file promoted and the other not.
    promoted = {}
    for name in (verdicts_name, slips_name):
        target = os.path.join(run_dir, name)
        os.replace(staged[name], target)
        promoted[name] = target
    print("goal_verifier: promoted swapped board over %s / %s "
          "(backed up: %s)"
          % (verdicts_name, slips_name,
             ", ".join(backed_up) if backed_up else "none — no prior files"))
    return {"verdicts": promoted[verdicts_name],
            "slips": promoted[slips_name],
            "backed_up": backed_up}


def load_early_booked_legs(path):
    """(booked_event_ids, by_event) from an early-pass booking journal.

    The journal's shape varies by writer version: the 7 Dec writer
    stores the legs under "booked_legs" (a list of leg dicts), while
    the 2 Dec writer stores a COUNT under "booked_legs" (an int) and
    the legs under "legs". Both are accepted; an entry with neither a
    leg list is skipped.
    Fail-open: a missing, unreadable or wrong-shaped journal yields no
    skips, never a crash. by_event maps eventId -> (slip_name, code).
    """
    if not path or not os.path.exists(path):
        return set(), {}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        slips = doc.get("slips") if isinstance(doc, dict) else None
        if not isinstance(slips, dict):
            return set(), {}
        booked = set()
        by_event = {}
        for name, entry in slips.items():
            if not isinstance(entry, dict) or entry.get("status") != "booked":
                continue
            legs = entry.get("booked_legs")
            if not isinstance(legs, list):
                legs = entry.get("legs")
            if not isinstance(legs, list):
                continue
            for leg in legs:
                eid = leg.get("eventId") if isinstance(leg, dict) else None
                if eid:
                    booked.add(eid)
                    by_event[eid] = (name, entry.get("code"))
        return booked, by_event
    except (ValueError, OSError):
        return set(), {}


def run_goal_verifier(args, params, timestamp):
    """P1+P2 for the Goal Verifier: every verdict on the board."""
    date = args["date"] or _today_wat()
    run_id = "%sT%s" % (date, "04:15")
    out_dir = args["out_dir"] or args["run_dir"] or "."
    os.makedirs(out_dir, exist_ok=True)
    started = time.time()
    timeout = int(args["timeout"] or params.get("timeout_seconds") or 600)

    def timed_out():
        return (time.time() - started) > timeout

    # --- load inputs ---
    try:
        verdicts = verdict_list(load_json_strict(args["verdicts"], "verdicts"))
        slips_raw = load_json_strict(args["slips"], "slips")
        events = event_list(load_json_strict(args["events"], "events"))
        enrichment = load_json_strict(args["enrichment"], "enrichment")
    except Exception as exc:
        result = _goal_withheld(
            args, params, date, run_id, ["MISSING_INPUTS"],
            "inputs unreadable: %s: %s" % (type(exc).__name__, exc), timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — MISSING_INPUTS")
        return 2
    if not isinstance(enrichment, dict):
        result = _goal_withheld(
            args, params, date, run_id, ["MISSING_INPUTS"],
            "enrichment file is not an eventId-keyed object", timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — MISSING_INPUTS")
        return 2
    if not verdicts:
        result = _goal_withheld(
            args, params, date, run_id, ["EMPTY_BOARD"],
            "verdicts file contains zero verdicts — an empty board is not a pass",
            timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — EMPTY_BOARD")
        return 2
    story_doc = None
    if args.get("story_verdicts"):
        try:
            story_doc = load_json_strict(args["story_verdicts"], "story verdicts")
            print("goal_verifier: story verdicts loaded (%d fixtures)"
                  % len(story_doc.get("verdicts") or []))
        except Exception as exc:
            print("goal_verifier: story verdicts %s unreadable (%s) — "
                  "agreement half degrades to no-story-pick"
                  % (args["story_verdicts"], exc))
            story_doc = None
    else:
        print("goal_verifier: --story-verdicts not given — agreement half "
              "degrades to no-story-pick")

    slips_by_name = slip_legs_by_name(slips_raw)
    # F-225/F-230 follow-up: the early-pass booking journal names the
    # legs already booked overnight (same run dir by default; an
    # explicit --early-booking-journal overrides). Those legs skip the
    # main-run re-audit below. A missing journal means no skip
    # (fail-open, logged) — the early verifier runs before booking, so
    # no journal exists yet at that point, and the behaviour there is
    # unchanged.
    journal_path = args.get("early_booking_journal")
    if not journal_path and args.get("run_dir"):
        journal_path = os.path.join(args["run_dir"], "early_booking_journal.json")
    early_booked, early_booked_by = load_early_booked_legs(journal_path)
    print("goal_verifier: early booking journal %s — %d booked leg(s) will skip re-audit"
          % (journal_path or "(none)", len(early_booked)))
    verdicts_by_id = {}
    for item in verdicts:
        if isinstance(item, dict) and item.get("eventId"):
            verdicts_by_id[item["eventId"]] = item
    events_by_id = {e.get("eventId"): e for e in events
                    if isinstance(e, dict) and e.get("eventId")}
    digest = board_hash(verdicts, slips_raw)

    # --- hard-failure pre-checks (same as the merged verifier) ---
    srl = [x.get("eventId") for x in verdicts
           if isinstance(x, dict) and _merged.is_srl_verdict(x)]
    if srl:
        result = _goal_withheld(
            args, params, date, run_id, ["SRL_IN_UNIVERSE"],
            "SRL fixture(s) in the analysis universe: %s" % srl[:5], timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — SRL_IN_UNIVERSE")
        return 1
    seen_ids = set()
    dupes = set()
    for item in verdicts:
        if not isinstance(item, dict):
            continue
        eid = item.get("eventId")
        if not eid:
            result = _goal_withheld(
                args, params, date, run_id, ["IDENTITY_FAILURE"],
                "a verdict has no eventId", timestamp)
            _emit_withheld(args, result, out_dir, date, run_id, timestamp)
            print("RESULT: WITHHELD — IDENTITY_FAILURE")
            return 1
        if eid in seen_ids:
            dupes.add(eid)
        seen_ids.add(eid)
    if dupes:
        result = _goal_withheld(
            args, params, date, run_id, ["IDENTITY_FAILURE"],
            "duplicate eventId(s) in the verdicts: %s" % sorted(dupes)[:5], timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — IDENTITY_FAILURE")
        return 1
    # Duplicate scan within one slip (D9b — hard failure).
    for name, legs in slips_by_name.items():
        seen_in_slip = set()
        for leg in legs:
            eid = _merged.leg_event_id(leg)
            if eid in seen_in_slip:
                result = _goal_withheld(
                    args, params, date, run_id, ["IDENTITY_FAILURE"],
                    "duplicate eventId %s inside slip %r (one pick per fixture)"
                    % (eid, name), timestamp)
                _emit_withheld(args, result, out_dir, date, run_id, timestamp)
                print("RESULT: WITHHELD — IDENTITY_FAILURE")
                return 1
            seen_in_slip.add(eid)

    # --- P1: rule validation (validate_board.py, as a subprocess) ---
    p1_exit, p1_findings = run_p1(
        args["validator"], args["verdicts"], args["slips"], args["events"])
    print("goal_verifier: P1 (validate_board.py) exit %s, %d findings"
          % (p1_exit, len(p1_findings)))
    if timed_out():
        result = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_TIMEOUT"],
            "verifier exceeded its %ds budget before P2" % timeout, timestamp)
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_TIMEOUT")
        return 1

    # --- S6 (P8 Kaunitz): consensus input, optional by design ---
    pool_weights = load_pool_weights(args["pool_weights"]) if args.get("pool_weights") else None
    if args.get("pool_weights") and pool_weights is None:
        print("goal_verifier: pool_weights file %s absent/unreadable — "
              "pool-weight status will be unknown (P1)" % args["pool_weights"])
    fair_source = _merged.resolve_fair_price_source(params)
    consensus = None
    s6_status = "consensus_not_provided"
    if args.get("consensus"):
        from .goat_verifier_p8 import _s6_params, load_consensus
        consensus, s6_status = load_consensus(
            args["consensus"], expected_date=date,
            min_books_floor=_s6_params(params)["min_books"])
        if consensus is None:
            print("goal_verifier: consensus file %s unusable — S6 disabled (%s)"
                  % (args["consensus"], s6_status))
        else:
            print("goal_verifier: consensus loaded (%d fixtures, %d skipped) — S6 active"
                  % (len(consensus.get("fixtures") or {}),
                     len(consensus.get("skipped") or [])))
    ctx = {
        "league_means": league_half_means(enrichment),
        "corner_mean": league_corner_mean(enrichment),
        "events_by_id": events_by_id,
        "consensus": consensus,
    }
    # Slip membership for D10/D11 context (first slip containing the leg).
    slip_of = {}
    slip_rank_of = {}
    for name, legs in slips_by_name.items():
        for pos, leg in enumerate(legs):
            eid = _merged.leg_event_id(leg)
            if eid and eid not in slip_of:
                slip_of[eid] = name
                slip_rank_of[eid] = pos + 1
    # NE21: D7's clock is the frozen --fixed-timestamp when one was
    # passed explicitly, else the wall clock (unchanged).
    now_wat = _now_wat(args.get("fixed_timestamp"))
    results = []
    swap_records = []
    # B3 shadow (record-only): decide_goal_action appends blocked
    # would-be swaps here; flushed to a sidecar after the leg loop
    # (and on the crash path) — fail-open, never gates the board.
    b3_shadow_records = []
    b3_prefix = ("early_"
                 if os.path.basename(args["verdicts"] or "")
                 .startswith("early_") else "")
    seq = 0
    cannot_derive_probability = []
    top10_names = {"Top 10 singles", "top_10"}
    try:
        for verdict in verdicts:
            if not isinstance(verdict, dict):
                continue
            event_id = verdict.get("eventId")
            event = events_by_id.get(event_id)
            record = enrichment.get(event_id)
            slip_name = slip_of.get(event_id)
            slip_rank = slip_rank_of.get(event_id)
            leg = {}
            if slip_name:
                for cand_leg in slips_by_name[slip_name]:
                    if _merged.leg_event_id(cand_leg) == event_id:
                        leg = cand_leg if isinstance(cand_leg, dict) else {}
                        break
            if verdict.get("verdict") != "SELECTION":
                # No-bet: nothing to audit or agree on; the block records
                # that, and the leg is never removed.
                block = {"agreement": None, "evidence_audit": None,
                         "action": "KEEP", "swap": None,
                         "reason": "no selection (no-bet) — nothing to verify"}
                verdict["goal_verifier"] = block
                results.append({"eventId": event_id,
                                "fixture": "%s v %s" % (verdict.get("home"), verdict.get("away")),
                                "market": verdict.get("market"),
                                "outcome": verdict.get("outcome"),
                                "verdict": "NO_BET",
                                "reason": "no selection (no-bet)",
                                "slip": slip_name,
                                "goal_verifier": block})
                continue
            # F-225/F-230 follow-up: legs already booked in the early
            # pass are NOT re-audited by the main run — they sit on a
            # journaled slip (code minted overnight) and most have
            # kicked off by 04:15, so a re-derivation can only flag or
            # swap a leg that can no longer change (7 Dec: all 11 early
            # legs were re-audited, all MISMATCH, 10 KEEP_LABELLED —
            # the two booked legs that drew a label were already
            # playing). The skip basis is the early booking JOURNAL,
            # not the early_pass_done flag and not the slip name: only
            # journaled BOOKED legs skip. Early verdicts that were
            # analysed but never booked are still audited below, and a
            # kicked-off-but-unbooked leg is still audited (D7 marks
            # it unbookable; it was never booked, so the audit is not
            # moot). The record mirrors the no-bet branch shape so the
            # coverage and cannot-derive caps count it as reviewed,
            # never as unjudged.
            if event_id in early_booked:
                slip_j, code_j = early_booked_by.get(event_id, (None, None))
                reason = ("already booked in the early pass (journal: slip %s, code %s) — "
                          "not re-audited; a swap or label here could only touch a leg "
                          "that can no longer change" % (slip_j, code_j))
                block = {"agreement": None, "evidence_audit": None,
                         "action": "KEEP", "swap": None, "reason": reason,
                         "skipped": True, "skip_basis": "early_booking_journal"}
                verdict["goal_verifier"] = block
                results.append({"eventId": event_id,
                                "fixture": "%s v %s" % (verdict.get("home"), verdict.get("away")),
                                "market": verdict.get("market"),
                                "outcome": verdict.get("outcome"),
                                "verdict": "SKIPPED",
                                "reason": reason,
                                "slip": slip_name,
                                "goal_verifier": block})
                continue
            # P2 re-derivation (second-engine re-derivation; the legs
            # list carries its verdict verbatim for checklist parity).
            # Phase 5: the folded-in engine re-derives from RAW inputs
            # only — the verdict is stripped of the engine's own claim
            # fields first (Fix 1), and D10 is the rebuilt raw-trail
            # check (Fix 4), never the verdict's previews_found. The
            # flag-OFF path passes the verdict straight through, as
            # before, so it is byte-identical.
            phase5 = bool(args.get("phase5"))
            audit_verdict = verdict
            d10_override = None
            if phase5:
                audit_verdict = raw_only_verdict(verdict, record)
                _rec_edge = None
                try:
                    from .goat_verifier_rederive import recorded_edge as _rec_edge_fn
                    _rec_edge = _rec_edge_fn(verdict)
                except Exception:
                    _rec_edge = None
                d10_override = d10_evidence_trail(
                    record,
                    thin=bool(verdict.get("thin_data")),
                    near_gate=(_rec_edge is not None
                               and abs(_rec_edge) <= 3),
                    top=(slip_rank is not None and slip_rank <= 20))
            try:
                p2 = rederive_leg(
                    audit_verdict, leg, event, record, ctx, params,
                    now_wat=now_wat, slip_name=slip_name,
                    slip_rank=slip_rank, d10_override=d10_override)
            except Exception as exc:
                p2 = {"eventId": event_id, "slip": slip_name,
                      "fixture": "%s v %s" % (verdict.get("home"), verdict.get("away")),
                      "market": verdict.get("market"),
                      "outcome": verdict.get("outcome"),
                      "verdict": "UNVERIFIABLE",
                      "reason": "re-derivation error: %s: %s — flagged, not crashed"
                                % (type(exc).__name__, exc),
                      "checks": {}}
            p2["slip"] = slip_name
            # Phase 5 (Fix 2): every leg records which raw inputs its
            # checks used and which were missing, and its tri-state
            # outcome — a check with a missing input says so on the
            # board. UNVERIFIED is never SUPPORTED.
            if phase5:
                _story_pick_for_inputs = get_story_pick(
                    event_id, {"story_verdicts": story_doc}
                    if story_doc is not None else {})
                _used, _missing = leg_inputs(
                    verdict, event, record, consensus,
                    _story_pick_for_inputs)
                _outcome = leg_outcome(p2)
                p2["selfcheck_outcome"] = _outcome["integrity"]
                p2["selfcheck_model_codes"] = _outcome["model_codes"]
                p2["selfcheck_model_outcome"] = _outcome["model_outcome"]
                p2["inputs_used"] = _used
                p2["missing_inputs"] = _missing
            # Job 2: evidence audit.
            # INTEGRATION: NE4's real audit_pick(verdict, enrichment) —
            # the NE5 stub accepted event/ctx/params kwargs; the real
            # module does not. The enrichment record is the audit's
            # only input besides the verdict.
            # Phase 5 (Fix 1): the folded-in audit does not trust the
            # rationale's cited lambda pair — a failed Skellam
            # inversion is UNVERIFIABLE, not SUPPORTED on the
            # engine's own numbers. Flag OFF keeps the old call.
            # Phase 8: thread the live event packet through as well.
            audit = stamp_evidence_audit(
                audit_pick(verdict, record, event=event,
                           trust_cited_pair=not phase5), verdict)
            # Job 1: second-engine agreement.
            fixture_data = ({"story_verdicts": story_doc}
                            if story_doc is not None else {})
            story_pick = get_story_pick(event_id, fixture_data)
            agreement = build_agreement(verdict, story_pick)
            # Phase 5 (step 10, D-61 C2 gap): the C2 comparison runs
            # on EVERY fixture where both views exist and are
            # mappable, whether or not the story was applied — the
            # old merge check only ran it when a swap was on the
            # table, so disjoint board/story views on unapplied
            # stories never surfaced. The disagreement is recorded
            # on the board instead of silently keeping the engine
            # pick. (The C1 rule revision is already landed; this
            # step does not re-litigate it.)
            c2_disagreement = False
            if phase5:
                c2_disagreement = c2_for_pair(verdict, story_pick)
            # Swap targets: the merged verifier's eligibility enumerator
            # WITHOUT its old improvement filter (the Goal Verifier's
            # clause (C) is the improvement bar now — NE32: a ĉ
            # comparison, not an edge gain), plus the story
            # pick itself as a candidate when it binds.
            try:
                candidates = evaluate_candidates(
                    verdict, leg, event, record, ctx, params, p2,
                    require_improvement=False)
            except Exception as exc:
                print("goal_verifier: candidate enumeration error on %s "
                      "(%s: %s) — no swap targets for this leg"
                      % (event_id, type(exc).__name__, exc))
                candidates = []
            story_cand = _story_pick_as_candidate(story_pick, event)
            if story_cand is not None and not picks_agree(verdict, story_pick):
                if not any(c.get("market_id") == story_cand["market_id"]
                           and str(c.get("specifier") or "") == str(story_cand["specifier"] or "")
                           and str(c.get("outcome") or "") == str(story_cand["outcome"] or "")
                           for c in candidates):
                    candidates.append(story_cand)
            # --- S6 (P8 Kaunitz) as an (A)-trigger input (INTEGRATION).
            # Wiring choice: direct evaluate_s6 calls in this driver
            # (not via verify_board.py — the Goal Verifier does not run
            # the merged verifier's decide_swap path at all). Gated
            # exactly as the merged verifier gates it: only MISMATCH
            # legs are evaluated (S1–S5 leave AGREE legs alone), and
            # only when a consensus file loaded — no consensus means
            # S6 stays disabled-safe and the fact is logged at load
            # time above. The evaluation is attached to the leg as
            # s6_evaluation, the same key the merged verifier uses, so
            # the verdict file's s6 block counts it. A "found"
            # evaluation contributes its target to the candidate pool;
            # decide_goal_action fires clause (A) on it in live mode
            # only (shadow mode: recorded, never a trigger).
            s6_evaluation = None
            if consensus is not None and p2.get("verdict") == "MISMATCH":
                try:
                    from .goat_verifier_p8 import evaluate_s6 as _evaluate_s6
                    s6_evaluation = _evaluate_s6(
                        verdict, leg, event, record, ctx, params, p2)
                    p2["s6_evaluation"] = s6_evaluation
                except Exception as exc:
                    p2["s6_error"] = "%s: %s" % (type(exc).__name__, exc)
            if (isinstance(s6_evaluation, dict)
                    and s6_evaluation.get("status") == "found"):
                s6_target = s6_evaluation.get("target")
                if (s6_target is not None
                        and not picks_agree(verdict, s6_target)
                        and not any(_same_target(c, s6_target)
                                    for c in candidates)):
                    candidates.append(s6_target)
            # D3: independence audit (labels only) from the verdict's
            # verifier_independence payload, when supplied upstream.
            # Absent payload -> "not_available", never a crash, never
            # a swap trigger (see decide_goal_action).
            independence = build_independence_audit(verdict)
            # Phase 5 (Fix 3): the new M1 swap trigger — the corrected
            # re-derivation disagreeing with the recorded numbers by
            # more than MISMATCH_BAR_PTS fires clause (A) exactly
            # like the audit/story/S6 triggers. The old trigger
            # (story chance beats engine chance) cannot fire under
            # story-first, where the engine's pick IS the story's
            # pick; M1 replaces it.
            m1_fired = False
            m1_detail = ""
            if phase5:
                m1_fired, m1_detail, _pg, _eg, _hard = m1_gap(
                    verdict, p2)
            # B3 shadow: per-leg sink, finalized below once the
            # target-audit / pool gates settle what actually ships
            # (a reverted SWAP ships the original, not the winner).
            b3_leg_records = []
            action, target, trigger, reason = decide_goal_action(
                verdict, audit, story_pick, candidates, event=event, ctx=ctx,
                s6_evaluation=s6_evaluation, independence=independence,
                m1_fired=m1_fired, m1_detail=m1_detail,
                b3_shadow_sink=b3_leg_records)
            # Arbiter final lock: label and propose, never swap.
            # This runs before target audit, pool gate and repair
            # building, so no downstream verifier path can apply
            # the proposed replacement to a signed final.
            (action, target, trigger, reason,
             arbiter_swap_proposal) = apply_arbiter_final_lock(
                 action, target, trigger, reason, verdict)
            if arbiter_swap_proposal is not None:
                p2["arbiter_swap_proposal"] = arbiter_swap_proposal
            # Join the run list now (same dicts): finalize below
            # mutates them in place, and a crash before finalize
            # still leaves the rows, provisionally stamped.
            b3_shadow_records.extend(b3_leg_records)
            if phase5 and action == "KEEP":
                # Hard-integrity contract (11 Dec 2026 redesign): a
                # leg failing D2/D3/D7/D8 never ships plain. If no
                # swap repaired it, it is labelled VERIFIER_FLAG,
                # which slip eligibility excludes from every slip.
                _hard_codes = sorted(
                    code for code in HARD_INTEGRITY_CODES
                    if ((p2.get("checks") or {}).get(code) or {}
                        ).get("status") == "DISAGREE")
                if _hard_codes:
                    action = "KEEP_LABELLED"
                    trigger = SWAP_TRIGGER_M1
                    reason = ("hard-integrity failure on %s — leg "
                              "labelled VERIFIER_FLAG and excluded "
                              "from slips, board ships"
                              % ", ".join(_hard_codes))
            if phase5 and m1_fired:
                p2["m1_trigger"] = {"fired": True, "detail": m1_detail,
                                    "bar_pts": MISMATCH_BAR_PTS}
            swap_block = None
            swap_target_audit = None
            if action == "SWAP":
                # The edge written to the board: for DNB/DC targets the
                # rule-25 EV edge (P1's R25 convention), not the
                # candidate's calibrated-points edge — see
                # _swap_write_edge. The decision (clause C) already used
                # ĉ; only the written edge changes.
                target = dict(target)
                write_edge = _swap_write_edge(target, event)
                if write_edge is not None:
                    target["edge"] = write_edge
                # INTEGRATION (coordinator follow-up 2 Dec 2026): the
                # swapped leg's FINAL pick gets its own evidence audit
                # — slip eligibility is judged on the final pick.
                swap_target_audit = audit_swap_target(
                    verdict, target, record, event=event)
                # M1 (review, 2 Dec 2026; NE28/F1 extends it): the
                # target audit GATES the swap — it does not merely
                # record it. A target that audits anything other than
                # SUPPORTED never ships as a SELECTION: NOT_SUPPORTED
                # is positive evidence against the target, and
                # UNVERIFIABLE (no basis) is absence of evidence —
                # shipping it would replace the engine pick with a
                # market whose probability was never verified (the
                # 2 Dec GG/NG 2+ swaps: claimed 94.8% vs true ~19%).
                # Revert to KEEP_LABELLED on the same label path as a
                # failed clause (B)/(C) — the leg keeps its original
                # pick, flagged; the original pick's own audit decides
                # whether it can reach a slip (KEEP_LABELLED never
                # can). The revert reason keeps the original trigger
                # so the label still names what proposed the swap.
                if trigger != "S5" and _swap_target_gate_blocks(
                        swap_target_audit):
                    # F-351: an S5 Under pivot is exempt -- reverting
                    # it would re-ship the Under leg. The target
                    # audit stands recorded as a label instead.
                    action = "KEEP_LABELLED"
                    reason = (
                        "GOAL_TARGET_AUDIT: swap target %s %s @%s audited "
                        "%s (%s) — swap reverted, leg kept with flag"
                        % (target.get("market"), target.get("outcome"),
                           target.get("odds"),
                           (swap_target_audit or {}).get("verdict"),
                           ", ".join(str(f) for f in
                                    (swap_target_audit.get("flags") or [])) or "no flags"))
                    swap_block = None
                else:
                    seq += 1
                    base = _goal_base(verdict, p2, date, run_id, seq, timestamp, params)
                    _act, record_out = make_swap_record(
                        base, target, trigger, reason, base["evidence"], verdict)
                    # Phase 5 (step 5): an M1 swap passes the pool
                    # gate too — the same screen the merged verifier
                    # applies to its swaps (S1/S2). A blocked swap is
                    # downgraded to a label: the original ships,
                    # flagged, and the gate's reason is carried into
                    # the label below. The P1 re-run over the swapped
                    # board and the P3 de-vigging (inside the
                    # re-derivation) already run for every swap.
                    if phase5 and trigger == SWAP_TRIGGER_M1:
                        _act, record_out = _apply_pool_gate(
                            _act, record_out, "M1", target,
                            pool_weights, params, base)
                    if _act == "label":
                        action = "KEEP_LABELLED"
                        reason = ("%s; pool-weight gate (P1): %s"
                                  % (reason,
                                     record_out.get("reason", "")))
                        swap_block = None
                    else:
                        record_out["evidence"]["goal_verifier"] = _goal_evidence_extension(
                            agreement, audit, independence)
                        swap_records.append(record_out)
                        p2["swap_action"] = "swap"
                        p2["swap_id"] = record_out.get("swap_id")
                        # NE10 convention: the verdict's own fields carry the
                        # FINAL post-swap selection (rewritten by _apply_repairs
                        # when it builds the swapped board), and the
                        # goal_verifier "swap" block holds the ORIGINAL pick
                        # plus the reason — so the swap is reversible from the
                        # board alone. The verdict still holds the original
                        # pick at this point (_apply_repairs deep-copies first).
                        swap_block = {"market": verdict.get("market"),
                                      "outcome": verdict.get("outcome"),
                                      "odds": verdict.get("odds"),
                                      "specifier": verdict.get("specifier"),
                                      "reason": reason}
            if action == "KEEP_LABELLED":
                seq += 1
                base = _goal_base(verdict, p2, date, run_id, seq, timestamp, params)
                label_rec = dict(base, kind="label", trigger=trigger,
                                 reason=reason, label=LABEL_VERIFIER_FLAG)
                label_rec["evidence"]["goal_verifier"] = _goal_evidence_extension(
                    agreement, audit, independence)
                swap_records.append(label_rec)
                p2["swap_action"] = "label"
                p2["swap_id"] = label_rec.get("swap_id")
                p2["verifier_label"] = LABEL_VERIFIER_FLAG
                verdict["verifier_label"] = LABEL_VERIFIER_FLAG
                # F-329 label split: VERIFIER_FLAG alone diluted to
                # the majority state (58/127 slip legs, 11 Dec).
                # Scope says whether the flag is hard integrity
                # (excluded from slips) or model disagreement
                # (labelled, eligible). The label string is kept
                # for existing readers; scope is the discriminator.
                _hard = leg_outcome(p2)["hard_codes"] if phase5 else []
                _scope = ("hard_integrity"
                          if (_hard or trigger == SWAP_TRIGGER_M1)
                          else "model_disagreement")
                # Scope lives on the result leg and the self-check
                # block only: verdicts and swap records are frozen
                # golden-master outputs and must not gain fields.
                p2["verifier_label_scope"] = _scope
                verdict["verifier_swap_id"] = label_rec.get("swap_id")
            # B3 shadow finalize: action is final here (both revert
            # gates are above). Fail-open, in place on the dicts
            # already in the run list.
            try:
                _finalize_b3_shadow(
                    b3_leg_records, action,
                    target if action == "SWAP" else None)
            except Exception:  # noqa: BLE001 — record-only
                pass
            block = {"agreement": agreement, "evidence_audit": audit,
                     "action": action, "swap": swap_block,
                     "arbiter_swap_proposal": arbiter_swap_proposal,
                     "swap_target_audit": swap_target_audit,
                     "reason": reason, "independence": independence,
                     # m7 (review, 2 Dec 2026): the trigger is stored
                     # explicitly — downstream readers (slip_builder)
                     # must not have to re-parse it out of the reason
                     # text. It is the trigger decide_goal_action
                     # returned (GOAL_AUDIT / GOAL_STORY / GOAL_BOTH /
                     # GOAL_S6 / "NONE" / "M1"); on an M1 revert it still names
                     # what proposed the swap.
                     "trigger": trigger}
            verdict["goal_verifier"] = block
            p2["goal_verifier"] = block
            # Phase 5: the engine self-check's own block on the
            # verdict — the tri-state outcome, the inputs the checks
            # used and missed, the M1 trigger state, and the C2
            # disagreement. This is what the board renders as
            # evidence (build_report reads it via
            # engine_selfcheck.verdict_check_block).
            if phase5:
                _sc_block = {
                    "outcome": p2.get("selfcheck_outcome"),
                    "model_codes": p2.get("selfcheck_model_codes", []),
                    "label_scope": p2.get("verifier_label_scope"),
                    "model_outcome": p2.get("selfcheck_model_outcome"),
                    "inputs_used": p2.get("inputs_used", []),
                    "missing_inputs": p2.get("missing_inputs", []),
                    "m1_trigger": p2.get("m1_trigger"),
                    "c2_disagreement": c2_disagreement,
                }
                verdict["engine_selfcheck"] = _sc_block
                p2["engine_selfcheck"] = _sc_block
            results.append(p2)
            if p2.get("rederived_prob") is None:
                cannot_derive_probability.append(event_id)
        # B3 shadow sidecar: written even if a later gate withholds
        # the board (the blocked set still settles). Fail-open.
        _b3_path = write_b3_shadow_log(
            b3_shadow_records, out_dir, date, prefix=b3_prefix,
            timestamp=timestamp)
        if _b3_path:
            print("goal_verifier: b3_shadow %d blocked would-be "
                  "swap(s) -> %s" % (len(b3_shadow_records), _b3_path))
    except Exception as exc:
        write_b3_shadow_log(b3_shadow_records, out_dir, date,
                            prefix=b3_prefix, timestamp=timestamp)
        result = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_CRASH"],
            "verifier crashed outside the per-leg guards: %s: %s"
            % (type(exc).__name__, exc), timestamp,
            extra={"board_hash": digest, "scope": "all"})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        _write_early_canonical(result, results, swap_records, phase5,
                                     out_dir, date, result_prefix)
        print("RESULT: WITHHELD — VERIFIER_CRASH")
        return 1

    # D12 slip arithmetic (slip-level, report-only here as in the merge).
    d12_findings = []
    for name in sorted(slips_by_name):
        d12_findings.extend(_merged.check_slip_arithmetic(
            name, slips_by_name[name], verdicts_by_id))

    # Phase 5: the early pass runs in the same dated folder as the
    # main run, so its result files carry the early_ prefix (the
    # 9 Dec folder already holds early_verifier_result_<date>.json
    # on this convention) — otherwise the 01:00 main run would
    # overwrite the early result, and the early checklist would
    # later read the main run's file. Detected from the verdicts
    # filename (early_verdicts.json), the same signal the early
    # pass already uses for its other files.
    result_prefix = ("early_"
                     if os.path.basename(args["verdicts"] or "")
                     .startswith("early_") else "")
    phase5 = bool(args.get("phase5"))
    # --- coverage + cannot-derive cap (probability-based; see module docstring) ---
    legs_reviewed = len(results)
    legs_total = len(verdicts)
    unreviewed = [x.get("eventId") for x in verdicts
                  if isinstance(x, dict) and x.get("eventId") not in
                  {r.get("eventId") for r in results}]
    agree = [r for r in results if r["verdict"] == "AGREE"]
    mismatch = [r for r in results if r["verdict"] == "MISMATCH"]
    unverifiable = [r for r in results if r["verdict"] == "UNVERIFIABLE"]
    skipped = [r for r in results if r["verdict"] == "SKIPPED"]
    disagree_share = (len(mismatch) / legs_total) if legs_total else None
    # Cap basis (NE5 decision): only legs the Goal Verifier could not
    # judge at all (no re-derived probability AND audit UNVERIFIABLE)
    # count toward the withhold cap. Legs the audit judges
    # NOT_SUPPORTED are judged — they are labelled, not withheld.
    unjudged = cap_unjudged_legs(results)
    # F-348: labelled board-only legs (gate_labels +
    # slip_eligible=False, not in a slip) are scored separately;
    # verifier blindness on them does not withhold the shipping
    # board. Denominator is shipping legs, matching the numerator.
    _labelled_cap_ids = {v.get("eventId") for v in verdicts
                         if isinstance(v, dict)
                         and v.get("verdict") == "SELECTION"
                         and v.get("slip_eligible") is False
                         and isinstance(v.get("gate_labels"), list)
                         and v.get("gate_labels")
                         and v.get("eventId") not in slip_of}
    _shipping_total = legs_total - len(_labelled_cap_ids)
    _unjudged_shipping = [eid for eid in unjudged
                          if eid not in _labelled_cap_ids]
    cannot_share = (len(_unjudged_shipping) / _shipping_total
                    if _shipping_total else 0.0)
    top10_cannot = [eid for eid in _unjudged_shipping
                    if slip_of.get(eid) in top10_names]

    hard = []
    if unreviewed or legs_reviewed != legs_total:
        hard.append("VERIFIER_COVERAGE")
    # 11 Dec 2026 redesign: under the fold-in the cannot-derive cap
    # is a label, not a withhold — verifier blindness on some legs
    # must not block a board whose judged legs are sound (it
    # withheld the recorded 8 Dec board at 23 unjudged legs). The
    # counts still ship in the result summary. Flag OFF keeps the
    # historical cap exactly.
    if not phase5 and (cannot_share > params["cannot_derive_cap_share"]
                       or top10_cannot):
        hard.append("CANNOT_DERIVE_CAP")
    if timed_out():
        hard.append("VERIFIER_TIMEOUT")
    if hard:
        reason = ("coverage %d/%d reviewed; %d leg(s) the verifier could "
                  "not judge at all (%.1f%%, cap %.0f%%), Top-10 unjudged: %s; "
                  "%d leg(s) lack a re-derived probability but were judged "
                  "by the evidence audit"
                  % (legs_reviewed, legs_total, len(unjudged), cannot_share * 100,
                     params["cannot_derive_cap_share"] * 100, top10_cannot[:5],
                     len(cannot_derive_probability)))
        result = _goal_withheld(
            args, params, date, run_id, hard, reason, timestamp,
            extra={"board_hash": digest, "scope": "all",
                   "coverage": {"legs_total": legs_total,
                                "legs_reviewed": legs_reviewed,
                                "unreviewed": unreviewed},
                   "cannot_derive_legs": cannot_derive_probability,
                   "unjudged_legs": unjudged,
                   "p1_findings": p1_findings})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        _write_early_canonical(result, results, swap_records, phase5,
                                     out_dir, date, result_prefix)
        print("RESULT: WITHHELD — %s" % ", ".join(hard))
        return 1

    # --- build the swapped board (in memory) and re-run P1 (bounded) ---
    swapped_verdicts, swapped_slips = _apply_repairs(
        verdicts, slips_raw, results, swap_records)
    swapped_verdicts_path = os.path.join(out_dir, "swapped_verdicts_%s.json" % date)
    swapped_slips_path = os.path.join(out_dir, "swapped_slips_%s.json" % date)
    atomic_write_json(swapped_verdicts_path, swapped_verdicts)
    atomic_write_json(swapped_slips_path, swapped_slips)
    p1b_exit, p1b_findings = run_p1(
        args["validator"], swapped_verdicts_path, swapped_slips_path, args["events"])
    print("goal_verifier: P1 re-run over the swapped board: exit %s, %d findings"
          % (p1b_exit, len(p1b_findings)))
    reverted = []
    if p1b_exit != 0:
        swapped_ids = {r.get("event_id") for r in swap_records if r.get("kind") == "swap"}
        # F-339: only bindability/coherence findings on the swapped
        # target revert a swap. R29 story findings mention every
        # leg on a story-less board and reverting re-shipped the
        # original Under leg (M1). Story gate handles R29 downstream.
        # F-351 C-plus: only FAIL findings revert a swap. WARN
        # findings are labelled penalty-ranked legs (R27/R29);
        # reverting on them re-shipped the original Under leg.
        failing_text = " ".join(
            f.get("text", "") for f in p1b_findings
            if f.get("severity") == "FAIL"
            and f.get("rule") in ("R17", "R24", "R26", "R27"))
        bad_swapped = [eid for eid in swapped_ids if eid in failing_text]
        if bad_swapped:
            swapped_verdicts, swapped_slips = _revert_swaps(
                verdicts, slips_raw, swapped_verdicts, swapped_slips,
                swap_records, bad_swapped)
            reverted = bad_swapped
            atomic_write_json(swapped_verdicts_path, swapped_verdicts)
            atomic_write_json(swapped_slips_path, swapped_slips)
            p1c_exit, p1c_findings = run_p1(
                args["validator"], swapped_verdicts_path, swapped_slips_path,
                args["events"])
            unbindable = _unbindable_legs(bad_swapped, p1c_findings)
            if unbindable and p1c_exit != 0:
                result = _goal_withheld(
                    args, params, date, run_id, ["SWAP_LOOP_NONTERMINATION"],
                    "bounded loop ended with P1 still failing swapped leg(s) %s "
                    "whose revert-to-original also fails P1 on bindability rules"
                    % unbindable[:5], timestamp,
                    extra={"board_hash": digest, "scope": "all"})
                _emit_withheld(args, result, out_dir, date, run_id, timestamp)
                _write_early_canonical(result, results, swap_records, phase5,
                                             out_dir, date, result_prefix)
                print("RESULT: WITHHELD — SWAP_LOOP_NONTERMINATION")
                return 1
            p1b_exit, p1b_findings = p1c_exit, p1c_findings

    # --- no-removal invariant (asserted before anything ships) ---
    out_ids = {x.get("eventId") for x in swapped_verdicts
               if isinstance(x, dict) and x.get("eventId")}
    in_ids = {x.get("eventId") for x in verdicts
              if isinstance(x, dict) and x.get("eventId")}
    if len(swapped_verdicts) != len(verdicts) or out_ids != in_ids:
        result = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_CRASH"],
            "no-removal invariant violated: input %d verdicts / %d eventIds, "
            "output %d verdicts / %d eventIds"
            % (len(verdicts), len(in_ids), len(swapped_verdicts), len(out_ids)),
            timestamp, extra={"board_hash": digest, "scope": "all"})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        _write_early_canonical(result, results, swap_records, phase5,
                                     out_dir, date, result_prefix)
        print("RESULT: WITHHELD — VERIFIER_CRASH (no-removal invariant)")
        return 1

    # --- difference log (an unlogged swap blocks the run) ---
    swaps_path = os.path.join(out_dir, "verifier_swaps_%s.json" % date)
    try:
        write_swap_log_atomic(swaps_path, swap_records)
    except Exception as exc:
        result = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_LOG_INVALID"],
            "swap log unwritable or schema-invalid: %s" % exc, timestamp,
            extra={"board_hash": digest, "scope": "all"})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        _write_early_canonical(result, results, swap_records, phase5,
                                     out_dir, date, result_prefix)
        print("RESULT: WITHHELD — VERIFIER_LOG_INVALID")
        return 1
    log_problems = validate_log(swap_records)
    if log_problems:
        result = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_LOG_INVALID"],
            "swap log fails its own schema check: %s" % "; ".join(log_problems[:5]),
            timestamp, extra={"board_hash": digest, "scope": "all"})
        _emit_withheld(args, result, out_dir, date, run_id, timestamp)
        _write_early_canonical(result, results, swap_records, phase5,
                                     out_dir, date, result_prefix)
        print("RESULT: WITHHELD — VERIFIER_LOG_INVALID")
        return 1

    # --- verdict ---
    n_swaps = sum(1 for r in swap_records if r.get("kind") == "swap")
    n_corrections = sum(1 for r in swap_records if r.get("kind") == "correction")
    n_labels = sum(1 for r in swap_records if r.get("kind") == "label")
    n_keep = sum(1 for r in results
                 if isinstance(r.get("goal_verifier"), dict)
                 and r["goal_verifier"].get("action") == "KEEP")
    # 11 Dec 2026 redesign: disagreement is REPORTING only under
    # the fold-in. engine_mismatch keeps its legacy meaning for the
    # flag-OFF path (params disagreement_share, --blocking opt-in);
    # under Phase 5 the label threshold is the fitted reporting
    # share on the selections denominator, and it never withholds.
    # The only Phase 5 board block is systemic / shipping
    # hard-integrity failure (D2/D3/D7/D8) — see phase5_checks.
    phase5 = bool(args.get("phase5"))
    selection_ids = [v.get("eventId") for v in verdicts
                     if isinstance(v, dict)
                     and v.get("verdict") == "SELECTION"]
    # F-348 consolidation (12 Dec 2026): labelled board-only
    # selections (gate_labels + slip_eligible=False, not in a slip)
    # are scored separately — their disagreement/hard codes are
    # reported under labelled_* and never withhold or block the
    # shipping board. In-slip ineligible legs are NOT labelled here:
    # that inconsistency stays in the shipping accounting.
    labelled_ids = [v.get("eventId") for v in verdicts
                    if isinstance(v, dict)
                    and v.get("verdict") == "SELECTION"
                    and v.get("slip_eligible") is False
                    and isinstance(v.get("gate_labels"), list)
                    and v.get("gate_labels")
                    and v.get("eventId") not in slip_of]
    integrity = board_integrity_summary(results, selection_ids,
                                        labelled_ids=labelled_ids)
    reporting_share = params.get("disagreement_reporting_share",
                                 DISAGREEMENT_REPORTING_SHARE)
    hard_cap = params.get("hard_integrity_cap_share",
                          HARD_INTEGRITY_CAP_SHARE)
    hard_withhold, hard_reason = hard_block_decision(integrity, hard_cap)
    if phase5:
        engine_mismatch = bool(
            integrity["disagreement_share_selections"] > reporting_share)
    elif labelled_ids:
        # F-348: legacy blocking share over shipping selections
        # only; the all-legs disagree_share stays in the summary
        # for reporting. Labelled disagreement is separate scoring.
        engine_mismatch = bool(
            integrity["disagreement_share_selections"]
            > params["disagreement_share"])
    else:
        engine_mismatch = bool(disagree_share is not None
                               and disagree_share
                               > params["disagreement_share"])
    # Proposed is not shipped: swaps reverted by the P1 re-run
    # never reached the board. 18 Dec 2026 proposed 11, reverted
    # 11, shipped 0, and still read PASS_WITH_SWAPS.
    n_swaps_reverted = len(reverted)
    n_swaps_shipped = max(0, n_swaps - n_swaps_reverted)
    verifier_counts = {"swaps_proposed": n_swaps,
                       "swaps_shipped": n_swaps_shipped,
                       "swaps_reverted": n_swaps_reverted,
                       "corrections": n_corrections,
                       "labels": n_labels, "keep": n_keep}
    print("goal_verifier: verifier counts: swaps proposed=%d "
          "shipped=%d reverted=%d corrections=%d labels=%d keep=%d"
          % (n_swaps, n_swaps_shipped, n_swaps_reverted,
             n_corrections, n_labels, n_keep))
    if engine_mismatch:
        verdict_word = "PASS_LABELLED"
        label = "ENGINE_MISMATCH"
    elif n_swaps_shipped or n_corrections:
        verdict_word = "PASS_WITH_SWAPS"
        label = None
    elif n_labels or integrity["unrepaired_hard_legs"]:
        verdict_word = "PASS_LABELLED"
        label = "METHOD_DISAGREEMENT"
    else:
        verdict_word = "PASS"
        label = None
    if phase5:
        would_block = bool(hard_withhold)
    else:
        would_block = bool(engine_mismatch and args["blocking"])
    # Phase 5 (step 10): C2 surfacing on the FINAL board picks
    # (the swapped board, as delivered) vs the story picks — every
    # fixture where both views exist and are mappable, whether or
    # not the story was applied. The per-leg flags recorded in the
    # loop are the pre-swap view; this list is the delivered board.
    c2_list = []
    if phase5:
        try:
            c2_list = surface_c2_disagreements(
                swapped_verdicts, story_doc)
        except Exception as exc:  # noqa: BLE001 — recorded, not a crash
            print("goal_verifier: C2 surfacing error (%s: %s) — "
                  "recorded, board verdict unaffected"
                  % (type(exc).__name__, exc))
            c2_list = []
    # --- priced-lines audit (F3, 8 Dec 2026; A-F9) -------------------
    # audit_board_priced_lines checks the reason-text P on priced
    # non-selected 1X2 / DNB / DC / handicap-3way / AH lines — the
    # check that catches the batch 1-4 DNB text defect (reason text
    # understated every DNB line ~11pts while no DNB pick existed to
    # audit). It runs once per board over every verdict, not just slip
    # legs. Fail-safe: an error here is recorded, never a crash and
    # never a withhold — per audit_priced_lines, a wrong printed P in
    # another family is a board defect, not evidence about the picked
    # leg, so it does not feed the board verdict; it is surfaced in
    # priced_lines_summary for the checklist / human review.
    priced_lines = []
    priced_lines_error = None
    try:
        priced_lines = audit_board_priced_lines(verdicts)
    except Exception as exc:  # noqa: BLE001 — recorded, not raised
        priced_lines_error = "%s: %s" % (type(exc).__name__, exc)
        print("goal_verifier: priced-lines audit error (%s) — recorded, "
              "board verdict unaffected" % priced_lines_error)
    pl_checked = pl_mismatch = pl_dnb = 0
    for _entry in priced_lines:
        for _line in _entry.get("priced_lines") or []:
            pl_checked += 1
            _fl = _line.get("flags") or []
            if "PRICED_LINE_MISMATCH" in _fl:
                pl_mismatch += 1
            if ("PRICED_DNB_IS_WIN_PROB" in _fl
                    or "PRICED_DNB_IS_NOT_LOSE" in _fl):
                pl_dnb += 1
    priced_lines_summary = {
        "lines_checked": pl_checked,
        "mismatches": pl_mismatch,
        "dnb_text_defects": pl_dnb,
        "error": priced_lines_error,
    }
    print("goal_verifier: priced-lines audit — %d lines checked, "
          "%d mismatches (%d DNB text defects)"
          % (pl_checked, pl_mismatch, pl_dnb))
    generation_id = None
    generation_conflict = None
    try:
        generation_id = board_generation.resolve_generation(
            board_generation.load_json_doc(args["verdicts"]),
            board_generation.load_json_doc(args["slips"]),
            run_dir=args.get("run_dir") or out_dir,
            early=(result_prefix == "early_"))
    except board_generation.GenerationConflict as exc:
        generation_conflict = str(exc)
    result = {
        "verdict": verdict_word,
        "exit_code": 0,
        "date": date,
        "run_id": run_id,
        "verifier_name": VERIFIER_NAME,
        "verifier_version": VERIFIER_VERSION,
        "params_version": params.get("version", "?"),
        "params": params,
        "board_hash": digest,
        "generation_id": generation_id,
        "generation_conflict": generation_conflict,
        "scope": "all",
        "scope_slips": sorted(slips_by_name),
        "fair_price_source": fair_source,
        "pool_weight": {
            "status": ("unknown" if pool_weights is None else "loaded"),
            "weights_file": args.get("pool_weights"),
            "families": (list((pool_weights or {}).get("families") or {}) if pool_weights else []),
        },
        "s6": _s6_verdict_block(params, args, consensus, s6_status,
                                results, swap_records),
        "coverage": {"legs_total": legs_total, "legs_reviewed": legs_reviewed,
                     "unreviewed": unreviewed},
        "summary": {"agree": len(agree), "mismatch": len(mismatch),
                    "unverifiable": len(unverifiable),
                    "skipped": len(skipped),
                    "cannot_derive_probability": len(cannot_derive_probability),
                    "unjudged_legs": len(unjudged),
                    "swaps": n_swaps,
                    "swaps_proposed": n_swaps,
                    "swaps_shipped": n_swaps_shipped,
                    "swaps_reverted": n_swaps_reverted,
                    "corrections": n_corrections,
                    "labels": n_labels, "keep": n_keep,
                    "disagreement_share": disagree_share,
                    "cannot_derive_share": cannot_share,
                    "count_definitions": verifier_count_definitions()},
        "engine_mismatch": engine_mismatch,
        "label": label,
        "engine_selfcheck": ({
            "phase5_foldin": True,
            "flag": "GOAT_PHASE5_VERIFIER_FOLDIN",
            "mismatch_bar_pts": MISMATCH_BAR_PTS,
            "hard_integrity_cap_share": hard_cap,
            "disagreement_reporting_share": reporting_share,
            "model_label_alert_shares": params.get(
                "model_label_alert_shares", MODEL_LABEL_ALERT_SHARES),
            "blocking": ("hard-integrity only (D2/D3/D7/D8 systemic "
                         "or shipping unlabelled); model disagreement "
                         "labels, never withholds"),
            "integrity": integrity,
            "honest_counts": honest_counts(results),
            "m1_swaps": sum(
                1 for r in swap_records
                if r.get("trigger") == SWAP_TRIGGER_M1
                and r.get("kind") == "swap"),
            "m1_labels": sum(
                1 for r in swap_records
                if r.get("trigger") == SWAP_TRIGGER_M1
                and r.get("kind") == "label"),
            "c2_disagreements": c2_list,
        } if phase5 else None),
        "verifier_counts": verifier_counts,
        "p1_findings": p1_findings,
        "p1_swapped_findings": p1b_findings,
        "d12_findings": d12_findings,
        "reverted_swaps": reverted,
        "legs": results,
        "priced_lines": priced_lines,
        "priced_lines_summary": priced_lines_summary,
        "swap_log": swaps_path,
        "swapped_verdicts": swapped_verdicts_path,
        "swapped_slips": swapped_slips_path,
        "hard_failures": [],
        "blocking_mode": bool(args["blocking"]),
        "would_block": would_block,
        "timestamp": timestamp,
    }
    verdict_path = os.path.join(
        out_dir, "%sverifier_result_%s.json" % (result_prefix, date))
    # Phase 5 blocker (redesigned 11 Dec 2026): only systemic or
    # shipping hard-integrity failure withholds. The result file
    # still exists (so the checklist reads a WITHHELD verdict and
    # fails loudly instead of failing on a missing file), the
    # WITHHELD page is emitted, and the exit code is 2. No fallback
    # board is ever delivered (D-15). Model disagreement ships
    # labelled — it is the engine disagreeing with the market on
    # purpose, not an integrity failure.
    if phase5 and hard_withhold:
        withheld = _goal_withheld(
            args, params, date, run_id, ["HARD_INTEGRITY_SYSTEMIC"],
            "engine self-check: %s" % hard_reason,
            timestamp,
            extra={"board_hash": digest, "scope": "all",
                   "coverage": {"legs_total": legs_total,
                                "legs_reviewed": legs_reviewed,
                                "unreviewed": unreviewed},
                   "disagreement_share": disagree_share,
                   "integrity": integrity,
                   "engine_selfcheck": result.get("engine_selfcheck")})
        withheld["generation_id"] = generation_id
        withheld["generation_conflict"] = generation_conflict
        withheld["verdict"] = "WITHHELD"
        withheld["exit_code"] = 2
        withheld["would_block"] = True
        withheld["blocking_mode"] = True
        withheld["engine_selfcheck"] = result.get("engine_selfcheck")
        withheld["legs"] = results
        withheld["summary"] = result.get("summary")
        withheld["verifier_counts"] = result.get("verifier_counts")
        try:
            atomic_write_json(verdict_path, withheld)
            atomic_write_json(
                os.path.join(out_dir,
                             "%sengine_selfcheck_result_%s.json"
                             % (result_prefix, date)),
                withheld)
        except Exception as exc:
            print("goal_verifier: WITHHELD result unwritable (%s) — "
                  "still withholding" % exc)
        _emit_withheld(args, withheld, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — HARD_INTEGRITY_SYSTEMIC (%s)"
              % hard_reason)
        return 2
    try:
        atomic_write_json(verdict_path, result)
    except Exception as exc:
        withheld = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_NO_VERDICT"],
            "verdict file could not be written: %s" % exc, timestamp)
        _emit_withheld(args, withheld, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_NO_VERDICT")
        return 1
    try:
        check = load_json_strict(verdict_path, "verdict")
        assert check.get("verdict") == verdict_word
    except Exception as exc:
        withheld = _goal_withheld(
            args, params, date, run_id, ["VERIFIER_NO_VERDICT"],
            "verdict file missing or unreadable after the gate claimed success: %s" % exc,
            timestamp)
        _emit_withheld(args, withheld, out_dir, date, run_id, timestamp)
        print("RESULT: WITHHELD — VERIFIER_NO_VERDICT")
        return 1
    # Phase 5: the folded-in engine's canonical result file (same
    # content as verifier_result_<date>.json, which is kept for
    # checklist compatibility). Written ALWAYS, flag ON or OFF: the
    # flag changes the checks (raw-only re-derivation, M1, the
    # always-on block bar), never the file layout — the regen
    # driver, the crons and the checklist all point --verifier at
    # this file, and the flag-OFF path must produce it too.
    try:
        atomic_write_json(
            os.path.join(out_dir,
                         "%sengine_selfcheck_result_%s.json"
                         % (result_prefix, date)),
            result)
    except Exception as exc:  # noqa: BLE001 — recorded, not fatal
        print("goal_verifier: engine_selfcheck result unwritable "
              "(%s) — verifier_result stands" % exc)
    print("goal_verifier: %s — %d agree, %d mismatch, %d unverifiable, "
          "%d skipped, %d swaps, %d corrections, %d labels, %d keep "
          "(disagreement %.1f%%)"
          % (verdict_word, len(agree), len(mismatch), len(unverifiable),
             len(skipped), n_swaps, n_corrections, n_labels, n_keep,
             (disagree_share or 0.0) * 100))
    print("RESULT: %s" % verdict_word)
    return 0


def main(argv=None):
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args is None:
        return 2
    if args["stage"] == "p3":
        try:
            params = load_params(args["verifier_params"])
        except ValueError as exc:
            print("goal_verifier: %s" % exc)
            return 2
        return run_p3(args, params, _now_iso(args["fixed_timestamp"]))
    if not args["date"] or not args["run_dir"] or not args["verdicts"] \
            or not args["slips"] or not args["events"] or not args["enrichment"]:
        print("usage: goal_verifier.py --date YYYY-MM-DD --run-dir DIR "
              "--verdicts verdicts.json --slips slips.json "
              "--events events.json --enrichment enrichment_v2.json "
              "[--story-verdicts story_verdicts.json] [--blocking] "
              "[--promote] "
              "[--verifier-params verifier_params.json] [--validator PATH] "
              "[--pool-weights pool_weights.json] [--consensus consensus.json] "
              "[--football-data DIR] [--out-dir DIR] [--fixed-timestamp ISO] "
              "[--early-booking-journal early_booking_journal.json] "
              "[--timeout SEC]")
        return 2
    try:
        params = load_params(args["verifier_params"])
    except ValueError as exc:
        print("goal_verifier: %s" % exc)
        return 2
    rc = run_goal_verifier(args, params, _now_iso(args["fixed_timestamp"]))
    if not args.get("promote"):
        return rc
    # --promote (B1): promote the swapped board into verdicts.json /
    # slips.json, after a PASSING run only. A WITHHELD run refuses with
    # no copy (rc is already non-zero); a promotion failure exits 2.
    if rc != 0:
        print("goal_verifier: --promote refused: verifier did not pass "
              "(exit %s) — verdicts.json / slips.json untouched" % rc)
        return rc
    try:
        promote_swapped_board(
            args["run_dir"], args["date"],
            prefix=("early_" if os.path.basename(args["verdicts"] or "")
                    .startswith("early_") else ""))
    except Exception as exc:
        print("goal_verifier: --promote FAILED: %s — verdicts.json / "
              "slips.json untouched" % exc)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
