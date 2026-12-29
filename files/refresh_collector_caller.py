"""Production collector and caller seams for the refresh bundle.

Purpose: the preparation build that lets the serial slot replace
the old odds refresh loop with one bundle-priced path, without
this module fetching anything live or any production caller
running it yet. It joins three existing preparation pieces:
``refresh_bundle`` (collector and reader contracts, fc6e61a2),
``snapshot_wiring`` (payloads bound to the one-snapshot reprice,
with Double Chance separator normalisation, c522972b), and
``snapshot_reprice`` underneath the wiring.

Collector seam: ``collect_bundle`` takes the requested fixture
universe and an injected ``fetch_fn(event_id)`` callable. There
is deliberately no default fetch: a caller that cannot name its
fetch route refuses by name instead of this module inventing a
live one, so no credential, endpoint or pace policy is baked in
here. Every requested fixture ends as a collected entry with
full markets or a refused entry with a named collection reason,
never an absent key. The bundle is written atomically when a
path is given.

Caller seam: ``reprice_from_bundle`` consumes exactly one
validated bundle, derives the wiring payloads from the bundle
alone, and reprices through ``snapshot_wiring``. It never reads
a second price source.

Replace-old-loop design: the old loop entry points are named in
``OLD_LOOP_ENTRY_POINTS``. ``assert_single_pricing_path`` refuses
a wiring that runs both paths, because a board priced twice
through two paths is the mixed snapshot the bundle exists to
prevent; the slot change that wires this caller must remove the
old loop call in the same change. A selection already carrying
an odds refresh record from another snapshot also refuses here,
so the old loop cannot price first and this caller second.
``snapshot_wiring`` still imports ``refresh_selection_odds`` for
its exact price reader only; its refresh loop is never called
from this path, and removing that reader dependency is slot work
named in the lane report, not silently done here.

Failure behaviour: every defect raises
``RefreshCollectorCallerError`` or the named error of the bundle
or wiring contract, and nothing is repriced for the refused
scope. A Double Chance selection refuses by name while Peter
pricing decision among Options A to E is open, judged from the
verdict labels by the wiring and from the bundle market identity
here, so a mislabelled verdict cannot price a Double Chance
market as an ordinary one. The 1UP variant refuses as unruled.
No option is chosen and no claim is computed for either.
"""

import copy
import math
import re
from datetime import datetime, timezone

import refresh_bundle
import snapshot_wiring

# The entry points this caller replaces. Wiring both is refused
# by assert_single_pricing_path; the names stay here so the slot
# change can prove the old calls are gone by searching for them.
OLD_LOOP_ENTRY_POINTS = (
    "refresh_selection_odds.refresh",
    "refresh_selection_odds.batch_refresh",
    "regenerate_board.apply_preverify_odds_refresh",
)

_OK_BIZ_CODES = (None, 10000)
_RATE_LIMIT_BIZ_CODE = 19411


class RefreshCollectorCallerError(ValueError):
    """Named refusal: no bundle collected, or nothing repriced."""


def _now_utc():
    """Wall clock in UTC; tests inject their own clock instead."""
    return datetime.now(timezone.utc)


def _iso(moment):
    """UTC ISO text with the Z suffix the board records use."""
    return moment.astimezone(timezone.utc).isoformat().replace(
        "+00:00", "Z")


def assert_single_pricing_path(old_loop_wired, bundle_caller_wired):
    """Refuse a board priced through two paths, or through none.

    Inputs are the two wiring facts the slot change controls.
    Exactly one path may price a board: both wired is the mixed
    snapshot defect, and neither wired would ship preliminary
    odds with no snapshot identity. Returns the path name in
    force so the caller can record it.
    """
    if old_loop_wired and bundle_caller_wired:
        raise RefreshCollectorCallerError(
            "replace_old_loop_double_pricing: old loop %r and "
            "bundle caller both wired" % (OLD_LOOP_ENTRY_POINTS,))
    if not old_loop_wired and not bundle_caller_wired:
        raise RefreshCollectorCallerError(
            "replace_old_loop_no_pricing_path: neither the old "
            "loop nor the bundle caller is wired")
    return "bundle_caller" if bundle_caller_wired else "old_loop"


def _normalise_market(event_id, market):
    """One fetched market in bundle shape, or a named defect.

    Representation changes only: outcome list becomes an active
    outcome map plus an inactive name list, specifier becomes
    exact text, and id, desc, status, family and group are
    recorded for audit. Booking identity stays market name,
    specifier and outcome, never the id. A duplicate outcome, a
    non-numeric price or a missing name is a defect the caller
    records as a refused fixture, never a silently dropped
    outcome, because a partial outcome set would make any later
    partition or triple claim unverifiable.
    """
    if not isinstance(market, dict):
        raise RefreshCollectorCallerError(
            "payload_unusable: %s market" % event_id)
    name = market.get("name")
    if not isinstance(name, str) or not name.strip():
        raise RefreshCollectorCallerError(
            "payload_unusable: %s market name" % event_id)
    specifier = market.get("specifier")
    specifier = "" if specifier is None else str(specifier)
    raw = market.get("outcomes")
    outcomes = {}
    inactive = []
    if isinstance(raw, dict):
        items = [{"desc": desc, "odds": odds}
                 for desc, odds in raw.items()]
    elif isinstance(raw, list):
        items = raw
    else:
        raise RefreshCollectorCallerError(
            "payload_unusable: %s %r outcomes" % (event_id, name))
    for outcome in items:
        if not isinstance(outcome, dict) \
                or not isinstance(outcome.get("desc"), str) \
                or not outcome["desc"].strip():
            raise RefreshCollectorCallerError(
                "payload_unusable: %s %r outcome" % (event_id, name))
        desc = outcome["desc"]
        if desc in outcomes or desc in inactive:
            raise RefreshCollectorCallerError(
                "payload_unusable: %s %r duplicate outcome %r"
                % (event_id, name, desc))
        if outcome.get("isActive") in (0, False):
            inactive.append(desc)
            continue
        odds = outcome.get("odds")
        if isinstance(odds, bool) \
                or not isinstance(odds, (int, float)) \
                or not math.isfinite(odds) or odds <= 1.0:
            raise RefreshCollectorCallerError(
                "payload_unusable: %s %r outcome %r odds %r"
                % (event_id, name, desc, odds))
        outcomes[desc] = float(odds)
    if not outcomes:
        # The bundle contract needs a non-empty active outcome
        # map, so an all-inactive market refuses the fixture by
        # name here instead of breaking the whole bundle build.
        raise RefreshCollectorCallerError(
            "payload_unusable: %s %r no active outcomes"
            % (event_id, name))
    entry = {
        "name": name,
        "specifier": specifier,
        "status": market.get("status"),
        "outcomes": outcomes,
        "outcomes_inactive": inactive,
    }
    for field in ("id", "desc", "family", "group",
                  "lastOddsChangeTime"):
        if market.get(field) is not None:
            entry[field] = copy.deepcopy(market[field])
    return entry


def _collect_entry(event_id, fetch_fn, clock_fn, meta):
    """Collected or refused bundle entry for one fixture.

    A fetch failure is recorded, never raised past this fixture,
    so one bad fixture cannot lose the evidence for the rest of
    the run; the caller refuses later if a selection needs it.
    Rate limiting is named separately because the production
    caller must stop or pace the queue on it, not retry blindly.
    """
    attempted = clock_fn()
    try:
        payload = fetch_fn(event_id)
    except Exception as error:  # noqa: BLE001 - recorded by name
        status = getattr(error, "status", None) \
            or getattr(error, "code", None)
        reason = "rate_limited" if status in (429, 19411) \
            else "transport_failed"
        return {"attempted_at_utc": _iso(attempted),
                "refusal_reason": reason}
    retrieved = clock_fn()
    refused = {"attempted_at_utc": _iso(retrieved)}
    if not isinstance(payload, dict):
        return dict(refused, refusal_reason="payload_unusable")
    if payload.get("bizCode") == _RATE_LIMIT_BIZ_CODE:
        return dict(refused, refusal_reason="rate_limited")
    data = payload.get("data")
    markets = data.get("markets") if isinstance(data, dict) else None
    if payload.get("bizCode") in _OK_BIZ_CODES \
            and isinstance(markets, list) and not markets:
        return dict(refused, refusal_reason="payload_empty_markets")
    if payload.get("bizCode") not in _OK_BIZ_CODES \
            or not isinstance(markets, list) or not markets:
        return dict(refused, refusal_reason="payload_unusable")
    stamped = payload.get("snapshot_id")
    if stamped is None and isinstance(data, dict):
        stamped = data.get("snapshot_id")
    if stamped is not None:
        # A payload already stamped by another run is foreign
        # evidence; adopting it would mix snapshots by hand.
        return dict(refused, refusal_reason="payload_unusable")
    try:
        normalised = [_normalise_market(event_id, market)
                      for market in markets]
        seen = set()
        for market in normalised:
            key = (market["name"], market["specifier"])
            if key in seen:
                raise RefreshCollectorCallerError(
                    "payload_unusable: %s conflicted identity %r"
                    % (event_id, key))
            seen.add(key)
    except RefreshCollectorCallerError:
        return dict(refused, refusal_reason="payload_unusable",
                    partial_markets=[
                        {"name": market.get("name")}
                        for market in markets
                        if isinstance(market, dict)])
    meta = meta or {}
    return {
        "retrieved_at_utc": _iso(retrieved),
        "kickoff_wat": meta.get("kickoff_wat")
        or data.get("kickoff_wat"),
        "home": meta.get("home") or data.get("home"),
        "away": meta.get("away") or data.get("away"),
        "league": meta.get("league") or data.get("league"),
        "markets": normalised,
    }


def collect_bundle(requested_event_ids, fetch_fn, *, snapshot_id,
                   source, board_date, generation_id, collector,
                   clock_fn=None, fixture_meta=None,
                   bundle_path=None):
    """Collect one bundle through the injected fetch callable.

    ``fetch_fn(event_id)`` returns one event payload in the
    refresh shape or raises; this module makes no live fetch and
    holds no credential, so the production route, pacing and
    rate-limit policy stay with the slot caller that supplies
    ``fetch_fn``. ``generation_id`` comes from the independent
    record, never from verdicts; unproven generation is recorded
    in the bundle and refused by the reader. Returns
    ``(bundle, report)``; the bundle is also written atomically
    to ``bundle_path`` when one is given.
    """
    if not callable(fetch_fn):
        raise RefreshCollectorCallerError(
            "collector_fetch_missing: no injected fetch callable, "
            "and this seam makes no live fetch of its own")
    clock_fn = clock_fn or _now_utc
    requested = [str(event_id)
                 for event_id in (requested_event_ids or [])]
    # Identity inputs validate before the first fetch, so a bad
    # universe, snapshot, source or board date never burns the
    # endpoint. build_bundle re-checks the same facts; this is
    # ordering, not a second contract.
    refresh_bundle._check_snapshot_id(snapshot_id)
    refresh_bundle._require_text(source, "source_missing")
    board_date = refresh_bundle._require_text(
        board_date, "board_date_missing")
    try:
        datetime.strptime(board_date, "%Y-%m-%d")
    except ValueError:
        raise RefreshCollectorCallerError(
            "board_date_unparsable: %r" % board_date) from None
    if not requested:
        raise RefreshCollectorCallerError(
            "requested_universe_missing")
    if len(set(requested)) != len(requested):
        raise RefreshCollectorCallerError("fixture_duplicate")
    started = clock_fn()
    entries = {}
    rate_limited = False
    for event_id in requested:
        if rate_limited:
            # Stop fetching on the first rate limit; the rest
            # refuse by name instead of hammering the endpoint.
            entries[event_id] = {
                "attempted_at_utc": _iso(clock_fn()),
                "refusal_reason": "rate_limited"}
            continue
        entries[event_id] = _collect_entry(
            event_id, fetch_fn, clock_fn,
            (fixture_meta or {}).get(event_id))
        if entries[event_id].get(
                "refusal_reason") == "rate_limited":
            rate_limited = True
    finished = clock_fn()
    bundle = refresh_bundle.build_bundle(
        requested, entries, snapshot_id=snapshot_id,
        source=source, board_date=board_date,
        generation_id=generation_id, collector=collector,
        collection_started_at_utc=_iso(started),
        collection_finished_at_utc=_iso(finished))
    if bundle_path is not None:
        refresh_bundle.write_bundle(bundle, bundle_path)
    report = {
        "snapshot_id": bundle["snapshot_id"],
        "source": bundle["source"],
        "board_date": bundle["board_date"],
        "generation_id": bundle["generation_id"],
        "generation_status": bundle["generation_status"],
        "bundle_counts": dict(bundle["bundle_counts"]),
        "refused_fixtures": {
            event_id: entry["refusal_reason"]
            for event_id, entry in bundle["fixtures"].items()
            if "refusal_reason" in entry},
        "bundle_path": bundle_path,
        "content_hash": bundle["content_hash"],
    }
    return bundle, report


def _names_double_chance(value):
    """True when a label names Double Chance across separators.

    Mirrors the bundle and wiring token rule, including the
    compact spelling and the glued 1UP shape, so the caller
    judgement cannot drift from the contracts it joins.
    """
    words = re.findall(r"[a-z0-9]+", str(value or "").lower())
    if "doublechance" in words or "doublechance1up" in words:
        return True
    return any(words[index:index + 2]
               in (["double", "chance"], ["double", "chance1up"])
               for index in range(len(words) - 1))


def _specifier_matches(want, recorded):
    """Exact specifier, or the refresh reader dialect fold.

    Mirrors the one allowance the wiring makes, hcp=X:Y against
    hcp=X-Y and total or line against the same line, so a
    dialect specifier cannot hide a Double Chance market from
    the caller check while still pricing through the wiring.
    """
    if str(recorded or "") == str(want or ""):
        return True

    def canonical(value):
        text = str(value or "").strip()
        match = re.match(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$", text)
        if match:
            return "hcp", float(
                int(match.group(1)) - int(match.group(2)))
        match = re.match(
            r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$", text)
        if match:
            kind = "total" if match.group(1) in ("total", "line") \
                else "hcp"
            return kind, float(match.group(2))
        return (None, None) if text else ("", None)

    want_kind, want_line = canonical(want)
    got_kind, got_line = canonical(recorded)
    return (want_kind is not None and want_kind == got_kind
            and want_line is not None and got_line is not None
            and abs(want_line - got_line) < 1e-9)


def _bundle_payload(entry, snapshot_id):
    """Wiring payload shape rebuilt from one bundle fixture.

    Inactive outcomes return with isActive 0 so the exact price
    reader cannot price them, and the bundle snapshot stamp
    travels with the payload so the wiring foreign-stamp check
    still binds every price to this bundle.
    """
    markets = []
    for market in entry["markets"]:
        outcomes = [{"desc": desc, "odds": odds}
                    for desc, odds in market["outcomes"].items()]
        outcomes += [{"desc": desc, "odds": None, "isActive": 0}
                     for desc in market.get("outcomes_inactive")
                     or []]
        rebuilt = {
            "name": market["name"],
            "specifier": market.get("specifier") or "",
            "status": market.get("status"),
            "outcomes": outcomes,
        }
        for field in ("id", "desc", "family", "group"):
            if market.get(field) is not None:
                rebuilt[field] = copy.deepcopy(market[field])
        markets.append(rebuilt)
    return {"bizCode": 10000, "snapshot_id": snapshot_id,
            "data": {"markets": markets}}


def _selection_event_ids(verdicts):
    """Fixture ids carrying a selection, in first-seen order."""
    seen = []
    for row in verdicts or []:
        if isinstance(row, dict) \
                and row.get("verdict") == "SELECTION":
            event_id = row.get("eventId") or row.get("event_id")
            if event_id is not None \
                    and str(event_id) not in seen:
                seen.append(str(event_id))
    return seen


def _refuse_double_chance_in_bundle(verdicts, bundle):
    """Refuse a selection whose bundle market is Double Chance.

    The wiring judges the verdict labels; this judges the market
    actually recorded, by family or name across separators, so a
    verdict mislabelled with another family still refuses while
    Peter decision is open. The 1UP variant refuses as unruled.
    """
    for row in verdicts or []:
        if not isinstance(row, dict) \
                or row.get("verdict") != "SELECTION":
            continue
        event_id = str(row.get("eventId")
                       or row.get("event_id") or "")
        entry = (bundle.get("fixtures") or {}).get(event_id)
        if not entry or "markets" not in entry:
            continue
        book = row.get("bookAs") if isinstance(
            row.get("bookAs"), dict) else {}
        want_name = book.get("market_name") or row.get("market")
        want_specifier = book.get("specifier")
        if want_specifier is None:
            want_specifier = row.get("specifier") or ""
        for market in entry["markets"]:
            if market.get("name") != want_name \
                    or not _specifier_matches(
                        want_specifier, market.get("specifier")):
                continue
            if market.get("status") not in (
                    None, 0, "0", "active"):
                raise RefreshCollectorCallerError(
                    "market_status_suspended: %s %r status %r"
                    % (event_id, market.get("name"),
                       market.get("status")))
            if _names_double_chance(market.get("family")) \
                    or _names_double_chance(market.get("name")):
                compact = re.sub(
                    r"[^a-z0-9]", "",
                    str(market.get("name") or "").lower()
                    + str(market.get("family") or "").lower())
                if "1up" in compact:
                    raise RefreshCollectorCallerError(
                        "double_chance_variant_unruled: %s %r"
                        % (event_id, market.get("name")))
                raise RefreshCollectorCallerError(
                    "double_chance_pricing_decision_pending: "
                    "%s %r" % (event_id, market.get("name")))


def _refuse_prior_pricing(verdicts, snapshot_id):
    """Refuse selections already priced by another path.

    An odds refresh record or snapshot stamp naming a different
    snapshot means the old loop, or an earlier bundle, priced
    first; repricing here would be the double pricing the
    replace-old-loop design forbids. A stamp naming this same
    bundle means this caller already ran, which also refuses
    rather than silently repricing the same board twice.
    """
    for row in verdicts or []:
        if not isinstance(row, dict) \
                or row.get("verdict") != "SELECTION":
            continue
        stamps = []
        record = row.get("arbiter_odds_refresh")
        if isinstance(record, dict):
            stamps.append(record.get("snapshot_id"))
        stamps.append(row.get("odds_snapshot_id"))
        for holder in (row.get("arbiter"), row.get("final_pick")):
            if isinstance(holder, dict):
                stamps.append(holder.get("odds_snapshot_id"))
                nested = holder.get("arbiter_odds_refresh")
                if isinstance(nested, dict):
                    stamps.append(nested.get("snapshot_id"))
                final = holder.get("final_pick")
                if isinstance(final, dict):
                    stamps.append(final.get("odds_snapshot_id"))
        for stamp in stamps:
            if stamp is None or str(stamp) == "":
                continue
            if str(stamp) == snapshot_id:
                raise RefreshCollectorCallerError(
                    "bundle_caller_already_repriced: %r"
                    % (row.get("eventId"),))
            raise RefreshCollectorCallerError(
                "old_loop_record_present: %r priced under %r, "
                "bundle is %r; the old loop must not price first"
                % (row.get("eventId"), stamp, snapshot_id))


def reprice_from_bundle(verdicts, bundle, *, expected_generation_id,
                        decision_time, expected_source=None,
                        expected_board_date=None,
                        old_loop_also_wired=False):
    """Reprice every selection from exactly one bundle, or refuse.

    The bundle is validated against the generation, source and
    board date the caller holds from independent records, its
    freshness is judged over the fixtures actually priced, and
    the wiring payloads are derived from the bundle alone, so no
    second price source can enter. Returns ``(rows, report)``
    with the consumption record beside the wiring report. The
    caller's verdicts are never mutated on refusal.
    """
    if old_loop_also_wired:
        assert_single_pricing_path(True, True)
    if not isinstance(expected_generation_id, str) \
            or not expected_generation_id.strip():
        raise RefreshCollectorCallerError(
            "expected_generation_missing: %r"
            % (expected_generation_id,))
    refresh_bundle.validate_bundle(
        bundle, expected_generation_id, expected_source,
        expected_board_date)
    snapshot_id = bundle["snapshot_id"]
    _refuse_prior_pricing(verdicts, snapshot_id)
    _refuse_double_chance_in_bundle(verdicts, bundle)
    event_ids = _selection_event_ids(verdicts)
    if not event_ids:
        raise RefreshCollectorCallerError("snapshot_no_selections")
    for event_id in event_ids:
        entry = bundle["fixtures"].get(event_id)
        if entry is None:
            raise RefreshCollectorCallerError(
                "fixture_missing: %s not in bundle universe"
                % event_id)
        if "refusal_reason" in entry:
            raise RefreshCollectorCallerError(
                "fixture_refused: %s %s"
                % (event_id, entry["refusal_reason"]))
    freshness = refresh_bundle.validate_freshness(
        bundle, event_ids, decision_time)
    payloads = {
        event_id: (_bundle_payload(bundle["fixtures"][event_id],
                                   snapshot_id),
                   bundle["fixtures"][event_id]
                   ["retrieved_at_utc"])
        for event_id in event_ids}
    rows, report = snapshot_wiring.reprice_from_payloads(
        verdicts, payloads, snapshot_id, bundle["source"],
        decision_time)
    report = dict(report)
    report["consumption"] = {
        "snapshot_id": snapshot_id,
        "source": bundle["source"],
        "board_date": bundle["board_date"],
        "generation_id": bundle["generation_id"],
        "content_hash": bundle["content_hash"],
        "bundle_counts": dict(bundle["bundle_counts"]),
        "freshness": freshness,
        "pricing_path": "bundle_caller",
        "old_loop": "replaced_not_run",
        "double_chance": "pricing_decision_pending_refused",
    }
    return rows, report
