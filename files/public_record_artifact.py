"""Daily public record artifact, built but never published here (B48, Q09).

One dated artifact per scored record, from scored records only: hit
rate against claimed confidence, calibration by band, CLV by tier and
the flat 1 unit result, with misses shown beside wins. The headline
and CLV numbers come from calibration_website_feed.build so the
artifact, the website feed and the scorecard cannot contradict each
other; this module adds the per-day rows, the band table, the flat
stake total, source hashes and the publishable gate.

The gate is the Q09 claims policy plus the bars the feed already
carries: at least 30 scored days, at least 30 decisive picks, at
least 300 resolved picks in every printed calibration bin, a printed
confidence interval, CLV coverage at least 80 percent on the labelled
SportyBet close, every required field present, and no banned claim
word in the rendered copy. Until every bar passes the artifact says
publishable false and names each reason. Building is not publishing:
published is always false, there is no publish path in this module,
the CLI refuses a publish flag, and write() refuses the public site
folders. A human publish step, with the claims ledger check, is a
separate decision. Each artifact file is written through an exclusive
temp inode in the output folder and moved onto its target with
os.replace, so a name planted at the old fixed temp path is never
written through.
"""
import glob
import hashlib
import json
import math
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calibration_website_feed as _feed

TARGET_DAYS = 30
MIN_DECISIVE = 30
MIN_PER_BIN = 300
MIN_CLV_COVERAGE_PCT = 80.0
# Mirrored from the Q09 gate in app/qqueue/direction/src/index.mjs.
BANNED_CLAIM_WORDS = ("guaranteed", "sure odds", "banker", "fixed match",
                      "profit", "sure win", "risk free", "100%")
PUBLISH_SURFACES = ("app/web-home", "app/public-app", "app/user-dashboard")


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _wilson_ci_pct(wins, decisive):
    if not decisive:
        return None
    z = 1.96
    p = wins / decisive
    den = 1 + z * z / decisive
    mid = (p + z * z / (2 * decisive)) / den
    half = z * math.sqrt(p * (1 - p) / decisive + z * z / (4 * decisive ** 2)) / den
    return {"low_pct": round(100 * max(0.0, mid - half), 1),
            "high_pct": round(100 * min(1.0, mid + half), 1),
            "level_pct": 95, "n": decisive}


def _day_rows(runs_dir):
    """Per-day rows, band totals, flat stake and source hashes."""
    days, bands, sources = [], {}, []
    flat_units, flat_graded = 0.0, 0
    for path in sorted(glob.glob(os.path.join(runs_dir, "*", "scores.json"))):
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            d = json.loads(raw)
        except Exception:
            continue
        overall = (d.get("summary") or {}).get("overall") or {}
        if not overall.get("n_graded"):
            continue
        wins, losses = overall.get("n_win", 0), overall.get("n_loss", 0)
        units = _num(overall.get("profit_units"))
        days.append({"date": d.get("date"), "graded": overall.get("n_graded"),
                     "wins": wins, "losses": losses,
                     "pushes": overall.get("n_push", 0),
                     "hit_rate_pct": round(100 * wins / (wins + losses), 1)
                     if wins + losses else None,
                     "flat_stake_units": units})
        if units is not None:
            flat_units += units
            flat_graded += overall.get("n_graded", 0)
        sources.append({"date": d.get("date"),
                        "sha256": hashlib.sha256(raw).hexdigest()})
        for band in d.get("by_confidence_band") or []:
            if not isinstance(band, dict) or not band.get("band"):
                continue
            row = bands.setdefault(band["band"], {
                "band": band["band"], "wins": 0, "losses": 0,
                "band_midpoint_sum": 0.0, "band_midpoint_n": 0})
            row["wins"] += band.get("n_win", 0)
            row["losses"] += band.get("n_loss", 0)
            claimed = _num(band.get("band_midpoint_fraction", band.get("claimed")))
            n = band.get("n_win", 0) + band.get("n_loss", 0)
            if claimed is not None and n:
                row["band_midpoint_sum"] += claimed * 100 * n
                row["band_midpoint_n"] += n
    band_rows = []
    for band in sorted(bands):
        row = bands[band]
        resolved = row["wins"] + row["losses"]
        band_rows.append({
            "band": band, "resolved": resolved, "wins": row["wins"],
            "losses": row["losses"],
            "band_midpoint_diagnostic_pct": round(
                row["band_midpoint_sum"] / row["band_midpoint_n"], 1)
            if row["band_midpoint_n"] else None,
            "band_midpoint_label":
                "band midpoint diagnostic only, not signed claimed "
                "probability",
            "hit_rate_pct": round(100 * row["wins"] / resolved, 1) if resolved else None})
    return days, band_rows, sources, round(flat_units, 2), flat_graded


def build(runs_dir):
    feed = _feed.build(runs_dir)
    days, bands, sources, flat_units, flat_graded = _day_rows(runs_dir)
    decisive = feed["decisive_picks"]
    ci = _wilson_ci_pct(feed["wins"], decisive)
    per_bin_min = min((b["resolved"] for b in bands), default=None)
    flat_roi_pct = round(100 * flat_units / flat_graded, 2) if flat_graded else None
    headline = {
        "sample_size": decisive,
        "hit_rate_pct": feed["hit_rate_pct"],
        "hit_rate_ci": ci,
        "stated_confidence_pct": feed["claimed_confidence_pct"],
        "mean_clv_pct": feed["mean_clv_pct"],
        "clv_coverage_pct": feed["clv_coverage_pct"],
        "flat_stake_units": flat_units if flat_graded else None,
        "flat_stake_roi_pct": flat_roi_pct,
        "as_of_date": feed["latest_scored_date"],
        "reproducible_from": "daily-runs scores.json, sha256 per source day",
    }
    artifact = {
        "kind": "daily_public_record",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "published": False,
        "status": feed["status"],
        "claim": feed["claim"],
        "scored_days": feed["scored_days"],
        "scored_shipped_days": feed["scored_shipped_days"],
        "summary_fallback_days": feed["summary_fallback_days"],
        "target_days": TARGET_DAYS,
        "headline": headline,
        "per_bin_min_resolved": per_bin_min,
        "calibration_bands": bands,
        "clv_record": feed["clv_record"],
        "clv_rolling": feed["clv_rolling"],
        "days": days,
        "sources": sources,
        "source": feed["source"],
    }
    reasons = _gate_reasons(artifact)
    artifact["publishable"] = not reasons
    artifact["gate"] = {
        "policy": "Q09 claims and proof policy",
        "bars": {"scored_days": TARGET_DAYS, "decisive_picks": MIN_DECISIVE,
                 "resolved_per_bin": MIN_PER_BIN,
                 "clv_coverage_pct": MIN_CLV_COVERAGE_PCT,
                 "confidence_interval_printed": True},
        "reasons": reasons,
    }
    artifact["fingerprint"] = _fingerprint(artifact)
    return artifact


def _gate_reasons(artifact):
    head = artifact["headline"]
    reasons = []
    if artifact["scored_days"] < TARGET_DAYS:
        reasons.append("scored days %d below %d" % (artifact["scored_days"], TARGET_DAYS))
    if head["sample_size"] < MIN_DECISIVE:
        reasons.append("decisive picks %d below minimum %d, show no figure"
                       % (head["sample_size"], MIN_DECISIVE))
    if artifact["per_bin_min_resolved"] is None:
        reasons.append("no calibration bin has resolved picks")
    elif artifact["per_bin_min_resolved"] < MIN_PER_BIN:
        reasons.append("smallest calibration bin has %d resolved, below %d"
                       % (artifact["per_bin_min_resolved"], MIN_PER_BIN))
    for field in ("hit_rate_pct", "hit_rate_ci", "stated_confidence_pct",
                  "mean_clv_pct", "clv_coverage_pct", "flat_stake_roi_pct",
                  "as_of_date"):
        if head[field] is None:
            reasons.append("missing required field: %s" % field)
    if (head["clv_coverage_pct"] is not None
            and head["clv_coverage_pct"] < MIN_CLV_COVERAGE_PCT):
        reasons.append("CLV coverage %s percent below %s percent bar"
                       % (head["clv_coverage_pct"], MIN_CLV_COVERAGE_PCT))
    copy = render_markdown(artifact).lower()
    for word in BANNED_CLAIM_WORDS:
        if word in copy:
            reasons.append("banned word in copy: %s" % word)
    return reasons


def _fingerprint(artifact):
    stable = {k: v for k, v in artifact.items()
              if k not in ("generated_at", "fingerprint")}
    return hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()


def _show(value, suffix=""):
    return "not available" if value is None else "%s%s" % (value, suffix)


def render_markdown(artifact):
    head = artifact["headline"]
    ci = head["hit_rate_ci"] or {}
    lines = [
        "# Daily public record, %s" % _show(head["as_of_date"]),
        "",
        artifact["claim"],
        "",
        "Scored days: %d of %d. Decisive picks: %d, wins and losses both shown."
        % (artifact["scored_days"], artifact["target_days"], head["sample_size"]),
        "Hit rate: %s (95 percent interval %s to %s). Stated confidence: %s."
        % (_show(head["hit_rate_pct"], " percent"), _show(ci.get("low_pct")),
           _show(ci.get("high_pct")), _show(head["stated_confidence_pct"], " percent")),
        "Mean closing-line value: %s on %s coverage of the labelled close."
        % (_show(head["mean_clv_pct"], " percent"),
           _show(head["clv_coverage_pct"], " percent")),
        "Flat 1 unit result: %s units, return on stake %s."
        % (_show(head["flat_stake_units"]), _show(head["flat_stake_roi_pct"], " percent")),
        "",
        "## Calibration by band",
        "",
        "| Band | Resolved | Wins | Losses | Band midpoint diagnostic | Hit rate |",
        "|---|---|---|---|---|---|",
    ]
    for band in artifact["calibration_bands"]:
        lines.append("| %s | %d | %d | %d | %s | %s |" % (
            band["band"].replace("%", " percent"), band["resolved"],
            band["wins"], band["losses"],
            _show(band["band_midpoint_diagnostic_pct"]), _show(band["hit_rate_pct"])))
    lines += ["", "## Scored days", "",
              "| Date | Graded | Wins | Losses | Hit rate | Flat units |",
              "|---|---|---|---|---|---|"]
    for day in artifact["days"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            day["date"], day["graded"], day["wins"], day["losses"],
            _show(day["hit_rate_pct"]), _show(day["flat_stake_units"])))
    gate = artifact.get("gate") or {}
    lines += ["", "Publishable: %s. Published: no." % (
        "yes" if artifact.get("publishable") else "no")]
    for reason in gate.get("reasons", []):
        lines.append("- Gate: %s" % reason)
    lines.append("Source: %s." % artifact["source"])
    return "\n".join(lines) + "\n"


def write(runs_dir, out_dir):
    """Write the dated JSON and markdown artifact. Refuses publish
    surfaces: this step builds the record, it never publishes it."""
    target = os.path.abspath(out_dir).replace(os.sep, "/")
    for surface in PUBLISH_SURFACES:
        if surface in target:
            raise ValueError("refusing to write a public record artifact "
                             "into publish surface %s" % surface)
    artifact = build(runs_dir)
    stamp = artifact["headline"]["as_of_date"] or "undated"
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for name, text in (("public-record-%s.json" % stamp,
                        json.dumps(artifact, indent=2) + "\n"),
                       ("public-record-%s.md" % stamp, render_markdown(artifact))):
        path = os.path.join(out_dir, name)
        folder = os.path.dirname(os.path.abspath(path))
        try:
            mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
            if os.path.islink(path):
                mode = 0o644
        except OSError:
            mode = 0o644
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(
                dir=folder, prefix=".public-record-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, mode)
            os.replace(tmp, path)
        except BaseException:
            if tmp is not None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise
        paths.append(path)
    return artifact, paths


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if any(a.startswith("--publish") for a in sys.argv[1:]):
        print("refused: this tool builds the artifact only, it never publishes",
              file=sys.stderr)
        raise SystemExit(2)
    runs = args[0] if args else os.path.expanduser("~/workspace/daily-runs")
    out = args[1] if len(args) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "public-record")
    built, written = write(runs, out)
    print(json.dumps({"publishable": built["publishable"], "published": False,
                      "scored_days": built["scored_days"],
                      "gate_reasons": built["gate"]["reasons"],
                      "fingerprint": built["fingerprint"], "paths": written},
                     indent=2))
