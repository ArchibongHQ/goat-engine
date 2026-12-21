"""Gate measurement registry for the thirty two decisions.

Combined reports implementation, 20 December 2026. The research
grounding read and the Engine and verifier implementation Space set
gate decisions that may only enter the live engine after scored
evidence clears a pre-registered promotion bar. Before this module,
most gate decisions had no named bar and no wired measurement, so
their designs could not accumulate scored evidence in a form the
board could report.

This module is measurement only. It never changes a pick, a rank, a
slip, or a code. It reads the registered promotion bars, the scored
days count, and the lawful expected goals coverage share, and it
reports each gate decision as waiting, ready for validation, blocked
by a named lawful source blocker, or closed by measurement. A
missing input is named in ordinary words and is never invented.
Confidence stays interim agent judgement until about thirty scored
days allow fitted calibration, and nothing here claims calibrated
confidence before that gate.
"""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import promotion_bars

GATE_SCORED_DAYS = 30

# Each entry names one gate decision in ordinary words first. The
# bar identifier is the pre-registered promotion bar that decision
# must clear before any live promotion. Decision twenty two is
# closed by measurement and must stay unbuilt.
GATE_DECISIONS = (
    {"decision": 9, "name": "fitted core with expected goals and a "
     "gradient boosting learner on pi ratings",
     "bar_id": "gate-d9-fitted-core", "needs_expected_goals": True},
    {"decision": 10, "name": "temperature scaling replacing the "
     "interim band discount map",
     "bar_id": "calibration-edge-claim"},
    {"decision": 11, "name": "per family margin removal fit plus "
     "winner curse shrinkage on ranked slips",
     "bar_id": "gate-d11-per-family-devig"},
    {"decision": 12, "name": "Skellam market cross-check plus score "
     "driven ratings for handicap and Draw No Bet markets",
     "bar_id": "gate-d12-skellam-cross-check"},
    {"decision": 13, "name": "cross league ratings using modified "
     "Glicko ideas plus tactical profiles",
     "bar_id": "gate-d13-cross-league-ratings",
     "needs_free_feed": True},
    {"decision": 14, "name": "regime change flag plus adaptive "
     "forecast combination",
     "bar_id": "gate-d14-regime-combination"},
    {"decision": 22, "name": "small second leg home uplift for To "
     "Qualify markets", "bar_id": None, "closed": True},
    {"decision": 26, "name": "Gibbs weighted combination inside the "
     "one engine",
     "bar_id": "gate-d26-gibbs-combination"},
    {"decision": 27, "name": "downside controlled calibration "
     "updates on matured losses only",
     "bar_id": "gate-d27-downside-calibration"},
    {"decision": 28, "name": "per league talent against noise "
     "variance split setting shrinkage strength",
     "bar_id": "gate-d28-variance-split"},
    {"decision": 29, "name": "team agnostic tactical profiles",
     "bar_id": "gate-d29-tactical-profiles",
     "needs_free_feed": True},
    {"decision": 30, "name": "staged shot model of block, then "
     "target, then conversion",
     "bar_id": "gate-d30-staged-shot-model",
     "needs_free_feed": True},
    {"decision": 31, "name": "automatic keep and revert loop for "
     "weekly model improvement",
     "bar_id": "gate-d31-keep-revert-loop", "needs_owner_approval": True},
    {"decision": 32, "name": "Bayes expected goals position "
     "corrections for covered leagues with known line-ups",
     "bar_id": "gate-d32-bayes-xg-positions",
     "needs_expected_goals": True},
)


# The lawful coverage definition counts real expected goals only.
# The provenance rule in the expected goals provenance module names
# four kinds. Real means measured expected goals from a model
# source, and the spelling measured is its alias. Proxy means an
# estimate derived from shots. Mirrored means one side copied to
# the other, and the spelling copied is its alias. Proxy and
# mirrored values may help the engine at a reduced weight, but
# they are not lawful real coverage and must never lift the
# printed lawful share above zero. They are counted and named
# separately instead. A shadow source share never counts either.
REAL_EXPECTED_GOALS_KINDS = ("real", "measured")
PROXY_OR_MIRRORED_KINDS = ("proxy", "proxy_shots", "shots-proxy",
                           "mirrored", "copied")


def expected_goals_coverage_counts(selections):
    """Count lawful and separate expected goals coverage.

    The lawful share is the share of selections whose expected
    goals kind is real, with the measured spelling counted as
    real, and whose source is not the shadow source. The separate
    share is the share whose kind is proxy or mirrored, again
    excluding the shadow source, and it never counts toward the
    lawful share. With no selections both shares are missing,
    because a coverage share is never invented.
    """
    rows = [v for v in selections or [] if isinstance(v, dict)]
    real = 0
    separate = 0
    for row in rows:
        if str(row.get("xg_source") or "").strip().lower() == "apwin":
            continue
        kind = str(row.get("xg_kind") or "none").strip().lower()
        if kind in REAL_EXPECTED_GOALS_KINDS:
            real += 1
        elif kind in PROXY_OR_MIRRORED_KINDS:
            separate += 1
    total = len(rows)
    return {
        "selection_count": total,
        "real_count": real,
        "proxy_or_mirrored_count": separate,
        "lawful_share": (real / total) if total else None,
        "proxy_or_mirrored_share": (separate / total) if total else None,
    }


def _share(value):
    """A coverage share in the closed interval from zero to one.

    Anything missing, not a number, or outside that interval is
    returned as missing, because a coverage share is never invented.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if 0.0 <= value <= 1.0 else None


def gate_report(scored_days=None, expected_goals_coverage=None,
                free_feed_coverage=None, registry=None,
                proxy_or_mirrored_coverage=None):
    """Report every gate decision against its registered bar.

    The scored days count is the number of days with a scores file.
    The expected goals coverage is the lawful real expected goals
    share of selections, never a proxy share, a mirrored share, or
    a shadow source share. The proxy or mirrored coverage is named
    separately and never counts toward the lawful share. The free
    feed coverage is the lawful free event feed share for tactical
    profiles and the staged shot model. Any input may be missing,
    and a missing input is named rather than guessed.
    """
    registry = registry if registry is not None else promotion_bars.load()
    problems = promotion_bars.check_registry(registry)
    bars = {bar.get("id"): bar for bar in registry.get("bars", [])}
    days = scored_days if isinstance(scored_days, int) \
        and not isinstance(scored_days, bool) and scored_days >= 0 else None
    xg_share = _share(expected_goals_coverage)
    separate_share = _share(proxy_or_mirrored_coverage)
    feed_share = _share(free_feed_coverage)
    rows = []
    for entry in GATE_DECISIONS:
        row = {"decision": entry["decision"], "name": entry["name"],
               "bar_id": entry["bar_id"]}
        if entry.get("closed"):
            row["status"] = "closed by measurement"
            row["reason"] = ("the model own second leg home rate "
                             "already sat at or above the paper rate, "
                             "so no uplift was approved and none is "
                             "built")
            rows.append(row)
            continue
        bar = bars.get(entry["bar_id"])
        row["bar_registered"] = bar is not None
        if bar is None:
            row["status"] = "blocked"
            row["reason"] = ("no pre-registered promotion bar is "
                             "registered for this decision, so it "
                             "cannot be promoted")
            rows.append(row)
            continue
        if entry.get("needs_expected_goals") and not xg_share:
            row["status"] = "blocked"
            if xg_share is None:
                row["reason"] = ("lawful expected goals coverage is "
                                 "not recorded for this board, so "
                                 "coverage above zero is not proven "
                                 "and no value is invented")
            else:
                row["reason"] = ("lawful real expected goals "
                                 "coverage is zero percent on this "
                                 "board, so this decision is blocked "
                                 "by the lawful source licence and "
                                 "credit decision")
                if separate_share:
                    row["reason"] += (
                        ". Proxy or mirrored values cover %.1f "
                        "percent of selections and are named "
                        "separately, because they do not count "
                        "toward lawful real coverage"
                        % (separate_share * 100.0))
            rows.append(row)
            continue
        if entry.get("needs_free_feed") and not feed_share:
            row["status"] = "blocked"
            row["reason"] = ("lawful free feed coverage is not "
                             "proven above zero, so this design "
                             "cannot accumulate scored evidence yet "
                             "and a paid event feed would need an "
                             "owner money decision")
            rows.append(row)
            continue
        if days is None:
            row["status"] = "waiting"
            row["reason"] = ("the scored days count is not recorded "
                             "for this board, so the gate cannot be "
                             "judged yet")
            rows.append(row)
            continue
        if days < GATE_SCORED_DAYS:
            row["status"] = "waiting"
            row["reason"] = ("scored evidence is at %d scored days "
                             "and the gate needs about %d scored "
                             "days" % (days, GATE_SCORED_DAYS))
            rows.append(row)
            continue
        if entry.get("needs_owner_approval"):
            row["status"] = "ready for validation"
            row["reason"] = ("the scored days gate is reached, and "
                             "owner approval is still required before "
                             "any automatic keep or revert touches "
                             "the live engine")
            rows.append(row)
            continue
        row["status"] = "ready for validation"
        row["reason"] = ("the scored days gate is reached, and "
                         "promotion still needs the registered bar "
                         "to clear on held out evidence")
        rows.append(row)
    return {
        "registry_version": registry.get("version"),
        "registry_dated": registry.get("dated"),
        "registry_problems": problems,
        "scored_days": days,
        "gate_scored_days": GATE_SCORED_DAYS,
        "expected_goals_coverage": xg_share,
        "proxy_or_mirrored_coverage": separate_share,
        "free_feed_coverage": feed_share,
        "decisions": rows,
    }


def gate_section_html(scored_days=None, expected_goals_coverage=None,
                      free_feed_coverage=None, registry=None,
                      proxy_or_mirrored_coverage=None):
    """The board section that publishes the gate measurement.

    The section is designed for the public report surface. It opens
    with a plain summary, then one row per gate decision with its
    status and the reason in ordinary words. It never claims a gate
    decision is live before its bar clears.
    """
    report = gate_report(
        scored_days, expected_goals_coverage, free_feed_coverage,
        registry, proxy_or_mirrored_coverage=proxy_or_mirrored_coverage)
    days = report["scored_days"]
    days_text = ("%d scored days recorded" % days if days is not None
                 else "the scored days count is not recorded")
    xg = report["expected_goals_coverage"]
    xg_text = ("lawful real expected goals coverage is %.1f percent"
               % (xg * 100.0) if xg is not None else
               "lawful real expected goals coverage is not recorded")
    separate = report["proxy_or_mirrored_coverage"]
    if separate is not None:
        xg_text += (". Proxy or mirrored values cover %.1f percent "
                    "of selections, are named separately, and do "
                    "not count toward lawful real coverage"
                    % (separate * 100.0))
    rows = "".join(
        "<tr><td>Decision %d: %s</td><td>%s</td><td>%s</td></tr>" % (
            row["decision"], html.escape(row["name"]),
            html.escape(row["status"]), html.escape(row["reason"]))
        for row in report["decisions"])
    problems = ""
    if report["registry_problems"]:
        problems = ("<p>The promotion bars registry has a recorded "
                    "problem: %s. No gate decision may be promoted "
                    "while that problem stands.</p>"
                    % html.escape("; ".join(
                        report["registry_problems"])))
    return (
        "<div class=\"postmortem\"><h3>Gate decisions measurement</h3>"
        "<p>These decisions may only enter the live engine after "
        "scored evidence clears a pre-registered promotion bar. "
        "Today %s, the gate needs about %d scored days, and %s. "
        "Confidence stays interim agent judgement until that gate "
        "allows fitted calibration.</p>%s"
        "<table><tr><th>Gate decision</th><th>Status</th>"
        "<th>Reason</th></tr>%s</table></div>"
        % (days_text, GATE_SCORED_DAYS, xg_text, problems, rows))
