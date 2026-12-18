#!/usr/bin/env python3
"""goat_verifier_rederive.py — P2 independent re-derivation (C1 §3.3, D1–D12).

Re-derives every slip leg from RAW inputs (events.json sweep packet,
gismo enrichment aggregates, live inventory, football-data derived tables)
and compares against the verdicts. Verdict fields are the COMPARISON
TARGET, never an input (review H3 — this is what would have caught
Bradford: re-deriving arithmetic from the verdicts' own broken fields
checks the arithmetic, which was never the broken part).

INDEPENDENCE (ORACLE D20): stdlib only. ZERO imports from the analysis
path, from validate_board.py, from verify_board.py, or from any other
GOAT AI module. Every formula is implemented from scratch in this file
(Poisson probabilities, margin-removed de-vig, the rule-25 EV edge,
half-win rates, shrinkage). The p_mm model lives in
goat_verifier_market_model.py, which is itself self-contained; this file
imports only that one sibling module (the market model is part of the
verifier, not the analysis).

Each check produces AGREE, DISAGREE, or CANNOT_DERIVE (raw data missing).
CANNOT_DERIVE never invents data and never triggers a swap — a swap needs
a BETTER derivation, not an absent one.

Known limits, stated honestly:
- The half-level re-derivation consumes the acquisition step's cached
  aggregates (goal_timing_halves from gismo stats_season_fixtures), the
  same limitation as the A6 slice: a verifier-side re-fetch would need
  the played-match ID lists only the acquisition step holds. Where the
  cached aggregates are absent the leg is UNVERIFIABLE, not guessed.
- D4 (combined score) re-derives the DELTA, not the absolute mapping:
  the analysis's edge/confidence component maps are not published
  inputs, so the re-derived combined score is the recorded score plus
  0.30 x (re-derived edge - recorded edge) + 0.30 x (re-derived
  probability - recorded probability, in points). Under v4 (NE1) the
  edges are the calibrated edges; the D4 delta is basis-invariant for
  the same leg (see rederived_combined_score), and the re-derived edge
  is judged on the margin-removed implied probability of the leg's
  market, from the live inventory.
- Verdicts on the 1 Dec board carry no market_family / raw_prob /
  p_win / p_draw (B1 fields not yet recorded). The re-derivation
  therefore infers the family from the market name and reads the
  recorded probability from implied_prob (percent) with a raw_prob
  fallback, and treats missing p_win/p_draw on DNB/DC verdicts as a
  D2/D3 DISAGREE (missing structured fields), per rule 25. When B1
  lands, the same code reads the canonical fields first.
"""

import math
import re

from .goat_verifier_market_model import (
    devig_1x2, devig_1x2_with_meta, devig_two_way, ev_at_p, fit_lambdas,
    model_total_over, p_mm_for_market, poisson_pmf,
)

MAX_GOALS = 12
SHRINK_K_HALVES = 5.0
SHRINK_K_FD = 10.0

# Canonical families the re-derivation supports. Anything else is
# CANNOT_DERIVE for the probability checks (the leg is labelled, never
# swapped on missing derivation).
SUPPORTED_FAMILIES = {
    "1x2", "draw_no_bet", "double_chance", "totals", "asian_totals",
    "team_totals", "asian_handicap", "btts", "halves", "both_halves",
    "corners", "goal_bounds", "result_and_totals",
}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def shrink(value, mean, n, k):
    if n is None or n <= 0:
        return mean
    return (n * value + k * mean) / (n + k)


def parse_line(text):
    if text is None:
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)", str(text))
    return float(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# Specifier normalisation (NE12, 2 Dec 2026)
#
# Root cause (NE3 finding): verdicts record specifier "total=3.5" (and
# friends) while the captured events.json inventory splits those markets
# into per-line entries with NO specifier key at all — the line lives
# only in the outcome names ("Over 3.5") or the entry desc ("Asian
# Handicap -2", "Both Halves Under 1.5"). find_market() required exact
# specifier equality, so every lined leg looked absent from the live
# inventory and D7/S4 fired on 35/40 slice-1 legs. (The live Bookie
# API does carry the specifier — the 2 Dec booking bound total=/hcp=
# legs — so the capture shape, not the site, is what drops it.)
#
# Rules, all enforced by specifier_matches() and used by find_market(),
# _bind_by_name() (D7 no-id path, D8) and the booking bind in
# book_main_slips.py (which carries a local copy: that script is
# standalone and must not import the verifier):
#   * exact string equality wins first (the live-API shape);
#   * otherwise both sides reduce to (kind, line) and the lines must
#     be EQUAL — a line NEVER matches a different line (3.5 never
#     matches 2.5 or 4.5);
#   * a line-free verdict (""/None) keeps matching by market+outcome
#     as before;
#   * a lined verdict against an entry whose line cannot be parsed
#     fails CLOSED (no match) rather than guessing.
# ---------------------------------------------------------------------------

_SPEC_KV_RE = re.compile(r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$")
_SPEC_BARE_RE = re.compile(r"^(-?\d+(?:\.\d+)?)$")
_OVER_UNDER_OUTCOME_RE = re.compile(r"^(Over|Under)\s+(-?\d+(?:\.\d+)?)$")
_HCP_PAREN_OUTCOME_RE = re.compile(r"^(Home|Away)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*\)$")
_HCP_BARE_OUTCOME_RE = re.compile(r"^(Home|Away)\s+([+-]\d+(?:\.\d+)?)$")
_ASIAN_HCP_DESC_RE = re.compile(r"Asian Handicap\s+([+-]?\d+(?:\.\d+)?)")
_EURO_HCP_SPEC_RE = re.compile(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$")
_EURO_HCP_OUTCOME_RE = re.compile(r"^(?:Home|Draw|Away)\s*\(\s*(\d+)\s*:\s*(\d+)\s*\)$")
_EURO_HCP_DESC_RE = re.compile(r"^Handicap\s+(\d+)\s*:\s*(\d+)$")
_TOTAL_DESC_RE = re.compile(r"(?:Over|Under)\s+(-?\d+(?:\.\d+)?)")


def parse_specifier_line(specifier):
    """(kind, line) for a verdict/bookAs specifier, or (None, None).

    kind is "total" or "hcp"; line is the float. Accepted spellings:
    "total=3.5", "line=3.5", "hcp=-2", and a bare number ("3.5",
    "2.5" — the spelling the verifier's own fixtures use for
    Over/Under markets). "" / None is line-free. Anything else is
    unparseable and returns (None, None); the caller must then fall
    back to exact string equality, never to a guessed line."""
    if specifier is None:
        return None, None
    text = str(specifier).strip()
    if not text:
        return None, None
    m = _EURO_HCP_SPEC_RE.match(text)
    if m:
        # European handicap starting score, home-relative difference.
        # The exact outcome ("Home (1:0)") is checked by callers, so
        # 1:0 cannot bind a 2:1 entry offering a different outcome.
        return "hcp", float(int(m.group(1)) - int(m.group(2)))
    m = _SPEC_KV_RE.match(text)
    if m:
        return ("total" if m.group(1) in ("total", "line") else "hcp",
                float(m.group(2)))
    m = _SPEC_BARE_RE.match(text)
    if m:
        return "total", float(m.group(1))
    return None, None


def _entry_line_from_outcome(outcome):
    """(kind, home-relative line) parsed from one outcome name.

    "Over 3.5"/"Under 3.5" -> ("total", 3.5). "Home (+1.5)" /
    "Away (-1.5)" and "Home -1.5" / "Away +1.5" -> ("hcp", home-
    relative value): an Away outcome's signed number is negated,
    because the verdict's hcp= specifier is home-relative (hcp=-2
    is "Away (+2.0)"). European handicap outcomes carry the starting
    score ("Home (1:0)" -> hcp +1). Deliberately narrow: "1-4"
    (Goal Bounds) and "2+" (GG/NG) carry no line under these shapes
    and return (None, None)."""
    if outcome is None:
        return None, None
    text = str(outcome).strip()
    m = _OVER_UNDER_OUTCOME_RE.match(text)
    if m:
        return "total", float(m.group(2))
    m = _HCP_PAREN_OUTCOME_RE.match(text)
    if m:
        value = float(m.group(2))
        return "hcp", value if m.group(1) == "Home" else -value
    m = _HCP_BARE_OUTCOME_RE.match(text)
    if m:
        value = float(m.group(2))
        return "hcp", value if m.group(1) == "Home" else -value
    m = _EURO_HCP_OUTCOME_RE.match(text)
    if m:
        return "hcp", float(int(m.group(1)) - int(m.group(2)))
    return None, None


def entry_specifier_line(market, outcome=None):
    """(kind, line) for one inventory entry, or (None, None).

    Sources, in order: the entry's own specifier field when present
    (the live Bookie API shape — "total=3.5" / "hcp=-2" / "2.5");
    the entry's OWN outcome keys (a per-line entry's outcomes all
    carry the same line: "Over 3.5"/"Under 3.5" -> 3.5 — the line is
    read off the entry, never off the verdict's outcome string, so a
    2.5 entry cannot pose as a 3.5 entry); the entry's desc/name
    ("Asian Handicap -2", "Both Halves Under 1.5" — the captured
    events.json shape, whose per-line entries carry no specifier key
    at all). A present but unparseable specifier is authoritative:
    the entry declares a line we cannot read, so no line is guessed
    from outcome/desc."""
    market = market or {}
    spec = market.get("specifier")
    if spec is not None and str(spec).strip() != "":
        kind, line = parse_specifier_line(spec)
        if kind is not None:
            return kind, line
        return None, None
    outcomes = market.get("outcomes")
    keys = []
    if isinstance(outcomes, dict):
        keys = [k for k in outcomes.keys() if isinstance(k, str)]
    elif isinstance(outcomes, list):
        keys = [o.get("name") for o in outcomes
                if isinstance(o, dict) and isinstance(o.get("name"), str)]
    if outcome is not None and outcome in keys:
        # The verdict's outcome is offered by this entry: its line is
        # the entry's line.
        kind, line = _entry_line_from_outcome(outcome)
        if kind is not None:
            return kind, line
    if keys:
        # Otherwise the entry's line is whatever its outcome keys
        # agree on; disagreement (or no parseable key) means the line
        # cannot be established — fail closed.
        parsed = {_entry_line_from_outcome(k) for k in keys}
        parsed.discard((None, None))
        if len(parsed) == 1:
            return parsed.pop()
        if parsed:
            return None, None
    for text in (market.get("desc"), market.get("name")):
        if not text:
            continue
        m = _ASIAN_HCP_DESC_RE.search(str(text))
        if m:
            return "hcp", float(m.group(1))
        m = _EURO_HCP_DESC_RE.match(str(text).strip())
        if m:
            return "hcp", float(int(m.group(1)) - int(m.group(2)))
        m = _TOTAL_DESC_RE.search(str(text))
        if m:
            return "total", float(m.group(1))
    return None, None


def specifier_matches(want, market, outcome=None):
    """True when a verdict specifier identifies this inventory entry.

    Exact string equality wins first (the live-API shape, where the
    entry carries the specifier verbatim). Otherwise both sides are
    reduced to (kind, line) and the lines must be equal — a line NEVER
    matches a different line. A line-free verdict (""/None) matches
    by market+outcome as before. A lined verdict against an entry
    whose line cannot be parsed fails closed (no match)."""
    market = market or {}
    entry_spec = market.get("specifier")
    if entry_spec is not None and str(entry_spec).strip() != "":
        if str(entry_spec) == str(want):
            return True
    want_kind, want_line = parse_specifier_line(want)
    if want_kind is None:
        if want is None or str(want).strip() == "":
            return True  # line-free: market+outcome decides
        # Unparseable non-empty specifier: only the exact match above
        # could have saved it, and it failed.
        return False
    entry_kind, entry_line = entry_specifier_line(market, outcome)
    if entry_kind is None:
        return False
    return entry_kind == want_kind and abs(entry_line - want_line) < 1e-9


def _parse_goal_bounds(text):
    """A Goal Bounds outcome as (lo, hi), hi None for an open tail.

    "N" -> (N, N); "N-M" and "N-M+" -> (N, M); "N+" -> (N, None).
    Returns None when the outcome parses as none of these."""
    text = (text or "").strip()
    m = re.match(r"^(\d+)\s*-\s*(\d+)\+?$", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.match(r"^(\d+)\+$", text)
    if m:
        return int(m.group(1)), None
    m = re.match(r"^(\d+)$", text)
    if m:
        return int(m.group(1)), int(m.group(1))
    return None


def poisson_over(lam, line):
    """P(Over line) for a Poisson total with mean lam (whole lines: win +
    1/2 push; quarter lines: split across neighbours)."""
    if lam is None or line is None:
        return None
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        p_win = 1.0 - sum(poisson_pmf(k, lam) for k in range(whole + 1))
        return p_win + 0.5 * poisson_pmf(whole, lam)
    frac = line - math.floor(line)
    if abs(frac - 0.5) < 1e-9:
        n = int(math.floor(line)) + 1
        return 1.0 - sum(poisson_pmf(k, lam) for k in range(n))
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        lo = math.floor(line) if abs(frac - 0.25) < 1e-9 else line - 0.25
        return 0.5 * (poisson_over(lam, lo) + poisson_over(lam, lo + 0.5))
    return None


def poisson_win_half(lam_for, lam_against):
    total = 0.0
    for x in range(MAX_GOALS + 1):
        px = poisson_pmf(x, lam_for)
        for y in range(x):
            total += px * poisson_pmf(y, lam_against)
    return total


def is_under_direction(family, market, outcome):
    """Under-direction, re-implemented here (not imported) from the rule-17
    semantics: totals-family markets with an Under outcome, Both Halves
    Under 1.5 Yes, Both Halves Over No, BTTS/GG No, low Goal Bounds
    ranges. Mirrors validate_board.is_under's rules; kept local so the
    re-derivation shares no code with P1."""
    m, o = (market or ""), str(outcome or "")
    fam = (family or "").strip().lower()
    if "Both Halves Under" in m and o == "Yes":
        return True
    if "Both Halves Over" in m and o == "No":
        return True
    # F-250 (10 Dec 2026): an "Or Under" combo ("Home Team Or Under
    # X.5" / Yes) wins on the Under leg alone, so it is Under-direction
    # even though the outcome is just "Yes" and no family/outcome arm
    # below sees it. Any market whose name contains "Or Under" counts.
    if "Or Under" in m:
        return True
    if any(marker in m for marker in ("GG/NG", "BTTS", "Both Teams")):
        oc = o.replace(" ", "").lower()
        if oc == "no" or oc.endswith("&no"):
            return True
    if fam in ("totals", "asian_totals", "team_totals") and o.startswith("Under"):
        return True
    if ("Total" in m or "Over/Under" in m or "O/U" in m) and "Under" in o:
        return True
    # The "Over N.N Goals" / "Under N.N Goals" market-name form (as
    # written in swap records) carries neither "Total" nor "Over/Under":
    # an Under outcome on it is Under-direction. Landing fix 2 Dec 2026
    # (the verifier-agent's Under-swap refusal missed it because
    # infer_family returned None and this clause did not exist).
    if re.match(r"^(Over|Under)\s+\d", m) and o.startswith("Under"):
        return True
    if "Goal Bounds" in m and o.replace(" ", "") in ("0-1", "0-2", "0", "1-2"):
        return True
    if "Result" in m and "Total Goals" in m and "Under" in o:
        return True
    # "To Score In Both Halves No": the team fails to score in at least
    # one half — a low-goals (Under-direction) outcome. NE5: this clause
    # was missing here (validate_board.is_under has it); without it the
    # Goal Verifier swapped 7 legs onto Both-Halves-No targets that P1's
    # R17 then rejected and reverted.
    if "To Score In Both Halves" in m and o == "No":
        return True
    # "Home/Away To Win Either Half No": wins neither half —
    # Under-direction (14 Dec 2026; validate_board.is_under and
    # p0_live already carry it, this mirror was missing it, so the
    # verifier could swap onto / keep such a leg unlabelled).
    if "To Win Either Half" in m and o == "No":
        return True
    return False


def infer_family(market, outcome=""):
    """Canonical family from a market name (used when the verdict carries
    no market_family, as on the 1 Dec board). Returns None when the name
    maps to no canonical family."""
    n = market or ""
    if "Win Either Half" in n or "Win Both Halves" in n:
        return "halves"
    if "Both Halves" in n or "To Score In Both Halves" in n:
        return "both_halves"
    if "Draw No Bet" in n or "No Bet" in n:
        return "draw_no_bet"
    if "Double Chance" in n or re.search(r"\bDC\b", n):
        return "double_chance"
    if "Goal Bounds" in n:
        return "goal_bounds"
    if "To Qualify" in n:
        return "to_qualify"
    if "Corner" in n:
        return "corners"
    if any(k in n.lower() for k in ("card", "booking", "sending off", "shot", "foul", "offside")):
        return "cards_shots_fouls_offsides"
    if "Handicap" in n:
        return "asian_handicap"
    if "1X2" in n:
        return "1x2"
    # D5 fix (3 Dec 2026): the OR-markets ("Home/Away/Draw Team Or
    # Over/Under X.5", "Or GG", "Or Any Clean Sheet") are result-or-X
    # combos — they map to result_and_totals, never None.
    if " Or " in n and ("Over" in n or "Under" in n or "GG" in n or "Clean Sheet" in n):
        return "result_and_totals"
    if "GG/NG" in n or "BTTS" in n or "Both Teams" in n:
        return "btts"
    if "Team Total" in n or "Home O/U" in n or "Away O/U" in n:
        return "team_totals"
    if "Asian Total" in n:
        return "asian_totals"
    # The "Over N.N Goals" / "Under N.N Goals" market-name form (as
    # written in swap records): a match totals market. Landing fix
    # 2 Dec 2026 — previously returned None, so is_under_direction
    # missed Under swaps in that form.
    if re.match(r"^(Over|Under)\s+\d", n):
        return "totals"
    if "Over/Under" in n or "O/U" in n or "Total" in n:
        return "totals"
    if ("1X2" in n or "HT/FT" in n) and "Total" in n:
        return "result_and_totals"
    if "Result" in n and "Total" in n:
        return "result_and_totals"
    return None


def recorded_probability(verdict):
    """The verdict's recorded probability as a fraction, or None.

    Prefers raw_prob (B1 canonical field) then implied_prob (percent on
    the 1 Dec board); Win Either Half composes from p_win_h1/p_win_h2
    when both are present. This is the COMPARISON TARGET, never an input
    to any re-derivation."""
    market = verdict.get("market") or ""
    if "Win Either Half" in market:
        p1, p2 = _num(verdict.get("p_win_h1")), _num(verdict.get("p_win_h2"))
        if p1 is not None and p2 is not None and 0.0 <= p1 <= 1.0 and 0.0 <= p2 <= 1.0:
            return 1.0 - (1.0 - p1) * (1.0 - p2)
    raw = _num(verdict.get("raw_prob"))
    if raw is not None:
        return raw / 100.0 if raw > 1.0 else raw
    imp = _num(verdict.get("implied_prob"))
    if imp is not None:
        return imp / 100.0 if imp > 1.0 else imp
    return None


def recorded_edge(verdict):
    """Recorded edge in points (raw_edge, else value_edge)."""
    edge = _num(verdict.get("raw_edge"))
    if edge is not None:
        return edge
    return _num(verdict.get("value_edge"))


def find_1x2(event):
    """Plain 1X2 outcomes dict from an event's market inventory, or None."""
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    for market in markets:
        if not isinstance(market, dict):
            continue
        if str(market.get("id")) == "1" and market.get("name") == "1X2":
            outcomes = market.get("outcomes")
            if isinstance(outcomes, dict):
                return outcomes
    return None


def _goal_bounds_range_keys(outcome):
    """Exact-total keys covered by a Goal Bounds range outcome.
    Independent re-implementation (D20) — same mapping as the
    analysis path, re-derived here so the verifier stays a second
    engine. A test pins that the two agree."""
    oc = str(outcome).strip()
    exact = ("0", "1", "2", "3", "4", "5+")
    if oc.endswith("+") and "-" not in oc:
        lo = int(oc[:-1])
        return tuple(k for k in exact if k == "5+" or int(k) >= lo)
    if "-" in oc:
        a, b = oc.split("-", 1)
        lo = int(a)
        if b.endswith("+"):
            return tuple(k for k in exact if k == "5+" or int(k) >= lo)
        hi = int(b)
        return tuple(k for k in exact if k != "5+" and lo <= int(k) <= hi)
    return (oc,)


def _book_partition_keys(outcomes):
    """The exact-total partition a Goal Bounds-style market offers,
    as a tuple of keys in ascending order (match totals:
    ("0","1","2","3","4","5+"); team totals: ("0","1","2","3+")),
    or None when no complete partition is offered.

    Independent re-implementation (D20) of the analysis path's
    partition rule (Fix 1): exact singles contiguous from "0" plus
    exactly one open tail ("N+") whose lower bound is one past the
    largest single. A test pins agreement with the analysis helper
    on real markets."""
    if not isinstance(outcomes, dict):
        return None
    singles = []
    tails = []
    for key in outcomes:
        k = str(key).strip()
        if k.isdigit():
            singles.append(int(k))
        elif k.endswith("+") and "-" not in k and k[:-1].isdigit():
            tails.append((int(k[:-1]), k))
    if not singles:
        return None
    singles = sorted(set(singles))
    if singles[0] != 0 or singles != list(range(singles[-1] + 1)):
        return None
    # The tail is the bare "N+" with N exactly one past the largest
    # single; any OTHER bare "N+" outcome is a range outcome, not a
    # partition key (same rule as the analysis path).
    tail_key = None
    for tail_lo, key in tails:
        if tail_lo == singles[-1] + 1:
            tail_key = key
    if tail_key is None:
        return None
    return tuple(str(x) for x in singles) + (tail_key,)


def _book_range_keys(outcome, partition_keys):
    """Exact-total keys of `partition_keys` fully covered by a Goal
    Bounds range outcome, or None when the range cannot be resolved
    exactly off that partition (a range cutting through the open
    tail, e.g. "1-3" against ("0","1","2","3+")). Independent
    re-implementation (D20) of the analysis path's rule; on the match
    partition it agrees exactly with _goal_bounds_range_keys (pinned
    by test). The "+" reading here is OPEN-ended ("1-3+" = [1, inf)),
    matching the engine and the book's own prices (team "1-3+" @1.18
    is P(>=1), not P(1..3)) — NOT the closed reading _parse_goal_bounds
    gives, which the old Poisson branch used."""
    oc = str(outcome).strip()
    if oc.endswith("+") and "-" not in oc:
        if not oc[:-1].isdigit():
            return None
        lo, hi = int(oc[:-1]), None
    elif "-" in oc:
        a, b = oc.split("-", 1)
        if not a.isdigit():
            return None
        lo = int(a)
        if b.endswith("+"):
            if not b[:-1].isdigit():
                return None
            hi = None
        else:
            if not b.isdigit():
                return None
            hi = int(b)
    elif oc.isdigit():
        lo = hi = int(oc)
    else:
        return None
    covered = []
    for k in partition_keys:
        k = str(k).strip()
        if k.endswith("+") and "-" not in k and k[:-1].isdigit():
            klo, khi = int(k[:-1]), None
        elif k.isdigit():
            klo = khi = int(k)
        else:
            return None
        if klo >= lo and (hi is None or (khi is not None and khi <= hi)):
            covered.append(k)
            continue
        if (hi is None or klo <= hi) and (khi is None or khi >= lo):
            return None
    if not covered:
        return None
    return tuple(covered)


def _margin_removed_implied_for_market(market, outcome):
    """Margin-removed implied probability (fraction) of one outcome in
    a live market entry. Independent re-implementation (D20) — same
    grouping as the analysis path, re-derived here: Double Chance
    markets de-vig by sum/2 (their outcomes overlap); Goal Bounds
    ranges de-vig over the exact-total partition in the same market;
    Excluded Goals markets de-vig by sum/(K-1) — each outcome is
    "total goals will NOT be exactly N", and the N's partition the
    exact totals, so the fair probabilities sum to K-1, not 1 (5 Dec
    Slice 5 Part A fix, mirrored from the engine — the old
    partition de-vig showed 18.7% on a 1.03 shot instead of 88.8%);
    everything else de-vigs over the market's own outcomes. Dead /
    suspended odds (0.0 in the live inventory) return None instead
    of raising, so a suspended outcome skips the market rather than
    aborting the leg. Returns None when it cannot be derived. A test
    pins that this agrees with goat_scoring.
    margin_removed_implied_for_market on sample markets.

    FIX 1 (6 Dec 2026): the Goal Bounds partition is read off the
    market itself (_book_partition_keys) instead of the hardcoded
    6-key match partition, so team markets ("Goal Bounds - Home" /
    "- Away", partition 0,1,2,3+) de-vig over their own partition
    instead of returning None.
    """
    if not isinstance(market, dict):
        return None
    outcomes = market.get("outcomes") or {}
    if not isinstance(outcomes, dict) or outcome not in outcomes:
        return None
    # Dead/suspended odds (0.0) cannot be de-vigged — return None
    # (the engine's market-level path does the same; the list-level
    # margin_removed_implied raises ValueError here).
    try:
        _odds = [float(v) for v in outcomes.values()]
    except (TypeError, ValueError):
        return None
    if any(o <= 1.0 or o != o for o in _odds):
        return None
    name = str(market.get("name") or "")
    if name.startswith("Goal Bounds"):
        part = _book_partition_keys(outcomes)
        if part is None:
            return None
        try:
            inv = sum(1.0 / float(outcomes[k]) for k in part)
        except (TypeError, ValueError):
            return None
        if any(float(outcomes[k]) <= 1.0 for k in part):
            return None
        exact = {k: (1.0 / float(outcomes[k])) / inv for k in part}
        keys = _book_range_keys(outcome, part)
        if keys is None:
            return None
        return sum(exact[k] for k in keys)
    keys = list(outcomes.keys())
    if "Excluded" in name:
        # Overlapping outcomes: fair probs sum to K-1, not 1.
        if len(keys) < 2:
            return None
        inv = sum(1.0 / float(outcomes[k]) for k in keys)
        return (1.0 / float(outcomes[outcome])) / (inv / (len(keys) - 1))
    overlap = "Double Chance" in name
    inv = sum(1.0 / float(outcomes[k]) for k in keys)
    denom = inv / 2.0 if overlap else inv
    return (1.0 / float(outcomes[outcome])) / denom


def find_market(event, market_id, specifier=None, outcome=None):
    """A market entry from the live inventory by (id, specifier, outcome),
    or None. This is the live-bindability check (D7): a swap target must
    be findable here. Specifier matching is normalised (NE12): exact
    string equality wins, otherwise the verdict specifier ("total=3.5")
    must equal the entry's line parsed from its specifier field, its
    matched outcome name or its desc — a line never matches a different
    line, and a line-free verdict matches by market+outcome as before.
    See specifier_matches()."""
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    for market in markets:
        if not isinstance(market, dict):
            continue
        if str(market.get("id")) != str(market_id):
            continue
        if not specifier_matches(specifier, market, outcome):
            continue
        outcomes = market.get("outcomes")
        if outcome is not None:
            if isinstance(outcomes, dict) and outcome not in outcomes:
                continue
            if isinstance(outcomes, list) and outcome not in [o.get("name") for o in outcomes if isinstance(o, dict)]:
                continue
        return market
    return None


def totals_points_for_fit(event, method="power"):
    """De-vigged (line, P(Over)) points from the fixture's totals prices,
    for the p_mm fitter. At most 3 lines, nearest 2.5 first. The de-vig
    method follows params (power default, D2 live; oo_epc opt-in, P3)."""
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    points = []
    for market in markets:
        if not isinstance(market, dict):
            continue
        if "Over/Under" not in (market.get("name") or "") and "Asian Total" not in (market.get("name") or ""):
            continue
        outcomes = market.get("outcomes") or {}
        if not isinstance(outcomes, dict):
            continue
        over = _num(outcomes.get("Over"))
        under = _num(outcomes.get("Under"))
        if over is None or under is None or over <= 1.0 or under <= 1.0:
            continue
        line = parse_line(market.get("specifier"))
        if line is None:
            continue
        p_over, _fb = devig_two_way(over, under, method=method)
        if p_over is None:
            continue
        points.append((abs(line - 2.5), line, p_over))
    points.sort()
    return [(line, p) for _, line, p in points[:3]]


# ---------------------------------------------------------------------------
# Raw-data probability engines (the re-derivation core)
# ---------------------------------------------------------------------------

def league_half_means(enrichment):
    """Per-league mean half goal rates (for/against, H1/H2), plus global.

    NE28 (F5): only records whose halves blocks carry an adequate
    sample (matches >= 5 per side) contribute. The old code averaged
    every record including 2-match cup samples, so a league's mean
    could itself be poisoned (Schweizer Cup, 2 Dec 2026: 2.05 goals
    per half) — and a quarantined (n<3) fixture's "prior" was then
    just as wrong as its observed rate. With the filter, the global
    mean is (0.67, 0.86, 0.58, 0.75) on the 2 Dec data and leagues
    with no adequate record fall back to it.
    """
    per_league = {}
    all_rows = []
    for record in (enrichment or {}).values():
        if not isinstance(record, dict):
            continue
        halves = record.get("goal_timing_halves") or {}
        row = []
        ok = True
        for side in ("home", "away"):
            side_data = halves.get(side) or {}
            # Adequate sample only: a 2-match cup sample's half rates
            # (up to 4-5 goals/half) must not set the league prior.
            if (side_data.get("matches") or 0) < 5:
                ok = False
                break
            vals = [side_data.get("avg_1h_goals_for"),
                    side_data.get("avg_2h_goals_for"),
                    side_data.get("avg_1h_goals_against"),
                    side_data.get("avg_2h_goals_against")]
            if any(v is None for v in vals):
                ok = False
                break
            row.append(tuple(float(v) for v in vals))
        if not ok:
            continue
        mean_row = ((row[0][0] + row[1][0]) / 2.0, (row[0][1] + row[1][1]) / 2.0,
                    (row[0][2] + row[1][2]) / 2.0, (row[0][3] + row[1][3]) / 2.0)
        all_rows.append(mean_row)
        per_league.setdefault(record.get("league"), []).append(mean_row)

    def mean(rows):
        n = len(rows)
        return tuple(sum(r[i] for r in rows) / n for i in range(4))
    result = {league: mean(rows) for league, rows in per_league.items() if len(rows) >= 3}
    result["__global__"] = mean(all_rows) if all_rows else (0.6, 0.65, 0.6, 0.65)
    return result


def league_corner_mean(enrichment):
    vals = []
    for record in (enrichment or {}).values():
        if not isinstance(record, dict):
            continue
        rates = record.get("non_goal_rates") or {}
        for side in ("home", "away"):
            side_data = rates.get(side) or {}
            matches = side_data.get("per_match") or []
            usable = [m for m in matches if isinstance(m, dict) and m.get("usable")]
            if not usable:
                continue
            corners = [float(m["corners_for"]) for m in usable
                       if _num(m.get("corners_for")) is not None]
            if corners:
                vals.append(sum(corners) / len(corners))
    return sum(vals) / len(vals) if vals else 4.6


def half_lambdas(record, league_means):
    """Per-half goal lambdas (home, away) for H1/H2, shrunk to the league
    mean. Returns (lambdas, n_matches) or None when no half-level data."""
    if not isinstance(record, dict):
        return None
    halves = record.get("goal_timing_halves") or {}
    home = halves.get("home") or {}
    away = halves.get("away") or {}
    if home.get("avg_1h_goals_for") is None or away.get("avg_1h_goals_for") is None:
        return None
    n = min(_num(home.get("matches")) or 0, _num(away.get("matches")) or 0)
    # NE28 (F5): a halves sample of fewer than 3 matches is quarantined
    # — the observed half rates are not used at all (this mirrors the
    # evidence audit's recompute_halves, which uses the season rate for
    # n<3). A 2-match sample can carry 4.5-5.0 goals/half and even the
    # 5.0-shrink leaves a wildly wrong lambda (Ouchy, 2 Dec 2026:
    # total lambdas 3.75/3.54 from a 2-match halves sample). With
    # n_eff=0 the shrink returns the league mean alone.
    n_eff = n if n >= 3 else 0
    league = league_means.get(record.get("league")) or league_means["__global__"]
    out = {}
    for half, num in (("h1", 1), ("h2", 2)):
        hf = float(home["avg_%dh_goals_for" % num])
        ha = float(home["avg_%dh_goals_against" % num])
        af = float(away["avg_%dh_goals_for" % num])
        aa = float(away["avg_%dh_goals_against" % num])
        mean = league[0 if half == "h1" else 1]
        out[half] = (shrink((hf + aa) / 2.0, mean, n_eff, SHRINK_K_HALVES),
                     shrink((af + ha) / 2.0, mean, n_eff, SHRINK_K_HALVES))
    return out, int(n)


def _explicit_matches(record, side):
    """Explicit matches played for one side from the record, or None.

    Reads ONLY an explicit "matches" cell: football-data season_rates
    "matches" on a record-level fd block, or a "matches" cell on the
    match_performance block. League points are never read here (D25).
    """
    for block in (record.get("football_data") or {},
                  record.get("fd") or {}):
        teams = (block or {}).get("teams") or {}
        rates = ((teams.get(side) or {}).get("season_rates") or {})
        m = rates.get("matches")
        if isinstance(m, (int, float)):
            return float(m)
    perf = ((record.get("enrichment") or {}).get("match_performance") or {})
    m = ((perf.get(side) or {}).get("matches") or {}).get("value")
    if isinstance(m, (int, float)):
        return float(m)
    m2 = (perf.get(side) or {}).get("matches")
    if isinstance(m2, (int, float)):
        return float(m2)
    return None


def xg_lambdas(record, matches_home=None, matches_away=None):
    """Per-match xG lambdas (home, away) from FotMob season xG, or None.

    D25: matches played must be supplied explicitly (football-data
    season_rates "matches" via the caller). NEVER derived from league
    points — league points are not a sufficient statistic for skill
    under 3-for-a-win (Q18) and must never enter a rating. When no
    explicit count is available the fixture drops out of the xG path
    and total_lambdas() falls back to the halves path.
    """
    if not isinstance(record, dict):
        return None
    try:
        perf = record["enrichment"]["match_performance"]
        attack = record["enrichment"]["attacking"]
        defence = record["enrichment"]["defensive"]
    except (KeyError, TypeError):
        return None
    # D25: matches played must be supplied explicitly (football-data
    # season_rates "matches" via the caller, or an explicit "matches"
    # cell on the record) — NEVER derived from league points (Q18).
    # When no explicit count is available the fixture drops out of the
    # xG path and total_lambdas() falls back to the halves path.
    if matches_home is None:
        matches_home = _explicit_matches(record, "home")
    if matches_away is None:
        matches_away = _explicit_matches(record, "away")
    per_match = {}
    for side, matches in (("home", matches_home), ("away", matches_away)):
        xg = _num((attack.get(side) or {}).get("xg", {}).get("value"))
        xga = _num((defence.get(side) or {}).get("xga", {}).get("value"))
        if None in (xg, xga) or matches is None:
            return None
        if matches < 5 or matches > 40:
            return None
        per_match[side] = (xg / matches, xga / matches)
    return ((per_match["home"][0] + per_match["away"][1]) / 2.0,
            (per_match["away"][0] + per_match["home"][1]) / 2.0)


def total_lambdas(record, league_means, matches_home=None,
                    matches_away=None):
    """Match goal lambdas (home, away, source, n). xG first (rule 20),
    else the half-level blend. None when neither exists.

    matches_home/away: explicit football-data season_rates "matches"
    (D25) — passed through to xg_lambdas; when omitted, xg_lambdas
    looks for an explicit "matches" cell on the record itself, else
    the fixture falls back to the halves path."""
    xg = xg_lambdas(record, matches_home=matches_home,
                        matches_away=matches_away)
    halves = half_lambdas(record, league_means)
    if xg is not None:
        return xg[0], xg[1], "xg", (halves[1] if halves else 0)
    if halves is None:
        return None
    lambdas, n = halves
    return (lambdas["h1"][0] + lambdas["h2"][0],
            lambdas["h1"][1] + lambdas["h2"][1], "halves", n)


def corner_lambda(record, side, corner_mean):
    """Expected corners for one team: (for + opponent against) / 2, shrunk."""
    if not isinstance(record, dict):
        return None, 0
    rates = record.get("non_goal_rates") or {}
    own = rates.get(side) or {}
    other = rates.get("away" if side == "home" else "home") or {}

    def avg_corners(data):
        matches = data.get("per_match") or []
        usable = [m for m in matches if isinstance(m, dict) and m.get("usable")]
        if not usable:
            return None, 0
        fors = [_num(m.get("corners_for")) for m in usable]
        fors = [f for f in fors if f is not None]
        against = [_num(m.get("corners_against")) for m in usable]
        against = [a for a in against if a is not None]
        if not fors or not against:
            return None, 0
        return (sum(fors) / len(fors), sum(against) / len(against)), len(usable)
    own_avg, n_own = avg_corners(own)
    other_avg, n_other = avg_corners(other)
    if own_avg is None or other_avg is None:
        return None, 0
    raw = (own_avg[0] + other_avg[1]) / 2.0
    return shrink(raw, corner_mean, min(n_own, n_other), SHRINK_K_HALVES), min(n_own, n_other)


def half_win_probability(lambdas, side):
    p1 = poisson_win_half(lambdas["h1"][0] if side == "home" else lambdas["h1"][1],
                          lambdas["h1"][1] if side == "home" else lambdas["h1"][0])
    p2 = poisson_win_half(lambdas["h2"][0] if side == "home" else lambdas["h2"][1],
                          lambdas["h2"][1] if side == "home" else lambdas["h2"][0])
    return p1, p2


def rederive_probability(family, market, outcome, specifier, event, record,
                         league_means, corner_mean, home, away,
                         devig_method="power"):
    """Re-derived probability (fraction) for one market from raw inputs,
    or (None, reason) when the raw data is absent. Single code path used
    for both the leg under review and swap-candidate evaluation, so a
    candidate is judged by the same numbers as the original.
    devig_method: "power" (default, D2 live) or "oo_epc" (P3 opt-in) —
    the de-vig applied to the live 1X2 this function reads."""
    if family not in SUPPORTED_FAMILIES:
        return None, "unsupported market family %r — no re-derivation implemented" % family
    if isinstance(record, dict) is False and record is not None:
        return None, "enrichment record is not an object (bare %s)" % type(record).__name__
    side = "away" if ("Away" in (market or "") or str(outcome or "").startswith("Away")) else "home"

    if family == "1x2":
        # NE28 (F2): a half-time 1X2 is a halves market — its
        # probability comes from the half lambdas (Skellam on the
        # half's home/away rates), never from the full-match 1X2.
        if "1st Half" in (market or "") or "2nd Half" in (market or ""):
            halves = half_lambdas(record, league_means)
            if halves is None:
                return None, "no cached half-level data (gismo halves absent)"
            lambdas, n = halves
            half = "h1" if "1st Half" in (market or "") else "h2"
            lam_h, lam_a = lambdas[half]
            p_home = poisson_win_half(lam_h, lam_a)
            p_away = poisson_win_half(lam_a, lam_h)
            p_draw = 1.0 - p_home - p_away
            key = {"Home": p_home, "1": p_home, "Draw": p_draw,
                   "X": p_draw, "Away": p_away, "2": p_away}.get(str(outcome))
            if key is None:
                return None, "1X2 outcome %r is not Home/Draw/Away" % outcome
            return key, "gismo half lambdas %s H=%.2f A=%.2f (n=%d)" % (half, lam_h, lam_a, n)
        probs = devig_1x2(find_1x2(event) or {}, method=devig_method)
        if probs is None:
            return None, "no live 1X2 market in events.json"
        key = {"Home": "Home", "1": "Home", "Draw": "Draw", "X": "Draw",
               "Away": "Away", "2": "Away"}.get(str(outcome))
        if key is None:
            return None, "1X2 outcome %r is not Home/Draw/Away" % outcome
        return probs[key], "live 1X2 margin-removed (%s)" % devig_method

    if family in ("draw_no_bet", "double_chance"):
        probs = devig_1x2(find_1x2(event) or {}, method=devig_method)
        if probs is None:
            return None, "no live 1X2 market in events.json"
        if family == "draw_no_bet":
            key = "Home" if str(outcome) in ("Home", "1") else "Away"
            # DNB pays on a win and pushes on a draw: the probability is
            # the win probability CONDITIONED on no draw, not the raw
            # 1X2 win probability.
            denom = probs["Home"] + probs["Away"]
            if denom <= 0:
                return None, "live 1X2 has no home/away mass for DNB"
            return probs[key] / denom, "live 1X2 margin-removed, conditioned on no draw (DNB win prob)"
        if str(outcome) in ("Home or Away", "12", "1 or 2"):
            return 1.0 - probs["Draw"], "live 1X2 margin-removed (DC 12)"
        if str(outcome) in ("Home or Draw", "1X", "1 or X"):
            return probs["Home"] + probs["Draw"], "live 1X2 margin-removed (DC 1X)"
        if str(outcome) in ("Draw or Away", "X2", "X or 2"):
            return probs["Draw"] + probs["Away"], "live 1X2 margin-removed (DC X2)"
        return None, "Double Chance outcome %r is not 1X / 12 / X2" % outcome

    if family == "halves" and "Win Either Half" in (market or ""):
        halves = half_lambdas(record, league_means)
        if halves is None:
            return None, "no cached half-level data (gismo halves absent)"
        lambdas, n = halves
        p1, p2 = half_win_probability(lambdas, side)
        return 1.0 - (1.0 - p1) * (1.0 - p2), "gismo halves P(H1)=%.3f P(H2)=%.3f (n=%d)" % (p1, p2, n)

    if family == "halves":
        halves = half_lambdas(record, league_means)
        if halves is None:
            return None, "no cached half-level data (gismo halves absent)"
        lambdas, n = halves
        line = parse_line(specifier) or parse_line(outcome)
        half = "h1" if "1st Half" in (market or "") else "h2"
        lam = lambdas[half][0] + lambdas[half][1]
        val = poisson_over(lam, line)
        if val is None:
            return None, "cannot parse the half-totals line"
        if str(outcome).strip().lower().startswith("under"):
            return 1.0 - val, "gismo half lambda=%.2f (n=%d)" % (lam, n)
        return val, "gismo half lambda=%.2f (n=%d)" % (lam, n)

    if family == "both_halves":
        halves = half_lambdas(record, league_means)
        if halves is None:
            return None, "no cached half-level data (gismo halves absent)"
        lambdas, n = halves

        def prob_le1(lam):
            return poisson_pmf(0, lam) + poisson_pmf(1, lam)
        lam_h1 = lambdas["h1"][0] + lambdas["h1"][1]
        lam_h2 = lambdas["h2"][0] + lambdas["h2"][1]
        p_no = 1.0 - prob_le1(lam_h1) * prob_le1(lam_h2)
        if str(outcome) == "No":
            return p_no, "gismo half lambdas H1=%.2f H2=%.2f (n=%d)" % (lam_h1, lam_h2, n)
        return 1.0 - p_no, "gismo half lambdas H1=%.2f H2=%.2f (n=%d)" % (lam_h1, lam_h2, n)

    if family in ("totals", "asian_totals", "team_totals"):
        totals = total_lambdas(record, league_means)
        if totals is None:
            return None, "no cached goals data (halves absent, xG absent)"
        lam_home, lam_away, source, n = totals
        line = parse_line(specifier) or parse_line(outcome)
        if line is None:
            return None, "cannot parse the totals line from the verdict"
        if family == "team_totals":
            lam = lam_away if "Away" in (market or "") else lam_home
        else:
            lam = lam_home + lam_away
        val = poisson_over(lam, line)
        if val is None:
            return None, "cannot parse the totals line"
        if str(outcome).strip().lower().startswith("under"):
            return 1.0 - val, "%s lambda=%.2f (n=%d), line=%s" % (source, lam, n, line)
        return val, "%s lambda=%.2f (n=%d), line=%s" % (source, lam, n, line)

    if family == "asian_handicap":
        totals = total_lambdas(record, league_means)
        if totals is None:
            return None, "no cached goals data (halves absent, xG absent)"
        lam_home, lam_away, source, n = totals
        spec = str(specifier or "")
        hcp = parse_line(spec.split("hcp=")[1]) if "hcp=" in spec else parse_line(spec)
        if hcp is None:
            return None, "cannot parse the handicap line"
        p_win = p_push = 0.0
        for gh in range(MAX_GOALS + 1):
            for ga in range(MAX_GOALS + 1):
                prob = poisson_pmf(gh, lam_home) * poisson_pmf(ga, lam_away)
                if side == "home":
                    adj, opp = gh + hcp, ga
                else:
                    adj, opp = ga - hcp, gh
                if adj > opp:
                    p_win += prob
                elif abs(adj - opp) < 1e-9:
                    p_push += prob
        return p_win + 0.5 * p_push, "%s lambdas H=%.2f A=%.2f (n=%d), hcp=%s" % (source, lam_home, lam_away, n, hcp)

    if family == "corners":
        lam, n = corner_lambda(record, side, corner_mean)
        if lam is None:
            return None, "no cached corner rates (non_goal_rates absent)"
        line = parse_line(specifier) or parse_line(outcome)
        if line is None:
            return None, "cannot parse the corners line"
        val = poisson_over(lam, line)
        if str(outcome).strip().lower().startswith("under"):
            return 1.0 - val, "corners lambda=%.2f (n=%d), line=%s" % (lam, n, line)
        return val, "corners lambda=%.2f (n=%d), line=%s" % (lam, n, line)

    if family == "btts":
        totals = total_lambdas(record, league_means)
        if totals is None:
            return None, "no cached goals data (halves absent, xG absent)"
        lam_home, lam_away, source, n = totals
        # NE28 (F2): the old branch computed P(both teams score >= 1)
        # for EVERY btts outcome — it never parsed the line, so a
        # "GG/NG 2+" target (both teams score 2+) was priced with the
        # plain-BTTS probability (Ouchy: 94.8% instead of ~19%), and
        # "No Draw BTTS" ignored the no-draw condition. Parse the line
        # from the market/outcome ("2+" -> both teams >= 2) and apply
        # the no-draw condition (H != A) when the market says so.
        market_text = "%s %s" % (market or "", outcome or "")
        m_line = re.search(r"(\d+)\s*\+", market_text)
        threshold = int(m_line.group(1)) if m_line else 1
        no_draw = "no draw" in (market or "").lower()
        p_both = 0.0
        for gh in range(MAX_GOALS + 1):
            for ga in range(MAX_GOALS + 1):
                if gh >= threshold and ga >= threshold:
                    if no_draw and gh == ga:
                        continue
                    p_both += poisson_pmf(gh, lam_home) * poisson_pmf(ga, lam_away)
        desc = ("%s lambdas H=%.2f A=%.2f (n=%d), both>=%d%s"
                % (source, lam_home, lam_away, n, threshold,
                   ", no draw" if no_draw else ""))
        if str(outcome).strip().lower() in ("yes", "y", "gg"):
            return p_both, desc
        return 1.0 - p_both, desc

    if family == "goal_bounds":
        # FIX 1 (6 Dec 2026, family-dominance bug): the re-derived
        # probability is the BOOK's de-vigged exact-total probability
        # for the range, read off the live inventory — the same number
        # the engine now records as raw_prob — NOT the thin-tailed
        # Poisson lambda sum (removed). Poisson overstates P(1-3) by
        # ~4pts, so a Poisson re-derivation would flag every Goal
        # Bounds leg as a D4 disagreement after the engine fix. No
        # live inventory, no such market, or no complete partition ->
        # abstain (None), never Poisson: the re-derivation cannot be
        # made without the book's own distribution.
        # Range semantics: "+" is OPEN-ended ("1-3+" = [1, inf)),
        # via _margin_removed_implied_for_market / _book_range_keys —
        # the engine's reading, confirmed by the book's own prices
        # (team "1-3+" @1.18 is P(>=1) ~80%, not P(1..3) ~69%).
        # The NE5 closed reading ("N-M+" = [N, M]) assumed the
        # market's outcomes are mutually exclusive; they are not —
        # Goal Bounds ranges overlap by design (a total of 2 wins
        # "2", "0-2", "1-2", "2-3", "1-3", ...), which is exactly
        # why the de-vig goes over the exact-total partition. The
        # closed reading survives only in _parse_goal_bounds and its
        # unit test; it is no longer used on this path. (For match
        # "N-5+" ranges the two readings coincide, since the top exact
        # key "5+" is itself the [5, inf) bucket.)
        if event is None:
            return None, "no live inventory — Goal Bounds is priced off the book's exact-total partition"
        live = None
        for m in ((event or {}).get("odds") or {}).get("markets") or []:
            if isinstance(m, dict) and (m.get("name") or "") == (market or ""):
                live = m
                break
        if live is None:
            return None, "no %r market in the live inventory" % (market,)
        val = _margin_removed_implied_for_market(live, outcome)
        if val is None:
            return None, ("Goal Bounds range %r cannot be resolved off "
                           "the live exact-total partition" % (outcome,))
        return val, "book exact-total partition (%s %s)" % (market, outcome)

    if family == "result_and_totals":
        totals = total_lambdas(record, league_means)
        if totals is None:
            return None, "no cached goals data (halves absent, xG absent)"
        lam_home, lam_away, source, n = totals
        line = parse_line(specifier)
        if line is None or "Over" not in str(outcome):
            return None, "cannot parse the Result & Totals line"
        if "Home" in str(outcome):
            pred = lambda h, a: h > a
        elif "Away" in str(outcome):
            pred = lambda h, a: h < a
        else:
            pred = lambda h, a: h == a
        val = 0.0
        for gh in range(MAX_GOALS + 1):
            for ga in range(MAX_GOALS + 1):
                if not pred(gh, ga):
                    continue
                p = poisson_pmf(gh, lam_home) * poisson_pmf(ga, lam_away)
                total_goals = gh + ga
                if abs(line - round(line)) < 1e-9:
                    whole = int(round(line))
                    if total_goals > whole:
                        val += p
                    elif total_goals == whole:
                        val += 0.5 * p
                elif total_goals > line:
                    val += p
        return val, "%s lambdas H=%.2f A=%.2f (n=%d)" % (source, lam_home, lam_away, n)

    return None, "no re-derivation implemented for family %r" % family


# ---------------------------------------------------------------------------
# Quarter-line settlement (C3 — half-loss, not half-win)
# ---------------------------------------------------------------------------

def asian_total_outcome(total_goals, line):
    """Grade an Asian totals line at a final total: (letter, stake_fraction).

    Quarter lines split the stake across the two neighbouring lines
    (half-win / half-loss); whole lines push; half lines cannot push.
    Over 2.25 at exactly 2 goals grades HALF-LOSS (push + loss averages
    to -0.5), not half-win and not push. Letters follow ORACLE's
    settlement vocabulary: W / V (half-win) / P (push) / U (half-loss) / L.
    """
    total_goals = _num(total_goals)
    line = _num(line)
    if total_goals is None or line is None:
        return None, None
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        if total_goals > whole:
            return "W", 1.0
        if total_goals == whole:
            return "P", 0.0
        return "L", -1.0
    frac = line - math.floor(line)
    if abs(frac - 0.5) < 1e-9:
        return ("W", 1.0) if total_goals > line else ("L", -1.0)
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        lo = math.floor(line) if abs(frac - 0.25) < 1e-9 else line - 0.25
        _, f1 = asian_total_outcome(total_goals, lo)
        _, f2 = asian_total_outcome(total_goals, lo + 0.5)
        avg = (f1 + f2) / 2.0
        letter = {1.0: "W", 0.5: "V", 0.0: "P", -0.5: "U", -1.0: "L"}.get(avg)
        return letter, avg
    return None, None


def asian_handicap_outcome(home_goals, away_goals, line, side):
    """Grade an Asian handicap line: (letter, stake_fraction). The
    handicap applies to the selected side; quarter lines split the stake."""
    hg, ag, ln = _num(home_goals), _num(away_goals), _num(line)
    if hg is None or ag is None or ln is None:
        return None, None
    adj = (hg + ln) if side == "home" else (ag - ln)
    opp = ag if side == "home" else hg
    if abs(ln - round(ln)) < 1e-9 or abs(ln - math.floor(ln) - 0.5) < 1e-9:
        if adj > opp:
            return "W", 1.0
        if abs(adj - opp) < 1e-9:
            return "P", 0.0
        return "L", -1.0
    frac = ln - math.floor(ln)
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        lo = math.floor(ln) if abs(frac - 0.25) < 1e-9 else ln - 0.25
        _, f1 = asian_handicap_outcome(hg, ag, lo, side)
        _, f2 = asian_handicap_outcome(hg, ag, lo + 0.5, side)
        avg = (f1 + f2) / 2.0
        letter = {1.0: "W", 0.5: "V", 0.0: "P", -0.5: "U", -1.0: "L"}.get(avg)
        return letter, avg
    return None, None


# ---------------------------------------------------------------------------
# Per-leg check runner (D1–D11)
# ---------------------------------------------------------------------------

def rederived_combined_score(recorded_combined, recorded_edge, recorded_prob,
                             rederived_edge, rederived_prob, family):
    """Re-derived combined score (D4 delta method — shared by the D4
    check and by swap-candidate scoring, so the two can never diverge).

    The re-derived score is the recorded score plus 0.30 x (re-derived
    edge - recorded edge) + 0.30 x (re-derived probability - recorded
    probability, in points). This is a first-order (slope-1)
    approximation: the analysis's component maps are not published
    inputs, so only the DELTA is re-derived, never the absolute mapping.

    v4 contract (NE1): the edges are the Edge-component edges — the
    CALIBRATED edge under v4 (band-discounted confidence minus the
    margin-removed implied probability; the EV edge with the
    band-discounted win probability for DNB/DC). Callers pass
    calibrated edges on both sides whenever the two legs can differ
    in market, implied probability or band (swap-candidate scoring
    does). D4 passes raw edges on both sides for the SAME leg, which
    is exact there: the band gap cancels, so the raw-edge delta
    equals the calibrated-edge delta (for DNB/DC exactly when the
    recorded discount and the re-derived band gap agree — true on a
    v4 board; see the D4 block note for the pre-v4 residual).

    Family scoping (design clarification, filed as a findings entry):
    for 1X2 legs the re-derived probability IS the market-implied
    probability, so the probability delta would re-flag the D5 gap at a
    tighter tolerance — every genuine value pick would become a D4
    mismatch. The probability question for 1X2 legs is D5's job (8 pp
    tolerance, web-fact escape), so prob_delta is 0 there. For DNB/DC
    the edge delta carries the check (D2/D3's domain); for statistical
    families (halves/totals/corners/AH/BTTS) both deltas apply.
    Returns None when the recorded combined score is absent."""
    if recorded_combined is None:
        return None
    edge_delta = 0.0
    if rederived_edge is not None and recorded_edge is not None:
        edge_delta = rederived_edge - recorded_edge
    prob_delta = 0.0
    if family not in ("1x2", "draw_no_bet", "double_chance"):
        if rederived_prob is not None and recorded_prob is not None:
            prob_delta = (rederived_prob - recorded_prob) * 100
    return recorded_combined + 0.30 * edge_delta + 0.30 * prob_delta


def fit_p_mm(event, params):
    """Fit the p_mm model for one fixture from its live 1X2 (+ totals).

    Returns (lam_h, lam_a, max_err_pp, devig_meta) or
    (None, None, None, devig_meta) when the fit cannot reproduce the
    de-vigged 1X2 within the params tolerance — the caller then returns
    CANNOT_DERIVE for D5/D6. The de-vig method follows params
    (power default, D2 live; oo_epc opt-in, P3); devig_meta records the
    method actually used (OO-EPC falls back to proportional when its
    constraint fails, exactly as the paper prescribes)."""
    method = (params or {}).get("devig_method") or "power"
    outcomes = find_1x2(event)
    if outcomes is None:
        return None, None, None, {"method_requested": method, "method_used": None, "fallback": None}
    target, meta = devig_1x2_with_meta(outcomes, method=method)
    if target is None:
        return None, None, None, meta
    fitted = fit_lambdas(target, totals_points_for_fit(event, method=method),
                         fit_tol=params["pmm_fit_tol"])
    if fitted[0] is None:
        return None, None, None, meta
    return fitted[0], fitted[1], fitted[2], meta


def _check(status, detail, **extra):
    out = {"status": status, "detail": detail}
    out.update(extra)
    return out


def rederive_leg(verdict, leg, event, record, ctx, params, now_wat=None,
                 slip_name=None, slip_rank=None, d10_override=None):
    """Run D1–D11 for one slip leg. ctx carries league_means, corner_mean,
    events_by_id and the football-data tables (or None).

    d10_override: Phase 5 (Fix 4) — when given, D10 (the evidence
    trail) is set from this (status, detail) pair, computed by the
    caller from the RAW enrichment record, instead of from the
    verdict's ``previews_found`` / ``sources_checked`` /
    ``second_source`` fields (which the engine itself wrote). The
    default None keeps the old field-read D10 (flag-OFF behaviour,
    byte-identical).

    Returns a result dict: eventId, fixture, market, outcome, odds,
    family, recorded_prob, rederived_prob, p_mm, ev_mm, checks {D1..D11},
    verdict (AGREE / MISMATCH / UNVERIFIABLE), reason, label suggestions.
    A leg raising inside this function is the CALLER's problem (the
    orchestrator guards each leg); this function itself never raises on
    bad data — it returns CANNOT_DERIVE findings.
    """
    home = verdict.get("home")
    away = verdict.get("away")
    market = verdict.get("market") or ""
    family = verdict.get("market_family") or infer_family(market, verdict.get("outcome"))
    outcome = str(verdict.get("outcome") or "")
    odds = _num(verdict.get("odds"))
    if odds is None and isinstance(leg, dict):
        odds = _num(leg.get("odds"))
    specifier = verdict.get("specifier")
    if specifier is None and isinstance(leg, dict):
        specifier = leg.get("specifier")
    event_id = verdict.get("eventId")
    result = {
        "eventId": event_id,
        "fixture": "%s v %s" % (home, away),
        "league": verdict.get("league"),
        "slip": slip_name,
        "market": market, "outcome": outcome, "odds": odds,
        "family": family, "specifier": specifier if specifier is not None else "",
        "checks": {},
    }
    recorded = recorded_probability(verdict)
    result["recorded_prob"] = (round(recorded * 100, 1) if recorded is not None else None)
    checks = result["checks"]

    def set_check(code, status, detail, **extra):
        checks[code] = _check(status, detail, **extra)

    # Bare-string enrichment record (ORACLE 1 Dec crash shape): the leg
    # cannot be re-derived, but the gate must not crash — CANNOT_DERIVE.
    if record is not None and not isinstance(record, dict):
        for code in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11"):
            set_check(code, "CANNOT_DERIVE",
                      "enrichment record is not an object (bare %s)" % type(record).__name__)
        result["verdict"] = "UNVERIFIABLE"
        result["reason"] = "enrichment record is not an object (bare %s) — flagged, not crashed" % type(record).__name__
        return result

    # --- shared re-derivations (computed once, used by several checks) ---
    devig_method = (params or {}).get("devig_method") or "power"
    result["devig_method"] = devig_method
    rederived, rederived_note = rederive_probability(
        family, market, outcome, specifier, event, record,
        ctx["league_means"], ctx["corner_mean"], home, away,
        devig_method=devig_method)
    result["rederived_prob"] = (round(rederived * 100, 1) if rederived is not None else None)
    result["rederived_detail"] = rederived_note
    rec_edge = recorded_edge(verdict)
    result["recorded_edge"] = rec_edge

    # Live 1X2, de-vigged (the D2/D3/D5 source — never the verdict fields).
    probs_1x2 = devig_1x2(find_1x2(event) or {}, method=devig_method)
    result["live_1x2"] = ({k: round(v, 4) for k, v in probs_1x2.items()}
                          if probs_1x2 else None)

    # --- D1: halves rates from raw half-level data ---
    if family == "halves" and "Win Either Half" in market:
        halves = half_lambdas(record, ctx["league_means"])
        if halves is None:
            set_check("D1", "CANNOT_DERIVE", "no cached half-level data (gismo halves absent)")
        else:
            lambdas, n = halves
            side = "away" if ("Away" in (market or "") or str(outcome or "").startswith("Away")) else "home"
            p1, p2 = half_win_probability(lambdas, side)
            # Two different implied quantities — do not conflate them
            # (findings entry: the design's §3.3 D1 text writes the
            # either-half formula as the "implied match-win"; that is
            # P(win either half), not P(win match). The 1X2 comparison
            # uses the lower-bound match-win formula, consistent with
            # R13/validate_board.implied_match_win_from_halves; the
            # either-half comparison uses 1-(1-p1)(1-p2)).
            either = 1.0 - (1.0 - p1) * (1.0 - p2)
            draw_half = 0.25
            implied_match = p1 * p2 + p1 * draw_half + draw_half * p2
            win_1x2 = None
            if probs_1x2 is not None:
                win_1x2 = probs_1x2["Home"] if side == "home" else probs_1x2["Away"]
            gaps = []
            if win_1x2 is not None:
                gaps.append(("implied-match-vs-1x2", (implied_match - win_1x2) * 100))
            if recorded is not None:
                gaps.append(("either-vs-recorded", (either - recorded) * 100))
            rec_p1, rec_p2 = _num(verdict.get("p_win_h1")), _num(verdict.get("p_win_h2"))
            if rec_p1 is not None and 0.0 <= rec_p1 <= 1.0:
                gaps.append(("h1-vs-recorded", (p1 - rec_p1) * 100))
            if rec_p2 is not None and 0.0 <= rec_p2 <= 1.0:
                gaps.append(("h2-vs-recorded", (p2 - rec_p2) * 100))
            detail = ("re-derived P(win H1)=%.1f%% P(win H2)=%.1f%% P(either)=%.1f%% "
                      "implied match-win (lower bound)=%.1f%% (n=%d); "
                      "1X2 win=%s; recorded=%.1f%%"
                      % (p1 * 100, p2 * 100, either * 100, implied_match * 100, n,
                         ("%.1f%%" % (win_1x2 * 100)) if win_1x2 is not None else "n/a",
                         (recorded * 100) if recorded is not None else -1))
            tol_1x2 = params["halves_gap_tol"] * 100
            tol_rec = params["halves_recorded_tol"] * 100
            # The 1X2 comparison is ONE-SIDED (findings entry, consistent
            # with R13): the lower-bound formula systematically
            # understates match-win for strong teams (e.g. lambdas
            # 2.5/0.7 give a lower bound of 0.49 against a true 0.72),
            # because a team can win the match while losing one half by
            # fewer goals than it won the other. Only the Bradford
            # direction — halves data claiming MORE than the market —
            # is a disagreement; a lower bound below the 1X2 is the
            # formula being loose, not the data being wrong.
            breached = any((name == "implied-match-vs-1x2" and g > tol_1x2) or
                           (name != "implied-match-vs-1x2" and abs(g) > tol_rec)
                           for name, g in gaps)
            set_check("D1", "DISAGREE" if breached else "AGREE", detail,
                      rederived_p_h1=round(p1 * 100, 1), rederived_p_h2=round(p2 * 100, 1),
                      rederived_implied=round(implied_match * 100, 1),
                      rederived_either=round(either * 100, 1),
                      gaps={name: round(g, 1) for name, g in gaps})
    else:
        set_check("D1", "AGREE", "not a Win Either Half leg — D1 does not apply")

    # --- D2/D3: DNB / DC from the live 1X2 ---
    if family in ("draw_no_bet", "double_chance"):
        is_dnb = family == "draw_no_bet"
        kind = "DNB" if is_dnb else "DC"
        if probs_1x2 is None:
            set_check("D2" if is_dnb else "D3", "CANNOT_DERIVE",
                      "no live 1X2 market in events.json")
        elif odds is None:
            set_check("D2" if is_dnb else "D3", "DISAGREE",
                      "%s verdict has no numeric odds — the EV edge cannot be recomputed" % kind)
        else:
            p_draw = probs_1x2["Draw"]
            if is_dnb:
                side = "Home" if outcome in ("Home", "1") else "Away"
                p_win = probs_1x2[side]
                fair = (1.0 - p_draw) / p_win
                edge = p_win * (odds - fair) * 100
                p_event = p_win
            else:
                if outcome in ("Home or Away", "12", "1 or 2"):
                    p_event = 1.0 - p_draw
                    p_win = probs_1x2["Home"]
                elif outcome in ("Home or Draw", "1X", "1 or X"):
                    p_event = probs_1x2["Home"] + p_draw
                    p_win = probs_1x2["Home"]
                elif outcome in ("Draw or Away", "X2", "X or 2"):
                    p_event = p_draw + probs_1x2["Away"]
                    p_win = probs_1x2["Away"]
                else:
                    set_check("D3", "DISAGREE",
                              "Double Chance outcome %r is not 1X / 12 / X2" % outcome)
                    p_event = None
                if p_event is not None:
                    if not (0.0 < p_event < 1.0):
                        set_check("D3", "DISAGREE",
                                  "re-derived DC probability %.3f is not in (0, 1) — "
                                  "the selection is treated as certain" % p_event)
                        p_event = None
                    else:
                        fair = 1.0 / p_event
                        edge = p_event * (odds - fair) * 100
            if p_event is not None and ("D2" not in checks and "D3" not in checks):
                code = "D2" if is_dnb else "D3"
                rec_pw, rec_pd = _num(verdict.get("p_win")), _num(verdict.get("p_draw"))
                detail = ("%s live 1X2 P(win)=%.1f%% P(draw)=%.1f%% fair=%.2f "
                          "re-derived EV edge=%+.1f pts"
                          % (kind, p_win * 100, p_draw * 100, fair, edge))
                if rec_pw is None or rec_pd is None:
                    set_check(code, "DISAGREE",
                              detail + "; verdict lacks structured p_win/p_draw (rule 25) — "
                              "recorded edge %s cannot be verified against the live 1X2" % rec_edge,
                              rederived_p_win=round(p_win * 100, 1),
                              rederived_p_draw=round(p_draw * 100, 1),
                              rederived_edge=round(edge, 1))
                else:
                    field_gap = max(abs(rec_pw - p_win), abs(rec_pd - p_draw)) * 100
                    edge_gap = (edge - rec_edge) if rec_edge is not None else None
                    if field_gap > params["dnb_dc_field_tol"] * 100:
                        set_check(code, "DISAGREE",
                                  detail + "; re-derived p_win=%.1f%% p_draw=%.1f%% vs recorded "
                                  "p_win=%.1f%% p_draw=%.1f%% (field gap %.1f pts)"
                                  % (p_win * 100, p_draw * 100, rec_pw * 100, rec_pd * 100, field_gap),
                                  rederived_p_win=round(p_win * 100, 1),
                                  rederived_p_draw=round(p_draw * 100, 1),
                                  rederived_edge=round(edge, 1))
                    elif edge_gap is None or abs(edge_gap) > params["dnb_dc_ev_tol"] * 100:
                        set_check(code, "DISAGREE",
                                  detail + "; recorded edge %s (gap %s pts, tolerance +/-%.1f)"
                                  % (rec_edge, ("%+.1f" % edge_gap) if edge_gap is not None else "n/a",
                                     params["dnb_dc_ev_tol"] * 100),
                                  rederived_p_win=round(p_win * 100, 1),
                                  rederived_p_draw=round(p_draw * 100, 1),
                                  rederived_edge=round(edge, 1))
                    else:
                        set_check(code, "AGREE", detail,
                                  rederived_p_win=round(p_win * 100, 1),
                                  rederived_p_draw=round(p_draw * 100, 1),
                                  rederived_edge=round(edge, 1))
                result["rederived_edge"] = round(edge, 1)
    else:
        set_check("D2", "AGREE", "not a DNB leg — D2 does not apply")
        set_check("D3", "AGREE", "not a DC leg — D3 does not apply")

    # --- D4: combined score (delta re-derivation; see
    # rederived_combined_score for the method and the family scoping) ---
    combined = _num(verdict.get("combined_score"))
    if combined is None:
        set_check("D4", "CANNOT_DERIVE", "verdict records no combined_score")
    elif rederived is None or recorded is None:
        set_check("D4", "CANNOT_DERIVE",
                  "cannot re-derive the combined-score delta (re-derived probability %s)"
                  % ("absent" if rederived is None else "present"))
    else:
        # v4 (NE1): the re-derived edge is judged on the MARGIN-REMOVED
        # implied probability of the leg's own market, from the live
        # inventory (defect 2 — the old code used (rederived * odds -
        # 1), i.e. raw 1/odds, so D4 could not detect a recorded edge
        # built on the wrong basis: both sides were wrong the same
        # way). The recorded edge is taken as recorded — D4 compares
        # the re-derived score against the score the board shipped,
        # so a board built on raw implied now shows up as a D4 gap.
        # Basis note: D4 passes RAW edges on both sides. For the same
        # leg the raw-edge delta EQUALS the calibrated-edge delta —
        # the band gap cancels (same implied probability both sides;
        # for DNB/DC the calibrated EV delta equals the raw EV delta
        # whenever the recorded discount and the re-derived band gap
        # agree, which they do on a v4 board since both are the band
        # gap at this leg's margin-removed implied probability; on a
        # pre-v4 board the EV residual is bounded by 0.30 x |gap
        # difference| x odds). Swap-candidate scoring passes
        # calibrated edges explicitly, because there the two legs
        # differ in market, implied probability and band.
        rederived_edge = result.get("rederived_edge")
        if rederived_edge is None and odds is not None and rederived is not None:
            imp_mr = None
            market_id = verdict.get("market_id")
            if market_id is None and isinstance(leg, dict):
                market_id = leg.get("market_id")
            live_market = find_market(event, market_id, specifier, outcome)
            if live_market is not None:
                imp_mr = _margin_removed_implied_for_market(live_market, outcome)
            if imp_mr is not None:
                rederived_edge = (rederived - imp_mr) * 100
            elif live_market is None:
                # No live market at all (market/outcome not found):
                # fall back to the raw edge. When the market IS found
                # but imp_mr is None (dead/suspended odds in it), there
                # is no margin-removed basis — leave rederived_edge
                # None (edge_delta 0) rather than overstating the edge
                # by the overround (D2 review, 6 Dec 2026: the old
                # fallback flipped D4 on a suspended outcome).
                rederived_edge = (rederived * odds - 1.0) * 100
        rederived_score = rederived_combined_score(
            combined, rec_edge, recorded, rederived_edge, rederived, family)
        gap = rederived_score - combined
        edge_delta = ((rederived_edge - rec_edge) if (rederived_edge is not None and rec_edge is not None)
                      else 0.0)
        prob_delta = ((rederived - recorded) * 100
                      if family not in ("1x2", "draw_no_bet", "double_chance") else 0.0)
        detail = ("re-derived combined score %.1f vs recorded %.1f (gap %+.1f pts; "
                  "edge delta %+.1f pts, probability delta %+.1f pts)"
                  % (rederived_score, combined, gap, edge_delta, prob_delta))
        set_check("D4", "DISAGREE" if abs(gap) > params["swap_min_score_gain"] else "AGREE",
                  detail, rederived_combined_score=round(rederived_score, 1),
                  gap_pts=round(gap, 1))
        result["rederived_combined_score"] = round(rederived_score, 1)

    # --- D5/D6: market-model probability and EV ---
    lam_h, lam_a, fit_err, devig_meta = fit_p_mm(event, params)
    result["devig_method_used"] = devig_meta.get("method_used")
    result["devig_fallback"] = devig_meta.get("fallback")
    if lam_h is None:
        set_check("D5", "CANNOT_DERIVE",
                  "p_mm fit cannot reproduce the de-vigged 1X2 within %.0f pp" % (params["pmm_fit_tol"] * 100))
        set_check("D6", "CANNOT_DERIVE", "no p_mm fit — market-model EV unavailable")
        result["p_mm"] = None
        result["ev_mm"] = None
    else:
        side = "away" if ("Away" in market or str(outcome).startswith("Away")) else "home"
        p_mm = p_mm_for_market(lam_h, lam_a, family, outcome, specifier, side)
        result["p_mm"] = (round(p_mm, 4) if p_mm is not None else None)
        result["p_mm_lambdas"] = {"lam_home": lam_h, "lam_away": lam_a,
                                  "fit_max_err_pp": round(fit_err * 100, 2)}
        if p_mm is None:
            set_check("D5", "CANNOT_DERIVE",
                      "p_mm has no goals-model coverage for family %r" % family)
            set_check("D6", "CANNOT_DERIVE", "no p_mm — market-model EV unavailable")
            result["ev_mm"] = None
        else:
            ev_mm = ev_at_p(p_mm, odds) if odds is not None else None
            result["ev_mm"] = (round(ev_mm, 4) if ev_mm is not None else None)
            analysis_p = recorded if recorded is not None else rederived
            gap_pp = (analysis_p - p_mm) * 100 if analysis_p is not None else None
            web_fact = bool(verdict.get("web_fact_confirmed")) or _num(verdict.get("sources_checked") or 0) >= 2
            result["web_fact_confirmed"] = web_fact
            if gap_pp is None:
                set_check("D5", "CANNOT_DERIVE", "no analysis probability to compare with p_mm")
            elif abs(gap_pp) > params["mm_gap_max"] * 100:
                if web_fact:
                    set_check("D5", "DISAGREE",
                              "analysis probability %.1f%% vs p_mm %.1f%% (gap %+.1f pp > %.0f pp) "
                              "BUT a confirmed two-domain web fact supports the edge — "
                              "label EDGE_UNPROVEN_BY_MODEL, do not swap (OD8)"
                              % (analysis_p * 100, p_mm * 100, gap_pp, params["mm_gap_max"] * 100),
                              gap_pp=round(gap_pp, 1), label="EDGE_UNPROVEN_BY_MODEL")
                else:
                    set_check("D5", "DISAGREE",
                              "analysis probability %.1f%% vs p_mm %.1f%% (gap %+.1f pp > %.0f pp), "
                              "no confirmed web fact"
                              % (analysis_p * 100, p_mm * 100, gap_pp, params["mm_gap_max"] * 100),
                              gap_pp=round(gap_pp, 1))
            else:
                set_check("D5", "AGREE",
                          "analysis probability %.1f%% vs p_mm %.1f%% (gap %+.1f pp within %.0f pp)"
                          % (analysis_p * 100, p_mm * 100, gap_pp, params["mm_gap_max"] * 100),
                          gap_pp=round(gap_pp, 1))
            if ev_mm is None:
                set_check("D6", "CANNOT_DERIVE", "no numeric odds — market-model EV unavailable")
            elif ev_mm < params["mm_ev_floor"]:
                set_check("D6", "DISAGREE",
                          "ev_mm %.1f%% < floor %.1f%% at p_mm %.1f%% (odds %s)"
                          % (ev_mm * 100, params["mm_ev_floor"] * 100, p_mm * 100, odds),
                          ev_mm=round(ev_mm * 100, 1))
            else:
                set_check("D6", "AGREE",
                          "ev_mm %.1f%% >= floor %.1f%%" % (ev_mm * 100, params["mm_ev_floor"] * 100),
                          ev_mm=round(ev_mm * 100, 1))

    # --- D7: live price + kickoff re-check ---
    if event is None:
        set_check("D7", "CANNOT_DERIVE", "no events record for this fixture")
    else:
        market_id = verdict.get("market_id")
        if market_id is None and isinstance(leg, dict):
            market_id = leg.get("market_id")
        live = None
        if market_id is not None:
            live = find_market(event, market_id, specifier, outcome)
        else:
            # No market_id recorded (1 Dec board): bind by family + outcome
            # against the inventory — a market that cannot be bound at all
            # is a D7 DISAGREE (S4 candidate), not a crash.
            live = _bind_by_name(event, family, market, outcome, specifier)
        if live is None:
            set_check("D7", "DISAGREE",
                      "market (market_id=%s, specifier=%r, outcome=%r) is absent from the "
                      "live inventory — S4 swap candidate" % (market_id, specifier, outcome))
        elif now_wat is not None:
            kickoff = _parse_kickoff(verdict.get("kickoff_wat") or (event or {}).get("kickoff_wat"))
            if kickoff is not None:
                from datetime import datetime as _dt
                delta_min = (kickoff - now_wat).total_seconds() / 60.0
                if 0 <= delta_min < params["kickoff_buffer_minutes"]:
                    set_check("D7", "DISAGREE",
                              "kickoff in %.0f minutes — inside the %d-minute buffer; "
                              "leg is unbookable NOW, not removed (booking rule)"
                              % (delta_min, params["kickoff_buffer_minutes"]))
                elif delta_min < 0:
                    set_check("D7", "DISAGREE",
                              "kickoff already passed (%.0f minutes ago) — leg is unbookable NOW, not removed"
                              % (-delta_min,))
                else:
                    set_check("D7", "AGREE",
                              "market live-bindable; kickoff in %.0f minutes" % delta_min)
            else:
                set_check("D7", "AGREE", "market live-bindable; kickoff time unparseable (no buffer check)")
        else:
            set_check("D7", "AGREE", "market live-bindable (no kickoff re-check: no clock supplied)")

    # --- D8: odds verbatim in the captured payload ---
    if event is None:
        set_check("D8", "CANNOT_DERIVE", "no events record for this fixture")
    elif odds is None:
        set_check("D8", "DISAGREE", "verdict records no numeric odds — nothing to match against the payload")
    else:
        # market_id is set in the D7 block above (same function scope;
        # D8 only runs when event is not None, so it is always defined).
        found = _odds_in_payload(event, family, market, outcome, specifier, odds,
                                 market_id)
        if found is None:
            set_check("D8", "CANNOT_DERIVE",
                      "cannot locate the market in the captured payload (no market_id, name bind failed)")
        elif found:
            set_check("D8", "AGREE", "odds %s exist verbatim in the captured payload" % odds)
        else:
            set_check("D8", "DISAGREE",
                      "odds %s are NOT in the captured odds payload for this fixture (price-integrity)" % odds)

    # --- D9: one pick per fixture; no phantoms (per-leg half) ---
    if event is None:
        set_check("D9", "DISAGREE",
                  "slip leg references eventId %s, which is not in the sweep packet (phantom)" % event_id)
    else:
        set_check("D9", "AGREE", "eventId exists in the sweep packet (duplicate scan is slip-level, D9b)")

    # --- D10: evidence trail (rule 16) ---
    # Phase 5 (Fix 4): when the caller supplies d10_override, the
    # trail is the raw-record count, never the verdict's fields.
    if d10_override is not None:
        _d10_status, _d10_detail = d10_override
        _d10_extra = {}
        if _d10_status == "DISAGREE":
            _d10_extra["label"] = "EDGE_UNPROVEN"
        set_check("D10", _d10_status,
                  "rebuilt D10 (Phase 5, raw evidence trail): %s" % _d10_detail,
                  **_d10_extra)
    else:
        previews = _num(verdict.get("previews_found"))
        if previews is None:
            set_check("D10", "CANNOT_DERIVE", "verdict records no previews_found — the trail cannot be checked")
        else:
            thin = bool(verdict.get("thin_data"))
            near_gate = rec_edge is not None and abs(rec_edge) <= 3
            top = slip_rank is not None and slip_rank <= 20
            need = 10 if (thin or near_gate or top) else 1
            sources = _num(verdict.get("sources_checked"))
            second = bool(verdict.get("second_source")) or (sources is not None and sources >= 2)
            if previews < need:
                set_check("D10", "DISAGREE",
                          "previews_found %s < %d required (%s) — the edge is unproven, not wrong (label, not swap)"
                          % (previews, need, "top-20/near-gate/thin-data" if need == 10 else "rule 16 minimum"),
                          label="EDGE_UNPROVEN")
            elif not second and need == 10:
                set_check("D10", "DISAGREE",
                          "no second source recorded for a top-20/near-gate/thin-data selection — "
                          "the edge is unproven, not wrong (label, not swap)",
                          label="EDGE_UNPROVEN")
            else:
                set_check("D10", "AGREE",
                          "previews_found %s (>= %d required); second source %s"
                          % (previews, need, "recorded" if second else "not required at this level"))

    # --- D11: low-variance slip integrity ---
    # NE31 (2 Dec 2026, Peter: remove ALL odds bounds + the 65% bar):
    # D11 is REMOVED as a check — it disagreed when a leg on a
    # low-variance slip re-derived below the 65% raw-probability bar
    # or above the 1.55 odds ceiling, and fired the S3 swap. Both
    # bounds are gone, so D11 always AGREEs with a note; the S3 branch
    # in goat_verifier_swap.py is gone with it. The check code is kept
    # (not renumbered) so D1–D10 and the overall-verdict logic are
    # untouched.
    set_check("D11", "AGREE",
              "low-variance odds/probability bound removed (NE31) — no rule-19 ceiling or floor to check")

    # --- overall leg verdict ---
    statuses = [c["status"] for c in checks.values()]
    if any(s == "DISAGREE" for s in statuses):
        result["verdict"] = "MISMATCH"
        bad = [code for code, c in checks.items() if c["status"] == "DISAGREE"]
        result["reason"] = "disagrees on " + ", ".join(sorted(bad))
    elif any(s == "CANNOT_DERIVE" for s in statuses):
        result["verdict"] = "UNVERIFIABLE"
        missing = [code for code, c in checks.items() if c["status"] == "CANNOT_DERIVE"]
        result["reason"] = "cannot derive " + ", ".join(sorted(missing))
    else:
        result["verdict"] = "AGREE"
        result["reason"] = "re-derived values agree within tolerance"
    return result


def _bind_by_name(event, family, market, outcome, specifier, market_id=None):
    """Bind a market by family/name when no market_id is recorded (the
    1 Dec board predates bound marketIds). Returns the market dict or None.

    Specifier matching is normalised (NE12 — see specifier_matches):
    a "total=3.5" verdict binds a per-line entry whose specifier is
    null but whose line is 3.5. When market_id is given, entries with
    that id are authoritative: name-substring matching alone mis-binds
    "Goal Bounds - Away" to "Goal Bounds - Home" (same outcome key,
    different price) — the D8 false positive on sr:match:68380682,
    2 Dec. When no entry carries the id at all, fall back to the name
    scan (a stale/renumbered id must not hide the market)."""
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    fams = {
        "1x2": ("1X2",), "draw_no_bet": ("Draw No Bet",), "double_chance": ("Double Chance",),
        "totals": ("Over/Under", "Asian Total"), "asian_totals": ("Asian Total",),
        "team_totals": ("Team Total",), "asian_handicap": ("Handicap",),
        "btts": ("GG/NG", "BTTS", "Both Teams"), "corners": ("Corner",),
        "halves": ("Win Either Half",), "both_halves": ("Both Halves",),
        "goal_bounds": ("Goal Bounds",),
        # Or-Over combo entries carry no specifier field; their desc
        # carries the line ("Away or Over 2.5"), which
        # specifier_matches reads. Without this family entry D8 fell
        # through to the loose name scan below and could bind an
        # unrelated empty-name market.
        "result_and_totals": ("Or Over", "Result & Total"),
    }
    names = fams.get(family or "")
    if not names:
        return None

    def _candidate(m):
        if not isinstance(m, dict):
            return False
        # An entry named exactly the verdict's market IS that market,
        # whatever family the verdict records (the halves family also
        # covers half-totals — "1st Half - Over/Under" — which the
        # family-name list below does not; without this, D8 could not
        # bind a half-totals leg at all). Otherwise the family-name
        # substring match applies.
        name = m.get("name") or ""
        if name != (market or "") and not any(n in name for n in names):
            return False
        if not specifier_matches(specifier, m, outcome):
            return False
        outcomes = m.get("outcomes") or {}
        if isinstance(outcomes, dict) and outcome in outcomes:
            return True
        return False

    if market_id is not None:
        id_entries = [m for m in markets
                      if isinstance(m, dict) and str(m.get("id")) == str(market_id)]
        if id_entries:
            for m in id_entries:
                if _candidate(m):
                    return m
            return None
    # No id (or the id is absent from the inventory): prefer an entry
    # whose name is exactly the verdict's market, then any family
    # match. The exact-name pass is what keeps "Goal Bounds - Away"
    # off "Goal Bounds - Home" when no id is recorded; the family
    # scan stays as the fallback (a batch may record a desc as the
    # name — see the v6 binder's market-id fallback).
    exact = [m for m in markets
             if isinstance(m, dict) and (m.get("name") or "") == (market or "")]
    for m in exact:
        if _candidate(m):
            return m
    for m in markets:
        if _candidate(m):
            return m
    return None


def _odds_in_payload(event, family, market, outcome, specifier, odds, market_id=None):
    """True if the odds value exists verbatim in the payload for the leg's
    market; False if the market is found but the price differs; None if
    the market cannot be located at all. market_id, when given, is
    passed to _bind_by_name so the price is read off the leg's own
    market, not a same-named sibling (NE12)."""
    bound = _bind_by_name(event, family, market, outcome, specifier, market_id)
    if bound is None:
        # Fall back only to a named market that also agrees on the
        # recorded market_id (when present), specifier line and
        # outcome. The old substring scan treated an empty entry name
        # as contained in every verdict market ("" in market), so D8
        # read an unrelated Yes price for Or-Over legs and reported
        # verbatim prices as absent.
        markets = ((event or {}).get("odds") or {}).get("markets") or []
        for m in markets:
            if not isinstance(m, dict):
                continue
            name = m.get("name") or ""
            if not name or not market:
                continue
            if market_id is not None and str(m.get("id")) != str(market_id):
                continue
            if name != market and market not in name and name not in market:
                continue
            if not specifier_matches(specifier, m, outcome):
                continue
            outcomes = m.get("outcomes") or {}
            if isinstance(outcomes, dict) and outcome not in outcomes:
                continue
            if isinstance(outcomes, list) and outcome not in [
                    o.get("name") for o in outcomes if isinstance(o, dict)]:
                continue
            bound = m
            break
    if bound is None:
        return None
    outcomes = bound.get("outcomes") or {}
    if isinstance(outcomes, dict):
        price = _num(outcomes.get(outcome))
        if price is None:
            return None
        return abs(price - odds) < 0.005
    if isinstance(outcomes, list):
        for o in outcomes:
            if isinstance(o, dict) and o.get("name") == outcome:
                price = _num(o.get("odds"))
                return price is not None and abs(price - odds) < 0.005
        return None
    return None


def _parse_kickoff(text):
    if not text:
        return None
    from datetime import datetime as _dt
    try:
        parsed = _dt.fromisoformat(str(text))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        from zoneinfo import ZoneInfo as _ZI
        parsed = parsed.replace(tzinfo=_ZI("Africa/Lagos"))
    return parsed


# ---------------------------------------------------------------------------
# D12 — slip arithmetic (slip-level, called by the orchestrator)
# ---------------------------------------------------------------------------

# NE19: the approved 12 slip categories (Peter, 2 Dec 2026 ~08:47 WAT,
# plus xG 10, Peter-ordered 5 Dec 2026, plus NONSENIOR, D-17, Peter,
# 10 Dec 2026), replacing the retired 22.
# Display names, as they appear in slips.json.
APPROVED_CATEGORIES = {
    "3 odds", "3.0 Odds Enhanced", "Steady 2", "Steady 5", "Bold 10", "Bold 20", "Long 50",
    "Long 100+", "Goal Rush", "Corners 10", "Halves 10",
    "Value Picks", "Banker Treble", "Clean Sheet",
    # Audit 18 Dec 2026: 3 new slips, restored 3 odds and
    # PR #719 3.0 Odds Enhanced, 21 total.
    "EV+ Six", "Verified Three", "Plus-Line Away Five",
    "Lottery ticket", "xG 10", "NONSENIOR", "Overnight",
}
# D12 ranking (F-329): each slip ranks by its slips_config rank_key,
# not by combined score. Demanding combined-score order flagged
# every slip on the 11 Dec fresh board. Map display name -> the
# verdict/leg fields carrying that rank key, best first. A slip
# whose rank field is absent on any leg cannot be judged on order
# and is skipped, never flagged.
RANK_FIELDS = {
    "Steady 2": ("confidence", "c_hat"),
    "Steady 5": ("confidence", "c_hat"),
    "Banker Treble": ("confidence", "c_hat"),
    "EV+ Six": ("ev_value",),
    "Verified Three": ("confidence", "c_hat"),
    "Plus-Line Away Five": ("confidence", "c_hat"),
    "3 odds": ("calibrated_p", "p_model_pct"),
    "3.0 Odds Enhanced": ("calibrated_p", "p_model_pct"),
    "100 odds": ("story_conviction",),
    "1000 odds": ("story_conviction",),
}
_DEFAULT_RANK_FIELDS = ("value_edge", "raw_edge")
RERUN_CATEGORIES = {"top_10", "top_40", "over15_3odds"}


def check_slip_arithmetic(slip_name, legs, verdicts_by_id, booking_totals=None):
    """D12 for one slip: leg counts <= 50, category approved, legs ranked
    by combined score, slip total = product of bound odds (when a booking
    total is supplied). Returns a list of finding strings (empty = AGREE)."""
    findings = []
    if slip_name not in APPROVED_CATEGORIES and slip_name not in RERUN_CATEGORIES:
        findings.append("D12 %s: category %r is not in the approved %d" % (slip_name, slip_name, len(APPROVED_CATEGORIES)))
    if len(legs) > 50:
        findings.append("D12 %s: %d legs exceeds the 50-leg cap" % (slip_name, len(legs)))
    fields = RANK_FIELDS.get(slip_name, _DEFAULT_RANK_FIELDS)
    scores = []
    for leg in legs:
        eid = leg if isinstance(leg, str) else (leg or {}).get("eventId")
        v = verdicts_by_id.get(eid) or {}
        score = None
        for field in fields:
            for source in (leg if isinstance(leg, dict) else {}, v):
                value = source.get(field)
                if isinstance(value, (list, tuple)):
                    value = tuple(value)
                    score = value
                    break
                score = _num(value)
                if score is not None:
                    break
            if score is not None:
                break
        scores.append(score)
    if scores and all(s is not None for s in scores) \
            and scores != sorted(scores, reverse=True):
        findings.append(
            "D12 %s: legs are not ranked by %s descending"
            % (slip_name, fields[0]))
    if booking_totals is not None and slip_name in booking_totals:
        prod = 1.0
        ok = True
        for leg in legs:
            eid = leg if isinstance(leg, str) else (leg or {}).get("eventId")
            v = verdicts_by_id.get(eid) or {}
            odds = _num(v.get("odds"))
            if odds is None:
                ok = False
                break
            prod *= odds
        if ok and abs(round(prod, 2) - float(booking_totals[slip_name])) > 0.02:
            findings.append("D12 %s: recomputed total %.2f != recorded %s"
                            % (slip_name, round(prod, 2), booking_totals[slip_name]))
    return findings
