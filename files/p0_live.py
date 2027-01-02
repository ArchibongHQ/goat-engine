#!/usr/bin/env python3
"""P0 LIVE integration (Peter override 14 Dec 2026 02:16 WAT).

Don't shadow: the P0 rivals go live on today's board.
  * shadow_books global-argmax is the LIVE selection path, CONSTRAINED
    by rule 17 (14 Dec 2026 conflict resolution: go-live audit vs the
    standing never-Under rule -- pivot Unders, preserve the rule, never
    silently allow): per fixture the best NON-Under candidate (combined
    score, every family) replaces the story-assigned pick. When the
    unrestricted argmax is Under-direction it pivots to that best
    non-Under candidate and records pivoted/original_under_market.
    Validator R17 / checklist an-no-under stay HARD FAIL on any shipped
    Under selection.
  * devig Shin (3-way) / power (otherwise) is the LIVE fair price:
    implied_prob / raw_edge are repriced from the picked market's full
    outcome set in events.json (devig_shadow.shadow_record, decides
    flipped True here -- this module is the live caller).
  * goals-rich harm monitor runs and reports; kill switch stays human.
  * daily bundle ledger commits the board bundle (hash chain).
  * claims table is built through claims_policy for the board render.
Kill switch: GOAT_P0_LIVE=0/off/false/no reverts selection+pricing to
the pre-P0 story path (record-only shadow rows still written).

Doctrine amendment (14 Dec 2026 board audit, Peter 15:39 WAT): the
global argmax no longer governs. Story-first governs -- argmax runs
only inside the story-aligned candidate set (doctrine.choose_pick);
no aligned candidate falls through to the global argmax, labelled.
A never-Under pivot prefers a supported story-aligned non-handicap
landing before AH cover. Kill switches in doctrine.py
(GOAT_DOCTRINE_STORY_FIRST / GOAT_AUDIT_DOCTRINE) revert to the
plain constrained global argmax. w-hat = 0: no edge is claimed.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FLAG_ENV = "GOAT_P0_LIVE"

try:
    import doctrine as _doctrine
except Exception:  # noqa: BLE001 -- doctrine must never crash selection
    _doctrine = None


def enabled(env=None):
    val = (os.environ if env is None else env).get(FLAG_ENV)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _market_odds(event, verdict):
    """(odds list, picked index) for the verdict's market in events, or None."""
    if not isinstance(event, dict):
        return None
    mid = str(verdict.get("market_id") or "")
    spec = verdict.get("specifier") or ""
    outcome = verdict.get("outcome") or ""
    markets = event.get("markets") or (event.get("odds") or {}).get("markets") or []
    same_id = [m for m in markets if isinstance(m, dict)
               and str(m.get("id")) == mid
               and (m.get("specifier") or "") == spec]
    named = [m for m in same_id
             if verdict.get("market")
             and str(m.get("name") or "")
             == str(verdict.get("market"))]
    if len(named) > 1 or (len(same_id) > 1 and not named):
        return None  # ambiguous group id, no unique name proof
    for mk in markets:
        if not isinstance(mk, dict):
            continue
        if str(mk.get("id")) != mid:
            continue
        # Group ids (864/92) hold many named markets: name is
        # identity, first-match devigged the wrong partition
        # (17 Dec 2026 clean-sheet 1.24 for a 2.30 pick).
        # Unnamed row only when it is the sole candidate for the
        # id+specifier; in a group, exact name or nothing.
        if verdict.get("market") and mk.get("name") and \
                str(mk.get("name")) != str(verdict.get("market")):
            continue
        if verdict.get("market") and not mk.get("name") \
                and len(same_id) > 1:
            continue
        if (mk.get("specifier") or "") != spec:
            continue
        outs = mk.get("outcomes") or []
        if isinstance(outs, dict):  # events.json: {desc: odds}
            outs = [{"desc": k, "odds": val} for k, val in outs.items()]
        odds, idx = [], None
        for i, o in enumerate(outs):
            od = _num(o.get("odds") if isinstance(o, dict) else None)
            if od is None or od <= 1.0:
                return None
            odds.append(od)
            desc = str(o.get("desc") or o.get("name") or "") if isinstance(o, dict) else ""
            if desc == outcome:
                idx = i
        if len(odds) >= 2 and idx is not None:
            return odds, idx
    return None


def devig_live_record(event, verdict, date):
    """Live Shin/power fair price for the picked outcome, or None."""
    found = _market_odds(event, verdict)
    if not found:
        return None
    odds, idx = found
    import devig_shadow
    try:
        rec = devig_shadow.shadow_record({
            "odds": odds, "family": verdict.get("market_family"),
            "fixture_id": verdict.get("eventId"), "date": date})
    except ValueError:
        # e.g. a 3-way handicap pick whose market carries 3 odds but
        # a push-capable family label: unpriced, labelled in the
        # report counts -- never crash selection (14 Dec replay).
        return None
    rec["decides"] = True
    rec["live"] = True
    rec["picked_index"] = idx
    rec["picked_p_fair"] = rec["shadow_p"][idx]
    return rec


def pick_key(v):
    """Identity a de-vig price was computed for. Any change to it
    invalidates p_fair_live / edge_live_pts (14 Dec audit: final
    fields disagreed with the stale live fair price by >5 pts on
    46/68 because picks changed after repricing)."""
    return [str(v.get(k) or "") for k in
            ("market", "outcome", "market_id", "specifier")] + \
        [v.get("odds")]


def clear_devig(v, reason):
    """Drop live de-vig fields rather than leave them describing
    an earlier pick. Cleared is honest; stale is a false edge."""
    had = any(v.get(k) is not None for k in
              ("p_fair_live", "edge_live_pts", "devig_method_live"))
    v["p_fair_live"] = None
    v["edge_live_pts"] = None
    v["devig_method_live"] = None
    v.pop("devig_pick_key", None)
    v["devig_stale_cleared"] = reason
    return had


def stamp_devig(v, rec, stage=None):
    """Apply a live de-vig record to the verdict it prices."""
    old_imp = _num(v.get("implied_prob"))
    v["implied_prob"] = round(rec["picked_p_fair"] * 100.0, 1)
    if old_imp is not None and _num(v.get("raw_edge")) is not None:
        # raw_prob semantics vary by family (not-lose etc): shift
        # the edge by the devig delta, never recompute it as
        # raw_prob - implied.
        v["raw_edge"] = round(
            v["raw_edge"] - (v["implied_prob"] - old_imp), 1)
    v["p_fair_live"] = rec["picked_p_fair"]
    v["devig_method_live"] = rec["method"]
    v["devig_fallback"] = rec.get("fallback")
    v["devig_partition"] = rec.get("partition", True)
    v["edge_live_pts"] = v.get("raw_edge")
    v["devig_pick_key"] = pick_key(v)
    v["devig_repriced_stage"] = stage
    v.pop("devig_stale_cleared", None)
    return old_imp is None or abs(v["implied_prob"] - old_imp) > 0.05


def reprice_devig(verdicts, events_by_id=None, date=None,
                  stage="final"):
    """Reprice de-vig after the FINAL pick change (audit slice 2).

    Every SELECTION is repriced from its current market outcome
    set; a selection that cannot be repriced (no event/market)
    has its live de-vig fields cleared, never left stale.
    Returns (report, records); report["changed_event_ids"] names
    verdicts whose implied moved, so the caller can renormalise
    and regenerate their rationale on the new basis."""
    events_by_id = events_by_id or {}
    rep = {"stage": stage, "repriced": 0, "fallback": 0,
           "cleared_stale": 0, "unpriced": 0, "changed_event_ids": []}
    records = []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        rec = devig_live_record(events_by_id.get(v.get("eventId")),
                                v, date)
        if rec is None:
            rep["unpriced"] += 1
            if clear_devig(v, "no market outcome set at %s reprice; "
                              "stale live de-vig cleared" % stage):
                rep["cleared_stale"] += 1
            continue
        records.append(rec)
        rep["repriced"] += 1
        if rec.get("fallback"):
            rep["fallback"] += 1
        if stamp_devig(v, rec, stage=stage):
            rep["changed_event_ids"].append(v.get("eventId"))
    return rep, records


LOW_GOAL_BOUNDS = ("0-1", "0-2", "0", "1-2")


def is_under_pick(market, outcome, family=None):
    """Under-direction, mirroring validate_board.is_under (R17 HARD).

    One classifier contract: a pick this returns True for must never
    ship. The constrained argmax pool excludes it, so a shipped Under
    can only come from a path that bypassed this selector -- and R17
    FAILs it. Corners/cards Total Under counts, Both Halves Over No
    counts, Or Under combos count, Win Either Half No counts."""
    m, o = (market or ""), str(outcome or "")
    fam = (family or "").strip().lower()
    if "Both Halves Under" in m and o == "Yes":
        return True
    if "Both Halves Over" in m and o == "No":
        return True
    if "Or Under" in m:
        return True
    if any(marker in m for marker in ("GG/NG", "BTTS", "Both Teams")):
        oc = o.replace(" ", "").lower()
        if oc == "no" or oc.endswith("&no"):
            return True
    if fam in ("totals", "asian_totals", "team_totals") and o.startswith("Under"):
        return True
    if ("Total" in m or "Over/Under" in m or "O/U" in m) and "Under" in o:
        return True
    if "Goal Bounds" in m and o.replace(" ", "") in LOW_GOAL_BOUNDS:
        return True
    if "To Score In Both Halves" in m and o == "No":
        return True
    if "To Win Either Half" in m and o == "No":
        return True
    if "Result" in m and "Total Goals" in m and "Under" in o:
        return True
    return False


def _cand_is_under(c):
    """Candidate Under check: explicit driver flag OR R17 classifier."""
    ref = c.get("ref") if isinstance(c.get("ref"), dict) else {}
    if c.get("under") is True or ref.get("under") is True:
        return True
    if (c.get("direction") or ref.get("direction") or "") == "under":
        return True
    return is_under_pick(c.get("market") or ref.get("market_name")
                         or ref.get("market"),
                         c.get("outcome") or ref.get("outcome"),
                         c.get("family") or ref.get("family"))


def _corners_flag_on(env=None):
    """Corners slip gate: corners_pricing.slip_allowed is the one
    definition (flag ON and recorded proof bar passing; env flag
    alone slips nothing). Missing sibling fails closed."""
    try:
        import corners_pricing
        return corners_pricing.slip_allowed(env)
    except Exception:  # noqa: BLE001 gate fails closed
        return False


def _is_corners(market, family=None):
    return (family or "").strip().lower() == "corners" or \
        "corner" in str(market or "").lower()



def _restamp_ev(v):
    """Probability fields describe the shipped pick.

    Called after the last pick change and de-vig reprice in
    this module. Coherence repair recomputes calibrated
    chance, push chance, expected value and lower bound in
    one basis, so no field from a displaced pick or a stale
    implied chance stands beside the shipped pick.
    """
    try:
        import goat_merge as _gm
        _gm.repair_probability_coherence_after_pick_change([v])
    except Exception:  # noqa: BLE001 labels judge the result
        pass
    try:
        import coherence_gate as _cg
        ev = _cg.candidate_ev(v)
    except Exception:  # noqa: BLE001
        ev = None
    if ev is not None and not v.get("edge_suppressed"):
        v["ev_value"] = ev
        v["negative_ev"] = bool(ev < 0)
    return v


def pivot_unders(verdicts, cand_by_eid, events_by_id=None, date=None,
                 env=None):
    """Pivot every Under-direction SELECTION to its best non-Under
    alternative (highest combined score in the candidate pool).

    Rule 17 preserved: returns (report, devig_records); report
    blockers name any fixture that could not pivot -- it stays
    Under and validator R17 FAILs, never silently allowed."""
    import goat_merge as gm
    events_by_id = events_by_id or {}
    rep = {"pivoted": 0, "blockers": [], "pivots": []}
    devig_records = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        if not is_under_pick(v.get("market"), v.get("outcome"),
                             v.get("market_family")):
            continue
        eid = v.get("eventId")
        original = "%s %s" % (v.get("market") or "", v.get("outcome") or "")
        entry = cand_by_eid.get(eid)
        if entry is None:
            rep["blockers"].append({"eventId": eid, "home": v.get("home"),
                                    "original": original,
                                    "reason": "no candidate pool"})
            continue
        dp_list, model = gm.normalise_candidates(entry)
        pool = [c for c in dp_list
                if _num(c.get("combined_score")) is not None
                and _num(c.get("odds")) and c["odds"] > 1.0
                and not is_under_pick(c.get("market"), c.get("outcome"),
                                      c.get("family"))]
        if not pool:
            rep["blockers"].append({"eventId": eid, "home": v.get("home"),
                                    "original": original,
                                    "reason": "no non-Under candidate"})
            continue
        # Doctrine: story-aligned non-handicap landing first when
        # supported, then story-aligned, then global (choose_pick).
        if _doctrine is not None:
            best, _choice = _doctrine.choose_pick(
                pool, v, under_argmax=True, env=env)
        else:
            best, _choice = max(pool, key=lambda c: c["combined_score"]), {}
        counts = {}
        ok = gm._swap_pick(
            v, best, model, events_by_id.get(eid),
            "Rule 17 pivot (14 Dec 2026 conflict resolution; doctrine "
            "amendment same day): Under argmax %s pivoted to %s "
            "(combined %.2f over %d non-Under candidates); "
            "never-Under standing rule preserved."
            % (original, _choice.get("pivot_landing")
               or "best non-Under alternative",
               best["combined_score"], len(pool)), counts)
        if not ok or is_under_pick(v.get("market"), v.get("outcome"),
                                   v.get("market_family")):
            rep["blockers"].append({"eventId": eid, "home": v.get("home"),
                                    "original": original,
                                    "reason": "swap blocked %s" % counts})
            continue
        v["pivoted"] = True
        v["original_under_market"] = original
        v["pivot_record"] = {"original_under_market": original,
                             "pivoted_to": "%s %s" % (v["market"],
                                                      v["outcome"]),
                             "pool_non_under": len(pool),
                             "combined_score": best["combined_score"],
                             "doctrine": _choice}
        v["rationale"] = (
            "Assigned market: %s %s @ %.2f. Rule 17 pivot: the "
            "global-argmax pick was Under-direction (%s); pivoted to "
            "the best non-Under alternative (combined %.2f). "
            "Never-Under standing rule preserved."
            % (v["market"], v["outcome"], v["odds"], original,
               best["combined_score"]))
        p0 = dict(v.get("p0_live") or {})
        p0.update({"selector": _choice.get("selector", "global_argmax"),
                   "doctrine": _choice,
                   "under_direction": False,
                   "pivoted_from_under": original,
                   "argmax_combined_score": best["combined_score"],
                   "pool_size": len(pool)})
        v["p0_live"] = p0
        sp = v.get("story_pick") or {}
        exact = (v.get("market"), v.get("outcome")) == (
            sp.get("market"), sp.get("outcome"))
        v["story_exact_match"] = bool(exact)
        aligned = exact or (sp.get("family")
                            and v.get("market_family") == sp.get("family"))
        v["story_aligned_fallthrough"] = bool(aligned and not exact)
        rec = devig_live_record(events_by_id.get(eid), v, date)
        if rec is not None:
            devig_records.append(rec)
            stamp_devig(v, rec, stage="pivot_unders")
        else:
            clear_devig(v, "pivot pick could not be repriced; "
                           "stale live de-vig cleared")
        _restamp_ev(v)
        try:
            import board_gate as _bg
            _bg.reconcile_reasons(v)
            _bg._label_selection(v, _bg.selection_violations(v))
        except Exception:
            pass
        rep["pivoted"] += 1
        rep["pivots"].append({"eventId": eid, "home": v.get("home"),
                              "from": original,
                              "to": "%s %s @ %s" % (v["market"],
                                                    v["outcome"],
                                                    v["odds"])})
    return rep, devig_records


def apply_global_argmax(verdicts, cand_by_eid, events_by_id=None, date=None, env=None):
    """Swap each SELECTION verdict to its best NON-Under candidate.

    Constrained global argmax: the unrestricted argmax is computed
    for the pivot record; when it is Under-direction the shipped pick
    pivots to the highest-combined-score non-Under candidate and
    records pivoted/original_under_market (rule 17/18).

    Returns (report, shadow_rows, devig_records). Mutates verdicts only
    when enabled; shadow rows are always built (paired record)."""
    import goat_merge as gm
    import shadow_books as sb
    events_by_id = events_by_id or {}
    live = enabled(env)
    rep = {"live": live, "date": date, "fixtures": len(verdicts),
           "swapped": 0, "unchanged": 0, "under_live": 0,
           "pivoted": 0, "under_argmax": 0, "no_non_under": 0,
           "story_first_aligned": 0, "story_first_fallthrough": 0,
           "pivot_non_handicap": 0, "pivot_handicap": 0,
           "no_candidates": 0, "swap_blocked": {}, "devig_repriced": 0,
           "devig_unpriced": 0, "story_exact": 0, "story_aligned": 0}
    shadow_rows, devig_records = [], []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        eid = v.get("eventId")
        if v.get("early_pass_done"):
            rep["early_exempt"] = rep.get("early_exempt", 0) + 1
            continue  # already booked overnight; never re-picked
        entry = cand_by_eid.get(eid)
        if entry is None:
            rep["no_candidates"] += 1
            continue
        dp_list, model = gm.normalise_candidates(entry)
        pool = [c for c in dp_list
                if _num(c.get("combined_score")) is not None
                and _num(c.get("odds")) and c["odds"] > 1.0]
        if not pool:
            rep["no_candidates"] += 1
            continue
        unrestricted = max(pool, key=lambda c: c["combined_score"])
        non_under_pool = [c for c in pool if not _cand_is_under(c)
                          and (_corners_flag_on(env) or not _is_corners(
                              c.get("market"), c.get("family")))]
        live_pick = {"market": v.get("market"), "outcome": v.get("outcome"),
                     "combined_score": v.get("combined_score"),
                     "odds": v.get("odds"), "confidence": v.get("confidence")}
        shadow_rows.extend(sb.build_shadow_rows(eid, date, pool, live_pick))
        if not non_under_pool:
            # No legal landing: keep the story pick; if it is Under,
            # R17 FAILs honestly -- never silently allow. A kept
            # corners pick while the flag is OFF is shadow-labelled.
            if live and not _corners_flag_on(env) and _is_corners(
                    v.get("market"), v.get("market_family")):
                v["corners_shadow"] = True
                rep["corners_shadow"] = rep.get("corners_shadow", 0) + 1
            rep["no_non_under"] += 1
            if live and is_under_pick(v.get("market"), v.get("outcome"),
                                      v.get("market_family")):
                rep["under_live"] += 1
            continue
        under_argmax = _cand_is_under(unrestricted)
        # Doctrine (14 Dec audit): story-first governs; argmax only
        # within story-aligned markets; never-Under pivot prefers a
        # supported story-aligned non-handicap landing.
        if _doctrine is not None:
            best, _choice = _doctrine.choose_pick(
                non_under_pool, v, under_argmax=under_argmax, env=env)
        else:
            best = max(non_under_pool, key=lambda c: c["combined_score"])
            _choice = {"selector":
                       "global_argmax_constrained_non_under"}
        if _choice.get("selector") == "story_first_argmax_aligned":
            rep["story_first_aligned"] += 1
        elif _choice.get("selector") == \
                "story_first_fallthrough_global_argmax":
            rep["story_first_fallthrough"] += 1
        elif _choice.get("selector") == \
                "story_first_no_aligned_candidate":
            # Argmax story only: no aligned candidate, assigned
            # pick stands; best is the assigned pick for the
            # record fields below, never a global-argmax swap.
            rep["story_first_no_aligned"] = \
                rep.get("story_first_no_aligned", 0) + 1
            best = {"market": v.get("market"),
                    "outcome": v.get("outcome"),
                    "combined_score": v.get("combined_score") or 0.0}
        if under_argmax and _choice.get("pivot_landing") == \
                "story_aligned_non_handicap":
            rep["pivot_non_handicap"] += 1
        elif under_argmax and _choice.get("pivot_landing") == \
                "story_aligned_handicap":
            rep["pivot_handicap"] += 1
        if under_argmax:
            rep["under_argmax"] += 1
        original_under = None
        if under_argmax:
            original_under = "%s %s @%s" % (
                unrestricted.get("market"), unrestricted.get("outcome"),
                unrestricted.get("odds"))
        same = (best.get("market"), best.get("outcome")) == (v.get("market"), v.get("outcome"))
        swap_ok = same
        if live and not same:
            counts = {}
            ok = gm._swap_pick(
                v, best, model, events_by_id.get(eid),
                "Doctrine story-first selection (14 Dec 2026 audit): "
                "%s over %d candidates (%d non-Under, %s story-aligned); "
                "rule 17 never-Under preserved%s; argmax runs only "
                "within story-aligned markets."
                % (_choice.get("selector"), len(pool),
                   len(non_under_pool),
                   _choice.get("story_aligned_pool", "n/a"),
                   "; Under argmax %s pivoted" % original_under
                   if original_under else ""), counts)
            swap_ok = bool(ok)
            if ok:
                rep["swapped"] += 1
                v["rationale"] = (
                    "Assigned market: %s %s @ %.2f. Doctrine story-first: "
                    "%s, highest combined score (%.2f) within the "
                    "story-aligned set (%s of %d non-Under candidates).%s"
                    % (v["market"], v["outcome"], v["odds"],
                       _choice.get("selector"),
                       best["combined_score"],
                       _choice.get("story_aligned_pool", "n/a"),
                       len(non_under_pool),
                       " Pivoted from Under argmax %s (rule 17)."
                       % original_under if original_under else ""))
            else:
                for k, n in counts.items():
                    rep["swap_blocked"][k] = rep["swap_blocked"].get(k, 0) + n
        elif same:
            rep["unchanged"] += 1
        if live:
            shipped_under = is_under_pick(
                v.get("market"), v.get("outcome"), v.get("market_family"))
            pivoted_here = bool(original_under and swap_ok
                                and not shipped_under)
            if pivoted_here:
                rep["pivoted"] += 1
                v["pivoted"] = True
                v["original_under_market"] = original_under
                v["pivot_record"] = {
                    "original_under_market": original_under,
                    "pivoted_to": "%s %s" % (v.get("market"),
                                             v.get("outcome")),
                    "reason": "rule 17 never-Under: Under argmax pivoted "
                              "to %s" % (_choice.get("pivot_landing")
                                         or "best non-Under candidate"),
                    "doctrine": _choice,
                    "unrestricted_argmax_score":
                        unrestricted["combined_score"],
                    "non_under_pool_size": len(non_under_pool)}
            v["p0_live"] = {
                "selector": _choice.get(
                    "selector", "global_argmax_constrained_non_under"),
                "doctrine": _choice,
                "under_direction": bool(shipped_under),
                "pool_size": len(pool),
                "non_under_pool_size": len(non_under_pool),
                "argmax_combined_score": best["combined_score"],
                "unrestricted_argmax": {
                    "market": unrestricted.get("market"),
                    "outcome": unrestricted.get("outcome"),
                    "combined_score": unrestricted["combined_score"],
                    "under_direction": bool(under_argmax)},
                "pivoted_from_under": pivoted_here}
            if shipped_under:
                rep["under_live"] += 1
            sp = v.get("story_pick") or {}
            exact = (v.get("market"), v.get("outcome")) == (sp.get("market"), sp.get("outcome"))
            v["story_exact_match"] = bool(exact)
            if exact:
                rep["story_exact"] += 1
            aligned = exact or (sp.get("family") and
                                v.get("market_family") == sp.get("family"))
            if not aligned and _doctrine is not None:
                aligned = _doctrine.story_aligned(v, v)
            v["story_aligned_fallthrough"] = bool(aligned and not exact)
            if aligned:
                rep["story_aligned"] += 1
            rec = devig_live_record(events_by_id.get(eid), v, date)
            if rec is None:
                rep["devig_unpriced"] += 1
                clear_devig(v, "argmax pick could not be repriced; "
                               "stale live de-vig cleared")
            else:
                devig_records.append(rec)
                rep["devig_repriced"] += 1
                if rec.get("fallback"):
                    rep["devig_fallback"] = \
                        rep.get("devig_fallback", 0) + 1
                stamp_devig(v, rec, stage="apply_global_argmax")
            # Relabel honestly for the shipped argmax pick: gate labels
            # from the story pick are stale state (validator R27 FAILs
            # unlabelled violations). Labels are penalty-ranked, never
            # blocking (C-plus); story_unaligned now only on the
            # labelled fall-through and is labelled, not hidden.
            _restamp_ev(v)
            try:
                import board_gate as _bg
                _bg.reconcile_reasons(v)
                _bg._label_selection(v, _bg.selection_violations(v))
            except Exception:
                pass
    # Single source: story/pivot counts recomputed from the final
    # verdicts, never the incremental assignment-time counters
    # (later swaps made those drift from the shipped board).
    try:
        import metric_definitions as _md
        _rates = _md.story_rates(verdicts)
        rep["story_exact"] = _rates["story_exact_match"]
        rep["story_aligned"] = _rates["story_aligned"]
        rep["story_fallthrough_only"] = _rates["story_fallthrough_only"]
        rep["story_disagrees"] = _rates["story_disagrees"]
        rep["pivoted_final"] = _rates["pivoted"]
        rep["pivoted_unrecorded"] = _rates["pivoted_unrecorded"]
        rep["story_exact_rate"] = _rates["story_exact_match_rate"] or 0.0
        rep["story_aligned_rate"] = _rates["story_aligned_rate"] or 0.0
    except Exception:
        n = max(1, sum(1 for v in verdicts
                       if v.get("verdict") == "SELECTION"))
        rep["story_exact_rate"] = round(rep["story_exact"] / n, 4)
        rep["story_aligned_rate"] = round(rep["story_aligned"] / n, 4)
    return rep, shadow_rows, devig_records


def harm_report(run_dir):
    """Run the goals-rich harm monitor on any paired rows present.

    Loud-skip (14 Dec audit): n=0 must say WHY. Settled paired rows
    (goals_rich_paired.jsonl, cumulative) feed the monitor; today's
    ON/OFF recording lands in goals_rich_paired_pending.jsonl +
    goals_rich_counterfactual_slips.jsonl at slip build, and
    settles at nightly/morning scoring. Absent files are named, never
    a silent INSUFFICIENT."""
    import goals_rich_harm_monitor as harm
    rows, paired_file = [], None
    for name in ("goals_rich_paired.jsonl", "goals_rich_harm_rows.jsonl"):
        path = os.path.join(run_dir, name)
        if os.path.exists(path):
            with open(path) as f:
                rows = [json.loads(l) for l in f if l.strip()]
            paired_file = name
            break

    def _count(name):
        path = os.path.join(run_dir, name)
        if not os.path.exists(path):
            return None
        with open(path) as f:
            return sum(1 for l in f if l.strip())

    pending = _count("goals_rich_paired_pending.jsonl")
    shadow = _count("goals_rich_counterfactual_slips.jsonl")
    if shadow is None:
        shadow = _count("goals_rich_shadow_slips.jsonl")
    result = harm.monitor(rows)
    result["kill_switch"] = "human-only: monitor recommends, never flips"
    result["paired_rows_found"] = len(rows)
    result["paired_file"] = paired_file
    result["pending_paired_rows_found"] = pending
    result["shadow_slip_rows_found"] = shadow
    if not rows:
        if pending:
            reason = ("no settled paired rows yet; %d pending ON/OFF "
                      "pair(s) recorded, awaiting nightly/morning "
                      "settlement -- INSUFFICIENT is expected until "
                      "they settle" % pending)
        elif pending is None and shadow is None:
            reason = ("NO paired feed in run folder: neither "
                      "goals_rich_paired.jsonl (settled) nor "
                      "goals_rich_paired_pending.jsonl / "
                      "goals_rich_counterfactual_slips.jsonl (today's ON/OFF "
                      "recording) exists -- recording has not run "
                      "yet at merge time, or slip build skipped it "
                      "(GOAT_RUN_DIR unset / goals-rich not promoted); "
                      "check the slip notes for the loud NOT-recorded "
                      "line after slip build")
        else:
            reason = ("no settled paired rows; pending=%s shadow=%s "
                      "-- recording ran but nothing has settled yet"
                      % (pending, shadow))
        result["skip_reason"] = reason
    else:
        result["skip_reason"] = None
    return result


def claims_table():
    """Board claims table through claims_policy (honest insufficiency)."""
    import claims_policy
    claims = [
        {"kind": "hit_rate", "text": "Confidence hit rate by bin",
         "n_per_bin": 0, "days": 0, "ci": None},
        {"kind": "clv", "text": "Closing-line value (same-feed reference)",
         "coverage": 0.0, "labelled_soft": True},
        {"kind": "roi", "text": "ROI with confidence interval",
         "ci": None, "used_as_gate": False},
        {"kind": "forecasting_edge", "text": "Forecasting edge over market",
         "information_test_passed": False},
    ]
    return [{"claim": c["text"], "kind": c["kind"],
             "violations": claims_policy.check_claim(c),
             "publishable": not claims_policy.check_claim(c)} for c in claims]


def board_bundle(verdicts, date):
    """The canonical bundle the ledger commits for a board date."""
    return {"date": date, "selector": "p0_live_global_argmax_constrained_non_under",
            "picks": [{"eventId": v.get("eventId"), "market": v.get("market"),
                       "outcome": v.get("outcome"), "odds": v.get("odds")}
                      for v in verdicts if v.get("verdict") == "SELECTION"]}


def bundle_commit(verdicts, date, run_dir):
    """Commit the board bundle to the hash-chained ledger (live)."""
    import daily_bundle_ledger as ledger
    bundle = board_bundle(verdicts, date)
    path = os.path.join(run_dir, "bundle_ledger.jsonl")
    env = dict(os.environ)
    env.setdefault("GOAT_BUNDLE_LEDGER", "on")
    kickoffs = [v.get("kickoff_wat") for v in verdicts
                if v.get("verdict") == "SELECTION" and v.get("kickoff_wat")]
    # append_commitment verifies the chain before extending it, is
    # idempotent on an identical re-run bundle, and records a changed
    # same-date bundle as superseding the prior commitment.
    # B25/A58/Q10: sign with the Secure Vault key file when configured
    # (signer_from_env fails closed on a broken key, and on a missing
    # key when GOAT_BUNDLE_SIGNING=required), and always write the
    # public receipt record next to the ledger. Unsigned receipts say
    # unsigned_no_public_proof; they never claim signed proof.
    signer, public_key, signing_status = ledger.signer_from_env(env)
    entry, written = ledger.append_commitment(
        path, bundle, committed_at=datetime.now(timezone.utc).isoformat(),
        signer=signer,
        env=env, earliest_kickoff=min(kickoffs) if kickoffs else None)
    receipt_path, receipt = ledger.write_receipt(run_dir, entry, public_key)
    return {"entry": entry, "written": written, "path": path,
            "bundle_picks": len(bundle["picks"]),
            "signing_status": signing_status,
            "proof_status": receipt["proof_status"],
            "receipt_path": receipt_path}


def load_candidates(run_dir):
    cand = {}
    cdir = os.path.join(run_dir, "analysis_results")
    for n in range(1, 7):
        path = os.path.join(cdir, "batch_%d_candidates.json" % n)
        if os.path.exists(path):
            cand.update(json.load(open(path)))
    return cand


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--verdicts", default=None)
    args = ap.parse_args(argv)
    vpath = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    doc = json.load(open(vpath))
    verdicts = doc["verdicts"] if isinstance(doc, dict) else doc
    events = {}
    epath = os.path.join(args.run_dir, "events.json")
    if os.path.exists(epath):
        edoc = json.load(open(epath))
        rows = edoc if isinstance(edoc, list) else edoc.get("events") or []
        events = {e.get("eventId") or e.get("id"): e for e in rows if isinstance(e, dict)}
    rep, shadow_rows, devig_records = apply_global_argmax(
        verdicts, load_candidates(args.run_dir), events, args.date)
    rep["harm_monitor"] = harm_report(args.run_dir)
    rep["claims_table"] = claims_table()
    if rep["live"]:
        with open(vpath + ".pre-p0-live.bak", "w") as f:
            json.dump(doc, f)
        try:
            import tomorrow_close as _tc_p0
            _tc_p0.normalize_verdicts(verdicts)
        except Exception:
            pass
        if isinstance(doc, dict):
            doc["verdicts"] = verdicts
            doc["p0_live"] = {k: rep[k] for k in
                              ("live", "swapped", "under_live", "pivoted",
                               "under_argmax", "no_non_under",
                               "story_exact_rate", "story_aligned_rate",
                               "devig_repriced")}
        with open(vpath, "w") as f:
            json.dump(doc, f)
        rep["bundle_ledger"] = bundle_commit(verdicts, args.date, args.run_dir)
    def dump(name, rows):
        with open(os.path.join(args.run_dir, name), "w") as f:
            for r in rows:
                f.write(json.dumps(r, sort_keys=True) + "\n")
    dump("shadow_books.jsonl", shadow_rows)
    dump("devig_live.jsonl", devig_records)
    with open(os.path.join(args.run_dir, "p0_live_report.json"), "w") as f:
        json.dump(rep, f, indent=1, sort_keys=True, default=str)
    print(json.dumps({k: rep[k] for k in
                      ("live", "fixtures", "swapped", "unchanged", "under_live",
                       "pivoted", "under_argmax", "no_non_under",
                       "no_candidates", "swap_blocked", "devig_repriced",
                       "devig_unpriced", "story_exact_rate", "story_aligned_rate")},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
