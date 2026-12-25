#!/usr/bin/env python3
"""Report every No bet against pick split to Telegram after the board.

Peter approved this duty at 12:51 West Africa Time on 21 December
2026, where West Africa Time is Nigerian time. A split means one
engine said No bet and the other engine made a pick for the same
fixture. The report is built only from Arbiter records, so it names
the fixture, both engine positions, the Arbiter choice, and the
reason. The Arbiter never invents a pick, swaps a market, meddles,
or rejects both picks, and this report only reads what the Arbiter
already recorded.

The report is sent only after the daily board delivery receipts are
proven in the delivery ledger. A receipt means a ledger entry with
the sent status and a Telegram message identifier for the board
report and for the board codes text on the board date. Booking
codes never ride in this report, because codes belong only in board
delivery. No secret is read, printed, or logged here. The existing
Telegram sender owns credential handling through the secure route.

A journal keyed by board date and report hash prevents a duplicate
send on a rerun. The journal records the intent before sending and
the delivery receipt after sending, and the receipt is read back
from the journal and the delivery ledger before delivery is
claimed. An unresolved intent is never blindly resent, because the
first send may have landed without its receipt being recorded.

The empty split choice is named here as the honest no splits
message policy. When no fixture split, the report still sends one
honest message saying there were no No bet against pick splits, so
silence never reads as a missing report.

Command line use, after board delivery receipts are proven:
    python3 no_bet_split_report.py --arbiter-live arbiter_live.json \
        --board-date 2026-12-21 --journal journal.json
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delivery_ledger as dl
import reader_wording

ARTIFACT = "no_bet_split_report"
BOARD_RECEIPT_ARTIFACTS = (dl.ARTIFACT_REPORT, dl.ARTIFACT_CODES_TEXT)
EMPTY_SPLIT_POLICY = "send_honest_no_splits_message"
DEFAULT_JOURNAL_PATH = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/"
    "no_bet_split_report_journal.json")

_REASON_SENTENCES = {
    "judge_factcheck_stands": (
        "The fact check verified the premises against the frozen "
        "bucket evidence, and the card that aligns best with the "
        "data stands."),
    "judge_verdict_cannot_replace_exact_pick": (
        "The judge named the No bet card, and the exact pick still "
        "stands, because the Arbiter never rejects both picks."),
    "only_exact_pick_stands": (
        "Only one exact offered pick stood, so that pick stands."),
    "deterministic_evidence_checker_stands": (
        "The deterministic evidence checker verified the premises "
        "against the frozen bucket, and the supported card stands."),
    "deterministic_scorecard_stands": (
        "The deterministic scorecard separated the two cards, and "
        "the higher scoring exact pick stands."),
    "chosen_a": "The GOAT card aligns best with the data.",
    "chosen_b": "The Oracle card aligns best with the data.",
}


def _position(card):
    if card.get("decision") == "no_bet":
        reason = str(card.get("no_bet_reason") or "").strip()
        if reason:
            return "No bet, because %s" % reason.rstrip(".")
        return "No bet"
    leg = card.get("leg") or {}
    market = str(leg.get("market_name") or leg.get("market") or "")
    specifier = str(leg.get("specifier") or "")
    outcome = str(leg.get("outcome") or "")
    label = " ".join(part for part in (market, specifier, outcome)
                     if part).strip()
    odds = card.get("odds")
    if isinstance(odds, (int, float)):
        return "picked %s at odds of %s, where the odds are the price " \
            "that engine chose" % (label, odds)
    return "picked %s" % label


def extract_splits(board):
    """Every fixture where exactly one engine said No bet."""
    splits = []
    for fixture in (board or {}).get("fixtures") or []:
        goat = fixture.get("goat_card") or {}
        oracle = fixture.get("oracle_card") or {}
        decisions = (goat.get("decision"), oracle.get("decision"))
        if sorted(str(d) for d in decisions) != ["no_bet", "pick"]:
            continue
        record = fixture.get("record") or {}
        chosen = record.get("chosen_engine")
        if chosen not in ("goat", "oracle"):
            chosen = {"a": "goat", "b": "oracle"}.get(record.get("chosen"))
        home = str(fixture.get("home") or "").strip()
        away = str(fixture.get("away") or "").strip()
        name = ("%s against %s" % (home, away)) if home and away else (
            "the fixture with event identifier %s"
            % fixture.get("event_id"))
        splits.append({
            "event_id": str(fixture.get("event_id")),
            "fixture": name,
            "goat_position": _position(goat),
            "oracle_position": _position(oracle),
            "chosen_engine": chosen,
            "reason": record.get("judge_reason") or record.get("reason"),
            "taxonomy": record.get("taxonomy"),
        })
    return splits


def _reason_sentence(split):
    reason = str(split.get("reason") or "").strip()
    if reason in _REASON_SENTENCES:
        return _REASON_SENTENCES[reason]
    if reason:
        return reason if reason.endswith(".") else reason + "."
    return ("The Arbiter record names no further reason, so none is "
            "invented here.")


def build_report_text(board, board_date):
    """The full report text and the split list it was built from."""
    splits = extract_splits(board)
    lines = [
        "No bet against pick split report for the board dated %s, "
        "where the date is the Nigerian board date." % board_date,
        "This report follows the daily board, and it lists every "
        "fixture where one engine said No bet and the other engine "
        "made a pick.",
    ]
    if not splits:
        lines.append(
            "There were no No bet against pick splits on this board, "
            "so there is nothing to list. This honest no splits "
            "message is sent so silence never reads as a missing "
            "report.")
        return _clean_report_text(lines), splits
    lines.append(
        "The split count is %d, which is the number of fixtures "
        "where the two engines split in this way." % len(splits))
    for index, split in enumerate(splits, start=1):
        chosen = split["chosen_engine"]
        if chosen in ("goat", "oracle"):
            choice = ("The Arbiter chose the %s pick."
                      % ("GOAT" if chosen == "goat" else "Oracle"))
        else:
            choice = ("The Arbiter record names no chosen engine for "
                      "this fixture, which the board gate treats as "
                      "a producer fault, and no choice is invented "
                      "here.")
        lines.append(
            "Split %d of %d concerns %s. GOAT said %s. Oracle %s. "
            "%s The reason is this. %s"
            % (index, len(splits), split["fixture"],
               split["goat_position"],
               split["oracle_position"]
               if split["oracle_position"].startswith("picked")
               else "said " + split["oracle_position"],
               choice, _reason_sentence(split)))
    lines.append(
        "Booking codes are not repeated here, because codes belong "
        "only in board delivery.")
    return _clean_report_text(lines), splits


def _clean_report_text(lines):
    # Lane 119: the report is Telegram channel text carrying
    # recorded reasons, so it cleans and scans whole here,
    # before the journal fingerprint binds the exact text.
    return reader_wording.clean_and_scan_channel(
        "\n\n".join(lines) + "\n", "telegram")


def report_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def board_receipts_proven(ledger_path, board_date, chat_id):
    """Proven board receipts, or the artifact names still missing."""
    ledger = dl.load_ledger(ledger_path)
    receipts, missing = {}, []
    for artifact in BOARD_RECEIPT_ARTIFACTS:
        key, entry = dl._latest_entry(ledger, board_date, artifact,
                                      chat_id)
        if entry and entry.get("status") == dl.SENT \
                and entry.get("message_id"):
            receipts[artifact] = {"key": key,
                                  "message_id": entry["message_id"]}
        else:
            missing.append(artifact)
    return (not missing), missing, receipts


def _load_journal(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("split report journal is not an object")
    return data


def _save_journal(path, journal):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".no_bet_split_", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(journal, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _now_wat():
    return datetime.now(ZoneInfo("Africa/Lagos")).strftime(
        "%Y-%m-%d %H:%M:%S WAT")


def _default_sender(ledger_path, chat_id, run_dir):
    """Send through the existing Telegram route and read the receipt.

    The existing sender owns credential handling, text splitting,
    pacing, and the delivery ledger. This report names picks, so the
    picks as text allowance is passed explicitly for this approved
    report only, under its own artifact name, so it can never
    satisfy board delivery completeness in place of the board.
    """
    def send(text, artifact, board_date):
        import send_telegram
        directory = run_dir or tempfile.mkdtemp(
            prefix="no-bet-split-report-")
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, artifact + ".txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        args = argparse.Namespace(
            chat_id=chat_id, run_date=board_date, artifact=artifact,
            file=path, allow_picks_text=True, ledger=ledger_path,
            ledger_override=None, reply_markup_file=None,
            cosmetic_disclosure=None, run_dir=directory)
        code = send_telegram.cmd_send_text(args)
        if code != 0:
            raise RuntimeError(
                "the Telegram sender returned exit code %s, which "
                "means delivery is not proven" % code)
        ledger = dl.load_ledger(ledger_path)
        key, entry = dl._latest_entry(ledger, board_date, artifact,
                                      chat_id)
        if not entry or entry.get("status") != dl.SENT \
                or not entry.get("message_id"):
            raise RuntimeError(
                "the delivery ledger holds no sent receipt for the "
                "split report, so delivery is not claimed")
        return {"message_ids": entry["message_id"]
                if isinstance(entry["message_id"], list)
                else [entry["message_id"]],
                "status": entry["status"], "ledger_key": key}
    return send


def send_split_report(board, board_date, journal_path=None,
                      ledger_path=None, chat_id=None, sender=None,
                      run_dir=None):
    """Send the split report once, only after board receipts prove."""
    journal_path = journal_path or DEFAULT_JOURNAL_PATH
    ledger_path = ledger_path or dl.DEFAULT_LEDGER_PATH
    if chat_id is None:
        import send_telegram
        chat_id = send_telegram.load_chat_id(None)
    text, splits = build_report_text(board, board_date)
    digest = report_hash(text)
    key = "%s|%s" % (board_date, digest)
    journal = _load_journal(journal_path)
    prior = journal.get(key) or {}
    if prior.get("status") == "sent":
        return {"status": "already_sent", "report_hash": digest,
                "split_count": len(splits),
                "receipt": prior.get("receipt"),
                "receipt_read_back": True,
                "reason": "The journal already holds a sent receipt "
                          "for this board date and report hash, so "
                          "no duplicate was sent."}
    if prior.get("status") == "intended":
        return {"status": "refused_unresolved_intent",
                "report_hash": digest, "split_count": len(splits),
                "reason": "The journal holds an intent with no "
                          "receipt, so the first send may have "
                          "landed. Verify by read back before any "
                          "resend, because a blind resend could "
                          "duplicate the report."}
    proven, missing, board_receipts = board_receipts_proven(
        ledger_path, board_date, chat_id)
    if not proven:
        journal[key] = {
            "status": "refused_board_receipts_not_proven",
            "board_date": board_date, "report_hash": digest,
            "split_count": len(splits), "missing_receipts": missing,
            "recorded_at": _now_wat(),
            "reason": "The split report was not sent, because the "
                      "daily board delivery receipts are not proven "
                      "yet for the named artifacts."}
        _save_journal(journal_path, journal)
        return {"status": "refused_board_receipts_not_proven",
                "report_hash": digest, "split_count": len(splits),
                "missing_receipts": missing}
    journal[key] = {"status": "intended", "board_date": board_date,
                    "report_hash": digest,
                    "split_count": len(splits),
                    "board_receipts": board_receipts,
                    "recorded_at": _now_wat()}
    _save_journal(journal_path, journal)
    send = sender or _default_sender(ledger_path, chat_id, run_dir)
    receipt = send(text, ARTIFACT, board_date)
    journal[key] = {"status": "sent", "board_date": board_date,
                    "report_hash": digest,
                    "split_count": len(splits),
                    "board_receipts": board_receipts,
                    "receipt": receipt, "recorded_at": _now_wat()}
    _save_journal(journal_path, journal)
    read_back = _load_journal(journal_path).get(key) or {}
    receipt_read_back = (
        read_back.get("status") == "sent"
        and (read_back.get("receipt") or {}).get("message_ids")
        == (receipt or {}).get("message_ids"))
    if not receipt_read_back:
        raise RuntimeError(
            "the split report receipt could not be read back from "
            "the journal, so delivery is not claimed")
    return {"status": "sent", "report_hash": digest,
            "split_count": len(splits), "receipt": receipt,
            "receipt_read_back": True,
            "board_receipts": board_receipts}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Send the No bet against pick split report to "
                    "Telegram after daily board delivery receipts "
                    "are proven.")
    parser.add_argument("--arbiter-live", required=True,
                        help="path to the Arbiter live record file")
    parser.add_argument("--board-date", required=True,
                        help="the Nigerian board date, year month day")
    parser.add_argument("--journal", default=DEFAULT_JOURNAL_PATH)
    parser.add_argument("--ledger", default=dl.DEFAULT_LEDGER_PATH)
    parser.add_argument("--chat-id", default=None)
    parser.add_argument("--run-dir", default=None)
    parser.add_argument("--dry-run", action="store_true",
                        help="print the report text and send nothing")
    args = parser.parse_args(argv)
    with open(args.arbiter_live, encoding="utf-8") as fh:
        board = json.load(fh)
    if args.dry_run:
        text, splits = build_report_text(board, args.board_date)
        print(text, end="")
        print("The dry run sent nothing. The split count is %d."
              % len(splits), file=sys.stderr)
        return 0
    outcome = send_split_report(
        board, args.board_date, journal_path=args.journal,
        ledger_path=args.ledger, chat_id=args.chat_id,
        run_dir=args.run_dir)
    print(json.dumps(outcome, indent=2, sort_keys=True))
    return 0 if outcome["status"] in ("sent", "already_sent") else 1


if __name__ == "__main__":
    sys.exit(main())
