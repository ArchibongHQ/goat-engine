"""Bind refresh payloads to the one-snapshot reprice, or refuse.

Purpose: the wiring preparation between the odds refresh path and
``snapshot_reprice.reprice_board_snapshot``. The refresh path
collects one fresh SportyBet Nigeria event payload per fixture,
keyed by Sportradar eventId with its retrieval time, under one
snapshot id for the run. The reprice module instead takes a
snapshot descriptor and an exact identity price map. This adapter
derives the second from the first, so the price map is bound to
the named snapshot by construction instead of by a caller
assertion, and every selection price is read from the payload
collected for its own fixture in that snapshot.

Inputs are plain data. ``verdicts`` is the board verdict list.
``payloads`` maps eventId to ``(payload, retrieved_at)`` as the
refresh path collects it, or to a dict carrying ``payload`` and
``retrieved_at``. ``snapshot_id`` and ``source`` name the snapshot
the payloads were collected under. ``now`` is the validation time,
timezone aware ISO text.

Failure behaviour: any defect raises ``SnapshotWiringError`` with
a named reason and nothing is repriced, because a price map built
from a missing, stale, mixed or gone payload is exactly the mixed
snapshot the validator withholds. A gone exact market refuses
here: converting it to a named exception, kickoff passed, market
gone or No bet, is the caller's decision before wiring, never an
invention in this adapter. A Double Chance selection prices
under Option E, decided 29 December 2026: complete triple
margin-removed with fair probabilities summing to 2,
cross-checked against the home, draw, away partition when
complete, refused by name on disagreement beyond
2 percentage points, labelled no-cross-check when the
partition is absent, and refused when the triple is
incomplete or impossible. The 1UP variant is unruled and
refuses by name. No production caller runs this module yet.
"""

import math
import re
from datetime import datetime, timezone

import double_chance_pricing
import refresh_selection_odds
import snapshot_reprice

SNAPSHOT_WINDOW_SECONDS = snapshot_reprice.SNAPSHOT_WINDOW_SECONDS
_OK_BIZ_CODES = (None, 10000)


class SnapshotWiringError(ValueError):
    """Named refusal: no snapshot inputs were derived."""


def _parse_time(value, field):
    """Parse timezone aware ISO text or refuse by field name."""
    if not isinstance(value, str) or not value.strip():
        raise SnapshotWiringError("snapshot_%s_missing" % field)
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise SnapshotWiringError(
            "snapshot_%s_unreadable" % field) from None
    if parsed.tzinfo is None:
        raise SnapshotWiringError("snapshot_%s_naive" % field)
    return parsed.astimezone(timezone.utc)


def _iso(moment):
    """UTC ISO text with the Z suffix the board records use."""
    return moment.isoformat().replace("+00:00", "Z")


def _identity(verdict):
    """Exact identity tuple, refusing incomplete or conflicted rows.

    Mirrors the reprice module identity: eventId with event_id as
    a named fallback only, market, specifier text or absent, and
    outcome, every part present text except the specifier.
    """
    event_id = verdict.get("eventId")
    fallback = verdict.get("event_id")
    if event_id not in (None, "") and fallback not in (None, "") \
            and str(event_id) != str(fallback):
        raise SnapshotWiringError(
            "snapshot_identity_event_conflict: %r != %r"
            % (event_id, fallback))
    event_id = event_id if event_id not in (None, "") else fallback
    specifier = verdict.get("specifier")
    if specifier is None:
        specifier = ""
    parts = {
        "eventId": event_id,
        "market": verdict.get("market"),
        "specifier": specifier,
        "outcome": verdict.get("outcome"),
    }
    bad = [name for name, value in parts.items()
           if not isinstance(value, str)
           or (name != "specifier" and not value.strip())]
    if bad:
        raise SnapshotWiringError(
            "snapshot_identity_incomplete: %s" % ",".join(bad))
    return (parts["eventId"], parts["market"], parts["specifier"],
            parts["outcome"])


def _book_as(verdict):
    """Exact booking identity, wherever the gate left it.

    Gated picks have the top-level bookAs nulled and the identity
    survives under gated_original_pick or story_pick, the same
    reading the refresh path uses. Returns an empty dict when no
    booking identity is on record.
    """
    for src in (verdict, verdict.get("gated_original_pick") or {},
                verdict.get("story_pick") or {}):
        if isinstance(src, dict):
            book = src.get("bookAs")
            if isinstance(book, dict) and book:
                return book
    return {}


def _names_double_chance(value):
    """True when a label names Double Chance across separators.

    Family and market labels arrive from different engines and
    sources, so spaces, hyphens, underscores and other separators
    must not change the meaning. Word tokens are compared, which
    also catches a family token carrying the words inside a
    longer label, while unrelated words stay unmatched. The 1UP
    variant names Double Chance too and is refused separately.
    """
    words = re.findall(r"[a-z0-9]+", str(value or "").lower())
    if "doublechance" in words or "doublechance1up" in words:
        return True
    return any(words[index:index + 2]
               in (["double", "chance"], ["double", "chance1up"])
               for index in range(len(words) - 1))


def _is_double_chance(verdict):
    """True when family or market name says Double Chance.

    Either field naming it routes to Option E pricing,
    whatever the other field carries: a family label from
    another engine or source must not bypass the triple and
    cross-check rules.
    """
    return (_names_double_chance(verdict.get("market_family"))
            or _names_double_chance(verdict.get("market")))


def _is_double_chance_1up(verdict, book):
    """True when a Double Chance label carries the 1UP variant."""
    for value in (verdict.get("market"),
                  verdict.get("market_family"),
                  book.get("market_name")):
        compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
        if "1up" in compact:
            return True
    return False


def _market_outcomes(market):
    """Outcome description to odds for one payload market.

    A duplicate description refuses by name: two prices for
    one outcome identity is ambiguous, and last-match would
    silently price the triple or partition from whichever
    row came second.
    """
    outcomes = {}
    for outcome in (market or {}).get("outcomes") or []:
        if isinstance(outcome, dict) and outcome.get("desc"):
            desc = outcome["desc"]
            if desc in outcomes:
                raise SnapshotWiringError(
                    "snapshot_duplicate_outcome_description: "
                    "%r in market %r"
                    % (desc, (market or {}).get("name")))
            outcomes[desc] = outcome.get("odds")
    return outcomes


def _partition_outcomes(payload, dc_market_name):
    """Home, draw, away outcomes from the same payload, or None.

    The partition market is the 1X2 or Match Result market in
    the same scope as the Double Chance market, for example
    the first-half partition beside a first-half Double
    Chance. Absent or ambiguous means no cross-check, which
    the method label names; it never invents a partition.
    """
    name = str(dc_market_name or "")
    scope = re.sub(r"double[\s_/-]*chance", "", name,
                   flags=re.IGNORECASE).strip(" -_/")
    wanted = {"1x2", "match result", "full time result"}
    if scope:
        wanted = {"%s %s" % (scope.lower(), item)
                  for item in wanted} | {
                      "%s - %s" % (scope.lower(), item)
                      for item in wanted}
    matches = []
    for market in refresh_selection_odds._markets_of(payload):
        if not isinstance(market, dict):
            continue
        label = str(market.get("name") or "").strip().lower()
        if label in wanted and not str(
                market.get("specifier") or "").strip():
            matches.append(market)
    if len(matches) != 1:
        return None
    return _market_outcomes(matches[0])


def _book_identity_mismatch(book, identity):
    """First booking field naming another identity, or None.

    The price is stamped onto the verdict identity, so a booking
    market, specifier or outcome naming a different selection
    must refuse, never inherit. The only allowance is the
    refresh reader's own dialect specifier normalisation, for
    example hcp=1:0 against hcp=1.
    """
    if str(book.get("market_name")) != identity[1]:
        return "market"
    if not refresh_selection_odds._specifier_matches(
            identity[2], book.get("specifier")):
        return "specifier"
    if str(book.get("selection_desc")) != identity[3]:
        return "outcome"
    return None


def _payload_entry(entry):
    """Return (payload, retrieved_at) from a collected entry.

    The refresh path collects tuples; a dict carrying payload and
    retrieved_at is the same record named. Anything else is not a
    collected payload and returns (None, None).
    """
    if isinstance(entry, (tuple, list)) and len(entry) == 2:
        return entry[0], entry[1]
    if isinstance(entry, dict) and "payload" in entry:
        return entry.get("payload"), entry.get("retrieved_at")
    return None, None


def _check_payload(event_id, payload, snapshot_id):
    """Refuse an unusable, empty or foreign-snapshot payload.

    An explicit empty markets list is the gone-fixture answer,
    named separately from a transport or rate-limit failure,
    because the caller converts gone to a named exception and
    retries or withholds on failure. A payload stamped with a
    different snapshot id is a mixed snapshot by name.
    """
    if not isinstance(payload, dict):
        raise SnapshotWiringError(
            "snapshot_payload_unusable: %s" % event_id)
    stamped = payload.get("snapshot_id")
    data = payload.get("data")
    if stamped is None and isinstance(data, dict):
        stamped = data.get("snapshot_id")
    if stamped is not None and str(stamped) != snapshot_id:
        raise SnapshotWiringError(
            "snapshot_payload_foreign_snapshot: %s stamped %r, "
            "wiring %r" % (event_id, stamped, snapshot_id))
    markets = data.get("markets") if isinstance(data, dict) else None
    if payload.get("bizCode") in _OK_BIZ_CODES \
            and isinstance(markets, list) and not markets:
        raise SnapshotWiringError(
            "snapshot_payload_empty_markets: %s" % event_id)
    if payload.get("bizCode") not in _OK_BIZ_CODES \
            or not isinstance(markets, list) or not markets:
        raise SnapshotWiringError(
            "snapshot_payload_unusable: %s" % event_id)


def snapshot_inputs_from_payloads(verdicts, payloads, snapshot_id,
                                  source, now):
    """Derive (snapshot, prices, report) from collected payloads.

    Every selection must have a collected payload for its fixture,
    retrieved inside the snapshot window ending at ``now``, with
    the whole set spanning no more than the window, and its exact
    booking identity must be priced in that payload. The snapshot
    captured_at is the earliest retrieval, so the reprice age
    judges the oldest price, never the newest. A partition market
    also supplies its margin-removed implied probability and
    method, exactly as the refresh path records it; a
    non-partition market supplies the price only and the recorded
    implied scales in the reprice. Inputs are never mutated.
    """
    if not isinstance(snapshot_id, str) or not snapshot_id.strip():
        raise SnapshotWiringError("snapshot_id_missing")
    snapshot_id = snapshot_id.strip()
    if snapshot_id.lower().startswith("bucket:"):
        raise SnapshotWiringError("snapshot_id_is_bucket_provenance")
    if not isinstance(source, str) or not source.strip():
        raise SnapshotWiringError("snapshot_source_missing")
    if not isinstance(payloads, dict):
        raise SnapshotWiringError("snapshot_payloads_missing")
    checked = _parse_time(now, "now")
    selections = [row for row in (verdicts or [])
                  if isinstance(row, dict)
                  and row.get("verdict") == "SELECTION"]
    if not selections:
        raise SnapshotWiringError("snapshot_no_selections")
    identities = [_identity(row) for row in selections]
    missing = sorted({identity[0] for identity in identities
                      if identity[0] not in payloads})
    if missing:
        raise SnapshotWiringError(
            "snapshot_payload_missing_for_%d_fixture(s): %r"
            % (len(missing), missing))
    retrieved = {}
    for event_id in sorted({identity[0] for identity in identities}):
        payload, retrieved_at = _payload_entry(payloads[event_id])
        _check_payload(event_id, payload, snapshot_id)
        moment = _parse_time(
            retrieved_at, "retrieved_at:%s" % event_id)
        if moment > checked:
            raise SnapshotWiringError(
                "snapshot_payload_retrieved_in_future: %s"
                % event_id)
        retrieved[event_id] = (payload, moment)
    earliest = min(moment for _payload, moment in retrieved.values())
    latest = max(moment for _payload, moment in retrieved.values())
    span = (latest - earliest).total_seconds()
    if span > SNAPSHOT_WINDOW_SECONDS:
        raise SnapshotWiringError(
            "snapshot_payload_span_outside_window: %.0f seconds"
            % span)
    if (checked - earliest).total_seconds() \
            > SNAPSHOT_WINDOW_SECONDS:
        raise SnapshotWiringError(
            "snapshot_oldest_payload_outside_window: %s"
            % _iso(earliest))
    for row, identity in zip(selections, identities):
        arbiter = row.get("arbiter")
        final = arbiter.get("final_pick") \
            if isinstance(arbiter, dict) else None
        if not isinstance(final, dict):
            continue
        # The reprice stamps the Arbiter final with this price.
        # A final naming another market, specifier or outcome
        # must refuse here, never inherit a price taken for a
        # different identity. Fields the record does not carry
        # claim nothing and are not invented.
        for field, want in (("market", identity[1]),
                            ("specifier", identity[2]),
                            ("outcome", identity[3])):
            got = final.get(field)
            if got is not None and str(got) != want:
                raise SnapshotWiringError(
                    "snapshot_final_identity_mismatch: %s %r != %r "
                    "for %r" % (field, got, want, identity))
    prices = {}
    gone = []
    implied_supplied = 0
    double_chance_priced = 0
    double_chance_cross_checked = 0
    for row, identity in zip(selections, identities):
        book = _book_as(row)
        if not str(book.get("market_name") or "").strip() \
                or not str(book.get("selection_desc") or "").strip():
            raise SnapshotWiringError(
                "snapshot_book_identity_missing: %r" % (identity,))
        mismatch = _book_identity_mismatch(book, identity)
        if mismatch:
            raise SnapshotWiringError(
                "snapshot_book_identity_mismatch: %s for %r"
                % (mismatch, identity))
        # The 1UP variant refuses as unruled before the price
        # lookup: a gone 1UP market is still an unruled
        # variant, never an exact-market-gone exception.
        if _is_double_chance(row) \
                and _is_double_chance_1up(row, book):
            raise SnapshotWiringError(
                "snapshot_double_chance_variant_unruled: %r"
                % (identity,))
        payload = retrieved[identity[0]][0]
        odds = refresh_selection_odds.find_price(payload, book)
        if odds is None or not math.isfinite(odds) or odds <= 1.0:
            gone.append(identity)
            continue
        if _is_double_chance(row):
            market = refresh_selection_odds._find_market(
                payload, book)
            try:
                implied, method = (
                    double_chance_pricing.option_e_claim(
                        _market_outcomes(market),
                        book.get("selection_desc"),
                        _partition_outcomes(
                            payload, book.get("market_name"))))
            except double_chance_pricing.DoubleChanceError \
                    as error:
                raise SnapshotWiringError(
                    "snapshot_%s for %r" % (error, identity)
                ) from None
            entry = {"odds": odds, "implied_prob": implied,
                     "devig_method": method}
            if identity not in prices:
                double_chance_priced += 1
                if method == double_chance_pricing \
                        .METHOD_CROSS_CHECKED:
                    double_chance_cross_checked += 1
        else:
            implied = refresh_selection_odds.find_market_implied(
                payload, book)
            if implied is not None:
                entry = {"odds": odds, "implied_prob": implied,
                         "devig_method": "proportional_refresh"}
            else:
                entry = odds
        if identity in prices and prices[identity] != entry:
            raise SnapshotWiringError(
                "snapshot_price_conflict: %r" % (identity,))
        if identity not in prices and implied is not None:
            implied_supplied += 1
        prices[identity] = entry
    if gone:
        raise SnapshotWiringError(
            "snapshot_exact_market_gone_for_%d_selection(s): %r"
            % (len(gone), gone))
    snapshot = {
        "snapshot_id": snapshot_id,
        "captured_at": _iso(earliest),
        "source": source.strip(),
    }
    report = {
        "snapshot_id": snapshot_id,
        "source": source.strip(),
        "captured_at": _iso(earliest),
        "latest_retrieved_at": _iso(latest),
        "span_seconds": span,
        "selections": len(selections),
        "fixtures": len(retrieved),
        "prices": len(prices),
        "implied_supplied": implied_supplied,
        "double_chance_priced": double_chance_priced,
        "double_chance_cross_checked":
            double_chance_cross_checked,
        "double_chance_no_cross_check":
            double_chance_priced - double_chance_cross_checked,
        "unused_payload_fixtures": len(
            set(payloads) - set(retrieved)),
        "window_seconds": SNAPSHOT_WINDOW_SECONDS,
    }
    return snapshot, prices, report


def reprice_from_payloads(verdicts, payloads, snapshot_id, source,
                          now):
    """Reprice every selection from its collected payload.

    The wiring entry preparation: derive the bound snapshot
    inputs, then run the one-snapshot reprice. Returns
    ``(verdicts, report)`` as new dicts with the wiring report
    merged beside the reprice report. Any refusal from either
    stage names itself and leaves the caller's verdicts untouched.
    """
    snapshot, prices, wiring = snapshot_inputs_from_payloads(
        verdicts, payloads, snapshot_id, source, now)
    rows, reprice = snapshot_reprice.reprice_board_snapshot(
        verdicts, snapshot, prices, now)
    report = dict(wiring)
    report.update(reprice)
    report["wiring"] = wiring
    return rows, report
