#!/usr/bin/env python3
"""goat_verifier_swap.py — swap engine (C1 §6) + difference log (§7).

Swap triggers S1–S6. (NE5, 2 Dec 2026: the header used to read
"S1–S5 ONLY" — stale since S6 landed in goat_verifier_p8.py. The Goal
Verifier's swap rule — goal_verifier.decide_goal_action, the (A)/(B)/(C)
"strongly disagrees" rule — supersedes S1–S6 for the all-legs run;
decide_swap below is kept for the merged verifier's slice-1 path and
for the verifier agent's approval checks.)

A swap target must be on the same fixture, pass
every P1 rule and P2 check, be live-bindable, never be Under-direction,
and improve on the original by >= 2 pts combined score OR >= 4 pp p_mm.
NE31 (2 Dec 2026, Peter: remove ALL odds bounds): the F-191 odds floor
(1.25) is removed entirely — there is no minimum odds on a swap target
any more. A lateral swap is forbidden — if nothing is clearly better,
the original ships labelled.
Deterministic tie-breaks: same market family as the original, then higher
re-derived confidence, then lower odds, then more evidence sources, then
lexicographically smallest market key.

NEVER REMOVE: the engine's only repair actions are swap a market, correct
numbers on the same market, or label a leg. No refill — a slip that loses
a leg ships one leg short, and the log says so.

Difference log (§7.1): one record per swap, one per correction, one per
label. Required fields — a record missing any of them fails the gate's
own self-check, and an unlogged swap blocks the run (WITHHELD
VERIFIER_LOG_INVALID).

Swap scoring lives in swap_scoring.py (the 06:30 review), not here.
"""

import json
import os
import stat
import sys
import tempfile

# Phase 5 (10 Dec 2026): this module moved into engine/; goat_scoring
# lives one level up, in files/ — put that dir on sys.path, not engine/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import goat_scoring as gs  # v4 (NE1): the single home for gate/score math

from .goat_verifier_market_model import devig_1x2, ev_at_p, p_mm_for_market
from .goat_verifier_rederive import (
    find_1x2, find_market, is_under_direction, rederive_probability,
    rederived_combined_score,
)

REQUIRED_SWAP_FIELDS = (
    "swap_id", "date", "event_id", "trigger", "original", "swapped",
    "delta", "evidence", "verifier_version", "timestamp",
)
REQUIRED_CORRECTION_FIELDS = (
    "swap_id", "date", "event_id", "trigger", "original", "corrected",
    "delta", "evidence", "verifier_version", "timestamp",
)
REQUIRED_LABEL_FIELDS = (
    "swap_id", "date", "event_id", "trigger", "original", "label",
    "evidence", "verifier_version", "timestamp",
)
REQUIRED_ORIGINAL_FIELDS = (
    "market", "market_id", "specifier", "outcome", "odds", "probability",
    "edge", "confidence", "combined_score", "book_as",
)
REQUIRED_EVIDENCE_FIELDS = ("p_mm_original", "p_mm_swapped")


def validate_log_record(record):
    """Schema-check one difference-log record (§7.1). Returns a list of
    missing/invalid field paths (empty = valid)."""
    problems = []
    kind = record.get("kind")
    if kind == "swap":
        required = REQUIRED_SWAP_FIELDS
    elif kind == "correction":
        required = REQUIRED_CORRECTION_FIELDS
    elif kind == "label":
        required = REQUIRED_LABEL_FIELDS
    else:
        return ["kind: %r is not swap/correction/label" % (kind,)]
    for field in required:
        if field not in record or record[field] is None:
            problems.append("%s: missing" % field)
    original = record.get("original") or {}
    for field in REQUIRED_ORIGINAL_FIELDS:
        if field not in original or original[field] is None:
            # probability/edge/confidence may legitimately be absent on a
            # leg the analysis never priced — but the LOG must say so
            # explicitly (null is recorded, a missing key is a schema
            # failure). A missing key is the failure; a null is data.
            if field not in original:
                problems.append("original.%s: missing" % field)
    evidence = record.get("evidence") or {}
    for field in REQUIRED_EVIDENCE_FIELDS:
        if field not in evidence:
            problems.append("evidence.%s: missing" % field)
    if kind == "swap":
        swapped = record.get("swapped") or {}
        for field in REQUIRED_ORIGINAL_FIELDS:
            if field not in swapped:
                problems.append("swapped.%s: missing" % field)
    if kind == "correction":
        corrected = record.get("corrected") or {}
        for field in REQUIRED_ORIGINAL_FIELDS:
            if field not in corrected:
                problems.append("corrected.%s: missing" % field)
        if "fields_corrected" not in record:
            problems.append("fields_corrected: missing")
    # Owner H: a record without a reason is not auditable, and every
    # book_as / final block must describe the leg it sits on. A swap
    # whose book_as still names the original market would book the
    # wrong leg while the log claims the target shipped.
    if not str(record.get("reason") or "").strip():
        problems.append("reason: missing or empty")
    for name in ("original", "swapped", "corrected"):
        block = record.get(name)
        if isinstance(block, dict):
            problems.extend(_book_as_problems(name, block))
    final = record.get("final")
    if final is not None:
        if not isinstance(final, dict):
            problems.append("final: not an object")
        else:
            problems.extend(_book_as_problems("final", final, key="bookAs"))
            shipped = record.get("swapped") if kind == "swap" else None
            if shipped and final.get("disposition") != "reverted":
                for field in ("market", "outcome", "specifier"):
                    if str(final.get(field) or "") != str(shipped.get(field) or ""):
                        problems.append(
                            "final.%s: %r != swapped.%s %r"
                            % (field, final.get(field), field,
                               shipped.get(field)))
                if str(final.get("market_id") or "") != str(
                        shipped.get("market_id") or ""):
                    problems.append("final.market_id: != swapped.market_id")
            if not str(final.get("decision_reason") or "").strip():
                problems.append("final.decision_reason: missing or empty")
    return problems


def _book_as_problems(name, block, key="book_as"):
    """Coherence of one leg block's booking identity with the leg."""
    book = block.get(key)
    if book is None:
        return []  # absence is data (snapshot carries the exact shape)
    if not isinstance(book, dict):
        return ["%s.%s: not an object" % (name, key)]
    problems = []
    pairs = (("market_id", "market_id"), ("specifier", "specifier"),
             ("outcome", "selection_desc"), ("outcome", "outcome"),
             ("market", "market_name"))
    for leg_field, book_field in pairs:
        if book_field in book and leg_field in block:
            if str(book.get(book_field) or "") != str(block.get(leg_field) or ""):
                problems.append(
                    "%s.%s.%s: %r != %s.%s %r"
                    % (name, key, book_field, book.get(book_field),
                       name, leg_field, block.get(leg_field)))
    return problems


def validate_log(records):
    """Schema-check a whole swap log. Returns a list of problems."""
    problems = []
    if not isinstance(records, list):
        return ["swap log is not a list"]
    seen_ids = set()
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            problems.append("record %d: not an object" % i)
            continue
        sid = record.get("swap_id")
        if sid in seen_ids:
            problems.append("record %d: duplicate swap_id %r" % (i, sid))
        seen_ids.add(sid)
        for problem in validate_log_record(record):
            problems.append("record %d (%s): %s" % (i, sid, problem))
    return problems


def write_swap_log_atomic(path, records):
    """Write the swap log atomically through an exclusive temp inode.

    Inputs: target path and the swap log records. Outputs: none.
    Failure behaviour: records are validated first and serialised
    second, so an invalid or unserialisable log raises before the
    target folder is touched, and the caller treats an unwritable
    log as WITHHELD. The temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created, so a missing
    target folder raises as the old open did. Bytes are json.dump
    with indent 1 and sort_keys True, exactly as before.
    """
    problems = validate_log(records)
    if problems:
        raise ValueError("swap log fails its own schema check: %s" % "; ".join(problems[:5]))
    text = json.dumps({"records": records}, indent=1, sort_keys=True)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".goat-verifier-swap-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _verifier_lb_enabled():
    """Audit live kill switches (14 Dec 2026): master + verifier LB."""
    for name in ("GOAT_AUDIT_LIVE", "GOAT_AUDIT_VERIFIER_LB"):
        val = os.environ.get(name)
        if val is not None and str(val).strip().lower() in (
                "0", "off", "false", "no", ""):
            return False
    return True


def ev_lower_bound(probability, odds, fair_prob=None):
    """EV lower bound: chance shrunk toward the de-vigged market
    price (w=0.7 when no sample n), minus 1 sd (sqrt(p(1-p)/30)),
    times odds minus 1. Identical maths to
    audit_live_wiring.ev_lower_bound / p1_selector_shadow.
    score_candidate; duplicated here so the engine package never
    imports the driver layer. None when unpriceable."""
    import math
    try:
        p = float(probability)
        o = float(odds)
    except (TypeError, ValueError):
        return None
    if p > 1.0:
        p /= 100.0
    if not (0.0 < p < 1.0) or o <= 1.0:
        return None
    fair = None
    if fair_prob is not None:
        try:
            fair = float(fair_prob)
        except (TypeError, ValueError):
            fair = None
        if fair is not None and fair > 1.0:
            fair /= 100.0
        if fair is not None and not (0.0 < fair < 1.0):
            fair = None
    p_shrunk = 0.7 * p + 0.3 * fair if fair is not None else p
    sd = math.sqrt(p * (1.0 - p) / 30.0)
    return round(max(0.0, p_shrunk - sd) * o - 1.0, 4)


def _leg_block(market, market_id, specifier, outcome, odds, probability,
               edge, confidence, combined_score, calibrated_edge=None,
               implied_prob=None, family=None, ev_lb=None):
    # NE5: "family" (the market family of the leg, e.g. "double_chance")
    # is carried so _apply_repairs can update the verdict's
    # market_family on a swap — without it the swapped verdict keeps
    # the ORIGINAL family and P1's R25 checks the wrong market type.
    block = {
        "market": market, "market_id": str(market_id),
        "specifier": specifier if specifier is not None else "",
        "outcome": outcome, "odds": odds, "probability": probability,
        "edge": edge, "confidence": confidence,
        "combined_score": combined_score,
        "family": family,
        "book_as": {"market_id": str(market_id),
                    "market_name": market,
                    "specifier": specifier if specifier is not None else "",
                    "selection_desc": outcome,
                    "outcome": outcome},
    }
    # v4 (NE1): the calibrated edge travels with the leg block so the
    # apply path can rebuild the Edge component from it. Omitted
    # (not None) on pre-v4 records, which keep the old shape.
    if calibrated_edge is not None:
        block["calibrated_edge"] = calibrated_edge
    # v4 (NE1): the margin-removed implied probability of this leg's
    # market — the apply path writes it onto the verdict instead of
    # equating implied_prob with raw_prob (defect 2).
    if implied_prob is not None:
        block["implied_prob"] = implied_prob
    # Audit live (14 Dec 2026): the swap target's EV lower bound rides
    # on the block so the agent re-checks the same number.
    if ev_lb is not None:
        block["ev_lb"] = ev_lb
    return block


def _recorded_calibrated_edge(verdict, family):
    """v4 (NE1): delegates to goat_scoring.recorded_calibrated_edge
    (single definition — the D4 re-derivation uses the same one)."""
    return gs.recorded_calibrated_edge(verdict, family)


def _original_block(verdict, leg, rederived):
    odds = verdict.get("odds")
    if odds is None and isinstance(leg, dict):
        odds = leg.get("odds")
    market_id = verdict.get("market_id")
    if market_id is None and isinstance(leg, dict):
        market_id = leg.get("market_id")
    # Difference-log leg blocks record probabilities as FRACTIONS (0-1):
    # recorded_prob in the re-derivation result is percent, so divide.
    # (An earlier version passed the percent through, which made the
    # swap delta d_probability a nonsense fraction-minus-percent.)
    recorded = rederived.get("recorded_prob")
    block = _leg_block(
        verdict.get("market") or "", market_id if market_id is not None else "",
        verdict.get("specifier"), verdict.get("outcome"), odds,
        (recorded / 100.0 if recorded is not None else None),
        rederived.get("recorded_edge"),
        verdict.get("confidence"), verdict.get("combined_score"),
        calibrated_edge=_recorded_calibrated_edge(
            verdict, verdict.get("market_family")
            or _family_for_market(verdict.get("market") or "",
                                  verdict.get("outcome") or "")),
        family=verdict.get("market_family"))
    # Owner H: the original block is the audit/revert source, so it
    # carries the exact pre-swap booking identity, final reason and
    # rationale, plus a snapshot of every verdict field the swap
    # writer may touch. Without these the swap could only be undone
    # while the original verdict list survived.
    import copy as _copy
    exact_book_as = verdict.get("bookAs")
    block["bookAs"] = _copy.deepcopy(exact_book_as)
    if isinstance(exact_book_as, dict):
        block["book_as"] = {
            "market_id": str(exact_book_as.get("market_id") or market_id or ""),
            "market_name": exact_book_as.get("market_name"),
            "specifier": exact_book_as.get("specifier") or "",
            "selection_desc": exact_book_as.get("selection_desc"),
            "outcome": exact_book_as.get("selection_desc"),
        }
    block["decision_reason"] = verdict.get("decision_reason")
    block["rationale"] = verdict.get("rationale")
    block["verdict_snapshot"] = {
        "present": [k for k in SWAP_TOUCHED_KEYS if k in verdict],
        "values": {k: _copy.deepcopy(verdict[k])
                   for k in SWAP_TOUCHED_KEYS if k in verdict},
    }
    return block


# Every verdict field the swap writer (_apply_repairs) may set or
# clear. The original snapshot and the revert share this one list so
# a field added to the writer cannot silently escape reversibility.
SWAP_TOUCHED_KEYS = (
    "market", "market_id", "specifier", "outcome", "odds",
    "market_family", "bookAs", "raw_prob", "implied_prob", "raw_edge",
    "value_edge", "confidence", "combined_score", "score_breakdown",
    "rationale", "decision_reason", "evaluated_families",
    "gate_labels", "ranking_penalty_pts", "combined_score_labelled",
    "slip_eligible", "verifier_swap_id", "verifier_pass_id",
    "verifier_swap_trigger", "verifier_probability", "verifier_edge",
    "verifier_combined_score", "verifier_label",
)


def _delta_block(new_block, old_block, p_mm_new=None, p_mm_old=None,
                 ev_mm_new=None, ev_mm_old=None):
    """The §7.1 delta block: new minus old, per field. Probabilities are
    fractions on both sides (see _original_block)."""
    block = {
        "d_probability": _round_or_none(_diff(new_block.get("probability"), old_block.get("probability"))),
        "d_edge": _round_or_none(_diff(new_block.get("edge"), old_block.get("edge"))),
        "d_confidence": _round_or_none(_diff(new_block.get("confidence"), old_block.get("confidence"))),
        "d_combined_score": _round_or_none(_diff(new_block.get("combined_score"), old_block.get("combined_score"))),
        "d_odds": _round_or_none(_diff(new_block.get("odds"), old_block.get("odds"))),
        "d_p_mm": _round_or_none(_diff(p_mm_new, p_mm_old)),
        "d_ev_mm": _round_or_none(_diff(ev_mm_new, ev_mm_old)),
    }
    # v4 (NE1): the calibrated-edge delta, when both legs carry it.
    if (new_block.get("calibrated_edge") is not None
            and old_block.get("calibrated_edge") is not None):
        block["d_calibrated_edge"] = _round_or_none(
            _diff(new_block.get("calibrated_edge"),
                  old_block.get("calibrated_edge")))
    return block


def evaluate_candidates(verdict, leg, event, record, ctx, params, rederived,
                        require_improvement=True, require_lb=False):
    """All eligible swap targets for one fixture, ranked.

    require_improvement (default True, the merged verifier's rule):
    a target must improve on the original by >= swap_min_score_gain OR
    >= swap_min_pmm_gain — a lateral swap is forbidden. The Goal
    Verifier passes False: its clause (C) (NE32: the target's ĉ exceeds
    the selected market's ĉ by > 2 pts, pure win probability, no
    EV/price condition) is the improvement bar, and the old filter
    would wrongly exclude targets that clear (C) (a +5pt edge gain is
    only +1.5pts of combined score). All other eligibility checks
    (same fixture, P1 rules, live-bindable, never Under-direction, P2
    agreement-or-value-gate) still apply either way.

    Returns a list of candidate dicts (best first), each with market,
    market_id, specifier, outcome, odds, probability (re-derived),
    p_mm, ev_mm, combined_score (delta method), family, tie-break key.
    Eligibility (§6.2): same fixture (by construction — candidates come
    from this fixture's inventory), passes P1 rules (no Under, bookAs
    fields present), passes P2 (re-derived probability agrees with p_mm
    within mm_gap_max, or the disagreement is labelled and the target
    still clears the value gate on re-derived numbers), live-bindable,
    never Under-direction, improves by >= swap_min_score_gain OR
    >= swap_min_pmm_gain. NE31: the F-191 odds floor (1.25) and the
    floor_report parameter are removed entirely — no odds bound applies
    on either route. ``route`` names the margin the candidate cleared
    ("score" / "p_mm"), or "none" when it cleared neither.
    """
    from .goat_verifier_rederive import fit_p_mm  # local import: same package
    lam_h, lam_a, _fit_err, _devig_meta = fit_p_mm(event, params)
    devig_method = (params or {}).get("devig_method") or "power"
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    original_family = rederived.get("family")
    original_score = rederived.get("rederived_combined_score")
    if original_score is None:
        original_score = _num_or_none(verdict.get("combined_score"))
    original_p_mm = rederived.get("p_mm")
    original_prob = rederived.get("rederived_prob")
    if original_prob is not None:
        original_prob = original_prob / 100.0
    candidates = []
    for market in markets:
        if not isinstance(market, dict):
            continue
        market_id = market.get("id")
        name = market.get("name") or ""
        specifier = market.get("specifier") or ""
        outcomes = market.get("outcomes") or {}
        if not isinstance(outcomes, dict):
            continue
        for outcome, price in outcomes.items():
            odds = _num_or_none(price)
            if odds is None or odds <= 1.0:
                continue
            family = _family_for_market(name, outcome)
            if family is None:
                continue
            if is_under_direction(family, name, outcome):
                continue  # rule 17, absolute — never an Under target
            if _same_as_original(market_id, specifier, outcome, verdict, leg):
                continue
            prob, note = rederive_probability(
                family, name, outcome, specifier, event, record,
                ctx["league_means"], ctx["corner_mean"],
                verdict.get("home"), verdict.get("away"),
                devig_method=devig_method)
            if prob is None:
                continue
            # P2 on the candidate: re-derived probability must agree with
            # p_mm within mm_gap_max, or the target still clears the value
            # gate on re-derived numbers (labelled disagreement).
            p_mm = None
            if lam_h is not None:
                side = "away" if ("Away" in name or str(outcome).startswith("Away")) else "home"
                p_mm = p_mm_for_market(lam_h, lam_a, family, outcome, specifier, side)
            if p_mm is not None and abs(prob - p_mm) * 100 > params["mm_gap_max"] * 100:
                ev_mm = ev_at_p(p_mm, odds)
                if ev_mm is None or ev_mm < params["mm_ev_floor"]:
                    continue  # candidate fails P2 and the value gate
            # v4 (NE1) — combined score for the candidate (delta method,
            # shared with D4 — rederived_combined_score — so the two can
            # never diverge). The candidate's probability is re-derived
            # from raw inputs; the delta is against the ORIGINAL leg's
            # recorded numbers, so a candidate that merely restates the
            # original scores ~0 gain and is not a swap.
            #
            # Defect 2 fix: the candidate's raw edge is judged on the
            # MARGIN-REMOVED implied probability of its own market —
            # the old code used (prob * odds - 1), i.e. raw 1/odds.
            # Defect 4 fix: the Edge component is the CALIBRATED edge
            # (band-discounted confidence - margin-removed implied),
            # and for refund markets (DNB/DC) the EV edge with the
            # band-discounted win probability (rule 25).
            imp_mr = gs.margin_removed_implied_for_market(market, outcome)
            if imp_mr is None:
                continue  # no margin-removed basis — cannot gate/score it
            imp_pct = imp_mr * 100
            gap = gs.band_gap(imp_pct)
            if family == "draw_no_bet":
                live_1x2 = devig_1x2(find_1x2(event) or {},
                                     method=devig_method)
                if not live_1x2:
                    continue
                side = "Away" if str(outcome).startswith("Away") else "Home"
                p_win = live_1x2["Home" if side == "Home" else "Away"]
                p_draw = live_1x2["Draw"]
                # NE28 (F3): the candidate's confidence is built from
                # the RE-DERIVED probability `prob` — the push-adjusted
                # win probability p_win/(1-p_draw) that
                # rederive_probability returns for DNB — never from
                # P(not lose) = p_win + p_draw, which the old line
                # used and which overstated every DNB candidate's
                # confidence by the draw probability.
                # F-247 (9 Dec 2026): clip to [0, 100] — a confidence
                # IS a probability; the F7 fitted bands carry negative
                # discounts at 70%+ (-3.8), so prob*100 - gap can exceed
                # 100. The correction saturates at 100. Same clip as
                # goat_scoring.confidence_from_raw.
                cand_conf = min(100.0, max(0.0, prob * 100 - gap))
                cand_edge = gs.ev_edge(p_win, odds,
                                       gs.fair_dnb_odds(p_win, p_draw))
                cand_cal = gs.calibrated_ev_edge(p_win, odds, gap,
                                                 p_draw=p_draw, kind="dnb")
            elif family == "double_chance":
                # rederive_probability returns P(DC outcome) itself.
                # F-247: clip to [0, 100] (see DNB branch above).
                cand_conf = min(100.0, max(0.0, prob * 100 - gap))
                cand_edge = gs.ev_edge(prob, odds, gs.fair_dc_odds(prob))
                cand_cal = gs.calibrated_ev_edge(prob, odds, gap, kind="dc")
            else:
                # F-247: clip to [0, 100] (see DNB branch above).
                cand_conf = min(100.0, max(0.0, (prob * 100 - gap
                             - (gs.CORNER_DISCOUNT if family == "corners" else 0.0))))
                cand_edge = gs.raw_edge(prob * 100, imp_pct)
                cand_cal = gs.calibrated_edge(cand_conf, imp_pct)
            rec_prob = rederived.get("recorded_prob")
            rec_edge = rederived.get("recorded_edge")
            rec_cal = _recorded_calibrated_edge(verdict, original_family)
            base_score = _num_or_none(verdict.get("combined_score"))
            if base_score is None:
                continue
            if rec_cal is None:
                # Pre-v4 board (no confidence / p_win / p_draw to
                # calibrate from): the delta falls back to raw edges
                # on both sides — the candidate side is already the
                # v4 raw edge (margin-removed basis).
                cand_score = rederived_combined_score(
                    base_score, rec_edge, (rec_prob / 100.0 if rec_prob is not None else None),
                    cand_edge, prob, family)
            else:
                cand_score = rederived_combined_score(
                    base_score, rec_cal, (rec_prob / 100.0 if rec_prob is not None else None),
                    cand_cal, prob, family)
            # Improvement margin (§6.2(6)): >= 2 pts combined, or >= 4 pp
            # p_mm. A lateral swap is forbidden.
            # require_improvement=False (Goal Verifier): the margin
            # filter is skipped — clause (C) is the improvement bar
            # there. NE31: no odds floor applies on either route.
            score_gain = cand_score - (original_score if original_score is not None else base_score)
            pmm_gain = ((p_mm - original_p_mm) * 100
                        if (p_mm is not None and original_p_mm is not None) else None)
            score_clears = score_gain >= params["swap_min_score_gain"]
            pmm_clears = (pmm_gain is not None
                          and pmm_gain >= params["swap_min_pmm_gain"] * 100)
            improves = True
            if require_improvement:
                improves = score_clears or pmm_clears
            if not improves:
                continue
            # Audit live (14 Dec 2026, R23): an edge-justified swap
            # (S1/S2, require_lb=True from decide_swap) only when the
            # target's EV lower bound > 0. S4/S5 compliance swaps and
            # the Goal Verifier clause-(C) path do not pass
            # require_lb: their justification is not an edge claim.
            # Kill switch GOAT_AUDIT_VERIFIER_LB=0.
            cand_ev_lb = ev_lower_bound(prob, odds, imp_mr)
            if (require_lb and _verifier_lb_enabled()
                    and not (cand_ev_lb is not None and cand_ev_lb > 0)):
                continue
            sources = _num_or_none(verdict.get("sources_checked")) or 0
            # P1 evidence kind: a candidate whose probability comes from
            # the live 1X2 itself rests on the market (the benchmark), not
            # on a competing model; every other family rests on a
            # statistical derivation (Poisson lambdas / halves blend) and
            # is "model" evidence, gated by the pool weight (P1).
            evidence_kind = "market" if family in ("1x2", "draw_no_bet", "double_chance") else "model"
            candidates.append({
                "market": name, "market_id": str(market_id),
                "specifier": specifier, "outcome": outcome, "odds": odds,
                "probability": round(prob, 4),
                "p_mm": (round(p_mm, 4) if p_mm is not None else None),
                "ev_mm": (round(ev_at_p(p_mm, odds), 4) if p_mm is not None else None),
                "edge": round(cand_edge, 1),
                # v4 (NE1): confidence is the band-discounted confidence
                # (the old code recorded the raw re-derived probability),
                # and the calibrated edge travels with the candidate so
                # the apply path can rebuild the Edge component from it.
                # implied_prob is the candidate market's margin-removed
                # implied probability (defect 2: the old apply path set
                # it equal to raw_prob).
                "confidence": (round(cand_conf, 1)),
                "calibrated_edge": round(cand_cal, 1),
                "implied_prob": round(imp_pct, 1),
                "combined_score": round(cand_score, 1),
                "ev_lb": cand_ev_lb,
                "family": family,
                "evidence_kind": evidence_kind,
                "tie_break": (
                    0 if family == original_family else 1,
                    -(prob * 100),
                    odds,
                    -sources,
                    "%s|%s|%s" % (market_id, specifier, outcome),
                ),
                "score_gain": round(score_gain, 1),
                "pmm_gain_pp": (round(pmm_gain, 1) if pmm_gain is not None else None),
            })
    candidates.sort(key=lambda c: c["tie_break"])
    return candidates


def _num_or_none(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# NE31 (2 Dec 2026, Peter: remove ALL odds bounds): the F-191 floor
# lived here — SWAP_MIN_ODDS_DEFAULT = 1.25 and swap_min_odds(params),
# the single source of truth for the minimum swap-target odds (canonical
# source s6.min_odds, legacy alias swap_min_pmm_odds, clamped to >= 1.25).
# Both are REMOVED ENTIRELY; no minimum odds applies to a swap target
# on any route. The S6 screen's other parameters (threshold, min_books,
# mode) are untouched.


def _same_as_original(market_id, specifier, outcome, verdict, leg):
    orig_id = verdict.get("market_id")
    if orig_id is None and isinstance(leg, dict):
        orig_id = leg.get("market_id")
    if orig_id is None:
        # No market_id recorded: same market = same name family + outcome.
        return False
    orig_spec = verdict.get("specifier")
    if orig_spec is None and isinstance(leg, dict):
        orig_spec = leg.get("specifier")
    return (str(market_id) == str(orig_id)
            and str(specifier or "") == str(orig_spec or "")
            and str(outcome) == str(verdict.get("outcome")))


def _family_for_market(name, outcome):
    from .goat_verifier_rederive import infer_family
    return infer_family(name, outcome)


def decide_swap(verdict, leg, event, record, ctx, params, rederived,
                date, run_id, seq, verifier_version, timestamp,
                pool_weights=None):
    """Decide the repair for one MISMATCH leg. Returns (action, record):
    action is 'swap', 'correct', 'label', or 'keep'; record is the
    difference-log entry (or None for 'keep'). The trigger is named on
    every record. A swap is returned only when an eligible target exists
    AND the trigger conditions hold; otherwise the leg is corrected (same
    market, numbers only) or labelled.

    P1 pool-weight gate (Pitcan 2026): a swap whose evidence rests on a
    model (S1's p_mm; S2/S3 targets whose probability comes from a
    statistical derivation) must have pool weight w > 0 against the
    de-vigged fair price for that family, with the 95% CI excluding 0.
    When w is known ≈ 0 the swap is downgraded to a label
    (POOL_WEIGHT_BLOCKED); when w is unknown (no scored population yet)
    the swap proceeds flagged pool_weight_unverified. S4 (market gone)
    and S5 (rule compliance) are exempt — their justification is the live
    inventory / the rulebook, not a model's edge claim. pool_weights is
    the loaded pool_weights.json dict (or None when absent).
    """
    checks = rederived.get("checks", {})
    original = _original_block(verdict, leg, rederived)
    evidence = {
        "p_mm_original": rederived.get("p_mm"),
        "p_mm_swapped": None,
        "ev_mm_original": rederived.get("ev_mm"),
        "ev_mm_swapped": None,
        "web_fact_confirmed": rederived.get("web_fact_confirmed", False),
        "sources_checked": _num_or_none(verdict.get("sources_checked")) or 0,
    }
    base = {
        "swap_id": "V-%s-%03d" % (date.replace("-", ""), seq),
        "date": date, "run_id": run_id,
        "event_id": verdict.get("eventId"),
        "fixture": rederived.get("fixture"),
        "league": verdict.get("league"),
        "slips_affected": [rederived.get("slip")] if rederived.get("slip") else [],
        "original": original,
        "evidence": evidence,
        "verifier_version": verifier_version,
        "params_version": params.get("version", "?"),
        "timestamp": timestamp,
    }
    disagree = sorted(code for code, c in checks.items() if c.get("status") == "DISAGREE")

    # S5 — rule violation P2 found (Under-direction, phantom/duplicate is
    # a hard failure handled by the orchestrator, not a swap).
    if is_under_direction(rederived.get("family"), verdict.get("market"), verdict.get("outcome")):
        candidates = evaluate_candidates(verdict, leg, event, record, ctx, params, rederived)
        if candidates:
            return _make_swap(base, candidates[0], "S5",
                              "Under-direction selection (rule 17) — swapped to a compliant market",
                              evidence, verdict)
        rec = dict(base, kind="label", trigger="S5",
                   reason="Under-direction selection (rule 17) and no compliant market exists "
                          "in the fixture — ships labelled VERIFIER_FLAG",
                   label="VERIFIER_FLAG")
        return "label", rec

    # S4 — market gone at live check.
    if checks.get("D7", {}).get("status") == "DISAGREE" and \
            "live inventory" in checks["D7"].get("detail", ""):
        candidates = evaluate_candidates(verdict, leg, event, record, ctx, params, rederived)
        if candidates:
            return _make_swap(base, candidates[0], "S4",
                              "market absent from the live inventory — swapped to a live-bindable market",
                              evidence, verdict)
        rec = dict(base, kind="label", trigger="S4",
                   reason="market gone at live check and no live-bindable alternative exists — "
                          "leg stays in the verdicts, dropped from the slip with BOOK_AS_NOT_OFFERED",
                   label="BOOK_AS_NOT_OFFERED")
        return "label", rec

    # S1 — model-unproven edge: D5 gap + no web fact + D6 ev_mm < floor.
    d5 = checks.get("D5", {})
    d6 = checks.get("D6", {})
    if d5.get("status") == "DISAGREE" and d6.get("status") == "DISAGREE" \
            and not rederived.get("web_fact_confirmed"):
        # Audit live R23: edge-justified swap only on EV lower bound > 0.
        candidates = evaluate_candidates(verdict, leg, event, record, ctx, params, rederived,
                                         require_lb=True)
        if candidates:
            action, rec = _make_swap(base, candidates[0], "S1",
                                     "D5 p_mm gap %s pp with no confirmed web fact; D6 ev_mm %s%% — "
                                     "model-unproven edge" % (d5.get("gap_pp"), d6.get("ev_mm")),
                                     evidence, verdict)
            return _apply_pool_gate(action, rec, "S1", candidates[0], pool_weights, params, base)
        rec = dict(base, kind="label", trigger="S1",
                   reason="model-unproven edge (D5/D6) but no eligible swap target — ships labelled",
                   label="EDGE_UNPROVEN_BY_MODEL")
        return "label", rec
    if d5.get("status") == "DISAGREE" and rederived.get("web_fact_confirmed"):
        # OD8: D5 disagreement WITH a confirmed two-domain web fact ships
        # labelled, not swapped. The model is a check, not a veto.
        rec = dict(base, kind="label", trigger="S1",
                   reason="D5 p_mm gap %s pp WITH a confirmed two-domain web fact — "
                          "labelled EDGE_UNPROVEN_BY_MODEL, not swapped (OD8)" % d5.get("gap_pp"),
                   label="EDGE_UNPROVEN_BY_MODEL")
        return "label", rec

    # S2 — re-derived arithmetic contradicts the pick and supports a
    # different market with a higher re-derived combined score by >= 2.
    if any(code in disagree for code in ("D1", "D2", "D3", "D4")):
        # Audit live R23: edge-justified swap only on EV lower bound > 0.
        candidates = evaluate_candidates(verdict, leg, event, record, ctx, params, rederived,
                                         require_lb=True)
        if candidates:
            action, rec = _make_swap(base, candidates[0], "S2",
                                     "re-derived arithmetic (%s) supports a different market by >= 2 pts"
                                     % ", ".join(c for c in disagree if c in ("D1", "D2", "D3", "D4")),
                                     evidence, verdict)
            return _apply_pool_gate(action, rec, "S2", candidates[0], pool_weights, params, base)
        # Same market, corrected numbers (a correction, not a swap).
        corrected = _corrected_block(verdict, leg, rederived, event=event)
        if corrected is not None:
            fields = _corrected_fields(verdict, rederived)
            # A correction record MUST carry the §7.1 delta block (same
            # market, so odds/p_mm/ev_mm deltas are null/zero) — an
            # earlier version omitted it and the log failed its own
            # schema self-check (VERIFIER_LOG_INVALID).
            rec = dict(base, kind="correction", trigger="S2",
                       reason="re-derived arithmetic (%s) supports the SAME market — "
                              "numbers corrected, market unchanged"
                              % ", ".join(c for c in disagree if c in ("D1", "D2", "D3", "D4")),
                       corrected=corrected, fields_corrected=fields,
                       delta=_delta_block(corrected, base["original"]))
            return "correct", rec

    # NE31: the S3 low-variance-breach branch is REMOVED ENTIRELY with
    # the D11 check it fired on (rule-19 odds ceiling + 65% bar are
    # gone, so D11 never disagrees and no leg moves off a low-variance
    # slip). The LOWVAR_OFF_SLIP label is gone with it.

    # S6 — Kaunitz consensus-outlier screen (P8, OD12). Fires ONLY when
    # no defect trigger (S1–S5) produced a swap: it is an opportunistic
    # upgrade, not a defect repair. The screen needs a consensus file
    # (ctx["consensus"]); without one it returns None and the leg
    # falls through to the label path unchanged.
    try:
        from .goat_verifier_p8 import try_s6_swap  # local import: same package
        s6 = try_s6_swap(verdict, leg, event, record, ctx, params,
                         rederived, base)
    except Exception as exc:
        print("goat_verifier_swap: S6 evaluation error on %s (%s: %s) — skipping S6"
              % (verdict.get("eventId"), type(exc).__name__, exc))
        # RT-3: record the failure on the rederived result so the
        # orchestrator can count s6_errors in the verdict block —
        # otherwise a systematic S6 failure is indistinguishable in
        # the verdict file from "S6 evaluated and found nothing".
        rederived["s6_error"] = "%s: %s" % (type(exc).__name__, exc)
        s6 = None
    if s6 is not None:
        return s6

    # No swap trigger fired: label the disagreement and ship as-is.
    label = "METHOD_DISAGREEMENT"
    if checks.get("D10", {}).get("status") == "DISAGREE":
        label = "EDGE_UNPROVEN"
    rec = dict(base, kind="label", trigger="NONE",
               reason="P2 disagrees on %s; no swap trigger applies — ships labelled %s"
                      % (", ".join(disagree) if disagree else "no check", label),
               label=label)
    return "label", rec


def _apply_pool_gate(action, rec, trigger, target, pool_weights, params, base):
    """P1 pool-weight gate on one proposed swap (S1/S2/S3 only).

    Returns (action, record), possibly downgrading a swap to a label.
    - S1 evidence is the p_mm model: family key "p_mm".
    - S2/S3 evidence is the target's derivation: "market" targets (live
      1X2 families) are exempt — they rest on the market, not a model;
      "model" targets consult the target family's weight entry.
    - blocked (w == 0 or CI includes 0, n >= min_n) -> the swap is
      downgraded to a POOL_WEIGHT_BLOCKED label; the original ships.
    - unknown (no scored population) -> the swap proceeds, flagged
      pool_weight_unverified on the record.
    - pass -> the swap proceeds with the weight recorded.
    """
    if action != "swap" or rec is None:
        return action, rec
    from .goat_verifier_poolweight import pool_weight_status
    min_n = ((params or {}).get("pool_weight") or {}).get("min_n", 300)
    if trigger == "S1":
        family_key = "p_mm"
    elif (target or {}).get("evidence_kind") == "market":
        rec["pool_weight_status"] = "not_applicable"
        rec["pool_weight_detail"] = ("swap target rests on the live 1X2 market itself, "
                                     "not on a competing model (P1 does not apply)")
        return action, rec
    else:
        family_key = (target or {}).get("family") or "unknown"
    status, detail, w = pool_weight_status(pool_weights, family_key, min_n=min_n)
    rec["pool_weight_status"] = status
    rec["pool_weight_detail"] = detail
    rec["pool_weight_w"] = w
    if status == "blocked":
        label_rec = dict(base, kind="label", trigger=trigger,
                         reason=("pool-weight gate (P1): %s — the model-backed swap is "
                                 "downgraded to a label; the original ships" % detail),
                         label="POOL_WEIGHT_BLOCKED",
                         pool_weight_status="blocked",
                         pool_weight_detail=detail,
                         pool_weight_w=w)
        return "label", label_rec
    if status == "unknown":
        rec["pool_weight_unverified"] = True
    return action, rec


def make_swap_record(base, target, trigger, reason, evidence, verdict):
    """Public wrapper for _make_swap: the swap-record constructor for
    cross-module callers (P8's try_s6_swap). _make_swap stays the
    internal name used by S1–S5; new callers use this one."""
    return _make_swap(base, target, trigger, reason, evidence, verdict)


def _make_swap(base, target, trigger, reason, evidence, verdict):
    original = base["original"]
    swapped = _leg_block(target["market"], target["market_id"], target["specifier"],
                         target["outcome"], target["odds"], target["probability"],
                         target["edge"], target["confidence"], target["combined_score"],
                         calibrated_edge=target.get("calibrated_edge"),
                         implied_prob=target.get("implied_prob"),
                         family=target.get("family"),
                         ev_lb=target.get("ev_lb"))
    ev = dict(evidence)
    ev["p_mm_swapped"] = target["p_mm"]
    ev["ev_mm_swapped"] = target["ev_mm"]
    ev["ev_lb_swapped"] = target.get("ev_lb")
    delta = _delta_block(swapped, original,
                         p_mm_new=target["p_mm"], p_mm_old=ev["p_mm_original"],
                         ev_mm_new=target["ev_mm"], ev_mm_old=ev["ev_mm_original"])
    # NE32: the Goal Verifier's clause (C) is a ĉ-gain; the winning
    # target carries it as "chat_gain" (see goal_verifier.
    # decide_goal_action). Report it as d_chat so the verifier agent
    # can re-check clause (C) from the record. Merged-verifier targets
    # carry no chat_gain and get no d_chat (their margin is score/p_mm).
    if target.get("chat_gain") is not None:
        delta["d_chat"] = _round_or_none(target.get("chat_gain"))
    rec = dict(base, kind="swap", trigger=trigger, reason=reason,
               swapped=swapped, delta=delta, evidence=ev,
               tie_break=("same family: %s; confidence: %s; odds: %s; chosen on score gain %s pts / p_mm gain %s pp"
                          % ("yes" if target["family"] == _family_for_market(
                              verdict.get("market") or "", verdict.get("outcome") or "") else "no",
                             target["confidence"], target["odds"],
                             target["score_gain"], target["pmm_gain_pp"])))
    return "swap", rec


def _diff(new, old):
    if new is None or old is None:
        return None
    try:
        return float(new) - float(old)
    except (TypeError, ValueError):
        return None


def _round_or_none(value):
    return None if value is None else round(value, 4)


def _corrected_block(verdict, leg, rederived, event=None):
    """Same market, re-derived numbers (a correction, not a swap)."""
    if rederived.get("rederived_prob") is None:
        return None
    market_id = verdict.get("market_id")
    if market_id is None and isinstance(leg, dict):
        market_id = leg.get("market_id")
    edge = rederived.get("rederived_edge")
    if edge is None and rederived.get("rederived_prob") is not None and verdict.get("odds") is not None:
        # v4 (NE1): the fallback edge is judged on the margin-removed
        # implied probability from the live inventory when it is
        # available; only when the market cannot be found does it
        # fall back to raw 1/odds (pre-v4 behaviour).
        imp_mr = None
        if event is not None:
            outcome = verdict.get("outcome") or (leg or {}).get("outcome")
            specifier = verdict.get("specifier") or (leg or {}).get("specifier")
            market = find_market(event, market_id, specifier, outcome)
            if market is not None:
                imp_mr = gs.margin_removed_implied_for_market(market, outcome)
        if imp_mr is not None:
            edge = gs.raw_edge(rederived["rederived_prob"], imp_mr * 100)
        else:
            edge = (rederived["rederived_prob"] / 100.0 * float(verdict["odds"]) - 1.0) * 100
    return _leg_block(
        verdict.get("market") or "", market_id if market_id is not None else "",
        verdict.get("specifier"), verdict.get("outcome"), verdict.get("odds"),
        round(rederived["rederived_prob"] / 100.0, 4),
        (round(edge, 1) if edge is not None else None),
        rederived.get("rederived_combined_score") if rederived.get("rederived_combined_score") is not None
        else verdict.get("confidence"),
        rederived.get("rederived_combined_score") if rederived.get("rederived_combined_score") is not None
        else verdict.get("combined_score"),
        family=verdict.get("market_family"))


def _corrected_fields(verdict, rederived):
    fields = []
    if rederived.get("rederived_prob") is not None:
        fields.append("probability")
    if rederived.get("rederived_edge") is not None:
        fields.append("edge")
    if rederived.get("rederived_combined_score") is not None:
        fields.append("combined_score")
    return fields or ["probability"]
