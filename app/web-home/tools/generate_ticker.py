#!/usr/bin/env python3
"""Generate hits ticker data and markup from a scores.json shaped file.

Input shape (see raw/ticker-hits-2026-12-15.json in Phase 1):
  {"date": "2026-12-15",
   "summary": {"n": 56, "n_graded": 52, "n_win": 36, "n_loss": 15,
               "n_push": 1, "n_half": 0, "hit_rate": 0.7059},
   "hits": [{"fixture": "...", "league": "...", "market": "...",
             "outcome": "...", "odds": 1.58, "result": "1-4"}, ...]}

Rules (06 section 7, 04 section 16):
  Refuse (exit 2, write nothing) on a missing or unreadable file, a
  missing or wrong date, or any count mismatch. A hit with a missing
  or invalid field is dropped and flagged, never repaired by guessing.
  Odds print to two decimal places. Hit rate is wins over wins plus
  losses, one decimal place as a percent. Pushes sit outside the rate.
  Zero wins emits render=false so no ticker bar is built at all.
"""
import argparse
import html
import json
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo

REQUIRED_FIELDS = ("fixture", "market", "outcome", "odds", "result")
SUMMARY_FIELDS = ("n", "n_graded", "n_win", "n_loss", "n_push", "n_half")
CHECK_SVG = (
    '<svg viewBox="0 0 12 12" width="12" height="12" fill="none" '
    'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true" focusable="false">'
    '<use href="#ht-check"/></svg>'
)
CHECK_SYMBOL = (
    '<svg width="0" height="0" aria-hidden="true" focusable="false" '
    'style="position:absolute"><symbol id="ht-check" '
    'viewBox="0 0 12 12"><path d="M2.5 6.5 5 9 9.5 3.5"/></symbol></svg>'
)


class Refused(Exception):
    pass


def yesterday_wat():
    return (datetime.now(ZoneInfo("Africa/Lagos")).date()
            - timedelta(days=1)).isoformat()


def hit_rate_percent(wins, losses):
    """One decimal place, half up. None when nothing was decided."""
    decided = wins + losses
    if decided == 0:
        return None
    pct = (Decimal(wins) * 100 / Decimal(decided)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP)
    return float(pct)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_hit(hit):
    """Return (clean_hit, missing_fields). Clean hit is None if dropped."""
    if not isinstance(hit, dict):
        return None, list(REQUIRED_FIELDS)
    missing = []
    clean = {}
    for field in ("fixture", "market", "outcome", "result"):
        value = hit.get(field)
        if isinstance(value, str) and value.strip():
            clean[field] = value.strip()
        else:
            missing.append(field)
    odds = hit.get("odds")
    if (isinstance(odds, (int, float)) and not isinstance(odds, bool)
            and odds > 0):
        clean["odds"] = odds
        clean["odds_text"] = f"{odds:.2f}"
    else:
        missing.append("odds")
    if missing:
        return None, missing
    clean["market_text"] = f"{clean['market']}, {clean['outcome']}"
    clean["score_text"] = f"FT {clean['result']}"
    league = hit.get("league")
    if isinstance(league, str) and league.strip():
        clean["league"] = league.strip()
    return clean, []


def build_ticker(data, expected_date, today=None):
    """Validate scores data and return the ticker data block as a dict.

    The word Yesterday prints only when the scored day is yesterday
    in Nigerian time against today. An older scored day is a dated
    snapshot and reads Scored hits, so a stale snapshot never
    claims to be yesterday. today defaults to today in Nigerian
    time and accepts a date or an ISO date string for tests.
    """
    if not isinstance(data, dict):
        raise Refused("input is not a JSON object")
    raw_date = data.get("date")
    if not isinstance(raw_date, str) or not raw_date.strip():
        raise Refused("missing date")
    try:
        scored = date.fromisoformat(raw_date.strip())
    except ValueError:
        raise Refused(f"unreadable date: {raw_date!r}")
    if scored.isoformat() != expected_date:
        raise Refused(
            f"wrong date: file is {scored.isoformat()}, "
            f"expected {expected_date}")

    summary = data.get("summary")
    if not isinstance(summary, dict):
        raise Refused("missing summary")
    for field in SUMMARY_FIELDS:
        if not _is_int(summary.get(field)) or summary[field] < 0:
            raise Refused(f"summary field {field} missing or not a count")
    n, graded = summary["n"], summary["n_graded"]
    wins, losses = summary["n_win"], summary["n_loss"]
    pushes, half = summary["n_push"], summary["n_half"]

    hits = data.get("hits")
    if not isinstance(hits, list):
        raise Refused("missing hits array")
    if len(hits) != wins:
        raise Refused(
            f"count mismatch: hits array has {len(hits)}, "
            f"summary wins is {wins}")
    if wins + losses + pushes + half != graded:
        raise Refused(
            f"count mismatch: wins+losses+pushes+half is "
            f"{wins + losses + pushes + half}, graded is {graded}")
    if graded > n:
        raise Refused(
            f"count mismatch: graded {graded} is more than picks {n}")

    rate = hit_rate_percent(wins, losses)
    if wins > 0 and rate is None:
        raise Refused("count mismatch: wins with no decided picks")
    stated = summary.get("hit_rate")
    if stated is not None and rate is not None:
        if (not isinstance(stated, (int, float))
                or isinstance(stated, bool)
                or abs(stated - wins / (wins + losses)) > 0.0001):
            raise Refused(
                f"count mismatch: stated hit_rate {stated!r} does not "
                f"match {wins}/{wins + losses}")

    clean_hits, dropped = [], []
    for index, hit in enumerate(hits):
        clean, missing = _valid_hit(hit)
        if clean is None:
            dropped.append({
                "index": index,
                "fixture": hit.get("fixture") if isinstance(hit, dict)
                           else None,
                "missing_fields": missing,
            })
        else:
            clean_hits.append(clean)
    if wins > 0 and not clean_hits:
        raise Refused("every hit was dropped for a missing field")

    if today is None:
        reference = datetime.now(ZoneInfo("Africa/Lagos")).date()
    elif isinstance(today, str):
        reference = date.fromisoformat(today)
    else:
        reference = today
    is_yesterday = scored == reference - timedelta(days=1)
    lead_prefix = "Yesterday's hits" if is_yesterday else "Scored hits"
    aria_prefix = ("Yesterday's football hits" if is_yesterday
                   else "Football hits")
    date_long = scored.strftime("%d %B %Y").lstrip("0")
    date_short = scored.strftime("%d %b %Y").lstrip("0")
    date_mobile = scored.strftime("%d %b").lstrip("0")
    rate_text = f"{rate:.1f}%" if rate is not None else None
    ticker = {
        "render": wins > 0,
        "date": scored.isoformat(),
        "date_short": date_short,
        "date_long": date_long,
        "date_mobile": date_mobile,
        "win_count": wins,
        "rendered_count": len(clean_hits),
        "loss_count": losses,
        "push_count": pushes,
        "graded_count": graded,
        "pick_count": n,
        "hit_rate_percent": rate,
        "hit_rate_text": rate_text,
        "is_yesterday": is_yesterday,
        "lead_prefix": lead_prefix,
        "lead_text": (f"{lead_prefix} {wins} \u00b7 {date_short} "
                      f"\u00b7 {rate_text}") if rate_text else None,
        "chip_mobile_text": (f"Hits {wins} \u00b7 {date_mobile} "
                             f"\u00b7 {rate_text}") if rate_text else None,
        "chip_narrow_text": (f"{wins} hits \u00b7 {date_mobile} "
                             f"\u00b7 {rate_text}") if rate_text else None,
        "aria_label": (f"{aria_prefix}, {date_long}, "
                       f"{wins} hits, {rate:.1f} percent hit rate")
                      if rate is not None else None,
        "speed_px_per_sec": 41,
        "hits": clean_hits,
        "dropped": dropped,
    }
    ticker["markup"] = render_markup(ticker) if ticker["render"] else ""
    return ticker


def _item_markup(hit, duplicate):
    esc = html.escape
    hidden = ' aria-hidden="true"' if duplicate else ""
    return (
        f'<li class="ht__item"{hidden}>'
        f'<span class="ht__badge" aria-hidden="true">'
        f"{CHECK_SVG}</span>"
        f'<span class="sr-only">Won: </span>'
        f'<strong class="ht__fixture">{esc(hit["fixture"])}</strong> '
        f'<span class="ht__market">{esc(hit["market_text"])}</span> '
        f'<span class="ht__odds">{hit["odds_text"]}</span> '
        f'<span class="ht__score">{esc(hit["score_text"])}</span>'
        f"</li>"
    )


def render_markup(ticker):
    """Static first copy plus an aria-hidden duplicate for the loop.

    The pause toggle is not in this block. The integrator inserts it
    with script, so script-off visitors get static proof and no dead
    button (04 section 16.6).
    """
    esc = html.escape
    first = "".join(_item_markup(h, False) for h in ticker["hits"])
    dupe = "".join(_item_markup(h, True) for h in ticker["hits"])
    wins, rate = ticker["win_count"], ticker["hit_rate_text"]
    def chip(css, words, when):
        return (f'<span class="ht__lead {css}">'
                f"<strong>{esc(words)}</strong> "
                f'<span class="ht__sep">\u00b7</span> '
                f'<span class="ht__date">{esc(when)}</span> '
                f'<span class="ht__sep">\u00b7</span> '
                f'<span class="ht__rate">{rate}</span></span>')
    return (
        f'<section class="hits-ticker" role="region" '
        f'aria-label="{esc(ticker["aria_label"], quote=True)}">'
        f"{CHECK_SYMBOL}"
        f'<div class="ht__chip" aria-hidden="true">'
        f'<span class="ht__pulse"></span>'
        + chip("ht__lead--full", f"{ticker['lead_prefix']} {wins}",
               ticker["date_short"])
        + chip("ht__lead--mobile", f"Hits {wins}",
               ticker["date_mobile"])
        + chip("ht__lead--narrow", f"{wins} hits",
               ticker["date_mobile"])
        + f"</div>"
        f'<div class="ht__track">'
        f'<ul class="ht__list">{first}</ul>'
        f'<ul class="ht__list" aria-hidden="true" inert>{dupe}</ul>'
        f"</div></section>"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="scores.json shaped input file")
    parser.add_argument("--expected-date", default=None,
                        help="scored day, YYYY-MM-DD "
                             "(default: yesterday in WAT)")
    parser.add_argument("--out", default=None,
                        help="write ticker JSON here (default: stdout)")
    parser.add_argument("--markup-out", default=None,
                        help="also write the markup block here")
    args = parser.parse_args(argv)
    expected = args.expected_date or yesterday_wat()

    try:
        raw = Path(args.input).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"REFUSED: cannot read {args.input}: {exc}", file=sys.stderr)
        return 2
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"REFUSED: unreadable JSON in {args.input}: {exc}",
              file=sys.stderr)
        return 2
    try:
        ticker = build_ticker(data, expected)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    for drop in ticker["dropped"]:
        print(f"FLAGGED: dropped hit at index {drop['index']} "
              f"({drop['fixture']!r}), missing "
              f"{', '.join(drop['missing_fields'])}", file=sys.stderr)
    payload = json.dumps(ticker, ensure_ascii=False, indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    if args.markup_out:
        Path(args.markup_out).write_text(
            ticker["markup"] + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
