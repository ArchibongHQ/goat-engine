#!/usr/bin/env python3
"""Reference-only guard for bookmaker surfaces that are not fixture
analysis data: banned, outright, popular, bonus, cutbet, getOddsKey.

No exact route for these surfaces is stated in the source docs or in
this codebase, so nothing here fetches or guesses one. The one lawful
use wired is the banned list as an exclusion guard when a caller
already holds it from a proven route: exact eventId match only, fail
open on missing or malformed input, never invent an exclusion.
Everything else is recorded reference-only and is never a pick input:
popularity is not evidence, bonus and cutbet are money presentation,
outrights are not this fixture, and an odds key is transport, not data.
Kill switch: GOAT_BOOKMAKER_REFERENCE=0 disables the guard (fail open).
"""
import os

REFERENCE_KINDS = {
    "outright": "season outright prices are not fixture analysis data",
    "popular": "popularity is not evidence for a selection",
    "bonus": "bonus plans are money presentation, never a pick input",
    "cutbet": "cutbet config is money presentation, never a pick input",
    "getOddsKey": "an odds key is transport plumbing, not fixture data",
}


def reference_record(kind):
    """Disposition record for one surface. Unknown kinds fail closed
    to reference-only too: nothing here may become a pick input."""
    return {"kind": kind, "disposition": "reference_only",
            "pick_input": False,
            "reason": REFERENCE_KINDS.get(
                kind, "not fixture analysis data; reference only")}


def banned_event_ids(fixture_event_ids, banned_ids, env=None):
    """Exact-match exclusion set. Missing or malformed banned data
    fails open (empty set) so a broken reference feed can never
    silently drop fixtures from the board."""
    env = os.environ if env is None else env
    if str(env.get("GOAT_BOOKMAKER_REFERENCE", "1")).strip() == "0":
        return set()
    if not banned_ids:
        return set()
    fixtures = {str(e) for e in (fixture_event_ids or []) if e}
    return {str(b) for b in banned_ids if b} & fixtures
