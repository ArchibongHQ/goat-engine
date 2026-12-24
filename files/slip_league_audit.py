"""Board slip league audit gate.

Peter correction 24 Dec 2026 07:25 WAT: goal-rich priority is his
named league list only, in the slip builder only. Named Tier A
first, named Tier B second, every other league neutral with no
boost and no penalty. No league is demoted, watchlisted, excluded
or capped by measured goals rates, and this audit must never
re-impose such a rule.

This gate audits a shipped slips artefact against that directive.
It never re-ranks or changes a slip. It reports, per slip:
priority class counts (0 named Tier A, 1 named Tier B, 2 neutral,
3 non-senior), named-list resolution, unknown country for an
ambiguous named league with no country hint (Bundesliga, Premier
League: the registry must not guess), stamp truth, and bypass
only when the eligible pool is supplied.

Severity: FAIL when a neutral leg shipped while an unexplained
named Tier A or Tier B pool leg was bypassed, or on a stale
stamp. A neutral leg shipping is never itself a failure. WARN on
lesser inversions, unknown country and missing stamps. There is
no per-league cap: three lawful same-league legs may ship.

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

PRIORITY_SLIPS = ("goal_rush", "three_odds", "three_odds_enhanced")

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
CLASS_LABELS = {0: "tier_a", 1: "tier_b", 2: "neutral",
                3: "non_senior"}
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


def effective_class(leg, registry=None):
    """Named-list priority class. Neutral stays neutral: strong
    fixture evidence, measured rates and sample size never move
    a league Peter did not name."""
    return gr.priority(leg, registry)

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


def audit_slips(slips, pool=None, registry=None):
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
        classes = {str(c): 0 for c in range(4)}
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
                # A league Peter did not name is neutral by
                # design. Not resolving in the named registry is
                # normal and is never a finding or a demotion.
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
            bypassed.append((cand, cand_cls, cand_label))
        for cand, cand_cls, cand_label in bypassed:
            if cand_cls > 1:
                continue  # neutral pool legs are never bypassed
            if worst_shipped is not None and worst_shipped >= 2:
                finding("FAIL", "priority_bypassed", name, cand,
                        "%s: Peter named goal-rich pool leg %s "
                        "(%s, class %d) bypassed while a neutral "
                        "class %d leg shipped; named leagues come "
                        "first in the slip builder, and the neutral "
                        "leg itself is not demoted"
                        % (name, cand.get("league"), cand_label,
                           cand_cls, worst_shipped))
            elif worst_shipped is not None and cand_cls < worst_shipped:
                finding("WARN", "priority_bypassed", name, cand,
                        "%s: Peter named goal-rich pool leg %s "
                        "(%s, class %d) bypassed while a class %d "
                        "leg shipped"
                        % (name, cand.get("league"), cand_label,
                           cand_cls, worst_shipped))
            elif worst_shipped is None:
                finding("WARN", "priority_bypassed", name, cand,
                        "%s: slip shipped empty while Peter named "
                        "goal-rich pool leg %s (class %d) was "
                        "available; the shortfall reason must be "
                        "recorded" % (name, cand.get("league"),
                                      cand_cls))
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
