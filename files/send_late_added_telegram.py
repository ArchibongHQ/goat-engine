#!/usr/bin/env python3
"""Send a text message through the GOAT AI Telegram bot under a DISTINCT
ledger artifact (not codes_text / report.html).

Why this exists: the pipeline's send_telegram.py send-text hardcodes the
ledger artifact as codes_text, which is already SENT for the day once the
board's codes text goes out. A second plain send-text is REFUSED by the
ledger, and --ledger-override would wrongly mark the board delivery as
SUPERSEDED. This wrapper reuses the pipeline's own transport
(api_post_json) and ledger functions but records the send under a
distinct artifact (default "late_added"), so the board's ledger entries
are untouched.

Durable copy (goal files dir). Do NOT put a copy in /tmp — it vanishes
on VM restart (the 6 Dec all-fixtures wrapper was lost that way).

Usage:
    send_late_added_telegram.py send-text --chat-id 1115144531 \
        --file <text file> --allow-picks-text [--artifact late_added] \
        [--run-date 2026-12-06]

The token comes from the project .env via goat_env.py (never an
argument, never printed). Text is sent with NO parse mode.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import send_telegram as st
import delivery_ledger as dl
import reader_wording
import re


def main():
    from halt_gate import require_telegram_delivery_allowed
    require_telegram_delivery_allowed()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["send-text"])
    ap.add_argument("--chat-id", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--artifact", default="late_added")
    ap.add_argument("--run-date", default=None)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--allow-picks-text", action="store_true")
    args = ap.parse_args()

    if not (args.allow_picks_text
            or os.environ.get("GOAT_ALLOW_PICKS_TEXT") == "on"):
        print("picks-as-text refused: pass --allow-picks-text "
              "(correction C6, 1 Dec 2026).", file=sys.stderr)
        return 2

    chat_id = st.load_chat_id(args.chat_id)
    run_date = args.run_date or st.today_wat()
    ledger = args.ledger or dl.DEFAULT_LEDGER_PATH
    try:
        st.validate_artifact_family(args.artifact, args.file)
    except st.TelegramError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        with open(args.file, encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        print("cannot read %s: %s" % (args.file, exc), file=sys.stderr)
        return 2
    if not text.strip():
        print("nothing to send: %s is empty" % args.file, file=sys.stderr)
        return 2

    # Lane 119: this wrapper sends a hand written file with
    # no producer boundary, so the exact text cleans and
    # scans whole here, before splitting and proof. The
    # ledger proof then binds the cleaned text that sends.
    # Codes named in load links or code labels in the hand
    # written file are exact values and keep exact bytes.
    exact = re.findall(
        r"shareCode=([A-Za-z0-9_-]{4,32})(?![A-Za-z0-9_-])",
        text)
    exact += re.findall(
        r"code: ([A-Za-z0-9_-]{4,32})(?![A-Za-z0-9_-])",
        text, flags=re.IGNORECASE)
    try:
        text = reader_wording.clean_and_scan_channel(
            text, "telegram", exact_values=exact)
    except reader_wording.ReaderWordingError as exc:
        print("text fails the channel wording proof: %s" % exc,
              file=sys.stderr)
        return 2

    try:
        chunks = dl.split_text_safe(text)
    except dl.FittingError as exc:
        print("text cannot be split safely: %s" % exc, file=sys.stderr)
        return 2

    # D-30 content proof: the byte length + SHA-256 of exactly what
    # goes out, recorded on the intent and the result.
    proof = dl.proof_for_text(text)
    allowed, reason, existing = dl.check_before_send(
        dl.load_ledger(ledger), run_date, args.artifact, chat_id)
    if not allowed:
        print("delivery ledger refuses send: %s" % reason, file=sys.stderr)
        return 2

    # D-30: record_intent returns the key — a re-send after NOT_SENT
    # or SUPERSEDED creates a suffixed attempt-N key, so the returned
    # key MUST be used for record_result.
    key = dl.record_intent(ledger, run_date, args.artifact, chat_id,
                           content=proof)
    message_ids = []
    try:
        for i, chunk in enumerate(chunks):
            payload = {"chat_id": chat_id, "text": chunk}
            result = st.api_post_json("sendMessage", payload)
            mid = st._result_message_id(result)
            message_ids.append(mid)
            print("sent message %d/%d (message_id %s)"
                  % (i + 1, len(chunks), mid))
            if i + 1 < len(chunks):
                time.sleep(st.PACE_SECONDS)
    except st.TelegramError as exc:
        dl.record_result(ledger, key, ok=False, http_code=exc.http_code,
                         error_code=exc.error_code, kind=exc.kind,
                         error=str(exc), content=proof)
        print("Telegram send failed: %s" % exc, file=sys.stderr)
        return 1

    status = dl.record_result(
        ledger, key, ok=True, message_id=message_ids, content=proof,
        run_dir=os.path.dirname(os.path.abspath(args.file)))
    if status == dl.AMBIGUOUS:
        print("ERROR: Telegram answered ok but returned no usable "
              "message_id; delivery is AMBIGUOUS, not SENT. Verify via "
              "read-back before re-sending.", file=sys.stderr)
        return 1
    print("ledger: %s %s -> SENT message_id %s"
          % (run_date, args.artifact, message_ids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
