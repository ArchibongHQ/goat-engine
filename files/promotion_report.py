"""promotion_report.py — nightly promotion / demotion report for GOAT AI
(ORACLE import item 7; companion to shadow.py).

Reads the scored history and recommends, per market family, whether a
shadow family should be promoted (full or interim bar), whether a live
family should be demoted, or whether to hold. The report RECOMMENDS ONLY:
it never flips a flag, never writes flags.json, and never books anything.
An owner (Peter / the coordinator) applies any flip to flags.json by hand
(`python3 shadow.py --flags flags.json --flip-family F --to live ...`).

Minimal scores.json schema (the shape item 5's settlement scoring must
produce; if item 5 is not built yet, any file in this shape works):
  {"date": "2026-12-02",                       # scoring date (optional)
   "rows": [
     {"eventId": "sr:match:...",               # Sportradar event id
      "family": "corners",                     # one of the 21 canonical keys
      "track": "shadow",                       # "shadow" | "live" at scoring time
      "p": 0.72,                               # our estimated prob., 0..1
      "fair_prob": 0.68,                       # margin-removed fair prob., 0..1
      "odds": 1.45,                            # decimal book odds
      "outcome": "win",                        # win|loss|push|half_win|half_loss
      "date": "2026-12-01"}]}                  # fixture date, YYYY-MM-DD
  A bare list of rows is also accepted. Rows missing "p"/"fair_prob" are
  excluded from the log-loss comparison (but still count for ROI); "push"
  rows are excluded from log-loss but count for ROI at profit 0 — see
  shadow.py's module docstring for the full definitions.

Days-to-150: computed per family from its OBSERVED accrual — rows per day
= n / days spanned by that family's rows (min 1 day) — then
days_to_150 = (150 - n) / rows_per_day. A family with no rows has no
projection and is listed as "no data — collect shadow rows". The interim
bar applies only while the projection stays > 30 days (shadow.py).

Outputs (into --out-dir, default: the scores file's directory):
  promotion_report.json — machine-readable, one entry per family.
  promotion_report.md   — short human summary for the morning review.

Usage:
  python3 promotion_report.py scores.json [--flags flags.json]
      [--out-dir DIR] [--date YYYY-MM-DD]
Exit 0 when the report is written; exit 2 on unreadable input.
"""
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow  # noqa: E402
import shadow_feed  # noqa: E402
import story_shadow  # noqa: E402
import shadow_trial_f8  # noqa: E402


def load_scores(path):
    """Load scores.json: {"rows": [...]} or a bare list of rows."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data.get("rows", []), data.get("date")
    if isinstance(data, list):
        return data, None
    raise ValueError(f"{path}: expected {{\"rows\": [...]}} or a bare list")


def _days_spanned(rows):
    """Calendar days spanned by a family's rows (min 1). Rows without a
    parseable YYYY-MM-DD date count as a single day."""
    dates = set()
    for r in rows:
        d = (r or {}).get("date")
        if isinstance(d, str) and len(d) >= 10:
            try:
                dates.add(date.fromisoformat(d[:10]))
            except ValueError:
                pass
    if not dates:
        return 1
    return max(1, (max(dates) - min(dates)).days + 1)


def days_to_150(n, rows):
    """Projected days for a family to reach 150 usable rows at its
    observed accrual rate. None when no projection is possible (no rows,
    or zero accrual — fail closed: the interim bar stays unavailable)."""
    if n <= 0 or not rows:
        return None
    days = _days_spanned(rows)
    per_day = n / days
    if per_day <= 0:
        return None
    remaining = 150 - n
    if remaining <= 0:
        return 0.0
    return remaining / per_day


def build_report(rows, flags=None, report_date=None, learning_rows=None, story_rows=None, f8_rows=None):
    """Build the per-family promotion/demotion report (pure; no I/O).

    ``flags`` maps family -> live|shadow|disabled (shadow.load_flags
    output). Families flagged disabled are reported as disabled and get
    no promotion/demotion recommendation. Families with no rows are
    reported as no-data.
    """
    flags = flags or {}
    by_family = {}
    for r in rows:
        if not isinstance(r, dict) or not r.get("family"):
            continue
        by_family.setdefault(r["family"], []).append(r)
    families = sorted(set(list(by_family) + list(shadow.CANONICAL_FAMILIES)))
    entries = []
    for family in families:
        fam_rows = by_family.get(family, [])
        flag = shadow.flag_for(flags, family)
        stats = shadow.family_stats(fam_rows)
        proj = days_to_150(stats["n"], fam_rows)
        entry = {
            "family": family,
            "current_flag": flag,
            "n": stats["n"],
            "n_settled": stats["n_settled"],
            "logloss_model": stats["logloss_model"],
            "logloss_fair": stats["logloss_fair"],
            "roi": stats["roi"],
            "profit": stats["profit"],
            "days_to_150": proj,
            "thin": bool(proj is not None and proj > shadow.INTERIM_THIN_DAYS),
            "recommendation": "hold",
            "bar": None,
            "reasons": [],
            "action_required": None,
        }
        if flag == shadow.FLAG_DISABLED:
            entry.update({
                "recommendation": "disabled",
                "reasons": ["family is disabled by kill switch — no "
                            "promotion/demotion recommendation"],
            })
        elif not fam_rows:
            entry.update({
                "recommendation": "collect",
                "reasons": ["no settled rows yet — price shadow candidates "
                            "and settle them before any promotion decision"],
            })
        elif flag == shadow.FLAG_SHADOW:
            dec = shadow.promote(family, fam_rows, days_to_150=proj)
            entry.update({
                "recommendation": dec["decision"],
                "bar": dec["bar"],
                "reasons": dec["reasons"],
            })
            if dec["decision"] in ("promote", "promote_interim"):
                entry["action_required"] = (
                    "OWNER FLIP REQUIRED — never auto-applied: "
                    f"python3 shadow.py --flags flags.json --flip-family "
                    f"{family} --to live --reason "
                    f"\"{dec['decision']} per promotion report "
                    f"{report_date or ''}\"".strip())
        else:  # live family: check demotion only
            dec = shadow.demote(family, fam_rows)
            entry.update({
                "recommendation": dec["decision"],
                "bar": "demotion-window",
                "reasons": dec["reasons"],
            })
            if dec["decision"] == "demote":
                entry["action_required"] = (
                    "OWNER FLIP REQUIRED — never auto-applied: "
                    f"python3 shadow.py --flags flags.json --flip-family "
                    f"{family} --to shadow --reason "
                    f"\"demote per promotion report "
                    f"{report_date or ''}\"".strip())
        entries.append(entry)
    feed_rows, feed_skipped = shadow_feed.to_promotion_rows(
        learning_rows or [])
    return {
        "date": report_date,
        "generated_by": "promotion_report.py (item 7)",
        "live_measurement": {
            "shadow_feed_rows": len(feed_rows),
            "shadow_feed_skipped": feed_skipped,
            "story_report": story_shadow.build_story_report(
                story_rows or [], report_date=report_date),
            "consensus_f8": (
                shadow_trial_f8.run_stratum_a(f8_rows)
                if f8_rows else {"status": "no_rows"}),
        },
        "note": ("Recommendations only. No flag was flipped, no slip was "
                 "built, nothing was booked. Owner approval is required "
                 "for every flip."),
        "families": entries,
    }


def render_markdown(report):
    """Short human summary of the report."""
    lines = [
        f"# Promotion report — {report['date'] or 'undated'}",
        "",
        "Recommendations only — no flag was flipped. Every promote/demote "
        "below needs an owner flip in flags.json.",
        "",
        "| family | flag | n | log-loss model vs fair | ROI | days→150 | rec. |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for e in report["families"]:
        llm = f"{e['logloss_model']:.4f}" if e["logloss_model"] is not None else "—"
        llf = f"{e['logloss_fair']:.4f}" if e["logloss_fair"] is not None else "—"
        roi = f"{e['roi']:+.1%}" if e["roi"] is not None else "—"
        d = f"{e['days_to_150']:.0f}" if e["days_to_150"] is not None else "—"
        rec = e["recommendation"]
        if e["bar"] == "interim":
            rec += " (interim)"
        lines.append(
            f"| {e['family']} | {e['current_flag']} | {e['n']} | "
            f"{llm} vs {llf} | {roi} | {d} | {rec} |")
    lines.append("")
    for e in report["families"]:
        if e["recommendation"] in ("promote", "promote_interim", "demote"):
            lines.append(f"## {e['family']}: {e['recommendation']}")
            for r in e["reasons"]:
                lines.append(f"- {r}")
            if e["action_required"]:
                lines.append(f"- {e['action_required']}")
            lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0].startswith("--"):
        print("usage: promotion_report.py scores.json [--flags flags.json] "
              "[--out-dir DIR] [--date YYYY-MM-DD]")
        return 2
    scores_path = args[0]
    flags_path = out_dir = report_date = learning_path = story_path = f8_path = None
    i = 1
    while i < len(args):
        if args[i] == "--flags" and i + 1 < len(args):
            flags_path = args[i + 1]
            i += 2
        elif args[i] == "--out-dir" and i + 1 < len(args):
            out_dir = args[i + 1]
            i += 2
        elif args[i] == "--learning" and i + 1 < len(args):
            learning_path = args[i + 1]
            i += 2
        elif args[i] == "--story-rows" and i + 1 < len(args):
            story_path = args[i + 1]
            i += 2
        elif args[i] == "--f8-rows" and i + 1 < len(args):
            f8_path = args[i + 1]
            i += 2
        elif args[i] == "--date" and i + 1 < len(args):
            report_date = args[i + 1]
            i += 2
        else:
            print(f"promotion_report.py: unknown option {args[i]}")
            return 2
    try:
        rows, scored_date = load_scores(scores_path)
    except Exception as e:
        print(f"promotion_report.py: cannot read scores {scores_path}: {e}")
        return 2
    flags = shadow.load_flags(flags_path) if flags_path else {}
    report_date = report_date or scored_date
    learning_rows = load_scores(learning_path)[0] if learning_path else []
    story_rows = load_scores(story_path)[0] if story_path else []
    f8_rows = load_scores(f8_path)[0] if f8_path else []
    report = build_report(
        rows, flags=flags, report_date=report_date,
        learning_rows=learning_rows, story_rows=story_rows, f8_rows=f8_rows)
    out_dir = out_dir or os.path.dirname(os.path.abspath(scores_path))
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "promotion_report.json")
    md_path = os.path.join(out_dir, "promotion_report.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(report))
    n_rec = sum(1 for e in report["families"]
                if e["recommendation"] in ("promote", "promote_interim", "demote"))
    print(f"promotion_report.py: {len(report['families'])} families, "
          f"{n_rec} action recommendation(s)")
    for e in report["families"]:
        if e["recommendation"] in ("promote", "promote_interim", "demote"):
            print(f"  {e['family']}: {e['recommendation']} "
                  f"(n={e['n']}, ROI={e['roi']:+.1%})")
    print(f"  wrote {json_path}")
    print(f"  wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
