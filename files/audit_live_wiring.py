#!/usr/bin/env python3
"""Audit shadow->live wiring (14 Dec 2026, owner order: live, not shadow).

The Claude/DeepSeek audit slices that were record-only sidecars now run
in the driver/selection path and their outputs are consumed:

LIVE (decides / ranks / prints, each with its own kill switch):
  * lower-bound selector -- every shipped pick is scored on its lower
    bound (chance shrunk toward the de-vigged market price, minus
    z*sd; xG-fallback picks carry a widened sd). The bound is a
    ranking input: merge_main ranked lists sort on live_rank_score
    (combined_score + 10 * clip(lb_ev, -1, 1)) and slip_builder's
    C-plus rank key breaks edge ties on lb_ev. The pick itself is not
    re-chosen here -- pick selection stays with the selector core;
    lb_best_* records what the bound would have picked.
  * weights experiment -- shrunk/equal combined scores are stamped on
    every selection and used as the ranked-list tie-break. Live pick
    weights are unchanged (promotion is evidence-gated, below).
  * calibration ladder -- rung + settled n are stamped per selection
    and printed on the board; the ladder decision is applied
    (identity below the fitted rungs). A fitted Beta/Platt map is
    NEVER auto-applied: that promotion needs the frozen-holdout bar
    plus explicit owner approval, so cal_applied stays "identity"
    until then, whatever the rung.
  * joint slip honesty -- printed on every slip row on the board
    (slip_builder computes it; build_report recomputes it live when a
    slips.json row lacks it, via joint_for_slip here).
  * xG fallback -- bucket stamped on the verdict (APWin cover is not
    real xG), fallback picks get the widened sd in the lower bound
    above, buckets are never pooled for calibration.
  * tamper ledger -- the hash chain is verified in the driver after
    the bundle commitment; a broken chain is a merge problem (the
    board must not book on a tampered ledger), head hash printed.
  * verifier swap lower bound -- S1/S2/S3 swaps only when the target's
    EV lower bound > 0 (engine/goat_verifier_swap.evaluate_candidates
    require_lb + verifier_agent.approve_swaps mirror; kill switch
    GOAT_AUDIT_VERIFIER_LB=0). S4/S5 (market gone / rule compliance)
    and GOAL clause-(C) swaps are exempt: their justification is the
    live inventory / rulebook / pure win-probability gain, not an
    edge claim.
  * direction + calibration shrink (Slice 6, 15 Dec 2026) --
    opposite-favourite / plus-line / family stamped per selection
    (slip_builder enforces and prints the caps); printed claim
    shrunk toward the de-vigged market by the information-test
    w-hat, effective weight 0 while its CI includes 0, rung and
    family n printed beside it. c_hat itself is never rewritten.
  * news ablation + delta readings -- executed in the driver and
    printed on the board with their numbers; the decisions they feed
    (news weight cut, draw prior, CLV doctrine) stay evidence-gated.

GATED (live wiring is not a false claim):
  * learned blend weight w_hat is recorded, never applied, while it
    is 0 / its CI includes 0 -- no forecasting-edge claim is allowed.
  * corners are ON and booked (Peter 16 Dec 2026 09:23 WAT,
    superseding flag-OFF); the corners "promoted" label and APWin
    stay unpromoted until their bars clear (proof bar / R12 paired
    Brier/log-loss CI, >=7 scored days, >=3,000 paired rows, family
    share <=35%, explicit owner approval). Calibration history
    prints either way; booking is not blocked.
  * Extended NB corner markets / Dixon-Coles remain record-only
    probability spaces; selectable corners are the priced Over
    lines through corners_pricing.slip_allowed.

Kill switches (env, 0/off/false/no/empty): GOAT_AUDIT_LIVE master,
GOAT_AUDIT_LB_RANKING, GOAT_AUDIT_WEIGHTS_LIVE,
GOAT_AUDIT_CAL_LADDER_LIVE, GOAT_AUDIT_XG_FALLBACK_LIVE,
GOAT_AUDIT_JOINT_HONESTY_LIVE, GOAT_AUDIT_NEWS_LIVE,
GOAT_AUDIT_DELTA_LIVE, GOAT_AUDIT_LEDGER_VERIFY,
GOAT_AUDIT_VERIFIER_LB. Killing a switch restores the pre-live
behaviour for that item only.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MASTER_ENV = "GOAT_AUDIT_LIVE"
LB_ENV = "GOAT_AUDIT_LB_RANKING"
WEIGHTS_ENV = "GOAT_AUDIT_WEIGHTS_LIVE"
CAL_ENV = "GOAT_AUDIT_CAL_LADDER_LIVE"
XG_ENV = "GOAT_AUDIT_XG_FALLBACK_LIVE"
JOINT_ENV = "GOAT_AUDIT_JOINT_HONESTY_LIVE"
NEWS_ENV = "GOAT_AUDIT_NEWS_LIVE"
DELTA_ENV = "GOAT_AUDIT_DELTA_LIVE"
LEDGER_ENV = "GOAT_AUDIT_LEDGER_VERIFY"
VERIFIER_LB_ENV = "GOAT_AUDIT_VERIFIER_LB"
REPORT_NAME = "audit_live_report.json"
VERSION = "audit_live/1"
# Ranking-input weight: 10 combined-score points per 1.0 of lb_ev
# (0.1 pt per EV point), clipped so one bound cannot swamp the score.
LB_RANK_WEIGHT = 10.0
# xG basis -> sd multiplier in the lower bound (fallback = wider sd,
# FINAL-PLAN R7). APWin-only cover is fallback, never real.
XG_SD_MULT = {"xg_real": 1.0, "xg_proxy": 1.15, "xg_mirrored": 1.15,
              "xg_fallback": 1.25}

ITEMS = {
    "lower_bound_selector": "live ranking input (ranked lists + slip "
                            "rank tie-break); pick not re-chosen here",
    "weights": "live stamped scores + ranked-list tie-break; pick "
               "weights unchanged until promotion bar clears",
    "calibration_ladder": "live rung/n stamped + printed; identity "
                          "applied, fitted map gated on holdout + owner",
    "joint_slip_honesty": "live on every slip row on the board",
    "xg_fallback": "live bucket + widened sd in lower bound; APWin "
                   "not promoted, never counted as real xG",
    "tamper_ledger": "live chain verification in driver; broken "
                     "chain blocks booking",
    "verifier_swap_lower_bound": "live: S1/S2/S3 swap only when "
                                 "target EV lower bound > 0",
    "news_ablation": "live executed + printed; news-weight decision "
                     "gated on incremental CI excluding 0",
    "delta_readings": "live executed + printed; doctrine gated on "
                      "held-out gain + R12",
    "learned_blend_w_hat": "gated: recorded, not applied; no edge claim",
    "direction_caps": "live stamped + slip caps printed/enforced "
                      "(opposite 50%, plus-line 35%, family 35%)",
    "calibration_shrink": "live printed claim shrunk to market at "
                          "effective w-hat (0 while CI includes 0); "
                          "rung + family n printed",
    "corners_apwin": "corners ON and booked (Peter 16 Dec 2026), "
                     "not promoted until proof bar passes; APWin "
                     "unpromoted until R12 bars clear",
}


def _on(env, name):
    val = (os.environ if env is None else env).get(name)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def enabled(name=None, env=None):
    """Master switch AND the per-item switch (both default on)."""
    if not _on(env, MASTER_ENV):
        return False
    return True if name is None else _on(env, name)


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        out = float(v)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _prob_pct(v):
    """Percent (0..100) or fraction (0..1) -> fraction, or None."""
    v = _num(v)
    if v is None or v <= 0:
        return None
    return v / 100.0 if v > 1.0 else v


def ev_lower_bound(chance, odds, fair_prob=None, sd_mult=1.0, z=1.0):
    """EV lower bound for one candidate, or None when unpriceable.

    Same maths as p1_selector_shadow.score_candidate (shrink toward
    the de-vigged market price, chance - z*sd), factored here so the
    verifier modules can share the definition without importing the
    shadow track. chance/fair_prob accept fraction or percent."""
    import p1_selector_shadow as sel
    p = _prob_pct(chance)
    odds = _num(odds)
    if p is None or odds is None or odds <= 1.0:
        return None
    sd = math.sqrt(p * (1.0 - p) / 30.0) * sd_mult
    scored = sel.score_candidate(
        {"chance": p, "odds": odds, "fair_prob": _prob_pct(fair_prob),
         "sd": sd}, z=z)
    return scored["ev_lb"] if scored else None


def restamp_selection(v, env=None):
    """Recompute pick-derived stamps from the CURRENT pick fields.

    Final-1710 audit (15 Dec 2026): apply_live stamped lb_*, direction
    and the market-shrunk claim at merge time, then board-gate swaps,
    verifier swaps and odds refresh changed market/odds/c_hat/implied
    without restamping. 38/40 stamped selections shipped
    lb_ev != lb_chance*odds-1 (5 falsely positive), 2 nonsenior
    selections had no lb stamp at all, and every market-shrunk claim
    described a superseded price. coherence_gate.normalise -- the one
    place every pick mutation already passes through -- now calls
    this after recomputing c_hat/EV, so the stamps always describe
    the shipped pick. Unpriceable picks get the stamps cleared,
    never left stale. Returns True when lb fields were stamped."""
    if not isinstance(v, dict):
        return False
    # Direction always describes the current market/outcome; the
    # favourite side is a fixture fact and is preserved by classify.
    try:
        import direction_caps as _dc
        _dc.stamp_direction(v)
    except Exception:  # noqa: BLE001 direction is a stamp, not a gate
        pass
    chance = _prob_pct(v.get("c_hat"))
    if chance is None and _num(v.get("c_hat")) == 0:
        chance = 0.0
    if chance is None:
        chance = _prob_pct(v.get("confidence"))
    fair = _prob_pct(v.get("implied_prob"))
    odds = _num(v.get("odds"))
    stamped = False
    if enabled(LB_ENV, env) and chance is not None and odds \
            and odds > 1.0:
        # One lb definition (issue 454): leg_parity.compute_lb, the
        # same function themed/backfill/booking reprice use. The
        # xG multiplier lives in that function; XG_ENV off means the
        # bucket is ignored by clearing it for the stamp only.
        import leg_parity as _lp
        _src = dict(v)
        if not enabled(XG_ENV, env):
            _src["xg_bucket"] = "xg_real"
        scored = _lp.compute_lb(_src, odds=odds)
        if scored:
            for key in ("lb_chance", "lb_ev", "lb_rank_score", "lb_sd",
                        "lb_shrink_weight", "lb_basis"):
                v[key] = scored[key]
            stamped = True
    if not stamped:
        for key in ("lb_chance", "lb_ev", "lb_rank_score", "lb_sd",
                    "lb_shrink_weight", "lb_basis"):
            v[key] = None
    combined = _num(v.get("combined_score"))
    if combined is None:
        combined = _num(v.get("confidence")) or 0.0
    lb_ev = _num(v.get("lb_ev"))
    v["live_rank_score"] = round(
        combined + LB_RANK_WEIGHT * max(-1.0, min(1.0, lb_ev))
        if lb_ev is not None else combined, 4)
    # Market-shrunk claim: at effective w-hat 0 the printed claim IS
    # the current de-vigged price; a stale implied must not print.
    if _num(v.get("calibration_effective_w")) == 0.0 \
            and fair is not None:
        v["confidence_market_shrunk_pct"] = round(fair * 100.0, 2)
        printed = v.get("calibration_printed")
        if isinstance(printed, str) and "market-shrunk claim" in printed:
            v["calibration_printed"] = printed.rsplit(
                "market-shrunk claim", 1)[0] + \
                "market-shrunk claim %.1f%%" % (fair * 100.0)
    return stamped


def _candidate_rows(entry, verdict):
    """Batch candidates -> score_candidate input shape (as p1 wiring)."""
    rows = []
    for c in (entry or {}).get("cands") or []:
        if not isinstance(c, dict):
            continue
        rows.append({
            "market": c.get("market"), "outcome": c.get("outcome"),
            "family": c.get("family") or c.get("market_family"),
            "odds": c.get("odds"),
            "chance": c.get("raw", c.get("raw_prob", c.get("p_win"))),
            "fair_prob": c.get("imp", c.get("implied_prob")),
            "thin": bool((verdict or {}).get("thin_data")),
            "data_score": (verdict or {}).get("verdict_data_score"),
        })
    return rows


def _load_info(run_dir):
    if not run_dir:
        return {}
    path = os.path.join(run_dir, "information_test.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _ledger_status(run_dir, env):
    if not enabled(LEDGER_ENV, env):
        return {"status": "killed", "switch": LEDGER_ENV}
    if not run_dir:
        return {"status": "absent", "note": "no run dir"}
    path = os.path.join(run_dir, "bundle_ledger.jsonl")
    if not os.path.exists(path):
        return {"status": "absent",
                "note": "bundle_ledger.jsonl not in run folder"}
    import daily_bundle_ledger as ledger
    entries = ledger.load_entries(path)  # corrupt line raises: loud
    problems = ledger.verify_chain(entries)
    latest = entries[-1] if entries else {}
    return {"status": "broken" if problems else "verified",
            "entries": len(entries), "problems": problems,
            "head_hash": latest.get("entry_hash"),
            "latest_date": latest.get("date"),
            "latest_picks": latest.get("picks"),
            "committed_before_kickoff":
                latest.get("committed_before_kickoff")}


def joint_for_slip(name, legs, combined_odds=None, env=None):
    """Joint honesty for one slip, computed live (board fallback)."""
    if not enabled(JOINT_ENV, env):
        return None
    import p2_joint_xg as p2
    return p2.joint_honesty(name, legs, combined_odds=combined_odds,
                            env=env)


def apply_live(verdicts, candidates_by_eid=None, run_dir=None,
               date=None, env=None):
    """Stamp live audit fields on SELECTION verdicts; return report.

    Mutates verdicts in place (that is the point: downstream ranking,
    slip building and the board consume the stamps). Picks, odds and
    confidence are never changed. Writes audit_live_report.json into
    run_dir when given."""
    report = {"date": date, "track": "live", "version": VERSION,
              "items": ITEMS, "errors": {}}
    if not enabled(env=env):
        report["killed"] = MASTER_ENV
        return report
    import p1_selector_shadow as sel
    import p2_joint_xg as p2
    info = _load_info(run_dir)
    if not isinstance(info, dict):
        info = {}
    by_family = info.get("by_family") \
        if isinstance(info.get("by_family"), dict) else {}
    w_hat = info.get("w_hat", (info.get("overall") or {}).get("w_hat"))
    # B23: stamp the APWin shadow onto every verdict (shadow fields
    # only) so board honesty counts the fixtures the shadow file
    # found, and record the prep-vs-verdict reconciliation. The
    # audit quoted 5/164 prep fixtures while honesty quoted 0/158
    # verdict fixtures because no stamp ever landed.
    report["apwin_shadow"] = None
    if run_dir:
        try:
            with open(os.path.join(run_dir, "apwin_xg_shadow.json"),
                      encoding="utf-8") as fh:
                _shadow = json.load(fh)
            import apwin_xg as _apwin
            report["apwin_shadow"] = \
                _apwin.stamp_shadow_on_verdicts(verdicts, _shadow)
        except Exception as exc:  # noqa: BLE001 shadow never blocks
            report["errors"]["apwin_shadow"] = "%s: %s" % (
                type(exc).__name__, exc)
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    lb_evs, lb_agree, xg_counts, cal_rungs = [], [], {}, {}
    direction_counts = {"classifiable": 0, "opposite": 0,
                        "plus_line": 0, "families": {}}
    shrink_stamped = 0
    try:
        import direction_caps as _dc
    except Exception:  # noqa: BLE001 stamp is fail-open
        _dc = None
    favourite_map = {}
    if _dc is not None and run_dir:
        try:
            with open(os.path.join(run_dir, "events.json"),
                      encoding="utf-8") as fh:
                favourite_map = _dc.favourite_map_from_events(
                    json.load(fh))
        except Exception:  # noqa: BLE001 favourite stays unrecorded
            favourite_map = {}
    for v in sels:
        v["audit_live_version"] = VERSION
        # --- xG fallback bucket (live; widens the bound's sd) ---
        bucket = p2.xg_bucket(v)
        if enabled(XG_ENV, env):
            v["xg_bucket"] = bucket
            xg_counts[bucket] = xg_counts.get(bucket, 0) + 1
        # xG label on every pick (15 Dec 2026 audit Phase 1), not
        # only fallback picks and not kill-switch dependent: the
        # reader must see the basis without opening raw data.
        if bucket == "xg_real":
            v["xg_label"] = "xG real (source %s)" % (
                v.get("xg_source") or "Not publicly available")
        elif bucket in ("xg_proxy", "xg_mirrored"):
            v["xg_label"] = ("xG fallback label: %s xG (source %s), "
                             "not real engine xG" % (
                                 bucket[3:], v.get("xg_source")
                                 or "Not publicly available"))
        else:
            v["xg_label"] = ("xG fallback: no engine xG input "
                             "(Not publicly available)")
        sd_mult = XG_SD_MULT.get(bucket, 1.25) \
            if enabled(XG_ENV, env) else 1.0
        # --- lower bound on the shipped pick + LB-best candidate ---
        if enabled(LB_ENV, env):
            # Ranking bound prices c_hat, the only confidence.
            chance = _prob_pct(v.get("c_hat"))
            if chance is None and _num(v.get("c_hat")) == 0:
                chance = 0.0  # c_hat 0 is a probability, not missing
            if chance is None:
                chance = _prob_pct(v.get("confidence"))
            if chance is None:
                chance = _prob_pct(v.get("raw_prob"))
            fair = _prob_pct(v.get("implied_prob"))
            odds = _num(v.get("odds"))
            if chance is not None and odds:
                sd = math.sqrt(chance * (1.0 - chance) / 30.0) * sd_mult
                scored = sel.score_candidate({
                    "market": v.get("market"), "outcome": v.get("outcome"),
                    "family": v.get("market_family"), "odds": odds,
                    "chance": chance, "fair_prob": fair, "sd": sd,
                    "thin": bool(v.get("thin_data")),
                    "data_score": v.get("verdict_data_score")})
                if scored:
                    v["lb_chance"] = scored["chance_lb"]
                    v["lb_ev"] = scored["ev_lb"]
                    v["lb_rank_score"] = scored["rank_score"]
                    v["lb_sd"] = scored["sd"]
                    v["lb_shrink_weight"] = scored["shrink_weight"]
                    if scored["ev_lb"] is not None:
                        lb_evs.append(scored["ev_lb"])
            entry = (candidates_by_eid or {}).get(v.get("eventId"))
            rows = [r for r in _candidate_rows(entry, v)
                    if not sel.is_under_direction(r)]
            scored_rows = [s for s in (sel.score_candidate(r)
                                       for r in rows) if s]
            if scored_rows:
                best = max(scored_rows, key=lambda s: (
                    s["rank_score"],
                    s["ev_lb"] if s["ev_lb"] is not None else -9))
                v["lb_best_market"] = best["market"]
                v["lb_best_outcome"] = best["outcome"]
                v["lb_best_ev"] = best["ev_lb"]
                agrees = (best["market"] == v.get("market")
                          and best["outcome"] == v.get("outcome"))
                v["lb_agrees_with_pick"] = agrees
                lb_agree.append(agrees)
            combined = _num(v.get("combined_score"))
            if combined is None:
                combined = _num(v.get("confidence")) or 0.0
            lb_ev = _num(v.get("lb_ev"))
            v["live_rank_score"] = round(
                combined + LB_RANK_WEIGHT * max(-1.0, min(1.0, lb_ev))
                if lb_ev is not None else combined, 4)
        # --- weights experiment scores (live tie-break input) ---
        bd = v.get("score_breakdown") or {}
        comps = {c: _num(bd.get(c)) for c in sel.COMPONENTS}
        if enabled(WEIGHTS_ENV, env) and all(
                c is not None for c in comps.values()):
            for scheme in ("shrunk", "equal"):
                v["weights_%s_score" % scheme] = round(sum(
                    w * comps[c] for w, c in zip(
                        sel.WEIGHT_SCHEMES[scheme], sel.COMPONENTS)), 4)
        # --- news ablation delta (live stamp; weight cut gated) ---
        if enabled(NEWS_ENV, env):
            combined = _num(v.get("combined_score"))
            news = _num(bd.get("news"))
            w_news = _num((bd.get("weights") or {}).get("news"))
            if combined is not None and news is not None:
                verified = _num(v.get("news_rows_verified"))
                if not verified:
                    # News delta zero when verified rows are zero
                    # (15 Dec 2026 audit: delta nonzero on 35 picks
                    # with 0 verified rows; the constant news
                    # component is not evidence and moves nothing).
                    v["news_neutral_score"] = round(combined, 4)
                    v["news_delta_pts"] = 0.0
                    v["news_delta_basis"] = (
                        "zero: no verified news rows")
                else:
                    neutral = combined - (w_news if w_news is not None
                                          else 0.10) * (news - 50.0)
                    v["news_neutral_score"] = round(neutral, 4)
                    v["news_delta_pts"] = round(combined - neutral, 4)
                    v["news_delta_basis"] = (
                        "verified news rows: %.0f" % verified)
        # --- calibration ladder (rung applied: identity until the
        # fitted-map promotion bar + owner approval clear) ---
        if enabled(CAL_ENV, env):
            family = v.get("market_family") or v.get("family")
            rec = by_family.get(family) or {}
            n = rec.get("n")
            rung = sel.ladder_rung(int(n)) if n is not None \
                else "identity_only_unmapped"
            v["cal_family"] = family
            v["cal_family_n"] = int(n) if n is not None else None
            v["cal_rung"] = rung
            v["cal_to_300"] = max(0, 300 - int(n)) if n is not None \
                else None
            v["cal_applied"] = "identity"
            v["confidence_calibrated"] = v.get("c_hat", v.get("confidence"))
            cal_rungs[rung] = cal_rungs.get(rung, 0) + 1
        # --- Slice 6: direction stamp + market-shrunk claim ---
        if _dc is not None:
            if not v.get("favourite_side"):
                _fav = favourite_map.get(str(v.get("eventId")))
                if _fav:
                    v["favourite_side"] = _fav
            _dc.stamp_direction(v)
            if v.get("opposite_favourite") is not None:
                direction_counts["classifiable"] += 1
                if v["opposite_favourite"]:
                    direction_counts["opposite"] += 1
            if v.get("plus_line"):
                direction_counts["plus_line"] += 1
            _fam = v.get("family") or v.get("market_family")
            if _fam:
                direction_counts["families"][_fam] = \
                    direction_counts["families"].get(_fam, 0) + 1
            if _dc.shrink_enabled(env):
                _overall = info.get("overall") or {}
                _shrink = _dc.calibration_shrink(
                    v.get("c_hat", v.get("confidence")),
                    v.get("implied_prob", v.get("p_fair_live")),
                    w_hat=w_hat, w_ci=_overall.get("w_ci"),
                    rung=v.get("cal_rung"),
                    family_n=v.get("cal_family_n"))
                v["confidence_market_shrunk_pct"] = \
                    _shrink["shrunk_confidence_pct"]
                v["calibration_effective_w"] = _shrink["effective_w"]
                v["calibration_claim"] = _shrink["claim"]
                v["calibration_printed"] = _shrink["printed"]
                if _shrink["shrunk_confidence_pct"] is not None:
                    shrink_stamped += 1
    report["selections"] = len(sels)
    report["lower_bound"] = {
        "stamped": len(lb_evs),
        "mean_lb_ev": round(sum(lb_evs) / len(lb_evs), 4) if lb_evs
        else None,
        "negative_lb_ev_share": round(
            sum(1 for e in lb_evs if e < 0) / len(lb_evs), 4)
        if lb_evs else None,
        "lb_best_agrees_with_pick": "%d/%d" % (sum(lb_agree),
                                               len(lb_agree)),
        "rank_weight_pts_per_ev": LB_RANK_WEIGHT,
        "killed": not enabled(LB_ENV, env)}
    report["xg_buckets"] = xg_counts
    report["calibration_rungs"] = cal_rungs
    report["direction_caps"] = dict(
        direction_counts,
        caps={"opposite": 0.50, "plus_line": 0.35, "family": 0.35})
    report["calibration_shrink"] = {
        "stamped": shrink_stamped, "w_hat": w_hat,
        "w_ci": (info.get("overall") or {}).get("w_ci"),
        "n_primary": info.get("n_primary"),
        "days_primary": info.get("days_primary"),
        "note": "printed claim shrunk toward de-vigged market; "
                "effective weight 0 while w-hat CI includes 0, so "
                "no confidence above market is claimed"}
    # Item 10/11 + Slice F BLOCK fix (16 Dec 2026): claims state is
    # RECOMPUTED here from the raw numbers in information_test.json.
    # Recorded passed/r12_bars booleans are never trusted: a forged
    # or stale file cannot license a claim, and a file with passing
    # numbers but no booleans still can. The registry evaluator
    # (promotion_bars.evaluate) and the corners proof bar are wired
    # in as the promotion gate; scope is overall only, so this can
    # never license a tier/family edge claim.
    _overall = info.get("overall") \
        if isinstance(info.get("overall"), dict) else {}
    _n_primary = info.get("n_primary")
    _fam_ns = [e.get("n") for e in by_family.values()
               if isinstance(e, dict)]
    _family_share = None
    if _fam_ns and isinstance(_n_primary, (int, float)) \
            and not isinstance(_n_primary, bool) \
            and math.isfinite(_n_primary) and _n_primary > 0 \
            and all(isinstance(n, (int, float))
                    and not isinstance(n, bool)
                    and math.isfinite(n)
                    and float(n).is_integer() and n >= 0
                    for n in _fam_ns) \
            and sum(_fam_ns) == _n_primary:
        _family_share = max(_fam_ns) / _n_primary
    _unmet = []
    try:
        import information_test as _it
        _met, _unmet = _it.promotion_bars_met(
            days=info.get("days_primary"),
            paired_picks=_n_primary,
            w_ci=_overall.get("w_ci"),
            brier_diff_ci=_overall.get("brier_diff_ci"),
            logloss_diff_ci=_overall.get("logloss_diff_ci"),
            clv_coverage=info.get("clv_coverage_decisive"),
            family_share=_family_share)
    except Exception as exc:  # noqa: BLE001 gate fails closed
        _met = False
        _unmet = ["information-test bars unavailable: %s" % exc]
    _apwin_promoted, _apwin_unmet = False, ["apwin bar not evaluated"]
    try:
        import promotion_bars as _pb
        _bars = {b.get("id"): b for b in _pb.load().get("bars", [])
                 if isinstance(b, dict)}
        _his = []
        for _ci in (_overall.get("brier_diff_ci"),
                    _overall.get("logloss_diff_ci")):
            _his.append(_ci[1] if isinstance(_ci, (list, tuple))
                        and len(_ci) == 2 else None)
        _upper = max(_his) if all(
            isinstance(h, (int, float)) and not isinstance(h, bool)
            and math.isfinite(h) for h in _his) else None
        _eval_ok, _eval_reasons = _pb.evaluate(
            _bars.get("calibration-edge-claim") or {},
            {"days": info.get("days_primary"),
             "paired_picks": _n_primary,
             "paired_ci_upper": _upper,
             "family_share": _family_share,
             "clv_coverage": info.get("clv_coverage_decisive"),
             "owner_approved": info.get("owner_approved")})
        _unmet = _unmet + [r for r in _eval_reasons if r not in _unmet]
        _met = _met and _eval_ok
        _apwin_result = info.get("apwin_promotion")
        _apwin_promoted, _apwin_unmet = _pb.evaluate(
            _bars.get("apwin-xg") or {},
            _apwin_result if isinstance(_apwin_result, dict) else {})
    except Exception as exc:  # noqa: BLE001 gate fails closed
        _met = False
        _unmet = _unmet + ["promotion registry unavailable: %s" % exc]
        _apwin_promoted = False
        _apwin_unmet = ["promotion registry unavailable: %s" % exc]
    _edge = bool(_met)
    # Corners are ON and booked by Peter's 16 Dec 2026 09:23 WAT
    # decision (flag default ON, slip gate is the flag alone).
    # "Promoted" stays an honest label only: flag ON *and* a
    # recorded proof bar passing, proof taken from the run record
    # when present, else the recorded proof file. Unmet bar prints
    # as not promoted with the calibration history standing.
    _corners_on = False
    _corners_promoted = False
    try:
        import corners_pricing as _corners
        _corners_on = _corners.flag_on(env)
        _proof = info.get("corners_proof")
        _corners_promoted = bool(_corners_on and
            _corners.recorded_proof_passes(
                env, _proof if isinstance(_proof, dict) else None))
    except Exception:  # noqa: BLE001 gate fails closed
        _corners_on = False
        _corners_promoted = False
    _w_ci = _overall.get("w_ci")
    _w_hat = _num(w_hat)
    report["claims"] = {
        "w_hat": _w_hat, "w_ci": _w_ci,
        "w_hat_applied_live": False,
        "edge_claim_allowed": _edge,
        "edge_claim_scope": "overall",
        "edge_claim_unmet": [] if _edge else _unmet,
        "family_share": _family_share,
        "corners_flag_on": _corners_on,
        "corners_promoted": _corners_promoted,
        "apwin_promoted": bool(_apwin_promoted),
        "apwin_unmet": [] if _apwin_promoted else _apwin_unmet,
        "note": ("w_hat %s, CI %s: %s. Corners flag %s, %s; APWin "
                 "%s (shadow only until its bars clear)."
                 % (_w_hat if _w_hat is not None else "unknown",
                    _w_ci if _w_ci else "unknown",
                    "promotion bars clear (overall scope only)"
                    if _edge else
                    "no forecasting-edge claim (bars unmet: %s)"
                    % "; ".join(_unmet),
                    "ON" if _corners_on else "OFF",
                    "promoted (proof bar passes)"
                    if _corners_promoted else
                    "active and booked (Peter 16 Dec 2026), not "
                    "promoted (proof bar unmet or unrecorded; "
                    "calibration history stands)",
                    "promoted" if _apwin_promoted else "unpromoted"))}
    try:
        report["ledger"] = _ledger_status(run_dir, env)
    except Exception as exc:  # corrupt ledger must surface, not hide
        report["ledger"] = {"status": "broken",
                            "problems": ["%s: %s" % (type(exc).__name__,
                                                     exc)]}
    if run_dir:
        try:
            with open(os.path.join(run_dir, REPORT_NAME), "w",
                      encoding="utf-8") as fh:
                json.dump(report, fh, indent=1, sort_keys=True,
                          default=str)
        except Exception as exc:
            report["errors"]["report_write"] = "%s: %s" % (
                type(exc).__name__, exc)
    return report
