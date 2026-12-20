"""Board presentation truth layer (DS19 Slice B: Q1 Q2 Q5 Q6 Q7 Q10
Q14 Q15 Q16, approved 19 Dec 2026).

Pure helpers, no I/O, no booking, no delivery. build_report.py and
board_honesty.py render from these so labels, EV wording, odds age,
started handling, No bet reasons, interim confidence wording, counts,
coverage tier and story conflicts cannot drift between surfaces.

Defensive by design: every field is read with .get and missing data
renders as missing, never invented. If Slice D lands a versioned
config or gates module, the constants below (buffer minutes, odds-age
reprice line, thin cap) are the integration points to re-point at it.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    WAT = ZoneInfo("Africa/Lagos")
except Exception:  # pragma: no cover
    WAT = timezone(timedelta(hours=1), "WAT")

BOOKABLE_BUFFER_MINUTES = 10       # Q6: kickoff > booking + 10 min
ODDS_REPRICE_MINUTES = 240         # Q5: over 4h needs live reprice
THIN_QUALITY_CAP = 40.0            # Q15: cap when core inputs missing

NO_BET_CODES = ("kicked_off", "no_odds", "gate_blocked", "audit_blocked",
                "thin_data", "market_unmodeled", "pivot_failed")

# Owner decisions D1, D2 and D4 (19 Dec 2026, FINAL plan, Slice DI
# names). D1: the Slip Score provisional label stays everywhere the
# score is shown or explained. The weights are confirmed (D9); the
# label stays because the trial record does not yet prove the
# ranking. D4: P4 is Short 5; the existing Top 5 keeps its name.
# D2: P1 to P7 print as trial slips, never approved permanent.
SLIP_SCORE_NAMES = {
    "top_3_slip_score": "Top 3 by Slip Score (provisional)",
    "top_5_slip_score": "Short 5 by Slip Score (provisional)",
    "top_8_slip_score": "Top 8 by Slip Score (provisional, step-up only)",
}
TRIAL_SLIP_CATEGORIES = frozenset({
    "single_pick", "steady_2", "top_3_slip_score",
    "top_5_slip_score", "top_8_slip_score", "non_under_three",
    "singles_basket"})
SLIP_SCORE_PROVISIONAL_LINE = (
    "Slip Score (provisional): the weights are confirmed, but the "
    "trial record does not yet prove the ranking.")
TRIAL_SLIP_LINE = (
    "Trial slip: 14 scored days, kill below -7 units, not "
    "approved permanent.")


def slip_display_name(category=None, name=None):
    """Approved board name for a slip (D1/D4). An old or booked
    name never drops the provisional label, and P4 never prints
    as Top 5. Achieved-count and part suffixes are kept."""
    cat = str(category or "").split("_part")[0]
    text = str(name or "").strip()
    part = ""
    if " \u2014 Part " in text:
        text, part = text.split(" \u2014 Part ", 1)
        part = " \u2014 Part " + part
    achieved = ""
    for suffix in (" (no qualifying legs)",):
        if text.endswith(suffix):
            text, achieved = text[:-len(suffix)], suffix
    if text.endswith(" legs)") and " (" in text:
        head, _, tail = text.rpartition(" (")
        if tail[:-6].isdigit():
            text, achieved = head, " (" + tail
    if cat in SLIP_SCORE_NAMES:
        return SLIP_SCORE_NAMES[cat] + achieved + part
    if text.startswith("Top 5 by Slip Score"):
        text = "Short 5 by Slip Score" + text[len("Top 5 by Slip Score"):]
    if "Slip Score" in text and "provisional" not in text.lower():
        text = text.replace("Slip Score", "Slip Score (provisional)", 1)
    return (text + achieved + part) if text else text


def slip_label_lines(category=None, name=None, existing=""):
    """D1 explanation and D2 trial label for one slip row. A line
    already printed word for word is not repeated; a stale note
    saying the weights are unapproved never counts as the D1
    explanation."""
    cat = str(category or "").split("_part")[0]
    lines = []
    if cat in SLIP_SCORE_NAMES or "slip score" in str(name or "").lower():
        lines.append(SLIP_SCORE_PROVISIONAL_LINE)
    if cat in TRIAL_SLIP_CATEGORIES:
        lines.append(TRIAL_SLIP_LINE)
    return [line for line in lines if line not in str(existing or "")]

_REASON_TEXT = {
    "kicked_off": "fixture kicked off or inside the 10 minute "
                  "booking buffer, so it is not bookable",
    "no_odds": "no odds were available to price a market",
    "gate_blocked": "the analysis pick did not pass the slip gates",
    "audit_blocked": "the audit did not support this pick",
    "thin_data": "data coverage is thin for this fixture",
    "market_unmodeled": "the available markets have no model behind "
                        "them for this fixture",
    "pivot_failed": "the story market needed a pivot and no pivot "
                    "market passed",
}


def _num(value):
    return value if isinstance(value, (int, float)) \
        and not isinstance(value, bool) and math.isfinite(value) else None


def parse_time(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(
                str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=WAT)


def kickoff(v):
    return parse_time((v or {}).get("kickoff_wat")
                      or (v or {}).get("kickoff"))


def bookable(v, booking_time):
    """Q6: bookable only if kickoff is more than 10 minutes after
    booking time. Unknown kickoff is not bookable."""
    ko, bt = kickoff(v), parse_time(booking_time)
    if ko is None or bt is None:
        return False
    return ko > bt + timedelta(minutes=BOOKABLE_BUFFER_MINUTES)


def started(v, booking_time):
    ko, bt = kickoff(v), parse_time(booking_time)
    return ko is not None and bt is not None and not bookable(v, bt)


def _labels(v):
    out = []
    for key in ("labels", "gate_labels"):
        val = (v or {}).get(key)
        if isinstance(val, (list, tuple)):
            out.extend(str(x) for x in val)
    return out


def _audit_label(v):
    v = v or {}
    # NOT_SUPPORTED in any recorded location blocks, fail closed.
    labels = []
    for key in ("evidence_audit_accepted_verdict",
                "evidence_audit_verdict", "evidence_verdict",
                "audit_label"):
        if v.get(key):
            labels.append(str(v[key]))
    for holder in (v, v.get("goal_verifier") or {},
                   v.get("engine_selfcheck") or {}):
        if isinstance(holder, dict):
            audit = holder.get("evidence_audit")
            if isinstance(audit, dict) and audit.get("verdict"):
                labels.append(str(audit["verdict"]))
    for label in labels:
        if label.upper() in ("NOT_SUPPORTED", "UNVERIFIABLE"):
            return label
    return labels[0] if labels else None


def audit_blocked(v):
    label = (_audit_label(v) or "").upper()
    return label in ("NOT_SUPPORTED", "UNVERIFIABLE") \
        or bool((v or {}).get("evidence_audit_stale"))


CLEAN_BAND_LB_EV_PTS = -21.8  # Q11: clean slips admit LB EV to here


def gate_pass(v, booking_time=None):
    """Slip-eligible needs positive proof, never absence of blockers.

    Proof is either an explicit slip_eligible=True stamp from the
    gate owner, or every gate input present on the card (odds,
    confidence, implied probability, a SUPPORTED audit label, a
    fresh odds stamp, story alignment recorded) with headline EV
    above zero. Negative headline EV handling, stated plainly: a
    negative-EV pick is watchlist unless it carries the explicit
    stamp and its lower-bound EV stays inside the clean band
    (-21.8 pts, Q11); even then its wording stays not value (Q2).
    """
    v = v or {}
    if v.get("verdict") != "SELECTION":
        return False
    if v.get("slip_eligible") is False:
        return False
    if booking_time is not None and not bookable(v, booking_time):
        return False
    if booking_time is not None:
        age = _age_minutes(v, booking_time)
        if age is not None and age > ODDS_REPRICE_MINUTES \
                and not v.get("repriced_at_booking"):
            return False  # Q5: over 4h needs live reprice first
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return False
    for key in ("data_score_published", "story_data_100", "data_score"):
        score = _num(v.get(key))
        if score is not None and score < 40:
            return False
    if audit_blocked(v):
        return False
    labels = _labels(v)
    if "story_unaligned" in labels and not v.get("pivot_exception"):
        return False
    ev = headline_ev(v)
    # A negative_ev label is the expected stamp on a stamped
    # clean-band pick, not an extra blocker on that path (Q11).
    lb = _num(v.get("lb_ev"))
    clean_band = (v.get("slip_eligible") is True and ev is not None
                  and ev <= 0 and lb is not None
                  and lb * 100.0 >= CLEAN_BAND_LB_EV_PTS)
    blocking = {"negative_ev", "negative_value_edge", "data_thin",
                "raw_edge_quarantine", "below_confidence_floor",
                "raw_edge_nonpositive"}
    if clean_band:
        blocking.discard("negative_ev")
    if blocking & set(labels):
        return False
    if v.get("slip_eligible") is True:
        if ev is not None and ev <= 0:
            lb = _num(v.get("lb_ev"))
            lb_pts = lb * 100.0 if lb is not None else None
            return lb_pts is not None and lb_pts >= CLEAN_BAND_LB_EV_PTS
        return ev is not None
    # No stamp: every gate input must be present and EV positive.
    if ev is None or ev <= 0:
        return False
    if _num(v.get("implied_prob")) is None:
        return False
    if (_audit_label(v) or "").upper() != "SUPPORTED":
        return False
    if not v.get("odds_retrieved_at"):
        return False
    if v.get("story_aligned") is not True and \
            "story_aligned" not in labels:
        return False
    return True


def pick_label(v, booking_time=None):
    """Q1/Q6 split labels. Gate-failed picks are analysis only and
    are never called a selection recommendation."""
    v = v or {}
    if booking_time is not None and started(v, booking_time):
        return "Started, not bookable"
    if v.get("verdict") != "SELECTION":
        return "No bet"
    if gate_pass(v, booking_time):
        return "Slip-eligible"
    return "Analysis pick (watchlist)"


def headline_ev(v):
    """Q2: the one headline EV, recomputed from the GOAT probability
    (confidence, push split) and the printed odds, in points per 100
    staked. A stamped ev_value on another basis never headlines."""
    v = v or {}
    odds = _num(v.get("odds"))
    win = _num(v.get("p_win_pct"))
    if win is None:
        win = _num(v.get("confidence"))
    if odds is None or win is None or odds <= 1.0:
        return None
    lose = _num(v.get("p_lose_pct"))
    if lose is None:
        push = _num(v.get("p_push_pct")) or 0.0
        lose = max(0.0, 100.0 - win - push)
    return round(win * (odds - 1.0) - lose, 4)


def value_wording(ev):
    """Never positive-value wording when headline EV is zero or below."""
    if ev is None:
        return "value not recorded at this price"
    if ev > 0:
        return "positive value at this price on the GOAT probability"
    return "not value at this price on the GOAT probability"


def raw_edge_diagnostic(v):
    """Raw edge stays in diagnostics, with its definition."""
    raw = _num((v or {}).get("raw_edge"))
    if raw is None:
        return ""
    return ("Diagnostics: raw edge %+.1f pts (raw probability minus "
            "de-vigged fair implied probability, before the interim "
            "confidence discount; it is not the headline EV)." % raw)


def _age_minutes(v, now):
    stamp = parse_time((v or {}).get("odds_retrieved_at"))
    bt = parse_time(now)
    if stamp is None or bt is None:
        return None
    return int(round((bt - stamp).total_seconds() / 60))


def leg_odds_age(v, now):
    """Q5 per-leg age, over-4h flag for the slip reprice need."""
    minutes = _age_minutes(v, now)
    if minutes is None:
        return {"minutes": None, "over_4h": None,
                "text": "odds age not recorded"}
    hours, mins = divmod(abs(minutes), 60)
    label = "%dh %02dm" % (hours, mins) if hours else "%dm" % mins
    over = minutes > ODDS_REPRICE_MINUTES
    if minutes < 0:
        return {"minutes": minutes, "over_4h": False,
                "text": "odds stamp is in the future (stamp error, "
                        "age not claimed)"}
    text = "odds age %s" % label
    if over and not (v or {}).get("repriced_at_booking"):
        text += " (over 4h: live reprice needed before slip use)"
    return {"minutes": minutes, "over_4h": over, "text": text}


def odds_age_stats(verdicts, now):
    ages = sorted(a for a in (_age_minutes(v, now)
                              for v in verdicts or []
                              if isinstance(v, dict)) if a is not None)
    missing = sum(1 for v in verdicts or [] if isinstance(v, dict)) \
        - len(ages)
    if not ages:
        return {"n": 0, "missing": missing, "median_minutes": None,
                "p90_minutes": None, "max_minutes": None,
                "share_over_4h": None}
    mid = len(ages) // 2
    median = ages[mid] if len(ages) % 2 else (ages[mid - 1] + ages[mid]) / 2
    p90 = ages[min(len(ages) - 1, math.ceil(0.9 * len(ages)) - 1)]
    over = sum(1 for a in ages if a > ODDS_REPRICE_MINUTES)
    return {"n": len(ages), "missing": missing,
            "median_minutes": median, "p90_minutes": p90,
            "max_minutes": ages[-1],
            "share_over_4h": round(over / len(ages), 4)}


def _fmt_minutes(minutes):
    if minutes is None:
        return "not recorded"
    hours, mins = divmod(int(round(abs(minutes))), 60)
    return "%dh %02dm" % (hours, mins) if hours else "%dm" % mins


def odds_age_header(verdicts, now):
    """Q5 truthful header: median, p90, max, share over 4h."""
    s = odds_age_stats(verdicts, now)
    if not s["n"]:
        return ("Odds age: retrieval time not recorded for this "
                "board, so no age is claimed. Booking re-reads "
                "live odds.")
    return ("Odds age at build: median %s, p90 %s, max %s; %.1f%% "
            "of priced fixtures over 4h (%d priced, %d without a "
            "retrieval stamp). Legs over 4h need a live reprice "
            "before slip use; booking re-reads live odds."
            % (_fmt_minutes(s["median_minutes"]),
               _fmt_minutes(s["p90_minutes"]),
               _fmt_minutes(s["max_minutes"]),
               100.0 * s["share_over_4h"], s["n"], s["missing"]))


def no_bet_reason(v, booking_time=None):
    """Q7: reason code from actual state, in a fixed precedence.
    A stale recorded code never overrides the fixture state."""
    v = v or {}
    if booking_time is not None and started(v, booking_time):
        code = "kicked_off"
    elif v.get("market") is None or _num(v.get("odds")) is None:
        code = "no_odds"
    elif v.get("pivot_failed") is True and (
            v.get("pivot_attempted") or v.get("original_under_market")
            or v.get("pivot_record")):
        # Actual pivot state only; a stale recorded code alone
        # never outranks audit or thin state below.
        code = "pivot_failed"
    elif audit_blocked(v):
        code = "audit_blocked"
    elif v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        # Explicit thin flag only: a thin coverage tier alone must
        # not swallow gate_blocked or market_unmodeled reasons.
        code = "thin_data"
    elif v.get("market_unmodeled") is True \
            or (v.get("no_bet_reason_code") == "market_unmodeled"
                and not v.get("market_family")):
        code = "market_unmodeled"
    else:
        code = "gate_blocked"
    return {"code": code, "text": _REASON_TEXT[code]}


def interim_confidence_line(scored_days=None, sample_size=None):
    """Q10 wording: interim confidence, not yet fitted calibration,
    with scored days and sample size when recorded."""
    bits = []
    if scored_days is not None:
        bits.append("%s scored days" % scored_days)
    if sample_size is not None:
        bits.append("sample size %s graded picks"
                    % format(sample_size, ",")
                    if isinstance(sample_size, int) else
                    "sample size %s graded picks" % sample_size)
    evidence = (" (%s)" % ", ".join(bits)) if bits else \
        " (scored days and sample size not recorded on this board)"
    return ("Confidence is interim confidence, not yet fitted "
            "calibration%s. Read it as the engine judgement today, "
            "not as a proven hit rate." % evidence)


def assert_board_counts(rendered, verdicts):
    """Q14: printed counts must equal parsed totals or the build
    fails instead of shipping stale copy."""
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    actual = {"fixtures": len(vs),
              "selections": sum(1 for v in vs
                                if v.get("verdict") == "SELECTION"),
              "no_bets": sum(1 for v in vs
                             if v.get("verdict") != "SELECTION")}
    for key, value in (rendered or {}).items():
        if key in actual and value != actual[key]:
            raise AssertionError(
                "board count mismatch: %s printed %r, parsed %r"
                % (key, value, actual[key]))
    return actual


# Count reconciliation and placeholder ids (20 Dec 2026, Slice B).
# A listed fixture must end up reported or excluded with a named
# reason. The 20 Dec board listed 535 fixtures and reported 526:
# 9 placeholder ids were dropped by the phantom guard with no
# exclusion surface, even though the listing carried priced
# BET_GENIUS markets for them. A placeholder id with priced,
# active markets is a real bookable fixture and must not be
# dropped. One with no bindable market may be excluded, but only
# as a named record the report, all-fixtures file and checklist
# can all show.
PLACEHOLDER_ID_RE = re.compile(r"^sr:match:11111111")


def is_placeholder_id(event_id):
    """True for sr:match:11111111-prefixed placeholder ids."""
    return bool(event_id) and bool(
        PLACEHOLDER_ID_RE.match(str(event_id)))


def is_srl_row(row):
    row = row or {}
    league = str(row.get("league") or "")
    home = str(row.get("home") or "")
    away = str(row.get("away") or "")
    return ("srl" in league.lower()
            or home.strip().lower().endswith(" srl")
            or away.strip().lower().endswith(" srl"))


def _odds_num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _market_bindable(market):
    """One market binds when it has a priced, active outcome."""
    if not isinstance(market, dict):
        return False
    outcomes = market.get("outcomes")
    if isinstance(outcomes, dict):
        inactive = {str(x) for x in
                    (market.get("inactive_outcomes")
                     or market.get("outcomes_inactive") or [])}
        return any(str(desc) not in inactive
                   and (_odds_num(odds) or 0) > 1
                   for desc, odds in outcomes.items())
    if isinstance(outcomes, list):
        return any(isinstance(o, dict)
                   and o.get("isActive") not in (0, False, "0")
                   and (_odds_num(o.get("odds")) or 0) > 1
                   for o in outcomes)
    return False


def bindable_market_count(row):
    """Priced, active markets on a fixture, event or verdict row.

    Reads the listing snapshot, the event odds packet, or a raw
    markets list, whichever carries the most bindable markets.
    A stamped count from acquisition also counts: slim gate rows
    keep scalar stamps but drop outcome payloads, so the stamp
    is the proof that travels to the checklist and validator.
    A bare market total with no priced outcome is not proof.
    """
    if not isinstance(row, dict):
        return 0
    counts = []
    sources = [row.get("listing_markets"),
               (row.get("odds") or {}).get("markets")
               if isinstance(row.get("odds"), dict) else None,
               row.get("markets")
               if isinstance(row.get("markets"), list) else None]
    for markets in sources:
        if isinstance(markets, list):
            counts.append(sum(1 for m in markets
                              if _market_bindable(m)))
    if row.get("placeholder_markets_bind") is True:
        stamped = _num(row.get("placeholder_bindable_markets"))
        if stamped is not None:
            counts.append(int(stamped))
    return max(counts) if counts else 0


def placeholder_markets_bind(row):
    """True when a placeholder id carries bindable markets."""
    return (isinstance(row, dict)
            and is_placeholder_id(row.get("eventId"))
            and bindable_market_count(row) > 0)


def stamp_placeholder(row):
    """Stamp the placeholder probe result on a row, in place."""
    if isinstance(row, dict) and is_placeholder_id(row.get("eventId")):
        count = bindable_market_count(row)
        row["placeholder_id"] = True
        row["placeholder_bindable_markets"] = count
        row["placeholder_markets_bind"] = count > 0
    return row


def _listed_market_total(row):
    for key in ("markets", "marketCount_listing", "market_count"):
        value = _num((row or {}).get(key))
        if value is not None:
            return int(value)
    odds = (row or {}).get("odds")
    if isinstance(odds, dict):
        value = _num(odds.get("market_count"))
        if value is not None:
            return int(value)
        if isinstance(odds.get("markets"), list):
            return len(odds["markets"])
    if isinstance((row or {}).get("listing_markets"), list):
        return len(row["listing_markets"])
    return None


def exclusion_record(row, reason_code=None, reason=None):
    """One named exclusion record for a listed fixture."""
    row = row or {}
    bindable = bindable_market_count(row)
    if reason_code is None:
        if is_srl_row(row):
            reason_code = "srl_simulated"
            reason = reason or ("Simulated fixture (SRL), excluded "
                                "from analysis by the standing guard")
        elif is_placeholder_id(row.get("eventId")) and bindable:
            reason_code = "placeholder_id_bindable_markets_excluded"
            reason = reason or (
                "Placeholder id with %d bindable market(s) was "
                "excluded; a real fixture must not be dropped"
                % bindable)
        elif is_placeholder_id(row.get("eventId")):
            reason_code = "placeholder_id_no_bindable_markets"
            reason = reason or (
                "Placeholder id with no bindable market in the "
                "listing, so there is nothing to price or book")
        else:
            reason_code = "no_verdict_unexplained"
            reason = reason or ("Listed fixture has no verdict and "
                                "no recorded exclusion reason")
    return {
        "eventId": row.get("eventId"),
        "home": row.get("home"),
        "away": row.get("away"),
        "league": row.get("league"),
        "kickoff_wat": row.get("kickoff_wat") or row.get("ko"),
        "event_source": row.get("event_source"),
        "market_count": _listed_market_total(row),
        "bindable_markets": bindable,
        "reason_code": reason_code,
        "reason": reason,
    }


def split_placeholder_fixtures(rows):
    """Split listed rows into (kept, excluded records).

    Placeholder rows with bindable markets are kept and stamped.
    Placeholder rows with none are excluded as named records.
    Every other row is kept untouched.
    """
    kept, excluded = [], []
    for row in rows or []:
        if isinstance(row, dict) and is_placeholder_id(
                row.get("eventId")):
            stamp_placeholder(row)
            if row["placeholder_markets_bind"]:
                kept.append(row)
            else:
                excluded.append(exclusion_record(row))
        else:
            kept.append(row)
    return kept, excluded


def _row_id(row):
    if isinstance(row, dict):
        return row.get("eventId")
    return row


def reconcile_fixture_counts(listed, reported, excluded=None):
    """Listed must equal reported plus excluded, with reasons.

    listed and reported are fixture or verdict rows (or ids).
    excluded is a list of exclusion records, each with a named
    reason_code or reason. A listed row missing from both sides
    is classified here: SRL and placeholder-with-no-bindable-
    market rows become named exclusions, a placeholder row with
    bindable markets is a problem (a real fixture was dropped),
    and anything else is unexplained. Duplicates, reported rows
    that were never listed, and exclusions for unlisted rows
    are problems. Returns counts, the full excluded list,
    excluded counts by reason, problems, and ok.
    """
    listed_rows = list(listed or [])
    reported_rows = list(reported or [])
    listed_by_id = {}
    problems = []
    for row in listed_rows:
        eid = _row_id(row)
        if not eid:
            problems.append("listed fixture with no eventId: %r"
                            % (row,))
        elif eid in listed_by_id:
            problems.append("duplicate listed eventId %s" % eid)
        else:
            listed_by_id[eid] = row if isinstance(row, dict) else {
                "eventId": eid}
    reported_ids = []
    for row in reported_rows:
        eid = _row_id(row)
        if not eid:
            problems.append("reported fixture with no eventId")
        elif eid in reported_ids:
            problems.append("duplicate reported eventId %s" % eid)
        else:
            reported_ids.append(eid)
    reported_set = set(reported_ids)
    for eid in reported_ids:
        if eid not in listed_by_id:
            problems.append(
                "reported fixture %s was never listed" % eid)
    excluded_records = []
    excluded_ids = []
    for rec in excluded or []:
        if not isinstance(rec, dict) or not rec.get("eventId"):
            problems.append("exclusion record with no eventId: %r"
                            % (rec,))
            continue
        eid = rec["eventId"]
        if eid in excluded_ids:
            problems.append("duplicate exclusion for %s" % eid)
            continue
        if eid in reported_set:
            problems.append(
                "fixture %s is both reported and excluded" % eid)
            continue
        if eid not in listed_by_id:
            problems.append(
                "excluded fixture %s was never listed" % eid)
            continue
        if not (rec.get("reason_code") or rec.get("reason")):
            problems.append(
                "excluded fixture %s has no named reason" % eid)
            continue
        row = listed_by_id[eid]
        if (placeholder_markets_bind(row)
                and not is_srl_row(row)
                and rec.get("reason_code") != "srl_simulated"):
            problems.append(
                "placeholder fixture %s has %d bindable market(s) "
                "but was excluded (%s); a real fixture must not "
                "be dropped" % (eid, bindable_market_count(row),
                                rec.get("reason_code")
                                or rec.get("reason")))
            continue
        excluded_records.append(rec)
        excluded_ids.append(eid)
    excluded_set = set(excluded_ids)
    unexplained = []
    for eid, row in listed_by_id.items():
        if eid in reported_set or eid in excluded_set:
            continue
        if is_srl_row(row) or (
                is_placeholder_id(eid)
                and not placeholder_markets_bind(row)):
            rec = exclusion_record(row)
            excluded_records.append(rec)
            excluded_ids.append(eid)
            excluded_set.add(eid)
        elif placeholder_markets_bind(row):
            problems.append(
                "placeholder fixture %s (%s v %s) has %d bindable "
                "market(s) but no verdict; a real fixture was "
                "dropped with no exclusion surface"
                % (eid, row.get("home"), row.get("away"),
                   bindable_market_count(row)))
            unexplained.append(eid)
        else:
            problems.append(
                "listed fixture %s (%s v %s) has no verdict and "
                "no named exclusion reason"
                % (eid, row.get("home"), row.get("away")))
            unexplained.append(eid)
    by_reason = {}
    for rec in excluded_records:
        code = rec.get("reason_code") or "named_reason"
        by_reason[code] = by_reason.get(code, 0) + 1
    counts = {"listed": len(listed_rows),
              "reported": len(reported_rows),
              "excluded": len(excluded_records)}
    if counts["listed"] != counts["reported"] + counts["excluded"]:
        problems.append(
            "count reconciliation failed: listed %d != reported "
            "%d + excluded %d" % (counts["listed"],
                                  counts["reported"],
                                  counts["excluded"]))
    return {"ok": not problems, "counts": counts,
            "excluded": excluded_records,
            "excluded_by_reason": by_reason,
            "problems": problems,
            "unexplained_ids": unexplained}


def future_selections(verdicts, now):
    """Bookable selections, earliest kickoff first.

    Future means kickoff is outside the booking buffer, the
    same rule the cards use. Started selections never enter
    the index, however strong they were.
    """
    rows = [v for v in verdicts or []
            if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and bookable(v, now)]
    return sorted(rows, key=lambda v: (
        str(v.get("kickoff_wat") or v.get("kickoff") or ""),
        str(v.get("eventId") or "")))


def future_selection_index(verdicts, now, anchor_by_id=None):
    """Index rows for the future selections, in kickoff order."""
    anchors = anchor_by_id or {}
    return [{
        "eventId": v.get("eventId"),
        "home": v.get("home"), "away": v.get("away"),
        "league": v.get("league"),
        "kickoff_wat": v.get("kickoff_wat") or v.get("kickoff"),
        "market": v.get("market"), "outcome": v.get("outcome"),
        "specifier": v.get("specifier"),
        "odds": v.get("odds"), "confidence": v.get("confidence"),
        "anchor": anchors.get(v.get("eventId")),
    } for v in future_selections(verdicts, now)]


def presentation_order(fixtures, verdicts_by_id, now):
    """Future selections first, then future fixtures, then started.

    Each group stays in kickoff order. A late board with most
    fixtures already started must not bury the fixtures a
    reader can still act on under the started ones.
    """
    verdicts_by_id = verdicts_by_id or {}

    def key(fx):
        verdict = verdicts_by_id.get(fx.get("eventId")) or {}
        probe = {"kickoff_wat": verdict.get("kickoff_wat")
                 or fx.get("kickoff_wat") or fx.get("ko")}
        if verdict.get("verdict") == "SELECTION" and bookable(
                probe, now):
            rank = 0
        elif bookable(probe, now):
            rank = 1
        else:
            rank = 2
        return (rank, str(probe["kickoff_wat"] or ""),
                str(fx.get("eventId") or ""))

    return sorted([f for f in fixtures or []
                   if isinstance(f, dict)], key=key)


def postmortem_label(run_date):
    """Q14: yesterday label from the run date, never hardcoded."""
    dt = parse_time(run_date)
    if dt is None:
        try:
            dt = datetime.strptime(str(run_date), "%Y-%m-%d")
        except (TypeError, ValueError):
            return "Yesterday"
    yesterday = dt - timedelta(days=1)
    return "Yesterday (%s)" % yesterday.strftime("%-d %b")


def _present(*values):
    for value in values:
        if value is None or value is False:
            continue
        if isinstance(value, str) and value.strip().lower() in (
                "", "none", "not publicly available", "unknown"):
            continue
        if isinstance(value, (int, float)) and not _num(value):
            continue
        return True
    return False


def coverage_vector(v, now=None):
    """Q15: coverage vector plus plain tier replaces the data score
    headline. Quality is capped when core inputs are missing."""
    v = v or {}
    xg_kind = str(v.get("xg_kind") or "").strip().lower()
    xg = xg_kind in ("real", "measured", "proxy", "proxy_shots",
                     "shots-proxy", "mirrored", "copied") \
        and str(v.get("xg_source") or "").lower() != "apwin"
    if not xg and isinstance(v.get("xg"), dict):
        block = v["xg"]
        xg = _num(block.get("home")) is not None \
            and _num(block.get("away")) is not None \
            and "apwin" not in str(block.get("source") or "").lower()
    vector = {
        "xG": "present" if xg else "missing",
        "Elo": "present" if _present(v.get("elo_home"), v.get("elo"))
               and _present(v.get("elo_away"), v.get("elo")) else "missing",
        "availability": "present" if _present(
            v.get("availability"), v.get("injuries"),
            v.get("lineups")) else "missing",
        "weather": "present" if _present(v.get("weather")) else "missing",
        "news": "present" if (_num(v.get("news_rows_verified")) or 0) > 0
                or _present(v.get("news")) else "missing",
        "odds age": "present" if _age_minutes(v, now) is not None
                    or v.get("odds_retrieved_at") else "missing",
    }
    present = sum(1 for s in vector.values() if s == "present")
    core_missing = [k for k in ("xG", "Elo") if vector[k] == "missing"]
    if present >= 5 and not core_missing:
        tier = "full"
    elif present >= 3 and len(core_missing) < 2:
        tier = "partial"
    else:
        tier = "thin"
    score = _num(v.get("data_score"))
    if score is None and isinstance(v.get("score_breakdown"), dict):
        score = _num(v["score_breakdown"].get("data"))
    cap = 100.0 if not core_missing else (
        65.0 if len(core_missing) == 1 else THIN_QUALITY_CAP)
    capped = min(score, cap) if score is not None else None
    text = ("Coverage tier: %s (%s). Quality %s%s."
            % (tier,
               ", ".join("%s %s" % kv for kv in vector.items()),
               ("%.0f" % capped) if capped is not None else "not recorded",
               " (capped: core input missing)" if capped is not None
               and score is not None and capped < score else ""))
    return {"vector": vector, "tier": tier, "present": present,
            "core_missing": core_missing, "quality": score,
            "capped_quality": capped, "text": text}


def is_thin_tier(v, now=None):
    """Thin-data rule mapped to the tier (Q15): the old score<40
    rule and the tier agree on thin, either one flags it."""
    v = v or {}
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return True
    cov = coverage_vector(v, now)
    return cov["tier"] == "thin" and (
        cov["capped_quality"] is None
        or cov["capped_quality"] <= THIN_QUALITY_CAP)


def coverage_counts(verdicts, now=None):
    """Dashboard counts from the same feature table as the cards."""
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    tiers = {"full": 0, "partial": 0, "thin": 0}
    present = {}
    for v in vs:
        cov = coverage_vector(v, now)
        tiers[cov["tier"]] += 1
        for key, state in cov["vector"].items():
            present[key] = present.get(key, 0) \
                + (1 if state == "present" else 0)
    return {"fixtures": len(vs), "tiers": tiers, "present": present}


def story_conflict_line(v):
    """Q16: story_unaligned stays analysis only. The conflict line
    names the rule that chose the printed leg and both audit labels.
    The story pick shows only when it passes the slip gates."""
    v = v or {}
    if "story_unaligned" not in _labels(v) \
            and not v.get("story_unaligned"):
        return ""
    rule = v.get("selection_rule") or v.get("decision_reason") \
        or "engine ranking chose the printed leg"
    audit = _audit_label(v) or "not recorded"
    verifier = v.get("verifier_label") or v.get("audit_label") \
        or "not recorded"
    parts = ["Story conflict (story_unaligned): analysis only, "
             "blocked from slips. Rule that chose the printed leg: "
             "%s. Evidence audit: %s. Verifier label: %s."
             % (rule, audit, verifier)]
    sp = v.get("story_pick")
    if isinstance(sp, dict) and sp.get("market") \
            and (sp.get("slip_eligible") is True
                 or sp.get("gate_pass") is True):
        parts.append("Story pick (passes slip gates): %s %s."
                     % (sp.get("market"), sp.get("outcome") or ""))
    return " ".join(parts)


def scrub_rationale(text):
    """Drop stored doctrine or Assigned-market sentences at render
    time, so an unregenerated rationale cannot print old claims."""
    if not text:
        return ""
    keep = []
    for sentence in str(text).replace("\n", " ").split(". "):
        low = sentence.lower()
        if "every-fixture doctrine" in low or "assigned market" in low \
                or "every fixture" in low and "doctrine" in low:
            continue
        keep.append(sentence)
    return ". ".join(keep).strip()


def _fmt_signed(value):
    num = _num(value)
    return "%+.1f" % num if num is not None else "n/a"


def card_text(v, booking_time=None):
    """The printed card line as plain text. build_report renders
    this exact string as the market line, and structured board
    data copies it, so a checker never scrapes HTML."""
    v = v or {}
    label = pick_label(v, booking_time)
    if v.get("verdict") != "SELECTION":
        reason = no_bet_reason(v, booking_time)
        return "No bet (%s): %s." % (reason["code"], reason["text"])
    ev = headline_ev(v)
    push = _num(v.get("p_push_pct")) or 0.0
    split = ""
    if push > 0:
        win = _num(v.get("p_win_pct"))
        if win is None:
            win = _num(v.get("confidence")) or 0.0
        lose = _num(v.get("p_lose_pct"))
        if lose is None:
            lose = max(0.0, 100.0 - win - push)
        split = " (win %.1f%%, push %.1f%%, lose %.1f%%)" % (
            win, push, lose)
    implied = _num(v.get("implied_prob"))
    lb = _num(v.get("lb_ev"))
    return ("%s: %s%s \u2014 %s @ %s \u00b7 Confidence %s%%%s \u00b7 "
            "Implied (de-vigged fair) %s \u00b7 Value edge %s \u00b7 "
            "Headline EV %s points per 100 staked (%s) \u00b7 "
            "lower-bound EV %s (pessimistic chance; see Notes)"
            % (label, v.get("market"),
               " (%s)" % v["specifier"] if v.get("specifier") else "",
               v.get("outcome") or "",
               ("%.2f" % v["odds"]) if _num(v.get("odds")) else "n/a",
               v.get("confidence"), split,
               ("%.1f%%" % implied) if implied is not None else "n/a",
               _fmt_signed(v.get("value_edge")), _fmt_signed(ev),
               value_wording(ev),
               _fmt_signed(lb * 100.0 if lb is not None else None)))


def board_data(verdicts, build_time, delivery_time=None,
               cutoff_time=None, scored_days=None, sample_size=None):
    """Structured board data beside the HTML (checker wiring).

    Percent fields stay percent in *_pct names and are divided by
    100 only into *_fraction names, stated here, never silently.
    Printed values (label, card text, headline EV) are copied from
    the same helpers the card renders.
    """
    cards = []
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        cov = coverage_vector(v, build_time)
        ev = headline_ev(v)
        conf = _num(v.get("confidence"))
        reason = (no_bet_reason(v, build_time)
                  if v.get("verdict") != "SELECTION" else None)
        cards.append({
            "fixture_id": v.get("eventId"),
            "card_label": pick_label(v, build_time),
            "card_text": card_text(v, build_time),
            "coverage_vector": cov["vector"],
            "data_tier": cov["tier"],
            "reason_code": reason["code"] if reason else None,
            "slip_eligible": gate_pass(v, build_time),
            "started": started(v, build_time),
            "story_status": ("story_unaligned"
                             if "story_unaligned" in _labels(v)
                             else "story_aligned"),
            "conflict_note": story_conflict_line(v) or None,
            "headline_ev_pts": ev,
            "headline_ev_fraction": (ev / 100.0
                                     if ev is not None else None),
            "confidence_pct": conf,
            "confidence_fraction": (conf / 100.0
                                    if conf is not None else None),
            "odds_age_hours": (
                round(_age_minutes(v, build_time) / 60.0, 3)
                if _age_minutes(v, build_time) is not None else None),
        })
    counts = {"fixtures": len(cards),
              "slip_eligible": sum(1 for c in cards
                                   if c["card_label"] == "Slip-eligible"),
              "watchlist": sum(1 for c in cards if c["card_label"]
                               == "Analysis pick (watchlist)"),
              "no_bets": sum(1 for c in cards
                             if c["card_label"] == "No bet"),
              "started": sum(1 for c in cards if c["card_label"]
                             == "Started, not bookable")}
    assert counts["slip_eligible"] + counts["watchlist"] \
        + counts["no_bets"] + counts["started"] == counts["fixtures"], \
        "dashboard counts do not sum to fixtures: %r" % counts
    return {
        "header": {
            "build_time": str(build_time),
            "delivery_time": str(delivery_time)
                             if delivery_time else None,
            "cutoff_time": str(cutoff_time) if cutoff_time else None,
            "bookable_rule": "kickoff more than %d minutes after "
                             "booking" % BOOKABLE_BUFFER_MINUTES,
            "scored_days": scored_days,
            "sample_size": sample_size,
            "counts": counts,
            "odds_age": odds_age_stats(verdicts, build_time),
        },
        "cards": cards,
    }
