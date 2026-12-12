#!/usr/bin/env python3
"""phase5_checks.py — the folded-in engine self-check's pure checks.

Phase 5 of the story-first redesign (10 Dec 2026): the standalone Goal
Verifier is gone, and these are the checks the engine now runs on its
own work, as engine-internal functions. Deterministic, standard-library
only except for the coherence check (which is itself deterministic).
No LLM call, no API call, no network — a check that cannot compute
from the raw inputs on disk says UNVERIFIED, never SUPPORTED.

The four approved verifier fixes live here (VERIFIER-FIX-PROPOSAL.md,
Peter approved all six 10 Dec ~18:18 WAT; Fix 5 is Phase 6, Fix 6a is
done):

Fix 1 — independent re-derivation, F-229 order. The re-derivation
reads RAW inputs only (events packet, enrichment record, consensus,
story pick). It never reads the engine's own computed fields
(lambda, raw_prob, edge, confidence) as inputs: ``raw_only_verdict``
strips the engine-written claim fields before the re-derivation runs,
and the evidence audit runs with ``trust_cited_pair=False`` so a
failed Skellam inversion is UNVERIFIED instead of falling back to
the rationale's cited lambda pair (the fallback could reproduce the
engine's own error as SUPPORTED — the Al Sadd leg, F-229).

Fix 2 — input absent means flag, not keep. Every check outcome is
SUPPORTED, CONTRADICTED or UNVERIFIED. ``tri_state`` maps the
re-derivation verdicts onto those three; ``leg_inputs`` records
which raw inputs each leg's checks used and which were missing, so a
check with a missing input says so on the board. UNVERIFIED is never
SUPPORTED, and the honest counts (``honest_counts``) are recomputed
from the check outcomes, never from the engine's claim.

Fix 3 — the new swap trigger (M1). The old trigger (story chance
beats engine chance) cannot fire under story-first, where the
engine's pick IS the story's pick. M1 fires on re-derivation
mismatch: when the re-derived numbers disagree with the recorded
numbers by more than the bar below, the leg is swapped (or labelled,
if no swap target passes the same screens). The swap target must
pass the same screens (S6, pool gate, P1, P3); every swap gets one
difference-log record; an unlogged swap blocks the run.

Fix 4 — the evidence audit is rebuilt as real fetches. D10 (the
evidence trail) no longer reads ``previews_found`` /
``sources_checked`` / ``second_source`` off the verdict — those are
fields the engine itself wrote. ``d10_evidence_trail`` counts the
sources actually fetched and recorded for the fixture in the raw
enrichment record (``sources_used`` + the RSS news rows with their
fetch timestamps). The rule-16 web-search counts were never
persisted as a raw record, so no count is invented from them: a
fixture with no countable raw trail is UNVERIFIED on D10. The old
field-read D10 path is REMOVED (recorded in the findings register,
F-290); it is not kept alongside.

The mismatch bar (M1), set during this build from the 9 Dec 2026
board and written here, not invented silently:

  MISMATCH_BAR_PTS = 5.0 points.

Reasoning: on the recorded 9 Dec board, 51 legs carry both a
recorded and a re-derived probability (percent points); the gap
distribution is median 5.6, p25 2.3, p75 9.7, max 66.9 — 51% of legs
sit above 5.0 and 37% above 8.0. A 5.0 bar sits above the board
validator's ±1.5 pt arithmetic tolerance and the D4 2.0-pt combined-
score bar, so it fires on material disagreement, not rounding; below
the D5 8 pp market-model gap bar, so a leg the market model already
flags is also in M1 range; and it matches the 5-pt scale the
codebase already used for "material difference"
(STORY_NEAR_TIE_PTS = 5.0). A tighter bar would fire on rounding;
a looser one would miss the median real disagreement.

Board-level blocking (redesigned 11 Dec 2026, Peter's order: fix
permanently, nothing withholding the daily board). The original
bar — disagreement share above the unfitted 0.25 in
verifier_params.json — withheld every board by construction:
disagreement (any of D1-D10 DISAGREE) ran 79-97% on every recorded
board, because model-disagreement checks (D4/D5/D6) penalise the
story-claimed edge the engine exists to claim. The permanent
contract separates integrity from opinion:

- HARD INTEGRITY checks D2/D3 (DNB/DC arithmetic from the live
  1X2), D7 (market absent / kickoff), D8 (price verbatim in the
  payload) — plus the M1 hard codes, which are the same set. A leg
  failing one is swapped/corrected where possible, else
  KEEP_LABELLED with VERIFIER_FLAG, which slip eligibility
  excludes from every slip: a bad leg never books. The BOARD
  withholds only when unrepaired hard failures are systemic —
  share of selections above the fitted cap in verifier_params.json
  (``hard_integrity_cap_share``) — or a hard-failing leg would
  still ship unlabelled. Evidence for the systemic form: every
  recorded board carries isolated hard failures (8 Dec 9 legs,
  9 Dec 20, 10 Dec 10, 11 Dec 49 incl. 39 from the D8 binder bug),
  so "any hard failure withholds the board" withholds every board
  forever; per-leg exclusion plus a systemic cap is the form that
  both protects booking and lets the daily board ship.
- MODEL-DISAGREEMENT checks D1/D4/D5/D6/D10 (and D9) are labels
  only, never a withhold, reported as counts/shares on the
  selections denominator against fitted reporting thresholds
  (verifier_params.json, fitted 11 Dec 2026 on the 8/9/10/11 Dec
  boards). D1 is model-based, not integrity: it re-derives Win
  Either Half probabilities from estimated half lambdas with an
  assumed 0.25 half-draw rate and a one-sided lower-bound formula
  the code itself calls loose — opinion, so label.
- The cannot-derive cap is likewise label-only under the fold-in:
  verifier blindness on some legs must not withhold a board whose
  judged legs are sound (it withheld the recorded 8 Dec board).
  Coverage, timeout, crash, no-drop and swap-log integrity still
  withhold: those mean the check itself did not run.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# --- the bars (see the module docstring for the reasoning) -----------
MISMATCH_BAR_PTS = 5.0
# Fitted 11 Dec 2026 on the recorded 8/9/10/11 Dec boards
# (verifier_params.json carries the provenance; these constants are
# the fallback when params omit the keys). The systemic hard cap
# sits above the worst recorded board (11 Dec: 49/149 = 32.9%,
# inflated by the D8 binder bug; ex-bug worst is 9 Dec 20/142 =
# 14.1%) so no recorded board withholds, while a catastrophic
# payload/verifier failure still does. Reporting thresholds are
# the recorded maxima rounded up with headroom; they label, never
# withhold.
HARD_INTEGRITY_CAP_SHARE = 0.40
DISAGREEMENT_REPORTING_SHARE = 0.97
MODEL_LABEL_ALERT_SHARES = {
    "D1": 0.10, "D4": 0.45, "D5": 0.50, "D6": 0.70, "D10": 0.55,
}

# Engine-written claim fields. These are COMPARISON TARGETS or claims,
# never re-derivation inputs: the folded-in check strips them before
# re-deriving, so a wrong recorded number cannot rubber-stamp itself.
ENGINE_WRITTEN_CLAIM_FIELDS = (
    "previews_found",
    "sources_checked",
    "second_source",
    "web_fact_confirmed",
)

# D-check codes whose DISAGREE is a hard integrity contradiction
# (not a model disagreement): they fire M1 on their own, the leg
# is swapped/corrected or labelled-and-excluded from slips, and
# systemic unrepaired failures withhold the board.
HARD_ARITHMETIC_CODES = ("D2", "D3", "D7", "D8")
HARD_INTEGRITY_CODES = HARD_ARITHMETIC_CODES
# Model-disagreement / evidence codes: labels only, never a
# withhold (D1 halves model, D4 combined-score gap, D5 market-model
# probability gap, D6 market-model EV, D9 phantom scan, D10
# evidence trail).
MODEL_LABEL_CODES = ("D1", "D4", "D5", "D6", "D9", "D10")


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def web_fact_from_raw(record):
    """A confirmed two-domain web fact, from RAW inputs only.

    True when the enrichment record carries news rows from at least
    two distinct sources (each with a fetch timestamp). The verdict's
    own ``web_fact_confirmed`` / ``sources_checked`` fields are never
    consulted: they are the engine's claim about its own evidence.
    """
    if not isinstance(record, dict):
        return False
    news = record.get("news") or {}
    sources = set()
    for side in ("home", "away"):
        block = news.get(side) or {}
        for row in block.get("rows") or []:
            if isinstance(row, dict) and row.get("source"):
                sources.add(str(row["source"]))
    return len(sources) >= 2


def raw_only_verdict(verdict, record):
    """A copy of the verdict safe to re-derive from (Fix 1).

    Strips the engine-written claim fields and replaces the
    web-fact claim with the raw-derived one, so the re-derivation
    can only see raw inputs and comparison targets (market, odds,
    specifier, recorded probabilities/edges — the numbers being
    checked, never the numbers checking them).
    """
    raw = dict(verdict) if isinstance(verdict, dict) else {}
    for field in ENGINE_WRITTEN_CLAIM_FIELDS:
        raw.pop(field, None)
    raw["web_fact_confirmed"] = web_fact_from_raw(record)
    return raw


def d10_evidence_trail(record, thin=False, near_gate=False, top=False):
    """Rebuilt D10 (Fix 4): the evidence trail, from raw fetches only.

    Returns (status, detail) with status AGREE / DISAGREE /
    CANNOT_DERIVE. The trail is the set of sources actually fetched
    and recorded for the fixture in the raw enrichment record:
    ``sources_used`` entries plus the RSS news rows (each with a
    source name and a fetch timestamp). The required count mirrors
    the old D10 rule (10 for top-20 / near-gate / thin-data legs,
    else 1) — but it is now measured against the raw trail, never
    against the verdict's ``previews_found`` field, which the engine
    itself wrote. No raw record at all -> CANNOT_DERIVE (UNVERIFIED,
    never SUPPORTED). A short trail -> DISAGREE with label
    EDGE_UNPROVEN (the edge is unproven, not wrong: label, not swap).
    """
    need = 10 if (thin or near_gate or top) else 1
    if not isinstance(record, dict) or not record:
        return ("CANNOT_DERIVE",
                "no raw enrichment record for this fixture — the "
                "evidence trail cannot be fetched, so D10 is "
                "UNVERIFIED, never SUPPORTED")
    trail = set()
    for src in record.get("sources_used") or []:
        if src:
            trail.add(str(src))
    news = record.get("news") or {}
    for side in ("home", "away"):
        block = news.get(side) or {}
        for row in block.get("rows") or []:
            if isinstance(row, dict) and row.get("source"):
                trail.add("news:%s" % row["source"])
    fetched_at = record.get("retrieved_at") or news.get("fetched_at")
    if len(trail) < need:
        return ("DISAGREE",
                "raw evidence trail has %d countable source(s) "
                "(%s) < %d required (%s) — the edge is unproven, "
                "not wrong (label, not swap)"
                % (len(trail), ", ".join(sorted(trail)) or "none",
                   need, "top-20/near-gate/thin-data" if need == 10
                   else "rule 16 minimum"))
    return ("AGREE",
            "raw evidence trail has %d countable source(s) "
            "(fetched %s) >= %d required"
            % (len(trail), fetched_at or "unrecorded", need))


def m1_gap(verdict, rederived):
    """The M1 swap trigger (Fix 3) on one leg's corrected re-derivation.

    rederived: the rederive_leg result dict (checks, rederived_prob,
    rederived_edge). verdict: the recorded verdict (comparison target).
    Returns (fired, detail, prob_gap, edge_gap, hard_codes):
    fired when the re-derived probability differs from the recorded
    one by more than MISMATCH_BAR_PTS, or the re-derived edge differs
    from the recorded edge by more than the bar, or any hard
    arithmetic D-check (D2/D3/D7/D8) disagrees. Probabilities and
    edges are both in points (percent), so the bar applies directly.
    """
    checks = (rederived or {}).get("checks") or {}
    hard = sorted(code for code in HARD_ARITHMETIC_CODES
                  if (checks.get(code) or {}).get("status") == "DISAGREE")
    recorded_prob = _num((verdict or {}).get("raw_prob"))
    rederived_prob = _num((rederived or {}).get("rederived_prob"))
    prob_gap = (abs(rederived_prob - recorded_prob)
                if recorded_prob is not None and rederived_prob is not None
                else None)
    recorded_edge = _num((verdict or {}).get("value_edge"))
    if recorded_edge is None:
        recorded_edge = _num((verdict or {}).get("raw_edge"))
    rederived_edge = _num((rederived or {}).get("rederived_edge"))
    edge_gap = (abs(rederived_edge - recorded_edge)
                if recorded_edge is not None and rederived_edge is not None
                else None)
    bits = []
    if prob_gap is not None and prob_gap > MISMATCH_BAR_PTS:
        bits.append("re-derived probability %.1f%% vs recorded %.1f%% "
                    "(gap %.1f pts > %.1f-pt bar)"
                    % (rederived_prob, recorded_prob, prob_gap,
                       MISMATCH_BAR_PTS))
    if edge_gap is not None and edge_gap > MISMATCH_BAR_PTS:
        bits.append("re-derived edge %+.1f vs recorded %+.1f "
                    "(gap %.1f pts > %.1f-pt bar)"
                    % (rederived_edge, recorded_edge, edge_gap,
                       MISMATCH_BAR_PTS))
    if hard:
        bits.append("hard arithmetic disagreement on %s" % ", ".join(hard))
    fired = bool(bits)
    detail = ("M1 re-derivation mismatch: " + "; ".join(bits)) if fired else ""
    return fired, detail, prob_gap, edge_gap, hard


def leg_outcome(leg):
    """Split outcome for one leg (F-329): integrity vs model opinion.

    Root cause of supported=0/51 on the 11 Dec fresh board: the old
    tri-state required AGREE, and AGREE required every D-check to
    agree -- including model-disagreement checks D4/D5/D6, which
    penalise the claimed edge by construction (D6 disagreed 38/51,
    D5 35/51). SUPPORTED was therefore unreachable, and the 5 legs
    whose hard checks all agreed but D4 could not derive counted
    UNVERIFIED. The permanent contract (11 Dec redesign) already
    separates hard integrity from model opinion for blocking; the
    outcome now does the same:

    - integrity: CONTRADICTED only on a hard D2/D3/D7/D8 DISAGREE;
      UNVERIFIED when a hard check cannot derive (or no checks ran);
      SUPPORTED when every hard check agrees.
    - model_codes / model_outcome: model-disagreement codes are
      reported separately as labels, never folded into integrity.
    """
    checks = _leg_checks(leg)
    hard_bad = sorted(c for c in HARD_INTEGRITY_CODES
                      if (checks.get(c) or {}).get("status") == "DISAGREE")
    hard_unknown = sorted(
        c for c in HARD_INTEGRITY_CODES
        if (checks.get(c) or {}).get("status") not in ("AGREE", "DISAGREE"))
    model_codes = sorted(
        c for c in MODEL_LABEL_CODES
        if (checks.get(c) or {}).get("status") == "DISAGREE")
    model_unknown = sorted(
        c for c in MODEL_LABEL_CODES
        if (checks.get(c) or {}).get("status") == "CANNOT_DERIVE")
    if hard_bad:
        integrity = "CONTRADICTED"
    elif hard_unknown or not checks:
        integrity = "UNVERIFIED"
    else:
        integrity = "SUPPORTED"
    return {
        "integrity": integrity,
        "hard_codes": hard_bad,
        "hard_unknown": hard_unknown,
        "model_codes": model_codes,
        "model_unknown": model_unknown,
        "model_outcome": ("DISAGREE" if model_codes else
                          "UNVERIFIED" if model_unknown else "AGREE"),
    }


def tri_state(leg_verdict, leg=None):
    """Integrity tri-state. With the leg supplied, SUPPORTED means
    every hard-integrity check agrees (model disagreement is a
    separate label, see leg_outcome). Without it, the legacy
    verdict-string mapping is kept for old callers."""
    if isinstance(leg, dict) and leg.get("checks"):
        return leg_outcome(leg)["integrity"]
    if leg_verdict == "AGREE":
        return "SUPPORTED"
    if leg_verdict == "MISMATCH":
        return "CONTRADICTED"
    return "UNVERIFIED"


def leg_inputs(verdict, event, record, consensus, story_pick):
    """Which raw inputs a leg's checks used, and which were missing.

    Returns (inputs_used, missing_inputs): lists of input names.
    A check with a missing input says so here, on the board — the
    board's honest counts are built from these, never from the
    engine's claim that its checks ran.
    """
    used, missing = [], []
    if isinstance(event, dict) and event:
        used.append("events_record")
    else:
        missing.append("events_record")
    if isinstance(record, dict) and record:
        used.append("enrichment_record")
        if (record.get("news") or {}).get("total_rows"):
            used.append("news_rows")
        else:
            missing.append("news_rows")
        if record.get("sources_used"):
            used.append("sources_used")
        else:
            missing.append("sources_used")
    else:
        missing.append("enrichment_record")
        missing.append("news_rows")
        missing.append("sources_used")
    if consensus is not None:
        used.append("consensus")
    else:
        missing.append("consensus")
    if story_pick is not None:
        used.append("story_pick")
    else:
        missing.append("story_pick")
    return used, missing


def honest_counts(leg_results):
    """Honest verification counts from check outcomes (Fix 2).

    leg_results: the result legs (each with a "verdict"). Returns
    {"supported": n, "contradicted": n, "unverified": n,
    "verified_share": float} — verified means SUPPORTED only.
    """
    counts = {"supported": 0, "contradicted": 0, "unverified": 0}
    model_disagree = 0
    for leg in leg_results or []:
        if not isinstance(leg, dict):
            continue
        # No-bets are not judged and must not dilute the denominator
        # (11 Dec: 10 no-bets inflated unverified 5 -> 15).
        if leg.get("verdict") in ("NO_BET", "SKIPPED"):
            continue
        outcome = leg_outcome(leg)
        counts[outcome["integrity"].lower()] += 1
        if outcome["model_codes"]:
            model_disagree += 1
    total = sum(counts.values())
    counts["selections"] = total
    counts["model_disagreement"] = model_disagree
    counts["model_disagreement_share"] = (
        model_disagree / total) if total else 0.0
    counts["verified_share"] = (counts["supported"] / total) if total else 0.0
    return counts


def c2_for_pair(board_pick, story_pick):
    """C2 for one fixture: True when the board pick and the story
    pick hold disjoint full-time scoreline win-sets. Either view
    missing or unmappable (half-level, corners) -> False, never a
    disagreement."""
    try:
        from coherence_check import check_views, scoreline_pred
    except Exception:
        return False
    if not board_pick or not story_pick:
        return False
    board = (board_pick.get("market"), board_pick.get("outcome"),
             board_pick.get("specifier") or "")
    story = (story_pick.get("market"), story_pick.get("outcome"),
             story_pick.get("specifier") or "")
    if scoreline_pred(*board) is None:
        return False
    if scoreline_pred(*story) is None:
        return False
    return bool(check_views([("board",) + board, ("story",) + story]))


def surface_c2_disagreements(board_verdicts, story_doc):
    """D-61 C2 surfacing (plan §7 step 10): run the C2 comparison on
    EVERY fixture where both views exist and are mappable, whether
    or not the story was applied.

    board_verdicts: the final verdicts (SELECTION legs carry the
    board pick). story_doc: the story_verdicts document (or None).
    Returns a list of {eventId, fixture, board, story} for every
    fixture whose board pick and story pick hold disjoint full-time
    scoreline win-sets. Half-level and corners markets have no
    full-time scoreline set and are unmappable — they are never
    disagreements, by the checker's own rule. A fixture with no
    story pick, or with either view unmappable, is skipped (not a
    disagreement, not a flag).
    """
    if story_doc is None:
        return []
    try:
        from coherence_check import check_views, scoreline_pred
    except Exception:
        return []
    try:
        from engine.goal_verifier_story import get_story_pick
    except Exception:
        from goal_verifier_story import get_story_pick
    disagreements = []
    fixture_data = {"story_verdicts": story_doc}
    for verdict in board_verdicts or []:
        if not isinstance(verdict, dict):
            continue
        if verdict.get("verdict") != "SELECTION":
            continue
        event_id = verdict.get("eventId")
        if not event_id:
            continue
        story_pick = get_story_pick(event_id, fixture_data)
        if story_pick is None:
            continue
        board = (verdict.get("market"), verdict.get("outcome"),
                 verdict.get("specifier") or "")
        story = (story_pick.get("market"), story_pick.get("outcome"),
                 story_pick.get("specifier") or "")
        if scoreline_pred(*board) is None:
            continue
        if scoreline_pred(*story) is None:
            continue
        found = check_views([("board",) + board, ("story",) + story])
        if found:
            disagreements.append({
                "eventId": event_id,
                "fixture": "%s v %s" % (verdict.get("home"),
                                        verdict.get("away")),
                "board": "%s %s" % (board[0] or "", board[1] or ""),
                "story": "%s %s" % (story[0] or "", story[1] or ""),
            })
    return disagreements


def _leg_checks(leg):
    checks = (leg or {}).get("checks")
    return checks if isinstance(checks, dict) else {}


def _leg_action(leg):
    gv = (leg or {}).get("goal_verifier") or {}
    return gv.get("action")


def board_integrity_summary(results, selection_ids, labelled_ids=None):
    """Hard-integrity vs model-label accounting for one board.

    results: per-leg result dicts (checks + goal_verifier action).
    selection_ids: eventIds of SELECTION verdicts — the denominator
    for every share (no-bets cannot disagree and must not dilute).
    A hard failure is "unrepaired" when the leg was not swapped
    (KEEP / KEEP_LABELLED keep the original pick; KEEP_LABELLED is
    excluded from slips, plain KEEP would ship — the caller forces
    KEEP_LABELLED, and ``shipping_hard_legs`` catches any miss).

    F-348 consolidation (12 Dec 2026): labelled_ids are board-only
    selections (gate_labels recorded, slip_eligible=False, not in a
    slip). They are scored separately, so they leave the shipping
    denominator entirely: their mismatches/hard codes are counted
    under labelled_* for the separate scorecard and can neither
    withhold the board nor count as shipping. Eligible/in-slip and
    legacy (unlabelled) selections keep the old accounting exactly.
    """
    labelled = set(labelled_ids or []) & set(selection_ids or [])
    sel = set(selection_ids or []) - labelled
    denom = len(sel)
    code_counts, labelled_code_counts = {}, {}
    hard_legs, unrepaired, shipping, labelled_hard = [], [], [], []
    mismatch = labelled_mismatch = 0
    for leg in results or []:
        if not isinstance(leg, dict):
            continue
        is_labelled = leg.get("eventId") in labelled
        if leg.get("eventId") not in sel and not is_labelled:
            continue
        if leg.get("verdict") == "MISMATCH":
            if is_labelled:
                labelled_mismatch += 1
            else:
                mismatch += 1
        checks = _leg_checks(leg)
        disagree = sorted(
            code for code, c in checks.items()
            if isinstance(c, dict) and c.get("status") == "DISAGREE")
        counts = labelled_code_counts if is_labelled else code_counts
        for code in disagree:
            counts[code] = counts.get(code, 0) + 1
        hard = [c for c in disagree if c in HARD_INTEGRITY_CODES]
        if hard:
            entry = {"eventId": leg.get("eventId"),
                     "fixture": leg.get("fixture"),
                     "market": leg.get("market"),
                     "outcome": leg.get("outcome"),
                     "codes": hard,
                     "action": _leg_action(leg)}
            if is_labelled:
                labelled_hard.append(entry)
                continue
            hard_legs.append(entry)
            if entry["action"] != "SWAP":
                unrepaired.append(entry)
                if entry["action"] == "KEEP":
                    shipping.append(entry)
    def share(n):
        return (n / denom) if denom else 0.0
    return {
        "selections": denom,
        "labelled_selections": len(labelled),
        "mismatch_legs": mismatch,
        "labelled_mismatch_legs": labelled_mismatch,
        "disagreement_share_selections": share(mismatch),
        "labelled_disagreement_share": (
            labelled_mismatch / len(labelled)) if labelled else 0.0,
        "code_counts": code_counts,
        "labelled_code_counts": labelled_code_counts,
        "code_shares": {k: share(v) for k, v in code_counts.items()},
        "model_label_counts": {c: code_counts.get(c, 0)
                               for c in MODEL_LABEL_CODES},
        "hard_legs": hard_legs,
        "labelled_hard_legs": labelled_hard,
        "unrepaired_hard_legs": unrepaired,
        "shipping_hard_legs": shipping,
        "unrepaired_hard_share": share(len(unrepaired)),
    }


def hard_block_decision(summary, cap_share=None):
    """(withhold, reason) for the folded-in board gate.

    Withholds only on systemic unrepaired hard-integrity failure
    (share of selections above the fitted cap) or a hard-failing
    leg that would ship unlabelled. Isolated hard legs are already
    labelled and excluded from slips; model disagreement never
    reaches this function.
    """
    cap = HARD_INTEGRITY_CAP_SHARE if cap_share is None else cap_share
    shipping = summary.get("shipping_hard_legs") or []
    if shipping:
        return True, ("%d hard-integrity leg(s) would ship unlabelled "
                      "(%s) — the board is withheld, not shipped"
                      % (len(shipping),
                         ", ".join("%s %s" % (e["eventId"],
                                              "/".join(e["codes"]))
                                   for e in shipping[:5])))
    share = summary.get("unrepaired_hard_share") or 0.0
    if share > cap:
        legs = summary.get("unrepaired_hard_legs") or []
        return True, ("systemic hard-integrity failure: %d/%d selections "
                      "(%.1f%%) carry unrepaired D2/D3/D7/D8 failures, "
                      "above the fitted %.0f%% cap (%s) — the board is "
                      "withheld, not shipped"
                      % (len(legs), summary.get("selections") or 0,
                         share * 100, cap * 100,
                         ", ".join("%s %s" % (e["eventId"],
                                              "/".join(e["codes"]))
                                   for e in legs[:5])))
    return False, ""


def assert_no_drop(before_ids, after_ids, what="board"):
    """D-04: the engine never removes a leg — swaps, corrections and
    labels only. Raises ValueError when any eventId present before
    is absent after (a drop blocks the run)."""
    before, after = set(before_ids or []), set(after_ids or [])
    dropped = sorted(before - after)
    if dropped:
        raise ValueError(
            "no-drop violation on the %s: %d leg(s) removed (%s) — "
            "the engine swaps, corrects or labels only, never removes"
            % (what, len(dropped), dropped[:5]))
    return True
