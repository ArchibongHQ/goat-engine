#!/usr/bin/env python3
"""Send a document through the GOAT AI Telegram bot under a DISTINCT
ledger artifact (not report.html / codes_text).

Why this exists: the pipeline's send_telegram.py send-document hardcodes
the ledger artifact as report.html, which is already SENT for the day once
the board goes out. A second plain send-document is REFUSED by the ledger,
and --ledger-override would wrongly mark the board delivery as SUPERSEDED.
This wrapper reuses the pipeline's own transport (api_post_multipart) and
ledger functions but records the send under a distinct artifact (default
"all_fixtures"), so the board's ledger entries are untouched.

Durable copy (goal files dir). Do NOT put a copy in /tmp — it vanishes
on VM restart (the 6 Dec all-fixtures wrapper was lost that way).

Usage:
    send_document_telegram.py send-document --chat-id <chat-id from config/env> \
        --file <document> [--artifact all_fixtures] [--caption ...] \
        [--run-date 2026-12-07] [--dry-run]

Before any ledger intent or network call, the PROD-012 delivery
guard refuses a duplicate of the latest ledger entry, a file over
the Telegram document limit, missing receipt fields, and Feeling
Lucky on Telegram, which is WhatsApp only. The ledger check still
runs after the guard, so its stricter rules keep winning. With
--dry-run both checks run and nothing is sent and no ledger intent
is written, so the wiring can be proven without a real delivery.

The token comes from the project .env via goat_env.py (never an
argument, never printed). Caption is sent as-is (fitted, no parse mode).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import send_telegram as st
import delivery_ledger as dl
import delivery_guard as dg


def main():
    from halt_gate import require_telegram_delivery_allowed
    require_telegram_delivery_allowed()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["send-document"])
    ap.add_argument("--chat-id", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--caption", default=None)
    ap.add_argument("--artifact", default="all_fixtures")
    ap.add_argument("--run-date", default=None)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="run the delivery guard and ledger checks "
                         "only; send nothing, write no intent")
    args = ap.parse_args()

    chat_id = st.load_chat_id(args.chat_id)
    run_date = args.run_date or st.today_wat()
    ledger = args.ledger or dl.DEFAULT_LEDGER_PATH
    try:
        st.validate_artifact_family(args.artifact, args.file)
    except st.TelegramError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        size = os.path.getsize(args.file)
    except OSError as exc:
        print("cannot read %s: %s" % (args.file, exc), file=sys.stderr)
        return 2
    caption = args.caption or ""
    try:
        # Lane 119: a caller supplied caption cleans and
        # scans whole at this sender boundary, before fitting
        # and proof, exactly as in send_telegram.
        caption = st.clean_caption(caption)
        caption = dl.fit_caption(caption) if caption else ""
    except st.reader_wording.ReaderWordingError as exc:
        print("caption fails the channel wording proof: %s" % exc,
              file=sys.stderr)
        return 2
    except dl.FittingError as exc:
        print("caption cannot be fitted without dropping a code: %s" % exc,
              file=sys.stderr)
        return 2

    key = dl.make_key(run_date, args.artifact, chat_id)
    allowed, reason, existing = dl.check_before_send(
        dl.load_ledger(ledger), run_date, args.artifact, chat_id)
    # PROD-012 guard, before any intent or network call. The prior
    # receipt is the latest ledger family entry only, matching
    # check_before_send: an earlier SENT superseded by a verified
    # NOT_SENT or an authorised override stays a lawful resend,
    # while a latest SENT, INTENDED, or AMBIGUOUS entry is a
    # duplicate the guard refuses in plain words. A latest
    # FAILED_TERMINAL passes the guard and is still refused by the
    # ledger check below, which is stricter there.
    prior = ([{"run_date": run_date, "artifact": args.artifact,
               "channel": "telegram", "recipient": str(chat_id),
               "status": existing}] if existing else [])
    plan = dg.plan_delivery(
        run_date=run_date, artifact=args.artifact,
        channel="telegram", recipient=str(chat_id),
        size_bytes=size, prior_receipts=prior)
    if not plan["allowed"]:
        for refusal in plan["reasons"]:
            print("delivery guard refuses send: %s" % refusal,
                  file=sys.stderr)
        return 2
    if size > st.MAX_DOCUMENT:
        print("%s is %d bytes, over the 50 MB sendDocument limit"
              % (args.file, size), file=sys.stderr)
        return 2
    if not allowed:
        print("delivery ledger refuses send: %s" % reason, file=sys.stderr)
        return 2
    if args.dry_run:
        print("dry run: delivery guard and ledger allow this "
              "document send (%d bytes); nothing sent and no "
              "ledger intent written." % size)
        return 0

    proof = dl.proof_for_file(args.file, caption)
    dl.record_intent(ledger, run_date, args.artifact, chat_id,
                     content=proof)
    fields = ["--form-string", "chat_id=%d" % chat_id,
              "-F", "document=@%s" % args.file]
    if caption:
        fields += ["--form-string", "caption=%s" % caption]
    try:
        result = st.api_post_multipart("sendDocument", fields)
    except st.TelegramError as exc:
        dl.record_result(ledger, key, ok=False, http_code=exc.http_code,
                         error_code=exc.error_code, kind=exc.kind,
                         error=str(exc), content=proof)
        print("Telegram send failed: %s" % exc, file=sys.stderr)
        return 1
    message_id = st._result_message_id(result)
    status = dl.record_result(
        ledger, key, ok=True, message_id=message_id, content=proof,
        run_dir=os.path.dirname(os.path.abspath(args.file)))
    print("sent document %s (%d bytes) as message_id %s"
          % (os.path.basename(args.file), size, message_id))
    if status == dl.AMBIGUOUS:
        print("ERROR: Telegram answered ok but returned no usable "
              "message_id; delivery is AMBIGUOUS, not SENT. Verify via "
              "read-back before re-sending.", file=sys.stderr)
        return 1
    print("ledger: %s %s -> SENT message_id %s"
          % (run_date, args.artifact, message_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
