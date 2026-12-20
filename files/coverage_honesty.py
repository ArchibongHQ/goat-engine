#!/usr/bin/env python3
"""Coverage honesty (audit fix 8) + known-not-called endpoint
decisions (audit fix 9), 13 Dec 2026 data-completeness audit.

Fix 8 — file-count coverage overstates usable data. On 13 Dec 2026
every gismo family had a full file count, yet the payloads were
mostly empty shells: averagesquad 911/1,250 empty, funfacts
390/625, topgoals 262/334 players-empty, topassists 303/334,
injuries 273/334, season-goals 197/334 teams-empty. A gate or
report that quotes "625/625 acquired" for those families is
claiming coverage the analysis does not have.

This module computes, per acquired family, the share of payloads
that are actually NON-EMPTY (carry the section the distil/decision
code reads), alongside the old present/file-count share, so
coverage.json, the acquisition report, the board report and the
run checklist all quote usable coverage. It changes no gate
threshold: the odds-coverage gate in acquire.py is untouched and
remains the only analysis-blocking coverage gate; empty shells
are a book-side data limit to report honestly, not a new blocker.

Counting units (events.json duplicates season payloads per
fixture and carries two team slots per fixture):
  * fixture families — one slot per fixture;
  * team families (next5/team_info/avg_squad) — one slot per
    distinct team uid (home/away slots when no uid);
  * season families — one slot per distinct season_id (fixture
    slots when no season id), matching the audit's per-season
    file counts instead of inflating by fixture duplication.

Fix 9 — known-not-called endpoints. ENDPOINT_DECISIONS records
the decision and rationale for each endpoint the audit found
known but never called, so "not called" is a decision on record,
not an oversight. The independent cross-book reference that
already exists (MSport, wired via msport.py ->
msport_comparison.json -> build_consensus.py and the board's odds
comparison) stays the comparison of record; sister-country
prices are the same operator/feed and must never count as an
independent book or a pick input (cross-book mispricing is
reference-only by standing rule).
"""

# family -> (stats keys in events.json, unit, nonempty predicate
# over the gismo `data` payload). Predicates name the section the
# distil/decision code actually reads; shapes verified against
# the 13 Dec 2026 raw gismo cache (empty-shell counts reproduce
# the audit exactly: averagesquad 911, funfacts 390, topgoals
# 262, topassists 303, injuries 273, season-goals 197).
def _dict_with(*keys):
    def pred(data):
        return isinstance(data, dict) and any(data.get(k) for k in keys)
    return pred


def _form_nonempty(data):
    if not isinstance(data, dict):
        return False
    teams = data.get("teams") or {}
    if not isinstance(teams, dict):
        return False
    return any(isinstance(t, dict) and t.get("form")
               for t in teams.values())


def _uts_nonempty(data):
    if not isinstance(data, dict):
        return False
    stats = data.get("stats") or {}
    return isinstance(stats, dict) and bool(stats.get("uniqueteams"))


def _list_nonempty(data):
    return isinstance(data, list) and len(data) > 0


FAMILIES = {
    # per-fixture families
    "match_info": (("match_info",), "fixture", _dict_with("match")),
    "form": (("form",), "fixture", _form_nonempty),
    "funfacts": (("funfacts",), "fixture",
                 _dict_with("funfacts", "facts")),
    "h2h": (("h2h",), "fixture", _dict_with("matches")),
    # per-team families (home/away slots, deduped by uid)
    "next5": (("next5_home", "next5_away"), "team",
              _dict_with("matches")),
    "team_info": (("team_info_home", "team_info_away"), "team",
                  _dict_with("team")),
    "avg_squad": (("avg_squad_home", "avg_squad_away"), "team",
                  _dict_with("players", "formation")),
    # per-season families (deduped by season_id)
    "stats_season_tables": (("stats_season_tables",), "season",
                            _dict_with("tables")),
    "stats_season_goals": (("stats_season_goals",), "season",
                           _dict_with("teams")),
    "stats_season_overunder": (("stats_season_overunder",), "season",
                               _dict_with("stats")),
    "stats_season_fixtures": (("stats_season_fixtures",), "season",
                              _dict_with("matches")),
    "stats_season_uniqueteamstats": (
        ("stats_season_uniqueteamstats",), "season", _uts_nonempty),
    "stats_season_topgoals": (("stats_season_topgoals",), "season",
                              _dict_with("players")),
    "stats_season_topassists": (("stats_season_topassists",), "season",
                                _dict_with("players")),
    "stats_season_injuries": (("stats_season_injuries",), "season",
                              _list_nonempty),
    "stats_season_referees": (("stats_season_referees",), "season",
                              _dict_with("referees")),
    "stats_season_topcards": (("stats_season_topcards",), "season",
                              _dict_with("players")),
}


def _data_of(doc):
    """Gismo doc envelope ([{data: ...}]) -> data payload or None."""
    if isinstance(doc, list) and doc and isinstance(doc[0], dict):
        return doc[0].get("data")
    return None


def payload_nonempty(family, doc):
    """True iff the stored gismo doc carries usable payload for
    `family` (not merely a present empty shell). Unknown family,
    missing doc and garbage shapes are False, never an error."""
    spec = FAMILIES.get(family)
    if spec is None or not doc:
        return False
    try:
        return bool(spec[2](_data_of(doc)))
    except Exception:
        return False


def _slots(events, keys, unit):
    """Yield (dedupe_key, doc) slots for one family. Team slots
    dedupe by team uid, season slots by season_id; a missing id
    falls back to the fixture slot so nothing is silently
    dropped from the denominator."""
    seen = set()
    for idx, ev in enumerate(events or []):
        stats = (ev or {}).get("stats") or {}
        ids = stats.get("ids") or {}
        for key in keys:
            if unit == "team":
                side = key.rsplit("_", 1)[-1]
                uid = ids.get(f"{side}_uid")
                dedupe = ("team", uid) if uid else ("slot", idx, key)
            elif unit == "season":
                sid = ids.get("season_id")
                dedupe = ("season", sid) if sid else ("slot", idx, key)
            else:
                dedupe = ("slot", idx, key)
            if dedupe in seen:
                continue
            seen.add(dedupe)
            yield stats.get(key)


def family_coverage(events):
    """Per-family present vs non-empty payload coverage.

    Returns {family: {unit, total, present, nonempty,
    empty_shell, present_share, nonempty_share,
    nonempty_of_present_share}}. `present` is the old file-count
    view (a doc was stored); `nonempty` is the usable view.
    Shares are rounded to 4dp; an empty slate is all zeros."""
    out = {}
    for family, (keys, unit, _pred) in FAMILIES.items():
        docs = list(_slots(events, keys, unit))
        total = len(docs)
        present = sum(1 for d in docs if d)
        nonempty = sum(1 for d in docs if payload_nonempty(family, d))
        out[family] = {
            "unit": unit,
            "total": total,
            "present": present,
            "nonempty": nonempty,
            "empty_shell": present - nonempty,
            "present_share": round(present / total, 4) if total else 0.0,
            "nonempty_share": round(nonempty / total, 4) if total else 0.0,
            "nonempty_of_present_share": (
                round(nonempty / present, 4) if present else 0.0),
        }
    return out


def summary_lines(coverage):
    """Human lines for report.md / board: usable share first,
    file-count share second, worst families first."""
    rows = sorted((coverage or {}).items(),
                  key=lambda kv: kv[1].get("nonempty_share", 0.0))
    lines = ["Payload coverage (non-empty = usable payload, "
             "present = file/doc stored; empty shells are a "
             "book-side data limit, recorded not invented):"]
    for family, row in rows:
        lines.append(
            f"- {family} ({row['unit']}): non-empty "
            f"{row['nonempty']}/{row['total']} = "
            f"{row['nonempty_share']:.1%} usable "
            f"(present {row['present']}/{row['total']} = "
            f"{row['present_share']:.1%}, "
            f"{row['empty_shell']} empty shells)")
    return lines


# ---------------------------------------------------------------- fix 9
# Decision register for endpoints known but not called. Status is
# "reference-only" (known, deliberately not wired into analysis)
# or "unavailable" (cannot be called: unidentified/blocked).
# pick_input / independent_book are False for every entry: none
# of these may drive a selection or count as an independent book.
ENDPOINT_DECISIONS = [
    {
        "id": "sister_country_odds_ke_gh_zm",
        "endpoint": "Sister-country (KE/GH/ZM) event/odds endpoints, "
                    "same factsCenter surface as NG",
        "status": "reference-only",
        "pick_input": False,
        "independent_book": False,
        "rationale": "Same operator and same feed as the NG book: "
                     "prices are near-identical by construction, so "
                     "they add no independent information to a "
                     "consensus and counting them as books would "
                     "fake independence (build_consensus.py already "
                     "excludes sister countries for exactly this "
                     "reason). The independent cross-book reference "
                     "is MSport (see CROSS_BOOK_REFERENCE), already "
                     "wired. A sister-country caller would add "
                     "per-fixture load and a second margin to "
                     "explain, for margin-difference trivia only.",
        "revisit_trigger": "MSport capture fails for a run, or a "
                           "margin-difference audit is explicitly "
                           "ordered; then sampled reference-only, "
                           "never a consensus member or pick input.",
        "evidence": "docs/plans/daily-oracle-plan-final-2026-12-01.md "
                    "odds-comparison probe (1 Dec 2026); "
                    "files/build_consensus.py header; "
                    "files/PIPELINE_WIRING.md consensus step.",
    },
    {
        "id": "flexiblebet_get_odds_key",
        "endpoint": "GET /api/ng/factsCenter/flexiblebet/v2/"
                    "getOddsKey?product=3",
        "status": "reference-only",
        "pick_input": False,
        "independent_book": False,
        "rationale": "Probed logged-out 13 Dec 2026: HTTP 200, "
                     "bizCode 10000. It returns the flexible-bet "
                     "product's oddsKey multiplier ladder by leg "
                     "count (3-50 legs) plus an RTP multiplier — "
                     "flexi-bet payout parameters, not fixture "
                     "odds. No consumer exists: booking uses the "
                     "standard orders/share flow and slips are not "
                     "flexi-bets. Wiring it into pricing would "
                     "change payout maths for a product that is "
                     "not offered; that is a product decision, "
                     "not an acquisition fix.",
        "revisit_trigger": "A flexible-bet slip product is "
                           "explicitly approved; then the ladder "
                           "is acquired per run and priced "
                           "explicitly, never folded into standard "
                           "slip odds silently.",
        "evidence": "Logged-out probe 13 Dec 2026 (200/bizCode "
                    "10000, oddsKeys ladder returned); first "
                    "probed working 1 Dec 2026 "
                    "(docs/plans/daily-oracle-plan-final-2026-12-01.md).",
    },
    {
        "id": "livescore_statistics_tab_api",
        "endpoint": "livescore statistics-tab data API "
                    "(client-side loaded; endpoint unidentified)",
        "status": "unavailable",
        "pick_input": False,
        "independent_book": False,
        "rationale": "The statistics-tab values load client-side "
                     "and no data API for them has been "
                     "identified from the SSR page the pipeline "
                     "already parses (referee, matchday, stadium, "
                     "league position, form). Probed 20 Dec 2026: "
                     "https://livescore.sportybet.com/en/match/{id} "
                     "is a ~500 KB React SPA; its JS assets return "
                     "HTTP 403 (Akamai) to plain HTTP, so the tab "
                     "data needs a browser-context capture. The "
                     "SSR page enrich_v2.py already parses stays the "
                     "supported path; do not chase the tab API. The "
                     "per-match statistics it would show for played "
                     "matches are already acquired from gismo "
                     "match_statistics / stats_match_timeline in "
                     "enrichment, so the marginal value is low.",
        "revisit_trigger": "A browser network capture identifies "
                           "a stable logged-out endpoint AND a "
                           "statistic it carries is shown missing "
                           "from gismo match_statistics.",
        "evidence": "files/enrich_v2.py parse_livescore_html "
                    "docstring (statistics-tab deliberately not "
                    "parsed, API unidentified); 13 Dec 2026 "
                    "audit endpoint inventory; 20 Dec 2026 probe "
                    "(~500 KB React SPA, JS assets 403 Akamai to "
                    "plain HTTP).",
    },
    {
        "id": "sportybet_win_probability_74_16_10",
        "endpoint": "SportyBet match win-probability split "
                    "(74/16/10 style stats screen, screenshot #16)",
        "status": "unavailable",
        "pick_input": False,
        "independent_book": False,
        "rationale": "Out of scope: proprietary opponent model; "
                     "no endpoint returns it. It can be benchmarked "
                     "against GOAT's own probabilities and closing "
                     "odds via clv.py if the owner ever orders it, "
                     "but it is never a pick input and never an "
                     "independent book.",
        "revisit_trigger": "Owner explicitly orders a reference-only "
                           "benchmark of the displayed split against "
                           "clv.py; even then it stays display/"
                           "benchmark only, never a selection input.",
        "evidence": "20 Dec 2026 audit "
                    "(GOAT-AUDIT-REVISED-IMPLEMENTATION-PLAN-2026-"
                    "12-20.md section 8): SportyBet win probability "
                    "74/16/10 screenshot #16; no endpoint returns it.",
    },
]

# The cross-book reference that IS wired (fix 9: wire it if the
# data already exists — it does). Reference-only for picks:
# cross-book mispricing never drives a selection by standing rule.
CROSS_BOOK_REFERENCE = {
    "source": "MSport Nigeria (msport.py -> msport_comparison.json)",
    "independent_book": True,
    "pick_input": False,
    "wired_into": [
        "build_consensus.py (2-book de-vigged consensus with NG)",
        "build_report.py odds comparison",
        "analyse_batch*.py / build_batch5.py comparison input",
    ],
    "note": "Sister-country prices are not a substitute: same "
            "operator/feed, excluded from the consensus by design.",
}
