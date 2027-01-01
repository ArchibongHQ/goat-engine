#!/usr/bin/env python3
"""Canonical sharp record binding for Featured 12.

One record shape carries event identity, provider, bookmaker, capture
timestamp, market, specifier, complete labelled outcomes and target
outcome. Validation fails closed by name; a bare odds list, free-text
source or SportyBet itself never counts as sharp. Peter approved
30 Dec 2026: maximum sharp price age 30 minutes before kickoff.
Only adapter today: direct Pinnacle 1X2 (OddsPapi market 101); other
markets stay empty until a direct producer exists.
"""
import math
import re
from datetime import datetime, timedelta, timezone

MAX_AGE = timedelta(minutes=30)
APPROVED_BOOKMAKERS = {"pinnacle", "pinnacle sports"}
APPROVED_PROVIDERS = {"oddspapi", "oddsapi", "the-odds-api", "the odds api"}
# Complete partitions known today. A declared partition
# (declared_partition, a list of outcome labels) is evidence only and
# never admits: a record must not supply the expected set and the
# answer, or a partial answer would declare itself complete. An
# unknown market refuses as unproven whatever declaration rides
# along. On a known market a malformed declaration refuses as
# malformed and a disagreeing one as mismatch, because the record
# was built against another definition. Retired 1 January 2027;
# SHARP_PARTITION_UNDECLARED is the retired name for the unknown
# market shape and no consumer accepts it beside the new names.
KNOWN_PARTITIONS = {
    "1x2": {"home", "draw", "away"},
    "home/draw/away": {"home", "draw", "away"},
}

# Closed refusal names for the partition judgement. Consumers match
# exactly, whole string, never by prefix.
SHARP_PARTITION_UNPROVEN = "SHARP_PARTITION_UNPROVEN"
SHARP_DECLARED_PARTITION_MALFORMED = "SHARP_DECLARED_PARTITION_MALFORMED"
SHARP_DECLARED_PARTITION_MISMATCH = "SHARP_DECLARED_PARTITION_MISMATCH"
SHARP_PARTITION_INCOMPLETE = "SHARP_PARTITION_INCOMPLETE"


def _parse_dt(v):
    """Parse ISO datetime to aware UTC; None on any failure."""
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except Exception:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _norm(v):
    return re.sub(r"\s+", " ", str(v or "").strip().lower())


def _odds(v):
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
    except Exception:
        return None
    return x if math.isfinite(x) and x > 1 else None


def _declared_partition(declared):
    """Normalised declared partition label set, or None if malformed.

    A well-formed declaration is a list/tuple/set of at least two
    distinct non-empty labels. Malformed reads as malformed, never
    as absent, so a broken producer is named instead of hidden.
    """
    if not isinstance(declared, (list, tuple, set)):
        return None
    labels = [_norm(label) for label in declared]
    if len(labels) < 2 or not all(labels) or len(set(labels)) != len(labels):
        return None
    return set(labels)


def validate_sharp_record(record, leg):
    """Validate record against leg identity. Returns (ok, reason, norm).

    Inputs: canonical record dict, leg dict with event_id, market,
    specifier, outcome, kickoff. Failure: (False, named reason, None).
    """
    if not isinstance(record, dict) or not record:
        return False, "SHARP_RECORD_MISSING", None
    leg = leg if isinstance(leg, dict) else {}
    provider = _norm(record.get("provider"))
    if not provider:
        return False, "SHARP_PROVIDER_MISSING", None
    if provider not in APPROVED_PROVIDERS:
        return False, "SHARP_PROVIDER_NOT_APPROVED", None
    bookmaker = _norm(record.get("bookmaker"))
    if bookmaker not in APPROVED_BOOKMAKERS:
        return False, "SHARP_BOOKMAKER_NOT_APPROVED", None
    if str(record.get("event_id") or "") != str(
            leg.get("event_id") or leg.get("eventId") or ""):
        return False, "SHARP_EVENT_MISMATCH", None
    if _norm(record.get("market")) != _norm(leg.get("market")):
        return False, "SHARP_MARKET_MISMATCH", None
    if _norm(record.get("specifier")) != _norm(leg.get("specifier")):
        return False, "SHARP_SPECIFIER_MISMATCH", None
    if _norm(record.get("target_outcome")) != _norm(leg.get("outcome")):
        return False, "SHARP_TARGET_MISMATCH", None
    outcomes = record.get("outcomes")
    if isinstance(outcomes, list):
        outcomes = {str(o.get("label")): o.get("odds")
                    for o in outcomes if isinstance(o, dict)}
    if not isinstance(outcomes, dict) or len(outcomes) < 2:
        return False, "SHARP_PARTITION_INCOMPLETE", None
    labelled = {}
    for label, price in outcomes.items():
        p = _odds(price)
        if p is None or not _norm(label):
            return False, "SHARP_PARTITION_INCOMPLETE", None
        labelled[_norm(label)] = (str(label), p)
    if len(labelled) != len(outcomes):
        # Duplicate labels after normalisation hide an outcome.
        return False, "SHARP_PARTITION_INCOMPLETE", None
    known = KNOWN_PARTITIONS.get(_norm(record.get("market")))
    declared = record.get("declared_partition")
    if known is None:
        # No proven entry for this market. The declaration cannot
        # substitute for one, however exact it looks.
        return False, SHARP_PARTITION_UNPROVEN, None
    if declared is not None:
        partition = _declared_partition(declared)
        if partition is None:
            return False, SHARP_DECLARED_PARTITION_MALFORMED, None
        if partition != known:
            return False, SHARP_DECLARED_PARTITION_MISMATCH, None
    if set(labelled) != known:
        return False, SHARP_PARTITION_INCOMPLETE, None
    target = labelled.get(_norm(record.get("target_outcome")))
    if target is None:
        return False, "SHARP_TARGET_MISMATCH", None
    if sum(1.0 / p for _, p in labelled.values()) <= 1.0:
        return False, "SHARP_PARTITION_INCOMPLETE", None
    if record.get("active") is not True:
        return False, "SHARP_INACTIVE", None
    captured = _parse_dt(record.get("captured_at"))
    if captured is None:
        return False, "SHARP_TIMESTAMP_MISSING", None
    # Age binds to the leg kickoff only. A record carrying its own
    # kickoff must agree with the leg instant exactly; a disagreeing
    # or unparseable record kickoff refuses, so a stale or
    # after-kickoff price cannot pass by restating kickoff.
    kickoff = _parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat")
                         or leg.get("kickoff"))
    if kickoff is None:
        return False, "SHARP_KICKOFF_MISSING", None
    if record.get("kickoff") not in (None, ""):
        if _parse_dt(record.get("kickoff")) != kickoff:
            return False, "SHARP_KICKOFF_MISMATCH", None
    if captured >= kickoff:
        return False, "SHARP_AFTER_KICKOFF", None
    if kickoff - captured > MAX_AGE:
        return False, "SHARP_STALE", None
    norm = {
        "event_id": str(record["event_id"]), "provider": provider,
        "bookmaker": bookmaker, "source": "%s:%s" % (provider, bookmaker),
        "captured_at": record.get("captured_at"),
        "market": record.get("market"), "specifier": record.get("specifier") or "",
        "outcomes": {label: p for label, p in labelled.values()},
        "target_outcome": target[0], "target_odds": target[1],
        "odds_list": [p for _, p in labelled.values()],
    }
    return True, None, norm


def revalidate_for_booking(record, leg):
    """Booking-time revalidation: same binding, age and active gates."""
    ok, reason, _ = validate_sharp_record(record, leg)
    return ok, reason


def pinnacle_1x2_record(close, event_id, kickoff, target_outcome):
    """Adapt a direct Pinnacle 1X2 close to a canonical record.

    Returns None unless bookmaker pinnacle, market_id 101, complete
    Home/Draw/Away trio, every outcome active with a timestamp.
    Capture time is the oldest outcome timestamp (worst age binds).
    """
    if not isinstance(close, dict):
        return None
    if _norm(close.get("bookmaker")) not in APPROVED_BOOKMAKERS:
        return None
    if str(close.get("market_id") or "") != "101":
        return None
    odds = close.get("odds") or {}
    if set(_norm(k) for k in odds) != {"home", "draw", "away"}:
        return None
    stamps = close.get("changed_at") or close.get("created_at") or {}
    active = close.get("active") or {}
    parsed = []
    for label in odds:
        if active.get(label) is False:
            return None
        dt = _parse_dt(stamps.get(label))
        if dt is None or _odds(odds[label]) is None:
            return None
        parsed.append((dt, stamps.get(label)))
    oldest = min(parsed)[1]
    return {"event_id": str(event_id), "provider": close.get("provider"),
            "bookmaker": "pinnacle", "captured_at": oldest,
            "kickoff": kickoff, "market": "1X2", "specifier": "",
            "active": True, "outcomes": dict(odds),
            "target_outcome": target_outcome}


def match_fixture_unique(fixtures, home, away, kickoff):
    """Unique fixture match or named refusal; ambiguity never guesses.

    Returns (fixture_id, None) or (None, reason). Kickoff date must
    match when both sides carry a start time.
    """
    import sharp_closing as sc
    ko = _parse_dt(kickoff)
    hits = []
    for fx in fixtures or []:
        if not isinstance(fx, dict) or sc.is_srl_fixture(fx):
            continue
        if not (sc._team_match(fx.get("participant1Name"), home)
                and sc._team_match(fx.get("participant2Name"), away)):
            continue
        start, _ = sc._fixture_start(fx)
        if start is not None and ko is not None and start.date() != ko.date():
            continue
        fid = fx.get("fixtureId") or fx.get("id")
        if fid is not None:
            hits.append(str(fid))
    if len(set(hits)) > 1:
        return None, "SHARP_FIXTURE_AMBIGUOUS"
    if not hits:
        return None, "SHARP_FIXTURE_NOT_FOUND"
    return hits[0], None
