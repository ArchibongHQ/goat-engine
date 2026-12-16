#!/usr/bin/env python3
"""P1/P3 shadow wiring (14 Dec 2026): record-only sidecars beside the board.

The P1 modules merged in PR #271 (NB corners, Dixon-Coles) and PR #274
(lower-bound selector, weights experiment, calibration ladder, hypothesis
registry) were libraries with no driver caller. This module is that caller:
merge_main invokes run_p1_shadows() AFTER p0_live has settled the live
picks, and every slice here only records. Nothing selects, prices, books,
or mutates a verdict; corners flag stays OFF; no Under is ever a shadow
pick (Under rows exist only to complete a probability space, flagged
selectable=False by the underlying modules).

Fail-open by construction: each slice runs in its own try/except, errors
land in p1_shadow_report.json (and the merge log), and delivery is never
blocked by a shadow. Kill switches: GOAT_P1_SHADOW_WIRING=0 kills all;
per-slice switches live in the modules (GOAT_NB_CORNERS_SHADOW,
GOAT_DIXON_COLES_SHADOW, GOAT_P1_LB_SELECTOR, GOAT_P1_WEIGHTS_EXP,
GOAT_P1_CAL_LADDER).

Sidecars written into the run folder:
  nb_corners_shadow.jsonl    NB corners rows (all offered lines, one space)
  dixon_coles_shadow.jsonl   DC scoreline rows (all goal families, one matrix)
  p1_selector_shadow.jsonl   LB selector + weights shadow rankings per fixture
  p1_shadow_report.json      counts, calibration sample sizes + ladder rungs,
                             P3 cheap-shadow records, errors, promotion bars

Calibration sample size decision (P1-5): printed as a board FOOTNOTE
(build_report.p1_shadow_section), not per-pick. Per-pick printing was
rejected: confidence renders at many sites, verdict family names do not
map 1:1 onto the settled-sample family names in information_test.json,
and a stale/mismatched per-pick n would misstate the evidence behind
that pick. The footnote prints the overall n/days and per-family n with
ladder rung, sourced from the same report file written here.

P3 cheap shadows (record-only, promotion bars in the report):
  * conditional dependence: DC rho diagnostic (draw-probability shift
    rho=-0.10 vs independent Poisson) + story count_serial_rho summary.
    No conditional-dependence model is fitted.
  * Venn-Abers: eligibility record only (>=300 settled per occupied
    bin, FINAL-PLAN s8); bins frozen 14 Dec 2026 (venn_abers_bins,
    registry H-2026-12-14-CAL) and counted by the eligibility counter
    in information_test.json. Older information_test.json files without
    bin counts record eligibility as not-yet-proven, never assumed.
  * learned blend weight: w_hat recorded from information_test.json
    (0.0 on the 14 Dec sample); no blend is applied live.
  * R22 (Claude reading list): BLOCKED -- section 6/7/Appendix B were
    not in the supplied audit file (FINAL-PLAN s8). Recorded, not invented.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MASTER_ENV = "GOAT_P1_SHADOW_WIRING"
REPORT_NAME = "p1_shadow_report.json"
SELECTOR_LOG = "p1_selector_shadow.jsonl"

PROMOTION_BARS = {
    "nb_corners": "R12: paired Brier/log-loss vs Poisson AND devigged "
                  "market, day-clustered CI upper < 0, >=7 scored days, "
                  ">=3000 paired rows, family share <=35%; corners flag "
                  "decision + explicit owner approval",
    "dixon_coles": "R12 as NB, vs devigged market AND incumbent family "
                   "pricing, plus board replay diff explained pick-by-pick; "
                   "explicit owner approval",
    "lower_bound_weights": ">=3000 paired rows, >=7 scored days, paired "
                           "log-loss/Brier vs live, Holm-adjusted; explicit "
                           "owner approval (doctrine change)",
    "calibration_ladder": "Beta/Platt eligible >=300 settled/family, "
                          "Venn-Abers >=300/bin; frozen-holdout log-loss "
                          "beats identity and market; owner approval",
    "p3_conditional_dependence": "diagnostic only; a fitted model needs "
                                 "its own hypothesis-registry entry + R12 bar",
    "p3_learned_blend": "w_hat CI excluding 0 on >=7 scored days / >=3000 paired "
                        "picks (R12) before any live blend; owner approval",
}


def enabled(env=None):
    val = (os.environ if env is None else env).get(MASTER_ENV)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _corners_books(event):
    """{market name: {outcome: odds}} for the three NB corners markets."""
    books = {}
    markets = ((event or {}).get("odds") or {}).get("markets") \
        or (event or {}).get("markets") or []
    for mk in markets:
        name = mk.get("name") or mk.get("desc")
        if name not in ("Corners - Over/Under", "Home Team Total Corners",
                        "Away Team Total Corners"):
            continue
        outs = mk.get("outcomes") or {}
        if isinstance(outs, dict):
            books.setdefault(name, {}).update(
                {k: v for k, v in outs.items() if _num(v)})
        else:
            for o in outs:
                if isinstance(o, dict) and _num(o.get("odds")):
                    books.setdefault(name, {})[o.get("desc") or o.get("name")] = o["odds"]
    return books


def _story_records(run_dir, story_by_eid):
    """{eventId: merged story record} with the model fields present.

    Live shape (14 Dec 2026 defect): story_verdicts.json records carry
    mu_corners_home/away, lambda_home/away, league and
    count_serial_rho on the OUTER record, while merge_main passes
    story_by_eid = the inner story_verdict sub-dict (pick fields
    only). Reading the inner dict alone recorded 0 NB/DC fixtures --
    header-only sidecars -- while unit tests feeding outer-shaped
    dicts passed. So: load the outer records from the run folder and
    merge (outer model fields win, inner/passed fields fill gaps).
    Returns (records, source_note)."""
    records = {}
    source = "story_by_eid argument only (no story_verdicts.json read)"
    path = os.path.join(run_dir, "story_verdicts.json")
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        rows = doc.get("verdicts") if isinstance(doc, dict) else doc
        if isinstance(rows, dict):
            rows = [dict(v, eventId=k) for k, v in rows.items()
                    if isinstance(v, dict)]
        for rec in rows or []:
            if not isinstance(rec, dict):
                continue
            inner = rec.get("story_verdict")
            merged = dict(inner) if isinstance(inner, dict) else {}
            merged.update({k: v for k, v in rec.items()
                           if k != "story_verdict" and v is not None})
            eid = merged.get("eventId") or rec.get("eventId")
            if eid:
                records[eid] = merged
        if records:
            source = "story_verdicts.json outer records (%d) merged " \
                     "with inner story_verdict" % len(records)
    except FileNotFoundError:
        pass
    except Exception as exc:  # noqa: BLE001 - recorded, never blocks
        source = "story_verdicts.json unreadable (%s: %s); " \
                 "story_by_eid argument only" % (type(exc).__name__, exc)
    for eid, story in (story_by_eid or {}).items():
        if not isinstance(story, dict):
            continue
        merged = dict(story)
        merged.update({k: v for k, v in records.get(eid, {}).items()
                       if v is not None})
        records[eid] = merged
    return records, source


def _candidate_rows(entry, verdict):
    """Normalise batch candidates to p1_selector_shadow's input shape."""
    rows = []
    for c in (entry or {}).get("cands") or []:
        if not isinstance(c, dict):
            continue
        sb = c.get("score_breakdown") or {}
        rows.append({
            "market": c.get("market"), "outcome": c.get("outcome"),
            "family": c.get("family") or c.get("market_family"),
            "odds": c.get("odds"),
            "chance": c.get("raw", c.get("raw_prob", c.get("p_win"))),
            "fair_prob": c.get("imp", c.get("implied_prob")),
            "thin": bool((verdict or {}).get("thin_data")),
            "data_score": (verdict or {}).get("verdict_data_score"),
            "edge": sb.get("edge", c.get("edge")),
            "confidence": sb.get("confidence", c.get("conf")),
            "data": sb.get("data", c.get("data")),
            "lowvar": sb.get("lowvar", c.get("lv")),
            "news": sb.get("news", c.get("news")),
        })
    return rows


def _calibration_record(run_dir):
    """Sample sizes + ladder rungs + P3 blend/Venn-Abers records.

    Source: information_test.json in the run folder (P0-2). Missing file
    is recorded as missing, never invented."""
    import p1_selector_shadow as sel
    path = os.path.join(run_dir, "information_test.json")
    if not os.path.exists(path):
        return {"source": None, "note": "information_test.json absent in "
                "run folder; sample sizes not publicly available this run"}
    with open(path, encoding="utf-8") as fh:
        info = json.load(fh)
    import venn_abers_bins as vb
    counter_families = ((info.get("venn_abers") or {}).get("families")
                        or {})
    families = {}
    for fam, rec in sorted((info.get("by_family") or {}).items()):
        n = int(rec.get("n") or 0)
        counted = counter_families.get(fam) or rec.get("venn_abers")
        if counted:
            va = {
                "venn_abers_eligible": bool(counted.get("eligible")),
                "venn_abers_bin_counts": counted.get("bin_counts"),
                "venn_abers_shortfall": counted.get("total_shortfall"),
                "venn_abers_note": "frozen bins %s (digest %s); "
                                   ">=300 settled per occupied bin, "
                                   "post-freeze decisive rows only; "
                                   "eligibility licenses the shadow "
                                   "comparison only, never promotion"
                                   % (vb.BIN_DEFINITION["id"],
                                      vb.BIN_DEFINITION["digest"][:12]),
            }
        else:
            va = {
                "venn_abers_eligible": False,
                "venn_abers_bin_counts": None,
                "venn_abers_shortfall": None,
                "venn_abers_note": "needs >=300 settled per occupied "
                                   "frozen bin; bin counts not in this "
                                   "information_test.json, eligibility "
                                   "not assumed",
            }
        families[fam] = {
            "n": n, "days": rec.get("days"), "rung": sel.ladder_rung(n),
            "to_300": max(0, 300 - n), **va,
        }
    overall = info.get("overall") or {}
    return {
        "source": "information_test.json",
        "n_primary": info.get("n_primary"), "days_primary": info.get("days_primary"),
        "families": families,
        "venn_abers_bin_definition": vb.BIN_DEFINITION,
        "venn_abers_eligible_families":
            (info.get("venn_abers") or {}).get("eligible_families", []),
        "learned_blend_weight": {
            "w_hat": info.get("w_hat", overall.get("w_hat")),
            "w_hat_prior": overall.get("w_hat_prior"),
            "applied_live": False,
            "note": "record-only; w_hat=0 means no proven incremental "
                    "information beyond the de-vigged market price on "
                    "this sample",
            "promotion_bar": PROMOTION_BARS["p3_learned_blend"],
        },
        "sample_size_printing": "board footnote (build_report."
                                "p1_shadow_section); per-pick rejected -- "
                                "family-name mismatch + many render sites "
                                "would misstate per-pick evidence",
    }


def run_p1_shadows(run_dir, verdicts, candidates_by_eid, events_by_id,
                   story_by_eid, date, env=None):
    """Write all P1/P3 sidecars; return the report dict. Never raises."""
    report = {"date": date, "track": "shadow", "decides": False,
              "corners_flag": "OFF (unchanged)", "slices": {}, "errors": {},
              "promotion_bars": PROMOTION_BARS,
              "r22": {"status": "BLOCKED",
                      "reason": "Claude audit section 6/7/Appendix B not "
                                "in supplied file (FINAL-PLAN s8); reading "
                                "list not adopted sight-unseen"}}
    if not enabled(env):
        report["killed"] = MASTER_ENV
        return report
    verdict_by_eid = {v.get("eventId"): v for v in verdicts or []
                      if isinstance(v, dict)}
    story_records, story_source = _story_records(run_dir, story_by_eid)
    report["story_source"] = story_source
    report["story_fixtures"] = len(story_records)

    # --- NB corners (live recording; corners flag OFF for selections) -----
    try:
        import nb_corners_shadow as nb
        fixtures, skips = [], {"missing_mu_corners": 0}
        for eid, story in story_records.items():
            if not (_num(story.get("mu_corners_home"))
                    and _num(story.get("mu_corners_away"))):
                skips["missing_mu_corners"] += 1
            fixtures.append({
                "event_id": eid, "league": story.get("league"),
                "mu_home": story.get("mu_corners_home"),
                "mu_away": story.get("mu_corners_away"),
                "markets": _corners_books((events_by_id or {}).get(eid)),
            })
        n = nb.write_shadow_log(fixtures, os.path.join(run_dir, nb.LOG_NAME))
        recs = [nb.shadow_record(f) for f in fixtures] if nb.enabled() else []
        rows = sum(len(r["rows"]) for r in recs if r)
        skips["recorded_no_offered_corners_lines"] = \
            sum(1 for r in recs if r and not r["rows"])
        report["slices"]["nb_corners"] = {
            "fixtures_seen": len(fixtures),
            "fixtures_recorded": n, "rows": rows,
            "fixtures_with_offered_corners_lines":
                sum(1 for r in recs if r and r["rows"]),
            "skip_reasons": skips,
            "log": nb.LOG_NAME,
            "mu_source": "story_verdicts outer mu_corners_home/away",
            "corners_flag": "OFF for selections; model rows record live",
            "killed": not nb.enabled()}
        if nb.enabled() and fixtures and n == 0:
            report["errors"]["nb_corners_empty"] = (
                "EMPTY: 0/%d fixtures recorded, sidecar header-only "
                "(skips=%s, story_source=%s) -- wiring/input defect, "
                "not a quiet day" % (len(fixtures), skips, story_source))
        elif nb.enabled() and n and rows == 0:
            report["errors"]["nb_corners_no_rows"] = (
                "NO ROWS: %d fixtures recorded but 0 offered-line rows "
                "(skips=%s) -- corners markets not reaching the writer"
                % (n, skips))
    except Exception as exc:  # noqa: BLE001 - shadow must never block board
        report["errors"]["nb_corners"] = "%s: %s" % (type(exc).__name__, exc)

    # --- Dixon-Coles + conditional-dependence diagnostic ------------------
    try:
        import dixon_coles_shadow as dc
        fixtures, draw_shifts, serial = [], [], []
        dc_skips = {"missing_lambda": 0}
        for eid, story in story_records.items():
            lam_h = story.get("lambda_home", story.get("mu_home"))
            lam_a = story.get("lambda_away", story.get("mu_away"))
            if not (_num(lam_h) and _num(lam_a)):
                dc_skips["missing_lambda"] += 1
            fixtures.append({"event_id": eid, "league": story.get("league"),
                             "lam_home": lam_h, "lam_away": lam_a})
            if _num(lam_h) and _num(lam_a):
                d_rho = dc.derive_all(lam_h, lam_a, dc.DEFAULT_RHO)["1x2"]["draw"][0]
                d_ind = dc.derive_all(lam_h, lam_a, 0.0)["1x2"]["draw"][0]
                draw_shifts.append(d_rho - d_ind)
            rho_rec = story.get("count_serial_rho")
            if isinstance(rho_rec, dict):
                for v in rho_rec.values():
                    if isinstance(v, dict):
                        serial.extend(x for x in v.values()
                                      if _num(x) is not None)
                    elif _num(v) is not None:
                        serial.append(v)
        n = dc.write_shadow_log(fixtures, os.path.join(run_dir, dc.LOG_NAME))
        report["slices"]["dixon_coles"] = {
            "fixtures_seen": len(fixtures),
            "fixtures_recorded": n, "rows": n,
            "skip_reasons": dc_skips,
            "log": dc.LOG_NAME, "rho": dc.DEFAULT_RHO,
            "rho_fitted": False, "killed": not dc.enabled()}
        if dc.enabled() and fixtures and n == 0:
            report["errors"]["dixon_coles_empty"] = (
                "EMPTY: 0/%d fixtures recorded, sidecar header-only "
                "(skips=%s, story_source=%s) -- wiring/input defect, "
                "not a quiet day" % (len(fixtures), dc_skips, story_source))
        report["slices"]["p3_conditional_dependence"] = {
            "note": "diagnostic only; no conditional-dependence model fitted",
            "dc_rho": dc.DEFAULT_RHO,
            "mean_draw_prob_shift_vs_independent":
                round(sum(draw_shifts) / len(draw_shifts), 5) if draw_shifts else None,
            "n_fixtures": len(draw_shifts),
            "story_count_serial_rho": {
                "n_values": len(serial),
                "mean": round(sum(serial) / len(serial), 5) if serial else None},
            "promotion_bar": PROMOTION_BARS["p3_conditional_dependence"]}
    except Exception as exc:  # noqa: BLE001
        report["errors"]["dixon_coles"] = "%s: %s" % (type(exc).__name__, exc)

    # --- LB selector + weights shadow rankings ----------------------------
    try:
        import p1_selector_shadow as sel
        fixtures = []
        for eid, entry in (candidates_by_eid or {}).items():
            verdict = verdict_by_eid.get(eid) or {}
            fixtures.append({
                "eventId": eid,
                "candidates": _candidate_rows(entry, verdict),
                "live_pick": {"market": verdict.get("market"),
                              "outcome": verdict.get("outcome")},
            })
        rows = sel.shadow_log_for_board(fixtures, env=env)
        with open(os.path.join(run_dir, SELECTOR_LOG), "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, sort_keys=True, default=str) + "\n")
        lb_agree = [r["lower_bound"]["agrees_with_live"] for r in rows
                    if r.get("lower_bound")
                    and r["lower_bound"].get("agrees_with_live") is not None]
        report["slices"]["lower_bound_weights"] = {
            "fixtures_recorded": len(rows), "log": SELECTOR_LOG,
            "lb_agrees_with_live": "%d/%d" % (sum(lb_agree), len(lb_agree)),
            "weights_all_agree_top": sum(
                1 for r in rows if (r.get("weights") or {}).get("all_agree_top"))}
    except Exception as exc:  # noqa: BLE001
        report["errors"]["lower_bound_weights"] = "%s: %s" % (type(exc).__name__, exc)

    # --- Calibration ladder sample sizes + P3 blend/Venn-Abers ------------
    try:
        report["slices"]["calibration_ladder"] = _calibration_record(run_dir)
    except Exception as exc:  # noqa: BLE001
        report["errors"]["calibration_ladder"] = "%s: %s" % (type(exc).__name__, exc)

    # --- Hypothesis registry validation (record; preflight gates it) ------
    try:
        import hypothesis_registry as hr
        registry, reg_path, searched = hr.load_resolved(run_dir=run_dir)
        errors = hr.validate(registry)
        # Materialise the registry into the run folder so the board
        # artifact is self-contained (14 Dec: module copied flat into
        # the run folder, karpathy-loop/ was not, load() died).
        run_copy = os.path.join(run_dir, "karpathy-loop",
                                "hypothesis_registry.json")
        materialised = False
        if os.path.abspath(reg_path) != os.path.abspath(run_copy):
            hr.save(registry, run_copy)
            materialised = True
        report["slices"]["hypothesis_registry"] = {
            "hypotheses": len(registry.get("hypotheses") or []),
            "validation_errors": errors,
            "source_path": reg_path, "searched": searched,
            "run_folder_copy": run_copy, "materialised": materialised}
        if errors:
            report["errors"]["hypothesis_registry_invalid"] = \
                "; ".join(errors)
    except Exception as exc:  # noqa: BLE001
        report["errors"]["hypothesis_registry"] = "%s: %s" % (type(exc).__name__, exc)

    # --- Delta readings: draw diagnostic + CLV hierarchy + identity ---
    # Record-only (delta_readings.py, PR #282 tools): reads scored
    # history from the runs root beside this run folder and writes
    # delta_readings_shadow.json/.md here. Identity reads
    # not_available until a gold pair set exists. Fail-open like
    # every slice; kill switch GOAT_DELTA_MEASUREMENT=0.
    try:
        import delta_readings as dr
        runs_root = os.path.dirname(os.path.abspath(run_dir))
        readings = dr.write_readings(runs_root, run_dir, env=env)
        draw = readings.get("draw_prior_diagnostic") or {}
        clv = readings.get("clv_hierarchy") or {}
        identity = readings.get("identity_precision_recall") or {}
        report["slices"]["delta_readings"] = {
            "enabled": readings.get("enabled"),
            "log": dr.REPORT_JSON, "markdown": dr.REPORT_MD,
            "draw_n": draw.get("n"),
            "draw_logloss_gain_nats": draw.get("logloss_gain_nats"),
            "clv_picks": clv.get("n_picks"),
            "clv_hierarchy_coverage": clv.get("hierarchy_coverage"),
            "identity_status": identity.get("status")}
    except Exception as exc:  # noqa: BLE001
        report["errors"]["delta_readings"] = "%s: %s" % (
            type(exc).__name__, exc)

    try:
        with open(os.path.join(run_dir, REPORT_NAME), "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True, default=str)
    except Exception as exc:  # noqa: BLE001
        report["errors"]["report_write"] = "%s: %s" % (type(exc).__name__, exc)
    return report
