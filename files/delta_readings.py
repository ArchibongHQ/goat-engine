#!/usr/bin/env python3
"""Delta first readings (14 Dec 2026) -- shadow/record-only runner.

delta_measurement.py (PR #282) shipped six measurement tools as a
library; only board_snapshot (run_manifest) and odds-age
(candidate_log) got driver callers. This module is the caller for the
rest, reading the honest data that already exists on disk:

  * draw diagnostic -- verdicts p_draw (the model's full-match draw
    probability, md["pd"] at analysis time) joined by eventId to the
    settled score in that date's scores.json. ph/pa are taken only
    where the verdict's evaluated 1X2 reason states them
    ("Model H x% / D y% / A z%"); where it does not, draw rank is
    simply not counted for that fixture. Nothing is reconstructed.
  * CLV hierarchy -- one row per reference a scored pick actually
    carries: scores clv.reference verbatim (sportybet_close /
    bookie_close; clv.py classifies bookie_close as the SportyBet
    tier under legacy naming, so the split is naming-era, recorded
    as-is) plus sharp_clv as sharp_close plus the per-pick
    consensus_clv field as football_data_consensus (recorded beside
    the headline CLV since 14 Dec 2026; older scores.json files carry
    no such field, so those days still read zero there -- a recording
    gap in the old files, not a zero measurement).
  * identity precision/recall -- needs a gold set of
    (external_id, event_id) pairs. None exists on disk (the APWin
    alias seed is name->slug, not fixture pairs), so this reads
    not_available with the exact gap. Never invented.
  * VOI -- voi_from_coverage on the run folder's coverage.json,
    equal weights (the PR #282 reading: xg > elo > weather).

Record-only: mode="shadow_record_only", doctrine_change=False, kill
switch GOAT_DELTA_MEASUREMENT=0. Nothing here selects, ranks, prices,
books or gates. Wired fail-open from p1_shadow_wiring.run_p1_shadows;
also runnable standalone:

  python3 delta_readings.py <runs-root> <out-run-dir>
"""
import gzip
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delta_measurement as dm

REPORT_JSON = "delta_readings_shadow.json"
REPORT_MD = "delta_readings_shadow.md"
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_SCORE = re.compile(r"(\d+)-(\d+)\Z")
_MODEL_1X2 = re.compile(r"Model H ([\d.]+)% / D ([\d.]+)% / A ([\d.]+)%")
GOLD_CANDIDATES = ("identity_gold.json", "identity_gold_pairs.json",
                   "gold_identity_pairs.json")


def _load_json(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        return json.load(fh)


def _verdicts(run_dir):
    for name in ("verdicts.json", "verdicts.json.gz"):
        path = os.path.join(run_dir, name)
        if os.path.isfile(path):
            data = _load_json(path)
            rows = data.get("verdicts") if isinstance(data, dict) else data
            return rows if isinstance(rows, list) else []
    return []


def collect(runs_root):
    """Draw rows + CLV rows + audit from every scored date on disk."""
    draw_rows, clv_rows = [], []
    audit = {"dates_scored": 0, "picks_total": 0,
             "draw_joined_pd": 0, "draw_with_result": 0,
             "draw_rank_stated": 0, "draw_no_pd_or_verdict": 0,
             "draw_no_result": 0, "clv_reference_rows": 0,
             "clv_picks_no_reference": 0, "sharp_quality": {}}
    if not os.path.isdir(runs_root):
        audit["gap"] = "runs root not found: %s" % runs_root
        return draw_rows, clv_rows, audit
    for date in sorted(os.listdir(runs_root)):
        if not _DATE.match(date):
            continue
        run_dir = os.path.join(runs_root, date)
        scores_path = os.path.join(run_dir, "scores.json")
        if not os.path.isfile(scores_path):
            continue
        picks = _load_json(scores_path).get("picks") or []
        audit["dates_scored"] += 1
        audit["picks_total"] += len(picks)
        verdict_by_eid = {}
        for v in _verdicts(run_dir):
            if isinstance(v, dict) and v.get("eventId"):
                verdict_by_eid.setdefault(v["eventId"], v)
        for pick in picks:
            eid = pick.get("eventId")
            pick_id = "%s:%s" % (date, eid)
            # --- CLV references this pick actually carries ---
            refs = 0
            clv = pick.get("clv") or {}
            if clv.get("clv") == "available" and clv.get("reference"):
                clv_rows.append({
                    "pick_id": pick_id, "tier": clv["reference"],
                    "clv_log": clv.get("clv_log"),
                    "usable": bool(clv.get("usable"))})
                refs += 1
            consensus = pick.get("consensus_clv") or {}
            if (consensus.get("consensus_clv") == "available"
                    and clv.get("reference") != "football_data_consensus"):
                # Headline already IS the consensus fallback on some
                # picks; counting the side field too would double it.
                clv_rows.append({
                    "pick_id": pick_id,
                    "tier": "football_data_consensus",
                    "clv_log": consensus.get("consensus_clv_log"),
                    "usable": bool(consensus.get("usable", True))})
                refs += 1
            sharp = pick.get("sharp_clv") or {}
            if sharp.get("sharp_clv") == "available":
                clv_rows.append({
                    "pick_id": pick_id, "tier": "sharp_close",
                    "clv_log": sharp.get("sharp_clv_log"),
                    "usable": True})
                refs += 1
                quality = sharp.get("clvSourceQuality") or "unstated"
                audit["sharp_quality"][quality] = \
                    audit["sharp_quality"].get(quality, 0) + 1
            if refs:
                audit["clv_reference_rows"] += refs
            else:
                # Denominator row: a pick with no reference still
                # counts against hierarchy coverage.
                clv_rows.append({"pick_id": pick_id, "tier": "other",
                                 "clv_log": None, "usable": False})
                audit["clv_picks_no_reference"] += 1
            # --- draw diagnostic join ---
            verdict = verdict_by_eid.get(eid) or {}
            pd = verdict.get("p_draw")
            if not isinstance(pd, (int, float)):
                audit["draw_no_pd_or_verdict"] += 1
                continue
            audit["draw_joined_pd"] += 1
            match = _SCORE.match(str(pick.get("result") or ""))
            if not match:
                audit["draw_no_result"] += 1
                continue
            home_goals, away_goals = int(match.group(1)), int(match.group(2))
            result = ("H" if home_goals > away_goals
                      else "D" if home_goals == away_goals else "A")
            row = {"pd": float(pd), "result": result,
                   "picked": "Draw" if (
                       str(verdict.get("market")) == "1X2"
                       and str(verdict.get("outcome")).lower() == "draw")
                   else None}
            reason = (((verdict.get("evaluated_families") or {})
                       .get("1x2") or {}).get("reason") or "")
            stated = _MODEL_1X2.search(reason)
            if stated:
                row["ph"] = float(stated.group(1)) / 100.0
                row["pa"] = float(stated.group(3)) / 100.0
                audit["draw_rank_stated"] += 1
            draw_rows.append(row)
            audit["draw_with_result"] += 1
    return draw_rows, clv_rows, audit


def identity_reading(runs_root, out_dir):
    """Gold pairs if a gold file exists; otherwise the exact gap."""
    for base in (out_dir, runs_root):
        for name in GOLD_CANDIDATES:
            path = os.path.join(base, name)
            if os.path.isfile(path):
                data = _load_json(path)
                gold = data.get("gold") or data.get("pairs") or []
                predicted = data.get("predicted") or []
                reading = dm.identity_precision_recall(predicted, gold)
                reading["gold_source"] = path
                return reading
    reading = dm.identity_precision_recall([], [])
    reading["gap"] = (
        "no gold identity pairs on disk (looked for %s in the run "
        "folder and runs root); the APWin alias seed is name->slug, "
        "not (external_id, event_id) fixture pairs, and no matcher "
        "output file of asserted pairs exists either. Precision/"
        "recall cannot be read until a gold set is labelled "
        "(bar: gold >= %d)." % ("/".join(GOLD_CANDIDATES),
                                dm.IDENTITY_BAR_MIN_GOLD))
    return reading


def build_readings(runs_root, out_dir, env=None):
    if not dm.enabled(env):
        return {"enabled": False, "mode": dm.MODE,
                "doctrine_change": False,
                "note": "disabled by GOAT_DELTA_MEASUREMENT=0"}
    draw_rows, clv_rows, audit = collect(runs_root)
    report = {
        "enabled": True, "mode": dm.MODE, "doctrine_change": False,
        "track": "shadow",
        "generated_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "runs_root": str(runs_root),
        "audit": audit,
        "draw_prior_diagnostic": dm.draw_prior_diagnostic(draw_rows,
                                                         env=env),
        "clv_hierarchy": dm.clv_hierarchy_report(clv_rows, env=env),
        "identity_precision_recall": identity_reading(runs_root, out_dir),
        "already_wired": {
            "board_snapshot": "run_manifest delta_snapshot block "
                              "(PR #282)",
            "odds_age": "candidate_log odds_age_min per candidate row "
                        "(PR #282); no stale-odds gate reads it",
        },
    }
    coverage_path = os.path.join(out_dir, "coverage.json")
    if os.path.isfile(coverage_path):
        report["voi"] = dm.voi_from_coverage(_load_json(coverage_path),
                                             env=env)
    else:
        report["voi"] = {"enabled": True, "mode": dm.MODE,
                         "doctrine_change": False, "what": "voi_ranking",
                         "status": "not_available",
                         "note": "no coverage.json in run folder"}
    return report


def render_markdown(report):
    lines = ["# Delta readings (shadow, record-only)",
             "",
             "Generated %s. Mode `%s`, doctrine_change=%s. Nothing "
             "here selects, ranks, prices, books or gates."
             % (report.get("generated_at_utc"), report.get("mode"),
                report.get("doctrine_change")), ""]
    audit = report.get("audit") or {}
    lines += ["Scored dates read: %s; scored picks: %s."
              % (audit.get("dates_scored"), audit.get("picks_total")), ""]
    draw = report.get("draw_prior_diagnostic") or {}
    lines += ["## Draw diagnostic", ""]
    if draw.get("status") == "ok":
        lines += [
            "- n = %d scored fixtures with model p_draw and a settled "
            "score (%d joined, %d without a result, %d picks with no "
            "verdict p_draw)." % (draw["n"], audit.get("draw_joined_pd"),
                                  audit.get("draw_no_result"),
                                  audit.get("draw_no_pd_or_verdict")),
            "- Draw base rate %.4f; mean stated pd %.4f; calibration "
            "gap %+.2f pts." % (draw["draw_base_rate"],
                                draw["mean_stated_pd"],
                                draw["calibration_gap_pts"]),
            "- Log-loss model %.4f vs constant prior %.4f: gain "
            "%+.4f nats (bar: n>=%d and gain>=%.3f; met=%s)."
            % (draw["logloss_model"], draw["logloss_constant_prior"],
               draw["logloss_gain_nats"],
               draw["promotion_bar"]["min_n"],
               draw["promotion_bar"]["min_logloss_gain_nats"],
               draw["promotion_bar"]["met"]),
            "- Caveat: this gain is IN-SAMPLE (the constant prior is "
            "fitted at this same sample's base rate and pd was not "
            "held out), while the bar requires a held-out gain. The "
            "met flag therefore does not yet license a doctrine "
            "proposal; it says the sample is large enough and the "
            "in-sample signal is worth a held-out test.",
            "- Brier (draw) %.4f. Draw rank counts (only where the "
            "verdict stated H/D/A, %d fixtures): %s. Draw picked %d "
            "times (rate %.4f)." % (draw["brier_draw"],
                                    audit.get("draw_rank_stated"),
                                    draw["draw_rank_counts"],
                                    draw["draw_picked"],
                                    draw["draw_pick_rate"]), ""]
    else:
        lines += ["- not_available: %s" % draw.get("note"), ""]
    clv = report.get("clv_hierarchy") or {}
    lines += ["## CLV hierarchy (reference-only)", ""]
    if clv.get("status") == "ok":
        lines += ["- Picks: %d; usable reference rows: %d; hierarchy "
                  "coverage %.4f. Headline stays %s; lower tiers are "
                  "coverage only, never pooled."
                  % (clv["n_picks"], clv["n_usable"],
                     clv["hierarchy_coverage"], clv["headline_tier"]),
                  "- Coverage counts USABLE rows only (the clv "
                  "usable flag); picks carrying any reference, usable "
                  "or not: %d. Picks with no reference at all: %d. "
                  "Sharp rows by source quality: %s."
                  % (clv["n_picks"]
                     - audit.get("clv_picks_no_reference", 0),
                     audit.get("clv_picks_no_reference"),
                     audit.get("sharp_quality")),
                  "",
                  "| tier | rank | rows | coverage | mean CLV log | "
                  "best here | cumulative |",
                  "|---|---|---|---|---|---|---|"]
        for tier in clv["tiers"]:
            lines.append("| %s | %d | %d | %.4f | %s | %d | %.4f |" % (
                tier["tier"], tier["rank"], tier["n_rows"],
                tier["coverage"], tier["mean_clv_log"],
                tier["picks_best_at_this_tier"],
                tier["cumulative_coverage"]))
        lines += ["",
                  "Note: bookie_close is the legacy name for the "
                  "SportyBet close (clv.py tiers it sportybet); the "
                  "sportybet_close/bookie_close split is naming-era, "
                  "kept verbatim. football_data_consensus rows come "
                  "from the per-pick consensus_clv field (recorded "
                  "since 14 Dec 2026); soft_close has no separate "
                  "recorder and reads zero until one exists. Days "
                  "scored before the recorder carry no consensus "
                  "field at all.", ""]
    else:
        lines += ["- not_available: %s" % clv.get("note"), ""]
    identity = report.get("identity_precision_recall") or {}
    lines += ["## Identity precision/recall", "",
              "- status: %s" % identity.get("status")]
    if identity.get("gap"):
        lines.append("- gap: %s" % identity["gap"])
    else:
        lines.append("- precision %s, recall %s (tp=%s fp=%s fn=%s)"
                     % (identity.get("precision"), identity.get("recall"),
                        identity.get("tp"), identity.get("fp"),
                        identity.get("fn")))
    voi = report.get("voi") or {}
    lines += ["", "## Value of information (coverage gaps)", ""]
    if voi.get("status") == "ok":
        for row in voi["ranking"]:
            lines.append("- %d. %s: coverage %.4f, VOI %.4f"
                         % (row["rank"], row["source"],
                            row["coverage_share"], row["voi_score"]))
    else:
        lines.append("- not_available: %s" % voi.get("note"))
    lines += ["", "Already wired elsewhere (PR #282): board snapshot "
              "in run_manifest, odds-age in candidate_log. No "
              "stale-odds gate reads either.", ""]
    return "\n".join(lines)


def write_readings(runs_root, out_dir, env=None):
    """Build + write JSON/MD sidecars into out_dir. Returns report."""
    report = build_readings(runs_root, out_dir, env=env)
    if report.get("enabled"):
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, REPORT_JSON), "w",
                  encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True, default=str)
        with open(os.path.join(out_dir, REPORT_MD), "w",
                  encoding="utf-8") as fh:
            fh.write(render_markdown(report))
    return report


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print(__doc__)
        return 2
    report = write_readings(argv[0], argv[1])
    print(json.dumps({"enabled": report.get("enabled"),
                      "draw_n": (report.get("draw_prior_diagnostic")
                                 or {}).get("n"),
                      "clv_picks": (report.get("clv_hierarchy")
                                    or {}).get("n_picks"),
                      "identity": (report.get(
                          "identity_precision_recall") or {}).get("status")},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
