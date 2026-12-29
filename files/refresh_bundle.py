"""Refresh snapshot payload bundle: collector and reader contracts.

Purpose: one collection run produces one auditable bundle keyed
by Sportradar eventId, carrying one snapshot identifier, one
source, a retrieval time for every fixture, and the full market
outcomes needed to price or refuse every booked leg by exact
identity (market name, specifier, outcome). The bundle is
evidence first and an input second, per the design in
``plans/2026-12-29-refresh-snapshot-payload-bundle``.

Collector contract: ``build_bundle`` takes the requested fixture
universe and one entry per fixture, collected or refused, and
returns the envelope dict with reconciling counts and content
hashes. ``write_bundle`` writes it once, atomically, and reads
it back before naming it collected. It never fetches anything;
the production collector that fills entries does not exist yet.

Reader contract: ``read_bundle`` and ``validate_bundle`` refuse
a missing, unreadable, unknown-schema, tampered, mixed-source,
foreign-stamped or unreconciled bundle by name.
``price_identity`` prices one exact identity from a validated
bundle or refuses by name. ``validate_freshness`` judges future
retrieval, span and stale oldest price from recorded times.

Failure behaviour: every defect raises ``RefreshBundleError``
with a named reason from the design refusal set and nothing is
priced for the refused scope. Double Chance identities refuse
at pricing time while Peter pricing decision among Options A
to E is open, and the 1UP variant refuses as unruled, so this
preparation can never be wired as the R32 snapshot closure
with that decision unmade. No production caller runs this
module yet, and it computes no implied probability or claim.
"""

import copy
import hashlib
import json
import math
import os
import re
import tempfile
from datetime import datetime, timezone

SCHEMA_VERSION = 1
HASH_ALGORITHM = "sha256"
DEFAULT_WINDOW_SECONDS = 3600
_COLLECTION_REFUSALS = (
    "fixture_refused", "market_gone", "transport_failed",
    "rate_limited", "payload_unusable", "payload_empty_markets",
)


class RefreshBundleError(ValueError):
    """Named refusal: the bundle or identity was not accepted."""


def _canonical(value):
    """Canonical JSON text: sorted keys, no incidental spacing."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def _hash(value):
    """Named-algorithm hash of the canonical serialisation."""
    return hashlib.sha256(
        _canonical(value).encode("utf-8")).hexdigest()


def _parse_time(value, field):
    """Parse timezone aware ISO text or refuse by field name."""
    if not isinstance(value, str) or not value.strip():
        raise RefreshBundleError("retrieved_at_missing: %s" % field)
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise RefreshBundleError(
            "retrieved_at_unparsable: %s" % field) from None
    if parsed.tzinfo is None:
        raise RefreshBundleError(
            "retrieved_at_unparsable: %s naive" % field)
    return parsed.astimezone(timezone.utc)


def _iso(moment):
    """UTC ISO text with the Z suffix the board records use."""
    return moment.isoformat().replace("+00:00", "Z")


def _require_text(value, reason):
    """Return stripped text or refuse with the named reason."""
    if not isinstance(value, str) or not value.strip():
        raise RefreshBundleError(reason)
    return value.strip()


def _check_snapshot_id(snapshot_id):
    """Snapshot identifier present and never a bucket stamp."""
    snapshot_id = _require_text(snapshot_id, "snapshot_id_missing")
    if snapshot_id.lower().startswith("bucket:"):
        raise RefreshBundleError("snapshot_id_bucket")
    return snapshot_id


def _validate_markets(event_id, markets):
    """Full outcomes recorded, identities unconflicted.

    Two markets with the same name and specifier in one fixture
    refuse as conflicted even if prices agree, because the
    reader cannot prove which one a verdict meant. An outcome
    listed both active and inactive refuses the market.
    """
    if not isinstance(markets, list) or not markets:
        raise RefreshBundleError(
            "identity_incomplete: %s markets" % event_id)
    seen = set()
    for market in markets:
        if not isinstance(market, dict):
            raise RefreshBundleError(
                "identity_incomplete: %s market" % event_id)
        name = market.get("name")
        specifier = market.get("specifier")
        if specifier is None:
            specifier = ""
        if not isinstance(name, str) or not name.strip() \
                or not isinstance(specifier, str):
            raise RefreshBundleError(
                "identity_incomplete: %s market name/specifier"
                % event_id)
        key = (name, specifier)
        if key in seen:
            raise RefreshBundleError(
                "identity_conflicted: %s %r" % (event_id, key))
        seen.add(key)
        outcomes = market.get("outcomes")
        if not isinstance(outcomes, dict) or not outcomes:
            raise RefreshBundleError(
                "identity_incomplete: %s %r outcomes"
                % (event_id, key))
        inactive = market.get("outcomes_inactive") or []
        if not isinstance(inactive, list):
            raise RefreshBundleError(
                "identity_incomplete: %s %r inactive"
                % (event_id, key))
        both = sorted(set(outcomes) & set(inactive))
        if both:
            raise RefreshBundleError(
                "identity_conflicted: %s %r active and inactive %r"
                % (event_id, key, both))


def _fixture_entry(event_id, entry, snapshot_id, source):
    """Normalise one collected or refused fixture entry.

    A refused entry keeps its collection reason and never
    carries priceable markets; partial evidence, if kept, sits
    under partial_markets, which the pricing reader ignores.
    """
    if not isinstance(entry, dict):
        raise RefreshBundleError(
            "identity_incomplete: %s entry" % event_id)
    stamped = entry.get("snapshot_id")
    if stamped is not None and str(stamped) != snapshot_id:
        raise RefreshBundleError(
            "foreign_snapshot_stamp: %s stamped %r, bundle %r"
            % (event_id, stamped, snapshot_id))
    entry_source = entry.get("source")
    if entry_source is not None and str(entry_source) != source:
        raise RefreshBundleError(
            "source_mixed: %s %r != %r"
            % (event_id, entry_source, source))
    reason = entry.get("refusal_reason")
    if reason is not None:
        if reason not in _COLLECTION_REFUSALS:
            raise RefreshBundleError(
                "fixture_refused: %s unknown reason %r"
                % (event_id, reason))
        attempted = _parse_time(
            entry.get("attempted_at_utc"),
            "attempted_at_utc:%s" % event_id)
        refused = {
            "event_id": event_id,
            "snapshot_id": snapshot_id,
            "source": source,
            "attempted_at_utc": _iso(attempted),
            "refusal_reason": reason,
        }
        if entry.get("partial_markets") is not None:
            refused["partial_markets"] = copy.deepcopy(
                entry["partial_markets"])
        refused["payload_hash"] = _hash(refused)
        return refused
    retrieved = _parse_time(
        entry.get("retrieved_at_utc"),
        "retrieved_at_utc:%s" % event_id)
    markets = entry.get("markets")
    _validate_markets(event_id, markets)
    collected = {
        "event_id": event_id,
        "snapshot_id": snapshot_id,
        "source": source,
        "retrieved_at_utc": _iso(retrieved),
        "kickoff_wat": entry.get("kickoff_wat"),
        "home": entry.get("home"),
        "away": entry.get("away"),
        "league": entry.get("league"),
        "markets": copy.deepcopy(markets),
    }
    collected["payload_hash"] = _hash(collected)
    return collected


def build_bundle(requested_event_ids, entries, snapshot_id,
                 source, board_date, generation_id, collector,
                 collection_started_at_utc,
                 collection_finished_at_utc):
    """Build the bundle envelope from collected entries.

    ``entries`` maps every requested eventId to a collected
    entry (retrieved_at_utc, kickoff_wat, home, away, league,
    full markets) or a refused entry (attempted_at_utc,
    refusal_reason). A missing key, an unrequested key, or a
    duplicate in the requested universe refuses by name; a
    collection failure is a named entry, never an absent key.
    ``generation_id`` comes from the independent record, never
    copied out of verdicts; when it cannot be proven the
    envelope records that fact and the reader refuses.
    """
    snapshot_id = _check_snapshot_id(snapshot_id)
    source = _require_text(source, "source_missing")
    board_date = _require_text(board_date, "board_date_missing")
    try:
        datetime.strptime(board_date, "%Y-%m-%d")
    except ValueError:
        raise RefreshBundleError(
            "board_date_unparsable: %r" % board_date) from None
    if not isinstance(requested_event_ids, (list, tuple)) \
            or not requested_event_ids:
        raise RefreshBundleError("requested_universe_missing")
    requested = [str(event_id) for event_id in requested_event_ids]
    if len(set(requested)) != len(requested):
        raise RefreshBundleError("fixture_duplicate")
    if not isinstance(entries, dict):
        raise RefreshBundleError("fixture_missing: entries")
    missing = [event_id for event_id in requested
               if event_id not in entries]
    if missing:
        raise RefreshBundleError("fixture_missing: %r" % missing)
    extra = sorted(set(entries) - set(requested))
    if extra:
        raise RefreshBundleError("fixture_unrequested: %r" % extra)
    started = _parse_time(collection_started_at_utc,
                          "collection_started_at_utc")
    finished = _parse_time(collection_finished_at_utc,
                           "collection_finished_at_utc")
    if finished < started:
        raise RefreshBundleError(
            "retrieved_at_unparsable: collection bounds inverted")
    fixtures = {}
    retrieved_times = []
    refused = 0
    for event_id in requested:
        entry = _fixture_entry(
            event_id, entries[event_id], snapshot_id, source)
        stamp = entry.get("retrieved_at_utc") \
            or entry.get("attempted_at_utc")
        moment = _parse_time(stamp, "stamp:%s" % event_id)
        if moment < started or moment > finished:
            raise RefreshBundleError(
                "retrieved_at_unparsable: %s outside collection "
                "bounds" % event_id)
        if "refusal_reason" in entry:
            refused += 1
        else:
            retrieved_times.append(moment)
        fixtures[event_id] = entry
    generation = None
    if isinstance(generation_id, str) and generation_id.strip():
        generation = generation_id.strip()
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "board_date": board_date,
        "generation_id": generation,
        "generation_status": "recorded" if generation
        else "unproven",
        "source": source,
        "collector": collector,
        "collection_started_at_utc": _iso(started),
        "collection_finished_at_utc": _iso(finished),
        "requested_event_ids": requested,
        "fixtures": fixtures,
        "bundle_counts": {
            "requested": len(requested),
            "collected": len(requested) - refused,
            "refused": refused,
            "earliest_retrieved_at_utc": _iso(min(retrieved_times))
            if retrieved_times else None,
            "latest_retrieved_at_utc": _iso(max(retrieved_times))
            if retrieved_times else None,
        },
        "hash_algorithm": HASH_ALGORITHM,
    }
    bundle["content_hash"] = _hash(bundle)
    return bundle


def write_bundle(bundle, path):
    """Write the bundle once, atomically, and verify read-back.

    An existing file at ``path`` refuses as snapshot reuse: a
    correction is a new bundle with a new snapshot identifier,
    never an edit in place. A failed write leaves no bundle
    under the final name.
    """
    _validate_bundle(bundle, allow_unproven_generation=True)
    if os.path.exists(path):
        raise RefreshBundleError(
            "snapshot_id_reused: %s exists" % path)
    directory = os.path.dirname(os.path.abspath(path))
    fd, temp_path = tempfile.mkstemp(
        dir=directory, prefix=".refresh-bundle-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_canonical(bundle))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.rename(temp_path, path)
    except BaseException:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise
    # Read back raw and verify the hash; a generation-unproven
    # bundle is evidence the reader refuses, not a write failure.
    with open(path, "r", encoding="utf-8") as handle:
        _validate_bundle(json.load(handle),
                         allow_unproven_generation=True)
    return path


def read_bundle(path, expected_generation_id=None,
                expected_source=None, expected_board_date=None):
    """Read and validate a bundle file, or refuse by name."""
    if not os.path.exists(path):
        raise RefreshBundleError("bundle_missing: %s" % path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            bundle = json.load(handle)
    except (OSError, ValueError) as error:
        raise RefreshBundleError(
            "bundle_unreadable: %s" % path) from error
    return validate_bundle(bundle, expected_generation_id,
                           expected_source, expected_board_date)


def validate_bundle(bundle, expected_generation_id=None,
                    expected_source=None, expected_board_date=None):
    """Validate strictly; see _validate_bundle."""
    return _validate_bundle(bundle, expected_generation_id,
                            expected_source, expected_board_date)


def _validate_bundle(bundle, expected_generation_id=None,
                     expected_source=None, expected_board_date=None,
                     allow_unproven_generation=False):
    """Validate an envelope dict against the reader contract.

    Schema, content hash, snapshot identifier, one source,
    generation binding, requested universe, per-fixture stamps
    and reconciling counts are all checked; any defect refuses
    by name and the bundle prices nothing.
    """
    if not isinstance(bundle, dict):
        raise RefreshBundleError("bundle_unreadable: not an object")
    if bundle.get("schema_version") != SCHEMA_VERSION:
        raise RefreshBundleError(
            "bundle_schema_unknown: %r"
            % bundle.get("schema_version"))
    snapshot_id = _check_snapshot_id(bundle.get("snapshot_id"))
    source = _require_text(bundle.get("source"), "source_missing")
    if expected_source is not None and source != expected_source:
        raise RefreshBundleError(
            "source_mixed: %r != expected %r"
            % (source, expected_source))
    if expected_board_date is not None \
            and bundle.get("board_date") != expected_board_date:
        raise RefreshBundleError(
            "board_date_mismatch: %r != expected %r"
            % (bundle.get("board_date"), expected_board_date))
    generation = bundle.get("generation_id")
    if not isinstance(generation, str) or not generation.strip() \
            or bundle.get("generation_status") != "recorded":
        if not allow_unproven_generation:
            raise RefreshBundleError("generation_unproven")
    if expected_generation_id is not None \
            and generation != expected_generation_id:
        raise RefreshBundleError(
            "generation_mismatch: %r != %r"
            % (generation, expected_generation_id))
    requested = bundle.get("requested_event_ids")
    if not isinstance(requested, list) or not requested:
        raise RefreshBundleError("requested_universe_missing")
    if len(set(requested)) != len(requested):
        raise RefreshBundleError("fixture_duplicate")
    fixtures = bundle.get("fixtures")
    if not isinstance(fixtures, dict):
        raise RefreshBundleError("fixture_missing: fixtures")
    missing = [event_id for event_id in requested
               if event_id not in fixtures]
    if missing:
        raise RefreshBundleError("fixture_missing: %r" % missing)
    extra = sorted(set(fixtures) - set(requested))
    if extra:
        raise RefreshBundleError("fixture_unrequested: %r" % extra)
    started = _parse_time(bundle.get("collection_started_at_utc"),
                          "collection_started_at_utc")
    finished = _parse_time(bundle.get("collection_finished_at_utc"),
                           "collection_finished_at_utc")
    refused = 0
    retrieved_times = []
    for event_id in requested:
        entry = fixtures[event_id]
        if not isinstance(entry, dict) \
                or entry.get("event_id") != event_id:
            raise RefreshBundleError(
                "identity_incomplete: %s entry" % event_id)
        if entry.get("snapshot_id") != snapshot_id:
            raise RefreshBundleError(
                "foreign_snapshot_stamp: %s" % event_id)
        if entry.get("source") != source:
            raise RefreshBundleError("source_mixed: %s" % event_id)
        payload_hash = entry.get("payload_hash")
        body = {key: value for key, value in entry.items()
                if key != "payload_hash"}
        if payload_hash != _hash(body):
            raise RefreshBundleError(
                "bundle_hash_mismatch: %s payload" % event_id)
        if "refusal_reason" in entry:
            if entry["refusal_reason"] not in _COLLECTION_REFUSALS:
                raise RefreshBundleError(
                    "fixture_refused: %s unknown reason" % event_id)
            if "markets" in entry:
                raise RefreshBundleError(
                    "identity_conflicted: %s refused with markets"
                    % event_id)
            _parse_time(entry.get("attempted_at_utc"),
                        "attempted_at_utc:%s" % event_id)
            refused += 1
            continue
        moment = _parse_time(entry.get("retrieved_at_utc"),
                             "retrieved_at_utc:%s" % event_id)
        if moment < started or moment > finished:
            raise RefreshBundleError(
                "retrieved_at_unparsable: %s outside collection "
                "bounds" % event_id)
        _validate_markets(event_id, entry.get("markets"))
        retrieved_times.append(moment)
    counts = bundle.get("bundle_counts") or {}
    expected_counts = {
        "requested": len(requested),
        "collected": len(requested) - refused,
        "refused": refused,
        "earliest_retrieved_at_utc": _iso(min(retrieved_times))
        if retrieved_times else None,
        "latest_retrieved_at_utc": _iso(max(retrieved_times))
        if retrieved_times else None,
    }
    if counts != expected_counts:
        raise RefreshBundleError(
            "bundle_hash_mismatch: counts %r != %r"
            % (counts, expected_counts))
    if bundle.get("hash_algorithm") != HASH_ALGORITHM:
        raise RefreshBundleError(
            "bundle_hash_mismatch: algorithm %r"
            % bundle.get("hash_algorithm"))
    body = {key: value for key, value in bundle.items()
            if key != "content_hash"}
    if bundle.get("content_hash") != _hash(body):
        raise RefreshBundleError("bundle_hash_mismatch: content")
    return bundle


def validate_freshness(bundle, event_ids, decision_time,
                       window_seconds=DEFAULT_WINDOW_SECONDS):
    """Judge future, span and stale from recorded times.

    Only collected fixtures named in ``event_ids`` count, so
    the oldest price actually priced bounds the age claim. A
    future stamp is never clamped; staleness is cured only by
    a new collection run, never by refreshing one fixture
    inside an old bundle.
    """
    decision = _parse_time(decision_time, "decision_time")
    moments = []
    for event_id in event_ids:
        entry = (bundle.get("fixtures") or {}).get(event_id)
        if entry is None:
            raise RefreshBundleError(
                "fixture_missing: %s" % event_id)
        if "refusal_reason" in entry:
            raise RefreshBundleError(
                "fixture_refused: %s %s"
                % (event_id, entry["refusal_reason"]))
        moment = _parse_time(entry.get("retrieved_at_utc"),
                             "retrieved_at_utc:%s" % event_id)
        if moment > decision:
            raise RefreshBundleError(
                "retrieved_at_future: %s" % event_id)
        moments.append(moment)
    if not moments:
        raise RefreshBundleError("fixture_missing: none priced")
    earliest, latest = min(moments), max(moments)
    span = (latest - earliest).total_seconds()
    if span > window_seconds:
        raise RefreshBundleError(
            "span_over_window: %.0f seconds" % span)
    age = (decision - earliest).total_seconds()
    if age > window_seconds:
        raise RefreshBundleError(
            "stale_at_decision: oldest price %.0f seconds old"
            % age)
    return {
        "earliest_retrieved_at_utc": _iso(earliest),
        "latest_retrieved_at_utc": _iso(latest),
        "span_seconds": span,
        "oldest_age_seconds": age,
        "window_seconds": window_seconds,
    }


def _names_double_chance(value):
    """True when a label names Double Chance across separators.

    Same token shape as the snapshot wiring hardening: word
    tokens are compared, so hyphens, underscores, slashes and
    other separators, and the compact spelling, cannot change
    the meaning, while unrelated words stay unmatched.
    """
    words = re.findall(r"[a-z0-9]+", str(value or "").lower())
    # The compact 1UP spelling glues the variant marker onto the
    # label with no separator, so it tokenises as one word or as
    # chance1up; naming it here keeps that shape refusing as the
    # unruled variant instead of pricing as an ordinary market.
    if "doublechance" in words or "doublechance1up" in words:
        return True
    return any(words[index:index + 2]
               in (["double", "chance"], ["double", "chance1up"])
               for index in range(len(words) - 1))


def _is_double_chance(market):
    """Family label or market name says Double Chance."""
    return (_names_double_chance(market.get("family"))
            or _names_double_chance(market.get("name")))


def _is_double_chance_1up(market, market_name):
    """True when a Double Chance label carries the 1UP variant."""
    for value in (market.get("name"), market.get("family"),
                  market_name):
        compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
        if "1up" in compact:
            return True
    return False


def price_identity(bundle, event_id, market_name, specifier,
                   outcome, decision_time,
                   window_seconds=DEFAULT_WINDOW_SECONDS, *,
                   expected_generation_id, expected_source=None,
                   expected_board_date=None):
    """Price one exact identity from a validated bundle.

    Returns the numeric odds recorded for market name,
    specifier and outcome inside ``event_id``. A gone market,
    suspended status, inactive or unusable outcome, a refused
    fixture, and any freshness defect refuse by name. A Double
    Chance identity refuses while the pricing decision is
    open, and the 1UP variant refuses as unruled; this reader
    computes no claim for either. The caller must name the
    expected generation from the independent record, and the
    expected source and board date where it holds them, so a
    foreign bundle refuses by name instead of pricing.
    """
    # A required keyword alone does not bind the call: an explicit
    # None, blank or non-string expectation is how a caller holding
    # an unproven generation would call, and validate_bundle only
    # checks a non-None expectation, so refuse it here by name
    # before any price is read.
    if not isinstance(expected_generation_id, str) \
            or not expected_generation_id.strip():
        raise RefreshBundleError(
            "expected_generation_missing: %r"
            % (expected_generation_id,))
    validate_bundle(bundle, expected_generation_id,
                    expected_source, expected_board_date)
    validate_freshness(bundle, [event_id], decision_time,
                       window_seconds)
    entry = bundle["fixtures"][event_id]
    specifier = "" if specifier is None else str(specifier)
    matches = [market for market in entry["markets"]
               if market.get("name") == market_name
               and str(market.get("specifier") or "") == specifier]
    if not matches:
        raise RefreshBundleError(
            "market_gone: %s %r specifier %r"
            % (event_id, market_name, specifier))
    market = matches[0]
    if _is_double_chance(market) \
            or _names_double_chance(market_name):
        if _is_double_chance_1up(market, market_name):
            raise RefreshBundleError(
                "double_chance_variant_unruled: %s %r"
                % (event_id, market.get("name")))
        raise RefreshBundleError(
            "double_chance_pricing_decision_pending: %s %r"
            % (event_id, market.get("name")))
    status = market.get("status")
    if status not in (None, 0, "0", "active"):
        raise RefreshBundleError(
            "market_status_suspended: %s %r status %r"
            % (event_id, market_name, status))
    if outcome in (market.get("outcomes_inactive") or []):
        raise RefreshBundleError(
            "outcome_inactive: %s %r %r"
            % (event_id, market_name, outcome))
    odds = (market.get("outcomes") or {}).get(outcome)
    if isinstance(odds, bool) or not isinstance(odds, (int, float)) \
            or not math.isfinite(odds) or odds <= 1.0:
        raise RefreshBundleError(
            "outcome_unusable: %s %r %r odds %r"
            % (event_id, market_name, outcome, odds))
    return float(odds)
