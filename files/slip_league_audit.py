#!/usr/bin/env python3
"""Board slip league audit gate (Slice C, 15 Dec 2026 WAT).

Peter's priority-first directive (15 Dec 2026): three_odds and
goal_rush picks come from priority goals-rich leagues first. Registry
Tier A, then Tier B or measured goals-rich, then measured-ok or strong
fixture evidence, then unmeasured leagues as deprioritised fill, then
measured-low leagues last and excluded unless strong fixture evidence
or exclusion would leave fewer than 3 legs.

This gate audits a shipped slips artefact against that directive. It
never re-ranks or changes a slip. It reports, per slip:

- priority class counts (goals_rich.priority classes 0 to 4),
- registry resolution (resolved legs, unresolved legs),
- unknown country (an ambiguous league name with no country hint,
  where the registry must not guess: Bundesliga, Premier League),
- stamp truth (a shipped goals_rich stamp that disagrees with the
  recomputed class is stale evidence and FAILs),
- bypass (only when the eligible pool is supplied): a priority pool
  leg (class 0 or 1) left out while a worse leg shipped.

Severity: FAIL when an unmeasured or measured-low leg shipped while
an unexplained priority pool leg was bypassed, when a measured-low
leg shipped while a better pool leg was bypassed, or on a stale
stamp. WARN on lesser inversions, unknown country, unresolved
registry entries, and missing stamps on priority slips.

A bypass is explained, and therefore not a finding, when the pool
leg carries a recorded exclusion, sits in a worse C-plus penalty
tier than every shipped leg, or its league already fills the
per-league cap on the shipped slip. Without a pool the gate cannot
judge bypass and says so in the report; it never invents a pool.

Usage:
    python3 slip_league_audit.py slips.json [--pool pool.json]
        [--json] [--fail-on-warn]

Exit 0 pass or warn, 1 FAIL (or warn with --fail-on-warn), 2 usage.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import goals_rich as gr  # noqa: E402

PRIORITY_SLIPS = ("steady_2", "goal_rush", "three_odds")

# Shipped slips.json uses display names, and a shortfall slip is
# renamed to its achieved odds (2.71 odds is three_odds). Without
# this map the priority gate would never fire on the real board.
_DISPLAY_NAMES = {
    "goal rush": "goal_rush", "top 5": "top_5",
    "100 odds": "hundred_odds", "1000 odds": "thousand_odds",
    "1,000 odds": "thousand_odds",
    "20000 odds": "twenty_thousand_odds",
    "20,000 odds": "twenty_thousand_odds",
    "lottery ticket": "lottery_ticket",
    "defensible 10": "defensible_10",
    "match result 10": "match_result_10",
    "halves 10": "halves_10", "corners 10": "corners_10",
    "xg 10": "xg_10", "nonsenior": "nonsenior",
    "overnight": "overnight",
    "steady 2": "steady_2", "steady 5": "steady_5",
    "bold 10": "bold_10", "bold 20": "bold_20",
    "long 50": "long_50", "long 100+": "long_100",
    "value picks": "value_picks", "banker treble": "banker_treble",
    "clean sheet": "clean_sheet",
}


def canonical_category(name):
    """Category id for a slip name or display name."""
    key = str(name or "").strip().lower()
    # Achieved renames: "Steady 5 (achieved 2.25 odds)",
    # "Corners 10 (4 legs)" resolve to their category.
    key = key.split(" (")[0].strip()
    if key in _DISPLAY_NAMES:
        return _DISPLAY_NAMES[key]
    if key.endswith(" odds"):
        return "three_odds"  # achieved-odds rename of three_odds
    return key.replace(" ", "_")
CLASS_LABELS = {0: "tier_a", 1: "tier_b_or_measured_rich",
                2: "measured_ok_or_strong", 3: "unmeasured",
                4: "measured_low"}
EXCLUSION_FIELDS = ("audit_exclusion", "exclusion_reason",
                    "slip_excluded_reason", "dropped_reason")


def slip_categories(sl):
    """(name, legs) pairs for the slips shapes the pipeline writes:
    {slips: [{name, legs}]}, {name: {legs}}, [{name, legs}]."""
    cats = []
    if isinstance(sl, dict) and isinstance(sl.get("slips"), list):
        for s in sl["slips"]:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                cats.append((s.get("name") or "?", s["legs"]))
    elif isinstance(sl, dict):
        for name, s in sl.items():
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                cats.append((name, s["legs"]))
            elif isinstance(s, list) and s and all(
                    isinstance(x, dict) for x in s):
                cats.append((name, s))
    elif isinstance(sl, list):
        for s in sl:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                cats.append((s.get("name") or "?", s["legs"]))
    return cats


def _penalty(leg):
    try:
        return float(leg.get("ranking_penalty_pts") or 0)
    except (TypeError, ValueError):
        return 25.0 * len(leg.get("gate_labels") or [])


def _strong(leg):
    return (leg.get("market_band") == "A"
            and (leg.get("lam_book") or 0) >= 3.0)


def effective_class(leg, registry=None):
    """Priority class with the measured-low strong-fixture exception:
    a class 4 leg with strong fixture evidence counts as class 2,
    matching slip_builder's measured-low exclusion rule."""
    cls, label, reason = gr.priority(leg, registry)
    if cls == 4 and _strong(leg):
        return 2, "strong_fixture", reason + " (strong fixture evidence)"
    return cls, label, reason


def _ambiguous(leg, registry):
    """True when the league name matches several registry entries, or
    one entry that requires a country, and the leg has no hint."""
    if gr._country_hint(leg):
        return False
    name = gr._norm(leg.get("league") or leg.get("competition"))
    if not name:
        return False
    matches = [e for e in registry["leagues"]
               if name in [gr._norm(a) for a in e["aliases"]]
               or name == gr._norm(e["competition"])]
    if len(matches) > 1:
        return True
    return bool(matches and matches[0].get("requires_country"))


def _leg_key(leg, registry):
    entry = gr.resolve(leg, registry)
    return entry["key"] if entry else gr._norm(leg.get("league"))


def audit_slips(slips, pool=None, registry=None, max_per_league=2):
    """Audit a slips artefact. pool: eligible legs for the priority
    slips (the Tier 1 calibrated pool), or None. Returns a report
    dict with verdict PASS, WARN or FAIL and flat findings."""
    registry = registry or gr.load_registry()
    findings = []
    report_slips = {}

    def finding(severity, code, slip, leg, message):
        findings.append({"severity": severity, "code": code,
                         "slip": slip,
                         "eventId": (leg or {}).get("eventId"),
                         "league": (leg or {}).get("league"),
                         "message": message})

    pool_legs = [p for p in (pool or []) if isinstance(p, dict)]
    for name, legs in slip_categories(slips):
        legs = [x for x in legs if isinstance(x, dict)]
        classes = {str(c): 0 for c in range(5)}
        labels = {}
        resolved, unresolved, unknown_country = 0, [], []
        shipped = []  # (leg, effective class)
        for leg in legs:
            cls, label, _reason = gr.priority(leg, registry)
            eff, _el, _er = effective_class(leg, registry)
            classes[str(cls)] += 1
            labels[label] = labels.get(label, 0) + 1
            shipped.append((leg, eff))
            entry = gr.resolve(leg, registry)
            if entry is not None:
                resolved += 1
            else:
                unresolved.append({"eventId": leg.get("eventId"),
                                   "league": leg.get("league")})
                if _ambiguous(leg, registry):
                    unknown_country.append(
                        {"eventId": leg.get("eventId"),
                         "league": leg.get("league")})
                    finding("WARN", "unknown_country", name, leg,
                            "%s: ambiguous league %r with no country "
                            "hint; registry must not guess, so no "
                            "priority class can be proven"
                            % (name, leg.get("league")))
                else:
                    finding("WARN", "unresolved_registry", name, leg,
                            "%s: league %r does not resolve in the "
                            "goals registry; treated as unmeasured, "
                            "never as goals-rich"
                            % (name, leg.get("league")))
            stamp = leg.get("goals_rich")
            if isinstance(stamp, dict) and stamp.get(
                    "priority_class") is not None:
                if stamp["priority_class"] != cls:
                    finding("FAIL", "stamp_mismatch", name, leg,
                            "%s: shipped stamp says priority_class %r "
                            "but the registry recomputes %d (%s); the "
                            "artefact does not prove the directive"
                            % (name, stamp["priority_class"], cls, label))
            elif canonical_category(name) in PRIORITY_SLIPS:
                finding("WARN", "stamp_missing", name, leg,
                        "%s: priority slip leg has no goals_rich "
                        "stamp; class and reason must be stamped on "
                        "every leg" % name)
        report_slips[name] = {
            "legs": len(legs),
            "priority_classes": classes,
            "priority_labels": labels,
            "resolved": resolved,
            "unresolved": unresolved,
            "unknown_country": unknown_country,
            "category": canonical_category(name),
            "priority_slip": canonical_category(name) in PRIORITY_SLIPS,
        }
        if canonical_category(name) not in PRIORITY_SLIPS or pool is None:
            continue
        shipped_ids = {leg.get("eventId") for leg, _c in shipped}
        shipped_classes = [c for _leg, c in shipped]
        league_counts = {}
        for leg, _c in shipped:
            key = _leg_key(leg, registry)
            league_counts[key] = league_counts.get(key, 0) + 1
        worst_shipped = max(shipped_classes) if shipped_classes else None
        min_shipped_penalty = min((_penalty(leg) for leg, _c in shipped),
                                  default=None)
        bypassed = []
        for cand in pool_legs:
            cand_cls, cand_label, _r = effective_class(cand, registry)
            if cand.get("eventId") in shipped_ids:
                continue
            if any(cand.get(f) for f in EXCLUSION_FIELDS):
                continue
            if (min_shipped_penalty is not None
                    and _penalty(cand) > min_shipped_penalty):
                continue  # worse penalty tier ranks below, by design
            if league_counts.get(_leg_key(cand, registry), 0) \
                    >= max_per_league:
                continue  # per-league cap already filled
            bypassed.append((cand, cand_cls, cand_label))
        for cand, cand_cls, cand_label in bypassed:
            if cand_cls <= 1 and worst_shipped is not None:
                if worst_shipped >= 3:
                    finding("FAIL", "priority_bypassed", name, cand,
                            "%s: priority pool leg %s (%s, class %d) "
                            "bypassed while a class %d leg shipped; "
                            "priority leagues come first"
                            % (name, cand.get("league"), cand_label,
                               cand_cls, worst_shipped))
                elif worst_shipped == 2:
                    finding("WARN", "priority_bypassed", name, cand,
                            "%s: priority pool leg %s (%s, class %d) "
                            "bypassed while a class 2 leg shipped"
                            % (name, cand.get("league"), cand_label,
                               cand_cls))
            elif cand_cls <= 1 and worst_shipped is None:
                finding("WARN", "priority_bypassed", name, cand,
                        "%s: slip shipped empty while priority pool "
                        "leg %s (class %d) was available; the "
                        "shortfall reason must be recorded"
                        % (name, cand.get("league"), cand_cls))
        # Measured-low shipped while a better pool leg was bypassed.
        # The fewer-than-3 allowance lets a low leg fill a short
        # slip; it never lets one jump a better pool leg. Strong
        # fixture evidence already reads as effective class 2.
        better_bypassed = [b for b in bypassed if b[1] <= 3]
        for leg, eff in shipped:
            if eff == 4 and better_bypassed:
                finding("FAIL", "measured_low_shipped", name, leg,
                        "%s: measured-low leg %s shipped while "
                        "%d better pool leg(s) were bypassed; "
                        "measured-low is excluded unless strong "
                        "fixture evidence or it only fills a "
                        "short slip"
                        % (name, leg.get("league"),
                           len(better_bypassed)))
    verdict = "PASS"
    if any(f["severity"] == "FAIL" for f in findings):
        verdict = "FAIL"
    elif findings:
        verdict = "WARN"
    return {"verdict": verdict, "slips": report_slips,
            "findings": findings,
            "pool_supplied": pool is not None,
            "registry_version": registry.get("version")}


def _load(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and isinstance(data.get("verdicts"), list):
        return data["verdicts"]
    return data


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    slips_path, pool_path = None, None
    as_json = "--json" in argv
    fail_on_warn = "--fail-on-warn" in argv
    argv = [a for a in argv if a not in ("--json", "--fail-on-warn")]
    i = 0
    while i < len(argv):
        if argv[i] == "--pool" and i + 1 < len(argv):
            pool_path = argv[i + 1]
            i += 2
        elif argv[i].startswith("--"):
            print("slip_league_audit: unknown option %s" % argv[i])
            return 2
        else:
            slips_path = argv[i]
            i += 1
    if not slips_path:
        print("usage: slip_league_audit.py slips.json "
              "[--pool pool.json] [--json] [--fail-on-warn]")
        return 2
    slips = _load(slips_path)
    pool = _load(pool_path) if pool_path else None
    if isinstance(pool, dict):
        pool = pool.get("pool") or pool.get("legs") or []
    report = audit_slips(slips, pool=pool)
    if as_json:
        print(json.dumps(report, indent=1, sort_keys=True))
    else:
        for name, slip in sorted(report["slips"].items()):
            print("%s: %d leg(s), classes %s, resolved %d, "
                  "unresolved %d, unknown country %d"
                  % (name, slip["legs"], slip["priority_classes"],
                     slip["resolved"], len(slip["unresolved"]),
                     len(slip["unknown_country"])))
        if not report["pool_supplied"]:
            print("pool not supplied: bypass not judged (supply "
                  "--pool with the eligible priority pool)")
        for f in report["findings"]:
            print("  %s %s %s" % (f["severity"], f["code"], f["message"]))
        print("RESULT: %s" % report["verdict"])
    if report["verdict"] == "FAIL":
        return 1
    if report["verdict"] == "WARN" and fail_on_warn:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
