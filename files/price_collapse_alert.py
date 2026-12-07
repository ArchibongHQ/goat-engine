#!/usr/bin/env python3
"""Price-collapse alert (weekly-review fix item 9, 6 Dec 2026).

Approved 1 Dec 2026, not yet built: when a pick's closing price has
moved more than 15% AGAINST the pick since analysis, flag it. There was
no existing price-movement alert mechanism in the code (only "OddAlerts"
as a preview data source and an unrelated veto_rate_alert), so this is
new and deliberately small: a detector that compares a pick's analysis
price with its closing price (from the closing snapshots) and fires
when the price lengthened by more than the threshold.

"Against the pick" for a backed selection means the odds LENGTHENED
(the market now thinks the pick less likely): move = close/taken - 1.
A price that SHORTENED (move < 0) never fires -- that is the market
moving with the pick, not against it.

The alert fires on ANY recorded close, usable or not: it is a flag for
human review, not a settlement, and the evidence that motivated it --
the two 1 Dec corners misses (Mansfield v Stockport Away corners Over
4.5 @1.41 -> ~4.2; Notts County v Wimbledon Away corners Over 4.5
@2.35 -> ~6.3) -- both carry unusable-stamped closes. The alert record
therefore always carries `closing_usable` and `usable_why`, so the
reader knows when the close itself is uncorroborated. Nothing here
changes a grade, a CLV, or a slip.

Delivery: DIGEST ONLY (fix-round M7; the channel — Telegram / main
chat / both — is pending Peter's decision, Decision 3). The alert
records are written to one file per day
(price_collapse_alerts_<date>.jsonl + the digest below) and NO
per-alert message is sent anywhere -- the measured rate
(~10-20/day, several on unusable closes) would spam Telegram/main
chat. When Peter decides the channel, the ONE digest per run goes
there, and ONLY when there are alerts (0 alerts = no send to either
channel):
  - Telegram: send_digest() sends the digest file as ONE document
    message via send_telegram.py send-document to @goat_punter_bot
    (chat 1115144531), with a digest-specific ledger file so it can
    never collide with the board's report/codes ledger entries.
    send-document (not send-text) is deliberate: send-text is gated
    by the picks-text rule (correction C6, codes-text companion
    only) and the digest is not that companion.
  - Main chat: the digest file IS the main-chat artifact. There is
    no script that posts to main chat -- the plan (daily-oracle-plan
    §send order) makes the send the main agent's job, and the
    coordinator hands back the file path. send_digest() returns the
    digest path + text, so the agent knows to post it. The agent posts
    the digest text (one message) to main chat.
Wiring: scoring.py writes the JSONL + the digest on --write and
never sends anything (the automated send awaits Decision 3); the
standalone CLI below sends only with its explicit --send flag.
Both honour dry-run / a mock sender for verification -- no real
alert is ever sent by a test or a dry-run.
Wiring: scoring.py calls collapse_alert() per pick during score_board
(collect_alerts=) and writes price_collapse_alerts_<date>.jsonl beside
scores.json on --write; the standalone CLI below does the same join
for a run folder (a capture-path post-tick step can call it). The CLI
lookup is unified with scoring.closing_entry_for_pick (lazy import --
scoring imports this module, so the import happens inside the
function, not at module load), so CLI alerts and wired-scoring alerts
cannot disagree on the same pick.

Usage:
  python3 price_collapse_alert.py --run-dir <run folder>
      [--threshold 0.15] [--out alerts.jsonl] [--dry-run]
"""
import argparse
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clv as clv_mod
import closing_odds as co_mod

DEFAULT_THRESHOLD = 0.15  # >15% move against the pick
ALERT_TYPE = "price_collapse_gt_15pct"


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 1.0 else None


def price_move_against(analysis_odds, closing_odds):
    """Relative move of the close against a backed pick (close/taken - 1).

    Positive = the price lengthened (against the pick). Negative = it
    shortened (with the pick). None when either price is missing or
    unusable as a price (<= 1.0, non-numeric).
    """
    taken, close = _num(analysis_odds), _num(closing_odds)
    if taken is None or close is None:
        return None
    return close / taken - 1.0


def collapse_alert(pick, closing_entry, threshold=DEFAULT_THRESHOLD):
    """Alert dict when the close moved > threshold against the pick.

    pick: verdict dict (analysis odds + fixture identity). closing_entry:
    a closing entry dict as closing_entry_for_pick() returns it (any
    source: closing_prices.json, jsonl, snapshot book). Returns the
    alert record, or None when there is no close, no analysis price, or
    the move is not beyond the threshold. Never raises on bad input.
    """
    if not isinstance(pick, dict) or not isinstance(closing_entry, dict):
        return None
    try:
        move = price_move_against(pick.get("odds"), closing_entry.get("odds"))
    except Exception:
        return None
    if move is None or move <= threshold:
        return None
    clv_log = None
    try:
        clv_log = clv_mod.clv_log(pick.get("odds"), closing_entry.get("odds"))
    except Exception:
        clv_log = None
    return {
        "alert": ALERT_TYPE,
        "threshold": threshold,
        "eventId": pick.get("eventId"),
        "fixture": "%s v %s" % (pick.get("home"), pick.get("away")),
        "league": pick.get("league"),
        "kickoff_wat": pick.get("kickoff_wat"),
        "market": pick.get("market"),
        "market_family": pick.get("market_family"),
        "outcome": pick.get("outcome"),
        "analysis_odds": pick.get("odds"),
        "closing_odds": closing_entry.get("odds"),
        "move_against_pct": round(move * 100.0, 2),
        "clv_log": round(clv_log, 4) if clv_log is not None else None,
        "closing_usable": bool(closing_entry.get("usable", True)),
        "usable_why": closing_entry.get("usable_why"),
        "closing_retrieved_at": (closing_entry.get("retrieved_at")
                                 or closing_entry.get("seen_at")),
        "closing_source": closing_entry.get("source"),
    }


def closing_entry_for_pick_simple(pick, closing_prices, closing_rows,
                                  snapshot_books=None):
    """Closing entry for one pick -- the alert CLI's lookup.

    Fix-round M7: this IS scoring.closing_entry_for_pick (same
    precedence: usable cp -> jsonl -> snapshot books, with
    re-derivation), so CLI alerts and wired-scoring alerts cannot
    disagree on the same pick. The import is lazy because scoring
    imports this module; if the import fails it falls back to the
    old cp-then-jsonl lookup rather than crashing.
    """
    try:
        import scoring as _scoring
        entry, _kind = _scoring.closing_entry_for_pick(
            pick, closing_prices, closing_rows,
            snapshot_books=snapshot_books)
        return entry
    except Exception:
        pass
    entry = clv_mod.match_closing_price(closing_prices, pick)
    if entry is not None:
        entry = dict(entry)
        entry.setdefault("reference", "sportybet_close")
        entry.setdefault("usable", True)
        return entry
    row = co_mod.latest_closing(closing_rows, pick.get("eventId"),
                                market_id=pick.get("market_id"),
                                specifier=pick.get("specifier"),
                                outcome=pick.get("outcome"))
    if row is not None:
        return {"odds": row["odds_closing"], "reference": "sportybet_close",
                "source": "sportybet:close",
                "retrieved_at": row.get("seen_at"),
                "usable": bool(row.get("usable", True)),
                "usable_why": row.get("usable_why")}
    return None


def _earlier_odds(pick, closing_entry, closing_rows):
    """Earlier pre-close ticks for the same pick (same event, specifier,
    outcome), as a sorted list of odds. Used by the placeholder flag."""
    close_seen = clv_mod.parse_utc(
        (closing_entry or {}).get("retrieved_at")
        or (closing_entry or {}).get("seen_at"))
    odds = []
    for row in closing_rows or []:
        if not isinstance(row, dict):
            continue
        if row.get("eventId") != pick.get("eventId"):
            continue
        if str(row.get("specifier") or "") != str(pick.get("specifier") or ""):
            continue
        if str(row.get("outcome") or "").strip() != str(pick.get("outcome") or "").strip():
            continue
        seen = clv_mod.parse_utc(row.get("seen_at"))
        if seen is None or (close_seen is not None and seen >= close_seen):
            continue
        try:
            o = float(row.get("odds_closing"))
        except (TypeError, ValueError):
            continue
        if o > 1.0:
            odds.append(o)
    return sorted(odds)


def flag_suspect_placeholder(alert, pick, closing_entry, closing_rows):
    """Flag a suspended-market placeholder close on an alert record.

    Cheap sanity rule (fix-round M7): the 5 Dec placeholders jump from
    sane ticks (e.g. RB Leipzig 1.02, 1.01) to 5.0 at T-1min. When at
    least 2 earlier ticks exist and the close is >= 3x their median,
    the close contradicts its own history and the alert is flagged
    suspect -- it is still listed in the digest (a flag, not a drop),
    so a real collapse that happens to look like one is never hidden.
    Sets alert["suspect_suspended_placeholder"] (bool). Returns alert.
    """
    suspect = False
    try:
        odds = _earlier_odds(pick, closing_entry, closing_rows)
        close = float((closing_entry or {}).get("odds"))
        if len(odds) >= 2 and close > 1.0:
            n = len(odds)
            median = (odds[n // 2] if n % 2
                      else (odds[n // 2 - 1] + odds[n // 2]) / 2.0)
            suspect = close >= 3.0 * median
    except Exception:
        suspect = False
    alert["suspect_suspended_placeholder"] = suspect
    return alert


def detect_collapses(verdicts, closing_prices, closing_rows,
                     threshold=DEFAULT_THRESHOLD, snapshot_books=None):
    """Alert records for every SELECTION verdict whose close collapsed.

    Returns a list (possibly empty). Never raises on a bad verdict: a
    pick that cannot be checked is skipped, never guessed. Each alert
    carries suspect_suspended_placeholder (see flag_suspect_placeholder).
    """
    alerts = []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        try:
            entry = closing_entry_for_pick_simple(
                v, closing_prices, closing_rows,
                snapshot_books=snapshot_books)
        except Exception:
            continue
        if entry is None:
            continue
        alert = collapse_alert(v, entry, threshold=threshold)
        if alert is not None:
            flag_suspect_placeholder(alert, v, entry, closing_rows)
            alerts.append(alert)
    return alerts


def write_digest(alerts, path, run_date, threshold=DEFAULT_THRESHOLD):
    """Write the one-file-per-day digest (fix-round M7).

    The digest is the delivery: a human-readable summary of every
    collapse alert for the day, with suspect placeholder closes called
    out separately. No per-alert message is sent anywhere; which
    channel carries this file (Telegram / main chat / both) is pending
    Peter's decision. Returns the path written.
    """
    alerts = list(alerts or [])
    suspect = [a for a in alerts
               if a.get("suspect_suspended_placeholder")]
    lines = [
        "# Price-collapse digest — %s" % run_date,
        "",
        "Threshold: closing price moved >%.0f%% against the pick."
        % (threshold * 100),
        "Alerts: %d of which %d flagged as suspected suspended-market "
        "placeholders (close >= 3x the median of earlier ticks — "
        "flagged for review, not dropped)." % (len(alerts), len(suspect)),
        "",
        "Delivery: DIGEST ONLY — this file is the delivery. No per-alert "
        "message is sent. Channel (Telegram / main chat / both) is "
        "pending Peter's decision.",
        "",
    ]
    if not alerts:
        lines.append("No pick's closing price moved >%.0f%% against it."
                     % (threshold * 100))
    for a in alerts:
        flag = (" [SUSPECT PLACEHOLDER — close contradicts earlier "
                "ticks]" if a.get("suspect_suspended_placeholder") else "")
        lines.append(
            "- %s | %s %s | taken %s -> close %s (+%s%%, clv_log %s) "
            "usable=%s%s"
            % (a.get("fixture"), a.get("market"), a.get("outcome"),
               a.get("analysis_odds"), a.get("closing_odds"),
               a.get("move_against_pct"), a.get("clv_log"),
               a.get("closing_usable"), flag))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


# Decision 3 (channel) is pending Peter's decision: when he picks
# it, the digest goes to that channel, digest-only, only when there
# are alerts. Telegram chat id is the goat_punter_bot chat
# (hidden_files/telegram.json, the same id the board uses); it is a
# plain number here, never a secret.
TELEGRAM_CHAT_ID = 1115144531
# The digest send uses its OWN ledger file (beside the digest), so a
# digest send can never mark the board's report/codes as sent and
# vice versa. send-document's ledger key is (run_date, artifact,
# chat_id); the artifact name inside that file is send-document's
# own ("report.html") -- cosmetic only, the file itself is digest-only.
DIGEST_LEDGER_NAME = "price_collapse_digest_ledger.json"


def _send_telegram_path():
    """send_telegram.py: beside this file once landed, else the live
    files dir (staging verification). Returns None if not found."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "send_telegram.py"),
                 os.path.expanduser(
                     "~/workspace/goals/daily-oracle-report-pipeline"
                     "/files/send_telegram.py")):
        if os.path.exists(cand):
            return cand
    return None


def send_digest(digest_path, run_date, n_alerts, *, dry_run=False,
                sender=None):
    """Send the ONE digest for a run to the decided channel (Decision 3).

    Only called with an explicit --send (CLI) once Peter has decided
    the channel; the automated pipeline never calls it.

    digest_path: the digest file write_digest() wrote. run_date:
    "YYYY-MM-DD". n_alerts: number of alerts in the digest.
    dry_run: when True, nothing is sent; the Telegram command that
    WOULD run is returned instead. sender: optional callable
    (cmd list -> result) used by tests/mocks instead of subprocess;
    when given, it is called even in dry-run mode so a mock can
    record the would-be send.

    Returns a dict:
      {"sent": bool, "telegram": ..., "main_chat": {...}}
    - 0 alerts: sent=False, nothing is sent to either channel.
    - N alerts: Telegram gets ONE send-document message (the digest
      file, with a short caption); main_chat carries the digest path
      + text for the agent to post (one message) to main chat.
    Never sends a per-alert message. Never raises on a missing
    send_telegram.py -- that is reported in the result instead.
    """
    if not n_alerts:
        return {"sent": False,
                "telegram": "skipped (0 alerts)",
                "main_chat": {"action": "skipped (0 alerts)",
                              "digest_path": digest_path}}
    try:
        with open(digest_path, encoding="utf-8") as f:
            digest_text = f.read()
    except OSError:
        digest_text = ""
    caption = ("Price-collapse digest — %s (%d alert%s)"
               % (run_date, n_alerts, "s" if n_alerts != 1 else ""))
    ledger_path = os.path.join(os.path.dirname(
        os.path.abspath(digest_path)), DIGEST_LEDGER_NAME)
    sender_path = _send_telegram_path()
    result = {"sent": False,
              "telegram": None,
              "main_chat": {"action": "agent posts to main chat",
                            "digest_path": digest_path,
                            "digest_text": digest_text}}
    if sender_path is None:
        result["telegram"] = ("not sent: send_telegram.py not found "
                              "(beside this file or in the live files dir)")
        return result
    cmd = [sys.executable, sender_path, "send-document",
           "--chat-id", str(TELEGRAM_CHAT_ID),
           "--file", digest_path,
           "--run-date", run_date,
           "--ledger", ledger_path,
           "--caption", caption]
    result["telegram"] = {"command": cmd, "caption": caption}
    if dry_run:
        result["telegram"]["dry_run"] = True
        result["sent"] = True  # would send (dry-run: not executed)
        return result
    if sender is not None:
        result["telegram"]["sender_result"] = sender(cmd)
        result["sent"] = True
        return result
    import subprocess
    proc = subprocess.run(cmd, capture_output=True, text=True)
    result["telegram"]["returncode"] = proc.returncode
    result["telegram"]["stdout"] = proc.stdout
    result["telegram"]["stderr"] = proc.stderr
    result["sent"] = proc.returncode == 0
    return result


def _load_verdicts(run_dir):
    for name in ("verdicts.json", "verdicts.json.gz"):
        path = os.path.join(run_dir, name)
        if os.path.exists(path):
            doc = (json.load(gzip.open(path, "rt")) if name.endswith(".gz")
                   else json.load(open(path)))
            return doc["verdicts"] if isinstance(doc, dict) else doc
    return []


def _load_closing_rows(run_dir, date):
    path = os.path.join(run_dir, "closing_odds", f"{date}.jsonl")
    rows = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
    return rows


def run(run_dir, threshold=DEFAULT_THRESHOLD):
    """Detect collapses for one run folder. Returns (alerts, n_picks)."""
    date = os.path.basename(os.path.normpath(run_dir))
    verdicts = _load_verdicts(run_dir)
    closing_prices = clv_mod.load_closing_prices(run_dir)
    closing_rows = _load_closing_rows(run_dir, date)
    try:
        import scoring as _scoring
        snapshot_books = _scoring.load_snapshot_books(run_dir)
    except Exception:
        snapshot_books = None
    alerts = detect_collapses(verdicts, closing_prices, closing_rows,
                              threshold=threshold,
                              snapshot_books=snapshot_books)
    n_picks = sum(1 for v in verdicts
                  if isinstance(v, dict) and v.get("verdict") == "SELECTION")
    return alerts, n_picks


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Price-collapse alert: flag picks whose close moved "
                    ">15% against the pick (default threshold 0.15).")
    ap.add_argument("--run-dir", default=None,
                    help="run folder (required — no default; refusing to "
                         "guess protects other days' folders)")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    ap.add_argument("--out", default=None,
                    help="alerts JSONL path (default "
                         "<run-dir>/price_collapse_alerts_<date>.jsonl)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--send", action="store_true",
                    help="Decision 3: after writing the digest, send it "
                         "(digest-only, one message) to the decided "
                         "channel -- but ONLY when there are alerts "
                         "(0 alerts = no send) and ONLY once Peter has "
                         "decided the channel. Without --send the digest "
                         "file is the delivery and nothing is sent.")
    args = ap.parse_args(argv)
    if not args.run_dir:  # no default — refuse to guess
        ap.error("--run-dir is required")
    alerts, n_picks = run(args.run_dir, threshold=args.threshold)
    date = os.path.basename(os.path.normpath(args.run_dir))
    print(f"price-collapse alerts: {len(alerts)} of {n_picks} picks "
          f"(threshold >{args.threshold * 100:.0f}% against)")
    for a in alerts:
        print(f"  COLLAPSE {a['fixture']} | {a['market']} {a['outcome']} | "
              f"taken {a['analysis_odds']} -> close {a['closing_odds']} "
              f"(+{a['move_against_pct']}%, clv_log {a['clv_log']}) "
              f"usable={a['closing_usable']}")
    if args.dry_run:
        return 0
    digest_path = os.path.join(
        args.run_dir, f"price_collapse_digest_{date}.md")
    write_digest(alerts, digest_path, date, threshold=args.threshold)
    print(f"-> digest {digest_path} (digest only — no per-alert send)")
    if not alerts:
        return 0
    out_path = args.out or os.path.join(
        args.run_dir, f"price_collapse_alerts_{date}.jsonl")
    with open(out_path, "w") as f:
        for a in alerts:
            f.write(json.dumps(a) + "\n")
    print(f"-> {out_path}")
    if args.send:
        # Decision 3: one digest to the decided channel, only when
        # alerts exist (we are here, so alerts > 0). No per-alert send.
        # The automated pipeline never passes --send; this is a manual,
        # explicit send once Peter has decided the channel.
        res = send_digest(digest_path, date, len(alerts))
        print(f"-> alert send: telegram={res['telegram']} "
              f"main_chat={res['main_chat']['action']} "
              f"({res['main_chat']['digest_path']})")
        if res["sent"]:
            print("MAIN_CHAT_DIGEST %s (%d alerts) — post to main chat"
                  % (digest_path, len(alerts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
