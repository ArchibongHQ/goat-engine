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


def clean_dashes(text):
    """Generated board text carries no em dash or en dash.

    Generators call this at the output boundary, so template
    text and recorded reason text alike ship with a plain
    hyphen. None renders as empty, never invented.
    """
    if text is None:
        return ""
    return str(text).replace("\u2014", "-").replace("\u2013", "-")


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
    # Every recorded audit location counts, fail closed. The
    # accepted verdict can say WEAKLY_SUPPORTED while the exact-leg
    # verifier audit says UNVERIFIABLE; labelling that card
    # Slip-eligible withheld the 20 Dec 2026 board at release.
    labels = []
    v = v or {}
    for key in ("evidence_audit_accepted_verdict",
                "evidence_audit_verdict", "evidence_verdict",
                "audit_label"):
        if v.get(key):
            labels.append(str(v[key]).upper())
    for holder in (v, v.get("goal_verifier") or {},
                   v.get("engine_selfcheck") or {}):
        if isinstance(holder, dict):
            for name in ("evidence_audit", "swap_target_audit"):
                audit = holder.get(name)
                if isinstance(audit, dict) and audit.get("verdict"):
                    labels.append(str(audit["verdict"]).upper())
    return any(label in ("NOT_SUPPORTED", "UNVERIFIABLE")
               for label in labels) \
        or bool(v.get("evidence_audit_stale"))


CLEAN_BAND_LB_EV_PTS = -21.8  # Q11: clean slips admit LB EV to here


def gate_pass(v, booking_time=None):
    """One eligibility truth for cards, header and slip pool.

    Hard blocks only: started or inside buffer, odds over 4h
    without reprice, explicit thin data or data score under 40,
    stale audit, NOT_SUPPORTED or UNVERIFIABLE audit, story
    unaligned without pivot exception, and Under or GG-No
    direction. Headline EV and lower-bound EV rank categories;
    they are not a second presentation gate, because lb_ev is
    computed in the slip builder and is not stamped on verdicts.
    Other labels are ranking penalties under C-plus, never a
    second hidden gate. A SUPPORTED or WEAKLY_SUPPORTED audit is
    positive proof; no stamp alone can override a hard block.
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
            return False
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return False
    for key in ("data_score_published", "story_data_100", "data_score"):
        score = _num(v.get(key))
        if score is not None and score < 40:
            return False
    if audit_blocked(v):
        return False
    if (_audit_label(v) or "").upper() not in (
            "SUPPORTED", "WEAKLY_SUPPORTED"):
        return False
    labels = _labels(v)
    if "story_unaligned" in labels and not v.get("pivot_exception"):
        return False
    outcome = str(v.get("outcome") or "").strip().lower()
    market = str(v.get("market") or "").lower()
    if outcome.startswith("under") or (
            "or under" in market
            and not outcome.startswith("over")) or (
            ("gg" in market or "btts" in market or "both teams" in market)
            and outcome == "no"):
        return False
    return headline_ev(v) is not None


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
    nested = {}
    for holder in (v.get("one_engine"), v.get("coverage"),
                   v.get("enrichment")):
        if isinstance(holder, dict):
            nested.update(holder)
            cov = holder.get("coverage")
            if isinstance(cov, dict):
                nested.update(cov)
    elo = (_present(v.get("elo_home"), nested.get("elo_home"))
           and _present(v.get("elo_away"), nested.get("elo_away"))) \
        or (_num(v.get("elo_w")) or 0) > 0 \
        or (_num(nested.get("elo_w")) or 0) > 0
    vector = {
        "xG": "present" if xg else "missing",
        "Elo": "present" if elo else "missing",
        "availability": "present" if _present(
            v.get("availability"), v.get("injuries"), v.get("lineups"),
            nested.get("availability"), nested.get("injuries"),
            nested.get("lineups")) else "missing",
        "weather": "present" if _present(
            v.get("weather"), nested.get("weather")) else "missing",
        "news": "present" if (_num(v.get("news_rows_verified")) or 0) > 0
                or _present(v.get("news"), nested.get("news"))
                else "missing",
        "odds age": "present" if _age_minutes(v, now) is not None
                    or v.get("odds_retrieved_at") else "missing",
    }
    present = sum(1 for s in vector.values() if s == "present")
    core_missing = [k for k in ("xG", "Elo") if vector[k] == "missing"]
    score = None
    for key in ("data_score_published", "story_data_100", "data_100",
                "data_score"):
        score = _num(v.get(key))
        if score is not None:
            break
    if score is None and isinstance(v.get("score_breakdown"), dict):
        score = _num(v["score_breakdown"].get("data"))
    components = v.get("story_data_score_components") or {}
    rich_stats = isinstance(components, dict) and sum(
        _num(components.get(k)) or 0
        for k in ("last5", "h2h", "stats", "venue", "corners_rates")) >= 40
    previews = _num(v.get("previews_found")) or 0
    if present >= 5 and not core_missing:
        tier = "full"
    elif present >= 3 and len(core_missing) < 2:
        tier = "partial"
    elif score is not None and score >= 55 and (rich_stats or previews):
        # Rich form, head to head, venue and preview data is not
        # thin merely because xG and Elo fields were not stamped.
        tier = "partial"
    else:
        tier = "thin"
    cap = 100.0 if not core_missing else (
        65.0 if len(core_missing) == 1 or tier == "partial"
        else THIN_QUALITY_CAP)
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
    audit_note = ""
    if v.get("evidence_audit_stale"):
        audit_note = (" Evidence audit is stale for the final pick "
                      "and odds, so this pick is watchlist until a "
                      "fresh exact audit passes.")
    elif (_audit_label(v) or "").upper() in (
            "NOT_SUPPORTED", "UNVERIFIABLE"):
        audit_note = (" Evidence audit is %s, so this pick is "
                      "watchlist and not in slips."
                      % (_audit_label(v) or "").upper())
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
               _fmt_signed(lb * 100.0 if lb is not None else None))
            + audit_note)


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


def excluded_reconciliation(fixtures, verdicts, excluded=None):
    """Listed fixtures must equal reported plus named excluded.

    No fixture may vanish between fixtures.json and the board.
    Excluded rows carry identity and reason; a listed fixture
    with neither verdict nor exclusion is unexplained and fails.
    """
    listed = [f for f in fixtures or [] if isinstance(f, dict)]
    verdict_ids = {v.get("eventId") for v in verdicts or []
                   if isinstance(v, dict)}
    rows = []
    if isinstance(excluded, dict):
        excluded = excluded.get("excluded") or []
    for row in excluded or []:
        if isinstance(row, dict) and row.get("eventId"):
            rows.append(row)
    excluded_ids = {r.get("eventId") for r in rows}
    listed_ids = [f.get("eventId") for f in listed]
    unexplained = [f for f in listed
                   if f.get("eventId") not in verdict_ids
                   and f.get("eventId") not in excluded_ids]
    # Derive named rows for phantom ids even on old run folders
    # with no excluded file, so the surface never hides them.
    derived = []
    for f in unexplained:
        eid = str(f.get("eventId") or "")
        if eid.startswith("sr:match:11111111"):
            derived.append({
                "eventId": eid, "home": f.get("home"),
                "away": f.get("away"), "league": f.get("league"),
                "ko": f.get("ko") or f.get("kickoff_wat"),
                "reason": "phantom_11111111",
                "reason_text": "placeholder event id with no "
                               "Sportradar record; excluded from "
                               "analysis and slips, listed here"})
    if derived:
        rows.extend(derived)
        excluded_ids.update(r["eventId"] for r in derived)
        unexplained = [f for f in unexplained
                       if f.get("eventId") not in excluded_ids]
    return {"listed": len(listed_ids),
            "reported": len([i for i in listed_ids if i in verdict_ids]),
            "excluded": rows,
            "excluded_count": len(rows),
            "unexplained": unexplained,
            "ok": not unexplained and len(listed_ids) == len(
                [i for i in listed_ids if i in verdict_ids]) + len(rows)}
