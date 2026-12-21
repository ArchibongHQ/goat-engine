"""Selector data scoring helpers, extracted unchanged in stage six.

This module carries the interim band discount map, the smooth data
score components and total, the data citation lines, and the news
score. The story selector loads this module beside itself by
explicit path and re-exports the same objects, so existing callers
keep the same behaviour. Nothing here imports anything at module
level. The band discount still reads the monotone band map from the
scoring module inside the function, exactly as it did before the
extraction.
"""

# CONTRACT value for the venue sample flag threshold. In the story
# selector it is a flag threshold, not a filter. A fixture below it
# takes the thin-data path and never becomes a no-bet for that
# reason alone.
MIN_VENUE_N = 5


def clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


# Interim band-discount map (plan SS15, approved 1 Dec 2026; fitted on the
# mechanical Poisson model, NOT on GOAT AI's own picks -- interim only,
# replaced by a fitted calibration after 30 scored days). Keyed by the band
# of the implied probability; value is the discount in probability points.
BAND_DISCOUNT = [
    (0.10, 0.33), (0.20, 0.23), (0.30, 0.18), (0.40, 0.15),
    (0.50, 0.11), (0.60, 0.11), (0.70, 0.09), (0.80, 0.12),
    (1.01, 0.12),
]


def band_discount(prob):
    """Interim band-map discount (probability points) for a claimed
    probability. Fitted on a mechanical Poisson model, NOT on GOAT AI's
    own picks -- interim only, replaced by a fitted calibration after 30
    scored days (P5 temperature scaling is the 30-day target).

    Live monotone form (14 Dec 2026): the same interim table through
    goat_scoring's piecewise-linear PAVA map, clipped [1, 99] -- the
    step form ranked 69.99% above 70.00% (60.99 vs 58.00 adjusted)
    and mapped claims under ~20% to negative probabilities. The kill
    switch GOAT_MONOTONE_BAND_MAP=0 restores the step form."""
    from goat_scoring import (PLAN_BANDS, monotone_band_map_enabled,
                              monotone_calibrated_pct)
    if monotone_band_map_enabled():
        pct = float(prob) * 100.0
        return (pct - monotone_calibrated_pct(pct, PLAN_BANDS)) / 100.0
    for edge, disc in BAND_DISCOUNT:
        if prob < edge:
            return disc
    return 0.12

def data_score_components(feats):
    """Smooth data-score components (F-340).

    12 Dec story_data_100 took only two values (39 on 498 rows, 30
    on 134; story_thin_data True on 632/632): coarse all-or-nothing
    components plus the thin cap destroyed discrimination. Venue
    sample now earns partial credit venue_n/MIN_VENUE_N of its 15
    (monotonic, same maximum), and every component is recorded so
    the score is auditable. Thresholds unchanged: thin cap 39 and
    the V-T1 equivalence thin_data <=> data_100 < 40 still hold."""
    venue_n = feats.get("venue_n", 0) or 0
    return {
        "xg": 25.0 if feats.get("xg_present") else 0.0,
        "fd": 20.0 if feats.get("fd_covered") else 0.0,
        "last5": 20.0 if feats.get("last5_present") else 0.0,
        "venue": round(15.0 * min(1.0, venue_n / float(MIN_VENUE_N)), 1),
        "h2h": 10.0 if feats.get("h2h") else 0.0,
        "stats": 10.0 if feats.get("stats_present") else 0.0,
        # F-338: verified lastxextended corner rates (both sides
        # n>=3) are real data; credit them (thin cap still applies).
        "corners_rates": 10.0 if feats.get(
            "corners_rates_verified") else 0.0,
    }

def data_score_100(feats):
    """Data component on a 0-100 scale. thin_data <=> data_100 < 40
    (validator rule V-T1 checks exactly this equivalence)."""
    score = sum(data_score_components(feats).values())
    # V-T1 invariant (3 Dec 2026): thin_data <=> data_100 < 40. thin_data
    # is set on sample ADEQUACY, not source presence, so a thin fixture
    # can otherwise score 40 (fd 20 + last5 20); cap it at 39.
    return min(score, 39) if feats.get("thin_data") else min(100, score)

def data_citations(feats):
    """Rationale citation lines for the wired data sources (audit
    14 Dec dead-data wiring). One line per source PRESENT in the
    packet, stating whether it moved anything and, when it did
    not, why -- acquired-but-unused data is labelled, never
    silently dropped and never dressed as consumed."""
    out = []
    if feats.get("elo_present") or feats.get("elo_home") is not None \
            or feats.get("elo_away") is not None:
        w = feats.get("elo_w") or 0.0
        if w > 0:
            out.append(
                "Elo (beyondELO, retrieved %s): %s vs %s, blended at "
                "weight %.3f (%s basis)."
                % (feats.get("elo_retrieved_at") or "not recorded",
                   "%g" % feats["elo_home"], "%g" % feats["elo_away"],
                   w,
                   feats.get("elo_w_basis")))
        else:
            _eh, _ea = feats.get("elo_home"), feats.get("elo_away")
            _pair = ("%g vs %g" % (_eh, _ea)) if (
                _eh is not None and _ea is not None) else (
                "home %s, away %s" % (
                    "%g" % _eh if _eh is not None else "no rating",
                    "%g" % _ea if _ea is not None else "no rating"))
            out.append(
                "Elo (beyondELO): %s, NOT blended -- %s."
                % (_pair, feats.get("elo_missing_reason")
                   or "weight is zero"))
    ls = feats.get("livescore") or {}
    if ls.get("present"):
        h, a = ls.get("home") or {}, ls.get("away") or {}
        bits = []
        if h.get("form_rating") is not None and a.get(
                "form_rating") is not None:
            bits.append("form rating %g vs %g (RESULT_HANDICAP "
                        "story signal)" % (h["form_rating"],
                                           a["form_rating"]))
        if h.get("league_position") is not None and a.get(
                "league_position") is not None:
            bits.append("league position %s vs %s"
                        % (h["league_position"],
                           a["league_position"]))
        if ls.get("referee"):
            bits.append("referee %s (identity only; referee "
                        "averages %s, no cards move)"
                        % (ls["referee"],
                           ls.get("referee_avg_coverage")
                           or "not publicly available"))
        if bits:
            out.append("Livescore (retrieved %s): %s."
                       % (ls.get("retrieved_at") or "not recorded",
                          "; ".join(bits)))
        else:
            out.append(
                "Livescore block present (retrieved %s) but carries "
                "no form/position/referee field for this fixture -- "
                "nothing consumed."
                % (ls.get("retrieved_at") or "not recorded"))
    pv_n = feats.get("previews_found") or 0
    pv_rows = feats.get("previews") or []
    if pv_n > 0 or pv_rows:
        titles = [str(r.get("title")) for r in pv_rows
                  if isinstance(r, dict) and r.get("title")]
        if titles:
            out.append("Previews: %d found; cited: %s."
                       % (pv_n or len(titles),
                          "; ".join(titles[:3])))
        else:
            out.append(
                "Previews: %d found (count only -- preview content "
                "was not persisted, so no preview fact is cited; "
                "news component carries the preview bonus)."
                % pv_n)
    wx = feats.get("weather") or {}
    if wx.get("present"):
        out.append(
            "Weather (%s, retrieved %s): %smm rain, %skm/h "
            "wind at kickoff; recorded at zero weight (1 Dec "
            "ruling -- weather never scales expected goals)."
            % (wx.get("source") or "source not recorded",
               wx.get("retrieved_at") or "not recorded",
               wx.get("precipitation_mm"), wx.get("wind_speed_kmh")))
    return out

def news_score(feats):
    """News component 0-1. Neutral 0.5 with no news; +0.2 when a rule-16
    preview is present; -0.2 when a key injury is flagged. RSS news
    (identity-matched, freshness-gated in the consumer) adds at most
    +0.1 when a side supports with no conflicts, and -0.05 when
    opposed-polarity conflicts exist; stale or missing rows are
    neutral. Consensus, prediction, and language model sources
    contribute through the capped restored decision signal the
    owner approved on 21 December 2026."""
    s = 0.5
    if feats.get("previews") or (feats.get("previews_found") or 0) > 0:
        s += 0.2
    inj = feats.get("injuries")
    if isinstance(inj, dict):
        for side in ("home", "away"):
            block = inj.get(side) or {}
            if isinstance(block, dict) and block.get("top_scorer_out"):
                s -= 0.2
    rss = feats.get("rss_news")
    if isinstance(rss, dict) and rss.get("status") == "has_news":
        adj = 0.0
        for side in ("home", "away"):
            block = rss.get(side) or {}
            if not isinstance(block, dict):
                continue
            if block.get("conflicts"):
                adj -= 0.05
            elif block.get("supports_recommendation"):
                adj += 0.05
        s += max(-0.1, min(0.1, adj))
    signal = feats.get("restored_decision_signal")
    if isinstance(signal, dict) and signal.get("contributions"):
        try:
            score = float(signal.get("score") or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        s += max(-0.15, min(0.15, score))
    return clip(s, 0.0, 1.0)
