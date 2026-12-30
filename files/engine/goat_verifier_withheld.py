#!/usr/bin/env python3
"""goat_verifier_withheld.py — WITHHELD page builder + withheld-event
writer (C1 §8, Peter's decision 1 Dec 2026 ~18:03 WAT).

On a failed gate the WITHHELD page IS sent (naming the failing checks),
to the same channels as the normal delivery, and the failure is monitored
and fixed via a withheld-event + watcher + fix loop.

SAFE SHAPE (copied from ORACLE's withheldBoardView, per correction C2 —
ORACLE retired its page on 22 Nov 2026 after it leaked 12 unchecked
booking codes; GOAT AI sends the page anyway, so the page must be
provably code-free):
- Every list is emptied: no selections, no slips, no codes, no odds, no
  markets.
- Only three things appear: the date, the failing check codes, and one
  line stating a fix is underway and when the board will follow if fixed.
- Construction rule: the page is built from the VERDICT FILE
  (verifier_result_<date>.json), never from the verdicts/slips files. A
  page builder that cannot see a code cannot leak one.
- Self-check: asserts the rendered page contains no string matching a
  booking-code pattern and no leg data. If the self-check fails, the page
  is NOT sent and the failure escalates as a withheld-event of type
  WITHHELD_PAGE_UNSAFE.
- The WITHHELD page is recorded in the delivery ledger as kind `notice`.

This module is the gate-owned implementation. The live emit_withheld.py /
withheld_page.py (A1) already implement the same safe shape; the
integration note explains that the coordinator wires the gate to emit
through them (or swaps in this module) — the two must never diverge on
the safe shape, and the self-check below is the arbiter.
"""

import json
import os
import re
import tempfile

BOOKING_CODE_RE = re.compile(r"\b[A-Z0-9]{6}\b")
# Strings that must never appear in a WITHHELD page (leg data vocabulary).
FORBIDDEN_TOKENS = ("odds", "market", "selection", "slip", "stake",
                    "1X2", "Over", "Under", "Home Win", "Away Win")


CODE_RE = re.compile(r"\b(D\d{1,2}|R\d{1,2}|[A-Z][A-Z0-9_]{2,})\b")


def _safe_codes(codes):
    """Reduce free-text failure entries to bare check codes (D1..D12,
    R11..R26, hard-failure names). Free text must never reach the page:
    a check detail can name a market ("Over/Under") and trip the
    self-check. Entries with no code token are dropped."""
    out = []
    for entry in codes:
        match = CODE_RE.search(str(entry))
        if match:
            out.append(match.group(1))
    return out


def build_withheld_page(verdict, fix_note=None):
    """Build the WITHHELD page (HTML fragment) from a verdict dict ONLY.

    `verdict` is the parsed verifier_result_<date>.json. Nothing else is
    read — no verdicts, no slips, no codes, no booking file. Returns
    (html, problems): html is None when the self-check fails, and
    problems names what the self-check caught.
    """
    date = verdict.get("date", "?")
    raw_codes = verdict.get("hard_failures") or verdict.get("failing_checks") or []
    if isinstance(raw_codes, str):
        raw_codes = [raw_codes]
    codes = _safe_codes(raw_codes)
    # The default follow text must itself pass the self-check: note the
    # earlier wording used "underway", which contains the forbidden
    # substring "under" and failed the page on every WITHHELD run.
    default_follow = ("A fix is in progress; the board will follow before "
                      "the 06:00 WAT delivery if the gate clears.")
    follow = fix_note or default_follow
    if self_check_page("<p>%s</p>" % _escape(follow)):
        follow = default_follow
    html = (
        "<h2>GOAT AI board withheld — %s</h2>\n"
        "<p>The morning board could not be certified by the verifier, so no picks "
        "are published in this delivery.</p>\n"
        "<p><b>Failing checks:</b> %s</p>\n"
        "<p>%s</p>\n"
        % (_escape(date), _escape(", ".join(codes) if codes else "unspecified gate failure"),
           _escape(follow))
    )
    problems = self_check_page(html)
    if problems:
        return None, problems
    return html, []


def self_check_page(html):
    """The code-free self-check. Returns a list of problems (empty = safe).

    Fails on any booking-code-shaped token (6 uppercase alphanumerics)
    and on any leg-data vocabulary. The check is deliberately strict:
    a WITHHELD page that trips it is never sent.
    """
    problems = []
    text = re.sub(r"<[^>]+>", " ", html)
    for match in BOOKING_CODE_RE.finditer(text):
        token = match.group(0)
        # The date itself (e.g. 20261201) is 8 digits, not 6 chars — the
        # regex needs a word boundary, so a bare date does not match.
        # Any other 6-char uppercase-alphanumeric token is treated as a
        # possible code and fails the check.
        if token not in ("WITHHELD",):
            problems.append("possible booking code in page: %r" % token)
    lowered = text.lower()
    for token in FORBIDDEN_TOKENS:
        if token.lower() in lowered:
            problems.append("leg-data token in page: %r" % token)
    return problems


def validate_withheld_run_dir(run_dir, date):
    """Return the canonical run folder, or refuse before any write.

    The folder must already exist as a directory. The event file and
    its temporary sibling must not be symbolic links, so a planted
    link cannot redirect the write outside the run folder.
    """
    if not isinstance(run_dir, (str, os.PathLike)):
        raise ValueError(
            "withheld run folder must be an existing directory")
    raw = os.fspath(run_dir)
    if isinstance(raw, bytes) or not raw or "\x00" in raw:
        raise ValueError(
            "withheld run folder must be an existing directory")
    resolved = os.path.realpath(raw)
    if not os.path.isdir(resolved):
        raise ValueError(
            "withheld run folder must be an existing directory")
    name = "withheld_%s.json" % date
    for candidate in (os.path.join(resolved, name),
                      os.path.join(resolved, name + ".tmp")):
        if os.path.islink(candidate):
            raise ValueError(
                "withheld run folder event path must not be a link")
        if os.path.commonpath([resolved, candidate]) != resolved:
            raise ValueError(
                "withheld run folder event path escapes the folder")
    return resolved


def write_withheld_event(run_dir, date, run_id, failing_codes, verdict_path,
                         event_type="WITHHELD"):
    """Write withheld_<date>.json (the watcher's trigger). Atomic write.
    Returns the event path. A WITHHELD without an event is itself a gate
    failure, so the orchestrator calls this before returning exit 1."""
    from datetime import date as _date, datetime, timezone
    try:
        parsed = _date.fromisoformat(str(date))
    except ValueError:
        raise ValueError("withheld run_date must be a real YYYY-MM-DD date")
    if parsed.isoformat() != str(date):
        raise ValueError("withheld run_date must be a real YYYY-MM-DD date")
    run_dir = validate_withheld_run_dir(run_dir, date)
    event = {
        "date": date,
        "run_date": date,
        "status": "withheld",
        "run_id": run_id,
        "event_type": event_type,
        "failing_checks": list(failing_codes),
        "verdict_file": verdict_path,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "fixed": False,
        "fix_attempts": [],
    }
    path = os.path.join(run_dir, "withheld_%s.json" % date)
    # Unique exclusive temp: mkstemp creates a fresh inode with
    # O_CREAT and O_EXCL, so a planted symlink or hardlink at a
    # guessed temp name can never be the file written. O_NOFOLLOW
    # alone stops symlink swap, not hardlink truncation of an
    # outside inode (lane 4325 finding, 28 December 2026).
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(path) or ".",
        prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        try:
            os.fchmod(fd, 0o644)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(event, handle, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def _escape(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))
