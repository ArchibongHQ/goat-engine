#!/usr/bin/env python3
"""Build the GOAT AI Nightly Scorecard board (plan: nightly-scorecard-plan-2026-12-05).

Renders scorecard.html for one day from that day's run folder. Same design
as the live morning report (build_report.py) so the boards look like one
family: same CSS, same fonts, same cards, tables and badges.

Usage:
    python3 build_scorecard.py --run-dir ~/workspace/daily-runs/2026-12-04 \
        --out scorecard.html [--flavour main|whatsapp]

Inputs (all read-only, all optional except the guard below):
    scores.json        graded picks, per-slip stats, family splits (the scorer)
    verdicts.json      selections + no-bet rows (for the no-bet list)
    codes.json         booked slip codes + booked combined odds
    slips.json         built slips (fallback for slip odds if codes.json is absent)
    booking_<date>.json  booked legs per slip (fallback for booked-leg counts)
    fixtures.json      full fixture list (for the "no verdict" box)
    events.json        acquired fixture set (second check for the "no verdict" box)
    results.json       final scores / missing-result reasons (S10 notes)
    goals_rich_harm_<date>.json  paired harm monitor report (settled nightly
                              before this board builds; missing reads as
                              not yet run, never as OK)
    coverage.json          acquisition shares + payload_coverage usable shares
    scored_share.json      D-20 census: share of offered markets scored,
                              95 percent floor, logged-only residue
    closing_sweep_summary.json  D-14 closing capture counts: due scored
                              candidates with a pre-kickoff close, the
                              missed fixtures named, T-10 retry totals
    preview_search_<date>.json  rule-16 preview search record:
                              searched_ok counts per fixture, checked
                              against the verdict rows' previews_found
    enrichment_summary.json  D-28 per-step enrichment record: each
                              step ok, partial, missing or failed,
                              checked against its own summary fields
                              (early_enrichment_summary.json fallback)
    feeling_lucky_code.json   the Feeling Lucky code (authoritative; see below)
    feeling_lucky.json        built legs (code field is null pre-booking: NOT used)
    early_codes.json          fallback source for the Feeling Lucky code

Guard: if the run folder has neither scores.json nor verdicts.json, exit 2
with "nothing to score" -- the nightly runner turns that into the honest
one-line note instead of a board. If only an early pass exists
(early_verdicts.json / early scores), score what exists and label the board
"Early pass only -- the morning board never landed".

Feeling Lucky code -- where it lives (checked on the 4 Dec run folder):
    feeling_lucky_code.json holds the booked code (4 Dec: VX1NYJ, 1 leg,
    total odds 1.6, booked 12:27 UTC). feeling_lucky.json is written at
    build time BEFORE booking, so its "code" field is null -- never use it
    as the code source. early_codes.json also carries the code under
    slips.feeling_lucky.code. The Feeling Lucky slip is NOT in
    scores.json slips/slip_legs, so its row is built here by joining its
    booked leg(s) to the graded picks by eventId. On 4 Dec its only leg
    (Bologna v Roma, Home Team Total Corners Over 3.5 @1.6) lost -- Bologna
    had 3 home corners, so the slip is LOST and returns 0.
    Flavour main: the code cell reads "WhatsApp only". Flavour whatsapp:
    the code is printed. If no code file yields a code, both flavours show
    "WhatsApp only" and a warning is printed.

Slip status rule (an acca dies on one lost leg):
    LOST    if any graded leg lost (even if other legs are still playing).
    PENDING if no leg lost yet and at least one leg is still unsettled.
    WON     only when every leg is settled and none lost. A pushed leg
            (stake back) does not kill a slip, so it can still win.
    This is computed from the scorer's stats, not re-derived from the
    slip_verdict string alone; the verdict is used as a cross-check and a
    mismatch is flagged in the board footnote.

Slip odds: codes.json combined odds are the BOOKED odds -- what the code
actually pays. slips.json combined odds are pre-booking estimates and
differ on every 4 Dec slip (e.g. Overnight 2.35 estimated vs 1.89
booked), so codes.json is used first and slips.json only as a fallback.
The notional return (1 unit staked) follows the booked odds: a won slip
returns its odds, a lost slip returns 0, a pending slip returns nothing yet.

Legs are shown as "N booked of M planned" (ORACLE's phrasing): M is the legs
the scorer graded (the built slip), N is the legs on the ticket that was
actually shared. The booked ticket sometimes carries fewer legs -- legs
dropped at booking time (4 Dec: 100 odds graded 30, booked 27; Lottery
ticket 40 -> 37; Halves 10 10 -> 8; Overnight 6 -> 4, the booked ticket
being the early-pass one). Both counts are shown so the gap stays visible
instead of being hidden. When no code exists yet the cell reads
"— booked of M planned", never a guessed number.

Grade words -- the scorer's letters mapped to plain words (grading.py and
oracle_grading.py RESULT_LETTER: win W, loss L, push P, half-win V,
half-loss U):
    W -> WIN, L -> LOSS, P -> PUSH, V -> HALF-WIN, U -> HALF-LOSS
    no_result     -> PENDING (no final result fetched yet, never guessed)
    not_gradeable -> NOT GRADED (the match finished and has a score, but
                     the scorer has no grading rule for that market type;
                     on 4 Dec these are 1st/2nd-half total-goals markets)
    No scorer letter exists for VOID. A fixture that is cancelled or
    abandoned would arrive as no_result and is shown PENDING until the
    morning scoring says otherwise.

New scorer splits (Slice A) -- by_league, by_age_group,
by_confidence_band, rolling. If any key is missing the section reads
"Not available for this day". Nothing is ever invented to fill one.

Plain English throughout: short sentences, everyday words, every number
explained in one line. Profit is notional -- 1 unit per slip, no money
staked. The morning scoring is the final word.
"""

import argparse
import html
import json
import math
import os
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import booking_links

# --- design: copied from the live morning report (build_report.py) so the
# --- three boards look like one family. Do not restyle.
CSS = """
:root{--bg:#f7f7f5;--card:#fff;--text:#1a1a1a;--muted:#5c5c5c;--border:#ddd;
--agree:#1d7a3d;--agree-bg:#e2f3e8;--modify:#8a6100;--modify-bg:#fdf3d7;
--reject:#a12020;--reject-bg:#fbe4e4;--accent:#0b5cad;--accent-bg:#e3eefb}
@media(prefers-color-scheme:dark){:root{--bg:#141414;--card:#1e1e1e;--text:#ececec;
--muted:#a8a8a8;--border:#3a3a3a;--agree:#5fd08a;--agree-bg:#173a24;--modify:#e8b93e;
--modify-bg:#3d2f08;--reject:#f08a8a;--reject-bg:#3d1a1a;--accent:#7ab8f5;--accent-bg:#16283d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:1000px;margin:0 auto;padding:0 14px 40px}
nav{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--border);
padding:8px 0;z-index:10;display:flex;gap:14px;flex-wrap:wrap;font-size:14px}
nav a{color:var(--accent);text-decoration:none}
h1{font-size:26px;line-height:1.25;margin:18px 0 4px}
h2{font-size:20px;margin:28px 0 10px;border-bottom:2px solid var(--border);padding-bottom:4px}
h3{font-size:17px;margin:22px 0 8px}
.sub{color:var(--muted);font-size:14px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;
padding:14px 16px;margin:12px 0}
.badge{display:inline-block;padding:2px 10px;border-radius:20px;font-weight:700;font-size:13px}
.badge.pick{background:var(--agree-bg);color:var(--agree)}
.badge.nobet{background:var(--reject-bg);color:var(--reject)}
.badge.reject{background:var(--reject-bg);color:var(--reject)}
.badge.flag{background:var(--accent-bg);color:var(--accent)}
.statgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:12px 0}
.stat{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px;text-align:center}
.stat b{font-size:24px;display:block}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}
@media(max-width:560px){.grid2{grid-template-columns:1fr}}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:6px 8px;border-bottom:1px solid var(--border);text-align:left;vertical-align:top}
th{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.03em;white-space:nowrap}
tr.sel td{background:var(--agree-bg);font-weight:600}
.num{font-variant-numeric:tabular-nums;text-align:right}
.scroll{overflow-x:auto}
.bar{display:flex;height:6px;border-radius:3px;overflow:hidden;margin-top:6px;background:var(--border)}
.bar i{display:block;height:100%}
.bar .bw{background:var(--agree)}.bar .bl{background:var(--reject)}
.bar .bp{background:var(--modify)}.bar .bn{background:var(--muted)}
details.slip{background:var(--card);border:1px solid var(--border);border-radius:8px;margin:8px 0}
details.slip>summary{cursor:pointer;list-style:none;padding:9px 11px;display:grid;
grid-template-columns:1fr auto;gap:2px 10px}
details.slip>summary::-webkit-details-marker{display:none}
details.slip>summary .bar{grid-column:1/-1}
.sl1{font-weight:700}.sl3{grid-column:1/-1;font-size:13px;color:var(--muted)}
.slip-inside{padding:0 11px 10px}
table.mini{width:100%;border:0;font-size:13px}
table.mini td{padding:4px 6px}
table.mini tr:nth-child(even) td{background:rgba(127,127,127,.05)}
.pos{color:var(--agree);font-weight:700}.neg{color:var(--reject);font-weight:700}
details{margin-top:10px}
details summary{cursor:pointer;font-weight:600;color:var(--accent);padding:4px 0}
details table{margin-top:6px}
.meta{color:var(--muted);font-size:13px}
.note{background:var(--modify-bg);border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin:10px 0;font-size:14px}
.warn{background:var(--reject-bg);border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin:10px 0;font-size:14px}
footer{color:var(--muted);font-size:13px;margin-top:30px}
@media print{nav{display:none}body{background:#fff;color:#000}.card{border:1px solid #999;break-inside:avoid}
details{open:true}details>summary{display:none}}
"""

GRADE_WORDS = {
    "W": "WIN", "L": "LOSS", "P": "PUSH",
    "V": "HALF-WIN", "U": "HALF-LOSS",
    "no_result": "PENDING", "not_gradeable": "NOT GRADED",
}

FAMILY_NAMES = {
    "1x2": "Match result (1X2)", "double_chance": "Double Chance",
    "draw_no_bet": "Draw No Bet", "asian_handicap": "Asian Handicap",
    "handicap_3way": "Handicap (3-way)", "totals": "Total goals (Over/Under)",
    "asian_totals": "Asian total goals", "team_totals": "Team total goals",
    "btts": "Both teams to score", "both_halves": "Both Halves",
    "halves": "Half markets", "result_and_totals": "Result and total goals",
    "goal_bounds": "Goal Bounds", "to_qualify": "To qualify",
    "corners": "Corners", "cards_shots_fouls_offsides": "Cards, shots and fouls",
}

# F-332: one plain reason per code in no_bet_codes.NO_BET_CODES;
# tests/test_no_bet_codes_enum.py fails if this map drifts.
NO_BET_REASONS = {
    "kicked_off": "It had already kicked off.",
    "buffer": "Kickoff was too close to book safely.",
    "no_markets": "No markets were offered for it.",
    "srl": "It was a simulated match, which is never picked.",
    "data_void": "No usable odds data came back for it.",
    "phantom_11111111": "It was a placeholder fixture, never picked.",
    "no_positive_edge": "No story-aligned market had positive value.",
    "d42_non_senior": "Non-senior fixture with thin data.",
    "d42_no_story": "No story for this fixture and thin data.",
    "no_data": "Thin or absent data: no market could be priced honestly.",
    "no_value": "No story-aligned market had positive value.",
    "story_value_conflict": "The story and the value pointed different ways.",
    "nonsenior_thin": "Non-senior fixture with thin data.",
    "longshot_watch": "Below the confidence floor; watch only, never a pick.",
    "edge_quarantine": "Claimed edge was implausibly large and quarantined.",
    "coherence_gate": "The pick failed the coherence gate: value did not "
                      "survive calibrated pricing.",
    "data_honesty_gate": "Data was thin or the data scores disagreed.",
    "odds_check_gate": "No fresh odds check on the shipped market.",
    "hard_gate_withheld": "AI Mode enrichment was not complete, "
                          "so no pick was made.",
}


def codes_leg_count(entry):
    """Booked leg count from a codes entry in either shape.

    New entries carry leg detail in legs and leg_detail, with the
    count in leg_count and booked_legs. Legacy entries carry the
    count in legs and may have no count fields. Order: leg_count
    int, booked_legs int, legs int, then the length of leg_detail
    or legs when either is an array. Booleans are not ints. The
    detail itself is never returned, so it cannot leak into a
    message, a scorecard cell or a log line. Local copy in each
    script: these files also run copied into a run folder, where
    a new shared import could be missing.
    """
    if not isinstance(entry, dict):
        return None
    for key in ("leg_count", "booked_legs", "legs"):
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    for key in ("leg_detail", "legs"):
        value = entry.get(key)
        if isinstance(value, list) and value:
            return len(value)
    if isinstance(entry.get("leg_detail"), list) \
            or isinstance(entry.get("legs"), list):
        return 0
    return None


def is_labelled(pick):
    # F-349: gate-labelled board-only selections scored separately,
    # never headline. Legacy picks without the fields are headline.
    return bool(isinstance(pick, dict) and (pick.get("labelled") is True
                or pick.get("slip_eligible") is False
                or pick.get("gate_labels")))


def headline_picks(picks):
    picks=list(picks or [])
    if any(p.get("in_slip") is not None for p in picks if isinstance(p,dict)):
        return [p for p in picks if p.get("in_slip")]
    return [p for p in picks if not is_labelled(p)]


def code_html(code):
    """SportyBet code + load link for a delivered scorecard cell.

    "WhatsApp only" (Feeling Lucky, main flavour) and the empty
    marker pass through untouched: no code shown, no link invented.
    """
    if not code or code in ("WhatsApp only", "—"):
        return esc(code) if code else "—"
    try:
        return booking_links.codes_html(str(code))
    except ValueError:
        return esc(code)


def esc(value):
    return html.escape("" if value is None else str(value))


def fmt_pct(frac):
    """A fraction like 0.809 -> '80.9%'."""
    if frac is None:
        return "—"
    return f"{100 * frac:.1f}%"


def fmt_units(units):
    """Profit in units, with a real minus sign: -8.48 -> '−8.48'."""
    if units is None:
        return "—"
    sign = "−" if units < 0 else ("+" if units > 0 else "")
    return f"{sign}{abs(units):.2f}"


def fmt_roi(roi):
    if roi is None:
        return "—"
    sign = "−" if roi < 0 else ("+" if roi > 0 else "")
    return f"{sign}{abs(100 * roi):.2f}%"


def fmt_odds(odds):
    if odds is None:
        return "—"
    return f"{odds:.2f}"


def fmt_clv_pct(pct):
    """CLV in percent, e.g. -0.1 -> '−0.10%'. Positive means the price taken
    was better than the closing price."""
    if pct is None:
        return "—"
    sign = "+" if pct > 0 else ("−" if pct < 0 else "")
    return f"{sign}{abs(pct):.2f}%"


def num_cell(value):
    """Table cell for a count: the number, or — when the key is missing."""
    return value if value is not None else "—"


def pending_legs(row):
    """Unsettled legs in a split row: n − n_graded, or None when either
    count is missing (so the cell reads —, never a negative number)."""
    n = (row or {}).get("n")
    graded = (row or {}).get("n_graded")
    if n is None or graded is None:
        return None
    return max(0, n - graded)


def kickoff_hhmm(kickoff_wat):
    """'2026-12-04 20:45:00+01:00' -> '20:45'."""
    if not kickoff_wat:
        return "—"
    try:
        return str(kickoff_wat)[11:16]
    except Exception:
        return "—"


def load_json(path):
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        print(f"warning: could not read {path}: {exc}", file=sys.stderr)
        return None


def load_json_any(run_dir, names):
    for name in names:
        data = load_json(os.path.join(run_dir, name))
        if data is not None:
            return data, name
    return None, None


def grade_word(pick):
    """Plain word for one graded pick. See the module docstring for the map.

    A missing or empty grade is NOT GRADED (a data gap, not a match still
    waiting on a result). The lookup is case-insensitive, so a lowercase
    "w" still reads WIN. Anything outside the map is uppercased and
    ESCAPED at the source — the word goes straight into the fixture badge.
    """
    grade = (pick or {}).get("grade") or {}
    outcome = grade.get("outcome")
    if not isinstance(outcome, str) or not outcome:
        return "NOT GRADED"
    if outcome in GRADE_WORDS:
        return GRADE_WORDS[outcome]
    upper = outcome.upper()
    if upper in GRADE_WORDS:
        return GRADE_WORDS[upper]
    return esc(upper)


def grade_class(word):
    if word in ("WIN", "HALF-WIN"):
        return "pos"
    if word in ("LOSS", "HALF-LOSS"):
        return "neg"
    return ""


def slip_status(stats):
    """WON / LOST / PENDING from the scorer's per-slip stats.

    LOST if any graded leg lost (one lost leg kills an acca, even if other
    legs are still playing). PENDING if nothing lost yet but legs are still
    unsettled. WON only when every leg is settled and none lost -- a pushed
    leg (stake back) does not kill the slip.
    """
    stats = stats or {}
    n_loss = stats.get("n_loss") or 0
    n_unsettled = stats.get("n_unsettled") or 0
    n = stats.get("n") or 0
    n_graded = stats.get("n_graded") or 0
    if n_loss > 0:
        return "LOST"
    if n_unsettled > 0:
        return "PENDING"
    if n and n_graded == n:
        return "WON"
    if n_graded == 0 and n == 0:
        return "PENDING"
    return "PENDING"


def verdict_to_status(verdict):
    """The scorer's slip_verdict string -> WON / LOST / PENDING."""
    if verdict == "W":
        return "WON"
    if verdict == "L":
        return "LOST"
    return "PENDING"


def notional_return(status, slip_odds):
    """What 1 unit staked returns: a won slip returns its odds, a lost slip
    returns 0, a pending slip returns nothing yet. Returns (text, number)."""
    if status == "WON" and slip_odds:
        return fmt_odds(slip_odds), slip_odds
    if status == "LOST":
        return "0.00", 0.0
    return "—", None


def booked_str(planned, booked):
    """One cell for a slip's legs, in ORACLE's phrasing: '27 booked of 30
    planned'. A missing booked count (no code yet, no booking file) reads
    '— booked of N planned' rather than inventing a number; a missing
    planned count reads '—'."""
    if planned is None:
        return "—"
    if booked is None:
        return f"— booked of {planned} planned"
    return f"{booked} booked of {planned} planned"


def bar_segments(n_win, n_loss, n_push, n_pending, n):
    """Win/loss/push/pending shares of a slip's legs as percentages that add
    to 100 (or all zeros when the slip has no legs). Each entry is
    (css_class, percent)."""
    if not n or n <= 0:
        return [("bw", 0.0), ("bl", 0.0), ("bp", 0.0), ("bn", 0.0)]
    return [
        ("bw", 100.0 * (n_win or 0) / n),
        ("bl", 100.0 * (n_loss or 0) / n),
        ("bp", 100.0 * (n_push or 0) / n),
        ("bn", 100.0 * (n_pending or 0) / n),
    ]


def price_band(odds):
    """Which price band a leg's taken odds fall in (ORACLE's bands)."""
    if odds is None:
        return None
    if odds < 1.30:
        return "1.00–1.29"
    if odds < 1.60:
        return "1.30–1.59"
    if odds < 2.00:
        return "1.60–1.99"
    if odds < 3.00:
        return "2.00–2.99"
    return "3.00+"


PRICE_BANDS = ["1.00–1.29", "1.30–1.59", "1.60–1.99", "2.00–2.99", "3.00+"]


def aggregate_rows(picks, key_fn):
    """Split graded picks by key_fn(pick) -> label. Each row: n, n_graded,
    n_win, n_loss, n_push, hit_rate, profit_units, roi (flat 1 unit staked
    per leg, so roi = profit / settled legs). Rows sorted best hit rate
    first. A leg with no grade counts in n but in no settled bucket."""
    rows = {}
    for pick in picks or []:
        label = key_fn(pick)
        if label is None:
            continue
        row = rows.setdefault(label, {"n": 0, "n_graded": 0, "n_win": 0,
                                      "n_loss": 0, "n_push": 0,
                                      "profit_units": 0.0})
        row["n"] += 1
        word = grade_word(pick)
        profit = (pick.get("grade") or {}).get("profit_units")
        if word in ("WIN", "HALF-WIN"):
            row["n_graded"] += 1
            row["n_win"] += 1
        elif word in ("LOSS", "HALF-LOSS"):
            row["n_graded"] += 1
            row["n_loss"] += 1
        elif word == "PUSH":
            row["n_graded"] += 1
            row["n_push"] += 1
        if isinstance(profit, (int, float)):
            row["profit_units"] += profit
    out = []
    for label, row in rows.items():
        graded = row["n_graded"]
        row["hit_rate"] = (row["n_win"] / graded) if graded else None
        row["roi"] = (row["profit_units"] / graded) if graded else None
        row["label"] = label
        out.append(row)
    out.sort(key=lambda r: (-(r["hit_rate"] if r["hit_rate"] is not None else -1),
                            -(r["n_graded"])))
    return out


def biggest_lists(picks, limit=10):
    """Top legs by taken odds among the won and among the lost, for the
    biggest-wins / biggest-misses cards. Returns (wins, misses)."""
    won = []
    lost = []
    for pick in picks or []:
        word = grade_word(pick)
        odds = pick.get("odds")
        if odds is None:
            continue
        if word in ("WIN", "HALF-WIN"):
            won.append(pick)
        elif word in ("LOSS", "HALF-LOSS"):
            lost.append(pick)
    won.sort(key=lambda p: -(p.get("odds") or 0))
    lost.sort(key=lambda p: -(p.get("odds") or 0))
    return won[:limit], lost[:limit]


# ---------------------------------------------------------------- data
def gather(run_dir, flavour):
    """Read the run folder and return one dict of everything the board needs.
    Missing pieces stay None and render as 'Not available for this day' --
    nothing is ever invented."""
    out = {"run_dir": run_dir, "flavour": flavour, "warnings": []}

    date_iso = os.path.basename(os.path.normpath(run_dir))
    out["date_iso"] = date_iso
    try:
        y, m, d = (int(x) for x in date_iso.split("-"))
        day = date(y, m, d)
        out["weekday"] = day.strftime("%A")
        out["title_date"] = f"{day.day}-{day.month}-{day.year}"
    except Exception:
        out["weekday"] = ""
        out["title_date"] = date_iso

    scores = load_json(os.path.join(run_dir, "scores.json"))
    verdicts_data = load_json(os.path.join(run_dir, "verdicts.json"))
    early_verdicts = load_json(os.path.join(run_dir, "early_verdicts.json"))
    early_scores = load_json(os.path.join(run_dir, "early_scores.json"))

    # Early-pass-only path: no main scores, but an early pass exists.
    if scores is None and early_scores is not None:
        scores = early_scores
        out["early_pass_only"] = True
    else:
        out["early_pass_only"] = False

    if scores is None and verdicts_data is None and early_verdicts is None:
        return None  # guard: nothing to score (caller exits non-zero)

    out["scores"] = scores
    out["has_scores"] = scores is not None

    # Verdict rows: the main file if present, else the early pass.
    verdict_rows = []
    verdicts_source = None
    if isinstance(verdicts_data, dict) and isinstance(verdicts_data.get("verdicts"), list):
        verdict_rows = verdicts_data["verdicts"]
        verdicts_source = "verdicts.json"
    elif isinstance(verdicts_data, list):
        verdict_rows = verdicts_data
        verdicts_source = "verdicts.json"
    elif isinstance(early_verdicts, dict) and isinstance(early_verdicts.get("verdicts"), list):
        verdict_rows = early_verdicts["verdicts"]
        verdicts_source = "early_verdicts.json"
        out["early_pass_only"] = True
    elif isinstance(early_verdicts, list):
        verdict_rows = early_verdicts
        verdicts_source = "early_verdicts.json"
        out["early_pass_only"] = True
    out["verdict_rows"] = verdict_rows
    out["verdicts_source"] = verdicts_source

    # Graded picks: from scores.json when present, else rebuilt from verdicts.
    if scores is not None:
        out["picks"] = list(scores.get("picks") or [])
    else:
        out["picks"] = []
    results = load_json(os.path.join(run_dir, "results.json"))
    out["results"] = results
    results_by_id = {}
    if isinstance(results, dict) and isinstance(results.get("results"), list):
        for row in results["results"]:
            eid = row.get("event_id") or row.get("eventId")
            if eid:
                results_by_id[eid] = row
    out["results_by_id"] = results_by_id
    missing_reasons = {}
    if isinstance(results, dict) and isinstance(results.get("missing"), list):
        for row in results["missing"]:
            eid = row.get("eventId") or row.get("event_id")
            if eid:
                missing_reasons[eid] = row.get("reason") or ""
    out["missing_reasons"] = missing_reasons

    # --- codes + slip odds (booked odds first, built-slip odds as fallback)
    codes_data = load_json(os.path.join(run_dir, "codes.json"))
    codes = {}
    codes_odds = {}
    codes_legs = {}
    if isinstance(codes_data, dict):
        if isinstance(codes_data.get("codes"), dict):
            codes = dict(codes_data["codes"])
        if isinstance(codes_data.get("slips"), list):
            for row in codes_data["slips"]:
                name = row.get("category") or row.get("name")
                if name:
                    codes.setdefault(name, row.get("code"))
                    if row.get("combined_odds") is not None:
                        codes_odds[name] = row.get("combined_odds")
                    _count = codes_leg_count(row)
                    if _count is not None:
                        codes_legs[name] = _count
    out["codes"] = codes
    booking = load_json(os.path.join(run_dir, f"booking_{date_iso}.json"))
    booking_by_name = {}
    if isinstance(booking, dict) and isinstance(booking.get("slips"), dict):
        for _key, row in booking["slips"].items():
            if isinstance(row, dict):
                booking_by_name[_key] = row
    out["booking_by_name"] = booking_by_name
    # Booking file keys are slugs (three_odds, hundred_odds...); map them to
    # slip names by matching the code, which is the same in both files.
    code_to_booking = {}
    for row in booking_by_name.values():
        if row.get("code"):
            code_to_booking[row["code"]] = row
    out["code_to_booking"] = code_to_booking

    slips_data = load_json(os.path.join(run_dir, "slips.json"))
    slips_odds = {}
    if isinstance(slips_data, dict) and isinstance(slips_data.get("slips"), list):
        for row in slips_data["slips"]:
            name = row.get("name") or row.get("display_name")
            if name and row.get("combined_odds") is not None:
                slips_odds[name] = row.get("combined_odds")
    out["slips_odds"] = slips_odds

    def slip_odds_for(name):
        if name in codes_odds:
            return codes_odds[name], "booked"
        if name in slips_odds:
            return slips_odds[name], "built"
        return None, None

    out["slip_odds_for"] = slip_odds_for

    def booked_legs_for(name):
        if name in codes_legs:
            return codes_legs[name]
        code = codes.get(name)
        if code and code in code_to_booking:
            return code_to_booking[code].get("booked")
        return None

    out["booked_legs_for"] = booked_legs_for

    # --- Feeling Lucky: code from feeling_lucky_code.json first (the booked
    # --- code); feeling_lucky.json's code is null pre-booking, never use it
    # --- as the source. early_codes.json is the last fallback.
    fl_code = None
    fl_source = None
    fl_code_data = load_json(os.path.join(run_dir, "feeling_lucky_code.json"))
    if isinstance(fl_code_data, dict) and fl_code_data.get("code"):
        fl_code = fl_code_data["code"]
        fl_source = "feeling_lucky_code.json"
    if not fl_code:
        early_codes = load_json(os.path.join(run_dir, "early_codes.json"))
        try:
            fl_code = early_codes["slips"]["feeling_lucky"]["code"]
            fl_source = "early_codes.json"
        except Exception:
            fl_code = None
    if not fl_code:
        fl_data = load_json(os.path.join(run_dir, "feeling_lucky.json"))
        if isinstance(fl_data, dict) and fl_data.get("code"):
            fl_code = fl_data["code"]
            fl_source = "feeling_lucky.json"
    out["fl_code"] = fl_code
    out["fl_source"] = fl_source
    if not fl_code:
        out["warnings"].append(
            "No Feeling Lucky code was found in the run folder "
            "(feeling_lucky_code.json, early_codes.json and feeling_lucky.json "
            "all came back empty), so both copies show 'WhatsApp only'."
        )

    # Feeling Lucky legs: the booked legs joined to the graded picks.
    fl_legs = []
    fl_total_odds = None
    if isinstance(fl_code_data, dict):
        fl_total_odds = fl_code_data.get("totalOdds")
        for leg in fl_code_data.get("booked_legs") or []:
            fl_legs.append(leg)
    fl_from_booked = bool(fl_legs)
    if not fl_legs:
        fl_data = load_json(os.path.join(run_dir, "feeling_lucky.json"))
        if isinstance(fl_data, dict):
            fl_total_odds = fl_total_odds or fl_data.get("total_odds")
            for leg in fl_data.get("legs") or []:
                fl_legs.append(leg)
    out["fl_legs"] = fl_legs
    out["fl_from_booked"] = fl_from_booked
    out["fl_total_odds"] = fl_total_odds
    pick_by_id = {p.get("eventId"): p for p in out["picks"] if p.get("eventId")}
    out["pick_by_id"] = pick_by_id
    fl_graded = []
    for leg in fl_legs:
        pick = pick_by_id.get(leg.get("eventId"))
        fl_graded.append({"leg": leg, "pick": pick})
    out["fl_graded"] = fl_graded

    # Slip legs (scores.json slip_legs): which legs sit on which slip, for
    # the per-slip detail cards and the Slips column in the fixture list.
    slip_legs = {}
    if scores is not None:
        slip_legs = scores.get("slip_legs") or {}
    out["slip_legs"] = slip_legs
    membership = {}
    for slip_name, entry in slip_legs.items():
        for leg in (entry or {}).get("legs") or []:
            eid = (leg or {}).get("eventId")
            if eid and slip_name not in membership.setdefault(eid, []):
                membership[eid].append(slip_name)
    for item in fl_graded:
        eid = (item.get("leg") or {}).get("eventId")
        if eid and "Feeling Lucky" not in membership.setdefault(eid, []):
            membership[eid].append("Feeling Lucky")
    out["slip_membership"] = membership

    # --- fixtures with no verdict at all.
    # The acquired set (events.json) is the first check; the full listing
    # (fixtures.json) is the second. On 4 Dec events.json holds exactly the
    # 229 analysed fixtures, so its gap is empty and the real gap (25
    # fixtures) sits between the listing and the analysis.
    verdict_ids = {r.get("eventId") for r in verdict_rows if r.get("eventId")}
    out["verdict_ids"] = verdict_ids
    no_verdict = []
    fixtures_data = load_json(os.path.join(run_dir, "fixtures.json"))
    fixtures_by_id = {}
    if isinstance(fixtures_data, list):
        for row in fixtures_data:
            if row.get("eventId"):
                fixtures_by_id[row["eventId"]] = row
    elif isinstance(fixtures_data, dict) and isinstance(fixtures_data.get("fixtures"), list):
        for row in fixtures_data["fixtures"]:
            if row.get("eventId"):
                fixtures_by_id[row["eventId"]] = row
    out["fixtures_by_id"] = fixtures_by_id
    for eid, row in sorted(fixtures_by_id.items(),
                            key=lambda kv: str(kv[1].get("ko") or kv[1].get("kickoff_wat") or "")):
        if eid not in verdict_ids:
            no_verdict.append(row)
    out["no_verdict_fixtures"] = no_verdict
    out["fixtures_count"] = len(fixtures_by_id)

    events_ids = None
    events_path = os.path.join(run_dir, "events.json")
    if os.path.exists(events_path):
        # events.json is huge (140 MB on 4 Dec): read eventIds with a scan
        # instead of loading the whole file.
        try:
            import re
            found = set()
            with open(events_path, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    found.update(re.findall(r"sr:match:\d+", line))
            events_ids = found
        except Exception as exc:
            out["warnings"].append(f"Could not scan events.json: {exc}")
            events_ids = None
    out["events_ids"] = events_ids
    out["events_gap"] = sorted(events_ids - verdict_ids) if events_ids is not None else None

    # Goals-rich harm + coverage: written before this board builds
    # (nightly paired settlement, acquisition). Missing or corrupt
    # stays None and renders as not yet run, never as OK.
    harm, harm_name = load_json_any(
        run_dir, (f"goals_rich_harm_{date_iso}.json",
                  "goals_rich_harm.json"))
    out["harm"] = harm if isinstance(harm, dict) and harm else None
    out["harm_source"] = harm_name if out["harm"] else None
    coverage = load_json(os.path.join(run_dir, "coverage.json"))
    out["coverage"] = coverage if isinstance(coverage, dict) and coverage else None
    # Scored-share census (D-20): written by the morning board.
    # Missing or corrupt stays None and renders as not available,
    # never as meeting the floor.
    census = load_json(os.path.join(run_dir, "scored_share.json"))
    out["scored_share"] = census if isinstance(census, dict) and census else None
    # Closing-sweep summary (D-14): written once the day's kickoffs
    # have passed. Missing or corrupt stays None and renders as not
    # available, never as full closing coverage.
    sweep = load_json(os.path.join(run_dir, "closing_sweep_summary.json"))
    out["closing_sweep"] = sweep if isinstance(sweep, dict) and sweep else None
    # Preview-search record (rule 16): every fixture is owed a
    # search and the count found is recorded per fixture. Missing
    # or corrupt stays None and renders as not available, never
    # as every fixture searched.
    preview, preview_name = load_json_any(
        run_dir, (f"preview_search_{date_iso}.json",
                  "preview_search.json"))
    out["preview_search"] = (preview if isinstance(preview, dict)
                             and preview else None)
    out["preview_search_source"] = (preview_name
                                    if out["preview_search"] else None)
    # 3.0 Odds Enhanced paired measurement (18 Dec 2026, live
    # label fixed 20 Dec): report written by three_odds_enhanced.py.
    # The legacy shadow report name is still read. Missing renders
    # as not yet run.
    shadow, _shadow_name = load_json_any(
        run_dir, ("three_odds_enhanced_paired_report.json",
                  "three_odds_shadow_report.json"))
    out["three_odds_enhanced"] = (shadow if isinstance(shadow, dict)
                                  and shadow else None)
    out["three_odds_shadow"] = out["three_odds_enhanced"]
    # Enrichment summary (D-28): every enrichment step reports by
    # name. Missing or corrupt stays None and renders as not
    # available, never as every step ran.
    enrich, enrich_name = load_json_any(
        run_dir, ("enrichment_summary.json",
                  "early_enrichment_summary.json"))
    out["enrichment_summary"] = (enrich if isinstance(enrich, dict)
                                 and enrich else None)
    out["enrichment_summary_source"] = (enrich_name
                                        if out["enrichment_summary"]
                                        else None)

    return out


def clv_for_pick(pick):
    """(closing_odds, clv_pct, usable) for one pick, or (None, None, False)
    when no closing price exists. clv_pct is the percent form: positive
    means the price taken was better than the closing price."""
    clv = (pick or {}).get("clv") or {}
    if clv.get("clv") != "available":
        return None, None, False
    closing = clv.get("closing_odds")
    pct = clv.get("clv_pct")
    usable = bool(clv.get("usable"))
    return closing, (float(pct) if isinstance(pct, (int, float)) else None), usable


def clv_summary(data):
    """Day CLV from the scorer's summary when present, else computed from
    the picks over usable legs only (the scorer's own rule: legs with no
    partner price are published but left out of the mean)."""
    scores = data.get("scores") or {}
    summary = scores.get("summary") or {}
    clv_block = summary.get("clv") or {}
    picks = headline_picks(data.get("picks"))
    usable = []
    for pick in picks:
        _close, pct, is_usable = clv_for_pick(pick)
        if is_usable and pct is not None:
            usable.append((pct, pick))
    computed_mean = (sum(p for p, _ in usable) / len(usable)) if usable else None
    computed_share = (sum(1 for p, _ in usable if p > 0) / len(usable)) if usable else None
    return {
        "mean_pct": clv_block.get("mean_clv_pct", computed_mean),
        "n_with": clv_block.get("n_with_closing_price", len(usable)),
        "n_picks": clv_block.get("n_picks", len(picks)),
        "usable": usable,
        "computed_mean": computed_mean,
        "computed_share": computed_share,
    }


def best_worst_slip(data):
    """Best slip: the won slip with the highest booked odds (the one that
    paid the most). If no slip won, the slip with the best settled hit
    rate. Worst slip: the lost slip with the most legs lost (ties broken by
    the lowest hit rate). Returns (best, worst) as (name, stats, odds)."""
    scores = data.get("scores") or {}
    slips = scores.get("slips") or {}
    if not slips:
        return None, None
    rows = []
    for name, entry in slips.items():
        stats = (entry or {}).get("stats") or {}
        odds, _src = data["slip_odds_for"](name)
        rows.append((name, stats, slip_status(stats), odds))
    won = [r for r in rows if r[2] == "WON"]
    if won:
        best = max(won, key=lambda r: (r[3] or 0))
    else:
        settled = [r for r in rows if (r[1].get("n_graded") or 0) > 0]
        best = max(settled, key=lambda r: (r[1].get("hit_rate") or 0)) if settled else rows[0]
    lost = [r for r in rows if r[2] == "LOST"]
    if lost:
        worst = max(lost, key=lambda r: (r[1].get("n_loss") or 0,
                                         -(r[1].get("hit_rate") or 0)))
    else:
        worst = None
    return best, worst


def lessons(data, clv):
    """2-3 plain-English observations from the computed tables. Observations
    only -- never a recommendation to change anything."""
    lines = []
    scores = data.get("scores") or {}
    summary = scores.get("summary") or {}
    families = summary.get("by_market_family") or {}
    fam_rows = []
    for name, stats in families.items():
        # Families with no settled legs have no ROI yet; they cannot be
        # best or worst -- ranking them would crown an empty family.
        if (stats or {}).get("roi") is None:
            continue
        if (stats or {}).get("n_graded") is not None and (stats.get("n") or 0) >= 3:
            fam_rows.append((name, stats))
    if fam_rows:
        by_roi = sorted(fam_rows, key=lambda kv: (kv[1].get("roi") if kv[1].get("roi") is not None else -99))
        worst_name, worst = by_roi[0]
        best_name, best = by_roi[-1]
        if (best.get("roi") or 0) >= 0.05:
            lines.append(
                f"{esc(FAMILY_NAMES.get(best_name, best_name))} was the best market family: "
                f"{best.get('n_graded')} legs settled, {fmt_pct(best.get('hit_rate'))} won, "
                f"{fmt_units(best.get('profit_units'))} units."
            )
        if (worst.get("roi") or 0) <= -0.10:
            lines.append(
                f"{esc(FAMILY_NAMES.get(worst_name, worst_name))} was the worst market family: "
                f"{worst.get('n_graded')} legs settled, {fmt_pct(worst.get('hit_rate'))} won, "
                f"{fmt_units(worst.get('profit_units'))} units."
            )
    bands = scores.get("by_confidence_band")
    if isinstance(bands, list) and bands:
        worst_band = None
        for band in bands:
            gap = band.get("band_midpoint_gap", band.get("gap"))
            if gap is None:
                continue
            _worst_gap = None if worst_band is None else worst_band.get(
                "band_midpoint_gap", worst_band.get("gap"))
            if worst_band is None or gap < _worst_gap:
                worst_band = band
        _worst_gap = None if worst_band is None else worst_band.get(
            "band_midpoint_gap", worst_band.get("gap"))
        if worst_band is not None and (_worst_gap or 0) <= -0.10:
            lines.append(
                f"The {esc(str(worst_band.get('band')))} confidence band was the most "
                f"over-confident: its band midpoint diagnostic was {fmt_pct(worst_band.get('band_midpoint_fraction', worst_band.get('claimed')))} but "
                f"only hit {fmt_pct(worst_band.get('hit_rate'))}."
            )
    leagues = scores.get("by_league")
    if isinstance(leagues, list) and leagues:
        ranked = [row for row in leagues if row.get("ranked")]
        if ranked:
            ranked_sorted = sorted(
                ranked,
                key=lambda r: (r.get("hit_rate") if r.get("hit_rate") is not None else -1),
            )
            best_lg, worst_lg = ranked_sorted[-1], ranked_sorted[0]
            if (best_lg.get("hit_rate") or 0) >= 0.9 and (best_lg.get("n_graded") or 0) >= 3:
                lines.append(
                    f"{esc(str(best_lg.get('league')))} was the best league: "
                    f"{best_lg.get('n_graded')} legs, {fmt_pct(best_lg.get('hit_rate'))} won."
                )
            if (worst_lg.get("hit_rate") is not None
                    and worst_lg.get("hit_rate") <= 0.6
                    and (worst_lg.get("n_graded") or 0) >= 3):
                lines.append(
                    f"{esc(str(worst_lg.get('league')))} was the worst league: "
                    f"{worst_lg.get('n_graded')} legs, {fmt_pct(worst_lg.get('hit_rate'))} won."
                )
    if clv.get("computed_share") is not None and clv["computed_share"] < 0.35:
        lines.append(
            f"Only {clv['computed_share'] * 100:.0f}% of the legs with a closing price "
            f"beat the closing price. Most picks were taken at a worse price than "
            f"the market closed at."
        )
    return lines[:3]


# ---------------------------------------------------------------- sections
def unavailable(what):
    return (f"<p class=\"sub\">Not available for this day — {esc(what)} was not "
            f"in this day's scores file.</p>\n")


def section_s1(data):
    scores = data.get("scores") or {}
    summary = scores.get("summary") or {}
    overall = summary.get("overall") or {}
    if not overall:
        return ("<h2 id=\"glance\">The day at a glance</h2>\n"
                + unavailable("the day's headline numbers"))
    n = overall.get("n") or 0
    n_graded = overall.get("n_graded") or 0
    n_win = overall.get("n_win") or 0
    n_loss = overall.get("n_loss") or 0
    n_push = overall.get("n_push") or 0
    pending = n - n_graded
    n_no_result = (summary.get("unsettleable") or {}).get("n_no_result")
    n_not_gradeable = (summary.get("unsettleable") or {}).get("n_not_gradeable")
    if n_no_result is None:
        n_no_result = sum(1 for p in headline_picks(data.get("picks"))
                          if (p.get("grade") or {}).get("outcome") == "no_result")
    if n_not_gradeable is None:
        n_not_gradeable = sum(1 for p in headline_picks(data.get("picks"))
                              if (p.get("grade") or {}).get("outcome") == "not_gradeable")
    lab = summary.get("labelled_separate") or {}
    if not lab:
        _lab_picks = [p for p in data.get("picks") or [] if is_labelled(p)]
        if _lab_picks:
            lab = aggregate_rows(_lab_picks, lambda p: "labelled")[0]
    profit = overall.get("profit_units")
    roi = overall.get("roi")
    best, worst = best_worst_slip(data)
    html_out = ["<h2 id=\"glance\">The day at a glance</h2>"]
    html_out.append("<div class=\"statgrid\">")
    html_out.append(f"<div class=\"stat\"><b>{n_graded} of {n}</b>Legs settled</div>")
    html_out.append(f"<div class=\"stat\"><b>{n_win}</b>Legs won</div>")
    html_out.append(f"<div class=\"stat\"><b>{n_loss}</b>Legs lost</div>")
    html_out.append(f"<div class=\"stat\"><b>{n_push}</b>Pushes (stake back)</div>")
    html_out.append(f"<div class=\"stat\"><b>{pending}</b>Not settled yet</div>")
    html_out.append(f"<div class=\"stat\"><b>{fmt_pct(overall.get('hit_rate'))}</b>Hit rate</div>")
    profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
    html_out.append(
        f"<div class=\"stat\"><b class=\"{profit_cls}\">{fmt_units(profit)} units</b>"
        f"Profit ({fmt_roi(roi)} return)</div>")
    slip_statuses = [row["status"] for row in slip_rows(data)[0]]
    html_out.append(
        f"<div class=\"stat\"><b class=\"pos\">{slip_statuses.count('WON')}</b>"
        f"Slips won</div>")
    html_out.append(
        f"<div class=\"stat\"><b class=\"neg\">{slip_statuses.count('LOST')}</b>"
        f"Slips lost</div>")
    html_out.append(
        f"<div class=\"stat\"><b>{slip_statuses.count('PENDING')}</b>"
        f"Slips pending</div>")
    html_out.append("</div>")
    html_out.append(
        f"<p>{n_graded} legs have a final result out of {n} picked. "
        f"Of those, {n_win} won, {n_loss} lost and {n_push} pushed "
        f"(stake back). {n_no_result} legs have no result yet and "
        f"{n_not_gradeable} finished but could not be graded — the scorer "
        f"has no grading rule for those half-time total-goals markets. "
        f"The day's hit rate is {fmt_pct(overall.get('hit_rate'))} "
        f"({n_win} wins from {n_graded} settled legs).</p>")
    html_out.append(
        "<p>Headline numbers count clean selections only. "
        "Gate-labelled board-only selections keep their market, are "
        "scored separately below, and never enter the headline.</p>")
    if lab and (lab.get("n") or 0):
        html_out.append(
            f"<p><b>Labelled board-only (separate):</b> "
            f"{lab.get('n_graded') or 0} of {lab.get('n') or 0} settled, "
            f"{lab.get('n_win') or 0} won, {lab.get('n_loss') or 0} lost, "
            f"{lab.get('n_push') or 0} pushed, hit rate "
            f"{fmt_pct(lab.get('hit_rate'))}, profit "
            f"{fmt_units(lab.get('profit_units'))} units.</p>")
    html_out.append(
        f"<p>Profit is {fmt_units(profit)} units on {fmt_roi(roi)} return. "
        f"Profit here is notional: 1 unit staked per slip, for measuring "
        f"only — no money was staked.</p>")
    if best is not None:
        b_name, b_stats, b_status, b_odds = best
        html_out.append(
            f"<p><b>Best slip:</b> {esc(b_name)} — {b_status.lower()}, "
            f"{b_stats.get('n_win') or 0} of {b_stats.get('n') or 0} legs won, "
            f"returns {fmt_odds(b_odds)} on 1 unit.</p>")
    if worst is not None:
        w_name, w_stats, _w_status, _w_odds = worst
        html_out.append(
            f"<p><b>Worst slip:</b> {esc(w_name)} — lost, "
            f"{w_stats.get('n_loss') or 0} of {w_stats.get('n') or 0} legs lost.</p>")
    return "\n".join(html_out) + "\n"


def slip_rows(data):
    """One dict per slip row: the scored slips in file order, then Feeling
    Lucky (which the scorer never grades as a slip)."""
    scores = data.get("scores") or {}
    slips = scores.get("slips") or {}
    rows = []
    status_mismatches = []
    for name, entry in slips.items():
        entry = entry or {}
        stats = entry.get("stats") or {}
        status = slip_status(stats)
        verdict_status = verdict_to_status(stats.get("slip_verdict"))
        if verdict_status != status and stats.get("slip_verdict") is not None:
            status_mismatches.append(
                f"{name}: the scorer's verdict says {verdict_status} but the "
                f"leg counts say {status}."
            )
        odds, _src = data["slip_odds_for"](name)
        ret_text, _ret = notional_return(status, odds)
        rows.append({
            "name": name, "code": data["codes"].get(name),
            "n_legs": stats.get("n"), "n_booked": data["booked_legs_for"](name),
            "legs_text": booked_str(stats.get("n"), data["booked_legs_for"](name)),
            "n_win": stats.get("n_win"), "n_loss": stats.get("n_loss"),
            "n_push": stats.get("n_push"),
            "n_pending": stats.get("n_unsettled"),
            "status": status, "odds": odds, "return": ret_text,
        })
    # Feeling Lucky: graded here from its booked leg(s) in the picks.
    fl_legs = data.get("fl_graded") or []
    if fl_legs:
        n_win = n_loss = n_push = n_pending = 0
        for item in fl_legs:
            pick = item.get("pick")
            if pick is None:
                n_pending += 1
                continue
            word = grade_word(pick)
            if word in ("WIN", "HALF-WIN"):
                n_win += 1
            elif word in ("LOSS", "HALF-LOSS"):
                n_loss += 1
            elif word == "PUSH":
                n_push += 1
            else:
                n_pending += 1
        stats = {"n_loss": n_loss, "n_unsettled": n_pending,
                 "n": len(fl_legs), "n_graded": len(fl_legs) - n_pending}
        status = slip_status(stats)
        odds = data.get("fl_total_odds")
        ret_text, _ret = notional_return(status, odds)
        code = data.get("fl_code")
        if data["flavour"] == "main":
            code_cell = "WhatsApp only"
        else:
            code_cell = code if code else "WhatsApp only"
        rows.append({
            "name": "Feeling Lucky", "code": code_cell,
            "n_legs": len(fl_legs),
            # Booked is known only when the legs came from the booked file;
            # legs from the built file are the plan, not the ticket.
            "n_booked": len(fl_legs) if data.get("fl_from_booked") else None,
            "legs_text": booked_str(
                len(fl_legs),
                len(fl_legs) if data.get("fl_from_booked") else None),
            "n_win": n_win, "n_loss": n_loss, "n_push": n_push,
            "n_pending": n_pending,
            "status": status, "odds": odds, "return": ret_text,
        })
    return rows, status_mismatches


def slip_detail_card(data, row):
    """One expandable <details> card for a slip: verdict, code, W/L/push/
    pending line, a win/loss bar, and a mini table of that slip's legs
    (pending legs first, then decided, kickoff order inside each group).
    Returns "" when the slip's legs are not in the data (raw scores file
    without slip_legs) — the card is skipped, never invented."""
    name = row["name"]
    if name == "Feeling Lucky":
        items = [{"leg": g.get("leg") or {}, "pick": g.get("pick")}
                 for g in data.get("fl_graded") or []]
    else:
        entry = (data.get("slip_legs") or {}).get(name) or {}
        pick_by_id = data.get("pick_by_id") or {}
        items = [{"leg": leg or {},
                  "pick": pick_by_id.get((leg or {}).get("eventId"))}
                 for leg in entry.get("legs") or []]
    if not items:
        return ""
    n = row["n_legs"] or len(items)
    badge = ("pick" if row["status"] == "WON"
             else "reject" if row["status"] == "LOST" else "flag")
    code = row["code"] if row["code"] else "—"

    def leg_sort(item):
        pick = item.get("pick")
        word = grade_word(pick) if pick else "PENDING"
        # "Open" legs sort first: no result yet (PENDING) and finished
        # but ungraded (NOT GRADED) — the slip counts both as unsettled.
        pending = 0 if word in ("PENDING", "NOT GRADED") else 1
        ko = str((pick or {}).get("kickoff_wat") or "")
        return (pending, ko)

    bar = "".join(
        f"<i class=\"{cls}\" style=\"width:{pct:.1f}%\"></i>"
        for cls, pct in bar_segments(row["n_win"], row["n_loss"],
                                     row["n_push"], row["n_pending"], n)
        if pct > 0)
    out = [f"<details class=\"slip\"><summary>"
           f"<span class=\"sl1\"><span class=\"badge {badge}\">{row['status']}</span>"
           f" {esc(name)} ({n})</span><span class=\"num\">{code_html(code)}</span>"
           f"<span class=\"sl3\">{row['n_win'] or 0}W · {row['n_loss'] or 0}L · "
           f"{row['n_push'] or 0} push · {row['n_pending'] or 0} pending · "
           f"{n} legs · total odds {fmt_odds(row['odds'])}</span>"
           f"<span class=\"bar\">{bar}</span></summary>"
           f"<div class=\"slip-inside\">"
           f"<table class=\"mini\"><tr><th>KO</th><th>Fixture</th><th>Market</th>"
           f"<th>Odds</th><th>Score</th><th>Grade</th></tr>"]
    for item in sorted(items, key=leg_sort):
        leg = item.get("leg") or {}
        pick = item.get("pick")
        if pick:
            ko = kickoff_hhmm(pick.get("kickoff_wat"))
            fixture = (f"{esc(pick.get('home'))} v {esc(pick.get('away'))}"
                       f"<br><span class=\"meta\">{esc(pick.get('league'))}</span>")
            market = esc(pick.get("market") or "")
            if pick.get("outcome"):
                market += f" — {esc(pick.get('outcome'))}"
            if pick.get("specifier"):
                market += f" ({esc(pick.get('specifier'))})"
            odds = fmt_odds(pick.get("odds"))
            score = esc(pick.get("result") or "—")
            word = grade_word(pick)
        else:
            ko = "—"
            fixture = esc(leg.get("eventId") or "—")
            market = esc(leg.get("market") or "")
            if leg.get("outcome"):
                market += f" — {esc(leg.get('outcome'))}"
            odds = fmt_odds(leg.get("odds"))
            score = "—"
            word = "PENDING"
        badge2 = ("pick" if word in ("WIN", "HALF-WIN")
                  else "reject" if word in ("LOSS", "HALF-LOSS") else "flag")
        out.append(
            f"<tr><td class=\"num\">{ko}</td><td>{fixture}</td><td>{market}</td>"
            f"<td class=\"num\">{odds}</td><td class=\"num\">{score}</td>"
            f"<td><span class=\"badge {badge2}\">{word}</span></td></tr>")
    out.append("</table></div></details>")
    return "\n".join(out)


def section_s2(data):
    rows, mismatches = slip_rows(data)
    if not rows and not data.get("has_scores"):
        return ("<h2 id=\"slips\">Slip scoreboard</h2>\n"
                + unavailable("the slip scores"))
    html_out = ["<h2 id=\"slips\">Slip scoreboard</h2>"]
    html_out.append(
        "<p>One row per slip. A slip is WON only when every leg won — one "
        "lost leg loses the whole slip, because that is how an acca works. "
        "Notional return is what 1 unit staked would return: a won slip "
        "returns its odds, a lost slip returns 0.</p>")
    html_out.append(
        "<div class=\"scroll\"><table><tr><th>Slip</th>"
        "<th>SportyBet code / load link</th><th>Legs</th>"
        "<th>Won</th><th>Lost</th><th>Push</th><th>Pending</th>"
        "<th>Status</th><th>Slip odds</th><th>Notional return</th></tr>")
    for row in rows:
        badge = ("pick" if row["status"] == "WON"
                 else "reject" if row["status"] == "LOST" else "flag")
        code = row["code"] if row["code"] else "—"
        html_out.append(
            f"<tr><td>{esc(row['name'])}</td><td>{code_html(code)}</td>"
            f"<td class=\"num\">{esc(row['legs_text'])}</td>"
            f"<td class=\"num\">{row['n_win'] if row['n_win'] is not None else '—'}</td>"
            f"<td class=\"num\">{row['n_loss'] if row['n_loss'] is not None else '—'}</td>"
            f"<td class=\"num\">{row['n_push'] if row['n_push'] is not None else '—'}</td>"
            f"<td class=\"num\">{row['n_pending'] if row['n_pending'] is not None else '—'}</td>"
            f"<td><span class=\"badge {badge}\">{row['status']}</span></td>"
            f"<td class=\"num\">{fmt_odds(row['odds'])}</td>"
            f"<td class=\"num\">{esc(row['return'])}</td></tr>")
    html_out.append("</table></div>")
    html_out.append(
        "<p class=\"meta\">Legs are the legs the slip was built with "
        "(planned). Booked is the number on the ticket that was actually "
        "shared — a few legs drop at booking time when the market is no longer "
        "offered or kickoff is too close. Slip odds are the booked odds: what "
        "the code actually pays.</p>")
    scored = [r for r in rows if r["name"] != "Feeling Lucky"]
    total_planned = sum(r["n_legs"] or 0 for r in scored)
    total_booked = sum(r["n_booked"] or 0 for r in scored)
    html_out.append(
        f"<p class=\"meta\">Planned {total_planned} legs across {len(scored)} "
        f"slips; {total_booked} booked.</p>")
    cards = [slip_detail_card(data, row) for row in rows]
    cards = [c for c in cards if c]
    if cards:
        html_out.append("<h3>Leg by leg</h3>")
        html_out.append(
            "<p>Every leg of every slip, pending legs first. Open a slip to "
            "audit it without scrolling the full fixture list.</p>")
        html_out.extend(cards)
    if data["flavour"] == "main":
        html_out.append(
            "<p class=\"meta\">The Feeling Lucky code is never printed in this "
            "copy. It is in the WhatsApp copy only.</p>")
    for note in mismatches:
        html_out.append(f"<p class=\"warn\">{esc(note)}</p>")
    return "\n".join(html_out) + "\n"


def fixture_row_html(pick, verdict_row=None, slips_text="—"):
    """One <tr> for a graded pick, or a no-bet verdict row."""
    if verdict_row is not None:
        code = verdict_row.get("no_bet_reason_code")
        reason = NO_BET_REASONS.get(code)
        rationale = verdict_row.get("rationale") or ""
        reason_text = reason or rationale or "No reason recorded."
        return (
            f"<tr><td class=\"num\">{kickoff_hhmm(verdict_row.get('kickoff_wat'))}</td>"
            f"<td>{esc(verdict_row.get('home'))} v {esc(verdict_row.get('away'))}"
            f"<br><span class=\"meta\">{esc(verdict_row.get('league'))}</span></td>"
            f"<td>No bet — {esc(reason_text)}</td>"
            f"<td class=\"num\">—</td><td class=\"num\">—</td>"
            f"<td class=\"num\">—</td><td class=\"num\">—</td>"
            f"<td><span class=\"badge nobet\">NO BET</span></td>"
            f"<td>—</td></tr>")
    word = grade_word(pick)
    closing, pct, _usable = clv_for_pick(pick)
    result = pick.get("result") or "—"
    market = pick.get("market") or ""
    outcome = pick.get("outcome") or ""
    spec = pick.get("specifier") or ""
    market_text = market
    if outcome:
        market_text += f" — {outcome}"
    if spec:
        market_text += f" ({spec})"
    if is_labelled(pick):
        _labels = ", ".join(pick.get("gate_labels") or []) or "gate"
        market_text += f" [labelled board-only: {_labels}; scored separately]"
    return (
        f"<tr><td class=\"num\">{kickoff_hhmm(pick.get('kickoff_wat'))}</td>"
        f"<td>{esc(pick.get('home'))} v {esc(pick.get('away'))}"
        f"<br><span class=\"meta\">{esc(pick.get('league'))}</span></td>"
        f"<td>{esc(market_text)}</td>"
        f"<td class=\"num\">{fmt_odds(pick.get('odds'))}</td>"
        f"<td class=\"num\">{fmt_odds(closing)}</td>"
        f"<td class=\"num\">{fmt_clv_pct(pct)}</td>"
        f"<td class=\"num\">{esc(result)}</td>"
        f"<td><span class=\"badge {('pick' if word in ('WIN', 'HALF-WIN') else 'reject' if word in ('LOSS', 'HALF-LOSS') else 'flag')}\">{word}</span></td>"
        f"<td>{esc(slips_text)}</td></tr>")


def section_s3(data):
    html_out = ["<h2 id=\"fixtures\">Every fixture, with its market and its result</h2>"]
    picks = sorted(data.get("picks") or [],
                   key=lambda p: str(p.get("kickoff_wat") or ""))
    verdict_rows = data.get("verdict_rows") or []
    no_bets = [r for r in verdict_rows
               if r.get("verdict") == "NO_BET"]
    if not picks and not no_bets:
        html_out.append(unavailable("the graded picks"))
        return "\n".join(html_out) + "\n"
    html_out.append(
        "<p>Every fixture in kickoff order. Odds taken are the prices the "
        "morning board took. Closing odds are the prices just before "
        "kickoff. CLV (closing-line value) is the gap between the two: a "
        "positive number means the price taken was better than the closing "
        "price. Final score is the full-time score.</p>")
    html_out.append(
        "<div class=\"scroll\"><table><tr><th>Kickoff</th><th>Fixture</th><th>Market</th>"
        "<th>Odds</th><th>Closing</th><th>CLV</th><th>Score</th>"
        "<th>Grade</th><th>Slips</th></tr>")
    no_bet_by_id = {r.get("eventId"): r for r in no_bets}
    pick_ids = {p.get("eventId") for p in picks}
    # Merge no-bet rows into kickoff order.
    merged = [(str(p.get("kickoff_wat") or ""), "pick", p) for p in picks]
    for eid, row in no_bet_by_id.items():
        if eid not in pick_ids:
            merged.append((str(row.get("kickoff_wat") or ""), "nobet", row))
    merged.sort(key=lambda item: item[0])
    membership = data.get("slip_membership") or {}
    for _ko, kind, row in merged:
        if kind == "pick":
            slips = ", ".join(membership.get(row.get("eventId")) or []) or "—"
            html_out.append(fixture_row_html(row, slips_text=slips))
        else:
            html_out.append(fixture_row_html(None, verdict_row=row))
    html_out.append("</table></div>")
    # No-verdict box: listed but never got a verdict.
    no_verdict = data.get("no_verdict_fixtures") or []
    events_gap = data.get("events_gap")
    if no_verdict:
        html_out.append("<h3>Fixtures with no verdict</h3>")
        html_out.append(
            f"<p>These {len(no_verdict)} fixtures were listed for the day but "
            f"never got a verdict, so they were never picked and never graded. "
            f"They are listed here so the gap stays visible instead of vanishing.</p>")
        html_out.append("<table><tr><th>Kickoff</th><th>Fixture</th><th>League</th></tr>")
        for row in no_verdict:
            ko = row.get("ko") or row.get("kickoff_wat") or ""
            html_out.append(
                f"<tr><td class=\"num\">{kickoff_hhmm(ko)}</td>"
                f"<td>{esc(row.get('home'))} v {esc(row.get('away'))}</td>"
                f"<td>{esc(row.get('league'))}</td></tr>")
        html_out.append("</table>")
    elif events_gap is not None:
        html_out.append(
            "<p class=\"meta\">Every fixture that was acquired got a verdict — "
            "there are no fixtures with no verdict.</p>")
    return "\n".join(html_out) + "\n"


def section_s4(data, clv):
    scores = data.get("scores") or {}
    families = (scores.get("summary") or {}).get("by_market_family") or {}
    html_out = ["<h2 id=\"families\">Market families — which markets won and lost</h2>"]
    if not families:
        html_out.append(unavailable("the market-family split"))
        return "\n".join(html_out) + "\n"
    # Average CLV per family over usable legs only.
    fam_clv = {}
    for pct, pick in clv.get("usable") or []:
        fam = pick.get("market_family") or ""
        fam_clv.setdefault(fam, []).append(pct)
    rows = []
    for name, stats in families.items():
        stats = stats or {}
        hit = stats.get("hit_rate")
        rows.append((name, stats, hit if hit is not None else -1))
    rows.sort(key=lambda r: -r[2])
    html_out.append(
        "<p>Ranked best to worst by hit rate. Hit rate is wins out of settled "
        "legs. Legs are the legs picked; Pending are the ones with no result "
        "yet, so Won + Lost + Push + Pending always adds up to Legs. Average CLV is the average closing-line value of that "
        "family's legs — positive means the family usually beat the closing price.</p>")
    html_out.append(
        "<div class=\"scroll\"><table><tr><th>Market family</th><th>Legs</th><th>Won</th><th>Lost</th>"
        "<th>Push</th><th>Pending</th>"
        "<th>Hit rate</th><th>Profit (units)</th><th>Flat ROI</th><th>Avg CLV</th></tr>")
    for name, stats, _hit in rows:
        vals = fam_clv.get(name) or []
        avg = (sum(vals) / len(vals)) if vals else None
        profit = stats.get("profit_units")
        profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
        roi = stats.get("roi")
        roi_cls = "pos" if (roi or 0) > 0 else ("neg" if (roi or 0) < 0 else "")
        html_out.append(
            f"<tr><td>{esc(FAMILY_NAMES.get(name, name))}</td>"
            f"<td class=\"num\">{num_cell(stats.get('n'))}</td>"
            f"<td class=\"num\">{num_cell(stats.get('n_win'))}</td>"
            f"<td class=\"num\">{num_cell(stats.get('n_loss'))}</td>"
            f"<td class=\"num\">{num_cell(stats.get('n_push'))}</td>"
            f"<td class=\"num\">{num_cell(pending_legs(stats))}</td>"
            f"<td class=\"num\">{fmt_pct(stats.get('hit_rate')) if stats.get('n_graded') else '—'}</td>"
            f"<td class=\"num {profit_cls}\">{fmt_units(profit)}</td>"
            f"<td class=\"num {roi_cls}\">{fmt_roi(roi)}</td>"
            f"<td class=\"num\">{fmt_clv_pct(avg)}</td></tr>")
    html_out.append("</table></div>")
    html_out.append(
        "<p class=\"meta\">Flat ROI is profit divided by settled legs, at 1 unit "
        "staked per leg. Hit rate alone flatters short-odds legs; ROI is the "
        "honest number.</p>")
    picks = headline_picks(data.get("picks"))
    by_market = aggregate_rows(picks, lambda p: p.get("market") or "Unknown market")
    if by_market:
        html_out.append("<h3>By market</h3>")
        html_out.append(
            "<p>Finer than family — it shows splits the family table hides, "
            "like home team totals against away team totals.</p>")
        html_out.append(
            "<div class=\"scroll\"><table><tr><th>Market</th><th>Legs</th><th>Won</th>"
            "<th>Lost</th><th>Push</th><th>Pending</th><th>Hit rate</th>"
            "<th>Profit (units)</th><th>Flat ROI</th></tr>")
        for row in by_market:
            profit = row.get("profit_units")
            profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
            roi = row.get("roi")
            roi_cls = "pos" if (roi or 0) > 0 else ("neg" if (roi or 0) < 0 else "")
            pending = row["n"] - row["n_graded"]
            html_out.append(
                f"<tr><td>{esc(str(row['label']))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_win'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_loss'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_push'))}</td>"
                f"<td class=\"num\">{num_cell(pending)}</td>"
                f"<td class=\"num\">{fmt_pct(row.get('hit_rate')) if row.get('n_graded') else '—'}</td>"
                f"<td class=\"num {profit_cls}\">{fmt_units(profit)}</td>"
                f"<td class=\"num {roi_cls}\">{fmt_roi(roi)}</td></tr>")
        html_out.append("</table></div>")
    by_band = aggregate_rows(picks, lambda p: price_band(p.get("odds")))
    if by_band:
        html_out.append("<h3>By price band</h3>")
        html_out.append(
            "<p>Short odds against long odds. A band that wins often but "
            "loses money is priced too short.</p>")
        html_out.append(
            "<div class=\"scroll\"><table><tr><th>Price band</th><th>Legs</th><th>Won</th>"
            "<th>Lost</th><th>Push</th><th>Pending</th><th>Hit rate</th>"
            "<th>Profit (units)</th><th>Flat ROI</th></tr>")
        band_rows = {row["label"]: row for row in by_band}
        for band in PRICE_BANDS:
            row = band_rows.get(band)
            if row is None:
                continue
            profit = row.get("profit_units")
            profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
            roi = row.get("roi")
            roi_cls = "pos" if (roi or 0) > 0 else ("neg" if (roi or 0) < 0 else "")
            pending = row["n"] - row["n_graded"]
            html_out.append(
                f"<tr><td>{esc(band)}</td>"
                f"<td class=\"num\">{num_cell(row.get('n'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_win'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_loss'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_push'))}</td>"
                f"<td class=\"num\">{num_cell(pending)}</td>"
                f"<td class=\"num\">{fmt_pct(row.get('hit_rate')) if row.get('n_graded') else '—'}</td>"
                f"<td class=\"num {profit_cls}\">{fmt_units(profit)}</td>"
                f"<td class=\"num {roi_cls}\">{fmt_roi(roi)}</td></tr>")
        html_out.append("</table></div>")
    return "\n".join(html_out) + "\n"


def section_s5(data):
    leagues = (data.get("scores") or {}).get("by_league")
    html_out = ["<h2 id=\"leagues\">Leagues — which leagues did well and badly</h2>"]
    if not isinstance(leagues, list):
        html_out.append(unavailable("the league split"))
        return "\n".join(html_out) + "\n"
    ranked = [r for r in leagues if r.get("ranked")]
    small = [r for r in leagues if not r.get("ranked")]
    ranked.sort(key=lambda r: -(r.get("hit_rate") if r.get("hit_rate") is not None else -1))
    html_out.append(
        "<p>Ranked best to worst by hit rate. A league needs at least 3 legs "
        "to be ranked — one lucky leg cannot top the table. Legs are the legs "
        "picked; Pending are the ones with no result yet, so Won + Lost + Push "
        "+ Pending always adds up to Legs.</p>")
    html_out.append(
        "<div class=\"scroll\"><table><tr><th>League</th><th>Legs</th><th>Won</th><th>Lost</th>"
        "<th>Push</th><th>Pending</th>"
        "<th>Hit rate</th><th>Profit (units)</th><th>Flat ROI</th></tr>")
    for row in ranked:
        profit = row.get("profit_units")
        profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
        roi = row.get("roi")
        roi_cls = "pos" if (roi or 0) > 0 else ("neg" if (roi or 0) < 0 else "")
        html_out.append(
            f"<tr><td>{esc(str(row.get('league')))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n'))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n_win'))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n_loss'))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n_push'))}</td>"
            f"<td class=\"num\">{num_cell(pending_legs(row))}</td>"
            f"<td class=\"num\">{fmt_pct(row.get('hit_rate'))}</td>"
            f"<td class=\"num {profit_cls}\">{fmt_units(profit)}</td>"
            f"<td class=\"num {roi_cls}\">{fmt_roi(roi)}</td></tr>")
    html_out.append("</table></div>")
    if small:
        html_out.append("<h3>Too few legs to judge</h3>")
        html_out.append(
            "<p>These leagues had fewer than 3 legs, so they are not ranked.</p>")
        html_out.append(
            "<div class=\"scroll\"><table><tr><th>League</th><th>Legs</th><th>Won</th><th>Lost</th>"
            "<th>Push</th><th>Pending</th>"
            "<th>Hit rate</th><th>Profit (units)</th><th>Flat ROI</th></tr>")
        for row in small:
            profit = row.get("profit_units")
            profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
            roi = row.get("roi")
            roi_cls = "pos" if (roi or 0) > 0 else ("neg" if (roi or 0) < 0 else "")
            html_out.append(
                f"<tr><td>{esc(str(row.get('league')))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_win'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_loss'))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_push'))}</td>"
                f"<td class=\"num\">{num_cell(pending_legs(row))}</td>"
                f"<td class=\"num\">{fmt_pct(row.get('hit_rate'))}</td>"
                f"<td class=\"num {profit_cls}\">{fmt_units(profit)}</td>"
                f"<td class=\"num {roi_cls}\">{fmt_roi(roi)}</td></tr>")
        html_out.append("</table></div>")
    return "\n".join(html_out) + "\n"


def section_s6(data):
    groups = (data.get("scores") or {}).get("by_age_group")
    html_out = ["<h2 id=\"age\">Senior vs youth and reserve vs women</h2>"]
    if not isinstance(groups, list):
        html_out.append(unavailable("the senior / youth / women split"))
        return "\n".join(html_out) + "\n"
    order = {"Senior": 0, "Youth/Reserve": 1, "Women": 2}
    groups = sorted(
        groups,
        key=lambda r: order.get(str(r.get("group") or r.get("age_group")), 9))
    html_out.append(
        "<p>Senior first teams, youth and reserve teams, and women's teams, "
        "side by side. Legs are the legs picked; Pending are the ones with no "
        "result yet, so Won + Lost + Push + Pending always adds up to Legs.</p>")
    html_out.append(
        "<div class=\"scroll\"><table><tr><th>Group</th><th>Legs</th><th>Won</th><th>Lost</th>"
        "<th>Push</th><th>Pending</th>"
        "<th>Hit rate</th><th>Profit (units)</th><th>Flat ROI</th></tr>")
    for row in groups:
        profit = row.get("profit_units")
        profit_cls = "pos" if (profit or 0) > 0 else ("neg" if (profit or 0) < 0 else "")
        roi = row.get("roi")
        roi_cls = "pos" if (roi or 0) > 0 else ("neg" if (roi or 0) < 0 else "")
        html_out.append(
            f"<tr><td>{esc(str(row.get('group') or row.get('age_group')))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n'))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n_win'))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n_loss'))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n_push'))}</td>"
            f"<td class=\"num\">{num_cell(pending_legs(row))}</td>"
            f"<td class=\"num\">{fmt_pct(row.get('hit_rate'))}</td>"
            f"<td class=\"num {profit_cls}\">{fmt_units(profit)}</td>"
            f"<td class=\"num {roi_cls}\">{fmt_roi(roi)}</td></tr>")
    html_out.append("</table></div>")
    return "\n".join(html_out) + "\n"


def section_s7(data):
    bands = (data.get("scores") or {}).get("by_confidence_band")
    html_out = ["<h2 id=\"confidence\">Confidence check — did the confidence numbers tell the truth?</h2>"]
    if not isinstance(bands, list):
        html_out.append(unavailable("the confidence-band table"))
        return "\n".join(html_out) + "\n"
    html_out.append(
        "<p>Band midpoint is a diagnostic only, never the signed claimed "
        "probability. Actual is what really happened. Gap is actual minus "
        "band midpoint; overconfidence gap is band midpoint minus actual "
        "(positive = midpoint above what landed). Legs are "
        "the legs picked in each band; Pending are still waiting on a result.</p>")
    html_out.append(
        "<table><tr><th>Confidence band</th><th>Legs</th><th>Pending</th><th>Band midpoint diagnostic</th>"
        "<th>Actual hit rate</th><th>Gap</th><th>Overconfidence gap</th></tr>")
    for row in bands:
        gap = row.get("band_midpoint_gap", row.get("gap"))
        gap_cls = "neg" if (gap or 0) < 0 else ("pos" if (gap or 0) > 0 else "")
        gap_text = "—" if gap is None else f"{'+' if gap > 0 else '−' if gap < 0 else ''}{abs(gap) * 100:.1f} pts"
        pending = pending_legs(row)
        html_out.append(
            f"<tr><td>{esc(str(row.get('band')))}</td>"
            f"<td class=\"num\">{num_cell(row.get('n'))}</td>"
            f"<td class=\"num\">{num_cell(pending)}</td>"
            f"<td class=\"num\">{fmt_pct(row.get('band_midpoint_fraction', row.get('claimed')))}</td>"
            f"<td class=\"num\">{fmt_pct(row.get('hit_rate'))}</td>"
            f"<td class=\"num {gap_cls}\">{gap_text}</td>"
            f"<td class=\"num {gap_cls}\">{'—' if gap is None else f'{-gap * 100:+.1f} pts'}</td></tr>")
    html_out.append("</table>")
    calibration = ((data.get("scores") or {}).get("summary") or {}).get("calibration") or {}
    skill = calibration.get("brier_skill")
    if skill is None and calibration.get("brier_oracle") is not None \
            and calibration.get("brier_market"):
        skill = 1.0 - calibration["brier_oracle"] / calibration["brier_market"]
    if skill is not None:
        html_out.append(
            f"<p>Brier skill vs market: <b>{skill:+.4f}</b> "
            f"(ours {calibration.get('brier_oracle')}, de-vigged market "
            f"{calibration.get('brier_market')}, n={calibration.get('n')} decisive; "
            "positive beats the market, negative means the market was better).</p>")
    else:
        html_out.append("<p>Brier skill vs market: not available for this day.</p>")
    return "\n".join(html_out) + "\n"


def section_s8(data, clv):
    sharp = (((data.get("scores") or {}).get("summary") or {}).get("sharp_clv") or {})
    sharp_n = sharp.get("n_with_sharp_price") or 0
    basis = "sharp close" if sharp_n else "SportyBet-close only"
    html_out = [f"<h2 id=\"clv\">Closing-line value ({basis}) — did the picks beat the market?</h2>"]
    if not data.get("has_scores"):
        html_out.append(unavailable("the closing-line value numbers"))
        return "\n".join(html_out) + "\n"
    mean_pct = clv.get("mean_pct")
    n_with = clv.get("n_with")
    n_picks = clv.get("n_picks")
    share = clv.get("computed_share")
    usable = clv.get("usable") or []
    html_out.append(
        "<p>Closing-line value is the skill measure: it compares the price "
        "taken with the price just before kickoff. Beating the close means "
        "the price was good even when the bet lost. Only legs with a usable "
        "closing price count in the average. "
        + ("A sharp close is present for this day.</p>" if sharp_n else
           "No sharp close is available, so this CLV is SportyBet-close only "
           "and must not be read as sharp CLV.</p>"))
    html_out.append("<div class=\"statgrid\">")
    html_out.append(
        f"<div class=\"stat\"><b>{fmt_clv_pct(mean_pct)}</b>Day mean CLV</div>")
    html_out.append(
        f"<div class=\"stat\"><b>{f'{share * 100:.1f}%' if share is not None else '—'}</b>"
        f"Legs that beat the close</div>")
    html_out.append(
        f"<div class=\"stat\"><b>{n_with} of {n_picks}</b>Legs with a closing price</div>")
    html_out.append("</div>")
    if usable:
        best_pct, best_pick = max(usable, key=lambda t: t[0])
        worst_pct, worst_pick = min(usable, key=lambda t: t[0])
        html_out.append(
            f"<p><b>Best single leg:</b> {esc(best_pick.get('home'))} v "
            f"{esc(best_pick.get('away'))} — {esc(best_pick.get('market'))} "
            f"{esc(best_pick.get('outcome'))} @ {fmt_odds(best_pick.get('odds'))}, "
            f"closed at {fmt_odds(best_pick.get('clv', {}).get('closing_odds'))} "
            f"(CLV {fmt_clv_pct(best_pct)}).</p>")
        html_out.append(
            f"<p><b>Worst single leg:</b> {esc(worst_pick.get('home'))} v "
            f"{esc(worst_pick.get('away'))} — {esc(worst_pick.get('market'))} "
            f"{esc(worst_pick.get('outcome'))} @ {fmt_odds(worst_pick.get('odds'))}, "
            f"closed at {fmt_odds(worst_pick.get('clv', {}).get('closing_odds'))} "
            f"(CLV {fmt_clv_pct(worst_pct)}).</p>")
    else:
        html_out.append(
            "<p>No leg had a usable closing price, so there is no best or "
            "worst leg to show.</p>")
    return "\n".join(html_out) + "\n"


def section_s9(data, clv):
    html_out = ["<h2 id=\"lessons\">What the day teaches</h2>"]
    lines = lessons(data, clv)
    if lines:
        html_out.append("<ul>")
        for line in lines:
            html_out.append(f"<li>{line}</li>")
        html_out.append("</ul>")
        html_out.append(
            "<p class=\"meta\">These are observations only. Nothing here "
            "changes the engine by itself — changes go through the normal "
            "approval path, and these lines feed the Sunday weekly review.</p>")
    else:
        html_out.append("<p>Nothing stood out today.</p>")
    # Biggest wins / biggest misses: the highest-odds legs that won and
    # that lost. Two small cards, no commentary — the numbers speak.
    wins, misses = biggest_lists(headline_picks(data.get("picks")))
    if wins or misses:
        html_out.append("<h3>Biggest wins and misses</h3>")
        html_out.append("<div class=\"grid2\">")
        for title, legs in (("Biggest wins", wins), ("Biggest misses", misses)):
            html_out.append(f"<div class=\"card\"><h3>{title}</h3>")
            if not legs:
                html_out.append("<p>None today.</p>")
            else:
                html_out.append("<ul>")
                for pick in legs:
                    market = esc(pick.get("market") or "")
                    if pick.get("outcome"):
                        market += f" — {esc(pick.get('outcome'))}"
                    html_out.append(
                        f"<li>{esc(pick.get('home'))} v {esc(pick.get('away'))}, "
                        f"{market}, {fmt_odds(pick.get('odds'))}, "
                        f"{esc(pick.get('result') or '—')}</li>")
                html_out.append("</ul>")
            html_out.append("</div>")
        html_out.append("</div>")
    # Rolling tables.
    rolling = (data.get("scores") or {}).get("rolling")
    html_out.append("<h3>Rolling form — the last 7 and 30 days</h3>")
    if not isinstance(rolling, dict):
        html_out.append(unavailable("the rolling 7-day and 30-day tables"))
        return "\n".join(html_out) + "\n"
    if rolling.get("status") == "error":
        html_out.append(unavailable("the rolling 7-day and 30-day tables"))
        reason = rolling.get("reason")
        if reason:
            html_out.append(f"<p class=\"meta\">Why: {esc(str(reason))}.</p>")
        return "\n".join(html_out) + "\n"
    for key, label in (("last_7", "Last 7 days"), ("last_30", "Last 30 days")):
        block = rolling.get(key) or {}
        n_graded = block.get("n_graded")
        html_out.append(
            f"<p><b>{label}:</b> {n_graded if n_graded is not None else '—'} legs settled, "
            f"hit rate {fmt_pct(block.get('hit_rate'))}, profit "
            f"{fmt_units(block.get('profit_units'))} units "
            f"({fmt_roi(block.get('roi'))}), mean CLV "
            f"{fmt_clv_pct(block.get('mean_clv'))}.</p>")
    missing = rolling.get("days_missing") or []
    if missing:
        html_out.append(
            f"<p class=\"meta\">{len(missing)} of the last 30 days had no "
            f"scores file, so the 30-day table covers "
            f"{30 - len(missing)} days.</p>")
    days = rolling.get("days") or []
    if days:
        html_out.append(
            "<table><tr><th>Day</th><th>Legs settled</th><th>Hit rate</th>"
            "<th>Profit (units)</th><th>Return</th><th>Mean CLV</th></tr>")
        for row in days:
            html_out.append(
                f"<tr><td class=\"num\">{esc(str(row.get('date')))}</td>"
                f"<td class=\"num\">{num_cell(row.get('n_graded'))}</td>"
                f"<td class=\"num\">{fmt_pct(row.get('hit_rate'))}</td>"
                f"<td class=\"num\">{fmt_units(row.get('profit_units'))}</td>"
                f"<td class=\"num\">{fmt_roi(row.get('roi'))}</td>"
                f"<td class=\"num\">{fmt_clv_pct(row.get('mean_clv'))}</td></tr>")
        html_out.append("</table>")
        html_out.append(
            "<p class=\"meta\">The rolling tables use final morning numbers "
            "only, so they never wobble.</p>")
    return "\n".join(html_out) + "\n"


def _share_pct(value, digits=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "not recorded"
    return f"{100 * value:.{digits}f}%"


def _num(value, digits=4):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "not recorded"
    return f"{value:.{digits}f}"


def section_three_odds_enhanced(data):
    """3.0 Odds Enhanced paired measurement. The slip is live and
    booked; this section only scores it against plain three_odds."""
    out = ['<h2 id="three-odds-enhanced">'
           '3.0 Odds Enhanced paired measurement</h2>']
    rep = data.get("three_odds_enhanced") or data.get(
        "three_odds_shadow")
    if not rep:
        out.append(
            '<p class="note"><b>Not yet run.</b> No paired '
            "measurement report in this run folder. The enhanced "
            "slip still ships live and booked.</p>")
        return "\n".join(out)
    live, shadow = rep.get("live") or {}, rep.get("shadow") or {}
    out.append(
        "<p><b>Paired days %s.</b> Live legs %s, hit %s%%. Enhanced "
        "legs %s, hit %s%%. Edge %s points. Live slips won %s of "
        "%s, enhanced slips won %s of %s. Proof bar met: %s. %s.</p>"
        % (esc(rep.get("days", "not recorded")),
           esc(live.get("legs", "not recorded")),
           esc(live.get("hit_pct", "not recorded")),
           esc(shadow.get("legs", "not recorded")),
           esc(shadow.get("hit_pct", "not recorded")),
           esc(rep.get("edge_pts", "not recorded")),
           esc((rep.get("live_slip") or {}).get("won", "not recorded")),
           esc((rep.get("live_slip") or {}).get("slips", "not recorded")),
           esc((rep.get("shadow_slip") or {}).get("won", "not recorded")),
           esc((rep.get("shadow_slip") or {}).get("slips", "not recorded")),
           esc(rep.get("proof_bar_met", "not recorded")),
           esc(rep.get("promotion", ""))))
    return "\n".join(out)


section_three_odds_shadow = section_three_odds_enhanced


def section_harm_coverage(data):
    """Goals-rich harm status and usable coverage, from the files the
    nightly settlement and acquisition already write. Record only:
    this section never flips the kill switch and never pools
    reconstructed rows into the harm verdict."""
    out = ['<h2 id="harm">Goals-rich harm and coverage</h2>']
    harm = data.get("harm")
    if not harm:
        out.append(
            '<p class="warn"><b>Goals-rich harm: not yet run.</b> No '
            "goals_rich_harm report was in this run folder, so the "
            "status is INSUFFICIENT / not yet run and must never read "
            "as OK. The monitor pools live paired with/without units "
            "on three_odds and goal_rush and flags HARM the same day; "
            "it never flips the kill switch itself.</p>")
    else:
        primary = harm.get("primary_pooled") or {}
        status = str(harm.get("status") or primary.get("status")
                     or "not recorded")
        n = harm.get("n_live_paired_units", primary.get("n"))
        cls = "warn" if status == "HARM" else "note"
        by_cat = harm.get("by_category") or {}
        cat_txt = "; ".join(
            "%s: %s (n=%s)" % (esc(c), esc((by_cat[c] or {}).get(
                "status", "not recorded")),
                esc((by_cat[c] or {}).get("n", "not recorded")))
            for c in sorted(by_cat) if isinstance(by_cat[c], dict))
        out.append(
            f'<p class="{cls}"><b>Goals-rich harm: {esc(status)}</b> '
            f"({esc(data.get('harm_source'))}): {esc(n)}/30 live paired "
            f"units, mean paired diff {_num(primary.get('mean_diff_per_unit'))}"
            f"/unit, confidence sequence [{_num(primary.get('cs_lo'))}, "
            f"{_num(primary.get('cs_hi'))}], scored days "
            f"{esc(harm.get('scored_days', 'not recorded'))}, kill switch "
            f"currently {esc(harm.get('kill_switch_current', 'not recorded'))}."
            + (f" {cat_txt}." if cat_txt else "")
            + f" {esc(harm.get('n_reconstructed_paired_units', 0))} "
            "reconstructed paired units are labelled and excluded from "
            "the verdict and the 30-unit gate; "
            f"{esc(harm.get('n_quarantined_synthetic', 0))} synthetic "
            "rows quarantined. "
            f"{esc(harm.get('recommendation') or '')}</p>")
    coverage = data.get("coverage")
    if not coverage:
        out.append(
            '<p class="note"><b>Coverage: not available.</b> '
            "coverage.json was not in this run folder, so no "
            "acquisition or usable payload share is quoted.</p>")
    else:
        out.append(
            "<p><b>Coverage</b> (coverage.json): odds "
            f"{_share_pct(coverage.get('odds_present_share'))}, stats "
            f"{_share_pct(coverage.get('stats_present_share'))}, xG "
            f"{_share_pct(coverage.get('xg_share'), 1)}, weather "
            f"{_share_pct(coverage.get('weather_share'))}, Elo "
            f"{_share_pct(coverage.get('elo_share'))}, "
            f"{esc(coverage.get('leagues_total', 'not recorded'))} "
            "leagues.</p>")
        payload = coverage.get("payload_coverage")
        if isinstance(payload, dict) and payload:
            worst = sorted(
                ((fam, row) for fam, row in payload.items()
                 if isinstance(row, dict)),
                key=lambda kv: kv[1].get("nonempty_share")
                if isinstance(kv[1].get("nonempty_share"), (int, float))
                else 1.0)[:3]
            rows = "".join(
                f"<tr><td>{esc(fam)}</td>"
                f"<td>{esc(row.get('nonempty', 'not recorded'))}/"
                f"{esc(row.get('total', 'not recorded'))}</td>"
                f"<td>{_share_pct(row.get('nonempty_share'), 1)}</td>"
                f"<td>{esc(row.get('empty_shell', 'not recorded'))}</td></tr>"
                for fam, row in worst)
            out.append(
                "<p class=\"meta\">Usable payload share counts payloads "
                "that carry the section analysis reads. Present-file "
                "counts overstate usable coverage, so the three weakest "
                "families are named:</p>"
                "<div class=\"scroll\"><table><tr><th>Family</th>"
                "<th>Non-empty</th><th>Usable share</th>"
                "<th>Empty shells</th></tr>" + rows + "</table></div>")
        else:
            out.append(
                '<p class="note">Payload coverage unavailable: '
                "coverage.json carries no payload_coverage, so "
                "present-file shares may overstate usable coverage.</p>")
    return "\n".join(out) + "\n"


def _count(value):
    # File data is untrusted: reject booleans, negatives and the
    # non-finite floats json.load accepts (NaN, Infinity, 1e999),
    # which would otherwise crash int() and lose the whole card.
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or value < 0 or (isinstance(value, float) and not math.isfinite(value)):
        return "not recorded"
    return str(int(value))


def section_scored_share(data):
    """D-20 scored-share census, from scored_share.json as written by
    the morning board. Record only: the floor is a published target
    with a visible flag, not a gate, and this section never changes
    it. The below-floor flag is derived from share and floor, never
    trusted from the file."""
    out = ['<h2 id="scored-share">Scored share</h2>']
    census = data.get("scored_share")
    if not census:
        out.append(
            '<p class="warn"><b>Scored share: not available.</b> '
            "scored_share.json was not in this run folder, so no "
            "share of offered markets scored is quoted and this must "
            "never read as meeting the floor.</p>")
        return "\n".join(out) + "\n"
    if census.get("unavailable"):
        out.append(
            '<p class="warn"><b>Scored share: unavailable.</b> '
            f"{esc(census.get('unavailable'))} No share is quoted, "
            "and this must never read as meeting the floor.</p>")
        return "\n".join(out) + "\n"
    share = census.get("scored_share")
    floor = census.get("floor")
    floor_ok = isinstance(floor, (int, float)) and not isinstance(floor, bool)
    share_ok = isinstance(share, (int, float)) and not isinstance(share, bool)
    if share_ok and floor_ok:
        flag = ("BELOW the %s floor." % _share_pct(floor)
                if share < floor
                else "At or above the %s floor." % _share_pct(floor))
        cls = "warn" if share < floor else "note"
    else:
        flag = "Floor standing not recorded."
        cls = "warn"
    without = census.get("fixtures_without_payload")
    without_n = len(without) if isinstance(without, list) else None
    out.append(
        f'<p class="{cls}"><b>Scored share: '
        f"{_share_pct(share, 1)}</b> of offered markets were scored "
        f"({_count(census.get('markets_scored'))} of "
        f"{_count(census.get('markets_offered'))} market entries; "
        f"{_count(census.get('markets_logged_only'))} logged only). "
        f"<b>{esc(flag)}</b> The floor is a published target, not a "
        "gate: the board ships either way and the shortfall is "
        "printed, not hidden."
        + (f" {without_n} fixtures had no acquired payload, so "
           "their offered markets are unknown and stay out of the "
           "count." if without_n else "")
        + "</p>")
    residue = [r for r in census.get("residue") or []
               if isinstance(r, dict)][:5]
    if residue:
        rows = "".join(
            f"<tr><td>{esc(r.get('market'))}</td>"
            f"<td>{_count(r.get('offered'))}</td>"
            f"<td>{_count(r.get('logged_only'))}</td></tr>"
            for r in residue)
        out.append(
            '<p class="meta">Biggest logged-only residue, by market '
            "name. Logged only means offered but never priced:</p>"
            '<div class="scroll"><table><tr><th>Market</th>'
            "<th>Offered</th><th>Logged only</th></tr>"
            + rows + "</table></div>")
    return "\n".join(out) + "\n"


def section_closing_sweep(data):
    """D-14 closing-sweep summary, from closing_sweep_summary.json.
    Record only: coverage is derived from the due counts, never
    trusted from the file, and missed fixtures are named. Low
    coverage means closing-line value is measured on a biased
    subset, so the gap is printed, not hidden."""
    out = ['<h2 id="closing-sweep">Closing sweep</h2>']
    sweep = data.get("closing_sweep")
    if not sweep:
        out.append(
            '<p class="warn"><b>Closing sweep: not available.</b> '
            "closing_sweep_summary.json was not in this run folder, "
            "so no closing capture share is quoted and this must "
            "never read as full closing coverage.</p>")
        return "\n".join(out) + "\n"
    due = sweep.get("scored_due")
    with_close = sweep.get("scored_due_with_close")
    counts_ok = (isinstance(due, (int, float))
                 and not isinstance(due, bool)
                 and isinstance(with_close, (int, float))
                 and not isinstance(with_close, bool)
                 and 0 <= with_close <= due)
    if counts_ok and due:
        pct = "%.1f%%" % (100.0 * with_close / due)
        cls = "note" if with_close == due else "warn"
    elif counts_ok:
        pct = "none due yet"
        cls = "note"
    else:
        pct = "not recorded"
        cls = "warn"
    final = sweep.get("final")
    final_txt = ("final" if final is True else
                 "not final, some kickoffs are still ahead"
                 if final is False else "final standing not recorded")
    out.append(
        f'<p class="{cls}"><b>Closing coverage: {esc(pct)}</b> '
        f"({_count(with_close)} of {_count(due)} due scored "
        f"candidates had a closing price captured before kickoff; "
        f"{_count(sweep.get('scored_with_close'))} of "
        f"{_count(sweep.get('scored_candidates'))} scored candidates "
        f"overall). The record is {esc(final_txt)}. "
        f"{_count(sweep.get('scored_missing'))} due scored "
        "candidates missed a close. A fixture still to kick off is "
        "not counted as missing.</p>")
    missed = [r for r in sweep.get("scored_missing_events") or []
              if isinstance(r, dict)]
    if missed:
        rows = "".join(
            f"<tr><td>{esc(r.get('home'))} v {esc(r.get('away'))}"
            f"<br><span class=\"meta\">{esc(r.get('eventId'))}</span></td>"
            f"<td>{esc(r.get('kickoff_utc'))}</td>"
            f"<td>{esc(r.get('market'))} {esc(r.get('outcome'))}</td></tr>"
            for r in missed[:20])
        more = (f" Showing 20 of {len(missed)}; the rest are in "
                "closing_sweep_summary.json."
                if len(missed) > 20 else "")
        out.append(
            '<p class="meta">Missed closing fixtures are named, '
            "never just counted." + more + "</p>"
            '<div class="scroll"><table><tr><th>Fixture</th>'
            "<th>Kickoff (UTC)</th><th>Market</th></tr>"
            + rows + "</table></div>")
    elif counts_ok and sweep.get("scored_missing") == 0:
        out.append('<p class="note">missed closing fixtures: none.</p>')
    t10 = sweep.get("t10_retry")
    if isinstance(t10, dict) and t10.get("ticks"):
        still = t10.get("still_missed_event_ids")
        still_txt = (", ".join(esc(x) for x in still)
                     if isinstance(still, list) and still else "none")
        out.append(
            f"<p><b>T-10 retry:</b> "
            f"{_count(t10.get('captured_events'))} recovered in "
            f"{_count(t10.get('ticks'))} tick(s), "
            f"{_count(t10.get('skipped_captured_events'))} already "
            f"captured, still missed: {still_txt}.</p>")
    return "\n".join(out) + "\n"


def _preview_counts(record):
    """{eventId: count} from a preview-search record, plus how many
    entries carried no usable count. searched_ok is the searched
    set; previews rows are the fallback when it is absent. A count
    that is not a plain non-negative number is not recorded, never
    read as a searched zero."""
    raw = record.get("searched_ok")
    if not isinstance(raw, dict) or not raw:
        raw = record.get("previews")
    counts, invalid = {}, 0
    if not isinstance(raw, dict):
        return counts, invalid
    for eid, value in raw.items():
        if isinstance(value, list):
            counts[str(eid)] = len(value)
        elif (isinstance(value, (int, float))
              and not isinstance(value, bool) and value >= 0):
            counts[str(eid)] = int(value)
        else:
            invalid += 1
    return counts, invalid


def section_preview_search(data):
    """Rule-16 preview-search record, from preview_search_<date>.json
    checked against the verdict rows. Record only: coverage is
    derived from the per-fixture counts, never trusted from a
    summary field, fixtures a search found nothing for are named,
    verdict fixtures with no search record are named, and a verdict
    count that disagrees with the search file is flagged, not
    smoothed over."""
    out = ['<h2 id="preview-search">Preview search</h2>']
    record = data.get("preview_search")
    if not record:
        out.append(
            '<p class="warn"><b>Preview search: not available.</b> '
            "No preview_search file was in this run folder, so no "
            "searched share is quoted and this must never read as "
            "every fixture searched.</p>")
        return "\n".join(out) + "\n"
    counts, invalid = _preview_counts(record)
    verdicts = [r for r in data.get("verdict_rows") or []
                if isinstance(r, dict) and r.get("eventId")]
    searched = [r for r in verdicts if r["eventId"] in counts]
    unsearched = [r for r in verdicts if r["eventId"] not in counts]
    found_none = [r for r in searched if counts[r["eventId"]] == 0]
    with_preview = [r for r in searched if counts[r["eventId"]] > 0]
    total_found = sum(counts[r["eventId"]] for r in searched)
    mismatch = []
    for row in searched:
        carried = row.get("previews_found")
        if (isinstance(carried, (int, float))
                and not isinstance(carried, bool)
                and int(carried) != counts[row["eventId"]]):
            mismatch.append(row)
    clean = (not unsearched and not found_none and not mismatch
             and not invalid)
    cls = "note" if clean else "warn"
    extra = len([e for e in counts
                 if e not in {r["eventId"] for r in verdicts}])
    out.append(
        f'<p class="{cls}"><b>Preview search: '
        f"{len(searched)} of {len(verdicts)}</b> verdict fixtures "
        f"were searched; {len(with_preview)} found at least one "
        f"preview ({total_found} previews in total) and "
        f"{len(found_none)} searched fixtures found none. "
        f"{len(unsearched)} verdict fixtures have no search record. "
        "Every fixture is owed a search, so a searched zero and a "
        "missing record are printed, not hidden."
        + (f" {extra} searched fixtures are not on the verdict "
           "list." if extra else "")
        + (f" {invalid} search entries carried no usable count "
           "(not recorded)." if invalid else "")
        + "</p>")

    def named(rows, label, detail):
        if not rows:
            out.append(f'<p class="note">{label}: none.</p>')
            return
        body = "".join(
            f"<tr><td>{esc(r.get('home'))} v {esc(r.get('away'))}"
            f"<br><span class=\"meta\">{esc(r.get('eventId'))}"
            f"</span></td><td>{detail(r)}</td></tr>"
            for r in rows[:20])
        more = (f" Showing 20 of {len(rows)}; the rest are in "
                "the preview_search file."
                if len(rows) > 20 else "")
        out.append(
            f'<p class="meta">{label}, named, never just counted.'
            + more + "</p>"
            '<div class="scroll"><table><tr><th>Fixture</th>'
            "<th>Record</th></tr>" + body + "</table></div>")

    named(found_none, "Searched and found none",
          lambda r: "0 previews found")
    named(unsearched, "No search record",
          lambda r: "not in the preview_search file")
    named(mismatch, "Verdict count disagrees with the search file",
          lambda r: (f"search file {_count(counts[r['eventId']])}, "
                     f"verdict {_count(r.get('previews_found'))}"))
    return "\n".join(out) + "\n"


def section_enrichment_summary(data):
    """D-28 enrichment summary, from enrichment_summary.json (or the
    early pass file). Record only: the standing is derived from the
    step rows, never trusted from the partial or missing_steps
    summary fields, and a summary field that disagrees with its own
    steps is flagged, not smoothed over. A step that produced
    nothing is named, so a day analysed on partial enrichment never
    reads the same as a full day."""
    out = ['<h2 id="enrichment">Enrichment steps</h2>']
    summary = data.get("enrichment_summary")
    if not summary:
        out.append(
            '<p class="warn"><b>Enrichment steps: not available.</b> '
            "No enrichment_summary file was in this run folder, so "
            "no step standing is quoted and this must never read as "
            "every step ran.</p>")
        return "\n".join(out) + "\n"
    raw_steps = summary.get("steps")
    steps = [s for s in raw_steps if isinstance(s, dict)] \
        if isinstance(raw_steps, list) else []
    known = ("ok", "partial", "missing", "failed")
    ok = [s for s in steps if s.get("status") == "ok"]
    nothing = [s for s in steps
               if s.get("status") in ("missing", "failed")]
    partial_steps = [s for s in steps if s.get("status") == "partial"]
    unknown = [s for s in steps if s.get("status") not in known]
    derived_partial = bool(steps) and len(ok) != len(steps)
    disagrees = []
    if isinstance(summary.get("partial"), bool) \
            and summary["partial"] != derived_partial:
        disagrees.append("partial")
    claimed_missing = summary.get("missing_steps")
    if isinstance(claimed_missing, list) and sorted(
            str(x) for x in claimed_missing) != sorted(
            str(s.get("name")) for s in nothing):
        disagrees.append("missing_steps")
    clean = bool(steps) and not derived_partial and not disagrees
    cls = "note" if clean else "warn"
    source = data.get("enrichment_summary_source") \
        or "enrichment_summary.json"
    out.append(
        f'<p class="{cls}"><b>Enrichment steps: {len(ok)} of '
        f"{len(steps)}</b> steps ran clean ({esc(source)}); "
        f"{len(partial_steps)} ran partial and {len(nothing)} "
        "produced nothing. Every step reports by name, so a step "
        "that fetched nothing is printed, not hidden."
        + (f" {len(unknown)} step(s) carried a status that is not "
           "recorded as ok, partial, missing or failed."
           if unknown else "")
        + (f" The summary field(s) {esc(', '.join(disagrees))} "
           "disagrees with the step rows; the steps above are the "
           "record." if disagrees else "")
        + "</p>")
    if nothing:
        names = ", ".join(esc(s.get("name")) for s in nothing)
        out.append(
            f'<p class="warn">Steps that produced nothing: {names}. '
            "The analysis ran without that data.</p>")
    else:
        out.append(
            '<p class="note">Steps that produced nothing: none.</p>')
    if steps:
        rows = ""
        for step in steps:
            detail = step.get("detail")
            detail_txt = ""
            if isinstance(detail, dict):
                parts = []
                for key in ("needed", "fetched", "cache_hit",
                            "failed", "fixtures", "families"):
                    if key in detail:
                        parts.append(f"{key} {_count(detail.get(key))}")
                detail_txt = ", ".join(parts)
            note_txt = step.get("note")
            if isinstance(note_txt, str) and note_txt:
                detail_txt = (detail_txt + " " if detail_txt else "") \
                    + esc(note_txt)
            status = step.get("status")
            rows += (
                f"<tr><td>{esc(step.get('name'))}</td>"
                f"<td>{esc(status) if status in known else 'not recorded'}</td>"
                f"<td>{detail_txt or 'not recorded'}</td>"
                f"<td class=\"num\">{_count(step.get('duration_ms'))}"
                "</td></tr>")
        out.append(
            '<div class="scroll"><table><tr><th>Step</th>'
            "<th>Status</th><th>Detail</th>"
            "<th>Duration (ms)</th></tr>" + rows + "</table></div>")
    return "\n".join(out) + "\n"


def section_s10(data):
    html_out = ["<h2 id=\"pending\">Pending and what's next</h2>"]
    picks = data.get("picks") or []
    pending = [p for p in picks
               if (p.get("grade") or {}).get("outcome") == "no_result"]
    if not pending:
        html_out.append("<p>Nothing is still waiting on a result.</p>")
    else:
        html_out.append(
            f"<p>{len(pending)} legs still have no result. The morning "
            f"scoring is the final word on them.</p>")
        why_counts = {}
        for pick in pending:
            reason = data.get("missing_reasons", {}).get(pick.get("eventId"), "")
            if "DISPUTED" in reason:
                why = "result sources disagreed"
            elif "postponed" in reason or "not played" in reason:
                why = "looks postponed"
            elif reason:
                why = "other reason"
            else:
                why = "no final score yet"
            why_counts[why] = why_counts.get(why, 0) + 1
        html_out.append(
            "<p class=\"meta\">Why they are still open: "
            + " · ".join(f"{esc(w)}: {n}" for w, n in
                         sorted(why_counts.items(), key=lambda kv: -kv[1]))
            + ".</p>")
        html_out.append(
            "<div class=\"scroll\"><table><tr><th>Kickoff</th><th>Fixture</th><th>Market</th>"
            "<th>Note</th></tr>")
        for pick in sorted(pending, key=lambda p: str(p.get("kickoff_wat") or "")):
            reason = data.get("missing_reasons", {}).get(pick.get("eventId"), "")
            if "DISPUTED" in reason:
                note = ("The two result sources disagreed, so the leg was "
                        "held ungraded.")
            elif "postponed" in reason or "not played" in reason:
                note = ("No result was found — the match looks postponed. "
                        "It settles only if a result ever comes in.")
            elif reason:
                note = esc(reason)
            else:
                note = "No result yet."
            market = (pick.get("market") or "") + (
                f" — {pick.get('outcome')}" if pick.get("outcome") else "")
            html_out.append(
                f"<tr><td class=\"num\">{kickoff_hhmm(pick.get('kickoff_wat'))}</td>"
                f"<td>{esc(pick.get('home'))} v {esc(pick.get('away'))}"
                f"<br><span class=\"meta\">{esc(pick.get('league'))}</span></td>"
                f"<td>{esc(market)}</td><td>{note}</td></tr>")
        html_out.append("</table></div>")
    html_out.append(
        "<p>The morning scoring settles the pending legs and is the final "
        "word on the day. This night board is the day's first score; the "
        "morning scoring finishes it.</p>")
    return "\n".join(html_out) + "\n"


def build(data):
    clv = clv_summary(data)
    date_long = f"{data['weekday']} - {data['title_date']}" if data["weekday"] else data["date_iso"]
    banner = ""
    if data.get("early_pass_only"):
        banner = ("<p class=\"warn\"><b>Early pass only — the morning board never "
                  "landed.</b> This board scores the early pass (fixtures kicking "
                  "off 00:00–06:00) only.</p>\n")
    elif not data.get("has_scores"):
        banner = ("<p class=\"warn\"><b>Not scored yet — the morning board was never "
                  "graded.</b> Fixtures and markets are listed below, but no "
                  "grades were computed.</p>\n")
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>GOAT AI Nightly Scorecard - {esc(date_long)}</title>
<style>{CSS}</style></head>
<body><main>
<nav><a href="#glance">At a glance</a><a href="#slips">Slips</a><a href="#fixtures">Fixtures</a>
<a href="#families">Families</a><a href="#leagues">Leagues</a><a href="#age">Senior vs junior</a>
<a href="#confidence">Confidence</a><a href="#clv">Closing value</a><a href="#lessons">Lessons</a>
<a href="#harm">Harm and coverage</a><a href="#scored-share">Scored share</a>
<a href="#closing-sweep">Closing sweep</a>
<a href="#preview-search">Preview search</a>
<a href="#enrichment">Enrichment</a>
<a href="#pending">Pending</a></nav>

<h1>GOAT AI Nightly Scorecard</h1>
<p class="sub">Game Outcome AI Technologies — {esc(date_long)}</p>
<p class="sub">Built {datetime.now(ZoneInfo("Africa/Lagos")).strftime("%d %b %Y %H:%M")} WAT · cut-off 23:59 WAT</p>
<p class="sub">The night board grades the day: what won, what lost, and what the
day teaches. Anything still playing is marked pending, never guessed.</p>
<div class="note"><b>How to read this board.</b> WIN means the pick won. LOSS means
it lost. PUSH means the stake comes back (a drawn Draw No Bet, or a pushed
handicap). HALF-WIN and HALF-LOSS are quarter-ball handicaps, where half the
stake wins or loses. PENDING means the match has no result yet. NOT GRADED means
the match finished but the scorer has no grading rule for that market. NO BET
means no pick was made for that fixture, with the reason shown. A slip is WON
only when every leg won — one lost leg loses the whole slip. Hit rate counts
decided legs only; pending legs are never counted as losses.</div>
{banner}
{section_s1(data)}
{section_s2(data)}
{section_s3(data)}
{section_s4(data, clv)}
{section_s5(data)}
{section_s6(data)}
{section_s7(data)}
{section_s8(data, clv)}
{section_s9(data, clv)}
{section_harm_coverage(data)}
{section_three_odds_enhanced(data)}
{section_scored_share(data)}
{section_closing_sweep(data)}
{section_preview_search(data)}
{section_enrichment_summary(data)}
{section_s10(data)}
<footer>
<p><b>Profit is notional.</b> 1 unit staked per slip, for measuring only — no
money was staked. A won slip returns its odds; a lost slip returns nothing.</p>
<p><b>Closing-line value (CLV).</b> The gap between the price taken and the
price just before kickoff. A positive number means the price taken was
better than the closing price. Only legs with a usable closing price count
in the average; legs with no partner price are left out, never guessed.</p>
<p><b>Sources.</b> Bookie Nigeria (fixtures, odds, booking codes),
Sportradar gismo (results), the day's scores file. Anything not acquired is
marked as not available — nothing was invented to fill a gap.</p>
<p><b>Final word.</b> The morning scoring settles the pending legs and is the
final word on the day.</p>
<p class="meta">Built by GOAT AI from the day's codes, slips and scores file.
Grading: scoring.py — the same grader the morning scoring uses.</p>
</footer>
</main></body></html>"""
    return doc


def main():
    parser = argparse.ArgumentParser(description="Build the GOAT AI Nightly Scorecard board.")
    parser.add_argument("--run-dir", required=True, help="Day's run folder, e.g. ~/workspace/daily-runs/2026-12-04")
    parser.add_argument("--out", default=None, help="Output HTML path (default: <run-dir>/scorecard.html)")
    parser.add_argument("--flavour", default="main", choices=["main", "whatsapp"],
                        help="main hides the Feeling Lucky code; whatsapp prints it")
    args = parser.parse_args()

    run_dir = os.path.expanduser(args.run_dir)
    if not os.path.isdir(run_dir):
        print(f"error: run dir not found: {run_dir}", file=sys.stderr)
        return 2

    data = gather(run_dir, args.flavour)
    if data is None:
        print(f"nothing to score: {run_dir} has no scores.json and no "
              f"verdicts.json (and no early pass either)", file=sys.stderr)
        return 2

    out_path = args.out or os.path.join(run_dir, "scorecard.html")
    out_path = os.path.expanduser(out_path)
    doc = build(data)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    for warning in data.get("warnings") or []:
        print(f"warning: {warning}", file=sys.stderr)
    scores = data.get("scores") or {}
    overall = (scores.get("summary") or {}).get("overall") or {}
    print(f"Wrote {out_path}: {os.path.getsize(out_path) / 1024:.1f} KB")
    if overall:
        print(f"Headline: {overall.get('n_graded')} graded, "
              f"{overall.get('n_win')} won, {overall.get('n_loss')} lost, "
              f"{overall.get('n_push')} push, hit rate "
              f"{fmt_pct(overall.get('hit_rate'))}, profit "
              f"{fmt_units(overall.get('profit_units'))} units, ROI "
              f"{fmt_roi(overall.get('roi'))}")
    if data.get("early_pass_only"):
        print("Label: Early pass only -- the morning board never landed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
