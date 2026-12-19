"""One engine: story, analysis and market selection in one pipeline.

Q8/Q9 approved package, 19 Dec 2026. The standalone story selector
path is deprecated in favour of this entry point. The story maths
itself already lives in story_selector.py (central estimate, story
scores, arbitration with a 0.10 lead, line by distance from the
central estimate, never Under or GG-No pivot recorded there). This
module is the one coherent surface over it:

  central estimate -> story scores -> arbitration -> line by
  distance from central -> blend arms -> one published score ->
  slip ranking inside eligibility only.

It adds what was missing, and nothing else:

  * both blend arms built (20/80 and 35/65 model/market), the live
    arm chosen on the best evidence at build time, the other arm
    logged on every leg for scoring;
  * one published score with formula version and components. It
    ranks inside slip eligibility only. It never selects a market
    and never admits a gate-failed leg to a slip;
  * a coverage vector with missingness, for card use (Q9/Q15);
  * the layered model record and a fitted blend weight where scored
    data allows, prior weight kept and flagged where it does not.

Free data only. No booking, no stakes, codes load only elsewhere.
"""
import math

ONE_ENGINE_VERSION = "one-engine-v1-2026-12-19"
PUBLISHED_SCORE_VERSION = "published-score-v1"

# Blend arms: model weight. Live arm chosen 19 Dec 2026 on the best
# available evidence: market-rated legs at 80 percent or more hit
# 88.3 percent while legs where the model beat the market by over
# 5 points hit 73.0 percent (18 Dec 3-odds analysis), and the
# Oracle fortnight hit 69.2 percent at minus 5.1 percent return
# with the 20/80 blend. The 35/65 evidence is a simulated lift on
# the narrower 3-odds pool only, so 35/65 is built and logged for
# scoring, not live, until scored rows fit it better (fit_blend_weight).
BLEND_ARMS = {"20/80": 0.20, "35/65": 0.35}
LIVE_BLEND_ARM = "20/80"
LOGGED_BLEND_ARM = "35/65"
LIVE_BLEND_REASON = (
    "20/80 live: market-rated 80 percent plus legs hit 88.3 percent "
    "vs 73.0 percent where the model beat the market by over 5 points "
    "(18 Dec analysis); 35/65 evidence is simulated on the 3-odds "
    "pool only, so it is logged for scoring until fitted on scored rows."
)

# Layered model (Q9). Each layer names its inputs and its weight
# source. Weights are priors from the existing engine unless fitted
# on scored rows; a layer with missing inputs contributes nothing
# and says so through the coverage vector, never an invented number.
LAYERS = [
    {"layer": "market", "inputs": ["odds", "devigged_fair_price"],
     "weight": 0.80, "weight_source": "prior, live blend arm 20/80"},
    {"layer": "venue_form", "inputs": ["venue_split_rates", "last5",
                                       "league_base_rates"],
     "weight": 0.8, "weight_source": "prior, central estimate model"},
    {"layer": "xg", "inputs": ["xg_for", "xg_against"],
     "weight": 1.0, "weight_source": "prior, central estimate model"},
    {"layer": "elo", "inputs": ["elo_home", "elo_away"],
     "weight": None, "weight_source": "gated by rating uncertainty"},
    {"layer": "context", "inputs": ["rest", "injuries", "h2h",
                                    "goal_timing_halves"],
     "weight": None, "weight_source": "bounded logged adjustments"},
    {"layer": "story", "inputs": ["central_estimate", "story_scores",
                                  "arbitration"],
     "weight": None, "weight_source": "arbitration lead 0.10"},
]

_COVERAGE_KEYS = [
    ("xg", "xg_present"), ("football_data", "fd_covered"),
    ("last5", "last5_present"), ("stats", "stats_present"),
    ("elo", "elo_present"), ("corners_rates", "corners_rates_verified"),
]


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def blend_arms(p_stats, p_fair):
    """Both blend arms for one leg. Live arm is the published chance;
    the other arm is logged so scoring can settle the choice."""
    arms = {name: round(_clip(w * p_stats + (1.0 - w) * p_fair), 6)
            for name, w in BLEND_ARMS.items()}
    return {"arms": arms, "live_arm": LIVE_BLEND_ARM,
            "live_p": arms[LIVE_BLEND_ARM],
            "logged_arm": LOGGED_BLEND_ARM,
            "logged_p": arms[LOGGED_BLEND_ARM],
            "live_reason": LIVE_BLEND_REASON,
            "version": ONE_ENGINE_VERSION}


def coverage_vector(feats, odds_age_hours=None):
    """Coverage and missingness for card use. Present means the input
    was in the packet; missing is recorded, never filled."""
    feats = feats or {}
    present = {name: bool(feats.get(key)) for name, key in _COVERAGE_KEYS}
    present["venue"] = (feats.get("venue_n") or 0) >= 5
    present["h2h"] = bool(feats.get("h2h"))
    present["weather"] = bool((feats.get("weather") or {}).get("present"))
    present["news"] = bool(feats.get("previews")
                           or (feats.get("previews_found") or 0) > 0)
    present["availability"] = feats.get("injuries") is not None
    missing = sorted(k for k, v in present.items() if not v)
    core = ["xg", "football_data", "venue", "stats"]
    core_present = sum(1 for k in core if present[k])
    tier = "full" if core_present == len(core) else (
        "partial" if core_present >= 2 else "thin")
    return {"present": present, "missing": missing, "tier": tier,
            "odds_age_hours": odds_age_hours,
            "present_count": sum(present.values()),
            "total": len(present)}


def published_score(leg, story_strength=0.0, coverage_tier="thin",
                    odds_age_hours=None):
    """The one published score, 0 to 100, components shown.

    Formula v1: chance 40, headline EV 25 (capped), story strength
    20, coverage 10, odds freshness 5. Reporting and ranking inside
    slip eligibility only; it does not select and does not gate.
    """
    leg = leg or {}
    chance = 40.0 * _clip(leg.get("final_p") or 0.0)
    ev = 25.0 * _clip(((leg.get("ev") or 0.0) + 0.10) / 0.30)
    story = 20.0 * _clip(story_strength or 0.0)
    coverage = {"full": 10.0, "partial": 6.0, "thin": 2.0}.get(
        coverage_tier, 2.0)
    if odds_age_hours is None:
        freshness = 2.5
    else:
        freshness = 5.0 * _clip(1.0 - max(0.0, odds_age_hours) / 8.0)
    components = {"chance": round(chance, 2), "ev": round(ev, 2),
                  "story": round(story, 2),
                  "coverage": round(coverage, 2),
                  "odds_age": round(freshness, 2)}
    return {"score": round(sum(components.values()), 2),
            "components": components,
            "version": PUBLISHED_SCORE_VERSION,
            "role": "rank inside slip eligibility only"}


def rank_slip_eligible(records):
    """Rank by the one published score, inside slip eligibility only.
    A gate-failed record never enters, whatever its score."""
    eligible = [r for r in records or [] if r.get("slip_eligible")]
    return sorted(
        eligible,
        key=lambda r: -((r.get("published_score") or {}).get("score")
                        if isinstance(r.get("published_score"), dict)
                        else ((r.get("one_engine") or {})
                              .get("published_score") or {}).get("score")
                        or 0.0))


def fit_blend_weight(scored_rows, min_n=300):
    """Fit the model blend weight on scored rows where data allows.

    Rows carry p_stats, p_fair and won. Grid search 0.00 to 0.60 by
    Brier score. Below min_n the prior live weight stands, flagged
    unfitted; no fitted claim is made on thin data.
    """
    rows = [r for r in scored_rows or []
            if r.get("p_stats") is not None
            and r.get("p_fair") is not None and r.get("won") is not None]
    prior = BLEND_ARMS[LIVE_BLEND_ARM]
    if len(rows) < min_n:
        return {"fitted": False, "n": len(rows), "weight": prior,
                "reason": "below %d scored rows, prior stands" % min_n}

    def brier(w):
        return sum((w * r["p_stats"] + (1.0 - w) * r["p_fair"]
                    - (1.0 if r["won"] else 0.0)) ** 2
                   for r in rows) / len(rows)

    grid = [i / 100.0 for i in range(0, 61, 5)]
    best = min(grid, key=brier)
    return {"fitted": True, "n": len(rows), "weight": best,
            "brier": round(brier(best), 6),
            "brier_market": round(brier(0.0), 6),
            "brier_prior": round(brier(prior), 6),
            "brier_logged_arm": round(
                brier(BLEND_ARMS[LOGGED_BLEND_ARM]), 6)}


def stamp_one_engine(verdict, feats=None, slip_eligible=False,
                     odds_age_hours=None):
    """Stamp the one-engine record on a verdict, in place.

    The verdict comes from the engine pipeline (story_selector
    internals, now reached through analyse_fixture). This stamp is
    the single chain a card answers with: central estimate, story,
    arbitration, line distance, pivot, blend arms, coverage, layers
    and the one published score. No second score is published.
    """
    sel = verdict.get("selection") or {}
    central = verdict.get("central") or {}
    scores = verdict.get("story_scores") or {}
    story_strength = 0.0
    if isinstance(scores, dict):
        entry = scores.get(verdict.get("story"))
        if isinstance(entry, dict):
            story_strength = entry.get("score") or 0.0
        elif isinstance(entry, (int, float)):
            story_strength = entry
    coverage = coverage_vector(feats, odds_age_hours=odds_age_hours)
    blend = None
    if sel.get("p_stats") is not None and sel.get("p_fair") is not None:
        blend = blend_arms(sel["p_stats"], sel["p_fair"])
    line = sel.get("line")
    mu_total = central.get("mu_total")
    distance = None
    if isinstance(line, (int, float)) and isinstance(mu_total,
                                                     (int, float)):
        distance = round(abs(mu_total - line), 4)
    pivot = {"pivoted": bool(verdict.get("pivoted"))}
    if pivot["pivoted"]:
        pivot["from"] = verdict.get("pivot_from")
        pivot["to"] = ("%s %s" % (sel.get("market"), sel.get("outcome"))
                       ).strip()
    verdict["one_engine"] = {
        "version": ONE_ENGINE_VERSION,
        "central": central or None,
        "story": verdict.get("story"),
        "story_scores": scores,
        "arbitration_order": verdict.get("arbitration_order"),
        "line_distance_from_central": distance,
        "pivot": pivot,
        "blend": blend,
        "coverage": coverage,
        "layers": LAYERS,
        "published_score": published_score(
            sel, story_strength=story_strength,
            coverage_tier=coverage["tier"],
            odds_age_hours=odds_age_hours),
        "slip_eligible": bool(slip_eligible),
    }
    verdict["published_score"] = verdict["one_engine"]["published_score"]
    verdict["slip_eligible"] = bool(slip_eligible)
    return verdict


def analyse_fixture(event, fd_row=None, last5=None, enrichment=None,
                    slip_eligible=False, odds_age_hours=None, **kwargs):
    """One-engine entry point for one fixture.

    The engine itself finds the story, analyses and selects the
    market coherently: central estimate to story scores to
    arbitration to line by distance from the central estimate, with
    the never Under or GG-No pivot recorded inside selection. The
    standalone story selector entry points are deprecated; new code
    calls this. Extra kwargs pass to the internal pipeline.
    """
    import story_selector as _ss
    verdict = _ss.select_fixture(event, fd_row=fd_row, last5=last5,
                                 enrichment=enrichment, **kwargs)
    feats = _ss.build_features(event, fd_row, last5, enrichment)
    return stamp_one_engine(verdict, feats=feats,
                            slip_eligible=slip_eligible,
                            odds_age_hours=odds_age_hours)


def analyse_board(events, fd_by_id=None, last5_by_id=None,
                  enrichment_by_id=None, **kwargs):
    """One-engine board entry point. Returns stamped verdicts."""
    fd_by_id, last5_by_id = fd_by_id or {}, last5_by_id or {}
    enrichment_by_id = enrichment_by_id or {}
    return [analyse_fixture(
        event, fd_row=fd_by_id.get(event.get("eventId")),
        last5=last5_by_id.get(event.get("eventId")),
        enrichment=enrichment_by_id.get(event.get("eventId")), **kwargs)
        for event in events or []]
