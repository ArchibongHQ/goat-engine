"""Booking and delivery caller with reload proof.

Board priority task, 29 Dec 2026. One caller ties the daily flow
to the Oracle native caller, the existing GOAT booking seam and
the delivery receipt report, under Peter's proceed-with-gaps
rule: enrichment must run, census bound, gaps named.

Rules enforced here, in one place:

- AI Mode enrichment readiness follows Peter 29 Dec 2026
  proceed-with-gaps rule: enrichment must have run and the census
  must be bound to board date, generation and every acquired
  fixture, with counts reconciled and every gap named. Pending,
  quarantined, expired, rejected, unavailable or consumed-zero
  fields alone do not refuse; they print Not publicly available,
  weight zero, never invented, and no pending-zero or consumed
  claim is made beyond reader proof. A missing, unbound, stale,
  wrong-generation or unreconciled census refuses.
- Oracle native entries and GOAT entries book once per distinct
  leg set. Identical sets alias to the first code and never mint a
  second code. Before any mint the whole journal is scanned for
  the same leg set under another category, so a code or an
  ambiguous intent journaled by an earlier run never gets a
  duplicate mint beside it.
- An intent record is journaled atomically before any mint. A
  bind refusal raises before the mint call, so a partial slip is
  never minted. A sound failed record proves no code was minted
  and is retryable; an intent or ambiguous record is held and
  never retried without Peter's decision. Untrusted bind, mint,
  reload and sender error text is dropped whole: only generic
  reasons and allowlisted internal bind codes survive.
- A minted code is journaled before reload. Code, SportyBet link
  and bookmaker are exposed only after exact reload proof of
  market name, specifier and outcome; odds drift is recorded and
  never drops an open market.
- Arbiter signed finals reach booking entries exactly, judged
  per entry: the same signed leg in two categories is one leg
  booked under two names, never a split. A watchlisted, split
  within one entry, renamed or erased signed final refuses the
  board before any mint. Specials keep exact identity.
- Seam checks run before any mint: a missing or non-callable
  mint, GOAT mint or reload seam refuses with zero side effects.
- Delivery sends hold a send lock across check, send and record,
  so two concurrent sends cannot both go out. Receipts record
  once and never resend; a sender that returns a bad message
  identifier is reported sent but unrecorded, never as unsent.
  A corrected board supersedes the recorded withheld content and
  Telegram must carry the superseded withheld message id.

Every mint, reload, sender and clock is injectable; this module
never calls a bookmaker, mints a code, sends a message or places
a stake by itself.
"""
import fcntl
import hashlib
import math
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone

import booking_journal
import booking_links
import delivery_guard
import delivery_receipts
import frozen_booking_receipt
import leg_parity
import oracle_native_booking as native_booking
from oracle_native_slips import DISPLAY

MAPPED_PROVENANCE_PREFIX = "arbiter_final_confidence_mapped"
A7_REASON = (
    "mapped Arbiter confidence is not a native chosen population; "
    "decision A7 waits for Peter, prints no code and no link")
CENSUS_NAME = "aimode_enrichment_census.json"
JOB_NAME = "aimode_owner_job.json"
ANSWERS_NAME = "aimode_owner_answers.json"
RECEIPTS_NAME = delivery_receipts.FILENAME


class BindRefused(ValueError):
    """Booker refused a leg before any code was minted.

    Retryable by name: no code was created and no partial slip
    was minted, so a later run may bind the same leg set again.
    """


# Allowlisted internal bind codes, hybrid from the Oracle native
# caller extraction. Bind refusal text is untrusted: it can carry
# a code, a credential or an address from a downstream error.
# Only these exact internal codes survive into output or journal.
SAFE_BIND_CODES = frozenset({
    "BOOK_AS_NOT_OFFERED", "ambiguous", "already_started",
    "fetch_failed", "gg_no_banned", "kickoff_too_close",
    "no_event_id", "repriced_below_fair_close",
    "repriced_lineup_adverse", "suspended",
})
GENERIC_BIND_REASON = "bind_refused"


def _safe_bind_code(value):
    """Allowlisted internal bind code from untrusted text."""
    if type(value) is not str:
        return GENERIC_BIND_REASON
    text = value.strip()
    if text in SAFE_BIND_CODES:
        return text
    prefix = text.split(":", 1)[0].strip()
    if prefix in SAFE_BIND_CODES:
        return prefix
    for token in text.replace(";", " ").replace(",", " ").split():
        if token in SAFE_BIND_CODES:
            return token
    return GENERIC_BIND_REASON


def _safe_category_label(category):
    """Native category label, or a generic label when unknown."""
    return category if category in DISPLAY else "booking category"


class EnrichmentGateError(ValueError):
    """AI Mode enrichment readiness gate refused booking or delivery."""


class SignedFinalError(ValueError):
    """An Arbiter signed final was watchlisted, split, renamed or erased."""


def _now_utc():
    return datetime.now(timezone.utc).isoformat()


def _safe_text(value, fallback="refused"):
    if value is None:
        return fallback
    try:
        text = str(value)
    except Exception:  # noqa: BLE001
        return fallback
    text = " ".join(text.split())
    return text[:300] or fallback


def _is_nonneg_int(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def _count(census, name):
    value = census.get(name)
    return value if _is_nonneg_int(value) else None


def _fixture_ids_from_census(census):
    covered = set()
    rows = census.get("fixture_event_ids")
    if rows is None:
        rows = census.get("fixtures")
    if rows is None:
        rows = census.get("event_ids")
    if isinstance(rows, (list, tuple)):
        for row in rows:
            if isinstance(row, str) and row.strip():
                covered.add(row.strip())
            elif isinstance(row, dict):
                value = row.get("eventId") or row.get("event_id")
                if isinstance(value, str) and value.strip():
                    covered.add(value.strip())
    return covered


def _load_owner_job(run_dir):
    path = os.path.join(str(run_dir), JOB_NAME)
    if not os.path.exists(path):
        return None, None
    try:
        with open(path, encoding="utf-8") as fh:
            doc = booking_journal.strict_json_load(fh)
    except Exception:  # noqa: BLE001
        return None, "AI Mode owner job is unreadable; readiness refused"
    if not isinstance(doc, dict):
        return None, "AI Mode owner job is not a record; readiness refused"
    return doc, None


def _load_answers(run_dir):
    path = os.path.join(str(run_dir), ANSWERS_NAME)
    if not os.path.exists(path):
        return None, False
    try:
        with open(path, encoding="utf-8") as fh:
            doc = booking_journal.strict_json_load(fh)
    except Exception:  # noqa: BLE001
        return None, False
    return (doc, True) if isinstance(doc, dict) else (None, True)


def _check_owner_job(run_dir, census, board_date, generation_id,
                     reasons, covered):
    """Job and verbatim answers proof when the owner job file exists."""
    job, job_error = _load_owner_job(run_dir)
    if job_error:
        reasons.append(job_error)
        return
    if job is None:
        return
    expected_date = board_date if board_date is not None \
        else census.get("board_date")
    expected_gen = generation_id if generation_id is not None \
        else census.get("generation_id")
    if "board_date" in job and expected_date is not None \
            and job.get("board_date") != expected_date:
        reasons.append(
            "AI Mode owner job board_date does not match the requested "
            "board date %s" % expected_date)
    if "generation_id" in job and expected_gen is not None \
            and job.get("generation_id") != expected_gen:
        reasons.append(
            "AI Mode owner job generation does not match the current "
            "board generation")
    tasks = job.get("tasks")
    if not isinstance(tasks, list):
        reasons.append("AI Mode owner job carries no task list; readiness refused")
        return
    answers, answers_existed = _load_answers(run_dir)
    if answers_existed and answers is None:
        reasons.append(
            "AI Mode owner answers file is unreadable; verbatim answers "
            "are not proven")
    other_states = {}
    consumed = 0
    unavailable = 0
    bad_unavailable = 0
    bad_milestones = 0
    missing_answers = 0
    needed = {"answered", "accepted", "joined", "consumed"}
    for task in tasks:
        if not isinstance(task, dict):
            reasons.append("AI Mode owner job carries a task that is not a "
                           "record; readiness refused")
            continue
        event_id = task.get("event_id") or task.get("eventId")
        if isinstance(event_id, str) and event_id.strip():
            covered.add(event_id.strip())
        state = task.get("state")
        if state not in ("consumed", "unavailable_named"):
            if state not in (
                    "pending", "queued", "running", "answered",
                    "accepted", "joined", "expired", "rejected",
                    "failed", "quarantined"):
                other_states["unknown"] = other_states.get(
                    "unknown", 0) + 1
            continue
        if state == "unavailable_named":
            unavailable += 1
            why = task.get("reason")
            if not isinstance(why, str) or not why.strip():
                bad_unavailable += 1
            continue
        consumed += 1
        milestones = task.get("milestones")
        seen = set(row for row in milestones
                   if isinstance(row, str)) \
            if isinstance(milestones, (list, tuple)) else set()
        if not needed.issubset(seen):
            bad_milestones += 1
        query = task.get("query")
        if not isinstance(query, str) or not query.strip():
            missing_answers += 1
        elif answers is None:
            missing_answers += 1
        else:
            answer = answers.get(query)
            if not isinstance(answer, str) or not answer.strip():
                missing_answers += 1
    if other_states:
        reasons.append(
            "AI Mode owner job holds %d task(s) in an unknown state; "
            "gaps must be named states" % other_states["unknown"])
    if bad_unavailable:
        reasons.append(
            "AI Mode owner job has %d unavailable_named task(s) with no "
            "unavailable reason; every missing field must be answered or "
            "unavailable verbatim" % bad_unavailable)
    if bad_milestones:
        reasons.append(
            "AI Mode owner job has %d consumed task(s) missing "
            "answered/accepted/joined/consumed milestones; readiness "
            "refused" % bad_milestones)
    if missing_answers:
        reasons.append(
            "AI Mode owner job has %d consumed task(s) with no verbatim "
            "answer in aimode_owner_answers.json; every consumed field "
            "needs its verbatim answer" % missing_answers)
    census_consumed = _count(census, "consumed")
    if census_consumed is None:
        census_consumed = _count(
            census, "owner_applied_joined_reader_stamp_consumed")
    census_unavailable = _count(census, "unavailable")
    if census_unavailable is None:
        census_unavailable = _count(
            census, "unavailable_terminal_named_gap")
    census_queried = _count(census, "queried")
    if census_queried is None:
        census_queried = _count(census, "bundle_universe_fields")
    if census_consumed is not None and consumed != census_consumed:
        reasons.append(
            "AI Mode owner job consumed task count (%d) does not match "
            "census consumed (%d)" % (consumed, census_consumed))
    if census_unavailable is not None and unavailable != census_unavailable:
        reasons.append(
            "AI Mode owner job unavailable_named task count (%d) does not "
            "match census unavailable (%d)"
            % (unavailable, census_unavailable))
    if census_queried is not None and len(tasks) != census_queried:
        reasons.append(
            "AI Mode owner job task count (%d) does not match census "
            "queried (%d)" % (len(tasks), census_queried))


def enrichment_readiness(run_dir, board_date=None, generation_id=None,
                         acquired_event_ids=None):
    """Readiness proof for booking, board and delivery.

    Reads aimode_enrichment_census.json, and the owner job and
    answers files when present, directly as data. Proceeds with
    named gaps only when the census is bound and reconciled.
    """
    reasons = []
    base = str(run_dir or "")
    census_path = os.path.join(base, CENSUS_NAME) if base \
        else CENSUS_NAME
    required = []
    for row in acquired_event_ids or ():
        text = str(row or "").strip()
        if text and text not in required:
            required.append(text)
    coverage = {"required": list(required), "covered": [],
                "missing": list(required)}
    counts = {}
    report = {
        "ready": False,
        "reasons": reasons,
        "census_path": census_path,
        "counts": counts,
        "coverage": coverage,
    }
    if not os.path.exists(census_path):
        reasons.append(
            "AI Mode enrichment census is missing at %s; booking and "
            "delivery refused" % census_path)
        return report
    try:
        with open(census_path, encoding="utf-8") as fh:
            census = booking_journal.strict_json_load(fh)
    except Exception:  # noqa: BLE001
        reasons.append("AI Mode enrichment census is unreadable; "
                       "booking and delivery refused")
        return report
    if not isinstance(census, dict):
        reasons.append(
            "AI Mode enrichment census is not a record; booking and "
            "delivery refused")
        return report
    if board_date is not None and census.get("board_date") != board_date:
        reasons.append(
            "AI Mode enrichment census board_date does not match the "
            "requested board date %s" % board_date)
    if generation_id is not None \
            and census.get("generation_id") != generation_id:
        reasons.append(
            "AI Mode enrichment census generation does not match the "
            "current board generation %s" % generation_id)
    # Proceed-with-gaps census bound (Peter 29 Dec 2026). Canonical
    # fields, with legacy queried/unavailable aliases. Defaults are
    # zero only for gap buckets; accepted and universe are required.
    def pick(*keys, default=None):
        for key in keys:
            if key in census and census.get(key) is not None:
                return census.get(key)
        return default
    raw = {
        "universe": pick("bundle_universe_fields", "queried"),
        "answered": pick("answered", default=0),
        "accepted": pick("accepted"),
        "joined": pick("joined", default=0),
        "consumed": pick("consumed",
                         "owner_applied_joined_reader_stamp_consumed",
                         default=0),
        "pending": pick("pending", default=0),
        "unavailable": pick("unavailable",
                            "unavailable_terminal_named_gap", default=0),
        "quarantined": pick("quarantined",
                            "quarantined_excluded_named_gap", default=0),
        "expired": pick("expired", default=0),
        "rejected": pick("rejected", default=0),
        "reader_stamped": pick("reader_stamped", default=0),
        "reader_consumed": pick("reader_consumed", default=0),
    }
    for name, value in raw.items():
        if not _is_nonneg_int(value):
            reasons.append(
                "AI Mode enrichment census %s is not a non-negative "
                "count" % name)
    counts.update(raw)
    counts["queried"] = raw["universe"]
    if census.get("enrichment_run_completed") is not True:
        reasons.append(
            "AI Mode enrichment run completion is not proven "
            "(enrichment_run_completed must be true); booking and "
            "delivery refused")
    if not isinstance(census.get("board_date"), str) \
            or not census.get("board_date").strip():
        reasons.append("AI Mode enrichment census is not bound to a "
                       "board_date")
    if not isinstance(census.get("generation_id"), str) \
            or not census.get("generation_id").strip():
        reasons.append("AI Mode enrichment census is not bound to a "
                       "generation_id")
    vals = {k: (v if _is_nonneg_int(v) else None)
            for k, v in raw.items()}
    universe, accepted = vals["universe"], vals["accepted"]
    gap_total = None
    if universe is not None and universe <= 0:
        reasons.append(
            "AI Mode enrichment census recorded zero universe fields; "
            "enrichment run is not proven")
    if None not in (universe, accepted, vals["unavailable"],
                    vals["quarantined"], vals["pending"],
                    vals["expired"], vals["rejected"]):
        reconciled = (accepted + vals["unavailable"]
                      + vals["quarantined"] + vals["pending"]
                      + vals["expired"] + vals["rejected"])
        gap_total = universe - accepted
        if reconciled != universe:
            reasons.append(
                "AI Mode enrichment census counts do not reconcile: "
                "accepted+unavailable+quarantined+pending+expired+"
                "rejected (%d) != universe (%d)"
                % (reconciled, universe))
    # Impossible funnel claims refuse; shortfalls are named gaps.
    for lower, upper in (("accepted", "answered"),
                         ("joined", "accepted"),
                         ("consumed", "joined"),
                         ("reader_stamped", "consumed"),
                         ("reader_consumed", "reader_stamped")):
        if vals[lower] is not None and vals[upper] is not None \
                and vals[lower] > vals[upper] \
                and not (lower == "accepted" and vals["answered"] == 0
                         and "answered" not in census):
            reasons.append(
                "AI Mode enrichment %s (%d) exceeds %s (%d); "
                "impossible consumption claim refused"
                % (lower, vals[lower], upper, vals[upper]))
    if gap_total is not None and gap_total > 0:
        named = census.get("named_gap_count")
        if census.get("gaps_named") is not True and named != gap_total:
            reasons.append(
                "AI Mode enrichment census holds %d gap field(s) "
                "without named-gap proof (gaps_named or "
                "named_gap_count); gaps must be named, printed Not "
                "publicly available and weighted zero" % gap_total)
    report["proceed_with_gaps"] = True
    report["gaps"] = {
        "total": gap_total,
        "unavailable": vals["unavailable"],
        "quarantined": vals["quarantined"],
        "pending": vals["pending"],
        "expired": vals["expired"],
        "rejected": vals["rejected"],
        "label": "Not publicly available",
        "weight": 0,
    }
    report["consumed_claim"] = min(
        vals["consumed"] or 0, vals["reader_stamped"] or 0,
        vals["reader_consumed"] or 0) \
        if "reader_consumed" in census else min(
            vals["consumed"] or 0, vals["reader_stamped"] or 0)
    report["pending_zero_claim"] = vals["pending"] == 0
    covered = _fixture_ids_from_census(census)
    _check_owner_job(base, census, board_date, generation_id, reasons,
                     covered)
    missing = [event_id for event_id in required
               if event_id not in covered]
    coverage["covered"] = sorted(covered)
    coverage["missing"] = missing
    if missing:
        reasons.append(
            "AI Mode enrichment coverage is missing acquired fixture(s): "
            "%s" % ", ".join(missing))
    if not required and not covered:
        reasons.append(
            "AI Mode enrichment census is not bound to any acquired "
            "fixture ids")
    report["ready"] = not reasons
    return report


def require_enrichment_ready(run_dir, board_date=None, generation_id=None,
                             acquired_event_ids=None):
    """Raise EnrichmentGateError unless readiness is proven."""
    report = enrichment_readiness(
        run_dir, board_date=board_date, generation_id=generation_id,
        acquired_event_ids=acquired_event_ids)
    if not report["ready"]:
        raise EnrichmentGateError("; ".join(report["reasons"]))
    return report


def _safe_error(value, fallback):
    """Generic safe reason for mint and reload error paths.

    Mint, create_code and reload error text is untrusted. A
    lowercase credential, address or code passes character
    filtering, so filtering is not a safe reason. The raw value
    is dropped whole and only the generic reason for the path
    survives into output or journal. Two internal booker shapes
    are allowlisted by exact prefix because the faithful-drop
    record must name them: the E3 ambiguous mint and the
    invalid share code ambiguity, both minted by our own
    booker code with no credential in the prefix.
    """
    text = str(value or "")
    if re.match(r"^E3 POST ambiguous: (timed out|curl rc=\d+|"
                r"unparseable response)\b", text) or text.startswith(
            "AMBIGUITY: success response carried an invalid "
            "share code"):
        return text[:160]
    return fallback


def is_mapped_entry(entry):
    """True when the row or any of its legs came from mapped
    Arbiter finals rather than a native chosen population."""
    if type(entry) is not dict:
        return False
    provenance = entry.get("chance_provenance")
    if type(provenance) is str and \
            provenance.startswith(MAPPED_PROVENANCE_PREFIX):
        return True
    legs = entry.get("legs")
    if type(legs) in (list, tuple):
        for leg in legs:
            if type(leg) is not dict:
                continue
            provenance = leg.get("chance_provenance")
            if type(provenance) is str and \
                    provenance.startswith(MAPPED_PROVENANCE_PREFIX):
                return True
    return False


def to_booking_leg(leg):
    """Exact bound leg for the existing booker seam.

    Uses the resolver's own journal identity reader, so the leg
    handed to the booker carries the same eventId, market,
    specifier, outcome and odds the journal hash binds. Analysis
    stamps (provenance, story chance, confidence) are dropped.
    """
    checked = native_booking.journal_leg(leg)
    mid = leg.get("market_id")
    if mid is None or mid == "":
        mid = leg.get("mid")
    booking_leg = {
        "eventId": checked["eventId"],
        "fixture": (leg.get("fixture")
                    if type(leg.get("fixture")) is str else ""),
        "home": checked["home"],
        "away": checked["away"],
        "market": checked["market"],
        "specifier": checked["specifier"],
        "outcome": checked["outcome"],
        "odds": checked["odds"],
        "market_id": (str(mid) if type(mid) in (str, int) else ""),
    }
    kickoff = leg.get("kickoff_wat")
    if kickoff is None:
        kickoff = leg.get("ko")
    if kickoff is not None and type(kickoff) in (str, int, float):
        booking_leg["kickoff_wat"] = kickoff
    family = leg.get("market_family")
    if family is None:
        family = leg.get("family")
    if family is not None and type(family) is str:
        booking_leg["market_family"] = family
    league = leg.get("league")
    if league is not None and type(league) is str:
        booking_leg["league"] = league
    return booking_leg


def _first_field(record, keys):
    for key in keys:
        value = record.get(key)
        if value is not None:
            return value
    return None


def _finite_odds(value):
    if value is None or type(value) is bool:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def normalise_reload_legs(payload):
    """(legs, error) normalised from a reload payload.

    Accepts the raw share-read response (bizCode 10000, data.ticket
    selections and data.outcomes) or a record carrying "legs".
    Each normalised leg carries eventId, market, specifier, outcome
    and odds in the shape the landed reload check reads. An
    unresolved selection stays in the list with None fields so the
    reload proof refuses it by name; nothing is silently dropped.
    """
    if type(payload) is not dict:
        return [], "reload payload is not a record"
    if "bizCode" in payload:
        biz = payload.get("bizCode")
        if type(biz) is bool or biz != 10000:
            return [], ("share_read_failed (bizCode=%s)"
                        % booking_journal.safe_biz_code(payload))
    data = payload.get("data")
    if type(data) is dict and type(data.get("ticket")) is dict:
        raw = data["ticket"].get("selections")
        raw = raw if type(raw) is list else []
        outcomes_by_eid = {}
        outcomes = data.get("outcomes")
        for outcome in outcomes if type(outcomes) is list else []:
            if type(outcome) is dict and outcome.get("eventId"):
                outcomes_by_eid[str(outcome["eventId"])] = outcome
        legs = []
        for sel in raw:
            if type(sel) is not dict:
                continue
            sel_spec = sel.get("specifier")
            row = {
                "eventId": str(sel.get("eventId") or ""),
                "market": None,
                "outcome": None,
                "odds": None,
                "specifier": sel_spec,
            }
            event = outcomes_by_eid.get(row["eventId"])
            if type(event) is dict:
                markets = event.get("markets")
                for market in markets if type(markets) is list else []:
                    if type(market) is not dict:
                        continue
                    mid = sel.get("marketId", sel.get("market_id"))
                    if str(market.get("id")) != str(mid):
                        continue
                    spec = market.get("specifier")
                    if spec is not None and sel_spec is not None \
                            and str(spec) != str(sel_spec):
                        continue
                    oid = sel.get("outcomeId", sel.get("outcome_id"))
                    market_outcomes = market.get("outcomes")
                    for outcome in market_outcomes \
                            if type(market_outcomes) is list else []:
                        if type(outcome) is not dict:
                            continue
                        if str(outcome.get("id")) == str(oid):
                            row["market"] = (
                                market.get("name")
                                or market.get("desc")
                                or market.get("marketName"))
                            row["outcome"] = outcome.get("desc")
                            row["specifier"] = (
                                sel_spec if sel_spec is not None
                                else spec)
                            row["odds"] = _finite_odds(
                                outcome.get("odds"))
                            break
                    if row["market"] is not None:
                        break
            legs.append(row)
        return legs, None
    raw = payload.get("legs")
    if type(raw) is not list:
        return [], "reload payload carries no legs"
    legs = []
    for sel in raw:
        if type(sel) is not dict:
            continue
        market = _first_field(sel, (
            "_market_name", "bound_market", "market", "marketName",
            "market_name"))
        outcome = _first_field(sel, (
            "_outcome_desc", "bound_outcome", "outcome",
            "outcomeDesc", "outcome_desc"))
        specifier = sel.get("specifier")
        if specifier is None:
            specifier = sel.get("bound_specifier", "")
        odds = None
        for key in ("_odds", "odds", "bound_odds"):
            odds = _finite_odds(sel.get(key))
            if odds is not None:
                break
        legs.append({
            "eventId": str(sel.get("eventId") or ""),
            "market": market,
            "outcome": outcome,
            "specifier": "" if specifier is None else str(specifier),
            "odds": odds,
        })
    return legs, None


def make_booker_mint(bind, create_code=None):
    """Build the production mint seam around the existing booker.

    bind(leg) returns a selection record (or a tuple whose first
    item is one). A refused leg raises BindRefused by name before
    create_code runs, so a partial slip is never minted and a leg
    is never silently dropped. A bind that raises is converted to
    the same named refusal with a generic safe reason, because no
    mint request ran and the leg set stays retryable. Raw bind
    text never prints: only allowlisted internal codes survive a
    tuple refusal. create_code exceptions are not converted: a
    code may exist, so they stay ambiguous in the caller.
    create_code defaults to the existing book_slips_api.create_code
    at call time. Seam shapes are checked at build time, before
    any intent is journaled.
    """
    if not callable(bind):
        raise ValueError("bind seam is not callable; nothing minted")
    if create_code is not None and not callable(create_code):
        raise ValueError(
            "create_code seam is not callable; nothing minted")

    def mint(bound_legs, category):
        creator = create_code
        if creator is None:
            import book_slips_api as _booker
            creator = _booker.create_code
        selections = []
        for bound in bound_legs:
            try:
                result = bind(bound)
            except BindRefused:
                raise
            except Exception:  # noqa: BLE001
                raise BindRefused(
                    "booker bind raised for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(category),
                        GENERIC_BIND_REASON)) from None
            if type(result) is tuple:
                selection = result[0] if result else None
                reason = result[1] if len(result) > 1 else None
            else:
                selection, reason = result, None
            if type(selection) is not dict or not selection:
                raise BindRefused(
                    "booker bind refused a leg for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(category),
                        _safe_bind_code(reason)))
            selections.append(selection)
        result = creator(selections)
        if type(result) is tuple:
            code_info = result[0] if result else None
        else:
            code_info = result
        if type(code_info) is not dict or not code_info.get("code"):
            detail = None
            resp = result[1] if type(result) is tuple \
                and len(result) > 1 else None
            if type(resp) is dict:
                biz = resp.get("bizCode")
                if type(biz) is int:
                    detail = ("E3 mint returned no code "
                              "(bizCode %d)" % biz)
            return {"code": None, "loadUrl": None,
                    "error": detail}
        return {"code": code_info.get("code"),
                "loadUrl": code_info.get("loadUrl")}
    return mint


def make_booker_reload(share_read=None):
    """Build the production reload seam around the existing
    read-only share-read call."""
    if share_read is not None and not callable(share_read):
        raise ValueError(
            "share_read seam is not callable; nothing minted")

    def reload(code):
        reader = share_read
        if reader is None:
            import book_slips_api as _booker
            reader = _booker._share_read
        return reader(code)
    return reload


def journal_digest(journal_path):
    """SHA-256 of the journal bytes, or None when absent."""
    if not os.path.exists(journal_path):
        return None
    with open(journal_path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _entry_name(entry, kind):
    if isinstance(kind, str) and kind in DISPLAY:
        return DISPLAY[kind]
    if type(entry) is dict:
        name = entry.get("name")
        if isinstance(name, str) and name.strip():
            return name
    return kind if isinstance(kind, str) and kind else "unknown"


def _leg_count(entry):
    legs = entry.get("legs") if type(entry) is dict else None
    return len(legs) if type(legs) in (list, tuple) else 0


def _record_hashes(entry, hash_category):
    """Leg identity hashes for a codeless journal record.

    The hash is what lets a later run scan the whole journal for
    the same leg set under another category before minting.
    Unreadable legs carry no hash and claim nothing.
    """
    legs = entry.get("legs") if type(entry) is dict else None
    if type(legs) not in (list, tuple) or not legs:
        return {}
    try:
        checked = [native_booking.journal_leg(leg) for leg in legs]
        return {
            "leg_identity_hash": booking_journal.leg_identity_hash(
                checked, hash_category),
            "leg_set_hash": booking_journal.leg_set_hash(
                checked, hash_category),
        }
    except Exception:  # noqa: BLE001
        return {}


def _codeless_record(entry, kind, now, status, message,
                     hash_category, retryable, note=None):
    count = _leg_count(entry)
    record = {
        **_record_hashes(entry, hash_category),
        "retryable": retryable,
        "status": status,
        "code": None,
        "loadUrl": None,
        "booked": 0,
        "totalOdds": None,
        "requested": count,
        "requested_legs": count,
        "category": kind,
        "name": _entry_name(entry, kind),
        "display_name": _entry_name(entry, kind),
        "error": message,
        "verified": False,
        "superseded": [],
        "booked_at_utc": now,
    }
    if note:
        record["note"] = note
    return record


def _intent_record(entry, kind, now, hash_category=None):
    return _codeless_record(
        entry, kind, now, "intent",
        "intent journaled before mint; mint outcome unknown",
        hash_category, False,
        note="intent journaled before mint; never re-minted "
             "beside it")


def _ambiguous_record(entry, kind, message, now,
                      hash_category=None):
    return _codeless_record(
        entry, kind, now, "ambiguous", message,
        hash_category, False,
        note="mint outcome unknown; never retried without "
             "Peter's decision")


def _failed_record(entry, kind, message, now, hash_category=None):
    # A sound failed record proves no code was minted: bind
    # refusal happens before mint and a failed mint returns no
    # code. Retry is lawful and must not be trapped as ambiguous.
    return _codeless_record(
        entry, kind, now, "failed", message,
        hash_category, True)


def _journal_set_scan(slips, own_kind, raw_legs):
    """Same leg set journaled under another category, or None.

    Hash bases differ by writer: native records bind the hash to
    their category, GOAT records use no category. A record
    matches when its leg_set_hash equals the set hash on any of
    those bases. Returns (kind, checked_record) for a booked
    code or an intent, ambiguous or pending record, which must
    never get a duplicate mint beside it. Sound failed records
    prove no code and do not block. A corrupt record whose hash
    matches blocks too, named by its kind.
    """
    try:
        checked_legs = [native_booking.journal_leg(leg)
                        for leg in raw_legs or []]
    except Exception:  # noqa: BLE001
        return None
    if not checked_legs or type(slips) is not dict:
        return None
    shared = booking_journal.leg_set_hash(checked_legs, None)
    for other_kind, record in slips.items():
        if other_kind == own_kind or type(record) is not dict:
            continue
        recorded = record.get("leg_set_hash")
        if type(recorded) is not str:
            continue
        bases = {shared}
        for basis in (other_kind, record.get("category")):
            if type(basis) is str and basis:
                bases.add(booking_journal.leg_set_hash(
                    checked_legs, basis))
        if recorded not in bases:
            continue
        try:
            checked = booking_journal.validate_journal_entry(
                other_kind, dict(record))
        except Exception:  # noqa: BLE001
            return other_kind, {"status": "corrupt", "code": None}
        if checked.get("code"):
            return other_kind, checked
        if checked.get("status") in (
                "intent", "ambiguous", "pending"):
            return other_kind, checked
    return None


def _write_journal(path, journal):
    # A pure journal skip rewrites nothing: when the record on
    # disk already equals the journal in hand, leave the file
    # byte for byte untouched.
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                if booking_journal.strict_json_load(fh) == journal:
                    return
        except Exception:  # noqa: BLE001
            pass
    booking_journal.atomic_write_json(path, journal)


def _load_journal(path):
    if os.path.exists(path):
        try:
            journal = booking_journal.load_journal_file(path)
        except Exception:  # noqa: BLE001
            # Legacy journal written by an older booker: strict
            # validation refuses the whole file and would orphan
            # recorded codes. Load the raw record and judge each
            # entry in the booking loop; corrupt entries are
            # held by name there, never re-minted beside.
            with open(path, encoding="utf-8") as fh:
                journal = booking_journal.strict_json_load(fh)
            slips_doc = journal.get("slips") \
                if type(journal) is dict else None
            booking_journal.validate_tombstones(journal)
            if type(slips_doc) is not dict or not all(
                    type(record) is dict
                    and type(record.get("code")) is str
                    and record.get("code")
                    and type(record.get("booked")) is int
                    for record in slips_doc.values()):
                raise ValueError("booking journal corrupt")
        if type(journal) is not dict \
                or type(journal.get("slips")) is not dict:
            raise ValueError("booking journal corrupt")
        return journal
    return {"slips": {}}


def _mapped_row(entry):
    kind = entry.get("category") if type(entry) is dict else None
    known = kind if type(kind) is str and kind in DISPLAY else None
    count = _leg_count(entry)
    return {
        "category": known,
        "name": DISPLAY.get(known),
        "state": "held",
        "decision": "awaiting_a7",
        "bookable": False,
        "reason": A7_REASON,
        "code": None,
        "sportybet_link": None,
        "loadUrl": None,
        "bookmaker": None,
        "legs": count,
        "leg_identities": [],
        "reload_verified": False,
        "reload_drift": [],
        "alias_of": None,
    }


def _output_row(entry, resolved_row, journal, reload_errors,
                mint_outcomes=None):
    row = dict(resolved_row)
    state = row.get("state")
    row["loadUrl"] = row.get("sportybet_link")
    row["bookable"] = False
    decision = state
    if state == "booked_verified":
        decision = "booked"
    elif state == "booked_unverified":
        code = row.get("code")
        why = reload_errors.get(code) or row.get("reason")
        decision = "reload_failed"
        row.update(
            code=None, sportybet_link=None, loadUrl=None,
            bookmaker=None, reload_verified=False,
            reason="minted code journaled but reload identity proof "
                   "failed: %s; no code or link printed" % why)
    elif state == "alias":
        if not row.get("reload_verified"):
            row.update(
                code=None, sportybet_link=None, loadUrl=None,
                bookmaker=None, reload_verified=False,
                reason="identical leg set to %s; canonical code not "
                       "reload verified, no code or link printed"
                       % row.get("alias_of"))
    elif state == "ready_to_book":
        kind = row.get("category")
        if type(kind) is str and mint_outcomes \
                and kind in mint_outcomes:
            # This run minted and failed soundly: the resolver
            # rightly calls the failed record retryable, and the
            # row names this run outcome, never bookable.
            decision = mint_outcomes[kind]
            slips = journal.get("slips") \
                if type(journal) is dict else None
            record = slips.get(kind) \
                if type(slips) is dict else None
            if type(record) is dict and record.get("error"):
                row["reason"] = record["error"]
        else:
            row["bookable"] = True
    elif state == "print_only":
        if row.get("category") == "TOP39_PRICE_ONLY":
            decision = "benchmark"
    elif state == "held":
        kind = row.get("category")
        slips = journal.get("slips") if type(journal) is dict else None
        record = (slips.get(kind)
                  if type(kind) is str and type(slips) is dict
                  else None)
        if type(kind) is str and mint_outcomes \
                and kind in mint_outcomes:
            decision = mint_outcomes[kind]
            if type(record) is dict and record.get("error"):
                row["reason"] = record["error"]
        elif type(record) is dict and not record.get("code"):
            status = record.get("status")
            if status in ("ambiguous", "intent", "pending"):
                decision = "blocked_ambiguous"
                row["reason"] = (
                    "journal holds an %s entry for this category; "
                    "never retried without Peter's decision" % status)
            elif status in ("failed", "not_booked"):
                decision = "failed_retryable"
                row["reason"] = (
                    "journal holds a sound failed entry for this "
                    "category; no code was minted, retryable")
    row["decision"] = decision
    row["retryable"] = decision in (
        "bind_refused", "mint_failed", "failed_retryable")
    if decision not in ("booked", "alias"):
        row.update(code=None, sportybet_link=None, loadUrl=None,
                   bookmaker=None, reload_verified=False,
                   reload_drift=[])
    return row


def book_native_entries(entries, journal_path, mint, reload=None,
                        generation_id=None, clock=None,
                        journal_lock_held=False):
    """Book every eligible Oracle native entry exact, once.

    mint(bound_legs, category) returns {"code", "loadUrl"} or
    None (or raises when the mint outcome is ambiguous; BindRefused
    means the booker refused before any mint). reload(code) returns
    a raw share-read response or a record carrying "legs". The
    journal is locked and read strictly before any mint; an intent
    record is written atomically before each mint. Returns rows in
    entry order plus named counts, minted and verified totals.
    Seam shapes are checked before the journal is touched, so a
    missing mint seam never journals an intent or an ambiguous
    record. A sound failed journal record is retryable.
    """
    if not callable(mint):
        raise ValueError("mint seam is not callable; nothing minted")
    if reload is not None and not callable(reload):
        raise ValueError(
            "reload seam is not callable; nothing minted")
    if type(entries) not in (list, tuple):
        entries = [entries] if entries is not None else []
    now = clock or _now_utc
    mapped_flags = [
        type(entry) is dict and is_mapped_entry(entry)
        for entry in entries]
    normal_indices = []
    normal_entries = []
    for index, entry in enumerate(entries):
        if mapped_flags[index]:
            continue
        normal_indices.append(index)
        normal_entries.append(entry)
    max_entries = native_booking.MAX_NATIVE_ENTRIES
    minted = 0
    mint_outcomes = {}
    scan_overrides = {}
    lock_fh = None if journal_lock_held else \
        booking_journal.acquire_journal_lock(journal_path)
    try:
        journal = _load_journal(journal_path)
        slips = journal.setdefault("slips", {})
        initial = native_booking.resolve_native_booking(
            normal_entries, journal, reload_legs=None,
            generation_id=generation_id)
        for index in range(min(len(normal_entries), max_entries)):
            entry = normal_entries[index]
            if index >= len(initial):
                break
            row = initial[index]
            if row.get("state") != "ready_to_book":
                continue
            kind = entry.get("category")
            scan = _journal_set_scan(
                slips, kind, entry.get("legs"))
            if scan is not None:
                # Same leg set already journaled under another
                # category: alias to its code or hold beside its
                # intent, never mint a duplicate.
                scan_overrides[index] = scan
                continue
            try:
                intent = _intent_record(
                    entry, kind, now(), hash_category=kind)
                booking_journal.validate_journal_entry(kind, intent)
                slips[kind] = intent
                _write_journal(journal_path, journal)
            except Exception:
                raise
            try:
                code_info = mint(
                    [to_booking_leg(leg)
                     for leg in entry.get("legs") or []],
                    kind)
            except BindRefused as exc:
                message = (
                    "booker bind refused for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(kind),
                        _safe_bind_code(str(exc))))
                record = _failed_record(
                    entry, kind, message, now(), hash_category=kind)
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                mint_outcomes[kind] = "bind_refused"
                continue
            except Exception as exc:  # noqa: BLE001
                message = _safe_error(
                    exc, "mint raised; outcome unknown")
                record = _ambiguous_record(
                    entry, kind, message, now(), hash_category=kind)
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                mint_outcomes[kind] = "mint_ambiguous"
                continue
            code = (code_info.get("code")
                    if type(code_info) is dict else None)
            if type(code) is not str or not code:
                message = _safe_error(
                    (code_info.get("error")
                     if type(code_info) is dict else None),
                    "mint returned no code")
                record = _failed_record(
                    entry, kind, message, now(), hash_category=kind)
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                mint_outcomes[kind] = "mint_failed"
                continue
            try:
                record = native_booking.journal_record_for(
                    entry, code, reload_verified=False)
                load_url = booking_links.load_url(
                    code, code_info.get("loadUrl"))
                record["loadUrl"] = load_url
                record["error"] = "reload verification pending"
                booking_journal.validate_journal_entry(kind, record)
            except (ValueError, TypeError):
                message = _safe_error(
                    None,
                    "minted code refused; a code may exist "
                    "server-side, never retried")
                record = _ambiguous_record(
                    entry, kind, message, now(), hash_category=kind)
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                mint_outcomes[kind] = "mint_ambiguous"
                continue
            slips[kind] = record
            _write_journal(journal_path, journal)
            minted += 1
        # Reload proof for every journaled code this run claims.
        codes = []
        seen_codes = set()
        for entry in normal_entries[:max_entries]:
            if type(entry) is not dict:
                continue
            kind = entry.get("category")
            record = slips.get(kind) if type(kind) is str else None
            if type(record) is not dict:
                continue
            code = record.get("code")
            if type(code) is str and code and code not in seen_codes:
                seen_codes.add(code)
                codes.append(code)
        for _other, checked in scan_overrides.values():
            code = checked.get("code")
            if type(code) is str and code and code not in seen_codes:
                seen_codes.add(code)
                codes.append(code)
        reload_legs = {}
        reload_errors = {}
        for code in codes:
            if reload is None:
                reload_errors[code] = "reload verification not run"
                continue
            try:
                payload = reload(code)
            except Exception as exc:  # noqa: BLE001
                payload = {"error": "reload call failed"}
            legs, error = normalise_reload_legs(payload)
            if error is None and type(payload) is dict \
                    and payload.get("error") and not legs:
                error = _safe_error(
                    payload.get("error"),
                    "reload call failed")
            if error is not None:
                reload_errors[code] = error
            else:
                reload_legs[code] = legs
        final = native_booking.resolve_native_booking(
            normal_entries, journal, reload_legs=reload_legs,
            generation_id=generation_id)
        # Record the reload proof on each journaled code.
        changed = False
        for index in range(min(len(normal_entries), max_entries)):
            entry = normal_entries[index]
            if type(entry) is not dict or index >= len(final):
                continue
            kind = entry.get("category")
            record = slips.get(kind) if type(kind) is str else None
            row = final[index]
            if type(record) is not dict:
                continue
            code = record.get("code")
            if type(code) is not str or not code:
                continue
            if row.get("state") not in (
                    "booked_verified", "booked_unverified"):
                continue
            verified = row.get("state") == "booked_verified"
            why = row.get("reason")
            if not verified and code in reload_errors:
                why = reload_errors[code]
            error = None if verified else why
            detail = {
                "ok": verified,
                "mismatch": None if verified else why,
                "reload_legs": len(reload_legs.get(code, [])),
                "drift": list(row.get("reload_drift") or []),
            }
            if record.get("verified") != verified \
                    or record.get("error") != error \
                    or record.get("reload") != detail:
                record["verified"] = verified
                record["error"] = error
                record["reload"] = detail
                changed = True
        if changed:
            _write_journal(journal_path, journal)
    finally:
        if lock_fh is not None:
            lock_fh.close()
    rows = [None] * len(entries)
    for index in range(min(len(normal_entries), max_entries)):
        original = normal_indices[index]
        if index in scan_overrides:
            other, checked = scan_overrides[index]
            entry = normal_entries[index]
            kind = entry.get("category")
            code = checked.get("code")
            if type(code) is str and code:
                if code in reload_errors:
                    verified, why, drift = (
                        False, reload_errors[code], [])
                else:
                    verified, why, drift = _goat_reload_check(
                        entry.get("legs") or [], code,
                        reload_legs.get(code))
                rows[original] = _goat_row(
                    kind, DISPLAY.get(kind, kind), "alias",
                    "identical leg set to %s; one code, not booked "
                    "separately" % other if verified else
                    "identical leg set to %s; canonical code not "
                    "reload verified, no code or link printed"
                    % other,
                    code=code, verified=verified, drift=drift,
                    alias_of=other, legs=_leg_count(entry))
            else:
                rows[original] = _goat_row(
                    kind, DISPLAY.get(kind, kind),
                    "blocked_ambiguous",
                    "identical leg set has a journal entry under "
                    "%s with no code; never mints beside it" % other,
                    legs=_leg_count(entry))
            continue
        rows[original] = _output_row(
            normal_entries[index], final[index], journal,
            reload_errors, mint_outcomes)
    for index, flag in enumerate(mapped_flags):
        if flag:
            rows[index] = _mapped_row(entries[index])
    excess = len(normal_entries) - max_entries
    if excess > 0 and len(final) > max_entries:
        rows.append(_output_row(
            {}, final[max_entries], journal, reload_errors,
            mint_outcomes))
    counts = {}
    for row in rows:
        counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    return {
        "generation_id": generation_id,
        "journal_path": journal_path,
        "rows": rows,
        "counts": counts,
        "minted": minted,
        "verified": counts.get("booked", 0),
    }


def _goat_journal_legs(entry):
    """Booked legs and combined odds, checked by the native rules.

    Reuses the Oracle native leg checks whole: leg cap, simulated
    fixture ban, banned direction, duplicate leg identity and
    finite combined odds. A GOAT leg gets no weaker check than a
    native leg.
    """
    checked = native_booking._checked_legs(entry)
    if not checked:
        raise ValueError("empty GOAT category never books")
    booked = [to_booking_leg(item) for item in entry.get("legs")]
    combined = native_booking._combined_odds(checked)
    return booked, combined


def _shared_set_hash(raw_legs):
    try:
        journal_legs = [native_booking.journal_leg(row)
                        for row in raw_legs or []]
    except Exception:  # noqa: BLE001
        return None
    if not journal_legs:
        return None
    try:
        return booking_journal.leg_set_hash(journal_legs, None)
    except Exception:  # noqa: BLE001
        return None


def _goat_record_for(entry, kind, booked_legs, combined, code, now):
    code = booking_links.validate_share_code(code)
    journal_legs = [native_booking.journal_leg(row)
                    for row in booked_legs]
    return {
        "category": kind,
        "name": _entry_name(entry, kind),
        "display_name": _entry_name(entry, kind),
        "status": "booked",
        "verified": False,
        "code": code,
        "loadUrl": booking_links.load_url(code),
        "booked": len(journal_legs),
        "requested": len(journal_legs),
        "totalOdds": round(combined, 4),
        "leg_identity_hash": booking_journal.leg_identity_hash(
            journal_legs, None),
        "leg_set_hash": booking_journal.leg_set_hash(journal_legs, None),
        "error": "reload verification pending",
        "superseded": [],
        "booked_at_utc": now,
    }


def _goat_reload_check(booked_legs, code, supplied):
    if supplied is None:
        return False, "reload proof missing for the journal code", []
    if not isinstance(supplied, (list, tuple)):
        return False, "reload legs are not a list", []
    if len(supplied) > native_booking.MAX_NATIVE_LEGS:
        return False, ("reload legs carry more than %d legs; reload "
                       "proof refused" % native_booking.MAX_NATIVE_LEGS), []
    try:
        reloaded = [native_booking.journal_leg(row) for row in supplied]
        expected = [native_booking.journal_leg(row)
                    for row in booked_legs]
    except ValueError:
        return False, "reload legs unreadable", []
    except Exception:  # noqa: BLE001
        return False, "reload legs unreadable", []
    if len(reloaded) != len(expected) or \
            booking_journal.leg_set_hash(reloaded, None) != \
            booking_journal.leg_set_hash(expected, None):
        return False, ("reload leg set does not match the journal leg "
                       "identity exactly"), []

    def ident(leg):
        return (leg["eventId"],
                booking_links.canonical_market_name(
                    leg["market"], specifier=leg["specifier"],
                    home=leg["home"], away=leg["away"]),
                leg["specifier"], leg["outcome"])

    by_identity = {ident(leg): leg for leg in reloaded}
    drift = []
    for leg in expected:
        live = by_identity.get(ident(leg))
        if live and live["odds"] != leg["odds"]:
            drift.append({
                "eventId": leg["eventId"],
                "analysed_odds": leg["odds"],
                "reload_odds": live["odds"],
            })
    return True, "reload leg set matches journal identity exactly", drift


def _goat_row(kind, name, decision, reason, code=None, verified=False,
              drift=None, alias_of=None, legs=0, journaled=False):
    # A journaled code was already recorded by an earlier
    # booking; surfacing it in the log is not a new claim, so
    # it shows even when reload verification is not proven.
    exposed = bool(code) and decision in ("booked", "alias") and (
        verified or journaled)
    link = booking_links.load_url(code) if exposed else None
    return {
        "category": kind,
        "name": name,
        "state": decision,
        "decision": decision,
        "bookable": False,
        "reason": reason,
        "code": code if exposed else None,
        "loadUrl": link,
        "sportybet_link": link,
        "bookmaker": booking_links.BOOKMAKER if exposed else None,
        "legs": legs,
        "leg_identities": [],
        "alias_of": alias_of,
        "reload_verified": bool(verified) if decision in (
            "booked", "alias") else False,
        "reload_drift": list(drift or []) if decision in (
            "booked", "alias") else [],
        "retryable": decision in (
            "bind_refused", "mint_failed", "failed_retryable"),
    }


def _book_goat_entries(entries, journal_path, mint, reload=None,
                       generation_id=None, clock=None,
                       native_canonical=None,
                       journal_lock_held=False):
    """Book GOAT entries once per distinct leg set with reload proof.

    Seam shapes are checked before the journal is touched. A
    sound failed journal record is retryable. Before any mint
    the whole journal is scanned for the same leg set under
    another category.
    """
    if not callable(mint):
        raise ValueError("mint seam is not callable; nothing minted")
    if reload is not None and not callable(reload):
        raise ValueError(
            "reload seam is not callable; nothing minted")
    if not isinstance(entries, (list, tuple)):
        entries = [entries] if entries is not None else []
    now = clock or _now_utc
    canonical = dict(native_canonical or {})
    lock_fh = None if journal_lock_held else \
        booking_journal.acquire_journal_lock(journal_path)
    rows = [None] * len(entries)
    try:
        journal = _load_journal(journal_path)
        slips = journal.setdefault("slips", {})
        pending = []
        alias_pending = []
        minted = 0
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                rows[index] = _goat_row(
                    None, None, "held",
                    "GOAT entry is not a record; held, never booked")
                continue
            kind = entry.get("category")
            name = _entry_name(entry, kind)
            if not isinstance(kind, str) or not kind.strip():
                rows[index] = _goat_row(
                    None, name, "held",
                    "GOAT category is not text; held, never booked")
                continue
            try:
                booked_legs, combined = _goat_journal_legs(entry)
            except ValueError as exc:
                rows[index] = _goat_row(
                    kind, name, "held",
                    native_booking._safe_reason(
                        str(exc).replace("native leg", "GOAT leg")
                        .replace("native category", "GOAT category")
                        .replace("native legs", "GOAT legs"),
                        "GOAT legs unreadable; held, never booked"),
                    legs=_leg_count(entry))
                continue
            except Exception:  # noqa: BLE001
                rows[index] = _goat_row(
                    kind, name, "held",
                    "GOAT legs unreadable; held, never booked",
                    legs=_leg_count(entry))
                continue
            shared_hash = _shared_set_hash(booked_legs)
            count = len(booked_legs)
            record = slips.get(kind)
            if record is None and name != kind:
                # Journal guard matches either name form: older
                # bookers keyed by display name, this caller by
                # category. Either record blocks a duplicate.
                record = slips.get(name)
            if type(record) is dict and record.get("code") \
                    and record.get("leg_set_hash") is None \
                    and type(record.get("code")) is str:
                # Legacy journal record, code recorded by an
                # older booker with no leg identity hash: trust
                # the recorded code only when its shape and
                # status are sound, never re-mint beside it,
                # verified stays false without hash proof. Seed
                # canonical so an identical twin aliases this
                # code instead of minting a second one.
                try:
                    booking_links.validate_share_code(record["code"])
                    _sound = record.get("status") in (
                        None, "", "booked")
                except Exception:  # noqa: BLE001
                    _sound = False
                if not _sound:
                    rows[index] = _goat_row(
                        kind, name, "held",
                        "journal entry corrupt, booking blocked",
                        legs=count)
                    continue
                canonical.setdefault(shared_hash, {
                    "source": "goat", "category": kind,
                    "journal_code": record["code"]})
                rows[index] = _goat_row(
                    kind, name, "booked",
                    "already journaled; recorded code kept",
                    code=record["code"],
                    legs=record.get("booked") or count,
                    verified=False, journaled=True)
                continue
            if record is not None:
                try:
                    checked = booking_journal.validate_journal_entry(
                        kind, dict(record) if isinstance(record, dict)
                        else record)
                except Exception:  # noqa: BLE001
                    rows[index] = _goat_row(
                        kind, name, "held",
                        "journal entry corrupt, booking blocked",
                        legs=count)
                    continue
                code = checked.get("code")
                if not code:
                    status = checked.get("status")
                    if status in ("failed", "not_booked"):
                        # Sound failed record: no code was minted,
                        # retry is lawful. Fall through to the
                        # canonical, journal scan and mint path.
                        pass
                    else:
                        if status in (
                                "ambiguous", "intent", "pending"):
                            decision = "blocked_ambiguous"
                            reason = (
                                "journal holds an %s entry for this "
                                "category; never retried without "
                                "Peter's decision" % status)
                        else:
                            decision = "held"
                            reason = (
                                "journal entry carries no code; "
                                "never re-minted beside it")
                        rows[index] = _goat_row(
                            kind, name, decision, reason, legs=count)
                        continue
                if code:
                    if (checked.get("leg_set_hash") is not None
                            and checked.get("leg_set_hash")
                            != shared_hash) \
                            or checked.get("booked") not in (
                                None, count) \
                            or checked.get("requested") not in (
                                None, count):
                        rows[index] = _goat_row(
                            kind, name, "held",
                            "journal leg identity does not match the "
                            "current legs; code not claimed",
                            legs=count)
                        continue
                    canonical.setdefault(shared_hash, {
                        "source": "goat", "category": kind,
                        "journal_code": code})
                    pending.append({
                        "index": index, "entry": entry, "kind": kind,
                        "name": name, "booked_legs": booked_legs,
                        "code": code, "count": count})
                    continue
            target = canonical.get(shared_hash)
            if target is not None:
                if not target.get("journal_code"):
                    rows[index] = _goat_row(
                        kind, name, "blocked_ambiguous",
                        "identical leg set has a journal entry under %s "
                        "with no code; never mints beside it"
                        % target.get("category"), legs=count)
                else:
                    alias_pending.append({
                        "index": index, "kind": kind, "name": name,
                        "target": target, "count": count,
                        "booked_legs": booked_legs})
                continue
            scan = _journal_set_scan(
                slips, kind, entry.get("legs"))
            if scan is not None:
                other, checked = scan
                scan_code = checked.get("code")
                if type(scan_code) is str and scan_code:
                    alias_pending.append({
                        "index": index, "kind": kind, "name": name,
                        "target": {
                            "source": "journal", "category": other,
                            "journal_code": scan_code,
                            "code": scan_code},
                        "count": count,
                        "booked_legs": booked_legs})
                else:
                    rows[index] = _goat_row(
                        kind, name, "blocked_ambiguous",
                        "identical leg set has a journal entry under "
                        "%s with no code; never mints beside it"
                        % other, legs=count)
                continue
            # Intent journaled atomically before the mint call.
            intent = _intent_record(entry, kind, now())
            booking_journal.validate_journal_entry(kind, intent)
            slips[kind] = intent
            _write_journal(journal_path, journal)
            try:
                code_info = mint(booked_legs, kind)
            except BindRefused as exc:
                message = (
                    "booker bind refused for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(kind),
                        _safe_bind_code(str(exc))))
                record = _failed_record(entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                rows[index] = _goat_row(
                    kind, name, "bind_refused", message, legs=count)
                continue
            except Exception as exc:  # noqa: BLE001
                message = _safe_error(exc, "mint raised; outcome unknown")
                record = _ambiguous_record(entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                rows[index] = _goat_row(
                    kind, name, "mint_ambiguous", message, legs=count)
                continue
            code = (code_info.get("code")
                    if isinstance(code_info, dict) else None)
            if not isinstance(code, str) or not code:
                _detail = (code_info.get("error")
                           if isinstance(code_info, dict) else None)
                message = _detail if type(_detail) is str and \
                    _detail.startswith(
                        "E3 mint returned no code (bizCode ") \
                    else "mint returned no code"
                record = _failed_record(entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                rows[index] = _goat_row(
                    kind, name, "mint_failed", message, legs=count)
                continue
            try:
                record = _goat_record_for(
                    entry, kind, booked_legs, combined, code, now())
                booking_journal.validate_journal_entry(kind, record)
            except (ValueError, TypeError):
                message = _safe_error(
                    None,
                    "minted code refused; a code may exist server-side, "
                    "never retried")
                record = _ambiguous_record(entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                _write_journal(journal_path, journal)
                rows[index] = _goat_row(
                    kind, name, "mint_ambiguous", message, legs=count)
                continue
            slips[kind] = record
            _write_journal(journal_path, journal)
            minted += 1
            canonical[shared_hash] = {
                "source": "goat", "category": kind,
                "journal_code": record["code"]}
            pending.append({
                "index": index, "entry": entry, "kind": kind,
                "name": name, "booked_legs": booked_legs,
                "code": record["code"], "count": count})
        # Reload proof for every journaled code this run claims.
        codes = []
        seen = set()
        for item in pending:
            if item["code"] not in seen:
                seen.add(item["code"])
                codes.append(item["code"])
        for item in alias_pending:
            alias_code = item["target"].get("journal_code")
            if alias_code and alias_code not in seen:
                seen.add(alias_code)
                codes.append(alias_code)
        reload_legs = {}
        reload_errors = {}
        for code in codes:
            if reload is None:
                reload_errors[code] = "reload verification not run"
                continue
            try:
                payload = reload(code)
            except Exception as exc:  # noqa: BLE001
                payload = {"error": "reload call failed"}
            legs, error = normalise_reload_legs(payload)
            if error is None and isinstance(payload, dict) \
                    and payload.get("error") and not legs:
                error = _safe_error(payload.get("error"),
                                    "reload call failed")
            if error is not None:
                reload_errors[code] = error
            else:
                reload_legs[code] = legs
        go_details = {}
        changed = False
        for item in pending:
            index = item["index"]
            kind = item["kind"]
            code = item["code"]
            record = slips.get(kind)
            if record is None and name != kind:
                # Journal guard matches either name form: older
                # bookers keyed by display name, this caller by
                # category. Either record blocks a duplicate.
                record = slips.get(name)
            if code in reload_errors:
                verified = False
                why = reload_errors[code]
                drift = []
            else:
                verified, why, drift = _goat_reload_check(
                    item["booked_legs"], code, reload_legs.get(code))
            error = None if verified else why
            detail = {
                "ok": verified,
                "mismatch": None if verified else why,
                "reload_legs": len(reload_legs.get(code, [])),
                "drift": list(drift),
            }
            if isinstance(record, dict):
                if record.get("verified") != verified \
                        or record.get("error") != error \
                        or record.get("reload") != detail:
                    record["verified"] = verified
                    record["error"] = error
                    record["reload"] = detail
                    changed = True
            if verified:
                decision = "booked"
                reason = why
            else:
                decision = "reload_failed"
                reason = ("minted code journaled but reload identity "
                          "proof failed: %s; no code or link printed"
                          % why)
            rows[index] = _goat_row(
                kind, item["name"], decision, reason, code=code,
                verified=verified, drift=drift, legs=item["count"])
            go_details[kind] = {
                "verified": verified,
                "code": code if verified else None,
                "loadUrl": (booking_links.load_url(code)
                            if verified else None),
                "drift": drift,
                "reason": reason,
                "decision": decision,
            }
        if changed:
            _write_journal(journal_path, journal)
        for item in alias_pending:
            target = item["target"]
            alias_of = target.get("category")
            if target.get("source") == "goat":
                detail = go_details.get(alias_of) or {}
            elif target.get("source") == "journal":
                alias_code = target.get("journal_code")
                if alias_code in reload_errors:
                    verified, drift = False, []
                else:
                    verified, _why, drift = _goat_reload_check(
                        item["booked_legs"], alias_code,
                        reload_legs.get(alias_code))
                detail = {
                    "verified": verified,
                    "code": alias_code if verified else None,
                    "loadUrl": (booking_links.load_url(alias_code)
                                if verified else None),
                    "drift": drift,
                }
            else:
                detail = {
                    "verified": bool(target.get("reload_verified")),
                    "code": target.get("code"),
                    "loadUrl": target.get("loadUrl"),
                    "drift": [],
                    "reason": target.get("reason"),
                }
            if detail.get("verified") and detail.get("code"):
                rows[item["index"]] = _goat_row(
                    item["kind"], item["name"], "alias",
                    "identical leg set to %s; one code, not booked "
                    "separately" % alias_of,
                    code=detail["code"], verified=True,
                    drift=detail.get("drift") or [],
                    alias_of=alias_of, legs=item["count"])
            else:
                rows[item["index"]] = _goat_row(
                    item["kind"], item["name"], "alias",
                    "identical leg set to %s; canonical code not reload "
                    "verified, no code or link printed" % alias_of,
                    code=None, verified=False, alias_of=alias_of,
                    legs=item["count"])
    finally:
        if lock_fh is not None:
            lock_fh.close()
    counts = {}
    for row in rows:
        counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    return {
        "generation_id": generation_id,
        "journal_path": journal_path,
        "rows": rows,
        "counts": counts,
        "minted": minted,
        "verified": counts.get("booked", 0),
    }


def _native_canonical(entries, result, journal_path):
    """Identity-set map of native journaled codes for GOAT aliasing."""
    canonical = {}
    try:
        doc = _load_journal(journal_path) if os.path.exists(
            journal_path) else {"slips": {}}
    except Exception:  # noqa: BLE001
        doc = {"slips": {}}
    slips = doc.get("slips", {}) if isinstance(doc, dict) else {}
    entries_list = entries if isinstance(entries, (list, tuple)) \
        else ([entries] if entries is not None else [])
    rows = result.get("rows", []) if isinstance(result, dict) else []
    # Sound failed native outcomes (bind refused, mint failed)
    # prove no code and never block a GOAT mint of the same set.
    blocked = ("mint_ambiguous", "blocked_ambiguous", "held",
               "reload_failed")
    for index, entry in enumerate(entries_list):
        if not isinstance(entry, dict) or is_mapped_entry(entry):
            continue
        if index >= len(rows) or not isinstance(rows[index], dict):
            continue
        row = rows[index]
        decision = row.get("decision")
        if decision == "awaiting_a7":
            continue
        category = row.get("alias_of") or row.get("category") \
            or entry.get("category")
        if not isinstance(category, str):
            continue
        record = slips.get(category) if isinstance(slips, dict) else None
        record_code = record.get("code") if isinstance(record, dict) \
            else None
        shared = _shared_set_hash(entry.get("legs")) \
            if isinstance(entry.get("legs"), (list, tuple)) else None
        if not shared:
            continue
        if not isinstance(record_code, str) or not record_code:
            if decision in blocked:
                canonical.setdefault(shared, {
                    "source": "native", "category": category,
                    "journal_code": None, "code": None,
                    "reload_verified": False, "loadUrl": None,
                    "reason": row.get("reason")
                    or "native entry carries no code; never mints "
                       "beside it"})
            continue
        verified = bool(row.get("reload_verified"))
        canonical.setdefault(shared, {
            "source": "native",
            "category": category,
            "journal_code": record_code,
            "code": row.get("code") if verified else None,
            "reload_verified": verified,
            "loadUrl": row.get("loadUrl") if verified else None,
            "reason": row.get("reason"),
        })
    return canonical


def _leg_identity_row(leg):
    if not isinstance(leg, dict):
        return None
    book = leg.get("book_as") if isinstance(leg.get("book_as"), dict) \
        else {}
    book_camel = leg.get("bookAs") if isinstance(leg.get("bookAs"), dict) \
        else {}

    def pick(*values):
        for value in values:
            if value is not None and not (
                    isinstance(value, str) and not value.strip()):
                return value
        return None

    event = pick(leg.get("eventId"), leg.get("event_id"))
    market = pick(book.get("market_name"), book_camel.get("market_name"),
                  book_camel.get("market"), leg.get("market"),
                  leg.get("market_name"), leg.get("_market"))
    outcome = pick(book.get("selection_desc"),
                   book_camel.get("selection_desc"),
                   book_camel.get("outcome"), leg.get("outcome"),
                   leg.get("selection_desc"), leg.get("_outcome"))
    specifier = pick(book.get("specifier"), leg.get("specifier"),
                     book_camel.get("specifier"))
    row = {
        "eventId": "" if event is None else str(event),
        "market": "" if market is None else str(market),
        "specifier": "" if specifier is None else str(specifier),
        "outcome": "" if outcome is None else str(outcome),
    }
    for key in ("arbiter_final", "source", "watchlisted", "watchlist",
                "watch_list", "_watchlisted"):
        if key in leg:
            row[key] = leg[key]
    if isinstance(leg.get("parity"), dict):
        row["parity"] = leg["parity"]
    return row


def _watchlisted(row):
    if not isinstance(row, dict):
        return False
    return any(bool(row.get(key)) for key in (
        "watchlisted", "watchlist", "watch_list", "_watchlisted"))


def _guard_groups(*groups):
    """Booking entries as separate leg groups for the guard.

    Each entry is one group, so the same signed leg in two
    categories counts once per entry and never as a split. Bare
    legs with no entry around them form one group.
    """
    result = []
    for group in groups:
        if group is None:
            continue
        items = group if isinstance(group, (list, tuple)) else [group]
        flat = []
        for item in items:
            if not isinstance(item, dict):
                continue
            raw = item.get("legs")
            is_entry = isinstance(raw, (list, tuple)) \
                and not item.get("book_as") and not item.get("bookAs") \
                and not item.get("eventId") and not item.get("event_id")
            if is_entry:
                entry_watch = _watchlisted(item)
                rows = []
                for sub in raw:
                    row = _leg_identity_row(sub)
                    if row is None:
                        continue
                    if entry_watch:
                        row["watchlisted"] = True
                    rows.append(row)
                result.append(rows)
            else:
                row = _leg_identity_row(item)
                if row is not None:
                    flat.append(row)
        if flat:
            result.append(flat)
    return result


def guard_signed_final(legs, verdicts, exceptions=None):
    """Refuse a board whose signed finals are not exact and intact.

    Judged per entry: every signed Arbiter final must reach at
    least one booking entry with its exact event, market,
    specifier and outcome, exactly once inside any entry that
    carries it, never watchlisted and never erased. The same
    signed leg in two categories is lawful. Raises
    SignedFinalError naming each issue; returns {"ok": True, ...}
    when intact.
    """
    groups = _guard_groups(legs)
    signed = []
    seen_targets = set()
    for row in verdicts or []:
        if not isinstance(row, dict) \
                or not leg_parity.arbiter_final(row):
            continue
        target = leg_parity.signed_leg_identity(row)
        if target in seen_targets:
            continue
        seen_targets.add(target)
        signed.append((row, target))
    issues = []
    for verdict, target in signed:
        label = "%s %s %s" % (
            verdict.get("eventId") or "unknown event",
            verdict.get("market") or "unknown market",
            verdict.get("outcome") or "unknown outcome")
        if not target[0] or not target[1] or not target[3]:
            issues.append(
                "signed final verdict carries no complete identity (%s); "
                "booking refused" % label)
            continue
        total = 0
        split = 0
        watched = False
        for group in groups:
            matches = []
            for row in group:
                try:
                    same = leg_parity.signed_leg_identity(row) \
                        == target \
                        or leg_parity.exact_signed_leg(row, verdict)
                except Exception:  # noqa: BLE001
                    same = False
                if same:
                    matches.append(row)
                    if _watchlisted(row):
                        watched = True
            total += len(matches)
            if len(matches) > 1:
                split = len(matches)
        if watched:
            issues.append(
                "signed final leg is watchlisted (%s); a signed final is "
                "never watchlisted" % label)
        if total == 0 and target not in (exceptions or ()):
            # A named booking exception (kickoff passed, market
            # gone, reprice drop) recorded by the final
            # composition is lawful; silent erasure is not.
            issues.append(
                "signed final leg is missing or erased from booking "
                "entries (%s); a signed final is never erased" % label)
        elif split:
            issues.append(
                "signed final leg is split or duplicated across %d legs "
                "in one entry (%s); a signed final is never split"
                % (split, label))
    if issues:
        raise SignedFinalError("; ".join(issues))
    return {"ok": True, "issues": [], "signed_finals": len(signed),
            "matched": len(signed)}


def book_board(run_dir, *, board_date, generation_id, native_entries=None,
               goat_entries=None, journal_path, mint, goat_mint=None,
               reload=None, acquired_event_ids=None, signed_finals=None,
               clock=None, journal_lock_held=False,
               signed_final_exceptions=None):
    """Gate, protect signed finals, book native then GOAT, once per set.

    Refuses with zero side effects when AI Mode enrichment is not
    ready for every acquired fixture or when an Arbiter signed
    final is watchlisted, split, renamed or erased.
    """
    readiness = enrichment_readiness(
        run_dir, board_date=board_date, generation_id=generation_id,
        acquired_event_ids=acquired_event_ids)
    if not readiness["ready"]:
        return {
            "ready": False,
            "refused": True,
            "reasons": list(readiness["reasons"]),
            "report": readiness,
            "rows": [],
            "counts": {},
            "minted": 0,
            "verified": 0,
            "journal_path": journal_path,
        }
    native_entries_list = list(native_entries) if isinstance(
        native_entries, (list, tuple)) else (
        [native_entries] if native_entries is not None else [])
    goat_entries_list = list(goat_entries) if isinstance(
        goat_entries, (list, tuple)) else (
        [goat_entries] if goat_entries is not None else [])
    if signed_finals is not None:
        try:
            guard_signed_final(
                native_entries_list + goat_entries_list,
                signed_finals,
                exceptions=signed_final_exceptions)
        except SignedFinalError as exc:
            return {
                "ready": False,
                "refused": True,
                "reasons": [str(exc)],
                "report": readiness,
                "rows": [],
                "counts": {},
                "minted": 0,
                "verified": 0,
                "journal_path": journal_path,
            }
    # Seam checks before any mint, so a missing GOAT or reload
    # seam can never leave native codes minted beside a refusal.
    def _could_mint(entries):
        for entry in entries:
            if type(entry) is not dict or is_mapped_entry(entry):
                continue
            if entry.get("category") in native_booking.PRINT_ONLY:
                continue
            legs = entry.get("legs")
            if type(legs) in (list, tuple) and legs:
                return True
        return False

    seam_reasons = []
    if _could_mint(native_entries_list) and not callable(mint):
        seam_reasons.append(
            "native entries supplied with no callable mint seam")
    goat_mint_fn = goat_mint if goat_mint is not None else mint
    if _could_mint(goat_entries_list) \
            and not callable(goat_mint_fn):
        seam_reasons.append(
            "GOAT entries supplied with no callable mint seam")
    if (_could_mint(native_entries_list)
            or _could_mint(goat_entries_list)) \
            and not callable(reload):
        seam_reasons.append(
            "booking entries supplied with no callable reload seam; "
            "no code mints without reload proof")
    if seam_reasons:
        return {
            "ready": False, "refused": True,
            "reasons": seam_reasons,
            "report": readiness, "rows": [], "counts": {},
            "minted": 0, "verified": 0,
            "journal_path": journal_path,
        }
    cache = {}

    def cached_reload(code):
        if code not in cache:
            cache[code] = reload(code)
        return cache[code]

    reload_fn = cached_reload if reload is not None else None
    native_result = None
    goat_result = None
    if native_entries_list:
        native_result = book_native_entries(
            native_entries_list, journal_path, mint, reload=reload_fn,
            generation_id=generation_id, clock=clock,
            journal_lock_held=journal_lock_held)
    if goat_entries_list:
        canonical = _native_canonical(
            native_entries_list, native_result, journal_path) \
            if native_result is not None else {}
        goat_result = _book_goat_entries(
            goat_entries_list, journal_path, goat_mint_fn,
            reload=reload_fn, generation_id=generation_id, clock=clock,
            native_canonical=canonical,
            journal_lock_held=journal_lock_held)
    rows = []
    if native_result is not None:
        rows.extend(native_result.get("rows") or [])
    if goat_result is not None:
        rows.extend(goat_result.get("rows") or [])
    counts = {}
    for row in rows:
        decision = row.get("decision")
        counts[decision] = counts.get(decision, 0) + 1
    minted = (native_result or {}).get("minted", 0) \
        + (goat_result or {}).get("minted", 0)
    verified = (native_result or {}).get("verified", 0) \
        + (goat_result or {}).get("verified", 0)
    return {
        "ready": True,
        "refused": False,
        "reasons": [],
        "report": readiness,
        "rows": rows,
        "counts": counts,
        "minted": minted,
        "verified": verified,
        "journal_path": journal_path,
        "journal_digest": journal_digest(journal_path),
        "native": native_result,
        "goat": goat_result,
    }


def _refuse_send(reasons, report=None, allowed=False):
    result = {
        "sent": False,
        "resend": False,
        "already_recorded": False,
        "allowed": bool(allowed),
        "refused": True,
        "reasons": list(reasons or ()),
    }
    if report is not None:
        result["report"] = report
    return result


@contextmanager
def _send_lock(run_dir):
    """Exclusive delivery send lock for one run folder.

    Held across receipt check, sender call and receipt record, so
    two concurrent sends cannot both pass the check and both go
    out. Distinct from the receipts file lock, which the receipt
    writer takes inside this lock.
    """
    folder = str(run_dir)
    if not os.path.isdir(folder):
        # No run folder, no census, no send: refuse inside with
        # zero side effects rather than creating the folder.
        yield
        return
    path = os.path.join(folder, "delivery_send.lock")
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _sent_unrecorded(reason):
    """Sender ran but no receipt stands: sent, never resend."""
    return {
        "sent": True,
        "resend": False,
        "already_recorded": False,
        "allowed": False,
        "refused": False,
        "recorded": False,
        "reasons": [reason],
        "error": reason,
    }


def send_board_once(run_dir, **kwargs):
    """Send one board delivery under the send lock, once only."""
    with _send_lock(run_dir):
        return _send_board_once_locked(run_dir, **kwargs)


def _send_board_once_locked(
        run_dir, *, channel, kind, text, recipient, run_date,
                    artifact, size_bytes, board_date, generation_id,
                    sender, correction_id=None, supersedes_message_id=None,
                    prior_receipts=(), limit_bytes=None):
    """Send one board delivery, record its receipt once, never resend.

    Refuses with zero side effects before enrichment readiness.
    An exact repeat returns the recorded receipt without calling
    the sender; a conflicting second send is refused; the delivery
    guard blocks a duplicate key; a Telegram correction must carry
    the declared prior withheld message id. A sender that returns
    a bad message identifier is sent but unrecorded, never unsent.
    """
    report = enrichment_readiness(
        run_dir, board_date=board_date, generation_id=generation_id)
    if not report["ready"]:
        return _refuse_send(report["reasons"], report=report)
    if str(kind or "").strip().lower() in delivery_receipts.BOARD_KINDS + ("all_fixtures",):
        # Frozen receipt gate: no board send before the receipt
        # freezes after the final report. Absent, malformed, stale
        # or mismatched refuses by name before sender invocation.
        receipt_problems = \
            frozen_booking_receipt.delivery_receipt_problems(
                run_dir, board_date=board_date,
                generation_id=generation_id)
        if receipt_problems:
            return _refuse_send(receipt_problems, report=report)
    try:
        doc = delivery_receipts.load_delivery_receipts(run_dir)
    except delivery_receipts.ReceiptError:
        return _refuse_send([
            "delivery receipts are unreadable; nothing sent"])
    if not isinstance(doc, dict):
        doc = None
    channel_norm = str(channel or "").strip().lower()
    kind_norm = str(kind or "").strip().lower()
    if channel_norm not in delivery_receipts.CHANNELS:
        return _refuse_send(["unknown delivery channel; nothing sent"])
    if kind_norm not in delivery_receipts.KINDS:
        return _refuse_send(["unknown delivery kind; nothing sent"])
    if text is not None and not isinstance(text, str):
        return _refuse_send(["delivery text is not text; nothing sent"])
    if supersedes_message_id is not None and (
            isinstance(supersedes_message_id, bool)
            or not isinstance(supersedes_message_id, int)):
        return _refuse_send([
            "supersedes_message_id is not a message number; nothing "
            "sent"])
    if correction_id is not None and (
            isinstance(correction_id, bool)
            or not isinstance(correction_id, (str, int))):
        return _refuse_send([
            "correction_id is not a name; nothing sent"])
    if correction_id not in (None, ""):
        effective_correction = correction_id
    elif doc is not None:
        effective_correction = doc.get("correction_id")
    else:
        effective_correction = None
    declarations = delivery_receipts.correction_declarations(doc) \
        if doc is not None else []
    declaration = None
    for row in declarations:
        if isinstance(row, dict) and str(row.get("correction_id")) == \
                str(effective_correction):
            declaration = row
            break
    if kind_norm in tuple(delivery_receipts.BOARD_KINDS) + (
            "feeling_lucky", "all_fixtures") and declaration is None:
        return _refuse_send([
            "no correction declared; declare the correction before "
            "recording sent receipts"])
    if effective_correction and declaration is None:
        return _refuse_send([
            "receipt correction is not declared; declare that "
            "correction before recording its receipts"])
    prior = declaration.get("prior_withheld_message_id") \
        if isinstance(declaration, dict) else None
    if kind_norm in delivery_receipts.BOARD_KINDS:
        if not text:
            return _refuse_send([
                "sent board receipt carries no board text; nothing sent"])
        if channel_norm == "telegram" and prior is not None \
                and supersedes_message_id != prior:
            return _refuse_send([
                "Telegram board receipt must supersede prior withheld "
                "message %s" % prior])
        if supersedes_message_id is not None and prior is not None \
                and supersedes_message_id != prior:
            return _refuse_send([
                "board receipt supersedes %s, not the declared prior "
                "withheld message %s"
                % (supersedes_message_id, prior)])
    if kind_norm == "withheld":
        if supersedes_message_id is not None:
            return _refuse_send([
                "withheld receipt supersedes nothing; the superseded "
                "withheld message belongs on the Telegram correction "
                "receipt"])
        if not text:
            return _refuse_send([
                "sent withheld receipt carries no page text to hash; "
                "nothing sent"])
    if kind_norm == "feeling_lucky":
        if channel_norm != "whatsapp":
            return _refuse_send([
                "Feeling Lucky is WhatsApp only; nothing sent"])
        if any(isinstance(row, dict)
               and row.get("status") == "sent"
               and row.get("kind") == "feeling_lucky"
               for row in (doc.get("receipts") if doc else []) or ()):
            return _refuse_send([
                "Feeling Lucky already recorded sent; once only"])
        latest = (declarations[-1].get("correction_id")
                  if declarations else
                  (doc.get("correction_id") if doc else None))
        if str(effective_correction) != str(latest):
            return _refuse_send([
                "Feeling Lucky must belong to the latest declared "
                "correction; nothing sent"])
        board_missing = delivery_receipts._board_gate_missing(
            doc if doc is not None else {"receipts": []},
            effective_correction)
        if board_missing:
            return _refuse_send([
                "Feeling Lucky goes last; sent board receipts still "
                "missing on %s" % ", ".join(board_missing)])
    receipts = doc.get("receipts") if doc is not None else []
    receipts = receipts if isinstance(receipts, list) else []
    for existing in receipts:
        if not isinstance(existing, dict) \
                or existing.get("status") != "sent":
            continue
        if kind_norm == "withheld":
            same_slot = (existing.get("channel") == channel_norm
                         and existing.get("kind") == "withheld")
        else:
            same_slot = (
                existing.get("channel") == channel_norm
                and existing.get("kind") == kind_norm
                and str(existing.get("correction_id"))
                == str(effective_correction))
        if not same_slot:
            continue
        stored_text = existing.get("text")
        if stored_text is not None:
            text_same = stored_text == text
        else:
            digest = hashlib.sha256(
                str(text or "").encode("utf-8")).hexdigest()
            text_same = existing.get("text_sha256") == digest
        if text_same and existing.get("supersedes_message_id") \
                == supersedes_message_id:
            return {
                "sent": False,
                "resend": False,
                "already_recorded": True,
                "allowed": True,
                "refused": False,
                "reasons": [],
                "receipt": existing,
            }
        return _refuse_send([
            "a different sent %s receipt already stands for %s "
            "correction %s; refusing a second send"
            % (kind_norm, channel_norm, effective_correction)])
    guard = delivery_guard.plan_delivery(
        run_date=run_date, artifact=artifact, channel=channel,
        recipient=recipient, size_bytes=size_bytes,
        prior_receipts=prior_receipts, limit_bytes=limit_bytes)
    if not guard["allowed"]:
        result = _refuse_send(guard["reasons"])
        result["guard"] = guard
        return result
    if not callable(sender):
        return _refuse_send([
            "no callable sender seam supplied; nothing sent"])
    try:
        message_id = sender(text, channel, recipient)
    except Exception:  # noqa: BLE001
        return {
            "sent": False,
            "resend": False,
            "already_recorded": False,
            "allowed": False,
            "refused": False,
            "sent_unknown": True,
            "reasons": ["sender failed; send outcome unknown, "
                        "never resend without checking"],
        }
    if isinstance(message_id, bool) or not (
            (isinstance(message_id, int) and message_id > 0)
            or (isinstance(message_id, str)
                and message_id.strip())):
        return _sent_unrecorded(
            "sender returned a bad message identifier; message "
            "sent but unrecorded, never resend")
    try:
        receipt = delivery_receipts.record_receipt(
            run_dir, channel=channel, kind=kind, status="sent",
            correction_id=effective_correction, text=text,
            message_id=message_id,
            supersedes_message_id=supersedes_message_id)
    except delivery_receipts.ReceiptError:
        return _sent_unrecorded(
            "delivery receipt could not be recorded; message "
            "sent but unrecorded, never resend")
    return {
        "sent": True,
        "resend": False,
        "already_recorded": False,
        "allowed": True,
        "refused": False,
        "reasons": [],
        "receipt": receipt,
    }


def declare_corrected_board(run_dir, **kwargs):
    """Declare a corrected board under the delivery send lock."""
    with _send_lock(run_dir):
        return _declare_corrected_board_locked(run_dir, **kwargs)


def _declare_corrected_board_locked(run_dir, *, correction_id,
                            prior_withheld_message_id, cancelled_codes=(),
                            board_date=None, generation_id=None):
    """Declare a corrected board only when readiness is ready and the
    recorded withheld content is superseded by the exact message id."""
    report = enrichment_readiness(
        run_dir, board_date=board_date, generation_id=generation_id)
    if not report["ready"]:
        result = {
            "declared": False,
            "refused": True,
            "reasons": list(report["reasons"]),
            "report": report,
        }
        return result
    try:
        doc = delivery_receipts.load_delivery_receipts(run_dir)
    except delivery_receipts.ReceiptError:
        return {"declared": False, "refused": True,
                "reasons": [
                    "delivery receipts are unreadable; corrected "
                    "board refused"]}
    if not isinstance(doc, dict):
        doc = {"receipts": []}
    withheld_ids = []
    for receipt in doc.get("receipts") or ():
        if isinstance(receipt, dict) \
                and receipt.get("status") == "sent" \
                and receipt.get("kind") == "withheld" \
                and receipt.get("message_id"):
            withheld_ids.append(str(receipt.get("message_id")))
    if not withheld_ids:
        return {
            "declared": False,
            "refused": True,
            "reasons": [
                "no sent withheld receipt is recorded; a corrected board "
                "must supersede withheld content"],
        }
    if isinstance(prior_withheld_message_id, bool) \
            or not isinstance(prior_withheld_message_id, int) \
            or str(prior_withheld_message_id) not in withheld_ids:
        return {
            "declared": False,
            "refused": True,
            "reasons": [
                "prior withheld message does not match the recorded "
                "withheld message; corrected board refused"],
        }
    try:
        delivery_receipts.declare_correction(
            run_dir, correction_id=correction_id,
            prior_withheld_message_id=prior_withheld_message_id,
            cancelled_codes=list(cancelled_codes or ()),
            generation_id=generation_id)
    except delivery_receipts.ReceiptError:
        return {"declared": False, "refused": True,
                "reasons": [
                    "delivery receipts are unreadable; corrected "
                    "board refused"]}
    return {
        "declared": True,
        "refused": False,
        "reasons": [],
        "correction_id": correction_id,
        "prior_withheld_message_id": prior_withheld_message_id,
        "cancelled_codes": list(cancelled_codes or ()),
        "generation_id": generation_id,
    }

