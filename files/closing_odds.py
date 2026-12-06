#!/usr/bin/env python3
"""Closing-odds capture for EVERY scored candidate (ORACLE import item 5a).

Adapted from ORACLE `tools/settlement/closing_odds.py` + `tools/
closing_odds_snapshot.py` (verbatim copies in oracle_closing_odds.py and
oracle_closing_odds_snapshot.py). G.O.A.T. adaptations: the SportyBet
factsCenter/event endpoint is read with curl (pipeline transport rule)
against G.O.A.T.'s own E2 endpoint, and candidates come from a verdicts
file (one row per SELECTION verdict) instead of a method file.

HOW IT RUNS (pipeline step, closing capture):
  - A sweep tick (every 5 min) calls capture_due() with the verdicts file.
  - Fixtures kicking off within window_min (default 20 min) are due; the
    live event is fetched once per due fixture and one row is appended
    per OUTCOME OF EVERY MARKET on the book (full-book capture, fix
    round 3 slice C, 5 Dec 2026 -- see below), each row carrying the
    outcome's own market_id / specifier / market_family:
      {date, eventId, market, market_family, market_id, specifier, outcome,
       odds_closing, seen_at, kickoff_utc, minutes_to_ko, source}
    to <run-dir>/closing_odds/<date>.jsonl. Every tick appends; the CLOSING
    price of a candidate is the row with the latest seen_at STRICTLY before
    kickoff (latest_closing, ORACLE clv window rule). main() skips a row
    whose (eventId, market_id, specifier, outcome, odds_closing) is
    already in the file, so repeated ticks do not re-append an unchanged
    price (caveat: if a price moves away and back to an earlier value,
    the return tick writes no row and the close reads one tick stale --
    bounded by one 5-min move, and the T-30 snapshot is exact).
  - Early-pass verdicts (00:00-06:00 fixtures, in early_verdicts.json) are
    captured too when passed via --extra-verdicts; without it the sweep
    only sees verdicts.json and those fixtures get no SportyBet close.
  - Missing is not zero: an outcome off the book (suspended / withdrawn)
    writes no row.

  WHY FULL-BOOK (fix round 3, slice C): the 4 Dec capture wrote one row
    per due VERDICT -- the delivered pick's shape only (0 of 215 events
    in closing_odds/2026-12-04.jsonl carries more than one distinct
    shape; closing_prices.json likewise 0 of 196). The fixed engine
    re-picks 105 of 110 fixtures onto a different shape, so per-fixture
    matching found a closing price for only 5 of 110 re-run picks and
    mean CLV was unmeasurable (0 usable). Capturing the whole book
    costs one fetch per due event -- the fetch already returns the full
    payload -- and makes ANY re-run pick matchable. The T-30 snapshot
    driver (closing_snapshot_driver.py) captures the same full book
    into closing_prices.json.

CLOSING PRICE PRIORITY ORDER (Peter's decision, 1 Dec 2026):
  1. SportyBet's own close (this module) -- every fixture, always; the
     DEFAULT closing price and the only one that exists for every fixture.
  2. Pinnacle via OddsPapi HISTORY after settlement (sharp_history_pull.py,
     quota-free, 1 call/5s) — the PRIMARY sharp close. Recorded as a
     SEPARATE sharp_clv field, never replacing the SportyBet close.
  3. Pinnacle via OddsPapi LIVE sampling (pre-kickoff only, <=7/day,
     quota-guarded) — sharp_clv field only.
  4. The Odds API key -- FALLBACK ONLY, activates only if Peter supplies
     a key later; nothing waits on it.

CORROBORATION (adapted from ORACLE settle_daily.closing_quote_for): a
closing quote is usable only if the partner leg is present AND the pair
implies positive overround (1/ours + 1/theirs > 1). The partner map covers
1X2 (any two of the three legs corroborate the third), DC (the complementary
1X2 outcome), DNB (the other side), totals Over/Under 2.5 (the other side),
BTTS Yes/No. Fix round 3 slice C (5 Dec 2026) extends the partner concept
to the families the fixed engine actually picks, because the old map left
every one of them unusable -- on 4 Dec, 401 of 718 jsonl rows were
unusable, ALL of them in asian_handicap / team_totals / goal_bounds /
halves / both_halves / corners, and the re-run board's only 5 matched
picks were all unusable, so mean CLV counted 0 of 110. The extension
(_closing_block_prices): a two-way complement pair (Over X / Under X,
Yes / No) in the same market block corroborates for totals-like,
second-half totals, both-halves, win-either-half, corners, team totals
and Yes/No combo markets; a full partition (3+ mutually exclusive
outcomes in the block, sum(1/v) > 1) corroborates for Handicap 3-way,
result & totals combos and 2nd Half DC; Goal Bounds corroborates on
its subset ordering instead (its ranges overlap, so no partition sum
exists -- a subset range must carry longer-or-equal odds than every
range containing it; validated on the 4 Dec book, 9,061 nested pairs,
0 violations). Asian Handicap keeps
NO partner concept (pinned: a two-sided AH ladder block stays
unusable), and 1X2 / DC keep their trio rule -- an incomplete trio is
never rescued by a pair or a partial partition. Excluded Goals has
no block-internal check (overlapping "not exactly N" events) and
stays unusable -- a known gap. A quote with no
partner is still published with usable=False and excluded from the
CLV mean. An uncorroborated -65% CLV from a feed swap is what this
guards; the extension admits a price only when its own market block
corroborates it, never on the pick's word alone.

OPENING odds (movement metric): ORACLE's `run._stamp_odds_open` HAS been
located since this paragraph was written — it lives at
tools/oracle_engine/run.py:960 (HEAD 184ce80d) and is ported in
odds_open.py (item 4): a first-write-wins per-date store
(odds_open_<date>.json), stamped onto verdicts post-analysis. The
canonical odds_open is therefore the STAMPED value on the verdict
(learning.py prefers it); the events.json first-scrape price (the
analysis-time odds, retrieved_at ~00:37 on 1 Dec) is the FALLBACK when
no stamp exists yet. The board price is NOT a substitute for odds_open
against the same close (it would make movement a function of CLV).
Movement = (odds_open - close) / odds_open, null without a stamped open.
[G.O.A.T. docstring correction, A5 ratification 1 Dec 2026: the previous
paragraph claimed the stamper could not be located. That was stale the
day item 4 located it; this paragraph replaces it. No code changes.]

Usage:
  python3 closing_odds.py --run-dir <run folder> [--verdicts verdicts.json]
      [--window-min 20] [--now 2026-12-01T19:30:00Z] [--dry-run]
  Appends to <run-dir>/closing_odds/<date>.jsonl (one row per candidate).
  --dry-run prints what would be captured and writes nothing.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_clv as oclv

EVENT_URL = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={eid}&productId=3"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
DEFAULT_WINDOW_MIN = 20.0
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def fetch_event(event_id, timeout=25):
    """Live factsCenter event payload (data object) or None. curl, retries.

    SportyBet success is bizCode == 10000. Any other bizCode (e.g. 19411
    rate limit) is rejected, never returned as event data -- a rate-limit
    payload has no `data` key, and the old `doc.get("data", doc)` fallback
    returned the whole error document as if it were event data. A payload
    with no `data` dict is likewise rejected. Returns None on any failure
    (the sweep retries next tick); a diagnostic goes to stderr so the
    sweep log shows WHY a capture was skipped. Mirrors the midday
    scraper's bizCode gate (midday_scrape.py curl_json / curl_to_file).
    """
    from urllib.parse import quote
    url = EVENT_URL.format(eid=quote(event_id, safe=""))
    for attempt in (1, 2):
        try:
            proc = subprocess.run(
                ["curl", "-sS", "--max-time", str(timeout),
                 "-H", f"User-Agent: {UA}", "-H", "Accept: application/json", url],
                capture_output=True, text=True, timeout=timeout + 10)
        except (subprocess.TimeoutExpired, OSError):
            continue
        if proc.returncode != 0:
            continue
        try:
            doc = json.loads(proc.stdout or "")
        except ValueError:
            return None
        if not isinstance(doc, dict):
            return None
        # --- bizCode gate (mirrors midday_scrape.py) ---
        biz = doc.get("bizCode")
        if biz is not None and biz != 10000:
            print(f"fetch_event {event_id}: rejected bizCode={biz} "
                  f"msg={str(doc.get('message'))[:120]!r}", file=sys.stderr)
            if biz == 19411 and attempt < 2:
                # rate limit: back off before the one retry, don't hammer it
                time.sleep(5)
            continue
        data = doc.get("data")
        if not isinstance(data, dict):
            print(f"fetch_event {event_id}: no 'data' dict in payload "
                  f"(bizCode={biz})", file=sys.stderr)
            return None
        return data
    return None


def book_index(payload):
    """{(market_name, specifier): {"market_id": id, "prices": {outcome: odds}}}.

    Same indexing as book_prices (both the market name and desc), plus
    the market id. A later market with the same key overwrites an
    earlier one. Inactive outcomes (isActive False -- and int 0, which
    `is False` misses) are dropped; outcomes without a usable price
    (> 1.0, finite) are dropped.
    """
    out = {}
    for m in (payload or {}).get("markets") or []:
        if not isinstance(m, dict):
            continue
        spec = str(m.get("specifier") or "")
        prices = {}
        for o in m.get("outcomes") or []:
            if not isinstance(o, dict) or o.get("isActive") is False or o.get("isActive") == 0:
                continue
            odds = _num(o.get("odds"))
            if odds is not None and odds > 1.0 and o.get("desc") is not None:
                prices[str(o["desc"])] = odds
        if not prices:
            continue
        entry = {"market_id": m.get("id"), "prices": prices}
        for nm in dict.fromkeys((m.get("name"), m.get("desc"))):
            if nm:
                out[(str(nm), spec)] = entry
    return out


def book_prices(payload):
    """{(market_name, specifier): {outcome desc: odds}} from an event payload.

    Indexed under both the market name and desc. A later market with the
    same key overwrites an earlier one.
    """
    return {k: v["prices"] for k, v in book_index(payload).items()}


def iter_book_outcomes(payload):
    """Yield (market_id, market_name, specifier, outcome, odds) for every
    active outcome on the book (full-book capture, fix round 3 slice C).

    Each (market, specifier) block is yielded once even when it is
    indexed under both its name and its desc (the two keys share one
    prices dict); within a block every outcome is yielded once.
    """
    seen_blocks = set()
    for (name, spec), entry in book_index(payload).items():
        if id(entry["prices"]) in seen_blocks:
            continue
        seen_blocks.add(id(entry["prices"]))
        for outcome, odds in entry["prices"].items():
            yield entry["market_id"], name, spec, outcome, odds


def due_verdicts(verdicts, now, window_min=DEFAULT_WINDOW_MIN):
    """SELECTION verdicts whose kickoff is in (now, now + window_min]."""
    due = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        ko = oclv.parse_utc(v.get("kickoff_wat"))
        if ko is None:
            continue
        mins = (ko - now).total_seconds() / 60.0
        if 0.0 < mins <= window_min:
            due.append((v, ko, mins))
    return due


# Market-name -> canonical family, for verdicts that do not carry
# market_family. ONLY the families with a corroborating partner set are
# inferred (1X2, DC, DNB, totals, BTTS): halves / team totals / corners
# / cards / both-halves / AH have no partner concept in
# _closing_block_prices, so inferring them would change nothing -- they
# stay unusable by design. Deliberately exact on the market name: a
# "1st Half - Over/Under" pick must NOT inherit the full-time totals
# block (its "Over 1.5" would match the wrong market's price).
# DO NOT extend this map: family-less picks stay unusable by design
# (pinned by test_halves_market_gets_no_inference and
# test_explicit_family_still_wins). Full-book capture sets the family
# explicitly via family_for_market() below instead.
_FAMILY_BY_MARKET_NAME = {
    "1X2": "1x2",
    "Double Chance": "double_chance",
    "Draw No Bet": "draw_no_bet",
    "GG/NG": "btts",
    "Both Teams To Score": "btts",
    "Over/Under": "totals",
}


def family_for_pick(pick):
    """Canonical family for a pick: its market_family when present, else
    the market-name inference above, else None (unusable, never guessed).

    Evidence: the 1 Dec verdicts.json carries market_family None on all
    180 picks, so all 25 closing rows captured that day were published
    unusable and CLV was 0/123. The v6 board populates the family, so
    this is a fallback for a family-less pick, not the primary path.
    """
    fam = pick.get("market_family")
    if fam:
        return fam
    return _FAMILY_BY_MARKET_NAME.get(str(pick.get("market") or "").strip())


# (market name, market id) -> canonical family, used ONLY for the
# synthetic picks full-book capture builds (capture_due /
# closing_snapshot_driver.snapshot_event). Market ids are verified
# from the 4 Dec verdicts / jsonl / the live-shape payload fixture:
# DNB is id "11" live (not "20"), Away O/U is "20", and "Handicap"
# is id "14" (3-way) vs id "16" (Asian Handicap) -- the id is the
# only thing that tells those two apart, so it is consulted first.
# Names alone disambiguate everything else. Unknown markets return
# None: the row is still captured, published unusable (fail-closed).
_FAMILY_BY_MARKET_ID = {
    ("Handicap", "14"): "handicap_3way",
    ("Handicap", "16"): "asian_handicap",
    ("Asian Handicap", "16"): "asian_handicap",
    ("Draw No Bet", "11"): "draw_no_bet",
}

# Exact market names -> canonical family (full-book capture only).
# The " Or Over/Under X.5" suffix rule covers the OR-combo markets
# (Home/Away/Draw Team Or Over/Under X.5) under result_and_totals.
_FAMILY_BY_MARKET_NAME_FULL = {
    "1X2": "1x2",
    "Double Chance": "double_chance",
    "Draw No Bet": "draw_no_bet",
    "GG/NG": "btts",
    "Both Teams To Score": "btts",
    "Over/Under": "totals",
    "Goal Bounds": "goal_bounds",
    "Both Halves Under X.5": "both_halves",
    "Home To Win Either Half": "halves",
    "Away To Win Either Half": "halves",
    "2nd Half - Double Chance": "halves",
    "1st Half - Over/Under": "halves",
    "2nd Half - Total": "second_half_goals",
    "Home Team Total Corners": "corners",
    "Away Team Total Corners": "corners",
    "Total Corners": "corners",
    "Home O/U": "team_totals",
    "Away O/U": "team_totals",
    "1X2 & Over/Under": "result_and_totals",
    "Double Chance & Total": "result_and_totals",
}


def family_for_market(market_name, market_id=None):
    """Canonical family for one market on the book (full-book capture).

    Id first (it disambiguates Handicap 14 vs 16), then the exact
    market name, then the OR-combo / Excluded-Goals name rules.
    Returns None for an unknown market -- never guessed.
    """
    name = str(market_name or "").strip()
    if market_id is not None:
        fam = _FAMILY_BY_MARKET_ID.get((name, str(market_id)))
        if fam:
            return fam
    fam = _FAMILY_BY_MARKET_NAME_FULL.get(name)
    if fam:
        return fam
    if name.startswith("Excluded Goals"):
        return "excluded_number_of_goals"
    if name.endswith(" Or Over X.5") or name.endswith(" Or Under X.5"):
        return "result_and_totals"
    return None


# Families whose two-way complement (Over X / Under X, Yes / No) in the
# same market block corroborates a quote (fix round 3 slice C). 1X2 /
# DC keep their trio rule and AH keeps NO partner concept (pinned);
# totals / DNB / BTTS already resolve through the partners map above,
# so listing them here only covers outcomes that map misses.
_PAIR_FAMILIES = frozenset({
    "totals", "asian_totals", "second_half_goals", "both_halves",
    "halves", "corners", "team_totals", "result_and_totals",
})

# Families whose full block (3+ mutually exclusive outcomes,
# sum(1/v) > 1) corroborates a quote: the block is the market's own
# partition, so a price that fits the partition is corroborated.
# Handicap 3-way trios (one handicap per block), result & totals
# combos (one line per block: 6 outcomes), 2nd Half DC (one trio).
# 1X2 / DC are excluded (their trio rule is authoritative -- an
# incomplete trio is never rescued by a partial partition) and AH is
# excluded (pinned: no partner concept). Goal Bounds is NOT here --
# its ranges overlap, so no partition sum exists; it gets the subset
# rule in _closing_block_prices instead. Excluded Goals is NOT here
# either -- its outcomes are overlapping "not exactly N" events with
# no subset relation, so it has no block-internal check and stays
# unusable (known gap).
_PARTITION_FAMILIES = frozenset({
    "handicap_3way", "result_and_totals", "halves",
})


def _complement(outcome):
    """The two-way complement of an outcome, or None.

    Over X <-> Under X (same line text), Yes <-> No. Anything else
    (a 1X2 side, a DC leg, a Goal Bounds range, an AH side) has no
    complement in this sense.
    """
    if outcome.startswith("Over "):
        return "Under " + outcome[5:]
    if outcome.startswith("Under "):
        return "Over " + outcome[6:]
    if outcome == "Yes":
        return "No"
    if outcome == "No":
        return "Yes"
    return None


def _parse_goal_range(outcome):
    """(lo, hi) inclusive goal-count interval for a Goal Bounds range.

    '0' -> (0, 0); '1' -> (1, 1); '1-3' -> (1, 3); '2-5+' -> (2, 99);
    '5+' -> (5, 99). Returns None for an unparseable range.
    """
    s = str(outcome).strip()
    m = re.match(r"^(\d+)-(\d+)\+?$", s)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return (lo, 99) if s.endswith("+") else (lo, hi)
    m = re.match(r"^(\d+)\+?$", s)
    if m:
        lo = int(m.group(1))
        return (lo, 99) if s.endswith("+") else (lo, lo)
    return None


def _closing_block_prices(pick, prices):
    """(ours, usable, why) for one pick against a snapshot book.

    Corroboration (ORACLE settle_daily.closing_quote_for, verbatim rule):
    1X2 and DC are THREE-leg markets -- the FULL trio must be present and
    sum(1/v) over all three must exceed 1. DNB / totals / BTTS are
    TWO-way markets -- the partner leg must be present and
    1/ours + 1/theirs > 1. A single partner leg of a 1X2 trio does NOT
    corroborate anything (1/ours + 1/partner is below 1 for any real
    three-way price); the earlier adapter version made exactly that
    mistake and marked nearly every 1X2/DC quote unusable.

    Fix round 3 slice C (5 Dec 2026) adds rules AFTER the ones above,
    for the families the fixed engine picks:
    - Complement pair: a two-way market whose complement (Over X /
      Under X, Yes / No) sits in the SAME market block with positive
      overround corroborates (second_half_goals, both_halves, halves,
      corners, team_totals, result_and_totals Yes/No arms).
    - Goal Bounds subset ordering: Goal Bounds ranges OVERLAP (1-3
      and 1-4 both win on 2 goals), so no partition sum exists -- the
      check is the subset ordering instead. A strict subset range must
      carry longer-or-equal odds than every range containing it (a
      subset event is less likely). Validated on the 4 Dec book: 9,061
      nested pairs across 221 Goal Bounds blocks, 0 ordering
      violations. At least one comparable range must be present.
    - Partition: a market whose block carries 3+ mutually exclusive
      outcomes summing to overround > 1 corroborates (Handicap 3-way
      trios, result & totals combos, 2nd Half DC). AH keeps NO partner
      concept (pinned) and 1X2 / DC keep their trio rule -- no new
      rule ever rescues them. Excluded Goals has NO block-internal
      check (its outcomes are overlapping "not exactly N" events with
      no subset relation) and stays unusable -- a known gap, 1 pick
      on the 4 Dec re-run board.

    Block lookup prefers the pick's own market name: (specifier,
    outcome) alone is ambiguous on a real book (a DNB "Home" shares
    both with 1X2 "Home"; Home O/U "Over 0.5" shares both with
    full-time Over/Under "Over 0.5"). A pick with no market name, or
    whose name matches no block, falls back to the first block with
    the specifier + outcome -- the previous behaviour, unchanged.
    """
    fam = family_for_pick(pick)
    outcome = str(pick.get("outcome") or "").strip()
    spec = str(pick.get("specifier") or "")
    name = str(pick.get("market") or "").strip()
    outs = None
    fallback = None
    for (nm, sp), block in prices.items():
        if sp == spec and outcome in block:
            if nm == name or (name and nm.startswith(name + "#")):
                outs = block
                break
            if fallback is None:
                fallback = block
    if outs is None:
        outs = fallback
    if outs is None:
        return None, False, "outcome not on the book at capture time (suspended / withdrawn)"
    ours = outs.get(outcome)
    if fam == "1x2":
        trio = [outs.get(o) for o in ("Home", "Draw", "Away")]
        if any(v is None for v in trio):
            return ours, False, "1x2 incomplete in the snapshot (missing leg)"
        total = sum(1.0 / v for v in trio)
        if total <= 1.0:
            return ours, False, ("1x2 trio complete but implied overround %.3f <= 1 "
                                 "-- feed-swap suspect, quote unusable" % total)
        return ours, True, "1x2 trio complete, implied overround %.3f" % total
    if fam == "double_chance":
        trio = [outs.get(o) for o in ("Home or Draw", "Home or Away", "Draw or Away")]
        if any(v is None for v in trio):
            return ours, False, "dc trio incomplete in the snapshot (missing leg)"
        total = sum(1.0 / v for v in trio)
        if total <= 1.0:
            return ours, False, ("dc trio complete but implied overround %.3f <= 1 "
                                 "-- feed-swap suspect, quote unusable" % total)
        return ours, True, "dc trio complete, implied overround %.3f" % total
    partners = {}
    if fam == "draw_no_bet":
        partners = {"Home": "Away", "Away": "Home"}
    elif fam in ("totals", "asian_totals"):
        if outcome.startswith("Over"):
            partners = {outcome: "Under " + outcome.split(" ", 1)[1]}
        elif outcome.startswith("Under"):
            partners = {outcome: "Over " + outcome.split(" ", 1)[1]}
    elif fam == "btts":
        partners = {"Yes": "No", "No": "Yes"}
    if outcome in partners:
        theirs = outs.get(partners[outcome])
        if theirs is None:
            return ours, False, "partner leg absent -- quote uncorroborated"
        overround = 1.0 / ours + 1.0 / theirs
        if overround <= 1.0:
            return ours, False, ("pair complete but implied overround %.3f <= 1 "
                                 "-- feed-swap suspect, quote unusable" % overround)
        return ours, True, "pair complete, implied overround %.3f" % overround
    if fam in _PAIR_FAMILIES:
        comp = _complement(outcome)
        if comp is not None:
            theirs = outs.get(comp)
            if theirs is None:
                return ours, False, "partner leg absent -- quote uncorroborated"
            overround = 1.0 / ours + 1.0 / theirs
            if overround <= 1.0:
                return ours, False, ("pair complete but implied overround %.3f <= 1 "
                                     "-- feed-swap suspect, quote unusable" % overround)
            return ours, True, "pair complete, implied overround %.3f" % overround
    if fam == "goal_bounds":
        ours_range = _parse_goal_range(outcome)
        if ours_range is None:
            return ours, False, ("goal-bounds range %r unparseable "
                                 "-- quote uncorroborated" % outcome)
        comparable = 0
        for other, other_odds in outs.items():
            if other == outcome:
                continue
            r = _parse_goal_range(other)
            if r is None:
                continue
            if (ours_range[0] >= r[0] and ours_range[1] <= r[1]
                    and ours_range != r):
                # Ours is a strict subset of the other range: ours is
                # less likely, so its odds must be longer (or equal).
                comparable += 1
                if ours < other_odds - 0.01:
                    return ours, False, ("goal-bounds subset ordering violated: "
                                         "%r @%.2f is shorter than containing range "
                                         "%r @%.2f -- feed-swap suspect, quote "
                                         "uncorroborated" % (outcome, ours, other, other_odds))
            elif (r[0] >= ours_range[0] and r[1] <= ours_range[1]
                    and ours_range != r):
                # The other range is a strict subset of ours: ours must
                # be shorter (or equal).
                comparable += 1
                if ours > other_odds + 0.01:
                    return ours, False, ("goal-bounds subset ordering violated: "
                                         "%r @%.2f is longer than contained range "
                                         "%r @%.2f -- feed-swap suspect, quote "
                                         "uncorroborated" % (outcome, ours, other, other_odds))
        if comparable == 0:
            return ours, False, ("goal-bounds range has no comparable range in "
                                 "the block -- quote uncorroborated")
        return ours, True, ("goal-bounds subset ordering holds across %d "
                            "comparable ranges" % comparable)
    if fam in _PARTITION_FAMILIES and len(outs) >= 3:
        total = sum(1.0 / v for v in outs.values())
        if total <= 1.0:
            return ours, False, ("partition implies no overround (%.3f) "
                                 "-- feed-swap suspect, quote uncorroborated" % total)
        return ours, True, ("partition complete (%d outcomes), implied "
                            "overround %.3f" % (len(outs), total))
    return ours, False, f"no partner concept for family {fam!r} -- price published, excluded from CLV mean"


def closing_quote_for(pick, prices):
    """(odds, usable, why) for one pick against a snapshot's price book.

    Usable only when the market's full corroborating set is present AND
    its implied overround exceeds 1 (ORACLE rule above). Families with
    no partner concept are published but unusable -- never a fake CLV.
    """
    ours, usable, why = _closing_block_prices(pick, prices)
    if ours is None:
        return None, False, why
    if not usable:
        return ours, False, why
    return ours, True, f"corroborated ({why})"


def resolve_market_id(market_id, market_name, spec, picks):
    """Payload market id, or a due pick's market_id as fallback.

    Live payloads always carry ids, so the fallback never fires
    there. It exists for id-less payloads (synthetic/legacy): the
    pick-only writers stamped entries with the verdict's market_id,
    and match_closing_price keys on market_id, so without the fallback
    a full-book entry from an id-less payload would never match its
    own due pick. Non-pick markets keep the payload's id (None when
    absent) -- a later pick for them can only match by id when the
    payload carried one, which live payloads always do.
    """
    if market_id is not None and str(market_id) != "":
        return market_id
    for p in picks:
        v = p[0] if isinstance(p, tuple) else p
        if not isinstance(v, dict):
            continue
        if (str(v.get("market") or "") == str(market_name or "")
                and str(v.get("specifier") or "") == str(spec or "")):
            return v.get("market_id")
    return market_id


def capture_due(verdicts, now, window_min=DEFAULT_WINDOW_MIN, fetch=fetch_event):
    """Capture closing rows for due verdicts. Returns list of row dicts.

    FULL-BOOK capture (fix round 3 slice C): the due verdicts decide
    WHICH EVENTS are due, but every active outcome of every market on
    the fetched book gets a row -- not just the due pick. The 4 Dec
    pick-only capture recorded exactly one shape per fixture, so a
    re-run pick on a different shape had no closing price (5 of 110
    matched). A row per outcome makes any later pick matchable; the
    fetch already returns the whole payload, so this costs no extra
    API call. Rows keep the historical shape; rows for non-pick
    outcomes carry odds_taken None (no board price was taken on them)
    and market_family from family_for_market() (None for an unknown
    market -- published unusable, never guessed). The due pick's own
    row is identical to before (odds_taken = the verdict's odds).
    """
    rows = []
    by_event = {}
    for v, ko, mins in due_verdicts(verdicts, now, window_min):
        by_event.setdefault(v.get("eventId"), []).append((v, ko, mins))
    for event_id, picks in by_event.items():
        payload = fetch(event_id)
        if payload is None:
            continue  # retried next tick
        prices = book_prices(payload)
        taken_by_key = {}
        for v, _ko, _mins in picks:
            taken_by_key[(str(v.get("market_id") or ""),
                          str(v.get("specifier") or ""),
                          str(v.get("outcome") or "").strip())] = v.get("odds")
        ko = picks[0][1]
        mins = picks[0][2]
        seen_at = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        ko_utc = ko.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        for market_id, market_name, spec, outcome, _book_odds in iter_book_outcomes(payload):
            pick = {"market": market_name, "market_id": market_id,
                    "market_family": family_for_market(market_name, market_id),
                    "specifier": spec, "outcome": outcome}
            odds, usable, why = closing_quote_for(pick, prices)
            if odds is None:
                continue  # outcome off the book: no row (missing is not zero)
            rows.append({
                "eventId": event_id,
                "market": market_name, "market_family": pick["market_family"],
                "market_id": resolve_market_id(market_id, market_name, spec, picks),
                "specifier": spec,
                "outcome": outcome,
                "odds_closing": odds,
                "odds_taken": taken_by_key.get(
                    (str(market_id or ""), str(spec or ""), str(outcome).strip())),
                "usable": usable, "usable_why": why,
                "seen_at": seen_at,
                "kickoff_utc": ko_utc,
                "minutes_to_ko": round(mins, 1),
                "source": "sportybet:close",
            })
    return rows


def _existing_close_keys(out_path):
    """(eventId, market_id, specifier, outcome, odds_closing) keys
    already in a closing jsonl file (for the append dedupe in main).

    A corrupt/unparseable line is skipped, never fatal: the dedupe is
    best-effort, and a missed key only re-appends a duplicate row.
    """
    keys = set()
    if not os.path.exists(out_path):
        return keys
    try:
        with open(out_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                keys.add((r.get("eventId"), str(r.get("market_id") or ""),
                          str(r.get("specifier") or ""),
                          str(r.get("outcome") or "").strip(),
                          r.get("odds_closing")))
    except OSError:
        return set()
    return keys


def latest_closing(rows, event_id, market_id=None, specifier=None, outcome=None):
    """Latest closing row for a candidate strictly before its kickoff.

    rows: closing_odds/<date>.jsonl rows. Returns the row or None.
    Undated rows and rows at/after kickoff are dropped (ORACLE window rule).
    """
    best = None
    best_at = None
    for r in rows or []:
        if r.get("eventId") != event_id:
            continue
        if market_id is not None and str(r.get("market_id") or "") != str(market_id):
            continue
        if specifier is not None and str(r.get("specifier") or "") != str(specifier or ""):
            continue
        if outcome is not None and str(r.get("outcome") or "").strip() != str(outcome).strip():
            continue
        seen = oclv.parse_utc(r.get("seen_at"))
        ko = oclv.parse_utc(r.get("kickoff_utc"))
        if seen is None or ko is None or seen >= ko:
            continue
        if best_at is None or seen > best_at:
            best, best_at = r, seen
    return best


def movement(odds_open, odds_close):
    """Price movement from the OPENING price to the close.

    (odds_open - close) / odds_open. odds_open is G.O.A.T.'s own
    opening price (the stamped odds_open -- see odds_open.py -- falling
    back to the events.json first scrape), NOT the board price. None when
    either price is unusable; never 0 by default.
    """
    o, c = _num(odds_open), _num(odds_close)
    if o is None or c is None or o <= 1.0 or c <= 1.0:
        return None
    return (o - c) / o


def main(argv=None):
    ap = argparse.ArgumentParser(description="Capture closing odds for due fixtures (T-20m window).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--window-min", type=float, default=DEFAULT_WINDOW_MIN)
    ap.add_argument("--now", default=None, help="ISO UTC now (default: real now)")
    ap.add_argument("--extra-verdicts", action="append", default=[],
                    help="additional verdicts file(s) to capture for (repeatable, "
                         "relative to --run-dir unless absolute); the 22:00 early "
                         "pass writes early_verdicts.json, whose 00:00-06:00 "
                         "fixtures the sweep otherwise never sees, so their CLV "
                         "would fall back to the football-data consensus only")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    date = os.path.basename(os.path.normpath(args.run_dir))
    if not os.path.exists(verdicts_path):
        # Board not produced yet (normal before ~05:00): keep going on
        # --extra-verdicts alone (the early pass's fixtures). Only when
        # there are no extra verdicts either is there nothing to do.
        print(f"closing capture: no board yet at {verdicts_path}; using extra verdicts only.")
        verdicts = []
    else:
        with open(verdicts_path) as f:
            verdicts = json.load(f)
        if isinstance(verdicts, dict):
            verdicts = verdicts.get("verdicts") or []
    for extra in args.extra_verdicts:
        extra_path = extra if os.path.isabs(extra) else os.path.join(args.run_dir, extra)
        if not os.path.exists(extra_path):
            continue  # an early-pass file that does not exist yet is normal
        with open(extra_path) as f:
            extra_verdicts = json.load(f)
        if isinstance(extra_verdicts, dict):
            extra_verdicts = extra_verdicts.get("verdicts") or []
        verdicts.extend(extra_verdicts)
    now = (datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
           else datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    rows = capture_due(verdicts, now, window_min=args.window_min)
    out_dir = os.path.join(args.run_dir, "closing_odds")
    out_path = os.path.join(out_dir, f"{date}.jsonl")
    # Full-book capture repeats every outcome every tick: skip a row
    # whose (event, market, specifier, outcome, odds) is already in
    # the file, so an unchanged price is written once, not once per
    # tick. (Caveat, documented in the module docstring: a price that
    # moves away and back to an earlier value writes no new row, so
    # the close reads one tick stale. The T-30 snapshot is exact.)
    if os.path.exists(out_path):
        seen = _existing_close_keys(out_path)
        rows = [r for r in rows
                if (r.get("eventId"), str(r.get("market_id") or ""),
                    str(r.get("specifier") or ""),
                    str(r.get("outcome") or "").strip(),
                    r.get("odds_closing")) not in seen]
    print(f"closing capture: {len(rows)} rows for {len({r['eventId'] for r in rows})} fixtures "
          f"(window {args.window_min} min, now {now.isoformat()})")
    for r in rows:
        print(f"  {r['eventId']} {r['market_family']} {r['outcome']} close {r['odds_closing']} "
              f"taken {r['odds_taken']} usable={r['usable']} ({r['usable_why']})")
    if args.dry_run or not rows:
        return 0
    os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "a") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"-> appended to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
