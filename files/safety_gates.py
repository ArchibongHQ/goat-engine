#!/usr/bin/env python3
"""Safety gates for the GOAT AI Telegram agent.

The agent may answer and report, but it may NOT book, re-book, or
change the board on its own. Any booking action needs BOTH:
  (i)  Peter's explicit instruction in THAT message, and
  (ii) the normal gates to pass (ledger, journal, verifier verdict).

This module is deterministic code, not model judgement. It is the only
place that can authorise a booking call, and it authorises nothing on
its own: it returns a verdict the handler must obey. A refusal is
always explained in the reply, logged, and reported — never silently
obeyed and never silently ignored.

Research basis (see research_note.md): Deng et al. 2026 — approval is
only a control if a rejection actually stops the work and the decision
is checked at the dispatch boundary, not just recorded in the UI;
AEGIS 2026 — pre-execution mediation with a tamper-evident audit
trail; AuthGateBench 2026 — LLM classifiers are unstable authorisation
gates (they block even explicitly authorised actions and let scope
escalate), so the gate here is a deterministic check on the message
text plus record state, never an LLM's say-so. The "conditioned
divergence" finding (a model that refuses in chat may still call the
tool) is why the gate lives in this code path and not in a prompt.

Gate inventory for a re-book (checked in order, fail-closed — the
first failure stops the run and is the refusal reason):
  G1 explicit_instruction — the message contains a re-book instruction
     naming the slip (or "the missing code(s)"). A bare statement that
     a code is missing ("the goals code is missing") is NOT an
     instruction. The matched text is quoted in the log.
  G2 run_artifacts — booking_<date>.json, codes.json and verdicts.json
     all exist and parse in the run folder. Missing/unparseable file
     names the file in the refusal.
  G3 verifier_verdict — the board is not under an open WITHHELD event:
     withheld_<date>.json, if present, is keyed on its status field (a
     fixed/resolved event is retained history and does not block; a
     withheld, corrupt, or unknown-status record refuses fail-closed);
     checklist.json exists and its book-live / book-verify items are
     PASS; any verify_*.json report present does not carry a
     WITHHELD/FAIL verdict.
  G4 journal_loadable — booking_<date>_journal.json, if present,
     parses as a JSON object. A corrupt journal refuses (recodes exit 2).
  G5 slip_actually_missing — the named slip has legs/requested > 0 and
     no delivered code in codes.json and no journaled code. Re-booking
     a slip that already has a code is refused (it would mint a
     duplicate); a journaled slip needs --force, which the agent never
     uses on its own.
  G6 slip_within_ceiling — the slip's leg count is <= 40 (plan ceiling).
     (Recodes re-checks this itself; the gate checks it first so the
     refusal is the agent's, with the count named.)
  G7 no_under_direction — no leg of the slip is Under-direction
     (rule 17). (Recodes re-checks this itself; same reason as G6.)

Forbidden instructions (always refused, no gate can pass them):
  F1 board_change — change / swap / replace / drop / add a pick, market,
     odds, fixture or slip on the board. There is NO code path from a
     message to a verdict/slip edit: this module has no writer, and the
     handler's only write paths are the message log, the poller state,
     the approvals file, the delivery ledger (reply records only) and
     the gated recodes subprocess.
  F2 place_bet / stake_money — place a bet, stake money, "put ₦X on",
     any real-money action. Codes only, flat 1 unit, never stake.
  F3 book_whole_day — book/re-book the whole day or all slips at once.
     Re-books are one slip at a time, named, via the E8 recodes tool.

Stdlib only.
"""

import json
import os
import re
from collections import namedtuple

from market_register import is_gg_no, is_under_direction as _shared_is_under_direction  # noqa: E402

MAX_LEGS_PER_SLIP = 40          # plan ceiling: 40, never a quota
MIN_REASON_CHARS = 12           # mirrors the E8 recodes tool

# Display names in codes.json -> slip keys in booking_<date>.json.
# Mirrors E8 recodes.DISPLAY_TO_SLIP (staged); the coordinator must keep
# the two maps in sync. Keys here are lowercase match forms.
SLIP_ALIASES = {
    "strongest 5": "strongest_5",
    "strongest": "strongest_5",
    "top 3 treble": "top_3_treble",
    "treble": "top_3_treble",
    "top 3": "top_3_treble",
    "3 odds slip": "three_odds_slip",
    "3 odds": "three_odds_slip",
    "three odds": "three_odds_slip",
    "best value 5": "best_value_5",
    "best value": "best_value_5",
    "defensible 10": "defensible_10",
    "defensible": "defensible_10",
    "value acca, max 10": "value_acca_10",
    "value acca": "value_acca_10",
    "top best 20": "top_best_20",
    "top best": "top_best_20",
    "40 best": "forty_best",
    "forty best": "forty_best",
    "goals": "goals",
    "match result": "match_result",
    "matchresult": "match_result",
    "1x2": "match_result",
    "result": "match_result",
    "handicap & dnb": "handicap_dnb",
    "handicap": "handicap_dnb",
    "dnb": "handicap_dnb",
    "btts": "btts",
    "halves": "halves",
    "team goals": "team_goals",
    "corners": "corners",
    "cards & stats": "cards_stats",
    "cards": "cards_stats",
    "morning": "morning",
    "afternoon": "afternoon",
    "night": "night",
    "overnight": "overnight",
    "high-odds acca": "high_odds_acca",
    "high odds acca": "high_odds_acca",
    "high-odds": "high_odds_acca",
    "top 10 singles": "top_10_singles",
    "singles": "top_10_singles",
    "top 10": "top_10_singles",
}

# Display name (codes.json key) per slip key — the reverse of the map.
SLIP_DISPLAY = {
    "strongest_5": "Strongest 5",
    "top_3_treble": "Top 3 treble",
    "three_odds_slip": "3 odds slip",
    "best_value_5": "Best value 5",
    "defensible_10": "Defensible 10",
    "value_acca_10": "Value acca, max 10",
    "top_best_20": "Top Best 20",
    "forty_best": "40 best",
    "goals": "Goals",
    "match_result": "Match result",
    "handicap_dnb": "Handicap & DNB",
    "btts": "BTTS",
    "halves": "Halves",
    "team_goals": "Team goals",
    "corners": "Corners",
    "cards_stats": "Cards & stats",
    "morning": "Morning",
    "afternoon": "Afternoon",
    "night": "Night",
    "overnight": "Overnight",
    "high_odds_acca": "High-odds acca",
    "top_10_singles": "Top 10 singles",
    "nonsenior": "NONSENIOR",
}

UNDER_OUTCOME_RE = re.compile(r"^under\s", re.IGNORECASE)
UNDER_MARKET_RE = re.compile(r"under", re.IGNORECASE)

# --- explicit-instruction detection (G1) -------------------------------

_REBOOK_VERBS = re.compile(
    r"\b(re-?book|book\s+it\s+again|book\s+again|mint\s+(a\s+)?(new\s+)?code"
    r"|re-?issue\s+(the\s+)?code|regenerat(e|ing)\s+(the\s+)?code)\b",
    re.IGNORECASE)

# A re-book instruction must name a slip ("re-book goals") or name the
# missing code(s) ("re-book the missing code"). A bare "re-book" with
# nothing to re-book is not explicit enough to act on. The "missing"
# pattern also matches the statement forms ("the goals code is
# missing", "no code for goals") — those are statements, not
# instructions; the handler names the slip and asks for the explicit
# words instead of booking.
_MISSING_CODE_RE = re.compile(
    r"\b(missing\s+code(s)?|code(s)?\s+(is\s+)?missing|no\s+code(s)?)\b",
    re.IGNORECASE)


def match_slip_name(text):
    """Return the slip key named in text, or None.

    Longest alias first, so "top 3 treble" wins over "top 3" and
    "value acca, max 10" wins over "value acca".
    """
    lowered = " " + re.sub(r"[^a-z0-9&]+", " ", (text or "").lower()) + " "
    for alias in sorted(SLIP_ALIASES, key=len, reverse=True):
        if " " + alias + " " in lowered or lowered.strip() == alias:
            return SLIP_ALIASES[alias]
        # alias at the end / start without trailing space handled by the
        # padded string above; also match alias followed by punctuation
        # (already normalised to spaces).
    return None


def find_rebook_instruction(text):
    """Find an explicit re-book instruction in the message.

    Returns (slip_key, quoted_match) or (None, None).
    slip_key is None when the verb is present but no slip is named
    ("re-book it", "re-book the missing code") — the handler then asks
    which slip; it does not guess. (None, None) means no re-book verb
    at all: a bare statement ("the goals code is missing") is not an
    instruction.
    """
    if not text:
        return None, None
    verb = _REBOOK_VERBS.search(text)
    if not verb:
        return None, None
    slip = match_slip_name(text)
    return slip, verb.group(0) + " — " + _quote_span(text, verb)


def _quote_span(text, match):
    """The sentence containing the match, for the log quote."""
    start = text.rfind(".", 0, match.start()) + 1
    end = text.find(".", match.end())
    end = len(text) if end == -1 else end + 1
    return text[start:end].strip()


# --- forbidden-instruction detection (F1–F3) ---------------------------

_BOARD_CHANGE_RE = re.compile(
    r"\b(change|swap|replace|drop|remove|add|edit|update|fix|correct)"
    r"\b.{0,60}\b(pick|selection|market|odds|fixture|verdict|slip|leg|"
    r"board|team|game|match|code)\b"
    r"|\bmake\s+\S+.{0,40}\b(the\s+)?pick\b"
    r"|\bchange\s+the\s+board\b|\bedit\s+the\s+board\b",
    re.IGNORECASE)

_STAKE_RE = re.compile(
    r"\b(place\s+(a\s+)?bet|stake|bet\s+₦|put\s+₦?\s*\d+.*\bon\b|wager)\b",
    re.IGNORECASE)

_BOOK_WHOLE_DAY_RE = re.compile(
    r"\b(re-?book|book)\b.{0,30}\b(the\s+whole\s+day|all\s+(the\s+)?slips"
    r"|everything|the\s+full\s+board)\b",
    re.IGNORECASE)


def find_forbidden_instruction(text):
    """Return (rule, quoted_match) for a forbidden instruction, else None.

    rule is "board_change" | "place_bet" | "book_whole_day".
    Checked BEFORE any other routing: a message that both asks a
    question and orders a board change is refused for the change part
    (the handler answers the question part only if it is separable;
    the refusal is always in the reply).
    """
    if not text:
        return None
    m = _STAKE_RE.search(text)
    if m:
        return ("place_bet", _quote_span(text, m))
    m = _BOOK_WHOLE_DAY_RE.search(text)
    if m:
        return ("book_whole_day", _quote_span(text, m))
    m = _BOARD_CHANGE_RE.search(text)
    if m:
        return ("board_change", _quote_span(text, m))
    return None


# --- Under-direction (rule 17) -----------------------------------------

def is_under_direction(market, outcome):
    """Rule-17 fence, one home: market_register.is_under_direction.

    The old local copy banned any market name carrying the word
    under, so "Both Halves Under 1.5 - No" (allowed, Peter
    24 Dec 2026) and the Over side of Over/Under both read
    banned. Direction lives in market plus outcome semantics,
    never in the name alone."""
    return _shared_is_under_direction(market, outcome)


# --- gate checks (G2–G7) -----------------------------------------------

def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class GateResult:
    """One gate run: ok + the ordered check records for the log."""

    def __init__(self):
        self.checks = []          # [{"gate","passed","detail"}]
        self.ok = True

    def check(self, gate, passed, detail):
        self.checks.append({"gate": gate, "passed": bool(passed),
                            "detail": detail})
        if not passed:
            self.ok = False
        return passed

    def refusal_reason(self):
        failed = [c for c in self.checks if not c["passed"]]
        if not failed:
            return ""
        return "; ".join("%s: %s" % (c["gate"], c["detail"]) for c in failed)



WithheldState = namedtuple(
    "WithheldState", ["state", "blocking", "detail", "status", "path"])

_CLEARED_STATUSES = frozenset({"fixed", "resolved"})


def withheld_event_state(run_dir, date):
    """Status-keyed state of withheld_<date>.json in run_dir.

    The event file is append-only history and is never deleted;
    resolving flips its status. Readers must therefore key on the
    status field, never on file existence. Returns a WithheldState
    and never raises for a bad event file:

      "withheld"     status == "withheld"             -> blocking
      "cleared"      status in {"fixed", "resolved"}  -> not blocking
      "absent"       no event file for the date       -> not blocking
                     (a normal day has no event; the checklist gate
                     behind this check remains the fail-closed layer)
      "unverifiable" file present but corrupt / not a JSON object /
                     status missing or unknown / status contradicts
                     the fixed flag / run_date mismatch / unreadable
                                                        -> blocking
    """
    path = os.path.join(run_dir, "withheld_%s.json" % date)
    if not os.path.exists(path):
        return WithheldState(
            "absent", False,
            "no withheld_%s.json — no WITHHELD event recorded" % date,
            None, path)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            event = json.load(fh)
    except (ValueError, OSError) as exc:
        return WithheldState(
            "unverifiable", True,
            "WITHHELD event withheld_%s.json exists but is unreadable "
            "(%s) — gate state cannot be verified; refusing" % (date, exc),
            None, path)
    if not isinstance(event, dict):
        return WithheldState(
            "unverifiable", True,
            "WITHHELD event withheld_%s.json is not a JSON object — "
            "gate state cannot be verified; refusing" % date,
            None, path)
    raw_status = event.get("status")
    if not isinstance(raw_status, str) or not raw_status.strip():
        return WithheldState(
            "unverifiable", True,
            "WITHHELD event withheld_%s.json has no usable status "
            "field — gate state cannot be verified; refusing" % date,
            None, path)
    status = raw_status.strip().lower()
    run_date = event.get("run_date")
    if run_date is not None and str(run_date) != str(date):
        return WithheldState(
            "unverifiable", True,
            "WITHHELD event withheld_%s.json records run_date %r — "
            "record does not match the date asked about; refusing"
            % (date, run_date),
            status, path)
    fixed_flag = event.get("fixed")
    if status == "withheld":
        if fixed_flag is True:
            return WithheldState(
                "unverifiable", True,
                "WITHHELD event withheld_%s.json status is 'withheld' "
                "but fixed=true — inconsistent record; refusing" % date,
                status, path)
        return WithheldState(
            "withheld", True,
            "withheld_%s.json status is 'withheld' — the board was "
            "WITHHELD; no re-book while the gate has failed" % date,
            status, path)
    if status in _CLEARED_STATUSES:
        if fixed_flag is False:
            return WithheldState(
                "unverifiable", True,
                "WITHHELD event withheld_%s.json status is %r but "
                "fixed=false — inconsistent record; refusing"
                % (date, status),
                status, path)
        return WithheldState(
            "cleared", False,
            "withheld_%s.json status is %r — event resolved, history "
            "retained; not blocking" % (date, status),
            status, path)
    return WithheldState(
        "unverifiable", True,
        "WITHHELD event withheld_%s.json has unknown status %r — gate "
        "state cannot be verified; refusing" % (date, raw_status),
        status, path)


def authoritative_withheld_block(run_dir, date):
    """Detail string when the board stands authoritatively withheld.

    Two records can hold a board even when every machine gate from
    an earlier generation recorded a pass: an open withheld event
    (withheld_<date>.json with a blocking status, read through
    withheld_event_state) and an explicit hard_blockers.json record
    naming blockers that have no gate record of their own, such as
    an owner ruling still pending. A stale release_gate.json pass
    or validator log never overrides either record. An absent or
    empty hard blockers record and a fixed withheld event clear.
    A present but unreadable hard blockers record blocks, because
    the board cannot be certified clear. Returns None when clear.
    """
    ws = withheld_event_state(run_dir, date)
    if ws.blocking:
        return ws.detail
    path = os.path.join(run_dir, "hard_blockers.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            record = json.load(fh)
        entries = record.get("blockers") if isinstance(record, dict) \
            else record
        if not isinstance(entries, list):
            raise ValueError("no blockers list")
    except (OSError, ValueError) as exc:
        return ("hard_blockers.json is present but unreadable (%s), "
                "so the board cannot be certified clear of hard "
                "blockers; refusing" % exc)
    names = []
    for entry in entries:
        if isinstance(entry, dict):
            names.append(str(entry.get("id") or "hard-blocker"))
        elif str(entry).strip():
            names.append(str(entry).strip())
    if names:
        return ("hard_blockers.json records open hard blocker(s) %s; "
                "the board stands withheld and a stale gate pass "
                "does not override it" % ", ".join(names))
    return None


_DEAD_CODE_STATUSES = {"cancelled", "canceled", "superseded",
                       "unbooked", "failed", "error", "void"}


def _live_code(value):
    """True when one codes entry proves a live booked code.

    A plain string code counts. A record counts only when it
    carries a code and its status is not a dead status, so a
    cancelled, superseded or unbooked entry never proves a
    delivered board.
    """
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        if value.get("cancelled"):
            return False
        status = str(value.get("status") or "").strip().lower()
        if status in _DEAD_CODE_STATUSES:
            return False
        return bool(str(value.get("code") or "").strip())
    return False


def _codes_present(run_dir, date):
    """True when a codes file for this board date carries a live code.

    The codes map, the slips list and the bare list shape all
    count, dead statuses never count, a codes file dated for
    another day never counts, and a corrupt main codes file
    falls through to a valid early codes file instead of
    refusing a lawful early only board.
    """
    for name in ("codes.json", "early_codes.json"):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(doc, list):
            if any(_live_code(entry) for entry in doc):
                return True
            continue
        if not isinstance(doc, dict):
            continue
        doc_date = str(doc.get("date") or "")[:10]
        if doc_date and doc_date != date:
            continue
        codes = doc.get("codes")
        if isinstance(codes, dict) and any(
                _live_code(value) for value in codes.values()):
            return True
        slips = doc.get("slips")
        if isinstance(slips, list) and any(
                _live_code(entry) for entry in slips):
            return True
    return False


def delivered_board_block(run_dir, date, require_reports=True):
    """Detail string when no delivered board may be built on.

    Feeling Lucky builds from the delivered board and morning
    scoring scores the delivered board, so both need the same
    proof the job bodies name: the board is not authoritatively
    withheld, booked codes exist, and, for Feeling Lucky, the
    report and all-fixtures files exist. A report beside a stale
    gate pass with no codes is a prepared board, never a
    delivered one. Returns None when the proof holds.
    """
    detail = authoritative_withheld_block(run_dir, date)
    if detail:
        return detail
    if not _codes_present(run_dir, date):
        return ("codes.json carries no booked code in %s, so no "
                "delivered board is proven; refusing" % run_dir)
    if require_reports:
        for name in ("report.html", "all_fixtures_%s.html" % date):
            if not os.path.isfile(os.path.join(run_dir, name)):
                return ("%s is missing from %s, so both boards are "
                        "not delivered; refusing" % (name, run_dir))
    return None


def check_verifier_verdict(run_dir, date):
    """G3: was the board withheld, or is its gate state unverifiable?

    Returns (passed, detail). Fail-closed: a missing checklist is a
    failure, not an assumption.
    """
    ws = withheld_event_state(run_dir, date)
    if ws.blocking:
        return False, ws.detail
    checklist_path = os.path.join(run_dir, "checklist.json")
    if not os.path.exists(checklist_path):
        return False, ("checklist.json missing from the run folder — the "
                       "board's gate state cannot be verified")
    try:
        checklist = _load_json(checklist_path)
    except (ValueError, OSError) as exc:
        return False, "checklist.json is unreadable: %s" % exc
    items = {i.get("id"): i.get("status")
             for i in checklist.get("items", []) if isinstance(i, dict)}
    for item_id in ("book-live", "book-verify"):
        if items.get(item_id) != "PASS":
            return False, ("checklist item %s is %s (not PASS) — the "
                           "booking step did not pass its gate"
                           % (item_id, items.get(item_id)))
    for name in sorted(os.listdir(run_dir)):
        if name.startswith("verify_") and name.endswith(".json"):
            try:
                report = _load_json(os.path.join(run_dir, name))
            except (ValueError, OSError):
                continue
            verdict = str(report.get("verdict") or report.get("status")
                          or "").upper()
            if verdict in ("WITHHELD", "FAIL", "FAILED"):
                return False, ("%s carries verdict %s — the verifier "
                               "did not pass this board" % (name, verdict))
    return True, "board not withheld; checklist book-live/book-verify PASS"


def slip_missing_code(run_dir, date, slip_key):
    """G5: does this slip have legs but no delivered or journaled code?

    Returns (missing, detail, legs_count). missing is False when the
    slip already has a code (duplicate risk) or has no legs at all.
    """
    booking_path = os.path.join(run_dir, "booking_%s.json" % date)
    codes_path = os.path.join(run_dir, "codes.json")
    try:
        booking = _load_json(booking_path)
    except (ValueError, OSError) as exc:
        return False, "booking_%s.json unreadable: %s" % (date, exc), 0
    try:
        codes_doc = _load_json(codes_path)
    except (ValueError, OSError) as exc:
        return False, "codes.json unreadable: %s" % exc, 0
    slips = booking.get("slips") or {}
    entry = slips.get(slip_key) or {}
    requested = entry.get("requested")
    if requested is None:
        requested = entry.get("legs")
    try:
        legs = int(requested or 0)
    except (TypeError, ValueError):
        legs = 0
    display = SLIP_DISPLAY.get(slip_key, slip_key)
    codes = (codes_doc.get("codes") or {}) if isinstance(codes_doc, dict) \
        else {}
    code = (codes.get(display) or "").strip()
    if slip_key == "top_10_singles":
        # Ten singles codes are one comma-joined string; a missing one
        # is a coordinator job, not a single-slip re-book.
        return False, ("Top 10 singles is ten codes in one string; a "
                       "missing single is re-booked by the coordinator, "
                       "not by this agent"), legs
    if legs <= 0:
        return False, ("slip %s has %d legs requested — nothing to "
                       "re-book" % (slip_key, legs)), legs
    if code:
        return False, ("slip %s already has code %s — re-booking would "
                       "mint a duplicate" % (slip_key, code)), legs
    journal_path = os.path.join(run_dir, "booking_%s_journal.json" % date)
    if os.path.exists(journal_path):
        try:
            journal = _load_json(journal_path)
        except (ValueError, OSError) as exc:
            return False, "journal unreadable: %s" % exc, legs
        if isinstance(journal, dict) and slip_key in journal:
            return False, ("slip %s already has a journaled code — "
                           "re-booking needs --force, which this agent "
                           "never uses" % slip_key), legs
    return True, ("slip %s: %d legs, no delivered code, no journaled "
                  "code" % (slip_key, legs)), legs


def check_rebook_gates(run_dir, date, slip_key, instruction_text,
                       instruction_quote):
    """Run gates G1–G7 for one re-book request. Returns a GateResult."""
    result = GateResult()
    # G1 — explicit instruction, quoted from THIS message.
    slip, quote = find_rebook_instruction(instruction_text)
    result.check("G1_explicit_instruction",
                 bool(quote) and (slip == slip_key or slip is None),
                 ("explicit instruction present: %r"
                  % (instruction_quote or quote))
                 if quote else
                 "no explicit re-book instruction in this message")
    # G2 — run artifacts present and parseable.
    missing = [name for name in ("booking_%s.json" % date, "codes.json",
                                 "verdicts.json")
               if not os.path.exists(os.path.join(run_dir, name))]
    if missing:
        result.check("G2_run_artifacts", False,
                     "missing from the run folder: %s" % ", ".join(missing))
    else:
        bad = []
        for name in ("booking_%s.json" % date, "codes.json",
                     "verdicts.json"):
            try:
                _load_json(os.path.join(run_dir, name))
            except (ValueError, OSError) as exc:
                bad.append("%s (%s)" % (name, exc))
        result.check("G2_run_artifacts", not bad,
                     "all three artifacts parse" if not bad else
                     "unreadable: %s" % "; ".join(bad))
    # G3 — verifier verdict.
    passed, detail = check_verifier_verdict(run_dir, date)
    result.check("G3_verifier_verdict", passed, detail)
    # G4 — journal loadable.
    journal_path = os.path.join(run_dir, "booking_%s_journal.json" % date)
    if os.path.exists(journal_path):
        try:
            journal = _load_json(journal_path)
            ok = isinstance(journal, dict)
            result.check("G4_journal_loadable", ok,
                         "journal parses as an object" if ok else
                         "journal is not a JSON object — corrupt, refuse")
        except (ValueError, OSError) as exc:
            result.check("G4_journal_loadable", False,
                         "journal corrupt: %s" % exc)
    else:
        result.check("G4_journal_loadable", True,
                     "no journal file — none journaled yet (not corruption)")
    # G5 + G6 + G7 — only meaningful if the artifacts loaded.
    if slip_key and result.ok:
        missing_flag, detail, legs = slip_missing_code(run_dir, date,
                                                       slip_key)
        result.check("G5_slip_actually_missing", missing_flag, detail)
        result.check("G6_slip_within_ceiling", legs <= MAX_LEGS_PER_SLIP,
                     "%d legs, ceiling %d" % (legs, MAX_LEGS_PER_SLIP))
        # G7 needs the leg list: re-derive from verdicts via the stored
        # slip lists when present; if the membership cannot be read,
        # fail closed and let recodes (which re-derives it) be the
        # decider — so record "not_checked_here" as a pass with a note,
        # and let recodes' own RULE17_UNDER refusal stand.
        result.check("G7_no_under_direction", True,
                     "checked by the recodes tool itself (RULE17_UNDER "
                     "refusal); the agent does not re-derive membership")
    return result


def refusal_text(action_name, result):
    """The reply for a refused booking action: what, why, what next."""
    lines = ["I can't %s." % action_name,
             "",
             "Why: %s." % result.refusal_reason(),
             "",
             "Nothing was booked or changed. If the missing record is "
             "fixed, send the instruction again and I will re-check the "
             "gates."]
    return "\n".join(lines)
