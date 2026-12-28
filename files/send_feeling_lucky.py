#!/usr/bin/env python3
"""Build the Feeling Lucky WhatsApp message.

Feeling Lucky plan (Peter approved 4 Dec 2026):
~/workspace/your_files/daily-oracle-plan/feeling-lucky-plan-2026-12-04.md

Reads feeling_lucky.json (+ feeling_lucky_code.json when a slip was
booked) from --run-dir and writes feeling_lucky_message.txt to
--out-dir (default the run folder), printing the message to stdout.

The message carries, for EACH leg: the fixture, the market, the odds,
the calibrated edge, the confidence, and a one-line data-backed reason.
If zero legs qualified, the message says so honestly (plan §3).
If legs were dropped at booking, the message says which and why.

SENDING: this script never sends anything itself. The WhatsApp send
goes through create_whatsapp_jobs.py --feeling-lucky-only, which
writes the self-recording job spec: the job sends this message to
the WhatsApp side chat and records the delivery in the delivery
ledger (artifact feeling_lucky, source-file hash) before its final
reply. A hand-created bare runonce never records a receipt.
--dry-run is accepted for interface consistency and behaves the same
(the message file is just a file; nothing is sent either way).

Usage:
    python3 send_feeling_lucky.py --run-dir <run folder>
        [--out-dir <dir>] [--dry-run] [--revised]

--revised labels the message REVISED Feeling Lucky, superseding
this morning's (14 Dec 2026 fresh-board path). The morning Feeling
Lucky code is never read or printed.
"""
import argparse
import json
import os
import stat
import tempfile
from datetime import datetime, timezone
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import booking_links
import reader_wording  # whole channel wording proof

# Gate approved by Peter 16 Dec 2026. Mirrors build_feeling_lucky
# constants; a parity test ties the two so the printed gate can
# never drift from the selecting gate again (B20, 18 Dec 2026:
# the message still printed the retired +8/70/60 gate).
EDGE_MIN = 5.0
CONF_MIN = 65
COMBINED_MIN = 55
GATE_TEXT = (f"supported-only, calibrated edge ≥ +{EDGE_MIN:g}, "
             f"confidence ≥ {CONF_MIN}, combined ≥ {COMBINED_MIN}")


def _fmt_date(date_str):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        return d.strftime("%a %-d %b %Y")
    except Exception:
        return date_str or ""


def resolve_revised(slip, flag):
    """REVISED label when --revised is passed or the slip itself
    is stamped revised by the builder (changed board)."""
    return bool(flag or slip.get("revised"))


def build_message(slip, code_rec, revised=False):
    date_label = _fmt_date(slip.get("date"))
    if revised:
        # Lazy import, same rule as the board builders.
        try:
            import revised_board
        except ImportError as exc:
            raise SystemExit(
                "--revised needs revised_board.py beside this "
                f"script (sync it into the run folder): {exc}")
        lines = [revised_board.feeling_lucky_label(date_label), ""]
    else:
        lines = [f"Feeling Lucky — {date_label}", ""]
    legs = slip.get("legs") or []
    if not legs:
        lines.append("No slip today: no fixture met the "
                     f"thresholds ({GATE_TEXT}).")
        exc = slip.get("excluded") or {}
        if exc:
            top = sorted(exc.items(), key=lambda kv: -kv[1])[:4]
            lines.append("Closest misses: " +
                         ", ".join(f"{k} ({n})" for k, n in top) + ".")
        # Lane 119: whole channel wording proof. Recorded
        # reasons clean into full words and the finished
        # message scans whole before the file is written.
        return reader_wording.clean_and_scan_channel(
            "\n".join(lines), "whatsapp")

    code = (code_rec or {}).get("code")
    total = (code_rec or {}).get("totalOdds") or slip.get("total_odds")
    booked = (code_rec or {}).get("booked", len(legs))
    requested = (code_rec or {}).get("requested", len(legs))
    if code:
        lines.append(f"SportyBet code: {code}")
        lines.append("Load: " + booking_links.load_url(
            code, (code_rec or {}).get("loadUrl")))
        lines.append(f"Total odds: {total} ({booked}/{requested} legs)")
    else:
        lines.append(f"Slip built but NOT booked (no code) — "
                     f"{len(legs)} legs, total odds {total}.")
    lines.append("")
    lines.append("Every leg below is a selection the analysis "
                 f"backs with a clear edge ({GATE_TEXT}).")
    lines.append("")
    for i, leg in enumerate(legs, 1):
        lines.append(
            f"{i}. {leg['home']} v {leg['away']} — {leg['market']} "
            f"{leg['outcome']} @{leg['odds']} — edge "
            f"+{leg['value_edge']}, confidence {leg['confidence']}%")
        lines.append(f"   {leg.get('reason') or ''}")
    unmatched = (code_rec or {}).get("unmatched") or []
    if unmatched:
        lines.append("")
        lines.append("Dropped at booking:")
        for u in unmatched:
            lines.append(f"  - {u.get('match')} — {u.get('reason')}")
    # Lane 119: whole channel wording proof before the file
    # is written. The producer names its exact code, because
    # a code shape alone cannot tell a lower case code from
    # a shorthand word, and the load link keeps exact bytes.
    exact = []
    for part in booking_links.split_codes(code) if code else []:
        try:
            exact.append(booking_links.validate_share_code(part))
        except ValueError:
            continue
    return reader_wording.clean_and_scan_channel(
        "\n".join(lines), "whatsapp", exact_values=exact)


def _atomic_write_text(path, text):
    """Atomically write text to path as utf-8.

    The write goes through an exclusive temp inode in the target
    folder, moved onto the target with os.replace, so a name planted
    at the old fixed temp path is never written through. Inputs: the
    target path and the exact text to write. Output: none.
    Failure: any write or replace error propagates, the old target
    is kept, and only this call's own temp file is removed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".feeling-lucky-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--revised", action="store_true",
                    help="REVISED Feeling Lucky superseding this "
                         "morning's (old code never printed)")
    args = ap.parse_args()

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    run_dir = args.run_dir or os.environ.get("GOAT_RUN_DIR") or \
        os.path.expanduser(f"~/workspace/daily-runs/{today}")
    out_dir = args.out_dir or run_dir

    with open(os.path.join(run_dir, "feeling_lucky.json"),
              encoding="utf-8") as f:
        slip = json.load(f)
    code_rec = None
    code_path = os.path.join(run_dir, "feeling_lucky_code.json")
    if os.path.exists(code_path):
        with open(code_path, encoding="utf-8") as f:
            code_rec = json.load(f)

    msg = build_message(slip, code_rec,
                        revised=resolve_revised(slip, args.revised))
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "feeling_lucky_message.txt")
    _atomic_write_text(out_path, msg + "\n")
    print(msg)
    print(f"\nwrote {out_path} ({len(msg)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
