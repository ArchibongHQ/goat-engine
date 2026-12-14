"""H3 Edge-component distribution (P0-3 / F5, 14 Dec 2026).

Audit finding F5: the Edge component is probably near-dead --
negative edge floored to 0, so ranking collapses to confident /
well-documented / low-variance favourites. One run of this settles
it: over every priced candidate row (candidate_log.py), report

- value_edge_pts (calibrated edge, the score input) distribution
- raw_edge_pts (model p - market p) distribution
- edge_comp (0..100 score component) distribution
- negative-edge share, zero share, floored share (edge_comp == 0,
  i.e. calibrated edge at/below the -20 clip), capped share
  (edge_comp == 100), neutral share (edge_comp == 50)
- the same for the selected subset and per family

Verdict logic is mechanical: if negative-edge candidates carry
varying edge_comp strictly between 0 and 50, the component is
signed and alive on the negative side (not floored); the floored
share says how much of the pool is clipped dead. No selection,
score or slip is touched -- read-only measurement.

CLI:
    python3 edge_log.py <run-dir> [--sample N]
    python3 edge_log.py --jsonl candidate_log_<date>.jsonl.gz
prints the report as JSON.
"""
import gzip
import json
import statistics
import sys

__all__ = ["edge_report", "distribution", "render_text"]


def render_text(report, summary=None):
    """Board-face H3 section: Edge distribution, negative-edge and
    floored shares, F5 verdict. Printed on every board (live,
    14 Dec 2026 override)."""
    o = report["overall"]
    ve, ec = o["value_edge_pts"], o["edge_comp"]
    lines = [
        "Edge distribution (H3/F5) — %d priced candidates "
        "(recomputed from final verdicts at render; any stored "
        "edge_report file from an earlier stage is stale and "
        "ignored)" % report["priced_candidates"],
    ]
    if report.get("stale_selected"):
        lines.append(
            "STALE SELECTED SUBSET: %d selected rows vs %d shipped "
            "selections -- selected-only figures below do not "
            "describe the shipped board and must not be quoted."
            % (report["selected_only"]["candidates"],
               report["expected_selected"]))
    if summary:
        lines.append(
            "Candidate log: %d offered rows logged (rows == offered), "
            "%d priced (%.1f%% of offered), %d selected"
            % (summary["offered_rows"], summary["priced_rows"],
               100 * summary["priced_share_of_offered"],
               summary["selected_rows"]))
    if ve.get("n"):
        lines += [
            "Calibrated edge pts: mean %.2f, median %.2f, p10 %.2f, "
            "p90 %.2f, min %.2f, max %.2f"
            % (ve["mean"], ve["median"], ve["p10"], ve["p90"],
               ve["min"], ve["max"]),
            "Negative-edge share %.1f%%, zero %.1f%%, positive %.1f%%"
            % (100 * ve["negative_share"], 100 * ve["zero_share"],
               100 * ve["positive_share"]),
            "Edge component (0-100): mean %.1f, median %.1f, "
            "floored (==0) %.2f%%, neutral (==50) %.2f%%, "
            "capped (==100) %.2f%%"
            % (ec["mean"], ec["median"],
               100 * o["floored_share_edge_comp_0"],
               100 * o["neutral_share_edge_comp_50"],
               100 * o["capped_share_edge_comp_100"]),
            "Selected picks: %d, negative-edge share %s"
            % (report["selected_only"]["candidates"],
               ("%.1f%%" % (100 * report["selected_only"]
                            ["value_edge_pts"]["negative_share"]))
               if report["selected_only"]["value_edge_pts"].get("n")
               else "n/a"),
            report["f5_verdict"],
        ]
    return "\n".join(lines)


def _pct(values, q):
    if not values:
        return None
    s = sorted(values)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return round(s[i], 3)


def distribution(values):
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "mean": round(statistics.fmean(vals), 3),
        "median": round(statistics.median(vals), 3),
        "p10": _pct(vals, 0.10), "p25": _pct(vals, 0.25),
        "p75": _pct(vals, 0.75), "p90": _pct(vals, 0.90),
        "min": round(min(vals), 3), "max": round(max(vals), 3),
        "negative_share": round(
            sum(1 for v in vals if v < 0) / len(vals), 4),
        "zero_share": round(
            sum(1 for v in vals if v == 0) / len(vals), 4),
        "positive_share": round(
            sum(1 for v in vals if v > 0) / len(vals), 4),
    }


def _block(rows):
    comps = [r["edge_comp"] for r in rows if r.get("edge_comp") is not None]
    neg = [r for r in rows
           if r.get("value_edge_pts") is not None
           and r["value_edge_pts"] < 0
           and r.get("edge_comp") is not None]
    n = len(comps) or 1
    return {
        "candidates": len(rows),
        "value_edge_pts": distribution(
            [r.get("value_edge_pts") for r in rows]),
        "raw_edge_pts": distribution(
            [r.get("raw_edge_pts") for r in rows]),
        "edge_comp": distribution(comps),
        "floored_share_edge_comp_0": round(
            sum(1 for c in comps if c == 0) / n, 4),
        "capped_share_edge_comp_100": round(
            sum(1 for c in comps if c == 100) / n, 4),
        "neutral_share_edge_comp_50": round(
            sum(1 for c in comps if c == 50) / n, 4),
        "negative_edge_candidates": len(neg),
        "negative_edge_comp_varies": len(
            {r["edge_comp"] for r in neg}) > 1,
        "negative_edge_comp_min": (min(r["edge_comp"] for r in neg)
                                   if neg else None),
        "negative_edge_comp_max": (max(r["edge_comp"] for r in neg)
                                   if neg else None),
        "negative_edge_floored_share": (
            round(sum(1 for r in neg if r["edge_comp"] == 0)
                  / len(neg), 4) if neg else None),
    }


def edge_report(rows, expected_selected=None):
    """Edge distribution on frozen denominators
    (metric_definitions): priced = priced candidate rows; selected
    = rows selected against the FINAL verdicts. expected_selected
    is the shipped selection count; a mismatch marks the selected
    subset stale instead of quoting it as the shipped board (the
    14 Dec stored report described 101 selected for a 68 board)."""
    priced = [r for r in rows if r.get("priced")]
    selected = [r for r in priced if r.get("selected")]
    eligible = [r for r in priced if r.get("eligible")]
    by_family = {}
    for r in priced:
        by_family.setdefault(r.get("family") or "unknown", []).append(r)
    overall = _block(priced)
    if overall["negative_edge_candidates"] and \
            overall["negative_edge_comp_varies"] and \
            (overall["negative_edge_floored_share"] or 0) < 0.5:
        verdict = ("F5 NOT CONFIRMED as floored-dead: negative-edge "
                   "candidates carry varying signed edge_comp "
                   "(min %s, max %s); floored share of negative-edge "
                   "pool %s, of all candidates %s"
                   % (overall["negative_edge_comp_min"],
                      overall["negative_edge_comp_max"],
                      overall["negative_edge_floored_share"],
                      overall["floored_share_edge_comp_0"]))
    elif overall["negative_edge_candidates"]:
        verdict = ("F5 CONFIRMED: negative-edge pool is floored/clipped "
                   "(floored share of negative-edge pool %s)"
                   % overall["negative_edge_floored_share"])
    else:
        verdict = "F5 UNSETTLED: no negative-edge candidates in pool"
    return {
        "basis": "recomputed_at_render_from_final_verdicts",
        "denominator": "priced candidate rows; selected subset "
                       "against final verdicts",
        "expected_selected": expected_selected,
        "stale_selected": bool(
            expected_selected is not None
            and len(selected) != expected_selected),
        "priced_candidates": len(priced),
        "overall": overall,
        "eligible_only": _block(eligible),
        "selected_only": _block(selected),
        "by_family": {fam: _block(rs) for fam, rs in
                      sorted(by_family.items())},
        "f5_verdict": verdict,
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--jsonl":
        rows = []
        with gzip.open(args[1], "rt") as f:
            for line in f:
                rows.append(json.loads(line))
    else:
        sample = None
        if "--sample" in args:
            i = args.index("--sample")
            sample = int(args[i + 1])
            del args[i:i + 2]
        if len(args) != 1:
            sys.exit("usage: edge_log.py <run-dir> [--sample N] | "
                     "--jsonl FILE")
        import candidate_log as cl
        events, candidates, verdicts, run_date = cl.load_run(
            args[0], sample)
        rows, _ = cl.build_rows(events, candidates, verdicts, run_date)
    print(json.dumps(edge_report(rows), indent=1))
