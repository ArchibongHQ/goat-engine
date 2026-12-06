#!/usr/bin/env python3
"""rating_rules.py — D25 rating rule (Phase 1, Q18).

Szczecinski 2026 (arXiv:2608.23859): league points are a sufficient
statistic for underlying skill ONLY under a constant-sum points rule;
football's 3-points-for-a-win fails it. In venue-balanced
round-robins the score order and the estimated-skill order agree, but
the points total itself is a LOSSY summary of skill. Consequence,
approved by Peter (D25): league points / league position are NEVER a
rating input. Goal-based ratings (pi-ratings, attack/defence rates,
xG) are the correct inputs; league position is at best a weak,
redundant signal. Do not use points-per-game as a shrinkage prior
without acknowledging the sufficiency failure — this module does not
offer one.

What this module does:
  * names the banned inputs (BANNED_RATING_INPUTS);
  * check_rating_inputs(): scans a features/packet mapping and
    reports banned keys inside RATING namespaces (rating, pi_ratings,
    elo, lambdas, features, rates) — a violation — while keys under
    display namespaces (rationale, display, evidence_text, note) are
    reported separately as display-only (allowed: a rationale may
    SHOW a team's position; it may never FEED a rating);
  * scan_source_for_rating_inputs(): the regression-tripwire scanner
    over engine source — finds banned identifiers in rating
    construction code, with an explicit allowlist for the display-only
    files. The test pins the EXACT known violation set in the live
    tree, so any new use fails the test and any fixed use forces the
    test to be updated (the tripwire must be maintained, not silently
    passed).

Verified live-tree audit (3 Dec 2026, grep over the live files dir):
  * RATING INPUT — must be patched (PATCHES.md):
    - goat_verifier_rederive.py::xg_lambdas (lines 662–663) +
      verify_board.py same function (lines 670–671): pts/ppg used to
      infer matches played, the denominator of the xG-per-match rate
      — points enter a lambda. Fix: use an explicit matches count
      when available; when unavailable, drop the fixture from the xG
      path (halves path carries it) instead of deriving n from points.
    - build_batch5.py::season_matches (line 367): pts/ppg infers
      matches for the `adequate` sample-size gate. Fix: prefer an
      explicit matches count (football-data season_rates carry
      "matches"); fall back to the halves-n gate only.
  * CARRIED, NEVER SCORED — no change, pinned by the tripwire test
    (grep: no other reference in the file):
    - build_batch5.py lines 386–387 (h_ppg/a_ppg, h_pos/a_pos in the
      cand dict; never read by scoring).
  * DISPLAY ONLY — no change (rationale/reader text, never scored):
    analyse_batch4.py lines 324–325 (form/ppg/pos feed only the
    rationale string at line 909), reader_evidence.py and
    build_fixtures_file.py (evidence/fixtures display rows). The
    scanner allowlists the two display files whole; the tripwire
    test classifies the analyse_batch4 / build_batch5 lines per line
    — if they ever start feeding a rating, the test's exact-match
    expectation breaks.
  * CLEAN: model_core.py, goat_scoring.py, goat_merge.py,
    ne2_packet_adapter.py, learning.py, story_selector.py — no
    points/position rating input found.

Note on "position" as a word: it also means a player's playing
position (e.g. gismo player data) and a dict key in unrelated code.
The scanner therefore matches the RATING-INPUT patterns
(league_position, "points" as a performance value, ppg) and the
tripwire test reviews matches by file, not by blind substring. The
bare word "pts" is deliberately NOT a pattern: it is the unit in
"edge +2.1 pts" strings, a chart-points variable, and rationale
notes ("4 pts from 2") — all noise. A pts/ppg rating-input site is
still caught because the line that READS the value matches
"points"/"ppg" (e.g. pts = ...get("points") is caught by "points").

Stdlib only. No I/O except the scanner's file reads.
"""

import os
import re

BANNED_RATING_INPUTS = ("league_position", "league_points", "points",
                        "ppg", "points_per_game")

# Namespaces where a banned key is a RATING INPUT (violation).
RATING_NAMESPACES = ("rating", "ratings", "pi_ratings", "pi-rating",
                     "elo", "lambda", "lambdas", "features", "rates",
                     "attack", "defence", "defense", "xg")
# Namespaces where a banned key is DISPLAY ONLY (allowed, reported).
DISPLAY_NAMESPACES = ("rationale", "display", "evidence", "evidence_text",
                      "note", "notes", "reason", "summary_text")

# Source patterns that count as a banned rating-input use in code.
# Each is (regex, label). Deliberately narrow: "position" alone is
# NOT matched (player positions); only league position / points as a
# performance value / ppg.
SOURCE_PATTERNS = (
    (re.compile(r"league_position"), "league_position"),
    (re.compile(r"league_points"), "league_points"),
    (re.compile(r"points_per_game"), "points_per_game"),
    (re.compile(r"""['"]ppg['"]"""), "ppg"),
    (re.compile(r"""['"]points['"]"""), "points"),
    (re.compile(r"""\.get\(['"]points['"]\)"""), "points-get"),
)

# Files whose banned-key lines are DISPLAY ONLY (rationale/reader
# text, never scored). Whole-file allowlist, with the reason — the
# tripwire test asserts these files' matches stay display-shaped.
DISPLAY_ONLY_FILES = {
    "reader_evidence.py": "evidence-reader display rows only",
    "build_fixtures_file.py": "fixtures-file display rows only",
}
# (line, file) allowlist for rationale text inside scoring drivers:
# the line must contain a rationale/display marker to qualify.
RATIONALE_MARKERS = ("rationale", "Form:", "f\"Form:", "display",
                     "evidence_text")


def _is_rating_path(path):
    parts = [p.lower() for p in path]
    return any(ns in parts for ns in RATING_NAMESPACES)


def _is_display_path(path):
    parts = [p.lower() for p in path]
    return any(ns in parts for ns in DISPLAY_NAMESPACES)


def check_rating_inputs(mapping, path=()):
    """Scan a features/packet mapping for D25 violations.

    Returns {"violations": [...], "display_only": [...]} where each
    entry is {"path": "a.b.c", "key": ...}. A banned key under a
    rating namespace (or at the top level of a features dict) is a
    violation; under a display namespace it is display-only. Keys
    under any other namespace are reported as violations too — a
    rating input hiding in an unlabelled namespace is still a rating
    input until proven otherwise; the caller moves it to a display
    namespace (or removes it) to clear the tripwire.
    """
    violations, display_only = [], []
    if not isinstance(mapping, dict):
        return {"violations": violations, "display_only": display_only}
    for key, value in mapping.items():
        here = path + (str(key),)
        kl = str(key).lower()
        if kl in BANNED_RATING_INPUTS:
            entry = {"path": ".".join(here), "key": str(key)}
            if _is_display_path(path) and not _is_rating_path(path):
                display_only.append(entry)
            else:
                violations.append(entry)
        if isinstance(value, dict):
            sub = check_rating_inputs(value, here)
            violations.extend(sub["violations"])
            display_only.extend(sub["display_only"])
    return {"violations": violations, "display_only": display_only}


def scan_source_for_rating_inputs(source_text):
    """Scan one source file's text for banned rating-input uses.

    Returns [{"line": n, "pattern": label, "text": stripped line}].
    A line matches when it contains a SOURCE_PATTERNS pattern AND is
    not a display/rationale line (RATIONALE_MARKERS) and not a comment
    that merely NAMES the rule (lines mentioning D25/Q18 are the rule
    itself, not a use). Comment-only lines are skipped: a comment
    saying "never use ppg" is not a use of ppg.
    """
    hits = []
    for n, line in enumerate(source_text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "D25" in line or "Q18" in line:
            continue
        if any(m in line for m in RATIONALE_MARKERS):
            continue
        code = line.split("#", 1)[0]
        for pattern, label in SOURCE_PATTERNS:
            if pattern.search(code):
                hits.append({"line": n, "pattern": label,
                             "text": stripped[:160]})
                break
    return hits


def scan_file(path):
    """Scan one file. Display-only files return {"display_only": hits,
    "violations": []}; all other files return {"violations": hits}."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    hits = scan_source_for_rating_inputs(text)
    name = os.path.basename(path)
    if name in DISPLAY_ONLY_FILES:
        return {"violations": [], "display_only": hits,
                "display_reason": DISPLAY_ONLY_FILES[name]}
    return {"violations": hits, "display_only": []}


def scan_tree(root, filenames):
    """Scan the named files under root. Returns {filename: scan_file
    result} for files that exist (missing files are skipped — the
    caller decides whether a missing file is itself a failure)."""
    out = {}
    for name in filenames:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            out[name] = scan_file(path)
    return out
