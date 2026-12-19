"""Board honesty structures (Batch D: Findings 4+7+8, F-314..F-316).

Pure, read-only helpers that produce plain dicts a report can render:

1. Coherence: confidence / raw probability / implied probability / edge
   must tell the same story within stated tolerances, or the fixture is
   flagged with the reason. Flags are information, never withholding.
2. Board diff: kept / changed / became-no-bet (with reasons) between
   successive boards, plus kicked-off-in-the-rerun-window protection
   labelling (the earlier pick stands, labelled).
3. Odds age: retrieval timestamp and age at delivery.
4. Per-fixture data line: Data score, previews found, xG basis
   (real/proxy/mirrored/none), odds age; thin-data picks labelled and
   excluded from slips by default (a flag the slip builder can honour).
5. Category contents: per-category leg count and reason if short.

Tolerances are grounded, not guessed (see RESEARCH notes in the PR):
- Arithmetic identities (edge = probability - implied) use 1.5 pts, the
  board validator's existing arithmetic tolerance (F-290 register note);
  odds quoted to 2dp cannot explain more.
- Confidence-vs-raw gap flags above 20 pts. Aggregate calibration
  research treats ~2-5 pts ECE as good-to-excellent, but that measures
  forecast-vs-outcome over a sample, not a per-fixture gap that includes
  a deliberate band discount (on-disk pooled audit: mean raw 77.6% vs
  mean claimed 63.8%, a 13.8-pt systematic gap). 20 pts flags only gaps
  beyond that systematic discount; it labels, it does not block.
- Claimed edge above 25 pts is flagged as a probable maths error
  (Batch A sanity cap; here it is a label only).

No verdict is mutated and nothing here books or withholds a board.
CLI (read-only dry-run):
  python3 board_honesty.py --verdicts verdicts.json \
      [--previous morning.json] [--slips slips.json] \
      [--odds-retrieved-at ISO] [--delivered-at ISO] [--text]
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

try:  # WAT is the board timezone; fall back to fixed +01:00.
    from zoneinfo import ZoneInfo
    WAT = ZoneInfo("Africa/Lagos")
except Exception:  # pragma: no cover
    WAT = timezone(timedelta(hours=1), "WAT")


@dataclass(frozen=True)
class Tolerances:
    arithmetic_pts: float = 1.5      # edge identity tolerance
    conf_raw_gap_pts: float = 20.0   # beyond the systematic discount
    edge_sanity_pts: float = 25.0    # claimed edge above this is suspect
    thin_data_score: float = 40.0    # Data score below this is thin
    odds_stale_minutes: int = 240    # operational label, not a gate


DEFAULT_TOLERANCES = Tolerances()


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _fixture_name(v):
    return f"{v.get('home', '?')} v {v.get('away', '?')}"


def _pick_summary(v):
    return {"market": v.get("market"), "outcome": v.get("outcome"),
            "specifier": v.get("specifier"), "odds": v.get("odds"),
            "confidence": v.get("confidence")}


def _is_selection(v):
    return str(v.get("verdict", "SELECTION")).upper() == "SELECTION"


# ---------------------------------------------------------------- coherence
def coherence_check(verdict, tolerances=DEFAULT_TOLERANCES):
    """Flag one selection whose printed numbers disagree with each other."""
    tol = tolerances
    flags, labels = [], []
    conf = _num(verdict.get("confidence"))
    raw = _num(verdict.get("raw_prob"))
    implied = _num(verdict.get("implied_prob"))
    raw_edge = _num(verdict.get("raw_edge"))
    value_edge = _num(verdict.get("value_edge"))

    template = conf is not None and float(conf).is_integer()
    if template:
        labels.append("template_confidence")

    if _is_selection(verdict):
        missing = [name for name, val in
                   (("confidence", conf), ("raw_prob", raw),
                    ("implied_prob", implied), ("raw_edge", raw_edge),
                    ("value_edge", value_edge)) if val is None]
        if missing:
            flags.append({"code": "missing_fields",
                          "reason": "missing " + ", ".join(missing),
                          "values": {}})
        for name, val in (("confidence", conf), ("raw_prob", raw),
                          ("implied_prob", implied)):
            if val is not None and not 0.0 <= val <= 100.0:
                flags.append({"code": "probability_out_of_range",
                              "reason": f"{name} {val} outside 0-100",
                              "values": {name: val}})
        if raw_edge is not None and raw_edge <= 0:
            flags.append({
                "code": "raw_edge_nonpositive",
                "reason": (f"raw edge {raw_edge:.1f} pts <= 0: raw "
                           "probability does not beat the implied "
                           "probability, yet the pick shipped"),
                "values": {"raw_edge": raw_edge, "raw_prob": raw,
                           "implied_prob": implied}})
        ev = _num(verdict.get("ev_value"))
        if verdict.get("negative_ev") or (ev is not None and ev < 0):
            flags.append({
                "code": "negative_ev",
                "reason": f"negative EV ({ev}) on a shipped selection",
                "values": {"ev_value": ev}})
        if conf is not None and raw is not None:
            gap = abs(conf - raw)
            if gap > tol.conf_raw_gap_pts:
                flags.append({
                    "code": "conf_raw_gap",
                    "reason": (f"confidence {conf:.1f}% vs raw probability "
                               f"{raw:.1f}% differ by {gap:.1f} pts "
                               f"(> {tol.conf_raw_gap_pts:.0f})"),
                    "values": {"confidence": conf, "raw_prob": raw,
                               "gap_pts": round(gap, 2)}})
        if None not in (value_edge, conf, implied):
            dev = abs(value_edge - (conf - implied))
            if dev > tol.arithmetic_pts:
                flags.append({
                    "code": "edge_arithmetic_mismatch",
                    "reason": (f"value edge {value_edge:.1f} != confidence "
                               f"- implied ({conf:.1f} - {implied:.1f} = "
                               f"{conf - implied:.1f}); deviation "
                               f"{dev:.1f} pts > {tol.arithmetic_pts}"),
                    "values": {"value_edge": value_edge,
                               "deviation_pts": round(dev, 2)}})
        # Raw edge is defined against implied only on the implied basis;
        # EV/push bases legitimately differ, so they are not identity-checked.
        if (verdict.get("edge_basis") == "implied"
                and None not in (raw_edge, raw, implied)):
            dev = abs(raw_edge - (raw - implied))
            if dev > tol.arithmetic_pts:
                flags.append({
                    "code": "raw_edge_arithmetic_mismatch",
                    "reason": (f"raw edge {raw_edge:.1f} != raw - implied "
                               f"({raw - implied:.1f}); deviation "
                               f"{dev:.1f} pts > {tol.arithmetic_pts}"),
                    "values": {"raw_edge": raw_edge,
                               "deviation_pts": round(dev, 2)}})
        for name, val in (("raw_edge", raw_edge), ("value_edge", value_edge)):
            if val is not None and val > tol.edge_sanity_pts:
                flags.append({
                    "code": "edge_sanity",
                    "reason": (f"claimed {name} {val:.1f} pts > "
                               f"{tol.edge_sanity_pts:.0f}: probable "
                               "maths error, investigate before trusting"),
                    "values": {name: val}})

    return {"eventId": verdict.get("eventId"),
            "fixture": _fixture_name(verdict),
            "coherent": not flags,
            "flags": flags,
            "labels": labels,
            "template_confidence": template}


def coherence_summary(verdicts, tolerances=DEFAULT_TOLERANCES):
    checks = [coherence_check(v, tolerances) for v in verdicts
              if _is_selection(v)]
    by_code = Counter(f["code"] for c in checks for f in c["flags"])
    return {"selections": len(checks),
            "flagged": sum(1 for c in checks if not c["coherent"]),
            "coherent": sum(1 for c in checks if c["coherent"]),
            "template_confidences": sum(1 for c in checks
                                        if c["template_confidence"]),
            "by_code": dict(sorted(by_code.items())),
            "flagged_fixtures": [c for c in checks if not c["coherent"]]}


# --------------------------------------------------------------------- diff
def _parse_time(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=WAT)
    return dt


def board_diff(previous, current, rerun_window=None):
    """Kept/changed/became-no-bet between successive boards, with reasons.

    A fixture that became a kicked_off no-bet whose kickoff falls inside
    ``rerun_window`` (start, end) is labelled protected: the earlier pick
    stands, labelled, instead of silently dropping. Without a window,
    every kicked_off transition from a selection is labelled protected
    (the re-run itself caused the drop).
    """
    prev = {v.get("eventId"): v for v in previous}
    curr = {v.get("eventId"): v for v in current}
    window = None
    if rerun_window is not None:
        window = (_parse_time(rerun_window[0]), _parse_time(rerun_window[1]))

    kept, changed, became_no_bet, became_selection = [], [], [], []
    for event_id in sorted(set(prev) & set(curr), key=str):
        old, new = prev[event_id], curr[event_id]
        entry = {"eventId": event_id, "fixture": _fixture_name(new)}
        if _is_selection(old) and _is_selection(new):
            same = (old.get("market") == new.get("market")
                    and old.get("outcome") == new.get("outcome")
                    and (old.get("specifier") or "") == (new.get("specifier") or ""))
            if same:
                kept.append({**entry, "pick": _pick_summary(new)})
            else:
                changed.append({
                    **entry, "from": _pick_summary(old),
                    "to": _pick_summary(new),
                    "reason": (new.get("pick_changed_from")
                               or new.get("decision_reason")
                               or "market/outcome changed between boards")})
        elif _is_selection(old) and not _is_selection(new):
            code = new.get("no_bet_reason_code")
            reason = code or new.get("no_bet_reason") or "became no-bet"
            if new.get("no_bet_reason") and code:
                reason = f"{code}: {new['no_bet_reason']}"
            protected = False
            if code == "kicked_off":
                kickoff = _parse_time(new.get("kickoff_wat"))
                protected = (window is None or kickoff is None
                             or window[0] <= kickoff <= window[1])
            became_no_bet.append({
                **entry, "reason": reason, "reason_code": code,
                "protected": protected,
                "label": ("earlier pick stands (kicked off in the "
                          "re-run window)") if protected else None,
                "standing_pick": _pick_summary(old) if protected else None})
        elif not _is_selection(old) and _is_selection(new):
            became_selection.append({**entry, "pick": _pick_summary(new),
                                     "reason": "no-bet became a selection"})

    counts = {"previous": len(prev), "current": len(curr),
              "kept": len(kept), "changed": len(changed),
              "became_no_bet": len(became_no_bet),
              "became_selection": len(became_selection),
              "protected_kicked_off": sum(1 for e in became_no_bet
                                          if e["protected"]),
              "new_fixtures": len(set(curr) - set(prev)),
              "dropped_fixtures": len(set(prev) - set(curr))}
    return {"counts": counts, "kept": kept, "changed": changed,
            "became_no_bet": became_no_bet,
            "became_selection": became_selection}


# ----------------------------------------------------------------- odds age
def odds_age(retrieved_at, delivered_at, tolerances=DEFAULT_TOLERANCES):
    retrieved, delivered = _parse_time(retrieved_at), _parse_time(delivered_at)
    if retrieved is None or delivered is None:
        return {"retrieved_at": retrieved_at, "delivered_at": delivered_at,
                "age_minutes": None, "stale": None,
                "age_label": "odds retrieval time not recorded"}
    minutes = int(round((delivered - retrieved).total_seconds() / 60))
    hours, mins = divmod(abs(minutes), 60)
    label = f"{hours}h {mins:02d}m" if hours else f"{mins}m"
    if minutes < 0:
        label += " (retrieved after delivery - check clocks)"
    return {"retrieved_at": retrieved.isoformat(),
            "delivered_at": delivered.isoformat(),
            "age_minutes": minutes,
            "age_label": label,
            "stale": minutes > tolerances.odds_stale_minutes,
            "stale_threshold_minutes": tolerances.odds_stale_minutes}


# ---------------------------------------------------------------- data line
def xg_basis(verdict):
    """real / proxy / mirrored / none, from provenance actually recorded."""
    explicit = str(verdict.get("xg_basis")
                   or verdict.get("xg_provenance") or "").lower()
    if "apwin" in explicit or "shadow" in explicit:
        return "none"
    for basis in ("mirrored", "proxy", "real", "none"):
        if basis in explicit:
            return basis
    for key in ("xg", "xg_fotmob"):
        block = verdict.get(key)
        if not isinstance(block, dict):
            continue
        source = str(block.get("source") or "").lower()
        if "apwin" in source:
            continue
        has_values = (block.get("home") is not None
                      and block.get("away") is not None)
        if "mirror" in source:
            return "mirrored"
        if "proxy" in source or "goals" in source and "xg" not in source:
            return "proxy" if has_values else "none"
        if has_values and source and "not publicly" not in source:
            return "real"
    return "none"


def data_line(verdict, odds_retrieved_at=None, delivered_at=None,
              tolerances=DEFAULT_TOLERANCES):
    breakdown = verdict.get("score_breakdown") or {}
    data_score = _num(breakdown.get("data")) if isinstance(breakdown, dict) else None
    if data_score is None:
        data_score = _num(verdict.get("data_score"))
    previews = verdict.get("previews_found")
    basis = xg_basis(verdict)
    age = odds_age(odds_retrieved_at, delivered_at, tolerances)
    thin = bool(verdict.get("thin_data")) or (
        data_score is not None and data_score < tolerances.thin_data_score)
    labels = []
    if thin:
        labels.append("thin-data")
    if basis in ("proxy", "mirrored"):
        labels.append(f"xg-{basis}")
    if basis == "none":
        labels.append("xg-none")
    try:
        import board_presentation as _bp
        _cov = _bp.coverage_vector({**verdict, "odds_retrieved_at": verdict.get("odds_retrieved_at") or odds_retrieved_at}, delivered_at)
        _cov_text = _cov["text"]
        _tier = _cov["tier"]
        _capped = _cov["capped_quality"]
        thin = thin or _bp.is_thin_tier(verdict, delivered_at)
    except Exception:
        _cov_text = f"xG {basis}"
        _tier, _capped = None, data_score
    text = (f"{_cov_text} · "
            f"previews {previews if previews is not None else 'n/a'} · "
            f"odds age {age['age_label']}"
            + (" · THIN-DATA (excluded from slips by default)" if thin else ""))
    return {"eventId": verdict.get("eventId"),
            "fixture": _fixture_name(verdict),
            "data_score": data_score,
            "previews_found": previews,
            "xg_basis": basis,
            "odds_age_minutes": age["age_minutes"],
            "odds_age_label": age["age_label"],
            "thin_data": thin,
            "coverage_tier": _tier,
            "capped_quality": _capped,
            "slip_eligible_default": not thin,
            "labels": labels,
            "text": text}


def _valid_xg_value(value):
    """A found xG value: finite, non-bool, above zero. Zero, NaN,
    infinity, booleans and strings are placeholders or junk."""
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def _valid_xg_pair(home, away):
    return _valid_xg_value(home) and _valid_xg_value(away)


def _apwin_shadow_found(verdict):
    """True when the APWin shadow carries xG values for this fixture.

    Values on both sides or it is not found: a shadow label alone
    (xg_shadow_source) is provenance, not coverage. Shadow only:
    this never counts toward real xG found.
    """
    block = verdict.get("apwin_xg")
    if isinstance(block, dict) and _valid_xg_pair(
            block.get("home"), block.get("away")):
        return True
    if _valid_xg_pair(verdict.get("shadow_lambda_home"),
                      verdict.get("shadow_lambda_away")):
        return True
    block = verdict.get("xg")
    return (isinstance(block, dict)
            and "apwin" in str(block.get("source") or "").lower()
            and _valid_xg_pair(block.get("home"), block.get("away")))


def _found_basis(verdict):
    """real / proxy_or_mirrored / none for the found-rate count.

    Stricter than the data-line basis label: found needs valid
    values on both sides from a named source. A basis label alone,
    one side alone, or junk values count as none here.
    """
    proxy = False
    for key in ("xg", "xg_fotmob"):
        block = verdict.get(key)
        if not isinstance(block, dict) or not _valid_xg_pair(
                block.get("home"), block.get("away")):
            continue
        source = str(block.get("source") or "").lower()
        if not source or "apwin" in source or "shadow" in source \
                or "not publicly" in source:
            continue
        if "proxy" in source or "mirror" in source:
            proxy = True
            continue
        return "real"
    return "proxy_or_mirrored" if proxy else "none"


def xg_found_rate(verdicts):
    """Per-board xG found-rate: real xG found N/M fixtures + rate.

    Proxy/mirrored and APWin shadow are reported beside it under
    their own labels and never pooled into the real count: pooling
    shadow coverage into real xG is exactly the overclaim the
    16 Dec 2026 probe (real 0/152, APWin shadow 20/152) ruled out.
    Rate is None on an empty board, never a claimed 0%.
    """
    raw = [v for v in verdicts or [] if isinstance(v, dict)]
    seen, verdicts = set(), []
    for i, v in enumerate(raw):
        key = v.get("eventId") or ("row", i)
        if key not in seen:
            seen.add(key)
            verdicts.append(v)
    m = len(verdicts)
    bases = Counter(_found_basis(v) for v in verdicts)

    def block(found, **extra):
        return {"found": found, "fixtures": m,
                "rate": round(found / m, 4) if m else None, **extra}

    return {
        "fixtures": m,
        "raw_rows": len(raw),
        "duplicate_rows": len(raw) - m,
        "denominator_basis": "unique_event_id",
        "real": block(bases.get("real", 0)),
        "proxy_or_mirrored": block(bases.get("proxy_or_mirrored", 0)),
        "apwin_shadow": block(
            sum(1 for v in verdicts if _apwin_shadow_found(v)),
            label="shadow_only_unpromoted"),
        "none": block(bases.get("none", 0)),
    }


def data_line_completeness(verdicts):
    raw = [v for v in verdicts or [] if isinstance(v, dict)]
    seen, unique = set(), []
    for i, v in enumerate(raw):
        key = v.get("eventId") or ("row", i)
        if key not in seen:
            seen.add(key)
            unique.append(v)
    verdicts = unique
    lines = [data_line(v) for v in verdicts]
    n = len(lines) or 1
    try:
        import preview_search as _ps
        preview_cov = _ps.coverage_summary(verdicts)
    except Exception:
        preview_cov = {}
    return {"fixtures": len(lines),
            "raw_rows": len(raw),
            "duplicate_rows": len(raw) - len(lines),
            "denominator_basis": "unique_event_id",
            "with_data_score": sum(1 for l in lines if l["data_score"] is not None),
            "with_previews": sum(1 for l in lines if l["previews_found"] is not None),
            "previews_zero": preview_cov.get("zero"),
            "previews_ge10": preview_cov.get("ge10"),
            "preview_status_unknown": preview_cov.get("status_unknown"),
            "xg_basis_counts": dict(sorted(Counter(
                l["xg_basis"] for l in lines).items())),
            "xg_found_rate": xg_found_rate(verdicts),
            "thin_data": sum(1 for l in lines if l["thin_data"]),
            "complete_share": round(sum(
                1 for l in lines if l["data_score"] is not None
                and l["previews_found"] is not None) / n, 4)}


# ---------------------------------------------------------- category contents
def _target_from_name(name, category, targets):
    if targets:
        for key in (category, name):
            if key in targets:
                return targets[key]
    match = re.search(r"(\d+)\s*$", str(name or ""))
    return int(match.group(1)) if match else None


def category_contents(slips, targets=None, eligible_counts=None):
    """Per-category leg count, target, and reason if short."""
    out = []
    for slip in slips or []:
        legs = slip.get("legs") or []
        name, category = slip.get("name"), slip.get("category")
        target = _target_from_name(name, category, targets)
        short_by = (max(0, target - len(legs))
                    if target is not None else None)
        reason = None
        if short_by:
            eligible = (eligible_counts or {}).get(category,
                        (eligible_counts or {}).get(name))
            if eligible is not None:
                reason = (f"only {eligible} eligible leg(s) for this "
                          f"category; shipped {len(legs)} of {target}")
            elif slip.get("short_reason"):
                reason = slip["short_reason"]
            else:
                reason = (f"shipped {len(legs)} of {target} legs; "
                          "eligible-pool count not recorded")
        out.append({"name": name, "category": category,
                    "legs": len(legs), "target": target,
                    "short_by": short_by, "reason_if_short": reason,
                    "combined_odds": slip.get("combined_odds")})
    return out


# ------------------------------------------------------------------- report
def board_honesty_report(verdicts, previous=None, slips=None,
                         odds_retrieved_at=None, delivered_at=None,
                         rerun_window=None, eligible_counts=None,
                         tolerances=DEFAULT_TOLERANCES):
    return {
        "coherence": coherence_summary(verdicts, tolerances),
        "diff": board_diff(previous, verdicts, rerun_window)
                if previous is not None else None,
        "odds_age": odds_age(odds_retrieved_at, delivered_at, tolerances),
        "data_lines": [data_line(v, odds_retrieved_at, delivered_at,
                                 tolerances) for v in verdicts],
        "data_completeness": data_line_completeness(verdicts),
        "categories": category_contents(slips, eligible_counts=eligible_counts),
    }


def render_text(report):
    lines = []
    age = report["odds_age"]
    lines.append(f"Odds retrieved: {age['retrieved_at']} · age at "
                 f"delivery: {age['age_label']}"
                 + (" (stale)" if age.get("stale") else ""))
    fr = (report.get("data_completeness") or {}).get("xg_found_rate")
    if fr:
        def pct(b):
            return "n/a" if b["rate"] is None else f"{b['rate']:.1%}"
        lines.append(
            f"xG found {fr['real']['found']}/{fr['fixtures']} "
            f"fixtures ({pct(fr['real'])}) real; proxy/mirrored "
            f"{fr['proxy_or_mirrored']['found']}/{fr['fixtures']} "
            f"({pct(fr['proxy_or_mirrored'])}); APWin shadow "
            f"{fr['apwin_shadow']['found']}/{fr['fixtures']} "
            f"({pct(fr['apwin_shadow'])}, shadow only, not pooled "
            "into real xG)")
    coh = report["coherence"]
    lines.append(f"Coherence: {coh['flagged']}/{coh['selections']} "
                 f"selections flagged {coh['by_code']}; "
                 f"{coh['template_confidences']} round-integer "
                 "(template) confidences")
    if report.get("diff"):
        c = report["diff"]["counts"]
        lines.append(f"Board diff: kept {c['kept']}, changed "
                     f"{c['changed']}, became no-bet {c['became_no_bet']} "
                     f"({c['protected_kicked_off']} protected kicked-off, "
                     "earlier pick stands labelled), new "
                     f"{c['new_fixtures']}, dropped {c['dropped_fixtures']}")
    for cat in report["categories"]:
        line = f"{cat['name']}: {cat['legs']} legs"
        if cat["target"] is not None:
            line += f" (target {cat['target']})"
        if cat["reason_if_short"]:
            line += f" - short: {cat['reason_if_short']}"
        lines.append(line)
    return "\n".join(lines)


def _load_verdicts(path):
    with open(path) as fh:
        doc = json.load(fh)
    return doc["verdicts"] if isinstance(doc, dict) else doc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verdicts", required=True)
    parser.add_argument("--previous")
    parser.add_argument("--slips")
    parser.add_argument("--odds-retrieved-at")
    parser.add_argument("--delivered-at")
    parser.add_argument("--text", action="store_true")
    args = parser.parse_args(argv)
    slips = None
    if args.slips:
        with open(args.slips) as fh:
            doc = json.load(fh)
        slips = doc["slips"] if isinstance(doc, dict) else doc
    report = board_honesty_report(
        _load_verdicts(args.verdicts),
        previous=_load_verdicts(args.previous) if args.previous else None,
        slips=slips, odds_retrieved_at=args.odds_retrieved_at,
        delivered_at=args.delivered_at)
    if args.text:
        print(render_text(report))
    else:
        summary = {k: v for k, v in report.items() if k != "data_lines"}
        summary["coherence"] = {k: v for k, v in report["coherence"].items()
                                if k != "flagged_fixtures"}
        print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
