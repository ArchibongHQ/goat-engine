"""Selector routing helpers, extracted unchanged in stage seven.

This module carries the fixture classification and the slip routing
for one fixture selection. The story selector loads this module
beside itself by explicit path and re-exports the same objects, so
existing callers keep the same behaviour. The only import is the
standard regular expression module, which the whole word marker
check needs.
"""

import re


# ---------------------------------------------------------------- routing
# Non-senior routing (design C5 / OD2): one selector for all fixtures;
# senior -> all slips; development/reserve/youth -> Non-senior slip only
# (max 40); women's SENIOR INTERNATIONALS with Data >= 40 -> senior-slip
# eligible (deliberate GOAT AI deviation from ORACLE); any non-senior
# fixture with Data < 40 -> Non-senior only. One selection per fixture
# is unchanged.
def classify_fixture(event):
    """Classify a fixture from its competition name (ORACLE
    tools/non_senior_rules.py approach -- competition first, team-name
    markers only when the competition carries none). Returns
    {"class": "senior"|"development"|"women_senior"|"women_club",
     "reason": str}."""
    league = (event.get("league") or "").lower()
    home = (event.get("home") or "").lower()
    away = (event.get("away") or "").lower()
    text = league + " " + home + " " + away
    women = ("women" in league or "wom" in league or "female" in league
             or "ladies" in league)
    if women:
        intl = any(k in league for k in (
            "international", "world cup", "euro", "euros", "nations",
            "olympic", "friendly", "championship", "qualif"))
        return {"class": "women_senior" if intl else "women_club",
                "reason": "women's %s competition"
                % ("senior international" if intl else "club")}
    dev_markers = ("u21", "u23", "u19", "u20", "u18", "u17", "u16",
                   "u15", "reserve", "reserves", "youth", "academy",
                   "junior", "juvenil", "development",
                   "premier league 2", "efl trophy")
    # F-227: whole-word matching only. A substring check misclassified
    # "Boca Juniors" as development ("junior" inside "juniors"); a marker
    # must appear as a whole word in the competition or team name.
    if any(re.search(r"\b" + re.escape(m) + r"\b", text)
           for m in dev_markers):
        return {"class": "development",
                "reason": "development/reserve/youth marker in competition or team name"}
    # An explicit non-senior level marker is honoured after the
    # name checks and before the senior return, so a senior
    # sounding competition name can never override it.
    level = str(event.get("level") or "").strip().lower()
    if level and level != "senior":
        if any(k in level for k in ("women", "wom", "female", "ladies")):
            intl = "international" in level or any(k in league for k in (
                "international", "world cup", "euro", "euros", "nations",
                "olympic", "friendly", "championship", "qualif"))
            return {"class": "women_senior" if intl else "women_club",
                    "reason": "explicit non-senior level marker: %s" % level}
        return {"class": "development",
                "reason": "explicit non-senior level marker: %s" % level}
    return {"class": "senior", "reason": "senior competition"}


def slip_routing(classification, data_100):
    """Slip routing for one fixture's single selection. Returns
    {"senior_eligible": bool, "slips": ["Non-senior"] or ["all"],
     "reason": str}."""
    cls = classification["class"]
    if cls == "senior":
        return {"senior_eligible": True, "slips": ["all"],
                "reason": "senior fixture"}
    if cls == "women_senior" and data_100 is not None and data_100 >= 40:
        return {"senior_eligible": True, "slips": ["all"],
                "reason": "women's senior international with Data >= 40 (OD2)"}
    # D-17: Data unknown fails closed to Non-senior only (the old code
    # compared None >= 40 and crashed). The leg still gets a slip,
    # just the Non-senior one, never silently dropped.
    return {"senior_eligible": False, "slips": ["Non-senior"],
            "reason": "%s fixture -> Non-senior slip only (max 40)"
            % classification["class"]}


