#!/usr/bin/env python3
"""Owner C staged dedup designs. Offline and pure.

No network, no subprocess, no import of engine code. Nothing here
fetches, books, or resumes a backfill. Backfills stay paused on
Peter's order. This module only plans work and records results a
caller hands it, so the plans can be tested before any live flip.

Three plans:
1. Booking prefetch: unique events from leg instances.
2. Settled backfill: entity dedup queue with fail-closed clashes
   and inferred provenance.
3. Livescore: season, pair, team and match unit dedup with a
   shared claim state for the three jobs.
"""
import json
import os
import stat
import tempfile

MAX_ITEMS = 500_000


def _check_size(items, label):
    if len(items) > MAX_ITEMS:
        raise ValueError(f"{label}: {len(items)} items over cap {MAX_ITEMS}")


def _clean_id(value):
    """An id as a stripped string, or '' when absent or not text-like."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (str, int)):
        return str(value).strip()
    return ""


# ------------------------------------------------------------------
# 1. Booking prefetch plan
# ------------------------------------------------------------------

def leg_key(leg):
    """Booking identity: eventId plus the exact triple.

    The triple is market name, specifier and outcome, character for
    character. Market id is not identity. The book reassigns it, so
    the same triple under two ids is one leg, and a name that
    differs only in case is a different leg. No fuzzy matching here.
    """
    return (_clean_id(leg.get("eventId")),
            str(leg.get("market") or ""),
            str(leg.get("specifier") or ""),
            str(leg.get("outcome") or ""))


def prefetch_plan(legs, resolve=None, cached=(), cap=None):
    """Plan one fetch per unique event across all leg instances.

    legs: leg dicts from every slip, duplicates included.
    resolve: optional callable leg -> eventId, for legs whose own
        eventId is missing or must be verified against a listing.
        It runs once per unique leg, never per leg instance.
    cached: eventIds already in the event cache. They are not
        planned again.
    cap: optional limit on planned fetches. The cap counts unique
        uncached events only, so duplicate legs never eat the cap.
        Events past the cap stay listed in capped_out. A caller
        fetches them on demand. Nothing drops for budget.

    Returns a dict with the ordered fetch list and honest counts,
    so a log line can prove the call cut instead of asserting it.
    """
    legs = list(legs or [])
    _check_size(legs, "legs")
    if cap is not None and (not isinstance(cap, int) or cap < 0):
        raise ValueError("cap must be a non-negative int or None")
    cached_set = {_clean_id(e) for e in cached or ()}
    cached_set.discard("")

    unique_legs = []
    seen_keys = set()
    for leg in legs:
        if not isinstance(leg, dict):
            raise ValueError("each leg must be a dict")
        key = leg_key(leg)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique_legs.append(leg)

    fetch_order = []
    seen_events = set()
    unresolved = 0
    cached_events = 0
    for leg in unique_legs:
        eid = _clean_id(resolve(leg)) if resolve else _clean_id(
            leg.get("eventId"))
        if not eid:
            unresolved += 1
            continue
        if eid in seen_events:
            continue
        seen_events.add(eid)
        if eid in cached_set:
            cached_events += 1
            continue
        fetch_order.append(eid)

    capped_out = []
    if cap is not None and len(fetch_order) > cap:
        capped_out = fetch_order[cap:]
        fetch_order = fetch_order[:cap]

    return {
        "fetch": fetch_order,
        "capped_out": capped_out,
        "counts": {
            "leg_instances": len(legs),
            "unique_legs": len(unique_legs),
            "unique_events": len(seen_events),
            "planned_fetches": len(fetch_order),
            "cached_events": cached_events,
            "capped_out_events": len(capped_out),
            "unresolved_legs": unresolved,
            "duplicate_leg_instances": len(legs) - len(unique_legs),
        },
    }


def prefetch_stats(plan, fetched, errors, rate_limited):
    """Merge plan counts with run outcomes for one honest log line.

    A rate-limited answer is counted apart from fetched. It is not
    data and must never read as a successful fetch in the stats.
    """
    counts = dict(plan["counts"])
    counts.update({
        "fetched": int(fetched),
        "errors": int(errors),
        "rate_limited": int(rate_limited),
    })
    return counts


# ------------------------------------------------------------------
# 2. Settled backfill entity dedup queue
# ------------------------------------------------------------------

ENTITY_KINDS = ("home_team", "away_team", "tournament",
                "category", "venue")
# The name field and id field for each kind, as a listing row and a
# fetched payload would carry them. Home and away share the team
# registry: one team id serves both sides.
_KIND_FIELDS = {
    "home_team": ("home_name", "home_team_id", "team"),
    "away_team": ("away_name", "away_team_id", "team"),
    "tournament": ("tournament_name", "tournament_id", "tournament"),
    "category": ("category_name", "category_id", "category"),
    "venue": ("venue_name", "venue_id", "venue"),
}


def _entity_name(value):
    """Exact name key: stripped text, nothing else.

    No case folding, no accent stripping, no fuzzy match. A spelling
    variant stays unknown and its event stays in the fetch queue.
    That costs a fetch. The other choice can join two real teams
    into one id, and that costs the truth.
    """
    if not isinstance(value, str):
        return ""
    return value.strip()


class EntityDedupQueue:
    """Fetch one event per unknown name, infer the rest, fail closed.

    State the caller persists between runs (see to_state):
    - registry: kind -> name -> {id: first source eventId}
    - fetched: eventId -> ids recorded from its payload
    - inferred: eventId -> provenance record already emitted

    A name that maps to two ids is clashed. No event carrying a
    clashed name is ever inferred. If a clash is found after some
    events were inferred from that name, record_fetched returns
    those eventIds as revoked, so the caller can pull the inferred
    rows and put the events back in the fetch queue.
    """

    def __init__(self, events, required_kinds=ENTITY_KINDS):
        events = list(events or [])
        _check_size(events, "events")
        self.required = tuple(required_kinds)
        for kind in self.required:
            if kind not in _KIND_FIELDS:
                raise ValueError(f"unknown entity kind {kind!r}")
        self.events = {}
        for ev in events:
            if not isinstance(ev, dict):
                raise ValueError("each event must be a dict")
            eid = _clean_id(ev.get("eventId"))
            if not eid:
                raise ValueError("each event needs an eventId")
            if eid in self.events:
                raise ValueError(f"duplicate eventId {eid!r}")
            self.events[eid] = ev
        self.registry = {}
        self.fetched = {}
        self.inferred = {}

    # -- registry views -------------------------------------------
    def _ids_for(self, registry_kind, name):
        return self.registry.get(registry_kind, {}).get(name, {})

    def _name_state(self, kind, name):
        """known, unknown or clashed for one required name."""
        if not name:
            return "missing"
        ids = self._ids_for(_KIND_FIELDS[kind][2], name)
        if len(ids) == 1:
            return "known"
        if len(ids) > 1:
            return "clashed"
        return "unknown"

    def event_state(self, event_id):
        """fetched, inferred, inferable, queued_clash,
        queued_unknown or queued_missing_name."""
        eid = _clean_id(event_id)
        if eid in self.fetched:
            return "fetched"
        if eid in self.inferred:
            return "inferred"
        ev = self.events[eid]
        states = []
        for kind in self.required:
            name = _entity_name(ev.get(_KIND_FIELDS[kind][0]))
            states.append(self._name_state(kind, name))
        if "clashed" in states:
            return "queued_clash"
        if "missing" in states:
            return "queued_missing_name"
        if "unknown" in states:
            return "queued_unknown"
        return "inferable"

    # -- planning --------------------------------------------------
    def next_fetch_batch(self, limit):
        """Greedy cover: events that teach the most unknown names.

        Only queued events are candidates. An inferable event is
        never fetched. Ties break on eventId so the plan is stable
        across runs and restarts. This plans fetches. It does not
        make them, and a paused backfill simply never calls it.
        """
        if not isinstance(limit, int) or limit < 0:
            raise ValueError("limit must be a non-negative int")
        unknown = {}
        for eid, ev in self.events.items():
            if self.event_state(eid) not in (
                    "queued_unknown", "queued_clash",
                    "queued_missing_name"):
                continue
            names = set()
            for kind in self.required:
                name = _entity_name(ev.get(_KIND_FIELDS[kind][0]))
                if name and self._name_state(kind, name) == "unknown":
                    names.add((_KIND_FIELDS[kind][2], name))
            unknown[eid] = names
        batch = []
        covered = set()
        while len(batch) < limit:
            best, best_gain = None, 0
            for eid in sorted(unknown):
                if eid in batch:
                    continue
                gain = len(unknown[eid] - covered)
                # A clashed or missing-name event teaches nothing
                # new by cover, but it still must be fetched for
                # its own ids. It ranks after every teaching event.
                if gain == 0 and unknown[eid]:
                    continue
                if gain > best_gain or (best is None and gain == 0):
                    best, best_gain = eid, gain
                    if gain == 0:
                        break
            if best is None:
                break
            batch.append(best)
            covered |= unknown[best]
            if not unknown[best]:
                # Non-teaching events fill the batch in id order.
                rest = [e for e in sorted(unknown)
                        if e not in batch and not unknown[e]]
                for eid in rest:
                    if len(batch) >= limit:
                        break
                    batch.append(eid)
                break
        return batch

    # -- recording -------------------------------------------------
    def record_fetched(self, event_id, ids):
        """Record ids from one fetched payload. Idempotent.

        ids maps kind -> id, for example home_team -> 'sr:competitor:1'.
        A second record for the same event with the same ids is a
        no-op. A conflicting record raises, because one event cannot
        carry two truths. Returns {clashes, revoked}: names this
        record clashed, and inferred eventIds that used a now
        clashed name and must be pulled back to the fetch queue.
        Mark an event fetched only after its payload is stored and
        checked by the caller. This method is that mark.
        """
        eid = _clean_id(event_id)
        if eid not in self.events:
            raise ValueError(f"unknown eventId {eid!r}")
        clean = {}
        for kind in self.required:
            value = _clean_id((ids or {}).get(kind))
            if value:
                clean[kind] = value
        if eid in self.fetched:
            if self.fetched[eid] == clean:
                return {"clashes": [], "revoked": []}
            raise ValueError(
                f"conflicting fetch record for {eid!r}")
        ev = self.events[eid]
        clashes = []
        for kind, value in clean.items():
            name = _entity_name(ev.get(_KIND_FIELDS[kind][0]))
            if not name:
                continue
            reg_kind = _KIND_FIELDS[kind][2]
            entry = self.registry.setdefault(reg_kind, {}) \
                .setdefault(name, {})
            if value not in entry:
                entry[value] = eid
                if len(entry) > 1:
                    clashes.append({"kind": reg_kind, "name": name,
                                    "ids": sorted(entry)})
        self.fetched[eid] = clean
        self.inferred.pop(eid, None)
        revoked = []
        if clashes:
            clashed = {(c["kind"], c["name"]) for c in clashes}
            for other_id, record in list(self.inferred.items()):
                used = {(src["registry_kind"], src["name"])
                        for src in record["sources"].values()}
                if used & clashed:
                    revoked.append(other_id)
                    del self.inferred[other_id]
        return {"clashes": clashes, "revoked": sorted(revoked)}

    def infer_ready(self):
        """Emit inferred rows for every inferable event.

        Each row carries provenance inferred, the source eventId
        behind every id, and fetched False. An inferred row is
        never dressed as a fetched one. Emitted rows are kept in
        self.inferred so a later clash can revoke them by name.
        """
        rows = []
        for eid in sorted(self.events):
            if self.event_state(eid) != "inferable":
                continue
            ev = self.events[eid]
            ids, sources = {}, {}
            for kind in self.required:
                name = _entity_name(ev.get(_KIND_FIELDS[kind][0]))
                reg_kind = _KIND_FIELDS[kind][2]
                (value, source), = self._ids_for(reg_kind, name).items()
                ids[kind] = value
                sources[kind] = {"registry_kind": reg_kind,
                                 "name": name,
                                 "inferred_from_eventId": source}
            record = {"eventId": eid, "ids": ids, "sources": sources,
                      "provenance": "inferred", "fetched": False}
            self.inferred[eid] = record
            rows.append(record)
        return rows

    def counts(self):
        out = {}
        for eid in self.events:
            state = self.event_state(eid)
            out[state] = out.get(state, 0) + 1
        out["total"] = len(self.events)
        out["clashed_names"] = sum(
            1 for names in self.registry.values()
            for ids in names.values() if len(ids) > 1)
        return out

    # -- persistence ------------------------------------------------
    def to_state(self):
        return {"registry": self.registry, "fetched": self.fetched,
                "inferred": self.inferred}

    def load_state(self, state):
        state = state or {}
        self.registry = state.get("registry") or {}
        self.fetched = state.get("fetched") or {}
        self.inferred = state.get("inferred") or {}
        return self


def save_state_atomic(path, state):
    """Write state JSON beside its target, then replace. A crash
    mid-write leaves the old state whole. No pickle, ever.

    Inputs: target path and JSON-ready state. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in
    the target folder, so a planted link at a fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps
    the old target, and re-raises.
    """
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".state-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_state(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------
# 3. Livescore season and pair dedup
# ------------------------------------------------------------------

# Family -> how its identity is built from one fixture row.
# referee and topcards repeat for a whole season, so one call per
# season id serves every date in that season, across all jobs.
# h2h is keyed by the unordered pair inside one season. A pair-only
# key across seasons is not staged: the payload may carry recent
# meetings, so the same pair in a later season is a new unit until
# a shadow check proves the payload season-blind.
# player_stats is keyed by the previous match it describes.
# squad is keyed by team inside one season.
SEASON_FAMILIES = ("referee", "topcards")


def livescore_units(fixtures, done=()):
    """Unique fetch units for a set of fixture rows, with waiters.

    Each fixture may carry season_id, home_team_id, away_team_id,
    previous_match_id and the families it needs. A fixture missing
    the id a family needs lands in unresolved for that family. The
    planner never guesses an id from a name.
    """
    fixtures = list(fixtures or [])
    _check_size(fixtures, "fixtures")
    done_set = set(done or ())
    units = {}
    unresolved = []

    def add(family, identity, fixture_id):
        key = f"livescore|{family}|{identity}"
        unit = units.setdefault(key, {"key": key, "family": family,
                                      "identity": identity,
                                      "waiters": []})
        if fixture_id not in unit["waiters"]:
            unit["waiters"].append(fixture_id)

    for fx in fixtures:
        if not isinstance(fx, dict):
            raise ValueError("each fixture must be a dict")
        fid = _clean_id(fx.get("fixture_id") or fx.get("eventId"))
        season = _clean_id(fx.get("season_id"))
        home = _clean_id(fx.get("home_team_id"))
        away = _clean_id(fx.get("away_team_id"))
        families = fx.get("families") or (
            "referee", "topcards", "h2h", "squad", "player_stats")
        for family in families:
            if family in SEASON_FAMILIES:
                if season:
                    add(family, season, fid)
                else:
                    unresolved.append((fid, family, "no season_id"))
            elif family == "h2h":
                if home and away and home != away and season:
                    pair = ":".join(sorted((home, away)))
                    add(family, f"{season}|{pair}", fid)
                else:
                    unresolved.append(
                        (fid, family, "needs two teams and a season"))
            elif family == "squad":
                for team in (home, away):
                    if team and season:
                        add(family, f"{season}|{team}", fid)
                    else:
                        unresolved.append(
                            (fid, family, "needs team and season"))
            elif family == "player_stats":
                prev = _clean_id(fx.get("previous_match_id"))
                if prev:
                    add(family, prev, fid)
                else:
                    unresolved.append(
                        (fid, family, "no previous_match_id"))
            else:
                unresolved.append((fid, family, "unknown family"))

    todo = [u for k, u in sorted(units.items()) if k not in done_set]
    return {
        "units": todo,
        "unresolved": unresolved,
        "counts": {
            "fixtures": len(fixtures),
            "unique_units": len(units),
            "todo_units": len(todo),
            "already_done_units": len(units) - len(todo),
            "unresolved": len(unresolved),
        },
    }


class UnitClaims:
    """Shared claim state so three jobs fetch each unit once.

    One queue, one state file, three workers. A unit is claimed by
    one owner until its lease expires, then another owner may take
    it, so a dead worker never locks a unit forever. Done is final
    and idempotent. A failed unit is released for a later retry.
    The caller holds the file lock around load, claim and save.
    This class is the state machine only. It takes the clock as an
    argument so tests need no sleeping.
    """

    def __init__(self, state=None):
        state = state or {}
        self.done = set(state.get("done") or ())
        self.claims = dict(state.get("claims") or {})

    def claim(self, key, owner, now, lease_s=600):
        if key in self.done:
            return False
        held = self.claims.get(key)
        if held and held["owner"] != owner and held["until"] > now:
            return False
        self.claims[key] = {"owner": str(owner),
                            "until": now + lease_s}
        return True

    def complete(self, key, owner):
        held = self.claims.get(key)
        if held and held["owner"] != owner:
            raise ValueError(f"unit {key!r} held by another owner")
        self.claims.pop(key, None)
        self.done.add(key)

    def release(self, key, owner):
        held = self.claims.get(key)
        if held and held["owner"] == owner:
            del self.claims[key]

    def to_state(self):
        return {"done": sorted(self.done), "claims": self.claims}
