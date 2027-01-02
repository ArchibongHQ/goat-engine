#!/usr/bin/env python3
"""board_gate.py — Batch A selection gate (board audit, 11 Dec 2026, F-310).

Runs at merge time, after the story binding and normalisation settle the
final pick and before verdicts.json is written (merge_main.py), again
immediately after the engine self-check promotes its swapped board
(engine_selfcheck.py --promote and the regen driver, F-322 — swaps must
never reintroduce a gated pick), and as a structural check in
validate_board.py. It stops four classes of pick that
shipped on the 11 Dec 2026 boards:

1. Confidence floor: a selection under 40% confidence does not ship as a
   board selection. The gate first falls through to the next story-aligned
   candidate at >= 40% with positive calibrated (value) edge; failing that
   the pick is recorded on the labelled longshot_watch list (never a slip
   leg: the verdict becomes NO_BET) instead of shipping.
2. Story agreement: a pick against a strong preview/model lean to the
   other side cannot ship without a written, data-backed reason in
   ``story_override_reason`` (non-empty and carrying a number).
3. Edge sanity cap: a claimed raw edge above 25 points is treated as a
   maths error, quarantined (recorded in the report and on the verdict),
   never shipped.
4. Negative value edge never ships (hard gate).
5. Short-odds fall-through preference (D-63 C1): a selection at odds
   <= 1.10 swaps to the next story-aligned candidate only when that
   candidate is priced above 1.10 with positive value edge and
   confidence >= 40. This is a preference, never a floor: with no such
   candidate the short pick ships unchanged (the <=1.10 band was the
   best-ROI band in the C1 audit, and favourite-longshot research says
   favourites are the least badly priced side; the preference only
   stops the ranking collapsing onto the shortest line when a
   story-aligned alternative with value exists). Violation
   fall-throughs likewise prefer candidates above 1.10 when available.
   Early-pass picks already booked are never rewritten by it.

Every NO_BET leaves with a written reason carrying numbers (data score,
markets offered, best edge found, the rule that stopped it) and one of
five buckets: no_data, no_value, story_value_conflict, kicked_off,
nonsenior_thin. (A below-floor longshot is labelled longshot_watch, its
own list, not a sixth judgement bucket.) Reserve sides (trailing 2 / II /
III / B / Reserves in a team name) are reclassified out of Senior.
Equal home/away lambdas (the model knows nothing) are flagged
data-void, never silently priced. Reason text is reconciled with the
shipped market/outcome; NO_BET records carry no market/confidence.

Parameters: the 40% floor and 25-point cap are the approved Batch A
values. Favourite-longshot research (longshots are systematically the
worst-priced outcomes; margin is loaded onto them) supports a floor well
above the old implied-30% slip-anchor line, and estimation-error research
(a few points of probability error erases a typical edge; shrinkage of
estimated probabilities) supports treating a >25-point claimed raw edge
as an error, not value. See the PR description for sources.
"""
import copy
import json
import os
from datetime import datetime, timedelta, timezone
try:
    import story_gate
except ImportError:
    story_gate = None
try:
    import data_honesty
except ImportError:  # pragma: no cover - sibling in live tree
    data_honesty = None
try:
    import coherence_gate
except Exception:  # pragma: no cover
    coherence_gate = None
try:
    import gate_shadow
except Exception:  # pragma: no cover
    gate_shadow = None
import re
import sys

from market_register import display_market_name as _display_market_name  # noqa: E402
from market_register import is_gg_no, is_under_direction as _shared_is_under_direction  # noqa: E402

CONFIDENCE_FLOOR = 40.0
RAW_EDGE_CAP = 25.0  # legacy maths-error cap, kept for callers
# F-351: quarantine label fires on any claimed raw edge above 10
# (8 audit picks, 1 labelled under the old 25-point label line;
# the ranking haircut already used 10).
RAW_EDGE_QUARANTINE_PTS = 10.0
SHORT_ODDS_THRESHOLD = 1.10
BUCKETS = ("no_data", "no_value", "story_value_conflict", "kicked_off",
           "nonsenior_thin")

_RESERVE_RE = re.compile(r"(?:\s(?:2|3|II|III|B|Reserves?))$",
                         re.IGNORECASE)
_STALE_RE = re.compile(r"[^.]*scores below the selected market[^.]*\.?",
                       re.IGNORECASE)
_SELECTED_RE = re.compile(r"Selected:.*?(?:\.(?=\s|$)|$)")


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def _canonical_family(market, outcome):
    """Family the shipped market itself proves, or None.

    Oracle market registry discipline: family is a function of
    market identity, never a leftover stamp from a different pick.
    Reuse the one GOAT inference the Arbiter already trusts. A
    market with no canonical family returns None and no family is
    invented for it.
    """
    try:
        import goat_merge
        return goat_merge._infer_family(market, outcome)
    except Exception:
        return None


def is_reserve_team(name):
    """True for reserve-side team names: trailing 2/3/II/III/B/Reserves."""
    return bool(name) and bool(_RESERVE_RE.search(str(name).strip()))


_YOUTH_AGE_RE = re.compile(r"\bu-?(1[5-9]|2[0-3])\b", re.IGNORECASE)
_YOUTH_WORD_RE = re.compile(
    r"\b(juvenil|juvenile|youth|junior|academy)\b", re.IGNORECASE)


def classify_level(league, home="", away=""):
    """Fixture level from competition/team names (F-351).

    U17-U23 / Juvenil / Junior / Youth competitions are youth,
    never Senior (the U19 Division de Honor Juvenil fixture was
    levelled Senior). Age markers count in league or team names;
    youth words count in the league name only, so a senior club
    whose name contains Juniors stays Senior."""
    league = league or ""
    text = " ".join([league, home or "", away or ""])
    m = _YOUTH_AGE_RE.search(text)
    if m:
        return "U%s" % m.group(1)
    if _YOUTH_WORD_RE.search(league):
        return "Youth"
    low = league.lower()
    if "women" in low or "female" in low or "ladies" in low:
        return "Women's"
    if is_reserve_team(home) or is_reserve_team(away):
        return "Reserve"
    return "Senior"


def data_score(v):
    bd = v.get("score_breakdown") or {}
    return _num(bd.get("data")) if isinstance(bd, dict) else None


def _d42_true(v):
    """One D-42 definition for the gate and the validator.

    True only when the fixture class is non-senior and its data
    score is thin, judged by goat_merge, the same definition the
    validator hard gate uses. 22 Dec 2026 a stale thin code on a
    data rich fixture kept it gated and failed validation, while
    a development fixture labelled Senior was judged two ways.
    """
    try:
        import goat_merge
        cls, _why = goat_merge.d42_classify(v)
        return cls != "senior" and goat_merge.d42_is_thin(v)
    except Exception:
        data = data_score(v)
        thin = bool(v.get("thin_data")) or (
            data is not None and data < 40)
        return (v.get("level") or "Senior") != "Senior" and thin


def markets_offered(v, event=None):
    for src in (v, event or {}):
        for key in ("markets_offered", "market_count", "markets_count",
                    "marketCount_listing"):
            n = _num(src.get(key))
            if n is not None:
                return int(n)
        odds = src.get("odds") or {}
        if isinstance(odds, dict):
            n = _num(odds.get("market_count"))
            if n is not None:
                return int(n)
            if isinstance(odds.get("markets"), list) and odds["markets"]:
                return len(odds["markets"])
        inv = src.get("markets") or src.get("inventory")
        if isinstance(inv, (list, dict)) and inv:
            return len(inv)
    fams = v.get("evaluated_families") or {}
    return len(fams) if isinstance(fams, dict) else 0


def equal_lambda(v, cand_record=None):
    """(flag, (lh, la)) — model lambdas equal: the model knows nothing."""
    pairs = []
    model = (cand_record or {}).get("model") or {}
    if isinstance(model, dict):
        pairs.append((_num(model.get("lh")), _num(model.get("la"))))
    # Owner H: early verdicts record lh/la on the verdict itself.
    pairs.append((_num(v.get("lh")), _num(v.get("la"))))
    pairs.append((_num(v.get("lambda_home")), _num(v.get("lambda_away"))))
    xg = v.get("xg") or {}
    if isinstance(xg, dict):
        pairs.append((_num(xg.get("home")), _num(xg.get("away"))))
    m = re.search(r"lambda H (\d+(?:\.\d+)?) / A (\d+(?:\.\d+)?)",
                  v.get("rationale") or "")
    if m:
        pairs.append((float(m.group(1)), float(m.group(2))))
    for lh, la in pairs:
        if lh is not None and la is not None and abs(lh - la) <= 0.01:
            return True, (lh, la)
    return False, None


def _side_of(outcome):
    o = (outcome or "").lower()
    if "home" in o:
        return "home"
    if "away" in o:
        return "away"
    if "draw" in o:
        return "draw"
    return None


def story_against(v):
    """True when previews/model strongly favour the other side."""
    # F-351: unaligned (family-only) is its own label; "against"
    # is reserved for an opposite-side pick vs the story side.
    _sp = v.get("story_pick") or {}
    if story_gate is not None and _sp.get("outcome") and \
            not story_gate.same_side(_sp.get("outcome"),
                                     v.get("outcome")):
        return True
    lean = _side_of(v.get("preview_majority") or v.get("previews_lean")
                    or v.get("story_lean") or "")
    side = _side_of(v.get("outcome"))
    if lean and side and lean != side:
        return True
    # Preview majority recorded in the rationale (Cluj case: "away
    # majority 3-1-1" while the shipped pick was 1X2 Home).
    m = re.search(r"\b(home|away) majority\b", v.get("rationale") or "",
                  re.IGNORECASE)
    if m and side in ("home", "away") and m.group(1).lower() != side:
        return True
    # Model strong other side: lambda gap >= 0.75 goals against the
    # picked side on a result market. (p_win is the picked side's win
    # probability, not the home probability, so it cannot be used here.)
    fam = (v.get("market_family") or "").lower()
    if fam in ("1x2", "draw_no_bet", "double_chance") \
            and side in ("home", "away"):
        txt = v.get("rationale") or ""
        m = re.search(r"lambda H (\d+(?:\.\d+)?) / A (\d+(?:\.\d+)?)", txt) or \
            re.search(r"\u03bb\s*(\d+(?:\.\d+)?)\s*[-\u2013]\s*(\d+(?:\.\d+)?)", txt)
        if m:
            lh, la = float(m.group(1)), float(m.group(2))
            gap = (la - lh) if side == "home" else (lh - la)
            if gap >= 0.75:
                return True
    return False


def has_override_reason(v):
    txt = (v.get("story_override_reason")
           or v.get("against_story_reason") or "").strip()
    return bool(txt) and bool(re.search(r"\d", txt))


def selection_violations(v):
    """Gate violations on a SELECTION verdict, in gate order."""
    out = []
    claimed = coherence_gate.claimed_raw_edge(v) \
        if coherence_gate is not None else _num(v.get("raw_edge"))
    if claimed is not None and claimed > RAW_EDGE_QUARANTINE_PTS:
        out.append("raw_edge_quarantine")
    val = _num(v.get("value_edge"))
    if val is not None and val <= 0:
        out.append("negative_value_edge")
    conf = _num(v.get("confidence"))
    if conf is None or conf < CONFIDENCE_FLOOR:
        out.append("below_confidence_floor")
    if story_against(v) and not has_override_reason(v):
        out.append("story_against_without_reason")
    # Corners flag OFF: a corners verdict is shadow only, never a
    # plain selection (15 Dec 2026: one corners SELECTION shipped on
    # the board while slips excluded corners). The gate replaces it
    # where a non-corners market exists; where none exists this
    # label plus corners_shadow is the only permitted form.
    if _is_corners_candidate({"family": v.get("market_family"),
                              "market": v.get("market")}) \
            and not _corners_flag_on():
        out.append("corners_flag_off_shadow")
    if data_honesty is not None and "data_score_published" in v:
        for viol in data_honesty.honesty_violations(v):
            if viol == "story_disagrees_unaligned":
                # F-351: covered by the story_unaligned label from
                # story_gate; not a second story-against penalty.
                pass
            elif viol not in out:
                out.append(viol)
    # F-326 coherence: one calibrated basis; uplift/raw<=0/negative
    # EV/evidence-delta>10/odds-implied-only never ship.
    if coherence_gate is not None:
        for viol in coherence_gate.coherence_violations(v):
            if viol not in out:
                out.append(viol)
    # F-349 consolidation: story alignment is a gate label, so an
    # unaligned pick can never be slip-eligible (validator R29).
    gv=v.get("goal_verifier")
    if isinstance(gv, dict):
        # F-351 C-plus verifier labels (mirror slip_builder
        # .verifier_labels): M1, KEEP_LABELLED, weak/absent audits
        # and swap-target audits label + penalty-rank, never block.
        # An absent verifier block is not labelled here: this gate
        # also runs before the verifier; slip_builder labels the
        # missing block at slip-build time, after the verifier.
        trig=str(gv.get("trigger") or (gv.get("reason") or "").split(":")[0]).strip()
        if trig=="M1":
            out.append("m1_hard_trigger")
        elif gv.get("action")=="KEEP_LABELLED":
            out.append("verifier_labelled")
        _audit_labels={"NOT_SUPPORTED":"not_supported",
                       "WEAKLY_SUPPORTED":"weakly_supported",
                       "UNVERIFIABLE":"unverifiable"}
        # The audit bound to the shipped pick governs the label,
        # whatever the verifier action was. A reverted swap ships
        # the swap target pick under KEEP_LABELLED: reading the
        # stale evidence audit there labelled the board
        # audit_unverifiable while gate_labels carried the bound
        # audit_weakly_supported, an unlabelled violation that
        # withheld the 23 Dec 2026 board at promotion.
        _bound_name, _bound_audit = (None, None)
        if coherence_gate is not None:
            try:
                _bound_name, _bound_audit = \
                    coherence_gate._bound_audit(v)
            except Exception:
                _bound_name, _bound_audit = (None, None)
        if _bound_audit is not None:
            _verdict = _bound_audit.get("accepted_verdict") \
                or _bound_audit.get("verdict")
            if _verdict in _audit_labels:
                _prefix = "swap_target_" \
                    if _bound_name == "swap_target_audit" \
                    and gv.get("action") == "SWAP" else "audit_"
                out.append(_prefix + _audit_labels[_verdict])
        elif gv.get("action")=="SWAP":
            _target=gv.get("swap_target_audit")
            if not isinstance(_target,dict):
                out.append("swap_no_target_audit")
            elif _target.get("verdict") in _audit_labels:
                out.append("swap_target_"+_audit_labels[_target["verdict"]])
        else:
            audit=(gv.get("evidence_audit") or {}).get("verdict")
            if audit in _audit_labels:
                out.append("audit_"+_audit_labels[audit])
    if story_gate is not None:
        _probe = dict(v); _probe["slip_eligible"] = True
        for viol in story_gate.violations(_probe):
            if viol == "story_disagrees_untruthful":
                # Truthfulness is repaired here, not a label: one
                # aligned definition for flag, label and R29 rate.
                v["story_exact_match"] = story_gate.exact_match(v)
                v["story_aligned_fallthrough"] = \
                    story_gate.aligned_fallthrough(v) \
                    and not v["story_exact_match"]
                v["story_disagrees"] = not story_gate.is_aligned(v)
            elif viol not in out:
                out.append(viol)
    return out


def stamp_missing_gate_labels(verdicts):
    """Stamp every current selection violation into gate_labels.

    The verifier writes its goal_verifier blocks after the merge-time
    gate has already labelled the board, so a promoted KEEP_LABELLED
    or M1 leg can carry pre-verifier labels that miss the verifier
    violations the validator derives from those blocks. On the
    24 Dec 2026 early board that gap failed the final validator with
    three unlabelled R27 violations on a board whose supported-only
    rebuild had already found zero eligible legs.

    This stamp is narrow on purpose. It only adds missing labels,
    collapses duplicates, and refreshes the ranking penalty from the
    final label count. It never changes the pick, the claim fields,
    the rationale, or slip eligibility, and a clean selection with
    no missing label is left byte for byte unchanged. Running it
    again adds nothing, so promotion and rebuild may both call it.
    Returns the number of selections stamped.
    """
    stamped = 0
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        recorded = v.get("gate_labels")
        labels = [str(x) for x in recorded] \
            if isinstance(recorded, list) else []
        missing = [viol for viol in selection_violations(v)
                   if viol not in labels]
        if not missing:
            continue
        labels = list(dict.fromkeys(labels + missing))
        v["gate_labels"] = labels
        v["ranking_penalty_pts"] = 25.0 * len(labels)
        if isinstance(v.get("combined_score"), (int, float)) \
                and not isinstance(v.get("combined_score"), bool):
            v["combined_score_labelled"] = round(
                v["combined_score"] - v["ranking_penalty_pts"], 2)
            v["ranking_edge"] = v["combined_score_labelled"]
        stamped += 1
    return stamped


# The four labels an odds refresh can move. Every other label
# judges story, data or audit truth that a price change alone
# does not move, so a refresh restamp touches these four only.
EDGE_GATE_LABELS = (
    "negative_value_edge", "raw_edge_nonpositive", "negative_ev",
    "raw_edge_quarantine")


def restamp_edge_gate_labels(verdicts):
    """Restamp the four edge labels from current verdict fields.

    An odds refresh reprices odds, value edge, raw edge and
    expected value after gate_labels were stamped. On the
    25 December 2026 board the Arbiter final refresh crossed
    five finals over an edge line and none of the labels moved,
    so validator R27 failed on unlabelled violations although
    labelled violations of the same kinds are penalty ranked
    warnings under Peter standing treatment. This restamp runs
    the same selection_violations labelling the gate and the
    validator use, keeps every non-edge label exactly as
    recorded (Arbiter regate and audit labels included), adds
    each edge label the current values prove, and removes each
    edge label the current values no longer prove. It never
    changes the selection, the market, the odds or slip
    eligibility: a labelled final stands and ranks lower.
    The ranking penalty moves by twenty five points per edge
    label added or removed, preserving the penalty basis the
    row already carries. Returns the number of rows restamped.
    """
    stamped = 0
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        recorded = v.get("gate_labels")
        labels = [str(x) for x in recorded] \
            if isinstance(recorded, list) else []
        current = [viol for viol in selection_violations(v)
                   if viol in EDGE_GATE_LABELS]
        kept = [label for label in labels
                if label not in EDGE_GATE_LABELS]
        new_labels = list(dict.fromkeys(kept + current))
        # A row whose label set already tells the truth is
        # left byte for byte unchanged, order included.
        if len(new_labels) == len(labels) \
                and set(new_labels) == set(labels):
            continue
        delta = 25.0 * (len([label for label in new_labels
                             if label in EDGE_GATE_LABELS])
                        - len([label for label in labels
                               if label in EDGE_GATE_LABELS]))
        v["gate_labels"] = new_labels
        penalty = _num(v.get("ranking_penalty_pts"))
        if penalty is not None:
            v["ranking_penalty_pts"] = max(0.0, penalty + delta)
            combined = _num(v.get("combined_score"))
            if combined is not None:
                v["combined_score_labelled"] = round(
                    combined - v["ranking_penalty_pts"], 2)
                if _num(v.get("ranking_edge")) is not None:
                    v["ranking_edge"] = round(
                        v["ranking_edge"] - delta, 2)
        stamped += 1
    return stamped


def _cand_fields(c):
    # Candidates persist priced fields under ref (odds/family/specifier);
    # top level carries market/outcome/edge/raw_prob. Merge ref first.
    if isinstance(c.get("ref"), dict):
        c = {**c["ref"], **{k: v for k, v in c.items() if k != "ref"}}
    score = c.get("score") or {}
    _raw = (lambda x: x * 100 if x is not None and x <= 1 else x)(
        _num(c.get("raw_prob", c.get("raw", c.get("prob")))))
    _imp = (lambda i: i * 100 if i is not None and i <= 1 else i)(
        _num(c.get("imp", c.get("implied_prob"))))
    _conf = _num(score.get("conf", c.get("conf", c.get("confidence"))))
    if _conf is None:
        _conf = _raw
    _val = _num(score.get("value_edge",
                          c.get("value_edge", c.get("calibrated_edge"))))
    if _val is None and _conf is not None and _imp is not None:
        _val = round(_conf - _imp, 1)
    return {
        "market": c.get("market") or c.get("market_name"),
        "outcome": c.get("outcome"),
        # A candidate record may carry no family field at all, as
        # the early 1X2 Home candidate did on 2 January 2027. Its
        # family is then what its own market proves, never None
        # for a later stale selected flag to fill.
        "family": c.get("family") or c.get("market_family")
        or _canonical_family(c.get("market") or c.get("market_name"),
                             c.get("outcome")),
        "odds": _num(c.get("odds")),
        "specifier": c.get("specifier") or "",
        "confidence": _conf,
"value_edge": _val,
        "raw_edge": _num(c.get("edge", c.get("raw_edge"))),
"implied_prob": _imp,
        "market_id": c.get("_mid") or c.get("market_id"),
"raw_prob": _raw,
        "p_push": (lambda x: x * 100 if x is not None and x <= 1
                   else x)(_num(c.get("p_push"))),
        "p_win": _num(c.get("ev_p_win", c.get("p_win", c.get("p_win_side")))),
        "p_draw": _num(c.get("ev_p_draw", c.get("p_draw"))),
        "odds_check": c.get("odds_check"),
        # 15 Dec final board R22: best_line candidates carry a full
        # score_breakdown/combined_score; dropping them here shipped
        # replacements with combined_score null.
        "score_breakdown": c.get("score_breakdown")
        or (score.get("breakdown") if isinstance(score, dict)
            else None),
        "combined_score": _num(c.get("combined_score",
                                     c.get("combined"))),
        "eligible": c.get("eligible"),
        "story_aligned": c.get("story_aligned"),
        # F-351: an Under outcome ("Under 2.5") is Under-direction
        # even when the candidate record carries no under flag or
        # direction; it must never enter the fall-through pool.
        "under": c.get("under") is True
                 or is_gg_no(c.get("market") or c.get("market_name"),
                             c.get("outcome"),
                             c.get("family") or c.get("market_family"))
                 or (c.get("direction") or "") == "under"
                 or "Or Under" in (c.get("market") or "")
                 or "Or Under" in (c.get("outcome") or "")
                 or (c.get("outcome") or "").strip().lower()
                 .startswith("under"),
    }


def _aligned(c, v):
    # F-351: an opposite-side candidate is never story-aligned,
    # whatever flag the upstream candidate record carries.
    _sp = v.get("story_pick") or {}
    if story_gate is not None and _sp.get("outcome") and \
            not story_gate.same_side(_sp.get("outcome"), c.get("outcome")):
        return False
    if c["story_aligned"] is True:
        return True
    if c["story_aligned"] is False:
        return False
    # F-347: alignment targets are the story pick AND the story
    # runner-up (the selector's second story-directed market). The
    # 12 Dec audit: runner-up market held a passing candidate on
    # 36 coherence/story-blocked fixtures, all rejected
    # not_story_aligned because only the single pick was known.
    targets = [v.get("story_pick") or {}, v.get("story_runner_up") or {}]
    targets = [sp for sp in targets if sp.get("market")]
    if not targets:
        # Peter 21:26: fall-through is story-directed only. With no
        # story pick recorded, only an explicitly story-aligned
        # candidate may replace the shipped pick.
        return c["story_aligned"] is True
    for sp in targets:
        if c["market"] == sp.get("market"):
            return True
        fam = sp.get("family") or sp.get("market_family")
        if fam and c["family"] == fam:
            return True
        s_side, c_side = _side_of(sp.get("outcome")), _side_of(c["outcome"])
        if s_side and c_side and s_side == c_side:
            return True
    return False


def _current_aligned(v):
    """Whether the shipped pick itself is story-aligned under the
    F-351 single definition (exact story market, or the chosen
    same-side fall-through entry). The broader _aligned() candidate
    test (same side / same family) must not let an unaligned pick
    stand when a story-aligned candidate can be assigned instead:
    a 2nd-half DC "Home or Away" pick is not aligned with a
    Handicap "Home (4:0)" story pick merely for naming Home."""
    if story_gate is not None:
        return story_gate.is_aligned(v)
    _cur = {"market": v.get("market"), "outcome": v.get("outcome"),
            "family": v.get("market_family"), "story_aligned": None}
    return _aligned(_cur, v)


def fallthrough_candidates(v, cand_record, min_odds=None,
                           prefer_min_odds=None):
    """Ranked story-aligned candidates >= floor, positive value edge.

    ``min_odds`` is a hard candidate filter (odds must exist and exceed
    it) used by the short-odds preference. ``prefer_min_odds`` only
    reorders the pool: candidates above it rank first, but a shorter
    candidate still ships when nothing longer qualifies.
    """
    cands = []
    if isinstance(cand_record, dict):
        cands = cand_record.get("cands") or cand_record.get("candidates") \
            or []
    elif isinstance(cand_record, list):
        cands = cand_record
    ok = []
    rejections = []
    for raw_c in cands:
        if not isinstance(raw_c, dict):
            continue
        c = _cand_fields(raw_c)
        # F-340: per-candidate rejection record — rescue failure was
        # unauditable on 12 Dec (33 rescued, 0 shipped, no reasons).
        reasons = []
        if c["under"]:
            reasons.append("under_direction")  # rule 17 never-Under
        if _is_corners_candidate(c) and not _corners_flag_on():
            reasons.append("corners_flag_off")
        if not c["market"] or not c["outcome"]:
            reasons.append("missing_market_outcome")
        if (c["market"], c["outcome"]) == (v.get("market"),
                                           v.get("outcome")):
            reasons.append("same_as_shipped")
        # C-plus: confidence/value/raw/EV never reject a story candidate
        if reasons:
            rejections.append({"market": c["market"],
                               "outcome": c["outcome"],
                               "family": c["family"],
                               "confidence": c["confidence"],
                               "value_edge": c["value_edge"],
                               "raw_edge": c["raw_edge"],
                               "odds": c["odds"], "reasons": reasons})
            continue
        # F-351: EV always recomputed unconditional
        # (P(win)*odds + P(push) - 100); a stored upstream ev_value
        # may carry the whole-line push double-count, and candidate
        # confidence may be conditional / win+half-push.
        _ev = coherence_gate.candidate_ev(c) \
            if coherence_gate is not None else _num(raw_c.get("ev_value"))
        c["ev_value"] = _ev
        if min_odds is not None and (c["odds"] is None
                                     or c["odds"] <= min_odds):
            rejections.append({"market": c["market"],
                               "outcome": c["outcome"],
                               "family": c["family"],
                               "confidence": c["confidence"],
                               "value_edge": c["value_edge"],
                               "raw_edge": c["raw_edge"],
                               "odds": c["odds"],
                               "reasons": ["odds_not_above_min"]})
            continue
        if not _aligned(c, v):
            rejections.append({"market": c["market"],
                               "outcome": c["outcome"],
                               "family": c["family"],
                               "confidence": c["confidence"],
                               "value_edge": c["value_edge"],
                               "raw_edge": c["raw_edge"],
                               "odds": c["odds"],
                               "reasons": ["not_story_aligned"]})
            continue
        ok.append(c)
    if rejections or cands:
        v["fallthrough_rejections"] = rejections
        v["fallthrough_pool_size"] = len(cands)
    _sp=v.get("story_pick") or {}
    def _rank(c):
        exact=1 if (c["market"],c["outcome"])==(_sp.get("market"),_sp.get("outcome")) else 0
        return (exact, c.get("ev_value") or 0, c["value_edge"] or 0, c["confidence"] or 0)
    ok.sort(key=_rank, reverse=True)
    return ok


def fallthrough_candidate(v, cand_record, min_odds=None,
                          prefer_min_odds=None):
    """Top story-aligned rescue candidate, or None (compat wrapper)."""
    ok = fallthrough_candidates(v, cand_record, min_odds=min_odds,
                                prefer_min_odds=prefer_min_odds)
    return ok[0] if ok else None


def best_edge(v, cand_record=None):
    vals = [_num(v.get("value_edge"))]
    cands = []
    if isinstance(cand_record, dict):
        cands = cand_record.get("cands") or []
    elif isinstance(cand_record, list):
        cands = cand_record
    for raw_c in cands:
        if isinstance(raw_c, dict):
            vals.append(_cand_fields(raw_c)["value_edge"])
    vals = [x for x in vals if x is not None]
    return max(vals) if vals else None


def classify_bucket(v, rule=None):
    code = v.get("no_bet_reason_code") or ""
    if code in ("kicked_off", "buffer") or rule == "kicked_off":
        return "kicked_off"
    data = data_score(v)
    level = v.get("level") or "Senior"
    thin = bool(v.get("thin_data")) or (data is not None and data < 40)
    if _d42_true(v):
        return "nonsenior_thin"
    hint = ((v.get("no_bet_reason") or "") + " "
            + (v.get("decision_reason") or "") + " "
            + (v.get("rationale") or "")).lower()
    if rule == "story_against_without_reason" or code in (
            "story_value_conflict",) or (
            not thin and "story" in hint and "edge" in hint):
        return "story_value_conflict"
    if thin or v.get("data_void_equal_lambda") or code == "data_void" \
            or data is None:
        return "no_data"
    return "no_value"


def _fmt(x, suffix=""):
    return "unknown" if x is None else "%g%s" % (round(x, 1), suffix)


def write_no_bet_reason(v, bucket, rule, cand_record=None, event=None,
                        keep_prefix=True):
    data = data_score(v)
    offered = markets_offered(v, event)
    edge = best_edge(v, cand_record)
    numbers = ("Data score %s, markets offered %d, best edge %s pts; "
               "rule: %s." % (_fmt(data), offered, _fmt(edge), rule))
    prefix = ""
    old = (v.get("no_bet_reason") or "").strip()
    if keep_prefix and old and "Data score" not in old:
        prefix = old.rstrip(". ") + ". "
    if v.get("data_void_equal_lambda"):
        numbers += (" Data-void: equal expected goals (lambda H %s / "
                    "A %s) — the model knew nothing on this fixture."
                    % tuple(_fmt(x) for x in
                            (v.get("equal_lambda") or (None, None))))
    v["no_bet_bucket"] = bucket
    v["no_bet_reason"] = prefix + "No bet (%s): %s" % (bucket, numbers)
    return v["no_bet_reason"]


def _strip_pick(v):
    """NO_BET shape: no market/confidence carried (kept for audit)."""
    if v.get("market") is not None or v.get("confidence") is not None:
        v["gated_original_pick"] = {
            k: v.get(k) for k in ("market", "outcome", "odds",
                                  "confidence", "value_edge", "raw_edge",
                                  "market_family", "bookAs")}
    for k in ("market", "market_family", "family", "market_id",
              "outcome", "odds",
              "confidence", "value_edge", "raw_edge", "implied_prob",
              "combined_score", "bookAs", "p_fair_live",
              "edge_live_pts", "devig_method_live"):
        v[k] = None
    v.pop("devig_pick_key", None)
    v["specifier"] = ""
    v["verdict"] = "NO_BET"


def _is_phantom(v):
    return str((v or {}).get("eventId") or "").startswith(
        "sr:match:11111111")


def _convert_phantom(v):
    """Named phantom exclusion, never a selection.

    The one conversion lives in goat_merge. The fallback keeps
    a staged board_gate beside an older goat_merge refusing
    the same way instead of assigning a market to a fixture
    with no Sportradar record.
    """
    if not _is_phantom(v):
        return False
    try:
        import goat_merge as _gm
        return bool(_gm.convert_phantom_to_no_bet(v))
    except Exception:
        pass
    _strip_pick(v)
    v["placeholder_id"] = True
    v["placeholder_markets_bind"] = False
    v["no_bet"] = True
    v["no_bet_reason_code"] = "phantom_11111111"
    v["no_bet_bucket"] = "phantom_11111111"
    v["no_bet_reason"] = (
        "No bet (phantom_11111111): placeholder 11111111 "
        "eventId with no Sportradar record; excluded from "
        "analysis, never booked.")
    v["slip_eligible"] = False
    v["slip_ineligible_reason"] = "phantom_11111111"
    return True


def reconcile_reasons(v):
    """Family reason text must name the shipped pick; no stale text."""
    # C-plus (14 Dec 2026): odds_check_gate is not a permitted
    # no-bet exception (kicked-off/no-markets/no-data/SRL only).
    # A gone shipped market gets a replacement market assigned
    # (assign_replacement); only when no assignable market remains
    # priced is the fixture a no-markets no-bet. Legacy records
    # carrying odds_check_gate are recoded, never re-created.
    if v.get("verdict") == "NO_BET" and \
            v.get("no_bet_reason_code") == "odds_check_gate":
        v["no_bet_reason_code"] = "no_markets"
        v["no_bet_bucket"] = "no_value"
        v["no_bet_reason"] = (
            "No bet (no_markets): shipped market no longer offered "
            "at fresh odds check and no assignable replacement "
            "market remains priced.")
    fams = v.get("evaluated_families") or {}
    if not isinstance(fams, dict):
        return
    shipped = v.get("verdict") == "SELECTION"
    if shipped:
        # Market identity wins over any stamp. On 2 January 2027 a
        # swapped 1X2 Home pick inherited the gated clean sheet
        # selected flag as its family stamp, and grading preflight
        # rule R34 correctly refused that shape. Correct a stale
        # stamp to the family the shipped market proves, and keep
        # the plain family field in step. The market, specifier
        # and outcome never change here.
        _proved = _canonical_family(v.get("market"),
                                    v.get("outcome"))
        if _proved and _proved in fams:
            v["market_family"] = _proved
            v["family"] = _proved
    if shipped and not v.get("market_family"):
        # 17 Dec 2026 early board: the driver shipped
        # market_family=None with the selected flag only in
        # evaluated_families. Keying on market_family alone cleared
        # every flag, then a later derivation stamped
        # asian_handicap with no candidate line recorded and
        # an-checklist FAILed. The single selected family IS the
        # shipped family record: stamp it, never clear it.
        flagged = [fam for fam, rec in fams.items()
                   if isinstance(rec, dict) and rec.get("selected")]
        if len(flagged) == 1:
            v["market_family"] = flagged[0]
    if shipped and v.get("market_family") in fams:
        # Record the shipped line as the family's candidate line
        # when none was recorded (copied from the shipped fields
        # only, never invented), so candidate coverage can prove
        # the selected family carries a concrete line.
        rec = fams[v["market_family"]]
        if isinstance(rec, dict) and not rec.get("best_line"):
            rec["best_line"] = {
                "market": v.get("market"),
                "outcome": v.get("outcome"),
                "specifier": v.get("specifier") or "",
                "odds": v.get("odds"),
                "confidence": v.get("confidence"),
                "raw_prob": v.get("raw_prob"),
                "combined_score": v.get("combined_score"),
            }
    for fam, rec in fams.items():
        if not isinstance(rec, dict):
            continue
        reason = rec.get("reason") or ""
        if not shipped:
            rec["selected"] = False
            reason = _STALE_RE.sub(
                "Not selected: no market shipped on this fixture.",
                reason)
            reason = _SELECTED_RE.sub(
                "Not selected: no market shipped on this fixture.",
                reason)
        elif fam == v.get("market_family"):
            rec["selected"] = True
            want = "Selected: %s %s." % (v.get("market"),
                                         v.get("outcome"))
            reason = _SELECTED_RE.sub(want, reason) \
                if "Selected:" in reason else (reason.rstrip() + " "
                                               + want).strip()
        else:
            rec["selected"] = False
            reason = _SELECTED_RE.sub(
                "Not selected: %s %s shipped instead."
                % (v.get("market"), v.get("outcome")), reason)
        rec["reason"] = reason


def _early_booked(v):
    """True only on a booked signal, never on early_pass_done.

    19 Dec 2026: the early booking journal held 0 booked legs,
    yet 8 early picks were exempted as if booked and the board
    withheld at promote. early_pass_done says the fixture was
    analysed early. It does not say a leg was booked.
    """
    return bool(v.get("early_booked") is True
                or v.get("booked_early") is True
                or v.get("early_booking_code"))


def _early_exempt_pick(v, early_exempt=True):
    """One exemption predicate for every caller.

    apply_board_gate, remaining_violations and reason_findings
    all judge the exemption through here, so the halves cannot
    split again the way they did on 19 Dec 2026.
    """
    return bool(early_exempt and v.get("early_pass_done")
                and _early_booked(v))


def _prob_truth_names(violations):
    if coherence_gate is None:
        return []
    return [x for x in violations
            if x in coherence_gate.PROBABILITY_TRUTH_VIOLATIONS]


def stamp_early_booked(verdicts, run_dir):
    """Stamp early_booked from the early booking record.

    Reads early_booking.json and early_booking_journal.json in
    the run folder. A leg counts only when its slip entry is
    booked (status booked or a code present) and the leg matches
    the verdict event, and the bound market and outcome where
    the record names them. Anything unreadable stamps nothing:
    an unproven booking gates like a main pick, never exempt.
    Returns the number stamped.
    """
    legs = []
    for name in ("early_booking.json",
                 "early_booking_journal.json"):
        try:
            with open(os.path.join(run_dir, name),
                      encoding="utf-8") as f:
                doc = json.load(f)
        except Exception:
            continue
        slips = doc.get("slips") if isinstance(doc, dict) else None
        entries = (slips.values() if isinstance(slips, dict)
                   else slips if isinstance(slips, list) else [])
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("status") != "booked" \
                    and not entry.get("code"):
                continue
            for leg in entry.get("booked_legs") or []:
                if isinstance(leg, dict) and leg.get("eventId"):
                    legs.append((leg, entry.get("code")))
    # The run folder is the only source of booked truth. Clear any
    # signal carried from an earlier run or stale record before
    # restamping, so a no longer booked leg cannot keep an exemption.
    for v in verdicts:
        if isinstance(v, dict):
            for key in ("early_booked", "booked_early",
                        "early_booking_code"):
                v.pop(key, None)
    stamped = 0
    for v in verdicts:
        if not isinstance(v, dict) or not v.get("early_pass_done"):
            continue
        for leg, code in legs:
            if leg.get("eventId") != v.get("eventId"):
                continue
            market = leg.get("bound_market") or leg.get("market")
            outcome = leg.get("bound_outcome") or leg.get("outcome")
            # Identity alone is never enough: the booked leg must name
            # both the market and outcome and they must equal the
            # verdict, plus any bound specifier the record carries.
            if not market or not outcome:
                continue
            if market != v.get("market") or outcome != v.get("outcome"):
                continue
            if leg.get("bound_specifier") is not None and str(
                    leg.get("bound_specifier")) != str(
                    v.get("specifier") or ""):
                continue
            v["early_booked"] = True
            if code:
                v["early_booking_code"] = code
            stamped += 1
            break
    return stamped


def reason_findings(verdicts):
    """Board-level R27 findings as (severity, message) pairs.

    F-351 C-plus severity, aligned with R29/R30: a gate violation
    recorded in gate_labels is a labelled, penalty-ranked
    selection -- WARN, never FAIL, and never silently skipped.
    The same violation with no label recorded is untruthful board
    state -- FAIL. Structural defects (NO_BET carrying a market,
    missing no-bet reason, reason text naming another pick) are
    always FAIL.
    """
    out = []
    for v in verdicts:
        if not isinstance(v, dict):
            continue
        tag = "%s v %s (%s)" % (v.get("home"), v.get("away"),
                                v.get("eventId"))
        if v.get("verdict") == "NO_BET":
            if v.get("market") is not None \
                    or v.get("confidence") is not None:
                out.append(("FAIL", "%s: NO_BET carries market/confidence "
                            "(%r/%r)" % (tag, v.get("market"),
                                         v.get("confidence"))))
            if not (v.get("no_bet_reason") or "").strip():
                out.append(("FAIL",
                            "%s: NO_BET with no written reason" % tag))
            fams = v.get("evaluated_families") or {}
            for fam, rec in (fams.items() if isinstance(fams, dict)
                             else []):
                if isinstance(rec, dict) and "scores below the " \
                        "selected market" in (rec.get("reason") or ""):
                    out.append(("FAIL", "%s: stale 'scores below the "
                                "selected market' text in %s with "
                                "nothing selected" % (tag, fam)))
        elif v.get("verdict") == "SELECTION":
            labels = list(v.get("gate_labels") or [])
            if _early_exempt_pick(v):
                # Same predicate as remaining_violations: a booked
                # early pick's recorded violations are labelled.
                # Probability truth still FAILs below, booked or not.
                for _x in v.get("board_gate_early_exempt") or []:
                    if _x not in labels:
                        labels.append(_x)
            for viol in selection_violations(v):
                msg = ("%s: shipped selection violates %s "
                       "(%s %s conf %s value_edge %s raw_edge %s)"
                       % (tag, viol, v.get("market"),
                          v.get("outcome"), v.get("confidence"),
                          v.get("value_edge"), v.get("raw_edge")))
                if coherence_gate is not None and viol in \
                        coherence_gate.PROBABILITY_TRUTH_VIOLATIONS:
                    # Phase 0 slice 1: one probability truth is
                    # structural. A label cannot ship three
                    # confidences, a raw-basis EV, or c_hat 0.
                    out.append(("FAIL", msg + " [probability truth: "
                                "board fails, label does not ship it]"))
                elif viol in labels:
                    out.append(("WARN", msg + " [labelled, "
                                "penalty-ranked: %s]"
                                % ",".join(str(x) for x in labels)))
                else:
                    out.append(("FAIL", msg + " [unlabelled violation]"))
            fam = v.get("market_family")
            fams = v.get("evaluated_families") or {}
            rec = fams.get(fam) if isinstance(fams, dict) else None
            reason = rec.get("reason") or "" if isinstance(rec, dict) \
                else ""
            m = re.search(r"Selected: (.*?)(?:\.(?=\s|$)|$)", reason)
            if m and (v.get("market") or "") not in m.group(1):
                out.append(("FAIL", "%s: reason names %r, shipped %s %s"
                            % (tag, m.group(1), v.get("market"),
                               v.get("outcome"))))
    return out


def reason_mismatches(verdicts):
    """FAIL-severity R27 messages only (compat for gate callers).

    Labelled C-plus violations are WARN findings in
    reason_findings, not mismatches; unlabelled violations and
    structural defects remain here.
    """
    return [msg for severity, msg in reason_findings(verdicts)
            if severity == "FAIL"]


def _prob_truth_violations(v):
    """Structural probability-truth defects (c_hat 0 etc.) that a
    label can never ship; empty when coherence_gate is absent and
    c_hat is positive or unrecorded."""
    if coherence_gate is not None:
        return coherence_gate.probability_truth_violations(v)
    c_hat = _num(v.get("c_hat"))
    return ["c_hat_zero_shipped"] if c_hat is not None \
        and c_hat <= 0 else []


def _is_under_market(market, outcome):
    # One fence, one home: market_register.is_under_direction.
    # This copy missed low Goal Bounds and the To Score or To
    # Win Either Half No shapes the validator bans.
    return _shared_is_under_direction(market, outcome)


def _swap_to(v, c, violations, reason=None):
    old = "%s %s conf %s" % (v.get("market"), v.get("outcome"),
                             v.get("confidence"))
    v["market"], v["outcome"] = c["market"], c["outcome"]
    v["market_family"], v["odds"] = c["family"], c["odds"]
    # The plain family field moves with the swap too, or the gated
    # pick family survives beside the rescue market.
    v["family"] = c["family"]
    v["specifier"] = c["specifier"]
    v["confidence"] = c["confidence"]
    # The score belongs to the candidate market, not the fixture:
    # move it with the swap or R22 judges the old pick's breakdown
    # (or a {"data": ...} stub) against the new pick.
    if isinstance(c.get("score_breakdown"), dict):
        v["score_breakdown"] = dict(c["score_breakdown"])
    if c.get("combined_score") is not None:
        v["combined_score"] = c["combined_score"]
    v["value_edge"] = c["value_edge"]
    v["raw_edge"] = c["raw_edge"]
    if c["implied_prob"] is not None:
        v["implied_prob"] = c["implied_prob"]
    # F-343: a swap must move the WHOLE probability basis. The old
    # code left raw_prob/c_hat/ev_value/p_push from the gated pick,
    # so coherence re-judged the rescued candidate on the dead
    # pick's negative EV and no-bet it (12 Dec fresh board: every
    # non-corners rescue died this way, 4 corners-only selections).
    raw_prob = c.get("raw_prob")
    if raw_prob is None and c["implied_prob"] is not None \
            and c["raw_edge"] is not None:
        raw_prob = c["implied_prob"] + c["raw_edge"]
    if raw_prob is not None:
        v["raw_prob"] = round(raw_prob, 1)
    for stale in ("raw_prob_unshrunk", "both_halves_shrunk_prob",
                  "halves_shrunk_prob", "claimed_raw_edge_pts",
                  "both_halves_rate", "p_win", "p_draw", "p_win_dc",
                  "p_win_pct", "p_push_pct", "p_lose_pct", "p_lose",
                  "dc_basis", "ranking_edge", "family_haircut",
                  "devig_pick_key", "devig_fallback",
                  "devig_partition", "push_split_known",
                  "push_split_source", "p_conditional_win_pct"):
        v.pop(stale, None)
    # 14 Dec audit: a pick change invalidates the live de-vig
    # fields. Clear them here; the final reprice at the end of
    # apply_board_gate refills them for the shipped pick or they
    # stay cleared -- never stale (>5 pts on 46/68 shipped).
    v["p_fair_live"] = None
    v["edge_live_pts"] = None
    v["devig_method_live"] = None
    v["devig_stale_cleared"] = "pick changed at board gate"
    v["p_push"] = (c.get("p_push") or 0.0) / 100.0  # candidate % -> fraction
    # C-plus swap must move EV basis too (stale ev_value/p_win failed R25).
    _pw, _pd = c.get("p_win"), c.get("p_draw")
    _rawf = (v["raw_prob"] / 100.0) if v.get("raw_prob") is not None else None
    if _pd is None and _pw is not None and _rawf is not None:
        if "Draw" in (c["outcome"] or ""):
            _pd = round(max(0.0, _rawf - _pw), 4)
        elif (c["outcome"] or "") in ("Home or Away", "12"):
            _pd = round(max(0.0, 1.0 - _rawf), 4)
    if _pw is not None:
        v["p_win"] = _pw
    if _pd is not None:
        v["p_draw"] = _pd
    # F-351: unconditional EV only; normalise below recomputes it
    # on the same basis from the swapped fields.
    if coherence_gate is not None:
        v["ev_value"] = coherence_gate.candidate_ev(v)
    if v.get("ev_value") is not None:
        v["negative_ev"] = bool(v["ev_value"] < 0)
    # Odds check belongs to a market, not a fixture: never inherit
    # the gated pick's check for the rescue market. Pipeline must
    # refresh final selections after gating, then re-gate.
    # R32 (16 Dec 2026): a swap keeps the snapshot stamp only when
    # the candidate check proves this exact market/outcome/price
    # came from that snapshot. Any other swapped price is stale
    # until one fresh snapshot reprices the promoted board, so it
    # drops the stamp and marks needs_odds_refresh; stamping the
    # old snapshot id on it withheld the board (124 mismatches).
    _snap = v.get("odds_snapshot_id")
    _coc = c.get("odds_check") if isinstance(
        c.get("odds_check"), dict) else None
    _snap_proven = bool(
        _snap and _coc and _coc.get("snapshot_id") == _snap
        and _coc.get("market") == c["market"]
        and _coc.get("outcome") == c["outcome"]
        and _num(_coc.get("book_odds")) is not None
        and abs(_num(_coc.get("book_odds")) - _num(c["odds"])) < 1e-9)
    if _coc:
        v["odds_check"] = dict(_coc)
        if data_honesty is not None:
            age = data_honesty.odds_age_hours(v)
            v["odds_age_hours"] = None if age is None else round(age, 2)
    elif isinstance(v.get("odds_check"), dict) and \
            (v["odds_check"].get("checked_at")
             or v.get("odds_retrieved_at")):
        # Candidate odds are priced from the same inventory
        # retrieval as the gated pick, so the timestamp is truthful
        # for the rescue market; book_odds/market move to candidate.
        # The snapshot id is not: it priced the gated pick, not
        # this candidate.
        oc = dict(v["odds_check"])
        oc.pop("snapshot_id", None)
        oc.setdefault("checked_at", v.get("odds_retrieved_at"))
        oc.update({"market": c["market"], "outcome": c["outcome"],
                   "book_odds": c["odds"], "checked": True})
        v["odds_check"] = oc
        if data_honesty is not None:
            age = data_honesty.odds_age_hours(v)
            v["odds_age_hours"] = None if age is None else round(age, 2)
    else:
        v.pop("odds_check", None)
        v["odds_age_hours"] = None
    if _snap_proven:
        v.pop("needs_odds_refresh", None)
    elif _snap:
        v["needs_odds_refresh"] = True
        v.pop("odds_snapshot_id", None)
        v.pop("odds_snapshot_carried", None)
    if coherence_gate is not None:
        coherence_gate.normalise(v)
    if c["market_id"] is not None:
        v["market_id"] = c["market_id"]
    # bookAs must always name the shipped leg (early slips book from
    # it). Owner H: never preserve the original leg's market_id when
    # the candidate lacks one: that paired the target's name with
    # the original's id, an incoherent booking identity. A null id
    # is honest; binding then uses the exact name/specifier/outcome.
    v["bookAs"] = {"market_id": str(c["market_id"])
                   if c["market_id"] is not None
                   else None,
                   "market_name": c["market"],
                   "selection_desc": c["outcome"],
                   "specifier": c["specifier"]}
    v["board_gate_fallthrough"] = {"from": old, "violations": violations,
                                   "reason": reason or ", ".join(violations),
                                   "to": "%s %s conf %s"
                                   % (c["market"], c["outcome"],
                                      c["confidence"])}
    # F-351 single aligned definition: a gate swap does not
    # fabricate a story fall-through record.
    if story_gate is not None:
        v["story_exact_match"] = story_gate.exact_match(v)
        v["story_aligned_fallthrough"] = \
            story_gate.aligned_fallthrough(v) \
            and not v["story_exact_match"]
        v["story_disagrees"] = not story_gate.is_aligned(v)
    v["decision_reason"] = (
        "board gate fall-through (%s): %s replaced by %s %s at "
        "%.1f%% confidence, value edge %+.1f pts, EV %+.1f pts"
        % (", ".join(violations), old, v.get("market"),
           v.get("outcome"), _num(v.get("confidence")) or 0,
           _num(v.get("value_edge")) or 0,
           _num(v.get("ev_value")) or 0))


def _is_srl(v):
    league = (v.get("league") or "").lower()
    return "srl" in league or (v.get("home") or "").endswith("Srl") \
        or (v.get("away") or "").endswith("Srl")


def _gate_now(now=None):
    """The clock this gate run is judged at.

    The regeneration driver states its regeneration time in the
    GOAT_REGEN_TIME_WAT environment value for every step it runs,
    and its kickoff filter already excludes fixtures at or before
    that stated time. The gate must judge kickoff against the same
    stated time, never against the wall clock alone. Judging a
    replayed board against the wall clock marked every fixture as
    already kicked off, stripped every selection as a data honesty
    block, emptied every slip, and let an empty report render
    instead of the withheld board the release gate owed. A live
    regeneration states the current time, so live behaviour is
    unchanged. A malformed stated time fails loudly, because a
    silent fall back to the wall clock is the defect itself.
    """
    if now is not None:
        return now
    stated = os.environ.get("GOAT_REGEN_TIME_WAT")
    if stated:
        parsed = datetime.fromisoformat(str(stated))
        if parsed.tzinfo is None:
            parsed = parsed.replace(
                tzinfo=timezone(timedelta(hours=1)))  # WAT
        return parsed
    return datetime.now(timezone.utc)


def _kickoff_dt(v):
    raw = v.get("kickoff_wat")
    if not raw:
        return None
    try:
        kickoff = datetime.fromisoformat(
            str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if kickoff.tzinfo is None:
        kickoff = kickoff.replace(
            tzinfo=timezone(timedelta(hours=1)))  # WAT
    return kickoff


def _wall_now():
    return datetime.now(timezone(timedelta(hours=1)))


def _exclusion_code(v, wall_now=None):
    """Kicked off or buffer, judged on two separate clocks.

    The stated regeneration time sets the exclusion cutoff,
    kickoff at or before that time plus the thirty minute
    bookable buffer. The wall clock sets the label: kicked
    off only when the kickoff has actually passed, buffer
    when it is still in the future but inside the cutoff.
    Merging the clocks labelled a 12:00 Nigerian time
    kickoff as kicked off at an 11:53 wall clock on
    25 Dec 2026, because the stated regeneration time was
    12:15. Returns None outside the cutoff.
    """
    kickoff = _kickoff_dt(v)
    if kickoff is None:
        return None
    wall = wall_now or _wall_now()
    if wall.tzinfo is None:
        wall = wall.replace(
            tzinfo=timezone(timedelta(hours=1)))
    if kickoff <= wall:
        return "kicked_off"
    stated = v.get("excluded_at_regen_time_wat")
    regen = None
    if stated:
        try:
            regen = datetime.fromisoformat(
                str(stated).replace("Z", "+00:00"))
        except ValueError:
            regen = None
        if regen is not None and regen.tzinfo is None:
            regen = regen.replace(
                tzinfo=timezone(timedelta(hours=1)))
    cutoff_base = regen or _gate_now()
    if kickoff <= cutoff_base + timedelta(minutes=30):
        return "buffer"
    return None


def _kickoff_passed(v, now=None):
    """True when kickoff_wat parses and is not in the future."""
    kickoff = _kickoff_dt(v)
    if kickoff is None:
        return False
    return kickoff <= _gate_now(now)


def _no_market_or_data(v, cand_record=None):
    """F-348 exceptions: only no markets / no data / kicked / SRL
    may remain NO_BET. Thin data is data (labelled, slip-ineligible);
    no data means no published score and no story score at all.
    A phantom placeholder id is the same class: priced markets
    never resurrect a fixture with no Sportradar record."""
    if _is_phantom(v):
        return "phantom_11111111"
    if _is_srl(v):
        return "srl"
    if v.get("no_bet_reason_code") in ("kicked_off", "buffer"):
        # The label is judged on the wall clock against the
        # named regeneration cutoff. A stated kicked off
        # code on a future kickoff inside the cutoff is
        # buffer. A code outside every cutoff stands as
        # written so the validator fails it loudly instead
        # of the gate quietly resurrecting the fixture.
        return _exclusion_code(v) or v["no_bet_reason_code"]
    if v.get("no_bet_reason_code") == "no_markets" and (
            (isinstance(v.get("no_markets_proof"), dict)
             and v["no_markets_proof"].get("checked_at"))
            or markets_offered(v) == 0):
        # A fresh odds check proved the shipped market and every
        # replacement gone (refresh mark_gone, proof stamped), or
        # the packet offers no markets at all. Resurrecting from
        # stale best_lines loops refresh/regate forever with
        # needs_odds_refresh pending (15 Dec Barrow/Salisbury).
        # An unproved no_markets on a fixture that offers markets
        # is not truthful (17 Dec Palmeiras: 10 markets offered,
        # R21 FAIL) and falls through to the checks below.
        return "no_markets"
    # D-42 hard gate (15 Dec): a thin non-senior fixture stays
    # NO_BET. F-348 every-fixture assignment must not resurrect it
    # (15 Dec final board: 3 D-42 fixtures came back as selections
    # with null combined_score/market_id and failed R22/R24/R32).
    _code = str(v.get("no_bet_reason_code") or "")
    _data = data_score(v)
    _thin = bool(v.get("thin_data")) or (_data is not None and _data < 40)
    # The merge records the D-42 exclusion as nonsenior_thin, not
    # only as a d42-prefixed code. Recognising only the prefix let
    # the odds re-gate resurrect two thin fixtures on 22 Dec 2026.
    # The code alone is not enough either: a stale code on a data
    # rich fixture kept it gated and failed validation the same
    # day. The fixture itself must still meet the D-42 definition.
    if _d42_true(v):
        return "nonsenior_thin"
    if _kickoff_passed(v):
        # Kickoff at or before the stated gate time is the
        # truthful exception, labelled on the wall clock:
        # kicked off only when it has actually passed,
        # buffer when the stated regeneration time runs
        # ahead of the wall clock and the kickoff is still
        # in the future inside the cutoff.
        return _exclusion_code(v) or "kicked_off"
    if not v.get("market") and not (
            isinstance(cand_record, dict)
            and (cand_record.get("cands") or cand_record.get("candidates"))) \
            and not _best_line_candidates(v):
        # No assignable candidate recorded. That is no_markets
        # only when the packet offers none; markets offered with
        # no candidate is a loud assignment gap (None), never a
        # false no_markets the validator cross-check refutes.
        if markets_offered(v) == 0:
            return "no_markets"
        # Data 0 is absent data, not a published score that can
        # price a market (19 Dec: Data 0, 16 markets offered, the
        # reason said no_data but the code stayed no_markets).
        if data_score(v) in (None, 0) and \
                _num(v.get("story_data_100")) in (None, 0):
            return "no_data"
        return None
    if data_score(v) is None and _num(v.get("story_data_100")) is None:
        return "no_data"
    return None


# C-plus NO_BET contract (validate_board R21): a fixture may remain
# NO_BET only for these exceptions. Gate causes (coherence_gate,
# data_honesty_gate, edge_quarantine, no_value, ...) are labels on a
# selection, never a no_bet_reason_code -- emitting one failed
# an-rule21 on 12 Dec 2026 (coherence_gate). The cause is preserved
# in gated_reason_code for audit; the code is the exception.
CPLUS_NO_BET_CODES = frozenset({
    "kicked_off", "buffer", "no_markets", "srl", "no_data",
    "data_void"})


def _cplus_no_bet_code(v, cand_record, gate_code):
    """Exception code for a NO_BET, or None if no exception applies
    (markets + data present: the fixture must carry a labelled
    selection, so an invalid code stays loud for the validator
    instead of being papered over with a false exception)."""
    if _is_phantom(v):
        # Only a placeholder id earns this code, and it always
        # earns it: no other exception label may paper over it.
        return "phantom_11111111"
    if gate_code in ("kicked_off", "buffer"):
        # Two clocks: the named regeneration cutoff excludes,
        # the wall clock labels. A future kickoff inside the
        # cutoff is buffer even when an upstream step wrote
        # kicked off from the stated regeneration time.
        return _exclusion_code(v) or gate_code
    if gate_code in CPLUS_NO_BET_CODES and not (
            gate_code == "no_markets" and markets_offered(v) > 0
            and not (isinstance(v.get("no_markets_proof"), dict)
                     and v["no_markets_proof"].get("checked_at"))):
        return gate_code
    exc = _no_market_or_data(v, cand_record)
    if exc is None:
        return None
    return exc


def _label_selection(v, violations):
    """F-348 (Peter, 12 Dec): every analysed fixture with markets
    and data carries its best story-aligned market. Gates are
    labels + ranking penalty, not No bet. Slip eligibility is
    separate: value/confidence/EV/story/data must all clear."""
    labels = list(dict.fromkeys(violations or []))
    v["gate_labels"] = labels
    # C-plus: labels are ranking penalty only; every assigned
    # selection may make slips. Negative EV never fences a fixture.
    v["slip_eligible"] = True
    v["slip_ineligible_reason"] = None
    # Ranking penalty: labelled legs rank below clean legs.
    v["ranking_penalty_pts"] = 25.0 * len(labels)
    # F-349: combined_score always recomputes from its breakdown
    # (validator R22); a swapped market must not keep stale score.
    _bd = v.get("score_breakdown")
    if isinstance(_bd, dict):
        # Components describe the shipped pick at its current
        # price: confidence/edge move when refresh reprices it.
        if _num(v.get("confidence")) is not None:
            _bd["confidence"] = round(_num(v.get("confidence")), 1)
        if _num(v.get("value_edge")) is not None:
            try:
                import goat_scoring as _gs_edge
                _bd["edge"] = round(
                    _gs_edge.edge_component(
                        _num(v.get("value_edge"))), 1)
            except Exception:
                pass
        _parts = [_num(_bd.get(k)) for k in
                  ("edge", "confidence", "data", "lowvar", "news")]
        if all(x is not None for x in _parts):
            # F-354: stamped weights win over the shell env -- a
            # regate without GOAT_PHASE7_OBJECTIVE must not rewrite
            # a Phase-7 total (LowVar 0.00) with OFF weights and
            # fail validator R22 (14 Dec 2026 revised rerun).
            _sw = _bd.get("weights") if isinstance(
                _bd.get("weights"), dict) else None
            if _sw and all(isinstance(_sw.get(k), (int, float))
                           for k in ("edge", "confidence", "data",
                                     "lowvar", "news")):
                _w = tuple(_sw[k] for k in (
                    "edge", "confidence", "data", "lowvar", "news"))
            else:
                try:
                    import goat_scoring as _gs
                    _w = _gs.combined_weights()
                except Exception:
                    _w = (0.40, 0.20, 0.15, 0.15, 0.10)
            _total = round(sum(a*b for a, b in zip(_w, _parts)), 2)
            _bd["total"] = _total
            # Stamp the weights actually used (F-354, completed
            # 16 Dec 2026): without the stamp, a validator shell
            # missing GOAT_PHASE7_OBJECTIVE recomputed 96 unstamped
            # verdicts with LowVar 0.15 and FAILed a correct board.
            _bd["weights"] = dict(zip(
                ("edge", "confidence", "data", "lowvar", "news"), _w))
            v["combined_score"] = _total
    if isinstance(v.get("combined_score"), (int, float)):
        v["combined_score_labelled"] = round(
            v["combined_score"] - v["ranking_penalty_pts"], 2)
        v["ranking_edge"] = v["combined_score_labelled"]
    v["verdict"] = "SELECTION"
    v["no_bet_bucket"] = None
    v["no_bet_reason"] = None
    v["no_bet_reason_code"] = None
    v["gated_reason_code"] = None
    # F-351: rationale + decision_reason regenerated from the
    # final assigned fields (assigned market, current data date,
    # THIN wording iff thin flag, final numbers). The upstream
    # pre-assignment text is preserved for audit, never printed
    # as the pick rationale.
    if coherence_gate is not None and v.get("market"):
        if v.get("rationale_basis") != "regenerated_final_fields_f351":
            if v.get("rationale"):
                v.setdefault("rationale_pre_assignment", v["rationale"])
        v["rationale"] = coherence_gate.regenerate_rationale(v, labels)
        v["rationale_basis"] = "regenerated_final_fields_f351"
        _aligned_txt = "story-aligned" if (
            story_gate is not None and story_gate.is_aligned(v)) \
            else "story-unaligned (labelled)"
        v["decision_reason"] = (
            "Assigned %s %s @ %s; confidence %.1f%% (true win), "
            "value edge %+.1f pts, EV %+.1f pts; %s; labels: %s"
            % (v.get("market"), v.get("outcome"),
               ("%.2f" % v["odds"]) if _num(v.get("odds")) else "?",
               _num(v.get("confidence")) or 0,
               _num(v.get("value_edge")) or 0,
               _num(v.get("ev_value")) or 0, _aligned_txt,
               ", ".join(labels) or "none"))
    return v


def best_aligned_candidate(v, cand_record, require_aligned=True):
    """Best story-aligned candidate at any confidence/value (F-348
    market assignment when no candidate clears the value gate).
    Ranked by EV on gate basis, then value edge, then confidence.
    Under-direction never assigned."""
    cands = []
    if isinstance(cand_record, dict):
        cands = cand_record.get("cands") or cand_record.get("candidates") or []
    elif isinstance(cand_record, list):
        cands = cand_record
    pool = []
    for raw_c in cands:
        if not isinstance(raw_c, dict):
            continue
        c = _cand_fields(raw_c)
        if c["under"] or not c["market"] or not c["outcome"]:  # rule 17
            continue
        if _is_corners_candidate(c) and not _corners_flag_on():
            continue
        if c["confidence"] is None or c["odds"] is None:
            continue
        if c["confidence"] <= 0:
            continue  # c_hat-zero probability truth, never assigned
        if require_aligned and not _aligned(c, v):
            continue
        if c.get("raw_prob") is None and c["implied_prob"] is not None \
                and c["raw_edge"] is not None:
            c["raw_prob"] = c["implied_prob"] + c["raw_edge"]
        # F-351 unconditional EV (see fallthrough_candidates).
        c["ev_value"] = coherence_gate.candidate_ev(c) \
            if coherence_gate is not None else None
        pool.append(c)
    _sp=v.get("story_pick") or {}
    pool.sort(key=lambda c: ((c["market"],c["outcome"])==(_sp.get("market"),_sp.get("outcome")),
                             c.get("ev_value") or -999,
                             c["value_edge"] or -999,
                             c["confidence"] or 0), reverse=True)
    return pool[0] if pool else None


def _record_fallthrough(report, v):
    """F-351: name every fallthrough fixture in the gate artefact.

    Count and list must always agree: the 12 Dec post-selfcheck
    artefact said fallthroughs=1 with an empty list and no named
    fixture (the F-348 labelled-assignment branches incremented
    the count without appending). Deduped by eventId -- a fixture
    fallthroughs once per gate pass however many branches touch
    it."""
    counts = report.setdefault("counts", {})
    lst = report.setdefault("fallthroughs", [])
    eid = v.get("eventId")
    if any(isinstance(x, dict) and x.get("eventId") == eid
           for x in lst):
        counts["fallthroughs"] = len(lst)
        return False
    entry = {"eventId": eid,
             "fixture": "%s v %s" % (v.get("home"), v.get("away"))}
    if isinstance(v.get("board_gate_fallthrough"), dict):
        entry.update(v["board_gate_fallthrough"])
    lst.append(entry)
    counts["fallthroughs"] = len(lst)
    return True


def _corners_flag_on():
    """Corners slip gate: corners_pricing.slip_allowed is the one
    definition (flag ON and recorded proof bar passing; env flag
    alone slips nothing). Missing sibling fails closed."""
    try:
        import corners_pricing
        return corners_pricing.slip_allowed()
    except Exception:  # noqa: BLE001 gate fails closed
        return False


def _is_corners_candidate(c):
    return (c.get("family") or "").lower() == "corners" or \
        "corner" in (c.get("market") or "").lower()


def _best_line_candidates(v):
    """Priced replacement candidates from evaluated_families
    best_lines: non-Under, never the gone shipped market, corners
    excluded while the corners flag is OFF. This is the pool the
    refresh regate can actually see -- it calls apply_board_gate
    with no candidate record, so a gone market used to strand the
    fixture as an invalid odds_check_gate no-bet (14 Dec 2026,
    FC Volendam v FC Eindhoven)."""
    gone = v.get("gated_original_pick") or {}
    gone_key = (gone.get("market"), gone.get("outcome"))
    out = []
    fams = v.get("evaluated_families") or {}
    if not isinstance(fams, dict):
        return out
    for fam, rec in fams.items():
        bl = (rec or {}).get("best_line") if isinstance(rec, dict) \
            else None
        if not isinstance(bl, dict):
            continue
        if not bl.get("market") or not bl.get("outcome") or \
                bl.get("market_id") is None or \
                not isinstance(bl.get("specifier"), str):
            continue
        if (bl.get("market"), bl.get("outcome")) == gone_key:
            continue
        c = _cand_fields({**bl, "family": fam})
        c["family"] = fam
        if c["under"] or c["odds"] is None or c["odds"] <= 1.0 or \
                c["confidence"] is None:
            continue
        if _is_corners_candidate(c) and not _corners_flag_on():
            continue
        out.append(c)
    return out


def _replacement_rank(v, c):
    """Story-aligned first, then fewest gate labels (penalty), then
    EV, value edge, confidence -- C-plus cleanest-first assignment."""
    sp = v.get("story_pick") or {}
    exact = (c["market"], c["outcome"]) == (sp.get("market"),
                                            sp.get("outcome"))
    fallthrough = any(
        isinstance(e, dict) and e.get("matched")
        and e.get("market") == c["market"]
        and e.get("outcome") == c["outcome"]
        for e in (v.get("story_fallthrough") or []))
    aligned = exact or fallthrough or _aligned(c, v)
    ev = coherence_gate.candidate_ev(c) \
        if coherence_gate is not None else None
    c["ev_value"] = ev
    labels = 0
    if (c["confidence"] or 0) < CONFIDENCE_FLOOR:
        labels += 1
    if ev is not None and ev < 0:
        labels += 1
    if (c["value_edge"] or 0) <= 0:
        labels += 1
    raw, implied = c.get("raw_prob"), c.get("implied_prob")
    if raw is not None and implied is not None:
        if raw - implied <= 0:
            labels += 1
        if raw - implied > RAW_EDGE_QUARANTINE_PTS:
            labels += 1
    if not aligned:
        labels += 1
    return (1 if exact else 0, 1 if aligned else 0, -labels,
            ev if ev is not None else -999,
            c["value_edge"] or -999, c["confidence"] or 0)


def _pick_record(market, outcome, family, story, odds, confidence,
                 ev_value, value_edge, arbitration_score, gate_labels):
    return {"market": market, "outcome": outcome, "family": family,
            "story": story, "odds": _num(odds),
            "confidence": _num(confidence),
            "ev_value": _num(ev_value), "value_edge": _num(value_edge),
            "arbitration_score": _num(arbitration_score),
            "gate_labels": list(gate_labels or []),
            "clean": not gate_labels}


def _runner_gate_labels(v, ru):
    """Same gates as the first pick, judged on the runner-up's own
    numbers. The runner-up is story-directed, so its probe carries
    itself as the story pick; the verifier block (which judged the
    first pick) does not transfer."""
    probe = dict(v)
    odds = _num(ru.get("odds"))
    conf = _num(ru.get("confidence"))
    implied = _num(ru.get("implied_prob"))
    if implied is None and odds and odds > 1:
        implied = round(100.0 / odds, 1)
    value = _num(ru.get("value_edge"))
    if value is None and conf is not None and implied is not None:
        value = round(conf - implied, 1)
    ev = _num(ru.get("ev_value"))
    if ev is None and conf is not None and odds:
        ev = round(conf / 100.0 * odds * 100.0 - 100.0, 1)
    probe.update({
        "verdict": "SELECTION", "market": ru.get("market"),
        "outcome": ru.get("outcome"),
        "market_family": ru.get("family") or ru.get("market_family"),
        "specifier": ru.get("specifier") or "", "odds": odds,
        "confidence": conf, "implied_prob": implied,
        "value_edge": value, "ev_value": ev,
        "raw_edge": _num(ru.get("raw_edge")),
        "raw_prob": _num(ru.get("raw_prob")) or conf,
        "story_pick": {"market": ru.get("market"),
                       "specifier": ru.get("specifier"),
                       "outcome": ru.get("outcome"),
                       "family": ru.get("family"),
                       "story": ru.get("story")},
        "story_exact_match": True, "story_disagrees": False,
        "story_aligned_fallthrough": False})
    probe.pop("goal_verifier", None)
    labels = selection_violations(probe)
    outcome = str(ru.get("outcome") or "")
    if (ru.get("direction") == "under"
            or outcome.strip().lower().startswith("under")
            or "Or Under" in str(ru.get("market") or "")):
        if "under_direction" not in labels:
            labels.append("under_direction")
    return labels, value, ev


def stamp_two_picks(v):
    """Slice 8: stamp the two-picks record on every fixture verdict.

    First pick = the shipped selection; runner-up = the distinct
    story-aligned second pick with confidence, odds and EV, judged
    by the same gates (gate_labels, clean). why_first_won names the
    arbitration gap when the shipped pick is the story first pick,
    and says plainly when the gate assigned a fall-through instead.
    The runner-up is never auto-promoted: promotion needs the first
    market gone, a clean runner-up and a verified booking price
    (assign_replacement). Idempotent; returns the record."""
    if not isinstance(v, dict):
        return None
    sp = v.get("story_pick") or {}
    ru = v.get("story_runner_up") or {}
    first = None
    if v.get("verdict") == "SELECTION" and v.get("market"):
        exact = (v.get("market"), v.get("outcome")) == (
            sp.get("market"), sp.get("outcome"))
        first = _pick_record(
            v.get("market"), v.get("outcome"), v.get("market_family"),
            sp.get("story") if exact else None, v.get("odds"),
            v.get("confidence"), v.get("ev_value"),
            v.get("value_edge"),
            sp.get("arbitration_score") if exact else None,
            v.get("gate_labels") or [])
        first["specifier"] = v.get("specifier") or ""
        first["story_aligned"] = bool(
            exact or v.get("story_aligned_fallthrough"))
    runner = None
    runner_reason = None
    if not ru.get("market") or not ru.get("outcome"):
        runner_reason = ("no distinct story-aligned runner-up was "
                         "priced for this fixture")
    elif first and (ru.get("market"), ru.get("outcome")) == (
            first["market"], first["outcome"]):
        runner_reason = ("runner-up is the same market and outcome "
                         "as the first pick, so there is no second "
                         "distinct pick")
    else:
        labels, value, ev = _runner_gate_labels(v, ru)
        runner = _pick_record(
            ru.get("market"), ru.get("outcome"),
            ru.get("family") or ru.get("market_family"),
            ru.get("story"), ru.get("odds"), ru.get("confidence"),
            ev, value, ru.get("arbitration_score"), labels)
        runner["story_aligned"] = True
        runner["specifier"] = ru.get("specifier") or ""
    if first is None:
        why = ("No first pick shipped for this fixture (%s); the "
               "runner-up is shown for the record and is never "
               "auto-promoted." % (v.get("no_bet_reason_code")
                                   or "no bet"))
    elif runner is None:
        why = "First pick stands alone: %s." % runner_reason
    elif (first["arbitration_score"] is not None
          and runner["arbitration_score"] is not None):
        why = ("First pick won on story arbitration %.2f to %.2f "
               "(confidence %s%% at %s, EV %s pts, against runner-up "
               "%s%% at %s, EV %s pts); both are story-aligned and "
               "the runner-up faced the same gates."
               % (first["arbitration_score"],
                  runner["arbitration_score"],
                  _fmt(first["confidence"]), ("%.2f" % first["odds"] if first["odds"] else "unknown"),
                  _fmt(first["ev_value"]),
                  _fmt(runner["confidence"]), ("%.2f" % runner["odds"] if runner["odds"] else "unknown"),
                  _fmt(runner["ev_value"])))
    else:
        why = ("First pick is the board selection after the gates; "
               "the story runner-up (%s %s, confidence %s%% at %s, "
               "EV %s pts) is the next story-aligned market and "
               "faced the same gates."
               % (_display_market_name(runner["market"],
                                       runner.get("specifier")),
                  runner["outcome"],
                  _fmt(runner["confidence"]), ("%.2f" % runner["odds"] if runner["odds"] else "unknown"),
                  _fmt(runner["ev_value"])))
    prior = v.get("two_picks") or {}
    record = {"first": first, "runner_up": runner,
              "runner_up_reason": runner_reason,
              "why_first_won": why, "auto_promote": False,
              "promoted_runner_up": bool(
                  prior.get("promoted_runner_up")),
              "promotion_policy": (
                  "never auto-promoted over a standing first pick; "
                  "promotion only when the first market is gone, "
                  "the runner-up is clean under the same gates, "
                  "and its live booking price verifies")}
    v["two_picks"] = record
    return record


def assign_replacement(v, price_fn=None, market_gone=False):
    """Assign the best story-aligned / penalty-ranked replacement
    market when the shipped market is gone (C-plus: every fixture
    with markets and data gets a market; a gone market is a pivot,
    never an odds_check_gate no-bet). Never Under (candidates are
    pre-filtered). price_fn(c) -> (odds, implied|None) verifies the
    candidate against a fresh payload, or None when that market is
    also gone; without price_fn the recorded best_line price stands
    (booking live-checks gone/buffer). Returns True when assigned.

    Slice 8 promotion guard: a standing first pick is never replaced
    here. The story runner-up is auto-promoted only when the first
    market is gone (market_gone), the runner-up is clean under the
    same gates, and price_fn verifies its live booking price; in
    every other case the runner-up candidate is excluded from the
    replacement pool (other story-aligned markets still assign)."""
    if v.get("verdict") == "SELECTION" and v.get("market") \
            and not market_gone:
        return False
    stamp_two_picks(v)
    _ru = (v.get("two_picks") or {}).get("runner_up") or {}
    _ru_key = (_ru.get("market"), _ru.get("outcome"))
    _promote_ok = bool(market_gone and price_fn is not None
                       and _ru and _ru.get("clean"))
    cands = _best_line_candidates(v)
    if _ru.get("market"):
        cands = [c for c in cands
                 if (c.get("market"), c.get("outcome")) != _ru_key
                 or _promote_ok]
    if not cands:
        return False
    cands.sort(key=lambda c: _replacement_rank(v, c), reverse=True)
    if _promote_ok:
        cands.sort(key=lambda c: (c.get("market"),
                                  c.get("outcome")) == _ru_key,
                   reverse=True)
    gone = v.get("gated_original_pick") or {}
    if not gone.get("market") and v.get("market"):
        gone = {"market": v.get("market"),
                "outcome": v.get("outcome"), "odds": v.get("odds")}
        v["gated_original_pick"] = gone
    for c in cands:
        if price_fn is not None:
            priced = price_fn(c)
            if not priced:
                continue
            c = dict(c)
            c["odds"] = priced[0]
            if len(priced) > 1 and priced[1] is not None:
                c["implied_prob"] = priced[1]
        # DC/DNB replacements need structured p_win/p_draw or the
        # validator R25 EV check cannot verify the leg. The verdict
        # carries the fixture 1X2 basis; carry it into the candidate
        # only when it is consistent with the candidate raw prob.
        if c.get("p_win") is None or c.get("p_draw") is None:
            _pw, _pd = _num(v.get("p_win")), _num(v.get("p_draw"))
            _raw = (c.get("raw_prob") or 0) / 100.0
            _out = (c.get("outcome") or "").strip()
            _fam = (c.get("family") or "").lower()
            # Stored p_win is the selected side's win probability
            # on the shipped pick, not always P(home): a DC X2
            # verdict carries p_win=P(away). The candidate raw
            # prob decides which reading is consistent, and the
            # stamped split uses validator semantics (p_win is
            # P(home) for 1X, P(away) for X2, the selected side
            # for DNB). Assuming P(home) stranded the Dinamo U19
            # resurrection as a false nonsenior_thin no-bet at
            # Data 55 (16 Dec 2026, validator R21).
            _stamp = None
            if _pw is not None and _pd is not None and _raw:
                _other = 1.0 - _pw - _pd
                if _out in ("Home or Away", "12"):
                    if abs((1 - _pd) - _raw) < 0.02:
                        _stamp = (_pw, _pd)
                elif _out in ("Home or Draw", "1X"):
                    if abs((_pw + _pd) - _raw) < 0.02:
                        _stamp = (_pw, _pd)
                    elif abs((1 - _pw) - _raw) < 0.02 and _other > 0:
                        _stamp = (round(_other, 4), _pd)
                elif _out in ("Draw or Away", "X2"):
                    if abs((_pw + _pd) - _raw) < 0.02:
                        _stamp = (_pw, _pd)
                    elif abs((1 - _pw) - _raw) < 0.02 and _other > 0:
                        _stamp = (round(_other, 4), _pd)
                elif _fam == "draw_no_bet" and _out in ("Home",
                                                         "Away"):
                    if _pd < 1 and abs(
                            _pw / (1 - _pd) - _raw) < 0.02:
                        _stamp = (_pw, _pd)
                    elif _pd < 1 and _other > 0 and abs(
                            _other / (1 - _pd) - _raw) < 0.02:
                        _stamp = (round(_other, 4), _pd)
            if _stamp is not None:
                c = dict(c)
                c["p_win"], c["p_draw"] = _stamp
            elif _fam in ("double_chance", "draw_no_bet"):
                continue  # R25-unverifiable DC/DNB: not assignable
        _snapshot = copy.deepcopy(v)
        _swap_to(v, c, ["odds_check_gate_replacement"],
                 reason="shipped market gone at fresh odds check; "
                        "replacement assigned (C-plus)")
        v["verdict"] = "SELECTION"
        # R19 (15 Dec final board): a gone-market replacement is
        # an Under pivot only when the gone market was itself
        # Under-direction. Recording every replacement as a pivot
        # (original "None None" on upstream no-bets, a non-Under
        # original on gone markets) FAILed R19 on truthful boards.
        _prior_pivot = _snapshot.get("pivot_record") or {}
        _gone_label = ("%s %s" % (gone.get("market"),
                                  gone.get("outcome"))
                       if gone.get("market") else None)
        if _prior_pivot.get("original_under_market"):
            v["pivoted"] = True
            v["pivot_record"] = _prior_pivot
        elif _gone_label and _is_under_market(
                gone.get("market"), gone.get("outcome")):
            v["pivoted"] = True
            v["pivot_record"] = {
                "original_under_market": _gone_label,
                "pivoted_to": "%s %s" % (v.get("market"),
                                         v.get("outcome")),
                "reason": "shipped Under market no longer offered "
                          "at fresh odds check; best story-aligned "
                          "/ penalty-ranked non-Under replacement "
                          "assigned (C-plus)"}
        else:
            v["pivoted"] = False
            v.pop("pivot_record", None)
            v["replacement_record"] = {
                "original_market": _gone_label,
                "replaced_with": "%s %s" % (v.get("market"),
                                            v.get("outcome")),
                "reason": "shipped market no longer offered at "
                          "fresh odds check; best story-aligned / "
                          "penalty-ranked replacement assigned, "
                          "never Under (C-plus)"
                          if _gone_label else
                          "upstream no-bet with markets and data; "
                          "best story-aligned / penalty-ranked "
                          "market assigned, never Under (C-plus)"}
        if price_fn is None:
            # Priced from the recorded best_line, not a fresh
            # snapshot: the board must reprice this leg in the
            # current snapshot before slips or booking (R32).
            v["needs_odds_refresh"] = True
            v.pop("odds_snapshot_id", None)
            v.pop("odds_snapshot_carried", None)
        _label_selection(v, selection_violations(v))
        if _prob_truth_violations(v):
            # c_hat 0 / probability-truth defects never ship, even
            # labelled (15 Dec Zaragoza): try the next candidate.
            v.clear()
            v.update(_snapshot)
            continue
        _was_runner = (c.get("market"), c.get("outcome")) == _ru_key \
            and bool(_ru.get("market"))
        stamp_two_picks(v)
        if _was_runner:
            v["two_picks"]["promoted_runner_up"] = True
            v["two_picks"]["why_first_won"] = (
                "Runner-up promoted only because the first market "
                "was gone, the runner-up was clean under the same "
                "gates, and its live booking price verified at %s."
                % ("%.2f" % v["odds"] if _num(v.get("odds"))
                   else "unknown"))
        return True
    return False


def _is_corners_verdict(v):
    return _is_corners_candidate({"family": v.get("market_family"),
                                  "market": v.get("market")})


def _arbiter_locked(v):
    """True when Arbiter has signed this row's decision.

    Arbiter chooses one of the two engine picks, or records no
    pick. Downstream gates may label that decision and rank it.
    They must never fall through to a third market, assign a pick
    over an Arbiter no bet, or strip the final to no bet. A banned
    or structurally defective final stays visible so validator
    and checklist withhold by name instead of a gate silently
    substituting a different selection. On 24 Dec 2026 this gate
    replaced 45 of 52 Arbiter finals because finals that differed
    from the story pick were treated as story-unaligned fallthrough
    candidates.
    """
    arbiter = v.get("arbiter") if isinstance(v, dict) else None
    if not isinstance(arbiter, dict) or arbiter.get("mode") != "live":
        return False
    final = arbiter.get("final_pick")
    if isinstance(final, dict) and final.get("market"):
        return ((v.get("market"), str(v.get("specifier") or ""),
                 v.get("outcome"))
                == (final.get("market"),
                    str(final.get("specifier") or ""),
                    final.get("outcome")))
    return bool(arbiter.get("chosen_engine")
                or arbiter.get("goat_decision")
                or arbiter.get("oracle_decision"))


def _replace_or_shadow_corners(v, cand_record, counts):
    """Corners flag OFF at verdict level: replace a corners SELECTION
    with the best non-corners market (story-aligned first), or stamp
    it shadow-labelled when no non-corners market exists. A plain
    corners selection never leaves this gate while the flag is OFF."""
    if not _is_corners_verdict(v) or _corners_flag_on():
        v.pop("corners_shadow", None)
        return False
    if _arbiter_locked(v):
        # Label the signed final as shadow. Never replace it.
        v["corners_shadow"] = True
        v["corners_shadow_reason"] = (
            "corners flag OFF or proof bar unrecorded/unmet: "
            "Arbiter final labelled shadow, never replaced")
        counts["corners_shadow"] = counts.get("corners_shadow", 0) + 1
        return False
    pool = fallthrough_candidates(v, cand_record)
    cand = pool[0] if pool else best_aligned_candidate(
        v, cand_record, require_aligned=False)
    if cand is None:
        lines = _best_line_candidates(v)
        if lines:
            lines.sort(key=lambda c: _replacement_rank(v, c),
                       reverse=True)
            cand = lines[0]
    if cand is not None:
        original = "%s %s" % (v.get("market"), v.get("outcome"))
        _swap_to(v, cand, ["corners_flag_off"],
                 reason="corners flag OFF: corners selection replaced "
                        "by best non-corners market")
        v["corners_replaced_from"] = original
        v.pop("corners_shadow", None)
        counts["corners_replaced"] = counts.get("corners_replaced", 0) + 1
        return True
    v["corners_shadow"] = True
    v["corners_shadow_reason"] = (
        "corners flag OFF or proof bar unrecorded/unmet: shadow only, "
        "no non-corners market priced; never a slip leg")
    counts["corners_shadow"] = counts.get("corners_shadow", 0) + 1
    return False


def apply_board_gate(verdicts, candidates_by_id=None, events_by_id=None,
                     early_exempt=True, defer_odds_refresh=True):
    """Apply Batch A in place; return the gate report.

    early_exempt=True (main merge): early-pass picks with a
    booked signal (early_booked, stamped from the early booking
    record by stamp_early_booked) are recorded, never rewritten.
    early_pass_done alone never exempts (19 Dec 2026 withheld:
    0 booked legs, 8 picks treated as booked), and probability
    truth is never exempt. early_exempt=False
    (early merge, before booking): early-pass selections are gated
    exactly like main-board selections -- the D-63 cohort audit found
    early picks the worst cohort (-66.1% ROI) precisely because they
    shipped exempt."""
    if story_gate is None:
        # Fail closed, never silently unlabelled: without story_gate
        # this gate cannot stamp story_unaligned/no_story_pick, and
        # the validator (which imports story_gate from the live dir)
        # then FAILs the board as unlabelled. That is exactly how
        # the 15 Dec 2026 early pass WITHHELD: story_gate.py was
        # missing from gate_modules_manifest.json, so it never synced
        # into the run folder. A missing gate module is a WITHHELD
        # board, not a quietly weaker gate.
        raise ImportError(
            "story_gate unavailable — board gate cannot label story "
            "violations; sync the gate module set "
            "(gate_modules_manifest.json) into the run folder")
    candidates_by_id = candidates_by_id or {}
    events_by_id = events_by_id or {}
    report = {"counts": {"verdicts": len(verdicts), "selections_before": 0,
                         "selections_after": 0, "fallthroughs": 0,
                         "longshot_watch": 0, "quarantined": 0,
                         "negative_edge_blocked": 0,
                         "story_against_blocked": 0,
                         "reserve_reclassified": 0,
                         "equal_lambda_flagged": 0,
                         "no_bet_reasons_written": 0},
              "longshot_watch": [], "quarantined": [], "fallthroughs": [],
              "needs_odds_refresh": [],
              "buckets": {}}
    counts = report["counts"]
    for v in verdicts:
        if not isinstance(v, dict):
            continue
        cand_record = candidates_by_id.get(v.get("eventId"))
        event = events_by_id.get(v.get("eventId"))
        # Level classification first: it feeds routing and buckets.
        # F-351: youth/Juvenil/U17-U23 never levelled Senior.
        _lvl = classify_level(v.get("league"), v.get("home"),
                              v.get("away"))
        if _lvl != "Senior" and (v.get("level") or "Senior") == "Senior":
            v["original_level"] = v.get("level")
            v["level"] = _lvl
            counts["reserve_reclassified"] += 1
            counts["level_reclassified"] = \
                counts.get("level_reclassified", 0) + 1
        elif not str(v.get("level") or "").strip():
            # Stamp the classified level (Senior included). Early
            # verdicts carried level=None for Senior fixtures, so
            # acq-identity FAILed blocking once the early checklist
            # paired the right events file (19 Dec 2026).
            v["level"] = _lvl
        # Phantom first, and again after reconcile: story
        # propagation can re-add a story pick to the row, and
        # no priced candidate may resurrect it below.
        _convert_phantom(v)
        if data_honesty is not None:
            data_honesty.reconcile(v, event=event)
        _convert_phantom(v)
        eq, pair = equal_lambda(v, cand_record)
        if eq:
            v["data_void_equal_lambda"] = True
            v["equal_lambda"] = list(pair)
            counts["equal_lambda_flagged"] += 1
        if v.get("verdict") == "SELECTION":
            counts["selections_before"] += 1
            if not _early_exempt_pick(v, early_exempt):
                _replace_or_shadow_corners(v, cand_record, counts)
            elif _is_corners_verdict(v) and not _corners_flag_on():
                # Booked early pick: never rewritten, but labelled.
                v["corners_shadow"] = True
            if coherence_gate is not None and not \
                    _early_exempt_pick(v, early_exempt):
                coherence_gate.normalise(v)
            violations = selection_violations(v)
            _exc = _no_market_or_data(v, cand_record)
            if _exc in ("no_data", "srl", "kicked_off",
                        "buffer") and \
                    "data_thin" not in violations:
                violations = violations + ["data_thin"]
            if violations and _early_exempt_pick(v, early_exempt) \
                    and not _prob_truth_names(violations):
                # Probability truth is never exempt, booked or
                # not: it falls through to repair or NO_BET below.
                # Already booked in the overnight early pass: the merge
                # must not rewrite a booked pick. Recorded, not gated.
                v["board_gate_early_exempt"] = violations
                counts["early_exempt"] = counts.get("early_exempt", 0) + 1
                # Exempt from rewriting is not exempt from labelling:
                # validator R27 FAILs any shipped violation missing
                # from gate_labels (14 Dec 2026: 12 unlabelled on the
                # 6 early fixtures). Stamp labels + ranking penalty
                # truthfully; the booked pick itself is untouched.
                _label_selection(v, violations)
                violations = []
            if violations and _arbiter_locked(v):
                # Arbiter signed this exact pick. Gate failures are
                # labels and ranking penalty only. Banned or
                # structurally defective finals remain visible for
                # validator and checklist to withhold by name.
                _label_selection(v, violations)
                counts["arbiter_final_locked"] = counts.get(
                    "arbiter_final_locked", 0) + 1
                counts["labelled_selections"] = counts.get(
                    "labelled_selections", 0) + 1
                violations = []
            if violations and v.get("market") and not _no_market_or_data(v, cand_record):
                _cur={"market":v.get("market"),"outcome":v.get("outcome"),
                      "family":v.get("market_family"),"story_aligned":None}
                _sp=v.get("story_pick") or {}
                _exact=(v.get("market"),v.get("outcome"))==(_sp.get("market"),_sp.get("outcome"))
                _under="under" in str(v.get("outcome") or "").strip().lower() or "Or Under" in str(v.get("market") or "")
                _prob_truth = coherence_gate is not None and any(
                    x in coherence_gate.PROBABILITY_TRUTH_VIOLATIONS
                    for x in violations)
                if (_exact or _current_aligned(v)) and not _under \
                        and not _prob_truth:
                    # C-plus: story assignment stands; gates label+penalise only.
                    # Probability-truth violations are structural:
                    # they fall through to a clean candidate or
                    # NO_BET, never ship labelled (c_hat 0, 15 Dec).
                    _label_selection(v, violations)
                    counts["labelled_selections"]=counts.get("labelled_selections",0)+1
                    violations=[]
            if violations:
                if "raw_edge_quarantine" in violations:
                    # Quarantined and recorded even when a fall-through
                    # candidate rescues the fixture: the maths error
                    # must stay visible, not be silently swapped away.
                    pick = {"eventId": v.get("eventId"),
                            "fixture": "%s v %s" % (v.get("home"),
                                                    v.get("away")),
                            "market": v.get("market"),
                            "outcome": v.get("outcome"),
                            "odds": v.get("odds"),
                            "confidence": v.get("confidence"),
                            "value_edge": v.get("value_edge"),
                            "raw_edge": v.get("raw_edge"),
                            "violations": violations}
                    v["quarantined_pick"] = pick
                    report["quarantined"].append(pick)
                    counts["quarantined"] += 1
                # F-347: iterate the ranked aligned pool until one
                # candidate passes the full gate. Single-shot rescue
                # killed 85 fixtures on 12 Dec whose top candidate
                # failed (preview-lean side, coherence basis) while
                # the next aligned candidate was never tried.
                _snapshot = dict(v)
                _orig_violations = list(violations)
                _first_aligned = None
                for cand in fallthrough_candidates(
                        v, cand_record,
                        prefer_min_odds=SHORT_ODDS_THRESHOLD):
                    v.clear()
                    v.update(_snapshot)
                    if _first_aligned is None:
                        _first_aligned = cand
                    _swap_to(v, cand, _orig_violations)
                    violations = selection_violations(v)
                    if not violations:
                        _record_fallthrough(report, v)
                        break
                else:
                    # No candidate passed: restore the gated pick so
                    # the no-bet record names it truthfully, with
                    # its original violations.
                    if _snapshot.get("market") is not None:
                        _attempted = v.get("board_gate_fallthrough")
                        _rej = v.get("fallthrough_rejections")
                        _pool = v.get("fallthrough_pool_size")
                        v.clear()
                        v.update(_snapshot)
                        if _attempted:
                            v["board_gate_fallthrough"] = _attempted
                        if _rej is not None:
                            v["fallthrough_rejections"] = _rej
                            v["fallthrough_pool_size"] = _pool
                        violations = _orig_violations
                if violations and not _no_market_or_data(v, cand_record):
                    # F-348: assign best story-aligned market, label
                    # the gate failures, slip-ineligible. Prefer the
                    # top aligned candidate over a non-aligned gated
                    # pick; keep an aligned gated pick as-is.
                    _cur = {"market": v.get("market"),
                            "outcome": v.get("outcome"),
                            "family": v.get("market_family"),
                            "story_aligned": None}
                    if _first_aligned is not None and \
                            not _current_aligned(v):
                        _rej = v.get("fallthrough_rejections")
                        _pool = v.get("fallthrough_pool_size")
                        _snap2 = dict(_snapshot)
                        v.clear(); v.update(_snap2)
                        _swap_to(v, _first_aligned, _orig_violations)
                        if _rej is not None:
                            v["fallthrough_rejections"] = _rej
                            v["fallthrough_pool_size"] = _pool
                        violations = selection_violations(v)
                        _record_fallthrough(report, v)
                    elif _first_aligned is None:
                        _best = best_aligned_candidate(v, cand_record)
                        if _best is not None and not _current_aligned(v):
                            _swap_to(v, _best, _orig_violations)
                            violations = selection_violations(v)
                            _record_fallthrough(report, v)
                    if _prob_truth_violations(v):
                        # Probability truth is structural: never
                        # label-ship c_hat 0 (15 Dec Zaragoza was
                        # promoted by the self-check, then the
                        # post-gate withheld the board). Strip to
                        # NO_BET; the resurrection below assigns
                        # the best clean market or none.
                        _strip_pick(v)
                        v["no_bet_reason_code"] = "no_data"
                        v["no_bet_bucket"] = "no_data"
                        v["no_bet_reason"] = (
                            "No bet (no_data): every assigned "
                            "market carried a probability-truth "
                            "defect (c_hat 0) and no clean "
                            "replacement market is priced.")
                        counts["prob_truth_stripped"] = counts.get(
                            "prob_truth_stripped", 0) + 1
                    else:
                        _label_selection(v, violations)
                        counts["labelled_selections"] = counts.get(
                            "labelled_selections", 0) + 1
                    violations = []
                if violations:
                    pick = {"eventId": v.get("eventId"),
                            "fixture": "%s v %s" % (v.get("home"),
                                                    v.get("away")),
                            "market": v.get("market"),
                            "outcome": v.get("outcome"),
                            "odds": v.get("odds"),
                            "confidence": v.get("confidence"),
                            "value_edge": v.get("value_edge"),
                            "raw_edge": v.get("raw_edge"),
                            "violations": violations}
                    if "data_score_divergence" in violations or \
                            "data_thin" in violations:
                        counts["data_honesty_blocked"] = counts.get(
                            "data_honesty_blocked", 0) + 1
                        rule = ("data honesty gate: published data "
                                "score %s (verdict %s vs story %s, "
                                "divergence %s pts, thin=%s); no "
                                "data-thin or divergently scored "
                                "selection ships" % (
                                    _fmt(_num(v.get(
                                        "data_score_published"))),
                                    _fmt(_num(v.get(
                                        "verdict_data_score"))),
                                    _fmt(_num(v.get("story_data_100"))),
                                    _fmt(_num(v.get(
                                        "data_score_divergence"))),
                                    v.get("thin_data")))
                        bucket, code = "no_data", "data_honesty_gate"
                    elif "raw_edge_quarantine" in violations:
                        rule = ("raw-edge quarantine: claimed raw "
                                "edge %s pts > %g, labelled"
                                % (_fmt(coherence_gate.claimed_raw_edge(v)
                                        if coherence_gate else None),
                                   RAW_EDGE_QUARANTINE_PTS))
                        bucket = "no_value"
                        code = "edge_quarantine"
                    elif any(x in violations for x in (
                            "raw_edge_nonpositive", "negative_ev",
                            "evidence_delta_gt_10",
                            "odds_implied_only")):
                        counts["coherence_blocked"] = counts.get(
                            "coherence_blocked", 0) + 1
                        rule = ("coherence gate (F-326): %s -- value "
                                "judged on calibrated c_hat %s%%, raw "
                                "edge %s pts, EV %s pts; uplift-only, "
                                "negative-EV and evidence-contradicted "
                                "picks never ship"
                                % (", ".join(violations),
                                   _fmt(_num(v.get("c_hat"))),
                                   _fmt(_num(v.get("raw_edge"))),
                                   _fmt(_num(v.get("ev_value")))))
                        bucket, code = "no_value", "coherence_gate"
                    elif "negative_value_edge" in violations:
                        counts["negative_edge_blocked"] += 1
                        rule = ("negative value edge (%s pts) never "
                                "ships" % _fmt(_num(v.get("value_edge"))))
                        bucket, code = "no_value", "no_value"
                    elif "story_against_without_reason" in violations \
                            and "below_confidence_floor" not in violations:
                        counts["story_against_blocked"] += 1
                        rule = ("pick against the preview/model lean "
                                "with no written data-backed "
                                "story_override_reason")
                        bucket = "story_value_conflict"
                        code = "story_value_conflict"
                    else:
                        v["longshot_watch"] = pick
                        report["longshot_watch"].append(pick)
                        counts["longshot_watch"] += 1
                        if "story_against_without_reason" in violations:
                            counts["story_against_blocked"] += 1
                        rule = ("confidence floor: %s%% < %g%% ships "
                                "only as longshot_watch, never a board "
                                "selection or slip leg"
                                % (_fmt(_num(v.get("confidence"))),
                                   CONFIDENCE_FLOOR))
                        bucket, code = "longshot_watch", "longshot_watch"
                    _exc_code = _cplus_no_bet_code(v, cand_record, code)
                    if _exc_code is not None and _exc_code != code:
                        v["gated_reason_code"] = code
                        code = _exc_code
                        if code in BUCKETS:
                            bucket = code
                        elif code == "buffer":
                            # Buffer rows carry the kicked off
                            # bucket everywhere else on the
                            # board; the code keeps the truthful
                            # wall clock label.
                            bucket = "kicked_off"
                    _strip_pick(v)
                    v["no_bet_reason_code"] = code
                    v["no_bet_reason"] = None
                    write_no_bet_reason(v, bucket, rule, cand_record,
                                        event, keep_prefix=False)
                    counts["no_bet_reasons_written"] += 1
            if v.get("verdict") == "SELECTION" \
                    and not _early_exempt_pick(v, early_exempt):
                # D-63 C1 short-odds preference (not a floor): swap a
                # <=1.10 pick only to a story-aligned candidate priced
                # above 1.10 with positive value edge at >=40%
                # confidence; otherwise the short pick ships unchanged.
                # Early-pass booked picks are exempt (never rewritten).
                odds = _num(v.get("odds"))
                if False:  # C-plus: odds preference never rewrites story assignment
                    cand = fallthrough_candidate(
                        v, cand_record,
                        min_odds=SHORT_ODDS_THRESHOLD)
                    if cand is not None:
                        snapshot = dict(v)
                        _swap_to(v, cand, ["short_odds_preference"],
                                 reason="short_odds_preference")
                        if selection_violations(v):
                            v.clear()
                            v.update(snapshot)
                        else:
                            counts["short_odds_swaps"] = \
                                counts.get("short_odds_swaps", 0) + 1
                            _record_fallthrough(report, v)
            if v.get("verdict") == "SELECTION":
                # F-349: refresh labels/eligibility on every selection
                # (self-check swaps included), except booked early picks.
                if not _early_exempt_pick(v, early_exempt):
                    _label_selection(v, selection_violations(v))
                counts["selections_after"] += 1
        if v.get("verdict") == "NO_BET" and \
                not _arbiter_locked(v) and \
                not _no_market_or_data(v, cand_record):
            # F-348: upstream No bet with markets+data gets its best
            # story-aligned market assigned, gate-labelled.
            _best = best_aligned_candidate(v, cand_record) or best_aligned_candidate(v, cand_record, require_aligned=False)
            _assigned = False
            if _best is not None:
                _snap_nb = copy.deepcopy(v)
                v["verdict"] = "SELECTION"
                _swap_to(v, _best, ["upstream_no_bet_market_assigned"])
                _label_selection(
                    v, selection_violations(v)
                    or ["upstream_no_bet_market_assigned"])
                if _prob_truth_violations(v):
                    v.clear()
                    v.update(_snap_nb)
                else:
                    _assigned = True
                    counts["labelled_selections"] = counts.get(
                        "labelled_selections", 0) + 1
                    counts["selections_after"] += 1
            if not _assigned and assign_replacement(v):
                # Gone shipped market / upstream no-bet with priced
                # best_lines but no candidate record (refresh
                # regate): assign, never strand as odds_check_gate.
                counts["labelled_selections"] = counts.get(
                    "labelled_selections", 0) + 1
                counts["selections_after"] += 1
                counts["replacement_assignments"] = counts.get(
                    "replacement_assignments", 0) + 1
        if v.get("verdict") == "NO_BET":
            if not v.get("no_bet_bucket"):
                bucket = classify_bucket(v)
                code = v.get("no_bet_reason_code")
                rule = {"kicked_off": "fixture kicked off before the "
                        "board was built",
                        "nonsenior_thin": "non-senior fixture with "
                        "thin data",
                        "no_data": "thin/absent data: no market can "
                        "be priced honestly",
                        "story_value_conflict": "story and value "
                        "point different ways; no story-aligned market "
                        "with positive calibrated edge",
                        "no_value": "no story-aligned market with "
                        "positive calibrated edge"}[bucket]
                write_no_bet_reason(v, bucket, rule, cand_record, event)
                counts["no_bet_reasons_written"] += 1
                if code in (None, "no_positive_edge", "data_void",
                            "d42_non_senior", "d42_no_story"):
                    v["no_bet_reason_code"] = bucket
            # C-plus code contract: gate/bucket causes never ship as
            # no_bet_reason_code when an exception applies (12 Dec
            # coherence_gate an-rule21 FAIL); cause kept for audit.
            _gate_code = v.get("no_bet_reason_code")
            _exc_code = _cplus_no_bet_code(v, cand_record, _gate_code)
            if _exc_code is not None and _exc_code != _gate_code:
                if _gate_code:
                    v["gated_reason_code"] = _gate_code
                v["no_bet_reason_code"] = _exc_code
                # Bucket and reason text name the shipped code,
                # never the superseded gate cause (17 Dec: bucket
                # and text said nonsenior_thin, code said
                # no_markets, neither matched the other).
                if _exc_code in BUCKETS:
                    v["no_bet_bucket"] = _exc_code
                _reason = v.get("no_bet_reason") or ""
                for _old in (_gate_code, "nonsenior_thin"):
                    if _old and _reason.startswith(
                            "No bet (%s):" % _old):
                        v["no_bet_reason"] = (
                            "No bet (%s):" % _exc_code
                            + _reason[len("No bet (%s):" % _old):])
                        break
            if v.get("market") is not None \
                    or v.get("confidence") is not None:
                _strip_pick(v)
            report["buckets"][v["no_bet_bucket"]] = \
                report["buckets"].get(v["no_bet_bucket"], 0) + 1
        reconcile_reasons(v)
    # Final de-vig reprice (14 Dec audit slice 2): this gate is a
    # pick-changing stage (fall-through swaps, post-self-check
    # promotion), so it reprices live de-vig for the shipped picks
    # before returning. Selections whose implied moved are
    # renormalised and relabelled so confidence/edges/rationale
    # describe the same basis. Without events, swapped picks keep
    # their cleared fields (see _swap_to) -- never stale.
    if events_by_id:
        try:
            import p0_live as _p0
            _rep, _recs = _p0.reprice_devig(
                verdicts, events_by_id, stage="board_gate_final")
            report["devig_reprice"] = _rep
            report["devig_records"] = _recs
            _changed = set(_rep["changed_event_ids"])
            for v in verdicts:
                if isinstance(v, dict) \
                        and v.get("verdict") == "SELECTION" \
                        and v.get("eventId") in _changed \
                        and not _early_exempt_pick(v, early_exempt):
                    if coherence_gate is not None:
                        coherence_gate.normalise(v)
                    _label_selection(v, selection_violations(v))
        except Exception as _dv_e:  # never ship stale silently
            report["devig_reprice"] = {"error": type(_dv_e).__name__}
            for v in verdicts:
                if isinstance(v, dict) \
                        and v.get("verdict") == "SELECTION" \
                        and v.get("devig_stale_cleared"):
                    v["p_fair_live"] = None
                    v["edge_live_pts"] = None
                    v["devig_method_live"] = None
    if gate_shadow is not None:
        # F-340: single root-cause accounting + data=35 record-only
        # shadow tier. Neither changes a verdict or a threshold.
        report["root_causes"] = gate_shadow.annotate_root_causes(verdicts)
        report["shadow_tier"] = gate_shadow.annotate_shadow_tier(verdicts)
    # Slice 8: every fixture leaves the gate with its two-picks
    # record (first + story runner-up, or the reason there is no
    # runner-up), stamped on the final shipped pick.
    for v in verdicts:
        if isinstance(v, dict):
            stamp_two_picks(v)
    # Final relabel (19 Dec 2026, Vonds): an audit or price can
    # flip after the per-selection labelling above. Stamp every
    # selection once more, booked early picks included, so the
    # labels describe the board that actually leaves the gate.
    # Labelling never rewrites the pick itself.
    for v in verdicts:
        if isinstance(v, dict) and v.get("verdict") == "SELECTION":
            _final = selection_violations(v)
            _label_selection(v, _final)
            if _early_exempt_pick(v, early_exempt) and _final:
                # Probability truth is never exempt, even on a booked
                # early pick; the exempt list records only the other
                # violations the booked board may leave standing.
                _exempt = [x for x in _final
                           if x not in _prob_truth_names(_final)]
                if _exempt:
                    v["board_gate_early_exempt"] = _exempt
                else:
                    v.pop("board_gate_early_exempt", None)
    # F-351: count and named list always agree in the artefact.
    counts["fallthroughs"] = len(report["fallthroughs"])
    return report


def gate_early_verdicts(verdicts, candidates_by_id=None,
                        events_by_id=None):
    """Gate early-pass verdicts at early-merge time, before booking.

    Same Batch A rules as the main board (40% floor, story agreement,
    raw-edge cap, negative-edge hard gate) with no early exemption:
    at this point nothing is booked yet, so a violating pick falls
    through or becomes a labelled longshot_watch / NO_BET and never
    reaches an early slip. Returns the gate report."""
    return apply_board_gate(verdicts, candidates_by_id, events_by_id,
                            early_exempt=False)


def remaining_violations(verdicts):
    """R27-shape violations still on the board after gating.

    A shipped SELECTION must carry no gate violation (early-pass
    picks already booked overnight are the one recorded exemption:
    ``board_gate_early_exempt``); a NO_BET must carry no
    market/confidence and a written reason. Anything returned here
    means the board must not reach slips or booking."""
    out = []
    for v in verdicts:
        if not isinstance(v, dict):
            continue
        tag = "%s v %s (%s)" % (v.get("home"), v.get("away"),
                                v.get("eventId"))
        if v.get("verdict") == "SELECTION":
            if _early_exempt_pick(v) \
                    and v.get("board_gate_early_exempt") \
                    and not _prob_truth_violations(v):
                continue
            _labels = set(v.get("gate_labels") or [])
            for violation in selection_violations(v):
                # F-349: labelled board-only selections carry gate
                # labels by design; only unlabelled/eligible
                # violations remain blocking.
                if violation in _labels and not (
                        coherence_gate is not None and violation in
                        coherence_gate.PROBABILITY_TRUTH_VIOLATIONS):
                    continue  # C-plus labelled = penalty only
                out.append("%s: shipped selection violates %s"
                           % (tag, violation))
        elif v.get("verdict") == "NO_BET":
            if v.get("market") is not None \
                    or v.get("confidence") is not None:
                out.append("%s: NO_BET carries market/confidence (%s/%s)"
                           % (tag, v.get("market"), v.get("confidence")))
            if not str(v.get("no_bet_reason") or "").strip():
                out.append("%s: NO_BET with no written reason" % tag)
    out.extend(reason_mismatches(verdicts))
    return out


def _path_date(*paths):
    """Run date named by a verdicts filename or run folder, else None."""
    import re
    for path in paths:
        match = re.search(r"(20\d{2}-\d{2}-\d{2})",
                          os.path.basename(str(path or "")))
        if match:
            return match.group(1)
    return None


def _load_events(run_dir, date=None, requested=None):
    """Load event inventory through the one priced snapshot home.

    Fresh events_fresh_<date>.json wins over stale events.json. Asking
    for events.json while a fresh snapshot exists is a named refusal.
    Missing inventory still returns {} so old fixtures behave as before.
    """
    import priced_snapshot
    return priced_snapshot.load_events_by_id(
        run_dir, date=date, requested=requested)


def gate_board_file(verdicts_path, run_dir=None, report_path=None):
    """Gate a verdicts.json file in place, fail-closed (F-322).

    The merge-time gate runs before the engine self-check; the
    self-check's swaps then promote a board that was never gated
    (11 Dec 2026 fresh board: validator R27 27 FAIL on the first
    booking, gate re-applied by hand). Every promotion path now
    runs this immediately after the swap, before slips are rebuilt
    or anything is booked. The gated board is written atomically
    even when violations remain, then RuntimeError is raised so the
    caller aborts instead of shipping. Returns the gate report,
    with ``changed`` True when gating altered any selection (the
    caller must then rebuild slips.json from the gated board)."""
    run_dir = run_dir or os.path.dirname(os.path.abspath(verdicts_path))
    with open(verdicts_path, encoding="utf-8") as f:
        doc = json.load(f)
    verdicts = doc["verdicts"] if isinstance(doc, dict) else doc
    # Lane 5996a, 29 Dec 2026: a probability rewrite is a board
    # change. Coherence normalise resurrects raw_prob_unshrunk
    # into raw_prob and confidence on Arbiter locked rows, so
    # identity stayed put while every probability field moved
    # and slips built before the gate kept the signed numbers.
    # The caller rebuilds slips only on changed, so the fields
    # the validator and release gate reconcile must count here.
    _changed_fields = (
        "verdict", "market", "specifier", "outcome", "odds",
        "raw_prob", "confidence", "c_hat", "confidence_calibrated",
        "ev_value", "raw_edge", "value_edge", "implied_prob",
        "lb_chance", "lb_ev", "slip_eligible")
    before = {v.get("eventId"): tuple(v.get(k)
                                      for k in _changed_fields)
              for v in verdicts if isinstance(v, dict)}
    stamp_early_booked(verdicts, run_dir)
    report = apply_board_gate(
        verdicts, _load_candidates(run_dir),
        _load_events(run_dir, date=_path_date(verdicts_path, run_dir)))
    report["changed"] = any(
        before.get(v.get("eventId")) != tuple(
            v.get(k) for k in _changed_fields)
        for v in verdicts if isinstance(v, dict))
    report["remaining_violations"] = remaining_violations(verdicts)
    # Line 42/46: normalise pivot and preview fields at this
    # verdict writer, before the all-fixtures manifest hashes
    # verdicts.json. Fail-open: a stamp fault never blocks gating,
    # and the checklist reconciliation block reports the gap.
    try:
        import tomorrow_close as _tc_gate
        _tc_gate.normalize_verdicts(verdicts)
    except Exception:
        pass
    tmp = verdicts_path + ".gate-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    os.replace(tmp, verdicts_path)
    if report_path:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
    if report["remaining_violations"]:
        raise RuntimeError(
            "board gate: %d violation(s) remain after gating %s: %s"
            % (len(report["remaining_violations"]), verdicts_path,
               "; ".join(report["remaining_violations"][:10])))
    return report


def _load_candidates(run_dir):
    out = {}
    cdir = os.path.join(run_dir, "analysis_results")
    for n in range(1, 7):
        path = os.path.join(cdir, "batch_%d_candidates.json" % n)
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    out.update(json.load(f))
            except Exception:
                pass
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: board_gate.py verdicts.json [--run-dir DIR] "
              "[--out FILE]")
        return 2
    path = argv[0]
    run_dir = os.path.dirname(os.path.abspath(path))
    out_path = None
    i = 1
    while i < len(argv):
        if argv[i] == "--run-dir":
            run_dir = argv[i + 1]
            i += 2
        elif argv[i] == "--out":
            out_path = argv[i + 1]
            i += 2
        else:
            i += 1
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    verdicts = doc["verdicts"] if isinstance(doc, dict) else doc
    before = {"below_40": sum(1 for v in verdicts
                              if v.get("verdict") == "SELECTION"
                              and (_num(v.get("confidence")) or 0) < 40),
              "below_50": sum(1 for v in verdicts
                              if v.get("verdict") == "SELECTION"
                              and (_num(v.get("confidence")) or 0) < 50)}
    stamp_early_booked(verdicts, run_dir)
    report = apply_board_gate(verdicts, _load_candidates(run_dir),
                              _load_events(run_dir))
    report["before"] = before
    report["after_below_floor"] = sum(
        1 for v in verdicts if v.get("verdict") == "SELECTION"
        and (_num(v.get("confidence")) or 0) < CONFIDENCE_FLOOR)
    report["reason_mismatches"] = reason_mismatches(verdicts)
    report["remaining_violations"] = remaining_violations(verdicts)
    print(json.dumps(report, indent=2))
    if out_path:
        tmp = out_path + ".gate-tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
        os.replace(tmp, out_path)
    # Fail-closed (F-322): a board with violations left after gating
    # must not be treated as gated by any caller scripting this CLI.
    return 1 if report["remaining_violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
