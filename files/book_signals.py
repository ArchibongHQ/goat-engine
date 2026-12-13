#!/usr/bin/env python3
"""Pure derivations over stored-but-unused book/gismo fields (audit
fixes 4-5, 13 Dec 2026). No I/O: callers pass the already-acquired
payloads, so every function is unit-testable and fail-open (missing or
malformed input returns None/empty, never an invented value).

Fix 4 consumers:
- book_probability_crosscheck: the book's own per-outcome `probability`
  (stored as outcomes_probability) devigged and compared against the
  devig of the stored odds. A market whose book probabilities disagree
  with its own odds is a stale/mispriced-price sanity flag.
- odds_staleness: lastOddsChangeTime aged against the true fetch time.
- main_line_markets / early_payout_summary: favourite/farNearOdds
  main-line flags and earlyPayoutMarkets, accepted under either the raw
  payload names or the flattened names.
- listing_identity: tournament/category/team ids, venue, bookingStatus
  and eventSource from a listing tournament+event pair, so fixtures
  carry ids instead of name-only joins.

Fix 5 distils (stats_season_referees / stats_season_topcards, formerly
orphaned dead cache; match_funfacts typed facts[]):
- The referees payload is identity-only (verified 13 Dec 2026: _id,
  name, birthdate, nationality — no cards/game anywhere in 327 files),
  so the distil keeps roster size + whether the match referee is on
  the season roster. Cards/game is never invented here; referee
  averages come from the livescore prep join.
- topcards distils the season card leaders with cards per match.
"""
import statistics
from datetime import datetime, timezone

# A book-probability vs odds-devig gap above this (probability points)
# flags the market as inconsistent with its own prices. Calibrated on
# 13 Dec 2026 raw odds (40,784 markets): book probabilities already sum
# to ~1 (the book devigs non-proportionally), so the median gap vs a
# proportional devig is 0.022 and p99 is 0.096 — only an extreme gap
# (>0.10) is a stale/mispriced sanity flag, the rest is devig shape.
DEVIATION_FLAG = 0.10
# lastOddsChangeTime buckets, hours before the true fetch time.
FRESH_HOURS = 1.0
RECENT_HOURS = 6.0
# A price that moved within this window before fetching is "steam".
STEAM_MINUTES = 30.0


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def book_probability_crosscheck(markets):
    """Devig sanity check of stored outcomes_probability vs stored odds.

    Per market with matching outcome descs on both sides: book margin
    (sum of book probabilities - 1), and the max gap between the
    normalised book probabilities and the normalised 1/odds. Returns
    an aggregate dict, or None when no market carries both sides."""
    margins, deviations, worst = [], [], None
    checked = flagged = 0
    for m in markets or []:
        if not isinstance(m, dict):
            continue
        odds = m.get("outcomes") or {}
        probs = m.get("outcomes_probability") or {}
        descs = [d for d in probs
                 if _num(probs.get(d)) is not None
                 and (_num(odds.get(d)) or 0) > 1.0]
        if len(descs) < 2:
            continue
        book = {d: _num(probs[d]) for d in descs}
        inv = {d: 1.0 / _num(odds[d]) for d in descs}
        book_sum, inv_sum = sum(book.values()), sum(inv.values())
        if book_sum <= 0 or inv_sum <= 0:
            continue
        checked += 1
        margins.append(book_sum - 1.0)
        deviation = max(abs(book[d] / book_sum - inv[d] / inv_sum)
                        for d in descs)
        deviations.append(deviation)
        if deviation > DEVIATION_FLAG:
            flagged += 1
        if worst is None or deviation > worst[0]:
            worst = (deviation, m.get("desc") or m.get("name"))
    if not checked:
        return None
    return {"markets_checked": checked,
            "flagged_markets": flagged,
            "median_book_margin": round(statistics.median(margins), 4),
            "median_deviation": round(statistics.median(deviations), 4),
            "max_deviation": round(worst[0], 4),
            "worst_market": worst[1],
            "deviation_flag_threshold": DEVIATION_FLAG}


def odds_staleness(last_change_ms, retrieved_at_iso):
    """Age of the last odds change at fetch time. last_change_ms is the
    book's ms-epoch lastOddsChangeTime; retrieved_at_iso is the true
    fetch timestamp (raw cache mtime), so prep-age odds read as old
    instead of fresh. Returns None when either input is unusable."""
    change = _num(last_change_ms)
    if change is None or not retrieved_at_iso:
        return None
    try:
        retrieved = datetime.fromisoformat(
            str(retrieved_at_iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if retrieved.tzinfo is None:
        retrieved = retrieved.replace(tzinfo=timezone.utc)
    age_hours = (retrieved.timestamp() - change / 1000.0) / 3600.0
    if age_hours < FRESH_HOURS:
        bucket = "fresh"
    elif age_hours < RECENT_HOURS:
        bucket = "recent"
    else:
        bucket = "stale"
    return {"age_hours_at_retrieval": round(age_hours, 2),
            "bucket": bucket,
            "recently_moved": 0 <= age_hours * 60.0 <= STEAM_MINUTES,
            "last_odds_change_time_ms": int(change)}


def main_line_markets(markets):
    """Markets the book flags as the main line (favourite=1; farNearOdds
    1 = near line, -1 = far line, 0 = neither). Accepts raw payload
    names (favourite/farNearOdds) or flattened names
    (favourite/far_near_odds)."""
    out = []
    for m in markets or []:
        if not isinstance(m, dict):
            continue
        fav = m.get("favourite")
        far_near = m.get("farNearOdds", m.get("far_near_odds"))
        if fav != 1 and far_near != 1:
            continue
        outcomes = m.get("outcomes") or {}
        out.append({"name": m.get("name"), "desc": m.get("desc"),
                    "favourite": fav, "far_near_odds": far_near,
                    "outcomes": sorted(outcomes) if isinstance(
                        outcomes, dict) else []})
    return out


def early_payout_summary(raw_markets):
    """Supported early-payout (1UP/2UP-style) mappings from raw or
    flattened markets. Only supported=True entries surface; an
    unsupported mapping is not an offer."""
    supported, with_any = [], 0
    for m in raw_markets or []:
        if not isinstance(m, dict):
            continue
        entries = (m.get("earlyPayoutMarkets")
                   or m.get("early_payout_markets") or [])
        if entries:
            with_any += 1
        for e in entries:
            if isinstance(e, dict) and e.get("supported"):
                supported.append({
                    "market": m.get("desc") or m.get("name"),
                    "name": e.get("name"),
                    "mapped_market_id": (e.get("mappedMarketId")
                                         or e.get("mapped_market_id"))})
    if not with_any:
        return None
    return {"markets_with_early_payout": with_any,
            "supported": supported}


def listing_identity(tournament, event):
    """Identity fields from one listing tournament + event pair. Every
    field is copied as sent or None — never derived from names."""
    t = tournament or {}
    ev = event or {}
    venue = ev.get("fixtureVenue") or {}
    source = ((ev.get("eventSource") or {}).get("preMatchSource") or {})
    sport = ev.get("sport") or {}
    category = sport.get("category") or {}
    tourn = category.get("tournament") or {}
    return {
        "tournament_id": t.get("id") or tourn.get("id"),
        "tournament_name": t.get("name") or tourn.get("name"),
        "category_id": t.get("categoryId") or category.get("id"),
        "category_name": t.get("categoryName") or category.get("name"),
        "home_team_id": ev.get("homeTeamId"),
        "away_team_id": ev.get("awayTeamId"),
        "game_id": ev.get("gameId"),
        "venue": venue.get("name") if isinstance(venue, dict) else None,
        "booking_status": ev.get("bookingStatus"),
        "event_source": source.get("sourceType"),
        "top_team": ev.get("topTeam"),
    }


def _doc_data(doc):
    try:
        return (doc or [{}])[0].get("data") or {}
    except (AttributeError, IndexError, TypeError):
        return {}


def distil_season_referees(doc, match_referee_id=None):
    """Season referee roster (identity-only payload). Returns roster
    size and, when the match referee id is known, whether that referee
    is on the roster with their identity. No cards/game exists in this
    payload, so none is reported."""
    referees = _doc_data(doc).get("referees") or {}
    if not isinstance(referees, dict) or not referees:
        return None
    out = {"roster_size": len(referees),
           "source": "sportradar gismo stats_season_referees "
                     "(identity-only; no cards/game in payload)"}
    if match_referee_id is not None:
        entry = referees.get(str(match_referee_id))
        out["match_referee_in_roster"] = entry is not None
        if entry:
            nationality = entry.get("nationality") or {}
            out["match_referee"] = {
                "id": entry.get("_id"),
                "name": entry.get("fullname") or entry.get("name"),
                "nationality": nationality.get("name")}
    return out


def distil_season_topcards(doc, limit=5):
    """Season card leaders from stats_season_topcards, ranked by total
    cards, with cards per match. Season-wide leaders — the payload
    carries no team uid per player entry used here."""
    players = _doc_data(doc).get("players") or []
    rows = []
    for p in players:
        if not isinstance(p, dict):
            continue
        total = p.get("total") or {}
        yellow = total.get("yellow_cards") or 0
        red = total.get("red_cards") or 0
        matches = total.get("matches") or 0
        rows.append({
            "name": (p.get("player") or {}).get("name"),
            "yellow_cards": yellow, "red_cards": red,
            "matches": matches,
            "cards_per_match": (round((yellow + red) / matches, 3)
                                if matches else None)})
    rows.sort(key=lambda r: (r["yellow_cards"] + r["red_cards"]),
              reverse=True)
    return rows[:limit] or None


def distil_funfacts_typed(doc):
    """Typed funfacts facts[] kept typed ({type_id, sentence}); the
    plain funfacts strings stay in their own field."""
    facts = _doc_data(doc).get("facts") or []
    out = [{"type_id": f.get("_typeid"), "sentence": f.get("sentence")}
           for f in facts
           if isinstance(f, dict) and f.get("sentence")]
    return out or None
