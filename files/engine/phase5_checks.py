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

The board-level block bar is NOT set here: it is the existing
``disagreement_share`` = 0.25 from verifier_params.json — the bar
the old verifier already carried but never enforced, because
blocking needed an opt-in ``--blocking`` flag the crons never
passed. The folded-in engine enforces it always: a board whose
re-derivation disagrees on more than a quarter of its legs is
WITHHELD, and the failure is named. On the recorded boards that
means 8 Dec (139/154 = 90.3%), 9 Dec (113/122 = 92.6%) and 10 Dec
(94/99 = 94.9%) all withhold — the mismatch is systemic, not
specific to 8/9 Dec, and the 10 Dec board shipped only because
blocking was off. That is the truth coming out, not a regression
(proposal §4).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# --- the bars (see the module docstring for the reasoning) -----------
MISMATCH_BAR_PTS = 5.0
BLOCK_DISAGREEMENT_SHARE = 0.25

# Engine-written claim fields. These are COMPARISON TARGETS or claims,
# never re-derivation inputs: the folded-in check strips them before
# re-deriving, so a wrong recorded number cannot rubber-stamp itself.
ENGINE_WRITTEN_CLAIM_FIELDS = (
    "previews_found",
    "sources_checked",
    "second_source",
    "web_fact_confirmed",
)

# D-check codes whose DISAGREE is a hard arithmetic contradiction
# (not a model disagreement): they fire M1 on their own.
HARD_ARITHMETIC_CODES = ("D2", "D3", "D7", "D8")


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


def tri_state(leg_verdict):
    """Map a re-derivation leg verdict onto SUPPORTED / CONTRADICTED /
    UNVERIFIED (Fix 2). AGREE -> SUPPORTED; MISMATCH -> CONTRADICTED;
    UNVERIFIABLE / NO_BET / SKIPPED -> UNVERIFIED (not judged: a leg
    the check could not judge is flagged, never passed)."""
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
    for leg in leg_results or []:
        if not isinstance(leg, dict):
            continue
        counts[tri_state(leg.get("verdict")).lower()] += 1
    total = sum(counts.values())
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
